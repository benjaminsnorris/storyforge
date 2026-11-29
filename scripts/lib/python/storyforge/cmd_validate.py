"""storyforge validate — Run structural and schema validation on scene CSVs.

Usage:
    storyforge validate                  # Both structural + schema (default)
    storyforge validate --no-schema      # Structural only
    storyforge validate --json           # Output as JSON
    storyforge validate --quiet          # Exit code only (0 = no blocking failure;
                                         # advisory diagnostics never fail)
"""

import argparse
import json
import os
import sys

from storyforge.common import detect_project_root, log


def parse_args(argv):
    parser = argparse.ArgumentParser(prog='storyforge validate',
                                     description='Run structural and schema validation. Exits 1 on a blocking '
                                     'failure; advisory diagnostics (#643: every craft-framework '
                                     'check) are listed but never fail.')
    parser.add_argument('--no-schema', action='store_true', help='Skip schema validation')
    parser.add_argument('--structural', action='store_true', help='Include structural scoring')
    parser.add_argument('--json', action='store_true', dest='json_output', help='Output as JSON')
    parser.add_argument('--quiet', action='store_true', help='Exit code only (0 = no blocking failure)')
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv or [])
    project_dir = detect_project_root()
    say = _status_logger(args)
    ref_dir = os.path.join(project_dir, 'reference')

    if not os.path.isfile(os.path.join(ref_dir, 'scenes.csv')):
        print(f'Error: No scenes.csv found in {ref_dir}. Is this an elaboration pipeline project?')
        sys.exit(1)

    from storyforge import ledger
    ledger.exit_if_not_migrated(project_dir)

    from storyforge.elaborate import validate_structure
    from storyforge.schema import (
        validate_schema, validate_knowledge_granularity, validate_scene_ids,
    )

    structural = validate_structure(ref_dir)

    schema = None
    if not args.no_schema:
        schema = validate_schema(ref_dir, project_dir)

    scene_ids = validate_scene_ids(ref_dir)

    from storyforge.elaborate import _read_csv_as_map
    from storyforge.structural import assess_flashbacks
    flashbacks = assess_flashbacks(
        _read_csv_as_map(os.path.join(ref_dir, 'scenes.csv')),
        _read_csv_as_map(os.path.join(ref_dir, 'scene-briefs.csv')),
    )

    knowledge = None
    if os.path.isfile(ledger.ledger_path(project_dir)):
        knowledge = validate_knowledge_granularity(ref_dir, project_dir)

    from storyforge.common import get_medium
    if get_medium(project_dir) == 'graphic-novel':
        # a graphic novel's script still has its voice profile
        from storyforge.schema import validate_voice_profile
        vp_result = validate_voice_profile(project_dir)
        if vp_result['errors']:
            say(f'Voice profile: {len(vp_result["errors"])} issues')
            for err in vp_result['errors']:
                say(f'  {err["row"]}: {err["message"]}')
        elif vp_result['has_project_row']:
            say(f'Voice profile: valid ({vp_result["character_count"]} characters)')
    voice_result = None
    if get_medium(project_dir) != 'graphic-novel':
        # the voice (reference/voice/): reported, in --json too; a file that
        # can't be read or a `voice:` block that can't be used fails validate,
        # a voice not found yet doesn't (status's voice rung says so)
        from storyforge import voice_book
        from storyforge.voice_repo import VoiceError
        try:
            voice = voice_book.resolve(project_dir)
        except VoiceError as e:
            voice = voice_book.DocState('unreadable', 'storyforge.yaml', str(e))
        say(f'Voice: {voice.path}' if voice.kind == 'ok' else f'Voice: {voice.detail}')
        if voice.skipped:
            say(voice_book.skipped_warning(voice))
        old = voice_book.old_files_note(project_dir)
        if old:
            say(f'NOTE: {old}.')
        voice_result = {'kind': voice.kind, 'path': voice.path,
                        'detail': '' if voice.kind == 'ok' else voice.detail,
                        'skipped': list(voice.skipped), 'old_files': old}

    from storyforge.schema import validate_illustration_plan
    illus_result = validate_illustration_plan(project_dir)
    if illus_result['row_count'] or illus_result['errors']:
        if illus_result['errors']:
            say(f'Illustration plan: {len(illus_result["errors"])} error(s)')
            for err in illus_result['errors']:
                say(f'  {err["row"]}: {err["message"]}')
        if illus_result['warnings']:
            say(f'Illustration plan: {len(illus_result["warnings"])} warning(s)')
            for warn in illus_result['warnings']:
                say(f'  {warn["row"]}: {warn["message"]}')
        if not illus_result['errors'] and not illus_result['warnings']:
            say(f'Illustration plan: valid '
                f'({illus_result["row_count"]} illustrations)')

    # Canon joins the gate here rather than staying advisory in `cleanup`, whose
    # main() returns None on every path — so an `error`-severity canon finding
    # blocked nothing before this (#295). Only errors block; TODO scaffolds are
    # info and warnings leave a working project, so a book mid-`--direction`
    # still validates.
    from storyforge.canon import canon_gate
    canon_result = canon_gate(project_dir)
    if canon_result['errors']:
        say(f'Canon files: {len(canon_result["errors"])} error(s)')
        for f in canon_result['errors']:
            say(f'  {f["file"]}: [{f["type"]}] {f["detail"]}')
    if canon_result['other']:
        say(f'Canon files: {len(canon_result["other"])} non-blocking finding(s)')
        for f in canon_result['other']:
            say(f'  {f["file"]}: [{f["severity"]}] {f["type"]}')

    # Scenes waiting on the gate (#556's review): a provisional commit from
    # `write --keep-going` is the author's to fix; a warning, never blocking
    from storyforge import gate
    from storyforge.status import gate_waiting, split_kin_held
    waiting, kin = split_kin_held(gate_waiting(project_dir))
    if kin:   # #794's review RR-3: passed; a reminder, counted apart
        say(f'WARNING: {len(kin)} scene(s) passed with facts held as disputed, stating a '
            f'kinship the ledger gives otherwise (listed {gate.KIN_HELD} in '
            f'working/gate-pending.csv):')
        for row in kin[:20]:
            say(f"  {row['scene_id']}: {gate.kin_remedy(row['scene_id'], [])}")
    if waiting:
        provisional = sum(r['command'] == 'provisional' for r in waiting)
        say(f'WARNING: {len(waiting)} scene(s) waiting on the gate in working/gate-pending.csv'
            + (f' ({provisional} committed provisionally by `write --keep-going`)'
               if provisional else '') + '; run `storyforge check --pending`:')
        for row in waiting[:20]:
            say(f"  {row['scene_id']} ({row['command']}): {row['reason'][:160]}")

    # Source coverage (#477): only for a project with a `source:` block, so
    # every other project's report and exit code are as before
    from storyforge import source as source_mod
    source_result = None
    try:
        source_cfg = source_mod.read_config(project_dir)
    except source_mod.SourceError as e:
        source_cfg = None
        source_result = {'findings': [source_mod.finding('blocking', str(e))],
                         'lines': [], 'checked': False, 'mode': ''}
    if source_cfg is not None:
        source_result = source_mod.check_coverage(project_dir, source_cfg)
        source_result['mode'] = source_cfg.mode
        # Where each character's pronouns come from (#515), so a count of
        # none is a checked count; a source that can't be read is a blocking
        # finding in the structural checks (`character-pronouns-source`)
        try:
            source_result['lines'].append(
                source_mod.character_pronouns(project_dir).counts_line())
        except source_mod.SourceError as e:
            source_result['lines'].append(f"Pronouns: the source's can't be read ({e})")

    # A series' shared canon: only for a project with a `series:` block, so
    # every other project's report and exit code are as before. Its findings
    # are in source's shape, `check`/`category` 'series'
    from storyforge import series as series_mod
    series_result = None
    try:
        lines = series_mod.summary_lines(project_dir)
        if lines:
            series_result = {'lines': lines, 'findings': []}
            # the character sheets' measurements: a row that can't be read
            # blocks, a body that doesn't fit is advisory
            for severity, message in series_mod.measurement_findings(project_dir):
                problem = source_mod.finding(severity, message)
                problem.update(check='series', category='series')
                series_result['findings'].append(problem)
    except series_mod.SeriesError as e:
        problem = source_mod.finding('blocking', str(e))
        problem.update(check='series', category='series')
        series_result = {'lines': [], 'findings': [problem]}

    structural_scores = None
    scores_previous = None
    if args.structural:
        from storyforge.structural import (
            structural_score, save_structural_scores,
            load_previous_scores, generate_structural_proposals,
        )
        scores_previous = load_previous_scores(project_dir)
        structural_scores = structural_score(ref_dir)
        save_structural_scores(structural_scores, project_dir)
        generate_structural_proposals(structural_scores, os.path.join(project_dir, 'working', 'scores'))

    combined = {
        'structural': structural,
        'schema': schema,
        'knowledge': knowledge,
        'scene_ids': scene_ids,
        'flashbacks': flashbacks,
        'illustrations': illus_result,
        'canon': canon_result,
        'scores': structural_scores,
        'scores_previous': scores_previous,
    }
    if waiting:
        combined['gate_pending'] = waiting
    if source_result is not None:
        # Only an adaptation's report has the key: --json for every other
        # project is unchanged
        combined['source'] = source_result
    if series_result is not None:
        combined['series'] = series_result
    if voice_result is not None:
        combined['voice'] = voice_result

    if args.json_output:
        print(json.dumps(combined))
    elif not args.quiet:
        _print_human_readable(combined)

    # Exit code
    structural_ok = structural['passed']
    schema_ok = schema is None or schema['failed'] == 0
    illustrations_ok = not illus_result['errors']
    canon_ok = not canon_result['errors']
    source_ok = source_result is None or not any(
        f['severity'] == 'blocking' for f in source_result['findings'])
    series_ok = series_result is None or not any(
        f['severity'] == 'blocking' for f in series_result['findings'])
    voice_ok = voice_result is None or voice_result['kind'] != 'unreadable'
    sys.exit(0 if structural_ok and schema_ok and illustrations_ok and canon_ok
             and source_ok and series_ok and voice_ok else 1)


def _status_logger(args):
    """Where main()'s status lines go. --json keeps stdout for the JSON report,
    which callers parse whole (`validate --json > report.json`), so the lines
    go to stderr. Otherwise stdout, --quiet included: it drops the report, not
    a blocking finding's reason."""
    if args.json_output:
        return lambda msg: print(msg, file=sys.stderr, flush=True)
    return log


def _print_human_readable(combined):
    from storyforge.elaborate import finding_scene_list, split_failures
    r = combined['structural']
    schema = combined['schema']
    knowledge = combined.get('knowledge')
    scene_ids = combined.get('scene_ids') or {'warnings': [], 'total': 0}
    flashbacks = combined.get('flashbacks') or []

    total = len(r['checks'])
    blocking, advisory = split_failures(r['failures'])

    print('--- Structural validation ---')
    if r['passed'] and not advisory:
        print(f'  Passed ({total} checks, 0 failures)')
    elif r['passed']:
        # Advisory findings don't fail validation, but a bare "Passed" would
        # read as checked and clean (F-124), so list them.
        print(f'  Passed ({total} checks, 0 blocking, {len(advisory)} advisory):')
    else:
        print(f'  Failed ({total} checks, {len(blocking)} blocking, '
              f'{len(advisory)} advisory):')
    # Two groups (#643): errors block; diagnostics, every craft-framework
    # check among them, never do
    for heading, group in (('Blocking (errors to fix):', blocking),
                           ('Advisory (diagnostics, not blocking; craft-framework '
                            'checks are here):', advisory)):
        if not group:
            continue
        print(f'  {heading}')
        for f in group:
            severity = f.get('severity', 'blocking')
            scene = f.get('scene_id', '')
            prefix = f'    [{severity}]'
            if scene:
                prefix += f' {scene}:'
            print(f"{prefix} {f['message']}")
            if finding_scene_list(f):
                print(f'      {finding_scene_list(f)}')

    if schema is not None:
        print()
        print('--- Schema validation ---')
        from storyforge.schema import unchecked_lines
        for line in unchecked_lines(schema):
            print(f'  [advisory] {line}')
        if schema['failed'] == 0:
            print(f'  Passed ({schema["passed"]} cells validated, {schema["skipped"]} skipped)')
        else:
            print(f'  Failed ({schema["passed"]} passed, {schema["failed"]} failed, {schema["skipped"]} skipped)')
            by_file: dict[str, list] = {}
            for e in schema['errors']:
                by_file.setdefault(e['file'], []).append(e)
            for fname, errs in sorted(by_file.items()):
                print(f'  {fname}:')
                for e in errs:
                    if e['constraint'] == 'enum':
                        allowed = ', '.join(e['allowed'])
                        print(f'    {e["row"]} | {e["column"]}: "{e["value"]}" — not in ({allowed})')
                    elif e['constraint'] == 'registry':
                        unresolved = ', '.join(e.get('unresolved', [e['value']]))
                        print(f'    {e["row"]} | {e["column"]}: "{unresolved}" — not in {e["registry"]}')
                    elif e['constraint'] == 'integer':
                        print(f'    {e["row"]} | {e["column"]}: "{e["value"]}" — expected integer')
                    elif e['constraint'] == 'boolean':
                        print(f'    {e["row"]} | {e["column"]}: "{e["value"]}" — expected true/false')
                    elif e['constraint'] == 'edtf':
                        print(f'    {e["row"]} | {e["column"]}: "{e["value"]}" — expected an EDTF '
                              f'date (e.g. 1922-07-04, XXXX-07-04, 1922-22, 1917~)')
                    elif e['constraint'] == 'mice':
                        for p in e.get('problems', []):
                            print(f'    {e["row"]} | {e["column"]}: "{p["entry"]}" — {p["reason"]}')
                    elif e['constraint'] == 'scene_ids':
                        unresolved = ', '.join(e.get('unresolved', []))
                        print(f'    {e["row"]} | {e["column"]}: "{unresolved}" — not in scenes.csv')
                    elif e['constraint'] in ('ledger', 'mice-registry'):
                        print(f'    {e["reason"]}')

    source = combined.get('source')
    if source is not None:
        blocking = [f for f in source['findings'] if f['severity'] == 'blocking']
        print()
        mode = f' ({source["mode"]})' if source.get('mode') else ''
        print(f'--- Source coverage{mode} ---')
        for line in source['lines']:
            print(f'  {line}')
        if source['checked'] and not source['findings']:
            print('  Passed')
        elif source['findings']:
            print(f'  {len(blocking)} blocking, '
                  f'{len(source["findings"]) - len(blocking)} advisory:')
        for f in source['findings']:
            where = f' {f["scene_id"]}:' if f['scene_id'] else ''
            print(f'    [{f["severity"]}]{where} {f["message"]}')

    series = combined.get('series')
    if series is not None:
        print()
        print('--- Series canon ---')
        for line in series['lines']:
            print(f'  {line}')
        for f in series['findings']:
            print(f'  [{f["severity"]}] {f["message"]}')

    if flashbacks:
        share = sum(f['share'] for f in flashbacks)
        print()
        print('--- Flashbacks ---')
        print(f'  {len(flashbacks)} passage(s) set before the story\'s present '
              f'({share:.0%} of words)')
        for f in flashbacks:
            payoff = (f'{f["facts_used_later"]} of {f["new_facts"]} new facts reach the present'
                      if f['new_facts'] else 'establishes no new facts')
            print(f'    {f["kind"]}: {", ".join(f["scenes"])} — day {f["earliest_day"]}, '
                  f'{f["depth_days"]} days before day {f["present_day"]}; '
                  f'{f["words"]:,} words; {payoff}')

    if scene_ids['warnings']:
        from storyforge.scenes import SCENE_ID_RULE
        print()
        print('--- Scene ids (advisory) ---')
        print(f'  {len(scene_ids["warnings"])} of {scene_ids["total"]} ids break the rule: '
              f'{SCENE_ID_RULE}')
        for w in scene_ids['warnings'][:20]:
            print(f'    {w["id"]}: {", ".join(w["problems"])}')
        if len(scene_ids['warnings']) > 20:
            print(f'    ... and {len(scene_ids["warnings"]) - 20} more')

    if knowledge is not None:
        print()
        print('--- Knowledge granularity ---')
        tf = knowledge['total_facts']
        ts = knowledge['total_scenes']
        fps = knowledge['facts_per_scene']
        warnings = knowledge['warnings']
        health = 'healthy' if not warnings else 'has warnings'
        print(f'  {tf} facts across {ts} scenes ({fps} facts/scene) — {health}')
        if warnings:
            print()
            print('  Warnings:')
            long_names = [w for w in warnings if w['type'] == 'long_name']
            too_many = [w for w in warnings if w['type'] == 'too_many_new_facts']
            if long_names:
                print('    Long fact names (may be too granular):')
                for w in long_names:
                    print(f'      {w["id"]} ({w["word_count"]} words)')
            if too_many:
                print('    Scenes with 5+ new facts:')
                for w in too_many:
                    print(f'      {w["scene_id"]}: {w["new_fact_count"]} new facts')

    scores = combined.get('scores')
    if scores is not None:
        prev = combined.get('scores_previous')
        print()
        print('--- Structural scoring ---')
        overall_line = f'  Overall: {scores["overall_score"]:.2f} / 1.00'
        if prev is not None and 'overall' in prev:
            delta = scores['overall_score'] - prev['overall']
            if abs(delta) < 0.005:
                overall_line += '  no change'
            elif delta > 0:
                overall_line += f'  +{delta:.2f} \u25b2'
            else:
                overall_line += f'  {delta:.2f} \u25bc'
        print(overall_line)
        print()
        for dim in scores['dimensions']:
            bar_full = int(dim['score'] * 10)
            bar = '\u2588' * bar_full + '\u2591' * (10 - bar_full)
            status = '' if dim['score'] >= dim['target'] else '(below target)'
            line = f'  {dim["label"]:24s} {dim["score"]:.2f}  {bar}  {status}'
            if prev is not None and dim['name'] in prev:
                delta = dim['score'] - prev[dim['name']]
                if abs(delta) < 0.005:
                    line += '  no change'
                elif delta > 0:
                    line += f'  +{delta:.2f} \u25b2'
                else:
                    line += f'  {delta:.2f} \u25bc'
            print(line)
        if scores['top_findings']:
            print()
            print('  Top findings:')
            for f in scores['top_findings'][:5]:
                print(f'    {f["dimension"]}: {f["message"]}')

        # MICE dormancy recommendation
        dormant = []
        for dim in scores['dimensions']:
            for f in dim.get('findings', []):
                msg = f.get('message', '') if isinstance(f, dict) else str(f)
                if 'dormant' in msg.lower():
                    dormant.append(msg)
        if dormant:
            print()
            print(f'  MICE dormancy: {len(dormant)} threads need intermediate mentions.')
            print('  Run: storyforge elaborate --mice-fill')
        low_dims = [d for d in scores['dimensions'] if d['score'] < d['target']]
        brief_dims = [d for d in low_dims if d['name'] not in ('mice_health', 'pacing_shape', 'function_variety')]
        if brief_dims:
            names = ', '.join(d['label'] for d in brief_dims)
            print()
            print(f'  Below target: {names}')
            print('  Run: storyforge hone --diagnose (for detailed field-level issues)')
