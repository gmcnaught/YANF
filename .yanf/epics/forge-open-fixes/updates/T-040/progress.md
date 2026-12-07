# T-040 progress

## 2026-12-06
- Did: added `restack_native_chained` (bool) to the `Driver` protocol and
  `BaseDriver` (default `False`), `GitHubDriver` (`True`) and `GitLabDriver`
  (`False`). `restack.run` returns the native `needs-person` result only when
  preflight says `native` and the driver's attribute is false; otherwise it
  continues into the unchanged chained restack. `data.stacking` (`native` or
  `chained`) is on both results. Module docstring step 2 rewritten.
  `native_restack` (`gh stack sync`, `rewrites: True`) is still declared and
  never run; `NativeCommand` and `native()` are untouched (T-038).
- Did: tests in `tests/test_forge_restack.py`: new `RestackNativeGitHubTest`
  (squash merge, merge commit, already retargeted, rewritten remote branch,
  conflict, the driver declaration); `test_native_stacking_needs_a_person`
  now covers GitLab only, plus one added `data.stacking` assertion;
  `test_restacks_the_chain` gained two assertions (the rows, `stacking`).
- Commits: 8908c08 (tests), 0900e8c (implementation).
- Decided: "the result's rows match the chained run's" is asserted against
  one shared expected value (`RestackProject.chain_rows()`), which the
  chained test `test_restacks_the_chain` and both native tests compare with.
  Running chained and native in one test started 119 to 137 subprocesses,
  over the 100 per test limit in `tests/helpers.py` (out of scope).
- Decided: "A merged with a merge commit" is set up by replacing the
  template's squash commit on the remote's `main` with a `--no-ff` merge of
  A's branch, using the real git in test setup (a forced push by the test,
  not by YANF).
- Decided: "`data` says the stacking on every run" covers every run that
  returns a `Result` with data (success, conflict, child `needs-person`, the
  GitLab native refusal). Refusals raised as `YanfFail` before or just after
  preflight (`no-pr`, `dirty`, `not-merged`, unexpected base) carry no data,
  as before.
- Decided: the GitHub refusal path stays reachable only through the
  attribute; one test patches `GitHubDriver.restack_native_chained` to False
  and asserts the old refusal, which shows restack reads the declaration
  and not the host name.
- Check: `yanf check --task T-040` PASS on 0900e8c (validate, components,
  test: 700 tests). Wall time 120.75s, reported "over the 120s budget"; the
  run before it, same tests, took 106.54s.
- Open: in this shell `TMPDIR` is `/var/folders/...` (a symlink to
  `/private/var/...`). With it, 5 tests outside this task fail on main too
  (`test_e2e_fixture` x4, `test_helpers_templates.GitCopyTest
  .test_yanf_runs_against_the_copy`): they compare a resolved path with an
  unresolved one. The passing checks were run with `TMPDIR` set to a
  directory under `/private/tmp`. Those tests are not in T-040's scope and
  were not changed.
- Open: suite time is at the 120s budget on this machine; this task adds 6
  restack runs (about 6s of worker time across 8 workers).

## 2026-12-06 (after verify FAIL at 0900e8c)
- Did: the `not-merged` refusal and the unexpected-base `needs-person` in
  `restack.run` now return a failed `Result` (exit 1, same code, message and
  `ref`) with `data` = `{task, pr, stacking}`, through a new `_refused`
  helper that the native refusal also uses. Commit 8bedb90.
- Did: tests: `test_refusals_after_preflight_say_the_stacking` (GitHub
  native: open, closed, merged into `release`); the chained
  `test_not_merged_changes_nothing` and
  `test_unexpected_new_base_needs_a_person` each gained a `data` assertion.
- Check: `yanf check --task T-040` PASS on 8bedb90 in 72.01s, with
  `TMPDIR=/private/tmp/claude-501/s/910107710657/scratchpad/tmp`.
- Open: `_check_own_pr` on the parent's pull request (wrong head, a fork)
  also raises after preflight and still carries no `data`; the verdict
  named only the two paths above, so it is unchanged.
