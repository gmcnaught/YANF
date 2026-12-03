## 2026-12-03
- Did: three commits on yanf/test-suite-speed/T-026 (tests/ only):
  - 492d1b5 shared fixtures: test_hooks.login_project() builds the HookTest/PushHookCase/EvidenceHookTest
    project once per module (module_template) through ProjectTest's own helpers, so their setup checks still
    run; each test gets a copy (use_template). Two builds: no base, base = develop.
  - 8196627 caller loops: PushHookCase.main_caller_only() / EvidenceHookTest.main_caller_only(); the case
    tables of the push check, config rules and evidence shell rule run as the main conversation, the AGREE
    cases (first of each table and DENIED_PUSH group, plus "ls" / "cat .git/config") still run as both and
    assert they agree. test_hook_runs_no_git / _no_subprocess: unpatched pass trimmed the same way, the
    pass without git still runs every case as both callers (so no case loses a caller). File edits (_edit)
    keep both callers. 475 per-command caller-drop lines + 2 evidence [agent=...] lines + 1 assert line
    for decide()'s assertEqual(main, sub, command) in tests/condensed/hooks.txt.
  - 638c948 note in hooks.txt on the removals not made.
- Decided:
  - Fresh mocks NOT applied. The ledger records the asserted hook-errors.log text verbatim
    (assertIn("RuntimeError: boom", log)); with fresh_raise the traceback text changes, so rule 2 reports
    the case lost (test_push_check_error_denies_config_commands: a 10.9MB log; the edit-boom and
    git-commands-only tests too). No mapping line can cover it (the () case has no caller; id-level lines
    are refused for R11 tests). The ~4.5s saving there needs a T-024 follow-up (normalise traceback bodies
    in recorded log text) or the owner's acceptance of that one finding.
  - Removals NOT made: NoBaseBranchTest's three inherited tests are R11 via FailClosedTest (ledger refuses);
    test_git_push_rules' only possible target is a table test (refused) and new ALLOWED/DENIED_PUSH rows
    change test_hook_runs_no_git's recorded expected dict and running call counts.
  - '[*]' caller-drop lines are refused on real data (the () case holds setUp's checks and no caller), so
    lines select each command.
- Proofs (clone of 638c948):
  - suite_ledger.py check: 0 findings (652 tests now, 576 baseline).
  - coverage_diff compare (Python 3.13): before 8682, after 8689, lost 0, gained 7.
  - mutations (suite_ledger.py mutate, scratch copies), all caught:
    ## protected destination allowed (refspec rule): exit 0; 7 of 34 tests failed under the mutation (caught)
       test_hooks_push.AllowListTest.test_denied_pushes_show_the_allowed_form
       test_hooks_push.AllowListTest.test_each_rule_is_named
       test_hooks_push.BaseFromFilesTest.test_configured_base_wins
       test_hooks_push.BaseFromFilesTest.test_current_branch_last
       test_hooks_push.BaseFromFilesTest.test_origin_head
       test_hooks_push.BaseFromFilesTest.test_symlinked_gitdir
       test_hooks_push.FailClosedTest.test_hook_runs_no_git
    ## fallback dropped (_unaccounted_push): exit 0; 5 of 34 tests failed under the mutation (caught)
       test_hooks_push.AllowListTest.test_fallback_denies_and_says_how_to_get_around_it
       test_hooks_push.AllowListTest.test_fallback_reason_quotes_what_looks_like_a_push
       test_hooks_push.AllowListTest.test_git_as_an_argument_isnt_a_push_denial
       test_hooks_push.FailClosedTest.test_hook_runs_no_git
       test_hooks_push.NoBaseBranchTest.test_hook_runs_no_git
    ## substitution rule dropped: exit 0; 4 of 34 tests failed under the mutation (caught)
       test_hooks_push.AllowListTest.test_denied_pushes_show_the_allowed_form
       test_hooks_push.AllowListTest.test_substitution_reason_names_the_target
       test_hooks_push.FailClosedTest.test_hook_runs_no_git
       test_hooks_push.NoBaseBranchTest.test_hook_runs_no_git
    ## git config write rule dropped: exit 0; 5 of 12 tests failed under the mutation (caught)
       test_hooks_gitconfig.ConfigBashTest.test_denied_with_the_rule_and_the_allowed_form
       test_hooks_gitconfig.ConfigBashTest.test_each_rule_is_named
       test_hooks_gitconfig.ConfigBashTest.test_git_as_an_argument_denies_only_a_protected_key
       test_hooks_gitconfig.ConfigBashTest.test_reads_and_removals_are_named_in_the_write_reason
       test_hooks_gitconfig.FailClosedConfigTest.test_hook_runs_no_subprocess
    ## non-builtin subcommand allowed: exit 0; 3 of 12 tests failed under the mutation (caught)
       test_hooks_gitconfig.ConfigBashTest.test_denied_with_the_rule_and_the_allowed_form
       test_hooks_gitconfig.ConfigBashTest.test_each_rule_is_named
       test_hooks_gitconfig.FailClosedConfigTest.test_hook_runs_no_subprocess
    ## shell write to git config file allowed (no git): exit 0; 3 of 12 tests failed under the mutation (caught)
       test_hooks_gitconfig.ConfigBashTest.test_denied_with_the_rule_and_the_allowed_form
       test_hooks_gitconfig.ConfigBashTest.test_each_rule_is_named
       test_hooks_gitconfig.FailClosedConfigTest.test_hook_runs_no_subprocess
    ## evidence shell write allowed: exit 0; 3 of 12 tests failed under the mutation (caught)
       test_hooks_evidence.EvidenceHookTest.test_shell_deny_reason_points_to_reads
       test_hooks_evidence.EvidenceHookTest.test_shell_write_from_inside_updates_dir_denied
       test_hooks_evidence.EvidenceHookTest.test_shell_writes_denied
    ## evidence shell read denied: exit 0; 1 of 12 tests failed under the mutation (caught)
       test_hooks_evidence.EvidenceHookTest.test_shell_reads_allowed
    ## caller: push check denies every git command for IMPL only: exit 0; 10 of 46 tests failed under the mutation (caught)
       test_hooks_gitconfig.ConfigBashTest.test_allowed
       test_hooks_gitconfig.ConfigBashTest.test_git_as_an_argument_denies_only_a_protected_key
       test_hooks_gitconfig.FailClosedConfigTest.test_hook_runs_no_subprocess
       test_hooks_push.AllowListTest.test_allowed
       test_hooks_push.AllowListTest.test_git_as_an_argument_isnt_a_push_denial
       test_hooks_push.BaseFromFilesTest.test_unreadable_files_fail_closed_for_pushes_only
       test_hooks_push.FailClosedTest.test_evidence_rules_still_apply
       test_hooks_push.FailClosedTest.test_hook_runs_no_git
       test_hooks_push.NoBaseBranchTest.test_evidence_rules_still_apply
       test_hooks_push.NoBaseBranchTest.test_hook_runs_no_git
    ## caller: push check allows for IMPL only: exit 0; 17 of 46 tests failed under the mutation (caught)
       test_hooks_gitconfig.ConfigBashTest.test_denied_with_the_rule_and_the_allowed_form
       test_hooks_gitconfig.ConfigBashTest.test_each_rule_is_named
       test_hooks_gitconfig.ConfigBashTest.test_git_as_an_argument_denies_only_a_protected_key
       test_hooks_gitconfig.ConfigBashTest.test_reads_and_removals_are_named_in_the_write_reason
       test_hooks_gitconfig.ConfigBashTest.test_t013_reasons_unchanged_for_other_keys
       test_hooks_gitconfig.FailClosedConfigTest.test_hook_runs_no_subprocess
       test_hooks_push.AllowListTest.test_a_function_named_git_denies_only_through_defines
       test_hooks_push.AllowListTest.test_dash_c_reason_gives_the_config_route
       test_hooks_push.AllowListTest.test_denied_pushes_show_the_allowed_form
       test_hooks_push.AllowListTest.test_each_rule_is_named
       test_hooks_push.AllowListTest.test_fallback_denies_and_says_how_to_get_around_it
       test_hooks_push.AllowListTest.test_fallback_reason_quotes_what_looks_like_a_push
       test_hooks_push.AllowListTest.test_git_as_an_argument_isnt_a_push_denial
       test_hooks_push.AllowListTest.test_substitution_reason_names_the_target
       test_hooks_push.FailClosedTest.test_hook_runs_no_git
       test_hooks_push.NoBaseBranchTest.test_allowed_push_needs_the_base_branch_set
       test_hooks_push.NoBaseBranchTest.test_hook_runs_no_git
    ## caller: config-file rule (no git) allows for IMPL only: exit 0; 3 of 12 tests failed under the mutation (caught)
       test_hooks_gitconfig.ConfigBashTest.test_denied_with_the_rule_and_the_allowed_form
       test_hooks_gitconfig.ConfigBashTest.test_each_rule_is_named
       test_hooks_gitconfig.FailClosedConfigTest.test_hook_runs_no_subprocess
    ## caller: evidence rule allows for IMPL only: exit 0; 2 of 12 tests failed under the mutation (caught)
       test_hooks_evidence.EvidenceHookTest.test_shell_write_from_inside_updates_dir_denied
       test_hooks_evidence.EvidenceHookTest.test_shell_writes_denied
    allow 'git push origin main' (_refspec_violation: ref == "main" -> None): caught by
       test_hooks_push.AllowListTest.test_denied_pushes_show_the_allowed_form, FailClosedTest.test_hook_runs_no_git
  - Timings (4 files, same machine, back to back, loaded): base 27.4s/27.9s -> 16.3s/18.1s (about 10s saved).
    tests/timings.py full run (load ~6): hooks_gitconfig 8.66, hooks_push 7.53, hooks_evidence 1.23,
    hooks 0.64 = 18.0s vs baseline timings.txt 25.6s. Subprocesses in the four files: 9970 -> 5707.
    Expected 20s (7 fresh mocks + 3 fixtures + 10 callers); fixtures gave about 3s, callers about 7s,
    fresh mocks 0 (held back, above).
  - Isolation: push, gitconfig, evidence, hooks each pass alone and in reverse method order; sampled ids
    FailClosedTest.test_hook_runs_no_git, ConfigBashTest.test_allowed, test_shell_writes_denied pass alone.
    No temp dirs left after the four files run (TMPDIR check: 0 left).
  - git diff base -- plugins/ yanf.toml: empty.
- Open: fresh_raise for FailClosedConfigTest (needs a ledger change or owner call).
- yanf check --task T-026: first run failed on test_helpers_templates.PrdCopyTest.test_copy_answers_like_a_fresh_build
  (T-025's file, not in scope: approved_at differs by one second across a clock tick, a flaky comparison);
  the rerun passed (112.7s under load). Worth a look by T-025's owner.

## 2026-12-03 (harness finding: evidence caller coverage)
- Did: b9d2d4d. test_hooks_evidence runs every assertBash case as both callers again (main_caller_only
  removed, its two caller-drop lines removed); added an allowed read after a cd
  (`cd <updates>/T-001 && cat check.json`) so a deny-only-for-subagents mutation on the cd path has a case.
- Rechecked push and config per path: every row of ALLOWED, DENIED_PUSH, DENIED_FALLBACK, DENIED_CONFIG,
  DENIED_FILES, DENIED_NOT_BUILTIN and DENIED_FILES_NO_GIT still runs as both callers, with
  decide()'s reason check, in the patched pass of test_hook_runs_no_git / test_hook_runs_no_subprocess.
  The hooks.txt comment and the AGREE comments now say so.
- Per-path caller mutations (suite_ledger.py mutate, clone of b9d2d4d), all caught:
    ## caller: fallback path allows IMPL: exit 0; 5 of 34 tests failed under the mutation (caught)
       test_hooks_push.AllowListTest.test_fallback_denies_and_says_how_to_get_around_it
       test_hooks_push.AllowListTest.test_fallback_reason_quotes_what_looks_like_a_push
       test_hooks_push.AllowListTest.test_git_as_an_argument_isnt_a_push_denial
       test_hooks_push.FailClosedTest.test_hook_runs_no_git
       test_hooks_push.NoBaseBranchTest.test_hook_runs_no_git
    ## caller: allowed pipe into a filter denied for IMPL only: exit 0; 2 of 34 tests failed under the mutation (caught)
       test_hooks_push.FailClosedTest.test_hook_runs_no_git
       test_hooks_push.NoBaseBranchTest.test_hook_runs_no_git
    ## caller: substitution path allows IMPL: exit 0; 4 of 34 tests failed under the mutation (caught)
       test_hooks_push.AllowListTest.test_denied_pushes_show_the_allowed_form
       test_hooks_push.AllowListTest.test_substitution_reason_names_the_target
       test_hooks_push.FailClosedTest.test_hook_runs_no_git
       test_hooks_push.NoBaseBranchTest.test_hook_runs_no_git
    ## caller: git config write path allows IMPL: exit 0; 4 of 12 tests failed under the mutation (caught)
       test_hooks_gitconfig.ConfigBashTest.test_each_rule_is_named
       test_hooks_gitconfig.ConfigBashTest.test_git_as_an_argument_denies_only_a_protected_key
       test_hooks_gitconfig.ConfigBashTest.test_reads_and_removals_are_named_in_the_write_reason
       test_hooks_gitconfig.FailClosedConfigTest.test_hook_runs_no_subprocess
    ## caller: unknown global option path allows IMPL: exit 0; 2 of 12 tests failed under the mutation (caught)
       test_hooks_gitconfig.ConfigBashTest.test_each_rule_is_named
       test_hooks_gitconfig.FailClosedConfigTest.test_hook_runs_no_subprocess
    ## caller: allowed `git config list` denied for IMPL only: exit 0; 1 of 12 tests failed under the mutation (caught)
       test_hooks_gitconfig.FailClosedConfigTest.test_hook_runs_no_subprocess
    ## caller: config-file glob path (no git) allows IMPL: exit 0; 1 of 12 tests failed under the mutation (caught)
       test_hooks_gitconfig.FailClosedConfigTest.test_hook_runs_no_subprocess
    ## caller: evidence non-redirect paths (sed -i, perl -i, python -c) allow IMPL: exit 0; 1 of 12 tests failed under the mutation (caught)
       test_hooks_evidence.EvidenceHookTest.test_shell_writes_denied
    ## caller: evidence `>>` path allows IMPL: exit 0; 1 of 12 tests failed under the mutation (caught)
       test_hooks_evidence.EvidenceHookTest.test_shell_writes_denied
    ## caller: evidence non-redirect read (python3 -c) denied for IMPL only: exit 0; 1 of 12 tests failed under the mutation (caught)
       test_hooks_evidence.EvidenceHookTest.test_shell_reads_allowed
    ## caller: evidence non-redirect read (sed -i on a report) denied for IMPL only: exit 0; 1 of 12 tests failed under the mutation (caught)
       test_hooks_evidence.EvidenceHookTest.test_shell_reads_allowed
    ## caller: evidence `cd` path allows IMPL: exit 0; 1 of 12 tests failed under the mutation (caught)
       test_hooks_evidence.EvidenceHookTest.test_shell_writes_denied
    ## caller: evidence `cd` path denied for IMPL only: exit 0; 1 of 12 tests failed under the mutation (caught)
       test_hooks_evidence.EvidenceHookTest.test_shell_reads_allowed
    caller: option path (`--tags`) allows IMPL: caught by FailClosedTest/NoBaseBranchTest.test_hook_runs_no_git
    (A first try keyed on a `--force` reason was a no-op: no push-table case gives that reason.)
- Proofs: ledger check 0 findings; coverage compare lost 0 (8682 -> 8689); yanf check --task T-026 PASS (77.0s).
