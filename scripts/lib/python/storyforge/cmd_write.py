"""storyforge write — Autonomous scene drafting.

Drafts scenes one at a time in reading order (rethink plan §3.3), each
from its brief and the ledger as of that scene, and gates each before the
next (plan §3.2, `storyforge.gate`): its facts are extracted and checked
against the book and its brief, fixed if needed (up to `gate.FIX_ROUNDS`
times), and committed to the ledger only when clean. A scene that still fails is kept and listed in
`working/gate-pending.csv`; it stops only itself (#641): a later scene
that depends on it (its facts, or its brief's, `GateBlockers`) waits, and
the others are drafted, each with a WARNING naming the earlier scenes it
was drafted past. With `--keep-going` (#556) a scene stopped only by the
check's findings is committed provisionally (`gate.commit_provisional`),
so the scenes that depend on it are drafted too. A redraft that passes
re-checks the later scenes depending on what it changed (Phase 4,
`gate.recheck_pending`). The gate checks with both checkers by default
(`tandem`, #738): the open checker and the question layer on each scene's
first run, the question layer alone on the re-checks after a fix, the open
checker's findings standing where the fix left their words alone and asked
again where it didn't (a re-check that would read the fix's words against
nothing gets one fresh open reading beside them, #793). With `--questions`
(#649) or `--open` every gate run the command makes (first runs, re-gates
after a fix, re-checks) uses that checker alone (`gate.forced_check_method`,
for the run only, as `check` sets it); the forecast prices the method
(`gate.write_gate_cost_per_scene()`), and the messages pointing to
`check --pending` carry its flag. Coaching levels coach and strict write
briefs or constraints, not prose, and are not gated; only they take
`--batch` (every scene at once through the Batch API). Prose is never
drafted in parallel: on E4, drafting every scene at once (no earlier prose,
no gate) gave CP10k 13.7 against 1.8 and 5.3 sequential and gated (rethink
plan Phase 3: parallel stays only if equal).

Usage:
    storyforge write                        # Draft all remaining scenes
    storyforge write act1-sc01              # Draft a single scene
    storyforge write act1-sc01 act1-sc15    # Draft a range (by position)
    storyforge write --act 2                # Draft all scenes in act 2
    storyforge write --dry-run act1-sc01    # Build prompt and forecast, no API call
    storyforge write --keep-going           # Commit a gate failure provisionally, so its dependents draft too
    storyforge write --session --questions  # Gate with yes/no questions alone (#649)
    storyforge write --session --open       # Gate with the open checker alone (#738)
    storyforge write --coaching coach --batch --act 2   # briefs via the Batch API
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time

from storyforge.common import (
    detect_project_root, log, set_log_file, read_yaml_field,
    rewrite_preserving_newlines, select_model, get_coaching_level,
    install_signal_handlers,
)
from storyforge.git import (
    create_branch, ensure_branch_pushed, create_draft_pr, commit_and_push,
    update_pr_task, run_review_phase,
)
from storyforge.cli import apply_coaching_override
from typing import NamedTuple
from storyforge.api import (
    invoke_to_file, extract_text, extract_text_from_file, extract_usage,
    calculate_cost_from_usage, submit_batch, poll_batch, download_batch_results,
    stop_problem, fallback_model, is_refusal, RefusalError, report_fallback_replies,
)
from storyforge.costs import (
    check_threshold, cost_threshold, exit_if_bad_threshold, log_operation,
    print_summary,
)
from storyforge.scene_filter import build_scene_list, apply_scene_filter
from storyforge.csv_cli import get_field, update_field
from storyforge.illustrations import count_prose_words, read_scene_prose, read_scene_raw
from storyforge.scene_layout import sentence_lines


def parse_args(argv):
    parser = argparse.ArgumentParser(
        prog='storyforge write',
        description='Draft scenes autonomously using Claude.',
    )
    parser.add_argument('positional', nargs='*', default=[],
                        help='Scene ID(s) — one for single, two for range')
    parser.add_argument('--dry-run', action='store_true',
                        help='Build prompts without invoking Claude')
    parser.add_argument('--force', action='store_true',
                        help='Re-draft scenes even if already drafted')
    parser.add_argument('--direct', action='store_true',
                        help='Draft one scene at a time, each gated (the default; '
                             'kept for scripts that pass it)')
    parser.add_argument('--batch', action='store_true',
                        help='Coaching coach or strict only: write every scene\'s brief '
                             'or constraints at once through the Batch API (half price). '
                             'Prose is drafted one scene at a time, each gated')
    parser.add_argument('--coaching', choices=['full', 'coach', 'strict'],
                        help='Set coaching level')
    parser.add_argument('--prior-prose', choices=['window', 'full', 'none'],
                        help='Earlier prose each scene is drafted with: the whole manuscript '
                             'so far (full, the default; past 100,000 words, the window), the '
                             'preceding scene and the latest scene of each thread it carries '
                             '(window), or none. Default: storyforge.yaml '
                             'drafting.prior_prose, else full')
    parser.add_argument('--interactive', '-i', action='store_true',
                        help='Draft with supervision')
    parser.add_argument('--scenes', type=str, default=None,
                        help='Comma-separated scene IDs')
    parser.add_argument('--act', '--part', type=str, default=None,
                        help='Draft all scenes in act N')
    parser.add_argument('--from-seq', type=str, default=None,
                        help='Start from sequence number (N or N-M range)')
    parser.add_argument('--session', action='store_true',
                        help='Full coaching: draft the scenes in one long writing session '
                             '(#655): one writer, the voice and the story so far in context, '
                             'scene after scene; each scene then gets the tense check, the '
                             'voice review (reference/voice/checks.md) and the gate, whose '
                             'findings go back to the same writer. A scene the gate stops on '
                             'only for the check\'s findings is committed provisionally, as '
                             'with --keep-going. Run it again to resume')
    parser.add_argument('--stop-after', type=int, default=None, metavar='N',
                        help='With --session: stop after N scenes, for a read (default: 3 '
                             'when the book has no prose yet, else none; 0: none). The '
                             'cost forecast and threshold check cover those N scenes')
    parser.add_argument('--keep-going', action='store_true',
                        help='Full coaching: a scene the gate still stops on only for the '
                             'check\'s findings is committed provisionally (its facts, '
                             'those stating the findings recorded as disputed, in force once '
                             'check --accept accepts their finding) and listed for the '
                             'author, so the '
                             'later scenes that depend on it are drafted too; provisional '
                             'scenes hold nothing back. Without it a failing scene still '
                             'stops only itself and the scenes that depend on it. Halts, '
                             'extraction problems and bad replies are never committed '
                             'provisionally: they hold back the scenes that depend on them')
    from storyforge.cli import add_check_method_args
    add_check_method_args(
        parser, 'Full coaching: the gate checks each drafted scene against the '
                'book with yes/no questions from the ledger and the brief\'s '
                'promises alone, without the open checker, as `storyforge check '
                '--questions` does: its first run, the re-checks after a fix and '
                'the re-checks this run triggers. The forecast prices the '
                'question layer. Model: STORYFORGE_QUESTIONS_MODEL (default the '
                'extraction tier)')
    from storyforge.cli import add_extract_thinking_args
    add_extract_thinking_args(parser)
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv if argv is not None else sys.argv[1:])
    from storyforge.cli import check_method, extract_think
    method = check_method(args)
    # this run only, as `check` does: an in-process caller after it keeps
    # its own method and extraction thinking setting
    from storyforge import gate
    with gate.forced_extract_think(extract_think(args)):
        if not method:
            return _main(args)
        with gate.forced_check_method(method):
            return _main(args)


def _main(args):
    install_signal_handlers()
    apply_coaching_override(args)

    project_dir = detect_project_root()
    from storyforge.series import require_canon
    require_canon(project_dir)  # a bad series canon stops here, before a branch or spend
    from storyforge.voice_repo import require_voice
    for line in require_voice(project_dir):  # likewise a bad `voice:` block (#652)
        log(line)
    exit_if_bad_threshold()   # a bad value crashed the forecast check with a traceback
    from storyforge.ledger import exit_if_not_migrated, exit_if_unordered
    exit_if_not_migrated(project_dir)  # the registries live in the ledger
    exit_if_unordered(project_dir)  # drafting reads the ledger as of each scene
    log(f'Project root: {project_dir}')

    scenes_dir = os.path.join(project_dir, 'scenes')
    log_dir = os.path.join(project_dir, 'working', 'logs')
    os.makedirs(scenes_dir, exist_ok=True)
    os.makedirs(log_dir, exist_ok=True)
    os.makedirs(os.path.join(project_dir, 'working', 'coaching'), exist_ok=True)

    set_log_file(os.path.join(log_dir, 'drafting-log.txt'))

    # Resolve coaching level
    coaching = args.coaching or get_coaching_level(project_dir)

    if args.session and (coaching != 'full' or args.batch or args.interactive):
        log('ERROR: --session writes prose: it takes full coaching, and neither --batch nor '
            '--interactive. Drop them, or drop --session.')
        sys.exit(1)
    from storyforge import gate
    from storyforge.cli import check_method, extract_think
    flag = gate.CHECK_FLAGS.get(check_method(args) or '', '')
    if flag and coaching != 'full':
        log(f'ERROR: {flag} sets how the gate checks a drafted scene; coaching coach and '
            f'strict write briefs or constraints, which are not gated. Drop {flag}, or '
            f'draft prose at full coaching.')
        sys.exit(1)
    think = extract_think(args)
    if think is not None and coaching != 'full':
        think_flag = gate.EXTRACT_THINK_FLAGS[think]
        log(f'ERROR: {think_flag} sets the gate\'s extraction of a drafted scene; coaching '
            f'coach and strict write briefs or constraints, which are not gated. Drop '
            f'{think_flag}, or draft prose at full coaching.')
        sys.exit(1)
    if (coaching == 'full' and gate.GATE_CHECK_METHOD in ('questions', 'tandem')
            and not gate.GATE_CONTINUITY):
        # the question layer reads the typed state (`gate._gate_scene`
        # raises without it): stop before anything is drafted or spent
        log(f'ERROR: {flag or "the gate (its default check, both checkers)"} needs the '
            f'gate\'s continuity checks (gate.GATE_CONTINUITY), which are off.')
        sys.exit(1)
    if args.stop_after is not None and (not args.session or args.stop_after < 0):
        log('ERROR: --stop-after takes a count of 0 or more, with --session.')
        sys.exit(1)

    if args.batch and coaching == 'full':
        log('ERROR: --batch is for coaching coach or strict. Prose is drafted one scene at '
            'a time, each from the scenes before it and gated before the next: drafted all '
            'at once, ungated, E4 had several times the contradictions (CP10k 13.7 against '
            '1.8-5.3). Drop --batch, or pass --coaching coach|strict for briefs.')
        sys.exit(1)

    # Resolve write mode
    if args.session:
        write_mode = 'session'
    elif args.interactive:
        write_mode = 'interactive'
    elif args.batch:
        write_mode = 'batch'
    else:
        write_mode = 'direct'

    # API key check for non-interactive modes
    if not args.dry_run and write_mode != 'interactive':
        if not os.environ.get('ANTHROPIC_API_KEY'):
            log('ERROR: ANTHROPIC_API_KEY not set. Required for batch/direct API modes.')
            log('  Set it with: export ANTHROPIC_API_KEY=your-key')
            log('  Or use --interactive to run via claude -p instead.')
            sys.exit(1)

    # The voice (`voice_book.resolve`) and key decisions the prompts carry (#596)
    use_briefs = _detect_briefs(project_dir)
    _check_reference_docs(project_dir, coaching, args.dry_run)

    # Build and filter scene list
    metadata_csv = os.path.join(project_dir, 'reference', 'scenes.csv')
    all_ids = build_scene_list(metadata_csv)

    filter_mode, filter_value, filter_value2 = _resolve_filter(args)
    filtered_ids = apply_scene_filter(metadata_csv, all_ids, filter_mode,
                                      filter_value, filter_value2)

    # Filter out already-drafted scenes (unless --force or single)
    pending_ids, skipped = _filter_pending(
        filtered_ids, project_dir, metadata_csv, args.force, filter_mode,
    )

    if not pending_ids:
        log(f'Nothing to draft — all {len(filtered_ids)} matching scenes are '
            f'already drafted ({skipped} skipped).')
        return

    if use_briefs:
        _note_unmarked_dialogue(project_dir, pending_ids)
    _note_bad_tense(metadata_csv, pending_ids)

    # A scene that didn't pass the gate has no facts in the ledger: a scene
    # that depends on it would be drafted from an incomplete ledger, so it
    # waits; the others are drafted (#641)
    held: dict[str, list[str]] = {}
    if coaching == 'full' and not args.dry_run:
        # a session commits provisionally as --keep-going does, so a resumed
        # one must not hold back what depends on those scenes (#685)
        held = _held_up_front(project_dir, pending_ids,
                              keep_going=args.keep_going or args.session)
        for sid, lines in held.items():
            _log_held(sid, lines)
        pending_ids = [s for s in pending_ids if s not in held]
    # Cost forecasting
    # Earlier prose needs a valid mode and every scene's place in the book:
    # checked before anything is spent or set up
    from storyforge import ledger
    from storyforge.prompts import prior_prose_mode
    try:
        prior_prose = prior_prose_mode(project_dir, args.prior_prose)
        if prior_prose != 'none':
            ledger.scene_order(project_dir)
    except ValueError as e:
        log(f'ERROR: {e}')
        sys.exit(1)

    scene_forecast = 0.0   # a scene's share of the forecast: reserved from the re-checks
    draft_forecast = 0.0   # its drafting part: charged for a draft the CLI writes
    # A dry run forecasts too (G-027): it is how the author learns what a
    # draft will cost before spending anything. A session that stops for a
    # read is forecast for the scenes it will draft, not the whole book (#708)
    stop_after = 0
    forecast_count = len(pending_ids)
    if write_mode == 'session':
        stop_after = _stop_after(project_dir, args.stop_after)
        if stop_after:
            forecast_count = min(stop_after, len(pending_ids))
        forecast = _session_forecast(project_dir, pending_ids, metadata_csv,
                                     count=forecast_count)
    else:
        forecast = _forecast(project_dir, pending_ids, metadata_csv, write_mode, coaching,
                             prior_prose)
    gated = f', ~${forecast.gate:.2f} of it the gate' if forecast.gate else ''
    scope = f'{forecast_count} scenes'
    if forecast_count < len(pending_ids):
        scope = (f'{forecast_count} of {len(pending_ids)} scenes, stopping after '
                 f'{stop_after} for a read')
    log(f'Cost forecast: ~${forecast.total:.2f} for {scope} '
        f'(mode {write_mode}{gated}; {forecast.basis})')
    if args.dry_run:
        if not check_threshold(forecast.total):
            log(f'NOTE: that is over the cost threshold (${cost_threshold():g}): a real run '
                f'would stop before drafting. Set STORYFORGE_COST_THRESHOLD higher, or '
                f'write fewer scenes.')
    else:
        draft_forecast = forecast.draft / forecast_count
        scene_forecast = forecast.total / forecast_count
        if not check_threshold(forecast.total):
            # Nothing was drafted: exit 1, so a script or chained command
            # doesn't read the stop as a finished run
            log(f'ERROR: the forecast (~${forecast.total:.2f}) is over the cost threshold '
                f'(${cost_threshold():g}): nothing written. Set STORYFORGE_COST_THRESHOLD higher, '
                f'or write fewer scenes.')
            sys.exit(1)

    # Session start
    from datetime import datetime
    session_start = time.time()
    session_start_iso = datetime.now().strftime('%Y-%m-%dT%H:%M:%S')

    # Branch + PR setup
    changed_before = None
    if not args.dry_run:
        # what was already changed: the run's closing commit leaves it alone
        from storyforge.git import changed_files
        changed_before = changed_files(project_dir)
        create_branch('write', project_dir)

        # Advance project phase
        current_phase = read_yaml_field('phase', project_dir)
        if current_phase not in ('drafting', 'evaluation', 'revision', 'complete'):
            yaml_file = os.path.join(project_dir, 'storyforge.yaml')
            _replace_in_file(yaml_file, r'^(\s*phase:).*', r'\1 drafting')
            log('Project phase advanced to: drafting')

        ensure_branch_pushed(project_dir)

        title = (read_yaml_field('project.title', project_dir)
                 or read_yaml_field('title', project_dir) or 'Unknown')
        pr_body = f"""## Drafting Session

**Project:** {title}
**Scenes to draft:** {len(pending_ids)}

### Tasks
"""
        for sid in pending_ids:
            pr_body += f'- [ ] Draft scene {sid}\n'
        pr_body += '- [ ] Review'

        create_draft_pr(
            f'Draft: {title} ({len(pending_ids)} scenes)',
            pr_body, project_dir, 'drafting',
        )

    log('============================================')
    log('Starting Storyforge drafting session')
    title = (read_yaml_field('project.title', project_dir)
             or read_yaml_field('title', project_dir) or 'Unknown')
    log(f'Project: {title}')
    log(f'Mode: {write_mode}')
    log(f'Coaching level: {coaching}')
    log(f'Scenes to draft: {len(pending_ids)} ({skipped} already-drafted skipped)')
    log(f'Scene list: {" ".join(pending_ids)}')
    log('============================================')

    if write_mode == 'batch':
        log('Prior prose: none (batch drafts every scene at once)')
    elif write_mode == 'interactive':
        log('Prior prose: none (interactive drafting has no system prompt to carry it)')
    elif write_mode == 'session':
        log('Prior prose: the story so far, word for word, in the session')
    else:
        log(f'Prior prose: {prior_prose}')
    if write_mode == 'interactive' and not args.dry_run:
        log(f'NOTE: interactive drafting runs through the claude CLI, whose spend this run '
            f'can\'t meter: each draft counts against the cost threshold at its forecast '
            f'(~${draft_forecast:.2f}); the gate\'s calls are metered.')

    # Main drafting
    from storyforge import git as _gitmod
    pushes_failed_before = len(_gitmod.unpushed)
    try:
        if write_mode == 'session':
            from storyforge import api
            from storyforge.costs import RunBudget
            with api.metered() as meter:
                outcome = _run_session_mode(
                    pending_ids, project_dir, scenes_dir, log_dir, metadata_csv,
                    dry_run=args.dry_run, budget=RunBudget(meter),
                    stop_after=stop_after,
                    scene_forecast=scene_forecast)
        elif write_mode == 'batch' and not args.dry_run:
            outcome = _run_batch_mode(
                pending_ids, project_dir, scenes_dir, log_dir, metadata_csv,
                coaching, use_briefs, args.force, filter_mode,
            )
        else:
            # The threshold is one budget for the run: the re-checks get what
            # drafting actually spent (metered) and the scenes still to draft
            # leave (`costs.RunBudget`)
            from storyforge import api
            from storyforge.costs import RunBudget
            with api.metered() as meter:
                outcome = _run_direct_mode(
                    pending_ids, project_dir, scenes_dir, log_dir, metadata_csv,
                    coaching, use_briefs, args.force, filter_mode, write_mode,
                    args.dry_run, prior_prose=prior_prose, budget=RunBudget(meter),
                    scene_forecast=scene_forecast, draft_forecast=draft_forecast,
                    keep_going=args.keep_going, held=held,
                )
    except SystemExit:
        # a mode stopped part-way (a prompt it couldn't build, a batch it
        # couldn't submit): what it spent and wrote is still committed. Not
        # on an interrupt, which can land between a scene's files and its
        # commit
        from storyforge import common
        if not args.dry_run and not common._shutting_down:
            _commit_bookkeeping(project_dir, changed_before)
        raise
    drafted_count, total_words = outcome.drafted, outcome.words
    failed, recheck_open, uncommitted = outcome.failed, outcome.recheck_open, outcome.uncommitted
    provisional = outcome.provisional

    # Session summary
    elapsed = int(time.time() - session_start)
    mins, secs = divmod(elapsed, 60)

    log('============================================')
    log('Drafting session complete!')
    # out of every scene asked for: those held up front included (SF-6)
    log(f'Scenes drafted: {drafted_count}/{len(pending_ids) + len(held)}'
        + (f' ({len(held)} held back before drafting)' if held else ''))
    log(f'Total words: {total_words}')
    log(f'Total time: {mins}m{secs}s')
    log('============================================')

    if not args.dry_run and (drafted_count > 0 or uncommitted):
        print_summary(project_dir, ('draft', 'gate', 'gate-fix', 'voice-review',
                                     STAGE_RESUME_OPERATION),
                      session_start=session_start_iso)
    if not args.dry_run and uncommitted:
        # The review phase commits (and is paid for), and the drift check
        # pays too: neither runs on a branch whose commits are failing
        log('Skipping the timeline drift check and the review phase: a commit failed '
            '(see below).')
    elif not args.dry_run and drafted_count > 0:
        # Does the new prose agree with the calendar? Reported, never fixed.
        from storyforge.timeline import drift_check
        drift_check(project_dir, [sid for sid in pending_ids
                                  if os.path.isfile(os.path.join(scenes_dir, f'{sid}.md'))])
        run_review_phase('drafting', project_dir)

    from storyforge.prompts import ledger_window_summary
    for note in ledger_window_summary():
        log(f'NOTE: ledger window: {note}')
    report_fallback_replies()
    if not args.dry_run:
        # #642: broken promises the gate reported and didn't stop on
        from storyforge.gate import advisory_summary
        for line in advisory_summary(project_dir, pending_ids):
            log(line)
    bookkept = True
    if args.dry_run:
        pass
    elif uncommitted:
        # the bookkeeping paths would sweep the uncommitted files in under
        # the wrong message: they're committed by hand with the rest
        log('WARNING: the run\'s bookkeeping (at least the cost ledger) is not committed '
            'either: commit it with the files named below.')
        bookkept = False
    else:
        bookkept = _commit_bookkeeping(project_dir, changed_before)

    if failed:
        log(f'ERROR: {len(failed)} scene(s) not drafted:')
        for entry in failed:
            log(f'  {entry}')
        log('Re-run them with `storyforge write --scenes <id>[,<id>...]` '
            '(add --force for a scene already drafted, revised or final).')
    if uncommitted:
        # Drafted and paid for: committing by hand is all they need, not a
        # redraft
        log(f'ERROR: {len(uncommitted)} written but not committed (the files are on disk; '
            f'do not redraft them):')
        for entry in uncommitted:
            log(f'  {entry}')
        log('Fix what stopped the commit (`git status`), then commit them by hand, e.g. '
            '`git add scenes/ reference/ working/ && git commit -m "Draft scenes"`, '
            'and push.')
    unpushed = _gitmod.unpushed[pushes_failed_before:]
    if unpushed:
        log(f'WARNING: the push failed for {", ".join(unpushed)}: the commits are only '
            f'local. Push by hand (`git push -u origin HEAD`).')
    if recheck_open:
        # The drafts are in, but later scenes that depend on what they
        # changed are unchecked: not a finished run (revise and check say
        # the same)
        log('ERROR: re-checks this run owed and did not finish:')
        for entry in recheck_open:
            log(f'  {entry}')
    if provisional:
        # committed and drafted past (--keep-going), but the author's to fix
        log(f'ERROR: {len(provisional)} scene(s) committed provisionally: the gate still '
            f'stops on them, and their findings are the author\'s (listed in '
            f'{gate_pending_path()}):')
        for entry in provisional:
            log(f'  {entry}')
        log(f'Fix the prose and run `{gate_pending_command()}`, or accept a verified '
            'contradiction with `storyforge check --accept <id>`.')
    if failed or recheck_open or uncommitted or provisional or not bookkept:
        sys.exit(1)


# ============================================================================
# Internal helpers
# ============================================================================

class DraftOutcome(NamedTuple):
    """What `_run_direct_mode` / `_run_batch_mode` did."""
    drafted: int
    words: int
    #: each scene not drafted, and why
    failed: list
    #: each re-check this run owed and didn't finish
    recheck_open: list = []
    #: each scene (or re-check) written but whose commit failed: it needs a
    #: commit by hand, not a redraft
    uncommitted: list = []
    #: each scene `--keep-going` committed provisionally, and why (#556)
    provisional: list = []

def _note_unmarked_dialogue(project_dir: str, scene_ids: list[str]) -> None:
    """One NOTE naming the scenes to draft whose key_dialogue has lines not
    marked `must:` (#644's review SF-4): drafting used to require every
    line; since #644 only a `must:` line is, and the others are notes the
    draft may leave out."""
    from storyforge.elaborate import _read_csv_as_map
    from storyforge.must import items
    path = os.path.join(project_dir, 'reference', 'scene-briefs.csv')
    if not os.path.isfile(path):
        return
    briefs = _read_csv_as_map(path)
    unmarked = [sid for sid in scene_ids
                if any(i.text and not i.must
                       for i in items(briefs.get(sid, {}).get('key_dialogue') or ''))]
    if unmarked:
        log(f'NOTE: key_dialogue lines not marked must: are notes, not required (#644), in '
            f'{len(unmarked)} scene(s): {", ".join(unmarked[:10])}'
            + (' ...' if len(unmarked) > 10 else '')
            + '. Start a line with must: to require it word for word.')


def _note_bad_tense(metadata_csv: str, scene_ids: list[str]) -> None:
    """A WARNING for each scene whose scenes.csv `tense` is set but isn't
    present or past: its drafting prompt states no tense."""
    from storyforge.voice_book import TENSES
    bad = [(s, v) for s in scene_ids
           if (v := (get_field(metadata_csv, s, 'tense') or '').strip())
           and v.lower() not in TENSES]
    if bad:
        log(f'WARNING: scenes.csv\'s tense must be {" or ".join(TENSES)}; the prompts of '
            f'{len(bad)} scene(s) state no tense: '
            + ', '.join(f'{s} ({v!r})' for s, v in bad[:10]) + (' ...' if len(bad) > 10 else ''))


def _check_reference_docs(project_dir: str, coaching: str, dry_run: bool) -> None:
    """The voice (`voice_book.resolve`) and key decisions the drafting
    prompt carries (#596).

    One that exists but can't be read stops the run (ERROR, exit 1, naming
    it; SF-1): the prompt must not go out as if it weren't there. With no
    voice to follow (no reference/voice/book.md and anchor, and no author
    repo), a full-coaching run drafts no prose (SF-2): the drafts would have
    no voice. A dry run and coach/strict (which write briefs, not prose) say
    so and go on. Key decisions left out (missing, template, empty) are a
    NOTE: a book may have none (SF-4). The old voice files a book still has
    are a NOTE: they are no longer read.
    """
    from storyforge import voice_book
    from storyforge.common import doc_state
    voice = voice_book.resolve(project_dir)
    decisions = doc_state(project_dir, 'reference/key-decisions.md')
    for state in (voice, decisions):
        if state.kind == 'unreadable':
            log(f'ERROR: {state.detail}. Fix the file (permissions, or save it as '
                'UTF-8) and run again; nothing was drafted.')
            sys.exit(1)
    if decisions.kind != 'ok':
        log(f'NOTE: {decisions.detail}, so the drafting prompts carry no key decisions.')
    old = voice_book.old_files_note(project_dir)
    if old:
        log(f'NOTE: {old}.')
    if voice.skipped:
        log(voice_book.skipped_warning(voice))
    if voice.kind == 'ok':
        log(f'Voice: {voice.path}')
        return
    if coaching == 'full' and not dry_run:
        log(f'ERROR: {voice.detail}: the drafting prompt would have no voice, and the drafts '
            f'nothing to follow. First {voice_book.REMEDY}. Nothing was drafted.')
        sys.exit(1)
    why = ('a real run stops here' if coaching == 'full'
           else f'{coaching} coaching writes no prose, so it goes on')
    log(f'WARNING: {voice.detail}: the prompts have no voice ({why}). To give them one, '
        f'{voice_book.REMEDY}.')


def _resolve_filter(args) -> tuple:
    """Resolve CLI args to (mode, value, value2)."""
    if args.scenes:
        return ('scenes', args.scenes, None)
    if args.act:
        return ('act', args.act, None)
    if args.from_seq:
        return ('from_seq', args.from_seq, None)
    positional = args.positional
    if len(positional) == 0:
        return ('all', None, None)
    if len(positional) == 1:
        return ('single', positional[0], None)
    if len(positional) == 2:
        return ('range', positional[0], positional[1])
    log('ERROR: Too many positional arguments')
    sys.exit(1)


def _gate_blockers(project_dir: str, scene_id: str, keep_going: bool = False,
                   narrow: bool = False, held: dict[str, str] | None = None) -> list['Blocker']:
    """Scenes waiting on the gate (`gate.pending`) that come before
    `scene_id` in reading order, as `id: reason` (`Blocker`). A pending id
    that is no longer a scene can't block; it is named in a WARNING instead.
    With `keep_going`, a scene committed provisionally (`gate.PROVISIONAL`:
    its facts are in the ledger) doesn't block either. `narrow` (write and
    revise, #633, #641) keeps only the scenes `scene_id` waits on
    (`GateBlockers`, which takes `held` too).

    Raises:
        gate.GateError: `gate.PENDING_PATH` is malformed."""
    return GateBlockers(project_dir, keep_going=keep_going, narrow=narrow,
                        held=held).of(scene_id)


#: The pending commands whose scene's facts may still be what its prose
#: says: a re-check or a check of the prose failed, and neither commits or
#: removes a fact (#633)
_REREAD_COMMANDS = ('recheck-failed', 'advisor')

#: The command of a scene this run held back because it waits on another
#: (`GateBlockers(held=)`, `GateBlockers.hold`; #641): never written to
#: `gate.PENDING_PATH`, only in memory. `passed_over` doesn't name these:
#: the run names them already
HELD = 'held'

#: The command of a scene this run did not draft (or redraft) for its own
#: failure (a bad reply, no prompt) or whose failure could not be listed in
#: `gate.PENDING_PATH` (`GateBlockers(failed=)`, `GateBlockers.hold`;
#: #641's review, SF-4): in memory only; `passed_over` names it
FAILED = 'failed'

#: #641: the brief columns naming the registry facts a scene needs and those
#: it leaves with (`cmd_elaborate._BRIEF_LEDGER_COLUMNS`' pairs). An `_out`
#: column is cumulative (references/scene-schema.md: `knowledge_out` holds
#: `knowledge_in` plus what is learned), so what a scene sets up is its
#: `_out` facts less its `_in` ones (#641's review, C3)
_BRIEF_IN = ('knowledge_in', 'physical_state_in')
_BRIEF_OUT = ('knowledge_out', 'physical_state_out')

_BRIEFS_PATH = os.path.join('reference', 'scene-briefs.csv')


def _brief_ids(brief: dict[str, str], columns) -> set[str]:
    return {x.strip() for c in columns for x in (brief.get(c) or '').split(';') if x.strip()}


class Blocker(str):
    """A line of `GateBlockers.of` / `passed_over` (`id: reason`, narrowed
    with why it waits), carrying the waiting scene's id as `.scene_id`, so
    callers don't parse it back out of the text (#641's review, TD-4)."""
    scene_id: str

    def __new__(cls, scene_id: str, text: str):
        line = super().__new__(cls, text)
        line.scene_id = scene_id
        return line


class GateBlockers:
    """Which earlier scenes waiting on the gate stop a scene from being
    drafted or gated (`of`), read once for several scenes.

    Unnarrowed, every earlier pending scene does: the ledger lacks what it
    says. With `narrow` (write, revise and check's provisional label; #633,
    #641) an earlier pending scene stops a scene only when
    - it isn't a re-check or check that failed (`recheck-failed`,
      `advisor`) on prose unchanged since its facts were read
      (`gate.gated_prose`) with those facts still in the ledger: a failed
      re-reading of the same prose doesn't make the ledger wrong; and
    - the later scene's brief says it depends on it (#641's review, CR-1:
      whatever the ledger holds): it lists the earlier one in
      `continuity_deps`, or names in `knowledge_in` / `physical_state_in`
      a fact the earlier one's brief sets up (in its `knowledge_out` /
      `physical_state_out` and not its `_in` columns: the `_out` columns
      carry earlier facts forward); or
    - one of the scene's binding facts depends on one of its commitments
      (`ledger.dependents`, run from the waiting scene's facts), named in
      the line ("waits on it: fact F ... depends on its fact G ...").
      When either scene has no commitments in the ledger (a scene not
      drafted yet, or one whose first gate failed), the registry facts its
      brief names stand in (#641: the later scene's needs, the earlier
      scene's set-ups), by the same rule less its type guess (#641's
      review, TD-2: a knowledge fact has no subject, so the guess would
      tie every knowledge fact to every other) and with a stand-in's
      `depends_on` / `supersedes` naming another's registry id counted
      (TD-1). With neither commitments nor brief facts, what depends on
      what can't be told, and it stops the scene, the line saying why.
    `held` (#641): scene id → why, the scenes this run did not draft
    because they wait; `failed`: those it did not draft for their own
    failure. Both hold the scenes after them by the same rule, as does a
    scene added with `hold` as the run goes. A ledger or registry that
    can't be read narrows nothing (WARNING); briefs that can't be read only
    lose the brief's stand-in (WARNING). A scene listed `gate.KIN_HELD`
    passed: the listing is a reminder of facts held for a kinship, and
    never holds anything back (#794's review RR-1)."""

    def __init__(self, project_dir: str, keep_going: bool = False, narrow: bool = False,
                 held: dict[str, str] | None = None, failed: dict[str, str] | None = None):
        from storyforge import gate, ledger
        self.project_dir = project_dir
        self.keep_going = keep_going
        self.waiting = {s: row for s, row in gate.pending(project_dir).items()
                        if row['command'] != gate.KIN_HELD}
        self.order = ledger.scene_order(project_dir)
        gone = sorted(s for s in self.waiting if s not in self.order)
        if gone:
            log(f'WARNING: {gate.PENDING_PATH} lists id(s) that are no longer scenes: '
                f'{", ".join(gone)}. Delete those rows.')
        self._narrow_asked = narrow
        self._loaded: bool | None = None
        self.narrow = False
        self._through: dict[str, bool] = {}
        self._depending: dict[str, list[str]] = {}
        for sid, why in (held or {}).items():
            self.hold(sid, why)
        for sid, why in (failed or {}).items():
            self.hold(sid, why, failed=True)
        self._narrow_if_asked()

    def hold(self, scene_id: str, why: str, failed: bool = False) -> None:
        """#641's review (TD-3): `scene_id` was not drafted this run, so the
        later scenes that depend on it wait on it as on a pending scene:
        because it waits on another (`HELD`), or, with `failed`, for its own
        failure (`FAILED`). A scene listed in `gate.PENDING_PATH` keeps that
        row."""
        self.waiting.setdefault(scene_id, {'scene_id': scene_id,
                                           'command': FAILED if failed else HELD,
                                           'reason': why})
        self._narrow_if_asked()

    def _narrow_if_asked(self) -> None:
        if self._narrow_asked and self.waiting and self._loaded is None:
            self._loaded = self._load()
            self.narrow = self._loaded

    def _load(self) -> bool:
        from storyforge import ledger
        try:
            rows = ledger.load(self.project_dir)
            self.names, _ = ledger.subject_names(self.project_dir)
        except (ledger.LedgerError, ledger.NotMigratedError, OSError,
                UnicodeDecodeError) as e:
            log(f'WARNING: {e}; every earlier scene waiting on the gate holds back the '
                f'later ones, whatever they depend on.')
            return False
        self.rows = rows
        self.facts: dict[str, list[dict[str, str]]] = {}
        for r in rows:
            # #749: a claim in speech is no fact a later scene depends on
            if ledger.is_commitment(r) and r.get('status') not in ('planned', ledger.CLAIM):
                self.facts.setdefault((r.get('scene_id') or '').strip(), []).append(r)
        self.registry = {r['id']: r for r in rows
                         if r.get('id') and not ledger.is_commitment(r)}
        from storyforge.elaborate import _read_csv
        path = os.path.join(self.project_dir, _BRIEFS_PATH)
        #: why there are no briefs to read ('' when there are)
        self.no_briefs = ''
        if not os.path.isfile(path):
            self.no_briefs = f'there is no {_BRIEFS_PATH}'
            self.briefs: dict[str, dict[str, str]] = {}
            return True
        try:
            self.briefs = {(r.get('id') or '').strip(): r for r in _read_csv(path)}
        except (OSError, UnicodeDecodeError, ValueError) as e:
            log(f'WARNING: {_BRIEFS_PATH} could not be read ({e}): a scene '
                f'without facts in the ledger holds back every later one.')
            self.no_briefs = f'{_BRIEFS_PATH} could not be read'
            self.briefs = {}
        return True

    def _earlier(self, scene_id: str, exempt: bool = True) -> list[str]:
        """The pending scenes before `scene_id`, in reading order (with
        `exempt`, not those `keep_going` lets through)."""
        from storyforge import gate
        at = self.order.get(scene_id, 0)
        return sorted(
            (s for s, row in self.waiting.items()
             if s in self.order and s != scene_id and self.order[s] < at
             and not (exempt and self.keep_going and row['command'] == gate.PROVISIONAL)),
            key=self.order.get)

    def of(self, scene_id: str) -> list[Blocker]:
        """The earlier pending scenes that stop `scene_id`, in reading order,
        as `id: reason` (narrowed: with why it waits on each)."""
        out = []
        for s in self._earlier(scene_id):
            line = f'{s}: {self.waiting[s]["reason"]}'
            if not self.narrow:
                out.append(Blocker(s, line))
                continue
            if self._let_through(s):
                continue
            why = self._waits(scene_id, s)
            if why:
                out.append(Blocker(s, f'{line} ({scene_id} waits on it: {why})'))
        return out

    def passed_over(self, scene_id: str,
                    holding: list[Blocker] | None = None) -> list[Blocker]:
        """The earlier scenes waiting on the gate that don't stop `scene_id`
        (`holding`: `of(scene_id)`, when the caller has it), as `id:
        reason`: `write` and `revise` go on past them and name them (#641).
        A scene held this run because it waits (`HELD`) isn't one: the run
        names it already."""
        if holding is None:
            holding = self.of(scene_id)
        stopping = {b.scene_id for b in holding}
        return [Blocker(s, f'{s}: {self.waiting[s]["reason"]}')
                for s in self._earlier(scene_id, False)
                if s not in stopping and self.waiting[s]['command'] != HELD]

    def _let_through(self, sid: str) -> bool:
        """Whether `sid`'s failed re-reading leaves its facts as its prose says."""
        if sid not in self._through:
            from storyforge import gate
            ok = False
            if self.waiting[sid]['command'] in _REREAD_COMMANDS and self.facts.get(sid):
                earlier, _ = gate.gated_prose(self.project_dir, sid)
                try:   # the exact text: gated_prose is the file as gated, markers and all
                    prose = read_scene_raw(self.project_dir, sid)
                except (OSError, UnicodeDecodeError):
                    prose = None
                ok = earlier is not None and prose is not None \
                    and earlier.rstrip() == prose.rstrip()
            self._through[sid] = ok
        return self._through[sid]

    def _sets_up(self, sid: str) -> set[str]:
        """The registry facts `sid`'s brief sets up: its `_out` columns less
        its `_in` ones (#641's review, C3)."""
        brief = self.briefs.get(sid, {})
        return _brief_ids(brief, _BRIEF_OUT) - _brief_ids(brief, _BRIEF_IN)

    def _waits(self, scene_id: str, sid: str) -> str:
        """Why `scene_id` waits on the earlier `sid` ('' when it doesn't)."""
        from storyforge import ledger
        said = self._brief_says_it_waits(scene_id, sid)
        if said:
            return said
        theirs = self.facts.get(sid, [])
        mine = [r for r in self.facts.get(scene_id, []) if r.get('status') == 'binding']
        if not (theirs and mine):
            return self._stand_ins_wait(scene_id, sid, theirs, mine)
        if sid not in self._depending:
            self._depending[sid] = ledger.dependents(
                self.rows, [r['id'] for r in theirs], self.order, names=self.names).scenes
        if scene_id not in self._depending[sid]:
            return ''
        return self._pair(scene_id, theirs, mine) or f'a fact of {scene_id} depends on its facts'

    def _brief_says_it_waits(self, scene_id: str, sid: str) -> str:
        """Why `scene_id`'s brief says it depends on `sid` ('' when it
        doesn't): checked first, whatever the ledger holds (CR-1)."""
        brief = self.briefs.get(scene_id, {})
        if sid in _brief_ids(brief, ('continuity_deps',)):
            return f'its brief lists {sid} in continuity_deps'
        shared = sorted(_brief_ids(brief, _BRIEF_IN) & self._sets_up(sid))
        if shared:
            return f'its brief needs {shared[0]}, which {sid}\'s brief sets up'
        return ''

    def _pair(self, scene_id: str, theirs: list[dict[str, str]],
              mine: list[dict[str, str]], guess: bool = True) -> str:
        """The first of `mine` that depends on one of `theirs`, said ('' if
        none); `guess` as `ledger.dependents`'."""
        from storyforge import ledger
        for f in theirs:
            if (f.get('resolves') or '').strip() == scene_id:
                return f'its {_label(f)} ({_said(f)}) ends in {scene_id}'
            for r in mine:
                # a stand-in's links name registry ids, not `id@scene` (TD-1)
                if f.get('_brief') and f['_brief'] in _brief_ids(r, ('depends_on', 'supersedes')):
                    return f'{_label(r)} ({_said(r)}) links to its {_label(f)} ({_said(f)})'
                if scene_id in ledger.dependents([f, r], [f['id']], self.order,
                                                 names=self.names, guess=guess).scenes:
                    return (f'{_label(r)} ({_said(r)}) depends on its {_label(f)} '
                            f'({_said(f)})')
        return ''

    def _stand_ins_wait(self, scene_id: str, sid: str, theirs: list[dict[str, str]],
                        mine: list[dict[str, str]]) -> str:
        """#641: why `scene_id` waits on `sid` with their briefs' facts
        standing in for the side with no commitments ('' when it doesn't;
        when the briefs can't tell either, it waits, and the line says why)."""
        needs = _brief_ids(self.briefs.get(scene_id, {}), _BRIEF_IN)
        sets_up = self._sets_up(sid)
        theirs = theirs or self._stand_ins(sid, sets_up)
        if not theirs:
            return (f'{sid}\'s facts are not in the ledger and '
                    f'{self._brief_has(sid, sets_up, "sets up no new fact")}, so what '
                    f'depends on it can\'t be told')
        mine = mine or self._stand_ins(scene_id, needs)
        if not mine:
            return (f'{scene_id} has no binding facts in the ledger and '
                    f'{self._brief_has(scene_id, needs, "names none it needs")}, to tell '
                    f'whether any depends on {sid}')
        return self._pair(scene_id, theirs, mine, guess=False)

    def _brief_has(self, scene_id: str, ids: set[str], none: str) -> str:
        """Why `scene_id`'s brief gives no facts to stand in (SF-5, T-7)."""
        if self.no_briefs:
            return self.no_briefs
        if scene_id not in self.briefs:
            return f'it has no row in {_BRIEFS_PATH}'
        if not ids:
            return f'its brief {none}'
        return (f'its brief\'s {", ".join(sorted(ids))} '
                f'{"is" if len(ids) == 1 else "are"} not in reference/commitments.csv')

    def _stand_ins(self, scene_id: str, ids: set[str]) -> list[dict[str, str]]:
        """The registry facts `ids` (a brief's), as facts of `scene_id`."""
        return [dict(self.registry[i], id=f'{i}@{scene_id}', scene_id=scene_id,
                     status='binding', resolves='', _brief=i)
                for i in sorted(ids) if i in self.registry]


def _label(row: dict[str, str]) -> str:
    """How `GateBlockers` names a fact: its id, or a brief's (#641)."""
    return f'brief fact {row["_brief"]}' if row.get('_brief') else f'fact {row["id"]}'


def _said(row: dict[str, str], width: int = 60) -> str:
    """A fact's statement, quoted and cut to `width` characters."""
    text = ' '.join((row.get('statement') or '').split())
    return '"' + (text if len(text) <= width else text[:width - 3] + '...') + '"'


def held_scenes(project_dir: str, to_draft: list[str],
                keep_going: bool = False) -> dict[str, list[Blocker]]:
    """The scenes of `to_draft` (in reading order) that wait on an earlier
    scene waiting on the gate and not drafted in this run, or on one of
    them held before it (#641: `GateBlockers` narrowed): scene id → the
    lines saying why. A pending scene the run drafts doesn't hold anything
    here: drafting it is how it gets through, and the run decides after it.
    Read once (`GateBlockers.hold`). `status` asks it too.

    Raises:
        gate.GateError: `gate.PENDING_PATH` is malformed."""
    blockers = GateBlockers(project_dir, keep_going=keep_going, narrow=True)
    held: dict[str, list[Blocker]] = {}
    drafting = set(to_draft)
    for sid in to_draft:
        lines = [b for b in blockers.of(sid) if b.scene_id not in drafting or b.scene_id in held]
        if lines:
            held[sid] = lines
            blockers.hold(sid, _held_reason(lines))
    return held


def _held_up_front(project_dir: str, to_draft: list[str],
                   keep_going: bool = False) -> dict[str, list[Blocker]]:
    """`held_scenes`, before anything is spent. Exit 1 when every scene is
    held, or `gate.PENDING_PATH` can't be read (ERROR)."""
    from storyforge import gate
    try:
        held = held_scenes(project_dir, to_draft, keep_going=keep_going)
    except gate.GateError as e:
        log(f'ERROR: {e}')
        sys.exit(1)
    if held and len(held) == len(to_draft):
        for sid, lines in held.items():
            _log_held(sid, lines, 'ERROR')
        log('Nothing to draft: every scene asked for waits on an earlier scene that did not '
            f'pass the gate. Fix its prose and run `{gate_pending_command()}` (or '
            '`storyforge check <id>`), or redraft it with '
            '`storyforge write --scenes <id> --force`.')
        sys.exit(1)
    return held


def _held_reason(lines: list[Blocker]) -> str:
    """The reason a held scene carries in `GateBlockers` (#641)."""
    return 'not drafted: it waits on ' + ', '.join(b.scene_id for b in lines)


def _log_held(scene_id: str, lines: list[str], level: str = 'WARNING') -> None:
    log(f'{level}: not drafting {scene_id}: it waits on {len(lines)} earlier scene(s) '
        f'that did not pass the gate, so the ledger does not hold what it depends on:')
    for line in lines:
        log(f'  {line}')


def log_passed_over(scene_id: str, past: list[str], doing: str = 'drafting') -> None:
    """Name the earlier scenes waiting on the gate that `scene_id` goes on
    past, with their findings (#641; `GateBlockers.passed_over`)."""
    if not past:
        return
    from storyforge.gate import PENDING_PATH
    log(f'WARNING: {doing} {scene_id} past {len(past)} earlier scene(s) waiting on the gate '
        f'that it does not depend on (their findings are the author\'s; {PENDING_PATH}):')
    for line in past:
        log(f'  {line}')


def _log_blockers(blocking: list[str]) -> None:
    log(f'ERROR: {len(blocking)} earlier scene(s) did not pass the gate, so the ledger '
        f'does not hold what they say:')
    for line in blocking:
        log(f'  {line}')
    log('Fix the prose and run `storyforge check <id>`, or redraft it with '
        '`storyforge write --scenes <id> --force`.')


def _gate_drafted_scene(project_dir: str, scene_id: str, scene_file: str, command: str,
                        log_dir: str, before=None, keep_going: bool = False,
                        fixer: "gate.Fixer | None" = None) -> tuple[bool, str]:
    """Gate the scene just written to `scene_file` (fix and re-check, up to
    `gate.FIX_ROUNDS` times; plan §3.2), writing the fixed prose back. Returns
    (passed, why not). A scene
    that doesn't pass, or that the gate couldn't finish, is listed in
    `gate.pending` with the first problems; its prose stays. On a pass, the
    later scenes whose facts depend on what it changed are listed for a
    re-check (the caller runs `run_recheck` once the scene is committed).
    `before` is the book before this run (`gate.snapshot`, taken once per
    run; None: nothing counts as already there): a contradiction already in
    it is reported, not blocking (`gate.gate_scene`). With `keep_going`
    (#556), a scene that fails only on the check's findings is committed
    provisionally (`gate.commit_provisional`, listed `gate.PROVISIONAL`:
    `is_provisional` tells the caller); it still returns False."""
    from storyforge import gate
    with open(scene_file, encoding='utf-8') as f:
        prose = f.read()
    # a revision pass often leaves the facts alone; a redraft rarely does
    stale = {'redraft': ' Its earlier version\'s facts are still in the ledger and no '
                        'longer match the prose.',
             'revise': ' Its earlier version\'s facts are still in the ledger and may no '
                       'longer match the prose.'}.get(command, '')
    log(f'Gating scene {scene_id}...')
    try:
        out = gate.gate_and_fix(project_dir, scene_id, command=command, prose=prose,
                                log_dir=os.path.join(log_dir, 'gate'), before=before,
                                fixer=fixer)
    except gate.GateError as e:
        if e.log_dir:
            log(f'  Gate logs: {os.path.relpath(e.log_dir, project_dir)}')
        if e.first is not None:
            for line in gate.report_lines(e.first):
                log(f'  (first check) {line}')
        return False, _pend(project_dir, scene_id, command,
                            f'the gate could not finish: {e}.{stale}')
    except (KeyboardInterrupt, SystemExit):
        raise
    except Exception as e:   # a bug or an I/O failure: the prose is on disk, unchecked
        return False, _pend(project_dir, scene_id, command,
                            f'the gate failed unexpectedly ({type(e).__name__}: {e}).{stale}')
    if out.fixed:
        from storyforge.illustrations import keep_markers
        with open(scene_file, 'w', encoding='utf-8') as f:
            f.write(keep_markers(project_dir, scene_id, prose, out.prose,
                                 "the gate's fix", log))
    if out.log_dir:
        log(f'  Gate logs: {os.path.relpath(out.log_dir, project_dir)}')
    for n, r in enumerate(out.rounds, start=1):
        log(f'  Fix round {n}: {len(r.problems)} problem(s) sent, {len(r.edits)} edit(s); '
            f're-checked.')
    for note in out.notes:
        log(f'  NOTE: {note}')
    # #598 (#602's review SF-1, SF-2): a misquote is the extractor's, said in
    # the log and in the pending reason the author reads
    regate = out.reextraction.summary() if out.reextraction else ''
    if regate:
        log(f'  NOTE: {regate}')
    lines = gate.report_lines(out.result)
    for line in lines:
        log(f'  {line}')
    if out.result.passed:
        log(f'  Gate passed: {len(out.result.proposed)} fact(s) added to the ledger.')
        report_changes(out.result)
        if out.result.recheck:
            log(f'  {scene_id} changed {len(out.result.changed)} fact(s) later scenes depend '
                f'on; listed for a re-check: {", ".join(out.result.recheck)}')
        return True, ''
    problems = gate.blocking_lines(lines)
    # plan conflicts alone aren't sent to the fix (`gate.gate_and_fix`)
    fixes = 'one fix' if len(out.rounds) <= 1 else f'{len(out.rounds)} fixes'
    left_to_author = out.result.plan_conflicts and not gate.problems_to_fix(out.result)
    tried = ('not fixed (plan conflicts: the author\'s)'
             if out.first.plan_conflicts and not gate.problems_to_fix(out.first)
             else f'after {fixes} (what is left is plan conflicts: the author\'s)'
             if left_to_author else f'after {fixes}')
    if out.discarded == 1 and not out.rounds:
        tried = ('not fixed: the fix was discarded, the scene left as written (the log '
                 'says why)')
    elif out.discarded:
        tried += f' (fix round {out.discarded} was discarded; the log says why)'
    if out.unseen:   # #737's review SF-4: said where the author looks
        tried += (f' [the discarded fix\'s check also found {out.unseen} problem(s) in words '
                  f'it left alone, not in this verdict; the log names them]')
    if regate:
        tried += f' [{regate}]'
    if out.blocked_stale:   # SF-1 (#504's review): said where the author looks
        tried += (f' [{out.blocked_stale}: `check --accept` refuses this scene until '
                  f'`storyforge check {scene_id}` records it again]')
    why = (f'{len(problems)} problem(s) {tried}: '
           + ' / '.join(problems[:3]) + ('; ...' if len(problems) > 3 else '') + stale)
    if keep_going:
        cannot = gate.can_commit_provisionally(out.result)
        if cannot:
            log(f'  Not committed provisionally: {cannot}.')
        else:
            try:
                gate.commit_provisional(project_dir, out.result, f'provisional: {why}')
            except gate.GateError as e:
                log(f'  Not committed provisionally: {e}')
            else:
                for line in gate.report_lines(out.result):
                    if line.startswith(('COMMITTED', 'NOTE (recorded as disputed')):
                        log(f'  {line}')
                report_changes(out.result)
                return False, f'provisional: {why}'
    return False, _pend(project_dir, scene_id, command, why)


def is_provisional(project_dir: str, scene_id: str) -> bool:
    """Whether `scene_id` is listed as committed provisionally."""
    from storyforge import gate
    try:
        return gate.pending(project_dir).get(scene_id, {}).get('command') == gate.PROVISIONAL
    except gate.GateError:
        return False


def _already_drafted(scenes_dir: str, scene_id: str) -> str:
    """Why the run's skip rule keeps a scene ('' when it drafts it): over 200
    words of prose, or any illustration marker. The words are prose (#280),
    and a marker means the scene was illustrated, which only drafted prose
    is, so a short illustrated scene is kept rather than redrafted out from
    under its illustrations (#610's review, SF-W). `--force`, or naming the
    scene, redrafts it and keeps the markers (`_extract_scene_from_response`)."""
    from storyforge.illustrations import all_marker_ids, read_scene_raw
    text = read_scene_raw(os.path.dirname(scenes_dir), scene_id)
    if text is None:
        return ''
    words = count_prose_words(text)
    if words > 200:
        return f'already has {words} words'
    marked = all_marker_ids(text)
    if marked:
        return (f'has {words} words and {len(marked)} illustration marker(s); '
                f'--force (or naming the scene) redrafts it and keeps them')
    return ''


def _drafted(scenes_dir: str, scene_id: str) -> bool:
    """Whether the run's skip rule keeps a scene (`_already_drafted`)."""
    return bool(_already_drafted(scenes_dir, scene_id))


def report_changes(result) -> None:
    """Log, after a pass, what the scene changed that no re-check can cover:
    facts whose dependents can't all be traced, later scenes that depend on
    it but can't be re-checked, and the author's registry links to facts it
    removed (CLAUDE.md: every path that can't check something says so); and
    why each scene it listed for a re-check was listed (#632)."""
    for fid, why in result.unrelated.items():
        log(f'  WARNING: {result.scene_id} changed {fid}, whose dependents can\'t all be '
            f'found ({why}): check the later scenes that mention it with `storyforge check`.')
    for note in getattr(result, 'name_notes', []):
        log(f'  WARNING: the scenes depending on what {result.scene_id} changed were matched '
            f'on fewer names: {note}')
    for note in getattr(result, 'prose_notes', []):
        log(f'  NOTE: {note}')
    # #632: why each later scene was listed (the fact and the rule)
    for sid, why in getattr(result, 'recheck_why', {}).items():
        log(f'  NOTE: {sid} listed for a re-check: {result.scene_id} changed {why}')
    if result.not_rechecked:
        log(f'  NOTE: later scenes that depend on what {result.scene_id} changed but can\'t be '
            f're-checked now: {", ".join(result.not_rechecked)}')
    if result.dangling:
        log(f'  WARNING: registry facts link to commitments {result.scene_id} no longer makes; '
            f'fix the links in reference/commitments.csv: {", ".join(result.dangling)}')


def run_recheck(project_dir: str, log_dir: str, skip: set[str] | frozenset[str] = frozenset(),
                spent_before: float = 0.0):
    """Re-gate the scenes pending a re-check (`gate.recheck_pending`: reading
    order, report and stop, under the cost threshold counting `spent_before`)
    and log the outcome. Returns the `gate.Recheck`, or None when nothing was
    pending. A scene that fails stays listed, and `write`/`revise` hold back
    the later scenes that depend on it (`GateBlockers`, #641)."""
    from storyforge import gate
    if not gate.recheck_queue(project_dir, skip):
        return None
    run = gate.recheck_pending(project_dir, log_dir=log_dir, skip=skip,
                               spent_before=spent_before)
    for sid in run.passed:
        log(f'  Re-check passed: {sid}')
    for note in run.notes:   # what a passing re-check didn't record or applied (#599, #622)
        log(f'  {note}')
    if run.failed:
        log(f'  ERROR: the re-check of {run.failed} did not pass: {run.why}. It stays in '
            f'{gate_pending_path()}' + (f', and so do {", ".join(run.left)}' if run.left else '')
            + '; fix it with revise or by hand'
            + (f', or accept its contradictions (`storyforge check --accept {run.failed}`)'
               if run.result is not None
               and any(f.kind == 'contradiction' for f in run.result.findings) else '')
            + f', then `{gate_pending_command()}`.')
    return run


def budgeted_recheck(project_dir: str, log_dir: str, skip: set[str] | frozenset[str],
                     budget, reserved: float = 0.0):
    """`run_recheck` under the run's one cost budget (`costs.RunBudget`):
    the re-checks get what the run's spend so far and `reserved` (the
    forecast of the work it still owes) leave of the threshold. Returns
    `run_recheck`'s answer."""
    from storyforge import api
    before = budget.committed(reserved)
    with api.metered() as meter:   # told apart from the rest of the run's spend
        run = run_recheck(project_dir, log_dir, skip, spent_before=before)
    budget.record(run, actual=meter.cost())
    return run


def _interactive_problem(scene_file: str, before: str) -> str:
    """Why the CLI's scene can't be gated ('' when it can): it wrote no file,
    left it unchanged, or wrote fewer than `_MIN_SCENE_WORDS` words."""
    if not os.path.isfile(scene_file):
        return 'the CLI wrote no scene file'
    with open(scene_file, encoding='utf-8') as f:
        text = f.read()
    if text == before:
        return 'the CLI left the scene file unchanged'
    words = count_prose_words(text)   # the floor counts prose, as the API path's does
    if words < _MIN_SCENE_WORDS:
        return f'only {words} words (the floor is {_MIN_SCENE_WORDS})'
    return ''


def _finish_cli_scene(project_dir: str, scene_id: str, scene_file: str, before: str) -> None:
    """Finish the scene the CLI wrote: put back the illustration markers
    `before` (the scene it rewrote) carried and its prose dropped (#610's
    review, SF-W), and lay out what it changed a sentence per line
    (`scene_layout`)."""
    from storyforge.illustrations import keep_markers
    from storyforge.scene_layout import write_scene
    with open(scene_file, encoding='utf-8') as f:
        written = f.read()
    kept = keep_markers(project_dir, scene_id, before, written, 'the CLI', log)
    if sentence_lines(kept, old=before) != written:
        write_scene(scene_file, kept, old=before, log=log, who=scene_id)


def _pend(project_dir: str, scene_id: str, command: str, why: str) -> str:
    """List the scene in `gate.pending` (saying so if that fails) and return `why`."""
    from storyforge import gate
    try:
        gate.mark_pending(project_dir, scene_id, command, why)
    except (gate.GateError, OSError) as e:
        log(f'ERROR: could not list {scene_id} in {gate.PENDING_PATH}: {e}. Add it by '
            f'hand, or check it before drafting anything after it.')
    return why


def _filter_pending(filtered_ids, project_dir, metadata_csv, force, filter_mode):
    """Filter out already-drafted scenes. Returns (pending_ids, skipped_count)."""
    from storyforge.prompts import get_scene_status

    pending = []
    skipped = 0

    for sid in filtered_ids:
        status = get_scene_status(sid, project_dir)
        if status == 'unreadable':
            log(f'WARNING: scenes/{sid}.md can\'t be read (no permission, or not UTF-8), '
                f'so it is not drafted over. Fix or remove the file, then run write again.')
            skipped += 1
        elif status in ('drafted', 'revised', 'final'):
            if force or filter_mode == 'single':
                pending.append(sid)
                if force:
                    log(f"NOTE: Scene {sid} has status '{status}' — re-drafting (--force)")
                if filter_mode == 'single':
                    log(f"NOTE: Scene {sid} has status '{status}' but was explicitly requested")
            else:
                skipped += 1
        else:
            pending.append(sid)

    return pending, skipped


def _forecast(project_dir: str, pending_ids: list[str], metadata_csv: str,
              write_mode: str, coaching: str, prior_prose: str):
    """`costs.forecast_write` for this run (#563). Every drafted scene is
    gated at `full` coaching, and the gate (extraction, the persistence
    check, the check's readings, a fix) costs several times the draft
    (F-151): a gate run is priced as a re-check. A direct draft is sent
    the shared context and, by `prior_prose`, the earlier prose, both read
    from cache: the token model counts them (on Gawain, about 133k
    cache-read tokens a draft)."""
    from storyforge import costs, gate
    try:
        model = select_model('drafting')
    except RuntimeError as e:
        # a dry run without an API key can't ask the Models API for the
        # newest model (a real run has stopped on the key already): price
        # at the tier's newest listed one
        from storyforge.common import _TASK_TIER
        model = costs._TIER_FALLBACK[_TASK_TIER['drafting']]
        log(f'NOTE: the forecast prices drafts at {model} ({e})')
    avg_words = _avg_word_count(metadata_csv)
    earlier: dict[str, int] = {}
    shared = 0
    if write_mode == 'direct':
        earlier = _forecast_earlier_words(project_dir, pending_ids, prior_prose, avg_words)
        from storyforge.common import build_shared_context
        from storyforge.series import SeriesError
        from storyforge.source import SourceError
        try:
            shared = sum(len(b.get('text', '')) for b in
                         build_shared_context(project_dir, model)) // 4
        except SeriesError:
            raise   # never a forecast without the canon (main checks it first)
        except (OSError, SourceError) as e:   # a source not imported, ...
            log(f'WARNING: the forecast leaves out the shared context ({e})')
    return costs.forecast_write(
        project_dir, pending_ids, avg_words, model,
        gate_per_scene=(gate.write_gate_cost_per_scene() + _source_check_cost(project_dir)
                        if coaching == 'full' else 0.0),
        earlier_words=earlier, shared_tokens=shared, batch=write_mode == 'batch')


def _source_check_cost(project_dir: str) -> float:
    """The gate's source check per scene in a faithful adaptation (#557),
    else 0."""
    from storyforge import gate_source
    ctx = gate_source.setup(project_dir)
    return gate_source.COST_PER_SCENE if ctx is not None and ctx.active() else 0.0


def _forecast_earlier_words(project_dir: str, pending_ids: list[str], prior_prose: str,
                            avg_words: int) -> dict[str, int]:
    """The words of earlier prose each pending scene will be drafted with,
    for the forecast: in `full` mode the manuscript before it (a scene
    still to draft at `avg_words`), up to `prompts.FULL_MAX_WORDS`; in
    `window` mode about two scenes."""
    if prior_prose == 'none':
        return {}
    if prior_prose == 'window':
        return {s: 2 * avg_words for s in pending_ids}
    from storyforge import ledger
    from storyforge.prompts import FULL_MAX_WORDS
    order = ledger.scene_order(project_dir)
    pending = set(pending_ids)
    out, words = {}, 0
    for sid in sorted(order, key=order.get):
        if sid in pending:
            out[sid] = min(words, FULL_MAX_WORDS)
        path = os.path.join(project_dir, 'scenes', f'{sid}.md')
        if sid in pending or not os.path.isfile(path):
            words += avg_words if sid in pending else 0
        else:
            words += len(read_scene_prose(path).split())
    return out


def _avg_word_count(metadata_csv: str) -> int:
    """Calculate average target word count from metadata CSV."""
    from storyforge.csv_cli import get_column
    values = get_column(metadata_csv, 'target_words')
    nums = []
    for v in values:
        try:
            n = int(v)
            if n > 0:
                nums.append(n)
        except (ValueError, TypeError):
            pass
    return int(sum(nums) / len(nums)) if nums else 2000


def _detect_briefs(project_dir: str) -> bool:
    """Check if scene briefs exist for brief-aware drafting."""
    briefs_csv = os.path.join(project_dir, 'reference', 'scene-briefs.csv')
    if not os.path.isfile(briefs_csv):
        return False
    with open(briefs_csv) as f:
        lines = [l.strip() for l in f if l.strip()]
    # At least one non-empty data row
    for line in lines[1:]:
        fields = line.split('|')
        if len(fields) > 1 and any(f.strip() for f in fields[1:]):
            log(f'Detected scene briefs — using brief-aware drafting')
            return True
    return False


def _build_prompt(scene_id: str, project_dir: str, coaching: str,
                  use_briefs: bool, system_context: bool = False,
                  rewrite: bool = False) -> str:
    """Build the drafting prompt for a scene.

    Args:
        scene_id: Scene identifier.
        project_dir: Project root directory.
        coaching: Coaching level (full/coach/strict).
        use_briefs: Whether to use brief-aware prompts.
        system_context: When True, shared reference material is provided via
            the API system parameter and should not be inlined in the prompt.
        rewrite: Treat a scene that has prose as a rewrite (rethink plan
            §3.4): at `full` coaching with briefs, its prose on disk
            (`current_prose`) goes in the prompt as a voice reference only.
            A scene with no prose, other coaching levels, and the prompt
            without briefs are unchanged.

    Raises:
        ValueError: with `rewrite`, the scene's file can't be read.
    """
    from storyforge.common import get_plugin_dir
    plugin_dir = get_plugin_dir()

    if use_briefs:
        from storyforge.prompts import build_scene_prompt_from_briefs
        from storyforge.elaborate import get_scene
        scene = get_scene(scene_id, os.path.join(project_dir, 'reference'))
        deps = scene.get('continuity_deps', '') if scene else ''
        dep_scenes = [d.strip() for d in deps.split(';') if d.strip()] if deps else None
        voice = current_prose(project_dir, scene_id) if rewrite and coaching == 'full' else ''
        return build_scene_prompt_from_briefs(scene_id, project_dir, plugin_dir,
                                              coaching, dep_scenes=dep_scenes,
                                              system_context=system_context,
                                              voice_reference=voice)
    else:
        from storyforge.prompts import build_scene_prompt
        return build_scene_prompt(scene_id, project_dir, coaching,
                                  api_mode=True,
                                  system_context=system_context)


def current_prose(project_dir: str, scene_id: str) -> str:
    """The scene's prose on disk without illustration markers (they are
    never prose), '' when it has none (no file, or an empty one).

    Raises:
        ValueError: the file is there but can't be read (not UTF-8, no
            permission), naming it: a rewrite must not lose its voice
            reference unnoticed.
    """
    path = os.path.join(project_dir, 'scenes', f'{scene_id}.md')
    if not os.path.isfile(path):
        return ''
    try:
        return read_scene_prose(path).strip()
    except (OSError, UnicodeDecodeError) as e:
        raise ValueError(f'could not read {path} for the rewrite\'s voice reference: {e}') from e


def _output_file(project_dir: str, scene_id: str, coaching: str) -> str:
    """Where a reply for ``scene_id`` is saved: the scene file at coaching
    ``full``; the brief or constraint list in working/coaching/ otherwise
    (the coach and strict prompts ask for that, not prose)."""
    if coaching == 'coach':
        return os.path.join(project_dir, 'working', 'coaching', f'brief-{scene_id}.md')
    if coaching == 'strict':
        return os.path.join(project_dir, 'working', 'coaching', f'constraints-{scene_id}.md')
    return os.path.join(project_dir, 'scenes', f'{scene_id}.md')


def _extract_scene_from_response(log_file: str, out_file: str,
                                 prose: bool = True) -> str:
    """Write the reply in API response ``log_file`` to ``out_file``.

    Returns '' when written, otherwise why the reply must not be written, and
    ``out_file`` is left as it was: the log could not be read, the model
    refused or was cut off (``api.stop_problem``), or the reply is empty. With
    ``prose`` (a scene, not a coaching brief) the reply must also pass
    ``parsing.unsafe_scene_reason`` and have at least ``_MIN_SCENE_WORDS``.

    Before this a reply cut off mid-sentence passed the 100-word floor and was
    committed as a drafted scene, and batch mode could not tell: its saved
    response had no ``stop_reason``. Coach and strict replies were written
    over the scene's prose.
    """
    from storyforge.parsing import (
        extract_single_scene, clean_scene_content, unsafe_scene_reason,
    )
    try:
        with open(log_file) as f:
            response = json.load(f)
    except (OSError, ValueError) as e:
        return f'could not read the response log ({e})'
    problem = stop_problem(response)
    if problem:
        return problem

    text = extract_text_from_file(log_file)
    if not text.strip():
        return 'the API response is empty'

    if prose:
        extracted = extract_single_scene(text)
        content = extracted if extracted else text
        # Strip writing-agent artifacts (scene title headers, continuity blocks)
        content = clean_scene_content(content)

        old_text = None
        if os.path.isfile(out_file):
            with open(out_file) as f:
                old_text = f.read()
        reason = unsafe_scene_reason(content, old_text)
        if reason:
            return reason
        words = count_prose_words(content)
        if words < _MIN_SCENE_WORDS:
            return f'only {words} words (the floor is {_MIN_SCENE_WORDS})'
        if old_text:
            # a redraft of an illustrated scene keeps its illustrations
            # (#610's review, SF-W): the model has no reason to copy a marker
            from storyforge.illustrations import keep_markers
            content = keep_markers(os.path.dirname(os.path.dirname(os.path.abspath(out_file))),
                                   os.path.basename(out_file)[:-len('.md')],
                                   old_text, content, 'the redraft', log)
        notes: list[str] = []
        content = sentence_lines(content, old=old_text, notes=notes)
        for note in notes:
            log(f'  NOTE: {os.path.basename(out_file)[:-len(".md")]}: {note}')
    else:
        content = text

    os.makedirs(os.path.dirname(out_file), exist_ok=True)
    with open(out_file, 'w') as f:
        f.write(content)
    return ''


_MIN_SCENE_WORDS = 100


def gate_prose_path() -> str:
    from storyforge import gate
    return gate.PROSE_PATH


def gate_source_fix_path() -> str:
    from storyforge import gate
    return gate.SOURCE_FIX_PATH


def gate_source_notes_path() -> str:
    from storyforge import gate
    return gate.SOURCE_NOTES_PATH


def gate_pending_command() -> str:
    """`storyforge check --pending` with the run's check-method flag, if
    it forced one (#738, `gate.pending_command`)."""
    from storyforge import gate
    return gate.pending_command()


def gate_pending_path() -> str:
    from storyforge.gate import PENDING_PATH
    return PENDING_PATH


def gate_advisory_path() -> str:
    from storyforge.gate import ADVISORY_PATH
    return ADVISORY_PATH


def gate_state_paths() -> list[str]:
    """What the gate saves beside the ledger: each scene's typed state
    (#648) and stage sheet (#647), committed with the scene so another
    clone doesn't pay for them again or check without them (#648's review,
    CR-7)."""
    from storyforge.stage_sheet import SHEETS_DIR
    from storyforge.typed_state import STATE_DIR
    return [STATE_DIR.replace(os.sep, '/') + '/', SHEETS_DIR.replace(os.sep, '/') + '/']


from storyforge.git import CommitError  # noqa: E402  (raised by `_commit`)


def _commit(project_dir: str, message: str, paths: list[str]) -> None:
    """`git.commit_or_raise`: a failed commit raises `CommitError` with
    git's reason (and leaves nothing staged), and the caller stops
    committing, since the next commit's paths (`reference/`,
    `working/logs/`, `working/coaching/`) would sweep these files in under
    the wrong message. Nothing to commit is not a failure; a failed push
    stays a WARNING (the commit is made) and goes in the closing summary."""
    from storyforge import git
    git.commit_or_raise(project_dir, message, paths)


#: where a write run leaves files after (or besides) its scenes' commits,
#: committed at its end (#699): the cost ledger (every call, including those
#: after the last commit), the pipeline row the review phase updates after
#: its own commits (and its review and recommendations, if those commits
#: failed), the drift check's cues, and `reference/` (as a scene commit takes
#: it), for what the last commit's pre-commit sync regenerated after staging,
#: such as scenes-review.md, and the stage sheets (a resumed session saves the
#: sheet of the scene before its first before drafting, #720: committed with
#: that scene's notes, or here when the session stops first).
#: `working/logs/` is ignored in a book (`templates/gitignore`); it is listed
#: for a repo that tracks it. Only what the run changed is committed
#: (`_commit_bookkeeping`).
BOOKKEEPING_PATHS = ('working/costs/', 'working/pipeline.csv', 'working/timeline-cues.csv',
                     'working/reviews/', 'working/logs/', 'reference/',
                     'working/stage-sheets/')


def _is_bookkeeping(rel: str) -> bool:
    """`rel` (relative to the project, `/`-separated) is under
    `BOOKKEEPING_PATHS`, or is a `working/recommendations*.md`."""
    if any(rel == p or (p.endswith('/') and rel.startswith(p)) for p in BOOKKEEPING_PATHS):
        return True
    return (rel.startswith('working/recommendations') and rel.endswith('.md')
            and '/' not in rel[len('working/'):])


def _commit_bookkeeping(project_dir: str, before: dict[str, str] | None) -> bool:
    """Commit what the run left under `BOOKKEEPING_PATHS` (#699), on any
    run that gets this far: one that finished, stopped for a read, had
    scenes fail, or stopped part-way through its mode (`main` calls it on
    that `SystemExit` too). Not called after a failed commit (`main`).

    `before` is `git.changed_files` as the run started. Only files the run
    changed are committed: one already changed before it, and changed
    again, is the author's to commit (named, WARNING), so the commit never
    takes edits that aren't the run's. After the commit, anything the run
    changed that is still uncommitted, anywhere in the project, is named
    (WARNING). False, with an ERROR, when the commit fails or git can't
    say what changed: the run then exits 1. A failed push is a WARNING and
    in the closing summary, as for every commit `write` makes."""
    from storyforge import git
    try:
        now = git.changed_files(project_dir)
        if before is None or now is None:
            log('ERROR: the run\'s bookkeeping (cost ledger, pipeline row, reviews) is not '
                'committed: git could not say what the run changed. Commit it by hand '
                '(`git status`), and push.')
            return False
        # git names them relative to the project, `/`-separated
        ours = sorted(p for p in now if _is_bookkeeping(p) and p not in before)
        theirs = sorted(p for p in now if _is_bookkeeping(p) and p in before
                        and now[p] != before[p])
        if theirs:
            log(f'WARNING: {len(theirs)} file(s) the run wrote to were already changed before '
                f'it, so they are not committed with its bookkeeping (your edits would go in '
                f'too): {", ".join(theirs[:8])}' + (' ...' if len(theirs) > 8 else '')
                + '. Commit them yourself.')
        if ours:
            _commit(project_dir, 'Write: run bookkeeping (costs, pipeline, reviews)', ours)
        after = git.changed_files(project_dir) or {}
    except (CommitError, OSError) as e:
        log(f'ERROR: the run\'s bookkeeping is not committed: {e}. Commit it by hand '
            f'(`git status`), and push.')
        return False
    left = sorted(p for p in after if p not in theirs
                  and (p not in before or after[p] != before[p]))
    if left:
        log(f'WARNING: the run left {len(left)} file(s) uncommitted: '
            f'{", ".join(left[:8])}' + (' ...' if len(left) > 8 else '')
            + '. Check them (`git status`) and commit them by hand.')
    return True


def _verify_and_commit_scene(scene_id: str, project_dir: str, scenes_dir: str,
                             metadata_csv: str, coaching: str,
                             head_before: str, written_by: str = '',
                             gate_failed: bool = False, commit: bool = True) -> tuple:
    """Verify and commit a drafted scene. Returns (word_count, success).
    ``written_by`` names the model the refusal fallback used, for the commit
    message. ``gate_failed``: the scene didn't pass the gate, which the
    commit message says, and its PR task stays unticked. When something else
    already committed (the interactive CLI), the gate's files are committed
    on their own. A commit that fails raises `CommitError` (the scene is
    verified and its files written); ``commit=False`` (batch mode after a
    failed commit) verifies and writes without committing."""
    scene_file = os.path.join(scenes_dir, f'{scene_id}.md')
    word_count = 0

    if coaching in ('coach', 'strict'):
        coaching_file = _output_file(project_dir, scene_id, coaching)
        if not os.path.isfile(coaching_file):
            log(f'ERROR: Coaching output not created: {coaching_file}')
            return 0, False
        with open(coaching_file) as f:
            word_count = len(f.read().split())
    else:
        if not os.path.isfile(scene_file):
            log(f'ERROR: Scene file not created: {scene_file}')
            return 0, False
        word_count = len(read_scene_prose(scene_file).split())
        if word_count < _MIN_SCENE_WORDS:
            log(f'ERROR: Scene file suspiciously short ({word_count} words): {scene_file}')
            return 0, False
        update_field(metadata_csv, scene_id, 'word_count', str(word_count))
        update_field(metadata_csv, scene_id, 'status', 'drafted')
        log(f'Updated metadata.csv: {scene_id} word_count={word_count} status=drafted')

    # Check if commit already happened
    from storyforge.git import _git
    r = _git(project_dir, 'rev-parse', 'HEAD', check=False)
    head_after = r.stdout.strip() if r.returncode == 0 else 'none'

    if head_before == head_after:
        log(f'Creating commit for scene {scene_id}...')
        if coaching in ('coach', 'strict'):
            paths = ['working/coaching/', 'working/logs/']
            msg = f'{coaching.capitalize()}: {scene_id}'
        else:
            paths = [f'scenes/{scene_id}.md', 'reference/', 'working/logs/',
                     'working/audit-log.csv', 'working/.audit-snapshot.csv',
                     gate_pending_path(), gate_prose_path(), gate_source_fix_path(),
                     gate_source_notes_path(), gate_advisory_path(), *gate_state_paths()]
            msg = f'Draft scene {scene_id}'
        if written_by:
            msg += f' (refusal fallback: written by {written_by})'
        if gate_failed:
            msg += f' (did not pass the gate; listed in {gate_pending_path()})'

        if not commit:
            return word_count, True
        _commit(project_dir, msg, paths)
    elif coaching == 'full':
        if not commit:
            return word_count, True
        _commit(project_dir, f'Gate scene {scene_id}',
                [f'scenes/{scene_id}.md', 'reference/', 'working/audit-log.csv',
                 'working/.audit-snapshot.csv', gate_pending_path(), gate_prose_path(),
                 gate_source_fix_path(), gate_source_notes_path(), gate_advisory_path(),
                 *gate_state_paths()])

    # Push
    from storyforge.git import _push
    _push(project_dir)   # checked: a failed push is a WARNING

    r = _git(project_dir, 'rev-parse', '--short', 'HEAD', check=False)
    commit_short = r.stdout.strip() if r.returncode == 0 else 'unknown'
    log(f'SUCCESS: Scene {scene_id} — {word_count} words, commit {commit_short}')

    if not gate_failed:
        update_pr_task(f'Draft scene {scene_id}', project_dir)

    return word_count, True


def _run_batch_mode(pending_ids, project_dir, scenes_dir, log_dir,
                    metadata_csv, coaching, use_briefs, force, filter_mode):
    """Run batch API mode. Returns a `DraftOutcome`: ``failed`` names each
    scene not drafted and why, ``uncommitted`` each written but not
    committed. A bad reply skips only
    its scene; its response is kept in ``log_dir``. A refused scene is
    retried once directly with the refusal fallback, which the Batches API
    does not accept."""
    log('Building prompts for batch submission...')

    batch_file = os.path.join(log_dir, f'drafting-batch-{os.getpid()}.jsonl')
    model = select_model('drafting')
    batch_scene_ids = []
    prompts: dict[str, str] = {}

    # Build shared context once for prompt caching across all scenes
    from storyforge.common import build_shared_context
    from storyforge.api import build_batch_request
    system = build_shared_context(project_dir, model=model)

    for scene_id in pending_ids:
        scene_file = os.path.join(scenes_dir, f'{scene_id}.md')

        # Skip already-drafted unless --force
        if not force and filter_mode != 'single':
            kept = _already_drafted(scenes_dir, scene_id)
            if kept:
                log(f'Scene {scene_id} {kept}, skipping')
                continue

        try:   # as direct mode: prose on disk makes it a rewrite
            prompt = _build_prompt(scene_id, project_dir, coaching, use_briefs,
                                   system_context=bool(system), rewrite=True)
        except ValueError as e:
            log(f'ERROR: {e}')
            sys.exit(1)
        if not prompt:
            log(f'ERROR: Failed to build prompt for scene {scene_id}')
            sys.exit(1)

        # Build JSONL line using batch request helper (includes system blocks)
        request = build_batch_request(scene_id, prompt, model, 8192,
                                      system=system or None)
        prompts[scene_id] = prompt
        with open(batch_file, 'a') as f:
            f.write(json.dumps(request) + '\n')
        batch_scene_ids.append(scene_id)

    if not batch_scene_ids:
        log('No scenes to submit in batch.')
        return DraftOutcome(0, 0, [])

    log(f'Submitting batch with {len(batch_scene_ids)} scenes...')

    batch_id = submit_batch(batch_file)
    if not batch_id:
        log('ERROR: Failed to submit batch.')
        sys.exit(1)
    log(f'Batch submitted: {batch_id}')

    log('Polling batch for completion...')
    results_url = poll_batch(batch_id, log_fn=log)
    log('Batch complete. Downloading results...')

    batch_output_dir = os.path.join(log_dir, f'batch-{os.getpid()}')
    os.makedirs(batch_output_dir, exist_ok=True)
    # Refused and cut-off replies are kept: each is retried or refused below.
    download_batch_results(results_url, batch_output_dir, batch_output_dir,
                           keep_incomplete=True)

    # Process each scene result
    drafted_count = 0
    total_words = 0
    failed: list[str] = []
    uncommitted: list[str] = []
    commit_failed = ''   # the scene whose commit failed: later ones are written, not committed
    from storyforge.git import _git

    for scene_id in batch_scene_ids:
        scene_json = os.path.join(batch_output_dir, f'{scene_id}.json')

        r = _git(project_dir, 'rev-parse', 'HEAD', check=False)
        head_before = r.stdout.strip() if r.returncode == 0 else 'none'

        # Check batch status
        status_file = os.path.join(batch_output_dir, f'.status-{scene_id}')
        batch_status = 'fail'
        if os.path.isfile(status_file):
            with open(status_file) as f:
                batch_status = f.read().strip()

        if batch_status != 'ok':
            log(f'ERROR: Batch failed for scene {scene_id}. Skipping.')
            failed.append(f'{scene_id} (batch request failed)')
            continue

        if not os.path.isfile(scene_json):
            log(f'ERROR: No batch response for scene {scene_id}. Skipping.')
            failed.append(f'{scene_id} (no response)')
            continue

        # Log usage (batch=True for 50% discount pricing) — paid either way
        _log_api_usage(scene_json, 'draft', scene_id, model, project_dir,
                       batch=True)

        if _is_refusal(scene_json) and commit_failed:
            # a retry is paid for, and its reply couldn't be committed
            log(f'ERROR: Scene {scene_id} was refused in the batch; not retried, since the '
                f'commit of {commit_failed} failed.')
            failed.append(f'{scene_id} (refused in the batch; not retried after the commit '
                          f'of {commit_failed} failed)')
            continue
        if _is_refusal(scene_json):
            retry_log = os.path.join(log_dir, f'drafting-{scene_id}.json')
            log(f'Scene {scene_id} was refused in the batch; retrying it directly '
                f'with the refusal fallback...')
            try:
                invoke_to_file(prompts[scene_id], model, retry_log, 8192,
                               label=f'drafting {scene_id}', system=system or None,
                               fallback=True)
            except RefusalError:
                pass  # logged to retry_log; the extract below names it
            except Exception as e:
                log(f'ERROR: The retry of scene {scene_id} failed: {e}. Skipping.')
                failed.append(f'{scene_id} (refused in the batch; the retry failed: {e})')
                continue
            _log_api_usage(retry_log, 'draft', scene_id, model, project_dir)
            scene_json = retry_log

        reason = _extract_scene_from_response(
            scene_json, _output_file(project_dir, scene_id, coaching),
            prose=False)  # batch writes briefs and constraints only
        if reason:
            # Keep the paid reply: the batch directory is removed below.
            kept = os.path.join(log_dir, f'drafting-{scene_id}.json')
            if scene_json != kept:
                shutil.copyfile(scene_json, kept)
            log(f'ERROR: Not writing scene {scene_id}: {reason.rstrip(".")}. Skipping.')
            log(f'See full output: {kept}')
            failed.append(f'{scene_id} ({reason.rstrip(".")})')
            continue

        # Verify and commit. Every reply is already paid for, so after a
        # failed commit the rest are still written, but not committed: their
        # commits would sweep in the earlier scene's files
        try:
            wc, ok = _verify_and_commit_scene(
                scene_id, project_dir, scenes_dir, metadata_csv, coaching,
                head_before, written_by=_written_by(scene_json), commit=not commit_failed,
            )
        except CommitError as e:
            log(f'ERROR: {scene_id} is written, but {e}. The rest of the batch is written '
                f'without committing.')
            commit_failed = scene_id
            uncommitted.append(f'{scene_id} ({e})')
            continue
        if ok and commit_failed:
            uncommitted.append(f'{scene_id} (not committed: the commit of {commit_failed} '
                               f'failed first)')
        elif ok:
            drafted_count += 1
            total_words += wc
        else:
            failed.append(f'{scene_id} (failed verification; see the ERROR above)')

    # Cleanup
    _safe_remove(batch_file)
    _safe_rmdir(batch_output_dir)

    return DraftOutcome(drafted_count, total_words, failed, uncommitted=uncommitted)


def _stop_after(project_dir: str, asked: int | None) -> int:
    """How many scenes a session drafts before it stops for a read: `asked`
    (0: no stop), else 3 when no scene of the book has prose yet (the first
    pages are where a voice goes wrong), else no stop."""
    if asked is not None:
        return asked
    scenes_dir = os.path.join(project_dir, 'scenes')
    has_prose = os.path.isdir(scenes_dir) and any(
        n.endswith('.md') and read_scene_prose(os.path.join(scenes_dir, n)).strip()
        for n in os.listdir(scenes_dir))
    return 0 if has_prose else 3


def _session_model(dry_run: bool) -> str:
    """The session writer's model (`select_model('drafting')`). A dry run
    without an API key can't ask the Models API, so it names the tier's
    newest listed model, said once; a real run has stopped on the key."""
    try:
        return select_model('drafting')
    except RuntimeError as e:
        if not dry_run:
            raise
        from storyforge import costs
        from storyforge.common import _TASK_TIER
        model = costs._TIER_FALLBACK[_TASK_TIER['drafting']]
        if not getattr(_session_model, 'said', False):
            log(f'NOTE: the dry run takes the writer as {model} ({e})')
            _session_model.said = True
        return model


def _session_forecast(project_dir: str, pending_ids: list[str], metadata_csv: str,
                      count: int | None = None):
    """`costs.WriteForecast` for a writing session (`session.forecast`) over
    the first `count` of `pending_ids` in reading order (all when None): the
    scenes a session that stops for a read will draft (#708). The story so
    far is sized as the session sizes it, for every pending scene."""
    from storyforge import ledger, session, voice_book
    from storyforge.common import ReferenceDocError
    from storyforge.costs import WriteForecast
    model = _session_model(dry_run=True)
    order = ledger.scene_order(project_dir)
    pending_ids = sorted(pending_ids, key=lambda s: order.get(s, float('inf')))
    avg = _avg_word_count(metadata_csv)
    try:
        system = session.system_blocks(project_dir)
        system_tokens = sum(len(b['text']) for b in system) // 4
        reserve = (int(avg * session.TOKENS_PER_WORD) + 700) * len(pending_ids)
        story, _ = session.story_so_far(project_dir, pending_ids[0],
                                        session.story_cap_words(model, system_tokens, reserve))
        review = bool(voice_book.checks_text(project_dir))
    except (session.SessionError, ReferenceDocError) as e:
        log(f'ERROR: {e}. Nothing was drafted.')
        sys.exit(1)
    try:
        review_model = select_model('revision')
    except RuntimeError:
        review_model = model
    draft, gate_cost, basis = session.forecast(
        project_dir, pending_ids[:count], model, avg, len(story.split()), system_tokens, review,
        review_model=review_model)
    resume = _resume_extraction(project_dir, pending_ids[0])
    if resume is not None:
        prev, _, cost = resume
        draft += cost
        basis += f'; ~${cost:.2f} to extract {prev}\'s stage at the resume'
    return WriteForecast(draft, gate_cost, basis)


#: The cost ledger's operation for a resumed session's stage extraction (#720)
STAGE_RESUME_OPERATION = 'stage-resume'


def _resume_extraction(project_dir: str, first: str) -> tuple[str, str, float] | None:
    """When a session opening at `first` will extract the stage the scene
    before it left (#720: that scene has prose but no sheet of it as it
    stands, `stage_sheet.carried_stage`'s `extract`): (that scene, the
    extraction's model, its forecast cost). None when it won't."""
    from storyforge import stage_sheet
    carry = stage_sheet.carried_stage(project_dir, first)
    if not carry.extract:
        return None
    return (carry.prev, *_resume_price(project_dir, carry.prev, dry_run=True))


def _resume_price(project_dir: str, prev: str, dry_run: bool) -> tuple[str, float]:
    """(the stage extraction's model, what extracting `prev`'s sheet should
    cost). A dry run without an API key can't ask the Models API, so it
    prices the extraction tier's newest listed model; a real run has the
    key."""
    from storyforge import stage_sheet
    try:
        model = stage_sheet.resolve_model()
    except RuntimeError:
        if not dry_run:
            raise
        from storyforge import costs
        from storyforge.common import _TASK_TIER
        model = costs._TIER_FALLBACK[_TASK_TIER['extraction']]
    prose = read_scene_raw(project_dir, prev) or ''
    return model, stage_sheet.extraction_cost(prose, model)


def _resume_stage(project_dir: str, first: str, carry, log_dir: str, dry_run: bool):
    """The stage the scene before a resumed session's first (`first`,
    whose `stage_sheet.carried_stage` is `carry`) left, when it
    has prose but no sheet of it (`carry.extract`, #707's fallback found
    none usable): its sheet extracted now, from its prose as it stands
    (`stage_sheet.extract_sheet`, the `stage-sheet` gate method's
    extraction; one small-model call, metered and logged to the cost ledger
    as `STAGE_RESUME_OPERATION`), saved as its extracted sheet so a later
    run reuses it while the prose is unchanged, and its end state carried
    (#720). Returns the `stage_sheet.Carried` to open with.

    The extracted sheet's quality isn't established yet (#646), so the log
    says the carried stage was extracted at the resume, with the notes on
    what it couldn't record; an extraction that fails, or records no
    event, carries nothing and says why, and the session goes on (as it
    did before, with no stage). A dry run says it would extract, and what
    that costs, and calls nothing."""
    from storyforge import api, stage_sheet
    from storyforge.world_table import WorldTableError
    prev = carry.prev
    log(f'Session: {carry.note}')
    model, cost = _resume_price(project_dir, prev, dry_run)
    none = stage_sheet.Carried([], prev=prev)
    if dry_run:
        log(f'Session (dry run): would extract {prev}\'s stage sheet from its prose as it '
            f'stands (one call on {model}, ~${cost:.2f}) and carry its end state')
        return none
    log(f'Session: extracting {prev}\'s stage sheet from its prose as it stands (one call '
        f'on {model}, ~${cost:.2f})')
    with api.metered() as meter:
        try:
            got = stage_sheet.extract_sheet(
                project_dir, prev, model=model,
                log_file=os.path.join(log_dir, 'stage-resume', f'{prev}.json'))
        except (stage_sheet.StageSheetError, WorldTableError, OSError) as e:
            log(f'WARNING: {prev}\'s stage sheet could not be extracted ({e}); no state '
                f'carried over, and the session goes on without it')
            return none
        finally:
            try:
                meter.log(project_dir, STAGE_RESUME_OPERATION, prev)
            except Exception as e:   # the ledger only; never the run
                log(f'WARNING: could not log the cost of {STAGE_RESUME_OPERATION} {prev}: {e}')
    for note in got.notes:
        log(f'  NOTE: {prev}: stage sheet, not recorded or checked: {note}')
    if got.unrecorded:
        log(f'WARNING: {prev}\'s stage sheet, extracted at the resume, can\'t give its end '
            f'state ({got.unrecorded}); no state carried over, and the sheet is not saved')
        return none
    again = stage_sheet.carried_stage(project_dir, first)
    if again.source != 'extracted':
        log(f'Session: {again.note or "no state carried over"}')
        return none
    return again


def _has_prose(path: str) -> bool:
    """Whether a scene file exists and holds prose; a missing file has none."""
    return os.path.isfile(path) and bool(read_scene_prose(path).strip())


def _run_session_mode(pending_ids, project_dir, scenes_dir, log_dir, metadata_csv, *,
                      dry_run, budget, stop_after, scene_forecast: float = 0.0) -> DraftOutcome:
    """Draft `pending_ids`, in reading order, in one writing session (#655,
    `storyforge.session`). After each scene: the tense check, the voice
    review, the gate with the session's writer as its fixer, the writer's
    stage note against the extracted sheet, the commit, and the re-checks
    the scene owes. A drafted scene between two to draft is put in the
    conversation in its place. The session stops, saying why, at
    `stop_after` scenes (0: never), at the cost threshold (the next scene's
    forecast reserved), and at anything that makes the next scene build on
    something wrong: a reply that isn't a scene, a scene still in the
    wrong tense, one that fails verification, or one the gate stops on that
    can't be committed provisionally (as `--keep-going` would)."""
    from storyforge import gate, ledger, session, stage_sheet, voice_book, voice_review
    from storyforge.common import ReferenceDocError
    from storyforge.costs import check_threshold
    from storyforge.elaborate import get_scenes
    from storyforge.git import _git
    from storyforge.illustrations import keep_markers
    if not pending_ids:
        log('Session: nothing to draft.')
        return DraftOutcome(0, 0, [])
    order = ledger.scene_order(project_dir)
    pending_ids = sorted(pending_ids, key=lambda s: order.get(s, float('inf')))
    model = _session_model(dry_run)
    rows = {r['id']: r for r in get_scenes(os.path.join(project_dir, 'reference'))}
    avg_tokens = int(_avg_word_count(metadata_csv) * session.TOKENS_PER_WORD) + 700
    try:
        system = session.system_blocks(project_dir)
        notes_wanted = session.brief_notes_wanted(project_dir)
        system_tokens = sum(len(b['text']) for b in system) // 4
        story, notes = session.story_so_far(
            project_dir, pending_ids[0],
            session.story_cap_words(model, system_tokens, avg_tokens * len(pending_ids)))
        anchors = voice_book.read_folder(project_dir).anchors
        checks = voice_book.checks_text(project_dir)
    except (session.SessionError, ReferenceDocError) as e:
        log(f'ERROR: {e}. Nothing was drafted.')
        sys.exit(1)
    for note in notes:
        log(f'Session: {note}')
    if not notes_wanted:
        log('Session: the briefs\' note columns are left out (drafting.brief_notes: exclude)')
    if not checks:
        log(f'NOTE: {voice_book.CHECKS_FILE} has no checks yet, so no scene gets a voice '
            f'review')
    # the stage the scene before the first left: its extracted sheet, else the
    # writer's note from the session that drafted it (#707); with neither of
    # its prose as it stands, its sheet extracted now (#720)
    carry = stage_sheet.carried_stage(project_dir, pending_ids[0])
    resumed = carry.extract
    if resumed:
        carry = _resume_stage(project_dir, pending_ids[0], carry, log_dir, dry_run)
    carried = stage_sheet.render(carry.entries) if carry.entries else ''
    if carry.entries and resumed:
        log(f'Session: the stage {carry.prev} left is carried from its stage sheet extracted '
            f'at this resume ({len(carry.entries)} state(s)); the extracted sheet\'s quality '
            f'is not yet established (#646)')
    elif carry.entries:
        log(f'Session: the stage {carry.prev} left is carried from its '
            f'{stage_sheet.SOURCE_LABELS[carry.source]} ({len(carry.entries)} state(s))'
            + (f'; {carry.note}' if carry.note else ''))
    elif carry.note and not resumed:
        log(f'Session: {carry.note}')
    # the scenes between the first and the last to draft that this run
    # won't write: drafted ones go in the conversation; others are gaps
    span = [s for s in sorted(order, key=order.get)
            if order[pending_ids[0]] <= order[s] <= order[pending_ids[-1]]]
    between = {s for s in span if s not in pending_ids}
    # a cut or merged scene has no file, and an undrafted one may have none
    # either: neither is read, here or as the session reaches it
    gaps = [s for s in between
            if (rows.get(s) or {}).get('status', '').lower() not in ('cut', 'merged')
            and not _has_prose(os.path.join(scenes_dir, f'{s}.md'))]
    if gaps:
        log(f'WARNING: the session writes past {len(gaps)} scene(s) with no prose that it '
            f'won\'t draft (held, or left out by the filter): {", ".join(gaps[:8])}'
            + (' ...' if len(gaps) > 8 else ''))
    if dry_run:
        system_words = sum(len(b['text'].split()) for b in system)
        log(f'Session (dry run): the writer\'s standing context is {system_words:,} words; '
            f'{len(pending_ids)} scene(s) would be drafted'
            + (f', stopping after {stop_after} for a read' if stop_after else ''))
        said: list[str] = []
        print(session.scene_plan(project_dir, pending_ids[0], notes=notes_wanted,
                                 anchors=anchors, carried=carried, said=said,
                                 sheets_sent=set()))
        for note in said:
            log(f'  NOTE: {pending_ids[0]}: {note}')
        return DraftOutcome(0, 0, [])
    stamp = time.strftime('%Y%m%d-%H%M%S')
    sess = session.Session(project_dir, model, system, story,
                           os.path.join(log_dir, session.LOG_SUBDIR, stamp))
    review_model = select_model('revision')
    before = gate.snapshot(project_dir)
    drafted, words = 0, 0
    failed, provisional, uncommitted, recheck_open, unreviewed = [], [], [], [], []
    tense_of = {sid: get_field(metadata_csv, sid, 'tense') for sid in pending_ids}

    def stop_rest(i: int, why: str) -> None:
        failed.extend(f'{s} (not attempted: {why})' for s in pending_ids[i:])

    # the series' character sheets the writer has had this session: each
    # comes once, with its character's first scene (`session.scene_plan`)
    sheets_sent: set[str] = set()

    for i, sid in enumerate(pending_ids):
        for s in span[:span.index(sid)]:
            if s in between:
                path_between = os.path.join(scenes_dir, f'{s}.md')
                if _has_prose(path_between):
                    prose_between = read_scene_prose(path_between)
                    sess.insert((rows.get(s) or {}).get('title') or s, prose_between)
                    carried = ''
                between.discard(s)
        if stop_after and drafted >= stop_after:
            log(f'Session: stopped after {drafted} scene(s) for a read. Run it again to go on '
                f'(drafted scenes become the story so far), or pass --stop-after 0.')
            break
        if not check_threshold(budget.committed(scene_forecast)):
            log('ERROR: the session stopped at the cost threshold (the next scene\'s forecast '
                'reserved); raise STORYFORGE_COST_THRESHOLD or run it again to go on.')
            stop_rest(i, 'the cost threshold')
            break
        log(f'--- Scene {sid} ({i + 1}/{len(pending_ids)}) ---')
        r = _git(project_dir, 'rev-parse', 'HEAD', check=False)
        head_before = r.stdout.strip() if r.returncode == 0 else 'none'
        said: list[str] = []
        try:
            plan = session.scene_plan(project_dir, sid, notes=notes_wanted, anchors=anchors,
                                      carried=carried, said=said, sheets_sent=sheets_sent)
            for note in said:
                log(f'  NOTE: {note}')
            draft = sess.write(sid, plan)
            check = voice_book.check_tense(draft.prose, tense_of[sid])
            if check.verdict == voice_book.TENSE_MISMATCH:
                log(f'  Tense: {check.detail}; sent back to the writer')
                draft = sess.rewrite(sid, check.detail)
                check = voice_book.check_tense(draft.prose, tense_of[sid])
                if check.verdict == voice_book.TENSE_MISMATCH:
                    raise session.SessionError(f'{sid} is still not in its tense after the '
                                               f'rewrite: {check.detail}')
            elif check.detail:
                log(f'  NOTE: {check.detail}')
        except (session.SessionError, ReferenceDocError) as e:
            log(f'ERROR: {e}. The session stops; run it again to resume from {sid}.')
            failed.append(f'{sid} ({e})')
            stop_rest(i + 1, f'the session stopped at {sid}')
            break
        if draft.stage_problem:
            log(f'  WARNING: {sid}: the writer\'s stage note can\'t be used '
                f'({draft.stage_problem}); none of it is carried to the next scene')
        for why in draft.stage_dropped:
            log(f'  WARNING: {sid}: dropped from the writer\'s stage note, not carried: {why}')
        if draft.stage_dropped:
            log(f'  NOTE: {sid}: {len(draft.stage)} entry(ies) of the writer\'s stage note '
                f'kept, {len(draft.stage_dropped)} dropped')
        prose = draft.prose
        if checks:
            rev, revision, review_note = None, None, ''
            try:
                rev = voice_review.review(
                    project_dir, sid, prose, model=review_model,
                    log_file=os.path.join(sess.log_dir, f'{sid}-review.json'))
                if rev.flags:
                    revision = voice_review.revise(
                        project_dir, sid, prose, rev.flags, model=review_model,
                        log_file=os.path.join(sess.log_dir, f'{sid}-revise.json'))
            except (voice_review.VoiceReviewError, ReferenceDocError) as e:
                review_note = (f'the voice review didn\'t finish ({e}); the scene went on to '
                               f'the gate without '
                               + ('the reviser\'s edits' if rev else 'a review'))
                log(f'  WARNING: {review_note}')
                unreviewed.append(f'{sid} ({e})')
            if revision is not None:
                prose = revision.prose
            rel = voice_review.record(project_dir, sid, rev or voice_review.Review(), revision,
                                      notes=[review_note] if review_note else [])
            if rev is not None:
                log(f'  Voice review: {len(rev.flags)} line(s) flagged'
                    + (f', {revision.summary()}' if revision else '')
                    + (f'; {len(rev.unverified)} flag(s) not in the scene, left out'
                       if rev.unverified else '') + f' ({rel})')
        scene_file = os.path.join(scenes_dir, f'{sid}.md')
        raw = read_scene_raw(project_dir, sid)
        with open(scene_file, 'w', encoding='utf-8') as f:
            # a redraft keeps the scene's illustration markers
            # laid out a sentence per line already (`session.parse_reply`)
            f.write(keep_markers(project_dir, sid, raw, prose, 'the session', log)
                    if raw else prose)
        command = 'redraft' if raw and raw.strip() else 'draft'
        passed, why = _gate_drafted_scene(project_dir, sid, scene_file, command, log_dir,
                                          before=before, keep_going=True, fixer=sess.fixer)
        final = read_scene_prose(scene_file)
        check = voice_book.check_tense(final, tense_of[sid])
        session.save_writer_sheet(project_dir, sid, draft.prose, draft.stage, model)
        mismatches, note = session.compare_sheets(project_dir, sid, final)
        for m in mismatches:
            log(f'  WARNING: stage: {m}')
        if note:
            log(f'  NOTE: {note}')
        is_prov = not passed and is_provisional(project_dir, sid)
        try:
            count, ok = _verify_and_commit_scene(sid, project_dir, scenes_dir, metadata_csv,
                                                 'full', head_before,
                                                 gate_failed=not passed)
            _commit(project_dir, f'Session notes for {sid}',
                    [voice_review.REVIEWS_DIR.replace(os.sep, '/') + '/',
                     stage_sheet.SHEETS_DIR.replace(os.sep, '/') + '/'])
        except CommitError as e:
            log(f'ERROR: {sid}: {e}. The session stops: commit it by hand.')
            uncommitted.append(f'{sid} ({e})')
            stop_rest(i + 1, f'the commit of {sid} failed')
            break
        if not ok:
            failed.append(f'{sid} (failed verification; see the ERROR above)')
            stop_rest(i + 1, f'{sid} failed verification')
            break
        drafted += 1
        words += count
        if check.verdict == voice_book.TENSE_MISMATCH:
            log(f'ERROR: {sid} as committed (after the review and the gate) is not in its '
                f'tense: {check.detail}. The session stops.')
            failed.append(f'{sid} (committed, but not in its tense: {check.detail})')
            stop_rest(i + 1, f'{sid} is not in its tense')
            break
        sess.settle(plan, final, draft.stage if final.strip() == draft.prose.strip() else [])
        # the stage the next scene starts from: the writer's note when it is
        # of the committed prose and agrees with the extracted sheet
        if draft.stage and not mismatches and final.strip() == draft.prose.strip():
            carried = session.carried_text(draft.stage)
        else:
            carried = ''
            if draft.stage:
                log('  NOTE: the writer\'s stage note isn\'t carried: '
                    + ('the extracted sheet disagrees with it' if mismatches else
                       'it is of the draft, which the review or the gate then changed'))
        if is_prov:
            provisional.append(f'{sid} ({why})')
        elif not passed:
            log(f'ERROR: {sid} did not pass the gate ({why}). The session stops: the scenes '
                f'after it would build on it. Fix it (`storyforge check {sid}`), then run '
                f'the session again.')
            failed.append(f'{sid} (did not pass the gate; listed in {gate_pending_path()})')
            stop_rest(i + 1, f'{sid} did not pass the gate')
            break
        else:
            later = set(pending_ids[i + 1:])
            run = budgeted_recheck(project_dir, os.path.join(log_dir, 'gate'), later, budget,
                                   reserved=len(later) * scene_forecast)
            if run is not None:
                if run.failed:
                    recheck_open.append(f'{run.failed} (re-checked after {sid} and did not '
                                        f'pass: {run.why})')
                if run.over_budget and run.left:
                    recheck_open.append(f'{len(run.left)} scene(s) listed for a re-check, not '
                                        f'run: over the cost threshold')
                try:
                    _commit(project_dir, f'Re-check after {sid}: {len(run.passed)} passed'
                            + (f', {run.failed} did not' if run.failed else ''),
                            ['reference/', 'working/audit-log.csv',
                             'working/.audit-snapshot.csv', gate_pending_path(),
                             gate_prose_path(), gate_source_fix_path(),
                             gate_source_notes_path(), gate_advisory_path(),
                             *gate_state_paths()])
                except CommitError as e:
                    log(f'ERROR: the re-checks after {sid} ran, but {e}.')
                    uncommitted.append(f'the re-checks after {sid} ({e})')
                    stop_rest(i + 1, 'a commit failed')
                    break
    if unreviewed:
        log(f'WARNING: {len(unreviewed)} scene(s) went to the gate without a finished voice '
            f'review: ' + '; '.join(unreviewed))
    return DraftOutcome(drafted, words, failed, recheck_open, uncommitted, provisional)


def _run_direct_mode(pending_ids, project_dir, scenes_dir, log_dir,
                     metadata_csv, coaching, use_briefs, force, filter_mode,
                     write_mode, dry_run, prior_prose='none', budget=None,
                     scene_forecast: float = 0.0, draft_forecast: float = 0.0,
                     keep_going: bool = False, held: dict[str, list[str]] | None = None):
    """Run direct/interactive mode. Returns a `DraftOutcome`: ``failed``
    names each scene not drafted and why, ``recheck_open`` each re-check
    that didn't pass or wasn't run (over the cost threshold) and is still in
    ``gate.pending``, ``uncommitted`` what was written but whose commit
    failed. An API failure
    ends the loop, and that scene and every later one go into ``failed``.
    Interactive replies are written by the CLI and are not checked for
    safety.

    At coaching ``full`` the run is gated (plan §3.2-3.3; Ben, 2026-10-30):
    each scene is gated after it is written (fix and re-check, up to
    `gate.FIX_ROUNDS` times). A failing scene stops only itself (#641): a
    bad reply (refused, cut off, unsafe, too short) or a scene that doesn't
    pass the gate (committed for the author and listed in ``gate.pending``)
    goes into ``failed`` and the run goes on; a later scene that waits on
    an earlier one in ``gate.pending`` (a failed re-check included) or on
    one this run didn't draft (`GateBlockers` narrowed, with ``held``, the
    scenes held up front, `_held_up_front`) isn't drafted and goes into
    ``failed`` too; one that doesn't is drafted, with a WARNING naming the
    earlier scenes it was drafted past and their findings. After a scene passes and is committed, the later scenes that
    depend on what it changed are re-checked (``budgeted_recheck``; Phase
    4), not those this run redrafts anyway, under the run's one cost budget:
    ``budget`` (``costs.RunBudget``) is what the run has spent, and each
    scene still to draft reserves ``scene_forecast``. A draft the CLI writes
    (interactive) is charged at ``draft_forecast``, since no meter sees it.
    Before each scene, the run's spend plus the scenes left at
    ``scene_forecast`` must be within the threshold, or the run stops there
    (the up-front forecast was too low). At other coaching levels a bad reply
    skips only its scene. At every level a failed commit (the scene's, or
    the re-checks' after it) stops the run: the next scene's commit would
    sweep its files in under the wrong message.

    With `keep_going` (#556), a scene the gate still stops on only for the
    check's findings is committed provisionally (`_gate_drafted_scene`),
    listed in ``provisional``, and the run goes on (its re-checks too); an
    earlier provisional scene doesn't hold a scene back."""
    drafted_count = 0
    total_words = 0
    # the scenes held back, and why: they hold the scenes after them (#641)
    held_why = {sid: _held_reason(lines) for sid, lines in (held or {}).items()}
    # the scenes not drafted for their own failure: they hold them too, and
    # are named as passed over when a scene doesn't depend on them (SF-4)
    failed_why: dict[str, str] = {}
    failed: list[str] = [f'{sid} ({why}; draft it once that passes the gate)'
                         for sid, why in held_why.items()]
    uncommitted: list[str] = []
    provisional: list[str] = []
    recheck_failed: list[str] = []   # each re-check that didn't pass
    recheck_deferred: list[str] = []   # the latest re-check's queue left over budget
    from storyforge import gate
    from storyforge.git import _git
    gated = coaching == 'full' and not dry_run

    def stop(i, scene_id, entry):
        if entry:
            failed.append(entry)
        failed.extend(f'{sid} (not attempted: the run stopped at {scene_id})'
                      for sid in pending_ids[i + 1:])

    # Build shared context once for prompt caching across all scenes
    # (only used in direct API mode, not interactive/dry-run)
    system = None
    if write_mode == 'direct' and not dry_run:
        from storyforge.common import build_shared_context
        model = select_model('drafting')
        system = build_shared_context(project_dir, model=model)

    if budget is None:
        from storyforge.costs import RunBudget
        budget = RunBudget()
    # the book before this run, once: what the gate counts as already there
    baseline = gate.snapshot(project_dir) if gated else None
    for i, scene_id in enumerate(pending_ids):
        scene_file = os.path.join(scenes_dir, f'{scene_id}.md')
        scene_num = i + 1

        log(f'--- Scene {scene_id} ({scene_num}/{len(pending_ids)}) ---')

        # Skip already-drafted
        if not force and filter_mode != 'single':
            kept = _already_drafted(scenes_dir, scene_id)
            if kept:
                log(f'Scene {scene_id} {kept}, skipping')
                continue

        if not dry_run and scene_forecast:
            left = [s for s in pending_ids[i:] if force or not _drafted(scenes_dir, s)]
            due = budget.committed(len(left) * scene_forecast)
            if not check_threshold(due):
                log(f'ERROR: drafting {scene_id} and the {len(left) - 1} scene(s) after it '
                    f'would bring this run to about ${due:.2f}, over the cost threshold '
                    f'(${cost_threshold():g}): it has cost more than its forecast. Stopping.')
                stop(i, scene_id, f'{scene_id} (not attempted: the run reached the cost '
                                  f'threshold)')
                break

        if gated:
            try:
                blockers = GateBlockers(project_dir, keep_going=keep_going, narrow=True,
                                        held=held_why, failed=failed_why)
                blocking = blockers.of(scene_id)
                past = [] if blocking else blockers.passed_over(scene_id, blocking)
            except gate.GateError as e:
                log(f'ERROR: {e}')
                stop(i, scene_id, f'{scene_id} (not attempted: {e})')
                break
            if blocking:
                # #641: it waits; the scenes after it that don't are drafted
                _log_held(scene_id, blocking)
                held_why[scene_id] = _held_reason(blocking)
                failed.append(f'{scene_id} ({held_why[scene_id]}; draft it once that passes '
                              f'the gate)')
                continue
            log_passed_over(scene_id, past)

        # Any prose already on disk (`--force`, a scene named alone, or a
        # stub of 200 words or fewer) makes this a rewrite, that prose its
        # voice reference; a scene with no prose gets the fresh-draft prompt
        try:
            prompt = _build_prompt(scene_id, project_dir, coaching, use_briefs,
                                   system_context=bool(system), rewrite=True)
        except ValueError as e:
            log(f'ERROR: {e}')
            log('Stopping — prompt generation failed.')
            sys.exit(1)
        if not prompt:
            log(f'ERROR: Failed to build prompt for scene {scene_id}')
            log('Stopping — prompt generation failed.')
            sys.exit(1)

        # Earlier prose follows the shared context in the system prompt (direct
        # API mode, which is the only mode with a system prompt)
        from storyforge.prompts import prior_prose_blocks, prior_scenes
        scene_system = system
        if system:
            prior = prior_prose_blocks(scene_id, project_dir, prior_prose)
            scene_system = list(system) + prior
            if prior:
                log(f'Prior prose: {len(prior) - 1} earlier scene(s)')

        # Dry-run mode
        if dry_run:
            print(f'===== DRY RUN: {scene_id} =====')
            earlier = prior_scenes(scene_id, project_dir, prior_prose)
            if earlier:
                print(f'(A direct run also sends the prose of {len(earlier)} earlier '
                      f'scene(s) in the system prompt, {prior_prose}: {", ".join(earlier)})')
            print(prompt)
            print(f'===== END DRY RUN: {scene_id} =====')
            print()
            drafted_count += 1
            continue

        r = _git(project_dir, 'rev-parse', 'HEAD', check=False)
        head_before = r.stdout.strip() if r.returncode == 0 else 'none'
        # The gate records which command wrote the prose
        before = ''
        if os.path.isfile(scene_file):
            with open(scene_file, encoding='utf-8') as f:
                before = f.read()
        command = 'redraft' if (before.strip() or (gated and gate.has_commitments(
            project_dir, scene_id))) else 'draft'

        scene_log = os.path.join(log_dir, f'drafting-{scene_id}.json')
        model = select_model('drafting')
        start_time = time.time()

        log(f'Invoking API for scene {scene_id} (model: {model})...')
        log(f'  Per-scene log: {scene_log}')

        reason = ''
        if write_mode == 'interactive':
            # Interactive mode — invoke claude CLI. It writes the file itself,
            # so no reply passes through the guard below.
            exit_code = _invoke_interactive(prompt, model, project_dir)
            budget.charge(draft_forecast)   # no meter sees the CLI's spend
            if exit_code == 0 and coaching == 'full':
                reason = _interactive_problem(scene_file, before)
                if not reason and before:
                    _finish_cli_scene(project_dir, scene_id, scene_file, before)
        else:
            # Direct API mode
            max_tokens = 16384 if write_mode != 'direct' else 8192
            try:
                invoke_to_file(prompt, model, scene_log, max_tokens,
                               label=f'drafting {scene_id}',
                               system=scene_system or None, fallback=True)
                exit_code = 0
            except RefusalError:
                exit_code = 0  # logged to scene_log; the extract below names it
            except Exception as e:
                log(f'ERROR: API call failed: {e}')
                exit_code = 1
            if exit_code == 0:
                _log_api_usage(scene_log, 'draft', scene_id, model, project_dir)
                reason = _extract_scene_from_response(
                    scene_log, _output_file(project_dir, scene_id, coaching),
                    prose=coaching == 'full')

        elapsed = int(time.time() - start_time)
        mins, secs = divmod(elapsed, 60)

        if exit_code != 0:
            log(f'ERROR: API call failed with code {exit_code} for scene {scene_id} '
                f'after {mins}m{secs}s')
            log(f'See full output: {scene_log}')
            log('Stopping — continuity may be broken.')
            failed.append(f'{scene_id} (API call failed; see {scene_log})')
            failed.extend(f'{sid} (not attempted: the run stopped at {scene_id})'
                          for sid in pending_ids[i + 1:])
            break

        if reason:
            log(f'ERROR: Not writing scene {scene_id}: {reason.rstrip(".")}.')
            log(f'See full output: {scene_log}')
            failed.append(f'{scene_id} ({reason.rstrip(".")})')
            if gated:
                # #641: it stops only itself; the scenes depending on it wait
                failed_why[scene_id] = f'not drafted: {reason.rstrip(".")}'
                log('Going on: the later scenes that depend on it are held back.')
            continue

        gate_problem = ''
        if gated:
            _, gate_problem = _gate_drafted_scene(project_dir, scene_id, scene_file,
                                                  command, log_dir, before=baseline,
                                                  keep_going=keep_going)

        # The prose is committed either way: a scene the gate stopped is kept
        # for the author and listed in gate.pending
        try:
            wc, ok = _verify_and_commit_scene(
                scene_id, project_dir, scenes_dir, metadata_csv, coaching,
                head_before, written_by=_written_by(scene_log),
                gate_failed=bool(gate_problem),
            )
        except CommitError as e:
            # The next scene's commit would sweep this one's ledger and
            # metadata changes in under its own message, and a run whose
            # commits fail shouldn't keep paying: stop here
            log(f'ERROR: Scene {scene_id} is written, but {e}.')
            log('Stopping: commit it by hand, then run again.')
            uncommitted.append(f'{scene_id} ({e}'
                               + (f'; it also did not pass the gate and is listed in '
                                  f'{gate_pending_path()}: {gate_problem}'
                                  if gate_problem else '') + ')')
            stop(i, scene_id, None)
            break
        if gate_problem and keep_going and is_provisional(project_dir, scene_id):
            log(f'WARNING: Scene {scene_id} did not pass the gate and is committed '
                f'provisionally; going on (--keep-going): {gate_problem}')
            provisional.append(f'{scene_id} ({gate_problem})')
            gate_problem = ''
        if gate_problem:
            # #641: it stops only itself; it is listed in gate.pending, so
            # the later scenes depending on it wait (`GateBlockers`)
            log(f'ERROR: Scene {scene_id} did not pass the gate: {gate_problem}')
            log('Going on: the later scenes that depend on it are held back.')
            failed.append(f'{scene_id} (did not pass the gate; its prose is kept and '
                          f'listed in {gate_pending_path()})')
            # in gate.pending already, unless listing it failed (ERROR above)
            failed_why[scene_id] = f'did not pass the gate: {gate_problem}'
            continue
        if ok:
            drafted_count += 1
            total_words += wc
        else:
            failed.append(f'{scene_id} (failed verification; see the ERROR above)')
        if gated and ok:
            # The scene is committed; now the later scenes that depend on
            # what it changed (not those this run redrafts anyway)
            later = {s for s in pending_ids[i + 1:] if force or not _drafted(scenes_dir, s)}
            run = budgeted_recheck(project_dir, os.path.join(log_dir, 'gate'), later,
                                   budget, reserved=len(later) * scene_forecast)
            # The latest run's queue is what's still owed: an earlier
            # deferral is either in it again or was re-checked since
            recheck_deferred = list(run.left) if run is not None and run.over_budget else []
            if run is not None and run.failed:
                recheck_failed.append(f'{run.failed} (re-checked after {scene_id} and did not '
                                      f'pass: {run.why})')
            if run is not None:
                try:
                    _commit(project_dir, f'Re-check after {scene_id}: '
                            f'{len(run.passed)} passed'
                            + (f', {run.failed} did not' if run.failed else ''),
                            ['reference/', 'working/logs/', 'working/audit-log.csv',
                             'working/.audit-snapshot.csv', gate_pending_path(),
                             gate_prose_path(), gate_source_fix_path(),
                             gate_source_notes_path(), gate_advisory_path(),
                             *gate_state_paths()])
                except CommitError as e:
                    log(f'ERROR: the re-checks after {scene_id} ran, but {e}.')
                    log('Stopping: commit them by hand, then run again.')
                    uncommitted.append(f'the re-checks after {scene_id} ({e})')
                    stop(i, scene_id, None)
                    break

        log(f'  Time: {mins}m{secs}s')

        # Pause between scenes in headless mode
        if i < len(pending_ids) - 1 and write_mode != 'interactive':
            log('Pausing 10s before next scene...')
            time.sleep(10)

    recheck_open = list(recheck_failed)
    if recheck_deferred:
        recheck_open.append(
            f'{len(recheck_deferred)} scene(s) listed for a re-check, not run: over the cost '
            f'threshold ({", ".join(recheck_deferred)}). They stay in {gate_pending_path()}; '
            f'run `{gate_pending_command()}`, with STORYFORGE_COST_THRESHOLD raised if needed.')
    return DraftOutcome(drafted_count, total_words, failed, recheck_open, uncommitted,
                        provisional)


def _invoke_interactive(prompt: str, model: str, project_dir: str) -> int:
    """Invoke Claude CLI in interactive mode. Returns exit code."""
    try:
        result = subprocess.run(
            ['claude', prompt, '--model', model,
             '--dangerously-skip-permissions'],
            cwd=project_dir,
        )
        return result.returncode
    except FileNotFoundError:
        log('ERROR: claude CLI not found — install Claude Code first')
        return 1


def _written_by(log_file: str) -> str:
    """The model the refusal fallback used for this reply, else ''."""
    try:
        with open(log_file) as f:
            return fallback_model(json.load(f))
    except (OSError, ValueError):
        return ''  # the reply was already read and written; nothing to name


def _is_refusal(log_file: str) -> bool:
    try:
        with open(log_file) as f:
            return is_refusal(json.load(f))
    except (OSError, ValueError):
        return False  # the extract step reports an unreadable log


def _log_api_usage(log_file: str, operation: str, target: str, model: str,
                   project_dir: str, batch: bool = False) -> None:
    """Log API usage/cost from a JSON response file.

    If batch=True, applies the Anthropic Batch API 50% discount to cost.
    A reply the refusal fallback wrote is priced and logged as that model's.
    """
    try:
        with open(log_file) as f:
            response = json.load(f)
        model = fallback_model(response) or model
        usage = extract_usage(response)
        cost = calculate_cost_from_usage(usage, model, batch=batch)
        log_operation(
            project_dir, operation, model,
            usage['input_tokens'], usage['output_tokens'], cost,
            target=target,
            cache_read=usage.get('cache_read', 0),
            cache_create=usage.get('cache_create', 0),
        )
    except Exception as e:
        log(f'WARNING: could not log the cost of {operation} {target}: {e}')


def _replace_in_file(filepath: str, pattern: str, replacement: str) -> None:
    """Regex-replace in a file (like sed -i), leaving line endings alone.

    `newline=''` on both ends because the only caller edits `storyforge.yaml`
    (advancing `phase`), and this was the **third** writer of that file — the
    other two preserve endings deliberately (#276, #314), so a text-mode
    read/write here normalized CRLF to LF for the whole file as a side effect of
    changing one word. That is #314 in a different command, and it silently
    falsified the claim that nothing converts this file any more.

    Delegates to `common.rewrite_preserving_newlines`, shared with the two other
    shallow editors of this file (`cmd_elaborate`'s phase advance and
    `cmd_migrate_medium`'s medium swap). All three were text-mode read/write, so
    each converted the whole file as a side effect of changing one word; sharing
    one implementation is what stops a fourth from getting it wrong again.
    """
    import re
    rewrite_preserving_newlines(
        filepath,
        lambda text: re.sub(pattern, replacement, text, flags=re.MULTILINE))


def _safe_remove(path: str) -> None:
    try:
        os.remove(path)
    except OSError:
        pass


def _safe_rmdir(path: str) -> None:
    try:
        shutil.rmtree(path)
    except OSError:
        pass


if __name__ == '__main__':
    main()
