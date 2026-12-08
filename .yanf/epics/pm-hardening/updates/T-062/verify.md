---
task: T-062
result: PASS
created: 2026-12-08T15:47:56Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/pm-hardening/updates/T-062/check.json
checks_passed: true
unchecked: false
commit: eb2a826a8a4e35dfbfba613e4abd9fc51a8c3ea9f87a16134ef41680372ef74e
---

# Verify T-062: PASS

## Summary
QA then review. No qa suite is configured, and running a PM pass against this public repository is out of bounds, so the instructions are judged by reading them against the engine on main. All seven criteria are met. docs/cli.md names every format in hostcli._STRICT, in words, in both sections. The skill and charter carry each R6 item, and the skill has no allowed-tools line. moved_summary fields, the three MOVED line forms (null from included), the --body-file location rule and its exit 2 usage, the 1 MiB refusal message, verify-<n>.md numbering from 1, and the ignored-marker warning text all match report.py, cli.py, lifecycle.py and trackers/github.py. Re-running check_body: the skill and charter are not refused and have no warnings; docs/cli.md and docs/design.md are not refused (both were refused on main); their remaining warnings are the looser header and user:secret examples. claude plugin validate passes; yanf components passes; yanf check PASS 102.04s of 120 at eb2a826, worktree clean. The five harness-engineer findings are real and fixed in eb2a826. Design section 7 wording changed only; its meaning is unchanged and still matches hostcli.

## Findings
- [low] docs/design.md:465 — section 7 was edited although the task's technical note says to edit only 9.1. The change is wording only (prefixes and three example query strings replaced by words) and the meaning still matches hostcli. On main this line is refused by check_body. The note was there to avoid merge conflicts, and T-058/T-059 are already merged, so that reason no longer holds. Accept it, or ask for it to be split out.
- [low] plugins/yanf-sdlc/skills/pm-pass/SKILL.md:141 — the NEEDS YOU why-by-kind rule goes beyond R6's listed items. It only tightens. The kind names match all eight in inbox.PRIORITY. The charter's version (agents/pm-pass.md:45-47) leaves out the skill's 'and any kind not listed'. Add it so the two files agree.
- [low] plugins/yanf-sdlc/skills/pm-pass/SKILL.md:1 — the skill is 209 lines against the 150-line aim, and the progress log says 208. The departure is recorded and justified, because the brief goes to the agent word for word.

## Review Guide

- plugins/yanf-sdlc/skills/pm-pass/SKILL.md and agents/pm-pass.md: nothing but these instructions limits which temp file is named and what goes on standard input. Check that the no-redirect/no-pipe rule and the stop-after-a-usage-refusal rule hold up against a misdirected agent. The engine-side hook for this is filed as I-039.
- SKILL.md NEEDS YOU why rule: blocked, open-failed and restack-conflict reasons are reworded rather than copied. Decide whether this tightening belongs in this PR; it changes what the public digest shows for those items.
- Removing allowed-tools from the skill: the main conversation loses pre-approval for the five commands. The agent never had it (allowed-tools doesn't reach a subagent). Other skills still pre-approve every yanf command (epic notes, next slice).
- docs/design.md section 7 (line 465): wording-only edit outside 9.1. Read it against hostcli._STRICT and redact to confirm nothing was lost in turning the examples into words.
