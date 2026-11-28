"""#789 (*Wrath Like Smoke*, 2026-11-27): a re-check of a scene whose prose
hadn't changed read the whole scene again with both checkers, and four
scenes that had passed failed on fresh findings about nothing that changed.

Item 1: a re-check of unchanged prose, listed because a fact upstream
changed, asks only about the facts that changed (`gate_narrow`); its other
findings stand as of its last gate. When it can't (`_narrow_plan` says why)
the whole scene is read as before, and the log says so.

Item 3: an extractor slip on a whole re-reading of unchanged prose keeps
the facts last committed from it instead of stopping the scene
(`_keep_committed`).

The API is mocked at `api._api_request`, as in test_gate_recheck_stick."""

import os
from unittest.mock import patch

import pytest

from storyforge import gate, ledger

from test_gate_recheck_stick import (CALIPERS, DESK, EARLY, LATER, SCENE, Book,  # noqa: F401
                                     _add_later, _fact, _git, _mine, _pure_prose_scenes,
                                     _read)
from test_questions import _is_questions, _text, ans

DIVIDERS = CALIPERS.replace('brass calipers', 'steel dividers')


class QBook(Book):
    """`Book`, answering the question layer too: each asking's prompt is
    kept, and every question is answered `answer` (with `quote` on yes)."""

    def __init__(self):
        super().__init__()
        self.question_prompts, self.extractions = [], 0
        self.answer, self.quote = 'no', ''

    def __call__(self, path, body, **k):
        if _is_questions(body):
            prompt = body['messages'][0]['content']
            self.question_prompts.append(prompt)
            n = prompt.count('   Question: ')
            return _text({'answers': [ans(i, self.answer,
                                          self.quote if self.answer == 'yes' else '')
                                      for i in range(1, n + 1)]})
        reply = super().__call__(path, body, **k)
        if 'commitments' in reply['content'][0]['text']:
            self.extractions += 1
        return reply


def _upstream_change(project_dir, tmp_path, book):
    """act1-sc01 and act1-sc02 committed; act1-sc01 is redrafted so its
    Dorren fact changes (brass calipers → steel dividers), and act1-sc02,
    whose prose is unchanged, is listed for a re-check naming the facts."""
    _git(project_dir)
    book.facts = [_fact(CALIPERS, 'Dorren holds brass calipers')]
    assert book.gate(project_dir, tmp_path, EARLY).committed
    book.facts = [_fact(DESK, 'Dorren is at her desk')]
    assert book.gate(project_dir, tmp_path, SCENE).committed
    prose = _read(project_dir, EARLY).replace('brass calipers', 'steel dividers')
    book.facts = [_fact(DIVIDERS, 'Dorren holds steel dividers')]
    redraft = book.gate(project_dir, tmp_path, EARLY, command='redraft', prose=prose)
    assert redraft.committed and redraft.recheck == [SCENE]
    return redraft


def _ids(project_dir, statement):
    return [r['id'] for r in ledger.load(project_dir) if r.get('statement') == statement]


@pytest.fixture(params=['questions', 'tandem'])
def asking(monkeypatch, request):
    """The re-checks run under a method that asks questions (`questions`,
    and `tandem`, the default; #789's review T-1). No typed state is needed:
    a narrow re-check reads none."""
    def on():
        monkeypatch.setattr(gate, 'GATE_CHECK_METHOD', request.param)
    on.method = request.param
    return on


# ============================================================================
# Item 1: only the changed facts are asked
# ============================================================================

class TestNarrowRecheck:
    def test_unchanged_prose_is_asked_only_about_the_changed_fact_and_keeps_its_pass(
            self, project_dir, tmp_path, asking):
        """#789's first acceptance: a scene that passed, prose unchanged,
        re-checked after an upstream change to one fact: only that fact is
        asked about, and the scene keeps its pass."""
        book = QBook()
        _upstream_change(project_dir, tmp_path, book)
        [new] = _ids(project_dir, 'Dorren holds steel dividers')
        row = gate.pending(project_dir)[SCENE]
        assert row['command'] == gate.RECHECK
        assert new in gate.changed_ids(row)
        facts_before = _mine(project_dir, SCENE)
        asking()
        book.extractions, book.blocking_calls = 0, []
        book.findings = [{'kind': 'contradiction', 'code': 'PHY', 'scene_quote': DESK,
                          'established_scene': EARLY, 'fact_id': '', 'explanation': 'fresh',
                          'established_quote': DIVIDERS}]   # an open reading would find it
        run = book.recheck(project_dir, tmp_path)
        assert run.passed == [SCENE] and not run.failed
        assert any(n.startswith(f'{SCENE}: NOTE (re-check): its prose is unchanged')
                   for n in run.notes)
        assert book.extractions == 0 and book.blocking_calls == []
        # two askings of one question: the changed fact's, nothing else
        assert len(book.question_prompts) == 2
        for prompt in book.question_prompts:
            assert prompt.count('   Question: ') == 1
            assert 'Dorren holds steel dividers' in prompt
            assert 'Dorren is at her desk' not in prompt
        assert _mine(project_dir, SCENE) == facts_before   # nothing extracted or committed
        assert gate.pending(project_dir) == {}

    def test_the_report_says_what_was_asked_and_what_was_not(self, project_dir, tmp_path,
                                                             asking):
        book = QBook()
        _upstream_change(project_dir, tmp_path, book)
        [new] = _ids(project_dir, 'Dorren holds steel dividers')
        asking()
        with patch('storyforge.api._api_request', side_effect=book):
            result, again = gate.gate_unchanged(project_dir, SCENE, command='recheck',
                                                log_dir=str(tmp_path / 'n'))
        assert again is None and result.passed and result.narrow and not result.committed
        assert result.asked_fact_ids == [new]
        report = '\n'.join(gate.report_lines(result))
        assert 'NOTE (re-check): its prose is unchanged since its last gate' in report
        assert f'1 of 2 hold for it: {new}' in report
        # the old fact is gone from the ledger: nothing to contradict, said
        assert 'no longer binding in the ledger' in report

    def test_a_contradiction_with_the_changed_fact_blocks_and_can_be_accepted(
            self, project_dir, tmp_path, asking):
        book = QBook()
        _upstream_change(project_dir, tmp_path, book)
        asking()
        book.answer, book.quote = 'yes', DESK
        run = book.recheck(project_dir, tmp_path)
        assert run.failed == SCENE and run.result.narrow
        assert [(f.code, f.checker) for f in run.result.findings] == [
            ('PHY', gate.QUESTIONS if asking.method == 'tandem' else '')]
        row = gate.pending(project_dir)[SCENE]
        assert row['command'] == gate.RECHECK_FAILED
        assert gate.changed_ids(row)   # the failed listing keeps what changed
        assert gate.blocked(project_dir)[SCENE]   # for `check --accept`
        gate.accept_blocked(project_dir, SCENE)
        row = gate.pending(project_dir)[SCENE]
        assert row['command'] == gate.RECHECK and gate.changed_ids(row)
        again = book.recheck(project_dir, tmp_path)
        assert again.passed == [SCENE]
        assert gate.pending(project_dir) == {}

    def test_nothing_to_ask_passes_with_no_call(self, project_dir, tmp_path, asking):
        book = QBook()
        _upstream_change(project_dir, tmp_path, book)
        gate.mark_pending(project_dir, SCENE, gate.RECHECK, 're-check: x [changed: gone-id]')
        asking()
        with patch('storyforge.api._api_request', side_effect=book):
            result, _ = gate.gate_unchanged(project_dir, SCENE, command='recheck',
                                            log_dir=str(tmp_path / 'n'))
        assert result.passed and result.narrow and book.question_prompts == []
        assert 'nothing to ask' in '\n'.join(gate.report_lines(result))
        assert SCENE not in gate.pending(project_dir)

    def test_the_cascade_stops_a_narrow_pass_lists_nothing(self, project_dir, tmp_path,
                                                          asking):
        """#789's review T-4: a later scene whose facts depend on the scene's
        is not listed by its narrow pass (a whole reading that re-read the
        scene's facts differently would list it)."""
        book = QBook()
        _upstream_change(project_dir, tmp_path, book)
        [mine] = _mine(project_dir, SCENE)
        _add_later(project_dir, id='later-desk', statement='Dorren leaves her desk',
                   quote='Dorren', depends_on=mine['id'])
        asking()
        with patch('storyforge.api._api_request', side_effect=book):
            result, _ = gate.gate_unchanged(project_dir, SCENE, command='recheck',
                                            log_dir=str(tmp_path / 'n'))
        assert result.passed and result.recheck == [] and result.changed == []
        assert LATER not in gate.pending(project_dir)

    def test_a_question_failure_is_a_gate_error(self, project_dir, tmp_path, asking,
                                                monkeypatch):
        """#789's review T-6: the questions failing stops the re-check as any
        gate failure does; `recheck_pending` lists it as not run."""
        from storyforge import questions
        book = QBook()
        _upstream_change(project_dir, tmp_path, book)
        asking()

        def fail(*a, **k):
            raise questions.QuestionError('the model refused')
        monkeypatch.setattr(questions, 'ask_questions', fail)
        with pytest.raises(gate.GateError, match='the model refused'):
            gate.gate_unchanged(project_dir, SCENE, command='recheck',
                                log_dir=str(tmp_path / 'n'))
        run = book.recheck(project_dir, tmp_path)
        assert run.failed == SCENE
        assert 're-check could not run' in gate.pending(project_dir)[SCENE]['reason']

    def test_a_source_backed_finding_reads_the_whole_scene(self, project_dir, tmp_path,
                                                          asking, monkeypatch):
        """#789's review TD-1: a contradiction the source backs this scene on
        needs a commit (the earlier fact superseded, that scene listed), so
        the narrow re-check writes nothing and the whole scene is read."""
        book = QBook()
        _upstream_change(project_dir, tmp_path, book)
        asking()
        book.answer, book.quote = 'yes', DESK
        seen = []

        def backed(result, *a, **k):
            seen.append(result.recheck_mode)
            if result.recheck_mode == gate.NARROW:
                result.source_backed = [(f, 'the source has it so') for f in result.findings]
        monkeypatch.setattr(gate, '_apply_source', backed)
        whole = []
        monkeypatch.setattr(gate, 'gate_scene', lambda *a, **k: whole.append(k) or
                            gate.GateResult(SCENE, check=gate.CheckResult(SCENE)))
        with patch('storyforge.api._api_request', side_effect=book):
            result, _ = gate.gate_unchanged(project_dir, SCENE, command='recheck',
                                            log_dir=str(tmp_path / 'n'))
        assert seen == [gate.NARROW] and len(whole) == 1
        assert result.recheck_mode == gate.WHOLE
        assert 'the source backs it against a changed fact' in result.recheck_note
        assert gate.blocked(project_dir).get(SCENE) is None   # the narrow run wrote nothing


class TestWholeReadingFallback:
    """Each case `_narrow_plan` can't ask narrowly reads the whole scene, and
    says why."""

    def _plan(self, project_dir):
        return gate._narrow_plan(project_dir, SCENE)

    def test_it_can_plan_after_an_upstream_change(self, project_dir, tmp_path, asking):
        _upstream_change(project_dir, tmp_path, QBook())
        asking()
        plan, why = self._plan(project_dir)
        assert plan is not None and why == '' and len(plan.questions) == 1

    def test_the_open_method_asks_no_questions(self, project_dir, tmp_path):
        _upstream_change(project_dir, tmp_path, QBook())
        plan, why = self._plan(project_dir)   # tests run `open` by default
        assert plan is None and 'asks no questions' in why

    def test_a_listing_naming_no_facts(self, project_dir, tmp_path, asking):
        _upstream_change(project_dir, tmp_path, QBook())
        gate.clear_pending(project_dir, SCENE)
        gate.mark_pending(project_dir, SCENE, gate.RECHECK, 're-check: listed before #789')
        asking()
        plan, why = self._plan(project_dir)
        assert plan is None and 'does not name the facts that changed' in why

    def test_changed_prose(self, project_dir, tmp_path, asking):
        _upstream_change(project_dir, tmp_path, QBook())
        with open(os.path.join(project_dir, 'scenes', f'{SCENE}.md'), 'a',
                  encoding='utf-8') as f:
            f.write('\nShe rolled the maps away.\n')
        asking()
        plan, why = self._plan(project_dir)
        assert plan is None and why == 'its prose changed since its last gate'

    def test_a_fact_recorded_as_disputed(self, project_dir, tmp_path, asking):
        _upstream_change(project_dir, tmp_path, QBook())
        rows = ledger.load(project_dir)
        [mine] = [r for r in rows if r.get('scene_id') == SCENE and ledger.is_commitment(r)]
        rows.append({**mine, 'id': f'{mine["id"]}-held', 'status': 'pending',
                     'statement': 'Dorren is held at her desk'})
        ledger.save(project_dir, rows, command='test')
        asking()
        plan, why = self._plan(project_dir)
        assert plan is None and 'disputed' in why

    def test_a_link_to_a_fact_no_longer_in_the_ledger(self, project_dir, tmp_path, asking):
        _upstream_change(project_dir, tmp_path, QBook())
        rows = ledger.load(project_dir)
        for r in rows:
            if r.get('scene_id') == SCENE and ledger.is_commitment(r):
                r['supersedes'] = 'removed-fact'
        ledger.save(project_dir, rows, command='test')
        asking()
        plan, why = self._plan(project_dir)
        assert plan is None and 'removed-fact' in why and 'links again' in why

    def test_the_whole_reading_is_said_in_the_report(self, project_dir, tmp_path):
        book = QBook()
        _upstream_change(project_dir, tmp_path, book)
        book.extractions = 0
        book.facts = [_fact(DESK, 'Dorren is at her desk')]
        with patch('storyforge.api._api_request', side_effect=book):
            result, _ = gate.gate_unchanged(project_dir, SCENE, command='recheck',
                                            log_dir=str(tmp_path / 'w'), extract_model='m',
                                            check_model='m')
        assert book.extractions == 1 and not result.narrow and result.passed
        assert any(line.startswith('NOTE (re-check): the whole scene read again, not only '
                                   'the facts that changed: the check method is open')
                   for line in gate.report_lines(result))

    def test_an_advisor_check_reads_the_whole_scene_and_says_nothing(self, project_dir,
                                                                     tmp_path, asking):
        book = QBook()
        _upstream_change(project_dir, tmp_path, book)
        gate.clear_pending(project_dir, SCENE)
        book.extractions = 0
        book.facts = [_fact(DESK, 'Dorren is at her desk')]
        with patch.object(gate, 'GATE_CHECK_METHOD', 'open'), \
                patch('storyforge.api._api_request', side_effect=book):
            result, _ = gate.gate_unchanged(project_dir, SCENE, command='advisor',
                                            log_dir=str(tmp_path / 'a'), extract_model='m',
                                            check_model='m')
        assert book.extractions == 1 and result.recheck_note == ''

    # #789's review T-2
    def test_more_changed_facts_than_one_scene_gets(self, project_dir, tmp_path, asking,
                                                   monkeypatch):
        from storyforge import questions
        _upstream_change(project_dir, tmp_path, QBook())
        monkeypatch.setattr(questions, 'MAX_QUESTIONS', 0)
        asking()
        plan, why = self._plan(project_dir)
        assert plan is None and 'past the 0 questions a scene gets' in why

    def test_no_facts_committed_from_its_prose(self, project_dir, tmp_path, asking):
        _upstream_change(project_dir, tmp_path, QBook())
        rows = [r for r in ledger.load(project_dir)
                if not (r.get('scene_id') == SCENE and ledger.is_commitment(r))]
        ledger.save(project_dir, rows, command='test')
        asking()
        plan, why = self._plan(project_dir)
        assert plan is None and why == 'no facts are committed from its prose'

    def test_no_gated_prose_recorded(self, project_dir, tmp_path, asking):
        _upstream_change(project_dir, tmp_path, QBook())
        path = os.path.join(project_dir, gate.PROSE_PATH)
        with open(path, encoding='utf-8') as f:
            kept = [line for line in f if not line.startswith(f'{SCENE}|')]
        with open(path, 'w', encoding='utf-8') as f:
            f.writelines(kept)
        asking()
        plan, why = self._plan(project_dir)
        assert plan is None and 'records no gated prose' in why

    def test_gated_prose_that_cant_be_read(self, project_dir, tmp_path, asking):
        _upstream_change(project_dir, tmp_path, QBook())
        with open(os.path.join(project_dir, gate.PROSE_PATH), 'w', encoding='utf-8') as f:
            f.write('not|the|header\n')
        asking()
        plan, why = self._plan(project_dir)
        assert plan is None and 'can\'t be read' in why

    # #789's review CR-1
    def test_a_changed_state_that_now_ends_before_it(self, project_dir, tmp_path, asking):
        _upstream_change(project_dir, tmp_path, QBook())
        [new] = _ids(project_dir, 'Dorren holds steel dividers')
        rows = ledger.load(project_dir)
        for r in rows:
            if r['id'] == new:
                r['resolves'] = EARLY
        ledger.save(project_dir, rows, command='test')
        asking()
        plan, why = self._plan(project_dir)
        assert plan is None and f'now end before it ({new})' in why

    def test_a_scene_whose_end_moved_here_is_listed_for_a_whole_reading(self, project_dir):
        result = gate.GateResult(EARLY)
        result.changed, result.recheck_asks = ['x'], ['x']
        result.recheck, result.recheck_whole = [SCENE, LATER], {SCENE}
        gate._after_commit(project_dir, result, None, '', 'prose', 'redraft', EARLY, False)
        waiting = gate.pending(project_dir)
        assert gate.changed_ids(waiting[SCENE]) is None
        assert gate.changed_ids(waiting[LATER]) == ['x']

    # #789's review SF-2
    def test_a_contradiction_recorded_and_not_accepted(self, project_dir, tmp_path, asking):
        _upstream_change(project_dir, tmp_path, QBook())
        from storyforge.checker import Finding
        gate.record_blocked(project_dir, SCENE, 'recheck', [Finding(
            'contradiction', 'PHY', DESK, EARLY, DIVIDERS, '', 'why')])
        asking()
        plan, why = self._plan(project_dir)
        assert plan is None and 'not accepted, which only a whole reading clears' in why

    def test_a_whole_reading_that_fails_takes_the_tag_off(self, project_dir, tmp_path):
        """`check --pending --open` fails a re-check; the next plain re-check
        must not pass it narrowly past a stop it never read."""
        book = QBook()
        _upstream_change(project_dir, tmp_path, book)
        book.facts = [_fact(DESK, 'Dorren is at her desk')]
        book.findings = [{'kind': 'contradiction', 'code': 'PHY', 'scene_quote': DESK,
                          'established_scene': EARLY, 'fact_id': '', 'explanation': 'why',
                          'established_quote': DIVIDERS}]
        run = book.recheck(project_dir, tmp_path)   # `open`: a whole reading
        assert run.failed == SCENE
        row = gate.pending(project_dir)[SCENE]
        assert row['command'] == gate.RECHECK_FAILED and gate.changed_ids(row) is None


# ============================================================================
# Item 3: an extractor slip on unchanged prose keeps the committed facts
# ============================================================================

class TestSlipKeepsCommittedFacts:
    def test_a_misquote_on_a_recheck_of_unchanged_prose_does_not_block(self, project_dir,
                                                                       tmp_path):
        """#789's third acceptance (a whole reading: the `open` method)."""
        book = QBook()
        _upstream_change(project_dir, tmp_path, book)
        facts_before = _mine(project_dir, SCENE)
        book.extractions = 0
        book.facts = [_fact('Dorren sat at a desk she never had', 'Dorren is at a desk')]
        run = book.recheck(project_dir, tmp_path)
        assert run.passed == [SCENE] and not run.failed
        assert book.extractions == 1   # no second reading (#620's re-extraction)
        assert _mine(project_dir, SCENE) == facts_before
        assert gate.pending(project_dir) == {}

    def test_the_slip_is_said(self, project_dir, tmp_path):
        book = QBook()
        _upstream_change(project_dir, tmp_path, book)
        book.facts = [_fact('Dorren sat at a desk she never had', 'Dorren is at a desk')]
        with patch('storyforge.api._api_request', side_effect=book):
            result, again = gate.gate_unchanged(project_dir, SCENE, command='recheck',
                                                log_dir=str(tmp_path / 's'),
                                                extract_model='m', check_model='m')
        assert again is None and result.passed and not result.committed
        assert result.slips_kept and result.proposed == []
        report = '\n'.join(gate.report_lines(result))
        assert 'the extractor misquoted reading prose unchanged since its last gate' in report
        # why it was read whole is kept beside it (#789's review TD-2)
        assert 'the whole scene read again' in report
        assert result.recheck_mode == gate.KEPT
        assert 'facts committed from this prose then are kept' in report
        assert 'COMMITTED' not in report

    def test_changed_prose_still_stops_on_the_slip(self, project_dir, tmp_path):
        book = QBook()
        _upstream_change(project_dir, tmp_path, book)
        with open(os.path.join(project_dir, 'scenes', f'{SCENE}.md'), 'a',
                  encoding='utf-8') as f:
            f.write('\nShe rolled the maps away.\n')
        book.extractions = 0
        book.facts = [_fact('Dorren sat at a desk she never had', 'Dorren is at a desk')]
        with patch('storyforge.api._api_request', side_effect=book):
            result, again = gate.gate_unchanged(project_dir, SCENE, command='recheck',
                                                log_dir=str(tmp_path / 's'),
                                                extract_model='m', check_model='m')
        assert again is not None and book.extractions == 2   # #620's re-extraction
        assert not result.slips_kept
        # #789's review CR-3: the run kept still says why it was read whole
        assert result.recheck_note == ('the whole scene read again, not only the facts that '
                                       'changed: the check method is open, which asks no '
                                       'questions')

    def _slip_run(self, project_dir, tmp_path, book):
        with patch('storyforge.api._api_request', side_effect=book):
            return gate.gate_unchanged(project_dir, SCENE, command='recheck',
                                       log_dir=str(tmp_path / 's'), extract_model='m',
                                       check_model='m')

    # #789's review CR-2, SF-1
    def test_a_link_to_nothing_is_read_again(self, project_dir, tmp_path):
        book = QBook()
        _upstream_change(project_dir, tmp_path, book)
        book.extractions = 0
        book.facts = [_fact(DESK, 'Dorren is at her desk', supersedes='no-such-fact')]
        result, again = self._slip_run(project_dir, tmp_path, book)
        assert not result.slips_kept and again is not None and book.extractions == 2

    def test_committed_facts_linking_to_a_fact_gone_are_read_again(self, project_dir,
                                                                  tmp_path):
        book = QBook()
        _upstream_change(project_dir, tmp_path, book)
        rows = ledger.load(project_dir)
        for r in rows:
            if r.get('scene_id') == SCENE and ledger.is_commitment(r):
                r['depends_on'] = 'removed-fact'
        ledger.save(project_dir, rows, command='test')
        book.extractions = 0
        book.facts = [_fact('Dorren sat at a desk she never had', 'Dorren is at a desk')]
        result, again = self._slip_run(project_dir, tmp_path, book)
        assert not result.slips_kept and again is not None

    # #789's review TD-1
    def test_what_the_source_check_found_is_not_dropped(self, project_dir, tmp_path,
                                                       monkeypatch):
        book = QBook()
        _upstream_change(project_dir, tmp_path, book)

        def departs(result, *a, **k):
            result.source_departs = [('Dorren is at a desk', 'the source has no desk')]
        monkeypatch.setattr(gate, '_apply_source', departs)
        book.facts = [_fact('Dorren sat at a desk she never had', 'Dorren is at a desk')]
        result, again = self._slip_run(project_dir, tmp_path, book)
        assert not result.slips_kept and again is not None

    # #789's review T-5
    def test_a_slip_beside_a_real_finding_still_blocks(self, project_dir, tmp_path):
        book = QBook()
        _upstream_change(project_dir, tmp_path, book)
        book.facts = [_fact('Dorren sat at a desk she never had', 'Dorren is at a desk')]
        book.findings = [{'kind': 'contradiction', 'code': 'PHY', 'scene_quote': DESK,
                          'established_scene': EARLY, 'fact_id': '', 'explanation': 'why',
                          'established_quote': DIVIDERS}]
        result, _ = self._slip_run(project_dir, tmp_path, book)
        assert not result.passed and not result.slips_kept

    def test_keeping_clears_the_scenes_old_blocked_rows(self, project_dir, tmp_path):
        from storyforge.checker import Finding
        book = QBook()
        _upstream_change(project_dir, tmp_path, book)
        gate.record_blocked(project_dir, SCENE, 'recheck', [Finding(
            'contradiction', 'PHY', DESK, EARLY, DIVIDERS, '', 'why')])
        book.facts = [_fact('Dorren sat at a desk she never had', 'Dorren is at a desk')]
        result, _ = self._slip_run(project_dir, tmp_path, book)
        assert result.slips_kept and gate.blocked(project_dir).get(SCENE) is None

    def test_an_advisor_check_still_reads_again(self, project_dir, tmp_path):
        book = QBook()
        _upstream_change(project_dir, tmp_path, book)
        gate.clear_pending(project_dir, SCENE)
        book.extractions = 0
        book.facts = [_fact('Dorren sat at a desk she never had', 'Dorren is at a desk')]
        with patch('storyforge.api._api_request', side_effect=book):
            result, again = gate.gate_unchanged(project_dir, SCENE, command='advisor',
                                                log_dir=str(tmp_path / 's'),
                                                extract_model='m', check_model='m')
        assert again is not None and not result.slips_kept


# ============================================================================
# The listing: which facts changed, kept and merged
# ============================================================================

class TestChangedTag:
    def test_a_new_listing_is_tagged(self, project_dir):
        assert gate.mark_recheck(project_dir, SCENE, 're-check: x', ['a', 'b'])
        assert gate.changed_ids(gate.pending(project_dir)[SCENE]) == ['a', 'b']

    def test_a_second_change_adds_its_facts(self, project_dir):
        gate.mark_recheck(project_dir, SCENE, 're-check: x', ['a'])
        assert not gate.mark_recheck(project_dir, SCENE, 're-check: y', ['b', 'a'])
        row = gate.pending(project_dir)[SCENE]
        assert gate.changed_ids(row) == ['a', 'b'] and row['reason'].startswith('re-check: x')

    def test_an_untagged_listing_stays_untagged(self, project_dir):
        gate.mark_pending(project_dir, SCENE, gate.RECHECK, 're-check: before #789')
        gate.mark_recheck(project_dir, SCENE, 're-check: y', ['b'])
        assert gate.changed_ids(gate.pending(project_dir)[SCENE]) is None

    def test_a_change_naming_nothing_widens_it(self, project_dir):
        gate.mark_recheck(project_dir, SCENE, 're-check: x', ['a'])
        gate.mark_recheck(project_dir, SCENE, 're-check: a rejection', None)
        row = gate.pending(project_dir)[SCENE]
        assert gate.changed_ids(row) is None and row['reason'] == 're-check: x'

    def test_another_listing_is_left_alone(self, project_dir):
        gate.mark_pending(project_dir, SCENE, 'advisor', 'not checked')
        assert not gate.mark_recheck(project_dir, SCENE, 're-check: x', ['a'])
        assert gate.pending(project_dir)[SCENE] == {'scene_id': SCENE, 'command': 'advisor',
                                                    'reason': 'not checked'}

    def test_kept_while_a_recheck_and_dropped_after(self, project_dir):
        gate.mark_recheck(project_dir, SCENE, 're-check: x', ['a'])
        gate.mark_pending(project_dir, SCENE, gate.RECHECK_FAILED, 're-check did not pass')
        assert gate.changed_ids(gate.pending(project_dir)[SCENE]) == ['a']
        gate.mark_pending(project_dir, SCENE, gate.RECHECK, 're-check: accepted')
        assert gate.changed_ids(gate.pending(project_dir)[SCENE]) == ['a']
        gate.mark_pending(project_dir, SCENE, 'advisor', 'not checked')
        row = gate.pending(project_dir)[SCENE]
        assert gate.changed_ids(row) is None and '[changed:' not in row['reason']

    def test_a_rejection_reads_the_whole_scene(self, project_dir):
        from storyforge import cmd_audit
        gate.mark_recheck(project_dir, SCENE, 're-check: x', ['a'])
        cmd_audit._list_rejected(project_dir, {'f1': {'scene': EARLY, 'revise': False,
                                                      'recheck': [SCENE]}})
        assert gate.changed_ids(gate.pending(project_dir)[SCENE]) is None


class TestAcceptTags:
    """#789's review T-3: facts coming into force on `check --accept` list
    their dependents tagged with them (`_list_for_force`)."""

    def _force(self, project_dir, ids, moved=()):
        return gate._list_for_force(project_dir, EARLY, ledger.load(project_dir), ids,
                                    ledger.scene_order(project_dir), moved=list(moved))

    def test_a_new_listing_is_tagged_with_the_facts(self, project_dir, tmp_path):
        _upstream_change(project_dir, tmp_path, QBook())
        [new] = _ids(project_dir, 'Dorren holds steel dividers')
        gate.clear_pending(project_dir, SCENE)
        assert SCENE in self._force(project_dir, [new])
        assert gate.changed_ids(gate.pending(project_dir)[SCENE]) == [new]

    def test_a_tagged_listing_adds_them(self, project_dir, tmp_path):
        _upstream_change(project_dir, tmp_path, QBook())
        [new] = _ids(project_dir, 'Dorren holds steel dividers')
        gate.clear_pending(project_dir, SCENE)
        gate.mark_recheck(project_dir, SCENE, 're-check: earlier', ['earlier-fact'])
        self._force(project_dir, [new])
        assert gate.changed_ids(gate.pending(project_dir)[SCENE]) == ['earlier-fact', new]

    def test_a_moved_end_reads_the_whole_scene(self, project_dir, tmp_path):
        _upstream_change(project_dir, tmp_path, QBook())
        gate.clear_pending(project_dir, SCENE)
        self._force(project_dir, ['nothing-depends'], moved=[SCENE])
        assert gate.changed_ids(gate.pending(project_dir)[SCENE]) is None


class TestRecheckAsks:
    def test_a_new_fact_about_another_subject_is_not_asked(self):
        result = gate.GateResult(EARLY)
        result.changed = ['old']
        result.proposed = [{'id': 'new', 'subject': 'dorren-hayle'},
                           {'id': 'other', 'subject': 'tessa'},
                           {'id': 'kept', 'subject': 'dorren-hayle'}]
        old = [{'id': 'old', 'subject': 'Dorren-Hayle'}, {'id': 'kept', 'subject': 'x'}]
        assert gate._recheck_asks(result, old, [], []) == ['old', 'new']

    def test_a_rejected_fact_asks_for_a_whole_reading(self):
        result = gate.GateResult(EARLY)
        result.changed = ['old']
        assert gate._recheck_asks(result, [], [], ['old']) is None
