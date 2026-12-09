---
task: T-063
result: PASS
created: 2026-12-09T18:34:58Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/pm-proposals/updates/T-063/check.json
checks_passed: true
unchecked: false
commit: eae0a766dcd5019b5c3a631914db1a00f968e665cf27e63d3d8579d8aab8d260
---

# Verify T-063: PASS

## Summary
All 9 acceptance criteria are met. Evidence: tests/test_proposal_schema.py (27 tests, rerun OK), test_task_contract_m3 (11 tests OK) and yanf check, which passed at eae0a76 in 86 s against a 120 s budget. The diff stays within the task's scope. lifecycle.py, gates.py and risk.py are unchanged, and the only gate change adds proposal to GATED, which tightens it. Each finding is either outside this task's scope or a risk the owner accepted when T-064 was discarded.

## Findings
- [medium] plugins/yanf/lib/yanf/hooks.py:47 and validate.py:100 - APPROVAL_LINE covers only approved_* fields and a PRD's approved status. An agent can Edit or Write a proposal to accepted, with any decided_by, and validate accepts it. Only the yanf advance refusal blocks this. The owner accepted this risk when T-064 was discarded on 2026-12-08, because a person reviews every PR. This is not a loosening by T-063.
- [medium] .yanf/epics/pm-proposals/epic.md:41 and :162 - T-066 plan approval stays held until T-064 is installed, and T-064 is now discarded. The owner must decide again before T-066's plan can be approved.
- [low] plugins/yanf/lib/yanf/lifecycle.py:42 - for a proposal, the gated refusal message points the agent at the PRD gate command, which refuses proposals with no-gate (gates.py). Fix it in T-066, because this task's scope excludes lifecycle.py.
- [low] tests/test_proposal_schema.py:221 - NoProposalsDirTest compares no directory against an empty directory under the new code, not against the output before the change. AC8 depends on cmd_status's fixed list of types (cli.py:231) and on the existing suite still passing.

## Review Guide

- plugins/yanf/lib/yanf/schemas.py GATED: proposal accepted/rejected are both gated, so yanf advance can never decide a proposal. tests/test_proposal_schema.py:75 asserts that every reachable status is gated.
- Proposal files and hooks: no hook protects .yanf/proposals/ because T-064 was discarded. A hand-edited status: accepted with a decided_by passes validate. Reviewers of later PRs should check proposal file diffs by eye.
- plugins/yanf/lib/yanf/artifacts.py:147: Repo.scan now loads .yanf/proposals/P-*.md for every command. One proposal file with frontmatter that will not parse stops all commands, the same as for other types. The epic ADR handles this for T-065.
- epic.md:162: before T-066 is planned, decide what replaces the 'approve after T-064 is installed' condition.
