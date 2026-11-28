"""The gate's question layer (#649, `storyforge.questions`) on a fixed
labelled question set: an E2-style set whose answers are known.

The cases are *A Christmas Carol* (public domain), the E2 book
(`fixtures/e2-carol`), and the facts are ones Dickens establishes, written as
ledger facts of the types the question layer asks about (trait,
relationship, physical, world). Each scene is
asked about the same facts (`scenes` in `fixtures/question-set/cases.json`)
in every variant of it:

- **error**: one of E2's injected errors (`injections.json`) that breaks one
  of those facts: that fact's answer is `yes`, the others' `no`;
- **control**: the scene as Dickens wrote it: every answer `no`;
- **benign**: one of E2's benign rewordings: every answer `no`.

The suite asks each variant's questions the way the gate does
(`questions.ask_questions`: one call per asking, two askings, a third of
the questions they split on; a finding needs two yeses and the quote in the
scene). A `yes` is caught when its finding's quote lands on the injected
words (`lands_on` a `contradicted` quote: three words in a row in common, or
a shorter quote that holds every word the injection changed);
`recall_any` counts a finding on the broken fact whose quote is anywhere in
the scene. `tie_found` counts the findings the third asking made.

It asks every labelled fact, so `recall` measures the questions, the prompt
and the model. The gate asks only the facts its selection picks
(`questions.present_subjects`, `facts_to_ask`), so the suite also runs that
selection, free, on each variant: the scene's labelled `cast` (who a
perfect typed state would put there, as `at` records), its scenes.csv
locations and the registry names in its prose, against the e2-carol
registries. `selection_lost` counts the `yes` facts it would not ask, and
`recall_selected` is the recall the gate would get: caught and selected.

The model is the question layer's default (the extraction tier) unless
`STORYFORGE_QUESTIONS_MODEL` (or `STORYFORGE_MODEL`) names another, which is
a different request and so a re-record (`--cassettes-dir` keeps it apart,
as the tier comparisons do). Gates hold each recorded value exactly
(`FLOORS`, #488).
"""

from __future__ import annotations

import json
import os

import e2
from harness import EVALS_DIR, Gate, Suite, SuiteOutput

NAME = 'question-set'
CASES_FILE = os.path.join(EVALS_DIR, 'fixtures', 'question-set', 'cases.json')

#: The recorded values, each held exactly (#488: a gain moves its floor in
#: the same commit; a loss is a decision). The plan's targets are notes:
#: recall at least the open checker's on the frozen E4/E8, no false alarms
FLOORS: dict[str, float | None] = {
    # re-recorded 2026-11-27 (haiku 5.5, $0.05) after the question layer's
    # changes of 2026-11-26 (#734-#749, #769): recall 0.8824, qs-009 and
    # qs-035 now found, still no false alarms; 4 splits, 2 found on the
    # third asking. Was 0.7647
    # (2026-11-16: the prompt counts dialogue and memory as the book's word
    # and checks every clause, and a split is asked a third time), 0.4706
    # (2026-11-09). fixtures/tier-comparison/ holds the 2026-11-09 prompt's
    # sonnet run: stale until re-recorded
    'recall': 0.8824,
    'recall_any': 0.8824,
    'false_alarms': 0,
    # 2026-11-28 (#797's review T-1): questions written as the gate writes
    # them, asked of the scene (marley-dead's "has been dead for seven
    # years" gets the elapsed-count note, #796); the two scenes' calls that
    # changed were topped up ($0.006): recall and false alarms unchanged,
    # one more split, found on the third asking. Was 4 and 2
    'split': 5,
    # of the 5 splits, the third asking made 3 findings (#714's review SF-3
    # counted 1 of 3 on 2026-11-16)
    'tie_found': 3,
    # #673's review (T6, CR-2/SF-3): a prompt that breaks quoting shows here,
    # not only as a recall drop; and what the gate's selection costs recall
    'misquoted': 0,
    'selection_lost': 1,
    'recall_selected': 0.8824,
}


def load_cases(path: str = CASES_FILE) -> dict:
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def validate(data: dict, book_dir: str, injections: dict[str, dict]) -> list[str]:
    """Problems with the set against the book; empty when sound: a fact's
    quote not in the scene it names, a fact asked about in the scene that
    establishes it, an unknown fact, injection or `yes`, an injection whose
    `find` isn't once in its scene, a `yes` fact the scene isn't asked, or a
    scene's `cast` missing or naming someone not in characters.csv."""
    from storyforge.questions import QUESTION_TYPES
    from storyforge.quotes import quote_in
    problems = []
    facts = data.get('facts', {})

    def text(scene: str) -> str:
        with open(os.path.join(book_dir, 'scenes', f'{scene}.md'), encoding='utf-8') as f:
            return f.read()
    for fid, f in facts.items():
        if f.get('type') not in QUESTION_TYPES:
            problems.append(f'{fid}: type {f.get("type")!r} is not one the layer asks about')
        if not quote_in(text(f['scene']), f['quote']):
            problems.append(f'{fid}: its quote is not in {f["scene"]}')
    for scene, ids in data.get('scenes', {}).items():
        for fid in ids:
            if fid not in facts:
                problems.append(f'{scene}: unknown fact {fid}')
            elif facts[fid]['scene'] == scene:
                problems.append(f'{scene}: asks about {fid}, which it establishes')
    from storyforge.enrich import load_alias_map
    known = set(load_alias_map(os.path.join(book_dir, 'reference', 'characters.csv')).values())
    for scene in data.get('scenes', {}):
        cast = data.get('cast', {}).get(scene)
        if not cast:
            problems.append(f'{scene}: no cast')
        for who in cast or []:
            if who not in known:
                problems.append(f'{scene}: cast {who} is not in characters.csv')
    ids = [v['id'] for v in data.get('variants', [])]
    for dup in sorted({i for i in ids if ids.count(i) > 1}):
        problems.append(f'duplicate variant {dup}')
    for v in data.get('variants', []):
        asked = data['scenes'].get(v['scene'])
        if asked is None:
            problems.append(f'{v["id"]}: scene {v["scene"]} has no facts')
            continue
        for fid in v['yes']:
            if fid not in asked:
                problems.append(f'{v["id"]}: yes fact {fid} is not asked in {v["scene"]}')
        if v['injection']:
            inj = injections.get(v['injection'])
            if inj is None:
                problems.append(f'{v["id"]}: unknown injection {v["injection"]}')
            elif inj['injection']['scene'] != v['scene'] \
                    or text(v['scene']).count(inj['injection']['find']) != 1:
                problems.append(f'{v["id"]}: {v["injection"]} does not apply once to '
                                f'{v["scene"]}')
            elif v['kind'] == 'error' and not changed_words(inj):
                # a short quote could never land on it (`lands_on`)
                problems.append(f'{v["id"]}: {v["injection"]} changes no word (only deletes, '
                                f'reorders or punctuates)')
        shape = {'error': (True, True), 'benign': (True, False), 'control': (False, False)}
        if shape.get(v['kind']) != (bool(v['injection']), bool(v['yes'])):
            problems.append(f'{v["id"]}: an error has an injection and a yes, a benign '
                            f'variant an injection only, a control neither')
    return problems


def variant_prose(book_dir: str, v: dict, injections: dict[str, dict]) -> str:
    with open(os.path.join(book_dir, 'scenes', f'{v["scene"]}.md'), encoding='utf-8') as f:
        text = f.read()
    return e2._apply(text, injections[v['injection']]['injection']) if v['injection'] else text


def questions_for(data: dict, scene: str, book_dir: str | None = None) -> list:
    """The labelled facts' questions for `scene`, written as the gate
    writes them (`questions.check_questions`): with `book_dir`, asked of
    the scene with the book's scene order and days, so a fact's elapsed
    count gets the scenes' days and the gap (#796; #797's review T-1)."""
    from storyforge import ledger
    from storyforge.elaborate import _read_csv_as_map
    from storyforge.questions import question_for, scene_days
    order, days = None, None
    if book_dir:
        order = ledger.scene_order(book_dir)
        days = scene_days(_read_csv_as_map(os.path.join(book_dir, 'reference', 'scenes.csv')))
    out = []
    for fid in data['scenes'][scene]:
        f = data['facts'][fid]
        out.append(question_for({'id': fid, 'scene_id': f['scene'], 'type': f['type'],
                                 'subject': f['subject'], 'statement': f['statement'],
                                 'quote': f['quote']}, f['name'], order,
                                asked_in=scene if book_dir else '', days=days))
    return out


def selected(data: dict, book_dir: str, scene: str, prose: str) -> set[str]:
    """The labelled facts the gate's selection would ask `scene` (`prose`)
    about, with the gate's inputs (`questions.check_questions`): presence
    from its `cast` (as `at` records, so also the on-stage cast), its
    scenes.csv locations and the registry names in the prose, a shared
    name placed only through the scene's brief cast and recent facts
    (`questions.tied_subjects`, #746), and the scenes' days (#739); the
    facts as binding, fixed ledger rows. Order and the cap aren't scored:
    this is which facts are selected, not which fit under the cap."""
    from storyforge import ledger, questions
    from storyforge.elaborate import _read_csv_as_map, get_scene
    from storyforge.enrich import load_alias_map
    from storyforge.typed_state import Record
    ref = os.path.join(book_dir, 'reference')
    chars = load_alias_map(os.path.join(ref, 'characters.csv'))
    places = load_alias_map(os.path.join(ref, 'locations.csv'))
    names, _ = ledger.subject_names(book_dir)
    scenes = _read_csv_as_map(os.path.join(ref, 'scenes.csv'))
    location = scenes.get(scene, {}).get('location', '')
    order = ledger.scene_order(book_dir)
    rows = [{'id': fid, 'scene_id': f['scene'], 'type': f['type'], 'subject': f['subject'],
             'statement': f['statement'], 'quote': f['quote'], 'status': 'binding',
             'mutable': 'fixed'} for fid, f in data['facts'].items()]
    brief = get_scene(scene, ref) or {}
    cast = [c.strip() for col in ('characters', 'on_stage', 'pov')
            for c in (brief.get(col) or '').split(';') if c.strip()]
    seen = questions.presence(
        [Record('at', who, '') for who in data['cast'][scene]], chars, places, location,
        prose=prose, names=names,
        tied=questions.tied_subjects(cast, rows, scene, order, names))
    picked = questions.facts_to_ask(rows, scene, order, seen.present, registry=set(names),
                                    chars=chars, places=places, on_stage=seen.on_stage,
                                    days=questions.scene_days(scenes))
    return {r['id'] for r in picked.facts}


#: Words a finding's quote must share in a row with the injected quote to
#: be on its words (all of them, when it has fewer)
SHARED_RUN = 3


def _words(text: str) -> list[str]:
    import re

    from storyforge.quotes import normalize
    return re.findall(r"[\w'-]+", normalize(text).lower())


def changed_words(case: dict) -> frozenset:
    """The words an E2 case's injection put in that weren't there before
    (its `replace` less its `find`, lowercase): 'frank' for "Fred!" ->
    "Frank!". Empty for one that only deletes, reorders or punctuates
    (`validate` refuses that for an error case). Computed per injection,
    which assumes one `contradicted` site, as every case has."""
    inj = case.get('injection') or {}
    return frozenset(_words(inj.get('replace', ''))) - frozenset(_words(inj.get('find', '')))


def lands_on(quote: str, where: str, *, changed: frozenset) -> bool:
    """Whether a finding's quote is on the injected words: the two share a
    run of `SHARED_RUN` words (all of the injected quote's, when it has
    fewer), case and punctuation aside. A finding quoting more or less of the
    sentence than the injection's quote still lands. A quote of fewer words
    than that run (`SHARED_RUN`, or the whole injected quote when shorter)
    lands when its words run inside the injected quote and hold every word
    the injection `changed` ('"Frank!"' for Fred -> Frank; "Bob" alone
    doesn't for "his uncle Bob", which changed "uncle" too); with nothing
    changed, it never lands."""
    a, b = _words(quote), _words(where)
    n = min(SHARED_RUN, len(b))
    if not n or not a:
        return False
    if len(a) < n:
        inside = any(tuple(b[i:i + len(a)]) == tuple(a) for i in range(len(b) - len(a) + 1))
        return bool(changed) and inside and changed <= set(a)
    runs = {tuple(b[i:i + n]) for i in range(len(b) - n + 1)}
    return any(tuple(a[i:i + n]) in runs for i in range(len(a) - n + 1))


def score(data: dict, outcomes: dict[str, dict], injections: dict[str, dict]) -> dict:
    """`outcomes`: variant id → {'findings': {fact id: scene quote},
    'split': n, 'misquoted': n, 'selected': the fact ids the gate's
    selection asks (absent: all)}. Returns metrics, by_code and the missed
    / false-alarm / lost-by-selection lists."""
    from storyforge.checker import CODE_OF_TYPE
    yes_total = caught = caught_any = caught_selected = 0
    lost = []
    false = {'control': 0, 'benign': 0, 'error': 0}
    by_code: dict[str, dict] = {}
    missed, alarms = [], []
    for v in data['variants']:
        got = outcomes[v['id']]
        for fid in data['scenes'][v['scene']]:
            quote = got['findings'].get(fid)
            if fid in v['yes']:
                code = CODE_OF_TYPE[data['facts'][fid]['type']]
                row = by_code.setdefault(code, {'cases': 0, 'caught': 0})
                row['cases'] += 1
                yes_total += 1
                where = [c['quote'] for c in injections[v['injection']].get('contradicted', [])]
                picked = fid in got.get('selected', data['scenes'][v['scene']])
                if not picked:
                    lost.append(f'{v["id"]}:{fid}')
                if quote is not None:
                    caught_any += 1
                    changed = changed_words(injections[v['injection']])
                    if any(lands_on(quote, w, changed=changed) for w in where):
                        caught += 1
                        caught_selected += picked
                        row['caught'] += 1
                        continue
                missed.append(v['id'])
            elif quote is not None:
                false[v['kind']] += 1
                alarms.append(f'{v["id"]}:{fid}')
    n_no = sum(len(data['scenes'][v['scene']]) for v in data['variants']) - yes_total
    metrics = {
        'variants': len(data['variants']),
        'questions': yes_total + n_no,
        'yes_questions': yes_total,
        'recall': round(caught / yes_total, 4) if yes_total else 0.0,
        'recall_any': round(caught_any / yes_total, 4) if yes_total else 0.0,
        'recall_selected': round(caught_selected / yes_total, 4) if yes_total else 0.0,
        'selection_lost': len(lost),
        'false_alarms': sum(false.values()),
        'false_alarms_control': false['control'],
        'false_alarms_benign': false['benign'],
        'false_alarms_other_facts': false['error'],
        'split': sum(o['split'] for o in outcomes.values()),
        'tie_found': sum(o.get('tie_found', 0) for o in outcomes.values()),
        'misquoted': sum(o['misquoted'] for o in outcomes.values()),
    }
    codes = {c: {'cases': r['cases'], 'recall': round(r['caught'] / r['cases'], 4)}
             for c, r in sorted(by_code.items())}
    return {'metrics': metrics, 'by_code': codes, 'missed': missed, 'alarms': alarms,
            'lost': lost}


def floor_gates(metrics: dict, floors: dict) -> tuple[list[Gate], list[str]]:
    gates, notes = [], []
    for name, floor in floors.items():
        value = metrics.get(name)
        gates.append(Gate(name, -1 if value is None else value, '==',
                          -1 if floor is None else floor))
        if floor is None:
            notes.append(f'{name} {value}: no floor recorded; set FLOORS[{name!r}] = {value}')
        elif value != floor:
            notes.append(f'{name} {value}, FLOORS {floor}: a change; moving the floor is a '
                         f'decision (see FLOORS)')
    return gates, notes


def run(ctx):
    from storyforge import questions
    book_dir = os.path.join(e2.fixture_dir('carol'), 'book')
    injections = {c['id']: c for c in e2.load_cases('carol')}
    data = load_cases()
    problems = validate(data, book_dir, injections)
    if problems:
        raise ValueError('question-set fixtures: ' + '; '.join(problems))
    model = questions.resolve_model()
    outcomes = {}
    for v in data['variants']:
        prose = variant_prose(book_dir, v, injections)
        r = questions.ask_questions(v['scene'], prose, questions_for(data, v['scene'], book_dir),
                                    model=model)
        outcomes[v['id']] = {'findings': {f.fact_id: f.scene_quote for f in r.findings},
                             'split': r.split, 'misquoted': r.misquoted,
                             'tie_found': r.tie_found,
                             'selected': selected(data, book_dir, v['scene'], prose)}
    result = score(data, outcomes, injections)
    gates, notes = floor_gates(result['metrics'], FLOORS)
    m = result['metrics']
    notes += [f'model: {model}',
              f'missed {len(result["missed"])} of {m["yes_questions"]}: '
              + ', '.join(result['missed']),
              f'false alarms ({m["false_alarms"]}): ' + ', '.join(result['alarms']),
              f'yes facts the gate\'s selection would not ask ({m["selection_lost"]}): '
              + ', '.join(result['lost']),
              'by_code has 3-6 cases a code: too few to compare codes',
              'plan target (not gated): with the typed checks, the open checker\'s recall on the '
              'frozen E4/E8, with fewer false alarms']
    return SuiteOutput(metrics=m, by_code=result['by_code'], gates=gates, notes=notes)


SUITE = Suite(NAME, 'The gate\'s yes/no question layer (#649) on a labelled question set from '
                    'A Christmas Carol', run)
