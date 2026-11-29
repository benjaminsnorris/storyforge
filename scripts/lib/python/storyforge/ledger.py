"""The commitments ledger: `reference/commitments.csv`.

One store of what the book has committed to (rethink plan §3.1,
`docs/plans/2026-10-28-storyforge-rethink.md`): facts joined to scenes by
scene id. It replaces `knowledge.csv` and `physical-states.csv`; the mapping
from those files is `docs/plans/2026-10-30-ledger-migration-proposal.md`.

- `read_ledger` / `write_ledger`: pipe-delimited, LF, prose through
  `common.csv_safe`.
- `validate_ledger`: problems as strings; an empty list means checked and clean.
- `scene_order`, `active_states`, `established_before`: derived state. Per-
  character state "as of scene N" is derived, never stored.
  `drafting_slice` is a scene's share of it, for the drafting prompt.
- `load` / `save` (and `load_from` / `save_to` for a `reference/` dir): the
  project's ledger. Every write through `save`, `save_to`, `write_view` and
  `migrate_files` is appended to the audit log (`storyforge.audit`,
  `working/audit-log.csv`); `write_ledger` is the bare file writer and logs
  nothing. `load` raises `NotMigratedError` while knowledge.csv or
  physical-states.csv is still on disk, so nothing reads half the facts.
- `knowledge_view` / `physical_view` (`read_view`, `view_map`): one type's
  rows in the old files' shapes, for consumers that matched on them.
  `replace_view` / `write_view` write those shapes back, changing only that
  type's rows: every other row, and every column the view doesn't carry, is
  kept.
- `migrate_registries`: `knowledge.csv` + `physical-states.csv` to ledger rows,
  with every quirk reported rather than guessed. `regenerate_knowledge` /
  `regenerate_physical` write the old files back out of the ledger, and
  `round_trip_differences` names any line that doesn't come back unchanged
  that no quirk explains. `migrate_files` is the whole step (`storyforge
  migrate`): migrate, write, verify from the written file, remove the old
  files.
"""

from __future__ import annotations

import csv
import math
import os
import re
import threading
from dataclasses import dataclass, field

from storyforge.common import csv_safe

LEDGER_FILE = 'commitments.csv'

#: `known_by`: who knows the fact; on a `CLAIM` row, who said it (read it
#: through `speaker`, never as knowledge)
COLUMNS = [
    'id', 'scene_id', 'type', 'subject', 'statement', 'quote', 'origin',
    'status', 'mutable', 'known_by', 'supersedes', 'depends_on', 'reviewed',
    'introduced_by', 'category', 'aliases', 'resolves', 'action_gating',
]

TYPES = ('physical', 'timeline', 'knowledge', 'relationship', 'trait',
         'world', 'promise')
#: `migrated`: moved from knowledge.csv / physical-states.csv, where plan and
#: prose can't be told apart after the fact
ORIGINS = ('plan', 'prose', 'author', 'migrated')
#: `planned`: a fact a brief plans (the briefs stage's own rows, #568): not
#: established, so the checker never holds prose to it; the gate makes it
#: binding when the prose establishes it (`fill_quote`)
#: `claim` (#749): what a character says in speech about the past, not shown
#: on the page (`extract.SPEECH_CLAIM`; `speaker` is who said it): recorded
#: as their account, never binding, so no check holds a scene to it and
#: nothing supersedes or ends through it
CLAIM = 'claim'
STATUSES = ('binding', 'pending', 'rejected', 'superseded', 'planned', CLAIM)
MUTABLE = ('state', 'fixed')

#: The `reviewed` stamp of a commitment recorded as disputed, not in force
#: (status `pending`; `gate.HELD`, #735): `held:`, the `;`-joined keys of
#: what holds it, then ` ends:` and the states it ends. A key `KIN_KEY` +
#: a fact id holds it for a kinship that fact gives otherwise (#794)
HELD_STAMP, KIN_KEY = 'held:', 'kin:'


def kin_held_ids(row: dict[str, str]) -> list[str]:
    """#794: the ids of the facts whose kinship `row` disagrees with, when
    it is held as disputed for that (`KIN_KEY` keys in its `HELD_STAMP`);
    [] for any other row."""
    stamp = row.get('reviewed') or ''
    if row.get('status') != 'pending' or not stamp.startswith(HELD_STAMP):
        return []
    keys = stamp[len(HELD_STAMP):].partition(' ends:')[0]
    return [k[len(KIN_KEY):] for k in keys.split(';') if k.startswith(KIN_KEY)]

#: Free-text columns; `;`-joined id lists are the array columns
_PROSE_COLUMNS = ('statement', 'quote')
_ARRAY_COLUMNS = ('known_by', 'supersedes', 'depends_on', 'aliases')

KNOWLEDGE_COLUMNS = ['id', 'name', 'aliases', 'category', 'origin']
PHYSICAL_COLUMNS = ['id', 'character', 'description', 'category', 'acquired',
                    'resolves', 'action_gating']


#: The files the ledger replaced. Never written again.
LEGACY_FILES = ('knowledge.csv', 'physical-states.csv')


def ledger_path(project_dir: str) -> str:
    return os.path.join(project_dir, 'reference', LEDGER_FILE)


class LedgerError(RuntimeError):
    """The ledger can't be read as it is; the message says why and where."""


class NotMigratedError(LedgerError):
    """knowledge.csv or physical-states.csv is still in `reference/`."""


def file_problems(path: str) -> list[str]:
    """What stops `path` being read as the ledger, one string each: a header
    that isn't exactly COLUMNS, a row whose cell count differs from it, a
    blank id, an id on two rows. Missing file → []. Each would be silently
    "fixed" by reading and writing the file back (a column dropped, rows
    merged), so the ledger is not read until the author fixes them. A file
    that can't be opened or isn't UTF-8 is one problem, not a traceback.
    """
    if not os.path.isfile(path):
        return []
    try:
        lines, _ = _raw_lines(path)
    except UnicodeDecodeError as e:
        return [f'{os.path.basename(path)} is not UTF-8 text ({e.reason} at byte {e.start}): '
                f'save it as UTF-8']
    except OSError as e:
        return [f'{os.path.basename(path)} could not be read '
                f'({e.strerror or type(e).__name__}): check its permissions']
    return _line_problems(lines)


def _line_problems(lines: list[str]) -> list[str]:
    """`file_problems` of a ledger's lines, the header first."""
    if not lines:
        return []
    problems = []
    header = lines[0].split('|')
    if header != COLUMNS:
        unknown = [h for h in header if h not in COLUMNS]
        missing = [c for c in COLUMNS if c not in header]
        detail = '; '.join(filter(None, [
            unknown and f'columns the ledger has no place for: {", ".join(unknown)}',
            missing and f'missing columns: {", ".join(missing)}',
            not unknown and not missing and 'columns out of order or repeated']))
        problems.append(f'{LEDGER_FILE} line 1: the header must be exactly '
                        f'{"|".join(COLUMNS)} ({detail})')
        return problems
    seen: dict[str, int] = {}
    for n, line in enumerate(lines[1:], start=2):
        if not line.strip():
            continue
        cells = line.split('|')
        if len(cells) != len(COLUMNS):
            problems.append(f'{LEDGER_FILE} line {n}: {len(cells)} cells, the '
                            f'header has {len(COLUMNS)}: {line[:80]!r}')
            continue
        rid = cells[0]
        if not rid.strip():
            problems.append(f'{LEDGER_FILE} line {n}: no id: {line[:80]!r}')
        elif rid != rid.strip():
            # Writers key facts by the stripped id, so a padded one would be
            # dropped and written again as a new fact
            problems.append(f'{LEDGER_FILE} line {n}: id {rid!r} has surrounding '
                            f'whitespace')
        elif rid in seen:
            problems.append(f'{LEDGER_FILE} line {n}: id {rid!r} is also on line '
                            f'{seen[rid]}')
        else:
            seen[rid] = n
    return problems


def row_problems(rows: list[dict[str, str]]) -> list[str]:
    """What would stop `rows`, written, being read as the ledger (the id
    checks of `file_problems`: an id on two rows, a blank or padded id),
    one string each, naming the ids and the scenes whose rows have them
    (#599's review, SF-4: not line numbers in a file never written). The
    header and cell counts are `write_ledger`'s own, always right."""
    problems = []
    scenes: dict[str, list[str]] = {}
    for r in rows:
        rid = r.get('id') or ''
        scene = (r.get('scene_id') or '').strip() or 'no scene'
        if not rid.strip():
            problems.append(f'a row of {scene} has no id: '
                            f'"{" ".join((r.get("statement") or "").split())[:80]}"')
        elif rid != rid.strip():
            problems.append(f'id {rid!r} ({scene}) has surrounding whitespace')
        else:
            scenes.setdefault(rid, []).append(scene)
    problems += [f'id {rid!r} would be on {len(where)} rows (from '
                 f'{", ".join(sorted(set(where)))})'
                 for rid, where in scenes.items() if len(where) > 1]
    return problems


def legacy_files(ref_dir: str) -> list[str]:
    """The replaced files still present in `ref_dir`."""
    return [f for f in LEGACY_FILES if os.path.isfile(os.path.join(ref_dir, f))]


def not_migrated_message(ref_dir: str) -> str | None:
    """Why the registries can't be read yet, or None when they can.

    The old files alone need `storyforge migrate`. The old files beside a
    ledger are a half-finished migration or a restored file; which holds the
    truth is the author's call, so nothing reads either.
    """
    old = legacy_files(ref_dir)
    if not old:
        return None
    names = ' and '.join(f'reference/{f}' for f in old)
    if os.path.isfile(os.path.join(ref_dir, LEDGER_FILE)):
        return (f'{names} {"is" if len(old) == 1 else "are"} still present beside '
                f'reference/{LEDGER_FILE}, which replaced {"it" if len(old) == 1 else "them"}. '
                f'Check that the ledger holds every fact, then delete '
                f'{"it" if len(old) == 1 else "them"} (storyforge migrate never '
                f'overwrites an existing ledger).')
    return (f'{names} must move into reference/{LEDGER_FILE} before Storyforge '
            f'can read the knowledge facts and physical states: run '
            f'`storyforge migrate`.')


def exit_if_not_migrated(project_dir: str) -> None:
    """Stop the command (exit 1) when the registries can't be read: the old
    files are still there, or the ledger has a problem `file_problems` names."""
    try:
        load(project_dir)
    except LedgerError as e:
        from storyforge.common import log
        log(f'ERROR: {e}')
        raise SystemExit(1)


#: How many scenes without a numeric seq `exit_if_unordered` names one by one
_MAX_UNNUMBERED_NAMED = 20


def exit_if_unordered(project_dir: str) -> None:
    """Stop the command (exit 1), before any model call, when scenes.csv
    gives no single reading order: drafting reads the ledger as of each
    scene (`drafting_slice`) and the gate checks against the facts in force
    there, so without one order what came before is a guess. write, revise
    and check call it first.

    It names every problem in one pass: a missing, unreadable or empty
    scenes.csv; no id or seq column; a blank or repeated id
    (`scene_id_problems`); each scene without a numeric seq (`seq_number`);
    and each seq two scenes share (`shared_seqs`, the rule validate's
    `duplicate-seq` reads). A missing scenes.csv stops too: all three
    commands place scenes by it, and have nothing to place without it.

    `scene_order` itself still ranks tied scenes by id, without a word: the
    gate and the evals read it, and E8's thornwall trees carry a tie. The
    stop is here, at the command entry."""
    from storyforge.common import log

    def stop(*lines: str) -> None:
        for line in lines:
            log(f'ERROR: {line}')
        raise SystemExit(1)

    ref_dir = os.path.join(project_dir, 'reference')
    if not os.path.isfile(os.path.join(ref_dir, 'scenes.csv')):
        stop('reference/scenes.csv is missing, so there is no reading order: '
             'each scene\'s place in the book is its seq there.')
    try:
        header, rows = scene_rows(ref_dir)
    except (OSError, UnicodeDecodeError) as e:
        stop(f'reference/scenes.csv can\'t be read ({e}), so there is no '
             f'reading order. Save it as UTF-8 text.')
    if not header:
        stop('reference/scenes.csv is empty (no header row), so there is no '
             'reading order.')
    problems = [f'scenes.csv: {p}' for p in scene_id_problems(header, rows)]
    advice = []
    if problems:
        advice.append('Give every row of reference/scenes.csv its own id.')
    if 'id' in header and 'seq' not in header:
        problems.append('scenes.csv has no seq column, so no scene has a place')
        advice.append('Add a seq column and give every scene a number in it.')
    elif 'id' in header:
        numbered, unnumbered = [], []
        for row in rows:
            sid = row.get('id', '').strip()
            if not sid:
                continue
            try:
                seq_number(row.get('seq', ''))
                numbered.append(row)
            except ValueError:
                unnumbered.append(f'scenes.csv: {sid} has no numeric seq '
                                  f'({row.get("seq", "")!r})')
        if len(unnumbered) > _MAX_UNNUMBERED_NAMED:
            more = len(unnumbered) - _MAX_UNNUMBERED_NAMED
            unnumbered = unnumbered[:_MAX_UNNUMBERED_NAMED] + [
                f'scenes.csv: {more} more scene(s) have no numeric seq']
        problems += unnumbered
        if unnumbered:
            advice.append('Give every scene a number in seq.')
        shared = shared_seqs(numbered)
        problems += [f'scenes.csv: {", ".join(sids)} share seq {seq}, so their '
                     f'reading order is undefined.' for seq, sids in shared]
        if shared:
            advice.append('Which scene comes first is the author\'s call: decide '
                          'it, then give each scene its own number in the seq '
                          'column of reference/scenes.csv (`storyforge validate` '
                          'reports these as duplicate-seq).')
    if problems:
        stop(*problems, *advice)


def load_from(ref_dir: str) -> list[dict[str, str]]:
    """The ledger in `ref_dir`; no ledger and no old files → [].

    Raises:
        NotMigratedError: while knowledge.csv or physical-states.csv is there.
        LedgerError: when the ledger has a problem `file_problems` names.
    """
    message = not_migrated_message(ref_dir)
    if message:
        raise NotMigratedError(message)
    path = os.path.join(ref_dir, LEDGER_FILE)
    problems = file_problems(path)
    if problems:
        raise LedgerError(f'reference/{LEDGER_FILE} can\'t be read until these are '
                          f'fixed: ' + '; '.join(problems))
    return read_ledger(path)


def load(project_dir: str) -> list[dict[str, str]]:
    return load_from(os.path.join(project_dir, 'reference'))


#: Serializes save_to's read-old / write / read-back / log sequence
_SAVE_LOCK = threading.Lock()


def save_to(ref_dir: str, rows: list[dict[str, str]], *, command: str) -> None:
    """Write `ref_dir`'s ledger and append the change to the audit log.

    `command` names the writer (`hone`, `extract`, `audit`, ...): the audit
    entry of every changed or removed fact carries it, and an added fact
    with no `introduced_by` does too. The log entries are a diff of the file
    before and after the write, read back, so they record what is on disk.
    The ledger is written first: a log that can't be written is a WARNING
    and the ledger write stands (`storyforge.audit` says why). A change made
    on disk since the last logged write (by hand) is logged first, as
    `command=hand-edit`, from the snapshot `audit` keeps.

    Raises:
        LedgerError: `rows` would make a ledger `load` refuses (two rows with
            one id, a blank or padded id: `row_problems`, which names the
            ids and their scenes); nothing is written (#599).
        ValueError: a cell would break its row (`write_ledger`); nothing is
            written.
    """
    from storyforge import audit
    path = os.path.join(ref_dir, LEDGER_FILE)
    project_dir = audit.project_of(ref_dir)
    # #599: a ledger the next command can't load is never written
    lines = _ledger_lines(rows)
    problems = row_problems(rows)
    if problems:
        raise LedgerError(f'reference/{LEDGER_FILE} not written ({command}), so the next '
                          f'command can still read it: ' + '; '.join(problems))
    with _SAVE_LOCK:
        old = read_ledger(path) if os.path.isfile(path) else []
        # What changed on disk since the last logged write was not this writer
        audit.log_hand_edits(project_dir, old)
        _write_lines(path, lines)
        written = read_ledger(path)
        audit.record(project_dir, old, written, command=command)
        audit.write_snapshot(project_dir, written)


def save(project_dir: str, rows: list[dict[str, str]], *, command: str) -> None:
    save_to(os.path.join(project_dir, 'reference'), rows, command=command)


# ============================================================================
# Read and write
# ============================================================================

def _raw_lines(path: str) -> tuple[list[str], bool]:
    """A file's lines, split on newlines only (a U+2028 inside a cell is not a
    row break), and whether it had CRLF endings."""
    with open(path, newline='', encoding='utf-8') as f:
        text = f.read()
    crlf = '\r\n' in text
    text = text.replace('\r\n', '\n').replace('\r', '')
    lines = text.split('\n')
    if lines and lines[-1] == '':
        lines.pop()
    return lines, crlf


def _read_rows(path: str) -> tuple[list[str], list[dict[str, str]]]:
    """Header (stripped) and rows of a pipe-delimited CSV; missing file → empty."""
    if not os.path.isfile(path):
        return [], []
    lines, _ = _raw_lines(path)
    if not lines:
        return [], []
    # A spreadsheet export's byte-order mark would make the first column
    # `\ufeffid`, and every row would read as having no id
    header = [h.strip() for h in lines[0].lstrip('\ufeff').split('|')]
    rows = []
    for line in lines[1:]:
        if not line.strip():
            continue
        cells = line.split('|')
        rows.append({h: (cells[i] if i < len(cells) else '')
                     for i, h in enumerate(header)})
    return header, rows


def read_ledger(path: str) -> list[dict[str, str]]:
    """The ledger's rows, every column present ('' when absent)."""
    _, rows = _read_rows(path)
    return [{c: row.get(c, '') for c in COLUMNS} for row in rows]


def write_ledger(path: str, rows: list[dict[str, str]]) -> None:
    """Write the ledger: COLUMNS order, LF, one physical line per row. A
    cell that would break its row raises before anything is written."""
    _write_lines(path, _ledger_lines(rows))


def _ledger_lines(rows: list[dict[str, str]]) -> list[str]:
    """The lines `write_ledger` writes for `rows`, the header first."""
    return ['|'.join(COLUMNS)] + ['|'.join(_cell(row, c) for c in COLUMNS) for row in rows]


def _write_lines(path: str, lines: list[str]) -> None:
    """Write `lines` to `path` whole or not at all (#599's review, T-6): to
    a temporary file beside it, then moved over it, so a write that fails
    part-way (a full disk) leaves the file as it was."""
    import tempfile
    directory = os.path.dirname(path) or '.'
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=f'.{os.path.basename(path)}.',
                               suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', newline='', encoding='utf-8') as f:
            f.write(''.join(line + '\n' for line in lines))
        if os.path.exists(path):
            os.chmod(tmp, os.stat(path).st_mode & 0o7777)
        else:
            umask = os.umask(0)
            os.umask(umask)
            os.chmod(tmp, 0o666 & ~umask)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def _cell(row: dict, column: str) -> str:
    value = row.get(column, '') or ''
    if column in _PROSE_COLUMNS:
        # Only a value that would break the row is collapsed: one read from
        # the file goes back as it was
        return csv_safe(value) if ('|' in value or '\n' in value
                                   or '\r' in value) else value
    # Ids, enums and `;` lists: a `|` or newline here is corrupt data, and
    # collapsing it would hide that
    if '|' in value or '\n' in value or '\r' in value:
        raise ValueError(f'{row.get("id", "?")}: {column} holds a "|" or a '
                         f'line break: {value!r}')
    return value


# ============================================================================
# Typed views: one type's rows in the old files' shapes
# ============================================================================

#: View columns per type. A physical view's `character` is the subject id.
VIEW_COLUMNS = {'knowledge': KNOWLEDGE_COLUMNS, 'physical': PHYSICAL_COLUMNS}

#: `introduced_by` of the rubric pass (extract phase 4).
COMMITMENTS_PASS = 'commitments'

#: Every `introduced_by` that writes commitments rather than registry facts:
#: the rubric pass and the gate, which tags a row with the command that wrote
#: the prose (`docs/plans/2026-10-30-gate-ledger-design.md`). Their knowledge
#: and physical facts are not registry entries: briefs don't reference them
#: by id, so the views leave them out and view writes leave them as they are.
#: Any other value, blank included (a hand-added row), is a registry fact.
COMMITMENT_WRITERS = (COMMITMENTS_PASS, 'draft', 'redraft', 'revise', 'advisor', 'recheck')


def speaker(row: dict) -> str:
    """Who said a `CLAIM` row (#749: its `known_by`); '' for any other row,
    whose `known_by` is who knows it."""
    return (row.get('known_by') or '').strip() if row.get('status') == CLAIM else ''


def is_commitment(row: dict) -> bool:
    """Whether `row` is a commitment (what the prose said), not a registry
    fact (what a brief can name)."""
    return (row.get('introduced_by') or '').strip() in COMMITMENT_WRITERS


def _in_view(row: dict, type_: str) -> bool:
    return row.get('type') == type_ and not is_commitment(row)


def view(rows: list[dict[str, str]], type_: str) -> list[dict[str, str]]:
    """`type_`'s registry rows in its view's columns, in ledger order."""
    file = _FILE_OF[type_]
    return [{c: _old_cells(r, file, 'standard')[c] for c in VIEW_COLUMNS[type_]}
            for r in rows if _in_view(r, type_)]


def knowledge_view(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    """Knowledge facts as id / name / aliases / category / origin (the scene)."""
    return view(rows, 'knowledge')


def physical_view(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    """Physical states as id / character / description / category /
    acquired / resolves / action_gating. `character` is the subject id, or,
    for a subject the migration couldn't resolve (blank), the name it kept
    in aliases."""
    return view(rows, 'physical')


def read_view(ref_dir: str, type_: str) -> list[dict[str, str]]:
    return view(load_from(ref_dir), type_)


def view_map(ref_dir: str, type_: str) -> dict[str, dict[str, str]]:
    """id → view row of `type_`."""
    return {r['id']: r for r in read_view(ref_dir, type_) if r['id']}


#: Which ledger column each view column is
_VIEW_TO_LEDGER = {
    'knowledge': {'name': 'statement', 'aliases': 'aliases', 'category': 'category',
                  'origin': 'scene_id'},
    'physical': {'character': 'subject', 'description': 'statement',
                 'category': 'category', 'acquired': 'scene_id',
                 'resolves': 'resolves', 'action_gating': 'action_gating'},
}


def _from_view(type_: str, cells: dict) -> dict[str, str]:
    """The ledger columns a view row sets (the view's inverse)."""
    def get(column):
        return (cells.get(column) or '').strip()
    if type_ == 'knowledge':
        origin = get('origin')
        return {'statement': get('name'), 'aliases': get('aliases'),
                'category': get('category'),
                'scene_id': '' if origin in _NO_SCENE_ORIGINS else origin}
    return {'subject': get('character'), 'statement': get('description'),
            'category': get('category'), 'scene_id': get('acquired'),
            'resolves': get('resolves'), 'action_gating': get('action_gating')}


def replace_view(rows: list[dict[str, str]], type_: str,
                 view_rows: list[dict[str, str]], *, origin: str,
                 introduced_by: str) -> list[dict[str, str]]:
    """The ledger with `type_`'s rows replaced by `view_rows`.

    Rows of every other type, and commitments (`is_commitment`),
    stay as they are, where they are. A `type_` row whose id is still in
    `view_rows` keeps its place and every column the view doesn't carry
    (quote, known_by, status, ...), and only the cells whose view value
    changed are rewritten; one whose id is gone is dropped. A new id becomes
    a binding `state` fact with `origin` and `introduced_by`, placed after
    the type's last row.

    Raises:
        ValueError: if a new id is already a fact of another type (the ledger
            would hold one id twice), or `introduced_by` is a commitment
            writer (its rows would drop out of the view it just wrote).
    """
    if introduced_by.strip() in COMMITMENT_WRITERS:
        raise ValueError(f'{introduced_by!r} writes commitments, not registry facts: '
                         f'a view write needs a registry writer\'s name')
    wanted: dict[str, dict] = {}
    for vr in view_rows:
        rid = (vr.get('id') or '').strip()
        if rid:
            wanted[rid] = vr
    out: list[dict[str, str]] = []
    placed: set[str] = set()
    insert_at = None
    for row in rows:
        if not _in_view(row, type_):
            out.append(row)
            continue
        vr = wanted.get(row.get('id', ''))
        if vr is None or row['id'] in placed:
            continue
        # Only the cells the writer changed: an untouched row goes back as it
        # was (whitespace, a `backstory` scene_id, a name kept in aliases)
        current = view([row], type_)[0]
        mapped = _from_view(type_, vr)
        updated = dict(row)
        for vcol, lcol in _VIEW_TO_LEDGER[type_].items():
            # Compared stripped, as `_from_view` writes them: a writer that
            # strips a cell hasn't changed it (and a blank subject shown as
            # its kept alias must not become that name)
            if (vr.get(vcol) or '').strip() != current[vcol].strip():
                updated[lcol] = mapped[lcol]
        out.append(updated)
        placed.add(row['id'])
        insert_at = len(out)
    other_ids = {r.get('id', '') for r in rows if not _in_view(r, type_)}
    new = []
    for rid, vr in wanted.items():
        if rid in placed:
            continue
        if rid in other_ids:
            raise ValueError(f'{rid}: already in {LEDGER_FILE} as another type '
                             f'of fact (or a commitment); a {type_} fact needs '
                             f'its own id')
        row = _base_row(rid, type_)
        row.update(origin=origin, introduced_by=introduced_by)
        row.update(_from_view(type_, vr))
        new.append(row)
    if insert_at is None:
        insert_at = len(out)
    return out[:insert_at] + new + out[insert_at:]


def write_view(ref_dir: str, type_: str, view_rows: list[dict[str, str]], *,
               origin: str, introduced_by: str, command: str | None = None) -> None:
    """Replace `type_`'s rows in `ref_dir`'s ledger (see `replace_view`).

    The change is audit-logged under `command`, which defaults to
    `introduced_by` (the writer's name either way)."""
    rows = load_from(ref_dir)
    new = replace_view(rows, type_, view_rows, origin=origin,
                       introduced_by=introduced_by)
    if new != rows:
        save_to(ref_dir, new, command=command or introduced_by)


def fill_quote(rows: list[dict[str, str]], fact_id: str, quote: str) -> bool:
    """Set registry fact `fact_id`'s `quote` to `quote` if the cell is blank,
    in place; True if it was set. A quote already there is never replaced
    (False). This is the only change the gate makes to a registry row: a
    brief's promised fact, confirmed in the prose, gains its evidence
    (`docs/plans/2026-10-30-gate-ledger-design.md`).

    The quote is not checked against the prose here: the gate passes only
    quotes `quotes.quote_in` found in the scene (whole words, quote marks,
    dashes and spacing normalized), of at least `checker.MIN_KEPT_WORDS`.

    Raises:
        ValueError: `fact_id` is not in `rows`; is a commitment, not a binding
            knowledge or physical registry fact (what a brief can name); or
            `quote` is blank.
    """
    if not quote.strip():
        raise ValueError(f'{fact_id}: no quote to fill')
    row = next((r for r in rows if r.get('id') == fact_id), None)
    if row is None:
        raise ValueError(f'{fact_id}: not in {LEDGER_FILE}')
    if is_commitment(row):
        raise ValueError(f'{fact_id}: a commitment, not a registry fact; its quote '
                         f'is the one extraction recorded')
    if row.get('status') not in ('binding', 'planned') or row.get('type') not in VIEW_COLUMNS:
        raise ValueError(f'{fact_id}: not a binding knowledge or physical registry fact '
                         f'(status {row.get("status")!r}, type {row.get("type")!r})')
    if row.get('status') == 'planned':
        # the prose established the plan: it is a fact now (#568)
        row['status'] = 'binding'
        row['quote'] = ' '.join(quote.split())
        return True
    if (row.get('quote') or '').strip():
        return False
    row['quote'] = ' '.join(quote.split())
    return True


def alias_map(view_rows: list[dict[str, str]]) -> dict[str, str]:
    """Lowercased id, name and alias → id, like `enrich.load_alias_map` on a
    view (a physical view has no name: its map is its ids)."""
    out: dict[str, str] = {}
    for row in view_rows:
        rid = (row.get('id') or '').strip()
        if not rid:
            continue
        name = (row.get('name') or '').strip()
        if name:
            out[name.lower()] = rid
        out[rid.lower()] = rid
        for alias in (row.get('aliases') or '').split(';'):
            if alias.strip():
                out[alias.strip().lower()] = rid
    return out


# ============================================================================
# Validation
# ============================================================================

def validate_ledger(rows: list[dict[str, str]], *,
                    scene_ids: set[str] | None = None,
                    character_ids: set[str] | None = None) -> list[str]:
    """Every problem in the ledger, one string each.

    `scene_ids` / `character_ids`: when given, `scene_id`, `resolves` and a
    physical row's `subject` are checked against them; when None, those
    checks are not run (the caller says so if it matters).
    """
    problems: list[str] = []
    ids: dict[str, int] = {}
    for n, row in enumerate(rows, start=2):
        rid = row.get('id', '').strip()
        where = f'line {n}' + (f' ({rid})' if rid else '')
        if not rid:
            problems.append(f'{where}: no id')
        elif rid in ids:
            problems.append(f'{where}: id also on line {ids[rid]}')
        else:
            ids[rid] = n
        for column, allowed in (('type', TYPES), ('origin', ORIGINS),
                                ('status', STATUSES), ('mutable', MUTABLE)):
            value = row.get(column, '').strip()
            if value not in allowed:
                problems.append(f'{where}: {column} {value!r} is not one of '
                                f'{", ".join(allowed)}')
        if not row.get('statement', '').strip():
            problems.append(f'{where}: no statement')
        gating = row.get('action_gating', '').strip()
        if gating not in ('', 'true', 'false'):
            problems.append(f'{where}: action_gating {gating!r} is not true or false')
        if scene_ids is not None:
            sid = row.get('scene_id', '').strip()
            if sid and sid not in scene_ids:
                problems.append(f'{where}: scene_id {sid!r} is not a scene')
            resolves = row.get('resolves', '').strip()
            if resolves and resolves != 'never' and resolves not in scene_ids:
                problems.append(f'{where}: resolves {resolves!r} is not a scene '
                                f'or "never"')
        if (character_ids is not None and row.get('type') == 'physical'
                and row.get('subject', '').strip() not in character_ids):
            problems.append(f'{where}: subject {row.get("subject", "")!r} is not '
                            f'a character id')
        if row.get('status', '').strip() == CLAIM:
            # #749's review TD-3: a claim is the prose's, said by one
            # character, and links to nothing
            if not is_commitment(row):
                problems.append(f'{where}: a claim, but not a commitment (introduced_by '
                                f'{row.get("introduced_by", "")!r})')
            if len(_split(row.get('known_by', ''))) != 1:
                problems.append(f'{where}: a claim names {len(_split(row.get("known_by", "")))} '
                                f'speakers in known_by, not one')
            for column in ('supersedes', 'resolves'):
                if row.get(column, '').strip():
                    problems.append(f'{where}: a claim with {column} '
                                    f'{row.get(column, "").strip()!r}; a claim changes no fact')
    for n, row in enumerate(rows, start=2):
        for column in ('supersedes', 'depends_on'):
            for ref in _split(row.get(column, '')):
                if ref not in ids:
                    problems.append(f'line {n} ({row.get("id", "")}): {column} '
                                    f'names {ref!r}, which is not in the ledger')
    return problems


def _split(value: str) -> list[str]:
    return [v.strip() for v in (value or '').split(';') if v.strip()]


#: The columns whose cells name other facts by id
LINK_COLUMNS = ('supersedes', 'depends_on')


def linked_ids(rows: list[dict[str, str]]) -> set[str]:
    """Every id a row of `rows` names in a link (`LINK_COLUMNS`), there or
    not: a new fact must never take one (#599's review, TD-1), or the link
    would land on it."""
    return {ref for r in rows for col in LINK_COLUMNS for ref in _split(r.get(col, ''))}


# ============================================================================
# Derived state
# ============================================================================

def seq_number(text) -> float:
    """A scene's `seq` as a number: the one conversion `scene_order`,
    `shared_seqs`, validate and cleanup use, so they can't drift apart.

    Raises:
        ValueError: if `text` is blank, not a number, or not finite (`nan`
            and `inf` would sort nowhere in particular).
    """
    value = float(str(text if text is not None else '').strip())
    if not math.isfinite(value):
        raise ValueError(f'seq {text!r} is not a finite number')
    return value


def scene_rows(ref_dir: str) -> tuple[list[str], list[dict[str, str]]]:
    """scenes.csv's header and every row as written: split on `|` with no
    quoting (project CSVs never quote, so a `"` in a title is just a
    character), the byte-order mark stripped, and a duplicated id kept as
    two rows. `scene_order`, `shared_seqs` and `scene_id_problems` read
    scenes.csv this one way. Missing file → ([], [])."""
    return _read_rows(os.path.join(ref_dir, 'scenes.csv'))


def scene_id_problems(header: list[str], rows: list[dict[str, str]]) -> list[str]:
    """What keeps `scene_rows` from giving each scene one place: no id
    column, a row with a blank id (`scene_order` skips it), an id on two
    rows (the later row's seq wins). One string each; [] when clean. validate
    (`scene-ids`) and `exit_if_unordered` both report these."""
    if not header:
        return []
    if 'id' not in header:
        return ['reference/scenes.csv has no id column, so no scene has a place']
    problems = []
    counts: dict[str, int] = {}
    for row in rows:
        sid = row.get('id', '').strip()
        if sid:
            counts[sid] = counts.get(sid, 0) + 1
        else:
            problems.append(f'a row has no id (seq {row.get("seq", "").strip()!r}, '
                            f'title {csv_safe(row.get("title", "").strip())!r})')
    problems += [f'{sid} is on {n} rows' for sid, n in counts.items() if n > 1]
    return problems


def shared_seqs(rows: list[dict[str, str]]) -> list[tuple[str, list[str]]]:
    """The seqs two or more of `rows` (from `scene_rows`) share, as
    (each spelling joined by " / ", sorted scene ids), in reading order.
    validate's `duplicate-seq`, cleanup's `DUPLICATE_SEQ` and the
    write/revise/check stop (`exit_if_unordered`) all read this one rule.

    Every row with an id counts, whatever its status: `scene_order` ranks
    every row (a cut scene's facts still sit at its position), so a tie with
    a cut or unwritten scene is still an order nobody chose. Two rows with
    one id count as two (`scene_id_problems` reports the id). Seqs compare
    through `seq_number`, so "4" and "4.0" tie, as they do in `scene_order`;
    a non-numeric seq ties only with the same text, and a blank seq or a
    blank id is never part of a tie (`scene_order` and `scene_id_problems`
    report those).
    """
    groups: dict[tuple, tuple[set[str], list[str]]] = {}
    for row in rows:
        sid = row.get('id', '').strip()
        seq = row.get('seq', '').strip()
        if not sid or not seq:
            continue
        try:
            key: tuple = (0, seq_number(seq))
        except ValueError:
            key = (1, seq)
        spellings, sids = groups.setdefault(key, (set(), []))
        spellings.add(seq)
        sids.append(sid)
    return [(' / '.join(sorted(spellings)), sorted(sids))
            for _, (spellings, sids) in sorted(groups.items()) if len(sids) > 1]


def scene_order(project_dir: str) -> dict[str, int]:
    """Scene id → reading position, from `reference/scenes.csv`'s `seq`.

    Raises:
        ValueError: if a scene's `seq` is missing or not a number (the order
            would be a guess).
    """
    _, rows = scene_rows(os.path.join(project_dir, 'reference'))
    keyed = []
    for row in rows:
        sid = row.get('id', '').strip()
        if not sid:
            continue
        try:
            keyed.append((seq_number(row.get('seq', '')), sid))
        except ValueError:
            raise ValueError(f'scenes.csv: {sid} has no numeric seq '
                             f'({row.get("seq", "")!r})') from None
    return {sid: i for i, (_, sid) in enumerate(sorted(keyed))}


def active_states(rows: list[dict[str, str]], scene_id: str,
                  order: dict[str, int], *, subject: str | None = None,
                  entering: bool = False) -> list[dict[str, str]]:
    """The binding `state` facts in force after `scene_id` (or entering it).

    A fact is in force from its `scene_id` until it is superseded by a fact
    established no later than the point asked about, or until its `resolves`
    scene. A state resolves *in* that scene: entering it the state still
    holds, after it the state is gone. A fact whose scene isn't in `order`
    (blank, `backstory`, a renamed scene) holds from before the first scene.

    Unlike `elaborate`'s state-disappearance check, which lets a state recur
    after its one `resolves` scene, a resolved fact stays resolved here: a
    state that returns is a new fact with its own `scene_id`.

    Raises:
        KeyError: if `scene_id` is not in `order`.
    """
    at = order[scene_id]
    point = at - 0.5 if entering else at

    def pos(sid: str) -> float:
        return order.get(sid.strip(), -1)

    live = [r for r in rows
            if r.get('status') == 'binding' and r.get('mutable') == 'state'
            and (subject is None or r.get('subject') == subject)
            and pos(r.get('scene_id', '')) <= point]
    superseded = {old for r in live for old in _split(r.get('supersedes', ''))}
    out = []
    for r in live:
        if r['id'] in superseded:
            continue
        resolves = r.get('resolves', '').strip()
        if resolves and resolves != 'never' and resolves in order \
                and order[resolves] <= point:
            continue
        out.append(r)
    return out


def established_before(rows: list[dict[str, str]], scene_id: str,
                       order: dict[str, int], *,
                       type_: str | None = None) -> list[dict[str, str]]:
    """Binding facts established in a scene before `scene_id`, in reading order.

    For offering a scene's prompt only what the book has already shown: a
    fact established in this scene or later is left out, so a re-extraction
    can't read ahead (F-123). A fact with no scene in `order` is left out too;
    the caller decides whether backstory belongs.
    """
    at = order[scene_id]
    found = [r for r in rows
             if r.get('status') == 'binding'
             and (type_ is None or r.get('type') == type_)
             and r.get('scene_id', '').strip() in order
             and order[r['scene_id'].strip()] < at]
    return sorted(found, key=lambda r: order[r['scene_id'].strip()])


# ============================================================================
# Phase 4: what depends on a fact (docs/plans/2026-10-31-phase4-safe-revision-design.md)
# ============================================================================

@dataclass
class Dependents:
    """`dependents`' answer."""
    #: the later scenes to re-check, in reading order
    scenes: list[str] = field(default_factory=list)
    #: fact id → why its dependents can't all be found: not in the rows
    #: given, its scene isn't in the book, or no subject (its scenes are
    #: then a guess by type, already in `scenes`): the caller reports it
    unrelated: dict[str, str] = field(default_factory=dict)
    #: scene → why it is in `scenes` (#632): the first changed fact that
    #: listed it and the rule, e.g. `f-id (same subject: hank)`, so the
    #: author can see what a re-check cascade came from
    why: dict[str, str] = field(default_factory=dict)


#: #632: the types `dependents(narrow=True)` takes as about the same respect
#: of a subject: where someone is and when (physical, timeline), who they
#: are to others and what they are like (trait, relationship). A knowledge
#: fact is compatible with every type (knowing anything about the subject);
#: a fixed fact (`mutable` fixed) with every type too, as before
_TYPE_GROUPS = ({'physical', 'timeline'}, {'trait', 'relationship'})


#: #632: the types whose name mentions `dependents(narrow=True)` still
#: counts: what someone knows, and who someone is to another (a relationship
#: names its other party: shared-dark's "Ostrowski has daughters Brianna and
#: Madison" is the re-check-set eval's one hit for Madison's fact)
_MENTIONING_TYPES = ('knowledge', 'relationship')


def _compatible(f: dict[str, str], r: dict[str, str]) -> bool:
    """Whether `r`'s type may depend on `f`'s, for `dependents(narrow=True)`."""
    a, b = f.get('type') or '', r.get('type') or ''
    if a == b or 'knowledge' in (a, b) or (f.get('mutable') or '') == 'fixed':
        return True
    return any(a in g and b in g for g in _TYPE_GROUPS)


NAME_REGISTRIES = ('characters.csv', 'locations.csv')


def subject_names(project_dir: str) -> tuple[dict[str, set[str]], list[str]]:
    """Subject id (normalized) → the names and aliases `characters.csv` and
    `locations.csv` give it (normalized), for `dependents`' mention match,
    and what can't be read, for the caller to report: a registry that is
    missing or has no `id` column only narrows the match to ids. A subject
    not in either registry is matched by its id alone.

    A character's `name` of two or more words is also given surname first
    (`surname_first`: "Erdel, Tam", as casualty lists, records and rolls
    write it; #677, where a scene that named Tam Erdel only that way had
    his facts left unasked). Only a character's name: a place, an alias
    ("the old woman") or an id reversed is ordinary prose ("the road,
    north"; #726's review).

    Raises:
        OSError, UnicodeDecodeError: a registry that exists but can't be read.
    """
    names: dict[str, set[str]] = {}
    notes = []
    for registry in NAME_REGISTRIES:
        header, rows = _read_rows(os.path.join(project_dir, 'reference', registry))
        if not header:
            notes.append(f'reference/{registry} is missing or empty: its names and aliases '
                         f'are not matched, only subject ids')
            continue
        if 'id' not in header:
            notes.append(f'reference/{registry} has no id column: its names and aliases '
                         f'are not matched, only subject ids')
            continue
        for row in rows:
            rid = _norm(row.get('id', ''))
            if rid:
                names.setdefault(rid, set()).update(
                    _norm(n) for n in [row.get('name', '')] + _split(row.get('aliases', ''))
                    if _norm(n))
                if registry == 'characters.csv':
                    inverted = surname_first(row.get('name', ''))
                    if inverted:
                        names[rid].add(inverted)
    return names, notes


def surname_first(name: str) -> str:
    """A person's name of two or more words, surname first and normalized
    ("Tam Erdel" → "erdel, tam"; "Anne Smith-Jones" → "smith jones, anne",
    the surname split on spaces before `_norm` turns its hyphen into one),
    or '' for one that isn't a full name: a single word, one starting with
    "the" or a title ending in a period ("Dr. Hayle"; "Captain Tam Erdel"
    becomes "erdel, captain tam", which never matches). A particle stays
    with the given names ("Anne de Bourgh" → "bourgh, anne de"), so "de
    Bourgh, Anne" isn't matched; nor is a comma with no space after it."""
    words = (name or '').split()
    if len(words) < 2 or words[0].casefold() == 'the' or words[0].endswith('.'):
        return ''
    return _norm(f'{words[-1]}, {" ".join(words[:-1])}')


_MIN_PHRASE = 3


def _norm(text: str) -> str:
    """Case folded, hyphens as spaces, spacing collapsed: how statements,
    ids and names are compared."""
    return ' '.join((text or '').casefold().replace('-', ' ').split())


def _phrases(subject: str, names: dict[str, set[str]]) -> set[str]:
    """How a statement can name `subject` (normalized): its id and its
    registry names (a character's also surname first, `subject_names`),
    each without a leading "the"; a phrase shorter than three characters is
    too loose to match on."""
    out = set()
    for p in {subject} | names.get(subject, set()):
        if p.startswith('the '):
            p = p[4:]
        if len(p) >= _MIN_PHRASE:
            out.add(p)
    return out


def phrase_pattern(phrases) -> re.Pattern | None:
    """A pattern matching any of `phrases` (normalized) as whole words in
    normalized text (`_norm`), longest first; None for no phrases."""
    phrases = sorted(phrases, key=len, reverse=True)
    # (?<!\w)…(?!\w), not \b: a name may begin or end with punctuation
    return (re.compile(r'(?<!\w)(?:' + '|'.join(re.escape(p) for p in phrases) + r')(?!\w)')
            if phrases else None)


def _mentions(statement: str, subject: str, names: dict[str, set[str]],
              cache: dict[str, re.Pattern | None]) -> bool:
    """Whether `statement` names `subject` (normalized) as a whole word."""
    if not subject:
        return False
    if subject not in cache:
        cache[subject] = phrase_pattern(_phrases(subject, names))
    pattern = cache[subject]
    return bool(pattern and pattern.search(_norm(statement)))


def name_index(names: dict[str, set[str]]) -> dict[str, set[str]]:
    """Each phrase a subject can be named by (`_phrases`: its id, names and
    aliases, a leading "the" dropped) → the subject ids it names. A phrase
    naming two or more is a shared name (#746: Homer's two Ajaxes, several
    Pisanders, "son of Atreus" for both Atreides): it alone can't say which
    of them is meant."""
    out: dict[str, set[str]] = {}
    for sid in names:
        for p in _phrases(sid, names):
            out.setdefault(p, set()).add(sid)
    return out


def named_by(name: str, index: dict[str, set[str]]) -> set[str]:
    """The subject ids `name` (any case, hyphens or spacing; a leading
    "the" dropped) names exactly through `index` (`name_index`): one id,
    several for a shared name, none for a name no subject has."""
    key = _norm(name)
    return set(index.get(key.removeprefix('the ')) or index.get(key) or ())


def dependents(rows: list[dict[str, str]], fact_ids: list[str] | set[str],
               order: dict[str, int], *, names: dict[str, set[str]],
               narrow: bool = False, guess: bool = True) -> Dependents:
    """The scenes after each of `fact_ids` whose binding facts depend on it,
    in reading order: the re-check set when those facts change (design §1,
    derived from the ledger, decided by Ben 2026-10-31).

    A binding fact in a later scene depends on fact F when it
    - supersedes F or names it in `depends_on`, or
    - is about the same `subject` (non-blank, any case), in any type, or,
      for a knowledge fact, its subject is one of F's `known_by`, or
    - names F's subject in its statement, or F's statement names its
      subject (by id, or by a registry name or alias in `names`, from
      `subject_names`, a character's name also surname first; `{}`
      matches ids only; case, hyphens and spacing
      aside, as whole words), or
    - when F has no subject (and, for knowledge, no `known_by`): is of
      F's type. F is then in `.unrelated` still, since a type is a guess
      at what it is about;
    and the scene F's `resolves` names (the scene that ends it) depends on F,
    as does a later scene with a fact held as disputed against F's kinship
    (`kin_held_ids`, #794's review SF-1: it comes into force, or stays held,
    when F changes).
    "Later" is after F's scene; a fact with no scene (backstory) is before
    every scene. Over-includes by design: a needless check costs a call, a
    missed scene is a silent hole (the re-check-set eval, #473, measured
    the misses the narrower rule of #466 made). Removed facts must be in
    `rows` (pass the old rows with the new ones). A scene may have no prose
    yet: the caller skips those.

    `narrow` (#632, the gate's re-check after a commit: one scene's few
    reworded facts about a main character re-listed most of the book) keeps
    the links, the end and a fact with no subject as above, and narrows the
    rest: the same subject (or `known_by`) counts only in a compatible type
    (`_compatible`: the same type, a knowledge fact on either side, a fixed
    F, or physical/timeline, trait/relationship), and a name mention, either
    way, only when the later fact is a knowledge or relationship fact
    (`_MENTIONING_TYPES`). Measured on the re-check-set eval with the
    rejection path switched to it (2026-11-08): recall unchanged (0.931,
    the same 27 of 29 cases), mean set 8.45 → 6.62 scenes, control
    inclusion 0.82 → 0.75; with mentions in knowledge facts alone, recall
    fell to 0.897. The eval gates the wide rule, which a rejection (`audit
    --mark rejected`) keeps.

    `guess=False` (#641's review, TD-2: `cmd_write.GateBlockers` weighing
    a brief's facts, whose knowledge facts have no subject) drops the type
    guess: a fact with no subject is matched only by its links, its end and
    its statement naming a later fact's subject.

    `.why` names, for each scene, the first fact and rule that listed it."""
    cache: dict[str, re.Pattern | None] = {}
    wanted = set(fact_ids)
    out = Dependents()
    targets = [r for r in rows if r.get('id') in wanted]
    for missing in sorted(wanted - {r.get('id') for r in targets}):
        out.unrelated[missing] = 'not in the ledger rows given'
    scenes: set[str] = set()
    for f in targets:
        sid = (f.get('scene_id') or '').strip()
        if sid and sid not in order:
            out.unrelated[f['id']] = f'its scene {sid!r} is not in scenes.csv'
            continue
        after = order[sid] if sid else -1
        ends = (f.get('resolves') or '').strip()
        if ends in order and order[ends] > after:
            scenes.add(ends)
            out.why.setdefault(ends, f'{f["id"]} (it ends it)')
        subject = _norm(f.get('subject', ''))
        keys = {(f.get('subject') or '').strip().casefold()} - {''}
        if f.get('type') == 'knowledge':
            keys |= {k.casefold() for k in _split(f.get('known_by', ''))}
        if not keys:
            out.unrelated[f['id']] = (
                f'no subject: every later scene with a binding '
                f'{f.get("type") or "typeless"} fact is taken as depending on it'
                if guess else
                'no subject: only its links, its end and its statement are matched')
        for r in rows:
            rs = (r.get('scene_id') or '').strip()
            if r is f or rs not in order or order[rs] <= after or rs in scenes:
                continue
            if f['id'] in kin_held_ids(r):
                # #794's review SF-1: a fact held as disputed against F's
                # kinship comes into force, or stays held, when F changes
                scenes.add(rs)
                out.why.setdefault(rs, f'{f["id"]} ({r["id"]} is held as disputed against '
                                       f'its kinship)')
                continue
            if r.get('status') != 'binding':
                continue
            rule = _depends(f, r, keys, subject, names, cache, narrow, guess)
            if rule:
                scenes.add(rs)
                out.why.setdefault(rs, f'{f["id"]} ({rule})')
    out.scenes = sorted(scenes, key=order.get)
    return out


def _depends(f: dict[str, str], r: dict[str, str], keys: set[str], subject: str,
             names: dict[str, set[str]], cache: dict[str, re.Pattern | None],
             narrow: bool, guess: bool = True) -> str:
    """The rule by which later fact `r` depends on `f` ('' when none), for
    `dependents`."""
    if f['id'] in _split(r.get('supersedes', '')) + _split(r.get('depends_on', '')):
        return f'{r["id"]} links to it'
    rsubject = (r.get('subject') or '').strip().casefold()
    if rsubject in keys and (not narrow or _compatible(f, r)):
        return f'same subject: {rsubject}'
    if guess and not keys and r.get('type') == f.get('type'):
        return f'no subject, same type: {r.get("type") or "typeless"}'
    if narrow and r.get('type') not in _MENTIONING_TYPES:
        return ''
    if _mentions(r.get('statement', ''), subject, names, cache):
        return f'{r["id"]} names {subject}'
    if _mentions(f.get('statement', ''), _norm(r.get('subject', '')), names, cache):
        return f'it names {r.get("subject", "").strip()}'
    return ''


def _ends_elsewhere(row: dict[str, str]) -> str:
    """The scene that ends `row`'s state, when another scene does ('' else)."""
    ends = (row.get('resolves') or '').strip()
    return '' if ends in ('', 'never', (row.get('scene_id') or '').strip()) else ends


def fact_key(row: dict[str, str]) -> tuple[str, str, str]:
    """Subject, type and statement (case, spacing and end punctuation
    aside): two rows with the same key state the same fact."""
    statement = ' '.join((row.get('statement') or '').lower().split()).rstrip(' .;')
    return ((row.get('subject') or '').strip().casefold(), row.get('type') or '', statement)


def _fact_key(row: dict[str, str]) -> tuple[str, str, str, str]:
    return fact_key(row) + (_ends_elsewhere(row),)


def changed_facts(old: list[dict[str, str]], new: list[dict[str, str]]) -> list[str]:
    """The ids of facts in `old` with no fact of the same subject, type,
    statement (case and spacing aside) and end in another scene (`resolves`)
    in `new`, then those in `new` with no match in `old` (design §2): what a
    scene's re-extraction changed. A state a later scene ended counts as
    changed when the new row lost that end.

    Not covered here, for the caller: the ends this scene sets on earlier
    rows (`ended_by` before and after), and ids (a new row's id can differ
    from the old one's for the same fact, so links must follow the match,
    not the id)."""
    old_keys = {_fact_key(r) for r in old}
    new_keys = {_fact_key(r) for r in new}
    return ([r['id'] for r in old if _fact_key(r) not in new_keys]
            + [r['id'] for r in new if _fact_key(r) not in old_keys])


def ended_by(rows: list[dict[str, str]], scene_id: str) -> set[str]:
    """Ids of the rows whose state `scene_id` ends (`resolves`), other than
    its own: compare before and after a scene's re-extraction."""
    return {r['id'] for r in rows if (r.get('resolves') or '').strip() == scene_id
            and (r.get('scene_id') or '').strip() != scene_id}


@dataclass
class DraftingSlice:
    """What drafting `scene_id` must agree with (rethink plan §3.1, §3.3)."""
    #: subject id → its `fixed` facts established before the scene, or with a
    #: blank scene (backstory), and not superseded by then; in reading order
    fixed: dict[str, list[dict[str, str]]] = field(default_factory=dict)
    #: subject id → its `state` facts in force entering the scene
    #: (`active_states(entering=True)`: a state the scene itself supersedes
    #: is still in force entering it), in reading order
    states: dict[str, list[dict[str, str]]] = field(default_factory=dict)
    #: binding facts established in the scene itself, by its plan or by
    #: prose it already has
    scene: list[dict[str, str]] = field(default_factory=list)
    #: binding facts whose `scene_id` is neither blank nor a scene (a renamed
    #: or deleted scene): when they hold can't be told, so they are left out
    #: and the caller names them
    unplaced: list[dict[str, str]] = field(default_factory=list)


def drafting_slice(rows: list[dict[str, str]], scene_id: str,
                   order: dict[str, int], subjects: list[str]) -> DraftingSlice:
    """The binding facts about `subjects` (the scene's characters and its
    location) as of entering `scene_id`, and the facts the scene itself
    established.

    A fact is filed under its subject when that is one of `subjects`, else
    under the first of `subjects` in its `known_by` (a character's knowledge
    about someone off stage), else not at all (an object, someone off stage
    whom no one here knows about). Each fact appears once: a fact
    established in the scene goes to `scene` only. Unlike `active_states`,
    a fact whose `scene_id` is not blank and not a scene is not treated as
    backstory (it may be a later scene, renamed): it goes to `unplaced`.

    Raises:
        KeyError: if `scene_id` is not in `order`.
    """
    at = order[scene_id]
    binding, out = [], DraftingSlice()
    for r in rows:
        if r.get('status') != 'binding':
            continue
        sid = r.get('scene_id', '').strip()
        if sid and sid not in order:
            out.unplaced.append(r)
        else:
            binding.append(r)

    def pos(r: dict) -> int:
        return order.get(r.get('scene_id', '').strip(), -1)

    superseded = {old for r in binding if pos(r) <= at
                  for old in _split(r.get('supersedes', ''))}

    def owner(r: dict) -> str | None:
        if r.get('subject', '') in subjects:
            return r['subject']
        knowers = _split(r.get('known_by', ''))
        return next((s for s in subjects if s in knowers), None)

    for r in binding:
        if r.get('scene_id', '').strip() == scene_id:
            out.scene.append(r)
    earlier = sorted((r for r in binding if r.get('mutable') == 'fixed'
                      and pos(r) < at and r['id'] not in superseded),
                     key=pos)
    for r in earlier:
        who = owner(r)
        if who:
            out.fixed.setdefault(who, []).append(r)
    for r in sorted(active_states(binding, scene_id, order, entering=True), key=pos):
        who = owner(r)
        if who:
            out.states.setdefault(who, []).append(r)
    return out


# ============================================================================
# Migration from knowledge.csv and physical-states.csv
# ============================================================================

@dataclass
class Quirk:
    """Something the migration couldn't carry over as is, for the author.

    A quirk with a `column` names one cell: the old file had `old` there and
    the ledger gives back `new`. The round trip accepts exactly that change
    and no other.
    """
    file: str      # 'knowledge.csv' or 'physical-states.csv'
    kind: str
    row_id: str    # '' for a file-level quirk
    detail: str
    column: str = ''
    old: str = ''
    new: str = ''

    def __str__(self) -> str:
        return (f'{self.file}' + (f' {self.row_id}' if self.row_id else '')
                + f': {self.detail}')


@dataclass
class Migration:
    rows: list[dict[str, str]] = field(default_factory=list)
    quirks: list[Quirk] = field(default_factory=list)
    #: Problems that stop the migration (the old files must stay)
    errors: list[str] = field(default_factory=list)


#: Knowledge `origin` values that mean "before the story", not a scene
_NO_SCENE_ORIGINS = ('backstory', 'before')

_FILE_OF = {'knowledge': 'knowledge.csv', 'physical': 'physical-states.csv'}


def migrate_registries(ref_dir: str) -> Migration:
    """Ledger rows from `ref_dir`'s knowledge.csv and physical-states.csv.

    Nothing is written. Every change from the old data is a `Quirk`. A
    duplicate id whose rows differ, a row with more cells than the header,
    or a column the ledger has no place for is an error, since keeping
    either version would be a guess.
    """
    result = Migration()
    scene_ids = set(_ids(os.path.join(ref_dir, 'scenes.csv')))
    for file in _FILE_OF.values():
        path = os.path.join(ref_dir, file)
        if os.path.isfile(path):
            _migrate_file(ref_dir, file, path, scene_ids, result)
    seen: dict[str, str] = {}
    for row in result.rows:
        other = seen.get(row['id'])
        if other is not None:
            result.errors.append(f'id {row["id"]!r} is in both {other} and '
                                 f'{_FILE_OF[row["type"]]}')
        seen[row['id']] = _FILE_OF[row['type']]
    return result


def _ids(path: str) -> list[str]:
    _, rows = _read_rows(path)
    return [r.get('id', '').strip() for r in rows if r.get('id', '').strip()]


def _base_row(rid: str, type_: str) -> dict[str, str]:
    row = {c: '' for c in COLUMNS}
    row.update(id=rid, type=type_, origin='migrated', status='binding',
               mutable='state', introduced_by='migration')
    return row


def _old_rows(path: str, file: str, result: Migration):
    """(header, layout, [(id, cells by column)]) of an old file, with its
    structural quirks and errors recorded. `layout`: 'standard', 'fact'
    (lantern-folk) or 'slug' (understory); None when it can't be migrated."""
    lines, crlf = _raw_lines(path)
    if not lines:
        return [], None, []
    if crlf:
        result.quirks.append(Quirk(file, 'crlf', '', 'CRLF line endings (the '
                                   'ledger writes LF)'))
    raw_header = lines[0].split('|')
    header = [h.strip() for h in raw_header]
    if raw_header != header:
        result.quirks.append(Quirk(file, 'header', '',
                                   f'header {lines[0]!r} has stray whitespace'))
    known = KNOWLEDGE_COLUMNS + ['fact'] if file == 'knowledge.csv' else PHYSICAL_COLUMNS
    extra = [h for h in header if h not in known]
    if extra or 'id' not in header:
        result.errors.append(f'{file}: columns the ledger has no place for: '
                             f'{", ".join(extra) or "(no id column)"}')
        return header, None, []
    rows = []
    for n, line in enumerate(lines[1:], start=2):
        if not line.strip():
            continue
        cells = line.split('|')
        if len(cells) > len(header):
            result.errors.append(f'{file} line {n}: {len(cells)} cells, the '
                                 f'header has {len(header)}: {line[:80]!r}')
            continue
        by_col = {h: (cells[i] if i < len(cells) else '') for i, h in enumerate(header)}
        rid = by_col['id'].strip()
        if not rid:
            result.errors.append(f'{file} line {n}: no id: {line[:80]!r}')
            continue
        rows.append((rid, by_col))
    layout = 'standard'
    if file == 'knowledge.csv' and 'fact' in header:
        layout = 'fact'
        result.quirks.append(Quirk(file, 'fact-column', '',
                                   'statements taken from the `fact` column'))
        for rid, cells in rows:
            if cells.get('name', '').strip():
                result.errors.append(f'{file} {rid}: both `fact` and `name` hold '
                                     f'text; which is the statement is a guess')
    elif file == 'knowledge.csv' and rows and all(
            _is_slug(c.get('name', '')) and _split(c.get('aliases', ''))
            for _, c in rows):
        layout = 'slug'
        result.quirks.append(Quirk(
            file, 'slug-names', '',
            '`name` holds slugs: statements taken from the first alias, and '
            'each slug kept as the first alias'))
    return header, layout, rows


def _dedupe(rows, file, result):
    """Drop exact duplicate rows (reported); a differing duplicate is an error."""
    kept: dict[str, dict] = {}
    for rid, cells in rows:
        if rid in kept:
            if kept[rid] == cells:
                result.quirks.append(Quirk(file, 'duplicate', rid,
                                           'exact duplicate row dropped'))
            else:
                result.errors.append(f'{file}: id {rid!r} is on two rows that differ')
            continue
        kept[rid] = cells
    return list(kept.items())


def _migrate_file(ref_dir, file, path, scene_ids, result):
    header, layout, rows = _old_rows(path, file, result)
    if layout is None:
        return
    characters = {}
    if file == 'physical-states.csv':
        from storyforge.enrich import load_alias_map
        characters = load_alias_map(os.path.join(ref_dir, 'characters.csv'))
    for rid, cells in _dedupe(rows, file, result):
        clean = {}
        for column, value in cells.items():
            clean[column] = value.strip()
            if column != 'id' and value != value.strip():
                result.quirks.append(Quirk(
                    file, 'whitespace', rid, f'{column}: surrounding whitespace '
                    f'removed', column=column, old=value, new=value.strip()))
        if rid != cells['id']:
            result.quirks.append(Quirk(file, 'whitespace', rid, 'id: surrounding '
                                       'whitespace removed', column='id',
                                       old=cells['id'], new=rid))
        if file == 'knowledge.csv':
            result.rows.append(_knowledge_row(rid, clean, layout, scene_ids, file, result))
        else:
            result.rows.append(_physical_row(rid, clean, characters, scene_ids, file, result))


def _knowledge_row(rid, cells, layout, scene_ids, file, result):
    row = _base_row(rid, 'knowledge')
    row['category'] = cells.get('category', '')
    aliases = cells.get('aliases', '')
    if layout == 'fact':
        row['statement'] = cells.get('fact', '')
    elif layout == 'slug':
        row['statement'] = _split(aliases)[0]
        aliases = f'{cells["name"]};{aliases}'
    else:
        row['statement'] = cells.get('name', '')
    row['aliases'] = aliases
    origin = cells.get('origin', '')
    if origin in _NO_SCENE_ORIGINS or not origin:
        result.quirks.append(Quirk(
            file, 'no-scene', rid,
            f'origin {origin!r} names no scene: scene_id left blank'
            if origin else 'no origin: scene_id left blank',
            column='origin', old=origin, new=''))
    else:
        row['scene_id'] = origin
        if origin not in scene_ids:
            result.quirks.append(Quirk(
                file, 'unknown-scene', rid,
                f'origin {origin!r} is not a scene id (renamed or removed '
                f'scene?): kept as scene_id'))
    return row


def _physical_row(rid, cells, characters, scene_ids, file, result):
    row = _base_row(rid, 'physical')
    name = cells.get('character', '')
    subject = characters.get(name.lower(), '')
    if not subject:
        # Kept in aliases so the name isn't lost; validate reports the row
        result.quirks.append(Quirk(
            file, 'unresolved-character', rid,
            f'character {name!r} is not in characters.csv (name, id or '
            f'alias): subject left blank, the name kept in aliases'))
    elif subject != name:
        result.quirks.append(Quirk(
            file, 'character-id', rid, f'character {name!r} is written as its '
            f'id {subject!r}', column='character', old=name, new=subject))
    row['subject'] = subject
    if not subject and name:
        row['aliases'] = name
    row['statement'] = cells.get('description', '')
    row['category'] = cells.get('category', '')
    row['scene_id'] = cells.get('acquired', '')
    row['resolves'] = cells.get('resolves', '')
    row['action_gating'] = cells.get('action_gating', '')
    for column, sid in (('acquired', row['scene_id']), ('resolves', row['resolves'])):
        if sid and sid != 'never' and sid not in scene_ids:
            result.quirks.append(Quirk(file, 'unknown-scene', rid,
                                       f'{column} {sid!r} is not a scene id: kept'))
    return row


def _is_slug(value: str) -> bool:
    value = value.strip()
    return bool(value) and ' ' not in value and value == value.lower()


# ============================================================================
# Round trip
# ============================================================================

def regenerate_knowledge(rows: list[dict[str, str]]) -> str:
    """knowledge.csv's text (standard columns), written back out of the ledger."""
    lines = ['|'.join(KNOWLEDGE_COLUMNS)]
    for r in rows:
        if r.get('type') == 'knowledge':
            cells = _old_cells(r, 'knowledge.csv', 'standard')
            lines.append('|'.join(cells[c] for c in KNOWLEDGE_COLUMNS))
    return '\n'.join(lines) + '\n'


def regenerate_physical(rows: list[dict[str, str]]) -> str:
    """physical-states.csv's text, written back out of the ledger (with the
    character as its id)."""
    lines = ['|'.join(PHYSICAL_COLUMNS)]
    for r in rows:
        if r.get('type') == 'physical':
            cells = _old_cells(r, 'physical-states.csv', 'standard')
            lines.append('|'.join(cells[c] for c in PHYSICAL_COLUMNS))
    return '\n'.join(lines) + '\n'


def _old_cells(row: dict, file: str, layout: str) -> dict[str, str]:
    """A ledger row in the old file's columns (the migration, inverted)."""
    if file == 'physical-states.csv':
        # A subject that couldn't be resolved keeps its name in aliases
        return {'id': row['id'], 'character': row['subject'] or row['aliases'],
                'description': row['statement'], 'category': row['category'],
                'acquired': row['scene_id'], 'resolves': row['resolves'],
                'action_gating': row['action_gating']}
    cells = {'id': row['id'], 'name': row['statement'], 'aliases': row['aliases'],
             'category': row['category'], 'origin': row['scene_id'], 'fact': ''}
    if layout == 'fact':
        cells.update(fact=row['statement'], name='')
    elif layout == 'slug':
        slug, _, rest = row['aliases'].partition(';')
        cells.update(name=slug, aliases=rest)
    return cells


def round_trip_differences(ref_dir: str, migration: Migration) -> list[str]:
    """Every cell of the old files that doesn't come back from the ledger
    unchanged and that no quirk names. Empty means the round trip holds.

    Each old row is written back in its own file's columns and compared cell
    by cell. A cell quirk accepts exactly its `old` → `new` change; an exact
    duplicate row compares against the one ledger row it became. Rows the
    ledger lost or gained, and a change of order, are differences too.
    """
    out = []
    for type_, file in _FILE_OF.items():
        path = os.path.join(ref_dir, file)
        if not os.path.isfile(path):
            continue
        scratch = Migration()
        header, layout, rows = _old_rows(path, file, scratch)
        if layout is None:
            out += [f'{e} (not migrated)' for e in scratch.errors]
            continue
        accepted = {(q.row_id, q.column): (q.old, q.new)
                    for q in migration.quirks if q.file == file and q.column}
        ledger_rows = [r for r in migration.rows if r.get('type') == type_]
        by_id = {r['id']: r for r in ledger_rows}
        for rid, cells in rows:
            new = by_id.get(rid)
            if new is None:
                out.append(f'{file} {rid}: missing from the ledger')
                continue
            back = _old_cells(new, file, layout)
            if layout == 'slug' and _split(back['aliases'])[:1] != [new['statement']]:
                # The statement is the first alias, so a changed one shows only here
                out.append(f'{file} {rid}: statement {new["statement"]!r} is not '
                           f'the first alias')
            for column in header:
                old_value, new_value = cells[column], back[column]
                if old_value == new_value or accepted.get((rid, column)) == (
                        old_value, new_value):
                    continue
                out.append(f'{file} {rid}: {column} {old_value!r} came back as '
                           f'{new_value!r}')
        old_ids = list(dict.fromkeys(rid for rid, _ in rows))
        new_ids = [r['id'] for r in ledger_rows]
        for rid in new_ids:
            if rid not in old_ids:
                out.append(f'{file} {rid}: in the ledger but not in the old file')
        if [i for i in new_ids if i in old_ids] != [i for i in old_ids if i in new_ids]:
            out.append(f'{file}: rows came back in a different order')
    return out


# ============================================================================
# The migration step (storyforge migrate)
# ============================================================================

@dataclass
class FileMigration:
    """What `migrate_files` did. `status`: 'skip' (no old files), 'stopped'
    (nothing changed; `problems` says why), 'dry-run' or 'done'."""
    status: str
    rows: list[dict[str, str]] = field(default_factory=list)
    quirks: list[Quirk] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)


def migration_blockers(ref_dir: str) -> tuple[Migration | None, list[str]]:
    """Run the migration without writing: (migration, problems that stop it).

    None when there is nothing to migrate. A ledger already beside the old
    files stops it: merging into an existing ledger would be a guess.
    """
    old = legacy_files(ref_dir)
    if not old:
        return None, []
    if os.path.isfile(os.path.join(ref_dir, LEDGER_FILE)):
        return None, [not_migrated_message(ref_dir)]
    migration = migrate_registries(ref_dir)
    problems = list(migration.errors)
    if not problems:
        problems = round_trip_differences(ref_dir, migration)
    return migration, problems


def migrate_files(ref_dir: str, *, dry_run: bool = False) -> FileMigration:
    """Move knowledge.csv and physical-states.csv into commitments.csv.

    Stops, changing nothing, on a migration error, on a ledger that already
    exists, or when the round trip doesn't hold. Otherwise writes the ledger,
    checks the round trip again from the written file (a cell the writer
    changed shows there), and only then deletes the old files. Idempotent:
    with no old files it is a skip.
    """
    old = legacy_files(ref_dir)
    if not old:
        return FileMigration('skip')
    migration, problems = migration_blockers(ref_dir)
    if problems:
        return FileMigration('stopped', problems=problems,
                             quirks=migration.quirks if migration else [])
    result = FileMigration('dry-run' if dry_run else 'done', rows=migration.rows,
                           quirks=migration.quirks)
    if dry_run:
        result.removed = old
        return result
    # #599's review (TD-5): the migration's rows pass the ledger's id
    # checks too, or nothing is written
    problems = row_problems(migration.rows)
    if problems:
        result.status, result.problems = 'stopped', problems
        return result
    path = os.path.join(ref_dir, LEDGER_FILE)
    write_ledger(path, migration.rows)
    written = Migration(read_ledger(path), migration.quirks, migration.errors)
    problems = round_trip_differences(ref_dir, written)
    if problems:
        os.remove(path)
        result.status, result.problems = 'stopped', problems
        return result
    for file in old:
        os.remove(os.path.join(ref_dir, file))
    result.removed = old
    # One summary entry, not one per row (`storyforge.audit` says why)
    from storyforge import audit
    audit.record_migration(audit.project_of(ref_dir), migration.rows, old)
    audit.write_snapshot(audit.project_of(ref_dir), read_ledger(path))
    return result
