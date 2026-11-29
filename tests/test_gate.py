"""Tests for storyforge.gate: extract → halt → check → commit for one scene.
The API is mocked at `api._api_request`: a request with tools is the
checker, one whose schema asks for `verdicts` the persistence check, any
other extraction."""

import copy
import json
import re
import os
from unittest.mock import patch

import pytest

from storyforge import checker, gate, ledger
from storyforge.gate import GateError, gate_scene

SCENE = 'act1-sc02'
HERE = 'population four hundred and twelve at last census'



def _prompt_text(content) -> str:
    """A user message's text, whether sent as a string or as blocks (the
    checker's reading 2 sends its note as a block of its own, #741)."""
    return content if isinstance(content, str) else ''.join(b.get('text', '') for b in content)


@pytest.fixture(autouse=True)
def _pure_prose_scenes(request):
    """Scene files are pure prose (the gate refuses frontmatter); the shared
    fixture's older scenes still carry it."""
    if 'project_dir' not in request.fixturenames:
        return
    import glob
    import re as _re
    for path in glob.glob(os.path.join(request.getfixturevalue('project_dir'), 'scenes', '*.md')):
        with open(path, encoding='utf-8') as f:
            text = f.read()
        stripped = _re.sub(r'\A---\n.*?\n---\n\s*', '', text, flags=_re.S)
        if stripped != text:
            with open(path, 'w', encoding='utf-8') as f:
                f.write(stripped)

def _text(payload, stop='end_turn'):
    return {'stop_reason': stop, 'model': 'claude-opus-5-5',
            'content': [{'type': 'text', 'text': json.dumps(payload)}],
            'usage': {'input_tokens': 1, 'output_tokens': 1}}


def _commitment(**over):
    c = {'type': 'world', 'subject': '', 'statement': "Tarren's Hollow had 412 people",
         'quote': HERE, 'mutable': 'fixed', 'supersedes': '', 'ends': []}
    c.update(over)
    return c


def _contradiction():
    return {'kind': 'contradiction', 'code': 'TIM', 'scene_quote': HERE,
            'established_scene': 'act1-sc01', 'fact_id': '', 'explanation': 'why',
            'established_quote': 'Dorren Hayle pressed the brass calipers against the vellum'}


def _persistence_reply(body, drop=()):
    """The persistence check's answer: every numbered fact lasts, except the
    statements in `drop`."""
    import re
    prompt = _prompt_text(body['messages'][0]['content'])
    items = re.findall(r'^(\d+)\. \[[^\]]*\] [^:]*: (.*?)(?: — "|$)', prompt, re.M)
    return _text({'verdicts': [{'n': int(n), 'persists': st not in drop, 'why': 'w'}
                               for n, st in items]})


def _is_persistence(body):
    schema = (body.get('output_config') or {}).get('format', {}).get('schema', {})
    return 'verdicts' in schema.get('properties', {})


def _with_persistence(fake, drop=()):
    """`fake`, with the persistence check answered first (every fact lasts,
    except the statements in `drop`)."""
    def route(path, body, **k):
        if _is_persistence(body):
            return _persistence_reply(body, drop)
        return fake(path, body, **k)
    return route


def _gate(project_dir, tmp_path, commitments=(), findings=(), kept=(), cleared=None,
          drop=(), ended=None, **kw):
    """`cleared`: the disputes the check clears; None clears every one it
    is asked about (a request with disputes asks for `cleared`). `drop`:
    statements the persistence check says don't last."""
    def fake(path, body, **k):
        if 'tools' in body:
            reply = {'findings': list(findings), 'kept': list(kept)}
            # one schema for every scene (#741): answer the sections asked
            prompt = _prompt_text(body['messages'][0]['content'])
            if '## Facts the plan recorded that this scene may change' in prompt:
                asked = [line.split(':')[0][2:] for line in prompt.split(
                    'may change\n\n')[1].split('\n\n')[1].split('\n') if line.startswith('- ')]
                reply['cleared'] = asked if cleared is None else list(cleared)
            if '## States this scene may end' in prompt:
                claims = re.findall(r'^- (\S+): the plan records .*; extraction read it ending',
                                    prompt, re.M)
                reply['ended'] = claims if ended is None else list(ended)
            return _text(reply)
        return _text({'commitments': list(commitments)})
    with patch('storyforge.api._api_request', side_effect=_with_persistence(fake, drop)):
        return gate_scene(project_dir, SCENE, command=kw.pop('command', 'draft'),
                          log_dir=str(tmp_path / 'logs'), extract_model='m',
                          check_model='m', **kw)


class TestASlipMadeAgainIsHeld:
    """E4's re-record (#784): `waking-hank`, `waking-maren` and
    `missing-persons` stopped on a quote extraction gave twice not as the
    prose has it ("she had to look at" for "she'd had to look at", "had
    not" for "hadn't", "knows" for "knew"). The re-extraction (#598) read
    the same prose and made the same slip; the scene stopped on the gate's
    own extraction. Now the second reading's slipped fact is held back:
    not recorded, said in a NOTE, and the scene isn't stopped for it."""
    # waking-maren, run 3: the prose has "she'd had to look at"
    SLIP = 'a week of photographs she had to look at long enough to describe'

    def _slipped(self):
        return _commitment(statement='Maren worked the Arndt hearing', quote=self.SLIP)

    def test_the_second_reading_holds_the_slipped_fact_back(self, project_dir, tmp_path):
        before = {r['id'] for r in ledger.load(project_dir)}
        result = _gate(project_dir, tmp_path, [_commitment(), self._slipped()],
                       hold_slips=True)
        assert result.passed and result.committed and result.unresolved == []
        added = [r for r in ledger.load(project_dir) if r['id'] not in before]
        assert [r['quote'] for r in added] == [HERE]
        held_id = f'{SCENE}--maren-worked-the-arndt-hearing'
        assert result.slips_held == [f'{held_id}: "{self.SLIP[:60].rstrip()}…" is not in '
                                     f'the scene']
        assert any(line.startswith('NOTE (not recorded: extraction misquoted these again')
                   and held_id in line for line in gate.report_lines(result))
        assert gate.blocking_lines(gate.report_lines(result)) == []

    def test_the_first_reading_still_stops_on_it(self, project_dir, tmp_path):
        result = _gate(project_dir, tmp_path, [_commitment(), self._slipped()])
        assert result.unresolved and not result.passed and result.slips_held == []

    def test_a_held_fact_still_halts(self, project_dir, tmp_path):
        """Holding a slip back keeps every finding: a fixed fact the slipped
        reading supersedes still halts."""
        rows = ledger.load(project_dir)
        rows.append(dict({c: '' for c in ledger.COLUMNS}, id='eyes', type='trait',
                         statement='Her eyes are grey', origin='prose', status='binding',
                         mutable='fixed', introduced_by='draft', scene_id='act1-sc01'))
        ledger.save(project_dir, rows, command='test')
        result = _gate(project_dir, tmp_path,
                       [_commitment(quote=self.SLIP, supersedes='eyes')], hold_slips=True)
        assert [h.kind for h in result.halts] == ['supersedes-fixed']
        assert not result.passed and not result.committed and result.slips_held

    def test_gate_and_fix_passes_a_scene_whose_extraction_slips_twice(
            self, project_dir, tmp_path):
        prose = open(os.path.join(project_dir, 'scenes', f'{SCENE}.md')).read()
        commitments = [_commitment(), self._slipped()]

        def fake(path, body, **k):
            if 'tools' in body:
                return _text({'findings': [], 'kept': []})
            return _text({'commitments': commitments})
        with patch('storyforge.api._api_request', side_effect=_with_persistence(fake)):
            out = gate.gate_and_fix(project_dir, SCENE, command='draft', prose=prose,
                                    log_dir=str(tmp_path / 'logs'), extract_model='m',
                                    check_model='m', fix_model='m')
        assert out.result.passed and out.result.committed and not out.fixed
        assert out.reextraction.outcome == gate.REGATE_PASSED
        assert out.reextraction.held == out.result.slips_held != []
        assert 'held back, not recorded' in out.reextraction.summary()

    def test_a_fix_recheck_carrying_a_held_reading_holds_it_again(self, project_dir, tmp_path):
        """#736: a fix's re-check carries the run before's replies and rebuilds
        its rows by code, the slipped one too; the retry has been had, so it
        stays held rather than stopping the re-check."""
        held = _gate(project_dir, tmp_path, [_commitment(), self._slipped()],
                     findings=[_contradiction()], hold_slips=True)
        assert not held.passed and held.slips_held
        again = _gate(project_dir, tmp_path, [_commitment(), self._slipped()], carry=held)
        assert again.unresolved == [] and again.slips_held == held.slips_held
        assert again.passed


class TestCommit:
    def test_a_clean_scene_commits_its_commitments(self, project_dir, tmp_path):
        result = _gate(project_dir, tmp_path, [_commitment()])
        assert result.passed and result.committed
        rows = ledger.load(project_dir)
        mine = [r for r in rows if r['scene_id'] == SCENE and ledger.is_commitment(r)]
        assert [(r['introduced_by'], r['quote']) for r in mine] == [('draft', HERE)]

    def test_a_redraft_replaces_the_scenes_earlier_commitments(self, project_dir, tmp_path):
        _gate(project_dir, tmp_path, [_commitment()])
        _gate(project_dir, tmp_path, [_commitment(statement='Hollow is gone')],
              command='redraft')
        mine = [r for r in ledger.load(project_dir)
                if r['scene_id'] == SCENE and ledger.is_commitment(r)]
        assert [(r['statement'], r['introduced_by']) for r in mine] == [
            ('Hollow is gone', 'redraft')]

    def test_a_kept_promise_fills_the_registry_quote(self, project_dir, tmp_path):
        result = _gate(project_dir, tmp_path,
                       kept=[{'fact_id': 'village-vanished', 'quote': HERE}])
        assert result.quotes_filled == ['village-vanished']
        row = next(r for r in ledger.load(project_dir) if r['id'] == 'village-vanished')
        assert row['quote'] == HERE

    def test_the_audit_log_names_the_command(self, project_dir, tmp_path):
        from storyforge import audit
        _gate(project_dir, tmp_path, [_commitment()], command='revise')
        assert any(e['command'] == 'revise' for e in audit.read_log(project_dir))


class TestNothingWrittenUnlessClean:
    def _unchanged(self, project_dir, before):
        assert ledger.load(project_dir) == before

    def test_a_finding_blocks_the_commit(self, project_dir, tmp_path):
        before = ledger.load(project_dir)
        result = _gate(project_dir, tmp_path, [_commitment()], findings=[_contradiction()])
        assert not result.passed and not result.committed
        assert [f.code for f in result.findings] == ['TIM']
        self._unchanged(project_dir, before)

    def test_superseding_a_fixed_commitment_halts(self, project_dir, tmp_path):
        rows = ledger.load(project_dir)
        rows.append(dict({c: '' for c in ledger.COLUMNS}, id='eyes', type='trait',
                         statement='Her eyes are grey', origin='prose', status='binding',
                         mutable='fixed', introduced_by='draft', scene_id='act1-sc01'))
        ledger.save(project_dir, rows, command='test')
        before = ledger.load(project_dir)
        result = _gate(project_dir, tmp_path, [_commitment(supersedes='eyes')])
        assert [h.kind for h in result.halts] == ['supersedes-fixed']
        self._unchanged(project_dir, before)

    @pytest.mark.parametrize('recorded_here', [False, True])
    def test_extraction_superseding_a_registry_fact_goes_to_the_checker(
            self, project_dir, tmp_path, recorded_here):
        """Ben, 2026-10-30 (E4 run 2): extraction marks added detail as
        superseding a registry fact, which stopped write at 8 of 23 scenes.
        The link isn't applied; the checker rules on it (#450 review)."""
        rows = ledger.load(project_dir)
        target = next(r for r in rows if not ledger.is_commitment(r))
        if recorded_here:
            target['scene_id'] = SCENE
            ledger.save(project_dir, rows, command='test')
        result = _gate(project_dir, tmp_path, [_commitment(supersedes=target['id'])])
        assert result.halts == [] and result.committed
        assert [d.fact_id for d in result.check.cleared] == [target['id']]
        assert result.proposed[0]['supersedes'] == ''
        assert any(target['id'] in line and target['statement'] in line
                   for line in gate.report_lines(result) if line.startswith('NOTE (plan fact'))

    def test_a_dispute_the_checker_gives_no_ruling_on_is_advisory(self, project_dir, tmp_path):
        """E4's re-record (#784): `eleven-days` stopped in runs 2 and 3 on
        `UNRULED` alone: extraction read Hank's exhaustion (a plan state
        that ends at `come-inside`) ending in the scene, and the check gave
        no ruling. Ben (2026-11-27): an unruled dispute is advisory:
        reported, listed in gate-advisory.csv, never a stop or sent to the
        fix. The plan's fact stands (the end is not applied)."""
        rows = ledger.load(project_dir)
        rows.append(dict({c: '' for c in ledger.COLUMNS}, id='exhaustion-hank',
                         type='physical', statement='Profound physical exhaustion from '
                         'sleeplessness and somatic strain', origin='plan', status='binding',
                         mutable='state', introduced_by='briefs', scene_id='act1-sc01',
                         resolves='act2-sc01'))
        ledger.save(project_dir, rows, command='test')
        result = _gate(project_dir, tmp_path, [_commitment(ends=['exhaustion-hank'])],
                       cleared=[])
        assert [d.fact_id for d in result.unruled] == ['exhaustion-hank']
        assert result.passed and result.committed
        plan = {r['id']: r for r in ledger.load(project_dir)}['exhaustion-hank']
        assert plan['resolves'] == 'act2-sc01'
        lines = gate.report_lines(result)
        assert gate.blocking_lines(lines) == []
        assert any(line.startswith('ADVISORY (an unruled dispute') and 'exhaustion-hank' in line
                   for line in lines)
        assert gate.problems_to_fix(result) == []
        assert gate.can_commit_provisionally(result) == 'it was committed'
        [row] = gate.advisories(project_dir)[SCENE]
        assert row['source'] == 'exhaustion-hank' and gate.is_unruled_row(row)
        summary = gate.advisory_summary(project_dir)
        assert any('plan fact(s) the scene may change' in line for line in summary)
        assert any(line.startswith(f'  {SCENE}: ') and 'exhaustion-hank' in line
                   for line in summary)

    def test_an_unruled_dispute_is_listed_apart_from_promises(self, project_dir):
        """It is neither a broken promise nor a knowledge finding: the
        summary and status list it on its own."""
        from storyforge import cmd_status, status
        from storyforge.checker import Dispute, Finding
        promise = Finding('broken-promise', 'PRM', '', '', 'Finds the map', 'key_actions',
                          'not delivered')
        d = Dispute('exhaustion-hank', 'Profound physical exhaustion',
                    'the state ends in this scene (the plan says it ends at come-inside)')
        gate.record_advisory(project_dir, SCENE, 'draft', [promise], prose='x', unruled=[d])
        summary = gate.advisory_summary(project_dir)
        assert summary[0].startswith('WARNING: 1 broken promise(s)') and 'PRM' in summary[1]
        assert summary[2].startswith('WARNING: 1 plan fact(s) the scene may change')
        assert 'UNRULED: the scene may change the plan\'s exhaustion-hank' in summary[3]
        rows, _ = status.gate_advisory(project_dir)
        out = cmd_status.render_human({
            'phase': 'drafting', 'phase_declared': '', 'phase_matches_yaml': True,
            'ladder': [], 'voice': None, 'next': {'action': 'x', 'command': '', 'reason': ''},
            'then': None, 'blockers': [], 'advisory': rows})
        assert 'ADVISORY: 1 broken promise(s)' in out
        assert 'ADVISORY: 1 plan fact(s) the scene may change' in out

    def test_an_unruled_dispute_beside_a_finding_does_not_go_to_the_fix(
            self, project_dir, tmp_path):
        rows = ledger.load(project_dir)
        target = next(r for r in rows if not ledger.is_commitment(r))
        result = _gate(project_dir, tmp_path, [_commitment(supersedes=target['id'])],
                       findings=[_contradiction()], cleared=[])
        assert [d.fact_id for d in result.unruled] == [target['id']]
        assert not result.passed   # the finding stops it
        assert not any('extraction thinks the scene changes this' in p
                       for p in gate.problems_to_fix(result))

    def test_a_dispute_ruled_a_contradiction_is_a_finding(self, project_dir, tmp_path):
        rows = ledger.load(project_dir)
        target = next(r for r in rows if not ledger.is_commitment(r))
        finding = dict(_contradiction(), established_scene='', fact_id=target['id'],
                       established_quote=target['statement'])
        result = _gate(project_dir, tmp_path, [_commitment(supersedes=target['id'])],
                       findings=[finding], cleared=[])
        assert result.unruled == [] and len(result.findings) == 1 and not result.passed

    def test_a_checker_finding_against_a_registry_fact_still_blocks(self, project_dir, tmp_path):
        rows = ledger.load(project_dir)
        reg = next(r for r in rows if not ledger.is_commitment(r))
        finding = dict(_contradiction(), established_scene='', fact_id=reg['id'],
                       established_quote=reg['statement'])
        before = ledger.load(project_dir)
        result = _gate(project_dir, tmp_path, [_commitment()], findings=[finding])
        assert not result.passed and ledger.load(project_dir) == before


class TestEnds:
    def _state(self, project_dir, rid, writer):
        rows = ledger.load(project_dir)
        rows.append(dict({c: '' for c in ledger.COLUMNS}, id=rid, type='physical',
                         statement=rid, origin='prose', status='binding', mutable='state',
                         introduced_by=writer, scene_id='act1-sc01'))
        ledger.save(project_dir, rows, command='test')

    @pytest.mark.parametrize('writer', ['commitments', 'draft'])
    def test_ending_a_commitment_state_sets_its_resolves(self, project_dir, tmp_path, writer):
        self._state(project_dir, 'bleeding', writer)
        result = _gate(project_dir, tmp_path, [_commitment(ends=['bleeding'])])
        assert result.committed
        assert {r['id']: r for r in ledger.load(project_dir)}['bleeding']['resolves'] == SCENE

    def test_ending_a_state_a_later_scene_ended_moves_its_end_here(
            self, project_dir, tmp_path):
        """#621 (Telemachy): a re-gate gave scene 2's belief a new id, a later
        scene's re-check ended it, and scene 3, which ends it in the book,
        stopped on `ends again`. A state ends at its first end in reading
        order; the later scene is listed for a re-check."""
        self._state(project_dir, 'bleeding', 'draft')
        rows = ledger.load(project_dir)
        next(r for r in rows if r['id'] == 'bleeding')['resolves'] = 'act2-sc01'
        ledger.save(project_dir, rows, command='test')
        result = _gate(project_dir, tmp_path, [_commitment(ends=['bleeding'])])
        assert result.committed and not result.unresolved
        assert {r['id']: r for r in ledger.load(project_dir)}['bleeding']['resolves'] == SCENE
        assert result.problems['ends moved'] == [f'{SCENE}: bleeding (was: act2-sc01)']
        assert 'bleeding' in result.changed
        # the scene that ended it before is re-checked (#622's review)
        assert 'act2-sc01' in result.recheck
        assert gate.pending(project_dir)['act2-sc01']['command'] == gate.RECHECK
        assert any(line.startswith('NOTE (a state a later scene ended')
                   for line in gate.report_lines(result))

    def test_ending_a_registry_state_goes_to_the_checker_and_is_not_applied(
            self, project_dir, tmp_path):
        self._state(project_dir, 'limp', 'extract')
        result = _gate(project_dir, tmp_path, [_commitment(ends=['limp'])])
        assert result.halts == [] and result.committed
        assert [d.fact_id for d in result.check.cleared] == ['limp']
        assert 'ends in this scene' in result.check.cleared[0].claim
        assert {r['id']: r for r in ledger.load(project_dir)}['limp']['resolves'] == ''


class TestFailsLoud:
    def test_an_extraction_cut_off_raises(self, project_dir, tmp_path):
        def fake(path, body, **k):
            return _text({'commitments': []}, stop='max_tokens')
        with patch('storyforge.api._api_request', side_effect=_with_persistence(fake)), \
                pytest.raises(GateError, match='extraction failed'):
            gate_scene(project_dir, SCENE, command='draft', log_dir=str(tmp_path),
                       extract_model='m', check_model='m')

    def test_a_failed_check_raises(self, project_dir, tmp_path):
        def fake(path, body, **k):
            if 'tools' in body:
                return {'stop_reason': 'refusal', 'content': [], 'usage': {}}
            return _text({'commitments': []})
        before = ledger.load(project_dir)
        with patch('storyforge.api._api_request', side_effect=_with_persistence(fake)), \
                pytest.raises(GateError, match='refused'):
            gate_scene(project_dir, SCENE, command='draft', log_dir=str(tmp_path),
                       extract_model='m', check_model='m')
        assert ledger.load(project_dir) == before

    @pytest.mark.parametrize('command', ['commitments', 'hone', ''])
    def test_only_gate_commands(self, project_dir, tmp_path, command):
        with pytest.raises(ValueError, match='command must be'):
            gate_scene(project_dir, SCENE, command=command, log_dir=str(tmp_path))

    def test_empty_prose_raises(self, project_dir, tmp_path):
        with pytest.raises(GateError, match='no prose'):
            gate_scene(project_dir, SCENE, command='draft', prose='  \n', log_dir=str(tmp_path))


def test_gate_commands_are_commitment_writers():
    assert set(gate.GATE_COMMANDS) < set(ledger.COMMITMENT_WRITERS)
    assert ledger.COMMITMENTS_PASS not in gate.GATE_COMMANDS


class TestReview439:
    """Fixes from #439's review."""

    def test_an_unverified_finding_blocks_the_commit(self, project_dir, tmp_path):
        before = ledger.load(project_dir)
        bad = dict(_contradiction(), established_quote='words act1-sc01 never says')
        result = _gate(project_dir, tmp_path, [_commitment()], findings=[bad])
        assert result.unverified and not result.findings
        assert not result.passed and ledger.load(project_dir) == before

    def test_a_redraft_is_checked_without_its_earlier_commitments(self, project_dir, tmp_path):
        _gate(project_dir, tmp_path, [_commitment(statement='Hollow had 412 people')])
        seen = []

        def fake(path, body, **k):
            if 'tools' not in body:
                return _text({'commitments': [_commitment(statement='Hollow had 500')]})
            if len(body['messages']) == 1:
                return {'stop_reason': 'tool_use', 'usage': {}, 'content': [
                    {'type': 'tool_use', 'id': 't1', 'name': 'query_ledger',
                     'input': {'subject': '', 'type': 'world', 'text': 'hollow'}}]}
            seen.append(body['messages'][2]['content'][0]['content'])
            return _text({'findings': [], 'kept': []})
        with patch('storyforge.api._api_request', side_effect=_with_persistence(fake)):
            result = gate_scene(project_dir, SCENE, command='redraft', log_dir=str(tmp_path),
                                extract_model='m', check_model='m')
        assert result.committed
        assert '412' not in seen[0]

    def test_a_redraft_clears_the_ends_its_earlier_version_set(self, project_dir, tmp_path):
        TestEnds()._state(project_dir, 'bleeding', 'draft')
        _gate(project_dir, tmp_path, [_commitment(ends=['bleeding'])])
        _gate(project_dir, tmp_path, [_commitment()], command='redraft')
        assert {r['id']: r for r in ledger.load(project_dir)}['bleeding']['resolves'] == ''

    def test_an_unresolved_extraction_problem_blocks_the_commit(self, project_dir, tmp_path):
        before = ledger.load(project_dir)
        result = _gate(project_dir, tmp_path, [_commitment(quote='words the scene lacks')])
        assert result.unresolved == [f'quote: {SCENE}: {result.proposed[0]["id"]}']
        assert not result.passed and ledger.load(project_dir) == before

    def test_a_ledger_changed_during_the_gate_is_not_overwritten(self, project_dir, tmp_path):
        def fake(path, body, **k):
            if 'tools' in body:
                rows = ledger.load(project_dir)
                rows[0]['statement'] = 'edited meanwhile'
                ledger.save(project_dir, rows, command='hand')
                return _text({'findings': [], 'kept': []})
            return _text({'commitments': [_commitment()]})
        with patch('storyforge.api._api_request', side_effect=_with_persistence(fake)), \
                pytest.raises(GateError, match='changed while'):
            gate_scene(project_dir, SCENE, command='draft', log_dir=str(tmp_path),
                       extract_model='m', check_model='m')
        assert ledger.load(project_dir)[0]['statement'] == 'edited meanwhile'

    @pytest.mark.parametrize('fail_on', ['extract', 'check'])
    def test_an_api_failure_is_a_gate_error(self, project_dir, tmp_path, fail_on):
        def fake(path, body, **k):
            if ('tools' in body) == (fail_on == 'check'):
                raise RuntimeError('API returned HTTP 500')
            return _text({'commitments': []})
        with patch('storyforge.api._api_request', side_effect=_with_persistence(fake)), \
                pytest.raises(GateError, match='HTTP 500'):
            gate_scene(project_dir, SCENE, command='draft', log_dir=str(tmp_path),
                       extract_model='m', check_model='m')

    def test_facts_tied_to_no_scene_are_reported(self, project_dir, tmp_path):
        rows = ledger.load(project_dir)
        rows[0]['scene_id'] = 'renamed-scene'
        ledger.save(project_dir, rows, command='test')
        result = _gate(project_dir, tmp_path, [_commitment()])
        assert result.problems['unplaced'] == [rows[0]['id']]


class TestPersistence:
    """The second question on extracted facts: does it last beyond the scene?"""

    def test_a_fact_that_does_not_last_is_not_committed_and_is_reported(
            self, project_dir, tmp_path):
        staging = _commitment(statement='Dorren sets the cup down on the left',
                              mutable='state')
        result = _gate(project_dir, tmp_path, [_commitment(), staging],
                       drop={'Dorren sets the cup down on the left'})
        assert result.committed
        assert [r['statement'] for r in result.proposed] == ["Tarren's Hollow had 412 people"]
        assert result.dropped == [('Dorren sets the cup down on the left', 'w')]
        assert any(line.startswith('NOTE (not recorded, judged not to last')
                   for line in gate.report_lines(result))
        assert 'cup' not in ' '.join(r['statement'] for r in ledger.load(project_dir))

    def test_a_fact_that_changes_another_is_not_asked_about(self, project_dir, tmp_path):
        TestEnds()._state(project_dir, 'bleeding', 'draft')
        asked = []

        def fake(path, body, **k):
            if _is_persistence(body):
                asked.append(body['messages'][0]['content'])
                return _persistence_reply(body, drop={'The bleeding stopped'})
            if 'tools' in body:
                return _text({'findings': [], 'kept': []})
            return _text({'commitments': [_commitment(statement='The bleeding stopped',
                                                      ends=['bleeding'])]})
        with patch('storyforge.api._api_request', side_effect=fake):
            result = gate_scene(project_dir, SCENE, command='draft', log_dir=str(tmp_path),
                                extract_model='m', check_model='m')
        assert asked == [] and result.dropped == []
        assert [r['statement'] for r in result.proposed] == ['The bleeding stopped']

    @pytest.mark.parametrize('reply', [
        {'verdicts': []},                                              # one unanswered
        {'verdicts': [{'n': 1, 'persists': True, 'why': ''}] * 2},     # answered twice
        {'verdicts': [{'n': 2, 'persists': True, 'why': ''}]},         # out of range
    ])
    def test_a_reply_that_does_not_answer_each_fact_once_is_a_gate_error(
            self, project_dir, tmp_path, reply):
        before = ledger.load(project_dir)

        def fake(path, body, **k):
            if _is_persistence(body):
                return _text(reply)
            return _text({'commitments': [_commitment()]})
        with patch('storyforge.api._api_request', side_effect=fake), \
                pytest.raises(GateError, match='persistence check failed'):
            gate_scene(project_dir, SCENE, command='draft', log_dir=str(tmp_path),
                       extract_model='m', check_model='m')
        assert ledger.load(project_dir) == before


class TestRecheck:
    """Phase 4 (docs/plans/2026-10-31-phase4-safe-revision-design.md §3): a
    redraft is no longer refused for what leans on it; what it changed lists
    the later scenes that depend on it, and `recheck_pending` re-gates them."""
    LATER = 'act2-sc01'

    def _mine(self, project_dir):
        return [r for r in ledger.load(project_dir)
                if r['scene_id'] == SCENE and ledger.is_commitment(r)]

    def _add(self, project_dir, **row):
        rows = ledger.load(project_dir)
        base = dict(rows[0], **{k: '' for k in rows[0]})
        base.update(status='binding', origin='prose', mutable='state', introduced_by='draft')
        base.update(row)
        ledger.save(project_dir, rows + [base], command='test')

    def _commit_with_dependent(self, project_dir, tmp_path):
        _gate(project_dir, tmp_path, [_commitment(subject='tarrens-hollow')])
        old = self._mine(project_dir)[0]
        self._add(project_dir, id='later-fact', scene_id=self.LATER, type='world',
                  subject='tarrens-hollow', statement='The hollow is empty', supersedes=old['id'])
        return old

    def test_the_same_fact_keeps_its_id_and_its_later_end(self, project_dir, tmp_path):
        old = self._commit_with_dependent(project_dir, tmp_path)
        rows = ledger.load(project_dir)
        next(r for r in rows if r['id'] == old['id'])['resolves'] = self.LATER
        ledger.save(project_dir, rows, command='test')
        result = _gate(project_dir, tmp_path, [_commitment(subject='tarrens-hollow')],
                       command='redraft')
        assert result.committed
        mine = self._mine(project_dir)
        assert [(r['id'], r['resolves']) for r in mine] == [(old['id'], self.LATER)]
        assert result.changed == [] and result.recheck == []
        assert gate.pending(project_dir) == {}

    def test_a_dependent_found_only_by_a_registry_alias_is_listed(self, project_dir, tmp_path):
        """The gate passes the registry names (#474): "Hayle" is an alias of
        dorren-hayle, and nothing else ties the later fact to it."""
        _gate(project_dir, tmp_path, [_commitment(subject='dorren-hayle', type='physical',
                                                  statement='Dorren has a limp')])
        self._add(project_dir, id='later-fact', scene_id=self.LATER, type='knowledge',
                  subject='tessa-merrin', statement='Tessa saw Hayle walk without help')
        result = _gate(project_dir, tmp_path, [_commitment(
            subject='dorren-hayle', type='physical', statement='Dorren walks well')],
            command='redraft')
        assert self.LATER in result.recheck and result.name_notes == []

    def test_a_missing_registry_is_reported(self, project_dir, tmp_path):
        _gate(project_dir, tmp_path, [_commitment(subject='tarrens-hollow')])
        os.remove(os.path.join(project_dir, 'reference', 'locations.csv'))
        result = _gate(project_dir, tmp_path, [_commitment(
            subject='tarrens-hollow', statement='The hollow had 300 people')], command='redraft')
        assert result.changed and any('locations.csv' in n for n in result.name_notes)

    def test_an_unreadable_registry_stops_before_the_model_calls(self, project_dir, tmp_path):
        with open(os.path.join(project_dir, 'reference', 'characters.csv'), 'wb') as f:
            f.write(b'id|name\n\xff\xfe|x\n')
        with patch('storyforge.api._api_request', side_effect=AssertionError('called')):
            with pytest.raises(GateError):
                gate_scene(project_dir, SCENE, command='draft',
                           log_dir=str(tmp_path / 'logs'), extract_model='m', check_model='m')

    def test_a_dropped_fact_lists_its_dependents_for_a_recheck(self, project_dir, tmp_path):
        old = self._commit_with_dependent(project_dir, tmp_path)
        result = _gate(project_dir, tmp_path, [_commitment(
            subject='tarrens-hollow', statement='The hollow had 300 people')], command='redraft')
        assert result.committed
        assert result.changed == [old['id']] and result.recheck == [self.LATER]
        assert gate.pending(project_dir)[self.LATER]['command'] == 'recheck'

    def test_facts_new_to_the_scene_list_nothing(self, project_dir, tmp_path):
        self._add(project_dir, id='later-fact', scene_id=self.LATER, type='world',
                  subject='tarrens-hollow', statement='The hollow is empty')
        result = _gate(project_dir, tmp_path, [_commitment(subject='tarrens-hollow')])
        assert result.committed and result.changed == [] and result.recheck == []

    def test_an_end_this_scene_no_longer_makes_is_a_change(self, project_dir, tmp_path):
        self._add(project_dir, id='early-state', scene_id='act1-sc01', subject='dorren-hayle',
                  type='physical', statement='Dorren is injured', resolves=SCENE)
        self._add(project_dir, id='later-state', scene_id=self.LATER, subject='dorren-hayle',
                  type='physical', statement='Dorren limps')
        result = _gate(project_dir, tmp_path, [_commitment()], command='redraft')
        assert 'early-state' in result.changed and result.recheck == [self.LATER]

    def test_a_scene_waiting_for_another_reason_keeps_its_reason(self, project_dir, tmp_path):
        self._commit_with_dependent(project_dir, tmp_path)
        gate.mark_pending(project_dir, self.LATER, 'draft', 'its own problem')
        _gate(project_dir, tmp_path, [_commitment(
            subject='tarrens-hollow', statement='The hollow had 300 people')], command='redraft')
        assert gate.pending(project_dir)[self.LATER]['reason'] == 'its own problem'

    def test_carried_ids_and_fresh_ids_never_collide(self):
        # extraction's ids never repeat an old one (`_extract`'s `reserved`)
        old = [{'id': 's--b', 'subject': '', 'type': 'world', 'statement': 'B', 'scene_id': 's'}]
        proposed = [{'id': 's--b-2', 'subject': '', 'type': 'world', 'statement': 'A'},
                    {'id': 's--b-3', 'subject': '', 'type': 'world', 'statement': 'B',
                     'supersedes': 's--b-2'},
                    {'id': 's--c', 'subject': '', 'type': 'world', 'statement': 'C',
                     'depends_on': 's--b-3'}]
        gate._carry_ids(proposed, old, [])
        ids = [p['id'] for p in proposed]
        assert ids == ['s--b-2', 's--b', 's--c']
        assert proposed[1]['supersedes'] == 's--b-2'   # it meant the first proposed row
        assert proposed[2]['depends_on'] == 's--b'     # follows its row's carried id

    def test_a_new_row_never_takes_a_kept_rows_id(self):
        """Beowulf B-034: a steady fact kept with its id, and a new fact from
        a changed paragraph that extraction gave the same id (the statements
        begin alike), both came out of the gate as
        'scyld-ship-given-to-sea--scyld-came-to-the-danes-as': the ledger
        then wouldn't load. Since #599 extraction mints it `-2` (the old ids
        are reserved) and `_carry_ids` leaves both ids as they are."""
        kept = {'id': 's--scyld-came', 'subject': 'scyld', 'type': 'trait',
                'statement': 'Scyld came as a foundling', 'scene_id': 's'}
        new = {'id': 's--scyld-came-2', 'subject': 'scyld', 'type': 'physical',
               'statement': 'Scyld came in an unmanned boat'}
        proposed = [dict(kept), new]
        gate._carry_ids(proposed, [kept], [kept['id']])
        assert [p['id'] for p in proposed] == ['s--scyld-came', 's--scyld-came-2']

    def test_two_kept_rows_stating_one_fact_keep_their_own_ids(self):
        """A kept row keeps its id even when an earlier kept row states the
        same fact (a ledger with the fact twice): renaming it would break
        the links to it."""
        a = {'id': 's--a', 'subject': '', 'type': 'world', 'statement': 'A', 'scene_id': 's'}
        b = dict(a, id='s--a-again')
        proposed = [dict(a), dict(b)]
        gate._carry_ids(proposed, [a, b], [a['id'], b['id']])
        assert [p['id'] for p in proposed] == ['s--a', 's--a-again']

    def test_a_new_row_sharing_a_kept_id_keeps_links_to_the_kept_one(self):
        kept = {'id': 's--a', 'subject': '', 'type': 'world', 'statement': 'A',
                'scene_id': 's'}
        proposed = [dict(kept),
                    {'id': 's--a-2', 'subject': '', 'type': 'world', 'statement': 'C'},
                    {'id': 's--d', 'subject': '', 'type': 'world', 'statement': 'D',
                     'depends_on': 's--a-2'}]
        gate._carry_ids(proposed, [kept], [kept['id']])
        assert len({p['id'] for p in proposed}) == 3
        # extraction's link names its own row, never the kept one
        assert proposed[2]['depends_on'] == proposed[1]['id'] == 's--a-2'

    def _recheck(self, project_dir, tmp_path, findings=()):
        def fake(path, body, **k):
            if 'tools' in body:
                return _text({'findings': list(findings), 'kept': []})
            return _text({'commitments': [_commitment(
                type='physical', subject='tessa-merrin', statement='Tessa is cold',
                quote='The edge of the mapped world was not a line on the ground')]})
        with patch('storyforge.api._api_request', side_effect=_with_persistence(fake)):
            return gate.recheck_pending(project_dir, log_dir=str(tmp_path / 'rc'),
                                        extract_model='m', check_model='m')

    def test_a_recheck_that_passes_commits_and_clears(self, project_dir, tmp_path):
        self._add(project_dir, id='old-later', scene_id=self.LATER, subject='tessa-merrin',
                  type='physical', statement='Tessa is warm', introduced_by='redraft')
        gate.mark_pending(project_dir, self.LATER, 'recheck', 're-check: x')
        run = self._recheck(project_dir, tmp_path)
        assert run.passed == [self.LATER] and not run.failed
        assert gate.pending(project_dir) == {}
        later = [r for r in ledger.load(project_dir) if r['scene_id'] == self.LATER
                 and ledger.is_commitment(r)]
        assert [(r['statement'], r['introduced_by']) for r in later] == [
            ('Tessa is cold', 'redraft')]   # the prose's writer is kept

    def test_a_recheck_that_fails_stops_and_stays_pending(self, project_dir, tmp_path):
        gate.mark_pending(project_dir, 'new-x1', 'recheck', 're-check: x')
        gate.mark_pending(project_dir, self.LATER, 'recheck', 're-check: x')
        bad = {'kind': 'contradiction', 'code': 'TIM', 'scene_quote': 'x',
               'established_scene': '', 'established_quote': '', 'fact_id': 'nope',
               'explanation': 'why'}
        run = self._recheck(project_dir, tmp_path, [bad])
        assert run.failed == 'new-x1' and run.passed == []
        assert run.left == [self.LATER]
        row = gate.pending(project_dir)['new-x1']
        assert row['command'] == gate.RECHECK_FAILED and 're-check did not pass' in row['reason']
        # not re-run until the author acts
        assert gate.recheck_queue(project_dir) == [self.LATER]

    def test_over_the_cost_threshold_nothing_runs(self, project_dir, tmp_path, monkeypatch):
        monkeypatch.setenv('STORYFORGE_COST_THRESHOLD', '0.1')
        gate.mark_pending(project_dir, self.LATER, 'recheck', 're-check: x')
        with patch('storyforge.api._api_request', side_effect=AssertionError('spent')):
            run = gate.recheck_pending(project_dir, log_dir=str(tmp_path))
        assert run.over_budget and run.left == [self.LATER] and run.passed == []

    def test_only_recheck_rows_are_rechecked_and_skip_is_honoured(self, project_dir):
        gate.mark_pending(project_dir, 'new-x1', 'draft', 'its own problem')
        gate.mark_pending(project_dir, self.LATER, 'recheck', 'x')
        assert gate.recheck_queue(project_dir) == [self.LATER]
        assert gate.recheck_queue(project_dir, {self.LATER}) == []


class TestRecheckReview468:
    """Fixes from #468's review."""
    LATER = 'act2-sc01'

    _add = TestRecheck._add
    _mine = TestRecheck._mine

    def test_a_change_after_the_sixth_word_is_a_change(self, project_dir, tmp_path):
        """Both statements make the same id (scene + six words): the new fact
        must not take the old one's id, and the change must list dependents."""
        _gate(project_dir, tmp_path, [_commitment(
            subject='tarrens-hollow', statement="Tarren's Hollow had 412 people in spring")])
        old = self._mine(project_dir)[0]
        self._add(project_dir, id='later-fact', scene_id=self.LATER, type='world',
                  subject='', statement='x', supersedes=old['id'])
        result = _gate(project_dir, tmp_path, [_commitment(
            subject='tarrens-hollow', statement="Tarren's Hollow had 412 people in autumn")],
            command='redraft')
        new = self._mine(project_dir)[0]
        assert new['id'] != old['id']
        assert result.changed == [old['id']] and result.recheck == [self.LATER]

    def test_an_end_lists_only_scenes_after_this_one(self, project_dir, tmp_path):
        self._add(project_dir, id='early-state', scene_id='act1-sc01', subject='dorren-hayle',
                  type='physical', statement='Dorren is injured', resolves=SCENE)
        for sid, st in (('act1-sc02', 'Dorren winces'), ('new-x1', 'Dorren limps')):
            self._add(project_dir, id=f'{sid}-state', scene_id=sid, subject='dorren-hayle',
                      type='physical', statement=st)
        result = _gate(project_dir, tmp_path, [_commitment()], command='redraft')
        assert 'early-state' in result.changed
        assert result.recheck == ['new-x1']        # not act1-sc02 itself, nothing earlier

    def test_what_cant_be_rechecked_is_said(self, project_dir, tmp_path):
        from storyforge.elaborate import update_scene
        old = TestRecheck._commit_with_dependent(self, project_dir, tmp_path)
        self._add(project_dir, id='plan-link', scene_id='new-x1', type='world',
                  subject='', statement='y', depends_on=old['id'], introduced_by='hone')
        update_scene(self.LATER, os.path.join(project_dir, 'reference'), {'status': 'cut'})
        result = _gate(project_dir, tmp_path, [_commitment(
            subject='tarrens-hollow', statement='The hollow had 300 people')], command='redraft')
        assert result.recheck == ['new-x1']       # the registry row's scene
        assert result.not_rechecked == [f'{self.LATER} (cut or merged)']
        assert result.dangling == [f'plan-link → {old["id"]}']

    def test_a_gate_error_in_a_recheck_is_listed_failed(self, project_dir, tmp_path, monkeypatch):
        gate.mark_pending(project_dir, self.LATER, 'recheck', 'x')

        def boom(*a, **k):
            raise GateError('extraction failed: HTTP 500')
        monkeypatch.setattr(gate, 'gate_scene', boom)
        run = gate.recheck_pending(project_dir, log_dir=str(tmp_path))
        assert run.failed == self.LATER and 'HTTP 500' in run.why
        assert gate.pending(project_dir)[self.LATER]['command'] == gate.RECHECK_FAILED
        assert run.spent == gate.RECHECK_COST_PER_SCENE   # paid either way

    def test_the_cascade_moves_forward_and_counts_spend(self, project_dir, tmp_path, monkeypatch):
        """Each re-gated scene may list later ones; the run goes on in reading
        order, and the caller's earlier spend counts against the threshold."""
        gate.mark_pending(project_dir, 'act1-sc02', 'recheck', 'x')
        seen = []

        def fake(pd, sid, **k):
            seen.append(sid)
            gate.clear_pending(pd, sid)
            if sid == 'act1-sc02':
                gate.mark_pending(pd, self.LATER, 'recheck', 'listed by act1-sc02')
            r = gate.GateResult(sid, check=None)
            r.committed = True
            return r
        monkeypatch.setattr(gate, 'gate_scene', fake)
        monkeypatch.setattr(gate, '_writer', lambda pd, sid: 'draft')
        run = gate.recheck_pending(project_dir, log_dir=str(tmp_path), spent_before=1.0)
        assert seen == ['act1-sc02', self.LATER] and run.passed == seen
        assert run.spent == pytest.approx(1.0 + 2 * gate.RECHECK_COST_PER_SCENE)
        monkeypatch.setenv('STORYFORGE_COST_THRESHOLD', '1.0')
        gate.mark_pending(project_dir, self.LATER, 'recheck', 'x')
        run = gate.recheck_pending(project_dir, log_dir=str(tmp_path), spent_before=0.9)
        assert run.over_budget and seen == ['act1-sc02', self.LATER]


class TestRecheckReextracts:
    """#620 (Telemachy, 2026-11-07): a re-check's extractor joined two
    sentences across a dialogue tag into one quote; the re-check stopped and
    left 27 later scenes pending. A re-check (and `check --pending`) whose
    run only the extractor's slips stopped gates the same prose once more."""
    LATER = 'act2-sc01'

    def _misquote(self, sid):
        r = gate.GateResult(sid, check=None)
        rid = f'{sid}--a-fact'
        r.problems = {'quote': [f'{sid}: {rid}']}
        r.proposed = [{'id': rid, 'quote': 'My mother says I am. For my part'}]
        return r

    def _passed(self, sid):
        r = gate.GateResult(sid, check=None)
        r.committed = True
        return r

    def _run(self, project_dir, tmp_path, monkeypatch, runs):
        gate.mark_pending(project_dir, self.LATER, 'recheck', 'x')
        calls = []

        def fake(pd, sid, **k):
            calls.append(k)
            r = runs[len(calls) - 1](sid)
            if r.passed:
                gate.clear_pending(pd, sid)
            return r
        monkeypatch.setattr(gate, 'gate_scene', fake)
        monkeypatch.setattr(gate, '_writer', lambda pd, sid: 'draft')
        return gate.recheck_pending(project_dir, log_dir=str(tmp_path)), calls

    def test_a_misquote_alone_is_extracted_again_and_passes(
            self, project_dir, tmp_path, monkeypatch, capsys):
        run, calls = self._run(project_dir, tmp_path, monkeypatch,
                               [self._misquote, self._passed])
        assert run.passed == [self.LATER] and not run.failed
        assert len(calls) == 2 and calls[1]['log_dir'].endswith('reextract')
        assert calls[1]['introduced_by'] == 'draft' and calls[1]['prose'] is None
        assert run.spent == pytest.approx(2 * gate.RECHECK_COST_PER_SCENE)
        assert 'gated again (extraction and the check): it passed' in capsys.readouterr().out

    def test_a_second_misquote_is_kept_and_reported(self, project_dir, tmp_path, monkeypatch):
        run, calls = self._run(project_dir, tmp_path, monkeypatch,
                               [self._misquote, self._misquote])
        assert len(calls) == 2 and run.failed == self.LATER
        reason = gate.pending(project_dir)[self.LATER]['reason']
        assert 'misquoted the prose again' in reason and 'misquoted the prose again' in run.why

    def test_a_reextraction_that_fails_keeps_the_first_run(
            self, project_dir, tmp_path, monkeypatch):
        def boom(sid):
            raise GateError('extraction failed: HTTP 500')
        run, calls = self._run(project_dir, tmp_path, monkeypatch, [self._misquote, boom])
        assert len(calls) == 2 and run.failed == self.LATER
        assert 'which could not finish' in gate.pending(project_dir)[self.LATER]['reason']
        assert run.spent == pytest.approx(2 * gate.RECHECK_COST_PER_SCENE)

    def test_a_bug_in_the_reextraction_is_not_blamed_on_the_extractor(
            self, project_dir, tmp_path, monkeypatch):
        """#622's review (SF): there are no fix edits to keep on a re-check,
        so an exception that isn't `GateError` propagates."""
        def bug(sid):
            raise KeyError('id')
        with pytest.raises(KeyError):
            self._run(project_dir, tmp_path, monkeypatch, [self._misquote, bug])

    def test_no_reextraction_over_the_threshold(self, project_dir, tmp_path, monkeypatch):
        monkeypatch.setenv('STORYFORGE_COST_THRESHOLD', str(gate.RECHECK_COST_PER_SCENE * 1.5))
        run, calls = self._run(project_dir, tmp_path, monkeypatch,
                               [self._misquote, self._passed])
        assert len(calls) == 1 and run.failed == self.LATER
        assert 'not run: it would pass the cost threshold' in run.why
        assert run.spent == pytest.approx(gate.RECHECK_COST_PER_SCENE)

    def test_a_passing_recheck_reports_the_links_it_applied(
            self, project_dir, tmp_path, monkeypatch):
        """#622's review (SF-H2): a moved end or an id read without its
        prefix in a re-check reached no log."""
        def applied(sid):
            r = self._passed(sid)
            r.problems = {'ends moved': [f'{sid}: a--x (was: c)'], 'id prefix': []}
            return r
        run, _ = self._run(project_dir, tmp_path, monkeypatch, [applied])
        assert run.notes == [f'{self.LATER}: NOTE (a state a later scene ended is ended here, '
                             f'its first end in reading order; the later scene is listed for '
                             f'a re-check): {self.LATER}: a--x (was: c)']

    def test_a_finding_is_not_extracted_again(self, project_dir, tmp_path, monkeypatch):
        from storyforge.checker import CheckResult, Finding

        def found(sid):
            f = Finding('contradiction', 'TIM', 'q', 'act1-sc01', 'e', '', 'why')
            r = self._misquote(sid)
            r.check = CheckResult(sid, findings=[f])
            return r
        run, calls = self._run(project_dir, tmp_path, monkeypatch, [found])
        assert len(calls) == 1 and run.failed == self.LATER

    def test_check_pending_extracts_again_too(self, project_dir, tmp_path, monkeypatch):
        from storyforge import cmd_check, costs
        gate.mark_pending(project_dir, self.LATER, 'recheck', 'x')
        runs = [self._misquote, self._passed]
        calls = []

        def fake(pd, sid, **k):
            calls.append(k)
            r = runs[len(calls) - 1](sid)
            if r.passed:
                gate.clear_pending(pd, sid)
            return r
        monkeypatch.setattr(gate, 'gate_scene', fake)
        monkeypatch.setattr(gate, '_writer', lambda pd, sid: 'draft')
        run = cmd_check._check_scenes(project_dir, [self.LATER], str(tmp_path),
                                      costs.RunBudget())
        assert len(calls) == 2 and run.passed == 1
        at = run.report.index(f'## {self.LATER}: passed')
        assert run.report[at + 2].startswith('- NOTE (re-extraction): the extractor misquoted')

    def test_check_pending_names_a_second_misquote_in_the_pending_reason(
            self, project_dir, tmp_path, monkeypatch):
        from storyforge import cmd_check, costs
        gate.mark_pending(project_dir, self.LATER, 'recheck', 'x')
        monkeypatch.setattr(gate, 'gate_scene', lambda pd, sid, **k: self._misquote(sid))
        monkeypatch.setattr(gate, '_writer', lambda pd, sid: 'draft')
        cmd_check._check_scenes(project_dir, [self.LATER], str(tmp_path), costs.RunBudget())
        assert 'misquoted the prose again' in gate.pending(project_dir)[self.LATER]['reason']


def test_every_extraction_problem_blocks_or_is_reported():
    """#622's review (TD): a kind in neither list never reaches a report."""
    from storyforge import extract
    kinds = set(extract.COMMITMENT_PROBLEMS) | {'rejected'}
    assert set(gate.UNRESOLVED) | set(gate.REPORTED) == kinds
    assert not set(gate.UNRESOLVED) & set(gate.REPORTED)


class TestRejected:
    """Phase 4 §4 (#470's review): a rejected commitment stays; prose that
    restates it doesn't pass; a revision listed after a rejection lists the
    scenes that depend on it."""
    LATER = 'act2-sc01'
    _add = TestRecheck._add
    _mine = TestRecheck._mine

    def _reject(self, project_dir, tmp_path):
        _gate(project_dir, tmp_path, [_commitment(subject='tarrens-hollow')])
        rows = ledger.load(project_dir)
        mine = next(r for r in rows if r['scene_id'] == SCENE and ledger.is_commitment(r))
        mine['status'] = 'rejected'
        ledger.save(project_dir, rows, command='test')
        return mine['id']

    def test_restating_a_rejected_fact_does_not_pass_and_keeps_the_row(self, project_dir,
                                                                       tmp_path):
        rid = self._reject(project_dir, tmp_path)
        result = _gate(project_dir, tmp_path, [_commitment(subject='tarrens-hollow')],
                       command='redraft')
        assert not result.passed and not result.committed
        assert any(f'restates {rid}' in x for x in result.unresolved)
        assert any('rejected' in x for x in gate.problems_to_fix(result))

    def test_a_revision_keeps_the_rejected_row_and_lists_dependents(self, project_dir,
                                                                    tmp_path):
        rid = self._reject(project_dir, tmp_path)
        self._add(project_dir, id='later-fact', scene_id=self.LATER, type='world',
                  subject='tarrens-hollow', statement='The hollow is empty')
        gate.mark_pending(project_dir, SCENE, gate.REVISE_REJECTED, f'x [rejected: {rid}]')
        result = _gate(project_dir, tmp_path, [_commitment(
            subject='tarrens-hollow', statement='The hollow had 300 people')], command='redraft')
        assert result.committed
        rows = {r['id']: r for r in ledger.load(project_dir)}
        assert rows[rid]['status'] == 'rejected'                 # the record stays
        assert rid in result.changed and result.recheck == [self.LATER]
        assert SCENE not in gate.pending(project_dir)

    def test_a_revision_also_lists_the_scenes_whose_brief_names_the_rejected_fact(
            self, project_dir, tmp_path, monkeypatch):
        """`audit --mark rejected` says these are listed once the revision
        passes; before #473's follow-up the gate listed dependents only."""
        rid = self._reject(project_dir, tmp_path)
        monkeypatch.setattr(gate.audit, 'leaning_scenes',
                            lambda p, ids: {i: ['new-x1', 'act1-sc01'] for i in ids})
        gate.mark_pending(project_dir, SCENE, gate.REVISE_REJECTED, f'x [rejected: {rid}]')
        result = _gate(project_dir, tmp_path, [_commitment(
            subject='tarrens-hollow', statement='The hollow had 300 people')], command='redraft')
        assert result.committed
        assert 'new-x1' in result.recheck and 'act1-sc01' not in result.recheck   # later only

    def test_the_gate_lists_what_audit_said_it_would(self, project_dir, tmp_path):
        """`audit --mark rejected` shows the scenes listed once the revision
        passes (dependents and briefs naming the fact); the gate lists the
        same ones. A real brief row, no stub."""
        from storyforge import cmd_audit
        rid = self._reject(project_dir, tmp_path)
        path = os.path.join(project_dir, 'reference', 'scene-briefs.csv')
        with open(path, encoding='utf-8') as f:
            text = f.read()
        with open(path, 'w', encoding='utf-8') as f:
            f.write(text.replace('new-x1|||||||', f'new-x1||||||{rid}|', 1))
        promised = cmd_audit._reject_recheck(project_dir, ledger.load(project_dir), [rid])
        assert 'new-x1' in promised[rid]['later']
        gate.mark_pending(project_dir, SCENE, gate.REVISE_REJECTED, f'x [rejected: {rid}]')
        result = _gate(project_dir, tmp_path, [_commitment(
            subject='tarrens-hollow', statement='The hollow had 300 people')], command='redraft')
        assert result.recheck == promised[rid]['later']
        assert all(gate.pending(project_dir)[s]['command'] == gate.RECHECK
                   for s in result.recheck)

    def test_a_brief_scene_not_in_the_book_is_said(self, project_dir, tmp_path, monkeypatch):
        rid = self._reject(project_dir, tmp_path)
        monkeypatch.setattr(gate.audit, 'leaning_scenes', lambda p, ids: {rid: ['ghost-scene']})
        gate.mark_pending(project_dir, SCENE, gate.REVISE_REJECTED, f'x [rejected: {rid}]')
        result = _gate(project_dir, tmp_path, [_commitment(
            subject='tarrens-hollow', statement='The hollow had 300 people')], command='redraft')
        assert result.committed
        assert any(x.startswith('ghost-scene (') and 'not in scenes.csv' in x
                   for x in result.not_rechecked)

    def test_a_bad_pending_file_stops_before_the_model_calls(self, project_dir, tmp_path):
        """It used to be read after the check and taken as empty, losing a
        rejection's re-check (#474 review)."""
        self._reject(project_dir, tmp_path)
        before = ledger.load(project_dir)
        os.makedirs(os.path.join(project_dir, 'working'), exist_ok=True)
        with open(os.path.join(project_dir, gate.PENDING_PATH), 'w') as f:
            f.write('not|the|header\n')
        with patch('storyforge.api._api_request', side_effect=AssertionError('called')):
            with pytest.raises(GateError, match='header'):
                gate_scene(project_dir, SCENE, command='redraft',
                           log_dir=str(tmp_path / 'logs'), extract_model='m', check_model='m')
        assert ledger.load(project_dir) == before

    def test_a_failed_check_keeps_a_revise_row_and_its_ids(self, project_dir):
        gate.mark_pending(project_dir, SCENE, gate.REVISE_REJECTED, 'x [rejected: a]')
        gate.mark_pending(project_dir, SCENE, 'advisor', '2 problem(s)')
        row = gate.pending(project_dir)[SCENE]
        assert row['command'] == gate.REVISE_REJECTED and gate.rejected_ids(row) == ['a']
        assert row['reason'].startswith('2 problem(s)')


def test_a_calendar_finding_names_the_calendar_in_the_fix_prompt(project_dir, tmp_path):
    """#478's review: a finding against scenes.csv reads as the calendar."""
    finding = {**_contradiction(), 'code': 'TIM', 'established_scene': 'scenes.csv',
               'established_quote': 'act1-sc01: day 1, morning'}
    result = _gate(project_dir, tmp_path, findings=[finding])
    assert not result.passed and result.check.unverified == []
    line = next(x for x in gate.problems_to_fix(result) if 'TIM contradiction' in x)
    assert 'but the calendar (scenes.csv) establishes "act1-sc01: day 1, morning"' in line


class TestInheritedAndPlanConflicts:
    """2026-11-01: E8's 14 "false alarms" were real. Six findings were
    already in the scene before the pass, and some came from the brief's
    own words. The first kind is reported and doesn't block; the second
    blocks and goes to the author, not the fix."""

    def test_a_contradiction_already_in_the_book_does_not_block(self, project_dir, tmp_path):
        snap = _snap(project_dir, f'Old prose. The map said {HERE}, plainly.')
        result = _gate(project_dir, tmp_path, [_commitment()], findings=[_contradiction()],
                       command='revise', before=snap)
        assert result.passed and result.committed
        assert [f.code for f in result.inherited] == ['TIM'] and result.findings == []
        lines = gate.report_lines(result)
        assert any(x.startswith('ALREADY IN THE SCENE') and 'TIM' in x for x in lines)
        assert gate.blocking_lines(lines) == []
        assert gate.problems_to_fix(result) == []

    def test_without_a_baseline_it_still_blocks(self, project_dir, tmp_path):
        result = _gate(project_dir, tmp_path, [_commitment()], findings=[_contradiction()])
        assert not result.passed and result.inherited == []

    def test_one_the_pass_wrote_still_blocks(self, project_dir, tmp_path):
        result = _gate(project_dir, tmp_path, [_commitment()], findings=[_contradiction()],
                       command='revise', before=_snap(project_dir, 'Different words entirely.'))
        assert not result.passed and result.inherited == []

    def test_a_broken_promise_is_never_inherited(self, project_dir, tmp_path):
        promise = {**_contradiction(), 'kind': 'broken_promise', 'code': 'PRM'}
        result = _gate(project_dir, tmp_path, [_commitment()], findings=[promise],
                       command='revise', before=_snap(project_dir, HERE))
        assert not result.passed and result.inherited == []

    def test_a_contradiction_in_the_briefs_own_words_is_a_plan_conflict(
            self, project_dir, tmp_path):
        quote = 'It was there forty years ago. It isn\'t there now.'   # act1-sc02's key_dialogue
        finding = {**_contradiction(), 'scene_quote': quote}
        with open(os.path.join(project_dir, 'scenes', f'{SCENE}.md'), 'a') as f:
            f.write(f'\n\n"{quote} There is no note."\n')
        result = _gate(project_dir, tmp_path, [_commitment()], findings=[finding])
        assert not result.passed
        assert [f.scene_quote for f in result.plan_conflicts] == [quote]
        assert gate.problems_to_fix(result) == []
        line = next(x for x in gate.report_lines(result) if 'TIM' in x)
        assert line.startswith('PLAN CONFLICT') and 'fix the brief or act1-sc01' in line
        assert gate.blocking_lines([line]) == [line]

    #: claires-cold's finding (E4, 2026-11-28, #801), its brief's count
    NINTH = ('Nine. Claire has decided the long darks are nights because she needs a word '
             'for them, and this is the ninth time the bar has lifted after one.')
    NINTH_WHY = ('This scene is on day -2 and says Claire is on her ninth night in captivity. '
                 'Day 1 says she has been missing nine days.')

    def _ninth(self, project_dir, tmp_path, state_in='Claire: wrists zip-tied; captivity 9+ days',
               col='physical_state_in', quote=None, **finding):
        quote = quote or self.NINTH
        _set_brief(project_dir, **{col: state_in})
        with open(os.path.join(project_dir, 'scenes', f'{SCENE}.md'), 'a') as f:
            f.write(f'\n\n{quote}\n')
        finding = {**_contradiction(), 'scene_quote': quote, 'explanation': self.NINTH_WHY,
                   **finding}
        result = _gate(project_dir, tmp_path, [_commitment()], findings=[finding])
        # verified, so whichever way it goes is the plan-conflict rule's doing
        assert len(result.check.findings) == 1 and result.check.unverified == []
        return result

    @pytest.mark.parametrize('col', ['physical_state_in', 'knowledge_out', 'key_actions'])
    def test_a_time_count_the_brief_states_is_a_plan_conflict(self, project_dir, tmp_path, col):
        """#801: claires-cold's brief has "captivity 9+ days"; the prose
        made it her ninth night and the book her sixth. The fix can't change
        the brief, so the author gets it, told which field states it."""
        result = self._ninth(project_dir, tmp_path, col=col)
        assert not result.passed
        assert [f.scene_quote for f in result.plan_conflicts] == [self.NINTH]
        assert gate.problems_to_fix(result) == []
        line = next(x for x in gate.report_lines(result) if 'TIM' in x)
        assert line.startswith('PLAN CONFLICT (the brief states a count the book contradicts; '
                               'fix the brief or act1-sc01)')
        assert f'the brief\'s {col} states it: "captivity 9+ days"' in line

    def test_a_count_the_brief_does_not_state_still_goes_to_the_fix(self, project_dir, tmp_path):
        result = self._ninth(project_dir, tmp_path, state_in='Claire: captivity 6 days')
        assert result.plan_conflicts == [] and gate.problems_to_fix(result)

    def test_the_count_must_be_in_time_units_of_the_same_length(self, project_dir, tmp_path):
        result = self._ninth(project_dir, tmp_path, state_in='Claire: captivity 9 weeks')
        assert result.plan_conflicts == [] and gate.problems_to_fix(result)

    def test_only_a_timeline_contradiction_is_traced_to_the_count(self, project_dir, tmp_path):
        """claires-cold's heater finding (PHY) quotes "Nine nights" too, but
        is about the heater: it stays the fix's."""
        result = self._ninth(project_dir, tmp_path, code='PHY')
        assert result.plan_conflicts == [] and gate.problems_to_fix(result)

    def test_the_explanation_must_state_the_count(self, project_dir, tmp_path):
        result = self._ninth(project_dir, tmp_path,
                             explanation='Nine is wrong: the bar is a door, not a hatch.')
        assert result.plan_conflicts == [] and gate.problems_to_fix(result)

    def test_the_quote_must_state_the_number(self, project_dir, tmp_path):
        result = self._ninth(project_dir, tmp_path,
                             quote='Claire has decided the long darks are nights.')
        assert result.plan_conflicts == [] and gate.problems_to_fix(result)

    def test_a_clock_time_is_not_a_count(self, project_dir, tmp_path):
        """PR #802 review: "three in the morning" against waking-hank's
        "sleep deprivation 3 nights" is a time of day, not the brief's
        count."""
        result = self._ninth(project_dir, tmp_path, state_in='sleep deprivation 3 nights',
                             quote='It was three in the morning when Hank reached the shed.',
                             explanation='Day 2 has him at the shed at three in the afternoon.')
        assert result.plan_conflicts == [] and gate.problems_to_fix(result)

    def test_a_number_counting_something_else_is_not_the_count(self, project_dir, tmp_path):
        """PR #802 review: the quote's "nine" counts guards, and its nights
        are two; the explanation doesn't count nine nights."""
        result = self._ninth(project_dir, tmp_path, state_in='captivity 9 days',
                             quote='Nine guards stood watch; two nights had passed.',
                             explanation='Day 2 has two guards, not nine, and three nights.')
        assert result.plan_conflicts == [] and gate.problems_to_fix(result)

    @pytest.mark.parametrize('text,counts', [
        ('captivity 9+ days', {(9, 1)}),
        ('nine long nights', {(9, 1)}),
        ('the ninth night', {(9, 1)}),
        ('her 9th day', {(9, 1)}),
        ('twenty-nine days', {(29, 1)}),
        ('twenty nine weeks', {(29, 7)}),
        ('three guards, two days', {(2, 1)}),
        ('nine guards', set()),
        ('three in the morning', set()),
        ('no one came for two nights', {(2, 1)}),
    ])
    def test_time_counts(self, text, counts):
        assert gate._time_counts(text) == counts

    def test_inherited_wins_over_plan_conflict(self, project_dir, tmp_path):
        quote = 'It was there forty years ago.'
        finding = {**_contradiction(), 'scene_quote': quote}
        with open(os.path.join(project_dir, 'scenes', f'{SCENE}.md'), 'a') as f:
            f.write(f'\n\n"{quote}"\n')
        result = _gate(project_dir, tmp_path, [_commitment()], findings=[finding],
                       command='revise', before=_snap(project_dir, f'"{quote}"'))
        assert result.passed and result.plan_conflicts == [] and len(result.inherited) == 1

    def test_a_scripted_line_split_by_a_speech_tag_is_a_plan_conflict(
            self, project_dir, tmp_path):
        """mended-bridle (2026-11-03): the brief scripts "Left hand on the
        case. Right hand free. ..."; the prose split it with "he said", the
        checker called it a contradiction with a later scene (the one in
        error), and the fix rewrote the scene to match that scene. It is the
        brief against the book: the author's, never the fix's."""
        line = 'Left hand on the case. Right hand free. He carried it the same way.'
        _set_dialogue(project_dir, f'"{line}"')
        quote = '"Left hand on the case," he said. "Right hand free. He carried it the same way."'
        with open(os.path.join(project_dir, 'scenes', f'{SCENE}.md'), 'a') as f:
            f.write(f'\n\n{quote}\n')
        finding = {**_contradiction(), 'code': 'TRT', 'scene_quote': quote,
                   'established_scene': 'act1-sc01'}
        result = _gate(project_dir, tmp_path, [_commitment()], findings=[finding])
        assert not result.passed
        assert [f.code for f in result.plan_conflicts] == ['TRT']
        assert gate.problems_to_fix(result) == []
        assert any(x.startswith('PLAN CONFLICT') for x in gate.report_lines(result))

    LINE = ['Left hand on the case. Right hand free. He carried it the same way.']
    NAMES = gate.Cast({'thomas': frozenset({'thomas-bright-horse'}),
                       'thomas bright horse': frozenset({'thomas-bright-horse'}),
                       'cora': frozenset({'cora-dunning'})})

    @pytest.mark.parametrize('quote, expected', [
        # the real mended-bridle split line, and the same with the opening
        # mark cut off (a quote may start mid-line)
        ('"Left hand on the case," he said. "Right hand free. He carried it the same way."',
         True),
        ('Left hand on the case," he said. "Right hand free.', True),
        # a name or a pronoun, either order; up to three words of name
        ('"Left hand on the case," said Thomas. "Right hand free."', True),
        ('"Left hand on the case," Thomas Bright Horse said. "Right hand free."', True),
        # curly double and single quotes; CRLF inside
        ('\u201cLeft hand on the case,\u201d he said. \u201cRight hand free.\u201d', True),
        ('\u2018Left hand on the case,\u2019 he said. \u2018Right hand free.\u2019', True),
        ('"Left hand on the case,"\r\nhe said. "Right hand free."', True),
        # CR-1/SF-2 (#504 review): narration before or after an unsplit line
        # is not a tag; a wrong speaker there may be the error
        ('"Left hand on the case, right hand free," said the dead man.', False),
        ('The dead man said, "Left hand on the case. Right hand free."', False),
        # anything in the tag beyond speaker and verb is narration
        ('"Left hand on the case," she said in Brennick. "Right hand free."', False),
        ('"Left hand on the case," Thomas said quietly. "Right hand free."', False),
        ('"Left hand on the case," said the dead man. "Right hand free."', False),
        ('"Left hand on the case," Ana Maria de la Cruz said. "Right hand free."', False),
        # narration past the line
        ('"Left hand on the case," he said, and she lifted it in her right hand.', False),
        ('"Left hand," he said. She took the case in her right hand and held it out.', False),
        # spoken words outside the brief's line are not ignored
        ('"Left hand on the case," he said. "Right hand free. In Brennick, always."', False),
        # no scripted words at all
        ('"Right shoulder," he said. "Fingers under the strap."', False),
    ])
    def test_only_a_line_split_by_a_speech_tag_is_seen_through(self, quote, expected):
        assert gate._is_plan_conflict(quote, self.LINE, self.NAMES) is expected

    def test_a_name_tag_needs_the_name_in_the_registry(self):
        quote = '"Left hand on the case," said Thomas. "Right hand free."'
        assert not gate._is_plan_conflict(quote, self.LINE, gate.Cast())   # no names known
        assert gate._is_plan_conflict('"Left hand on the case," said he. "Right hand free."',
                                      self.LINE, gate.Cast())

    def test_speaker_names_come_from_the_character_registry(self, project_dir):
        import csv
        path = os.path.join(project_dir, 'reference', 'characters.csv')
        with open(path, newline='') as f:
            row = next(csv.DictReader(f, delimiter='|'))
        names = gate._cast(project_dir).names
        assert gate._words(row['name']).strip() in names

    def test_a_short_brief_phrase_is_not_a_source(self, project_dir):
        _set_dialogue(project_dir, '"No."; "It was there forty years ago."')
        assert gate._brief_phrases(project_dir, SCENE) == ['It was there forty years ago.']


def _set_characters(project_dir, rows):
    """Replace characters.csv with `rows` (dicts; the header is the first
    row's keys)."""
    path = os.path.join(project_dir, 'reference', 'characters.csv')
    with open(path, 'w', newline='') as f:
        f.write('|'.join(rows[0]) + '\n')
        for r in rows:
            f.write('|'.join(r.values()) + '\n')


def _words_eq(a, b):
    return gate._words(a) == gate._words(b)


class TestSpeechTagSpeaker:
    """#504's known limit: a split line's tag naming someone other than the
    character the brief scripts the line for is not the brief's words, so
    the wrong-speaker error goes to the fix, not to the author as a plan
    conflict."""

    LINE = 'Left hand on the case. Right hand free. He carried it the same way.'
    SPLIT = '"Left hand on the case," {tag}. "Right hand free. He carried it the same way."'
    PEOPLE = [
        {'id': 'thomas-bright-horse', 'name': 'Thomas Bright Horse', 'aliases': 'Thomas',
         'pronouns': 'he/him'},
        {'id': 'emmett-slade', 'name': 'Emmett Slade', 'aliases': 'Emmett;Slade',
         'pronouns': 'he/him'},
        {'id': 'cora-dunning', 'name': 'Cora Dunning', 'aliases': 'Cora', 'pronouns': 'she'},
        {'id': 'lena-callis', 'name': 'Lena Callis', 'aliases': 'Lena', 'pronouns': ''},
        {'id': 'maren-cole', 'name': 'Maren Cole', 'aliases': 'Maren', 'pronouns': 'she'},
        {'id': 'rook', 'name': 'Rook', 'aliases': '', 'pronouns': 'she'},
    ]
    #: Thomas is an alias two characters share; only the full names tell them apart
    TWO_THOMASES = PEOPLE + [{'id': 'thomas-webb', 'name': 'Thomas Webb',
                              'aliases': 'Thomas', 'pronouns': 'he'}]

    def _cast(self, project_dir, people=None):
        _set_characters(project_dir, people or self.PEOPLE)
        return gate._cast(project_dir)

    def _lines(self, project_dir, dialogue, people=None):
        cast = self._cast(project_dir, people)
        _set_dialogue(project_dir, dialogue)
        return gate._brief_lines(project_dir, SCENE, cast), cast

    def _speaker(self, project_dir, dialogue, people=None, line=None):
        """The speaker the brief gives `line` (default LINE)."""
        lines, _ = self._lines(project_dir, dialogue.format(line=line or self.LINE), people)
        return next(p.speaker for p in lines if _words_eq(p.text, line or self.LINE))

    @pytest.mark.parametrize('dialogue', [
        'Thomas: "{line}"',
        'Thomas, low, to Cora: "{line}"',
        'Thomas tells Cora: "{line}"',                  # the listener after a verb
        '"{line}" — Thomas',
        '"{line}" – Thomas',                            # en dash
        '"{line}" -- Thomas Bright Horse, flat',
        '"You are Cora Dunning." / Thomas Bright Horse: "{line}"',
        'thomas-bright-horse: "{line}"',                # the id as a name
        # narration before the label's last clause names someone else
        '"Come inside." Cora does not move. Thomas, at the door: "{line}"',
        # CR-1: a stop before a bracket, a quote mark, a dash, an ellipsis
        '(Cora waits.) Thomas: "{line}"',
        'Cora mutters \'wait.\' Thomas: "{line}"',
        'Cora waits.— Thomas: "{line}"',
        'Cora waits… Thomas: "{line}"',
        'Cora waits...Thomas: "{line}"',
        # CR-2: a title doesn't end the clause, in any case
        'Thomas, to Sgt. Cora: "{line}"',
        'Thomas, to SGT. Cora: "{line}"',
        'Thomas, to det. Cora Dunning: "{line}"',
        'Thomas, to Capt. Emmett: "{line}"',
        # a label naming no one doesn't count against one that does
        'Council: "{line}" — Thomas',
        # escaped quotes (meridian-line's briefs)
        'Thomas: \\"{line}\\"',
        '\\"{line}\\" — Thomas',
    ])
    def test_the_brief_names_the_speaker(self, project_dir, dialogue):
        assert self._speaker(project_dir, dialogue) == 'thomas-bright-horse'

    def test_the_residue_line(self, project_dir):
        """CR-1: shared-dark's residue: "(Pause. Rook shifts her weight in
        the doorway.) Maren:" gave Maren's line to Rook."""
        line = 'Still you, after all of it?'
        dialogue = ('Hank: "No, it does not go away." (Pause. Rook shifts her weight in the '
                    'doorway.) Maren: "{line}"')
        assert self._speaker(project_dir, dialogue, line=line) == 'maren-cole'

    def test_only_the_first_clause_after_a_dash_counts(self, project_dir):
        lines, _ = self._lines(project_dir,
                               f'"{self.LINE}" — Lena. Thomas: "Come inside now, then."')
        assert [(p.text, p.speaker) for p in lines] == [
            (self.LINE, 'lena-callis'), ('Come inside now, then.', 'thomas-bright-horse')]

    @pytest.mark.parametrize('dialogue, why', [
        ('"{line}"', gate._NO_LABEL),                   # mended-bridle: no labels
        # not a character: said so (#513's review, SF-4)
        ('Council: "{line}"', gate._not_in_cast('Council')),
        ('Spoken to the grave: "{line}"', gate._not_in_cast('Spoken to the grave')),
        ('told Thomas: "{line}"', gate._NO_LABEL),      # C-4: the listener
        ('"{line}" — though he knew the answer', gate._NO_LABEL),
        ('"{line}" / "Come inside."', gate._NO_LABEL),
        # the dash clause ending in a colon labels the next line, not this one
        ('"{line}" — Cora, after he leaves: "Come inside, then."', gate._NO_LABEL),
        ('"{line}" — Thomas\'s answer to Cora', gate._UNCLEAR),   # a possessive
        ('Cora: "{line}" — Thomas', gate._UNCLEAR),     # two labels that disagree
        # CR-3: more than one character in the label
        ('Thomas and Cora: "{line}"', gate._UNCLEAR),
        ('Thomas or Emmett: "{line}"', gate._UNCLEAR),
        ('Thomas, Cora: "{line}"', gate._UNCLEAR),
        ('Thomas turns to Cora, who says: "{line}"', gate._UNCLEAR),
        ('Thomas looks at Cora, and Cora says: "{line}"', gate._UNCLEAR),
        ('Thomas watches as she says: "{line}"', gate._UNCLEAR),
        # CR-1: a spaced dash in the label
        ('Thomas, afraid — and Cora hears it: "{line}"', gate._UNCLEAR),
        ('"{line}" — Thomas, watching — Cora nods', gate._UNCLEAR),
    ])
    def test_the_brief_names_no_speaker(self, project_dir, dialogue, why):
        lines, _ = self._lines(project_dir, dialogue.format(line=self.LINE))
        assert (self.LINE, None, why) in lines

    def test_an_unquoted_line_has_no_speaker(self, project_dir):
        """SF-5: a key_dialogue item with no quote marks is given no
        speaker; a label naming a character is taken off it so its words
        can match the prose (#513's review, G-1)."""
        lines, _ = self._lines(project_dir, f'Thomas: {self.LINE}')
        assert lines == [(self.LINE, None, gate._NO_QUOTES)]

    def test_a_name_two_characters_share_names_no_one(self, project_dir):
        assert self._speaker(project_dir, 'Thomas: "{line}"', self.TWO_THOMASES) is None
        lines, _ = self._lines(project_dir, f'Thomas: "{self.LINE}"', self.TWO_THOMASES)
        assert lines[0].why == gate._SHARED
        # the full name tells them apart
        assert self._speaker(project_dir, 'Thomas Webb: "{line}"',
                             self.TWO_THOMASES) == 'thomas-webb'

    def test_no_characters_names_no_one(self, project_dir):
        os.remove(os.path.join(project_dir, 'reference', 'characters.csv'))
        _set_dialogue(project_dir, f'Thomas: "{self.LINE}"')
        cast = gate._cast(project_dir)
        assert gate._brief_lines(project_dir, SCENE, cast) == [
            (self.LINE, None, gate._NO_CAST)]

    @pytest.mark.parametrize('tag, expected', [
        # a name or alias: agree → plan conflict; disagree → to the fix
        ('Thomas said', True),
        ('said Thomas Bright Horse', True),
        ('Emmett said', False),
        ('said Slade', False),
        ('Cora said', False),
        # a pronoun, checked against known pronouns
        ('he said', True),
        ('she said', False),
        ('they said', False),
        # "I", "we", "you": can't tell, matched as before
        ('I said', True),
        ('we said', True),
        ('you said', True),
        # C-4: "told" names its listener after it; only "Thomas told" is a tag
        ('Thomas told', True),
        ('told Thomas', False),
    ])
    def test_the_tag_must_fit_the_briefs_speaker(self, project_dir, tag, expected):
        lines, cast = self._lines(project_dir, f'Thomas: "{self.LINE}"')
        quote = self.SPLIT.format(tag=tag)
        assert gate._is_plan_conflict(quote, lines, cast) is expected

    def test_a_shared_name_tag_fits_either_characters_line(self, project_dir):
        for label in ('Thomas Bright Horse', 'Thomas Webb'):
            lines, cast = self._lines(project_dir, f'{label}: "{self.LINE}"',
                                      self.TWO_THOMASES)
            assert gate._is_plan_conflict(self.SPLIT.format(tag='Thomas said'), lines, cast)
        lines, cast = self._lines(project_dir, f'Thomas Bright Horse: "{self.LINE}"',
                                  self.TWO_THOMASES)
        assert not gate._is_plan_conflict(self.SPLIT.format(tag='Thomas Webb said'),
                                          lines, cast)

    def test_an_id_tag_is_checked(self, project_dir):
        people = [{**p, 'id': 'old-man'} if p['id'] == 'thomas-bright-horse' else p
                  for p in self.PEOPLE]
        lines, cast = self._lines(project_dir, f'Thomas: "{self.LINE}"', people)
        assert lines[0].speaker == 'old-man'
        assert gate._is_plan_conflict(self.SPLIT.format(tag='old-man said'), lines, cast)
        assert not gate._is_plan_conflict(self.SPLIT.format(tag='Emmett said'), lines, cast)

    def test_every_tag_of_a_line_split_twice_must_fit(self, project_dir):
        lines, cast = self._lines(project_dir, f'Thomas: "{self.LINE}"')
        twice = ('"Left hand on the case," he said. "Right hand free," {}. '
                 '"He carried it the same way."')
        assert gate._is_plan_conflict(twice.format('Thomas said'), lines, cast)
        assert not gate._is_plan_conflict(twice.format('Emmett said'), lines, cast)

    def test_a_wrong_speaker_also_fails_the_half_rule(self, project_dir):
        """A scripted phrase that is half the split quote matches by the
        half rule; a tag naming someone else rules it out there too."""
        lines, cast = self._lines(project_dir, 'Thomas: "Left hand on the case, always"')
        quote = '"Left hand on the case, always," {}. "Right hand."'
        assert gate._is_plan_conflict(quote.format('Thomas said'), lines, cast)
        assert not gate._is_plan_conflict(quote.format('Emmett said'), lines, cast)

    @pytest.mark.parametrize('people', [
        # no pronouns column
        [{k: v for k, v in p.items() if k != 'pronouns'} for p in PEOPLE],
        # a column, but the speaker's cell is empty or unreadable
        [{**p, 'pronouns': ''} for p in PEOPLE],
        [{**p, 'pronouns': 'he/her'} for p in PEOPLE],
    ])
    def test_a_pronoun_tag_is_unchecked_without_known_pronouns(self, project_dir, people):
        lines, cast = self._lines(project_dir, f'Thomas: "{self.LINE}"', people)
        assert cast.pronouns.get('thomas-bright-horse') is None
        assert gate._is_plan_conflict(self.SPLIT.format(tag='she said'), lines, cast)
        # a name is still checked
        assert not gate._is_plan_conflict(self.SPLIT.format(tag='Emmett said'), lines, cast)

    def test_a_speaker_with_pronouns_she(self, project_dir):
        lines, cast = self._lines(project_dir, f'Cora: "{self.LINE}"')
        assert gate._is_plan_conflict(self.SPLIT.format(tag='she said'), lines, cast)
        assert not gate._is_plan_conflict(self.SPLIT.format(tag='he said'), lines, cast)

    @pytest.mark.parametrize('tag', ['Emmett said', 'she said', 'Thomas said', 'he said'])
    def test_an_unattributed_line_is_matched_as_before(self, project_dir, tag):
        """The real mended-bridle brief names no speakers: nothing to
        check, so any speaker's tag still matches."""
        lines, cast = self._lines(project_dir, f'"You are Cora Dunning." / "{self.LINE}"')
        assert gate._is_plan_conflict(self.SPLIT.format(tag=tag), lines, cast)

    def test_a_name_not_in_the_registry_is_not_a_tag(self, project_dir):
        """C-2: a tag naming someone not in characters.csv is narration: the
        line isn't split, so it isn't set aside."""
        lines, cast = self._lines(project_dir, f'"{self.LINE}"')
        assert not gate._is_plan_conflict(self.SPLIT.format(tag='Naseka said'), lines, cast)

    # -- what the report says (SF-1) ------------------------------------------

    @pytest.mark.parametrize('dialogue, tag, note', [
        ('Thomas: "{line}"', 'Thomas said', 'speaker checked: Thomas Bright Horse'),
        ('Thomas: "{line}"', 'he said', 'speaker checked: Thomas Bright Horse'),
        ('"{line}"', 'Emmett said', 'speaker not checked: the brief names no speaker'),
        ('Lena: "{line}"', 'she said',
         "speaker not checked: Lena Callis's pronouns are not known"),
        ('Thomas: "{line}"', 'I said', 'speaker not checked: the tag says "i"'),
        ('Thomas and Cora: "{line}"', 'Thomas said',
         "speaker not checked: the brief's speaker label is not clear"),
    ])
    def test_the_note_says_whether_the_speaker_was_checked(self, project_dir, dialogue,
                                                           tag, note):
        lines, cast = self._lines(project_dir, dialogue.format(line=self.LINE))
        assert gate._plan_conflict(self.SPLIT.format(tag=tag), lines, cast) == note

    def test_the_note_for_a_shared_name_and_an_unquoted_line(self, project_dir):
        lines, cast = self._lines(project_dir, f'Thomas: "{self.LINE}"', self.TWO_THOMASES)
        assert gate._plan_conflict(self.SPLIT.format(tag='he said'), lines, cast) == (
            'speaker not checked: the brief names a name two characters share')
        lines, cast = self._lines(project_dir, self.LINE)
        assert gate._plan_conflict(self.SPLIT.format(tag='he said'), lines, cast) == (
            'speaker not checked: the brief line has no quote marks')

    def test_the_note_for_a_quote_no_tag_splits(self, project_dir):
        lines, cast = self._lines(project_dir, f'Thomas: "{self.LINE}"')
        assert gate._plan_conflict(f'"{self.LINE}"', lines, cast) == (
            'speaker not checked: no speech tag splits the quote')

    def test_an_unchecked_match_wins_the_note(self, project_dir):
        """Two phrases match, one checked and one not: the conflict was set
        aside without the check, so the note says not checked."""
        lines, cast = self._lines(project_dir, f'Thomas: "{self.LINE}"; "{self.LINE}"')
        assert gate._plan_conflict(self.SPLIT.format(tag='Thomas said'), lines, cast) == (
            'speaker not checked: the brief names no speaker')

    def _gate_split(self, project_dir, tmp_path, dialogue, tag, people=None):
        self._cast(project_dir, people)
        _set_dialogue(project_dir, dialogue)
        quote = self.SPLIT.format(tag=tag)
        with open(os.path.join(project_dir, 'scenes', f'{SCENE}.md'), 'a') as f:
            f.write(f'\n\n{quote}\n')
        finding = {**_contradiction(), 'code': 'TRT', 'scene_quote': quote,
                   'established_scene': 'act1-sc01'}
        return _gate(project_dir, tmp_path, [_commitment()], findings=[finding])

    def test_the_gate_sends_a_wrong_speaker_to_the_fix(self, project_dir, tmp_path):
        result = self._gate_split(project_dir, tmp_path, f'Thomas: "{self.LINE}"',
                                  'Emmett said')
        assert not result.passed and result.plan_conflicts == []
        assert [f.code for f in result.fixable] == ['TRT']

    def test_the_gate_keeps_the_right_speaker_a_plan_conflict(self, project_dir, tmp_path):
        result = self._gate_split(project_dir, tmp_path, f'Thomas: "{self.LINE}"',
                                  'Thomas said')
        assert [f.code for f in result.plan_conflicts] == ['TRT']
        assert gate.problems_to_fix(result) == []
        line = next(x for x in gate.report_lines(result) if x.startswith('PLAN CONFLICT'))
        assert line.endswith('(speaker checked: Thomas Bright Horse)')

    def test_the_report_says_when_the_speaker_was_not_checked(self, project_dir, tmp_path):
        result = self._gate_split(project_dir, tmp_path, f'"{self.LINE}"', 'Emmett said')
        line = next(x for x in gate.report_lines(result) if x.startswith('PLAN CONFLICT'))
        assert line.endswith('(speaker not checked: the brief names no speaker)')

    def test_the_gate_reads_pronouns_from_the_registry(self, project_dir, tmp_path):
        result = self._gate_split(project_dir, tmp_path, f'Thomas: "{self.LINE}"', 'she said')
        assert result.plan_conflicts == [] and [f.code for f in result.fixable] == ['TRT']

    # -- what can't be checked is said (SF-3, SF-4) ---------------------------

    def _logged(self, monkeypatch):
        from storyforge import common
        logged = []
        monkeypatch.setattr(common, 'log', logged.append)
        monkeypatch.setattr(gate, '_WARNED', set())
        return logged

    def test_no_characters_csv_is_a_warning_once(self, project_dir, tmp_path, monkeypatch):
        logged = self._logged(monkeypatch)
        os.remove(os.path.join(project_dir, 'reference', 'characters.csv'))
        _set_dialogue(project_dir, f'Thomas: "{self.LINE}"')
        quote = self.SPLIT.format(tag='he said')
        with open(os.path.join(project_dir, 'scenes', f'{SCENE}.md'), 'a') as f:
            f.write(f'\n\n{quote}\n')
        for run in range(2):
            finding = {**_contradiction(), 'scene_quote': quote}
            result = _gate(project_dir, tmp_path / str(run), [_commitment()],
                           findings=[finding])
            assert len(result.plan_conflicts) == 1
        warned = [x for x in logged if 'characters.csv' in x]
        assert warned == ['WARNING: no reference/characters.csv: the gate checks no speaker '
                          'of a scripted line']

    def test_a_characters_csv_with_no_names_is_a_warning(self, project_dir):
        _set_characters(project_dir, [{'id': 'x', 'name': '', 'aliases': ''}])
        assert gate._cast(project_dir).warnings == (
            'reference/characters.csv has no named characters: the gate checks no speaker '
            'of a scripted line',)

    def test_an_unreadable_pronoun_is_a_warning(self, project_dir, monkeypatch):
        logged = self._logged(monkeypatch)
        people = [{**p, 'pronouns': 'he/her'} if p['id'] == 'thomas-bright-horse' else p
                  for p in self.PEOPLE]
        cast = self._cast(project_dir, people)
        gate._warn_once(cast.warnings)
        gate._warn_once(cast.warnings)
        assert len(logged) == 1
        assert "Thomas Bright Horse's pronouns ('he/her') can't be read" in logged[0]
        assert logged[0].startswith('WARNING: characters.csv:')

    def test_a_readable_cast_has_no_warnings(self, project_dir):
        assert self._cast(project_dir).warnings == ()


def _snap(project_dir, old_scene=None):
    """The book as it is (`gate.snapshot`), with SCENE's prose before the
    pass set to `old_scene` (None: as on disk)."""
    snap = gate.snapshot(project_dir)
    if old_scene is not None:
        snap.scenes[SCENE] = old_scene
    return snap


def _set_dialogue(project_dir, value):
    import csv
    path = os.path.join(project_dir, 'reference', 'scene-briefs.csv')
    with open(path, newline='') as f:
        rows = list(csv.DictReader(f, delimiter='|'))
    for r in rows:
        if r['id'] == SCENE:
            r['key_dialogue'] = value
    with open(path, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), delimiter='|', lineterminator='\n')
        w.writeheader()
        w.writerows(rows)


class TestReview480:
    """#480's review: what may count as inherited, and what happens to it."""

    def test_a_scene_waiting_on_the_gate_is_no_baseline(self, project_dir, tmp_path):
        """CR-1/SF-1: a retry that keeps the error the gate failed must not
        pass it as inherited."""
        gate.mark_pending(project_dir, SCENE, 'revise', '1 problem(s) after one fix: TIM')
        snap = gate.snapshot(project_dir)
        assert SCENE not in snap.scenes and 'waiting on the gate' in snap.left_out[SCENE]
        result = _gate(project_dir, tmp_path, [_commitment()], findings=[_contradiction()],
                       command='revise', before=snap)
        assert not result.passed and result.inherited == []

    def test_an_unreadable_pending_list_trusts_no_scene(self, project_dir):
        path = os.path.join(project_dir, gate.PENDING_PATH)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as f:
            f.write('bad header\n')
        snap = gate.snapshot(project_dir)
        assert snap.scenes == {} and all('unreadable' in v for v in snap.left_out.values())

    def test_a_scene_that_is_not_utf8_is_left_out_not_a_crash(self, project_dir):
        """SF-6: one cp1252 scene no longer stops every pass."""
        with open(os.path.join(project_dir, 'scenes', 'act2-sc01.md'), 'wb') as f:
            f.write('caf\xe9'.encode('cp1252'))
        snap = gate.snapshot(project_dir)
        assert 'act2-sc01' not in snap.scenes and 'UnicodeDecodeError' in snap.left_out['act2-sc01']

    def test_a_changed_established_scene_makes_it_new(self, project_dir, tmp_path):
        """CR-3: the scene's words are old, but the other side changed in
        this run, so the contradiction is new."""
        snap = _snap(project_dir, HERE)
        snap.scenes['act1-sc01'] = 'An earlier version of the established scene.'
        result = _gate(project_dir, tmp_path, [_commitment()], findings=[_contradiction()],
                       command='revise', before=snap)
        assert not result.passed and result.inherited == []

    def test_a_changed_reference_file_makes_it_new(self, project_dir, tmp_path):
        snap = _snap(project_dir, HERE)
        finding = {**_contradiction(), 'established_scene': 'scenes.csv',
                   'established_quote': 'act1-sc01: day 1, morning'}
        snap.files['scenes.csv'] = 'not the current hash'
        result = _gate(project_dir, tmp_path, [_commitment()], findings=[finding],
                       command='revise', before=snap)
        assert result.inherited == []

    def test_an_unchanged_reference_file_keeps_it_inherited(self, project_dir, tmp_path):
        finding = {**_contradiction(), 'established_scene': 'scenes.csv',
                   'established_quote': 'act1-sc01: day 1, morning'}
        result = _gate(project_dir, tmp_path, [_commitment()], findings=[finding],
                       command='revise', before=_snap(project_dir, HERE))
        assert len(result.inherited) == 1

    def test_one_against_the_ledger_is_never_inherited(self, project_dir, tmp_path):
        finding = {**_contradiction(), 'established_scene': ''}
        result = _gate(project_dir, tmp_path, [_commitment()], findings=[finding],
                       command='revise', before=_snap(project_dir, HERE))
        assert result.inherited == []

    def test_the_commitment_stating_it_is_held_back_and_reported(self, project_dir, tmp_path):
        """CR-4/SF-4: the ledger never records a fact the check showed
        contradicts the book."""
        other = _commitment(statement='The vellum was new', quote='She returned to the new map')
        result = _gate(project_dir, tmp_path, [_commitment(), other],
                       findings=[_contradiction()], command='revise',
                       before=_snap(project_dir, HERE))
        assert result.committed
        mine = [r['statement'] for r in ledger.load(project_dir)
                if r['scene_id'] == SCENE and ledger.is_commitment(r)]
        assert mine == ['The vellum was new']
        assert [st for st, _ in result.held_back] == ["Tarren's Hollow had 412 people"]
        assert any(x.startswith('NOTE (not recorded: states a contradiction')
                   for x in gate.report_lines(result))

    def test_it_is_kept_in_the_reported_file_until_the_scene_is_clean(self, project_dir,
                                                                       tmp_path):
        """SF-2: not only in the log."""
        _gate(project_dir, tmp_path, [_commitment()], findings=[_contradiction()],
              command='revise', before=_snap(project_dir, HERE))
        rows = gate.reported(project_dir)[SCENE]
        assert [(r['command'], r['source'], r['quote']) for r in rows] == [
            ('revise', 'act1-sc01', HERE)]
        _gate(project_dir, tmp_path, [_commitment()], command='revise')
        assert gate.reported(project_dir) == {}
        assert not os.path.exists(os.path.join(project_dir, gate.REPORTED_PATH))

    def test_a_recheck_does_not_fail_on_one_already_reported(self, project_dir, tmp_path):
        """SF-3: a later re-check (no baseline) finds the same error and
        doesn't blame the scene that triggered it."""
        _gate(project_dir, tmp_path, [_commitment()], findings=[_contradiction()],
              command='revise', before=_snap(project_dir, HERE))
        again = _gate(project_dir, tmp_path, [_commitment()], findings=[_contradiction()],
                      command='recheck')
        assert again.passed and len(again.inherited) == 1

    def test_a_different_error_in_a_reported_scene_still_blocks(self, project_dir, tmp_path):
        _gate(project_dir, tmp_path, [_commitment()], findings=[_contradiction()],
              command='revise', before=_snap(project_dir, HERE))
        other = {**_contradiction(), 'established_scene': 'act2-sc01'}
        again = _gate(project_dir, tmp_path, [_commitment()], findings=[other],
                      command='recheck')
        assert not again.passed

    def test_a_short_quote_is_never_inherited(self, project_dir, tmp_path):
        """CR-2: "four hundred" is in any old prose about the village."""
        finding = {**_contradiction(), 'scene_quote': 'four hundred'}
        result = _gate(project_dir, tmp_path, [_commitment()], findings=[finding],
                       command='revise', before=_snap(project_dir, HERE))
        assert result.inherited == []

    def test_a_short_quote_inside_a_brief_line_is_not_a_plan_conflict(self, project_dir,
                                                                       tmp_path):
        """CR-5: 'forty years' is in the scripted line, but the error is the
        prose's to fix."""
        assert not gate._is_plan_conflict('forty years', [
            "It was there forty years ago. It isn't there now. There is no note."], gate.Cast())

    def test_a_short_brief_line_inside_a_long_quote_is_not_a_plan_conflict(self):
        """SF-8: the error ("three moons") is outside the scripted words."""
        assert not gate._is_plan_conflict(
            '"I\'ll see you at dawn," she said, as the three moons rose over the ridge',
            ["I'll see you at dawn"], gate.Cast())
        assert gate._is_plan_conflict('"I\'ll see you at dawn," she said',
                                      ["I'll see you at dawn"], gate.Cast())

    def test_curly_quotes_count_as_scripted(self, project_dir):
        _set_dialogue(project_dir, 'She says \u201cWe leave before the bells.\u201d')
        assert gate._brief_phrases(project_dir, SCENE) == ['We leave before the bells.']

    def test_unverified_findings_are_never_inherited(self, project_dir, tmp_path):
        """Their quotes didn't hold up, so what they quote can't be trusted
        to match the old prose: they block and go to the fix."""
        bad = {**_contradiction(), 'scene_quote': HERE + ' and more that is not in it'}
        result = _gate(project_dir, tmp_path, [_commitment()], findings=[bad],
                       command='revise', before=_snap(project_dir, HERE))
        assert not result.passed and result.inherited == [] and result.unverified


class TestQuotedIn:
    @pytest.mark.parametrize('quote, text, expected', [
        ('Ten days to the pass.', 'He said: "ten  days to the pass" and left.', True),
        ('Ten days.', 'He said: "ten days" and left.', False),          # too short
        ('in the', 'often in the end', False),
        ('On Day 12 there... the junction failed', 'On Day 12 there, the junction failed', True),
        ('the junction failed... On Day 12 there', 'On Day 12 there, the junction failed',
         False),                                                       # out of order
        ('Sam... was twelve', 'Sam ran. She was twelve.', False),       # a part too short
        ('', 'anything', False),
    ])
    def test_matching(self, quote, text, expected):
        assert gate._quoted_in(quote, text) is expected


class TestGateAndFixRoutes:
    def _result(self, *, inherited=(), conflict=False, other=False):
        from storyforge.checker import CheckResult, Finding
        f = Finding('contradiction', 'TIM', 'q', 'act1-sc01', 'e', '', 'why')
        g = Finding('contradiction', 'TRT', 'r', 'act1-sc01', 'e', '', 'why')
        findings = ([f] if conflict else []) + ([g] if other else []) + list(inherited)
        r = gate.GateResult(SCENE, check=CheckResult(SCENE, findings=findings))
        r.inherited = list(inherited)
        r.plan_conflicts = [f] if conflict else []
        return r

    def test_only_plan_conflicts_are_neither_fixed_nor_regated(self, monkeypatch, tmp_path):
        calls = []
        first = self._result(conflict=True)
        monkeypatch.setattr(gate, 'gate_scene', lambda *a, **k: calls.append(k['before']) or first)
        monkeypatch.setattr(gate, 'fix_scene', lambda *a, **k: pytest.fail('fixed'))
        out = gate.gate_and_fix('p', SCENE, command='revise', prose='x',
                                log_dir=str(tmp_path), before='old')
        assert out.result is first and not out.fixed and calls == ['old']

    def test_before_reaches_the_regate(self, monkeypatch, tmp_path):
        calls = []
        runs = iter([self._result(other=True), self._result()])
        monkeypatch.setattr(gate, 'gate_scene',
                            lambda *a, **k: calls.append(k['before']) or next(runs))
        monkeypatch.setattr(gate, 'fix_scene', lambda *a, **k: 'y')
        out = gate.gate_and_fix('p', SCENE, command='revise', prose='x',
                                log_dir=str(tmp_path), before='old')
        assert out.fixed and calls == ['old', 'old']


class _FixRounds:
    """`gate_and_fix` with `gate_scene` and `fix_scene` replaced (`_run`)."""

    PROSE = 'v0'

    def _result(self, *tags, extraction=False):
        from storyforge.checker import CheckResult, Finding
        # one target throughout (same source and established words), so a
        # later round's finding is the problem left, not a new one
        findings = [Finding('contradiction', 'TIM', t, 'act1-sc01',
                            'Dorren Hayle pressed the brass calipers', '', 'why')
                    for t in tags]
        r = gate.GateResult(SCENE, check=CheckResult(SCENE, findings=findings))
        if extraction:
            r.problems = {gate.UNRESOLVED[0]: ['x']}
        return r

    def _run(self, monkeypatch, tmp_path, runs, fixes):
        """`runs`: gate results (or a GateError to raise) in turn; `fixes`:
        (new prose, edits) or a GateError, in turn."""
        runs, fixes = iter(runs), iter(fixes)
        dirs, seen = [], []
        self.fix_dirs = []

        self.gate_kwargs = []

        def gate_run(*a, **k):
            dirs.append(k['log_dir'])
            self.gate_kwargs.append(k)
            r = next(runs)
            if isinstance(r, Exception):
                raise r
            return r
        monkeypatch.setattr(gate, 'gate_scene', gate_run)

        def fix(scene, prose, result, **k):
            seen.append((prose, list(k['earlier'])))
            self.fix_dirs.append(k['log_dir'])
            if not gate.problems_to_fix(result):   # as fix_scene: no call
                return prose
            nxt = next(fixes)
            if isinstance(nxt, Exception):
                raise nxt
            new, edits = nxt
            k['edits_out'].extend(edits)
            return new
        monkeypatch.setattr(gate, 'fix_scene', fix)
        self.blocked = []
        monkeypatch.setattr(gate, '_note_blocked',
                            lambda pd, sid, cmd, result: self.blocked.append(result))
        out = gate.gate_and_fix('p', SCENE, command='revise', prose=self.PROSE,
                                log_dir=str(tmp_path))
        return out, dirs, seen



class TestSecondFixRound(_FixRounds):
    """2026-11-01: of E8's 28 gated replays, 10 still failed after the one
    fix, most because it half-fixed the finding (He → She with "him" left;
    "eight days" → "five", still off the calendar)."""

    def test_a_second_round_sees_the_first_and_can_pass(self, monkeypatch, tmp_path):
        e1 = [{'find': 'eight days', 'replace': 'five days', 'problem': 1}]
        e2 = [{'find': 'five days', 'replace': 'three days', 'problem': 1}]
        out, dirs, seen = self._run(monkeypatch, tmp_path,
                                    [self._result('eight'), self._result('five'), self._result()],
                                    [('v1', e1), ('v2', e2)])
        assert out.result.passed and out.prose == 'v2' and out.fixed
        assert [r.edits for r in out.rounds] == [e1, e2]
        assert seen[0] == ('v0', []) and seen[1][0] == 'v1'
        assert seen[1][1][0].edits == e1 and 'eight' in seen[1][1][0].problems[0]
        logs = out.log_dir
        assert os.path.dirname(os.path.dirname(logs)) == str(tmp_path)   # tmp/<scene>/<run>
        assert dirs == [logs, os.path.join(logs, 'recheck'), os.path.join(logs, 'recheck-2')]
        assert self.fix_dirs == [logs, os.path.join(logs, 'recheck')]   # beside its run

    def test_it_stops_after_fix_rounds(self, monkeypatch, tmp_path):
        out, dirs, _ = self._run(monkeypatch, tmp_path,
                                 [self._result('a'), self._result('b'), self._result('c')],
                                 [('v1', []), ('v2', [])])
        assert gate.FIX_ROUNDS == 2 and len(dirs) == 3 and len(out.rounds) == 2
        assert not out.result.passed and out.prose == 'v2'

    def test_a_round_that_passes_stops(self, monkeypatch, tmp_path):
        out, dirs, _ = self._run(monkeypatch, tmp_path, [self._result('a'), self._result()],
                                 [('v1', [])])
        assert out.result.passed and len(dirs) == 2 and len(out.rounds) == 1

    def test_a_second_fix_with_no_edits_keeps_the_first_fixs_verdict(self, monkeypatch, tmp_path):
        second = self._result('b')
        out, dirs, _ = self._run(monkeypatch, tmp_path, [self._result('a'), second],
                                 [('v1', []), ('v1', [])])
        assert out.result is second and out.prose == 'v1' and len(dirs) == 2

    def test_plan_conflicts_left_after_a_fix_stop_it(self, monkeypatch, tmp_path):
        second = self._result('b')
        second.plan_conflicts = list(second.findings)
        out, dirs, seen = self._run(monkeypatch, tmp_path, [self._result('a'), second],
                                    [('v1', [])])
        assert out.result is second and len(seen) == 1 and len(dirs) == 2

    # #482's review: a later round never leaves things worse than the one before

    def test_a_failing_second_fix_keeps_round_ones_prose(self, monkeypatch, tmp_path):
        """SF-1: a round-2 GateError threw away a better round-1 scene."""
        r1 = self._result('b')
        out, dirs, _ = self._run(monkeypatch, tmp_path, [self._result('a'), r1],
                                 [('v1', [{'find': 'a', 'replace': 'b'}]),
                                  gate.GateError('occurs 0 times')])
        assert out.prose == 'v1' and out.result is r1 and len(out.rounds) == 1
        assert out.notes == ['fix round 2 failed (occurs 0 times); kept the prose and '
                             'verdict before it']

    def test_a_failing_second_check_keeps_round_ones_prose(self, monkeypatch, tmp_path):
        r1 = self._result('b')
        out, dirs, _ = self._run(monkeypatch, tmp_path,
                                 [self._result('a'), r1, gate.GateError('cut off')],
                                 [('v1', []), ('v2', [])])
        assert out.prose == 'v1' and out.result is r1 and len(dirs) == 3
        assert out.notes[0].startswith('the check after fix round 2 failed (cut off)')

    def test_a_refused_ledger_write_after_round_two_says_so(self, monkeypatch, tmp_path):
        """SF-4: a refused write after a later round was reported as a
        failed check."""
        r1 = self._result('b')
        out, dirs, _ = self._run(monkeypatch, tmp_path,
                                 [self._result('a'), r1,
                                  gate.LedgerWriteRefused('s: ledger write refused: x')],
                                 [('v1', []), ('v2', [])])
        assert out.prose == 'v1' and out.result is r1
        assert out.notes[0].startswith('the ledger write after fix round 2 was refused '
                                       '(s: ledger write refused: x)')

    def test_a_first_round_error_still_carries_the_first_run(self, monkeypatch, tmp_path):
        first = self._result('a')
        with pytest.raises(gate.GateError) as e:
            self._run(monkeypatch, tmp_path, [first, gate.GateError('cut off')], [('v1', [])])
        assert e.value.first is first

    def test_a_second_fix_that_puts_back_removed_words_is_not_gated(self, monkeypatch,
                                                                    tmp_path):
        """SF-2: an undo checked by a lucky pass would commit the first error."""
        r1 = self._result('b')
        out, dirs, _ = self._run(
            monkeypatch, tmp_path, [self._result('a'), r1],
            [('It took five days.', [{'find': 'eight days', 'replace': 'five days'}]),
             ('It took eight days.', [{'find': 'five days', 'replace': 'eight days'}])])
        assert len(dirs) == 2   # the undo was never gated, so never committed
        assert out.prose == 'It took five days.' and out.result is r1
        assert 'put back words an earlier fix removed ("eight days")' in out.notes[0]

    def test_a_second_fix_that_leaves_more_problems_is_discarded(self, monkeypatch, tmp_path):
        """SF-3: round 2's prose was kept even when it was worse."""
        r1 = self._result('b')
        out, _, _ = self._run(monkeypatch, tmp_path,
                              [self._result('a'), r1, self._result('c', 'd', 'e')],
                              [('v1', []), ('v2', [])])
        assert out.prose == 'v1' and out.result is r1 and len(out.rounds) == 1
        assert out.notes[0].startswith('fix round 2 left 3 problem(s), more than the 1')
        assert out.discarded == 2
        assert self.blocked == [r1]   # T-1 (#504's review): the kept run's again

    def test_extraction_only_then_a_fix(self, monkeypatch, tmp_path):
        """T-1: the re-gate counts as round 1; round 2's fix reads the re-gate."""
        out, dirs, seen = self._run(
            monkeypatch, tmp_path,
            [self._result(extraction=True), self._result('a'), self._result('b')],
            [('v1', [{'find': 'x', 'replace': 'y'}])])
        logs = out.log_dir
        assert dirs == [logs, os.path.join(logs, 'recheck'), os.path.join(logs, 'recheck-2')]
        assert self.fix_dirs == [logs, os.path.join(logs, 'recheck')]
        assert seen[1] == ('v0', [])
        assert len(out.rounds) == 1 and out.fixed and not out.result.passed

    def test_extraction_only_twice_stops(self, monkeypatch, tmp_path):
        out, dirs, _ = self._run(monkeypatch, tmp_path,
                                 [self._result(extraction=True), self._result(extraction=True)],
                                 [])
        assert len(dirs) == 2 and out.rounds == [] and not out.fixed

    def test_the_round_cap_is_fix_rounds(self, monkeypatch, tmp_path):
        monkeypatch.setattr(gate, 'FIX_ROUNDS', 3)
        out, dirs, _ = self._run(monkeypatch, tmp_path,
                                 [self._result('a'), self._result('b'), self._result('c'),
                                  self._result('d')],
                                 [('v1', []), ('v2', []), ('v3', [])])
        assert len(dirs) == 4 and len(out.rounds) == 3

    def test_the_prompt_names_the_earlier_edits(self):
        earlier = [gate.FixRound(['TIM contradiction: eight days'],
                                 [{'find': 'eight days', 'replace': 'five days'}])]
        prompt = gate.build_fix_prompt('s', 'Prose.', ['TIM contradiction: five days'],
                                       earlier=earlier)
        assert '## Earlier fixes' in prompt
        assert '- "eight days" became "five days"' in prompt
        assert "don't guess again" in prompt and 'change the rest' in prompt
        assert '## Earlier fixes' not in gate.build_fix_prompt('s', 'Prose.', ['x'])


class TestReextractAMisquote(_FixRounds):
    """#598 (Telemachy, 2026-11-05): a fix's re-check failed only on
    extraction's quote ("she would sit in his father's seat" for the prose's
    "he"). The fix edits prose, so nothing could repair it; the scene
    failed, and `write --keep-going` stopped the run with 18 scenes left. A
    second extraction of the same prose passed."""

    SAID = "she would sit in his father's seat"

    def _misquote(self, *tags, kind='quote', fact='a-fact', quote=SAID):
        r = self._result(*tags)
        rid = f'{SCENE}--{fact}'
        r.problems = {kind: [f'{SCENE}: {rid}']}
        r.proposed = [{'id': rid, 'quote': '' if kind == 'no quote' else quote}]
        return r

    def test_a_recheck_failing_only_on_a_misquote_extracts_again_and_passes(
            self, monkeypatch, tmp_path, capsys):
        e1 = [{'find': 'a', 'replace': 'b', 'problem': 1}]
        out, dirs, seen = self._run(monkeypatch, tmp_path,
                                    [self._result('a'), self._misquote(), self._result()],
                                    [('v1', e1)])
        logs = out.log_dir
        assert dirs == [logs, os.path.join(logs, 'recheck'), os.path.join(logs, 'reextract')]
        assert out.result.passed and out.prose == 'v1'
        assert len(out.rounds) == 1 and len(seen) == 1   # no fix was spent on it
        said = capsys.readouterr().out
        # SF-3 (#602's review): the fact, what was quoted, and what re-runs
        assert (f'{SCENE}: the extractor misquoted the prose ({SCENE}--a-fact: "{self.SAID}" '
                f'is not in the scene); gating the same prose again (extraction and the '
                f'check), not sending it to the fix' in said)
        assert out.reextraction == gate.Reextraction(
            [f'{SCENE}--a-fact: "{self.SAID}" is not in the scene'], gate.REGATE_PASSED)
        assert out.reextraction.summary().endswith(
            'so the same prose was gated again (extraction and the check): it passed')

    def test_a_misquote_after_the_last_round_extracts_again(self, monkeypatch, tmp_path):
        out, dirs, _ = self._run(monkeypatch, tmp_path,
                                 [self._result('a'), self._result('b'), self._misquote(),
                                  self._result()],
                                 [('v1', [{'find': 'a', 'replace': 'b'}]),
                                  ('v2', [{'find': 'b', 'replace': 'c'}])])
        logs = out.log_dir
        assert dirs[-1] == os.path.join(logs, 'reextract') and len(dirs) == 4
        assert out.result.passed and out.prose == 'v2'

    def test_a_missing_quote_is_the_extractors_too(self, monkeypatch, tmp_path):
        out, dirs, _ = self._run(monkeypatch, tmp_path,
                                 [self._result('a'), self._misquote(kind='no quote'),
                                  self._result()],
                                 [('v1', [{'find': 'a', 'replace': 'b'}])])
        assert out.result.passed and len(dirs) == 3
        # SF-3: a missing quote is not called a quote not in the scene
        assert out.reextraction.slips == [f'{SCENE}--a-fact: no quote']

    def test_a_long_quote_is_cut_and_many_slips_are_counted(self):
        r = self._misquote(quote='word ' * 40)
        r.problems['quote'] += [f'{SCENE}: {SCENE}--b', f'{SCENE}: {SCENE}--c',
                                f'{SCENE}: {SCENE}--d']
        slips = gate._describe_slips(r)
        assert slips[0] == (f'{SCENE}--a-fact: "' + ('word ' * 12).strip() + '…" is not in '
                            f'the scene')
        assert slips[1] == f'{SCENE}--b: its quote is not in the scene'   # no such row
        assert gate._slip_text(slips).endswith(f'{SCENE}--c: its quote is not in the scene; '
                                               f'and 1 more')

    def test_a_second_misquote_is_reported_not_repaired(self, monkeypatch, tmp_path):
        """No fuzzy match: the prose's words never replace the quote."""
        again = self._misquote(fact='b-fact', quote='he sat in the seat')
        out, dirs, _ = self._run(monkeypatch, tmp_path,
                                 [self._result('a'), self._misquote(), again],
                                 [('v1', [{'find': 'a', 'replace': 'b'}])])
        assert len(dirs) == 3 and out.result is again and not out.result.passed
        # SF-4 (#602's review): both runs' slips, the first's kept beside the second's
        r = out.reextraction
        assert (r.outcome, r.others) == (gate.REGATE_FAILED, False)
        assert r.slips == [f'{SCENE}--a-fact: "{self.SAID}" is not in the scene']
        assert r.again == [f'{SCENE}--b-fact: "he sat in the seat" is not in the scene']
        assert (f'misquoted the prose ({SCENE}--a-fact: ' in r.summary()
                and f'it misquoted the prose again ({SCENE}--b-fact: ' in r.summary()
                and "no quote is replaced with the prose's words" in r.summary())
        # the stop rule stands: a commit would write the wrong quote
        again._ctx = object()   # as a finished gate run has
        assert gate.can_commit_provisionally(out.result) == (
            'extraction left problems a commit would write')

    def test_findings_the_reextraction_brings_go_to_the_next_fix(self, monkeypatch, tmp_path):
        out, dirs, seen = self._run(monkeypatch, tmp_path,
                                    [self._result('a'), self._misquote(), self._result('b'),
                                     self._result()],
                                    [('v1', [{'find': 'a', 'replace': 'b'}]),
                                     ('v2', [{'find': 'b', 'replace': 'c'}])])
        logs = out.log_dir
        assert dirs == [logs, os.path.join(logs, 'recheck'), os.path.join(logs, 'reextract'),
                        os.path.join(logs, 'recheck-2')]
        assert self.fix_dirs == [logs, os.path.join(logs, 'reextract')]   # beside its run
        assert seen[1][0] == 'v1' and out.result.passed and len(out.rounds) == 2

    def test_once_per_invocation(self, monkeypatch, tmp_path):
        out, dirs, _ = self._run(monkeypatch, tmp_path,
                                 [self._result('a'), self._misquote(), self._result('b'),
                                  self._misquote()],
                                 [('v1', [{'find': 'a', 'replace': 'b'}]),
                                  ('v2', [{'find': 'b', 'replace': 'c'}])])
        assert len(dirs) == 4 and not out.result.passed and out.result.unresolved
        # the one there was: its run went on to round 2's fix
        assert out.reextraction.outcome == gate.REGATE_FAILED and out.reextraction.others
        assert out.reextraction.summary().endswith('it stopped on other problems (listed)')

    def test_round_ones_reroll_is_the_one_reextraction(self, monkeypatch, tmp_path, capsys):
        out, dirs, _ = self._run(monkeypatch, tmp_path,
                                 [self._misquote(), self._misquote()], [])
        assert len(dirs) == 2 and not out.result.passed
        assert out.reextraction.outcome == gate.REGATE_FAILED   # misquoted again
        assert 'the extractor misquoted the prose' in capsys.readouterr().out

    def test_a_reroll_for_another_extraction_problem_is_no_reextraction(self, monkeypatch,
                                                                         tmp_path):
        """SF-2 (#602's review): only a re-gate for slips is reported as one."""
        first = self._result()
        first.problems = {'ends again': [f'{SCENE}: some-state (resolves: act1-sc01)']}
        out, dirs, _ = self._run(monkeypatch, tmp_path, [first, self._misquote()], [])
        assert len(dirs) == 2 and out.reextraction is None   # and no second regate

    def test_another_extraction_problem_beside_it_is_not_retried(self, monkeypatch, tmp_path):
        mixed = self._misquote()
        mixed.problems['ends again'] = [f'{SCENE}: some-state (resolves: act1-sc01)']
        out, dirs, _ = self._run(monkeypatch, tmp_path, [self._result('a', 'c'), mixed],
                                 [('v1', [{'find': 'a', 'replace': 'b'}])])
        assert len(dirs) == 2 and out.result is mixed and out.reextraction is None

    def test_a_finding_beside_it_goes_to_the_fix_not_a_reextraction(self, monkeypatch,
                                                                    tmp_path):
        """The mixed case: the fix's re-check extracts the edited prose anyway."""
        out, dirs, seen = self._run(monkeypatch, tmp_path,
                                    [self._result('a', 'c'), self._misquote('b'),
                                     self._result()],
                                    [('v1', [{'find': 'a', 'replace': 'b'}]),
                                     ('v2', [{'find': 'b', 'replace': 'c'}])])
        logs = out.log_dir
        assert dirs == [logs, os.path.join(logs, 'recheck'), os.path.join(logs, 'recheck-2')]
        assert len(seen) == 2 and out.result.passed and out.reextraction is None

    def test_a_reextraction_that_fails_keeps_the_verdict_before_it(self, monkeypatch, tmp_path):
        r1 = self._misquote()
        out, dirs, _ = self._run(monkeypatch, tmp_path,
                                 [self._result('a'), r1, gate.GateError('cut off')],
                                 [('v1', [{'find': 'a', 'replace': 'b'}])])
        assert out.result is r1 and out.prose == 'v1' and len(dirs) == 3
        assert out.reextraction.outcome == gate.REGATE_ERROR
        assert out.reextraction.summary().endswith(
            'which could not finish (cut off); the verdict before it stands')

    def test_an_unexpected_error_after_the_last_round_keeps_its_edits(self, monkeypatch,
                                                                       tmp_path):
        """SF-5 (#602's review): an exception other than GateError escaped
        to write's catch-all, which keeps the prose as drafted: both
        rounds' edits were lost and nothing said so."""
        r2 = self._misquote()
        out, dirs, _ = self._run(monkeypatch, tmp_path,
                                 [self._result('a'), self._result('b'), r2,
                                  KeyError('proposed')],
                                 [('v1', [{'find': 'a', 'replace': 'b'}]),
                                  ('v2', [{'find': 'b', 'replace': 'c'}])])
        assert out.prose == 'v2' and out.fixed and len(out.rounds) == 2
        assert out.result is r2 and len(dirs) == 4
        assert out.reextraction.outcome == gate.REGATE_ERROR
        assert "could not finish (KeyError: 'proposed')" in out.reextraction.summary()

    def test_an_unexpected_error_in_a_later_round_keeps_round_ones_edits(self, monkeypatch,
                                                                       tmp_path):
        r1 = self._misquote()
        out, _, _ = self._run(monkeypatch, tmp_path,
                              [self._result('a'), r1, OSError('disk full')],
                              [('v1', [{'find': 'a', 'replace': 'b'}])])
        assert out.prose == 'v1' and out.result is r1
        assert 'could not finish (OSError: disk full)' in out.reextraction.summary()

    def test_a_partial_fix_run_failing_only_on_a_misquote_extracts_again(self, monkeypatch,
                                                                          tmp_path):
        """T-3 (#602's review): the run `_partial_fix` keeps is a re-check too."""
        e1 = [{'find': 'a', 'replace': 'b'}, {'find': 'c', 'replace': 'd'}]
        part_run = self._misquote()
        monkeypatch.setattr(gate, '_worse', lambda *a: 'fix round 1 left more problems')
        monkeypatch.setattr(gate, '_partial_fix',
                            lambda *a, **k: ([e1[0]], 'vp', part_run, '1 edit', []))
        out, dirs, seen = self._run(monkeypatch, tmp_path,
                                    [self._result('a', 'c'), self._result('e', 'f', 'g'),
                                     self._result()],
                                    [('v1', e1)])
        logs = out.log_dir
        assert dirs == [logs, os.path.join(logs, 'recheck'), os.path.join(logs, 'reextract')]
        assert out.result.passed and out.prose == 'vp' and len(seen) == 1
        assert out.reextraction.outcome == gate.REGATE_PASSED

    def test_an_inherited_finding_beside_a_misquote_is_extracted_again(self, monkeypatch,
                                                                       tmp_path):
        """T-3: an inherited contradiction doesn't block, so the misquote is
        all that stopped the re-check; the fix is never sent the inherited one."""
        r1 = self._misquote('old')
        r1.inherited = list(r1.check.findings)
        done = self._result('old')
        done.inherited = list(done.check.findings)
        out, dirs, seen = self._run(monkeypatch, tmp_path, [self._result('a'), r1, done],
                                    [('v1', [{'find': 'a', 'replace': 'b'}])])
        assert out.result is done and done.passed and len(dirs) == 3 and len(seen) == 1

    def test_only_extractor_slips(self):
        assert gate._only_extractor_slips(self._misquote()) == [
            f'quote: {SCENE}: {SCENE}--a-fact']
        assert gate._only_extractor_slips(self._misquote(kind='no quote')) == [
            f'no quote: {SCENE}: {SCENE}--a-fact']
        assert gate._only_extractor_slips(self._result()) == []          # passed

    # T-1 (#602's review): each guard, alone beside a misquote, stops the
    # retry (mutating any one of them left every test passing)

    def test_a_finding_beside_the_slip_is_not_slips_only(self):
        assert gate._only_extractor_slips(self._misquote('a')) == []

    def test_a_halt_beside_the_slip_is_not_slips_only(self):
        from storyforge.audit import Halt
        r = self._misquote()
        r.halts = [Halt('fixed', 'some-fact', 'it changes')]
        assert gate._only_extractor_slips(r) == []

    def test_a_plan_conflict_beside_the_slip_is_not_slips_only(self):
        r = self._misquote('a')
        r.plan_conflicts = list(r.findings)
        assert r.fixable == [] and gate._only_extractor_slips(r) == []

    def test_an_unverified_finding_beside_the_slip_is_not_slips_only(self):
        from storyforge.checker import Finding
        r = self._misquote()
        r.check.unverified = [Finding('contradiction', 'TIM', 'q', 'act1-sc01', 'e', '', 'w',
                                      problem='its quote is not in the scene')]
        assert gate._only_extractor_slips(r) == []

    def test_an_unruled_dispute_beside_the_slip_is_slips_only(self):
        """An unruled dispute is advisory (E4's re-record, #784), so it
        doesn't stop the re-extraction a slip earns."""
        r = self._misquote()
        from storyforge.checker import Dispute
        r.check.unruled = [Dispute('plan-fact', 'the plan says', 'the scene says')]
        assert gate._only_extractor_slips(r) == [f'quote: {SCENE}: {SCENE}--a-fact']

    @pytest.mark.parametrize('kind', [k for k in gate.UNRESOLVED
                                      if k not in gate._EXTRACTOR_SLIPS])
    def test_another_extraction_problem_beside_the_slip_is_not_slips_only(self, kind):
        r = self._misquote()
        r.problems[kind] = ['x']
        assert gate._only_extractor_slips(r) == []

    def test_an_inherited_finding_beside_the_slip_is_slips_only(self):
        """An inherited contradiction doesn't block: the slip is all that does."""
        r = self._misquote('a')
        r.inherited = list(r.check.findings)
        assert gate._only_extractor_slips(r) == [f'quote: {SCENE}: {SCENE}--a-fact']

    def test_the_slips_are_extraction_problems_that_block(self):
        """TD-3: one spelling of each kind, shared with extraction."""
        from storyforge import extract
        assert gate._EXTRACTOR_SLIPS == (extract.MISQUOTE, extract.NO_QUOTE, 'supersedes',
                                         'ends')
        assert set(gate._EXTRACTOR_SLIPS) <= set(gate.UNRESOLVED)
        assert set(gate._EXTRACTOR_SLIPS) <= set(extract.COMMITMENT_PROBLEMS)

    def test_a_misquote_is_extracted_again_once(self, monkeypatch, tmp_path):
        """#634: a quote stitched from two sentences apart is re-extracted
        once; a second misquote is the verdict, no third run."""
        out, dirs, _ = self._run(monkeypatch, tmp_path,
                                 [self._result('a'), self._misquote(), self._misquote()],
                                 [('v1', [{'find': 'a', 'replace': 'b'}])])
        logs = out.log_dir
        assert dirs == [logs, os.path.join(logs, 'recheck'), os.path.join(logs, 'reextract')]
        assert out.reextraction.outcome == gate.REGATE_FAILED and not out.result.passed

    @pytest.mark.parametrize('kind', ['supersedes', 'ends'])
    def test_a_link_naming_no_fact_in_force_is_extracted_again(self, monkeypatch, tmp_path,
                                                               capsys, kind):
        """#634 (iliad-teen): `ends` named an id the extractor made up from
        the `scene--first-words` pattern. No prose edit repairs it, so it
        earns the one re-extraction, not the fix, and is said for what it is."""
        slip = self._result()
        slip.problems = {kind: [f'{SCENE}: act1-sc01--a-made-up-id']}
        assert gate._only_extractor_slips(slip) == [f'{kind}: {SCENE}: act1-sc01--a-made-up-id']
        assert gate.problems_to_fix(slip) == []
        out, dirs, seen = self._run(monkeypatch, tmp_path,
                                    [self._result('a'), slip, self._result()],
                                    [('v1', [{'find': 'a', 'replace': 'b'}])])
        logs = out.log_dir
        assert dirs == [logs, os.path.join(logs, 'recheck'), os.path.join(logs, 'reextract')]
        assert out.result.passed and len(seen) == 1
        assert out.reextraction.slips == [f'{kind} act1-sc01--a-made-up-id: names no fact '
                                          f'in force']
        said = capsys.readouterr().out
        assert 'the extractor named a fact not in force (' in said
        assert out.reextraction.summary().startswith('the extractor named a fact not in force')

    def test_a_misquote_and_a_bad_link_are_both_named(self):
        r = self._misquote()
        r.problems['ends'] = [f'{SCENE}: act1-sc01--made-up']
        slips = gate._describe_slips(r)
        assert gate._slipped(slips) == 'misquoted the prose or named a fact not in force'
        assert gate._slipped(slips[:1]) == 'misquoted the prose'

    # #734 (diomedes-spears-ares, iliad-adult, 2026-11-16): both re-checks
    # failed on an `ends` slip beside a (false) possession finding; slips
    # earned the re-extraction only alone, so the last run couldn't be
    # committed provisionally and the session halted, 73 scenes not attempted

    def test_a_slip_beside_a_finding_after_the_last_round_extracts_again(
            self, monkeypatch, tmp_path):
        r2 = self._misquote('c')
        done = self._result('c')
        out, dirs, seen = self._run(monkeypatch, tmp_path,
                                    [self._result('a', 'x'), self._misquote('b'), r2, done],
                                    [('v1', [{'find': 'a', 'replace': 'b'}]),
                                     ('v2', [{'find': 'b', 'replace': 'c'}])])
        logs = out.log_dir
        assert dirs == [logs, os.path.join(logs, 'recheck'), os.path.join(logs, 'recheck-2'),
                        os.path.join(logs, 'reextract')]
        assert len(seen) == 2 and out.prose == 'v2'
        assert out.result is done and not out.result.unresolved   # no slip left
        # the findings before it stand in the new run
        assert self.gate_kwargs[-1]['standing'] is r2
        assert self.gate_kwargs[-1]['prose'] == 'v2'
        assert out.reextraction.standing == 1
        assert out.reextraction.summary().startswith(
            f'the extractor misquoted the prose ({SCENE}--a-fact: "{self.SAID}" is not in the '
            f'scene), so the same prose was gated again (extraction and the check, the 1 '
            f'finding(s) before it standing)')

    def test_a_slip_beside_a_finding_is_extracted_again_once(self, monkeypatch, tmp_path):
        """Round 1's re-roll took the one regate: none at the end."""
        first = self._result()
        first.problems = {'ends again': ['x']}
        out, dirs, _ = self._run(monkeypatch, tmp_path,
                                 [first, self._result('a'), self._misquote('b')],
                                 [('v1', [{'find': 'a', 'replace': 'b'}])])
        assert len(dirs) == 3 and out.reextraction is None

    def test_slips_beside_findings(self):
        assert gate._slips_beside_findings(self._misquote('a')) == [
            f'quote: {SCENE}: {SCENE}--a-fact']
        assert gate._slips_beside_findings(self._misquote()) == [   # alone, too
            f'quote: {SCENE}: {SCENE}--a-fact']
        assert gate._slips_beside_findings(self._result('a')) == []    # no slip
        assert gate._slips_beside_findings(self._result()) == []       # passed

    def test_a_halt_beside_a_slip_and_a_finding_stops_the_reextraction(self):
        from storyforge.audit import Halt
        r = self._misquote('a')
        r.halts = [Halt('fixed', 'some-fact', 'it changes')]
        assert gate._slips_beside_findings(r) == []

    def test_a_plan_conflict_beside_a_slip_stops_the_reextraction(self):
        """A re-roll of the check that missed it would pass prose that has it."""
        r = self._misquote('a', 'b')
        r.plan_conflicts = r.findings[:1]
        assert gate._slips_beside_findings(r) == []

    def test_an_unruled_dispute_beside_a_slip_does_not_stop_the_reextraction(self):
        from storyforge.checker import Dispute
        r = self._misquote('a')
        r.check.unruled = [Dispute('plan-fact', 'the plan says', 'the scene says')]
        assert gate._slips_beside_findings(r) == [f'quote: {SCENE}: {SCENE}--a-fact']

    @pytest.mark.parametrize('kind', [k for k in gate.UNRESOLVED
                                      if k not in gate._EXTRACTOR_SLIPS])
    def test_another_extraction_problem_stops_the_reextraction(self, kind):
        r = self._misquote('a')
        r.problems[kind] = ['x']
        assert gate._slips_beside_findings(r) == []

    def test_a_slip_beside_unverified_findings_only_keeps_them_standing(
            self, monkeypatch, tmp_path):
        """T-1 (#734's review): unverified findings count as standing too;
        without them a re-roll could pass the prose."""
        from storyforge.checker import Finding
        r2 = self._misquote()
        r2.check.unverified = [Finding('contradiction', 'TIM', 'c', 'act1-sc01',
                                       'Dorren Hayle pressed the brass calipers', '', 'why',
                                       problem='its quote is not in the scene')]
        out, dirs, _ = self._run(monkeypatch, tmp_path,
                                 [self._result('a', 'x'), self._misquote('b'), r2,
                                  self._result()],
                                 [('v1', [{'find': 'a', 'replace': 'b'}]),
                                  ('v2', [{'find': 'b', 'replace': 'c'}])])
        assert dirs[-1] == os.path.join(out.log_dir, 'reextract')
        assert self.gate_kwargs[-1]['standing'] is r2
        assert out.reextraction.standing == len(r2.unverified) == 1

    def test_a_discarded_round_then_a_slip_beside_a_finding_extracts_once(
            self, monkeypatch, tmp_path):
        """T-2 (#734's review): round 2's fix is discarded; the run kept has
        a slip beside a finding, so it is extracted again, its findings
        standing, after the blocked list was put back to it."""
        kept = self._misquote('b')
        monkeypatch.setattr(gate, '_worse', lambda n, *a: 'fix round 2 made it worse'
                            if n == 2 else '')
        monkeypatch.setattr(gate, '_partial_fix', lambda *a, **k: None)
        done = self._result('b')
        out, dirs, _ = self._run(monkeypatch, tmp_path,
                                 [self._result('a', 'x'), kept, self._result('c', 'd', 'e'),
                                  done],
                                 [('v1', [{'find': 'a', 'replace': 'b'}]),
                                  ('v2', [{'find': 'b', 'replace': 'c'}])])
        logs = out.log_dir
        assert out.discarded == 2 and out.prose == 'v1'
        assert dirs == [logs, os.path.join(logs, 'recheck'), os.path.join(logs, 'recheck-2'),
                        os.path.join(logs, 'reextract')]
        assert self.blocked == [kept]            # put back before the re-extraction
        assert self.gate_kwargs[-1]['standing'] is kept
        assert self.gate_kwargs[-1]['prose'] == 'v1'
        assert out.result is done and out.reextraction.standing == 1

    def test_a_ruling_on_a_dispute_no_longer_raised_does_not_stand(self):
        """CR-4 (#734's review): the finding ruled on a dispute the new
        extraction doesn't raise ruled on a reading that is gone."""
        from storyforge.checker import CheckResult, Dispute, Finding
        ruled = Finding('contradiction', 'KNO', 'q', '', 'Diomedes wounded Ares',
                        'ares-wounded', 'why')
        run = gate.GateResult(SCENE, check=CheckResult(SCENE, findings=[ruled]))
        run.problems = {'ends registry': [f'{SCENE}: ares-wounded (resolves: blank)']}
        dropped = CheckResult(SCENE)
        gate._carry_standing(dropped, run, [])
        assert dropped.findings == []
        raised = CheckResult(SCENE)
        gate._carry_standing(raised, run, [Dispute('ares-wounded', 's', 'c')])
        assert raised.findings == [ruled]

    def test_standing_findings_join_the_runs_own(self):
        from storyforge.checker import CheckResult, Finding

        def finding(words, **k):
            return Finding('contradiction', 'TIM', 'q', 'act1-sc01', words, '', 'why', **k)
        same = 'Dorren Hayle pressed the brass calipers'
        other = 'The archive door was locked at dusk'
        unsure = 'Tessa walked four hours along the eastern ridge'
        run = gate.GateResult(SCENE, check=CheckResult(
            SCENE, findings=[finding(same), finding(other)],
            unverified=[finding(unsure, problem='p')]))
        check = CheckResult(SCENE, findings=[finding(same)])
        gate._carry_standing(check, run)
        assert [f.established_quote for f in check.findings] == [same, other]
        assert [f.established_quote for f in check.unverified] == [unsure]

    def test_one_regate_per_call(self):
        once = gate._OneRegate()
        assert not once.taken and once.take() and once.taken and not once.take()


@pytest.mark.real_gate
def test_a_misquote_after_a_fix_no_longer_stops_write(project_dir, tmp_path, capsys):
    """#598 end to end, through write's gate step with `--keep-going`: the
    first run's contradiction is fixed, the re-check's extraction misquotes
    the prose, and a second extraction of the same prose passes. The scene
    is committed, so the run goes on, and the re-extraction's spend is a
    `gate` row like the other runs'."""
    from storyforge import cmd_write
    scene_file = os.path.join(project_dir, 'scenes', f'{SCENE}.md')
    with open(scene_file, encoding='utf-8') as f:
        assert HERE in f.read()
    right = 'Blank parchment. Not even a contour line.'
    # #736: the first fact quotes the words the fix replaces, so the re-check
    # extracts again (a fix that leaves every quote alone carries the facts)
    quotes = iter([HERE, 'Blank vellum. Not even a contour line.', right])
    calls = []

    def fake(path, body, **k):
        prompt = _prompt_text(body['messages'][0]['content'])
        if 'tools' in body:
            calls.append('check')
            return _text({'findings': [_contradiction()] if HERE in prompt else [],
                          'kept': []})
        if 'edits' in json.dumps(body.get('output_config', {})):
            calls.append('fix')
            return _text({'edits': [{'problem': 1, 'find': HERE,
                                     'replace': 'a village of some size'}]})
        calls.append('extract')
        return _text({'commitments': [_commitment(statement='The map is blank there',
                                                  quote=next(quotes))]})
    with patch('storyforge.api._api_request', side_effect=_with_persistence(fake)):
        passed, why = cmd_write._gate_drafted_scene(project_dir, SCENE, scene_file, 'draft',
                                                    str(tmp_path / 'logs'), keep_going=True)
    assert (passed, why) == (True, '')
    assert calls == ['extract', 'check', 'fix', 'extract', 'check', 'extract', 'check']
    said = capsys.readouterr().out
    assert 'Gate passed' in said
    # SF-2 (#602's review): the author can see a misquote happened
    assert ('NOTE: the extractor misquoted the prose (' in said
            and '"Blank vellum. Not even a contour line." is not in the scene), so the same '
                'prose was gated again (extraction and the check): it passed' in said)
    mine = [r for r in ledger.load(project_dir) if r['scene_id'] == SCENE
            and ledger.is_commitment(r)]
    assert [r['quote'] for r in mine] == [right]
    with open(scene_file, encoding='utf-8') as f:
        assert 'a village of some size' in f.read()
    assert SCENE not in gate.pending(project_dir)
    with open(os.path.join(project_dir, 'working', 'costs', 'ledger.csv')) as f:
        ops = [line.split('|') for line in f.read().splitlines()]
    op, tokens = ops[0].index('operation'), ops[0].index('input_tokens')
    # every reply 1 token: three gate runs of extraction, persistence and
    # the check, the re-extraction's included, and the one fix
    assert sum(int(r[tokens]) for r in ops[1:] if r[op] == 'gate') == 9
    assert sum(int(r[tokens]) for r in ops[1:] if r[op] == 'gate-fix') == 1


@pytest.mark.real_gate
def test_a_second_misquote_holds_the_fact_and_write_goes_on(project_dir, tmp_path):
    """#598 stopped a scene whose quote was still not the prose's after the
    re-extraction. E4's re-record (#784): the second reading makes the same
    slip, and three scenes stopped on the gate's own extraction. The
    misquoted fact is now held back (not recorded, said) and the scene
    passes; no wrong quote is committed."""
    from storyforge import cmd_write
    scene_file = os.path.join(project_dir, 'scenes', f'{SCENE}.md')
    wrong = 'Blank vellum. Not even a contour line.'
    # #736: the first fact quotes the words the fix replaces, so the re-check
    # extracts again (a fix that leaves every quote alone carries the facts)
    quotes = iter([HERE, wrong, wrong])
    calls = []

    def fake(path, body, **k):
        prompt = _prompt_text(body['messages'][0]['content'])
        calls.append('check' if 'tools' in body else 'fix' if 'edits' in json.dumps(
            body.get('output_config', {})) else 'extract')
        if 'tools' in body:
            return _text({'findings': [_contradiction()] if HERE in prompt else [],
                          'kept': []})
        if 'edits' in json.dumps(body.get('output_config', {})):
            return _text({'edits': [{'problem': 1, 'find': HERE,
                                     'replace': 'a village of some size'}]})
        return _text({'commitments': [_commitment(statement='The map is blank there',
                                                  quote=next(quotes))]})
    before = len(ledger.load(project_dir))
    with patch('storyforge.api._api_request', side_effect=_with_persistence(fake)):
        passed, why = cmd_write._gate_drafted_scene(project_dir, SCENE, scene_file, 'draft',
                                                    str(tmp_path / 'logs'), keep_going=True)
    assert passed and why == ''
    # T-2 (#602's review): the re-extraction ran (a third extraction)
    assert calls == ['extract', 'check', 'fix', 'extract', 'check', 'extract', 'check']
    assert not any(r.get('quote') == wrong for r in ledger.load(project_dir))
    assert len(ledger.load(project_dir)) == before
    assert SCENE not in gate.pending(project_dir)


@pytest.mark.real_gate
def test_a_reextraction_that_crashes_keeps_the_fixed_prose_and_says_so(project_dir, tmp_path,
                                                                       monkeypatch):
    """SF-5 (#602's review), through write: the fix's edit is written to the
    scene, and the pending reason names the error, not "the gate failed
    unexpectedly" with the prose as drafted."""
    from storyforge import cmd_write
    scene_file = os.path.join(project_dir, 'scenes', f'{SCENE}.md')
    # #736: the first fact quotes the words the fix replaces, so the re-check
    # extracts again (a fix that leaves every quote alone carries the facts)
    quotes = iter([HERE,
                   'Blank vellum. Not even a contour line.'])

    def fake(path, body, **k):
        prompt = _prompt_text(body['messages'][0]['content'])
        if 'tools' in body:
            return _text({'findings': [_contradiction()] if HERE in prompt else [],
                          'kept': []})
        if 'edits' in json.dumps(body.get('output_config', {})):
            return _text({'edits': [{'problem': 1, 'find': HERE,
                                     'replace': 'a village of some size'}]})
        return _text({'commitments': [_commitment(statement='The map is blank there',
                                                  quote=next(quotes))]})
    real, runs = gate.gate_scene, []

    def gate_run(*a, **k):
        runs.append(k['log_dir'])
        if len(runs) == 3:
            raise KeyError('id')
        return real(*a, **k)
    monkeypatch.setattr(gate, 'gate_scene', gate_run)
    with patch('storyforge.api._api_request', side_effect=_with_persistence(fake)):
        passed, why = cmd_write._gate_drafted_scene(project_dir, SCENE, scene_file, 'draft',
                                                    str(tmp_path / 'logs'), keep_going=True)
    assert not passed and runs[-1].endswith('reextract')
    with open(scene_file, encoding='utf-8') as f:
        assert 'a village of some size' in f.read()
    reason = gate.pending(project_dir)[SCENE]['reason']
    assert "could not finish (KeyError: 'id'); the verdict before it stands" in reason
    assert 'failed unexpectedly' not in reason


class TestFirstFixNeverWorse(_FixRounds):
    """mended-bridle (2026-11-03): the draft gave Cora the left-hand grip its
    brief and the ledger give. The check reported it against a later scene
    (the one in error) with two real problems; the first fix made the scene
    match that scene, and its re-check failed on one broken promise, in the
    words the fix wrote. Round 1's prose was kept unconditionally, so the
    worse scene was written."""

    TAIL = (' Out on the flat the wind had dropped. Emmett walked the roan along the fence '
            'line and counted the posts, and the sun stood a hand above the ridge.')
    PROSE = ('A man had lain on the shelf for two days. She took the case in her left hand, '
             'the strap looped between two fingers. Her right hand came up empty to the '
             'cheekpiece. The coffeepot sat cold on the stove.' + TAIL)
    FIXED = ('A man had lain on the shelf. She kept the case on her right shoulder, two '
             'fingers hooked under the strap. Her left hand came up to the cheekpiece. The '
             'coffeepot was already hot on the stove.' + TAIL)
    EDITS = [{'problem': 1, 'find': ' for two days', 'replace': ''},
             {'problem': 3, 'find': 'took the case in her left hand',
              'replace': 'kept the case on her right shoulder'}]

    def _finding(self, kind, quote, source='cache', established='the case riding her '
                 'right shoulder the way her father had', fact_id='', code='TRT'):
        from storyforge.checker import Finding
        return Finding(kind, code, quote, source, established, fact_id, 'why')

    def _with(self, *findings):
        from storyforge.checker import CheckResult
        return gate.GateResult(SCENE, check=CheckResult(SCENE, findings=list(findings)))

    def _first(self):
        return self._with(
            self._finding('contradiction', 'A man had lain on the shelf for two days',
                          source='judges-morning', established='Watch her. Route, methods, '
                          'schedule.', code='PHY'),
            self._finding('contradiction', 'The coffeepot sat cold on the stove',
                          established='He had had it on since he saw the dust', code='PHY'),
            self._finding('contradiction', 'She took the case in her left hand'))

    def _promise(self, quote):
        return self._finding('broken-promise', quote, source='',
                             established='"Left hand on the case. Right hand free."',
                             fact_id='key_dialogue', code='PRM')

    def test_a_first_fix_that_breaks_a_promise_in_its_own_words_is_discarded(
            self, monkeypatch, tmp_path):
        first = self._first()
        again = self._with(self._promise('She kept the case on her right shoulder'))
        # the retry with the edit that didn't do it (#556) can't finish
        out, dirs, _ = self._run(monkeypatch, tmp_path, [first, again, GateError('x')],
                                 [(self.FIXED, self.EDITS)])
        assert _blocking_count(again) < _blocking_count(first)   # fewer, and still worse
        assert out.prose == self.PROSE and not out.fixed and out.discarded == 1
        assert out.result is first and out.first is first and out.rounds == []
        assert len(dirs) == 3   # the partial retry; no second round on discarded prose
        assert dirs[2].endswith('partial-1')
        assert out.notes[0].startswith('fix round 1 brought in 1 problem(s) (PRM breaks the '
                                       'brief [key_dialogue]')
        assert out.notes[0].endswith('kept the prose as given and the first verdict')
        assert self.blocked == [first]   # gate-blocked.csv is the kept run's again

    def test_a_first_fix_that_leaves_more_problems_is_discarded(self, monkeypatch, tmp_path):
        first = self._with(self._finding('contradiction', 'The coffeepot sat cold on the '
                                         'stove', code='PHY'))
        again = self._with(*[self._finding('contradiction', q, source=s, code='PHY')
                             for q, s in (('words not in the scene', 'x'),
                                          ('other words not in it', 'y'))])
        out, _, _ = self._run(monkeypatch, tmp_path, [first, again],
                              [(self.FIXED, self.EDITS)])
        assert out.prose == self.PROSE and out.result is first
        assert out.notes[0].startswith('fix round 1 left 2 problem(s), more than the 1')
        # SF-3 (#504's review): they couldn't be placed, and that is said
        assert out.notes[1] == ('fix round 1: 2 new finding(s) of the check after it could '
                                'not be placed in the fixed prose (PHY vs x, PHY vs y): '
                                'judged by the problem count only')

    def test_findings_in_words_the_fix_left_alone_do_not_count_against_it(self, monkeypatch,
                                                                          tmp_path):
        """E4's missing-persons (2026-11-03): the fix cleared both first
        findings and the re-check found four new ones, all in words it
        hadn't touched. They are in the prose as given too: a plain count
        threw away a good fix."""
        first = self._first()
        alone = ['the wind had dropped', 'Emmett walked the roan', 'counted the posts',
                 'a hand above the ridge']
        again = self._with(*[self._finding('contradiction', q, source=f's{i}', code='TIM')
                             for i, q in enumerate(alone)])
        out, _, _ = self._run(monkeypatch, tmp_path, [first, again],
                              [(self.FIXED, self.EDITS), (self.FIXED, [])])
        assert out.prose == self.FIXED and out.result is again
        # #737: they stand in the run kept, and that is said
        assert out.notes == ['fix round 1: 4 new finding(s) of the check after it in words '
                             'the fix left alone (TIM vs s0, TIM vs s1, TIM vs s2, TIM vs s3): '
                             'not the fix\'s, so they stand for the next round or the author']

    def test_a_finding_next_to_the_words_a_fix_put_in_counts(self, monkeypatch, tmp_path):
        """E4's missing-persons, round 2: the fix added words right after
        "Seven forty-one." and the re-check still found the calendar wrong.
        The first quote, untouched but next to the insert, was what it
        fixed: it counts, so two findings after against four before is not
        worse."""
        before, after = 'She picked up the phone. Seven forty-one. The coffee was cold.', (
            'She picked up the phone. Seven forty-one, the morning after. The coffee was cold.')
        f = self._finding('contradiction', 'She picked up the phone. Seven forty-one.',
                          source='scenes.csv')
        d = gate._diff(before, after)
        assert not gate._in_untouched_text(f, d, before=True)
        assert not gate._in_untouched_text(self._finding('contradiction', 'The coffee was '
                                                         'cold'), d, before=True)
        far = before + ' ' + 'Nothing else moved in the house that morning.'
        d = gate._diff(far, after + far[len(before):])
        assert gate._in_untouched_text(self._finding('contradiction', 'in the house that '
                                                     'morning'), d, before=True)

    @pytest.mark.parametrize('gap, alone', [(3, False), (4, True), (5, True)])
    def test_away_from_the_fix_means_four_unchanged_words_between(self, gap, alone):
        """TD-5 (#504's review): code and docs say the same thing."""
        filler = ' '.join(f'w{i}' for i in range(gap))
        before = f'alpha beta gamma {filler} one two three'
        after = f'alpha beta CHANGED {filler} one two three'
        d = gate._diff(before, after)
        f = self._finding('contradiction', 'one two three')
        assert gate._in_untouched_text(f, d) is alone

    def test_a_new_finding_in_words_the_fix_left_alone_is_not_the_fixs(self, monkeypatch,
                                                                        tmp_path):
        """Two readings of the same words differ: a re-check finds things the
        first run didn't, and that doesn't make the fix worse."""
        first = self._first()
        again = self._with(self._finding('contradiction', 'A man had lain on the shelf',
                                         source='arrival', code='PHY'))
        out, _, _ = self._run(monkeypatch, tmp_path, [first, again],
                              [(self.FIXED, self.EDITS), (self.FIXED, [])])
        assert out.prose == self.FIXED and out.result is again and out.notes == []
        assert len(out.rounds) == 1

    def test_a_problem_the_fix_did_not_clear_is_not_one_it_brought_in(self, monkeypatch,
                                                                      tmp_path):
        """The same contradiction (same source, same established words) in
        the rewritten words: a half-fix. The fix didn't clear it, it didn't
        make it, and round 2 is for it (T-3, #504's review: round 2 runs)."""
        first = self._first()
        again = self._with(self._finding('contradiction', 'She kept the case on her right '
                                         'shoulder'))
        last = self._with()
        v2 = self.FIXED.replace('right shoulder', 'left hand')
        out, dirs, seen = self._run(monkeypatch, tmp_path, [first, again, last],
                                    [(self.FIXED, self.EDITS),
                                     (v2, [{'find': 'right shoulder', 'replace': 'left hand'}])])
        assert len(seen) == 2 and len(dirs) == 3 and seen[1][0] == self.FIXED
        assert out.prose == v2 and out.result is last and out.notes == []

    def test_another_contradiction_with_the_same_file_is_new(self, monkeypatch, tmp_path):
        """CR-3/SF-4 (#504's review): a bible or the calendar is one source
        for many facts; a fix that swaps one contradiction with it for
        another (other established words) made the new one."""
        first = self._first()
        again = self._with(self._finding('contradiction', 'She kept the case on her right '
                                         'shoulder', established='Thomas watched the strap '
                                         'go slack in her fingers'))
        out, _, _ = self._run(monkeypatch, tmp_path, [first, again, GateError('x')],
                              [(self.FIXED, self.EDITS)])
        assert out.prose == self.PROSE and out.result is first
        assert out.notes[0].startswith('fix round 1 brought in 1 problem(s) (TRT contradicts '
                                       'cache')

    def test_the_edits_that_held_are_kept_when_one_broke_a_promise(self, monkeypatch,
                                                                    tmp_path):
        """B-030 (#556): one fix rewrote three problems; the third edit broke
        the brief, and the whole fix (the two good ones with it) was thrown
        away. Now the edit that brought the problem in is dropped, the rest
        re-gated, and kept when that isn't worse."""
        first = self._first()
        again = self._with(self._promise('She kept the case on her right shoulder'))
        partial = gate.GateResult(SCENE)   # no check problems: passed
        partial.check = __import__('storyforge.checker', fromlist=['CheckResult']).CheckResult(
            SCENE, findings=[])
        out, dirs, _ = self._run(monkeypatch, tmp_path, [first, again, partial],
                                 [(self.FIXED, self.EDITS)])
        assert out.result is partial and out.fixed and out.discarded == 0
        # the edited paragraph is laid out a sentence per line, the rest keep their bytes
        from storyforge.scene_layout import sentence_lines
        assert out.prose == sentence_lines(self.PROSE.replace(' for two days', ''),
                                           old=self.PROSE)
        assert [r.edits for r in out.rounds] == [[self.EDITS[0]]]
        assert 'kept its 1 edit(s) that did not' in out.notes[0]
        assert 'took the case in her left hand' in out.notes[0]

    def test_a_partial_fix_that_is_worse_is_discarded_too(self, monkeypatch, tmp_path):
        first = self._first()
        again = self._with(self._promise('She kept the case on her right shoulder'))
        worse = self._with(*[self._finding('contradiction', q, source=s, code='PHY')
                             for q, s in (('a', 'x'), ('b', 'y'), ('c', 'z'), ('d', 'w'))])
        out, _, _ = self._run(monkeypatch, tmp_path, [first, again, worse],
                              [(self.FIXED, self.EDITS)])
        assert out.result is first and out.prose == self.PROSE and out.discarded == 1

    def test_a_single_edit_fix_is_not_retried(self, monkeypatch, tmp_path):
        first = self._first()
        again = self._with(self._promise('She kept the case on her right shoulder'))
        out, dirs, _ = self._run(monkeypatch, tmp_path, [first, again],
                                 [(self.FIXED, [self.EDITS[1]])])
        assert out.result is first and len(dirs) == 2

    @pytest.mark.parametrize('before, after, persists', [
        # the same scripted line broken again: the problem left, not a new one
        (('key_dialogue', '"Left hand on the case. Right hand free."'),
         ('key_dialogue', '"Left hand on the case. Right hand free."'), True),
        # another scripted line of the same field: a new promise broken
        (('key_dialogue', '"Left hand on the case. Right hand free."'),
         ('key_dialogue', '"You are Cora Dunning."'), False),
        # a registry promise: the id is the promise
        (('rowan-field-books-cached', 'x'), ('rowan-field-books-cached', 'y'), True),
    ])
    def test_the_same_promise_persists(self, before, after, persists):
        """T-2 (#504's review): the broken-promise branch of _persists."""
        a = self._finding('broken-promise', '', source='', fact_id=after[0],
                          established=after[1], code='PRM')
        b = self._finding('broken-promise', '', source='', fact_id=before[0],
                          established=before[1], code='PRM')
        assert gate._persists(a, [b]) is persists

    @pytest.mark.parametrize('fact_a, fact_b, persists', [
        ('cora-left-hand', 'cora-left-hand', True),
        ('cora-left-hand', 'rowan-right-shoulder', False),
        ('', '', False),   # no source, no fact: not shown to be the same
    ])
    def test_a_ledger_contradiction_persists_by_fact_id(self, fact_a, fact_b, persists):
        """T-2: a contradiction with the ledger (no source scene)."""
        est = 'Cora carries the transit case in her left hand'
        a = self._finding('contradiction', 'q', source='', fact_id=fact_a, established=est)
        b = self._finding('contradiction', 'q', source='', fact_id=fact_b, established=est)
        assert gate._persists(a, [b]) is persists

    def _registry_promise(self):
        # no four words in a row of the prose: only the kept quote places it
        return self._finding('broken-promise', '', source='', established='Cora keeps the '
                             'transit case close', fact_id='cora-left-hand', code='PRM')

    def test_a_fix_that_takes_out_a_promises_kept_words_is_discarded(self, monkeypatch,
                                                                      tmp_path):
        """CR-2 (#504's review): the re-check reports the promise broken with
        no quote (its words are gone), the count is unchanged, and the fix
        was kept. #737: the run before found it kept in the words the fix
        replaced, which ties it to the fix."""
        first = self._with(self._finding('contradiction', 'The coffeepot sat cold on the '
                                         'stove', code='PHY'))
        first.check.kept = [('cora-left-hand', 'She took the case in her left hand')]
        again = self._with(self._registry_promise())
        out, _, _ = self._run(monkeypatch, tmp_path, [first, again, GateError('x')],
                              [(self.FIXED, self.EDITS)])
        assert out.prose == self.PROSE and out.result is first
        assert out.notes[0].startswith('fix round 1 brought in 1 problem(s) (PRM breaks')

    def test_a_kept_quote_ties_a_promise_to_the_edit_that_took_it_out(self):
        """#737, B-030: the partial fix drops the edit whose `find` held the
        kept words, and keeps the other."""
        first = self._with()
        first.check.kept = [('cora-left-hand', 'She took the case in her left hand')]
        d = gate._diff(self.PROSE, self.FIXED)
        assert gate._bad_edits(self.EDITS, [self._registry_promise()], d, first) == [1]
        assert gate._bad_edits(self.EDITS, [self._registry_promise()], d) is None

    def test_a_fix_that_takes_out_a_brief_lines_words_is_discarded(self, monkeypatch,
                                                                    tmp_path):
        """A brief field's promise has no kept quote: the fix changed four of
        its words in a row where the prose had them."""
        first = self._with(self._finding('contradiction', 'The coffeepot sat cold on the '
                                         'stove', code='PHY'))
        again = self._with(self._finding('broken-promise', '', source='',
                                         established='Her right hand came up empty to the '
                                         'cheekpiece', fact_id='key_actions', code='PRM'))
        out, _, _ = self._run(monkeypatch, tmp_path, [first, again, GateError('x')],
                              [(self.FIXED, self.EDITS)])
        assert out.prose == self.PROSE and out.result is first
        assert out.notes[0].startswith('fix round 1 brought in 1 problem(s) (PRM breaks')

    def test_a_promise_nothing_places_is_judged_by_the_count(self, monkeypatch, tmp_path):
        """#737: no quote, no kept quote before, and none of its words
        changed: nothing ties it to the fix. One problem before, one after:
        not worse, the fix is kept, and the new finding stands, said."""
        first = self._with(self._finding('contradiction', 'The coffeepot sat cold on the '
                                         'stove', code='PHY'))
        again = self._with(self._promise(''))
        out, _, _ = self._run(monkeypatch, tmp_path, [first, again],
                              [(self.FIXED, self.EDITS), (self.FIXED, [])])
        assert out.prose == self.FIXED and out.result is again
        assert out.notes == ['fix round 1: 1 new finding(s) of the check after it could not '
                             'be placed in the fixed prose (PRM vs key_dialogue): judged by '
                             'the problem count only']

    def test_a_new_broken_promise_far_from_the_fix_is_not_its(self, monkeypatch, tmp_path):
        """Its nearest words are in a paragraph the fix never came near: a
        reading's variance, as for a contradiction."""
        first = self._with(self._finding('contradiction', 'The coffeepot sat cold on the '
                                         'stove', code='PHY'))
        again = self._with(self._promise('a hand above the ridge'))
        out, _, _ = self._run(monkeypatch, tmp_path, [first, again],
                              [(self.FIXED, self.EDITS), (self.FIXED, [])])
        assert out.prose == self.FIXED and out.result is again
        assert out.notes == ['fix round 1: 1 new finding(s) of the check after it in words '
                             'the fix left alone (PRM vs key_dialogue): not the fix\'s, so '
                             'they stand for the next round or the author']

    def test_a_quote_across_words_the_fix_took_out_is_the_fixs(self):
        before = 'He did not see her. She rode on.'
        after = 'He did see her. She rode on.'
        d = gate._diff(before, after)
        f = self._finding('contradiction', 'He did see her')
        assert gate._placement(f, None, d) == gate.EDITED
        assert gate._placement(self._finding('contradiction', 'She rode on'), None,
                               d) != gate.EDITED

    def test_a_quote_found_outside_the_edit_too_is_not_tied_to_it(self):
        before = 'The river ran high. The road was dry.'
        after = 'The river ran high. The road was dry. The river ran high.'
        f = self._finding('contradiction', 'The river ran high')
        d = gate._diff(before, after)
        assert gate._placement(f, None, d) != gate.EDITED

    def test_a_reroll_with_no_edit_keeps_its_verdict(self, monkeypatch, tmp_path):
        """Extraction-only: the same prose gated again, its verdict stands
        even with more problems (they are the prose's, not a fix's)."""
        again = self._result('a', 'b')
        out, dirs, _ = self._run(monkeypatch, tmp_path,
                                 [self._result(extraction=True), again, self._result('c')],
                                 [(self.PROSE, [])])
        assert out.notes == [] and out.result is again and len(dirs) == 2

    def test_a_pass_after_the_first_fix_is_kept(self, monkeypatch, tmp_path):
        out, _, _ = self._run(monkeypatch, tmp_path, [self._first(), self._with()],
                              [(self.FIXED, self.EDITS)])
        assert out.result.passed and out.prose == self.FIXED and out.fixed


class TestNeverWorseOnEditedTextOnly(_FixRounds):
    """#737: *Wrath Like Smoke*'s overnight run (2026-11-16/17), report A
    of the checker review (section 6). `aphrodite-drives-helen-to-bed`'s
    first run found one real blocking error (Paris is on the bed, then is
    led to it); the fix took it out. On the re-check the promise questions
    newly answered no/no to `paris-rescued-by-aphrodite`, a registry fact
    the ledger sets up in this scene (so it blocks), on words the fix never
    touched. The never-worse rule read it as the fix's and threw the fix
    away. Rebuilt from the report's account and the scene (the logs aren't
    in the repo)."""

    SCENE_ID = 'aphrodite-drives-helen-to-bed'
    KEPT = 'He is on the bed, as she said. Washed.'
    PROSE = (
        'His house is cool after the street.\n'
        'Helen goes through to her own room, and the old woman goes in ahead of her, and '
        'there he is.\n\n'
        'He is on the bed, as she said.\nWashed.\n'
        'His hair is loose and damp and combed out over his shoulders.\n'
        'Across his throat, under the jaw, there is a red welt where the helmet strap cut '
        'into him.\n\n'
        'He sits up on the bed and looks at her, the whole of her, slowly, from the white '
        'mantle down to her feet.\n'
        'He holds out his hand.\n\n'
        'The room is very quiet.\n'
        'She looks at the hand.\n'
        'Long fingers.\n'
        'The hard little calluses on the first three from the bowstring.\n\n'
        'She gets up from the chair.\n\n'
        'She lets the mantle slide back off her hair and takes his hand, and goes with him '
        'to the bed.\n')
    FIND = 'and takes his hand, and goes with him to the bed.'
    REPLACE = 'and takes his hand, and lies down beside him.'
    FIXED = PROSE.replace(FIND, REPLACE)
    EDITS = [{'problem': 1, 'find': FIND, 'replace': REPLACE}]

    def _first(self, kept=True):
        from storyforge.checker import CheckResult, Finding
        f = Finding('contradiction', 'BLK', 'takes his hand, and goes with him to the bed.',
                    self.SCENE_ID, 'He is on the bed, as she said.', '',
                    '(contradiction) Paris is already on the bed')
        r = gate.GateResult(self.SCENE_ID, check=CheckResult(self.SCENE_ID, findings=[f]))
        if kept:
            r.check.kept = [('paris-rescued-by-aphrodite', self.KEPT)]
        return r

    def _promise(self, fact_id='paris-rescued-by-aphrodite',
                 text='Aphrodite rescued Paris from the duel'):
        from storyforge.checker import Finding
        from storyforge.questions import CODE_OF_TYPE
        return Finding('broken-promise', CODE_OF_TYPE['promise'], '', '', text, fact_id,
                       '(question, asked 2 times) the scene does not deliver it')

    def _again(self, *findings):
        from storyforge.checker import CheckResult
        return gate.GateResult(self.SCENE_ID, check=CheckResult(self.SCENE_ID,
                                                                findings=list(findings)))

    def test_the_logged_run_keeps_the_fix(self, monkeypatch, tmp_path):
        """The fix is kept, and the promise finding stands in the run kept
        (the next round's, or the author's), said."""
        first, again = self._first(), self._again(self._promise())
        assert gate._worse(1, first, again, gate._diff(self.PROSE, self.FIXED)) == ''
        before_run = [(f.kind, f.fact_id, f.established_quote) for f in again.findings]
        out, dirs, _ = self._run(monkeypatch, tmp_path, [first, again],
                                 [(self.FIXED, self.EDITS), (self.FIXED, [])])
        assert out.prose == self.FIXED and out.result is again and out.discarded == 0
        # not dropped (T-6, #737's review: against a copy made before the run)
        assert [(f.kind, f.fact_id, f.established_quote)
                for f in out.result.findings] == before_run == [
            ('broken-promise', 'paris-rescued-by-aphrodite',
             'Aphrodite rescued Paris from the duel')]
        assert len(dirs) == 2   # no partial retry: nothing was the fix's
        assert out.notes == [
            'fix round 1: 1 new finding(s) of the check after it in words the fix left alone '
            '(PRM vs paris-rescued-by-aphrodite): not the fix\'s, so they stand for the next '
            'round or the author']

    def test_flips_on_unchanged_words_do_not_count_against_the_fix(self, monkeypatch,
                                                                    tmp_path):
        """One error cleared, two promises flipped on words the run before
        found keeping them: a plain count (1 before, 2 after) would discard
        the fix."""
        first = self._first()
        first.check.kept.append(('helen-goes-to-paris', 'Helen goes through to her own room'))
        again = self._again(self._promise(),
                            self._promise('helen-goes-to-paris', 'Helen goes to Paris'))
        out, _, _ = self._run(monkeypatch, tmp_path, [first, again],
                              [(self.FIXED, self.EDITS), (self.FIXED, [])])
        assert out.prose == self.FIXED and out.result is again
        assert out.notes[0].startswith('fix round 1: 2 new finding(s) of the check after it '
                                       'in words the fix left alone')

    def test_with_no_kept_quote_before_it_is_judged_by_the_count(self, monkeypatch,
                                                                 tmp_path):
        """The run before left no quote for the promise (split answers, or
        not asked): it can't be placed, so the count decides (1 and 1)."""
        first, again = self._first(kept=False), self._again(self._promise())
        out, _, _ = self._run(monkeypatch, tmp_path, [first, again],
                              [(self.FIXED, self.EDITS), (self.FIXED, [])])
        assert out.prose == self.FIXED and out.result is again
        assert 'could not be placed in the fixed prose (PRM vs paris-rescued-by-aphrodite)' in (
            out.notes[0])

    def test_a_promise_kept_in_the_words_the_fix_changed_is_its(self, monkeypatch, tmp_path):
        """The same flip, but the run before found the promise kept in the
        words the fix rewrote: the fix took it out."""
        first = self._first()
        first.check.kept = [('paris-rescued-by-aphrodite',
                             'takes his hand, and goes with him to the bed')]
        again = self._again(self._promise())
        out, _, _ = self._run(monkeypatch, tmp_path, [first, again],
                              [(self.FIXED, self.EDITS)])
        assert out.prose == self.PROSE and out.result is first and out.discarded == 1
        assert out.notes[0].startswith('fix round 1 brought in 1 problem(s) (PRM breaks')


class TestNeverWorseStillCatchesTheFixsWords(_FixRounds):
    """#737: `hector-fires-the-ships`, same run. A fix answering a false
    promise finding wrote "Hector takes a torch from the man behind him and
    throws it", and the re-check found a real blocking error in those very
    words (his hands are full). That is the fix's: the rule still fires."""

    SCENE_ID = 'hector-fires-the-ships'
    PROSE = ('Hector has the spear in his right hand and the shield on his left arm.\n'
             'The Trojans bring fire to the ships.\n'
             'The first hull catches at the stern.\n'
             'Ajax gives back along the deck, step by step.\n')
    FIND = 'The Trojans bring fire to the ships.'
    REPLACE = 'Hector takes a torch from the man behind him and throws it.'
    FIXED = PROSE.replace(FIND, REPLACE)

    def test_a_finding_on_words_the_fix_wrote_discards_it(self, monkeypatch, tmp_path):
        from storyforge.checker import CheckResult, Finding
        first = gate.GateResult(self.SCENE_ID, check=CheckResult(self.SCENE_ID, findings=[
            Finding('broken-promise', 'PRM', '', '', 'Hector set a ship on fire',
                    'hector-fires-a-ship', 'why')]))
        again = gate.GateResult(self.SCENE_ID, check=CheckResult(self.SCENE_ID, findings=[
            Finding('contradiction', 'BLK', 'Hector takes a torch from the man behind him',
                    self.SCENE_ID, 'Hector has the spear in his right hand and the shield on '
                    'his left arm.', '', '(contradiction) no free hand')]))
        out, dirs, _ = self._run(monkeypatch, tmp_path, [first, again],
                                 [(self.FIXED, [{'find': self.FIND, 'replace': self.REPLACE}])])
        assert out.prose == self.PROSE and out.result is first and out.discarded == 1
        assert out.notes[0].startswith('fix round 1 brought in 1 problem(s) (BLK breaks the '
                                       'scene\'s own blocking: "Hector takes a torch')

    def test_a_discarded_fixs_findings_in_words_it_left_alone_are_said(self, monkeypatch,
                                                                        tmp_path):
        """They are in the prose kept too, but not in the verdict kept: they
        don't vanish unsaid."""
        from storyforge.checker import CheckResult, Finding
        first = gate.GateResult(self.SCENE_ID, check=CheckResult(self.SCENE_ID, findings=[
            Finding('broken-promise', 'PRM', '', '', 'Hector set a ship on fire',
                    'hector-fires-a-ship', 'why')]))
        again = gate.GateResult(self.SCENE_ID, check=CheckResult(self.SCENE_ID, findings=[
            Finding('contradiction', 'BLK', 'Hector takes a torch from the man behind him',
                    self.SCENE_ID, 'Hector has the spear in his right hand', '', 'no hand'),
            Finding('contradiction', 'PHY', 'Ajax gives back along the deck', 'ajax-holds',
                    'Ajax stands on the deck', '', 'he gives no ground')]))
        out, _, _ = self._run(monkeypatch, tmp_path, [first, again],
                              [(self.FIXED, [{'find': self.FIND, 'replace': self.REPLACE}])])
        assert out.result is first and out.discarded == 1
        assert out.notes[1] == ('fix round 1: 1 new finding(s) of the check after it in words '
                                'the fix left alone (PHY vs ajax-holds): in the prose kept '
                                'too, but not in the verdict kept; a re-check of the scene '
                                'reads them again')


class TestHectorFiresTheShipsPartialFixes(_FixRounds):
    """#737's review CR-6: the logged run's two partial fixes. Twice a fix
    of several edits wrote the torch line, the re-check found the blocking
    error (no free hand) in its words, and the partial fix (B-030) dropped
    that edit and kept the rest. The words are the fix's (`EDITED`), so
    under #737 both rounds go the same way."""

    SCENE_ID = 'hector-fires-the-ships'
    PROSE = TestNeverWorseStillCatchesTheFixsWords.PROSE
    FIND, REPLACE = (TestNeverWorseStillCatchesTheFixsWords.FIND,
                     TestNeverWorseStillCatchesTheFixsWords.REPLACE)

    def _run_of(self, *findings):
        from storyforge.checker import CheckResult
        return gate.GateResult(self.SCENE_ID, check=CheckResult(self.SCENE_ID,
                                                                findings=list(findings)))

    def test_both_partial_fixes_drop_the_torch_edit(self, monkeypatch, tmp_path):
        from storyforge.checker import Finding
        promise = Finding('broken-promise', 'PRM', '', '', 'Hector set a ship on fire',
                          'hector-fires-a-ship', 'why')
        torch = Finding('contradiction', 'BLK', 'Hector takes a torch from the man behind him',
                        self.SCENE_ID, 'Hector has the spear in his right hand', '', 'no hand')
        e1 = [{'find': self.FIND, 'replace': self.REPLACE},
              {'find': 'catches at the stern', 'replace': 'catches at the stern-post'}]
        v1 = gate.apply_edits(self.PROSE, e1)
        p1 = gate.apply_edits(self.PROSE, e1[1:])
        e2 = [{'find': self.FIND, 'replace': self.REPLACE},
              {'find': 'step by step', 'replace': 'a step at a time'}]
        v2 = gate.apply_edits(p1, e2)
        p2 = gate.apply_edits(p1, e2[1:])
        out, dirs, _ = self._run(monkeypatch, tmp_path,
                                 [self._run_of(promise), self._run_of(torch),
                                  self._run_of(promise), self._run_of(torch), self._run_of()],
                                 [(v1, e1), (v2, e2)])
        assert [r.edits for r in out.rounds] == [e1[1:], e2[1:]]
        assert out.prose == p2 and out.result.passed and out.discarded == 0
        assert dirs[2].endswith('partial-1') and dirs[4].endswith('partial-2')
        assert all('brought in 1 problem(s) (BLK' in n for n in out.notes)


class TestNeverWorseReview(_FixRounds):
    """#737's review (PR #766): CR, SF and T findings, by code."""

    PROSE = TestFirstFixNeverWorse.PROSE
    FIXED = TestFirstFixNeverWorse.FIXED
    EDITS = TestFirstFixNeverWorse.EDITS

    def _f(self, kind, quote, source='cache', established='e', fact_id='', code='TRT'):
        from storyforge.checker import Finding
        return Finding(kind, code, quote, source, established, fact_id, 'why')

    def _promise(self, fact_id='cora-keeps-it', text='Cora keeps the transit case close'):
        return self._f('broken-promise', '', source='', established=text, fact_id=fact_id,
                       code='PRM')

    def _with(self, *findings, kept=(), kept_unverified=()):
        from storyforge.checker import CheckResult
        r = gate.GateResult(SCENE, check=CheckResult(SCENE, findings=list(findings)))
        r.check.kept, r.check.kept_unverified = list(kept), list(kept_unverified)
        return r

    def test_a_promise_already_broken_counts_the_same_on_both_sides(self):
        """SF-1: two readings merged, one keeping the fact and one breaking
        it: the run before counted the broken promise (no quote). After, it
        must count too, not be placed alone by the kept quote: 2 before, 3
        after is worse."""
        p = self._promise()
        first = self._with(p, self._f('contradiction', 'The coffeepot sat cold on the stove'),
                           kept=[('cora-keeps-it', 'Emmett walked the roan along the fence')])
        again = self._with(self._promise(), self._f('contradiction', 'words not in it', 'x'),
                           self._f('contradiction', 'other words not in it', 'y'))
        d = gate._diff(self.PROSE, self.FIXED)
        assert gate._worse(1, first, again, d) == (
            'fix round 1 left 3 problem(s), more than the 2 before it')
        # a new one of the same shape is placed by the kept quote
        assert gate._placement(p, first, d) == gate.ALONE
        assert gate._placement(p, first, d, by_kept=False) == gate.UNPLACED

    @pytest.mark.parametrize('gap, where', [(3, 'near'), (4, 'alone'), (5, 'alone')])
    def test_the_four_word_window_places_a_kept_quote(self, gap, where):
        """T-1, T-2: the window through `_placement`, on the prose before."""
        filler = ' '.join(f'w{i}' for i in range(gap))
        before = f'alpha beta gamma {filler} one two three four five six'
        after = f'alpha beta CHANGED {filler} one two three four five six'
        first = self._with(kept=[('cora-keeps-it', 'one two three four')])
        assert gate._placement(self._promise(), first, gate._diff(before, after)) == where

    @pytest.mark.parametrize('gap, where', [(3, 'near'), (4, 'alone'), (5, 'alone')])
    def test_the_four_word_window_places_a_scene_quote(self, gap, where):
        """T-1: the window after the fix, with the window before it."""
        filler = ' '.join(f'w{i}' for i in range(gap))
        before = f'one two three {filler} alpha beta gamma'
        after = f'one two three {filler} CHANGED beta gamma'
        f = self._f('contradiction', 'one two three')
        d = gate._diff(before, after)
        assert gate._placement(f, None, d) == where
        assert gate._in_untouched_text(f, d, before=True) is (where == 'alone')

    def test_a_promise_kept_next_to_an_edit_is_the_fixs(self, monkeypatch, tmp_path):
        """T-2: kept words two words from the change: `NEAR`, and for a
        promise that is the fix's (discarded, the count unchanged)."""
        prose = ('Alpha bravo charlie delta. The case stood by the door all night long. '
                 'Echo foxtrot golf hotel india juliet kilo lima mike november oscar papa.')
        fixed = prose.replace('by the door', 'against the wall')
        first = self._with(self._f('contradiction', 'stood by the door', code='PHY'),
                           kept=[('cora-keeps-it', 'all night long. Echo foxtrot')])
        again = self._with(self._promise())
        assert gate._placement(self._promise(), first, gate._diff(prose, fixed)) == gate.NEAR
        self.PROSE = prose
        out, _, _ = self._run(monkeypatch, tmp_path, [first, again],
                              [(fixed, [{'find': 'by the door', 'replace': 'against the wall'}])])
        assert out.result is first and out.discarded == 1

    def test_next_to_a_change_is_not_in_it_for_a_contradiction(self):
        """T-8: `NEAR` counts but isn't brought in for a contradiction; all
        of a quote's places must touch the change to be `EDITED`."""
        before = 'The river ran high. The road was dry. Nothing moved on it all day long.'
        after = 'The river ran higher. The road was dry. Nothing moved on it all day long.'
        d = gate._diff(before, after)
        near = self._f('contradiction', 'The road was dry', source='x')
        assert gate._placement(near, None, d) == gate.NEAR
        assert gate._introduced(self._with(), self._with(near), d) == []
        assert gate._worse(1, self._with(), self._with(near), d) == (
            'fix round 1 left 1 problem(s), more than the 0 before it')
        twice = after + ' The river ran higher.'
        d2 = gate._diff(before + ' The river ran high.', twice)
        assert gate._placement(self._f('contradiction', 'The river ran higher'), None,
                               d2) == gate.EDITED
        d3 = gate._diff(before + ' The river ran higher.', twice)
        assert gate._placement(self._f('contradiction', 'The river ran higher'), None,
                               d3) != gate.EDITED

    def test_a_short_kept_quote_places_the_promise(self):
        """T-3: a quote in the prose under `MIN_KEPT_WORDS` is in
        `kept_unverified`; it still says where the promise was kept."""
        first = self._with(kept_unverified=[('cora-keeps-it', 'counted the posts',
                                             'fewer than 4 words')])
        d = gate._diff(self.PROSE, self.FIXED)
        assert gate._placement(self._promise(), first, d) == gate.ALONE
        first = self._with(kept_unverified=[('cora-keeps-it', 'not in the prose at all',
                                             'the quote is not in the scene')])
        assert gate._placement(self._promise(), first, d) == gate.UNPLACED

    def test_only_the_promises_own_fact_places_it(self):
        """T-4: another fact's kept quote, next to the edit, doesn't; nor
        does a kept entry under a brief field's name."""
        d = gate._diff(self.PROSE, self.FIXED)
        first = self._with(kept=[('other-fact', 'She took the case in her left hand'),
                                 ('cora-keeps-it', 'counted the posts and the sun')])
        assert gate._placement(self._promise(), first, d) == gate.ALONE
        field = self._promise('key_actions', 'Cora keeps the transit case close')
        first = self._with(kept=[('key_actions', 'counted the posts and the sun')])
        assert gate._placement(field, first, d) == gate.UNPLACED

    def test_its_own_words_taken_out_beat_a_kept_quote(self):
        """CR-3, T-5: the fix changed four of the promise's words in a row:
        `EDITED`, though the run before found it kept elsewhere, unchanged.
        Three words, or four beside the change and not in it, don't tie
        it."""
        d = gate._diff(self.PROSE, self.FIXED)
        kept = self._with(kept=[('cora-keeps-it', 'counted the posts and the sun')])
        four = self._promise(text='Cora took the case in her left hand')
        assert gate._placement(four, kept, d) == gate.EDITED
        three = self._promise(text='the case in')   # "took the case in": three words
        assert gate._placement(three, kept, d) == gate.ALONE
        # "on the stove out" sits right after the change, not in it
        beside = self._promise(text='on the stove out on the flat')
        assert gate._placement(beside, kept, d) == gate.ALONE
        assert gate._placement(beside, self._with(), d) == gate.UNPLACED

    def test_punctuation_changed_beside_a_quote_is_not_away_from_the_fix(self):
        """CR-2: one definition of untouched with #736's carry: "dead." made
        "dead?" is a change beside the quote that a word diff can't see."""
        before = ('The bell rang twice across the yard. He is dead. She waits by the gate '
                  'for a long while yet.')
        after = before.replace('twice', 'once').replace('dead.', 'dead?')
        d = gate._diff(before, after)
        f = self._f('contradiction', 'She waits by the gate')
        assert gate._placement(f, None, d) == gate.NEAR
        first = self._with(kept=[('cora-keeps-it', 'She waits by the gate')])
        assert gate._placement(self._promise(), first, d) == gate.NEAR
        assert not gate._in_untouched_text(f, d, before=True)
        same = gate._diff(before, before.replace('twice', 'once'))
        assert gate._placement(f, None, same) == gate.ALONE

    def test_a_kept_quote_next_to_a_find_ties_that_edit(self):
        """CR-1: no edit's `find` holds the kept words, one is next to them:
        that edit, as `_placement` reads it, and the rest are kept."""
        prose = ('Alpha bravo charlie delta. The case stood by the door all night long. '
                 'Echo foxtrot golf hotel india juliet kilo lima mike november oscar papa.')
        edits = [{'find': 'by the door', 'replace': 'against the wall'},
                 {'find': 'oscar papa', 'replace': 'oscar quebec'}]
        d = gate._diff(prose, gate.apply_edits(prose, edits))
        first = self._with(kept=[('cora-keeps-it', 'all night long. Echo foxtrot')])
        assert gate._bad_edits(edits, [self._promise()], d, first) == [0]

    def test_a_partial_fix_names_what_its_round_left_and_its_own_run(self, monkeypatch,
                                                                     tmp_path):
        """SF-2, SF-3, CR-4, T-7: the round set aside had a finding it
        couldn't place and one in words it left alone; the partial fix's
        run, kept, has one of its own in words the edits left alone. Each
        is named, with wording true of the branch."""
        from storyforge.scene_layout import sentence_lines
        t = TestFirstFixNeverWorse()
        first = t._first()
        again = t._with(t._promise('She kept the case on her right shoulder'),
                        self._f('contradiction', 'words not in the scene', 'x', code='PHY'),
                        self._f('contradiction', 'counted the posts', 'y', code='PHY'))
        partial = t._with(self._f('contradiction', 'a hand above the ridge', 'z', code='PHY'))
        kept = sentence_lines(self.PROSE.replace(' for two days', ''), old=self.PROSE)
        out, dirs, _ = self._run(monkeypatch, tmp_path, [first, again, partial],
                                 [(self.FIXED, self.EDITS), (kept, [])])
        assert out.result is partial and out.prose == kept and out.discarded == 0
        assert out.notes[1:] == [
            'fix round 1: 1 new finding(s) of the check after it could not be placed in the '
            'fixed prose (PHY vs x): judged by the problem count only',
            'fix round 1: 1 new finding(s) of the check after it in words the fix left alone '
            '(PHY vs y): not the fix\'s; the re-check of the edits kept read those words again',
            'the edits kept: 1 new finding(s) of the check after it in words the fix left '
            'alone (PHY vs z): not the fix\'s, so they stand for the next round or the author']
        assert out.unseen == 0

    def test_a_discarded_fix_counts_what_it_saw_alone(self, monkeypatch, tmp_path):
        """SF-4: `unseen`, for the pending reason."""
        h = TestNeverWorseStillCatchesTheFixsWords()
        self.PROSE = h.PROSE
        first = self._with(self._f('broken-promise', '', '', 'Hector set a ship on fire',
                                   'hector-fires-a-ship', 'PRM'))
        again = self._with(
            self._f('contradiction', 'Hector takes a torch from the man behind him',
                    h.SCENE_ID, 'Hector has the spear', code='BLK'),
            self._f('contradiction', 'Ajax gives back along the deck', 'ajax-holds',
                    'Ajax stands', code='PHY'))
        out, _, _ = self._run(monkeypatch, tmp_path, [first, again],
                              [(h.FIXED, [{'find': h.FIND, 'replace': h.REPLACE}])])
        assert out.discarded == 1 and out.unseen == 1


@pytest.mark.real_gate
def test_write_names_a_discarded_fixs_unseen_findings_in_the_pending_reason(project_dir,
                                                                            monkeypatch):
    """#737's review SF-4."""
    from storyforge import cmd_write
    from storyforge.checker import CheckResult, Finding
    bad = Finding('contradiction', 'TIM', 'q', 'act1-sc01', 'e', '', 'why')
    r = gate.GateResult('act1-sc01', check=CheckResult('act1-sc01', findings=[bad]))
    monkeypatch.setattr(gate, 'gate_and_fix', lambda *a, **k: gate.GatedScene(
        'prose', r, r, discarded=1, unseen=2))
    path = os.path.join(project_dir, 'scenes', 'act1-sc01.md')
    passed, why = cmd_write._gate_drafted_scene(project_dir, 'act1-sc01', path, 'draft',
                                                str(project_dir))
    assert not passed
    assert ('[the discarded fix\'s check also found 2 problem(s) in words it left alone, not '
            'in this verdict; the log names them]') in why


def _blocking_count(result):
    return gate._blocking_count(result)


class TestDiscardKeepsTheBlockedList:
    """T-1/SF-1 (#504's review): after a discard, working/gate-blocked.csv
    lists the kept run's contradictions, written for real; when it can't be
    written, the discard still returns the kept prose, says so, and
    `check --accept` refuses rows for prose not on disk."""

    PROSE = TestFirstFixNeverWorse.PROSE
    FIXED = TestFirstFixNeverWorse.FIXED

    def _runs(self, monkeypatch, project_dir, first, again):
        runs = iter([first, again])

        def gate_run(pd, sid, *, command, **k):
            r = next(runs)
            gate._note_blocked(pd, sid, command, r)   # as the real gate does on a fail
            return r
        monkeypatch.setattr(gate, 'gate_scene', gate_run)
        monkeypatch.setattr(gate, 'fix_scene', lambda sid, prose, result, **k: (
            k['edits_out'].append({'find': 'x', 'replace': 'y'}) or self.FIXED))
        monkeypatch.setattr(gate, '_brief_phrases', lambda *a: [])

    def _first_and_worse(self):
        t = TestFirstFixNeverWorse()
        first = t._with(t._finding('contradiction', 'The coffeepot sat cold on the stove',
                                   code='PHY'))
        again = t._with(t._finding('contradiction', 'She kept the case on her right shoulder',
                                   established='Thomas watched the strap go slack in her '
                                   'fingers'))
        return first, again

    def test_the_file_is_put_back_to_the_kept_run(self, project_dir, monkeypatch, tmp_path):
        first, again = self._first_and_worse()
        self._runs(monkeypatch, project_dir, first, again)
        out = gate.gate_and_fix(project_dir, SCENE, command='draft', prose=self.PROSE,
                                log_dir=str(tmp_path))
        assert out.discarded == 1 and out.blocked_stale == ''
        assert [r['quote'] for r in gate.blocked(project_dir)[SCENE]] == [
            'The coffeepot sat cold on the stove']

    def test_the_advisory_list_is_put_back_to_the_kept_run(self, project_dir, monkeypatch,
                                                           tmp_path):
        """T4 (#642's review): the discarded fix's advisory promises don't
        replace the kept run's."""
        from storyforge.checker import Finding
        first, again = self._first_and_worse()
        first.advisory = [Finding('broken-promise', 'PRM', '', '', 'Finds nothing',
                                  'key_actions', 'kept run')]
        again.advisory = [Finding('broken-promise', 'PRM', '', '', 'Searches removal logs',
                                  'key_actions', 'discarded fix')]
        runs = iter([first, again])

        def gate_run(pd, sid, *, command, **k):
            r = next(runs)
            gate._note_advisory(pd, sid, command, r, prose='x')   # as the real gate does
            gate._note_blocked(pd, sid, command, r)
            return r
        monkeypatch.setattr(gate, 'gate_scene', gate_run)
        monkeypatch.setattr(gate, 'fix_scene', lambda sid, prose, result, **k: (
            k['edits_out'].append({'find': 'x', 'replace': 'y'}) or self.FIXED))
        monkeypatch.setattr(gate, '_brief_phrases', lambda *a: [])
        out = gate.gate_and_fix(project_dir, SCENE, command='draft', prose=self.PROSE,
                                log_dir=str(tmp_path))
        assert out.discarded == 1
        assert [r['quote'] for r in gate.advisories(project_dir)[SCENE]] == ['Finds nothing']

    def test_a_file_that_cannot_be_written_is_said_and_the_prose_kept(
            self, project_dir, monkeypatch, tmp_path):
        first, again = self._first_and_worse()
        self._runs(monkeypatch, project_dir, first, again)
        real = gate.record_blocked
        calls = []

        def flaky(pd, sid, command, findings, **kw):
            calls.append(findings)
            if len(calls) == 3:   # the put-back after the discard
                raise PermissionError('read-only')
            return real(pd, sid, command, findings, **kw)
        monkeypatch.setattr(gate, 'record_blocked', flaky)
        out = gate.gate_and_fix(project_dir, SCENE, command='draft', prose=self.PROSE,
                                log_dir=str(tmp_path))
        assert out.prose == self.PROSE and out.discarded == 1
        assert 'read-only' in out.blocked_stale
        assert any(n.startswith('WARNING: ') and 'check --accept' in n for n in out.notes)
        # the file still describes the discarded fix's prose: accept refuses it
        with open(os.path.join(project_dir, 'scenes', f'{SCENE}.md'), 'w') as f:
            f.write(self.PROSE)
        with pytest.raises(gate.GateError, match='describes other prose; nothing accepted'):
            gate.accept_blocked(project_dir, SCENE)
        assert gate.reported(project_dir) == {}

    @pytest.mark.real_gate
    def test_write_names_a_stale_list_in_the_pending_reason(self, project_dir, monkeypatch):
        from storyforge import cmd_write
        from storyforge.checker import CheckResult, Finding
        bad = Finding('contradiction', 'TIM', 'q', 'act1-sc01', 'e', '', 'why')
        r = gate.GateResult('act1-sc01', check=CheckResult('act1-sc01', findings=[bad]))
        monkeypatch.setattr(gate, 'gate_and_fix', lambda *a, **k: gate.GatedScene(
            'prose', r, r, discarded=1, blocked_stale='working/gate-blocked.csv could not '
            'be updated: read-only'))
        path = os.path.join(project_dir, 'scenes', 'act1-sc01.md')
        passed, why = cmd_write._gate_drafted_scene(project_dir, 'act1-sc01', path, 'draft',
                                                    str(project_dir))
        assert not passed and 'could not be updated: read-only' in why
        assert '`storyforge check act1-sc01`' in why


class TestRunLogs:
    """Callers pass a fixed log dir (working/logs/gate, working/logs/check)
    and the files are named by scene alone, so a later gate run of a scene,
    or a re-check of it in the same run, overwrote the earlier run's record
    (2026-11-03: mended-bridle's first fix log was gone by the time anyone
    looked)."""

    def test_each_call_gets_its_own_directory_under_the_scene(self, tmp_path):
        """T-5 (#504's review): the clock and pid are injected, so a second
        boundary between the calls can't change what is asserted."""
        from datetime import datetime
        when = datetime(2026, 11, 3, 8, 2, 38)
        a = gate.run_log_dir(str(tmp_path), SCENE, now=when, pid=42)
        b = gate.run_log_dir(str(tmp_path), SCENE, now=when, pid=42)
        c = gate.run_log_dir(str(tmp_path), SCENE, now=when, pid=42)
        assert [os.path.relpath(x, tmp_path) for x in (a, b, c)] == [
            os.path.join(SCENE, '20261103-080238-42'),
            os.path.join(SCENE, '20261103-080238-42-2'),
            os.path.join(SCENE, '20261103-080238-42-3')]
        assert all(os.path.isdir(x) for x in (a, b, c))

    def test_the_default_stamp_is_the_clock_and_pid(self, tmp_path):
        a = gate.run_log_dir(str(tmp_path), SCENE)
        assert os.path.basename(a).endswith(f'-{os.getpid()}')
        assert os.path.dirname(a) == str(tmp_path / SCENE)

    def test_a_directory_that_cannot_be_made_is_a_gate_error(self, tmp_path):
        """SF-5 (#504's review): a makedirs failure was a traceback."""
        blocker = tmp_path / 'logs'
        blocker.write_text('a file where the directory goes')
        with pytest.raises(gate.GateError, match="can't make the gate log directory"):
            gate.run_log_dir(str(blocker), SCENE)

    def test_a_recheck_whose_logs_cannot_be_made_is_listed_failed(self, project_dir,
                                                                   tmp_path, monkeypatch):
        """SF-5: the re-check says why and stops, never a traceback."""
        blocker = tmp_path / 'logs'
        blocker.write_text('x')
        monkeypatch.setattr('storyforge.costs.check_threshold', lambda cost: True)
        gate.mark_pending(project_dir, SCENE, gate.RECHECK, 'x')
        run = gate.recheck_pending(project_dir, log_dir=str(blocker))
        assert run.failed == SCENE and "can't make the gate log directory" in run.why
        assert gate.pending(project_dir)[SCENE]['command'] == gate.RECHECK_FAILED

    def test_two_gate_and_fix_runs_keep_both_logs(self, monkeypatch, tmp_path):
        from storyforge.checker import CheckResult, Finding
        bad = Finding('contradiction', 'TIM', 'q', 'act1-sc01', 'e', '', 'why')

        def gate_run(pd, sid, *, log_dir, prose, **k):
            with open(os.path.join(log_dir, f'gate-check-{sid}.json'), 'w') as f:
                f.write(prose)
            return gate.GateResult(sid, check=CheckResult(sid, findings=[bad]))
        monkeypatch.setattr(gate, 'gate_scene', gate_run)
        monkeypatch.setattr(gate, 'fix_scene', lambda sid, prose, *a, **k: prose)
        one = gate.gate_and_fix('p', SCENE, command='draft', prose='first run',
                                log_dir=str(tmp_path))
        two = gate.gate_and_fix('p', SCENE, command='draft', prose='second run',
                                log_dir=str(tmp_path))
        assert one.log_dir != two.log_dir
        for out, text in ((one, 'first run'), (two, 'second run')):
            with open(os.path.join(out.log_dir, f'gate-check-{SCENE}.json')) as f:
                assert f.read() == text

    def test_a_gate_error_names_its_logs(self, monkeypatch, tmp_path):
        def fail(*a, **k):
            raise gate.GateError('cut off')
        monkeypatch.setattr(gate, 'gate_scene', fail)
        with pytest.raises(gate.GateError) as e:
            gate.gate_and_fix('p', SCENE, command='draft', prose='x', log_dir=str(tmp_path))
        assert e.value.log_dir.startswith(str(tmp_path / SCENE)) and e.value.first is None

    def test_each_recheck_gets_its_own_directory(self, project_dir, tmp_path, monkeypatch):
        dirs = []

        def fake(pd, sid, **k):
            dirs.append(k['log_dir'])
            if len(dirs) == 1:   # the first re-check lists the scene again
                gate.mark_pending(pd, sid, gate.RECHECK, 're-check: again')
            else:
                gate.clear_pending(pd, sid)
            r = gate.GateResult(sid, check=None)
            r.committed = True
            return r
        monkeypatch.setattr(gate, 'gate_scene', fake)
        monkeypatch.setattr(gate, '_writer', lambda pd, sid: 'draft')
        monkeypatch.setattr('storyforge.costs.check_threshold', lambda cost: True)
        gate.mark_pending(project_dir, SCENE, gate.RECHECK, 'x')
        gate.recheck_pending(project_dir, log_dir=str(tmp_path))
        assert len(dirs) == 2 and dirs[0] != dirs[1]
        assert all(os.path.dirname(d) == str(tmp_path / 'recheck' / SCENE) for d in dirs)


def test_an_unquoted_action_is_not_the_briefs_words(project_dir):
    """act1-sc02's key_actions ("Discovers missing village") paraphrase; a
    scene saying so isn't in conflict with the plan."""
    assert all('village' not in p for p in gate._brief_phrases(project_dir, SCENE))


class TestFixConverges:
    """2026-11-01: in all 14 of E8's failed clean replays the one fix
    cleared the first findings and made new ones (Tam's age seven → nine,
    Sera Holdt renamed Wenna Marsh, a scripted line changed)."""

    def test_the_rules_say_take_the_books_value_or_drop_the_detail(self):
        prompt = gate.build_fix_prompt('s', 'Prose.', ['TIM contradiction: ...'])
        assert "Take the book's value, never a new one." in prompt
        assert 'remove the detail or make it vague' in prompt
        assert "don't rename a character" in prompt
        assert 'Lines the brief scripts' not in prompt   # none to keep

    def test_the_briefs_lines_are_listed_to_keep(self):
        prompt = gate.build_fix_prompt('s', 'Prose.', ['x'], ['Vasht. Six days ago.'])
        assert '## Lines the brief scripts' in prompt
        assert '- "Vasht. Six days ago."' in prompt

    def test_gate_and_fix_protects_the_brief_lines_the_scene_has(self, project_dir, monkeypatch,
                                                              tmp_path):
        from storyforge.checker import CheckResult, Finding
        bad = Finding('contradiction', 'TIM', 'q', 'act1-sc01', 'e', '', 'why')
        first = gate.GateResult(SCENE, check=CheckResult(SCENE, findings=[bad]))
        monkeypatch.setattr(gate, 'gate_scene', lambda *a, **k: first)
        seen = []
        monkeypatch.setattr(gate, 'fix_scene', lambda *a, **k: seen.append(k['protected']) or a[1])
        prose = '"It was there forty years ago. It isn\'t there now. There is no note."'
        gate.gate_and_fix(project_dir, SCENE, command='revise', prose=prose,
                          log_dir=str(tmp_path))
        assert seen == [["It was there forty years ago. It isn't there now. There is no note."]]
        seen.clear()   # a line the scene doesn't have isn't sent: nothing to keep
        gate.gate_and_fix(project_dir, SCENE, command='revise', prose='Other words.',
                          log_dir=str(tmp_path))
        assert seen == [[]]


def test_a_recheck_is_gated_against_its_own_prose_only(project_dir, tmp_path, monkeypatch):
    """#480's review: a re-check runs because another scene changed, not this
    one's words; a baseline of the book would make every finding inherited.
    #631: its baseline is the scene's own gated prose alone, so only a
    finding within the scene can be inherited."""
    gate.mark_pending(project_dir, SCENE, 'recheck', 'x')
    monkeypatch.setattr(gate, 'gated_prose', lambda pd, sid: ('The gated prose.', ''))
    kwargs = []

    def fake(pd, sid, **k):
        kwargs.append(k)
        gate.clear_pending(pd, sid)
        r = gate.GateResult(sid, check=None)
        r.committed = True
        return r
    monkeypatch.setattr(gate, 'gate_scene', fake)
    monkeypatch.setattr(gate, '_writer', lambda pd, sid: 'draft')
    gate.recheck_pending(project_dir, log_dir=str(tmp_path))
    assert kwargs and all(k['before'].scenes == {SCENE: 'The gated prose.'}
                          and k['before'].files == {} for k in kwargs)


@pytest.mark.gate_readings
class TestTwoReadings:
    """The gate reads each scene `GATE_READINGS` times and blocks on the
    union: a finding only the second reading makes still stops the commit."""

    def _gate(self, project_dir, tmp_path, by_reading, **kw):
        checks = []

        def fake(path, body, **k):
            if 'tools' in body:
                prompt = _prompt_text(body['messages'][0]['content'])
                n = 2 if 'Reading 2:' in prompt else 1
                checks.append(n)
                return _text({'findings': by_reading.get(n, []), 'kept': []})
            return _text({'commitments': [_commitment()]})
        with patch('storyforge.api._api_request', side_effect=_with_persistence(fake)):
            result = gate_scene(project_dir, SCENE, command=kw.pop('command', 'draft'),
                                log_dir=str(tmp_path / 'logs'), extract_model='m',
                                check_model='m', **kw)
        return result, checks

    def test_the_gate_takes_two_readings(self, project_dir, tmp_path):
        from storyforge import gate
        assert gate.GATE_READINGS == 2
        result, checks = self._gate(project_dir, tmp_path, {})
        assert checks == [1, 2] and result.check.readings == 2
        assert result.passed and result.committed
        assert (tmp_path / 'logs' / f'gate-check-{SCENE}.r2.json').exists()

    def test_a_finding_only_the_second_reading_makes_blocks(self, project_dir, tmp_path):
        result, _ = self._gate(project_dir, tmp_path, {2: [_contradiction()]})
        assert not result.passed and not result.committed
        assert [f.scene_quote for f in result.findings] == [HERE]
        assert not any(r['scene_id'] == SCENE and ledger.is_commitment(r)
                       for r in ledger.load(project_dir))

    def test_one_finding_both_readings_make_is_sent_once(self, project_dir, tmp_path):
        from storyforge import gate
        result, _ = self._gate(project_dir, tmp_path,
                               {1: [_contradiction()], 2: [_contradiction()]})
        assert len(gate.problems_to_fix(result)) == 1

    def test_the_report_names_the_reading_past_the_first(self, project_dir, tmp_path):
        """#483 review SF-9: its exchange is in gate-check-<scene>.r2.json."""
        result, _ = self._gate(project_dir, tmp_path, {2: [_contradiction()]})
        lines = gate_blocking(result)
        assert len(lines) == 1 and lines[0].startswith('CONTRADICTION [reading 2]:')

    def test_a_second_readings_finding_already_in_the_scene_does_not_block(
            self, project_dir, tmp_path):
        """_classify reads the union: a reading-2 finding is inherited too."""
        result, _ = self._gate(project_dir, tmp_path, {2: [_contradiction()]},
                               command='revise',
                               before=_snap(project_dir, f'Old prose. The map said {HERE}.'))
        assert result.passed and [f.reading for f in result.inherited] == [2]

    def test_the_recheck_forecast_prices_every_reading(self):
        """#483 review SF-6: a re-check is GATE_READINGS checks, and #774:
        the blocking read's BLOCKING_READINGS readings."""
        from storyforge import blocking, gate
        assert gate.RECHECK_COST_PER_SCENE == pytest.approx(
            0.6 + 0.35 * (gate.GATE_READINGS - 1)
            + blocking.BLOCKING_READINGS * blocking.COST_PER_READING)
        assert gate.RECHECK_COST_PER_SCENE == pytest.approx(1.1)   # + the blocking read (#626, #774)


def gate_blocking(result):
    from storyforge import gate
    return gate.blocking_lines(gate.report_lines(result))


@pytest.mark.gate_readings
def test_a_finding_only_the_second_reading_makes_is_fixed_and_rechecked(project_dir, tmp_path):
    """#483 review T-5: gate_and_fix with two readings. Reading 2 alone
    finds the slip; it goes to the fix, and the re-check (two readings
    again) passes the fixed prose."""
    with open(os.path.join(project_dir, 'scenes', f'{SCENE}.md'), encoding='utf-8') as f:
        prose = f.read()
    assert HERE in prose
    calls = []

    def fake(path, body, **k):
        prompt = _prompt_text(body['messages'][0]['content'])
        if 'tools' in body:
            n = 2 if 'Reading 2:' in prompt else 1
            calls.append(('check', n))
            found = [_contradiction()] if n == 2 and HERE in prompt else []
            return _text({'findings': found, 'kept': []})
        if 'edits' in json.dumps(body.get('output_config', {})):
            calls.append(('fix',))
            return _text({'edits': [{'problem': 1, 'find': HERE,
                                     'replace': 'a village of some size'}]})
        return _text({'commitments': [_commitment(
            statement='The map is blank there', quote='Blank parchment. Not even a contour line.')]})
    with patch('storyforge.api._api_request', side_effect=_with_persistence(fake)):
        out = gate.gate_and_fix(project_dir, SCENE, command='revise', prose=prose,
                                log_dir=str(tmp_path / 'logs'))
    assert calls == [('check', 1), ('check', 2), ('fix',), ('check', 1), ('check', 2)]
    assert out.fixed and out.result.passed and HERE not in out.prose
    assert [f.reading for f in out.first.findings] == [2]


class TestAccepted:
    """Ben, 2026-11-02: a stop on an error in the book is the author's to fix
    or accept. A failing gate records its contradictions (`BLOCKED_PATH`);
    `accept_blocked` moves them to `REPORTED_PATH` as accepted, so later
    runs report them instead of stopping."""

    def test_a_failing_gate_records_its_contradictions_and_a_pass_clears_them(
            self, project_dir, tmp_path):
        result = _gate(project_dir, tmp_path, [_commitment()], findings=[_contradiction()],
                       command='recheck')
        assert not result.passed
        rows = gate.blocked(project_dir)[SCENE]
        assert [(r['command'], r['source'], r['quote']) for r in rows] == [
            ('recheck', 'act1-sc01', HERE)]
        assert _gate(project_dir, tmp_path, [_commitment()], command='recheck').committed
        assert gate.blocked(project_dir) == {}
        assert not os.path.exists(os.path.join(project_dir, gate.BLOCKED_PATH))

    def test_only_verified_contradictions_are_recorded(self, project_dir, tmp_path):
        from storyforge.elaborate import get_scene
        outcome = get_scene(SCENE, f'{project_dir}/reference')['outcome']
        promise = {'kind': 'broken-promise', 'code': 'PRM', 'scene_quote': '',
                   'established_scene': '', 'fact_id': 'outcome', 'explanation': 'w',
                   'established_quote': outcome}
        both = [promise, {**_contradiction(), 'scene_quote': 'no such words in the scene'}]
        result = _gate(project_dir, tmp_path, [_commitment()], findings=both,
                       command='recheck')
        # #642: the broken promise is advisory; the unverified contradiction blocks
        assert not result.passed and gate.blocked(project_dir) == {}

    def test_accepting_moves_them_and_lists_a_failed_recheck_again(self, project_dir, tmp_path):
        _gate(project_dir, tmp_path, [_commitment()], findings=[_contradiction()],
              command='recheck')
        gate.mark_pending(project_dir, SCENE, gate.RECHECK_FAILED, 'x')
        rows = gate.accept_blocked(project_dir, SCENE)
        assert [r['quote'] for r in rows] == [HERE]
        assert [(r['command'], r['quote']) for r in gate.reported(project_dir)[SCENE]] == [
            (gate.ACCEPTED, HERE)]
        assert gate.blocked(project_dir) == {}
        assert gate.pending(project_dir)[SCENE]['command'] == gate.RECHECK

    def test_nothing_recorded_accepts_nothing(self, project_dir):
        gate.mark_pending(project_dir, SCENE, gate.RECHECK_FAILED, 'x')
        assert gate.accept_blocked(project_dir, SCENE) == []
        assert gate.pending(project_dir)[SCENE]['command'] == gate.RECHECK_FAILED
        assert gate.reported(project_dir) == {}

    def test_an_accepted_error_is_reported_not_blocking_and_stays(self, project_dir, tmp_path):
        _gate(project_dir, tmp_path, [_commitment()], findings=[_contradiction()],
              command='recheck')
        gate.accept_blocked(project_dir, SCENE)
        again = _gate(project_dir, tmp_path, [_commitment()], findings=[_contradiction()],
                      command='recheck')
        assert again.passed and len(again.inherited) == 1
        assert [(r['command'], r['quote']) for r in gate.reported(project_dir)[SCENE]] == [
            (gate.ACCEPTED, HERE)]   # not duplicated by the run that found it again

    def test_a_run_that_does_not_raise_it_keeps_it(self, project_dir, tmp_path):
        """The checker's findings vary run to run: an accepted error a run
        happens not to raise must not block again later."""
        _gate(project_dir, tmp_path, [_commitment()], findings=[_contradiction()],
              command='recheck')
        gate.accept_blocked(project_dir, SCENE)
        assert _gate(project_dir, tmp_path, [_commitment()], command='recheck').committed
        assert gate.reported(project_dir)[SCENE][0]['command'] == gate.ACCEPTED
        later = _gate(project_dir, tmp_path, [_commitment()], findings=[_contradiction()],
                      command='recheck')
        assert later.passed

    def test_it_goes_when_its_words_leave_the_scene(self, project_dir, tmp_path):
        _gate(project_dir, tmp_path, [_commitment()], findings=[_contradiction()],
              command='recheck')
        gate.accept_blocked(project_dir, SCENE)
        path = os.path.join(project_dir, 'scenes', f'{SCENE}.md')
        with open(path, encoding='utf-8') as f:
            text = f.read()
        with open(path, 'w', encoding='utf-8') as f:
            f.write(text.replace(HERE, 'a village nobody had counted in years'))
        new = _commitment(statement='Nobody had counted the village',
                          quote='a village nobody had counted in years')
        assert _gate(project_dir, tmp_path, [new], command='draft').committed
        assert gate.reported(project_dir) == {}

    def test_a_different_error_still_blocks(self, project_dir, tmp_path):
        _gate(project_dir, tmp_path, [_commitment()], findings=[_contradiction()],
              command='recheck')
        gate.accept_blocked(project_dir, SCENE)
        other = {**_contradiction(), 'established_scene': 'act2-sc01'}
        assert not _gate(project_dir, tmp_path, [_commitment()], findings=[other],
                         command='recheck').passed

    def test_an_unwritable_blocked_file_is_said_and_the_verdict_stands(
            self, project_dir, tmp_path, capsys):
        os.makedirs(os.path.join(project_dir, 'working'), exist_ok=True)
        with open(os.path.join(project_dir, gate.BLOCKED_PATH), 'w') as f:
            f.write('not|the|header\n')
        result = _gate(project_dir, tmp_path, [_commitment()], findings=[_contradiction()],
                       command='recheck')
        assert not result.passed
        assert f'{gate.BLOCKED_PATH} could not be updated' in capsys.readouterr().out


class TestOfferCapSaid:
    """#564 (B-008, G-029): a scene offered only part of the facts in force
    was reported as `NOTE (cap): scene (62)`; the line now says what was
    cut, and the run's summary counts the scenes."""

    def test_the_cap_note_says_what_it_means_and_the_summary_counts_it(
            self, project_dir, tmp_path, monkeypatch):
        from storyforge import extract, prompts
        monkeypatch.setattr(extract, 'MAX_KNOWN_COMMITMENTS', 1)
        monkeypatch.setattr(gate, 'OFFER_LEFT_OUT', {})
        monkeypatch.setattr(prompts, '_STATES_LEFT_OUT', {})
        result = _gate(project_dir, tmp_path, [_commitment()])
        assert SCENE in gate.OFFER_LEFT_OUT
        note = next(x for x in gate.report_lines(result) if 'over the cap' in x)
        assert note.startswith('NOTE (facts in force left out of what extraction was offered')
        assert f'{SCENE} ({gate.OFFER_LEFT_OUT[SCENE]})' in note
        [line] = prompts.ledger_window_summary()
        assert line.startswith('the gate offered 1 scene(s) only 1 of the facts in force')


class TestProvisional:
    """#556: `write --keep-going` commits a scene the gate stopped only for
    the check's findings, less the facts stating them."""
    OTHER = 'She tapped the empty space on the map'

    def _failing(self, project_dir, tmp_path, **kw):
        return _gate(project_dir, tmp_path,
                     [_commitment(), _commitment(statement='The world has an edge',
                                                 quote=self.OTHER, type='world')],
                     findings=[_contradiction()], **kw)

    def test_the_facts_not_stating_a_finding_are_committed(self, project_dir, tmp_path):
        result = self._failing(project_dir, tmp_path)
        assert not result.passed and gate.can_commit_provisionally(result) == ''
        gate.commit_provisional(project_dir, result, 'provisional: 1 problem')
        assert result.committed and result.provisional and not result.passed
        mine = [r['statement'] for r in ledger.load(project_dir)
                if r['scene_id'] == SCENE and ledger.is_commitment(r)
                and r['status'] == 'binding']
        assert mine == ['The world has an edge']   # the 412 fact is not in force
        assert gate.pending(project_dir)[SCENE]['command'] == gate.PROVISIONAL
        assert gate.blocked(project_dir)[SCENE]   # for check --accept
        lines = gate.report_lines(result)
        assert any(line.startswith('COMMITTED (provisionally') for line in lines)
        assert any(line.startswith('NOTE (recorded as disputed') and
                   'states what stopped the commit' in line for line in lines)

    def _scene_rows(self, project_dir):
        return {r['statement']: r for r in ledger.load(project_dir)
                if r['scene_id'] == SCENE and ledger.is_commitment(r)}

    def test_the_held_fact_is_in_the_ledger_as_disputed(self, project_dir, tmp_path):
        """#735: Pandarus's death, held back for a false finding, was lost.
        The fact stating what stopped the commit is recorded, not in force
        (`pending`), linked to its finding; the scene's other facts are
        binding."""
        result = self._failing(project_dir, tmp_path)
        gate.commit_provisional(project_dir, result, 'provisional: 1 problem')
        mine = self._scene_rows(project_dir)
        assert set(mine) == {"Tarren's Hollow had 412 people", 'The world has an edge'}
        held = mine["Tarren's Hollow had 412 people"]
        assert held['status'] == 'pending' and gate.is_held(held)
        [blocked] = gate.blocked(project_dir)[SCENE]
        assert held['reviewed'] == gate.HELD + gate.finding_row_key(blocked)
        assert mine['The world has an edge']['status'] == 'binding'
        assert [st for st, _ in result.disputed] == ["Tarren's Hollow had 412 people"]
        assert result.held_back == []

    def test_accept_brings_the_held_fact_into_force(self, project_dir, tmp_path):
        result = self._failing(project_dir, tmp_path)
        gate.commit_provisional(project_dir, result, 'provisional: 1 problem')
        held_id = self._scene_rows(project_dir)["Tarren's Hollow had 412 people"]['id']
        promoted = []
        assert gate.accept_blocked(project_dir, SCENE, promoted=promoted)
        assert promoted == [held_id]
        row = self._scene_rows(project_dir)["Tarren's Hollow had 412 people"]
        assert (row['id'], row['status'], row['reviewed']) == (held_id, 'binding', '')

    def test_accept_leaves_a_fact_held_for_another_finding_disputed(
            self, project_dir, tmp_path):
        """A fact held for a finding `--accept` doesn't take (here one not
        recorded in gate-blocked.csv) stays out until a re-gate clears it."""
        result = self._failing(project_dir, tmp_path)
        gate.commit_provisional(project_dir, result, 'provisional: 1 problem')
        rows = ledger.load(project_dir)
        for r in rows:
            if gate.is_held(r):
                r['reviewed'] = gate.HELD + 'another'
        ledger.save(project_dir, rows, command='test')
        promoted = []
        gate.accept_blocked(project_dir, SCENE, promoted=promoted)
        assert promoted == []
        assert self._scene_rows(project_dir)["Tarren's Hollow had 412 people"]['status'] \
            == 'pending'

    def test_a_regate_that_passes_replaces_the_held_fact(self, project_dir, tmp_path):
        result = self._failing(project_dir, tmp_path)
        gate.commit_provisional(project_dir, result, 'provisional: 1 problem')
        held_id = self._scene_rows(project_dir)["Tarren's Hollow had 412 people"]['id']
        again = _gate(project_dir, tmp_path,
                      [_commitment(), _commitment(statement='The world has an edge',
                                                  quote=self.OTHER, type='world')])
        assert again.passed and again.committed
        mine = [r for r in ledger.load(project_dir)
                if r['scene_id'] == SCENE and ledger.is_commitment(r)]
        assert sorted((r['statement'], r['status']) for r in mine) == [
            ("Tarren's Hollow had 412 people", 'binding'), ('The world has an edge', 'binding')]
        # the held fact's id carries, so nothing that named it loses it
        assert next(r['id'] for r in mine if r['statement'].startswith('Tarren')) == held_id

    def test_a_regate_that_drops_the_fact_removes_the_held_row(self, project_dir, tmp_path):
        result = self._failing(project_dir, tmp_path)
        gate.commit_provisional(project_dir, result, 'provisional: 1 problem')
        _gate(project_dir, tmp_path, [_commitment(statement='The world has an edge',
                                                  quote=self.OTHER, type='world')])
        assert list(self._scene_rows(project_dir)) == ['The world has an edge']

    def test_a_regate_that_fails_keeps_the_held_fact(self, project_dir, tmp_path):
        result = self._failing(project_dir, tmp_path)
        gate.commit_provisional(project_dir, result, 'provisional: 1 problem')
        before = self._scene_rows(project_dir)
        assert not self._failing(project_dir, tmp_path).committed
        assert self._scene_rows(project_dir) == before

    def test_a_held_fact_is_not_offered_or_checked_as_in_force(self, project_dir, tmp_path):
        result = self._failing(project_dir, tmp_path)
        gate.commit_provisional(project_dir, result, 'provisional: 1 problem')
        held = self._scene_rows(project_dir)["Tarren's Hollow had 412 people"]
        from storyforge import extract
        rows = ledger.load(project_dir)
        in_force = extract.facts_in_force(rows, 'act2-sc01', ledger.scene_order(project_dir))
        assert held['id'] not in {r['id'] for r in in_force}
        edge = self._scene_rows(project_dir)['The world has an edge']
        assert edge['id'] in {r['id'] for r in in_force}

    def test_an_extraction_problem_is_not_committed_provisionally(self, project_dir,
                                                                  tmp_path):
        result = _gate(project_dir, tmp_path, [_commitment(quote='words not in the scene')],
                       findings=[_contradiction()])
        assert 'extraction' in gate.can_commit_provisionally(result)
        with pytest.raises(GateError):
            gate.commit_provisional(project_dir, result, 'x')
        assert not [r for r in ledger.load(project_dir) if r['scene_id'] == SCENE
                    and ledger.is_commitment(r)]

    def test_an_ends_on_a_fixed_fact_is_reported_not_blocking(self, project_dir, tmp_path):
        """G-028: extraction said the scene `ends` a fixed fact; a fixed fact
        can't end, the link is never applied, and the run stopped on it."""
        rows = ledger.load(project_dir)
        base = dict(rows[0], **{k: '' for k in rows[0]})
        base.update(id='hunt-runs-all-day', scene_id='act1-sc01', type='timeline',
                    statement='The hunt runs through the day', status='binding',
                    origin='prose', mutable='fixed', introduced_by='draft')
        ledger.save(project_dir, rows + [base], command='test')
        result = _gate(project_dir, tmp_path, [_commitment(ends=['hunt-runs-all-day'])])
        assert result.passed and result.committed
        assert result.problems['ends fixed'] == [f'{SCENE}: hunt-runs-all-day']
        assert any(line.startswith('NOTE (ends fixed)') for line in gate.report_lines(result))
        hunt = next(r for r in ledger.load(project_dir) if r['id'] == 'hunt-runs-all-day')
        assert hunt['resolves'] == ''


class TestDisputed:
    """#735's review: what a disputed fact (held at a provisional commit)
    holds while held, what it brings when it comes into force, and that
    nothing can orphan it."""
    OTHER = TestProvisional.OTHER
    TARREN = "Tarren's Hollow had 412 people"

    def _edge(self, **over):
        return _commitment(statement='The world has an edge', quote=self.OTHER, type='world',
                           **over)

    def _provisional(self, project_dir, tmp_path, commitments=None, findings=None, **kw):
        result = _gate(project_dir, tmp_path,
                       [_commitment(), self._edge()] if commitments is None else commitments,
                       findings=[_contradiction()] if findings is None else findings, **kw)
        assert gate.can_commit_provisionally(result) == ''
        gate.commit_provisional(project_dir, result, 'provisional: 1 problem')
        return result

    def _rows(self, project_dir, scene=SCENE):
        return {r['statement']: r for r in ledger.load(project_dir)
                if r['scene_id'] == scene and ledger.is_commitment(r)}

    def _add(self, project_dir, **row):
        rows = ledger.load(project_dir)
        base = {c: '' for c in ledger.COLUMNS}
        base.update(origin='prose', status='binding', mutable='state', introduced_by='draft',
                    type='world')
        base.update(row)
        ledger.save(project_dir, rows + [base], command='test')

    def _git(self, project_dir):
        import subprocess
        subprocess.run(['git', 'init', '-q', project_dir], check=True)

    # --- ends (CR-1, CR-2)

    def test_a_disputed_fact_ends_no_earlier_state_until_accepted(self, project_dir,
                                                                  tmp_path):
        self._add(project_dir, id='bleeding', statement='bleeding', type='physical',
                  scene_id='act1-sc01')
        result = self._provisional(project_dir, tmp_path,
                                   [_commitment(ends=['bleeding']), self._edge()])
        by_id = {r['id']: r for r in ledger.load(project_dir)}
        assert by_id['bleeding']['resolves'] == ''   # still in force
        assert result.ends_held == ['bleeding: the fact that ends it is recorded as '
                                    'disputed; ended when it comes into force']
        held = self._rows(project_dir)[self.TARREN]
        assert gate.held_parts(held['reviewed'])[1] == ['bleeding']
        gate.accept_blocked(project_dir, SCENE)
        assert {r['id']: r for r in ledger.load(project_dir)}['bleeding']['resolves'] == SCENE

    def test_a_held_end_of_a_state_set_up_here_comes_into_force_with_its_carrier(
            self, project_dir, tmp_path):
        """#734 end to end: the healing is disputed, so the wound stays in
        force; `--accept` brings the healing and its end in; a re-gate of the
        same prose keeps the end."""
        from storyforge.extract import facts_in_force
        self._git(project_dir)
        plan = TestEndsAStateSetUpHere.PLAN
        TestEndsAStateSetUpHere()._add_plan_state(project_dir)
        healing = TestEndsAStateSetUpHere()._healing()
        later = TestEndsAStateSetUpHere()._later(project_dir)
        order = ledger.scene_order(project_dir)
        result = self._provisional(project_dir, tmp_path, [healing, self._edge()])
        assert any(h.startswith(f'{plan}: carrier recorded as disputed')
                   for h in result.ends_held)
        rows = ledger.load(project_dir)
        [end] = [r for r in rows if r.get('supersedes') == plan]
        assert end['status'] == 'pending' and gate.is_held(end)
        assert plan in {r['id'] for r in facts_in_force(rows, later, order)}
        gate.accept_blocked(project_dir, SCENE)
        rows = ledger.load(project_dir)
        [end] = [r for r in rows if r.get('supersedes') == plan]
        assert end['status'] == 'binding'
        assert plan not in {r['id'] for r in facts_in_force(rows, later, order)}
        # the same prose again, the finding accepted: the end stays
        again = _gate(project_dir, tmp_path, [healing, self._edge()],
                      findings=[_contradiction()])
        assert again.committed, gate.report_lines(again)
        rows = ledger.load(project_dir)
        assert [r['status'] for r in rows if r.get('supersedes') == plan] == ['binding']
        assert plan not in {r['id'] for r in facts_in_force(rows, later, order)}

    def test_an_end_claimed_while_held_survives_a_passing_regate_of_unchanged_prose(
            self, project_dir, tmp_path):
        """CR-2: `_keep_steady_ends` took the end a now-binding fact applies
        as new on unchanged prose and undid it."""
        self._git(project_dir)
        self._add(project_dir, id='bleeding', statement='bleeding', type='physical',
                  scene_id='act1-sc01')
        self._provisional(project_dir, tmp_path, [_commitment(ends=['bleeding']), self._edge()])
        again = _gate(project_dir, tmp_path, [_commitment(ends=['bleeding']), self._edge()])
        assert again.committed and again.passed
        assert {r['id']: r for r in ledger.load(project_dir)}['bleeding']['resolves'] == SCENE

    def test_a_held_end_survives_a_passing_regate_of_unchanged_prose(self, project_dir,
                                                                    tmp_path):
        """CR-2: the check doesn't raise the finding again on the same prose;
        the healing passes, and its end, held with it, is recorded."""
        self._git(project_dir)
        plan = TestEndsAStateSetUpHere.PLAN
        TestEndsAStateSetUpHere()._add_plan_state(project_dir)
        healing = TestEndsAStateSetUpHere()._healing()
        self._provisional(project_dir, tmp_path, [healing, self._edge()])
        again = _gate(project_dir, tmp_path, [healing, self._edge()])
        assert again.passed and again.committed, again.ends_held
        assert [r['status'] for r in ledger.load(project_dir)
                if r.get('supersedes') == plan] == ['binding']

    def test_a_disputed_rows_id_is_never_given_to_an_end_commitment(self, project_dir,
                                                                    tmp_path):
        """T-8: the end commitment's id is minted from the plan statement; a
        disputed row stating it holds that id already."""
        plan = TestEndsAStateSetUpHere.PLAN
        TestEndsAStateSetUpHere()._add_plan_state(project_dir)
        twin = _commitment(type='physical', statement='Diomedes wounded Ares')
        healing = _commitment(type='physical', statement='Paeon heals Ares', mutable='state',
                              quote=self.OTHER, ends=[plan])
        self._provisional(project_dir, tmp_path, [twin, healing])
        ids = [r['id'] for r in ledger.load(project_dir)]
        assert len(ids) == len(set(ids))
        rows = self._rows(project_dir)
        assert rows['Diomedes wounded Ares']['status'] in ('pending', 'binding')
        assert any(r.get('supersedes') == plan and r['status'] == 'binding'
                   for r in ledger.load(project_dir))

    # --- coming into force lists re-checks (SF-1), dropping doesn't (T-4)

    def test_accept_lists_the_later_scenes_gated_while_it_was_held(self, project_dir,
                                                                   tmp_path):
        result = self._provisional(project_dir, tmp_path,
                                   [_commitment(subject='tarrens-hollow'), self._edge()])
        assert [st for st, _ in result.disputed] == [self.TARREN]
        self._add(project_dir, id='later-hollow', subject='tarrens-hollow',
                  statement='The hollow is empty', scene_id='act2-sc01')
        listed = []
        gate.accept_blocked(project_dir, SCENE, listed=listed)
        assert listed == ['act2-sc01']
        assert gate.pending(project_dir)['act2-sc01']['command'] == gate.RECHECK

    def test_a_regate_bringing_it_in_counts_it_changed(self, project_dir, tmp_path):
        self._provisional(project_dir, tmp_path,
                          [_commitment(subject='tarrens-hollow'), self._edge()])
        held_id = self._rows(project_dir)[self.TARREN]['id']
        self._add(project_dir, id='later-hollow', subject='tarrens-hollow',
                  statement='The hollow is empty', scene_id='act2-sc01')
        again = _gate(project_dir, tmp_path, [_commitment(subject='tarrens-hollow'),
                                              self._edge()])
        assert again.passed and held_id in again.changed
        assert 'act2-sc01' in again.recheck

    def test_a_regate_dropping_it_changes_nothing(self, project_dir, tmp_path):
        """T-4: a fact dropped while held was never in force."""
        self._provisional(project_dir, tmp_path,
                          [_commitment(subject='tarrens-hollow'), self._edge()])
        self._add(project_dir, id='later-hollow', subject='tarrens-hollow',
                  statement='The hollow is empty', scene_id='act2-sc01')
        again = _gate(project_dir, tmp_path, [self._edge()])
        assert again.passed and again.changed == [] and again.recheck_why == {}

    # --- scene scoping (T-1, T-2) and ids (T-3)

    def _twin_in(self, project_dir, scene):
        rows = ledger.load(project_dir)
        held = next(r for r in rows if gate.is_held(r))
        twin = dict(held, id=f'{scene}--twin', scene_id=scene)
        ledger.save(project_dir, rows + [twin], command='test')

    def test_a_regate_leaves_another_scenes_disputed_facts(self, project_dir, tmp_path):
        self._provisional(project_dir, tmp_path)
        self._twin_in(project_dir, 'act1-sc01')
        _gate(project_dir, tmp_path, [self._edge()])
        assert self._rows(project_dir, 'act1-sc01')[self.TARREN]['status'] == 'pending'

    def test_accept_promotes_only_the_scenes_own_disputed_facts(self, project_dir, tmp_path):
        self._provisional(project_dir, tmp_path)
        self._twin_in(project_dir, 'act1-sc01')
        gate.accept_blocked(project_dir, SCENE)
        assert self._rows(project_dir)[self.TARREN]['status'] == 'binding'
        assert self._rows(project_dir, 'act1-sc01')[self.TARREN]['status'] == 'pending'

    def test_a_fact_disputed_twice_keeps_its_id(self, project_dir, tmp_path):
        self._provisional(project_dir, tmp_path)
        first = self._rows(project_dir)[self.TARREN]['id']
        self._provisional(project_dir, tmp_path)
        assert self._rows(project_dir)[self.TARREN]['id'] == first

    # --- every finding (CR-4)

    def test_it_comes_into_force_only_when_every_finding_it_states_is_accepted(
            self, project_dir, tmp_path):
        second = dict(_contradiction(), established_scene='act2-sc01',
                      established_quote='They had walked since dawn')
        self._provisional(project_dir, tmp_path, findings=[_contradiction(), second])
        held = self._rows(project_dir)[self.TARREN]
        keys, _ = gate.held_parts(held['reviewed'])
        assert len(keys) == 2
        # one of its findings accepted only
        stopped = gate.blocked(project_dir)
        stopped[SCENE] = [r for r in stopped[SCENE] if r['source'] == 'act1-sc01']
        gate._write_rows(project_dir, gate.BLOCKED_PATH, stopped)
        gate.accept_blocked(project_dir, SCENE)
        assert self._rows(project_dir)[self.TARREN]['status'] == 'pending'

    # --- orphans (CR-3)

    def test_audit_mark_refuses_a_disputed_fact(self, project_dir, tmp_path):
        from storyforge import audit
        self._provisional(project_dir, tmp_path)
        rows = ledger.load(project_dir)
        held = next(r for r in rows if gate.is_held(r))
        with pytest.raises(ValueError, match='recorded as disputed'):
            audit.mark(rows, [held['id']], 'seen')

    def test_a_regate_replaces_a_pending_row_whose_stamp_was_lost(self, project_dir,
                                                                  tmp_path):
        self._provisional(project_dir, tmp_path)
        rows = ledger.load(project_dir)
        for r in rows:
            if gate.is_held(r):
                r['reviewed'] = 'seen:2026-11-26'
        ledger.save(project_dir, rows, command='test')
        _gate(project_dir, tmp_path, [_commitment(), self._edge()])
        mine = [r for r in ledger.load(project_dir)
                if r['scene_id'] == SCENE and ledger.is_commitment(r)]
        assert sorted((r['statement'], r['status']) for r in mine) == [
            (self.TARREN, 'binding'), ('The world has an edge', 'binding')]

    # --- the ledger last (SF-4), the pending reason (SF-5)

    def test_a_failed_ledger_write_on_accept_says_the_findings_are_accepted(
            self, project_dir, tmp_path, monkeypatch):
        self._provisional(project_dir, tmp_path)

        def refuse(*a, **k):
            raise ledger.LedgerError('disk full')
        monkeypatch.setattr(ledger, 'save', refuse)
        with pytest.raises(GateError, match='the findings are accepted'):
            gate.accept_blocked(project_dir, SCENE)
        assert gate.reported(project_dir)[SCENE][0]['command'] == gate.ACCEPTED

    def test_the_pending_reason_names_the_disputed_facts(self, project_dir, tmp_path):
        self._provisional(project_dir, tmp_path)
        reason = gate.pending(project_dir)[SCENE]['reason']
        assert f'1 fact(s) recorded as disputed: {self.TARREN}' in reason


class TestSteadyParagraphs:
    """#558 (B-032): re-extraction rewords facts whose prose never changed,
    and each rewording counted as a change that re-checked every later scene
    sharing its subject. A fact read from a paragraph the new prose has
    unchanged and in place is kept as it was."""
    LATER = 'act2-sc01'
    TEMPLE = 'the little temple marked with its standard sigil'
    TEMPLE_PARA = 'Roads, wells, the little temple'

    def _git(self, project_dir):
        import subprocess
        subprocess.run(['git', 'init', '-q', project_dir], check=True)

    def _add_later(self, project_dir, **row):
        rows = ledger.load(project_dir)
        base = dict(rows[0], **{k: '' for k in rows[0]})
        base.update(status='binding', origin='prose', mutable='state', introduced_by='draft',
                    scene_id=self.LATER, type='world')
        base.update(row)
        ledger.save(project_dir, rows + [base], command='test')

    def _temple(self, statement='Dorren knows the old survey marked a temple'):
        return _commitment(subject='dorren-hayle', type='knowledge', quote=self.TEMPLE,
                           statement=statement)

    def _first(self, project_dir, tmp_path):
        _gate(project_dir, tmp_path, [_commitment(subject='tarrens-hollow'), self._temple()])
        self._add_later(project_dir, id='later-hollow', subject='tarrens-hollow',
                        statement='The hollow is empty')
        self._add_later(project_dir, id='later-dorren', subject='dorren-hayle',
                        statement='Dorren doubts the survey')
        return {r['subject']: r for r in self._mine(project_dir)}

    def _mine(self, project_dir):
        return [r for r in ledger.load(project_dir)
                if r['scene_id'] == SCENE and ledger.is_commitment(r)]

    def _path(self, project_dir):
        return os.path.join(project_dir, 'scenes', f'{SCENE}.md')

    def _edit(self, project_dir, old, new):
        with open(self._path(project_dir), encoding='utf-8') as f:
            text = f.read()
        assert old in text
        with open(self._path(project_dir), 'w', encoding='utf-8') as f:
            f.write(text.replace(old, new))

    def test_a_reworded_fact_from_an_unchanged_paragraph_is_kept_as_it_was(
            self, project_dir, tmp_path):
        self._git(project_dir)
        old = self._first(project_dir, tmp_path)
        self._edit(project_dir, 'Roads, wells, the little', 'Roads and wells, the little')
        result = _gate(project_dir, tmp_path, [
            _commitment(subject='tarrens-hollow', type='knowledge',
                        statement="Tarren's Hollow had 412 people at the last census"),
            self._temple('Dorren knows the old survey shows a temple')], command='redraft')
        assert result.committed and result.steady == [old['tarrens-hollow']['id']]
        mine = {r['subject']: r for r in self._mine(project_dir)}
        assert mine['tarrens-hollow'] == old['tarrens-hollow']   # id, statement, all of it
        assert result.changed == [old['dorren-hayle']['id']]     # its paragraph changed
        assert result.recheck == [self.LATER]
        assert result.prose_notes == []

    def test_a_number_changed_in_its_paragraph_is_a_change(self, project_dir, tmp_path):
        """#558's review: "twelve winters" becoming "three winters" must re-check."""
        self._git(project_dir)
        old = self._first(project_dir, tmp_path)
        self._edit(project_dir, 'population four hundred and twelve',
                   'population three hundred and twelve')
        result = _gate(project_dir, tmp_path, [
            _commitment(subject='tarrens-hollow', statement="Tarren's Hollow had 312 people",
                        quote='population three hundred and twelve at last census'),
            self._temple()], command='redraft')
        assert result.changed == [old['tarrens-hollow']['id']]
        assert result.steady == [old['dorren-hayle']['id']]

    def test_a_steady_fact_re_extraction_left_out_is_kept(self, project_dir, tmp_path):
        self._git(project_dir)
        old = self._first(project_dir, tmp_path)
        result = _gate(project_dir, tmp_path, [_commitment(subject='tarrens-hollow')],
                       command='redraft')
        assert result.changed == [] and result.recheck == []
        assert {r['id'] for r in self._mine(project_dir)} == {r['id'] for r in old.values()}

    def test_a_new_fact_from_a_changed_paragraph_is_never_matched_to_a_kept_one(
            self, project_dir, tmp_path):
        """#558's second review: a changed paragraph's new fact sharing four
        words with a fact kept from an unchanged paragraph was dropped, and
        never reached the ledger."""
        self._git(project_dir)
        self._first(project_dir, tmp_path)
        self._edit(project_dir, 'She returned to the new map. Nothing.',
                   'She returned to the new map. Nothing. Still four hundred and twelve at '
                   'last census, the clerk insisted.')
        echo = _commitment(subject='tarrens-hollow', type='knowledge',
                           statement='The clerk insists the census still counts 412',
                           quote='Still four hundred and twelve at last census, the clerk '
                                 'insisted')
        result = _gate(project_dir, tmp_path, [_commitment(subject='tarrens-hollow'),
                                               self._temple(), echo], command='redraft')
        assert result.committed
        assert 'The clerk insists the census still counts 412' in [
            r['statement'] for r in self._mine(project_dir)]

    def test_a_kept_fact_stating_an_accepted_contradiction_stays_and_is_said(
            self, project_dir, tmp_path):
        """#558's second review ran the kept facts through the hold-back,
        which then dropped them; #632 (iliad-teen: each accept dropped steady
        facts, which counted as changed and re-listed most of the book): a
        kept fact is in the ledger already and its prose didn't change, so
        it stays, and the report says it states the contradiction."""
        self._git(project_dir)
        old = self._first(project_dir, tmp_path)
        gate.record_reported(project_dir, SCENE, 'draft', [gate.Finding(
            'contradiction', 'TIM', HERE, 'act1-sc01',
            'Dorren Hayle pressed the brass calipers against the vellum', '', 'why')])
        self._edit(project_dir, 'Roads, wells, the little', 'Roads and wells, the little')
        result = _gate(project_dir, tmp_path, [self._temple()],
                       findings=[_contradiction()], command='redraft')
        assert result.committed and result.inherited
        mine = {r['id']: r for r in self._mine(project_dir)}
        assert mine[old['tarrens-hollow']['id']] == old['tarrens-hollow']
        assert result.held_back == []
        assert [st for st, _ in result.kept_stating] == [old['tarrens-hollow']['statement']]
        assert old['tarrens-hollow']['id'] not in result.changed

    # #599 (Telemachy pilot): `check --pending`'s re-checks read prose that
    # hasn't changed, and extraction quoted another sentence for a fact the
    # scene already had; the ledger was then written with an id on two rows
    LIVES = 'Four hundred and twelve people going about their lives'

    def _recheck_ok(self, project_dir, result):
        assert result.committed
        assert ledger.file_problems(ledger.ledger_path(project_dir)) == []

    TAPPED = 'She tapped the empty space on the map'

    def _statements(self, project_dir):
        return {r['statement']: r['id'] for r in self._mine(project_dir)}

    def test_a_recheck_drops_a_reading_again_that_says_nothing_new_and_says_so(
            self, project_dir, tmp_path, capsys):
        """A fact the scene has, read again from another unchanged paragraph
        in words that add nothing, is not a second fact; the drop is
        reported and logged (#599's review, T-2)."""
        self._git(project_dir)
        old = self._first(project_dir, tmp_path)['tarrens-hollow']
        again = _commitment(subject='tarrens-hollow',
                            statement="Tarren's Hollow had 412 people living there",
                            quote=self.LIVES)
        result = _gate(project_dir, tmp_path, [again, self._temple()], command='recheck')
        self._recheck_ok(project_dir, result)
        mine = [r for r in self._mine(project_dir) if r['subject'] == 'tarrens-hollow']
        assert mine == [old]
        assert result.changed == [] and result.recheck == []
        assert result.reread == [(again['statement'], old['id'])]
        assert any(line.startswith(f'NOTE (not recorded: a reading again of {old["id"]}')
                   and 'living there' in line for line in gate.report_lines(result))
        assert f'a reading again of {old["id"]}' in capsys.readouterr().out

    def test_a_recheck_keeps_a_reworded_fact_under_a_new_id_and_lists_it(
            self, project_dir, tmp_path):
        """The pilot's scab ("split open and bled" / "splits and bleeds"):
        words changed, so containment can't call it the same; it is kept as a
        new fact with the next id and listed for the author."""
        self._git(project_dir)
        old = self._first(project_dir, tmp_path)['tarrens-hollow']
        reworded = _commitment(subject='tarrens-hollow',
                               statement="Tarren's village had 412 people",
                               quote=self.LIVES)
        result = _gate(project_dir, tmp_path, [reworded, self._temple()], command='recheck')
        self._recheck_ok(project_dir, result)
        assert self._statements(project_dir)[reworded['statement']] not in (old['id'], '')
        assert result.reread == [] and result.restates == [(reworded['statement'], old['id'])]
        assert any('reads much like ' + old['id'] in line for line in gate.report_lines(result))

    def test_a_recheck_keeps_a_fact_of_another_subject_beginning_alike(
            self, project_dir, tmp_path):
        """The pilot's case 3 ("Telemachus tells Pisistratus that his father
        ...", subjects telemachus and pisistratus): same type, same opening,
        another subject: a fact of its own, under the next id (#599's
        review, CR-1 (a): it was dropped and the gate said committed)."""
        self._git(project_dir)
        old = self._first(project_dir, tmp_path)['tarrens-hollow']
        other = _commitment(subject='dorren-hayle',
                            statement="Tarren's Hollow had 412 people, Dorren recalls",
                            quote=self.LIVES)
        assert other['type'] == old['type']
        # the kept fact not read again: the new one is the first to begin so
        result = _gate(project_dir, tmp_path, [other, self._temple()], command='recheck')
        self._recheck_ok(project_dir, result)
        ids = self._statements(project_dir)
        assert ids[old['statement']] == old['id']
        assert ids[other['statement']] == old['id'] + '-2'
        assert result.reread == [] and result.restates == []

    def test_a_recheck_keeps_a_different_fact_of_the_same_subject(
            self, project_dir, tmp_path):
        """CR-1 (b): "... the old survey marked a well" is not "... marked a
        temple", though all but one word is the same."""
        self._git(project_dir)
        self._first(project_dir, tmp_path)
        well = self._temple('Dorren knows the old survey marked a well')
        well['quote'] = self.LIVES
        result = _gate(project_dir, tmp_path, [_commitment(subject='tarrens-hollow'),
                                               self._temple(), well], command='recheck')
        self._recheck_ok(project_dir, result)
        assert well['statement'] in self._statements(project_dir)
        assert result.reread == []

    def test_a_redraft_keeps_a_different_fact_from_another_unchanged_paragraph(
            self, project_dir, tmp_path):
        """CR-1 (c): a redraft's new reading of an unchanged paragraph that
        says something the kept facts don't is recorded."""
        self._git(project_dir)
        self._first(project_dir, tmp_path)
        self._edit(project_dir, 'She returned to the new map. Nothing.',
                   'She returned to the new map. Nothing at all.')
        well = self._temple('Dorren knows the old survey marked a well')
        well['quote'] = self.TAPPED
        result = _gate(project_dir, tmp_path, [_commitment(subject='tarrens-hollow'),
                                               self._temple(), well], command='redraft')
        assert result.committed
        assert well['statement'] in self._statements(project_dir)

    def test_a_redraft_drops_the_same_fact_from_another_unchanged_paragraph(
            self, project_dir, tmp_path):
        """CR-1 (c), decided by #558's rule: an unchanged paragraph's facts
        are kept as they were, and only a changed paragraph's are new
        readings. The same fact read from another unchanged paragraph is a
        reading again, in a redraft as in a re-check, and reported."""
        self._git(project_dir)
        old = self._first(project_dir, tmp_path)
        self._edit(project_dir, 'She returned to the new map. Nothing.',
                   'She returned to the new map. Nothing at all.')
        again = self._temple('Dorren knows that the old survey marked a temple there')
        again['quote'] = self.TAPPED
        result = _gate(project_dir, tmp_path, [_commitment(subject='tarrens-hollow'),
                                               self._temple(), again], command='redraft')
        assert result.committed
        assert again['statement'] not in self._statements(project_dir)
        assert result.reread == [(again['statement'], old['dorren-hayle']['id'])]

    def test_an_earlier_fact_not_kept_is_never_dropped_as_a_reading_again(
            self, project_dir, tmp_path):
        """CR-1b: the census fact's paragraph changed, so it isn't kept; the
        redraft reads it again from the unchanged temple paragraph (its
        quote shares four words with the kept temple fact's). Dropping that
        row would delete the census fact and re-check what depends on it,
        though the fact is still there."""
        self._git(project_dir)
        old = self._first(project_dir, tmp_path)
        self._edit(project_dir, 'should have been exactly here',
                   'should have been right here')
        census = _commitment(subject='tarrens-hollow', quote=self.TEMPLE)
        result = _gate(project_dir, tmp_path, [census, self._temple()], command='redraft')
        assert result.committed
        assert self._statements(project_dir)[census['statement']] == \
            old['tarrens-hollow']['id']
        assert old['tarrens-hollow']['id'] not in result.changed
        assert result.reread == []

    def test_a_reworded_copy_quoted_across_paragraphs_is_kept_and_listed(
            self, project_dir, tmp_path):
        """T-4: a reading whose quote lies in no one paragraph can't be
        placed in unchanged prose, so it is never dropped as a reading
        again; when it reads much like a kept fact it is listed, so the
        copy is the author's to see. Kept rather than dropped: dropping on
        the statement alone would drop facts from changed prose too."""
        self._git(project_dir)
        old = self._first(project_dir, tmp_path)['tarrens-hollow']
        across = _commitment(subject='tarrens-hollow',
                             statement="Tarren's Hollow had 412 people counted",
                             quote='should have been exactly here. She tapped the empty space')
        result = _gate(project_dir, tmp_path, [across, self._temple()], command='recheck')
        self._recheck_ok(project_dir, result)
        assert self._statements(project_dir)[across['statement']] == old['id'] + '-2'
        assert result.restates == [(across['statement'], old['id'])]

    def test_a_changed_paragraphs_fact_beginning_as_a_kept_one_gets_a_new_id(
            self, project_dir, tmp_path):
        """Beowulf B-034 through the gate: a kept fact and a new one from a
        changed paragraph whose statements begin alike."""
        self._git(project_dir)
        old = self._first(project_dir, tmp_path)['tarrens-hollow']
        self._edit(project_dir, 'She returned to the new map. Nothing.',
                   'She returned to the new map. Nothing. A mill had stood by the river.')
        mill = _commitment(subject='tarrens-hollow',
                           statement="Tarren's Hollow had 412 people and a mill",
                           quote='A mill had stood by the river')
        result = _gate(project_dir, tmp_path, [mill, self._temple()], command='redraft')
        self._recheck_ok(project_dir, result)
        ids = {r['statement']: r['id'] for r in self._mine(project_dir)}
        assert ids[old['statement']] == old['id']
        assert ids[mill['statement']] == old['id'] + '-2'

    CENSUS_ID = 'act1-sc02--tarren-s-hollow-had-412-people'

    def test_an_id_a_ledger_link_names_is_never_minted_again(self, project_dir, tmp_path):
        """#599's review (TD-1/SF-2): an id the ledger no longer has but a
        later fact's `supersedes` still names, minted again, would put that
        link on a different fact."""
        self._add_later(project_dir, id='later-hollow', subject='tarrens-hollow',
                        statement='The hollow is empty', supersedes=self.CENSUS_ID)
        _gate(project_dir, tmp_path, [_commitment(subject='tarrens-hollow')])
        ids = [r['id'] for r in self._mine(project_dir)]
        assert ids == [self.CENSUS_ID + '-2']

    def test_an_id_a_brief_names_is_never_minted_again(self, project_dir, tmp_path):
        path = os.path.join(project_dir, 'reference', 'scene-briefs.csv')
        with open(path, encoding='utf-8') as f:
            lines = f.read().split('\n')
        header = lines[0].split('|')
        cells = lines[1].split('|')
        k = header.index('knowledge_in')
        cells[k] = ';'.join(filter(None, [cells[k], self.CENSUS_ID]))
        lines[1] = '|'.join(cells)
        with open(path, 'w', encoding='utf-8') as f:
            f.write('\n'.join(lines))
        _gate(project_dir, tmp_path, [_commitment(subject='tarrens-hollow')])
        assert [r['id'] for r in self._mine(project_dir)] == [self.CENSUS_ID + '-2']

    def test_reserved_is_the_old_ids_and_every_id_a_link_names(self):
        loaded = [{'id': 'a', 'supersedes': 'gone;b', 'depends_on': 'c'}, {'id': 'b'}]
        assert gate._reserved_ids({'s--x'}, loaded, {'brief-fact'}) == {
            's--x', 'gone', 'b', 'c', 'brief-fact'}

    def test_a_new_row_with_an_old_id_stops_the_commit(self):
        """TD-2: `_carry_ids` checks what it relies on: a row minted without
        the reserved ids, neither kept nor carried, never keeps an old id."""
        old = {'id': 's--a', 'subject': '', 'type': 'world', 'statement': 'A',
               'scene_id': 's'}
        stray = {'id': 's--a', 'subject': '', 'type': 'world', 'statement': 'B',
                 'scene_id': 's'}
        with pytest.raises(GateError, match="'s--a' has the id of an earlier commitment"):
            gate._carry_ids([stray], [old], [])

    def test_reserved_ids_are_required(self):
        from storyforge.extract import COMMITMENT_PROBLEMS, commitment_rows
        with pytest.raises(TypeError, match='reserved'):
            commitment_rows([], 's', '', [], [], [], {}, 'draft',
                            {k: [] for k in COMMITMENT_PROBLEMS},
                            own_writers=ledger.COMMITMENT_WRITERS)

    def test_a_commit_that_would_repeat_an_id_writes_nothing(
            self, project_dir, tmp_path, monkeypatch):
        """Whatever slips past the ids, the ledger is never written as one
        the next command can't load: the gate stops, nothing written."""
        self._git(project_dir)
        self._first(project_dir, tmp_path)
        path = ledger.ledger_path(project_dir)
        before = open(path, encoding='utf-8').read()

        def collide(proposed, old_rows, *_):
            for p in proposed:
                p['id'] = old_rows[0]['id']
        monkeypatch.setattr(gate, '_carry_ids', collide)
        with pytest.raises(gate.LedgerWriteRefused,
                           match="ledger write refused: .*'act1-sc02--tarren-s-hollow"
                                 "-had-412-people' would be on 2 rows \\(from act1-sc02\\)"):
            _gate(project_dir, tmp_path, [_commitment(subject='tarrens-hollow'),
                                          self._temple()], command='recheck')
        assert open(path, encoding='utf-8').read() == before

    def test_a_refused_commit_leaves_the_result_as_it_was(
            self, project_dir, tmp_path, monkeypatch):
        """TD-3: a refused write never leaves the result half-committed (ids
        carried, steady facts kept, `changed` set) for the caller to read."""
        self._git(project_dir)
        self._first(project_dir, tmp_path)
        self._edit(project_dir, 'Roads, wells, the little', 'Roads and wells, the little')
        seen = {}
        real = gate._commit

        def watch(project_dir_, result, *a, **k):
            seen['before'] = copy.deepcopy({k_: v for k_, v in vars(result).items()
                                            if k_ != '_ctx'})
            seen['result'] = result
            return real(project_dir_, result, *a, **k)

        def refuse(*a, **k):
            raise ledger.LedgerError('refused')
        monkeypatch.setattr(gate, '_commit', watch)
        monkeypatch.setattr(ledger, 'save', refuse)
        with pytest.raises(gate.LedgerWriteRefused, match='ledger write refused: refused'):
            _gate(project_dir, tmp_path, [_commitment(subject='tarrens-hollow'),
                                          self._temple('Dorren knows the survey shows a temple')],
                  command='redraft')
        after = {k: v for k, v in vars(seen['result']).items() if k != '_ctx'}
        assert after == seen['before'] and not seen['result'].committed
        assert seen['result'].steady == [] and seen['result'].changed == []

    def test_a_cell_that_would_break_its_row_is_a_refused_write(
            self, project_dir, tmp_path, monkeypatch):
        """SF-3: the ValueError a breaking cell raises was not caught, and it
        stopped `check --pending --keep-going`; it is a refused write, and a
        re-check that hits it is listed failed."""
        self._git(project_dir)
        self._first(project_dir, tmp_path)
        path = ledger.ledger_path(project_dir)
        before = open(path, encoding='utf-8').read()
        gate.mark_pending(project_dir, SCENE, gate.RECHECK, 're-check: x changed 1 fact(s)')

        def corrupt(proposed, old_rows, *_):
            proposed[0]['mutable'] = 'state|fixed'
        monkeypatch.setattr(gate, '_carry_ids', corrupt)

        def fake(path_, body, **k):
            if 'tools' in body:
                return _text({'findings': [], 'kept': []})
            return _text({'commitments': [_commitment(subject='tarrens-hollow'),
                                          self._temple()]})
        with patch('storyforge.api._api_request', side_effect=_with_persistence(fake)):
            run = gate.recheck_pending(project_dir, log_dir=str(tmp_path / 'rc'),
                                       extract_model='m', check_model='m')
        assert run.failed == SCENE and 'ledger write refused' in run.why
        assert gate.pending(project_dir)[SCENE]['command'] == gate.RECHECK_FAILED
        assert open(path, encoding='utf-8').read() == before

    def test_a_recheck_that_would_repeat_an_id_is_listed_failed(
            self, project_dir, tmp_path, monkeypatch):
        self._git(project_dir)
        self._first(project_dir, tmp_path)
        path = ledger.ledger_path(project_dir)
        before = open(path, encoding='utf-8').read()
        gate.mark_pending(project_dir, SCENE, gate.RECHECK, 're-check: x changed 1 fact(s)')

        def collide(proposed, old_rows, *_):
            for p in proposed:
                p['id'] = old_rows[0]['id']
        monkeypatch.setattr(gate, '_carry_ids', collide)

        def fake(path, body, **k):
            if 'tools' in body:
                return _text({'findings': [], 'kept': []})
            return _text({'commitments': [_commitment(subject='tarrens-hollow'),
                                          self._temple()]})
        with patch('storyforge.api._api_request', side_effect=_with_persistence(fake)):
            run = gate.recheck_pending(project_dir, log_dir=str(tmp_path / 'rc'),
                                       extract_model='m', check_model='m')
        assert run.failed == SCENE and 'ledger write refused' in run.why
        assert 'would be on 2 rows' in run.why
        assert gate.pending(project_dir)[SCENE]['command'] == gate.RECHECK_FAILED
        assert open(path, encoding='utf-8').read() == before
        ledger.load(project_dir)   # the next command can read it

    def test_a_moved_paragraph_is_not_steady(self):
        earlier = 'One para here.\n\nTwo para here.\n\nThree para here.'
        assert gate.steady_paragraphs(earlier, earlier) == {0, 1, 2}
        moved = 'One para here.\n\nThree para here.\n\nTwo para here.'
        assert gate.steady_paragraphs(earlier, moved) == {0}

    def test_a_paragraph_after_a_new_antecedent_is_not_steady(self):
        earlier = 'He came in.\n\nShe hit him.\n\nHe fell.'
        prose = 'He came in.\n\nA stranger followed.\n\nShe hit him.\n\nHe fell.'
        # "She hit him" now follows a new paragraph: "him" may be the stranger
        assert gate.steady_paragraphs(earlier, prose) == {0, 2}
        assert gate.steady_facts([{'id': 'a', 'quote': 'She hit him'},
                                  {'id': 'b', 'quote': 'He came in'}], earlier, prose) == {'b': 0}

    def test_without_git_a_rewording_still_counts_and_is_said(self, project_dir, tmp_path):
        old = self._first(project_dir, tmp_path)
        result = _gate(project_dir, tmp_path, [
            _commitment(subject='tarrens-hollow', statement="The Hollow held 412 people"),
            self._temple()], command='redraft')
        assert result.changed == [old['tarrens-hollow']['id']] and result.steady == []
        assert any(gate.PROSE_PATH in n for n in result.prose_notes)
        assert not os.path.exists(os.path.join(project_dir, gate.PROSE_PATH))

    def _commit(self, project_dir, message):
        import subprocess
        subprocess.run(['git', '-C', project_dir, 'add', '-A'], check=True)
        subprocess.run(['git', '-C', project_dir, '-c', 'user.name=t', '-c', 'user.email=t@t',
                        'commit', '-qm', message], check=True)

    def _legacy(self, project_dir, tmp_path):
        """A book gated before #558: its ledger and prose in git, no
        gate-prose.csv (Beowulf B-033)."""
        self._git(project_dir)
        old = self._first(project_dir, tmp_path)
        os.remove(os.path.join(project_dir, gate.PROSE_PATH))
        self._commit(project_dir, 'Draft and gate')
        with open(self._path(project_dir), encoding='utf-8') as f:
            return old, f.read()

    def test_a_book_gated_before_the_record_reads_its_prose_from_git(
            self, project_dir, tmp_path):
        """Beowulf B-033: with no gate-prose.csv, a one-scene revision of the
        prelude re-read every fact as changed and queued 47 re-checks."""
        old, prose = self._legacy(project_dir, tmp_path)
        assert gate.gated_prose(project_dir, SCENE) == (prose, '')
        self._edit(project_dir, 'Roads, wells, the little', 'Roads and wells, the little')
        result = _gate(project_dir, tmp_path, [
            _commitment(subject='tarrens-hollow', type='knowledge',
                        statement="Tarren's Hollow had 412 people at the last census"),
            self._temple('Dorren knows the old survey shows a temple')], command='revise')
        assert result.committed and result.steady == [old['tarrens-hollow']['id']]
        assert result.changed == [old['dorren-hayle']['id']]
        assert result.prose_notes == []

    def test_history_skips_a_commit_of_the_prose_alone(self, project_dir, tmp_path):
        """revise commits the revised prose before the gate reads it: the
        prose the facts were read from is the one at the ledger's commit."""
        _, prose = self._legacy(project_dir, tmp_path)
        self._edit(project_dir, 'Roads, wells, the little', 'Roads and wells, the little')
        self._commit(project_dir, 'Revision, before the gate')
        assert gate.gated_prose(project_dir, SCENE) == (prose, '')

    def test_history_is_not_read_when_the_ledger_has_uncommitted_rows(
            self, project_dir, tmp_path):
        self._legacy(project_dir, tmp_path)
        rows = ledger.load(project_dir)
        mine = next(r for r in rows if r['scene_id'] == SCENE and ledger.is_commitment(r))
        mine['statement'] += ' (edited by hand)'
        ledger.save(project_dir, rows, command='test')
        earlier, why = gate.gated_prose(project_dir, SCENE)
        assert earlier is None and 'record' in why

    def test_the_committed_prose_is_recorded_and_read_back(self, project_dir, tmp_path):
        self._git(project_dir)
        _gate(project_dir, tmp_path, [_commitment()])
        with open(self._path(project_dir), encoding='utf-8') as f:
            prose = f.read()
        assert gate.gated_prose(project_dir, SCENE) == (prose, '')
        self._edit(project_dir, 'Blank parchment.', 'Blank vellum.')
        assert gate.gated_prose(project_dir, SCENE) == (prose, '')   # the gated one


class TestALinkPastTheOfferCap:
    """#634 (iliad-teen, 2026-11-08): a scene is offered at most
    `MAX_KNOWN_COMMITMENTS` of the book's facts in force, and the extractor
    wrote `ends: hector-outside-the-gate--hector-decides-to-stand-and-fight`
    for one it wasn't shown. The link names a real fact in force: it is
    applied, with a NOTE, not blocked as UNRESOLVED."""

    EARLIER = 'act1-sc01'
    GONE = f'{EARLIER}--hector-decides-to-stand-and-fight'

    def _fill(self, project_dir, n=230):
        """`GONE` and `n` more states from the earlier scene, `GONE` the
        oldest: past the cap the oldest are left out of the offer."""
        from storyforge.extract import MAX_KNOWN_COMMITMENTS
        assert n > MAX_KNOWN_COMMITMENTS
        rows = ledger.load(project_dir)
        base = {k: '' for k in rows[0]}
        base.update(status='binding', origin='prose', mutable='state', introduced_by='draft',
                    scene_id=self.EARLIER, type='physical')
        rows.append(dict(base, id=self.GONE, statement='Hector decides to stand and fight'))
        rows += [dict(base, id=f'{self.EARLIER}--crate-{i}-is-in-the-hold',
                      statement=f'Crate {i} is in the hold') for i in range(n)]
        ledger.save(project_dir, rows, command='test')

    def test_an_ends_naming_a_real_fact_left_out_passes_with_a_note(self, project_dir,
                                                                    tmp_path):
        self._fill(project_dir)
        result = _gate(project_dir, tmp_path, [_commitment(ends=[self.GONE])])
        assert result.problems['cap'], 'the offer was not capped: the test proves nothing'
        assert result.passed and result.committed, gate.report_lines(result)
        assert result.problems['unoffered'] == [f'{SCENE}: {self.GONE}']
        assert not result.unresolved
        row = next(r for r in ledger.load(project_dir) if r['id'] == self.GONE)
        assert row['resolves'] == SCENE
        notes = [line for line in gate.report_lines(result)
                 if line.startswith('NOTE') and self.GONE in line]
        assert len(notes) == 1 and 'not offered' in notes[0]
        assert any(self.GONE in line for line in gate.applied_lines(result))

    def test_a_supersedes_naming_a_real_fact_left_out_is_linked(self, project_dir, tmp_path):
        self._fill(project_dir)
        result = _gate(project_dir, tmp_path, [_commitment(supersedes=self.GONE)])
        assert result.passed, gate.report_lines(result)
        assert result.proposed[0]['supersedes'] == self.GONE
        assert result.problems['unoffered'] == [f'{SCENE}: {self.GONE}']

    def test_a_made_up_id_one_word_off_is_read_as_the_nearest(self, project_dir, tmp_path):
        self._fill(project_dir)
        wrong = f'{self.EARLIER}--hector-decided-to-stand-and-fight'
        result = _gate(project_dir, tmp_path, [_commitment(ends=[wrong])])
        assert result.passed, gate.report_lines(result)
        assert result.problems['unoffered'] == [f'{SCENE}: {wrong} -> {self.GONE}']

    def test_an_id_naming_nothing_still_blocks(self, project_dir, tmp_path):
        self._fill(project_dir)
        nothing = f'{self.EARLIER}--nothing-like-this-was-said'
        result = _gate(project_dir, tmp_path, [_commitment(ends=[nothing])])
        assert not result.passed and not result.committed
        assert result.problems['ends'] == [f'{SCENE}: {nothing}']
        assert gate._only_extractor_slips(result)   # so it earns the re-extraction


# ============================================================================
# #642: a broken promise is advisory unless the brief marks the beat `must:`
# ============================================================================

def _set_brief(project_dir, **cols):
    """Set the scene's brief columns, pipe-delimited and unquoted as the
    project writes them."""
    path = os.path.join(project_dir, 'reference', 'scene-briefs.csv')
    with open(path, encoding='utf-8') as f:
        lines = f.read().splitlines()
    header = lines[0].split('|')
    for n, line in enumerate(lines[1:], start=1):
        cells = line.split('|')
        if cells[0] == SCENE:
            for col, value in cols.items():
                cells[header.index(col)] = value
            lines[n] = '|'.join(cells)
    with open(path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')


def _promise(quote, fact_id='key_actions', scene_quote=''):
    return {'kind': 'broken-promise', 'code': 'PRM', 'scene_quote': scene_quote,
            'established_scene': '', 'fact_id': fact_id, 'explanation': 'not delivered',
            'established_quote': quote}


class TestAdvisoryPromises:
    def test_a_broken_promise_is_reported_but_does_not_stop_the_scene(
            self, project_dir, tmp_path):
        result = _gate(project_dir, tmp_path, [_commitment()],
                       findings=[_promise('Searches removal logs')])
        assert result.passed and result.committed
        assert [f.established_quote for f in result.advisory] == ['Searches removal logs']
        assert result.findings == [] and gate.problems_to_fix(result) == []
        lines = gate.report_lines(result)
        advisory = [line for line in lines if line.startswith('ADVISORY')]
        assert len(advisory) == 1 and 'Searches removal logs' in advisory[0]
        assert 'must:' in advisory[0] and gate.ADVISORY_PATH in advisory[0]
        assert not any(line.startswith('ADVISORY') for line in gate.blocking_lines(lines))
        rows = gate.advisories(project_dir)[SCENE]
        assert [(r['command'], r['source'], r['quote']) for r in rows] == [
            ('draft', 'key_actions', 'Searches removal logs')]

    def test_a_broken_must_beat_still_stops_the_scene(self, project_dir, tmp_path):
        _set_brief(project_dir, key_actions='Cross-references maps;must: Searches removal '
                                            'logs;Finds nothing')
        # the check may quote the beat without its marker, or with it
        for quote in ('Searches removal logs', 'must: Searches removal logs'):
            result = _gate(project_dir, tmp_path, [_commitment()], findings=[_promise(quote)])
            assert not result.passed and not result.committed
            assert result.advisory == []
            assert [f.established_quote for f in result.findings] == [quote]
            assert any('Broken promise' in p for p in gate.problems_to_fix(result))
            assert gate.advisories(project_dir) == {}

    def test_only_the_must_beat_blocks(self, project_dir, tmp_path):
        _set_brief(project_dir, key_actions='Cross-references maps;MUST : Searches removal '
                                            'logs;Finds nothing')
        result = _gate(project_dir, tmp_path, [_commitment()],
                       findings=[_promise('Finds nothing'), _promise('Searches removal logs')])
        assert not result.passed
        assert [f.established_quote for f in result.findings] == ['Searches removal logs']
        assert [f.established_quote for f in result.advisory] == ['Finds nothing']
        # reported on a failing run too
        assert [r['quote'] for r in gate.advisories(project_dir)[SCENE]] == ['Finds nothing']

    def test_an_unverified_broken_promise_is_advisory(self, project_dir, tmp_path):
        result = _gate(project_dir, tmp_path, [_commitment()],
                       findings=[_promise('Burns the archive to the ground')])
        assert result.passed
        assert [f.problem != '' for f in result.advisory] == [True]
        assert result.unverified == []
        assert 'unverified' in gate.advisories(project_dir)[SCENE][0]['finding']

    def test_an_unverified_broken_must_beat_blocks(self, project_dir, tmp_path):
        _set_brief(project_dir, key_actions='Cross-references maps;must: Searches the '
                                            'removal logs twice over')
        # quoted in part, under a made-up id: not verified, still the must beat's
        result = _gate(project_dir, tmp_path, [_commitment()],
                       findings=[_promise('Searches the removal logs twice', fact_id='beat-3')])
        assert not result.passed and result.advisory == []
        assert len(result.unverified) == 1

    def test_a_registry_promise_is_advisory(self, project_dir, tmp_path):
        result = _gate(project_dir, tmp_path, [_commitment()],
                       findings=[_promise('', fact_id='village-vanished')])
        assert result.passed and [f.fact_id for f in result.advisory] == ['village-vanished']

    # #642's review: when the brief has a must beat, only a quote that is
    # positively an unmarked item is advisory (TD-1, CR-2, T2)
    def test_a_paraphrased_must_beat_blocks(self, project_dir, tmp_path):
        _set_brief(project_dir, key_actions="Cross-references maps;must: Priam kisses "
                                            "Achilles' hands")
        for quote in ('Priam kisses the hands of Achilles', 'Priam kneels and kisses hands'):
            result = _gate(project_dir, tmp_path, [_commitment()],
                           findings=[_promise(quote)])
            assert not result.passed and result.advisory == [], quote
            assert [w for _, w in result.promise_why] == [gate.MUST_BEAT]

    def test_a_short_partial_quote_of_a_must_beat_blocks(self, project_dir, tmp_path):
        _set_brief(project_dir, key_actions='Cross-references maps;must: Achilles chases him '
                                            'round the walls')
        result = _gate(project_dir, tmp_path, [_commitment()],
                       findings=[_promise('Achilles chases him')])
        assert not result.passed and result.advisory == []

    def test_a_quote_naming_an_unmarked_item_stays_advisory(self, project_dir, tmp_path):
        _set_brief(project_dir, key_actions='Searches the removal logs for the village;'
                                            'must: Dorren burns the archive')
        result = _gate(project_dir, tmp_path, [_commitment()],
                       findings=[_promise('the removal logs for the village')])
        assert result.passed
        assert [f.established_quote for f in result.advisory] == [
            'the removal logs for the village']

    def test_a_verified_outcome_promise_is_advisory_beside_a_must_beat(
            self, project_dir, tmp_path):
        # SF-6: outcome takes no marker; sharing words with a must beat
        # doesn't make its promise one
        _set_brief(project_dir, outcome='Dorren searches removal logs and finds nothing',
                   key_actions='must: Dorren searches removal logs')
        for quote in ('Dorren searches removal logs and finds nothing',
                      'searches removal logs and finds nothing'):
            result = _gate(project_dir, tmp_path, [_commitment()],
                           findings=[_promise(quote, fact_id='outcome')])
            assert result.passed and len(result.advisory) == 1, quote

    def test_a_must_line_reported_under_another_field_blocks(self, project_dir, tmp_path):
        # T1: the check files the must line under key_actions, which has a
        # must beat of its own
        _set_brief(project_dir, key_actions='Hector runs;must: Achilles chases him round the '
                                            'walls',
                   key_dialogue='must: Dorren: "I have kissed the hands of the man"')
        result = _gate(project_dir, tmp_path, [_commitment()],
                       findings=[_promise('Dorren: "I have kissed the hands of the man"')])
        assert not result.passed and result.advisory == []

    def test_a_must_line_beside_its_unmarked_longer_form_blocks(self, project_dir, tmp_path):
        # SF-1: the check reports the unmarked line (advisory); the must line
        # inside it is missing too, and still blocks
        _set_brief(project_dir, key_dialogue='Dorren: "The map has been altered by hand, '
                                             'Tessa";must: Dorren: "The map has been altered '
                                             'by hand"')
        result = _gate(project_dir, tmp_path, [_commitment()], findings=[_promise(
            'Dorren: "The map has been altered by hand, Tessa"', fact_id='key_dialogue')])
        assert not result.passed
        assert [f.established_quote for f in result.advisory] == [
            'Dorren: "The map has been altered by hand, Tessa"']
        assert [f.established_quote for f in result.findings] == [
            'must: Dorren: "The map has been altered by hand"']

    def test_a_registry_promise_set_up_in_this_scene_blocks(self, project_dir, tmp_path):
        # CR-1, SF-2: the ledger sets archive-key-dorren up in this scene;
        # committed without it, later scenes would be read against a fact
        # the prose never established
        result = _gate(project_dir, tmp_path, [_commitment()],
                       findings=[_promise('', fact_id='archive-key-dorren')])
        assert not result.passed and not result.committed and result.advisory == []
        assert [f.fact_id for f in result.findings] == ['archive-key-dorren']
        line = next(line for line in gate.report_lines(result)
                    if line.startswith('BROKEN-PROMISE'))
        assert 'blocking: the ledger sets up archive-key-dorren in this scene' in line
        assert any('archive-key-dorren' in p for p in gate.problems_to_fix(result))

    def test_a_later_run_without_one_clears_the_scenes_rows(self, project_dir, tmp_path):
        _gate(project_dir, tmp_path, [_commitment()], findings=[_promise('Finds nothing')])
        assert SCENE in gate.advisories(project_dir)
        _gate(project_dir, tmp_path, [_commitment()], command='recheck')
        assert gate.advisories(project_dir) == {}
        assert not os.path.exists(os.path.join(project_dir, gate.ADVISORY_PATH))

    def test_a_bare_marker_is_reported(self, project_dir, tmp_path):
        _set_brief(project_dir, key_actions='Cross-references maps;must:;Finds nothing')
        result = _gate(project_dir, tmp_path, [_commitment()],
                       findings=[_promise('Finds nothing')])
        assert result.passed and result.bare_must == ['key_actions (1)']
        assert any(line.startswith('NOTE (brief items that are only the must: marker')
                   for line in gate.report_lines(result))

    def test_a_misplaced_marker_is_reported(self, project_dir, tmp_path):
        # SF-3: the label-first form marks nothing, and says so
        _set_brief(project_dir, key_dialogue='Dorren: must: "The map has been altered"',
                   outcome='must: Dorren pursues it')
        result = _gate(project_dir, tmp_path, [_commitment()])
        assert result.passed
        assert result.misplaced_must == ['outcome: must: Dorren pursues it',
                                         'key_dialogue: Dorren: must: "The map has been altered"']
        assert any(line.startswith('NOTE (brief items with a must: that marks nothing')
                   for line in gate.report_lines(result))

    def test_an_unwritable_list_is_a_warning_not_a_stop(self, project_dir, tmp_path, capsys):
        os.makedirs(os.path.join(project_dir, 'working'), exist_ok=True)
        with open(os.path.join(project_dir, gate.ADVISORY_PATH), 'w') as f:
            f.write('not|the|header\n')
        result = _gate(project_dir, tmp_path, [_commitment()],
                       findings=[_promise('Finds nothing')])
        assert result.passed
        assert f'{gate.ADVISORY_PATH} could not be updated' in capsys.readouterr().out

    def test_advisory_lines(self, project_dir, tmp_path):
        _gate(project_dir, tmp_path, [_commitment()], findings=[_promise('Finds nothing')])
        lines = gate.advisory_lines(project_dir)
        assert lines == [f'{SCENE}: PRM the brief\'s key_actions promises "Finds nothing" '
                         f'— not delivered']
        assert gate.advisory_lines(project_dir, ['act1-sc01']) == []

    def test_a_gate_run_stamps_its_rows_with_what_it_read(self, project_dir, tmp_path):
        _gate(project_dir, tmp_path, [_commitment()], findings=[_promise('Finds nothing')])
        [row] = gate.advisories(project_dir)[SCENE]
        assert row['paragraphs'].startswith('prose=') and ';brief=' in row['paragraphs']
        assert [r['stale'] for r in gate.read_advisory(project_dir).rows] == ['']

    def test_an_unreadable_list_is_a_warning_not_a_promise(self, project_dir):
        # CR-4, SF-5, TD-2
        os.makedirs(os.path.join(project_dir, 'working'), exist_ok=True)
        with open(os.path.join(project_dir, gate.ADVISORY_PATH), 'w') as f:
            f.write('not|the|header\n')
        found = gate.read_advisory(project_dir)
        assert found.rows == [] and len(found.problems) == 1
        assert gate.advisory_lines(project_dir) == []
        [line] = gate.advisory_summary(project_dir)
        assert line.startswith(f'WARNING: {gate.ADVISORY_PATH} could not be read')
        assert 'broken promise' not in line

    def test_an_unreadable_reading_order_is_said(self, project_dir, tmp_path):
        # SF-8: listed unordered, and said
        _gate(project_dir, tmp_path, [_commitment()], findings=[_promise('Finds nothing')])
        with patch('storyforge.ledger.scene_order', side_effect=ValueError('no seq')):
            found = gate.read_advisory(project_dir)
            summary = gate.advisory_summary(project_dir)
        assert len(found.rows) == 1
        assert found.problems == [f'{gate.ADVISORY_PATH}: listed unordered, the reading '
                                  f'order could not be read: no seq']
        assert summary[0] == f'WARNING: {found.problems[0]}'
        assert summary[1].startswith('WARNING: 1 broken promise(s)')

    def test_gate_and_fix_does_not_fix_an_advisory_promise(self, project_dir, tmp_path):
        calls = []

        def fake(path, body, **k):
            calls.append(body)
            if 'tools' in body:
                return _text({'findings': [_promise('Finds nothing')], 'kept': []})
            if 'commitments' in body['output_config']['format']['schema']['properties']:
                return _text({'commitments': [_commitment()]})
            raise AssertionError('the fix was called')
        prose = open(os.path.join(project_dir, 'scenes', f'{SCENE}.md')).read()
        with patch('storyforge.api._api_request', side_effect=_with_persistence(fake, ())):
            out = gate.gate_and_fix(project_dir, SCENE, command='draft', prose=prose,
                                    log_dir=str(tmp_path / 'logs'), extract_model='m',
                                    check_model='m')
        assert out.result.passed and not out.fixed and out.rounds == []


class TestMustLines:
    """A `must` beat's scripted words are checked word for word, by code."""

    def test_a_must_line_in_the_prose_passes(self, project_dir, tmp_path):
        _set_dialogue_raw(project_dir, 'must: Dorren: "It was here last quarter"')
        result = _gate(project_dir, tmp_path, [_commitment()])
        assert result.passed

    def test_a_must_line_missing_from_the_prose_blocks(self, project_dir, tmp_path):
        _set_dialogue_raw(project_dir, 'must: Dorren: "The map has been altered by hand"')
        result = _gate(project_dir, tmp_path, [_commitment()])
        assert not result.passed
        [f] = result.findings
        assert (f.kind, f.fact_id) == ('broken-promise', 'key_dialogue')
        assert 'The map has been altered by hand' in f.explanation
        assert f.established_quote == 'must: Dorren: "The map has been altered by hand"'

    def test_a_paraphrase_is_not_the_line(self, project_dir, tmp_path):
        _set_dialogue_raw(project_dir, 'must: Dorren: "It was there last quarter"')
        assert not _gate(project_dir, tmp_path, [_commitment()]).passed

    def test_an_unmarked_missing_line_is_left_to_the_check(self, project_dir, tmp_path):
        _set_dialogue_raw(project_dir, 'Dorren: "The map has been altered by hand"')
        assert _gate(project_dir, tmp_path, [_commitment()]).passed

    def test_a_quoted_line_in_a_must_action_is_checked(self, project_dir, tmp_path):
        _set_brief(project_dir, key_actions='must: Dorren says "the map has been altered"')
        assert not _gate(project_dir, tmp_path, [_commitment()]).passed

    def test_an_unquoted_must_action_is_left_to_the_check(self, project_dir, tmp_path):
        _set_brief(project_dir, key_actions='must: Dorren burns the archive')
        assert _gate(project_dir, tmp_path, [_commitment()]).passed

    def test_the_code_found_finding_has_its_own_code(self, project_dir, tmp_path):
        # TD-5: told apart from a checker's reading
        _set_dialogue_raw(project_dir, 'must: Dorren: "The map has been altered by hand"')
        [f] = _gate(project_dir, tmp_path, [_commitment()]).findings
        assert f.code == gate.MUST_CODE != 'PRM'

    # T3: an unquoted must line, with a cast label or a role label
    def test_an_unquoted_cast_labelled_line_in_the_prose_passes(self, project_dir, tmp_path):
        _set_dialogue_raw(project_dir, 'must: Dorren: It was here last quarter')
        assert _gate(project_dir, tmp_path, [_commitment()]).passed

    def test_an_unquoted_role_labelled_line_in_the_prose_passes(self, project_dir, tmp_path):
        _set_dialogue_raw(project_dir, 'must: The old cartographer: It was here last quarter')
        assert _gate(project_dir, tmp_path, [_commitment()]).passed

    def test_an_unquoted_role_labelled_line_missing_blocks(self, project_dir, tmp_path):
        _set_dialogue_raw(project_dir, 'must: The old cartographer: The map was altered by '
                                       'hand')
        assert not _gate(project_dir, tmp_path, [_commitment()]).passed

    def test_a_must_line_too_short_to_check_is_noted(self, project_dir, tmp_path):
        # CR-5: not checked by code, and said
        _set_dialogue_raw(project_dir, 'must: Dorren: "Pity me."')
        result = _gate(project_dir, tmp_path, [_commitment()])
        assert result.passed and result.short_must == ['key_dialogue: "Pity me."']
        assert any(line.startswith('NOTE (must: lines under 3 words')
                   and 'Pity me.' in line for line in gate.report_lines(result))

    def test_one_finding_when_the_check_reported_it_too(self, project_dir, tmp_path):
        _set_dialogue_raw(project_dir, 'must: Dorren: "The map has been altered by hand"')
        result = _gate(project_dir, tmp_path, [_commitment()],
                       findings=[_promise('Dorren: "The map has been altered by hand"',
                                          fact_id='key_dialogue')])
        assert len(result.findings) == 1 and result.findings[0].explanation == 'not delivered'


class TestMustLineFixed:
    def test_gate_and_fix_fixes_a_missing_must_line(self, project_dir, tmp_path):
        """T5: the code-found must finding goes to the fix, and the fixed
        scene passes."""
        _set_dialogue_raw(project_dir, 'must: Dorren: "The map has been altered by hand"')
        prompts = []

        def fake(path, body, **k):
            if 'tools' in body:
                return _text({'findings': [], 'kept': []})
            if 'edits' in json.dumps(body.get('output_config', {})):
                prompts.append(body['messages'][0]['content'])
                return _text({'edits': [{
                    'problem': 1, 'find': 'She tapped the empty space on the map.',
                    'replace': 'She tapped the empty space on the map. "The map has been '
                               'altered by hand," she said.'}]})
            return _text({'commitments': [_commitment()]})
        prose = open(os.path.join(project_dir, 'scenes', f'{SCENE}.md')).read()
        with patch('storyforge.api._api_request', side_effect=_with_persistence(fake, ())):
            out = gate.gate_and_fix(project_dir, SCENE, command='draft', prose=prose,
                                    log_dir=str(tmp_path / 'logs'), extract_model='m',
                                    check_model='m')
        assert len(prompts) == 1 and 'The map has been altered by hand' in prompts[0]
        assert out.fixed and out.result.passed, gate.report_lines(out.result)


def _set_dialogue_raw(project_dir, value):
    _set_brief(project_dir, key_dialogue=value)


class TestFactOnlyBrief:
    """#644: the briefs stage writes facts only, so key_dialogue, subtext,
    emotions and motifs (and the craft notes) are often empty. The gate
    checks what's there and nothing else."""

    EMPTY = {c: '' for c in ('key_dialogue', 'subtext', 'emotions', 'motifs',
                             'goal', 'conflict', 'crisis', 'decision')}

    def test_a_clean_scene_passes(self, project_dir, tmp_path):
        _set_brief(project_dir, **self.EMPTY)
        assert gate._brief_lines(project_dir, SCENE) == []
        result = _gate(project_dir, tmp_path, [_commitment()])
        assert result.passed and result.committed

    def test_its_promises_are_its_facts(self, project_dir):
        _set_brief(project_dir, **self.EMPTY)
        brief = checker._brief(checker.Book.load(project_dir, SCENE), project_dir, SCENE)
        assert set(brief.fields) >= {'outcome', 'key_actions'}
        assert 'key_dialogue' not in brief.fields
        assert '**key_dialogue**' not in brief.text

    def test_a_broken_promise_of_its_actions_is_still_advisory(self, project_dir, tmp_path):
        _set_brief(project_dir, **self.EMPTY)
        result = _gate(project_dir, tmp_path, [_commitment()],
                       findings=[_promise('Searches removal logs')])
        assert result.passed
        assert [f.established_quote for f in result.advisory] == ['Searches removal logs']

    def test_a_missing_must_line_still_blocks(self, project_dir, tmp_path):
        """#644's review T6: the one blocking case a fact-only brief keeps,
        a `must:` key_dialogue line the prose leaves out."""
        _set_brief(project_dir, **{**self.EMPTY,
                                   'key_dialogue': 'must: Dorren: "I have kissed the hands '
                                                   'of the man"'})
        result = _gate(project_dir, tmp_path, [_commitment()],
                       findings=[_promise('Dorren: "I have kissed the hands of the man"',
                                          fact_id='key_dialogue')])
        assert not result.passed and result.advisory == []

    def test_a_brief_with_no_promise_fields_passes(self, project_dir, tmp_path):
        _set_brief(project_dir, outcome='', key_actions='', **self.EMPTY)
        result = _gate(project_dir, tmp_path, [_commitment()])
        assert result.passed


class TestVerbatimIn:
    PROSE = '"Left hand on the case," he said quietly. "Right hand free." She nodded.'

    def test_whole(self):
        assert gate._verbatim_in('right hand free', self.PROSE)

    def test_split_by_a_speech_tag(self):
        assert gate._verbatim_in('Left hand on the case, right hand free.', self.PROSE)

    def test_parts_too_far_apart(self):
        prose = ('"Left hand on the case," he said, and then he walked to the window and '
                 'looked out at the rain for a long time. "Right hand free."')
        assert not gate._verbatim_in('Left hand on the case, right hand free.', prose)

    def test_words_put_inside_the_quotation_are_not_a_tag(self):
        # CR-3: the inserted words invert the line; they are inside the quote
        line = 'I have kissed the hands, of the man, who killed my son'
        assert not gate._verbatim_in(
            line, '"I have kissed the hands, he said, but never of the man who killed my son."')
        assert gate._verbatim_in(
            line, '"I have kissed the hands," he said, "of the man, who killed my son."')
        assert not gate._verbatim_in(
            'Kill him, now', '"Kill him," she said, "never, not now."')

    def test_curly_quotes_split_by_a_tag(self):
        assert gate._verbatim_in('Left hand on the case, right hand free.',
                                 '\u201cLeft hand on the case,\u201d he said. '
                                 '\u201cRight hand free.\u201d')

    def test_a_quotation_over_sentence_lines(self):
        """A scene is a sentence per line (scene_layout): a quotation runs
        across the lines of its paragraph."""
        prose = '"Left hand on the case.\nRight hand free," he said.\nShe nodded.'
        assert gate._verbatim_in('Left hand on the case. Right hand free.', prose)

    def test_quotations_in_different_paragraphs_are_not_joined(self):
        assert not gate._verbatim_in('Left hand on the case, right hand free.',
                                     '"Left hand on the case," he said.\n\n"Right hand free."')

    def test_a_word_changed(self):
        assert not gate._verbatim_in('Left hand on the box, right hand free.', self.PROSE)


class TestEndsAStateSetUpHere:
    """#734, the regression from diomedes-spears-ares (iliad-adult,
    2026-11-16, `recheck/` and `recheck-2/` of run 20261116-235310-17167):
    the healing row ended `ares-wounded-by-diomedes`, a plan fact recorded
    for the same scene. It was reported as an `ends` naming nothing (a
    blocking slip), and with a possession finding beside it the session
    halted. #734's review: the end is the checker's to confirm, and it is
    recorded as a commitment of the scene, never on the plan's row."""

    PLAN = 'ares-wounded-by-diomedes'

    def _add_plan_state(self, project_dir, *extra, **over):
        rows = ledger.load(project_dir)
        row = {c: '' for c in ledger.COLUMNS}
        row.update(id=self.PLAN, scene_id=SCENE, type='knowledge',
                   statement='Diomedes wounded Ares', quote=HERE, origin='plan',
                   status='binding', mutable='state', introduced_by='briefs',
                   category='state-change')
        row.update(over)
        ledger.save(project_dir, rows + [row, *extra], command='briefs')

    def _healing(self):
        return _commitment(type='physical', statement='Paeon heals Ares', mutable='state',
                           ends=[self.PLAN])

    def _later(self, project_dir):
        order = ledger.scene_order(project_dir)
        return next(s for s, i in order.items() if i == order[SCENE] + 1)

    def test_no_blocking_problem_and_the_wound_is_not_carried_forward(self, project_dir,
                                                                       tmp_path):
        from storyforge.extract import ENDS_HERE, facts_in_force
        self._add_plan_state(project_dir)
        result = _gate(project_dir, tmp_path, [self._healing()])
        assert result.unresolved == [] and result.passed and result.committed
        assert result.problems[ENDS_HERE] == [
            f'{SCENE}: {self.PLAN} (by {SCENE}--paeon-heals-ares)']
        # T-3: the NOTE a re-check cascade logs
        assert any(line.startswith('NOTE (a state the plan sets up in this scene')
                   for line in gate.applied_lines(result))
        rows = ledger.load(project_dir)
        assert next(r for r in rows if r['id'] == self.PLAN)['resolves'] == ''   # CR-2
        ends = [r for r in rows if r.get('supersedes') == self.PLAN]
        assert [(r['scene_id'], r['resolves'], r['introduced_by'], r['quote'])
                for r in ends] == [(SCENE, SCENE, 'draft', HERE)]
        order = ledger.scene_order(project_dir)
        later = self._later(project_dir)
        assert self.PLAN not in {r['id'] for r in facts_in_force(rows, later, order)}
        assert self.PLAN not in {r['id'] for r in ledger.active_states(rows, later, order)}

    def test_a_false_end_on_an_unrelated_fact_is_not_recorded(self, project_dir,
                                                                tmp_path):
        """#734's re-review (SF-1): the check is asked whether the scene shows
        the state ending, not whether it contradicts it. It says no: nothing
        is recorded, the wound stays in force, and the scene isn't stopped."""
        from storyforge.extract import facts_in_force
        self._add_plan_state(project_dir)
        unrelated = _commitment(type='physical', statement='Ares drives his chariot',
                                mutable='state', ends=[self.PLAN])
        result = _gate(project_dir, tmp_path, [unrelated], ended=())
        assert result.committed and result.unruled == [] and result.findings == []
        assert result.ends_held == [
            f'{self.PLAN}: the check did not find the scene shows it ending']
        assert any(line.startswith('NOTE (not recorded: the end of a state the plan sets up')
                   for line in gate.report_lines(result))
        rows = ledger.load(project_dir)
        assert not any(r.get('supersedes') == self.PLAN for r in rows)
        order = ledger.scene_order(project_dir)
        assert self.PLAN in {r['id'] for r in facts_in_force(rows, self._later(project_dir),
                                                             order)}

    def test_it_is_asked_as_an_ending_not_a_dispute(self, project_dir, tmp_path):
        """A dispute's `cleared` means the scene leaves the fact standing."""
        self._add_plan_state(project_dir)
        prompts = []

        def fake(path, body, **k):
            if 'tools' in body:
                prompts.append(body)
                return _text({'findings': [], 'kept': [], 'ended': [self.PLAN]})
            return _text({'commitments': [self._healing()]})
        with patch('storyforge.api._api_request', side_effect=_with_persistence(fake)):
            gate_scene(project_dir, SCENE, command='draft', log_dir=str(tmp_path / 'logs'),
                       extract_model='m', check_model='m')
        from storyforge.checker import SCHEMA
        assert prompts[0]['output_config']['format']['schema'] == SCHEMA   # #741: one schema
        text = prompts[0]['messages'][0]['content']
        text = text if isinstance(text, str) else ''.join(b['text'] for b in text)
        assert '## States this scene may end' in text
        assert 'that this scene may change' not in text

    def test_a_confirmed_end_the_scene_cant_commit_is_said(self, project_dir, tmp_path):
        """The report wording: found, recorded when the scene commits."""
        self._add_plan_state(project_dir)
        result = _gate(project_dir, tmp_path, [self._healing()], findings=[_contradiction()])
        assert not result.committed
        assert any(line.startswith('NOTE (the check found the scene shows a state the plan '
                                   'sets up in it ending; recorded when the scene commits)')
                   for line in gate.report_lines(result))

    def test_a_later_row_leaning_on_it_sends_it_to_the_checker(self, project_dir, tmp_path):
        """CR-1: a later plan row depends on the wound: ending it here would
        contradict the plan."""
        later = self._later(project_dir)
        lean = {c: '' for c in ledger.COLUMNS}
        lean.update(id='ares-limps', scene_id=later, type='physical', statement='Ares limps',
                    origin='plan', status='binding', mutable='state', introduced_by='briefs',
                    depends_on=self.PLAN)
        self._add_plan_state(project_dir, lean)
        result = _gate(project_dir, tmp_path, [self._healing()])
        assert result.ends == []
        assert result.problems['ends registry'] == [
            f'{SCENE}: {self.PLAN} (resolves: blank; later scenes lean on it: ares-limps)']
        assert not any(r.get('supersedes') == self.PLAN for r in ledger.load(project_dir))

    def test_a_later_brief_leaning_on_it_sends_it_to_the_checker(self, project_dir,
                                                                 tmp_path):
        later = self._later(project_dir)
        path = os.path.join(project_dir, 'reference', 'scene-briefs.csv')
        with open(path, encoding='utf-8') as f:
            lines = f.read().split('\n')
        header = lines[0].split('|')
        col = header.index('physical_state_in')
        for n, line in enumerate(lines[1:], start=1):
            cells = line.split('|')
            if cells and cells[0] == later:
                cells[col] = self.PLAN
                lines[n] = '|'.join(cells)
                break
        else:
            lines.append('|'.join(later if h == 'id' else self.PLAN
                                  if h == 'physical_state_in' else '' for h in header))
        with open(path, 'w', encoding='utf-8', newline='') as f:
            f.write('\n'.join(lines))
        self._add_plan_state(project_dir)
        result = _gate(project_dir, tmp_path, [self._healing()])
        assert result.ends == []
        assert result.problems['ends registry'] == [
            f'{SCENE}: {self.PLAN} (resolves: blank; later scenes lean on it: {later})']

    def test_a_plan_end_elsewhere_is_a_dispute_not_a_slip(self, project_dir, tmp_path):
        self._add_plan_state(project_dir, resolves='act2-sc02')
        result = _gate(project_dir, tmp_path, [self._healing()])
        assert result.unresolved == []
        assert result.problems['ends registry'] == [
            f'{SCENE}: {self.PLAN} (resolves: act2-sc02)']
        rows = ledger.load(project_dir)
        assert next(r for r in rows if r['id'] == self.PLAN)['resolves'] == 'act2-sc02'

    def test_a_redraft_that_no_longer_ends_it_puts_it_back_and_lists_it(self, project_dir,
                                                                       tmp_path):
        """CR-2/SF-3 and CR-3: the end is a commitment of the scene, so a
        redraft replaces it; the change is listed for the later scenes."""
        from storyforge.extract import facts_in_force
        self._add_plan_state(project_dir)
        assert _gate(project_dir, tmp_path, [self._healing()]).committed
        again = _gate(project_dir, tmp_path,
                      [_commitment(type='physical', statement='Paeon tends Ares',
                                   mutable='state')], command='redraft')
        assert again.committed and self.PLAN in again.changed
        rows = ledger.load(project_dir)
        order = ledger.scene_order(project_dir)
        assert self.PLAN in {r['id'] for r in facts_in_force(rows, self._later(project_dir),
                                                             order)}


class TestStandingFindings:
    """#734: a re-extraction beside findings gates the same prose again; the
    run before it's findings stand, so a re-roll of the check that missed
    one can't pass the prose."""

    def test_a_finding_the_check_did_not_make_again_still_blocks(self, project_dir,
                                                                  tmp_path):
        before = ledger.load(project_dir)
        first = _gate(project_dir, tmp_path, [_commitment()], findings=[_contradiction()])
        assert len(first.findings) == 1
        again = _gate(project_dir, tmp_path, [_commitment()], standing=first)
        assert not again.passed and not again.committed
        assert [f.established_quote for f in again.findings] == [
            f.established_quote for f in first.findings]
        assert ledger.load(project_dir) == before

    def test_one_it_made_again_is_not_doubled(self, project_dir, tmp_path):
        first = _gate(project_dir, tmp_path, [_commitment()], findings=[_contradiction()])
        again = _gate(project_dir, tmp_path, [_commitment()], findings=[_contradiction()],
                      standing=first)
        assert len(again.findings) == 1

    def test_without_standing_a_clean_reroll_passes(self, project_dir, tmp_path):
        _gate(project_dir, tmp_path, [_commitment()], findings=[_contradiction()])
        assert _gate(project_dir, tmp_path, [_commitment()]).passed


class TestExtractionCutOff:
    """#734: a reply cut off at its token limit raised `GateError` and
    stopped the session; it is asked again once with a larger budget."""

    def _run(self, project_dir, tmp_path, stops):
        stops = iter(stops)
        budgets = []

        def fake(path, body, **k):
            if 'tools' in body:
                return _text({'findings': [], 'kept': []})
            budgets.append(body['max_tokens'])
            return _text({'commitments': [_commitment()]}, stop=next(stops))
        with patch('storyforge.api._api_request', side_effect=_with_persistence(fake)):
            try:
                return gate_scene(project_dir, SCENE, command='draft',
                                  log_dir=str(tmp_path / 'logs'), extract_model='m',
                                  check_model='m'), budgets
            except GateError as e:
                return e, budgets

    def test_a_cut_off_reply_is_asked_again_with_a_larger_budget(self, project_dir,
                                                                 tmp_path):
        result, budgets = self._run(project_dir, tmp_path, ['max_tokens', 'end_turn'])
        assert result.passed and len(budgets) == 2 and budgets[1] > budgets[0]
        assert os.path.isfile(os.path.join(str(tmp_path / 'logs'),
                                           f'gate-extract-{SCENE}.retry.json'))

    def test_a_whole_reply_is_asked_once(self, project_dir, tmp_path):
        result, budgets = self._run(project_dir, tmp_path, ['end_turn'])
        assert result.passed and len(budgets) == 1

    def test_cut_off_twice_is_a_gate_error(self, project_dir, tmp_path):
        error, budgets = self._run(project_dir, tmp_path, ['max_tokens', 'max_tokens'])
        assert isinstance(error, GateError) and 'token limit, twice' in str(error)
        assert len(budgets) == 2


class TestExtractionThinking:
    """#743: the extraction call and its retry send `gate.EXTRACT_THINK`.
    On by default (Ben, 2026-11-26): no thinking setting, the request main
    sent before #743, so recordings replay. Off asks the model not to think.
    The persistence check and the checker are unchanged either way."""

    def _run(self, project_dir, tmp_path, monkeypatch):
        from storyforge import common
        monkeypatch.setattr(common, '_catalog', [{'id': 'm', 'capabilities': {'thinking': {
            'types': {'disabled': {'supported': True}}}}}])
        sent, others, stops = [], [], iter(['max_tokens', 'end_turn'])

        def fake(path, body, **k):
            if _is_persistence(body) or 'tools' in body:
                others.append('thinking' in body)
                if 'tools' in body:
                    return _text({'findings': [], 'kept': []})
                return _persistence_reply(body, ())
            sent.append(body.get('thinking', 'not sent'))
            return _text({'commitments': [_commitment()]}, stop=next(stops))
        with patch('storyforge.api._api_request', side_effect=fake):
            result = gate_scene(project_dir, SCENE, command='draft',
                                log_dir=str(tmp_path / 'logs'), extract_model='m',
                                check_model='m')
        assert result.passed
        assert others and not any(others)
        return sent

    def test_by_default_the_model_thinks_and_no_setting_is_sent(self, project_dir, tmp_path,
                                                                monkeypatch):
        assert gate.EXTRACT_THINK is True
        assert self._run(project_dir, tmp_path, monkeypatch) == ['not sent'] * 2

    def test_off_the_extraction_and_its_retry_ask_the_model_not_to_think(
            self, project_dir, tmp_path, monkeypatch):
        monkeypatch.setattr(gate, 'EXTRACT_THINK', False)
        assert self._run(project_dir, tmp_path, monkeypatch) == [{'type': 'disabled'}] * 2

    @pytest.mark.parametrize('think,sent', [(False, [{'type': 'disabled'}] * 2),
                                            (True, ['not sent'] * 2)])
    def test_the_run_flag_sets_the_extraction_and_its_retry(
            self, project_dir, tmp_path, monkeypatch, think, sent):
        """`--extract-thinking` / `--no-extract-thinking` set it for a run
        (`gate.forced_extract_think`), whatever the code's setting."""
        monkeypatch.setattr(gate, 'EXTRACT_THINK', not think)
        with gate.forced_extract_think(think):
            assert self._run(project_dir, tmp_path, monkeypatch) == sent
        assert gate.EXTRACT_THINK is (not think)


class TestExtractThinkingFlag:
    """`--extract-thinking` / `--no-extract-thinking` on every command that
    runs the gate: `check`, `write`, `revise` (#743's follow-up, the pilot)."""

    def test_forced_setting_is_put_back_and_named_when_it_differs(self, monkeypatch):
        monkeypatch.setattr(gate, 'EXTRACT_THINK', True)
        with gate.forced_extract_think(None):
            assert gate.EXTRACT_THINK is True
            assert gate.pending_command() == 'storyforge check --pending'
        with gate.forced_extract_think(True):   # the code's own: nothing to carry
            assert gate.pending_command() == 'storyforge check --pending'
        with pytest.raises(RuntimeError):
            with gate.forced_extract_think(False):
                assert gate.EXTRACT_THINK is False
                assert gate.pending_command() == (
                    'storyforge check --pending --no-extract-thinking')
                with gate.forced_check_method('open'):
                    assert gate.pending_command() == (
                        'storyforge check --pending --open --no-extract-thinking')
                raise RuntimeError('boom')
        assert gate.EXTRACT_THINK is True
        assert gate.pending_command() == 'storyforge check --pending'
        monkeypatch.setattr(gate, 'EXTRACT_THINK', False)
        with gate.forced_extract_think(True):
            assert gate.pending_command() == 'storyforge check --pending --extract-thinking'

    @pytest.mark.parametrize('cmd', ['check', 'write', 'revise'])
    def test_one_flag_at_most_and_none_by_default(self, cmd, capsys):
        from storyforge import cmd_check, cmd_revise, cmd_write
        from storyforge.cli import extract_think
        parse = {'check': cmd_check.parse_args, 'write': cmd_write.parse_args,
                 'revise': cmd_revise.parse_args}[cmd]
        with pytest.raises(SystemExit):
            parse(['--extract-thinking', '--no-extract-thinking'])
        assert extract_think(parse(['--no-extract-thinking'])) is False
        assert extract_think(parse(['--extract-thinking'])) is True
        assert extract_think(parse([])) is None

    @pytest.mark.parametrize('argv,think,pending', [
        (['--no-extract-thinking'], False, 'storyforge check --pending --no-extract-thinking'),
        ([], True, 'storyforge check --pending')])
    def test_check_runs_under_the_flag(self, project_dir, monkeypatch, argv, think, pending):
        from storyforge import cmd_check
        seen = []
        monkeypatch.chdir(project_dir)
        monkeypatch.setenv('STORYFORGE_COST_THRESHOLD', '100')
        monkeypatch.setattr(cmd_check, 'detect_project_root', lambda: project_dir)
        monkeypatch.setattr(cmd_check, '_check_scenes',
                            lambda *a, **k: seen.append((gate.EXTRACT_THINK,
                                                         gate.pending_command()))
                            or (_ for _ in ()).throw(SystemExit(7)))
        monkeypatch.setattr('storyforge.git.create_branch', lambda *a, **k: True)
        monkeypatch.setattr(gate, 'EXTRACT_THINK', True)
        with pytest.raises(SystemExit) as e:
            cmd_check.main(argv + [SCENE])
        assert e.value.code == 7
        assert seen == [(think, pending)]
        assert gate.EXTRACT_THINK is True

    def test_write_and_revise_run_under_the_flag(self, monkeypatch):
        from storyforge import cmd_revise, cmd_write
        seen = []
        monkeypatch.setattr(gate, 'EXTRACT_THINK', True)
        monkeypatch.setattr(cmd_write, '_main', lambda args: seen.append(
            (gate.EXTRACT_THINK, cmd_write.gate_pending_command())))
        monkeypatch.setattr(cmd_revise, '_main', lambda argv: seen.append(
            (gate.EXTRACT_THINK, cmd_revise._pending_command())))
        cmd_write.main(['--no-extract-thinking', '--open', SCENE])
        cmd_write.main([SCENE])
        cmd_revise.main(['--no-extract-thinking'])
        cmd_revise.main([])
        assert seen == [
            (False, 'storyforge check --pending --open --no-extract-thinking'),
            (True, 'storyforge check --pending'),
            (False, 'storyforge check --pending --no-extract-thinking'),
            (True, 'storyforge check --pending')]
        assert gate.EXTRACT_THINK is True

    @pytest.mark.parametrize('flag', ['--extract-thinking', '--no-extract-thinking'])
    def test_accept_and_blocking_take_no_flag(self, project_dir, monkeypatch, capsys, flag):
        from storyforge import cmd_check
        monkeypatch.chdir(project_dir)
        monkeypatch.setattr(cmd_check, 'detect_project_root', lambda: project_dir)
        for argv in (['--accept', SCENE, flag], ['--blocking', flag]):
            with pytest.raises(SystemExit) as e:
                cmd_check.main(argv)
            assert e.value.code == 1
        out = capsys.readouterr().out
        assert '--accept takes its own scene list' in out
        assert f'--blocking makes no extraction call; {flag}' in out

    @pytest.mark.parametrize('flag', ['--extract-thinking', '--no-extract-thinking'])
    @pytest.mark.parametrize('coaching', ['coach', 'strict'])
    def test_write_refuses_it_below_full_coaching(self, project_dir, monkeypatch, capsys,
                                                 flag, coaching):
        """CR-1 (#771's review): coach and strict aren't gated."""
        from storyforge import cmd_write
        monkeypatch.chdir(project_dir)
        monkeypatch.setattr(cmd_write, 'detect_project_root', lambda: project_dir)
        monkeypatch.setattr(gate, 'EXTRACT_THINK', True)
        with pytest.raises(SystemExit) as e:
            cmd_write.main([flag, '--dry-run', '--coaching', coaching, '--scenes', SCENE])
        assert e.value.code == 1
        assert f'ERROR: {flag} sets the gate\'s extraction' in capsys.readouterr().out
        assert gate.EXTRACT_THINK is True


class TestCarryFactsAcrossFixRounds:
    """#736: every fix round re-ran extraction and persistence, a re-roll of
    about a quarter of the facts though a fix changes about 18 words. The
    re-check after a fix carries the run before's replies when the fix left
    every fact's quote (and the words beside it) alone, and, when it put
    words in, the scene has no state fact (#736's review CR-1); otherwise
    the whole scene is read again."""

    BLANK = 'Blank parchment. Not even a contour line.'
    END = 'She returned to the new map. Nothing.'
    MOVED = 'She went back to the new map. Nothing.'
    CUT = 'She returned to the map. Nothing.'   # words taken out only

    def _finding(self, code='TIM'):
        return {'kind': 'contradiction', 'code': code, 'scene_quote': self.END,
                'established_scene': 'act1-sc01', 'fact_id': '', 'explanation': 'why',
                'established_quote': 'Dorren Hayle pressed the brass calipers against the '
                                     'vellum'}

    def _run(self, project_dir, tmp_path, edit, extractions, drop=(), code='TIM'):
        """Gate and fix act1-sc02: the first check finds `END`, the fix makes
        `edit` (find, replace); each extraction returns the next of
        `extractions`; persistence drops the statements in `drop`. Returns
        (the GatedScene, the calls in order)."""
        extractions = iter(extractions)
        calls = []

        def fake(path, body, **k):
            prompt = _prompt_text(body['messages'][0]['content'])
            if _is_persistence(body):
                calls.append('persistence')
                return _persistence_reply(body, drop)
            if 'tools' in body:
                calls.append('check')
                return _text({'findings': [self._finding(code)] if self.END in prompt else [],
                              'kept': []})
            if 'edits' in json.dumps(body.get('output_config', {})):
                calls.append('fix')
                return _text({'edits': [{'problem': 1, 'find': edit[0], 'replace': edit[1]}]})
            calls.append('extract')
            return _text({'commitments': next(extractions)})
        prose = open(os.path.join(project_dir, 'scenes', f'{SCENE}.md')).read()
        with patch('storyforge.api._api_request', side_effect=fake):
            out = gate.gate_and_fix(project_dir, SCENE, command='draft', prose=prose,
                                    log_dir=str(tmp_path / 'logs'), extract_model='m',
                                    check_model='m')
        return out, calls

    BLANK_FACT = 'The map is blank where the village was'

    def _facts(self, mutable='fixed'):
        return [_commitment(), _commitment(statement=self.BLANK_FACT, quote=self.BLANK,
                                           mutable=mutable)]

    def _committed(self, project_dir):
        return sorted(r['quote'] for r in ledger.load(project_dir)
                      if r['scene_id'] == SCENE and ledger.is_commitment(r)
                      and r['status'] == 'binding')

    def test_a_fix_away_from_every_quote_makes_no_extraction_or_persistence_call(
            self, project_dir, tmp_path):
        out, calls = self._run(project_dir, tmp_path, (self.END, self.MOVED),
                               [self._facts()])
        assert out.fixed and out.result.passed, gate.report_lines(out.result)
        assert calls == ['extract', 'persistence', 'check', 'fix', 'check']
        assert out.result.extract_note.startswith('extraction carried from the prose before '
                                                  'the fix')
        assert self._committed(project_dir) == sorted([HERE, self.BLANK])
        # the re-check's log folder has no extraction or persistence log
        recheck = os.path.join(out.log_dir, 'recheck')
        assert not [n for n in os.listdir(recheck) if n.startswith(('gate-extract',
                                                                    'gate-persistence'))]
        # T-7 (#736's review): a carried run keeps the prose the model read,
        # so the next round is measured against it
        prose = open(os.path.join(project_dir, 'scenes', f'{SCENE}.md')).read()
        assert out.result._extracted.prose == prose and out.first._extracted.prose == prose

    def test_a_fact_whose_quote_the_fix_removed_does_not_survive(self, project_dir, tmp_path):
        out, calls = self._run(project_dir, tmp_path,
                               (f'{self.BLANK}', 'Nothing but parchment.'),
                               [self._facts(), [_commitment()]])
        # (the finding stands, so later rounds follow, each carrying the facts read here)
        assert calls[:7] == ['extract', 'persistence', 'check', 'fix',
                             'extract', 'persistence', 'check']
        assert out.first.extract_note == ''
        assert out.result.extract_note.startswith(
            'extracted again: the fix changed words or punctuation in or beside the quote of '
            '1 fact(s) ("Blank')
        assert [r['quote'] for r in out.result.proposed] == [HERE]

    def test_words_put_in_beside_a_quote_read_the_scene_again(self, project_dir, tmp_path):
        """A word diff can't tell an edit beside a quote from one to it
        ("not" put in before it), so near counts as touched."""
        out, calls = self._run(project_dir, tmp_path,
                               (self.BLANK, f'{self.BLANK} Someone had scraped it.'),
                               [self._facts(), self._facts()])
        assert calls.count('extract') == 2 and calls.count('persistence') == 2

    def test_a_fact_persistence_dropped_counts(self, project_dir, tmp_path):
        """T-6 (#736's review): a dropped fact's quote is checked too: the fix
        may have made it last."""
        out, calls = self._run(project_dir, tmp_path,
                               (self.BLANK, 'Blank parchment. Not even a line.'),
                               [self._facts(), self._facts()], drop=(self.BLANK_FACT,))
        assert out.first.dropped and calls.count('extract') == 2
        assert 'quote of 1 fact(s) ("Blank' in out.result.extract_note

    def test_words_put_in_anywhere_read_a_scene_with_a_state_again(self, project_dir,
                                                                    tmp_path):
        """CR-1 (#736's review): words far from a state's quote can end it
        ("Mara handed Tom the key"), so a fix that puts words in doesn't
        carry a scene with a state fact."""
        out, calls = self._run(project_dir, tmp_path, (self.END, self.MOVED),
                               [self._facts('state'), self._facts('state')])
        assert out.result.passed and calls.count('extract') == 2
        assert out.result.extract_note.startswith(
            'extracted again: the fix put words in, which can end or change a state: the '
            'state of 1 fact(s) ("Blank')

    def test_words_only_taken_out_carry_a_state(self, project_dir, tmp_path):
        out, calls = self._run(project_dir, tmp_path, (self.END, self.CUT),
                               [self._facts('state')])
        assert out.result.passed and calls.count('extract') == 1

    def test_a_fix_for_a_state_finding_that_puts_words_in_reads_again(self, project_dir,
                                                                      tmp_path):
        """CR-1: a fix for a possession, life, injury or knowledge finding
        writes a change of state, though no fact read is a state."""
        out, calls = self._run(project_dir, tmp_path, (self.END, self.MOVED),
                               [self._facts(), self._facts()], code='PHY')
        assert calls.count('extract') == 2
        assert out.result.extract_note == ('extracted again: the fix put words in for a state '
                                           'finding (PHY), which can change a state')

    def test_a_run_with_extraction_problems_is_not_carried(self, project_dir, tmp_path):
        """A misquote (the extractor's slip) is read again by the fix's
        re-check, as before (#734), and the log says why (SF-1)."""
        out, calls = self._run(project_dir, tmp_path, (self.END, self.MOVED),
                               [self._facts() + [_commitment(statement='x',
                                                             quote='words not in the scene')],
                                self._facts()])
        assert out.result.passed, gate.report_lines(out.result)
        assert calls.count('extract') == 2
        assert out.result.extract_note.startswith(
            'extracted again: the run before the fix had extraction problems (quote: ')

    def test_round_one_with_nothing_to_fix_reads_the_scene_again(self, monkeypatch, tmp_path):
        """A re-gate of the same prose (nothing for the fix) is there to
        read the facts again: it is never carried."""
        bad = gate.GateResult(SCENE, check=checker.CheckResult(SCENE))
        bad.problems = {'quote': [f'{SCENE}--x']}
        kwargs = []

        def run(*a, **k):
            kwargs.append(k)
            return bad
        monkeypatch.setattr(gate, 'gate_scene', run)
        monkeypatch.setattr(gate, 'fix_scene', lambda sid, prose, result, **k: prose)
        monkeypatch.setattr(gate, '_brief_phrases', lambda *a: [])
        gate.gate_and_fix('p', SCENE, command='draft', prose='x', log_dir=str(tmp_path))
        assert len(kwargs) >= 2 and kwargs[1]['carry'] is None

    def test_a_partial_fix_carries_the_run_before(self, monkeypatch, tmp_path):
        """T-5 (#736's review): the partial fix's run gets the run before the
        fix to carry."""
        from storyforge.checker import Finding
        before_run = gate.GateResult(SCENE, check=checker.CheckResult(SCENE))
        after_run = gate.GateResult(SCENE, check=checker.CheckResult(SCENE))
        passed = gate.GateResult(SCENE, check=checker.CheckResult(SCENE))
        kwargs = []
        monkeypatch.setattr(gate, '_introduced', lambda *a: [
            Finding('contradiction', 'TIM', 'b', 'act1-sc01', 'e', '', 'why')])
        monkeypatch.setattr(gate, '_bad_edits', lambda *a: [1])
        monkeypatch.setattr(gate, 'gate_scene', lambda *a, **k: kwargs.append(k) or passed)
        edits = [{'find': 'a', 'replace': 'A'}, {'find': 'b', 'replace': 'B'}]
        part = gate._partial_fix('p', SCENE, 'draft', 'a b', before_run, after_run,
                                 gate._diff('a b', 'A B'), edits, log_dir=str(tmp_path),
                                 extract_model='m', check_model='m', before=None)
        assert part is not None and kwargs[0]['carry'] is before_run


class TestCarryReason:
    """#736: `_carry_reason`, by code."""

    PROSE = 'One two three four five six seven eight nine ten eleven twelve thirteen.'

    def _carry(self, quote, context='c', model='m', mutable='fixed', prose=None, codes=()):
        return gate._Extracted(prose or self.PROSE, context, model,
                               [{'quote': quote, 'mutable': mutable}], [], [],
                               state_codes=frozenset(codes))

    def _reason(self, quote, old, new, **kw):
        return gate._carry_reason(self._carry(quote, **kw), self.PROSE.replace(old, new),
                                  'c', 'm')

    def test_untouched_far_away_carries(self):
        assert self._reason('one two three', 'twelve', 'TWELVE-ish') == ''

    @pytest.mark.parametrize('quote,old,carries', [
        # T-4 (#736's review): 3 unchanged words between a change and the
        # quote touch it, 4 don't; after the quote and before it
        ('one two three', 'seven', False), ('one two three', 'eight', True),
        ('eight nine', 'four', False), ('eight nine', 'three', True)])
    def test_the_near_window_is_four_words(self, quote, old, carries):
        assert (self._reason(quote, old, old + 'x') == '') is carries

    def test_a_quote_no_longer_in_the_prose_does_not(self):
        assert 'changed words or punctuation' in self._reason('one two three', 'two', 'deux')

    def test_a_punctuation_change_at_a_quote_does_not(self):
        """SF-3 (#736's review): "dead." made "dead?" passes a word diff."""
        prose = 'He was dead. The rest of the words here go on and on.'
        carry = self._carry('He was dead', prose=prose)
        assert 'punctuation' in gate._carry_reason(carry, prose.replace('dead.', 'dead?'),
                                                   'c', 'm')
        assert gate._carry_reason(carry, prose.replace('on and on', 'on, on'), 'c', 'm') == ''

    def test_a_blank_quote_has_its_own_reason(self):
        """SF-2 (#736's review): not "the fix changed" a quote it never had."""
        assert self._reason('', 'x', 'x') == '1 fact(s) read have no quote to check'

    def test_a_quote_never_in_the_prose_read_has_its_own_reason(self):
        assert self._reason('fourteen fifteen', 'x', 'x').startswith(
            'the prose read never had the quote of 1 fact(s)')

    def test_another_context_or_model_does_not(self):
        carry = self._carry('one two three')
        assert 'changed since it was read' in gate._carry_reason(carry, self.PROSE, 'd', 'm')
        assert 'model differs' in gate._carry_reason(carry, self.PROSE, 'c', 'n')

    def test_another_thinking_setting_does_not(self, monkeypatch):
        """A request with another `EXTRACT_THINK` is another request (#743's
        flag: a run can set it)."""
        carry = self._carry('one two three')
        assert carry.think is True
        monkeypatch.setattr(gate, 'EXTRACT_THINK', True)
        assert gate._carry_reason(carry, self.PROSE, 'c', 'm') == ''
        with gate.forced_extract_think(False):
            assert 'thinking setting differs' in gate._carry_reason(carry, self.PROSE, 'c', 'm')

    def test_words_put_in_with_a_state_fact_do_not(self):
        """CR-1 (#736's review)."""
        assert 'can end or change a state' in self._reason(
            'one two three', 'twelve', 'twelve and more', mutable='state')
        assert self._reason('one two three', 'twelve ', '', mutable='state') == ''
        assert 'state finding (PHY)' in self._reason('one two three', 'twelve',
                                                     'twelve and more', codes=('PHY',))


def test_a_pinned_extraction_makes_no_extraction_call(project_dir, tmp_path):
    """#788: an eval's pinned extraction stands for the extraction and
    persistence calls; the rows are made from it as from a reply."""
    pin = gate.PinnedExtraction(found=[dict(_commitment(), ends=[])],
                                kept=[dict(_commitment(), ends=[])], dropped=[])
    asked = []

    def fake(path, body, **k):
        if 'tools' in body:
            return _text({'findings': [], 'kept': []})
        asked.append(body)
        return _text({'commitments': []})
    with patch('storyforge.api._api_request', side_effect=fake):
        result = gate_scene(project_dir, SCENE, command='draft', log_dir=str(tmp_path / 'l'),
                            extract_model='m', check_model='m', pinned=pin)
    assert asked == [] and result.passed
    assert [r['quote'] for r in result.proposed] == [HERE]
    assert 'pinned by the eval' in result.extract_note
    assert gate.pinned_extraction(result) == pin
    assert gate.PinnedExtraction.from_json(pin.to_json()) == pin


def test_extraction_prompt_is_the_request_the_gate_sends(project_dir, tmp_path):
    """#788: the extraction-typing eval builds its prompt with
    `gate.extraction_prompt`; it must be the gate's own request."""
    prose = open(os.path.join(project_dir, 'scenes', f'{SCENE}.md')).read()
    sent = []

    def fake(path, body, **k):
        if 'tools' in body:
            return _text({'findings': [], 'kept': []})
        sent.append(_prompt_text(body['messages'][0]['content']))
        return _text({'commitments': [_commitment()]})
    want = gate.extraction_prompt(project_dir, SCENE, prose)
    with patch('storyforge.api._api_request', side_effect=_with_persistence(fake)):
        gate_scene(project_dir, SCENE, command='draft', prose=prose,
                   log_dir=str(tmp_path / 'l'), extract_model='m', check_model='m')
    assert sent[0] == want


def test_a_pin_wins_over_a_carry(project_dir, tmp_path):
    """#790's review T-7: an eval's pin is the reading; nothing is called."""
    carried = _gate(project_dir, tmp_path, [_commitment()], findings=[_contradiction()])
    pin = gate.PinnedExtraction(found=[], kept=[], dropped=[])
    asked = []

    def fake(path, body, **k):
        if 'tools' in body:
            return _text({'findings': [], 'kept': []})
        asked.append(body)
        return _text({'commitments': [_commitment()]})
    with patch('storyforge.api._api_request', side_effect=fake):
        result = gate_scene(project_dir, SCENE, command='draft', log_dir=str(tmp_path / 'p'),
                            extract_model='m', check_model='m', carry=carried, pinned=pin)
    assert asked == [] and result.proposed == []
    assert 'pinned by the eval' in result.extract_note
