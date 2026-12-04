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
