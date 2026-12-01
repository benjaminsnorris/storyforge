"""F-149 and F-150: a state the brief carries in and out unchanged is
continuity, not something the scene must put on the page again; and where
the brief has a character do what a carried state rules out, the brief
wins.

Drafting Quintus Book VIII restated Neoptolemus's honour-gifts (gold,
silver, handmaids, jars of wine) in 7 of 10 scenes, because every carried
state was a must-show item, and the checker held the scene to each as a
promise. Aeneas "has withdrawn from the fight" yet the brief has him kill
two men: the draft invented a left-handed throw to fit both."""

import os

from storyforge import checker, questions
from storyforge.elaborate import update_scene
from storyforge.prompts import build_scene_prompt_from_briefs

SCENE = 'act1-sc02'


def _carry(project_dir, state_in, state_out):
    update_scene(SCENE, os.path.join(project_dir, 'reference'),
                 {'physical_state_in': state_in, 'physical_state_out': state_out})


def _checklist(prompt):
    task = prompt[prompt.index('## Task'):]
    if 'Physical states checklist' not in task:
        return ''
    return task[task.index('Physical states checklist'):].split('**Prose rules')[0]


class TestDraftingPrompt:
    def test_a_carried_state_is_not_a_must_show_item(self, project_dir, plugin_dir):
        # archive-key-dorren enters and leaves the scene; exhaustion-tessa is new
        _carry(project_dir, 'archive-key-dorren', 'archive-key-dorren;exhaustion-tessa')
        prompt = build_scene_prompt_from_briefs(SCENE, project_dir, plugin_dir)
        checklist = _checklist(prompt)
        assert checklist.count('- [ ]') == 1
        assert 'even when it carries over' not in prompt
        # still in the prompt, as continuity
        states = prompt[prompt.index('## Active Physical States'):]
        assert states.count('- **') >= 1

    def test_a_carried_state_matches_by_id_in_any_case(self, project_dir, plugin_dir):
        _carry(project_dir, 'ARCHIVE-KEY-DORREN', 'archive-key-dorren')
        prompt = build_scene_prompt_from_briefs(SCENE, project_dir, plugin_dir)
        assert _checklist(prompt) == ''

    def test_a_state_in_words_carried_over_is_not_listed(self, project_dir, plugin_dir):
        _carry(project_dir, 'no sleep 36h', 'no sleep 36h;bruised ribs')
        checklist = _checklist(build_scene_prompt_from_briefs(SCENE, project_dir, plugin_dir))
        assert '- [ ] bruised ribs' in checklist and 'no sleep 36h' not in checklist

    def test_carried_states_are_kept_true_not_restated(self, project_dir, plugin_dir):
        _carry(project_dir, 'archive-key-dorren', 'archive-key-dorren')
        prompt = build_scene_prompt_from_briefs(SCENE, project_dir, plugin_dir)
        states = prompt[prompt.index('## Active Physical States'):]
        assert "Don't restate them for their own sake" in states

    def test_the_brief_wins_over_a_carried_state(self, project_dir, plugin_dir):
        """F-150."""
        _carry(project_dir, 'archive-key-dorren', 'archive-key-dorren')
        prompt = build_scene_prompt_from_briefs(SCENE, project_dir, plugin_dir)
        states = prompt[prompt.index('## Active Physical States'):]
        assert 'the brief wins' in states and "don't invent a way around it" in states
        assert 'unless the brief has them do it' in prompt


class TestChecker:
    def test_a_carried_state_holds_entering_and_is_not_a_promise(self, project_dir):
        _carry(project_dir, 'archive-key-dorren', 'archive-key-dorren;exhaustion-tessa')
        book = checker.Book.load(project_dir, SCENE)
        brief = checker._brief(book, project_dir, SCENE)
        entering, promises = brief.text.split("## The brief's promises")
        assert 'archive-key-dorren' in entering and 'archive-key-dorren' not in promises
        assert 'archive-key-dorren' not in brief.promised
        assert 'exhaustion-tessa' in brief.promised

    def test_a_state_the_brief_overrides_is_not_a_contradiction(self, project_dir):
        """F-150."""
        _carry(project_dir, 'archive-key-dorren', 'archive-key-dorren')
        book = checker.Book.load(project_dir, SCENE)
        brief = checker._brief(book, project_dir, SCENE)
        assert 'ended before the scene: that is not a contradiction' in brief.text

    def test_a_carried_state_in_words_is_not_a_promise(self, project_dir):
        _carry(project_dir, 'no sleep 36h', 'No sleep 36h;bruised ribs')
        book = checker.Book.load(project_dir, SCENE)
        brief = checker._brief(book, project_dir, SCENE)
        entering, promises = brief.text.split("## The brief's promises")
        assert 'no sleep 36h' in entering and 'sleep' not in promises
        assert 'bruised ribs' in promises

    def test_only_a_physical_state_is_excused(self, project_dir):
        """The F-150 note names physical states: knowledge the scene enters
        with is still never contradicted."""
        _carry(project_dir, 'archive-key-dorren', 'archive-key-dorren')
        book = checker.Book.load(project_dir, SCENE)
        brief = checker._brief(book, project_dir, SCENE)
        assert 'A physical state that the brief' in brief.text


def _know(project_dir, known_in, known_out):
    update_scene(SCENE, os.path.join(project_dir, 'reference'),
                 {'knowledge_in': known_in, 'knowledge_out': known_out})


class TestCarriedKnowledge:
    """`knowledge_out` is cumulative: a fact the brief also lists in
    `knowledge_in` was known entering the scene. As a promise it asked
    scenes to show their POV learning what they already knew (23 of 25
    advisories in an 18-scene Iliad run)."""

    @staticmethod
    def _load(project_dir):
        book = checker.Book.load(project_dir, SCENE)
        brief = checker._brief(book, project_dir, SCENE)
        entering, promises = brief.text.split("## The brief's promises")
        asked = questions.promises_for(
            brief, fields=questions.promised_fields(book.rows, brief.promised))
        return brief, entering, promises, asked

    def test_carried_knowledge_holds_entering_and_is_not_a_promise(self, project_dir):
        _know(project_dir, 'map-anomaly-exists', 'map-anomaly-exists;village-vanished')
        brief, entering, promises, asked = self._load(project_dir)
        assert 'map-anomaly-exists' in entering and 'map-anomaly-exists' not in promises
        assert 'map-anomaly-exists' not in brief.promised
        assert 'village-vanished' in brief.promised
        # the yes/no questions ask the same promises (PR #805's review T-1)
        ids = {p.fact_id for p in asked}
        assert 'map-anomaly-exists' not in ids and 'village-vanished' in ids

    def test_carried_knowledge_matches_by_alias(self, project_dir):
        _know(project_dir, 'anomaly in records', 'Map-Anomaly-Exists;village-vanished')
        brief, entering, promises, _ = self._load(project_dir)
        assert 'map-anomaly-exists' in entering and 'map-anomaly-exists' not in promises
        assert 'map-anomaly-exists' not in brief.promised
        assert 'village-vanished' in brief.promised

    def test_carried_knowledge_in_words_is_not_a_promise(self, project_dir):
        _know(project_dir, 'the well is poisoned', 'The well is poisoned;the mayor lied')
        brief, entering, promises, asked = self._load(project_dir)
        assert 'the well is poisoned' in entering
        assert brief.entering.get('knowledge_in') == ['the well is poisoned']
        assert 'poisoned' not in promises and 'the mayor lied' in promises
        assert brief.items.get('knowledge_out') == ['the mayor lied']
        assert not any('poisoned' in p.text for p in asked)
        assert any('the mayor lied' in p.text for p in asked)

    def test_knowledge_learned_here_stays_a_promise(self, project_dir):
        _know(project_dir, 'map-anomaly-exists', 'village-vanished')
        brief, *_ = self._load(project_dir)
        assert 'village-vanished' in brief.promised

    def test_only_knowledge_in_carries_knowledge(self, project_dir):
        """The same words entering as a physical state don't carry a
        knowledge fact (PR #805's review T-4)."""
        update_scene(SCENE, os.path.join(project_dir, 'reference'),
                     {'knowledge_in': 'map-anomaly-exists',
                      'physical_state_in': 'the mayor lied',
                      'knowledge_out': 'the mayor lied'})
        brief, *_ = self._load(project_dir)
        assert brief.items.get('knowledge_out') == ['the mayor lied']

    def test_a_carried_planned_fact_is_still_shown_as_planned(self, project_dir):
        """A carried fact that isn't binding yet still reaches the brief's
        planned facts, through its knowledge_in entry (T-5)."""
        path = os.path.join(project_dir, 'reference', 'commitments.csv')
        text = open(path).read()
        old = 'village-vanished||knowledge||A village has vanished from the pressure maps||migrated|binding|'
        assert old in text
        with open(path, 'w') as f:
            f.write(text.replace(old, old.replace('|binding|', '|planned|')))
        _know(project_dir, 'village-vanished', 'village-vanished')
        brief, *_ = self._load(project_dir)
        assert 'village-vanished' in brief.planned
        assert 'village-vanished' not in brief.promised
