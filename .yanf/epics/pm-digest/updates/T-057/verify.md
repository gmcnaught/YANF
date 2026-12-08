---
task: T-057
result: PASS
created: 2026-12-08T07:32:57Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/pm-digest/updates/T-057/check.json
checks_passed: true
unchecked: false
commit: 08e51c69672fab5c55870e5f48afac0d7db5893bfbe9de071c7accba22fd3e90
---

# Verify T-057: PASS

## Summary
One-line switch tracker = markdown -> github in yanf.toml; nothing else changed. Proven before merge: diff is the tracker line only; components (tracker github, all ok) and validate (146 valid) pass with --root at the worktree; check PASS 100.75s of 120s; T-051..T-056 branches are ancestors of main and status done in the control checkout. Not provable before merge by the task's wording: owner sees the sync list before the first sync (list today: epic/pm-digest, epic/m3-trackers-forges, T-005, T-057 = 4), and the owner's /yanf-sdlc:pm-pass check. Harness-engineer findings hold as facts and are consequences of the switch the owner approved, not defects in this diff; they belong in front of the owner before merge.

## Findings
- [low] lifecycle.py:435-439, plugins/yanf/skills/run/SKILL.md:111,213-214 - with tracker = github any /yanf:run syncs on its own (sync offered per unfinished artifact without tracker_ref; conductor runs script steps without stopping and syncs at end of run); the 'owner sees the list first' rule is instruction only. Harness engineer rated [high]; held as a consequence of the approved switch since yanf.toml-only scope cannot gate it. Fix outside this task: a gate or first-sync confirmation.
- [low] yanf tracker comment / yanf report post - now publish to public gmcnaught/YANF instead of under .yanf/; any agent with Bash can run them, no hook checks the caller, only the size and credential check guards the text. Harness engineer rated [high]; held as a consequence of the approved switch (hooks today also leave raw gh issue comment unguarded). Fix outside this task: the hardening task the owner was offered.
- [low] first sync creates the label set (yanf-ref, yanf:<status>, risk:*) and 4 issues: epic/m3-trackers-forges, T-005, epic/pm-digest, T-057 (unless done by then). Nothing new becomes public; .yanf/ is already committed. Rollback is the one line.
- [low] check.json - yanf check in the worktree resolves to the control checkout's yanf.toml (tracker markdown), so it did not load the github config; reviewer reran components and validate with --root <worktree>: both pass.

## Review Guide

- First-run order, from main after merge and before anyone starts /yanf:run: 1) yanf tracker preflight (warns the repo is public); 2) yanf next --stage sync --json, show the owner the list and count (expected 4: epic/pm-digest, epic/m3-trackers-forges, T-005, T-057); 3) yanf tracker sync; 4) /yanf-sdlc:pm-pass, then the same pass again the same day and git status.
- Consequence 1: after merge, any /yanf:run anyone starts will run yanf tracker sync by itself and create issues and labels on the public repo; the list-first rule is only an instruction. Do the first-run order before any /yanf:run, or merge only when ready to run it.
- Consequence 2: yanf tracker comment and yanf report post now write to the public gmcnaught/YANF; any agent with Bash can call them, no hook checks who calls, and only the size and credential check reviews the text. The offered hardening task is the fix.
- Rollback: set tracker back to markdown; issues already created stay on GitHub and need closing by hand; tracker_ref fields are ignored by the markdown tracker.
