# T-037 progress

## 2026-12-06

- Did: extended `tests/doubles.py` and added `tests/test_doubles.py` (34
  tests). Commit `089d5ab` on `yanf/forge-open-fixes/T-037`. `git diff --stat
  main HEAD` touches only those two files.
  - Log record is now `name NUL cwd NUL argc NUL args…`; `cwd` is
    `$(pwd -P)` taken once per call. `all_calls()` and `calls()` drop it,
    `calls_with_cwd(cli)` returns `[(argv, cwd)]`.
  - `script(cli, prefix, response, cwd=path)`: `cwd` is stored as
    `os.path.realpath(path)` and compared with the call's `pwd -P`.
  - `"sh"` in a response runs as `/bin/sh -c <sh> <cli> "$@"` before the
    response prints. `YANF_TEST_REAL_GIT` is exported while the git double
    is installed and restored on cleanup.
- Decided: prefix length decides first, `cwd` only settles entries for the
  same prefix (sort key `(-len(prefix), cwd is None)`). The task text leaves
  open a short prefix with `cwd` against a longer prefix without; the
  technical note ("cwd entries before the cwd-less ones for the same
  prefix") and the existing "longest matching prefix wins" rule point this
  way. Pinned by `test_a_longer_prefix_without_cwd_wins_over_a_shorter_one_with`.
- Decided: `script()` replaces the entry with the same prefix and the same
  resolved `cwd`; other entries for that prefix keep their response and
  their call count.
- Decided: the snippet runs in a child `/bin/sh`, not inline, so an `exit`
  or a failure in it cannot change the response; its exit code is ignored
  and its output goes ahead of the response on the double's own stdout and
  stderr. `"$@"` in the snippet is the call's argv (not asked for; free with
  `sh -c`).
- Decided: the log parser is strict. A log that doesn't end on a NUL, ends
  inside a record, or has a non-numeric count raises `ValueError` rather
  than returning fewer calls (the task's risk note: a parsing slip must not
  let a "never called" assertion pass). Before, a short last record was
  returned truncated.
- Decided: `tests/test_doubles.py` imports `helpers` because
  `test_subprocess_guard.EveryModuleGuardedTest` requires it of every test
  module.
- Timing (`python3 tests/parallel.py`, alternating main and the task tree,
  machine load average about 20 from other runs, symlink-free `TMPDIR`):
  main 50.7s and 60.5s (694 tests); task tree 69.8s and 55.8s (728 tests).
  The ranges overlap; budget is 120s. A 1000-call microbenchmark of the
  record line with and without `$(pwd -P)` showed no difference above the
  noise (6 to 30 ms per call in both).
- Suite ledger (`python3 tests/suite_ledger.py check`): 709 findings on
  main and the same 709 on the task tree (sorted outputs identical apart
  from the test count, 694 and 728). No finding names a doubles test. The
  709 are there before this task: the baseline was recorded in another
  environment.
- Open (not caused by this task, outside its scope): with this machine's
  default `TMPDIR` (`/var/folders/…`, a symlink to `/private/var/…`)
  `yanf check` fails on main and on the task tree with the same five tests:
  `test_e2e_fixture.DefaultFixtureTest.test_without_a_tracker_it_is_the_markdown_fixture`,
  `test_e2e_fixture.GitHubFixtureTest.test_forge_open_reaches_a_pull_request`,
  `…test_ready_for_the_github_tracker_and_forge`,
  `…test_tracker_sync_records_refs_from_the_double`, and
  `test_helpers_templates.GitCopyTest.test_yanf_runs_against_the_copy`.
  Each compares an unresolved temp path with a resolved one. The recorded
  passing check was run with `TMPDIR` set to the resolved path
  (`TMPDIR=$(python3 -c 'import os,tempfile;print(os.path.realpath(tempfile.gettempdir()))')`);
  nothing in `yanf.toml` or the tests was changed for it. Verify needs the
  same setting on this machine, or those tests need their own fix.
