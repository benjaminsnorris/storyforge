"""Eval harness: suite discovery, cassette wiring, result schema, baseline.

A suite is a module in ``evals/suites/`` exposing ``SUITE = Suite(...)``. Its
``run(ctx)`` returns a ``SuiteOutput``: metrics (with an optional per-error-code
breakdown) and gates. The harness adds provenance, cost, timing, and status,
and the runner turns the set into one JSON report and an exit code — so an
agent can run the suite and read pass/fail without a person.

Status is one of four values, and they are not interchangeable:
``pass`` (every gate held), ``fail`` (the suite ran and a gate did not),
``error`` (the suite could not produce a measurement), and ``stale`` (a
frozen suite whose recordings no longer match today's requests, or a suite
whose inputs aren't on this machine: no measurement, and by policy nothing
spent to get one; ``stale`` says which, and why). A baseline is refused
over an ``error`` result, because a missing number is not a low one.

A suite on **private** inputs (``Suite(cassettes=...)``: the blocking set,
#646, whose scenes are unpublished prose) keeps its set and recordings out
of this public repo. On a machine without them it raises
``SuiteUnavailable`` and is reported ``stale`` with the reason (``unavailable``
set), so a public clone or CI isn't turned red by data it can't have; and
while it runs, a cassette miss withholds the prompt's opening
(``STORYFORGE_CASSETTE_PRIVATE``).

A **frozen** suite (``Suite(frozen=True)``: E4, E8, the private sets and voice-austen, #645) is expensive and
end to end, so a prompt change anywhere misses its cassette. It is never
recorded by default: ``auto`` and ``record`` replay it unless the caller
passes ``record_frozen`` (``run.py`` does only for a suite named with
``--suite``, as one run or three, #788: ``record`` re-records it, ``auto`` tops it
up, recording only the requests that changed). A frozen suite replayed whose only
cassette failures are misses is ``stale``, not ``error`` — unless its
cassette directory holds no recordings at all, which is a missing fixture
(``error``). An exception the suite raised after a miss is kept on the stale
result as ``stale_exception`` (and ``stale_traceback``), never dropped.

A suite is ``error`` — whatever it returned — when it declares no gates (it
measured nothing anyone could fail), or when the cassette logged a failure
during it. The second matters because command code swallows API exceptions
into skipped scenes, so a replay miss can otherwise come back as a confident
number computed over whatever survived.
"""

from __future__ import annotations

import importlib.util
import json
import operator
import os
import subprocess
import sys
import tempfile
import time
import traceback
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable, Literal

EVALS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO_ROOT = os.path.dirname(EVALS_DIR)
PYTHON_LIB = os.path.join(REPO_ROOT, 'scripts', 'lib', 'python')
if PYTHON_LIB not in sys.path:
    sys.path.insert(0, PYTHON_LIB)

SCHEMA_VERSION = 1

#: Trees whose registries couldn't move into the ledger during the running
#: suite, for its notes (`migrate_tree`)
_MIGRATION_NOTES: list[str] = []


def migrate_tree(project_dir: str, label: str) -> None:
    """Move a book tree's knowledge.csv and physical-states.csv into
    reference/commitments.csv, as `storyforge migrate` does, before
    Storyforge reads it: the suites run on trees from pinned commits that
    predate the ledger.

    A tree that can't migrate keeps its old files (so a command that reads
    the registries stops on it) and is named in the suite's notes, with
    why.
    """
    from storyforge import ledger
    ref = os.path.join(project_dir, 'reference')
    if not os.path.isdir(ref):
        return
    result = ledger.migrate_files(ref)
    if result.status == 'stopped':
        _MIGRATION_NOTES.append(
            f'ledger migration stopped for {label} (its old registries are kept): '
            + '; '.join(result.problems[:5])
            + (f' (and {len(result.problems) - 5} more)' if len(result.problems) > 5 else ''))


def _rekey(cassette_dir: str) -> None:
    """Rename a cassette directory's recordings to the current key scheme
    (`cassette.rekey`, #741) before the suite replays them: free, and done
    once (the directory is marked). What it renamed, and any recording it
    couldn't, go in the suite's notes; the renames are for the repo that
    holds the recordings to commit."""
    from storyforge import cassette
    if not cassette.needs_rekey(cassette_dir):
        return
    n, problems = cassette.rekey(cassette_dir)
    _MIGRATION_NOTES.append(f'{n} recording(s) in {cassette_dir} re-keyed to key scheme '
                            f'{cassette.KEY_SCHEME} (commit them in the repo that holds them)')
    _MIGRATION_NOTES.extend(f'WARNING: {p}' for p in problems)


ERROR_CODES = ('PHY', 'TIM', 'KNO', 'REL', 'TRT', 'WLD', 'PRM', 'VOI')

class SuiteUnavailable(RuntimeError):
    """A suite's inputs aren't on this machine (a private set that lives
    outside this repo). Raised from ``Suite.cassettes`` or ``run``; the suite
    is ``stale`` with this message as the reason, never ``error``: a clone
    without the private repo has nothing to measure, and nothing is wrong."""


Mode = Literal['replay', 'record', 'auto']
Status = Literal['pass', 'fail', 'error', 'stale']
#: Worst first: a run's overall status is its worst suite's
STATUS_ORDER = ('error', 'fail', 'stale', 'pass')

_OPS = {'>=': operator.ge, '>': operator.gt, '<=': operator.le,
        '<': operator.lt, '==': operator.eq}


@dataclass
class Gate:
    name: str
    actual: float
    op: str
    threshold: float

    def __post_init__(self):
        if self.op not in _OPS:
            raise ValueError(f'gate {self.name!r}: unknown op {self.op!r}')

    @property
    def passed(self) -> bool:
        return _OPS[self.op](self.actual, self.threshold)

    def to_dict(self) -> dict:
        return {'name': self.name, 'actual': self.actual, 'op': self.op,
                'threshold': self.threshold, 'passed': self.passed}


@dataclass
class SuiteOutput:
    metrics: dict[str, float] = field(default_factory=dict)
    by_code: dict[str, dict[str, float]] = field(default_factory=dict)
    gates: list[Gate] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def __post_init__(self):
        unknown = set(self.by_code) - set(ERROR_CODES)
        if unknown:
            raise ValueError(f'unknown error codes in by_code: {sorted(unknown)}')


@dataclass
class SuiteContext:
    name: str
    mode: Mode
    cassette_dir: str
    work_dir: str
    repo_root: str = REPO_ROOT

    def env(self) -> dict[str, str]:
        """Environment for a subprocess that should share this suite's cassette."""
        env = dict(os.environ)
        env['STORYFORGE_CASSETTE'] = self.cassette_dir
        env['STORYFORGE_CASSETTE_MODE'] = self.mode
        return env


@dataclass
class Suite:
    name: str
    description: str
    run: Callable[[SuiteContext], SuiteOutput]
    #: Recorded only on purpose, three runs at a time; a miss is ``stale`` (#645)
    frozen: bool = False
    #: Where the suite's recordings live when they can't be in this public
    #: repo (a recording holds the request, so the inputs): called before
    #: the run with the run's label ('' for the main run, ``run2``... for
    #: ``--runs N``'s others, each of which needs its own recordings), it
    #: returns the directory, or raises ``SuiteUnavailable`` when the inputs
    #: aren't on this machine (``stale``) or anything else (``error``).
    #: ``None``: ``<cassettes_root>/<name>``. Setting it marks the suite's
    #: inputs private: a cassette miss withholds the prompt's opening. A
    #: private suite's recordings are its own, so ``--cassettes-dir``
    #: doesn't move them (#646)
    cassettes: Callable[[str], str] | None = None


def stale_reason(suite_name: str, misses: int) -> str:
    return (f'{misses} cassette miss(es): a request changed since this frozen suite '
            f'was recorded, so it is stale and nothing was spent. When the change is '
            f'downstream of its expensive calls, top it up (records only what changed): '
            f'python3 evals/run.py --mode auto --suite {suite_name} --runs 3; re-record it '
            f'only when a decision depends on fresh results: --mode record --suite '
            f'{suite_name} --runs 3')


def has_recordings(cassette_dir: str) -> bool:
    """Whether ``cassette_dir`` holds at least one recording."""
    for _root, _dirs, files in os.walk(cassette_dir):
        if any(f.endswith(('.json.gz', '.json')) for f in files):
            return True
    return False


def discover(suites_dir: str) -> list[Suite]:
    """Load every ``SUITE`` from ``suites_dir/*.py``, sorted by name."""
    if not os.path.isdir(suites_dir):
        raise RuntimeError(f'suites directory not found: {suites_dir}')
    suites = []
    for filename in sorted(os.listdir(suites_dir)):
        if not filename.endswith('.py') or filename.startswith('_'):
            continue
        path = os.path.join(suites_dir, filename)
        spec = importlib.util.spec_from_file_location(f'evals_suite_{filename[:-3]}', path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        suite = getattr(module, 'SUITE', None)
        if not isinstance(suite, Suite):
            raise RuntimeError(f'{path} defines no SUITE = Suite(...)')
        suites.append(suite)
    names = [s.name for s in suites]
    duplicates = {n for n in names if names.count(n) > 1}
    if duplicates:
        raise RuntimeError(f'duplicate suite names: {sorted(duplicates)}')
    return suites


COST_KEYS = ('calls', 'replayed_calls', 'unpriced_calls', 'input_tokens',
             'output_tokens', 'usd_if_live', 'usd_spent')


def _tokens(usage: dict, key: str) -> int:
    value = usage.get(key)
    return value if isinstance(value, int) else 0


def read_cassette_log(log_file: str) -> tuple[dict, list[str]]:
    """Sum the cassette log into cost totals; also return the failures it recorded.

    An unreadable line is itself reported as a failure rather than skipped,
    since it most likely belongs to a call that was then not counted.
    """
    from storyforge.costs import PRICING
    from storyforge.eval_spend import usage_cost
    totals = dict.fromkeys(COST_KEYS, 0)
    totals['usd_if_live'] = totals['usd_spent'] = 0.0
    failures = []
    if not os.path.isfile(log_file):
        return totals, failures
    with open(log_file) as f:
        for n, line in enumerate(f, 1):
            if not line.strip():
                continue
            try:
                entry = json.loads(line)
            except ValueError:
                failures.append(f'cassette log line {n} is not JSON')
                continue
            if not isinstance(entry, dict):
                failures.append(f'cassette log line {n} is not an object')
                continue
            if 'error' in entry:
                failures.append(str(entry['error']))
                continue
            usage = entry.get('usage') if isinstance(entry.get('usage'), dict) else {}
            model = str(entry.get('model') or '')
            if not model and not usage:
                # A request with no model (the Models API catalog) is free
                totals['calls'] += 1
                totals['replayed_calls'] += 1 if entry.get('replayed') else 0
                continue
            if not any(model == k or model.startswith(k + '-') for k in PRICING):
                totals['unpriced_calls'] += 1  # costs.py prices it at its tier's newest rates
            usd = usage_cost(model, usage)
            totals['calls'] += 1
            totals['input_tokens'] += _tokens(usage, 'input_tokens')
            totals['output_tokens'] += _tokens(usage, 'output_tokens')
            totals['usd_if_live'] += usd
            if entry.get('replayed'):
                totals['replayed_calls'] += 1
            else:
                totals['usd_spent'] += usd
    totals['usd_if_live'] = round(totals['usd_if_live'], 4)
    totals['usd_spent'] = round(totals['usd_spent'], 4)
    return totals, failures


def provenance() -> dict:
    with open(os.path.join(REPO_ROOT, '.claude-plugin', 'plugin.json')) as f:
        version = json.load(f)['version']
    sha = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=REPO_ROOT,
                         capture_output=True, text=True)
    dirty = subprocess.run(['git', 'status', '--porcelain'], cwd=REPO_ROOT,
                           capture_output=True, text=True)
    return {
        'storyforge_version': version,
        'git_sha': sha.stdout.strip() if sha.returncode == 0 else 'unknown',
        'git_dirty': bool(dirty.stdout.strip()) if dirty.returncode == 0 else None,
    }


def unavailable_reason(why: str) -> str:
    return f'unavailable on this machine, so nothing was measured or spent: {why}'


def run_suite(suite: Suite, mode: Mode, cassettes_root: str,
              record_frozen: bool = False, run: str = '') -> dict:
    """Run one suite with its cassette active; never raises, except on Ctrl-C.

    A frozen suite runs in ``replay`` whatever ``mode`` asks, unless ``mode`` is
    ``record`` or ``auto`` and ``record_frozen`` is set. ``run`` labels which of
    ``--runs N``'s runs this is ('' the main one), for ``Suite.cassettes``."""
    requested = mode
    if suite.frozen and not record_frozen:
        mode = 'replay'
    from storyforge.cassette import PRIVATE_ENV
    saved = {k: os.environ.get(k) for k in
             ('STORYFORGE_CASSETTE', 'STORYFORGE_CASSETTE_MODE', 'STORYFORGE_CASSETTE_LOG',
              PRIVATE_ENV)}
    started = time.time()
    result = {'suite': suite.name, 'description': suite.description, 'mode': mode,
              'frozen': suite.frozen,
              'started_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
              'status': 'error', 'metrics': {}, 'by_code': {}, 'gates': [],
              'notes': [], 'error': None, 'stale': None}
    _MIGRATION_NOTES.clear()
    with tempfile.TemporaryDirectory(prefix=f'eval-{suite.name}-') as work_dir:
        log_file = os.path.join(work_dir, '.cassette-log.jsonl')
        try:
            if suite.cassettes is not None:
                os.environ[PRIVATE_ENV] = '1'
                cassette_dir = suite.cassettes(run)
            else:
                os.environ.pop(PRIVATE_ENV, None)
                cassette_dir = os.path.join(cassettes_root, suite.name)
            os.environ['STORYFORGE_CASSETTE'] = cassette_dir
            os.environ['STORYFORGE_CASSETTE_MODE'] = mode
            os.environ['STORYFORGE_CASSETTE_LOG'] = log_file
            _rekey(cassette_dir)
            output = suite.run(SuiteContext(suite.name, mode, cassette_dir, work_dir))
            if not isinstance(output, SuiteOutput):
                raise TypeError(f'run() returned {type(output).__name__}, not SuiteOutput')
            result['metrics'] = output.metrics
            result['by_code'] = output.by_code
            result['gates'] = [g.to_dict() for g in output.gates]
            result['notes'] = output.notes
            if not output.gates:
                result['error'] = 'suite declared no gates, so it measured nothing that could fail'
            else:
                result['status'] = 'pass' if all(g.passed for g in output.gates) else 'fail'
        except SuiteUnavailable as e:
            result.update(status='stale', stale=unavailable_reason(str(e)), unavailable=True,
                          metrics={}, by_code={}, gates=[], notes=[])
        except (Exception, SystemExit) as e:  # a command calling sys.exit must not kill the run
            result['error'] = f'{type(e).__name__}: {e}'
            result['traceback'] = traceback.format_exc()
        finally:
            result['notes'] = list(result['notes']) + _MIGRATION_NOTES
            for key, value in saved.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
        try:
            result['cost'], failures = read_cassette_log(log_file)
        except OSError as e:
            result['cost'], failures = dict.fromkeys(COST_KEYS, 0), [f'cassette log unreadable: {e}']
        if requested != mode:
            result['notes'].insert(0, f'frozen suite: replayed, not run in {requested} mode (#645)')
        elif suite.frozen and mode == 'auto':
            cost = result['cost']
            live = cost.get('calls', 0) - cost.get('replayed_calls', 0)
            result['topped_up'] = {'recorded': live, 'replayed': cost.get('replayed_calls', 0)}
            result['notes'].insert(0, (
                f'frozen suite topped up: {live} of {cost.get("calls", 0)} call(s) recorded live, '
                f'the rest replayed' if live else
                'frozen suite topped up: nothing had changed, nothing recorded'))
        misses = [f for f in failures if f.startswith('CassetteMiss')]
        only_misses = suite.frozen and mode == 'replay' and failures \
            and len(misses) == len(failures)
        if only_misses and not has_recordings(cassette_dir):
            # Nothing to replay at all is a missing fixture, not a prompt change:
            # a re-record can't be what fixes it
            result['status'] = 'error'
            result['cassette_failures'] = failures
            result['error'] = (
                f'frozen suite has no recordings at {cassette_dir}, so every call missed '
                f'(a missing or misplaced cassette directory, not a prompt change)')
        elif only_misses:
            # Assumed to be the miss's consequence: an exception raised after a
            # miss is kept as evidence (``stale_exception``), not reported as
            # the verdict, since a re-record is what would show it again
            if result['error']:
                result['stale_exception'] = result['error']
                result['stale_traceback'] = result.pop('traceback', None)
            result.update(status='stale', stale=stale_reason(suite.name, len(misses)),
                          error=None, metrics={}, by_code={}, gates=[],
                          cassette_failures=failures)
        elif failures:
            result['status'] = 'error'
            result['cassette_failures'] = failures
            result['error'] = result['error'] or (
                f'{len(failures)} cassette failure(s), e.g. {failures[0]}')
        if result['error']:
            result['status'] = 'error'
    result['duration_s'] = round(time.time() - started, 2)
    return result


def overall_status(statuses) -> Status:
    statuses = set(statuses)
    return next((s for s in STATUS_ORDER if s in statuses), 'pass')


def run_all(suites: list[Suite], mode: Mode, cassettes_root: str,
            record_frozen: frozenset[str] | set[str] = frozenset(), run: str = '') -> dict:
    """Run ``suites``; ``record_frozen`` names the frozen suites this run may
    record: ``record`` re-records them, ``auto`` tops them up (the others are
    replayed); ``run`` labels which of
    ``--runs N``'s runs this is ('' the main one)."""
    results = [run_suite(s, mode, cassettes_root, record_frozen=s.name in record_frozen,
                         run=run)
               for s in suites]
    overall = overall_status(r['status'] for r in results)
    return {
        'schema_version': SCHEMA_VERSION,
        **provenance(),
        'mode': mode,
        'status': overall,
        'suite_count': len(results),
        'cost': {k: round(sum(r['cost'][k] for r in results), 4) for k in COST_KEYS},
        'results': results,
    }


def compare(report: dict, baseline: dict) -> dict[str, dict[str, dict]]:
    """Per suite, per metric: baseline value, current value, delta.

    Covers ``metrics`` and ``by_code`` (as ``CODE.metric``). A metric present
    on only one side is reported with the other side ``None`` rather than
    dropped, so a metric that stopped being emitted is visible. A suite in only
    one of the two runs is listed the same way.
    """
    def flatten(result: dict) -> dict[str, float]:
        flat = dict(result.get('metrics', {}))
        for code, metrics in result.get('by_code', {}).items():
            for name, value in metrics.items():
                flat[f'{code}.{name}'] = value
        return flat

    # A stale suite measured nothing this run: no delta, and not "missing"
    stale = {r['suite'] for r in report['results'] if r['status'] == 'stale'}
    base_by_suite = {r['suite']: flatten(r) for r in baseline.get('results', [])
                     if r['suite'] not in stale}
    current_by_suite = {r['suite']: flatten(r) for r in report['results']
                        if r['suite'] not in stale}
    out = {}
    for suite in sorted(set(current_by_suite) | set(base_by_suite)):
        current = current_by_suite.get(suite, {})
        base = base_by_suite.get(suite, {})
        rows = {}
        for name in sorted(set(current) | set(base)):
            b, c = base.get(name), current.get(name)
            rows[name] = {'baseline': b, 'current': c,
                          'delta': None if b is None or c is None else round(c - b, 6)}
        out[suite] = rows
    return out
