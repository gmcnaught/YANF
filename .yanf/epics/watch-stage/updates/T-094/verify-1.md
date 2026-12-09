---
task: T-094
result: PASS
created: 2026-12-09T13:20:27Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/watch-stage/updates/T-094/check.json
checks_passed: true
unchecked: false
commit: 3ba4d443eef080473beb8f0a12f0e4d9a56fa9b1cb959a1bcf83e8d11c13ee96
---

# Verify T-094: PASS

## Summary
All 7 criteria met. Skill: digest --main, CI-failing line first in AT RISK only for source github + ci failure, no check name/URL, three contradicting rules corrected, warning note covers both warnings; no frontmatter or agent change. cli.md/design.md claims checked against T-090 code (keys, codes, warning text, MAIN render, post refusing --main live: exit 2 usage) and tests/test_main_health.py + test_commit_ci.py (36 pass). No doc names in-watch/yanf watch/watch-failed/watch-timeout as built or M4 outside the Not-built notice. plugin validate passes; yanf check ok at HEAD 3ba4d44. No qa suite configured (readiness note).

## Findings
- [low] plugins/yanf-sdlc/skills/pm-pass/SKILL.md:162 — 'at least <n>' when checks has 20 entries or truncated is true goes beyond the task's '<n> failing check(s)'. It never understates, but with exactly 20 failures it prints 'at least 20'. Keep it, or confirm the wording with the owner
- [low] docs/habits.md:17 — still says 'A watch stage monitors after merge and opens a fix task'. Outside this task's scope; needs a follow-up intake item
- [low] docs/design.md:966 — the §9.1 example digest still shows 'main CI red since 02:14 (flaky e2e test login.spec …)', which names a check. The built skill forbids that; correct it in a follow-up
- [low] docs/design.md:1001-1040 — the old §9.2 design is kept in present tense under a 'Not built' notice. It meets the criterion, but deleting it would remove any chance of misreading it

## Review Guide

- plugins/yanf-sdlc/skills/pm-pass/SKILL.md:159-180: the public-digest boundary. Check that the CI-failing line copies only branch, sha[:12] and a count, never host text, and decide whether 'at least <n>' is acceptable
- docs/design.md §9.2 (979-1040): decide whether to keep the earlier watch design as a marked record or delete it; the 'Accepted limits' paragraph is the product decision to confirm
- docs/cli.md 'The base branch's CI (--main)': the doc of T-090's behaviour. If #170 changes in review (codes, the 20/100 caps, the truncated rule), this section has to follow
- Follow-ups not in scope: docs/habits.md:17 and the design.md:966 example still describe the dropped watch behaviour
