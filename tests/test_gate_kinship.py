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
