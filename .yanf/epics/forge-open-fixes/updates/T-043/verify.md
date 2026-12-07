---
task: T-043
result: PASS
created: 2026-12-07T04:36:25Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/forge-open-fixes/updates/T-043/check.json
checks_passed: true
unchecked: false
commit: a48fda4da156c4b21bf0e10a1a59cd632653bc097ea8a7804c254584d73edad4
---

# Verify T-043: PASS

## Summary
Prose matches the merged code at 4d6ee87: every gh stack argv (view --json, init --base, add, submit --auto --open), gh pr create/edit forms, working directories, exit 2/8/9 handling, the remote-ref and local-ref guards, the base check, the native rerun, open.json keys {code,message,at,branch,commit}, NOTE_CODES, the open-failed inbox item and the next hold, and chained restack on GitHub vs needs-person on GitLab. All six acceptance criteria met: no remaining sentence says YANF runs no force-with-lease push, calls gh stack submit non-rewriting without the qualification, or says native restack on GitHub is needs-person; M3 PRD frontmatter unchanged (hunks start at line 83), three R12 corrections present verbatim, dated Corrections line cites prd/forge-open-fixes; validate and components pass; check PASS at head a48fda4 (92.77s/120s). Findings are wording precision only, none a command or flag mismatch.

## Findings
- [low] docs/design.md:517 — 'so that push changes nothing' is unqualified here, in plugins/yanf/skills/run/SKILL.md:79-81 and the M3 PRD:99-101: a commit made after the local-tip check (open.py:195), or a merged branch still in the stack record (open.py:671 skips merged entries), would be pushed by submit and only caught afterwards (open.py:247-253). Fix: 'has nothing to change unless a local tip moved; any change is caught as needs-person'. The PRD wording is what R12 dictated.
- [low] plugins/yanf-sdlc/skills/open-pr/SKILL.md:18-20 — 'You never ... call gh stack. The hooks deny merges and force pushes.' can be read as the hooks blocking gh stack; hooks.py:75 denies only the pull request merge commands and the push rules deny non-allowlisted pushes. Fix: say gh stack submit is not hook-denied; the instruction is what stops it.
- [low] docs/design.md:558-561 — 'reads the base of every pull request in the stack' (code: in-pr ancestors' and the task's own, open.py:386) and exit 9 'falls back to a chained gh pr create' (only when submit opened none, open.py:271-276). cli.md states both precisely; align the summary.
- [low] docs/cli.md:203-204 — 'lists the held tasks and its next is yanf inbox': held refs appear only in the human render (cli.py:245-258), not in --json data, and next is ['yanf inbox'] only with --stage unset or ship (cli.py:244).
- [low] plugins/yanf-sdlc/skills/open-pr/SKILL.md:32-33,47 — push-rejected listed as an open failure; only restack.py:214 raises it (it is in NOTE_CODES, so harmless). Pre-existing in cli.md:545.
- [low] docs/design.md:573-576, docs/cli.md:381-384 — the README rerere claim (from PRD R11) and the --auto/--open draft behaviour come from gh-stack help/README, not observation; the v0.3.0 attribution covers only some statements. docs/cli.md:433-437 and design.md:581-583 'not yet run against GitHub' is now stale: the add + submit --auto --open path ran once against a scratch repo; init and exit 9 remain unexercised.
- [low] .yanf/prds/m3-trackers-forges.md:215-218 — the dated correction is in a Corrections section before Open Questions, not at the end of the body as the description says; the acceptance criterion only requires a dated line citing prd/forge-open-fixes, and yanf validate forbids text after 'None.', so this meets it.

## Review Guide

- docs/design.md §7 'The one push YANF doesn't make itself' and plugins/yanf/skills/run/SKILL.md 'Push reach': this is the declared exception to 'YANF's own pushes are never forced'; judge whether detect-after (remote-ref comparison) rather than prevent is acceptable, and whether 'changes nothing' should be softened.
- .yanf/prds/m3-trackers-forges.md: the edits are not on the task branch; read commits 263becc and a28caeb in the control checkout. An approved PRD's body was changed under its existing approval (frontmatter untouched); confirm that is acceptable and the Corrections section placement.
- plugins/yanf-sdlc/skills/open-pr/SKILL.md step 3: after an open-failed note the agent must wait for the person before rerunning; nothing in the hooks blocks an agent running gh stack directly, only the instruction and allowed-tools Bash(yanf *).
- docs/cli.md 'What isn't proven' and design.md 'Evidence so far': update after the scratch-repo run (add + submit worked; init and exit 9 not yet run on GitHub).
