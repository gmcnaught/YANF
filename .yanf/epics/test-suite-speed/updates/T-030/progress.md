# T-030 progress

## 2026-12-03
- Did: counted real subprocess starts per test (a scratch wrapper around
  `subprocess.Popen.__init__` and `TestCase.run`, no repo changes) on the
  worktree base 486dc8b, which has T-023 to T-029 and T-033 merged. Two
  runs gave the same counts: 590 tests, 0 failures, about 59s; median 8,
  p90 50, p99 312, max 776, 14,500 in total; 38 more in class and module
  fixtures, charged to no test.
- Blocked: **17 tests remain over 100**, and the task says "If more than 10
  tests remain over 100 after T-026 to T-029, stop and report the list
  instead of raising the default limit."

  | count | test |
  |---:|---|
  | 776 | test_hooks_gitconfig.FailClosedConfigTest.test_push_check_error_denies_config_commands |
  | 774 | test_hooks_push.FailClosedTest.test_hook_runs_no_git |
  | 774 | test_hooks_push.NoBaseBranchTest.test_hook_runs_no_git |
  | 618 | test_hooks_gitconfig.FailClosedConfigTest.test_hook_runs_no_subprocess |
  | 462 | test_hooks_push.AllowListTest.test_denied_pushes_show_the_allowed_form |
  | 318 | test_hooks_gitconfig.ConfigBashTest.test_denied_with_the_rule_and_the_allowed_form |
  | 312 | test_hooks_gitconfig.ConfigBashTest.test_allowed |
  | 268 | test_forge_restack.RestackMergeOptionsTest.test_merge_options_dont_change_the_merges |
  | 189 | test_hooks_push.AllowListTest.test_allowed |
  | 189 | test_hooks_push.NoBaseBranchTest.test_allowed_push_needs_the_base_branch_set |
  | 186 | test_hooks_evidence.EvidenceHookTest.test_shell_writes_denied |
  | 180 | test_forge_restack.RestackChainTest.test_restacks_the_chain |
  | 136 | test_forge_drivers.StatusTest.test_ci |
  | 123 | test_hooks_push.AllowListTest.test_fallback_denies_and_says_how_to_get_around_it |
  | 115 | test_forge_open.NativeGitHubTest.test_an_ancestor_without_a_verified_commit_proceeds_only_when_on_origin |
  | 105 | test_forge_open.NativeGitHubTest.test_a_host_failure_reading_an_ancestors_origin_keeps_its_code |
  | 105 | test_forge_restack.RestackChainTest.test_already_retargeted_makes_no_retarget_call |

  Next under the limit: 98, 96, 96, 96, 95. `OracleTest` is not over the
  limit: its git work runs in class fixtures.
- Second issue, scope: the task says test_hooks_gitconfig.py is "the one
  test file that doesn't import helpers today", but
  `tests/test_measure_tools.py` and `tests/test_suite_ledger.py` don't
  import it either. They were added by T-023 and T-024. The AC "a test asserts
  every tests/test_*.py imports helpers" needs a one-line import in each,
  and both files are outside `scope`.
- Options for a person:
  1. Allow up to about 17 allowance entries. The 7 hook-table tests
     (`test_hook_runs_no_*`, fail-closed, `ConfigBashTest`, `AllowListTest`)
     are kept explicit by R11, so they can't be condensed.
  2. Add a task that cuts the 7 non-hook tests (restack, forge_open,
     forge_drivers, evidence) below 100, then cap the table at 10.
  3. Charge lazily built templates (`class_template` called from `setUp`)
     to no test. Some forge counts may be first-test template builds. This
     changes the "setUp is charged" rule in the task.
  For the scope issue: widen `scope` to add the two files (one import
  line each), or limit the import test to modules that run subprocesses.
- Nothing was committed. The worktree is unchanged.

## 2026-12-03 (unblocked: owner "amend R9 20, extend T-030")
- Did: built the guard in tests/helpers.py. Importing it wraps
  `subprocess.Popen.__init__` (count only) and `unittest.TestCase.run`
  (reset per test, `result.addFailure` on overflow). It installs once per
  process (a sentinel on `TestCase`), and a test run nested inside another
  test isn't charged to the outer one. It also handles `run()` without a
  result. It has no switch. Added `SUBPROCESS_ALLOWANCE` with 17 entries;
  each limit is about 10% over the measured count, rounded up to a multiple
  of 10, and its reason names the count.
  Added tests/test_subprocess_guard.py (13 tests): 101 starts fail with the
  id, 101 and 100; a patched-in limit of 150 passes; exactly 100 passes;
  setUp, cleanups and failed starts are counted; mocked `subprocess.run` and
  `Popen` aren't; a nested test is counted on its own; a second import
  reuses the guard; the table is frozen (FROZEN_ALLOWANCE pins its ids) with
  at most 20 entries, limits over 100 and one-line reasons, and every entry
  names a test that exists; every tests/test_*.py imports helpers. Added
  one `import helpers  # noqa: F401` line each to test_hooks_gitconfig,
  test_measure_tools and test_suite_ledger.
- Evidence: discover passes (603 tests). Each of the 31 modules passes when
  run alone. `suite_ledger.py check`: 0 findings. Coverage compare
  against the base, captured in this worktree: lost 0. Against
  tests/baseline it shows 2 lost items in config.main_worktree, from the
  linked-worktree location; the base tests captured here lose the same 2.
  `git diff 809bc6c -- plugins yanf.toml` is empty. Timing without the guard
  (control checkout): 62.1s, 58.7s; with it: 60.0s, 63.2s, within noise. A
  scratch test with 101 starts outside the suite fails with
  "test_demo.Demo.test_101 started 101 subprocesses; limit 100 (see
  SUBPROCESS_ALLOWANCE in tests/helpers.py)". `yanf check --task T-030`
  PASS.
- Decided: counts are per `self.id()` under `discover -s tests`. A template
  built lazily in setUp is charged to the first test in its class. That
  explains two of the 105 counts, and each reason says so.
- Open for review: the guard's `addFailure` comes after the test's own
  `stopTest`, so a verbose runner prints "ok" and then the failure. The
  result is still unsuccessful.

## 2026-12-03 (principal review 1 of 3: four findings)
- Fixed [high] order-dependent counts. `_template` builds inside
  `helpers.shared_fixture()`, so a template build counts toward
  `_GUARD.shared` like class and module fixtures and isn't charged to any
  test. Proof with the final code: counts from the full run, the full run in
  reverse, and each of the 609 ids alone are identical, with 0 failures. Each
  forge module and test_hostcli run alone in reverse: 0 failures, identical
  counts.
  Recalibrated: 15 entries, down from 17. test_already_retargeted (now 90)
  and test_a_host_failure_reading (now 88) left the table;
  ConfigBashTest.test_allowed went from 300 to a limit of 330;
  test_restacks_the_chain went from 130 to a limit of 150.
- Fixed [medium] the freeze. FROZEN_ALLOWANCE maps id to limit. Adding an id
  or raising a limit fails; removing an entry or lowering a limit passes.
  Checked by editing a scratch copy.
- Fixed [low] `__main__` ids. `guard_test_id` names the test by
  `__main__.__spec__.name` or by the file's stem. Running
  `python3 tests/test_hooks_push.py` and `tests/test_hooks_gitconfig.py`
  directly passes.
- Fixed [low] silent install. A re-import raises RuntimeError if either
  wrapper is gone (it walks the `__wrapped__` chain on TestCase.run), and
  install checks itself. New tests: the guard is active in a ProjectTest, in
  a plain TestCase, and when test_measure_tools is imported alone in a fresh
  process.
- Proofs: discover passes (609 tests, 59.6s); every module passes alone;
  `suite_ledger.py check` finds 0; `git diff 809bc6c -- plugins yanf.toml`
  is empty; `yanf check --task T-030` PASS (65.0s).
