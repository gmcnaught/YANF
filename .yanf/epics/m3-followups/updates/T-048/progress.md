# T-048 progress

## 2026-12-07
- Did: reproduced on main's base with the default TMPDIR (`/var/folders/…`,
  a symlink): `python3 tests/parallel.py` ran 878 tests, 5 failures (four in
  `test_e2e_fixture`, `test_helpers_templates.GitCopyTest.test_yanf_runs_against_the_copy`).
- Did: wrote `tests/test_tmpdir_symlink.py`
  (`SymlinkedTempDirTest.test_project_paths_agree_under_a_symlinked_temp_dir`).
  It makes a real dir and a symlink to it, sets `tempfile.tempdir` to the
  symlink (restored by `addCleanup`), runs a scratch `ProjectTest` that uses
  `class_template(…, STARTED_TEMPLATE)` + `use_template`, then `yanf show
  T-001` and `yanf start T-001`. Not skipped on any platform.
- Did: the fix, commit 34ff81a on `yanf/m3-followups/T-048`:
  `.resolve()` on the `mkdtemp` result in `ProjectTest.setUp` and
  `_template` (tests/helpers.py); `track_dirs` in
  tests/test_helpers_templates.py records resolved paths (it wraps `mkdtemp`
  outside the helpers, and two `CleanupTest` tests compared its unresolved
  paths with the helpers' resolved ones). `SUBPROCESS_ALLOWANCE` untouched;
  no test id removed; no skip added.
- Evidence, new test without the helpers fix (run before the fix was written;
  same code as the fix reverted): `python3 -m unittest test_tmpdir_symlink`
  -> `FAILED (failures=1)`:
  `AssertionError: False is not true :
  ('/private/var/folders/…/T/yanf-test-real-k1uj2s1l/yanf-test-akvd1453/.yanf/epics/login/T-001.md',
  '/private/var/folders/…/T/yanf-test-real-k1uj2s1l-link/yanf-test-akvd1453')`
  (`show`'s path is resolved, `self.tmp` is not). With the fix: `Ran 1 test
  in 0.939s OK`.
- Evidence, full suite with the fix (`python3 tests/parallel.py`):
  - default TMPDIR (no override): `Ran 879 tests in 127.256s OK`.
  - `TMPDIR=/private/tmp/claude-501/s/763030440049/scratchpad/tmp` (not a
    symlink): `Ran 879 tests in 151.633s OK`.
  - `TMPDIR=<scratchpad>/t048-link` (a symlink made for the run, to
    `<scratchpad>/t048-real`): `Ran 879 tests in 140.928s FAILED
    (failures=6)`. All six are subtests of one test, see Open.
  - Wall times are not comparable with the 99s baseline: another
    `tests/parallel.py` was running at the same time (load average 15-19).
    The first run of this session on unchanged code took 101s.
- Open (blocker): acceptance criterion 1 (exit 0 with TMPDIR set to a
  symlink made for the run) cannot be met inside `scope`.
  `test_measure_tools.TimingsMainTest.test_bad_config_exits_two_before_running_tests`
  fails under such a symlink: it asserts `str(path)` (built from its own
  `tempfile.TemporaryDirectory`, `self.dir = Path(d.name)`, line 203) is in
  `timings.py`'s error message, which prints the resolved path. It passes
  under macOS's default TMPDIR only because `/var/folders/…` is a substring
  of `/private/var/folders/…`. It does not use `tests/helpers.py`, so the
  helpers fix can't reach it. `tests/test_measure_tools.py` is not in
  T-048's scope.
  - Option A: add `tests/test_measure_tools.py` to scope; change line 203 to
    `self.dir = Path(d.name).resolve()` (one line, no test id changes).
  - Option B: narrow criterion 1 to the default macOS TMPDIR and file the
    `test_measure_tools` case as a new intake.
- Open: `yanf check --task T-048` not run yet (pending the decision above,
  and a quiet machine for the 120s budget).

## 2026-12-07 (after unblock)
- Decided by the coordinator: Option A. `tests/test_measure_tools.py` added
  to scope for the one-line fix only.
- Did: commit 729590e, `self.dir = Path(d.name).resolve()` in
  `TimingsMainTest.setUp`. Nothing else in that file changed.
- Evidence, full suite at 729590e's content (`python3 tests/parallel.py`,
  879 tests, all exit 0):
  - symlink made for the run (`TMPDIR=<scratchpad>/t048-link` ->
    `<scratchpad>/t048-real`): `Ran 879 tests in 106.829s OK`.
  - scratchpad override
    (`TMPDIR=/private/tmp/claude-501/s/763030440049/scratchpad/tmp`):
    `142.497s OK` with another suite running (load 16-19); rerun with no
    other suite running: `Ran 879 tests in 93.340s OK`.
  - default TMPDIR, no override (manual evidence on the owner's Mac):
    `142.899s OK` with another suite running (load 27); rerun with no other
    suite running: `Ran 879 tests in 94.009s OK`.
- Evidence, final `yanf check --task T-048`, default TMPDIR, no override:
  validate, components, test (94.67s) all pass; `PASS in 94.91s`, exit 0.
- Open: none.
