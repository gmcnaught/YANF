---
task: T-009
result: PASS
created: 2026-12-03T01:02:53Z
reviewer: Claude
check_evidence: .yanf/epics/m3-trackers-forges/updates/T-009/check.json
checks_passed: true
unchecked: false
---

# Verify T-009: PASS

## Summary
Round 2. Both round-1 fixes are made and accurate against forge/open.py and forge/restack.py: restack pushes merge commits to dependents' branches, retargets their PRs and moves the parent to done (restack.py:85-88,196-204); forge open with native stacking pushes in-pr ancestors via hostcli.push (open.py:111,230-247), then gh stack submit can push inside gh, detected only afterwards as needs-person (open.py:113-122). The 'every push goes through hostcli's guard' claim is gone; 'never forced, never the base branch' holds for YANF's own pushes (hostcli.push_refusal, protected_branches). open-pr now says 'you don't, and must not'. Harness checklist: no hook, deny rule, gate, risk or permission file changed; open-pr's allowed-tools narrowed to Bash(yanf *); the run skill's gates list keeps every rule and adds no-rebase/force-push/native-stack. Neither skill runs a needs-person, gate or risk command itself. All 7 ACs met; check.json is a fresh PASS (01:01:35, after 9edd16f; worktree clean) and components is all ok. The widened push reach is declared, rated high and the plan owner-approved.

## Findings
- [info] plugins/yanf/skills/run/SKILL.md §2 Push reach: the conductor now runs yanf forge restack (pushes to other tasks' branches, moves tasks to done) without a prompt under Bash(yanf *). This loosens what runs unprompted; it is declared in risk_why, rated high and the plan was approved by the owner in chat, so the owner confirms it again at merge.
- [low] plugins/yanf-sdlc/skills/open-pr/SKILL.md:14,17: line 14 runs past the wrap width, and 'You don't push or call gh / glab yourself: you don't, and must not.' repeats itself; 'You must not push or call gh / glab yourself.' says it once.
- [low] plugins/yanf/skills/run/SKILL.md §6 Jira steps describe T-005's unbuilt contract (sync with jira returns not-implemented today); re-check field names when T-005 lands.
- [low] no test pins either skill's allowed-tools (tests/ is out of scope; follow-up, e.g. T-010).
- [low] inbox.py review-pr action still says 'then yanf advance T done', contradicting open-pr (out of scope; follow-up).

## Review Guide

- plugins/yanf/skills/run/SKILL.md §2 Push reach: this is the new unprompted reach; confirm you accept restack pushing to dependents' branches and moving tasks to done, and that the gh stack submit detect-after backstop is acceptable for native stacking.
- plugins/yanf/lib/yanf/forge/open.py:110-125: under native stacking, gh stack submit runs outside hostcli.push; only a before/after ls-remote comparison catches what it moved. Judge whether native stacking should stay on for agent-run opens.
- plugins/yanf/skills/run/SKILL.md §6: Jira operations go through the Atlassian MCP connector, which no YANF hook sees; check against T-005's contract when it lands.
- plugins/yanf-sdlc/skills/open-pr/SKILL.md error table: codes match forge/open.py today; a new code falls into 'anything else' (stop and show).
