"""#794: E8's re-record (#791), `governor-014`: the redraft wrote "A father
who did what needed doing." of Haddon, whose wife is Lenna; the open checker
missed it, the scene passed, and extraction committed "Haddon has a daughter
named Lenna, for whom he does his job." (its recorded statement) as binding,
so later scenes would be checked against the error.

Now a new fact stating a kinship that a binding fact gives otherwise is
recorded as disputed (status `pending`, not in force), and the report names
the fact it disagrees with. The fixture's names stand in for governor's."""

import os

from storyforge import gate, kinship, ledger

from test_gate import SCENE, HERE, _commitment, _gate, _pure_prose_scenes  # noqa: F401 (autouse)

#: governor-014's recorded statement, word for word
DAUGHTER = 'Haddon has a daughter named Lenna, for whom he does his job.'


def _registry(project_dir, statement="Lenna is Haddon's wife.", **over):
    with open(os.path.join(project_dir, 'reference', 'characters.csv'), 'a',
              encoding='utf-8') as f:
        f.write('haddon-breck|Haddon Breck|Haddon;H. Breck|supporting|\n'
                'lenna|Lenna|Lenna|minor|\n')
    rows = ledger.load(project_dir)
    rows.append(dict({c: '' for c in ledger.COLUMNS}, **dict(
        dict(id='lenna-wife', type='relationship', subject='haddon-breck',
             statement=statement, origin='bible', status='binding', mutable='fixed'),
        **over)))
    ledger.save(project_dir, rows, command='test')


def _relationship(statement=DAUGHTER):
    return _commitment(type='relationship', subject='haddon-breck', statement=statement)


def _mine(project_dir):
    return [r for r in ledger.load(project_dir)
            if r['scene_id'] == SCENE and ledger.is_commitment(r)]


class TestGovernor014:
    def test_the_daughter_fact_is_disputed_not_binding(self, project_dir, tmp_path):
        _registry(project_dir)
        result = _gate(project_dir, tmp_path, [_commitment(), _relationship()])
        assert result.passed and result.committed
        rows = {r['statement']: r for r in _mine(project_dir)}
        assert rows[DAUGHTER]['status'] == 'pending'
        assert rows[DAUGHTER]['reviewed'] == gate.held_stamp([gate.KIN_KEY + 'lenna-wife'])
        assert gate.is_held(rows[DAUGHTER])
        # the scene's other fact commits as before
        assert rows["Tarren's Hollow had 412 people"]['status'] == 'binding'
        assert [st for st, _ in result.kin_disputed] == [DAUGHTER]

    def test_the_report_names_the_ledgers_relation(self, project_dir, tmp_path):
        _registry(project_dir)
        result = _gate(project_dir, tmp_path, [_relationship()])
        note = [line for line in gate.report_lines(result) if 'kinship' in line]
        assert len(note) == 1 and note[0].startswith('NOTE (recorded as disputed')
        assert DAUGHTER in note[0]
        assert "lenna-wife: \"Lenna is Haddon's wife.\"" in note[0]
        # #794's review CR-4: the statement's own words and names
        assert ('"Haddon has a daughter named Lenna" makes Lenna Haddon\'s daughter'
                in note[0])
        assert note == [line for line in gate.applied_lines(result) if 'kinship' in line]
        assert gate.blocking_lines(gate.report_lines(result)) == []

    def test_the_disputed_fact_is_listed_with_the_held_facts(self, project_dir, tmp_path):
        _registry(project_dir)
        _gate(project_dir, tmp_path, [_relationship()])
        assert gate.held_facts(project_dir) == {SCENE: [DAUGHTER]}

    def test_fixing_the_registry_brings_it_into_force_on_a_re_gate(self, project_dir, tmp_path):
        _registry(project_dir)
        _gate(project_dir, tmp_path, [_relationship()])
        rows = ledger.load(project_dir)
        next(r for r in rows if r['id'] == 'lenna-wife')['statement'] = \
            "Lenna is Haddon's daughter."
        ledger.save(project_dir, rows, command='test')
        result = _gate(project_dir, tmp_path, [_relationship()])
        assert result.committed and result.kin_disputed == []
        mine = [r for r in _mine(project_dir) if r['statement'] == DAUGHTER]
        assert [(r['status'], r['reviewed']) for r in mine] == [('binding', '')]

    def test_an_earlier_scenes_commitment_counts_as_the_ledgers_relation(
            self, project_dir, tmp_path):
        _registry(project_dir, scene_id='act1-sc01', introduced_by='draft',
                  origin='prose', quote='x')
        result = _gate(project_dir, tmp_path, [_relationship()])
        assert [st for st, _ in result.kin_disputed] == [DAUGHTER]


class TestNotDisputed:
    def test_the_same_relation_said_the_other_way_round(self, project_dir, tmp_path):
        _registry(project_dir)
        result = _gate(project_dir, tmp_path, [_relationship("Haddon is Lenna's husband.")])
        assert result.committed and result.kin_disputed == []
        assert {r['status'] for r in _mine(project_dir)} == {'binding'}

    def test_a_kinship_the_ledger_has_none_for(self, project_dir, tmp_path):
        """governor-014's own tree: no fact gives Haddon and Lenna a relation,
        so there is nothing to compare (the history entry says so)."""
        _registry(project_dir, statement='Haddon works the east galleries.')
        result = _gate(project_dir, tmp_path, [_relationship()])
        assert result.kin_disputed == [] and {r['status'] for r in _mine(project_dir)} == {
            'binding'}

    def test_a_relation_the_ledger_has_only_as_planned(self, project_dir, tmp_path):
        _registry(project_dir, status='planned')
        result = _gate(project_dir, tmp_path, [_relationship()])
        assert result.kin_disputed == []

    def test_a_knowledge_fact_is_what_someone_believes(self, project_dir, tmp_path):
        _registry(project_dir)
        result = _gate(project_dir, tmp_path, [_commitment(
            type='knowledge', statement='Tessa believes Haddon has a daughter named Lenna.')])
        assert result.kin_disputed == []


OTHER = 'She tapped the empty space on the map'
WIFE = "Lenna is Haddon's wife."


def _contradiction():
    return {'kind': 'contradiction', 'code': 'TIM', 'scene_quote': HERE,
            'established_scene': 'act1-sc01', 'fact_id': '', 'explanation': 'why',
            'established_quote': 'Dorren Hayle pressed the brass calipers against the vellum'}


class TestHeldForAFindingToo:
    """#794's review CR-2: a fact `_hold_back` recorded as disputed for a
    finding was never compared, so `check --accept` of the finding brought a
    kinship the ledger gives otherwise into force."""

    def test_accept_promotes_the_finding_only_fact_not_the_kin_one(self, project_dir, tmp_path):
        _registry(project_dir)
        result = _gate(project_dir, tmp_path,
                       [_commitment(), _relationship(), _commitment(
                           statement='The world has an edge', quote=OTHER)],
                       findings=[_contradiction()])
        assert not result.passed and gate.can_commit_provisionally(result) == ''
        gate.commit_provisional(project_dir, result, 'provisional: 1 problem')
        rows = {r['statement']: r for r in _mine(project_dir)}
        keys, _ = gate.held_parts(rows[DAUGHTER]['reviewed'])
        assert gate.KIN_KEY + 'lenna-wife' in keys and len(keys) == 2   # finding + kin
        assert gate.is_kin_held(rows[DAUGHTER])
        assert not gate.is_kin_held(rows["Tarren's Hollow had 412 people"])
        # the provisional listing names the kinship too
        assert 'stating a kinship the ledger gives otherwise' in \
            gate.pending(project_dir)[SCENE]['reason']
        promoted = []
        gate.accept_blocked(project_dir, SCENE, promoted=promoted)
        rows = {r['statement']: r for r in _mine(project_dir)}
        assert rows["Tarren's Hollow had 412 people"]['status'] == 'binding'
        assert rows[DAUGHTER]['status'] == 'pending' and gate.is_kin_held(rows[DAUGHTER])
        assert promoted == [rows["Tarren's Hollow had 412 people"]['id']]
        assert gate.held_facts(project_dir, kin=True) == {SCENE: [DAUGHTER]}
        assert gate.held_facts(project_dir, kin=False) == {}


class TestTwoFactsOfTheScene:
    def test_two_facts_that_disagree_are_both_held(self, project_dir, tmp_path):
        """#794's review SF-4: the scene's own facts are compared too."""
        _registry(project_dir, statement='Haddon works the east galleries.')
        wife = _relationship(WIFE)
        result = _gate(project_dir, tmp_path, [_relationship(), wife])
        rows = {r['statement']: r for r in _mine(project_dir)}
        assert rows[DAUGHTER]['status'] == rows[WIFE]['status'] == 'pending'
        assert ledger.kin_held_ids(rows[DAUGHTER]) == [rows[WIFE]['id']]
        assert ledger.kin_held_ids(rows[WIFE]) == [rows[DAUGHTER]['id']]
        assert sorted(st for st, _ in result.kin_disputed) == sorted([DAUGHTER, WIFE])

    def test_two_facts_that_agree_commit(self, project_dir, tmp_path):
        _registry(project_dir, statement='Haddon works the east galleries.')
        result = _gate(project_dir, tmp_path,
                       [_relationship(WIFE), _relationship("Haddon is Lenna's husband.")])
        assert result.kin_disputed == [] and {r['status'] for r in _mine(project_dir)} == {
            'binding'}


class TestKinshipNotes:
    def test_a_ledger_that_disagrees_with_itself_is_said(self, project_dir, tmp_path):
        """#794's review SF-3: a ledger already holding governor-014's error."""
        _registry(project_dir)
        rows = ledger.load(project_dir)
        rows.append(dict(next(r for r in rows if r['id'] == 'lenna-wife'), id='lenna-daughter',
                         statement=DAUGHTER))
        ledger.save(project_dir, rows, command='test')
        result = _gate(project_dir, tmp_path, [_relationship(WIFE)])
        assert [st for st, _ in result.kin_disputed] == [WIFE]
        note = [line for line in gate.report_lines(result) if line.startswith('NOTE (kinship)')]
        assert len(note) == 1 and "can't both hold: lenna-wife" in note[0]
        assert 'lenna-daughter' in note[0]

    def test_no_people_in_the_registries_is_said(self, project_dir, tmp_path):
        """#794's review SF-5: silence would read as compared and clean."""
        os.remove(os.path.join(project_dir, 'reference', 'characters.csv'))
        os.remove(os.path.join(project_dir, 'reference', 'locations.csv'))
        result = _gate(project_dir, tmp_path, [_relationship()])
        assert result.committed and result.kin_disputed == []
        assert any(line.startswith('NOTE (kinship)') and 'name no one' in line
                   for line in gate.report_lines(result))

    def test_a_shared_name_is_said(self, project_dir, tmp_path):
        _registry(project_dir)
        with open(os.path.join(project_dir, 'reference', 'characters.csv'), 'a',
                  encoding='utf-8') as f:
            f.write('lenna-two|Lenna Vey|Lenna|minor|\n')
        result = _gate(project_dir, tmp_path, [_relationship()])
        assert result.kin_disputed == []
        assert any(line.startswith('NOTE (kinship)') and 'several people share' in line
                   and 'Haddon has a daughter named Lenna' in line
                   for line in gate.report_lines(result))

    def test_no_note_when_nothing_states_a_kinship(self, project_dir, tmp_path):
        _registry(project_dir)
        result = _gate(project_dir, tmp_path, [_commitment()])
        assert not any('kinship' in line for line in gate.report_lines(result))


class TestRegate:
    TEMPLE_PARA = 'Roads, wells, the little'

    def test_a_kept_fact_is_held_and_not_reported_kept(self, project_dir, tmp_path):
        """T-1, #794's review TD-3: a book gated before the check: its fact
        from an unchanged paragraph is kept as it was (`steady`) until the
        kinship check holds it; then it is neither steady nor kept."""
        import subprocess
        subprocess.run(['git', 'init', '-q', project_dir], check=True)
        _registry(project_dir, statement='Haddon works the east galleries.')
        _gate(project_dir, tmp_path, [_relationship()])
        before = next(r for r in _mine(project_dir) if r['statement'] == DAUGHTER)
        assert before['status'] == 'binding'
        rows = ledger.load(project_dir)
        next(r for r in rows if r['id'] == 'lenna-wife')['statement'] = WIFE
        ledger.save(project_dir, rows, command='test')
        path = os.path.join(project_dir, 'scenes', f'{SCENE}.md')
        text = open(path, encoding='utf-8').read()
        with open(path, 'w', encoding='utf-8') as f:
            f.write(text.replace(self.TEMPLE_PARA, 'Roads and wells, the little'))
        result = _gate(project_dir, tmp_path, [_relationship()], command='redraft')
        assert result.committed and result.steady == [] and result.kept_stating == []
        assert [st for st, _ in result.kin_disputed] == [DAUGHTER]
        after = next(r for r in _mine(project_dir) if r['statement'] == DAUGHTER)
        assert (after['id'], after['status']) == (before['id'], 'pending')
        assert before['id'] in result.changed   # out of force: a change
        assert not any(line.startswith('NOTE (kept as it was')
                       for line in gate.report_lines(result))

    def test_an_unchanged_conflict_stays_held_with_its_id(self, project_dir, tmp_path):
        """T-2: a re-gate with the conflict as it was."""
        _registry(project_dir)
        _gate(project_dir, tmp_path, [_relationship()])
        first = next(r for r in _mine(project_dir) if r['statement'] == DAUGHTER)
        result = _gate(project_dir, tmp_path, [_relationship()])
        again = [r for r in _mine(project_dir) if r['statement'] == DAUGHTER]
        assert [(r['id'], r['status'], r['reviewed']) for r in again] == [
            (first['id'], 'pending', first['reviewed'])]
        assert [st for st, _ in result.kin_disputed] == [DAUGHTER]

    def test_one_statement_two_kinships_name_the_fact_once(self, project_dir, tmp_path):
        """T-4: the stamp names each fact once."""
        _registry(project_dir)
        both = "Haddon has a daughter named Lenna, and Lenna is Haddon's sister."
        _gate(project_dir, tmp_path, [_relationship(both)])
        row = next(r for r in _mine(project_dir) if r['statement'] == both)
        assert row['reviewed'] == gate.held_stamp([gate.KIN_KEY + 'lenna-wife'])


class TestItStaysListed:
    """#794's review SF-1/TD-2: a passing commit left no lasting trace of a
    kinship-held fact."""

    def test_a_pass_lists_the_scene_kin_held(self, project_dir, tmp_path):
        _registry(project_dir)
        result = _gate(project_dir, tmp_path, [_relationship()])
        assert result.passed and result.committed
        row = gate.pending(project_dir)[SCENE]
        assert row['command'] == gate.KIN_HELD
        assert 'lenna-wife' in row['reason'] and f'storyforge check {SCENE}' in row['reason']

    def test_fixing_the_fact_and_checking_again_takes_it_off(self, project_dir, tmp_path):
        _registry(project_dir)
        _gate(project_dir, tmp_path, [_relationship()])
        rows = ledger.load(project_dir)
        next(r for r in rows if r['id'] == 'lenna-wife')['statement'] = DAUGHTER
        ledger.save(project_dir, rows, command='test')
        _gate(project_dir, tmp_path, [_relationship()])
        assert SCENE not in gate.pending(project_dir)

    def test_mark_recheck_makes_it_a_full_recheck(self, project_dir, tmp_path):
        """#794's review RR-4: a kin-held scene is listed `RECHECK`, no
        `[changed: ...]` tag (a full gate reads its held facts again)."""
        _registry(project_dir)
        _gate(project_dir, tmp_path, [_relationship()])
        assert gate.mark_recheck(project_dir, SCENE, 're-check: x changed', ['x'])
        row = gate.pending(project_dir)[SCENE]
        assert row['command'] == gate.RECHECK and gate.changed_ids(row) is None

    def test_a_later_scene_changing_the_fact_lists_the_earlier_held_scene(
            self, project_dir, tmp_path):
        """#794's review RR-4: in any reading order (`dependents` looks only
        at later scenes)."""
        from unittest.mock import patch
        from test_gate import _text, _with_persistence
        later, edge = 'act2-sc01', 'The edge of the mapped world was not a line on the ground'
        _registry(project_dir, statement='Haddon works the east galleries.')

        def gate_later(commitments):
            def fake(path, body, **k):
                if 'tools' in body:
                    return _text({'findings': [], 'kept': []})
                return _text({'commitments': commitments})
            with patch('storyforge.api._api_request', side_effect=_with_persistence(fake)):
                return gate.gate_scene(project_dir, later, command='draft',
                                       log_dir=str(tmp_path / 'later'), extract_model='m',
                                       check_model='m')
        gate_later([_commitment(type='relationship', subject='haddon-breck', statement=WIFE,
                                quote=edge)])
        wife = next(r['id'] for r in ledger.load(project_dir) if r['statement'] == WIFE)
        _gate(project_dir, tmp_path, [_relationship()])
        assert gate.pending(project_dir)[SCENE]['command'] == gate.KIN_HELD
        result = gate_later([_commitment(statement='The road softens past the edge',
                                         quote=edge)])
        assert result.committed and result.kin_recheck == {SCENE: [wife]}
        assert gate.pending(project_dir)[SCENE]['command'] == gate.RECHECK

    def test_rejecting_the_fact_lists_the_held_scene(self, project_dir, tmp_path):
        """#794's review RR-4: `audit --mark rejected` on the fact it
        disagrees with (a registry fact: no prose to revise)."""
        from storyforge import cmd_audit
        _registry(project_dir)
        _gate(project_dir, tmp_path, [_relationship()])
        found = cmd_audit._reject_recheck(project_dir, ledger.load(project_dir), ['lenna-wife'])
        assert SCENE in found['lenna-wife']['recheck']

    def test_the_snapshot_keeps_it(self, project_dir, tmp_path):
        """#794's review RR-2: its prose passed, so a contradiction already
        in it is still told as inherited."""
        _registry(project_dir)
        _gate(project_dir, tmp_path, [_relationship()])
        snap = gate.snapshot(project_dir)
        assert SCENE in snap.scenes and SCENE not in snap.left_out
        gate.mark_pending(project_dir, SCENE, 'advisor', 'did not pass')
        assert SCENE in gate.snapshot(project_dir).left_out

    def test_status_counts_it_apart_and_never_routes_to_the_check(self, project_dir, tmp_path):
        """#794's review RR-3: forge would pay to re-gate unchanged prose."""
        from storyforge import status
        before = status.build_status(project_dir)
        _registry(project_dir)
        _gate(project_dir, tmp_path, [_relationship()])
        after = status.build_status(project_dir)
        assert after['next']['stage'] == before['next']['stage'] != 'check'
        assert after['then'] == before['then']   # no check queued after drafting either
        details = [b['detail'] for b in after['blockers'] if b['source'] == 'gate']
        assert any(d.startswith('1 scene(s) passed with facts held as disputed') for d in details)
        assert any(d.startswith(f'{SCENE} ({gate.KIN_HELD}): fix the prose or the fact(s)')
                   for d in details)

    def test_validate_counts_it_apart(self, project_dir, tmp_path, capsys):
        from storyforge import cmd_validate  # noqa: F401 (the warning's wording)
        from storyforge.status import gate_waiting, split_kin_held
        _registry(project_dir)
        _gate(project_dir, tmp_path, [_relationship()])
        waiting, kin = split_kin_held(gate_waiting(project_dir))
        assert waiting == [] and [r['scene_id'] for r in kin] == [SCENE]

    def test_it_never_holds_back_a_later_scene(self, project_dir, tmp_path):
        """#794's review RR-1: the scene passed; the listing is a reminder.
        Neither write (with or without --keep-going) nor revise's narrow
        check waits on it."""
        from storyforge import cmd_write
        _registry(project_dir)
        _gate(project_dir, tmp_path, [_relationship()])
        later = 'act2-sc01'
        assert gate.pending(project_dir)[SCENE]['command'] == gate.KIN_HELD
        assert cmd_write._gate_blockers(project_dir, later) == []
        assert cmd_write._gate_blockers(project_dir, later, keep_going=True) == []
        assert cmd_write._gate_blockers(project_dir, later, narrow=True) == []
        assert SCENE not in cmd_write.GateBlockers(project_dir, narrow=True).waiting


class TestSettleFailure:
    def test_the_warning_says_to_list_it_kin_held(self, project_dir, tmp_path, monkeypatch):
        """#794's review RR-5: not just "remove its row"."""
        from storyforge import common
        said = []
        monkeypatch.setattr(common, 'log', lambda m, *a, **k: said.append(m))

        def fail(project_dir, scene_id):
            raise gate.GateError('pending list unwritable')
        monkeypatch.setattr(gate, 'settle_pending', fail)
        _registry(project_dir)
        result = _gate(project_dir, tmp_path, [_relationship()])
        assert result.committed
        warning = [m for m in said if 'could not be updated' in m]
        assert len(warning) == 1 and gate.KIN_HELD in warning[0]
        assert f'storyforge check {SCENE}' in warning[0]
        assert gate.settle_by_hand(SCENE) in warning[0]


class TestMessages:
    def test_audit_mark_names_the_kinship_remedy(self, project_dir, tmp_path):
        """#794's review CR-3: not "accept the finding"."""
        from storyforge import audit
        _registry(project_dir)
        _gate(project_dir, tmp_path, [_relationship()])
        rows = ledger.load(project_dir)
        held = next(r for r in rows if r['statement'] == DAUGHTER)
        try:
            audit.mark(rows, [held['id']], 'seen')
        except ValueError as e:
            said = str(e)
        else:
            raise AssertionError('marked a kinship-held fact')
        assert 'kinship' in said and 'lenna-wife' in said and f'storyforge check {SCENE}' in said
        assert '--accept' not in said


def _reader(**names):
    return kinship.Reader(ledger.name_index({ledger._norm(k): {ledger._norm(n) for n in v}
                                             for k, v in names.items()}))


READER = _reader(**{'haddon-breck': ['Haddon Breck', 'Haddon'], 'lenna': ['Lenna'],
                    'mira': ['Mira'], 'ajax-a': ['Ajax'], 'ajax-b': ['Ajax']})


class TestReadingKinship:
    def test_the_shapes_read(self):
        for statement, word in [(DAUGHTER, 'daughter'),
                                ("Lenna is Haddon's wife.", 'wife'),
                                ("Haddon's wife, Lenna, sleeps above the chamber.", 'wife'),
                                ("Haddon's late wife Lenna", 'wife'),
                                ('Lenna is the wife of Haddon Breck.', 'wife'),
                                ("Lenna, Haddon's eldest daughter, keeps the books.",
                                 'daughter')]:
            assert [k[:3] for k in READER.kinships(statement)] == [
                ('lenna', 'haddon breck', word)], statement

    def test_what_is_not_read(self):
        for statement in ["Haddon's step-daughter Lenna", "Lenna is Haddon's mother-in-law",
                          "Lenna is Haddon's half-sister", 'Haddon has two daughters',
                          'His daughter Lenna sleeps above', "Ajax's brother is Lenna",
                          "Lenna is Lenna's sister", "Haddon's father died in the coupling",
                          # #794's review CR-1: possessive chains and "of"
                          "Haddon's wife is Lenna's mother", "Lenna is Haddon's son's tutor",
                          "Lenna is the wife of Haddon's brother",
                          "The mother of Lenna is Haddon's wife",
                          "Mira told Lenna Haddon's daughter was alive",
                          "Haddon has a daughter named Lenna's cousin",
                          "Mira's Lenna is Haddon's wife"]:
            assert READER.kinships(statement) == [], statement

    def test_a_chain_still_reads_the_kinship_it_does_state(self):
        """#794's review CR-1: a possessive chain after the kinship leaves
        the kinship itself read."""
        assert [k[:3] for k in READER.kinships("Mira, Lenna's daughter, is Haddon's ward")] == [
            ('mira', 'lenna', 'daughter')]

    def test_why_quotes_the_statement_and_its_names(self):
        """#794's review CR-4: the statement's words and names, as written."""
        established = [{'id': 'w', 'type': 'relationship', 'status': 'binding',
                        'statement': "Lenna is Haddon's wife."}]
        found = kinship.conflicts({'type': 'relationship',
                                   'statement': 'HADDON BRECK has a daughter named Lenna.'},
                                  established, READER)
        assert found[0].why() == ('"HADDON BRECK has a daughter named Lenna" makes Lenna '
                                  'HADDON BRECK\'s daughter; w: "Lenna is Haddon\'s wife." gives '
                                  'them another relation')

    def test_a_ledger_that_disagrees_with_itself_is_split(self):
        """#794's review SF-3: a ledger already holding governor-014's error
        beside the wife agrees with neither: the new fact is held, and the
        split names both."""
        established = [{'id': 'w', 'type': 'relationship', 'status': 'binding',
                        'statement': "Lenna is Haddon's wife."},
                       {'id': 'd', 'type': 'relationship', 'status': 'binding',
                        'statement': DAUGHTER}]
        found = kinship.conflicts({'type': 'relationship', 'statement': "Lenna is Haddon's wife"},
                                  established, READER)
        assert [r['id'] for r in found[0].against] == ['d']
        assert [(a['id'], b['id']) for a, b in found[0].split] == [('w', 'd')]

    def test_a_cousin_who_is_a_wife(self):
        established = [{'id': 'w', 'type': 'relationship', 'status': 'binding',
                        'statement': "Lenna is Haddon's wife."}]
        assert kinship.conflicts({'type': 'trait', 'statement': "Lenna is Haddon's cousin."},
                                 established, READER) == []

    def test_relations(self):
        wife = READER.kinships("Lenna is Haddon's wife.")[0]
        assert wife.relation('haddon breck', 'lenna') == ('spouse', '')
        daughter = READER.kinships(DAUGHTER)[0]
        assert daughter.relation('lenna', 'haddon breck') == ('parent', 'child')
        assert daughter.relation('haddon breck', 'lenna') == ('parent', 'parent')
        assert daughter.relation('mira', 'lenna') is None

    def test_conflicts(self):
        established = [{'id': 'w', 'type': 'relationship', 'status': 'binding',
                        'statement': "Lenna is Haddon's wife."}]

        def kin(statement):
            return kinship.conflicts({'type': 'relationship', 'statement': statement},
                                     established, READER)
        assert [c.kinship.word for c in kin(DAUGHTER)] == ['daughter']
        assert kin("Haddon is Lenna's husband.") == []
        assert kin("Lenna is Haddon's widow.") == []
        # gender is not compared: the same relation
        assert kin("Mira is Haddon's son.") == []
        assert [c.kinship.word for c in kin("Lenna is Haddon's sister.")] == ['sister']

    def test_a_pair_with_two_relations_in_the_ledger_agrees_with_either(self):
        established = [{'id': 'w', 'type': 'relationship', 'status': 'binding',
                        'statement': "Lenna is Haddon's wife."},
                       {'id': 'c', 'type': 'trait', 'status': 'binding',
                        'statement': "Lenna is Haddon's cousin."}]
        assert kinship.conflicts({'type': 'trait', 'statement': "Lenna is Haddon's cousin."},
                                 established, READER) == []

    def test_parent_and_child_the_wrong_way_round(self):
        established = [{'id': 'd', 'type': 'relationship', 'status': 'binding',
                        'statement': DAUGHTER}]
        found = kinship.conflicts({'type': 'relationship',
                                   'statement': "Lenna is Haddon's mother."},
                                  established, READER)
        assert [c.kinship.word for c in found] == ['mother']
