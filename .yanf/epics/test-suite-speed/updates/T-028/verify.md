---
task: T-028
result: PASS
created: 2026-12-03T19:50:48Z
reviewer: Claude
check_evidence: .yanf/epics/test-suite-speed/updates/T-028/check.json
checks_passed: true
unchecked: false
commit: c7c4c14c92f6099fa40469c6cc28200216f1cdc0ced2cef8ca5c56037fee4563
---

# Verify T-028: PASS

## Summary
All 8 acceptance criteria hold. I reproduced: ledger check 0 findings (639 vs 576 ids); coverage on Python 3.13 in standalone clones lost 0 against the baseline (8682 to 8689) and 0 against base fafb27c (8689 = 8689); the full suite passed serially; with a private TMPDIR no temp dirs were left. Both files pass alone, in reverse method order and for each of 57 ids alone. The no-git classes are unchanged and unmapped. The diff touches only the 3 files in scope, and plugins/ and yanf.toml are unchanged. My own mutations were caught by the merged subTests (ls-remote two lines, untracked-is-dirty). Idle time for the two files went from 17.6s to about 7s, measured under load.

## Findings
- [low] R11: the owner ruled 'R11 hooks only' (PRD amended in 46faaa5), so test_git_failures_are_git and test_ls_remote_failures_refuse are in scope. My view: under R11's original wording, refusing when git fails is fail-closed behaviour, so it is the ruling, not the original text, that permits these merges.
- [low] tests/test_verify_binding.py test_dirty_worktree_refuses, test_bad_or_missing_branch_is_no_branch; tests/test_inpr_binding.py test_ls_remote_failures_refuse: subTests share state. A regression in an early subTest leaves a report, branch or status behind, so later subTests fail noisily. None passes wrongly, because the parent test still fails.
- [low] tests/test_verify_binding.py:45, tests/test_inpr_binding.py:36: CachedFixtureTest, _BUILDING and build_class_fixture are duplicated in both files. Move them to helpers.py in a later task (helpers.py is out of this task's scope).
- [low] tests/coverage_diff.py (not changed here): a capture's result depends on the environment. In a linked worktree or a non-git export it loses config.py main_worktree/Config.__init__ items, and in a non-git export test_hostcli.test_runs_in_cwd fails. Captures in standalone clones match. Note this for later proofs.

## Review Guide

- .yanf/prds/test-suite-speed.md R11: an agent commit (46faaa5) amended it after approval, citing your chat ruling 'R11 hooks only'. Confirm the wording is what you meant.
- tests/test_verify_binding.py test_git_failures_are_git and tests/test_inpr_binding.py test_ls_remote_failures_refuse: git-failure refusals of the verify gate are now subTests. Check that each subTest still asserts its code and that nothing was written.
- tests/test_*_binding.py CachedFixtureTest: the build sets class attributes (wt_rel, checked) as the first test. Each test works on a copy repointed by use_template. Check that this pattern is acceptable as the shared-fixture idiom.
