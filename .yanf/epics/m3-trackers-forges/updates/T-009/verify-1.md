---
task: T-009
result: FAIL
created: 2026-12-03T00:57:31Z
reviewer: Claude
check_evidence: .yanf/epics/m3-trackers-forges/updates/T-009/check.json
checks_passed: true
unchecked: false
---

# Verify T-009: FAIL

## Summary
QA: all 7 criteria are met on inspection (frontmatter, prose and error codes checked against forge/open.py, forge/restack.py, inbox.py and cli.py). check.json is a fresh PASS and components is all ok. There is no qa suite (readiness). Review: FAIL on one medium. The push-reach disclosure in run/SKILL.md is the statement the owner relies on to accept the conductor's new push reach, and it misstates the native-stacking path. Restack pushing to dependents is approved in PRD item 5 and declared in the epic. It is a condition of merge, not a FAIL.

## Findings
- [medium] plugins/yanf/skills/run/SKILL.md:63-70: 'Every push goes through hostcli's guard' is false under native stacking. forge open also pushes each in-pr ancestor task's branch (forge/open.py:111, through hostcli.push), then runs gh stack submit, which can push from inside gh outside the guard. That push is detected afterwards by comparing remote refs (needs-person), not prevented. Fix: state both the ancestor pushes and the detect-after backstop, and drop the absolute claim.
- [high, condition of merge, not a fix] run/SKILL.md §2: under its existing Bash(yanf *) permission, the conductor now runs yanf forge restack without a prompt. That pushes merge commits to other tasks' branches, retargets their PRs and moves the parent to done. PRD m3 item 5 (approved by the owner) and the epic's declared permission change cover it, and T-008's guards bound it. The owner must confirm it explicitly at merge.
- [low] plugins/yanf-sdlc/skills/open-pr/SKILL.md:17: 'this skill can't' push or call gh. allowed-tools only pre-approves tools, so git push still works after a prompt. Reword it to 'doesn't, and must not'.
- [low] run/SKILL.md:168-183: the Jira MCP flow describes T-005's unbuilt contract (T-005 is blocked; trackers/jira.py is absent, so sync with jira exits 2 not-implemented). AC4 and PRD item 2 require it, so keep it, but re-check it when T-005 lands.
- [low] no test pins either skill's allowed-tools (tests/ is outside this task's scope; add a test in T-010 or a follow-up task).
- [low] inbox.py review-pr action still says 'then yanf advance T done', which contradicts open-pr's 'nobody needs to run yanf advance done by hand' (outside scope; follow-up).

## Review Guide

- run/SKILL.md §2 and the Push reach paragraph: this is the new reach that runs without a prompt (pushes to dependents' branches). Confirm that you accept it, and that the corrected disclosure matches forge/open.py and forge/restack.py.
- Risk: the diff arguably justifies impact=high under the §11.1 rule's reason ('changes what agents are allowed to do'). The owner may raise it with yanf risk set T-009 impact=high so that shipping needs their gate.
- run/SKILL.md §6 Jira steps: unreachable until T-005. They direct MCP writes to Jira that no hook sees, so check the field names against T-005's contract tests when it lands.
- open-pr/SKILL.md error table: the codes match forge/open.py today. A new code from forge open falls into 'anything else'.
