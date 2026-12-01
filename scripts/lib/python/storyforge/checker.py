"""The gate's checker: one scene against the book (rethink plan §3.2 step 2).

A tool-using model call (`api.converse`) reads the scene and reports, by
error code, every place it contradicts something the book has established,
and (with `promises=True`) every promise of its brief it doesn't keep. It
works the way the design note says the gate checks
(`docs/plans/2026-10-30-gate-ledger-design.md`): against every binding fact
in the ledger, registry facts and commitments alike, and against the prose
of the other scenes: the earlier ones in its system prompt (below), and any
scene through tools that search and read it. The ledger is queried by tool,
never sent as one bundle. Scenes cut or merged (`status`) are not part of
the book it sees.

- `check_scene(project_dir, scene_id, ...)` → `CheckResult`.
- Every finding quotes the scene, and a contradiction quotes what it
  contradicts. A quote that isn't in the text it names makes the finding
  `unverified`: kept and returned apart from `findings`, never dropped, so
  the caller reports it.
- The book's bibles (`REFERENCE_DOCS`) go in the system prompt, whole, the
  way drafting sees them: a fact that lives only in a bible ("Marie is
  Claire's sister") can be contradicted, and a finding against one names
  the file as its `established_scene`. A missing, empty or unfilled
  template bible is left out (F-130), and the prompt names what is. They
  are sent uncapped, as drafting's shared context sends them, with their
  own cache breakpoint; one that can't be read as UTF-8 is a `CheckError`.
  A book with bible rows (#657) also sends them: the plan's facts true
  from the start, with their ids, as `commitments.csv`
  (`bibles.checker_doc`), and its terse notes (`bible-notes.md`). An essay
  stops being sent only once it is retired to reference/archive/.
  A series' shared canon (`series.canon`) goes with them, each file as
  `series-canon-<file name>`.
- The earlier scenes follow them in the system prompt, whole: the story so
  far (`prompts.prior_scenes` in `full` mode whatever drafting's
  `drafting.prior_prose`; past `prompts.FULL_MAX_WORDS`, the window, and
  the prompt says only some are shown). A reader checks a scene against
  what they have just read, and E4's judge does; searching alone missed
  most of the slips against earlier prose (E4 run 8 caught 2 of 9). Later
  scenes are found with the tools, and the prompt asks for one search per
  name the scene says something specific about: E8's thornwall-026 passed
  because its re-check searched one Warden's name and not the other's (and
  its outcome with the instruction varies by run; see the status doc).
- The calendar: each scene's `timeline_day` and `time_of_day` from
  scenes.csv go in the scene list, the scene's header and each story-so-far
  scene's `when`, so an elapsed time can be checked against the days (E8's
  thornwall-020, "Ten days" from day 5 to day 19, passed without them). A
  finding against it names `scenes.csv` (`CALENDAR`) as its
  `established_scene` and quotes a dated scene's line in the scene list
  (`Book.in_calendar`).
- Caching: the bibles and the last earlier scene each carry a 1-hour
  breakpoint (`session.CACHE_TTL`, #741: drafting, voice review and the
  gate's other layers often come more than five minutes between checks),
  so a check reads the story so far from cache. The user message holds the
  third, 5-minute, after the 1-hour ones as the API requires: reading 1
  breaks after what a fix leaves unchanged (title line, brief, character
  sheets, scene list; `prompt_parts`), so a re-check reads that part from
  cache; a later reading breaks before its reading note. The automatic
  breakpoint at the end is the fourth, the API's limit. Every scene is
  asked for one reply schema, since `output_config` comes ahead of the
  system prompt and a different one misses the whole cache.
- Size: `FULL_MAX_WORDS` was sized for drafting; the check adds the scene,
  the scene list and its tool results. A book near the cap can overflow
  the model's context, which is an API error (`CheckError`), not a
  silent cut.
- Readings (`check_scene(readings=)`): two checks of the same prose find
  different things (E8's gated scenes, 2026-11-01: 33 of the first
  reading's 41 findings recurred in the second, which made 48; each missed
  real errors the other found, the second alone a dead girl's shoes made a
  boy's and the "eleven nights" the gate had passed). The gate asks for
  `GATE_READINGS` and takes the union (`merge_readings`); each finding
  names its `reading`. They run one after the other, so the second reads
  the bibles and the story so far from the first's cache. Each reading
  after the first says which it is, so it is its own request (the
  recordings are keyed by the request).
- Fails loud: a refusal, a reply cut off, a reply that isn't the schema
  (`cleared` missing when disputes were asked, `ended` when endings were),
  or a tool loop that never ends raises `CheckError`. There is no partial
  result: a reading that fails fails the check.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field

from storyforge import ledger
from storyforge.illustrations import read_scene_raw
from storyforge.prompts import THIS_SCENE, is_dated
from storyforge.quotes import normalize, quote_in, word_count
#: the checker's system prompt lives as long as the writer's (#741)
from storyforge.session import CACHE_TTL
from storyforge.api import ToolInputError, ToolRun, converse, extract_text, is_truncated

#: Ledger type → the error code a contradiction of it carries (E1/E2's codes)
CODE_OF_TYPE = {'physical': 'PHY', 'timeline': 'TIM', 'knowledge': 'KNO',
                'relationship': 'REL', 'trait': 'TRT', 'world': 'WLD',
                'promise': 'PRM'}
CODES = tuple(CODE_OF_TYPE.values())

KINDS = ('contradiction', 'broken-promise')

#: Brief fields whose items are promises (the ones E4's judge counts as BPS);
#: interpretive fields (emotions, motifs, subtext) are notes, not promises
PROMISE_FIELDS = ('outcome', 'key_actions', 'key_dialogue')
REGISTRY_PROMISE_FIELDS = {'knowledge_out': 'knowledge', 'physical_state_out': 'physical'}
REGISTRY_ENTERING_FIELDS = {'knowledge_in': 'knowledge', 'physical_state_in': 'physical'}

#: Search hits shown: at most `FULL_HITS` hits are each cut to
#: `PASSAGE_CHARS` around the match; more than that, and up to
#: `MAX_SEARCH_HITS` are shown, each cut to `SNIPPET_CHARS`. E4 run 5's checker searched "scar thumb", got 42
#: hits, saw the first 12 and missed the one it needed.
FULL_HITS = 12
MAX_SEARCH_HITS = 40
MAX_LEDGER_ROWS = 60
#: A passage longer than this is cut, around the match, in a search result
PASSAGE_CHARS = 700
SNIPPET_CHARS = 300
MAX_TURNS = 24
#: The reference docs the checker reads whole: the bible essays a book
#: hasn't retired yet (#657: a retired essay is in reference/archive/, so
#: it isn't found), and the terse notes that resist rows. The rows
#: themselves come as `bibles.FACTS_DOC` (`reference_docs`)
REFERENCE_DOCS = ('character-bible.md', 'world-bible.md', 'systems-bible.md', 'bible-notes.md')

#: The `established_scene` of a finding against the calendar (each scene's
#: `timeline_day` and `time_of_day`)
CALENDAR = 'scenes.csv'

#: The reply schema, the same for every scene (#741): `output_config` comes
#: ahead of the system prompt, so a schema that changed with the scene (one
#: with `cleared` when extraction raised disputes, with `ended` when it read
#: states ending) missed the whole cache, bibles and story included, on
#: every switch (14 of 18 on Wrath, about $1 each). `cleared` and `ended`
#: answer the prompt's own sections; a scene without them leaves them empty.
SCHEMA = {
    'type': 'object',
    'properties': {
        'findings': {'type': 'array', 'items': {
            'type': 'object',
            'properties': {
                'kind': {'type': 'string', 'enum': list(KINDS)},
                'code': {'type': 'string', 'enum': list(CODES)},
                'scene_quote': {'type': 'string'},
                'established_scene': {'type': 'string'},
                'established_quote': {'type': 'string'},
                'fact_id': {'type': 'string'},
                'explanation': {'type': 'string'},
            },
            'required': ['kind', 'code', 'scene_quote', 'established_scene',
                         'established_quote', 'fact_id', 'explanation'],
            'additionalProperties': False,
        }},
        'kept': {'type': 'array', 'items': {
            'type': 'object',
            'properties': {'fact_id': {'type': 'string'}, 'quote': {'type': 'string'}},
            'required': ['fact_id', 'quote'],
            'additionalProperties': False,
        }},
        'cleared': {'type': 'array', 'items': {'type': 'string'},
                    'description': 'The ids of the facts under "Facts the plan recorded '
                                   'that this scene may change" that the scene does not '
                                   'contradict. Empty when the prompt has no such section.'},
        'ended': {'type': 'array', 'items': {'type': 'string'},
                  'description': 'The ids of the states under "States this scene may end" '
                                 'that the scene clearly shows ending. Empty when the prompt '
                                 'has no such section.'},
    },
    'required': ['findings', 'kept', 'cleared', 'ended'],
    'additionalProperties': False,
}


@dataclass
class Dispute:
    """A registry fact extraction says the scene changes (supersedes, or ends
    a state its `resolves` doesn't end here): the checker must rule on it."""
    fact_id: str        # the registry fact
    statement: str      # its statement
    claim: str          # what extraction read in the scene


class CheckError(RuntimeError):
    """The check could not be completed; the message says why."""


@dataclass
class Finding:
    kind: str                 # one of KINDS
    code: str                 # one of CODES
    scene_quote: str          # the scene's words that break it
    established_scene: str    # where the broken fact is set up: a scene id, a
                              # bible's file name, 'scenes.csv' (the calendar),
                              # `source <slug>:<scene>` for a source fact
                              # (#769, the question layer), or '' for a
                              # ledger fact with no scene or a brief promise
    established_quote: str
    fact_id: str              # ledger id, the brief field of a promise, or
                              # `source:<slug>:<id>` (#769)
    explanation: str
    problem: str = ''         # why it is unverified ('' when verified)
    #: which of the check's readings made it (`check_scene(readings=)`);
    #: its exchange is in that reading's log
    reading: int = 1
    #: #738: under the gate's `tandem` method, which checker made it
    #: (`gate.OPEN`, `gate.QUESTIONS`, or both, `gate.BOTH`); '' otherwise
    checker: str = ''
    #: #738: an open-checker finding of the scene's first run standing in a
    #: re-check that made no open reading: `gate.UNTOUCHED` (its words were
    #: left alone by the fix) or `gate.STILL_THERE` (asked again in the
    #: fixed prose); '' otherwise
    carried: str = ''

    @property
    def source(self) -> str:
        """Where the contradicted fact is set up, in words."""
        if self.established_scene == CALENDAR:
            return f'the calendar ({CALENDAR})'
        return self.established_scene or 'the ledger'

    def message(self) -> str:
        what = (f'contradicts {self.source}'
                if self.kind == 'contradiction' else 'breaks the brief')
        if self.code == 'BLK':   # blocking.BLOCKING_CODE: the scene against itself (#626)
            what = "breaks the scene's own blocking"
        ref = f' [{self.fact_id}]' if self.fact_id else ''
        return f'{self.code} {what}{ref}: "{self.scene_quote}" — {self.explanation}'


@dataclass
class CheckResult:
    scene_id: str
    #: how many independent readings this result is the union of
    #: (`merge_readings`)
    readings: int = 1
    findings: list[Finding] = field(default_factory=list)
    unverified: list[Finding] = field(default_factory=list)
    #: (registry fact id, establishing quote) for each brief fact the prose
    #: was found to establish, quote verified
    kept: list[tuple[str, str]] = field(default_factory=list)
    #: (id, quote, why) for a `kept` item that didn't hold up: an id the brief
    #: doesn't promise, or a quote not in the scene
    kept_unverified: list[tuple[str, str, str]] = field(default_factory=list)
    #: brief items (`column: item`) written in words rather than naming a
    #: binding ledger fact: checked against their words (no quote to fill)
    unknown_brief_items: list[str] = field(default_factory=list)
    #: brief items naming a ledger fact that isn't binding (rejected,
    #: superseded, pending): an author problem, not checked
    stale_brief_items: list[str] = field(default_factory=list)
    #: findings that name a planned fact (status `planned`): the prose departs
    #: from the plan, which is not an error (#568); reported, never blocking
    plan_departures: list[Finding] = field(default_factory=list)
    #: disputes the checker ruled out (no contradiction)
    cleared: list[Dispute] = field(default_factory=list)
    #: disputes it neither reported as a contradiction nor cleared: they
    #: block the commit like an unverified finding
    unruled: list[Dispute] = field(default_factory=list)
    #: of the endings asked (`check_scene(endings=)`; #734), those the check
    #: found the scene shows ending; every reading must say so
    ended: list[Dispute] = field(default_factory=list)
    #: the first reading's exchange (a later reading's is in its own log)
    run: ToolRun | None = None


def _flat(text: str) -> str:
    return ' '.join(text.split())


_norm = normalize
_contains = quote_in

#: A `kept` quote shorter than this can't show a fact was established
MIN_KEPT_WORDS = 4


# ============================================================================
# The book, as the tools see it
# ============================================================================

@dataclass
class Book:
    """What the checker can look at: scene prose in reading order, the scene
    rows, the ledger, and the bibles (file name → text, only those with
    the author's own text)."""
    order: dict[str, int]
    scenes: dict[str, dict[str, str]]
    prose: dict[str, str]
    rows: list[dict[str, str]]
    reference: dict[str, str] = field(default_factory=dict)
    #: the earlier scenes sent whole in the system prompt, in reading order
    earlier: list[str] = field(default_factory=list)
    #: whether `earlier` is every earlier scene with prose (False: the window)
    whole: bool = True
    #: the series' character sheets for the checked scene's cast
    #: (`series.cast_sheets`), by `series.SHEET_NAME`; in the scene's own
    #: prompt, since the system prompt is the same for every scene
    sheets: dict[str, str] = field(default_factory=dict)

    @classmethod
    def load(cls, project_dir: str, scene_id: str, prose: str | None = None,
             rows: list[dict[str, str]] | None = None) -> 'Book':
        """`rows` in place of the ledger on disk (the gate passes the ledger
        without the scene's earlier commitments)."""
        from storyforge.elaborate import _read_csv_as_map
        from storyforge.prompts import live_order, prior_scenes
        ref_dir = os.path.join(project_dir, 'reference')
        order = ledger.scene_order(project_dir)
        if scene_id not in order:
            raise CheckError(f'{scene_id} is not a scene in reference/scenes.csv')
        scenes = _read_csv_as_map(os.path.join(ref_dir, 'scenes.csv'))
        # A cut or merged scene isn't the book: nothing is checked against it
        order = live_order(order, scenes, scene_id)
        texts = {}
        for sid in order:
            text = read_scene_raw(project_dir, sid)   # the gate exception (docs/history.md)
            if text is not None:
                texts[sid] = text
        if prose is not None:
            texts[scene_id] = prose
        if not (texts.get(scene_id) or '').strip():
            raise CheckError(f'{scene_id} has no prose to check')
        earlier = prior_scenes(scene_id, project_dir, 'full', purpose='the check')
        every = [sid for sid in texts if order[sid] < order[scene_id] and texts[sid].strip()]
        from storyforge.elaborate import get_scene
        from storyforge.series import SeriesError, cast_sheets
        try:
            sheets = dict(cast_sheets(project_dir, get_scene(scene_id, ref_dir) or {}))
        except SeriesError as e:
            raise CheckError(f'the series character sheets can\'t be read ({e}); '
                             f'the checker needs them') from e
        return cls(order, scenes, texts, ledger.load(project_dir) if rows is None else rows,
                   reference_docs(project_dir), earlier, len(earlier) == len(every), sheets)

    def when(self, sid: str) -> str:
        """The scene's place in the story's calendar: `prompts.scene_when` of
        its scenes.csv row ('day 19, evening'; '' when it has neither a day
        nor a time of day)."""
        from storyforge.prompts import scene_when
        return scene_when(self.scenes.get(sid, {}))

    def calendar(self) -> str:
        """The calendar line, `{id}: {when}`, of every scene with a day or a
        time of day, in reading order ('' when none has either):
        `prompts.calendar_lines`, as the drafting prompt shows it."""
        from storyforge.prompts import calendar_lines
        return '\n'.join(calendar_lines(self.order, self.scenes))

    def index_line(self, sid: str) -> str:
        """The scene's line in the prompt's scene list, without the list
        marker: `{id}: {title} (POV …, {location}; {when})`."""
        s = self.scenes.get(sid, {})
        when = self.when(sid)
        return (f'{sid}: {s.get("title", "")} (POV {s.get("pov") or "-"}, '
                f'{s.get("location") or "-"}' + (f'; {when}' if when else '') + ')')

    def in_calendar(self, quote: str, sid: str = '') -> bool:
        """Whether `quote` is a dated scene's calendar line (`{id}: {when}`)
        or its whole line in the scene list, as the prompt asks; with `sid`,
        also that scene's `when` alone (as its story-so-far tag gives it)."""
        def bare(text: str) -> str:
            return normalize(text).strip(' .`"\'')
        q = bare(re.sub(r'\s*<-\s*this scene\s*$', '',  # THIS_SCENE
                        quote.strip().strip('`"\'').lstrip('- ')))
        if sid and self.when(sid) and q == bare(self.when(sid)):
            return True
        return any(self.when(s) and q in (bare(f'{s}: {self.when(s)}'), bare(self.index_line(s)))
                   for s in self.order)

    def where(self, sid: str, at: str) -> str:
        if sid not in self.order:
            return 'no scene'
        d = self.order[sid] - self.order[at]
        return 'this scene' if d == 0 else ('earlier' if d < 0 else 'later')


def reference_docs(project_dir: str) -> dict[str, str]:
    """The bibles with the author's text, by file name, in `REFERENCE_DOCS`
    order, then the plan's facts as rows (`bibles.checker_doc`, as
    `bibles.FACTS_DOC`, when there are any), then the series canon's files (`series.canon`) as
    `series-canon-<file name>`. A missing or blank bible, or one still
    identical to its template (`common.is_unfilled_template`), is left out:
    a template's guidance would read as the book's facts. A series canon
    that can't be read is a `CheckError` (the commands check it first)."""
    from storyforge.common import is_unfilled_template
    docs = {}
    for name in REFERENCE_DOCS:
        path = os.path.join(project_dir, 'reference', name)
        if not os.path.isfile(path):
            continue
        try:
            # utf-8-sig drops a BOM, as is_unfilled_template does
            with open(path, encoding='utf-8-sig') as f:
                text = f.read()
        except (OSError, UnicodeDecodeError) as e:
            raise CheckError(f'reference/{name} can\'t be read as UTF-8 text ({e}); '
                             f'the checker needs it') from e
        if text.strip() and not is_unfilled_template(path):
            docs[name] = text
    # The bibles as rows (#657): the plan's facts true from the start, with
    # their ids; none for a book without them, so its prompt is as before
    from storyforge import bibles
    from storyforge.common import ReferenceDocError
    from storyforge.ledger import LedgerError
    try:
        facts = bibles.checker_doc(project_dir)
    except (LedgerError, ReferenceDocError) as e:
        raise CheckError(f'the plan\'s facts can\'t be read ({e}); the checker needs them') from e
    if facts:
        docs[bibles.FACTS_DOC] = facts
    # A series' shared canon, which every scene must agree with too; named by
    # a file name (a finding cites one) that no book bible has
    from storyforge.series import SeriesError, canon_docs
    try:
        canon = canon_docs(project_dir)
    except SeriesError as e:
        raise CheckError(f'the series canon can\'t be read ({e}); the checker needs it') from e
    for shown, text in canon:
        name = f'series-canon-{os.path.basename(shown)}'
        n = 2
        while name in docs:
            stem, ext = os.path.splitext(f'series-canon-{os.path.basename(shown)}')
            name, n = f'{stem}-{n}{ext}', n + 1
        docs[name] = text
    return docs


def _system(book: Book) -> list[dict] | None:
    """The bibles, then the earlier scenes, as the system prompt; None when
    there are neither. The bibles are the same for every scene, and their
    own cache breakpoint lets each scene's check read them from cache; the
    last earlier scene has another, so each scene's check extends the last
    one's (the request's automatic breakpoint, at the end, only serves the
    turns of one scene). Both live `CACHE_TTL`, as the writer's do: drafting,
    voice review and the gate's other layers come between one check and the
    next, often more than five minutes (#741: 10 of 21 runs on Wrath, Nov
    15-16, started cold)."""
    blocks = []
    if book.reference:
        parts = [f'<reference file="{name}">\n{text.strip()}\n</reference>'
                 for name, text in book.reference.items()]
        blocks.append({'type': 'text', 'text': "The book's reference material, which every "
                       'scene must agree with:\n\n' + '\n\n'.join(parts),
                       'cache_control': {'type': 'ephemeral', 'ttl': CACHE_TTL}})
    if book.earlier:
        blocks.append({'type': 'text', 'text': (
            '=== THE STORY SO FAR ===\n\nThe prose of the scenes before the one being '
            'checked, in reading order. The scene must agree with what they establish.')})
        blocks += [{'type': 'text', 'text': f'<scene id="{sid}"{_when_attr(book, sid)}>\n'
                    f'{book.prose[sid].strip()}\n</scene>'} for sid in book.earlier]
        blocks[-1]['cache_control'] = {'type': 'ephemeral', 'ttl': CACHE_TTL}
    return blocks or None


def _when_attr(book: Book, sid: str) -> str:
    from html import escape
    when = book.when(sid)
    return f' when="{escape(when)}"' if when else ''


def _calendar_note(book: Book, at: str) -> str:
    """How to check time against the calendar; '' when no scene has a day
    (a book with times of day only has no days to count)."""
    def dated(sid: str) -> bool:
        return is_dated(book.scenes.get(sid, {}))
    if not any(dated(sid) for sid in book.order):
        return ''
    here = book.when(at) if dated(at) else ''
    example = at if here else next(sid for sid in sorted(book.order, key=book.order.get)
                                   if dated(sid))
    return ('\n\n**The calendar.** The scene list gives each scene\'s day and time of '
            'day in the story\'s calendar (from scenes.csv), where it has them' + (f'; this scene is {here}' if here else
            '; this scene has no day') + '. Check every elapsed time, day count, date or '
            'age the scene states ("a week ago", "ten days since", "on day five") against '
            'it and against the days the other scenes give for the events it counts from. '
            'An interval that does not fit the calendar is a TIM contradiction: '
            f'`established_scene` `{CALENDAR}` and `established_quote` the line of the '
            'scene whose day it breaks, copied whole from the scene list (for example `'
            + book.index_line(example) + '`); or, when another scene\'s words give the day, '
            'that scene and its words. A summary scene\'s day is where its stretch starts; a '
            'frame or vision scene is not the story\'s present.')


def _reference_note(book: Book) -> str:
    note = _reference_files_note(book)
    if book.sheets:
        note += (' The character sheets with the scene (' + ', '.join(book.sheets)
                 + ') establish how those characters look: a scene that contradicts one '
                 'is a contradiction (TRT), with `established_scene` the sheet\'s name and '
                 '`established_quote` its exact words. A detail a sheet doesn\'t give is '
                 'not a contradiction.')
    return note


def _reference_files_note(book: Book) -> str:
    if not book.reference:
        return ('The book has no reference material (no character, world or systems '
                'bible with its own text), so check against the other scenes and the '
                'ledger only.')
    return ('The reference material in the system prompt (' + ', '.join(book.reference)
            + ') also establishes facts: a scene that contradicts it is a contradiction, '
            'with `established_scene` the file name and `established_quote` its exact '
            'words.')


def _how_to_look(book: Book) -> str:
    claims = ('(a name, number, age, date, elapsed time, kinship, who knows what, where '
              'someone or something is, an injury or possession, what a character promised)')
    if not book.earlier:
        return ('Use the tools before you report anything. For every specific claim in the '
                f'scene that a reader could check {claims}, search the manuscript or the '
                'ledger for where it is set up. Read a scene in full when a passage is not '
                'enough.')
    if not book.whole:
        return ('Some of the scenes before this one are in the system prompt, whole (the '
                f'story so far: {len(book.earlier)} scene(s), the one just before and the '
                'latest of each story thread it carries; the manuscript before it is too long '
                'to send whole). Read this scene the way a reader who has just read them '
                'would, and go through every specific claim in it that a reader could check '
                f'{claims}: compare each with what the story so far says about it. Use the '
                'tools for what it doesn\'t show: the earlier scenes not shown there, later '
                'scenes, the ledger.')
    return ('The scenes before this one are in the system prompt, whole (the story so far: '
            f'{len(book.earlier)} scene(s)). Read this scene the way a reader who has just '
            'read them would, and go through every specific claim in it that a reader could '
            f'check {claims}: compare each with what the story so far says about it. Use the '
            'tools for what it doesn\'t show: later scenes, any scene not shown there, the '
            'ledger.')


def _later_note(book: Book) -> str:
    """Later scenes reach the checker only through the tools: for each name
    the scene says something specific about, one search."""
    return ('**Later scenes too.** A scene must also agree with the scenes after it, and '
            'those reach you only through the tools. Before you answer, list the people, '
            'places, groups and objects this scene says something specific about (who they '
            'are, what they did, how many, where they were) and search the manuscript for '
            'each by its name alone (`Marlow`, not `Marlow signed the lease`): one '
            'search per name, reading the later hits as closely as the earlier ones.')


def _search(book: Book, at: str, args: dict) -> str:
    query = (args.get('query') or '').strip()
    words = [w for w in re.findall(r"[\w']+", query.lower()) if len(w) > 1]
    if not words:
        raise ToolInputError('give at least one word to search for')
    hits = []
    for sid in sorted(book.prose, key=book.order.get):
        if sid == at:
            continue
        for para in re.split(r'\n\s*\n', book.prose[sid]):
            low = _norm(para)
            if all(re.search(r'\b' + re.escape(w), low) for w in words):
                hits.append((sid, len(hits), _flat(para)))
    if not hits:
        return f'No passage in another scene contains all of: {", ".join(words)}.'
    # Nearest first: the earlier scenes back from this one, then the later
    # ones forward (a slip is usually against what the reader saw last)
    # (within an earlier scene, its last paragraphs first)
    here = book.order[at]
    hits.sort(key=lambda h: (book.order[h[0]] > here, abs(book.order[h[0]] - here),
                             h[1] if book.order[h[0]] > here else -h[1]))
    shown = hits[:MAX_SEARCH_HITS]
    width = PASSAGE_CHARS if len(hits) <= FULL_HITS else SNIPPET_CHARS
    # Centre each cut on the query's longest word, the most specific
    key = max(words, key=len)
    lines = [f'{len(hits)} passage(s) contain all of: {", ".join(words)}; '
             + ('all shown' if len(hits) == len(shown) else f'the nearest {len(shown)} shown '
                f'(add a word to narrow the search)')
             + ('' if width == PASSAGE_CHARS else f', cut to {width} characters (read_scene '
                f'for a whole scene)') + '; nearest first, earlier scenes before later ones']
    for sid, _, para in shown:
        if len(para) > width:
            # in `para` itself (normalizing shifts offsets), at a word start
            # as the search matched
            m = re.search(r'(?<!\w)' + re.escape(key), para, re.I)
            start = max(0, (m.start() if m else 0) - width // 2)
            para = ('…' if start else '') + para[start:start + width] + '…'
        lines.append(f'[{sid}, {book.where(sid, at)}] {para}')
    return '\n'.join(lines)


def _read_scene(book: Book, at: str, args: dict) -> str:
    sid = (args.get('scene_id') or '').strip()
    if sid == at:
        raise ToolInputError('that is the scene being checked; its text is in the prompt')
    if sid not in book.prose:
        raise ToolInputError(f'no scene {sid!r}; the scene list in the prompt has every id')
    return f'[{sid}, {book.where(sid, at)}]\n\n{book.prose[sid]}'


def _fact_line(row: dict, at: str, book: Book, superseded_by: dict[str, str]) -> str:
    """One fact for the model: where it was set up and, for a state, whether
    it still holds (where it ends, what superseded it)."""
    sid = (row.get('scene_id') or '').strip()
    place = f'{sid}, {book.where(sid, at)}' if sid else 'backstory'
    kind = 'commitment' if ledger.is_commitment(row) else 'registry'
    tags = [row.get('type') or '', row.get('mutable') or 'state', kind, place]
    ends = (row.get('resolves') or '').strip()
    if ends == 'never':
        tags.append('never ends')
    elif ends:
        tags.append(f'ends {ends}, {book.where(ends, at)}')
    if row['id'] in superseded_by:
        later = superseded_by[row['id']]
        tags.append(f'superseded by {later}')
    quote = (row.get('quote') or '').strip()
    return (f'- {row["id"]} [{", ".join(tags)}] {row.get("subject") or "-"}: '
            f'{row.get("statement")}' + (f' — "{quote}"' if quote else ''))


def _query_ledger(book: Book, at: str, args: dict) -> str:
    subject = (args.get('subject') or '').strip().lower()
    type_ = (args.get('type') or '').strip()
    text = (args.get('text') or '').strip().lower()
    if type_ and type_ not in ledger.TYPES:
        raise ToolInputError(f'type must be one of {", ".join(ledger.TYPES)} (or empty)')
    if not (subject or type_ or text):
        raise ToolInputError('give a subject, a type or some text to match')
    out = []
    for row in book.rows:
        if row.get('status') != 'binding':
            continue
        if type_ and row.get('type') != type_:
            continue
        if subject and subject not in {row.get('subject', '').lower()} | {
                k.lower() for k in ledger._split(row.get('known_by', ''))}:
            continue
        if text and text not in (row.get('statement', '') + ' ' + row.get('quote', '')
                                 + ' ' + row.get('aliases', '')).lower():
            continue
        out.append(row)
    if not out:
        return 'No binding fact matches.'
    out.sort(key=lambda r: book.order.get((r.get('scene_id') or '').strip(), -1))
    superseded_by = {}
    for r in book.rows:
        if r.get('status') == 'binding':
            for old in ledger._split(r.get('supersedes', '')):
                superseded_by.setdefault(old, r['id'])
    head = f'{len(out)} binding fact(s)' + (
        f'; the first {MAX_LEDGER_ROWS} in reading order' if len(out) > MAX_LEDGER_ROWS else '')
    return '\n'.join([head] + [_fact_line(r, at, book, superseded_by)
                               for r in out[:MAX_LEDGER_ROWS]])


TOOLS = [
    {'name': 'search_manuscript',
     'description': 'Find the paragraphs of the other scenes that contain every word of '
                    'the query (case-insensitive; a word matches any word it starts). Use it '
                    'to find where a name, number, date, place, object or relationship is '
                    'set up elsewhere. Hits come nearest first (earlier scenes, then later '
                    'ones), each naming its scene and whether it is earlier or later than '
                    'the scene being checked; when there are many, they are cut short and '
                    'the result says how many were left out: add a word to narrow it.',
     'input_schema': {'type': 'object', 'properties': {'query': {'type': 'string'}},
                      'required': ['query'], 'additionalProperties': False}},
    {'name': 'read_scene',
     'description': 'The full text of another scene, by id.',
     'input_schema': {'type': 'object', 'properties': {'scene_id': {'type': 'string'}},
                      'required': ['scene_id'], 'additionalProperties': False}},
    {'name': 'query_ledger',
     'description': "The book's recorded facts (the ledger): binding facts matching every "
                    'filter given. subject: a character or location id (also matches who '
                    'knows a fact); type: physical, timeline, knowledge, relationship, '
                    'trait, world or promise; text: words in the statement or its quote. '
                    'Leave a filter empty to skip it. Each fact says where it was set up '
                    'and, for a state, where it ends or what superseded it: a state that '
                    'ended before the scene no longer holds.',
     'input_schema': {'type': 'object', 'properties': {
         'subject': {'type': 'string'}, 'type': {'type': 'string'}, 'text': {'type': 'string'}},
         'required': ['subject', 'type', 'text'], 'additionalProperties': False}},
]


# ============================================================================
# The prompt
# ============================================================================

def _scene_index(book: Book, at: str) -> str:
    return '\n'.join(f'- {book.index_line(sid)}' + (THIS_SCENE if sid == at else '')
                     for sid in sorted(book.order, key=book.order.get))


def _split_cell(value: str) -> list[str]:
    return [v.strip() for v in (value or '').split(';') if v.strip()]


@dataclass
class Brief:
    """The brief as the checker uses it."""
    text: str = ''                                          # the prompt section
    promised: dict[str, str] = field(default_factory=dict)  # registry id → statement
    fields: dict[str, str] = field(default_factory=dict)    # promise field → text
    #: promise field → its items in words, each a whole promise
    items: dict[str, list[str]] = field(default_factory=dict)
    #: entering field → its items in words (not to be contradicted)
    entering: dict[str, list[str]] = field(default_factory=dict)
    unknown: list[str] = field(default_factory=list)        # brief items in words, no ledger fact
    stale: list[str] = field(default_factory=list)          # brief items naming a non-binding fact
    #: registry id → statement for the brief's planned facts (status
    #: `planned`, #568): shown as plan, never a contradiction or a broken
    #: promise; one the scene establishes may be `kept`
    planned: dict[str, str] = field(default_factory=dict)


def _brief(book: Book, project_dir: str, at: str) -> Brief:
    return brief_from(book.rows, project_dir, at)


def brief_from(rows: list[dict[str, str]], project_dir: str, at: str) -> Brief:
    """The scene's brief against the ledger `rows`: what holds entering it
    (not to be contradicted) and what it promises (to be delivered). A
    registry item is matched against every ledger fact, by id, statement or
    alias: a binding one is a fact; one that isn't binding (rejected,
    superseded) is the author's to fix and isn't checked (`stale`); none at
    all is an item in words. The open checker and the question layer's
    promise questions (#649, `questions.promises_for`) both read it."""
    from storyforge.elaborate import get_scene
    scene = get_scene(at, os.path.join(project_dir, 'reference')) or {}
    brief = Brief()
    by_id = {r['id']: r for r in rows}
    entering, promises = [], []
    for col in PROMISE_FIELDS:
        if (scene.get(col) or '').strip():
            brief.fields[col] = scene[col].strip()
            brief.items[col] = _split_cell(scene[col]) or [scene[col].strip()]
            promises.append(f'- **{col}**: {brief.fields[col]}')
    from storyforge.prompts import carried_states, state_key
    physical = ledger.alias_map(ledger.view(rows, 'physical'))
    # A state the brief carries in and out unchanged holds entering the scene;
    # it isn't a promise the scene must establish again (F-149)
    carried = carried_states(scene, physical)
    # Likewise knowledge: `knowledge_out` is cumulative (the schema has it
    # hold `knowledge_in` plus what is learned), so a fact the brief also
    # lists in `knowledge_in` is known entering the scene, not one it must
    # deliver. As a promise it asked a scene to show its POV learning what
    # they already knew: 23 of 25 advisories in a 18-scene Iliad run
    knowledge = ledger.alias_map(ledger.view(rows, 'knowledge'))
    known = {state_key(i, knowledge) for i in _split_cell(scene.get('knowledge_in', ''))}
    for fields, lines in ((REGISTRY_ENTERING_FIELDS, entering),
                          (REGISTRY_PROMISE_FIELDS, promises)):
        for col, type_ in fields.items():
            aliases = ledger.alias_map(ledger.view(rows, type_))
            for item in _split_cell(scene.get(col, '')):
                if col == 'physical_state_out' and state_key(item, physical) in carried:
                    continue
                if col == 'knowledge_out' and state_key(item, knowledge) in known:
                    continue
                rid = aliases.get(item.lower())
                if rid is not None and by_id[rid].get('status') == 'planned':
                    brief.planned[rid] = by_id[rid]['statement']
                    continue
                if rid is not None and by_id[rid].get('status') != 'binding':
                    brief.stale.append(f'{col}: {item} ({rid} is {by_id[rid].get("status")})')
                    continue
                if rid is None:
                    # Written in words rather than naming a ledger fact: still
                    # part of the brief, checked against its words
                    brief.unknown.append(f'{col}: {item}')
                    lines.append(f'- **{col}**: "{item}" (in words; no ledger fact names it)')
                    if col in REGISTRY_PROMISE_FIELDS:
                        brief.fields[col] = '; '.join(filter(None, [brief.fields.get(col), item]))
                        brief.items.setdefault(col, []).append(item)
                    else:
                        brief.entering.setdefault(col, []).append(item)
                    continue
                lines.append(f'- **{col}**: {rid}: {by_id[rid]["statement"]}')
                if col in REGISTRY_PROMISE_FIELDS:
                    brief.promised[rid] = by_id[rid]['statement']
    parts = []
    if entering:
        parts.append('\n## What holds entering the scene (from its brief)\n\n'
                     'The scene must not contradict these. They are not promises. A physical '
                     'state that the brief\'s own key actions or outcome override (the brief has a '
                     'character do what a state rules out) ended before the scene: that is '
                     'not a contradiction.\n\n'
                     + '\n'.join(entering) + '\n')
    if promises:
        parts.append("\n## The brief's promises\n\n" + '\n'.join(promises) + '\n')
    if brief.planned:
        parts.append('\n## Planned, not yet established\n\n'
                     'The brief plans these; the prose may depart from them, and a departure '
                     'is never a contradiction or a broken promise. If the scene establishes '
                     'one, add it to `kept` with the scene\'s words that establish it, copied '
                     'verbatim (a full clause or sentence).\n\n'
                     + '\n'.join(f'- {rid}: {st}' for rid, st in brief.planned.items()) + '\n')
    brief.text = ''.join(parts)
    return brief


def _sheets_text(book: Book) -> str:
    if not book.sheets:
        return ''
    from storyforge.series import SHEETS_NOTE
    return ("\n## How this scene's characters look\n\n" + SHEETS_NOTE + '\n\n'
            + '\n\n'.join(f'<reference file="{name}">\n{text.strip()}\n</reference>'
                            for name, text in book.sheets.items()) + '\n')


def _disputes_text(disputes: list[Dispute]) -> str:
    if not disputes:
        return ''
    lines = '\n'.join(f'- {d.fact_id}: the plan records "{d.statement}"; extraction read '
                      f'in this scene: "{d.claim}"' for d in disputes)
    return ('\n## Facts the plan recorded that this scene may change\n\n'
            'Extraction thinks the scene changes each of these. Rule on every one: if '
            'the scene really contradicts it, report a contradiction with `fact_id` its '
            'id, `established_scene` empty and `established_quote` its statement; if it '
            'doesn\'t (the scene adds detail, or the change is one the story shows), put '
            'its id in `cleared`.\n\n' + lines + '\n')


def _endings_text(endings: list[Dispute]) -> str:
    """The states extraction read as ending in this scene, which the plan
    sets up in it (#734): a ruling of their own, never a dispute. Empty
    without any, so the prompt is what it always was."""
    if not endings:
        return ''
    lines = '\n'.join(f'- {d.fact_id}: the plan records "{d.statement}"; extraction read '
                      f'it ending in this scene: "{d.claim}"' for d in endings)
    return ('\n## States this scene may end\n\n'
            'The plan sets each of these up in this scene, and extraction read the scene '
            'as ending it too. For each, put its id in `ended` only if the scene clearly '
            'shows that state ending (it is undone, healed, resolved or reversed in the '
            'scene\'s own words). Leave it out if the scene doesn\'t show that, or if you '
            'can\'t tell; that is not a contradiction, so don\'t report one for it.\n\n'
            + lines + '\n')


def _reading_note(reading: int) -> str:
    return ('' if reading <= 1 else
            f'\n\n(Reading {reading}: an independent check of this scene; read it afresh.)')


def prompt_content(book: Book, at: str, brief_text: str,
                   disputes: list[Dispute] | None = None,
                   reading: int = 1, endings: list[Dispute] | None = None) -> list[dict]:
    """The user message of a reading: `build_prompt`'s text, in blocks with
    cache breakpoints (#741). Each request has room for one more breakpoint
    besides the two in the system prompt and the automatic one at its end,
    the API's limit of four.

    Reading 1 breaks after the part that stays the same while a scene is
    fixed (`prompt_parts`: its brief, character sheets and scene list), so
    a re-check of rewritten prose reads that part from cache and writes
    only the prose and what follows. A later reading breaks before its
    reading note, a block of its own: everything before it is what reading
    1 just sent, so it is read from cache and only the note is written (on
    Wrath reading 2 wrote all 33k tokens of the message again, about $0.16
    a reading)."""
    stable, rest = prompt_parts(book, at, brief_text, disputes, endings)
    mark = {'type': 'ephemeral'}
    note = _reading_note(reading)
    if not note:
        return [{'type': 'text', 'text': stable, 'cache_control': mark},
                {'type': 'text', 'text': rest}]
    return [{'type': 'text', 'text': stable},
            {'type': 'text', 'text': rest, 'cache_control': mark},
            {'type': 'text', 'text': note}]


def build_prompt(book: Book, at: str, brief_text: str,
                 disputes: list[Dispute] | None = None, reading: int = 1,
                 endings: list[Dispute] | None = None) -> str:
    """The user message of a reading as the model reads it (the text of
    `prompt_content`'s blocks, joined)."""
    return ''.join(b['text'] for b in prompt_content(book, at, brief_text, disputes,
                                                     reading, endings))


def prompt_parts(book: Book, at: str, brief_text: str,
                 disputes: list[Dispute] | None = None,
                 endings: list[Dispute] | None = None) -> tuple[str, str]:
    """The user message without its reading note, in two parts. The first
    holds what a fix of the prose leaves as it was: the scene's title line,
    its brief, the cast's character sheets and the scene list (two thirds of
    the message on Wrath, mostly sheets). The second holds what a fix
    changes: the prose, the disputes and endings extraction read in it, and
    the instructions, which stay last, after everything they ask about."""
    s = book.scenes.get(at, {})
    promise_rules = '' if "## The brief's promises" not in brief_text else (
        "\n**Broken promises.** Each item under \"The brief's promises\" is a promise. "
        'Report one the scene does not deliver (kind `broken-promise`; `fact_id` the registry id, or the '
        'brief field for outcome / key_actions / key_dialogue or for an item written in '
        'words; `established_quote` the '
        'promised item; `established_scene` empty; `scene_quote` the scene\'s nearest '
        'words, or empty if nothing in the scene comes near). A close paraphrase keeps a '
        'key_dialogue promise. For each registry fact the scene must establish and does, '
        'add it to `kept` with the scene\'s words that establish it, copied verbatim (a '
        'full clause or sentence). A fact that holds entering the scene and is '
        'contradicted is a contradiction, not a broken promise: for one written in '
        'words, `fact_id` is its brief field and `established_quote` the item.\n')
    stable = f"""You are checking one scene of a novel for continuity, the way a careful reader would notice a slip.

## Scene being checked: {at}

Title: {s.get('title', '')}; POV: {s.get('pov') or '-'}; location: {s.get('location') or '-'}{'; ' + book.when(at) if book.when(at) else ''}
{brief_text}{_sheets_text(book)}
## Every scene, in reading order

{_scene_index(book, at)}
"""
    rest = f"""
## The text of {at}

{book.prose[at]}
{_disputes_text(disputes or [])}{_endings_text(endings or [])}
## What to report

**Contradictions.** Report each place where this scene contradicts something the book establishes elsewhere: in another scene (earlier or later), in the reference material, or in the ledger of recorded facts. {_reference_note(book)} Codes: PHY a physical state (injury, possession, where a person or object is), TIM time (dates, ages, elapsed time, time of day, durations), KNO who knows what, REL how people are related or connected, TRT a fixed trait (name, appearance, history, habit), WLD a rule or fact of the world, PRM a promise or threat a character made.{_calendar_note(book, at)}

{_how_to_look(book)}

{_later_note(book)}

Report only a real contradiction, both sides quoted:
- `scene_quote`: the scene's exact words that break it, copied verbatim.
- `established_scene` and `established_quote`: the other scene's id and its exact words, copied verbatim from the story so far or a tool result (or a reference file's name and its exact words, or `{CALENDAR}` and a calendar line); for a ledger fact with no scene, `established_scene` empty, `fact_id` its id and `established_quote` its statement.
- Not a contradiction: a character who lies, misremembers or is mistaken where the text signals it; a change the story shows happening; a vision, dream or story-within-the-story that the narrative frames as such; figurative language; anything you could not find established. When in doubt, leave it out: a false report costs the author more than a miss.
- Not a contradiction either: two tellings of something no scene of the book shows happening (an old story, backstory, an event before the book or off its page) that differ on who did it, how or where, when either telling is a character's words in speech. Characters tell the past their own way, and the book keeps conflicting accounts in speech as they are. Still report a character's account of an event a scene of this book shows on the page that the page contradicts, and a name, kinship, age, date or elapsed time said in speech that the book rules out.
{promise_rules}
Return every finding, and an empty list when the scene is clean."""
    return stable, rest


# ============================================================================
# The check
# ============================================================================

def _verify(f: Finding, book: Book, at: str, brief: Brief) -> str:
    """Why `f`'s quotes don't hold up ('' when they do). A broken promise
    must name a promise the brief makes: a promised registry id, or a
    promise field whose text holds its `established_quote`; under another
    id, a quote found in a promise field's text verifies it, and `fact_id`
    becomes that field."""
    if f.scene_quote and not _contains(book.prose[at], f.scene_quote):
        return 'its scene quote is not in the scene'
    if f.kind == 'broken-promise':
        if f.fact_id in brief.promised:
            return ''
        if f.fact_id in brief.fields:
            whole = any(_whole_item(i, f.established_quote)
                        for i in brief.items.get(f.fact_id, []))
            inside = (_contains(brief.fields[f.fact_id], f.established_quote)
                      and word_count(f.established_quote) >= MIN_KEPT_WORDS)
            return ('' if whole or inside
                    else f'its promised item is not in the brief\'s {f.fact_id} (a whole '
                         f'item, or {MIN_KEPT_WORDS}+ words of it)')
        # A made-up id for an item the brief does make: found when its quote
        # is one whole item, of one field only
        fields_ = [col for col, items in brief.items.items()
                   if any(_whole_item(item, f.established_quote) for item in items)]
        if len(fields_) == 1:
            f.fact_id = fields_[0]
            return ''
        return (f'{f.fact_id!r} is not a promise of this scene\'s brief'
                + (' (its quote matches items in more than one field)' if fields_ else ''))
    if not f.scene_quote:
        return 'a contradiction with no scene quote'
    if not f.established_scene and f.fact_id in brief.entering:
        return ('' if any(_whole_item(i, f.established_quote)
                          for i in brief.entering[f.fact_id])
                else f'its established quote is not an item of the brief\'s {f.fact_id}')
    name = os.path.basename(f.established_scene)
    if name == CALENDAR:
        f.established_scene = CALENDAR
        return ('' if book.in_calendar(f.established_quote)
                else 'its established quote is not a dated scene\'s line in the scene list')
    refs = {**book.reference, **book.sheets}
    if name in refs:
        f.established_scene = name
        return ('' if _contains(refs[name], f.established_quote)
                else f'its established quote is not in {name}')
    if name in REFERENCE_DOCS:
        return f'{name} was not given to the checker (missing, empty or still the template)'
    if f.established_scene:
        if f.established_scene not in book.prose:
            return f'{f.established_scene!r} is not a scene'
        if book.in_calendar(f.established_quote, f.established_scene):
            f.established_scene = CALENDAR     # its story-so-far `when`, cited as the scene
            return ''
        if not _contains(book.prose[f.established_scene], f.established_quote):
            return f'its established quote is not in {f.established_scene}'
        return ''
    row = next((r for r in book.rows if r.get('id') == f.fact_id
                and r.get('status') == 'binding'), None)
    if row is None:
        return f'it names no scene and {f.fact_id!r} is not a binding ledger fact'
    return ''


def _whole_item(item: str, quote: str) -> bool:
    """Whether `quote` is the brief item `item` (normalized), not a word or
    two found inside it. A `must:` marker (#642) on either is not part of
    the item: the check may quote a marked beat with or without it."""
    from storyforge.must import strip_marker
    quote, item = strip_marker(quote), strip_marker(item)
    return bool(quote) and normalize(item).strip(' .;') == normalize(quote).strip(' .;')


#: readings the gate takes of each scene (`check_scene(readings=)`)
GATE_READINGS = 2


def check_scene(project_dir: str, scene_id: str, *, prose: str | None = None,
                promises: bool = True, model: str | None = None,
                log_file: str = '', rows: list[dict[str, str]] | None = None,
                disputes: list[Dispute] | None = None, readings: int = 1,
                endings: list[Dispute] | None = None) -> CheckResult:
    """Check `scene_id` (its file, or `prose` in its place) against the rest
    of the book; with `promises`, against its brief too. `rows` replaces the
    ledger on disk. `disputes` are registry facts extraction says the scene
    changes: each must come back as a contradiction or `cleared`, else it is
    `unruled`. `endings` (#734) are states the plan sets up in the scene
    that extraction read as ending there: each is `ended` only when every
    reading says the scene shows it ending, and is never a finding.
    `readings` independent checks are made, one after the other,
    and their union returned (`merge_readings`); reading n > 1 logs to
    `log_file` with `.rN` before its extension.

    Raises:
        CheckError: the scene can't be checked, or a reading didn't finish
            (refusal, an API failure, a reply cut off or off-schema, too many
            tool turns); the readings already made are discarded. It carries
            the failed reading's exchange so far as `.run` when there was one.
        ValueError: `readings` is below 1.
    """
    if readings < 1:
        raise ValueError(f'readings must be at least 1, not {readings}')
    book = Book.load(project_dir, scene_id, prose, rows)
    brief = _brief(book, project_dir, scene_id) if promises else Brief()
    results = []
    for n in range(1, readings + 1):
        log = log_file
        if n > 1 and log_file:
            stem, ext = os.path.splitext(log_file)
            log = f'{stem}.r{n}{ext}'
        results.append(_check_once(book, brief, project_dir, scene_id, model=model,
                                   log_file=log, disputes=disputes, reading=n,
                                   endings=endings))
    return merge_readings(results, disputes, endings)


def _check_once(book: Book, brief: Brief, project_dir: str, scene_id: str, *,
                model: str | None, log_file: str, disputes: list[Dispute] | None,
                reading: int, endings: list[Dispute] | None = None) -> CheckResult:
    from storyforge.common import select_model
    handlers = {
        'search_manuscript': lambda a: _search(book, scene_id, a),
        'read_scene': lambda a: _read_scene(book, scene_id, a),
        'query_ledger': lambda a: _query_ledger(book, scene_id, a),
    }
    where = f'{scene_id}' + (f' (reading {reading})' if reading > 1 else '')
    try:
        run = converse(prompt_content(book, scene_id, brief.text, disputes, reading, endings),
                       model or select_model('checking'),
                       TOOLS, handlers, max_tokens=8000, max_turns=MAX_TURNS,
                       label=f'check {where}', system=_system(book),
                       output_schema=SCHEMA,
                       log_file=log_file)
    except RuntimeError as e:   # RefusalError, ToolLoopError, an API failure
        error = CheckError(f'{where}: {e}')
        error.run = getattr(e, 'run', None)
        raise error from e
    if is_truncated(run.response):
        raise CheckError(f'{where}: the checker\'s reply was cut off at max_tokens')
    try:
        data = json.loads(extract_text(run.response))
        items, kept = data['findings'], data['kept']
        # The schema requires both. A list the prompt asked for (it has
        # disputes, or endings) must be in the reply: one missing is not the
        # schema, never an empty ruling. One it didn't ask for may be
        # missing, and its ids are never read (`_rule_disputes`,
        # `result.ended` take listed ones only)
        cleared = set(data['cleared'] if disputes else data.get('cleared', []))
        ended = set(data['ended'] if endings else data.get('ended', []))
    except (ValueError, KeyError, TypeError) as e:
        raise CheckError(f'{where}: the checker\'s reply is not the schema ({e})') from e

    result = CheckResult(scene_id, run=run, unknown_brief_items=brief.unknown,
                         stale_brief_items=brief.stale)
    for item in items:
        f = Finding(**{k: (item.get(k) or '').strip() for k in
                       ('kind', 'code', 'scene_quote', 'established_scene',
                        'established_quote', 'fact_id', 'explanation')})
        if f.fact_id in brief.planned:
            # a departure from the plan, not an error (#568)
            result.plan_departures.append(f)
            continue
        f.problem = _verify(f, book, scene_id, brief)
        f.reading = reading
        (result.unverified if f.problem else result.findings).append(f)
    for k in kept:
        rid, quote = (k.get('fact_id') or '').strip(), (k.get('quote') or '').strip()
        if rid not in brief.promised and rid not in brief.planned:
            result.kept_unverified.append((rid, quote, 'not a fact the brief promises'))
        elif not _contains(book.prose[scene_id], quote):
            result.kept_unverified.append((rid, quote, 'the quote is not in the scene'))
        elif word_count(quote) < MIN_KEPT_WORDS:
            result.kept_unverified.append((rid, quote, f'fewer than {MIN_KEPT_WORDS} words'))
        else:
            result.kept.append((rid, quote))
    _rule_disputes(result, disputes,
                   {f.fact_id for f in result.findings + result.unverified}, cleared)
    result.ended = [d for d in endings or [] if d.fact_id in ended]
    return result


def _words_of(text: str) -> str:
    return ' '.join(re.findall(r"\w+", normalize(text).lower()))


def _overlap(x: str, y: str) -> bool:
    """Whether one quote is inside the other, word for word, the shorter
    `MIN_KEPT_WORDS`+ words (a word or two is in everything)."""
    wx, wy = _words_of(x), _words_of(y)
    short, long_ = sorted((wx, wy), key=len)
    return len(short.split()) >= MIN_KEPT_WORDS and f' {short} ' in f' {long_} '


#: brief fields whose promises are items in words: one field holds several
_FIELD_PROMISES = frozenset(PROMISE_FIELDS) | frozenset(REGISTRY_PROMISE_FIELDS)


def same_target(a: Finding, b: Finding, *, need_fact: bool = False) -> bool:
    """Whether two findings are about the same established thing, whatever
    the scene's words. A contradiction: the same source (scene, file or
    calendar; with none, the same ledger fact or brief field) and
    established quotes overlapping (`_overlap`), so two calendar lines, or
    two facts in one bible, are two. A broken promise: the same registry
    id, or for a brief field (several items each) the same item, word for
    word. `need_fact`: a contradiction with no source matches only on a
    fact id both name (two without one are not shown to be the same).
    `_same_finding` builds on it; so does the gate's never-worse rule
    (`gate._persists`)."""
    if a.kind != b.kind:
        return False
    if a.kind == 'broken-promise':
        if a.fact_id != b.fact_id:
            return False
        if a.fact_id not in _FIELD_PROMISES:
            return True
        ea = _words_of(a.established_quote)
        return bool(ea) and ea == _words_of(b.established_quote)
    if a.established_scene != b.established_scene:
        return False
    if not a.established_scene and (a.fact_id != b.fact_id
                                    or (need_fact and not a.fact_id)):
        return False
    return _overlap(a.established_quote, b.established_quote)


def _same_finding(a: Finding, b: Finding) -> bool:
    """Whether two readings' findings are one problem: the same code and
    `same_target`, and for a contradiction both scene quotes overlapping
    (`_overlap`), so two problems in one sentence stay two. When in doubt,
    two: a duplicate costs a line, a merge loses a problem."""
    if a.code != b.code or not same_target(a, b):
        return False
    return a.kind == 'broken-promise' or _overlap(a.scene_quote, b.scene_quote)


def _rule_disputes(out: CheckResult, disputes: list[Dispute] | None,
                   reported: set[str], cleared: set[str]) -> None:
    for d in disputes or []:
        if d.fact_id in reported:
            continue            # ruled a contradiction: a finding
        (out.cleared if d.fact_id in cleared else out.unruled).append(d)


def merge_readings(results: list[CheckResult],
                   disputes: list[Dispute] | None = None,
                   endings: list[Dispute] | None = None) -> CheckResult:
    """The union of independent readings of one scene.

    Reading 1's findings are all kept, as it made them. A later reading's
    finding that an earlier reading already made (`_same_finding`) is one
    problem, kept once: the version with the longer scene quote, since
    `gate._classify` reads that quote for "already in the scene" and a
    fragment of a changed sentence could match the old one. Findings are
    never compared within a reading. An unverified finding is dropped only
    when an earlier reading made the same one, verified or not; one
    verified in a later reading replaces the earlier unverified one.

    `kept` keeps each fact's first quote; a fact kept (verified) in any
    reading is not also listed in `kept_unverified`, which keeps one entry
    per fact. A dispute any reading reported (verified or not, before
    de-duplication) is a finding, else `cleared` when any reading cleared
    it, else `unruled`. `run` is the first reading's; `readings` counts
    every reading merged.

    Raises:
        ValueError: no results, or results of different scenes.
    """
    if not results:
        raise ValueError('merge_readings needs at least one reading')
    first = results[0]
    if any(r.scene_id != first.scene_id for r in results):
        raise ValueError(f'readings of different scenes: '
                         f'{sorted({r.scene_id for r in results})}')
    if len(results) == 1:
        return first
    out = CheckResult(first.scene_id, readings=sum(r.readings for r in results),
                      run=first.run, unknown_brief_items=first.unknown_brief_items,
                      stale_brief_items=first.stale_brief_items)
    out.findings, out.unverified = list(first.findings), list(first.unverified)
    out.plan_departures = [f for r in results for f in r.plan_departures]
    for r in results[1:]:
        earlier_found, earlier_unverified = list(out.findings), list(out.unverified)
        for f in r.findings:
            same = next((g for g in earlier_found if _same_finding(f, g)), None)
            if same is not None:
                if len(_words_of(f.scene_quote)) > len(_words_of(same.scene_quote)):
                    out.findings[out.findings.index(same)] = f
                continue
            was = next((g for g in earlier_unverified if _same_finding(f, g)), None)
            if was is not None:
                out.unverified.remove(was)
            out.findings.append(f)
        for f in r.unverified:
            if not any(_same_finding(f, g) for g in earlier_found + earlier_unverified):
                out.unverified.append(f)
    for r in results:
        for rid, quote in r.kept:
            if rid not in {k for k, _ in out.kept}:
                out.kept.append((rid, quote))
    kept_ids = {k for k, _ in out.kept}
    for r in results:
        for item in r.kept_unverified:
            if item[0] not in kept_ids | {k for k, *_ in out.kept_unverified}:
                out.kept_unverified.append(item)
    reported = {f.fact_id for r in results for f in r.findings + r.unverified}
    _rule_disputes(out, disputes, reported, {d.fact_id for r in results for d in r.cleared})
    # #734: an end is recorded only on a yes, so every reading must give it
    out.ended = [d for d in endings or []
                 if all(d.fact_id in {e.fact_id for e in r.ended} for r in results)]
    return out
