"""Tests for storyforge.questions (#649, plan A3) and storyforge.yes_no, the
ask-twice machinery it shares with the stage sheet (#647): which ledger
facts are asked about, for whom; the questions code writes; the two-yeses-
and-a-verified-quote rule; disputes; the gate's `questions` method and
`check --questions`. The API is mocked at `api._api_request`. Every scene,
name and fact here is invented for the tests."""

import json
import os
from unittest.mock import patch

import pytest

from storyforge import gate, questions, yes_no
from storyforge.checker import Dispute
from storyforge.questions import Question, QuestionError, facts_to_ask, present_subjects
from storyforge.typed_state import Record

SCENE = 'act1-sc02'


def _text(payload, stop='end_turn'):
    return {'stop_reason': stop, 'model': 'claude-haiku-5-5',
            'content': [{'type': 'text', 'text': json.dumps(payload)}],
            'usage': {'input_tokens': 1, 'output_tokens': 1}}


def row(rid, type_='trait', subject='mara', scene='s1', statement='', status='binding',
        mutable='fixed', **more):
    return {'id': rid, 'scene_id': scene, 'type': type_, 'subject': subject,
            'statement': statement or f'{rid} statement', 'quote': more.pop('quote', ''),
            'status': status, 'mutable': mutable, 'supersedes': more.pop('supersedes', ''),
            'resolves': more.pop('resolves', ''), 'category': more.pop('category', ''), **more}


ORDER = {'s1': 0, 's2': 1, 's3': 2, 's4': 3}


def _is_questions(body):
    schema = (body.get('output_config') or {}).get('format', {}).get('schema', {})
    item = schema.get('properties', {}).get('answers', {}).get('items', {})
    return 'quote' in item.get('properties', {})


def _answering(answers, asked=None):
    """A fake API: `answers(asking, count)` → the answers list."""
    asked = asked if asked is not None else []

    def fake(path, body, **k):
        assert _is_questions(body), 'only question calls expected'
        prompt = body['messages'][0]['content']
        asked.append(prompt)
        n = prompt.count('   Question: ')
        asking = next((k for k in (3, 2) if f'independent asking {k}' in prompt), 1)
        return _text({'answers': answers(asking, n)})
    return fake


def first_asking(asked):
    """Of the prompts sent, the first asking's (T-1: the askings run on
    threads, so `asked[0]` may be the second, which lists them reversed)."""
    return next(p for p in asked if 'independent asking' not in p)


def ans(n, answer, quote='', why='because'):
    return {'n': n, 'answer': answer, 'quote': quote, 'why': why}


# ============================================================================
# yes_no: the shared machinery
# ============================================================================

class TestYesNo:
    def test_parse_answers_takes_the_fields_asked_for(self):
        text = json.dumps({'answers': [{'n': 1, 'answer': 'yes', 'quote': ' a b ', 'why': 'w'}]})
        assert yes_no.parse_answers(text, 1, ('quote', 'why')) == {
            1: {'answer': 'yes', 'quote': 'a b', 'why': 'w'}}
        with pytest.raises(ValueError, match='not the schema'):
            yes_no.parse_answers(json.dumps({'answers': [{'n': 1, 'answer': 'yes',
                                                          'why': 'w'}]}), 1, ('quote', 'why'))

    def test_answers_cover_every_question_once(self):
        with pytest.raises(ValueError, match='exactly'):
            yes_no.parse_answers(json.dumps({'answers': [{'n': 1, 'answer': 'no',
                                                          'why': ''}]}), 2)
        with pytest.raises(ValueError, match='answered twice'):
            yes_no.parse_answers(json.dumps({'answers': [
                {'n': 1, 'answer': 'no', 'why': ''}, {'n': 1, 'answer': 'no', 'why': ''}]}), 1)

    @pytest.mark.parametrize('items, match', [
        ([{'n': 2, 'answer': 'no', 'why': ''}], 'extra'),
        ([{'n': 1, 'answer': 'Yes', 'why': ''}], 'not the schema'),
        ([{'n': 1, 'answer': 'unsure', 'why': ''}], 'not the schema'),
        ([{'n': True, 'answer': 'no', 'why': ''}], 'not the schema'),
        ([{'n': '1', 'answer': 'no', 'why': ''}], 'not the schema'),
    ])
    def test_malformed_answers_are_refused(self, items, match):
        # T3: JSON `true` passed isinstance(int) and was taken as question 1
        with pytest.raises(ValueError, match=match):
            yes_no.parse_answers(json.dumps({'answers': items}), 1)

    @pytest.mark.parametrize('text', ['not json', json.dumps({'answers': {'n': 1}}),
                                      json.dumps([1, 2])])
    def test_a_reply_off_the_schema_is_refused(self, text):
        with pytest.raises(ValueError):
            yes_no.parse_answers(text, 1)

    def test_a_refusal_is_the_callers_error_with_no_retry(self):
        # T4: a refusal or API failure is not retried
        from storyforge.api import RefusalError
        calls = []

        def fake(path, body, **k):
            calls.append(1)
            raise RefusalError({'stop_reason': 'refusal', 'content': []})
        with patch('storyforge.api._api_request', side_effect=fake):
            with pytest.raises(QuestionError, match='the questions failed: '):
                questions.ask_questions(SCENE, PROSE, [Q('a')], model='m')
        # the askings run at once, so each was sent; neither was retried
        assert len(calls) == yes_no.ASKINGS

    def test_a_bad_reply_then_a_good_one_is_answered(self):
        replies = iter([_text({'answers': []}), _text({'answers': [ans(1, 'no')]}),
                        _text({'answers': [ans(1, 'no')]})])
        with patch('storyforge.api._api_request', side_effect=lambda *a, **k: next(replies)):
            r = questions.ask_questions(SCENE, PROSE, [Q('a')], model='m')
        assert r.asked == 1 and r.findings == [] and r.notes == []

    def test_agreed_and_split(self):
        a1 = {1: {'answer': 'yes'}, 2: {'answer': 'yes'}, 3: {'answer': 'no'}}
        a2 = {1: {'answer': 'yes'}, 2: {'answer': 'no'}, 3: {'answer': 'no'}}
        assert yes_no.agreed([a1, a2], 3, 'yes') == ([1], 1)
        assert yes_no.agreed([a1, a2], 3, 'no') == ([3], 1)

    def test_asking_log(self):
        assert yes_no.asking_log('/l/q.json', 1) == '/l/q.json'
        assert yes_no.asking_log('/l/q.json', 2) == '/l/q.a2.json'
        assert yes_no.asking_log('', 2) == ''

    def test_ask_raises_the_callers_error(self):
        class Mine(RuntimeError):
            pass

        def fake(path, body, **k):
            return _text({'nope': 1})
        with patch('storyforge.api._api_request', side_effect=fake):
            with pytest.raises(Mine, match='the things failed twice'):
                yes_no.ask(lambda n: 'p', 1, model='m', log_file='', tokens=100,
                           schema={}, label='l', what='the things', error=Mine)

    def test_no_questions_no_call(self):
        assert yes_no.ask(lambda n: pytest.fail('no prompt'), 0, model='m', log_file='',
                          tokens=1, schema={}, label='l', what='w', error=RuntimeError) == []

    def test_the_stage_sheet_uses_it(self):
        from storyforge import stage_sheet
        assert stage_sheet.ASKINGS == yes_no.ASKINGS == questions.ASKINGS == 2


# ============================================================================
# Which facts, about whom
# ============================================================================

class TestPresent:
    CHARS = {'mara': 'mara', 'mara vell': 'mara', 'oren': 'oren-tal', 'oren tal': 'oren-tal'}
    PLACES = {'mill': 'the-mill', 'the old mill': 'the-mill', 'harbour': 'harbour'}

    def test_at_records_through_the_registry_and_places(self):
        recs = [Record('at', 'Mara Vell', 'the mill'), Record('at', 'Oren', ''),
                Record('named', 'Lise', value='Lise'), Record('at', 'a stranger', 'the moon')]
        got = present_subjects(recs, self.CHARS, self.PLACES, location='Harbour')
        assert got == {'mara', 'oren tal', 'the mill', 'harbour', 'a stranger'}

    def test_a_name_only_recorded_is_not_present(self):
        assert present_subjects([Record('named', 'Mara', value='Mara')], self.CHARS,
                                self.PLACES) == set()

    def test_every_location_of_a_scene_counts(self):
        # CR-4: scenes.csv `location` is a `;` array
        assert present_subjects([], self.CHARS, self.PLACES,
                                location='The Old Mill; harbour') == {'the mill', 'harbour'}

    def test_a_registry_name_in_the_prose_counts(self):
        # CR-2: someone only talked about (dead, offstage, remembered) is asked about
        names = {'mara': {'mara', 'mara vell'}, 'oren tal': {'oren tal', 'oren'},
                 'the mill': {'the old mill'}}
        got = present_subjects([], self.CHARS, self.PLACES,
                               prose='She remembered Oren, long dead.', names=names)
        assert got == {'oren tal'}
        assert present_subjects([], self.CHARS, self.PLACES, prose='Orenna sang.',
                                names=names) == set()

    def test_a_name_written_surname_first_counts(self, project_dir):
        # #677: a casualty list naming Tam only as "Erdel, Tam" left his facts
        # unasked. #726's review: a place's name reversed is ordinary prose
        from storyforge.ledger import subject_names
        ref = os.path.join(project_dir, 'reference')
        with open(os.path.join(ref, 'characters.csv'), 'a') as f:
            f.write('tam-erdel|Tam Erdel||minor|\n')
        with open(os.path.join(ref, 'locations.csv'), 'a') as f:
            f.write('north-road|North Road|\n')
        names, _ = subject_names(project_dir)
        got = present_subjects([], {}, {}, prose='Roll of the missing: Erdel, Tam; aged nine; last seen at the well.',
                               names=names)
        assert got == {'tam erdel'}
        # the surname alone, the two words with no comma, a longer word, and
        # a place's words reversed around a comma are not the name
        assert present_subjects([], {}, {}, names=names,
                                prose='Erdel came. Erdel Tam stayed. Erdel, Tamsin signed. '
                                      'They took the road, north of town.') == set()

    def test_an_at_records_alias_resolves(self):
        # SF-2: "the old mill" is the-mill's alias
        assert present_subjects([Record('at', 'Oren Tal', 'The Old Mill')], self.CHARS,
                                self.PLACES) == {'oren tal', 'the mill'}


#: #746: Homer's namesakes. Two Pisanders (one told apart by his father),
#: and a patronymic two brothers share
HOMER = {'pisander 1': {'pisander', 'son of antimachus'}, 'pisander 2': {'pisander'},
         'achilles': {'achilles', 'son of peleus'},
         'agamemnon': {'agamemnon', 'son of atreus'}, 'menelaus': {'menelaus', 'son of atreus'}}


class TestNamesakes:
    """#746: a bare shared name marked every namesake present, so facts
    about the wrong man were asked (one of the question checker's four
    false fact findings on *Wrath Like Smoke*: two Dolops)."""

    def seen(self, prose='', records=(), tied=()):
        return questions.presence(list(records), {}, {}, prose=prose, names=HOMER,
                                  tied=set(tied))

    def test_a_shared_name_places_only_the_bearer_the_cast_holds(self):
        got = self.seen('Pisander fell at the ford.', tied={'pisander 2'})
        assert got.present == {'pisander 2'}
        assert got.notes == ['"pisander" in the prose names 2 people (pisander 1, pisander 2): '
                             'placed pisander 2, tied to the scene by its cast, a recent fact '
                             'or a name only they have; not placed: pisander 1']

    def test_a_shared_name_nothing_ties_places_no_one_and_says_so(self):
        got = self.seen('Pisander fell at the ford.')
        assert got.present == set()
        assert got.notes == ['"pisander" in the prose names 2 people (pisander 1, pisander 2): '
                             'none is tied to the scene by its cast, a recent fact or a name '
                             'only one has, so none is placed: pisander 1, pisander 2']

    def test_a_name_only_one_has_tells_them_apart(self):
        got = self.seen('Pisander, the son of Antimachus, begged for his life.')
        assert got.present == {'pisander 1'}
        assert any('not placed: pisander 2' in n for n in got.notes)

    def test_the_son_of_peleus_places_achilles(self):
        assert self.seen('The son of Peleus sulked by the ships.').present == {'achilles'}

    def test_a_patronymic_two_share_is_ambiguous(self):
        assert self.seen('The son of Atreus spoke.').present == set()
        assert self.seen('The son of Atreus spoke.', tied={'menelaus'}).present == {'menelaus'}
        # named outright, the other brother isn't placed by the patronymic
        got = self.seen('Agamemnon, son of Atreus, spoke.')
        assert got.present == {'agamemnon'}

    def test_an_at_record_with_a_shared_name(self):
        got = self.seen(records=[Record('at', 'Pisander', '')], tied={'pisander 1'})
        assert got.present == got.on_stage == {'pisander 1'}
        got = self.seen(records=[Record('at', 'Pisander', '')])
        assert got.present == set() and 'in the typed state' in got.notes[0]

    def test_a_name_no_one_shares_is_as_before(self):
        got = self.seen('Achilles wept.', records=[Record('at', 'Achilles', '')])
        assert got.present == got.on_stage == {'achilles'} and got.notes == []

    def test_name_index_and_named_by(self):
        from storyforge.ledger import name_index, named_by
        index = name_index(HOMER)
        assert index['pisander'] == {'pisander 1', 'pisander 2'}
        assert index['son of atreus'] == {'agamemnon', 'menelaus'}
        assert named_by('The Son of  Peleus', index) == {'achilles'}
        assert named_by('pisander-2', index) == {'pisander 2'}
        assert named_by('Hector', index) == set()

    def test_tied_subjects(self):
        rows = [row('f1', subject='pisander-1', scene='L18'),
                row('f2', subject='menelaus', scene='L3'),
                row('f3', subject='pisander-2', scene='L19', status='pending')]
        # the cast by name or id (a shared name ties neither); a binding fact
        # of the last five scenes ties its subject
        got = questions.tied_subjects(['Achilles', 'Pisander', 'agamemnon'], rows, 'L20', LONG,
                                      HOMER)
        assert got == {'achilles', 'agamemnon', 'pisander 1'}

    def test_tied_subjects_reach_back_five_scenes(self):
        # T-4: L15 is five scenes before L20, L14 six
        rows = [row('in', subject='pisander-1', scene='L15'),
                row('out', subject='pisander-2', scene='L14')]
        assert questions.tied_subjects([], rows, 'L20', LONG, HOMER) == {'pisander 1'}


REGISTRY = {'mara', 'oren tal', 'the mill'}
CHARS = {'mara': 'mara', 'mara vell': 'mara', 'oren': 'oren-tal', 'oren tal': 'oren-tal'}


class TestFactsToAsk:
    def pick(self, rows, scene='s3', present=('mara',)):
        return facts_to_ask(rows, scene, ORDER, set(present), registry=REGISTRY, chars=CHARS)

    def ask(self, rows, scene='s3', present=('mara',)):
        got = self.pick(rows, scene, present)
        return [r['id'] for r in got.facts], len(got.no_subject)

    def test_every_type_but_promise_and_what_a_typed_check_covers(self):
        # TD2: the one source is continuity.covered_fact_ids (knowledge someone
        # knows); injury and equipment rows are statements no check reads
        rows = [row('t', 'trait'), row('r', 'relationship'), row('w', 'world'),
                row('p', 'physical', category='appearance'), row('k', 'knowledge'),
                row('kk', 'knowledge', known_by='oren-tal'),
                row('tl', 'timeline'), row('pr', 'promise'),
                row('inj', 'physical', category='injury'),
                row('eq', 'physical', category='Equipment')]
        assert sorted(self.ask(rows)[0]) == ['eq', 'inj', 'k', 'p', 'r', 't', 'tl', 'w']

    def test_only_subjects_present(self):
        rows = [row('a', subject='mara'), row('b', subject='oren-tal'),
                row('c', subject='Mara')]
        assert self.ask(rows)[0] == ['a', 'c']
        assert self.pick(rows).absent == ['b']
        assert self.ask(rows, present=('mara', 'oren tal'))[0] == ['a', 'b', 'c']

    def test_a_subject_named_by_an_alias_resolves(self):
        # SF-2: a subject written as a name or alias is its registry id
        rows = [row('a', subject='Oren'), row('b', subject='Mara Vell')]
        assert self.ask(rows, present=('oren tal',))[0] == ['a']

    def test_a_subject_in_no_registry_is_asked_everywhere(self):
        # CR-1/TD1: a group or concept can never be present, so it is asked
        got = self.pick([row('g', 'world', subject='the-spirits'), row('b', subject='oren')],
                        present=())
        assert [r['id'] for r in got.facts] == ['g'] and got.unplaced == ['g']
        assert got.absent == ['b']

    def test_no_subject_is_counted_not_asked(self):
        assert self.ask([row('a', subject=''), row('b')]) == (['b'], 1)
        assert self.pick([row('a', subject='')]).no_subject == ['a']

    def test_fixed_facts_from_any_other_scene_but_the_scenes_own(self):
        rows = [row('early', scene='s1'), row('later', scene='s4'), row('own', scene='s3'),
                row('backstory', scene=''), row('gone', scene='cut-scene')]
        assert sorted(self.ask(rows)[0]) == ['backstory', 'early', 'gone', 'later']

    def test_state_facts_only_while_in_force(self):
        rows = [row('now', mutable='state', scene='s1'),
                row('ended', mutable='state', scene='s1', resolves='s2'),
                row('ends-here', mutable='state', scene='s1', resolves='s3'),
                row('not-yet', mutable='state', scene='s4')]
        assert self.ask(rows)[0] == ['ends-here', 'now']   # one scene: by id

    def test_a_timeline_state_of_another_scene_is_not_asked(self):
        # E4, 2026-11-27: name-surfaces' "The scene takes place at night in
        # Hank's kitchen" (timeline, state, never ended) stopped driving-west
        night = row('name-surfaces--the-scene-takes-place-at-night', 'timeline',
                    scene='s1', mutable='state',
                    statement="The scene takes place at night in Hank's kitchen.")
        rows = [night, row('hearing-thursday', 'timeline', scene='s1'),
                row('wound', 'physical', scene='s1', mutable='state')]
        got = self.pick(rows)
        assert sorted(r['id'] for r in got.facts) == ['hearing-thursday', 'wound']
        assert got.scene_bound == [night['id']]
        assert questions.scene_bound(night) and not questions.scene_bound(rows[1])

    def test_a_fixed_timeline_fact_of_the_scenes_own_time_is_not_asked(self):
        # E4 re-record (2026-11-27), run 2: extraction recorded waking-maren's
        # and name-surfaces' own time as `fixed` timeline facts; asked of
        # advocate, maren-runs and driving-west, "the scene" read as theirs
        tuesday = row('waking-maren--the-scene-occurs-on-a-tuesday', 'timeline',
                      statement='The scene occurs on a Tuesday at 2:47 in the morning.')
        third = row('waking-maren--this-scene-takes-place-on-the', 'timeline',
                    statement='This scene takes place on the third consecutive night Maren '
                              'has woken at 2:47, which is a Tuesday.')
        midnight = row('name-surfaces--the-scene-takes-place-at-half', 'timeline',
                       scene='s2', statement='The scene takes place at half past midnight.')
        # a dated event holds everywhere: still asked
        monday = row('eleven-days--hank-went-back-to-work-at', 'timeline',
                     statement='Hank went back to work at the junior high on Monday after '
                               'the coast trip.')
        sofia = row('advocate--the-meeting-with-sofia-takes-place', 'timeline',
                    statement='The meeting with Sofia takes place at midday.')
        got = self.pick([tuesday, third, midnight, monday, sofia])
        assert sorted(r['id'] for r in got.facts) == sorted([monday['id'], sofia['id']])
        assert got.scene_bound == [tuesday['id'], third['id'], midnight['id']]
        # a fact of another type about "the scene" is not a time
        assert not questions.scene_bound(row('w', 'world', statement='The scene is a kitchen.'))

    def test_not_binding_or_superseded(self):
        rows = [row('planned', status='planned'), row('pending', status='pending'),
                row('old'), row('new', supersedes='old'),
                row('rej', status='rejected')]
        assert self.ask(rows)[0] == ['new']

    def test_within_a_tier_by_salience_then_the_nearest_scene(self):
        # #739: physical and timeline before traits; the nearest scene first
        rows = [row('w1', 'world', scene='s1'), row('t4', scene='s4'), row('t1', scene='s1'),
                row('r2', 'relationship', scene='s2'), row('p1', 'physical', scene='s1'),
                row('tl2', 'timeline', scene='s2'), row('p2', 'physical', scene='s2')]
        assert self.ask(rows)[0] == ['p2', 'p1', 'tl2', 'r2', 'w1', 't1', 't4']


#: a longer book, for the recent-scenes tier (`questions.RECENT_SCENES`)
LONG = {f'L{n}': n for n in range(1, 21)}


class TestQuestionOrder:
    """#739: the cap of 30 kept old traits and cut recent physical facts
    (889 of 936 traits asked on *Wrath Like Smoke*, 192 of 2,246 physical
    facts): the on-stage cast's physical states first, then the last five
    scenes' facts, then the rest by salience."""

    def order(self, rows, on_stage=('mara',), present=('mara', 'oren tal'), scene='L20'):
        got = facts_to_ask(rows, scene, LONG, set(present), registry=REGISTRY, chars=CHARS,
                           on_stage=set(on_stage))
        return [r['id'] for r in got.facts]

    def test_the_on_stage_casts_physical_states_come_first(self):
        rows = [row('old-trait', 'trait', scene='L1'),
                row('recent-trait', 'trait', scene='L19'),
                row('wound', 'physical', scene='L2', mutable='state'),
                row('scar', 'physical', scene='L2'),
                row('oren-wound', 'physical', subject='oren-tal', scene='L3', mutable='state')]
        got = self.order(rows)
        assert got[0] == 'wound'
        # off stage (only named) or a fixed physical fact: not the first tier
        assert got.index('recent-trait') < got.index('oren-wound')
        assert got.index('recent-trait') < got.index('scar')

    def test_then_the_last_five_scenes_then_the_rest(self):
        rows = [row('t1', 'trait', scene='L1'), row('p3', 'physical', scene='L3'),
                row('t15', 'trait', scene='L15'), row('t16', 'trait', scene='L16'),
                row('t19', 'trait', scene='L19'), row('backstory', 'physical', scene='')]
        assert self.order(rows) == ['t19', 't16', 't15', 'p3', 'backstory', 't1']

    def test_an_on_stage_subject_before_one_only_named(self):
        rows = [row('oren-scar', 'physical', subject='oren-tal', scene='L2'),
                row('mara-trait', 'trait', scene='L1')]
        assert self.order(rows) == ['mara-trait', 'oren-scar']
        assert self.order(rows, on_stage=('mara', 'oren tal')) == ['oren-scar', 'mara-trait']

    def test_a_later_scenes_fact_is_not_recent(self):
        # a re-check of an early scene after later ones: "the last five" are before it
        rows = [row('later', 'trait', scene='L12'), row('before', 'trait', scene='L9')]
        assert self.order(rows, scene='L10') == ['before', 'later']


class TestStaleStates:
    """#739: two of the four false fact findings on *Wrath Like Smoke* were
    a mood or attire set days before and never ended in the ledger. CR-3:
    a vow or a grudge is a state trait too and still holds, so they are
    asked last, not dropped."""
    DAYS = {'s1': 1, 's2': 1, 's3': 2}

    def pick(self, rows, days=DAYS):
        return facts_to_ask(rows, 's3', ORDER, {'mara'}, registry=REGISTRY, chars=CHARS,
                            days=days)

    def test_a_state_trait_from_an_earlier_day_is_asked_last(self):
        rows = [row('mood', 'trait', scene='s1', mutable='state'),
                row('kind', 'trait', scene='s1'),
                row('backstory', 'world', scene=''),
                row('wound', 'physical', scene='s1', mutable='state')]
        got = self.pick(rows)
        assert got.stale == ['mood']
        assert [r['id'] for r in got.facts][-1] == 'mood' and len(got.facts) == 4

    def test_the_same_day_or_no_day_is_asked(self):
        rows = [row('mood', 'trait', scene='s3', mutable='state'),
                row('mood2', 'trait', scene='s2', mutable='state')]
        same_day = {'s2': 2, 's3': 2}
        assert self.pick(rows[1:], days=same_day).stale == []
        assert self.pick(rows[1:], days={'s3': 2}).stale == []
        assert self.pick(rows[1:], days={}).stale == []

    def test_an_absent_subjects_stale_trait_is_absent(self):
        got = self.pick([row('mood', 'trait', subject='oren-tal', scene='s1',
                             mutable='state')])
        assert got.absent == ['mood'] and got.stale == []

    def test_scene_days(self):
        assert questions.scene_days({'a': {'timeline_day': ' 3 '}, 'b': {'timeline_day': ''},
                                     'c': {'timeline_day': 'Day 2'}, 'd': {}}) == {'a': 3}


class TestQuestionFor:
    def test_written_by_code_from_type_subject_and_statement(self):
        q = questions.question_for(row('f', 'relationship', scene='s1',
                                       statement='Mara  is Oren\'s sister',
                                       quote='my sister'), 'Mara Vell', ORDER)
        assert q.statement == "Mara is Oren's sister" and q.code == 'REL'
        assert q.established_scene == 's1' and q.established_quote == 'my sister'
        assert 'Mara Vell' in q.text and q.text.endswith('rules out?')

    def test_a_fact_with_no_scene_of_the_book_is_the_ledgers(self):
        q = questions.question_for(row('f', scene='cut-scene', quote='q'), 'Mara', ORDER)
        assert q.established_scene == '' and q.established_quote == 'f statement'

    def test_each_type_has_its_own_question(self):
        texts = {questions.question_for(row('f', t), 'Mara').text
                 for t in questions.QUESTION_TYPES}
        assert len(texts) == len(questions.QUESTION_TYPES)

    def test_a_type_not_asked_about_is_refused(self):
        with pytest.raises(ValueError, match='promise'):
            questions.question_for(row('f', 'promise'), 'Mara')

    def test_a_code_is_never_guessed(self):
        # TD4: an unknown type used to fall back to PHY
        with pytest.raises(ValueError, match='no finding code'):
            Q('f', '').code


#: E4 run 2 (#784 recordings): the registry fact `pewter-town`'s extraction
#: disputed, and the scenes' days
CLAIRE = row('claire-renaud', 'knowledge', subject='claire-renaud', scene='missing-persons',
             statement='The captive woman is Claire Renaud, a 34-year-old ER nurse from Bay '
                       'Area Hospital in Coos Bay, reported missing nine days ago by her '
                       'sister Marie Renaud')
E4_ORDER = {'missing-persons': 0, 'pewter-town': 1}
E4_DAYS = {'missing-persons': 1, 'pewter-town': 2}


class TestElapsedCounts:
    """#796: an elapsed count in a fact runs from its own scene's day."""

    @pytest.mark.parametrize('statement, phrase', [
        (CLAIRE['statement'], 'nine days ago'),
        ('A week ago she left the coast', 'a week ago'),
        ('Claire has been missing for nine days', 'has been missing for nine days'),
        ('In the past two weeks it rained every night', 'in the past two weeks'),
        ('It is ten years since the mill burned', 'ten years since'),
        # #797's review SF-1: common phrasings
        ('Missing persons report ten days old', 'ten days old'),
        ('Claire, missing for nine days, is held in a shed', 'missing for nine days'),
        ('Claire has been dead nine days', 'has been dead nine days'),
        ('It has been 9 days since the fire', 'has been 9 days'),
        ("Hank hasn't slept in three days", "hasn't slept in three days"),
        # T-2: the other forms
        ("She's been awake for two days", "'s been awake for two days"),
        ('It is two weeks before now', 'two weeks before now'),
        ('Two years before this she left', 'two years before this'),
        ('Hank has been sober for the last three months',
         'has been sober for the last three months'),
        ('It rained over the past two weeks', 'over the past two weeks'),
        ('During the past two days she ate nothing', 'during the past two days'),
    ])
    def test_a_count_from_the_scenes_day(self, statement, phrase):
        assert questions.elapsed_count(statement) == phrase

    @pytest.mark.parametrize('statement', [
        'She came back three days later',           # counts from another event
        'The wedding was two days before the fire',
        'Claire is a 34-year-old nurse', 'Claire is 34 years old',   # an age
        'The hearing is on Thursday', 'Hank went back to work on Monday',
        'She has been a nurse since she was twenty',
        # #797's review CR-1: an ended span, or one from another event
        'He had been married for six years before she died',
        'She had been there for two days when the storm came',
        'She had been a nurse for twelve years before the fire',
        'He has been gone for two days when she arrives',
        'Hank stopped drinking three months earlier',
        'Two weeks later he has been there for three days',
        'Claire was missing for nine days',
        # a future, counted forward
        'Hank has two weeks to live', 'She has a meeting in three days',
        'She has a hearing within two weeks',
    ])
    def test_not_a_count_from_the_scenes_day(self, statement):
        assert questions.elapsed_count(statement) == ''

    def test_the_question_gives_the_days_between(self):
        """The acceptance case: "nine days ago" on day 1 is "ten days" on
        day 2, so the question says to add one day; "three days old" is
        still a contradiction, since the same note gives ten."""
        q = questions.dispute_question(
            Dispute('claire-renaud', CLAIRE['statement'],
                    'Missing persons report ten days old and filed as a woman who might '
                    'need a break.'),
            CLAIRE, 'Claire Renaud', asked_in='pewter-town', days=E4_DAYS, order=E4_ORDER)
        assert q.text.endswith(
            'The fact\'s "nine days ago" counts from missing-persons, on story day 1; this '
            'scene is on day 2, 1 day later: add 1 day before comparing a count this scene '
            'gives with it.')
        plain = questions.question_for(CLAIRE, 'Claire Renaud', E4_ORDER,
                                       asked_in='pewter-town', days=E4_DAYS)
        assert plain.text.endswith('add 1 day before comparing a count this scene gives '
                                   'with it.')

    def test_an_earlier_scene_or_the_same_day(self):
        days = {'missing-persons': 4, 'pewter-town': 2}
        q = questions.question_for(CLAIRE, 'Claire', E4_ORDER, asked_in='pewter-town',
                                   days=days)
        assert 'on day 2, 2 days earlier: take off 2 days before comparing' in q.text
        q = questions.question_for(CLAIRE, 'Claire', E4_ORDER, asked_in='pewter-town',
                                   days={'missing-persons': 2, 'pewter-town': 2})
        assert q.text.endswith('the same day, so the count holds here as it stands.')

    def test_with_a_day_unknown_which_comes_first(self):
        q = questions.dispute_question(Dispute('claire-renaud', CLAIRE['statement'], 'c'),
                                       CLAIRE, asked_in='pewter-town', days={},
                                       order=E4_ORDER)
        assert q.text.endswith('this scene comes after it, so a larger count here can agree '
                               'with it, and a smaller one can\'t.')
        q = questions.dispute_question(Dispute('claire-renaud', CLAIRE['statement'], 'c'),
                                       CLAIRE, asked_in='pewter-town')
        assert q.text.endswith('a count this scene gives may differ from it by that time.')

    def test_nothing_added_without_a_count_a_scene_or_a_scene_asked(self):
        bare = questions.question_for(CLAIRE, 'Claire', E4_ORDER).text
        assert 'counts from' not in bare
        for r in (row('f', statement='Claire is a nurse', scene='missing-persons'),
                  {**CLAIRE, 'scene_id': ''}, {**CLAIRE, 'scene_id': 'cut-scene'}):
            q = questions.question_for(r, 'Claire', E4_ORDER, asked_in='pewter-town',
                                       days=E4_DAYS)
            assert 'counts from' not in q.text

    def test_selection_leaves_one_out_only_when_a_day_is_unknown(self):
        got = facts_to_ask([CLAIRE], 'pewter-town', E4_ORDER, {'claire renaud'},
                           registry=set(), days=E4_DAYS)
        assert [r['id'] for r in got.facts] == ['claire-renaud'] and got.relative == []
        got = facts_to_ask([CLAIRE], 'pewter-town', E4_ORDER, {'claire renaud'},
                           registry=set(), days={'missing-persons': 1})
        assert got.facts == [] and got.relative == ['claire-renaud']
        # a fact from no scene of the book has no day to count from: asked
        got = facts_to_ask([{**CLAIRE, 'scene_id': ''}], 'pewter-town', E4_ORDER,
                           {'claire renaud'}, registry=set())
        assert [r['id'] for r in got.facts] == ['claire-renaud']

    def test_its_own_scenes_day_unknown_is_left_out(self):
        # T-3: the fact's scene has no day, the asked scene has one
        got = facts_to_ask([CLAIRE], 'pewter-town', E4_ORDER, {'claire renaud'},
                           registry=set(), days={'pewter-town': 2})
        assert got.facts == [] and got.relative == ['claire-renaud']
        q = questions.question_for(CLAIRE, 'Claire', E4_ORDER, asked_in='pewter-town',
                                   days={'pewter-town': 2})
        assert 'the days between them aren\'t known' in q.text

    def test_absent_or_no_subject_is_said_as_such_not_as_a_day_unknown(self):
        # SF-3/CR-2: relative was filled before the presence filter
        rows = [CLAIRE, {**CLAIRE, 'id': 'nobody', 'subject': ''}]
        got = facts_to_ask(rows, 'pewter-town', E4_ORDER, set(),
                           registry={'claire renaud'}, days={})
        assert got.relative == [] and got.absent == ['claire-renaud']
        assert got.no_subject == ['nobody']
        # can't be placed (in no registry) and the day unknown: left out, not unplaced
        got = facts_to_ask([CLAIRE], 'pewter-town', E4_ORDER, set(), registry=set(), days={})
        assert got.relative == ['claire-renaud'] and got.unplaced == []

    def test_a_scenes_own_time_with_a_count_is_only_scene_bound(self):
        # T-3: never also relative
        own = row('own', 'timeline', subject='claire-renaud', scene='missing-persons',
                  statement='The scene takes place nine days after Claire was reported, '
                            'two days ago')
        got = facts_to_ask([own], 'pewter-town', E4_ORDER, {'claire renaud'},
                           registry=set(), days={})
        assert got.scene_bound == ['own'] and got.relative == []


# ============================================================================
# Asking
# ============================================================================

PROSE = 'Mara slammed the door on her brother. Oren laughed at the mill wheel.'


def Q(fid, type_='trait', dispute=None):
    return Question(fid, type_, 'Mara', f'{fid} holds', 's1', f'{fid} words',
                    'Does this scene rule it out?', dispute=dispute)


class TestAskQuestions:
    def _ask(self, qs, answers, **kw):
        asked = []
        with patch('storyforge.api._api_request', side_effect=_answering(answers, asked)):
            r = questions.ask_questions(SCENE, PROSE, qs, model='m', **kw)
        return r, asked

    def test_two_yeses_and_a_verified_quote_make_a_finding(self):
        r, asked = self._ask([Q('gentle'), Q('kin', 'relationship')], lambda a, n: [
            ans(1, 'yes', 'slammed the door on her brother', 'She is rough.'),
            ans(2, 'no')])
        assert len(asked) == 2 and r.asked == 2
        assert len(r.findings) == 1
        f = r.findings[0]
        assert (f.code, f.kind, f.fact_id, f.scene_quote) == (
            'TRT', 'contradiction', 'gentle', 'slammed the door on her brother')
        assert f.established_scene == 's1' and f.established_quote == 'gentle words'
        assert '(question, asked 2 times)' in f.explanation and 'She is rough.' in f.explanation
        assert r.notes == []

    def test_a_split_and_then_no_is_not_a_finding(self):
        r, asked = self._ask([Q('gentle')], lambda a, n: [
            ans(1, 'yes' if a == 1 else 'no', 'slammed the door')])
        assert r.findings == [] and len(asked) == 3
        assert r.notes == ['1 question(s) got split answers and were asked a third time: '
                           '0 found (two yeses of three, the quote in the scene): gentle']

    def test_a_split_and_then_yes_is_a_finding(self):
        """Three of the question set's 17 cases were split answers, which
        the two-yes rule threw away: the third asking breaks a split, two
        yeses of three."""
        r, asked = self._ask([Q('gentle'), Q('kin', 'relationship')], lambda a, n: [
            ans(k, 'yes' if a != 2 else 'no', 'slammed the door' if a != 2 else '')
            for k in range(1, n + 1)])
        assert len(asked) == 3 and asked[2].count('   Question: ') == 2
        assert 'independent asking 3' in asked[2]
        assert [f.fact_id for f in r.findings] == ['gentle', 'kin'] and r.tie_found == 2
        assert '(question, asked 3 times, split, then yes)' in r.findings[0].explanation

    def test_only_the_split_questions_are_asked_again(self):
        r, asked = self._ask([Q('gentle'), Q('kin', 'relationship')], lambda a, n: (
            [ans(1, 'no'), ans(2, 'yes' if a == 1 else 'no', 'Oren laughed')] if n == 2
            else [ans(1, 'no')]))
        assert len(asked) == 3 and asked[2].count('   Question: ') == 1
        assert 'kin' not in [f.fact_id for f in r.findings]

    def test_no_split_no_third_asking(self):
        _, asked = self._ask([Q('gentle')], lambda a, n: [ans(1, 'no')])
        assert len(asked) == 2

    def test_two_yeses_with_no_quote_in_the_scene_are_noted(self):
        r, _ = self._ask([Q('gentle')], lambda a, n: [ans(1, 'yes', 'she struck him')])
        assert r.findings == []
        assert r.notes == ['1 question(s) answered yes twice with no quote in the scene: not '
                           'findings']

    def test_the_second_askings_quote_when_the_first_isnt_in_the_scene(self):
        # T5: with the reason of the asking whose quote verified
        r, _ = self._ask([Q('gentle')], lambda a, n: [
            ans(1, 'yes', 'not there' if a == 1 else 'Oren laughed',
                'first why' if a == 1 else 'second why')])
        assert [f.scene_quote for f in r.findings] == ['Oren laughed']
        assert 'second why' in r.findings[0].explanation
        assert 'first why' not in r.findings[0].explanation

    def test_the_second_asking_reverses_and_says_so(self):
        _, asked = self._ask([Q('first'), Q('second')],
                             lambda a, n: [ans(i, 'no') for i in range(1, n + 1)])
        one = first_asking(asked)
        two = next(p for p in asked if 'independent asking 2' in p)
        assert one.index('first holds') < one.index('second holds')
        assert two.index('second holds') < two.index('first holds')
        assert 'independent asking 2' in two and 'independent asking' not in one
        assert 'Established in s1: "first holds"' in one
        assert 'Its words there: "first words"' in one

    def test_past_the_cap_is_noted(self, monkeypatch):
        monkeypatch.setattr(questions, 'MAX_QUESTIONS', 1)
        r, asked = self._ask([Q('a'), Q('b'), Q('c')], lambda a, n: [ans(1, 'no')])
        assert r.asked == 1 and asked[0].count('   Question: ') == 1
        # SF-7: the skipped facts are named
        assert r.notes == ['2 question(s) past the 1 a scene gets: not asked: b, c']

    def test_questions_past_a_batch_are_a_second_call(self, tmp_path, monkeypatch):
        """#739: a cap above `BATCH` is asked in more than one call."""
        monkeypatch.setattr(questions, 'MAX_QUESTIONS', 2 * questions.BATCH)
        qs = [Q(f'f{i}') for i in range(questions.BATCH + 2)]
        log = str(tmp_path / 'q.json')
        r, asked = self._ask(qs, lambda a, n: [ans(k, 'no') for k in range(1, n + 1)],
                             log_file=log)
        assert sorted(p.count('   Question: ') for p in asked) == [2, 2, 30, 30]
        assert r.asked == len(qs) and r.asked_fact_ids == [q.fact_id for q in qs]
        for name in ('q.json', 'q.a2.json', 'q-b2.json', 'q-b2.a2.json'):
            assert os.path.isfile(tmp_path / name)

    def test_each_batch_rules_its_own_findings_and_notes(self, monkeypatch):
        monkeypatch.setattr(questions, 'MAX_QUESTIONS', 2 * questions.BATCH)
        qs = [Q(f'f{i}') for i in range(questions.BATCH + 1)]
        # the last question (alone in batch 2) is yes twice with no quote;
        # the first is a finding
        r, _ = self._ask(qs, lambda a, n: (
            [ans(1, 'yes', 'not in the scene')] if n == 1
            else [ans(1, 'yes', 'Oren laughed')] + [ans(k, 'no') for k in range(2, n + 1)]))
        assert [f.fact_id for f in r.findings] == ['f0'] and r.misquoted == 1
        assert r.notes == ['batch 2 of 2: 1 question(s) answered yes twice with no quote in '
                           'the scene: not findings']

    def test_a_failed_batch_fails_the_check(self, monkeypatch):
        """T-2: a bad reply twice in batch 2 is a QuestionError, as in batch 1."""
        monkeypatch.setattr(questions, 'MAX_QUESTIONS', 2 * questions.BATCH)
        qs = [Q(f'f{i}') for i in range(questions.BATCH + 1)]

        def fake(path, body, **k):
            n = body['messages'][0]['content'].count('   Question: ')
            return _text({'answers': [] if n == 1 else [ans(i, 'no') for i in range(1, n + 1)]})
        with patch('storyforge.api._api_request', side_effect=fake):
            with pytest.raises(QuestionError, match='failed twice'):
                questions.ask_questions(SCENE, PROSE, qs, model='m')

    def test_a_split_in_batch_two_is_asked_a_third_time_beside_its_log(self, tmp_path,
                                                                        monkeypatch):
        """T-3: batch 2's third asking logs at -b2.a3, and its note says so."""
        monkeypatch.setattr(questions, 'MAX_QUESTIONS', 2 * questions.BATCH)
        qs = [Q(f'f{i}') for i in range(questions.BATCH + 1)]
        log = str(tmp_path / 'q.json')
        r, asked = self._ask(qs, lambda a, n: (
            [ans(k, 'no') for k in range(1, n + 1)] if n == questions.BATCH
            else [ans(1, 'yes' if a == 1 else 'no', 'Oren laughed')]), log_file=log)
        assert len(asked) == 5 and r.split == 1
        assert os.path.isfile(tmp_path / 'q-b2.a3.json')
        assert not os.path.isfile(tmp_path / 'q.a3.json')
        assert r.notes[0].startswith('batch 2 of 2: 1 question(s) got split answers')
        assert r.notes[0].endswith(': f30')

    def test_batch_log(self):
        assert questions.batch_log('/l/q.json', 1) == '/l/q.json'
        assert questions.batch_log('/l/q.json', 2) == '/l/q-b2.json'
        assert questions.batch_log('', 2) == ''

    def test_a_bad_reply_twice_is_a_question_error(self):
        def fake(path, body, **k):
            return _text({'answers': []})
        with patch('storyforge.api._api_request', side_effect=fake):
            with pytest.raises(QuestionError, match='the questions failed twice'):
                questions.ask_questions(SCENE, PROSE, [Q('a')], model='m')

    def test_a_later_asking_logs_beside_the_first(self, tmp_path):
        log = str(tmp_path / 'q.json')
        self._ask([Q('a')], lambda a, n: [ans(1, 'no')], log_file=log)
        assert os.path.isfile(log) and os.path.isfile(str(tmp_path / 'q.a2.json'))

    def test_the_third_asking_logs_beside_them(self, tmp_path):
        """#714 review T-5: written to the first asking's log, it would
        overwrite it."""
        log = str(tmp_path / 'q.json')
        self._ask([Q('a')], lambda a, n: [ans(1, 'yes' if a == 1 else 'no', 'Oren laughed')],
                  log_file=log)
        assert os.path.isfile(str(tmp_path / 'q.a3.json'))
        assert 'independent asking' not in open(log, encoding='utf-8').read()


def _by_fact(answer):
    """A fake API answering each question by its fact (`Q`'s "<fid> holds"):
    `answer(asking, fid)` -> (answer, quote)."""
    import re
    asked = []

    def fake(path, body, **k):
        prompt = body['messages'][0]['content']
        asked.append(prompt)
        a = next((k for k in (3, 2) if f'independent asking {k}' in prompt), 1)
        out = []
        for n, fid in re.findall(r'(\d+)\. Established in s1: "(\w+) holds"', prompt):
            yes_no_, quote = answer(a, fid)
            out.append(ans(int(n), yes_no_, quote, f'{fid} asking {a}'))
        return _text({'answers': out})
    return fake, asked


class TestTieBreak:
    """#714's review: the third asking's numbering, quotes, failures."""

    def _ask(self, qs, answer, **kw):
        fake, asked = _by_fact(answer)
        with patch('storyforge.api._api_request', side_effect=fake):
            return questions.ask_questions(SCENE, PROSE, qs, model='m', **kw), asked

    def test_each_third_answer_lands_on_its_own_question(self):
        """T-3: two yeses, split then no, two noes, split then yes."""
        plan = {'a': ['yes', 'yes'], 'b': ['yes', 'no', 'no'], 'c': ['no', 'no'],
                'd': ['no', 'yes', 'yes']}
        r, asked = self._ask([Q('a'), Q('b'), Q('c'), Q('d')], lambda a, f: (
            plan[f][a - 1], 'Oren laughed' if plan[f][a - 1] == 'yes' else ''))
        assert len(asked) == 3
        assert 'b holds' in asked[2] and 'd holds' in asked[2]
        assert 'a holds' not in asked[2] and 'c holds' not in asked[2]
        assert [f.fact_id for f in r.findings] == ['a', 'd']
        assert '(question, asked 2 times)' in r.findings[0].explanation
        assert '(question, asked 3 times, split, then yes)' in r.findings[1].explanation
        assert (r.split, r.tie_found) == (2, 1)
        assert r.notes[0].endswith(': b, d')

    def test_the_third_quote_when_the_first_isnt_in_the_scene(self):
        """T-2: and never the quote of the asking that said no."""
        r, _ = self._ask([Q('a')], lambda a, f: {
            1: ('yes', 'not in the scene'), 2: ('no', 'Mara slammed the door'),
            3: ('yes', 'Oren laughed')}[a])
        assert r.findings[0].scene_quote == 'Oren laughed'
        assert 'a asking 3' in r.findings[0].explanation

    def test_split_then_yes_with_no_quote_is_misquoted_not_found(self):
        """T-6 / SF-1: the note said "1 found" for a finding that wasn't."""
        r, _ = self._ask([Q('a')], lambda a, f: (
            ('no', '') if a == 2 else ('yes', 'not in the scene')))
        assert r.findings == [] and (r.tie_found, r.misquoted) == (0, 1)
        assert '0 found' in r.notes[0]

    def test_a_third_asking_that_fails_says_which_questions(self):
        """T-4 / SF-5."""
        calls = iter([_text({'answers': [ans(1, 'yes', 'Oren laughed')]}),
                      _text({'answers': [ans(1, 'no')]}),
                      _text({'answers': []}), _text({'answers': []})])
        with patch('storyforge.api._api_request', side_effect=lambda *a, **k: next(calls)):
            with pytest.raises(QuestionError, match=r'third asking of the split questions '
                                                    r'\(a\), after the first two answered '
                                                    r'failed twice'):
                questions.ask_questions(SCENE, PROSE, [Q('a')], model='m')

    def test_a_dispute_split_then_no_is_named(self):
        """SF-2: an unruled dispute two of three askings would clear."""
        d = Dispute('reg-fact', 'Mara is gentle', 'Mara slammed the door')
        q = questions.dispute_question(d, row('reg-fact', 'trait', quote='kind words'), 'Mara')
        with patch('storyforge.api._api_request', side_effect=_answering(
                lambda a, n: [ans(1, 'yes' if a == 1 else 'no', 'Mara slammed the door')])):
            r = questions.ask_questions(SCENE, PROSE, [q], model='m')
        assert r.unruled == [d]
        assert any('1 dispute(s) split, then no on the third asking, left unruled' in n
                   and n.endswith('reg-fact') for n in r.notes)

    def test_disputes_cleared_and_unruled_side_by_side(self):
        """T-7: a first-two no clears; a split never does."""
        d1 = Dispute('reg-a', 'Mara is gentle', 'x')
        d2 = Dispute('reg-b', 'Oren is loud', 'y')
        q1 = questions.dispute_question(d1, row('reg-a', 'trait', quote='kind'), 'Mara')
        q2 = questions.dispute_question(d2, row('reg-b', 'trait', quote='loud'), 'Oren')

        def answers(a, n):
            if n == 1:   # the third asking: only reg-b, split
                return [ans(1, 'no')]
            return [ans(1, 'no'), ans(2, 'yes' if a == 1 else 'no', 'Oren laughed')]
        with patch('storyforge.api._api_request', side_effect=_answering(answers)):
            r = questions.ask_questions(SCENE, PROSE, [q1, q2], model='m')
        assert r.cleared == [d1] and r.unruled == [d2]

    def test_a_dispute_split_then_yes_with_no_quote_is_unruled(self):
        d = Dispute('reg-fact', 'Mara is gentle', 'x')
        q = questions.dispute_question(d, row('reg-fact', 'trait', quote='kind'), 'Mara')
        with patch('storyforge.api._api_request', side_effect=_answering(
                lambda a, n: [ans(1, 'no' if a == 2 else 'yes', 'not in the scene')])):
            r = questions.ask_questions(SCENE, PROSE, [q], model='m')
        assert r.unruled == [d] and r.findings == [] and r.misquoted == 1


class TestEndingQuestion:
    """#734's re-review (SF-1): an ending is its own question. Yes means the
    scene shows the state ending; it is never a finding, and only two yeses
    of the first two askings with a quote in the scene record it."""

    def _q(self):
        d = Dispute('wound', 'Mara is wounded', 'Mara slammed the door on her brother')
        return d, questions.ending_question(d, row('wound', 'physical', quote='cut'), 'Mara')

    def _ask(self, q, answers):
        with patch('storyforge.api._api_request', side_effect=_answering(answers)):
            return questions.ask_questions(SCENE, PROSE, [q], model='m')

    def test_it_asks_whether_the_scene_shows_it_ending(self):
        _, q = self._q()
        assert 'clearly show this state ending' in q.text
        assert q.ending is not None and q.dispute is None

    def test_two_yeses_with_a_quote_record_it_and_make_no_finding(self):
        d, q = self._q()
        r = self._ask(q, lambda a, n: [ans(1, 'yes', 'Mara slammed the door')])
        assert r.ended == [d] and r.findings == [] and r.cleared == [] and r.unruled == []

    def test_two_noes_record_nothing_and_make_no_finding(self):
        """A false end on an unrelated fact: the scene doesn't show it."""
        _, q = self._q()
        r = self._ask(q, lambda a, n: [ans(1, 'no')])
        assert r.ended == [] and r.findings == [] and r.unruled == []

    def test_a_yes_with_no_quote_in_the_scene_records_nothing(self):
        _, q = self._q()
        r = self._ask(q, lambda a, n: [ans(1, 'yes', 'not in the scene')])
        assert r.ended == [] and r.findings == []

    def test_a_split_records_nothing(self):
        _, q = self._q()
        r = self._ask(q, lambda a, n: [ans(1, 'no' if a == 2 else 'yes',
                                           'Mara slammed the door')])
        assert r.ended == [] and r.findings == []

    def test_an_ending_in_a_later_batch_is_recorded(self, monkeypatch):
        """#754's merge with #756: batches merge `ended` like the rest."""
        monkeypatch.setattr(questions, 'MAX_QUESTIONS', 2 * questions.BATCH)
        d, q = self._q()
        qs = [Q(f'f{i}') for i in range(questions.BATCH)] + [q]
        r = self._ask_many(qs, lambda a, n: (
            [ans(1, 'yes', 'Mara slammed the door')] if n == 1
            else [ans(k, 'no') for k in range(1, n + 1)]))
        assert r.ended == [d] and r.findings == []

    def _ask_many(self, qs, answers):
        with patch('storyforge.api._api_request', side_effect=_answering(answers)):
            return questions.ask_questions(SCENE, PROSE, qs, model='m')

    def test_endings_are_asked_with_the_disputes_first(self, project_dir):
        """#754's merge with #756: an ending decides whether an end is
        recorded, so it sits ahead of the brief's entering items and the
        facts, where the cap can't cut it."""
        from storyforge.elaborate import _read_csv, _write_csv
        path = os.path.join(project_dir, 'reference', 'scene-briefs.csv')
        briefs = _read_csv(path)
        for b in briefs:
            if b['id'] == SCENE:
                b['physical_state_in'] = 'Tessa wears a borrowed coat'
        _write_csv(path, briefs, list(briefs[0].keys()))
        rows = _add_rows(project_dir, TESSA_KIND,
                         {**TESSA_KIND, 'id': 'tessa-limps', 'type': 'physical',
                          'mutable': 'state', 'statement': 'Tessa limps'})
        end = Dispute('tessa-limps', 'Tessa limps', 'Tessa mocked Dorren')
        asked = []
        with patch('storyforge.api._api_request', side_effect=_answering(
                lambda a, n: [ans(i, 'no') for i in range(1, n + 1)], asked)):
            questions.check_questions(project_dir, SCENE, prose=TESSA_PROSE, rows=rows,
                                      records=[Record('at', 'Tessa', '')], endings=[end],
                                      model='m', promises=False)
        one = first_asking(asked)
        assert one.index('clearly show this state ending') \
            < one.index('Tessa wears a borrowed coat') \
            < one.index('Tessa is never cruel to Dorren')


class TestPrompt:
    def test_the_answering_rules(self):
        """T-9: the rules the 2026-11-16 recall rests on."""
        p = questions.PROMPT
        assert 'When in doubt' not in p
        assert "Dialogue and a character's memory count as the book's word" in p
        assert 'Check every clause' in p
        p.format(scene_id='s', prose='p', questions='q')   # renders


class TestDisputes:
    D = Dispute('reg-fact', 'Mara is gentle', 'Mara slammed the door')

    def _ask(self, answers, d=None):
        q = questions.dispute_question(d or self.D,
                                       row('reg-fact', 'trait', quote='kind words'), 'Mara')
        with patch('storyforge.api._api_request', side_effect=_answering(answers)):
            return questions.ask_questions(SCENE, PROSE, [q], model='m')

    def test_the_question_names_the_claim(self):
        q = questions.dispute_question(self.D, row('reg-fact'))
        assert '"Mara slammed the door"' in q.text and q.dispute is self.D

    def test_the_doubt_goes_to_yes(self):
        # T1: a dispute's doubt goes to yes, so a doubtful one isn't cleared
        # where the open checker would have left it unruled
        q = questions.dispute_question(self.D, row('reg-fact'))
        assert "if you can't tell, answer `yes`" in q.text

    def test_a_dispute_with_no_claim_is_still_ruled(self):
        # SF-4: an empty claim used to make the dispute vanish
        d = Dispute('reg-fact', 'Mara is gentle', '')
        r = self._ask(lambda a, n: [ans(1, 'yes' if a == 1 else 'no', 'Mara slammed')], d)
        assert r.unruled == [d]   # split, then no on the third asking
        r = self._ask(lambda a, n: [ans(1, 'no')], d)
        assert r.cleared == [d]

    def test_two_yeses_are_a_contradiction(self):
        r = self._ask(lambda a, n: [ans(1, 'yes', 'Mara slammed the door')])
        assert [f.fact_id for f in r.findings] == ['reg-fact']
        assert r.cleared == [] and r.unruled == []

    def test_two_noes_clear_it(self):
        r = self._ask(lambda a, n: [ans(1, 'no')])
        assert r.cleared == [self.D] and r.unruled == [] and r.findings == []

    def test_a_split_then_yes_rules_it_a_contradiction(self):
        r = self._ask(lambda a, n: [ans(1, 'no' if a == 2 else 'yes', 'Mara slammed the door')])
        assert [f.fact_id for f in r.findings] == ['reg-fact'] and r.unruled == []

    @pytest.mark.parametrize('answers', [
        # split, and the third asking says no: a third no never clears one
        lambda a, n: [ans(1, 'yes' if a == 1 else 'no', 'Mara slammed the door')],
        lambda a, n: [ans(1, 'yes', 'not in the scene')]])
    def test_anything_else_leaves_it_unruled(self, answers):
        r = self._ask(answers)
        assert r.unruled == [self.D] and r.cleared == [] and r.findings == []

    def test_a_dispute_past_the_cap_is_unruled(self, monkeypatch):
        monkeypatch.setattr(questions, 'MAX_QUESTIONS', 1)
        q = questions.dispute_question(self.D, row('reg-fact'))
        with patch('storyforge.api._api_request',
                   side_effect=_answering(lambda a, n: [ans(1, 'no')])):
            r = questions.ask_questions(SCENE, PROSE, [Q('a'), q], model='m')
        assert r.unruled == [self.D]


# ============================================================================
# The brief's promises
# ============================================================================

def _brief(**kw):
    from storyforge.checker import Brief
    return Brief(**kw)


ITEM = 'must: Mara slams the door'
P_ITEM = questions.Promise('item', 'key_actions', 'key_actions', ITEM, 'Mara slams the door')
P_PLAIN = questions.Promise('item', 'outcome', 'outcome', 'Oren laughs', 'Oren laughs')
P_FACT = questions.Promise('promised', 'k1', '', 'Oren laughs at the mill',
                           'Oren laughs at the mill')
P_PLAN = questions.Promise('planned', 'p1', '', 'Mara has a brother', 'Mara has a brother')


class TestPromises:
    def test_from_the_brief(self):
        got = questions.promises_for(_brief(
            items={'key_actions': [ITEM, 'must:'], 'outcome': ['Oren laughs']},
            promised={'k1': 'Oren laughs at the mill'}, planned={'p1': 'Mara has a brother'}))
        assert got == [P_ITEM, P_PLAIN, P_FACT, P_PLAN]
        assert got[0].must and not got[1].must and not got[2].must

    def test_a_fact_an_earlier_scene_established_is_not_asked(self):
        """#740: "Agamemnon's heralds took Briseis" set up two scenes back and
        listed in a later brief was asked as the later scene's to establish:
        no/no, a broken promise, and a fix that wrote real errors."""
        left_out = []
        got = questions.promises_for(
            _brief(promised={'k1': 'Oren laughs at the mill', 'k2': 'Mara is wounded'}),
            entering={'k2': 'set in s1, still in force'},
            fields={'k1': 'knowledge_out', 'k2': 'physical_state_out'}, left_out=left_out)
        # CR-1: the brief field a promise came from is recorded
        assert got == [questions.Promise('promised', 'k1', 'knowledge_out',
                                         'Oren laughs at the mill', 'Oren laughs at the mill')]
        assert left_out == ['physical_state_out k2 (set in s1, still in force)']

    @pytest.mark.parametrize('outcome', ['yes', 'No.', ' YES ', 'must: yes'])
    def test_an_outcome_that_is_only_an_answer_is_not_asked(self, outcome):
        left_out = []
        got = questions.promises_for(_brief(items={'outcome': [outcome],
                                                   'key_actions': ['yes']}),
                                     left_out=left_out)
        # only the outcome field: a key action "yes" is still the author's words
        assert [p.field for p in got] == ['key_actions']
        assert len(left_out) == 1 and left_out[0].startswith('outcome: "')
        assert 'names no event' in left_out[0]

    @pytest.mark.parametrize('outcome', ['no-and', 'yes, but she pays for it', 'Nobody wins'])
    def test_an_outcome_with_words_is_asked(self, outcome):
        got = questions.promises_for(_brief(items={'outcome': [outcome]}))
        assert [p.text for p in got] == [outcome]

    def test_held_entering_only_earlier_physical_facts_in_force(self):
        P = 'physical'
        rows = [row('a', P, scene='s1'), row('b', P, scene='s3'), row('c', P, scene='s4'),
                row('d', P, scene=''), row('e', P, scene='cut-scene'),
                # CR-1: knowledge_out set earlier may be learned here: a promise
                row('k', 'knowledge', scene='s1'),
                # CR-2/SF-1: ended or superseded before the scene: the brief
                # brings it back, so it stays a promise
                row('ended', P, scene='s1', mutable='state', resolves='s2'),
                row('old', P, scene='s1'), row('new', P, scene='s2', supersedes='old'),
                row('wound', P, scene='s2', mutable='state'),
                row('nobody', P, scene='s1', subject=''),
                row('oren', P, scene='s1', subject='oren-tal')]
        got = questions.held_entering(rows, [r['id'] for r in rows], 's3', ORDER, {'mara'},
                                      chars=CHARS)
        assert sorted(got) == ['a', 'new', 'nobody', 'oren', 'wound']
        assert got['a'].endswith('asked as a fact instead')
        assert got['nobody'].endswith('it has no subject, so it is not checked')
        assert got['oren'].endswith('its subject isn\'t in the scene, so it is not checked')
        assert questions.held_entering(rows, ['a'], 'not-a-scene', ORDER) == {}

    def test_promised_fields(self):
        rows = [row('p', 'physical'), row('k', 'knowledge'), row('t', 'trait')]
        assert questions.promised_fields(rows, ['p', 'k', 't']) == {
            'p': 'physical_state_out', 'k': 'knowledge_out'}

    def _ask(self, promises, answers):
        asked = []
        with patch('storyforge.api._api_request', side_effect=_answering(answers, asked)):
            r = questions.ask_promises(SCENE, PROSE, promises, model='m')
        return r, asked

    def test_the_prompt_shows_the_beat_without_its_marker(self):
        _, asked = self._ask([P_ITEM], lambda a, n: [ans(1, 'no')])
        assert 'delivers what its brief planned' in asked[0]
        assert "The brief's key_actions: \"Mara slams the door\"" in asked[0]
        assert 'must:' not in asked[0]

    def test_a_promised_fact_is_asked_of_its_substance_not_its_wording(self):
        """#795: E4 run 2's `bench` (#784 recordings) was found not to set up
        a fact the ledger sets up there (`gate.SET_UP_HERE`, blocking)
        because it never said "explicitly"; the question now says such
        words are the planner's emphasis."""
        bench = questions.Promise(
            'promised', 'partnership-explicitly-personal-and-operational', 'knowledge_out',
            'Maren and Hank have exchanged numbers and made physical contact without pulling '
            'away; the partnership is now explicitly personal as well as operational',
            'Maren and Hank have exchanged numbers and made physical contact without pulling '
            'away; the partnership is now explicitly personal as well as operational')
        prompt = questions.build_promise_prompt('bench', 'Neither of them let go.',
                                                [bench, P_ITEM, P_PLAN])
        block = prompt.split('1. ', 1)[1].split('\n\n2. ')[0]
        assert block.startswith('The brief has the scene establish: "Maren and Hank')
        assert block.endswith('Does this scene establish it? ' + questions.SUBSTANCE)
        assert '"explicitly"' in questions.SUBSTANCE and 'not the wording' in questions.SUBSTANCE
        # only the promised fact's question: a brief item and a planned fact
        # are not set up here, and are asked as before
        assert prompt.count(questions.SUBSTANCE) == 1

    def test_two_noes_break_a_promise(self):
        r, _ = self._ask([P_ITEM, P_FACT, P_PLAN],
                         lambda a, n: [ans(i, 'no', why='left out') for i in range(1, n + 1)])
        assert [(f.kind, f.code, f.fact_id, f.established_quote) for f in r.findings] == [
            ('broken-promise', 'PRM', 'key_actions', ITEM),
            ('broken-promise', 'PRM', 'k1', 'Oren laughs at the mill')]
        assert 'left out' in r.findings[0].explanation
        # a planned fact not established is a departure, never an error (#568)
        assert [f.fact_id for f in r.plan_departures] == ['p1']
        assert r.promises_asked == 3 and r.unverified == []

    def test_delivered_fills_a_promised_facts_quote(self):
        r, _ = self._ask([P_ITEM, P_FACT, P_PLAN], lambda a, n: [
            ans(1, 'yes', 'Mara slammed the door'),
            ans(2, 'yes', 'Oren laughed at the mill wheel'),
            ans(3, 'yes', 'her brother')])
        assert r.findings == [] and r.unverified == []
        assert r.kept == [('k1', 'Oren laughed at the mill wheel')]
        assert r.kept_unverified == [('p1', 'her brother', 'fewer than 4 words')]

    def test_a_must_beat_in_doubt_blocks_and_another_is_a_note(self):
        r, _ = self._ask([P_ITEM, P_PLAIN], lambda a, n: [
            ans(1, 'yes' if a == 1 else 'no', 'Mara slammed the door'),
            ans(2, 'yes' if a == 1 else 'no', 'Oren laughed')])
        assert [(f.fact_id, f.problem) for f in r.unverified] == [
            ('key_actions', 'split answers')]
        assert r.findings == [] and r.promise_split == 2 and r.split == 0
        assert any('2 brief promise(s) neither delivered nor broken' in n for n in r.notes)

    def test_a_must_beat_delivered_with_no_quote_in_the_scene_blocks(self):
        r, _ = self._ask([P_ITEM], lambda a, n: [ans(1, 'yes', 'she burned it')])
        assert [f.problem for f in r.unverified] == ['yes twice, with no quote in the scene']
        assert r.misquoted == 1

    def test_past_the_cap_is_named_and_a_must_beat_blocks(self, monkeypatch):
        monkeypatch.setattr(questions, 'MAX_PROMISES', 1)
        r, _ = self._ask([P_PLAIN, P_ITEM], lambda a, n: [ans(1, 'yes', 'Oren laughed')])
        assert any('past the 1' in n and 'Mara slams the door' in n for n in r.notes)
        assert [f.problem for f in r.unverified] == ['past the cap: not asked']


# ============================================================================
# The check on a project
# ============================================================================

def _add_rows(project_dir, *rows):
    from storyforge import ledger
    have = ledger.load(project_dir)
    for r in rows:
        have.append({**{c: '' for c in ledger.COLUMNS}, 'origin': 'prose', **r})
    ledger.write_ledger(ledger.ledger_path(project_dir), have)
    return have


TESSA_KIND = {'id': 'tessa-kind', 'scene_id': 'act1-sc01', 'type': 'trait',
              'subject': 'tessa-merrin', 'statement': 'Tessa is never cruel to Dorren',
              'status': 'binding', 'mutable': 'fixed'}
KAEL_SHY = {'id': 'kael-shy', 'scene_id': 'act1-sc01', 'type': 'trait',
            'subject': 'kael-maren', 'statement': 'Kael avoids crowds', 'status': 'binding',
            'mutable': 'fixed'}
STUDY_DARK = {'id': 'study-dark', 'scene_id': 'act1-sc01', 'type': 'world',
              'subject': 'private-study', 'statement': 'The study has no window',
              'status': 'binding', 'mutable': 'fixed'}
TESSA_PROSE = 'Tessa mocked Dorren until he left the study.'


class TestCheckQuestions:
    def test_asks_about_who_is_there_and_the_place(self, project_dir):
        rows = _add_rows(project_dir, TESSA_KIND, KAEL_SHY, STUDY_DARK)
        asked = []
        with patch('storyforge.api._api_request', side_effect=_answering(
                lambda a, n: [ans(1, 'yes', 'Tessa mocked Dorren', 'Cruel.')]
                + [ans(i, 'no') for i in range(2, n + 1)], asked)):
            r = questions.check_questions(project_dir, SCENE, prose=TESSA_PROSE, rows=rows,
                                          records=[Record('at', 'Tessa', 'the study')],
                                          model='m', promises=False)
        assert 'Tessa Merrin' in asked[0] and 'Kael' not in asked[0]
        assert 'The study has no window' in asked[0]
        assert r.asked == 2 and [f.fact_id for f in r.findings] == ['tessa-kind']
        # Dorren is named in the prose (CR-2), with no facts of his own here
        assert r.present == ['dorren hayle', 'private study', 'tessa merrin']

    def test_nobody_present_is_said_and_costs_nothing(self, project_dir):
        rows = _add_rows(project_dir, KAEL_SHY)
        with open(os.path.join(project_dir, 'reference', 'scenes.csv')) as f:
            text = f.read()
        with open(os.path.join(project_dir, 'reference', 'scenes.csv'), 'w') as f:
            f.write(text.replace("|Dorren's private study|", '||'))
        with patch('storyforge.api._api_request', side_effect=lambda *a, **k: pytest.fail()):
            r = questions.check_questions(project_dir, SCENE, prose='Someone left the room.',
                                          rows=rows, records=[], model='m', promises=False)
        assert r.asked == 0 and r.findings == []
        assert any('no one present' in n for n in r.notes)

    def test_facts_with_no_subject_are_said(self, project_dir):
        rows = _add_rows(project_dir, {**TESSA_KIND, 'id': 'nobody', 'subject': ''})
        with patch('storyforge.api._api_request',
                   side_effect=_answering(lambda a, n: [ans(i, 'no')
                                                        for i in range(1, n + 1)])):
            r = questions.check_questions(project_dir, SCENE, prose=TESSA_PROSE, rows=rows,
                                          records=[Record('at', 'Tessa', '')], model='m',
                                          promises=False)
        assert any('with no subject' in n and 'nobody' in n for n in r.notes)

    def _check(self, project_dir, rows, records, disputes=None, prose=TESSA_PROSE,
               answers=None):
        asked = []
        answers = answers or (lambda a, n: [ans(i, 'no') for i in range(1, n + 1)])
        with patch('storyforge.api._api_request', side_effect=_answering(answers, asked)):
            r = questions.check_questions(project_dir, SCENE, prose=prose, rows=rows,
                                          records=records, disputes=disputes, model='m',
                                          promises=False)
        return r, asked

    def test_a_disputed_fact_is_asked_once(self, project_dir):
        # SF-5/T2/TD3: a dispute on a present subject's fact was asked twice,
        # and could be a finding and cleared at once
        rows = _add_rows(project_dir, TESSA_KIND)
        d = Dispute('tessa-kind', TESSA_KIND['statement'], 'Tessa mocked Dorren')
        r, asked = self._check(project_dir, rows, [Record('at', 'Tessa', '')], [d],
                               answers=lambda a, n: [ans(1, 'yes', 'Tessa mocked Dorren')]
                               + [ans(i, 'no') for i in range(2, n + 1)])
        assert asked[0].count('Tessa is never cruel to Dorren') == 1
        assert [f.fact_id for f in r.findings] == ['tessa-kind']
        assert r.cleared == [] and r.unruled == []

    def test_a_dispute_with_no_fact_is_unruled_and_said(self, project_dir):
        # TD4: it used to be asked as a PHY question about nothing
        rows = _add_rows(project_dir, TESSA_KIND)
        d = Dispute('gone-fact', 'something', 'claim')
        r, _ = self._check(project_dir, rows, [Record('at', 'Tessa', '')], [d])
        assert r.unruled == [d]
        assert any('dispute on gone-fact' in n for n in r.notes)

    def test_a_fact_about_a_group_is_asked_without_anyone_present(self, project_dir):
        # CR-1: the-wardens is in no registry; it can never be "present"
        rows = _add_rows(project_dir, {**STUDY_DARK, 'id': 'wardens', 'subject': 'the-wardens',
                                       'statement': 'The wardens never carry lamps'})
        r, asked = self._check(project_dir, rows, [], prose='Someone left the room.')
        assert 'The wardens never carry lamps' in asked[0]

    def test_the_notes_say_what_was_asked_and_what_was_not(self, project_dir):
        # SF-2/C1: the report said nothing about how much was asked or skipped
        rows = _add_rows(project_dir, TESSA_KIND, KAEL_SHY)
        r, _ = self._check(project_dir, rows, [Record('at', 'Tessa', '')])
        assert r.notes[0].startswith(f'{r.asked} question(s) about facts and disputes')
        assert any('about people or places not in the scene' in n for n in r.notes)

    def test_the_facts_asked_and_left_out_are_named_by_id(self, project_dir):
        # #677: an eval that seeds a fact tells "asked and missed" from
        # "never asked" by id; the absent ones are named, not just counted
        rows = _add_rows(project_dir, TESSA_KIND, KAEL_SHY)
        r, _ = self._check(project_dir, rows, [Record('at', 'Tessa', '')])
        assert r.asked_fact_ids == ['tessa-kind']
        assert any(n.startswith('2 fact(s) about people or places not in the scene')
                   and n.endswith('not asked: scar-left-hand-kael, kael-shy') for n in r.notes)

    def test_a_brief_item_in_words_entering_the_scene_is_asked(self, project_dir):
        from storyforge.elaborate import _read_csv, _write_csv
        path = os.path.join(project_dir, 'reference', 'scene-briefs.csv')
        briefs = _read_csv(path)
        for b in briefs:
            if b['id'] == SCENE:
                b['physical_state_in'] = 'Tessa wears a borrowed coat'
        _write_csv(path, briefs, list(briefs[0].keys()))
        rows = _add_rows(project_dir)
        r, asked = self._check(project_dir, rows, [Record('at', 'Tessa', '')])
        assert 'Tessa wears a borrowed coat' in asked[0]

    def test_the_briefs_entering_items_come_before_the_facts(self, project_dir):
        # #739: the cap cuts from the end; what the brief has holding as the
        # scene opens used to come last
        from storyforge.elaborate import _read_csv, _write_csv
        path = os.path.join(project_dir, 'reference', 'scene-briefs.csv')
        briefs = _read_csv(path)
        for b in briefs:
            if b['id'] == SCENE:
                b['physical_state_in'] = 'Tessa wears a borrowed coat'
        _write_csv(path, briefs, list(briefs[0].keys()))
        rows = _add_rows(project_dir, TESSA_KIND)
        _, asked = self._check(project_dir, rows, [Record('at', 'Tessa', '')])
        one = first_asking(asked)
        assert one.index('Tessa wears a borrowed coat') \
            < one.index('Tessa is never cruel to Dorren')

    def test_a_stale_state_trait_is_said(self, project_dir):
        # #739/CR-3: a state trait set on an earlier day is asked last, said
        from storyforge.elaborate import _read_csv, _write_csv
        path = os.path.join(project_dir, 'reference', 'scenes.csv')
        scenes = _read_csv(path)
        for sc in scenes:
            if sc['id'] == SCENE:
                sc['timeline_day'] = '2'
        _write_csv(path, scenes, list(scenes[0].keys()))
        rows = _add_rows(project_dir, {**TESSA_KIND, 'id': 'tessa-sulks', 'mutable': 'state',
                                       'statement': 'Tessa is sulking'})
        r, asked = self._check(project_dir, rows, [Record('at', 'Tessa', '')])
        assert r.asked_fact_ids[-1] == 'tessa-sulks'
        assert any(n.startswith('1 state trait(s)') and n.endswith('other fact: tessa-sulks')
                   for n in r.notes)

    def test_a_timeline_state_of_another_scene_is_said(self, project_dir):
        rows = _add_rows(project_dir, {**TESSA_KIND, 'id': 'tessa-awake-two-days',
                                       'type': 'timeline', 'mutable': 'state',
                                       'statement': 'Tessa has been awake two days'})
        r, asked = self._check(project_dir, rows, [Record('at', 'Tessa', '')])
        assert 'tessa-awake-two-days' not in r.asked_fact_ids
        assert any(n.startswith('1 timeline fact(s) of other scenes')
                   and n.endswith('not asked: tessa-awake-two-days') for n in r.notes)

    def _day(self, project_dir, scene, day):
        from storyforge.elaborate import _read_csv, _write_csv
        path = os.path.join(project_dir, 'reference', 'scenes.csv')
        scenes = _read_csv(path)
        for sc in scenes:
            if sc['id'] == scene:
                sc['timeline_day'] = day
        _write_csv(path, scenes, list(scenes[0].keys()))

    def test_an_elapsed_count_is_asked_with_the_days_between(self, project_dir):
        # #796: missing-persons' "nine days ago", asked of pewter-town a day
        # later as if it were that scene's count
        self._day(project_dir, SCENE, '2')
        kind = 'Tessa has been kind to Dorren for three weeks'
        rows = _add_rows(project_dir, {**TESSA_KIND, 'statement': kind},
                         {**TESSA_KIND, 'id': 'tessa-left',
                          'statement': 'Tessa left the guild nine days ago'})
        d = Dispute('tessa-kind', kind, 'claim')
        r, asked = self._check(project_dir, rows, [Record('at', 'Tessa', '')], [d])
        assert 'tessa-left' in r.asked_fact_ids
        assert ('The fact\'s "nine days ago" counts from act1-sc01, on story day 1; this '
                'scene is on day 2, 1 day later: add 1 day before comparing' in asked[0])
        # the dispute's question says so too
        assert '"has been kind to dorren for three weeks" counts from act1-sc01' in asked[0]

    def test_an_elapsed_count_with_no_day_is_not_asked_and_said(self, project_dir):
        self._day(project_dir, SCENE, '')
        d = Dispute('tessa-kind', 'Tessa has been kind for three weeks', 'claim')
        rows = _add_rows(project_dir, {**TESSA_KIND, 'statement': d.statement},
                         {**TESSA_KIND, 'id': 'tessa-left',
                          'statement': 'Tessa left the guild nine days ago'})
        r, asked = self._check(project_dir, rows, [Record('at', 'Tessa', '')], [d])
        assert 'tessa-left' not in r.asked_fact_ids
        assert any(n.startswith('1 fact(s) of other scenes with an elapsed count')
                   and n.endswith('not asked: tessa-left') for n in r.notes)
        # SF-3/CR-2: the note names at most SCENE_BOUND_NAMED
        many = [{**TESSA_KIND, 'id': f'left-{n:02}',
                 'statement': f'Tessa left guild {n} nine days ago'} for n in range(12)]
        r, _ = self._check(project_dir, _add_rows(project_dir, *many),
                           [Record('at', 'Tessa', '')])
        note = next(n for n in r.notes if 'with an elapsed count' in n)
        # the two facts above, then these twelve
        assert note.startswith('14 fact(s)') and note.endswith('left-07 and 4 more')
        # a dispute must be ruled: asked, with which scene comes first
        assert 'this scene comes after it, so a larger count here can agree' in asked[0]

    def test_a_stale_state_trait_past_the_cap_is_named(self, project_dir, monkeypatch):
        from storyforge.elaborate import _read_csv, _write_csv
        monkeypatch.setattr(questions, 'MAX_QUESTIONS', 1)
        path = os.path.join(project_dir, 'reference', 'scenes.csv')
        scenes = _read_csv(path)
        for sc in scenes:
            if sc['id'] == SCENE:
                sc['timeline_day'] = '2'
        _write_csv(path, scenes, list(scenes[0].keys()))
        rows = _add_rows(project_dir, TESSA_KIND,
                         {**TESSA_KIND, 'id': 'tessa-sulks', 'mutable': 'state',
                          'statement': 'Tessa is sulking'})
        r, _ = self._check(project_dir, rows, [Record('at', 'Tessa', '')])
        assert r.asked_fact_ids == ['tessa-kind']
        assert any(n.endswith('(1 past the cap, not asked: tessa-sulks)') for n in r.notes)

    def test_a_shared_name_asks_only_the_casts_bearer(self, project_dir):
        """#746's acceptance: "Pisander" in a scene whose cast holds one
        Pisander asks only his facts."""
        from storyforge.elaborate import _read_csv, _write_csv
        ref = os.path.join(project_dir, 'reference')
        with open(os.path.join(ref, 'characters.csv'), 'a') as f:
            f.write('pisander-a|Pisander||minor|\npisander-b|Pisander||minor|\n')
        path = os.path.join(ref, 'scene-intent.csv')
        intents = _read_csv(path)
        for i in intents:
            if i['id'] == SCENE:
                i['characters'] = 'Dorren Hayle;pisander-b'
        _write_csv(path, intents, list(intents[0].keys()))
        rows = _add_rows(project_dir,
                         # from before the book: a recent fact would tie him too
                         {**TESSA_KIND, 'id': 'pa-trait', 'subject': 'pisander-a',
                          'scene_id': '', 'statement': 'Pisander the elder never retreats'},
                         {**TESSA_KIND, 'id': 'pb-trait', 'subject': 'pisander-b',
                          'scene_id': '',
                          'statement': 'Pisander the younger fights from a chariot'})
        r, asked = self._check(project_dir, rows, [], prose='Pisander fell at the ford.')
        assert 'fights from a chariot' in asked[0] and 'never retreats' not in asked[0]
        assert 'pisander b' in r.present and 'pisander a' not in r.present
        assert any(n.startswith('"pisander" in the prose names 2 people')
                   and n.endswith('not placed: pisander a') for n in r.notes)

    def test_the_model_is_configurable(self, monkeypatch):
        monkeypatch.setenv(questions.MODEL_ENV, 'claude-sonnet-5-5')
        assert questions.resolve_model() == 'claude-sonnet-5-5'
        assert questions.resolve_model('given') == 'given'
        monkeypatch.delenv(questions.MODEL_ENV)
        assert questions.resolve_model() == 'claude-haiku-5-5'


# ============================================================================
# The gate
# ============================================================================

@pytest.mark.continuity
class TestGate:
    def _gate(self, project_dir, tmp_path, monkeypatch, answers, method='questions',
              records=None, promised=None):
        monkeypatch.setattr(gate, 'GATE_CHECK_METHOD', method)
        _add_rows(project_dir, TESSA_KIND)
        calls = []
        records = records if records is not None else [
            {'type': 'at', 'who': 'Tessa', 'item': 'the study', 'value': '', 'detail': '',
             'quote': 'Tessa mocked Dorren'}]

        def fake(path, body, **k):
            schema = (body.get('output_config') or {}).get('format', {}).get('schema', {})
            if 'tools' in body:
                calls.append('open')
                return _text({'findings': [], 'kept': []})
            if 'records' in schema.get('properties', {}):
                return _text({'records': records})
            if _is_questions(body):
                prompt = body['messages'][0]['content']
                n = prompt.count('   Question: ')
                if 'delivers what its brief planned' in prompt:
                    calls.append('promises')
                    return _text({'answers': (promised or (
                        lambda n: [ans(i, 'no') for i in range(1, n + 1)]))(n)})
                calls.append('questions')
                return _text({'answers': answers(n)})
            if 'verdicts' in schema.get('properties', {}):
                return _text({'verdicts': []})
            return _text({'commitments': []})
        with open(os.path.join(project_dir, 'scenes', f'{SCENE}.md'), 'w') as f:
            f.write(TESSA_PROSE)
        with patch('storyforge.api._api_request', side_effect=fake):
            result = gate.gate_scene(project_dir, SCENE, command='advisor',
                                     log_dir=str(tmp_path / 'logs'), extract_model='m',
                                     check_model='m')
        return result, calls

    def test_the_questions_replace_the_open_checker(self, project_dir, tmp_path, monkeypatch):
        # the brief's promises delivered: a fact the ledger sets up here and
        # not delivered would block too (see below)
        result, calls = self._gate(project_dir, tmp_path, monkeypatch,
                                   lambda n: [ans(1, 'yes', 'Tessa mocked Dorren', 'Cruel.')],
                                   promised=lambda n: [ans(i, 'yes', 'Tessa mocked Dorren')
                                                       for i in range(1, n + 1)])
        # each asked twice; the questions and the promises run at once
        assert sorted(calls) == ['promises', 'promises', 'questions', 'questions']
        assert not result.passed and [f.code for f in result.findings] == ['TRT']
        report = '\n'.join(gate.report_lines(result))
        assert 'CONTRADICTION: TRT contradicts act1-sc01 [tessa-kind]' in report
        assert 'NOTE (questions: what was asked, and what was not checked): ' in report
        assert 'earlier prose that no ledger fact records' in report
        assert os.path.isfile(tmp_path / 'logs' / f'gate-questions-{SCENE}.json')
        assert os.path.isfile(tmp_path / 'logs' / f'gate-questions-{SCENE}.a2.json')
        assert any('BREAKS' in line or 'TRT' in line for line in gate.problems_to_fix(result))

    def test_a_clean_scene_passes_and_says_what_wasnt_checked(self, project_dir, tmp_path,
                                                              monkeypatch):
        self._brief(project_dir)  # no promised fact the ledger sets up here (see below)
        result, _ = self._gate(project_dir, tmp_path, monkeypatch,
                               lambda n: [ans(i, 'no') for i in range(1, n + 1)])
        assert result.passed and result.committed
        assert result.question_notes[-1:] == list(gate.QUESTION_LAYER_GAPS)
        assert result.question_notes[0].startswith(f'{1} question(s) about facts')
        # #677: the fact asked about is on the gate's result, by id
        assert result.asked_fact_ids == ['tessa-kind']

    def _brief(self, project_dir, **fields):
        from storyforge.elaborate import _read_csv, _write_csv
        path = os.path.join(project_dir, 'reference', 'scene-briefs.csv')
        briefs = _read_csv(path)
        for b in briefs:
            if b['id'] == SCENE:
                b.update({k: '' for k in ('outcome', 'key_actions', 'key_dialogue',
                                          'knowledge_out', 'physical_state_out')}, **fields)
        _write_csv(path, briefs, list(briefs[0].keys()))

    def test_an_earlier_scenes_fact_in_the_brief_is_not_a_broken_promise(
            self, project_dir, tmp_path, monkeypatch):
        """#740: a physical state set in act1-sc01, still in force, and
        listed in this scene's physical_state_out isn't asked as this
        scene's to establish; it is asked as a fact (Tessa is there)."""
        _add_rows(project_dir, {'id': 'tessa-limps', 'scene_id': 'act1-sc01',
                                'type': 'physical', 'subject': 'tessa-merrin',
                                'statement': 'Tessa limps on her left leg',
                                'status': 'binding', 'mutable': 'state'})
        self._brief(project_dir, physical_state_out='tessa-limps', outcome='yes')
        result, calls = self._gate(project_dir, tmp_path, monkeypatch,
                                   lambda n: [ans(i, 'no') for i in range(1, n + 1)])
        assert 'promises' not in calls
        assert result.passed and 'tessa-limps' in result.asked_fact_ids
        assert any('2 brief promise(s) not asked' in n
                   and 'physical_state_out tessa-limps (set in act1-sc01, still in force '
                   'entering this scene' in n and 'asked as a fact instead' in n
                   and 'outcome: "yes"' in n for n in result.question_notes)

    def test_knowledge_set_earlier_is_still_a_promise(self, project_dir, tmp_path,
                                                      monkeypatch):
        """CR-1: knowledge_out is what the point of view learns in this
        scene, even when an earlier scene set the fact."""
        _add_rows(project_dir, {'id': 'tessa-knows-map', 'scene_id': 'act1-sc01',
                                'type': 'knowledge', 'subject': '',
                                'statement': 'Tessa knows the map is wrong',
                                'status': 'binding', 'mutable': 'fixed'})
        self._brief(project_dir, knowledge_out='tessa-knows-map')
        _, calls = self._gate(project_dir, tmp_path, monkeypatch,
                              lambda n: [ans(i, 'no') for i in range(1, n + 1)],
                              promised=lambda n: [ans(i, 'yes', 'Tessa mocked Dorren')
                                                  for i in range(1, n + 1)])
        assert calls.count('promises') == 2

    def test_a_broken_must_beat_stops_the_scene(self, project_dir, tmp_path, monkeypatch):
        # CR-3/SF-6: under --questions a must: beat used to go unchecked and
        # the scene committed
        self._brief(project_dir, key_actions='must: Tessa burns the letter')
        result, calls = self._gate(project_dir, tmp_path, monkeypatch,
                                   lambda n: [ans(i, 'no') for i in range(1, n + 1)])
        assert calls.count('promises') == 2
        assert not result.passed and not result.committed
        assert [f.kind for f in result.findings] == ['broken-promise']
        assert gate.blocking_lines(gate.report_lines(result))

    def test_a_must_beat_in_doubt_stops_the_scene(self, project_dir, tmp_path, monkeypatch):
        self._brief(project_dir, key_actions='must: Tessa burns the letter')
        flip = iter(['yes', 'no'])
        result, _ = self._gate(project_dir, tmp_path, monkeypatch,
                               lambda n: [ans(i, 'no') for i in range(1, n + 1)],
                               promised=lambda n: [ans(1, next(flip), 'Tessa mocked Dorren')])
        assert not result.passed
        assert [f.problem for f in result.unverified] == ['split answers']

    def test_a_fact_set_up_here_and_not_delivered_stops_the_scene(self, project_dir, tmp_path,
                                                                  monkeypatch):
        # #642 review CR-1 under --questions: a registry fact the ledger sets
        # up in this scene has the prose as its only evidence, so a promise
        # question answered "not delivered" blocks like a must: beat
        result, _ = self._gate(project_dir, tmp_path, monkeypatch,
                               lambda n: [ans(i, 'no') for i in range(1, n + 1)])
        assert not result.passed and not result.committed
        blocking = [f for f in result.findings if f.kind == 'broken-promise']
        why = dict((id(f), w) for f, w in result.promise_why)
        assert blocking and all(
            why[id(f)] == gate.SET_UP_HERE.format(id=f.fact_id) for f in blocking)
        assert gate.blocking_lines(gate.report_lines(result))

    def test_a_promised_fact_delivered_gets_its_quote(self, project_dir, tmp_path,
                                                      monkeypatch):
        # CR-3: under --questions no registry quote was filled
        from storyforge import ledger
        self._brief(project_dir, knowledge_out='village-vanished')
        result, _ = self._gate(project_dir, tmp_path, monkeypatch,
                               lambda n: [ans(i, 'no') for i in range(1, n + 1)],
                               promised=lambda n: [ans(1, 'yes',
                                                       'Tessa mocked Dorren until he left')])
        assert result.passed and result.quotes_filled == ['village-vanished']
        row = next(r for r in ledger.load(project_dir) if r['id'] == 'village-vanished')
        assert row['quote'] == 'Tessa mocked Dorren until he left'

    def test_an_advisory_promise_is_recorded_not_dropped(self, project_dir, tmp_path,
                                                         monkeypatch):
        # SF-1: with no promise checked, the run wiped the scene's advisory rows
        self._brief(project_dir, outcome='Tessa apologizes to Dorren')
        result, _ = self._gate(project_dir, tmp_path, monkeypatch,
                               lambda n: [ans(i, 'no') for i in range(1, n + 1)])
        assert result.passed and [f.fact_id for f in result.advisory] == ['outcome']
        assert [r['quote'] for r in gate.advisories(project_dir)[SCENE]] == [
            'Tessa apologizes to Dorren']

    def test_the_open_method_asks_no_questions(self, project_dir, tmp_path, monkeypatch):
        # the default is `tandem` (#738; test_gate_tandem.py)
        result, calls = self._gate(project_dir, tmp_path, monkeypatch,
                                   lambda n: pytest.fail('no questions'), method='open')
        assert calls == ['open'] and result.passed and result.question_notes == []

    def test_an_unknown_method_is_refused(self, project_dir, tmp_path, monkeypatch):
        with pytest.raises(gate.GateError, match='GATE_CHECK_METHOD'):
            self._gate(project_dir, tmp_path, monkeypatch, lambda n: [], method='guess')

    def test_it_needs_the_typed_state(self, project_dir, tmp_path, monkeypatch):
        monkeypatch.setattr(gate, 'GATE_CONTINUITY', False)
        with pytest.raises(gate.GateError, match='needs the continuity checks'):
            self._gate(project_dir, tmp_path, monkeypatch, lambda n: [])

    def test_a_failed_asking_is_a_gate_error(self, project_dir, tmp_path, monkeypatch):
        with pytest.raises(gate.GateError, match='the questions failed twice'):
            self._gate(project_dir, tmp_path, monkeypatch, lambda n: [])


class TestGateJoin:
    """`gate._ask_questions` on its own: what joins the check."""
    def _join(self, monkeypatch, tmp_path, existing, got):
        from storyforge.checker import CheckResult
        monkeypatch.setattr(questions, 'check_questions', lambda *a, **k: got)
        result = gate.GateResult('s1')
        result.check = CheckResult('s1', findings=list(existing))
        gate._ask_questions(str(tmp_path), 's1', 'p', [], [], [], str(tmp_path), result)
        return result

    def test_one_slip_is_not_two_and_disputes_are_ruled(self, monkeypatch, tmp_path):
        from storyforge.checker import Finding
        theirs = Finding('contradiction', 'TRT', 'Tessa mocked Dorren', 's0', 'x', '', 'state')
        mine = Finding('contradiction', 'TRT', 'mocked Dorren', 's0', 'y', 'f', 'question')
        other = Finding('contradiction', 'REL', 'mocked Dorren', 's0', 'y', 'g', 'question')
        d1, d2 = Dispute('a', 's', 'c'), Dispute('b', 's', 'c')
        got = questions.QuestionResult('s1', findings=[mine, other], cleared=[d1],
                                       unruled=[d2], notes=['1 split'])
        result = self._join(monkeypatch, tmp_path, [theirs], got)
        assert result.check.findings == [theirs, other]
        assert result.check.cleared == [d1] and result.unruled == [d2]
        assert result.question_notes[0] == '1 split' and not result.passed

    def test_an_error_is_a_gate_error(self, monkeypatch, tmp_path):
        from storyforge.checker import CheckResult

        def boom(*a, **k):
            raise QuestionError('s1: the questions failed: refused')
        monkeypatch.setattr(questions, 'check_questions', boom)
        result = gate.GateResult('s1')
        result.check = CheckResult('s1')
        with pytest.raises(gate.GateError, match='refused'):
            gate._ask_questions(str(tmp_path), 's1', 'p', [], [], [], str(tmp_path), result)


# ============================================================================
# storyforge check --questions
# ============================================================================

class TestCheckCommand:
    def _main(self, project_dir, monkeypatch, argv):
        from storyforge import cmd_check
        monkeypatch.chdir(project_dir)
        monkeypatch.setenv('STORYFORGE_COST_THRESHOLD', '100')
        monkeypatch.setattr(cmd_check, 'detect_project_root', lambda: project_dir)
        with patch('storyforge.api._api_request',
                   side_effect=lambda *a, **k: pytest.fail('no call expected')):
            with pytest.raises(SystemExit) as e:
                cmd_check.main(argv)
        return e.value.code

    def test_questions_chooses_the_gate_method(self, project_dir, monkeypatch):
        from storyforge import cmd_check
        seen = []
        monkeypatch.setattr(cmd_check, '_check_scenes',
                            lambda *a, **k: seen.append(gate.GATE_CHECK_METHOD)
                            or (_ for _ in ()).throw(SystemExit(7)))
        monkeypatch.setattr('storyforge.git.create_branch', lambda *a, **k: True)
        monkeypatch.setattr(gate, 'GATE_CHECK_METHOD', 'open')
        assert self._main(project_dir, monkeypatch, ['--questions', SCENE]) == 7
        assert seen == ['questions']

    def test_with_the_stage_sheet_both_methods_and_then_restored(self, project_dir,
                                                                 monkeypatch):
        # T7: --questions --stage-sheet sets both for the run, and only the run
        from storyforge import cmd_check
        seen = []
        monkeypatch.setattr(cmd_check, '_check_scenes',
                            lambda *a, **k: seen.append((gate.GATE_CHECK_METHOD,
                                                         gate.GATE_BLOCKING_METHOD))
                            or (_ for _ in ()).throw(SystemExit(7)))
        monkeypatch.setattr('storyforge.git.create_branch', lambda *a, **k: True)
        monkeypatch.setattr(gate, 'GATE_CHECK_METHOD', 'open')
        monkeypatch.setattr(gate, 'GATE_BLOCKING_METHOD', 'read')
        assert self._main(project_dir, monkeypatch,
                          ['--questions', '--stage-sheet', SCENE]) == 7
        assert seen == [('questions', 'stage-sheet')]
        assert (gate.GATE_CHECK_METHOD, gate.GATE_BLOCKING_METHOD) == ('open', 'read')

    def test_the_forecast_prices_the_question_layer(self, monkeypatch):
        # CR-5/TD5: the forecast used to price the open checker under --questions
        monkeypatch.setattr(gate, 'GATE_CHECK_METHOD', 'open')
        assert gate.recheck_cost_per_scene() == gate.RECHECK_COST_PER_SCENE
        monkeypatch.setattr(gate, 'GATE_CHECK_METHOD', 'questions')
        assert gate.recheck_cost_per_scene() == gate.QUESTIONS_GATE_COST_PER_SCENE
        assert gate.QUESTIONS_GATE_COST_PER_SCENE < gate.RECHECK_COST_PER_SCENE / 2

    def test_pending_forecasts_at_the_question_layers_price(self, project_dir, monkeypatch,
                                                            capsys):
        from storyforge import cmd_check
        for sid in ('act1-sc01', 'act1-sc02'):
            gate.mark_pending(project_dir, sid, 'draft', 'test')
        # over the open checker's price for two scenes, within the questions'
        monkeypatch.setenv('STORYFORGE_COST_THRESHOLD',
                           str(2 * gate.QUESTIONS_GATE_COST_PER_SCENE + 0.01))
        monkeypatch.setattr(cmd_check, '_check_scenes',
                            lambda *a, **k: (_ for _ in ()).throw(SystemExit(7)))
        monkeypatch.setattr('storyforge.git.create_branch', lambda *a, **k: True)
        monkeypatch.chdir(project_dir)
        monkeypatch.setattr(cmd_check, 'detect_project_root', lambda: project_dir)
        with pytest.raises(SystemExit) as e:
            cmd_check.main(['--questions', '--pending'])
        assert e.value.code == 7
        with pytest.raises(SystemExit) as e:
            cmd_check.main(['--pending'])
        assert e.value.code == 1

    @pytest.mark.parametrize('argv', [['--accept', SCENE, '--questions'],
                                      ['--blocking', '--questions', SCENE]])
    def test_refused_with(self, project_dir, monkeypatch, argv):
        assert self._main(project_dir, monkeypatch, argv) == 1

    def test_the_help_names_it(self):
        from storyforge import cmd_check
        assert cmd_check.parse_args(['--questions', 'x']).questions is True
        assert '--questions' in cmd_check.__doc__


# ============================================================================
# The source's entering state (#769)
# ============================================================================

SOURCE_YAML = """
source:
  projects:
    - slug: atlas
      path: ../atlas
  mode: {mode}
"""

#: an imported source whose ledger wounds Dorren before the passage
#: act1-sc02 adapts (s-study), and heals Kael
SOURCE_FILES = {
    'scenes.csv': 'id|seq|title\ns-office|1|Office\ns-study|2|Study\n',
    'characters.csv': ('id|name|aliases\ndorren-hayle|Dorren Hayle|Dorren\n'
                       'kael-maren|Kael Maren|\n'),
    'scene-intent.csv': 'id|function|on_stage\ns-office|x|dorren-hayle\ns-study|x|dorren-hayle\n',
    'commitments.csv': (
        'id|scene_id|type|subject|statement|quote|status|category|resolves\n'
        'cut|s-office|physical|dorren-hayle|A deep cut across the palm of her left hand.|'
        'the blade opened her palm|binding|injury|\n'),
}
CUT = 'A deep cut across the palm of her left hand.'
UNHURT = 'Dorren flexed both hands, whole and unhurt, and opened the map.'


def _with_source(project_dir, mode='faithful', mapped=True, commitments=None):
    from storyforge.elaborate import _read_csv, _write_csv
    with open(os.path.join(project_dir, 'storyforge.yaml'), 'a', encoding='utf-8') as f:
        f.write(SOURCE_YAML.format(mode=mode))
    ref = os.path.join(project_dir, 'reference')
    with open(os.path.join(ref, 'source-map.csv'), 'w', encoding='utf-8') as f:
        f.write('scene_id|source_scenes|treatment|note\n'
                + (f'{SCENE}|s-study|dramatize|\n' if mapped else ''))
    src = os.path.join(ref, 'source', 'atlas')
    os.makedirs(src, exist_ok=True)
    files = dict(SOURCE_FILES)
    if commitments is not None:
        files['commitments.csv'] = commitments
    for name, text in files.items():
        with open(os.path.join(src, name), 'w', encoding='utf-8') as f:
            f.write(text)
    # the scene's cast by id, as an imported book's is
    for name in ('scenes.csv', 'scene-intent.csv'):
        path = os.path.join(ref, name)
        rows = _read_csv(path)
        for r in rows:
            if r['id'] == SCENE:
                for col in ('pov', 'on_stage'):
                    if col in r:
                        r[col] = 'dorren-hayle'
        _write_csv(path, rows, list(rows[0].keys()))


class TestSourceEntering:
    def _check(self, project_dir, rows=None, prose=UNHURT, answers=None):
        asked = []
        answers = answers or (lambda a, n: [ans(i, 'no') for i in range(1, n + 1)])
        rows = rows if rows is not None else _add_rows(project_dir)
        with patch('storyforge.api._api_request', side_effect=_answering(answers, asked)):
            r = questions.check_questions(project_dir, SCENE, prose=prose, rows=rows,
                                          records=[Record('at', 'Dorren', '')], model='m',
                                          promises=False)
        return r, asked

    def test_a_contradicted_source_entering_fact_is_a_finding_naming_the_source_scene(
            self, project_dir):
        _with_source(project_dir)

        def answers(asking, n):
            return [ans(1, 'yes', 'whole and unhurt', 'Her hand was cut.')] \
                + [ans(i, 'no') for i in range(2, n + 1)]
        r, asked = self._check(project_dir, answers=answers)
        one = first_asking(asked)
        assert 'Established in source atlas:s-office: "' + CUT + '"' in one
        assert 'the blade opened her palm' in one
        assert 'source this novel adapts has this holding as the scene opens' in one
        assert r.asked_fact_ids[0] == 'source:atlas:cut'
        [f] = r.findings
        assert (f.fact_id, f.code, f.established_scene) == \
            ('source:atlas:cut', 'PHY', 'source atlas:s-office')
        assert f.scene_quote == 'whole and unhurt'
        assert f.explanation.startswith('(question, asked 2 times) The source has: "' + CUT)
        assert 'contradicts source atlas:s-office' in f.message()

    def test_a_ledger_fact_finding_still_says_the_book(self, project_dir):
        rows = _add_rows(project_dir, TESSA_KIND)
        r, _ = self._check(project_dir, rows, prose=TESSA_PROSE,
                           answers=lambda a, n: [ans(1, 'yes', 'Tessa mocked Dorren')]
                           + [ans(i, 'no') for i in range(2, n + 1)])
        assert r.findings[0].explanation.startswith('(question, asked 2 times) The book has:')

    def test_the_source_state_comes_after_the_brief_and_before_the_facts(self, project_dir):
        from storyforge.elaborate import _read_csv, _write_csv
        _with_source(project_dir)
        path = os.path.join(project_dir, 'reference', 'scene-briefs.csv')
        briefs = _read_csv(path)
        for b in briefs:
            if b['id'] == SCENE:
                b['physical_state_in'] = 'Dorren wears a borrowed coat'
        _write_csv(path, briefs, list(briefs[0].keys()))
        rows = _add_rows(project_dir, {**TESSA_KIND, 'subject': 'dorren-hayle',
                                       'statement': 'Dorren never lies'})
        r, asked = self._check(project_dir, rows)
        one = first_asking(asked)
        assert one.index('Dorren wears a borrowed coat') < one.index(CUT) \
            < one.index('Dorren never lies')
        assert r.asked_fact_ids == ['physical_state_in', 'source:atlas:cut', 'tessa-kind']

    def test_a_fact_the_brief_already_states_is_asked_once(self, project_dir):
        from storyforge.elaborate import _read_csv, _write_csv
        _with_source(project_dir)
        path = os.path.join(project_dir, 'reference', 'scene-briefs.csv')
        briefs = _read_csv(path)
        for b in briefs:
            if b['id'] == SCENE:
                b['physical_state_in'] = 'a deep cut across the palm of her  left hand'
        _write_csv(path, briefs, list(briefs[0].keys()))
        r, asked = self._check(project_dir)
        assert r.asked_fact_ids == ['physical_state_in']
        assert any(n == '1 source entering fact(s) the brief or the ledger already states, '
                        'asked once: source:atlas:cut' for n in r.notes)

    def test_a_fact_the_ledger_already_states_is_asked_once(self, project_dir):
        _with_source(project_dir)
        rows = _add_rows(project_dir, {**TESSA_KIND, 'id': 'dorren-cut', 'type': 'physical',
                                       'subject': 'dorren-hayle', 'statement': CUT})
        r, _ = self._check(project_dir, rows)
        assert r.asked_fact_ids == ['dorren-cut']

    def test_the_ledger_fact_that_states_one_takes_its_place_under_the_cap(
            self, project_dir, monkeypatch):
        # asked where the source fact would be, so the cap can't cut both
        monkeypatch.setattr(questions, 'MAX_QUESTIONS', 1)
        _with_source(project_dir)
        rows = _add_rows(project_dir,
                         {**TESSA_KIND, 'id': 'dorren-limps', 'type': 'physical',
                          'subject': 'dorren-hayle', 'statement': 'Dorren limps'},
                         {**TESSA_KIND, 'id': 'dorren-cut', 'subject': 'dorren-hayle',
                          'statement': CUT})
        r, _ = self._check(project_dir, rows)
        assert r.asked_fact_ids == ['dorren-cut']
        assert any(n.endswith('asked once: source:atlas:cut') for n in r.notes)

    def test_they_count_toward_the_cap(self, project_dir, monkeypatch):
        monkeypatch.setattr(questions, 'MAX_QUESTIONS', 1)
        _with_source(project_dir)
        rows = _add_rows(project_dir, {**TESSA_KIND, 'subject': 'dorren-hayle'})
        r, _ = self._check(project_dir, rows)
        assert r.asked_fact_ids == ['source:atlas:cut']

    def test_only_the_latest_are_asked_and_the_rest_are_said(self, project_dir, monkeypatch):
        monkeypatch.setattr(questions, 'SOURCE_ENTERING_MAX', 1)
        _with_source(project_dir, commitments=SOURCE_FILES['commitments.csv']
                     + 'bruise|s-office|physical|dorren-hayle|A bruise on her right knee.||'
                       'binding|injury|\n')
        r, _ = self._check(project_dir)
        assert r.asked_fact_ids == ['source:atlas:bruise']
        assert any(n.startswith("the source's entering state: 1 older fact(s)")
                   for n in r.notes)

    def test_a_state_that_ends_in_the_adapted_passage_says_so(self, project_dir):
        _with_source(project_dir, commitments=SOURCE_FILES['commitments.csv'].replace(
            '|injury|\n', '|injury|s-study\n'))
        _, asked = self._check(project_dir)
        assert 'The source ends this state in s-study' in first_asking(asked)

    def test_a_book_with_no_source_is_unchanged(self, project_dir):
        rows = _add_rows(project_dir, TESSA_KIND)
        r, asked = self._check(project_dir, rows, prose=TESSA_PROSE)
        assert r.asked_fact_ids == ['tessa-kind']
        assert not any('source' in n for n in r.notes)
        assert 'source this novel adapts' not in asked[0]

    def test_a_free_adaptation_asks_nothing_from_the_source_and_says_so(self, project_dir):
        _with_source(project_dir, mode='free')
        r, asked = self._check(project_dir)
        assert r.asked == 0 and asked == []
        assert "the source's entering state was not asked: source.mode is free: fidelity " \
               "isn't checked" in r.notes

    def test_an_unmapped_scene_says_so(self, project_dir):
        _with_source(project_dir, mapped=False)
        r, _ = self._check(project_dir)
        assert r.asked == 0
        assert any(n.startswith("the source's entering state was not asked:") for n in r.notes)

    def test_a_scene_the_map_doesnt_adapt_says_so(self, project_dir):
        from storyforge.elaborate import _read_csv, _write_csv
        _with_source(project_dir)
        path = os.path.join(project_dir, 'reference', 'source-map.csv')
        with open(path, 'a', encoding='utf-8') as f:
            f.write('act1-sc01|s-office|dramatize|\n')
        with open(path, encoding='utf-8') as f:
            text = f.read()
        with open(path, 'w', encoding='utf-8') as f:
            f.write(text.replace(f'{SCENE}|s-study|dramatize|', f'{SCENE}||invent|'))
        r, _ = self._check(project_dir)
        assert r.asked == 0
        assert ("the source's entering state was not asked: the scene is invented or not "
                "mapped in reference/source-map.csv") in r.notes

    def test_an_unreadable_source_table_says_so(self, project_dir):
        _with_source(project_dir)
        with patch('storyforge.source.entering_state',
                   side_effect=__import__('storyforge.source').source.SourceError('bad row')):
            r, _ = self._check(project_dir)
        assert r.asked == 0
        assert ("the source's entering state was not asked: it can't be read (bad row)"
                in r.notes)

    def test_a_source_with_no_ledger_says_so(self, project_dir):
        _with_source(project_dir)
        os.remove(os.path.join(project_dir, 'reference', 'source', 'atlas', 'commitments.csv'))
        r, _ = self._check(project_dir)
        assert any(n.startswith("the source's entering state: source atlas has no fact ledger")
                   for n in r.notes)

    @pytest.mark.continuity
    def test_the_gate_stops_on_one_and_reports_the_source_scene(self, project_dir, tmp_path,
                                                                monkeypatch):
        # through gate_scene: a finding whose established_scene is no scene
        # of the book (`source atlas:s-office`) blocks and is reported as is
        _with_source(project_dir)
        result, calls = TestGate()._gate(
            project_dir, tmp_path, monkeypatch,
            lambda n: [ans(i, 'yes', 'Tessa mocked Dorren', 'Contradicted.')
                       for i in range(1, n + 1)])
        assert 'questions' in calls
        assert not result.passed and not result.committed
        mine = [f for f in result.findings if f.fact_id == 'source:atlas:cut']
        assert [f.established_scene for f in mine] == ['source atlas:s-office']
        assert any('contradicts source atlas:s-office [source:atlas:cut]' in line
                   for line in gate.blocking_lines(gate.report_lines(result)))
