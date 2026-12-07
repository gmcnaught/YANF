---
task: T-047
result: PASS
created: 2026-12-07T21:53:32Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/restack-native-merge/updates/T-047/check.json
checks_passed: true
unchecked: false
commit: 74818f64aed158bc1cd2f2a50b840d710d5778a9126e3d62e16efb2d2a20f857
---

# Verify T-047: PASS

## Summary
QA and review: prose-only change; every restack statement (sync preconditions, recorded sha before fetch, PASS-verify commit, strict clean worktree, put-back on failed reset, synced/synced_from/synced_to, statuses incl. done, merged-dependent path and bases, three-sha diverged message, exit codes) checked against forge/restack.py and lifecycle.verified_commit; the API merge deny forms and false-denial caveat match the regexes in hooks.py. The three R5 merge facts and the 2026-12-06/07 scratch-run evidence are stated; the design.md section 12 M3 row is untouched; the R6 sentence is present in R7 of the forge-open-fixes PRD in the control checkout (body only, frontmatter and criteria unchanged). Neither skill tells an agent to merge, push, run a native stack command or approve. Checks pass at 74818f6 (validate, components, tests, 99s of 120s). No QA suite; behavior criteria are prose, verified by reading.

## Findings
- [low] docs/cli.md:93 — the command-table row says 'On GitHub, ...' before both the sync and the merged-dependent path; in restack.py the merged-dependent path (_one, state merged) runs on any driver. Scope 'On GitHub' to the sync only.
- [low] plugins/yanf/skills/run/SKILL.md:65 — the needs-person bullet line runs past the wrap width of the surrounding text; rewrap.

## Review Guide

- docs/cli.md restack step 5 and design.md section 7 'Not known' paragraph: the docs state that restack running before GitHub's async restack lands takes the merge/push/retarget path and that GitHub's follow-up behavior is unobserved; decide whether the conductor should wait or warn instead of only documenting it.
- plugins/yanf/skills/run/SKILL.md merge-rule paragraph: tells the conductor never to put merge command or endpoint text in any command; confirm that is the intended trade-off versus the accepted false denials described in design.md section 8.
- .yanf/prds/forge-open-fixes.md R7: the R6 sentence lives only as an uncommitted edit in the control checkout; make sure the next state commit carries it.
