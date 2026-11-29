"""storyforge check — advisor mode: the gate on prose already written.

Usage:
    storyforge check act1-sc03                 # one scene
    storyforge check act1-sc01 act1-sc05       # a range, in reading order
    storyforge check --scenes a,b,c
    storyforge check --act 2
    storyforge check --pending                 # every scene waiting on the gate, all of them
    storyforge check --pending --stop-at-first # ... stopping at the first that fails
    storyforge check --accept act1-sc03        # accept what stopped it, then --pending
    storyforge check --unfix armour-fact       # a fixed fact that can change (#788)
    storyforge check --blocking                # only each scene's blocking, reported (#626)
    storyforge check --stage-sheet act1-sc03   # blocking by the stage sheet, not the read (#647)
    storyforge check --blocking --stage-sheet  # ... the stage sheet alone, reported
    storyforge check --questions act1-sc03     # yes/no questions alone, no open checker (#649)
    storyforge check --open act1-sc03          # the open checker alone, no questions (#738)

For prose the author wrote (rethink plan §3.2, "in advisor mode, step 3
becomes a report"): each scene, in reading order, goes through the gate
(`storyforge.gate.gate_scene`, command `advisor`): its commitments are
extracted, checked against the rest of the book and its brief, and reported.
Nothing in the prose is ever edited.

A scene that passes has its commitments committed to the ledger (and any
brief fact it was found to establish gets its quote). A scene that doesn't
pass (or can't be checked) stops only itself (#641): the ledger keeps what
it had for that scene, its findings are the report, it is listed in
`working/gate-pending.csv` (`write` won't draft a scene that depends on it
until a check or redraft passes), and the run goes on. The report is
written to `working/check-report.md` and committed with the ledger. Exit 1
when a scene did not pass, a named scene isn't one that can be checked, or
the commit fails.

A scene that passes and changed facts later scenes depend on lists those
scenes for a re-check (Phase 4, `docs/plans/2026-10-31-phase4-safe-revision-design.md`),
and they are re-checked after it, in reading order, under the cost threshold
(`gate.recheck_pending`); scenes later in this run are checked by the run
itself. `--pending` checks every scene in `working/gate-pending.csv`; one
listed for a re-check keeps the command that wrote its prose.

Cost: the threshold is one budget for the whole run (`costs.RunBudget`).
`--pending` forecasts its scenes at `gate.recheck_cost_per_scene()` before
anything is spent and exits 1 when that is over; before each scene, what
the run has spent (metered) plus the scenes left must still be within it,
or the run stops there (they stay pending; exit 1). The re-checks after a
scene get only what the run's spend and the scenes still to check leave.

Every run checks all its scenes in reading order (#641; `--keep-going`,
which used to ask for it with `--pending`, is still taken and changes
nothing) and doesn't stop at one that fails: each failure is listed
pending as above (a verified contradiction that stopped it is recorded in
`working/gate-blocked.csv`, so `--accept` works on that scene), and the run
goes on, re-check failures included. A scene committed provisionally
(`write --keep-going`) that fails again is committed provisionally again
from this run (#735), so the facts stating what stopped it are in the
ledger as disputed: before #735 they were left out. At the end a summary lists every
scene that didn't pass with its findings, the re-checks that failed or
weren't run, and the exact `storyforge check --accept a,b,c` for the
scenes this run recorded contradictions for (a scene that couldn't be
checked, or failed only on a broken `must` beat, an unverified quote, an
extraction problem or a halt, has nothing to accept and is named apart),
and it exits 1 if any didn't pass. A scene checked after an earlier one
that hadn't passed (in the run, or a re-check) and that depends on it
(`cmd_write.GateBlockers` narrowed: its facts, or its brief's) is
provisional: the ledger held that scene's earlier commitments, not its
current prose's. When it later passes, the scenes depending on facts it
changed are listed for a re-check, and its own check reads its new facts
against the later scenes. `--stop-at-first` stops the run at the first
scene that doesn't pass instead, and at a re-check left failed or unrun
before a later scene of the run, listing the rest as not checked (the
behaviour before #641).

A stop is the author's to fix or accept (Ben, 2026-11-02). `--accept SCENES`
accepts the verified contradictions that stopped each scene's last gate run
(`working/gate-blocked.csv`, `gate.accept_blocked`): they move to
`working/gate-reported.csv` as accepted, so later gate runs report them
instead of stopping, and a failed re-check is listed for a re-check again.
A fact a provisional commit recorded as disputed for one of them comes into
force (#735). No model call; it commits, and `--pending` then checks the
scenes. Only
verified contradictions a gate run recorded can be accepted: broken
`must` beats, unverified quotes, extraction problems, halts and a check
that couldn't run still have to be fixed.

A halt (a scene that changes a fixed fact) can't be accepted. When the
scene's plan calls for the change (a plan fact it sets in this scene, or a
`must:` beat; #788), the halt is reported as a likely mis-typing, never sent
to the fix. `--unfix FACTS` makes those fixed facts `state` facts (the
ledger, the audit log and its snapshot; no model call), lists the pending
scenes whose reason names them, and commits; `--pending` then checks them.

Blocking (#626, #647): the gate reads each scene's blocking alone (hands,
posture, what is worn, light) with the whole-scene blocking read by default:
`blocking.BLOCKING_READINGS` independent readings (three since #774), their
union.
`--stage-sheet` checks it with the stage sheet instead (`storyforge.stage_sheet`:
a small model records each physical action as a transition, code checks the
transitions, and a yes/no question asked twice covers the rest), saving each
scene's sheet to `working/stage-sheets/` for the next scene to carry over.
Its findings are blocking findings like the read's: they stop only their
scene, and `--accept` takes them. What it couldn't check is a NOTE.

Continuity (#648): every gated scene's typed state is read (one call on a
small model, saved to `working/typed-state/`; none on unchanged prose) and
checked by code against the book (`storyforge.continuity`): a dead
character present, an object in two hands in one scene or used after it
was given away or destroyed, knowledge before a scene shows it learned,
travel too fast for world.csv, an elapsed time against the calendar, an injured part at full strength, a name the book rules out, the
sun against `reference/world.csv`. Its findings stop the scene like any
contradiction (`--accept` takes them); what it couldn't check is a NOTE.

Questions (#649): `--questions` checks each scene against the book with
narrow yes/no questions instead of the open checker (`storyforge.questions`):
for each binding ledger fact no typed check compares (every type but
promise rows; knowledge facts someone knows are the knowledge check's) whose
subject is in the scene (its typed state's `at` records, its scenes.csv
locations, or a registry name its prose uses) or is in no registry,
Storyforge writes a question, a small model answers each twice (a third
time when the two split), and only two yeses with a quote in the scene make
a finding. The brief's promises are
asked the same way (does the scene deliver it?): two noes are a broken
promise (advisory, or blocking for a `must:` beat, which also blocks when
the answers are in doubt), and a promised registry fact found established
gets its quote filled. Model: STORYFORGE_QUESTIONS_MODEL (default the
extraction tier). It doesn't read the book, so contradictions with earlier
prose no ledger fact records, or with the bibles, aren't looked for (each
scene's report says so); the cost forecast prices the question layer
(`gate.recheck_cost_per_scene()`).

Tandem (#738), the default: each scene's gate run is checked by both the
open checker and the questions, their findings the union, each tagged in
the report with the checker that made it, and every place they rule a
dispute or an ending differently noted (`NOTE (tandem: ...)`). `check`
never fixes, so each run it makes is a first run. `--open` forces the open
checker alone, `--questions` the questions alone, for the run; the
messages pointing to `check --pending` carry the flag.

A broken promise (a brief item the prose doesn't deliver) doesn't stop a
scene (#642): the brief is a plan and the prose stands. It is reported
(ADVISORY), kept in `working/gate-advisory.csv`, and listed at the end of
the run. A `key_actions` or `key_dialogue` item the author starts with
`must:` still stops the scene when broken, and its quoted words must be in
the prose word for word; so does a promised registry fact the ledger sets
up in this scene, which only the prose can establish.
"""

from __future__ import annotations

import argparse
import os
import sys
from dataclasses import dataclass, field

from storyforge.blocking import BLOCKING_READINGS, COST_PER_READING
from storyforge.common import detect_project_root, install_signal_handlers, log, set_log_file

REPORT_PATH = 'working/check-report.md'
BLOCKING_REPORT_PATH = 'working/blocking-report.md'
#: `--blocking`'s forecast per scene: `BLOCKING_READINGS` calls on the
#: scene alone, at `blocking.COST_PER_READING` each ($0.15 at three, #774)
BLOCKING_COST_PER_SCENE = BLOCKING_READINGS * COST_PER_READING
#: `--blocking --stage-sheet`'s forecast per scene: one extraction and two
#: askings on the small model (cents; a larger STORYFORGE_STAGE_SHEET_MODEL
#: costs more)
STAGE_SHEET_COST_PER_SCENE = 0.05


def parse_args(argv):
    parser = argparse.ArgumentParser(
        prog='storyforge check',
        description='Check written scenes against the book and their briefs, '
                    'and report (advisor mode: prose is never edited).')
    parser.add_argument('positional', nargs='*', default=[],
                        help='Scene ID(s): one for a single scene, two for a range')
    parser.add_argument('--scenes', help='Comma-separated scene IDs')
    parser.add_argument('--act', '--part', help='Every scene in act N')
    parser.add_argument('--from-seq', help='From sequence number (N or N-M range)')
    parser.add_argument('--pending', action='store_true',
                        help='Every scene waiting on the gate (working/gate-pending.csv)')
    parser.add_argument('--stop-at-first', action='store_true',
                        help='Stop at the first scene that does not pass (or a re-check left '
                             'failed or unrun before a later scene), listing the rest as not '
                             'checked. By default every scene is checked in reading order: '
                             'each failure stays pending; a summary lists them, with the '
                             '--accept command for those whose verified contradictions this '
                             'run recorded; exit 1 if any failed. A result for a scene that '
                             'depends on an earlier one that failed is provisional: it is '
                             'checked against a ledger without that scene\'s current facts.')
    parser.add_argument('--keep-going', action='store_true',
                        help='Kept for scripts that pass it: checking every scene is the '
                             'default (#641)')
    parser.add_argument('--blocking', action='store_true',
                        help='Only read each scene\'s blocking (hands, sides, posture, what '
                             f'is worn, objects): {BLOCKING_READINGS} readings per scene, '
                             'no ledger, no commit. '
                             'Reports to working/blocking-report.md; exit 1 on a finding. '
                             'With no scenes named, every scene with prose.')
    parser.add_argument('--stage-sheet', action='store_true',
                        help='Check blocking with the stage sheet (a small model records '
                             'each physical action, code checks it) instead of the '
                             'whole-scene blocking read; each scene\'s sheet is saved to '
                             'working/stage-sheets/. With --blocking, the stage sheet alone. '
                             'Model: STORYFORGE_STAGE_SHEET_MODEL (default the extraction '
                             'tier).')
    from storyforge.cli import add_check_method_args
    add_check_method_args(
        parser, 'Check each scene against the book with yes/no questions from '
                'the ledger (facts no typed check compares, about who or where '
                'is in the scene; each asked twice, a third time when the two '
                'split, a finding on two yeses with the quote in the scene) and the brief\'s '
                'promises (does the scene deliver each?) alone, without the open checker. '
                'Contradictions with prose no ledger fact records are not looked '
                'for. Model: STORYFORGE_QUESTIONS_MODEL (default the extraction '
                'tier).')
    from storyforge.cli import add_extract_thinking_args
    add_extract_thinking_args(parser)
    parser.add_argument('--accept', metavar='SCENES',
                        help='Comma-separated scene IDs: accept the contradictions that '
                             'stopped each one\'s last gate run (no model call)')
    parser.add_argument('--unfix', metavar='FACTS',
                        help='Comma-separated fact IDs: make these fixed facts state facts '
                             '(they may change later in the book), for a scene halted for '
                             'changing one (no model call)')
    return parser.parse_args(argv)


def _scene_ids(args, project_dir: str) -> list[str]:
    from storyforge.cmd_write import _resolve_filter
    from storyforge.scene_filter import apply_scene_filter, build_scene_list
    metadata_csv = os.path.join(project_dir, 'reference', 'scenes.csv')
    mode, value, value2 = _resolve_filter(args)
    return apply_scene_filter(metadata_csv, build_scene_list(metadata_csv, min_words=0),
                              mode, value, value2)


def main(argv=None):
    args = parse_args(argv if argv is not None else sys.argv[1:])
    install_signal_handlers()
    project_dir = detect_project_root()
    from storyforge import gate, ledger
    from storyforge.git import commit_and_push, create_branch
    ledger.exit_if_not_migrated(project_dir)
    ledger.exit_if_unordered(project_dir)
    from storyforge.cli import check_method, extract_think
    method = check_method(args)
    flag = gate.CHECK_FLAGS[method] if method else ''
    think = extract_think(args)
    if args.unfix:
        if (args.accept or args.positional or args.scenes or args.act or args.from_seq
                or args.pending or args.keep_going or args.stop_at_first or args.stage_sheet
                or args.blocking or method or think is not None):
            log('ERROR: --unfix takes its own fact list; name nothing else with it '
                '(unfixing reads no scene).')
            sys.exit(1)
        _unfix(project_dir, [f.strip() for f in args.unfix.split(',') if f.strip()])
        return
    if args.accept:
        if (args.positional or args.scenes or args.act or args.from_seq or args.pending
                or args.keep_going or args.stop_at_first or args.stage_sheet
                or method or think is not None):
            log('ERROR: --accept takes its own scene list; name no others with it '
                '(and no --stage-sheet, --tandem, --open, --questions, --extract-thinking or '
                '--no-extract-thinking: accepting reads nothing).')
            sys.exit(1)
        _accept(project_dir, [s.strip() for s in args.accept.split(',') if s.strip()])
        return
    from storyforge.costs import exit_if_bad_threshold
    exit_if_bad_threshold()   # the re-checks and --pending's forecast check it
    if args.blocking:
        if method:
            log(f'ERROR: --blocking reads only each scene\'s blocking; {flag} checks a scene '
                f'against the book. Use one.')
            sys.exit(1)
        if args.pending or args.keep_going or args.stop_at_first:
            log('ERROR: --blocking reads the scenes you name (or every scene); it takes no '
                '--pending, --keep-going or --stop-at-first.')
            sys.exit(1)
        if think is not None:
            log(f'ERROR: --blocking makes no extraction call; '
                f'{gate.EXTRACT_THINK_FLAGS[think]} sets the gate\'s. Use one.')
            sys.exit(1)
        sys.exit(_blocking_report(args, project_dir))
    # this run only: an in-process caller after it keeps its own methods
    # and extraction thinking setting
    saved = gate.GATE_BLOCKING_METHOD
    if args.stage_sheet:
        gate.GATE_BLOCKING_METHOD = 'stage-sheet'
    try:
        with gate.forced_extract_think(think):
            if not method:
                return _check_named(args, project_dir)
            with gate.forced_check_method(method):
                return _check_named(args, project_dir)
    finally:
        gate.GATE_BLOCKING_METHOD = saved


def _check_named(args, project_dir: str):
    """`check`'s scenes (named, or `--pending`) through the gate."""
    from storyforge import gate, ledger
    from storyforge.git import commit_and_push, create_branch
    if not (args.positional or args.scenes or args.act or args.from_seq or args.pending):
        log('ERROR: name the scenes to check (an id, a range, --scenes, --act, --from-seq '
            'or --pending).')
        sys.exit(1)
    if args.pending and (args.positional or args.scenes or args.act or args.from_seq):
        log('ERROR: --pending checks the scenes waiting on the gate; name no others with it.')
        sys.exit(1)
    if args.keep_going and args.stop_at_first:
        log('ERROR: --keep-going and --stop-at-first contradict each other; checking every '
            'scene is the default, so pass --stop-at-first alone to stop at the first that '
            'fails.')
        sys.exit(1)
    keep_going = not args.stop_at_first
    log_dir = os.path.join(project_dir, 'working', 'logs')
    os.makedirs(log_dir, exist_ok=True)
    set_log_file(os.path.join(log_dir, 'check-log.txt'))

    try:
        waiting = gate.pending(project_dir)
    except gate.GateError as e:
        log(f'ERROR: {e}')
        sys.exit(1)
    if args.pending:
        try:
            has_fixes = bool(gate.source_fixes(project_dir))
        except gate.GateError:
            has_fixes = False
        if not waiting and not has_fixes:
            log('Nothing is waiting on the gate.')
            return
        in_book = ledger.scene_order(project_dir)
        gone = [s for s in waiting if s not in in_book]
        if gone:
            log(f'WARNING: {", ".join(gone)} in {gate.PENDING_PATH} are no longer scenes in '
                f'scenes.csv: not checked; remove their rows.')
        scene_ids = [s for s in waiting if s in in_book]
        # #557: the scenes listed to fix toward the source come too, once
        # their prose has changed (only a commit of other prose clears them)
        try:
            fixes = gate.source_fixes(project_dir)
        except gate.GateError as e:
            log(f'WARNING: {e}')
            fixes = {}
        unfixed = sorted(s for s in fixes if gate.source_fix_waits(project_dir, s))
        if unfixed:
            log(f'NOTE: not checked, waiting for the author to fix them toward the source '
                f'(their prose hasn\'t changed since they were listed in '
                f'{gate.SOURCE_FIX_PATH}): {", ".join(unfixed)}')
        scene_ids += [s for s in sorted(fixes, key=lambda s: in_book.get(s, 0))
                      if s in in_book and s not in unfixed and s not in scene_ids]
        scene_ids.sort(key=lambda s: in_book.get(s, 0))
        if not scene_ids:
            log('Nothing in the book is waiting on the gate.')
            return
        unknown = []
    else:
        scene_ids = _scene_ids(args, project_dir)
        unknown = [s for s in _named(args) if s not in scene_ids]
    if unknown:
        log(f'ERROR: not scenes that can be checked (no such id, or cut or merged): '
            f'{", ".join(unknown)}')
        sys.exit(1)
    order = ledger.scene_order(project_dir)
    scene_ids = sorted(scene_ids, key=lambda s: order.get(s, -1))
    missing = [s for s in scene_ids if not os.path.isfile(
        os.path.join(project_dir, 'scenes', f'{s}.md'))]
    if missing:
        log(f'ERROR: no prose for {len(missing)} scene(s): {", ".join(missing)}')
        sys.exit(1)
    if not scene_ids:
        log('ERROR: no scene matches.')
        sys.exit(1)
    # Every selection is forecast before anything is spent (#503's review:
    # a check by name, act or range skipped the threshold)
    from storyforge.costs import check_threshold, cost_threshold
    forecast = len(scene_ids) * gate.recheck_cost_per_scene()
    log(f'{len(scene_ids)} scene(s) to check, forecast about ${forecast:.2f}')
    if not check_threshold(forecast):
        log(f'ERROR: that is over the cost threshold (${cost_threshold():g}): nothing '
            f'checked. Raise STORYFORGE_COST_THRESHOLD, or check them a few at a time '
            f'with --scenes.')
        sys.exit(1)
    if not create_branch('check', project_dir):
        log('ERROR: could not create or find a branch to work on; nothing checked.')
        sys.exit(1)

    # The threshold is one budget for the run: the re-checks after a scene
    # get what the checks so far actually spent (metered) and the scenes
    # still to check leave (`costs.RunBudget`)
    from storyforge import api
    from storyforge.costs import RunBudget
    with api.metered() as meter:
        run = _check_scenes(project_dir, scene_ids, log_dir, RunBudget(meter),
                            keep_going=keep_going)

    report = run.report
    summary = _keep_going_summary(project_dir, run) if keep_going else []
    if summary:
        report += ['## Summary', ''] + summary + ['']
        for line in summary:   # before the commit: a failed commit mustn't hide it
            log(line)
    advisory = gate.advisory_summary(project_dir, scene_ids)
    if advisory:
        report += ['## Advisory', ''] + advisory + ['']
        for line in advisory:
            log(line)
    path = os.path.join(project_dir, REPORT_PATH)
    try:
        with open(path, 'w', encoding='utf-8') as f:
            f.write('\n'.join(report))
    except OSError as e:
        log(f'ERROR: could not write {REPORT_PATH} ({e}); the verdicts are in the log above.')
        report_failed = True
    else:
        log(f'Report: {path}')
        report_failed = False
    if not commit_and_push(project_dir, f'Check: {run.passed} of {len(scene_ids)} scene(s) '
                           f'passed', ['reference/commitments.csv', 'working/']):
        log('ERROR: the commit failed: the ledger and report are written but not committed.')
        sys.exit(1)
    if report_failed:
        sys.exit(1)
    if keep_going:
        if (run.failures or run.recheck_failures or run.not_rechecked or run.left_behind
                or run.over_budget):
            sys.exit(1)
        return
    if run.over_budget:
        log(f'ERROR: stopped before {run.stopped_at}: the run reached the cost threshold; '
            f'{run.passed} of {len(scene_ids)} scene(s) passed. Not checked: '
            f'{", ".join(run.unchecked)}.')
        sys.exit(1)
    if run.stopped_at:
        accept = (f', or accept its contradictions: `storyforge check --accept '
                  f'{run.stopped_at}`' if run.stopped_at in run.recorded else
                  ' (it has no verified contradiction this run recorded to accept)')
        log(f'ERROR: stopped at {run.stopped_at}, which {run.stop_why}; {run.passed} of '
            f'{len(scene_ids)} scene(s) passed. Edit it and check it again{accept}.')
        sys.exit(1)
    if run.recheck_trouble:
        log(f'ERROR: {run.passed} of {len(scene_ids)} scene(s) passed, but the '
            f'{run.recheck_trouble}; it is listed in {gate.PENDING_PATH} '
            f'(`{gate.pending_command()}`).')
        sys.exit(1)


@dataclass
class _Run:
    """What `_check_scenes` found."""
    report: list = field(default_factory=lambda: ['# Check report', ''])
    passed: int = 0
    #: the scene the run stopped at ('' when it didn't stop), and why
    stopped_at: str = ''
    stop_why: str = ''
    #: the scenes left unchecked when it stopped
    unchecked: list = field(default_factory=list)
    #: it stopped because the run reached the cost threshold
    over_budget: bool = False
    #: a re-check that failed or wasn't run (the stop-at-first run's message)
    recheck_trouble: str = ''
    #: keep going (the default): scene id → the lines saying why it didn't pass (its
    #: blocking findings, or why it couldn't be checked)
    failures: dict = field(default_factory=dict)
    #: keep going (the default): a scene whose re-check, run after one of the run's
    #: scenes passed, didn't pass → (the scene that passed, why)
    recheck_failures: dict = field(default_factory=dict)
    #: keep going (the default): the scenes listed for a re-check that weren't run (over
    #: the cost threshold) and haven't passed since
    not_rechecked: list = field(default_factory=list)
    #: keep going (the default): re-checks left unrun behind one that failed (still
    #: pending) and not passed since
    left_behind: list = field(default_factory=list)
    #: the scenes this run's own gate run recorded verified contradictions
    #: for (in working/gate-blocked.csv): the only ones `--accept` is offered
    #: for, never rows an earlier run left
    recorded: set = field(default_factory=set)
    #: keep going (the default): scene id → the earlier scene that hadn't passed when it
    #: was checked (its result is provisional)
    provisional: dict = field(default_factory=dict)


def _check_scenes(project_dir: str, scene_ids: list[str], log_dir: str, budget,
                  keep_going: bool = False) -> _Run:
    """Check `scene_ids` (in reading order) through the gate, re-checking
    after each one that passes what it listed, under the run's one cost
    budget (`budget`, a `costs.RunBudget`: the re-checks get what the run's
    spend and the scenes still to check, at `gate.recheck_cost_per_scene()`,
    leave). The forecast was checked up front; before each scene, the run's
    spend plus the scenes left must still be within the threshold, or it
    stops there (the rest stay as they were: pending ones pending).

    Without `keep_going` (`--stop-at-first`) it stops at the first scene
    that doesn't pass or can't be checked, and at a re-check left failed or
    unrun before a later scene of the run. With it (the default, #641) it
    doesn't: each failure is listed pending (and its contradictions recorded
    for `--accept`) and the run goes on; a scene checked after an earlier
    one that hadn't passed, and that depends on it (`_waits_on`), is
    `provisional`."""
    from storyforge import gate, ledger
    from storyforge.costs import check_threshold, cost_threshold
    run = _Run()
    report = run.report
    order = ledger.scene_order(project_dir)
    unsettled: list[str] = []   # scenes that didn't pass (or weren't re-checked)
    for n, scene_id in enumerate(scene_ids):
        rest = scene_ids[n + 1:]
        due = budget.committed((len(rest) + 1) * gate.recheck_cost_per_scene())
        if not check_threshold(due):
            log(f'ERROR: checking {scene_id} and the {len(rest)} scene(s) after it would '
                f'bring this run to about ${due:.2f}, over the cost threshold '
                f'(${cost_threshold():g}): stopped.')
            run.stopped_at, run.over_budget = scene_id, True
            run.unchecked = scene_ids[n:]
            report += ['## Not checked', '', f'Stopped before {scene_id}: the run reached '
                       f'the cost threshold (about ${due:.2f} with the rest). Not '
                       f'checked: {", ".join(scene_ids[n:])}.', '']
            break
        log(f'--- Checking {scene_id} ---')
        earlier = _waits_on(project_dir, scene_id,
                            [s for s in unsettled if order.get(s, -1) < order.get(scene_id, -1)])
        if earlier:
            run.provisional[scene_id] = earlier[0]
        # read again for each scene: earlier scenes' re-checks list more
        row = gate.pending(project_dir).get(scene_id, {})
        recheck = row.get('command') in (gate.RECHECK, gate.RECHECK_FAILED)
        was_provisional = row.get('command') == gate.PROVISIONAL
        # a failed scene stays listed as it was listed: a re-check keeps its
        # prose's writer
        listed_as = gate.RECHECK_FAILED if recheck else 'advisor'
        failed_here = False
        try:
            # this check's own logs: an earlier check of the scene keeps its own
            logs = gate.run_log_dir(os.path.join(log_dir, 'check'), scene_id)
            log(f'  logs: {os.path.relpath(logs, project_dir)}')
            # #620: one re-extraction when the extractor's slips alone stop it
            result, reextraction = gate.gate_unchanged(
                project_dir, scene_id, command='recheck' if recheck else 'advisor',
                log_dir=logs,
                introduced_by=gate._writer(project_dir, scene_id) if recheck else None,
                afford=lambda: check_threshold(
                    budget.committed((len(rest) + 2) * gate.recheck_cost_per_scene())))
            said = reextraction.summary() if reextraction is not None else ''
            if said:
                log(f'  {scene_id}: {said}')
        except gate.GateError as e:
            why = ' '.join(str(e).split())
            log(f'ERROR: {why}' + (f' (provisional: {earlier[0]}, earlier, has not passed)'
                                   if earlier else ''))
            report += [f'## {scene_id}: not checked', '', f'- {why}', '']
            gate.mark_pending(project_dir, scene_id, listed_as, f'not checked: {why}')
            run.failures[scene_id] = [f'could not be checked: {why}']
            failed_here = True
        else:
            lines = gate.report_lines(result)
            verdict = 'passed' if result.passed else 'did not pass'
            log(f'{scene_id}: {verdict}' + (f' (provisional: {earlier[0]}, earlier, has not '
                                            f'passed)' if earlier else ''))
            for line in lines:
                log(f'  {line}')
            if said:   # under this scene's heading (#622's review, SF-M3)
                lines = [f'NOTE (re-extraction): {said}'] + lines
            report += [f'## {scene_id}: {verdict}', ''] + [f'- {line}' for line in lines] \
                + ([] if lines else ['- nothing to report']) + ['']
            if result.passed:
                run.passed += 1
                lines, rerun = _recheck_after(project_dir, result, log_dir, set(rest), budget)
                report += lines
                if rerun is not None:
                    # a re-check deferred or left behind earlier that passed
                    # now is settled (#503's review, SF-5)
                    for s in rerun.passed:
                        for kept in (run.not_rechecked, run.left_behind, unsettled):
                            if s in kept:
                                kept.remove(s)
                    blocked = [s for s in ([rerun.failed] if rerun.failed else rerun.left)
                               if rerun.failed or rerun.over_budget]
                    if rerun.failed:
                        run.recheck_failures[rerun.failed] = (scene_id, rerun.why)
                        if rerun.result is not None and _contradictions(rerun.result):
                            run.recorded.add(rerun.failed)
                        run.left_behind += [s for s in rerun.left
                                            if s not in run.left_behind]
                    if rerun.over_budget:
                        run.not_rechecked += [s for s in rerun.left
                                              if s not in run.not_rechecked]
                    unsettled += [s for s in blocked if s not in unsettled]
                    if blocked:
                        run.recheck_trouble = (f're-check of {rerun.failed} did not pass'
                                               if rerun.failed else
                                               f're-check of {", ".join(rerun.left)} not '
                                               f'run (over the cost threshold)')
                    # a scene of this run after one left stale would be checked
                    # against a ledger missing its facts
                    order = ledger.scene_order(project_dir)
                    first = min(blocked, key=order.get) if blocked else ''
                    if (not keep_going and first
                            and any(order[s] > order[first] for s in rest)):
                        run.stopped_at = first
                        run.stop_why = ('was re-checked and did not pass' if rerun.failed
                                        else 'was not re-checked (over the cost threshold)')
            else:
                problems = gate.blocking_lines(lines)
                # #641's review (SF-2): the first findings go in the row, as
                # write's do: write names them when it drafts past this scene,
                # and the next check overwrites the report
                count = sum(1 for x in lines if not x.startswith(('NOTE', 'COMMITTED')))
                first = ' / '.join(gate._one_line(x)[:200] for x in problems[:3])
                reason = (f'{count} problem(s)'
                          + (f': {first}' + ('; ...' if len(problems) > 3 else '')
                             if first else '')
                          + f'; see {REPORT_PATH}' + (f' ({said})' if said else ''))
                gate.mark_pending(project_dir, scene_id, listed_as, reason)
                if was_provisional:
                    report += _recommit_provisional(project_dir, result, reason)
                run.failures[scene_id] = problems or ['did not pass (see the report)']
                if _contradictions(result):
                    run.recorded.add(scene_id)
                failed_here = True
        if failed_here:
            unsettled.append(scene_id)
            if not keep_going:
                run.stopped_at, run.stop_why = scene_id, 'did not pass'
        if run.stopped_at:
            if rest:
                run.unchecked = rest
                report += ['## Not checked', '', f'Stopped at {run.stopped_at}: later scenes '
                           f'would be checked against a ledger without its facts. Not '
                           f'checked: {", ".join(rest)}.', '']
            break
    return run


def _recommit_provisional(project_dir: str, result, reason: str) -> list[str]:
    """#735's repair path: a scene committed provisionally that fails its
    check again is committed provisionally again from this run
    (`gate.commit_provisional`), so the facts stating what stopped it are
    in the ledger as disputed. Before #735 they were left out, and a book
    gated then is missing them (Pandarus's death). Its listing stays
    `PROVISIONAL`; the scenes depending on what changed are listed for a
    re-check (`check --pending` runs them). Returns the report lines."""
    from storyforge import gate
    from storyforge.cmd_write import report_changes
    sid = result.scene_id
    cannot = gate.can_commit_provisionally(result)
    if not cannot:
        try:
            gate.commit_provisional(project_dir, result, f'provisional: {reason}')
        except gate.GateError as e:
            cannot = str(e)
    if cannot:
        line = (f'WARNING: {sid} keeps its earlier provisional commit; this run\'s facts '
                f'were not committed provisionally ({cannot}), so a fact an earlier commit '
                f'left out is still missing')
        log(f'  {line}')
        return [f'- {line}', '']
    lines = [f'{sid}: committed provisionally again, from this check']
    lines += [x for x in gate.report_lines(result)
              if x.startswith(('COMMITTED', 'NOTE (recorded as disputed'))]
    for x in lines:
        log(f'  {x}')
    report_changes(result)
    lines += [f'{s} listed for a re-check: {sid} changed {why}'
              for s, why in result.recheck_why.items()]
    return [f'- {x}' for x in lines] + ['']


def _waits_on(project_dir: str, scene_id: str, unsettled: list[str]) -> list[str]:
    """The scenes of `unsettled` (earlier ones of this run that didn't pass,
    or weren't re-checked) that `scene_id` depends on, so its result is
    provisional: `cmd_write.GateBlockers` narrowed (#641), the rule `write`
    and `revise` hold a scene by. When the gate's pending list can't be read,
    every one of them (WARNING)."""
    if not unsettled:
        return []
    from storyforge import gate
    from storyforge.cmd_write import GateBlockers
    try:
        holding = {b.scene_id for b in GateBlockers(project_dir, narrow=True).of(scene_id)}
    except gate.GateError as e:
        log(f'WARNING: {e}; {scene_id}\'s result is provisional on every earlier scene '
            f'that did not pass.')
        return list(unsettled)
    return [s for s in unsettled if s in holding]


def _contradictions(result) -> bool:
    """Whether a failed gate run recorded verified contradictions for
    `--accept` (`gate._note_blocked` records `result.findings`'
    contradictions)."""
    return any(f.kind == 'contradiction' for f in result.findings)


def _keep_going_summary(project_dir: str, run: _Run) -> list[str]:
    """The default (keep-going) run's closing lines: every scene that didn't pass with why,
    the re-checks that failed or didn't run, which results are provisional,
    and the exact `--accept` command for the scenes with contradictions to
    accept."""
    from storyforge import gate
    total = run.passed + len(run.failures)
    lines = [f'{run.passed} of {total} scene(s) checked passed.']
    if run.over_budget:
        lines.append(f'ERROR: stopped before {run.stopped_at} (the cost threshold); not '
                     f'checked, still pending: {", ".join(run.unchecked)}.')
    still = set(gate.pending(project_dir))   # a deferred re-check may have run since
    run.not_rechecked[:] = [s for s in run.not_rechecked if s in still]
    run.left_behind[:] = [s for s in run.left_behind if s in still]
    if not (run.failures or run.recheck_failures or run.not_rechecked or run.left_behind):
        return lines
    lines.append('ERROR: these did not pass (each stays in '
                 f'{gate.PENDING_PATH}):')
    for sid, why in run.failures.items():
        lines.append(f'  {sid}:' + (f' (provisional: checked while {run.provisional[sid]} '
                                    f'had not passed)' if sid in run.provisional else ''))
        lines += [f'    - {w}' for w in why]
    for sid, (after, why) in run.recheck_failures.items():
        lines.append(f'  {sid} (re-checked after {after} passed): {why}')
    if run.not_rechecked:
        lines.append(f'  not re-checked (over the cost threshold; still pending): '
                     f'{", ".join(run.not_rechecked)}')
    if run.left_behind:
        lines.append(f'  not re-checked (behind a re-check that failed; still pending): '
                     f'{", ".join(run.left_behind)}')
    later = [s for s in run.provisional if s not in run.failures]
    if run.provisional:
        lines.append(
            f'Provisional: {", ".join(run.provisional)} were checked after a scene earlier in '
            f'the book that had not passed, against a ledger without that scene\'s current '
            f'facts (it keeps its earlier ones, if any). Once it passes, the scenes depending '
            f'on facts it changed are listed for a re-check, and its own check reads its new '
            f'facts against them' + (f'; {", ".join(later)} passed and committed their '
                                     f'facts meanwhile' if later else '') + '.')
    try:
        recorded = gate.blocked(project_dir)
    except gate.GateError as e:
        lines.append(f'WARNING: {gate.BLOCKED_PATH} could not be read ({e}): which of them '
                     f'can be accepted is unknown.')
        return lines
    failed = list(run.failures) + list(run.recheck_failures)
    # only what this run's check recorded (SF-2): rows an earlier run left
    # for a scene this run couldn't check are stale
    acceptable = [s for s in failed if s in run.recorded and recorded.get(s)]
    to_fix = [s for s in failed if s not in acceptable]
    if acceptable:
        lines.append(f'To accept their contradictions as written (no model call; a scene with '
                     f'other problems still stops on those): '
                     f'`storyforge check --accept {",".join(acceptable)}`, then '
                     f'`{gate.pending_command()}`.')
    if to_fix:
        lines.append(f'Nothing to accept for {", ".join(to_fix)} (no verified contradiction '
                     f'stopped it in this run: a broken must beat, an unverified quote, an '
                     f'extraction problem, a halt, or a check that could not run): fix the '
                     f'scene, its brief or the book, then check it again.')
    return lines


def _recheck_after(project_dir: str, result, log_dir: str, skip: set[str], budget):
    """Re-check the scenes `result` listed (not those later in this run),
    as `write` does, under the run's one budget (`skip`, the scenes still to
    check, reserved at `gate.recheck_cost_per_scene()`). Returns the report
    lines and the `gate.Recheck` (None when nothing was pending)."""
    from storyforge import gate
    from storyforge.cmd_write import budgeted_recheck, report_changes
    report_changes(result)
    run = budgeted_recheck(project_dir, os.path.join(log_dir, 'check'), skip, budget,
                           reserved=len(skip) * gate.recheck_cost_per_scene())
    lines = [f'- {result.scene_id} changed {fid}; its dependents can\'t all be found: {why}'
             for fid, why in result.unrelated.items()]
    lines += [f'- depends on {result.scene_id} but can\'t be re-checked now: {x}'
              for x in result.not_rechecked]
    lines += [f'- dependents of {result.scene_id} matched on fewer names: {x}'
              for x in result.name_notes]
    lines += [f'- {x}' for x in result.prose_notes]
    lines += [f'- {sid} listed for a re-check: {result.scene_id} changed {why}'
              for sid, why in result.recheck_why.items()]
    lines += [f'- registry link to a commitment {result.scene_id} no longer makes: {x}'
              for x in result.dangling]
    if run is None:
        return lines + ([''] if lines else []), None
    lines += [f'- re-check passed: {s}' for s in run.passed]
    lines += [f'- {x}' for x in run.notes]
    if run.failed:
        lines.append(f'- re-check of {run.failed} did not pass: {run.why} (listed pending)')
    if run.over_budget:
        lines.append(f'- re-check of {len(run.left)} scene(s) not run: forecast '
                     f'${run.forecast:.2f} is over the cost threshold (listed pending)')
    return [f'### Re-check after {result.scene_id}', ''] + lines + [''], run


def _accept(project_dir: str, scene_ids: list[str]) -> None:
    """`--accept`: accept each scene's recorded contradictions and commit.
    A scene with nothing recorded is an error (nothing is accepted for any
    scene), so a typo can't pass silently."""
    from storyforge import gate
    from storyforge.git import commit_and_push, create_branch
    if not scene_ids:
        log('ERROR: --accept needs scene ids.')
        sys.exit(1)
    try:
        recorded = gate.blocked(project_dir)
    except gate.GateError as e:
        log(f'ERROR: {e}')
        sys.exit(1)
    missing = [s for s in scene_ids if not recorded.get(s)]
    if missing:
        log(f'ERROR: nothing to accept for {", ".join(missing)}: {gate.BLOCKED_PATH} has no '
            f'contradiction that stopped it (only a scene whose last gate run stopped on a '
            f'verified contradiction can be accepted; check it first, or fix what stopped '
            f'it). Nothing accepted.')
        sys.exit(1)
    if not create_branch('check', project_dir):
        log('ERROR: could not create or find a branch to work on; nothing accepted.')
        sys.exit(1)
    total = 0
    from storyforge import audit, ledger
    for sid in scene_ids:
        promoted: list[str] = []
        listed: list[str] = []
        notes: list[str] = []
        try:
            rows = gate.accept_blocked(project_dir, sid, promoted=promoted, listed=listed,
                                       notes=notes)
        except gate.GateError as e:
            log(f'ERROR: {sid}: {e}')
            sys.exit(1)
        total += len(rows)
        log(f'{sid}: accepted {len(rows)} contradiction(s):')
        for r in rows:
            log(f'  {r["finding"]}')
        # #735: the facts a provisional commit recorded as disputed for them
        if promoted:
            log(f'  in force now (recorded as disputed for these): {", ".join(promoted)}')
        for n in notes:
            log(f'  WARNING: {n}')
        if listed:
            log(f'  listed for a re-check (gated while those facts were held): '
                f'{", ".join(listed)}')
        try:
            still = gate.held_facts(project_dir, [sid], kin=False).get(sid, [])
            kin = gate.held_facts(project_dir, [sid], kin=True).get(sid, [])
        except gate.GateError as e:
            log(f'WARNING: {sid}: which of its facts are still disputed is unknown ({e}).')
            still, kin = [], []
        if still:
            log(f'  still disputed, for findings not accepted here (`storyforge check '
                f'--pending` gates it again): ' + '; '.join(gate._one_line(s) for s in still))
        if kin:   # #794's review CR-3: no accept brings these in
            log(f'  still disputed, stating a kinship the ledger gives otherwise (fix the '
                f'prose or the fact it disagrees with, then `storyforge check {sid}`): '
                + '; '.join(gate._one_line(s) for s in kin))
    if not commit_and_push(project_dir, f'Check: accept {total} contradiction(s) in '
                           f'{", ".join(scene_ids)}',
                           [gate.REPORTED_PATH, gate.BLOCKED_PATH, gate.PENDING_PATH,
                            f'reference/{ledger.LEDGER_FILE}', audit.LOG_PATH,
                            audit.SNAPSHOT_PATH]):
        log('ERROR: the commit failed: the files are written but not committed.')
        sys.exit(1)
    log(f'Accepted; they are reported from now on, not blocking. Check the scene(s) again: '
        f'`storyforge check --pending` (a scene that also had other problems stops on those).')


def _unfix(project_dir: str, fact_ids: list[str]) -> None:
    """`--unfix`: make `fact_ids` state facts (`audit.unfix`), name the
    pending scenes whose reason names one, and commit. A fact that isn't a
    fixed one is an error, and nothing is changed."""
    import re
    from storyforge import audit, gate, ledger
    from storyforge.git import commit_and_push, create_branch
    if not fact_ids:
        log('ERROR: --unfix needs fact ids.')
        sys.exit(1)
    # #790's review T-6: refuse before a branch is made for nothing
    try:
        bad = audit.unfix_problems(ledger.load(project_dir), fact_ids)
    except ledger.LedgerError as e:
        bad = [str(e)]
    if bad:
        log(f'ERROR: {"; ".join(bad)}. Nothing unfixed.')
        sys.exit(1)
    if not create_branch('check', project_dir):
        log('ERROR: could not create or find a branch to work on; nothing unfixed.')
        sys.exit(1)
    try:
        rows = audit.unfix(project_dir, fact_ids)
    except (audit.UnfixError, ledger.LedgerError, ValueError) as e:
        log(f'ERROR: {e}. Nothing unfixed.')
        sys.exit(1)
    for r in rows:
        log(f'{r["id"]}: now a state fact (it may change later in the book): '
            f'{r.get("statement", "")}')
    try:
        held = [sid for sid, p in gate.pending(project_dir).items()
                if any(re.search(rf'(?<![\w-]){re.escape(r["id"])}(?![\w-])', p['reason'])
                       for r in rows)]
    except gate.GateError as e:
        log(f'WARNING: which pending scenes it stopped is unknown ({e}).')
        held = None
    if not commit_and_push(project_dir, f'Check: unfix {", ".join(r["id"] for r in rows)}',
                           [f'reference/{ledger.LEDGER_FILE}', audit.LOG_PATH,
                            audit.SNAPSHOT_PATH]):
        log('ERROR: the commit failed: the files are written but not committed.')
        sys.exit(1)
    which = (f'the scene(s) it stopped ({", ".join(held)})' if held
             else 'the scene(s) it stopped (unknown: see the WARNING above)' if held is None
             else 'the scene(s) it stopped (no pending reason names it)')
    log(f'Unfixed. Check {which} again: `{gate.pending_command()}`.')


def _named(args) -> list[str]:
    """The scene ids the command line names one by one (not a range or an act)."""
    if args.scenes:
        return [s.strip() for s in args.scenes.split(',') if s.strip()]
    if len(args.positional) == 1:
        return list(args.positional)
    if len(args.positional) == 2:
        return list(args.positional)
    return []


def _blocking_report(args, project_dir: str) -> int:
    """`check --blocking` (#626): each named scene's blocking alone
    (`blocking.check_blocking`, or with `--stage-sheet` the stage sheet,
    #647, its sheets saved to working/stage-sheets/ without carrying one
    scene's into the next, since the scenes run in parallel), reported,
    nothing committed. Every scene with prose when none is named. The exit
    code: 0 clean, 1 a finding, a scene that couldn't be read, or a
    selection that isn't scenes. What the stage sheet couldn't check is
    listed as NOT CHECKED, without changing the exit code."""
    from storyforge.blocking import BlockingError, check_blocking
    from storyforge.stage_sheet import StageSheetError, check_stage_sheet
    from storyforge.world_table import WorldTableError
    from storyforge.costs import check_threshold, cost_threshold
    from storyforge.runner import run_parallel
    from storyforge import api
    from storyforge import ledger
    order = ledger.scene_order(project_dir)
    if args.positional or args.scenes or args.act or args.from_seq:
        scene_ids = _scene_ids(args, project_dir)
        unknown = [s for s in _named(args) if s not in scene_ids]
        if unknown:
            log(f'ERROR: not scenes that can be checked: {", ".join(unknown)}')
            return 1
    else:
        scene_ids = list(order)
    scene_ids = [s for s in sorted(scene_ids, key=lambda s: order.get(s, -1))
                 if os.path.isfile(os.path.join(project_dir, 'scenes', f'{s}.md'))]
    if not scene_ids:
        log('ERROR: no scene with prose matches.')
        return 1
    sheet = args.stage_sheet
    forecast = len(scene_ids) * (STAGE_SHEET_COST_PER_SCENE if sheet else BLOCKING_COST_PER_SCENE)
    how = 'with the stage sheet' if sheet else 'for blocking'
    log(f'{len(scene_ids)} scene(s) to read {how}, forecast about ${forecast:.2f}')
    if not check_threshold(forecast):
        log(f'ERROR: that is over the cost threshold (${cost_threshold():g}): nothing read.')
        return 1
    log_dir = os.path.join(project_dir, 'working', 'logs')
    os.makedirs(log_dir, exist_ok=True)

    def one(sid):
        if sheet:
            return check_stage_sheet(project_dir, sid, carry=False, save=True,
                                     log_file=os.path.join(log_dir, f'stage-{sid}.json'))
        return check_blocking(project_dir, sid,
                              log_file=os.path.join(log_dir, f'blocking-{sid}.json'))

    with api.metered() as meter:
        results = run_parallel(scene_ids, one, label='scene')
    try:
        meter.log(project_dir, 'stage-sheet' if sheet else 'blocking', '')
    except Exception as e:
        log(f'WARNING: could not log the cost of the blocking read: {e}')
    lines = ['# Blocking' + (' (stage sheet)' if sheet else ''), '']
    status = 0
    total = 0
    for sid in scene_ids:
        r = results.get(sid)
        if isinstance(r, Exception) or r is None:
            why = (r if isinstance(r, (BlockingError, StageSheetError, WorldTableError))
                   else f'{type(r).__name__}: {r}')
            lines += [f'## {sid}', '', f'- NOT READ: {why}', '']
            log(f'{sid}: NOT READ: {why}')
            status = 1
            continue
        notes = getattr(r, 'notes', [])
        if not (r.findings or r.unverified or notes):
            continue
        if r.findings or r.unverified:
            status = 1
        lines += [f'## {sid}', '']
        for f in r.findings:
            other = (f' (against "{f.established_quote}")'
                     if f.established_quote != f.scene_quote else '')
            lines.append(f'- "{f.scene_quote}"{other}: {f.explanation}')
            total += 1
        for f in r.unverified:
            lines.append(f'- UNVERIFIED ({f.problem}): "{f.scene_quote}": {f.explanation}')
            total += 1
        for note in notes:
            lines.append(f'- NOT CHECKED: {note}')
            log(f'{sid}: NOT CHECKED: {note}')
        lines.append('')
    if total == 0 and status == 0:
        lines.append('No finding, but some of it was not checked (above).'
                     if any(l.startswith('- NOT CHECKED') for l in lines)
                     else 'Every scene read holds together.')
    path = os.path.join(project_dir, BLOCKING_REPORT_PATH)
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(lines) + '\n')
    log(f'{total} blocking finding(s) in {len(scene_ids)} scene(s): {BLOCKING_REPORT_PATH}')
    return status

