---
task: T-024
result: PASS
created: 2026-12-03T18:36:03Z
reviewer: Claude
check_evidence: .yanf/epics/test-suite-speed/updates/T-024/check.json
checks_passed: true
unchecked: false
commit: dd6d54791664dd09ac8d0eead84416c56c3a84dc253821ecca9fa10bef7f76bf
---

# Verify T-024: PASS

## Summary
Re-review of 49221c4..dd6d547. All five earlier evasions are now caught: the silent caller drop for gate approve and subagent stop, the cross-id R11 fail-closed table row, the dead-code assert, the no-git tests mapped away and the single-caller push decide(). The unchanged tree gives 0 findings in an idle run and in a run alongside 8 other checks. A mapping chain is caught (rule 1); a [*] caller-drop on agent-labelled cases is refused. Unit tests pass on 3.11 and 3.13 in 0.14s. Two narrow residual holes remain; neither drops a case unseen.

## Findings
- [medium] tests/suite_ledger.py:39,219 ORDERING records the measured side as <n> for every type, which hides measured collections. Evasion n1: inserting 'refs = {}' before test_hostcli.py:400 assertLessEqual(set(refs), {...}) gives 0 findings (the ledger before this change recorded set(refs)). Apply <n> only to int/float measured values and keep sets and lists literal
- [low] tests/suite_ledger.py:46 KEPT matches by class name, so tests NoBaseBranchTest inherits from FailClosedTest (test_evidence_rules_still_apply, test_push_check_error_denies_git_commands_only) aren't kept. Evasion n3: merging both into one new test with id-level lines gives 0 findings. The behaviour is preserved, but R11 says those tests stay un-merged
- [low] tests/suite_ledger.py:677 the caller named in a caller-drop comment (Line.agent) is never checked against the caller the line actually drops. n2 named senior-product-manager while implementer was dropped; it was refused only for a different reason

## Review Guide

- tests/suite_ledger.py: rule 2 candidates() and the caller check (962-995), live_asserts/rule 3 (1002-1030), ORDERING/<n> (39, 219), table_tests (126)
