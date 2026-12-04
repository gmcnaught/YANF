# T-032 progress

## 2026-12-04
- Did: `tests/parallel.py` (stdlib: multiprocessing, one fresh worker process per module, fork
  where available else spawn; `os.cpu_count()` at a time, longest first from the last section of
  tests/baseline/timings.txt). Discovery is `TestLoader().discover(tests, top_level_dir=tests)`,
  i.e. `unittest discover -s tests`. Workers stream start/stop/problem events over a pipe, so a
  worker that dies has still reported what it ran. Exit 1 on any FAIL/ERROR/unexpected success, any
  discovered id with no result (listed under MISSING), any worker death (CRASH, naming the module
  and exit code/signal), or any reported id that wasn't discovered. Prints unittest-style blocks with
  the test id and traceback, then `Ran N tests in Xs` and OK/FAILED (counts). Takes no options
  (any argument -> usage, exit 2): no skip flag, no fewer tests. No timeout of its own.
- `tests/test_parallel_runner.py` (11 tests, ~1.1s): scratch dirs with <= 2 modules (so <= 2
  workers) and a scratch copy of the runner: all pass, failing test + failing subTest, erroring
  test, setUpClass error, missing result (stop event dropped in the copy), test that didn't run
  (dropped in the copy), worker crash (`os._exit(3)` mid-module), the T-030 guard failing a
  101-subprocess test with its exact message; plus discovery ids == unittest's, timings order,
  no options. Imports helpers (test_subprocess_guard requires every test module to).
- `yanf.toml`: only the `[feedback] test` line, with a trailing comment; its own commit (c2421b8)
  so it can be reverted alone. CI workflow and plugins/ untouched.
- Commits: 551270d (runner + tests), 308d448 (helpers import), c2421b8 (yanf.toml line).

## Proofs (this machine, 4 CPUs, py3.13.18; restarted, slower than T-031's)
- Same ids: full serial run and full runner run each reported 654 ids; sorted lists identical
  (scratchpad ids.py). Runner direct: `Ran 654 tests`, OK, exit 0, 27.4s.
- Serial still passes: py3.13 654 OK; py3.11 654 OK (78.7s); runner on py3.11 654 OK (25.3s).
- Injected failing test (scratch copy of the tree + tests/test_zz_injected.py): exit 1,
  `FAIL: test_injected_failure (test_zz_injected.Injected.test_injected_failure)` with its traceback.
  (The copy isn't a git repo, so test_hostcli.RunTest.test_runs_in_cwd also failed there, serially too.)
- `yanf check --json`, median of 3, same machine, clean clones of base fe8b2f8 vs this branch:
  before (serial) 78.53 / 79.82 / 85.19 -> median 79.82s; after (runner) 34.25 / 35.36 / 34.11 ->
  median 34.25s; all ok: true. Earlier serial runs in the linked worktree: 96.03, 91.34, 95.54
  (run 3 failed only because my new test file appeared mid-run without importing helpers; fixed).
- Ledger (`tests/suite_ledger.py check`): exactly 1 finding, the known one T-035 fixes:
  rule 2 test_lifecycle.ContractTest.test_bin_entry_point `assertIn('yanf', 'yanf 0.2.0\n')`.
- Isolation: private TMPDIR, runner and serial each leave one empty `yanf-test-tpl-*` dir; it comes
  from test_subprocess_guard (T-030) run alone too, not from the runner. Open: a T-030 follow-up.
- `yanf check --task T-032`: PASS (81.9s, control checkout's serial [feedback]).

## Open
- The <= 60s criterion is judged after merge (check runs the control checkout's [feedback]).
- test_subprocess_guard leaves an empty yanf-test-tpl-* dir (R8), pre-existing, outside scope.

## 2026-12-04 (harness review fixes)
- Moved back to in-progress. Merged claude/pensive-tesla-1bkdrq (T-035) into the branch (04dc2ce).
- Runner (dca4b37): jobs are keyed by the module's dotted name (a _FailedTest by its method name,
  which is the module); a module that failed to import is reported as `IMPORT ERROR: <path>` with
  the loader's traceback, counted as a run test (as serially), and fails the run (was the source of
  the misleading "undiscovered" label; that label is now "NOT DISCOVERED"). SkipTest in
  setUpClass/setUpModule: the tests it kept from running count as skipped, as serially. SIGTERM,
  SIGHUP and Ctrl-C kill the workers and exit 1 (STOPPED line); workers watch their parent every
  0.2s and exit if the runner is gone; the runner stops (kills workers, exits 1) if its own parent
  goes, which is what happens on `yanf check`'s timeout (it kills `sh -c`, dash doesn't exec).
- New tests (21 in the file now): import error (top level and subpackage), setUpModule error,
  unexpected success, worker killed by SIGKILL, fixture SkipTest vs a serial run of the same dir,
  spawned workers with a subpackage, SIGTERM, runner SIGKILLed, parent shell SIGKILLed. Each test
  starts at most 2 subprocesses (guard limit 100). Writing them caught a regression in this rework
  (import errors passed) before commit.
- Note: the file now takes ~2.4s (21 tests, ~0.08s per scratch runner start), over the original
  "< 2s" AC that was written for 5 scenarios.
- Proofs: runner and serial each report 668 ids, identical; py3.13 and py3.11 pass both ways
  (3.11: runner 26.1s, serial 83.4s); injected failing test -> exit 1 naming it; ledger check
  0 findings (668 tests); yanf check median of 3 with the runner (clean clone): 26.88/26.83/26.74
  -> 26.83s, all ok. `yanf check --task T-032`: PASS (87.0s, serial control [feedback]).
- Still open: test_subprocess_guard leaves one empty yanf-test-tpl-* dir per run (pre-existing).

## 2026-12-04 (principal review 1 fixes)
- [high] test file time: restructured (cd8b92a). FailureModesTest runs one scratch tree holding a
  module per failure mode (fail+subTest, error, setUpClass, setUpModule, unexpected success,
  import error top-level and in a subpackage, os._exit crash, SIGKILL, guard over-limit) through
  one runner run with two workers; each mode has its own test asserting its block. Exit 1 per kind
  is checked in-process (OutcomeTest, one subTest per kind). PassingRunTest shares one tree
  (subpackage + fixture skips, compared with a serial run of the same dir). The fault injections
  share one run. Stop tests use a 0.02s watch in the scratch copy. Scratch copies cap workers at 2.
  Time: 1.02-1.28s on 3.13, 0.93-0.98s on 3.11, 1.21-1.26s while a full runner run loaded all 4
  CPUs; 10 repeats all OK. No failure mode dropped (27 tests, was 21).
- [medium] zero tests discovered: Outcome.ok() is false when nothing was discovered; report prints
  `FAIL: no tests discovered; nothing ran` and `FAILED (no tests=1)`; exit 1. Tested in-process.
- [low] module keys: discovery uses a TestLoader subclass that only tags each module's suite with
  the module's name, so a job is named by its file, not by an imported class's module; the Outcome
  keeps a list per job (crashed too), so two jobs can't share a key. Tested.
- [low] summary wording: crash, stop, missing, not-discovered and no-tests headings now start with
  `FAIL:` so check.py's summary lines name them (IMPORT ERROR already matched "error").
- Proofs: runner and serial each 674 ids, identical; 3.13 runner OK; 3.11 runner OK (25.6s) and
  serial OK (78.6s); ledger 0 findings (674 tests); yanf check with runner (clean clone):
  31.60/30.51/28.78 -> median 30.51s, all ok; yanf check --task T-032 PASS (83.3s, serial control).
