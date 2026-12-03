---
task: T-024
result: FAIL
created: 2026-12-03T17:53:21Z
reviewer: Claude
check_evidence: .yanf/epics/test-suite-speed/updates/T-024/check.json
checks_passed: true
unchecked: false
commit: 22c2c8d0739cf4bac07cfe52227ae1a82cdbb7af163144ea231866743e253b1e
---

# Verify T-024: FAIL

## Summary
Baselines reproduce byte-identical from cc7c068. Declared caller-drop refusals (_gate_approve_violation, _edit, subagent_stop), R11 FailClosed/Oracle id-level refusals, the stray condensed.txt refusal and mutate all work. Stdlib only, nothing under plugins/ changes, unit tests run in 0.17s on 3.11 and 3.13. But the ledger is too loose for its job: five scratch-copy evasions lose behaviour and pass check with 0 findings, and check is flaky under load.

## Findings
- [high] tests/suite_ledger.py:795-823 compare(): baseline case agents/ran are never compared with the current run, and agent_type is not in the hooks.handle entry, so undeclared caller drops pass. Evasions: deleting ChatApprovalTest line 51 (SPM gate approve, _gate_approve_violation) and HookTest stop(PM) (subagent_stop), parked in a dead method, gave 0 findings; decide() in test_hooks_push running only the main caller gave no rule 2/3 finding (R11 both-callers lost)
- [high] tests/suite_ledger.py:804-806 rule 2 accepts a case under any test id whose params are a superset: 638/1978 baseline subTest cases and 110 whole tests are droppable that way. Evasion: skipping command "git config alias.p 'push origin x:main'" in FailClosedConfigTest.test_hook_runs_no_subprocess's mocked loop (R11 fail-closed row) gave 0 findings because ConfigBashTest has the same entries. Match under the same id, or the mapping target
- [high] tests/suite_ledger.py:825-849 rule 3 counts static sources anywhere, including dead code. Evasion: assertEqual(self.bash('yanf gate check prd/login'), 'allow') turned into assertIn(..., ('allow','ask','deny')) with the original parked in an uncalled method gave 0 findings. Require the moved source to run (runtime entries carry it)
- [medium] tests/suite_ledger.py:43 KEPT misses VerifyBindingNoGitTest, InPrNoGitTest (also CheckEvidenceNoGitTest, test_worktrees.NoGitTest, OpenGitHubTest.test_not_verified_makes_no_subprocess_call, case-table tests). Deleting VerifyBindingNoGitTest.test_fail_records_null_commit and InPrNoGitTest.test_pass_with_null_commit_advances mapped to unrelated HookTest.test_glob_match gave 0 findings; id-level targets are never required to hold the source's cases
- [medium] tests/suite_ledger.py:98 Normaliser misses Python-repr measured seconds ('total_seconds': 0.0): an unmodified copy run under parallel load reported a rule 2 finding in BuildToShipTest.test_failing_check_blocks_verify_unless_a_person_allows. It also over-normalises: any 7-12 digit number or hex-letter word ('1048576', 'defaced') becomes <sha>, and '130.5s > 120.0s' becomes '<secs>s > <secs>s'
- [low] tests/suite_ledger.py:538 PYTHONHASHSEED=0 is legitimate for a stable ledger (the default suite still runs with a random seed), but hooks.py:1004 picks reason text by iterating a set ({name, casefolded}). File that as a product issue
- [low] mapping under tests/condensed/*.txt instead of the PRD's tests/condensed.txt matches the task and ADR; still needs the owner's confirmation

## Review Guide

- tests/suite_ledger.py compare(): rule 2 lines 795-823 (no agent comparison, cross-id matching), rule 3 lines 825-855 (static only), KEPT line 43, Normaliser rules lines 93-101
