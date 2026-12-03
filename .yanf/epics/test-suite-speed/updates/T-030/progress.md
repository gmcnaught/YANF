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
