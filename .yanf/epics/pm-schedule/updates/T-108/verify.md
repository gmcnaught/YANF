---
task: T-108
result: PASS
created: 2026-12-09T13:44:34Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/pm-schedule/updates/T-108/check.json
checks_passed: true
unchecked: false
commit: d03d4ed33f432a20d83d413ad0e632847af74f97e49304af4404772278835504
---

# Verify T-108: PASS

## Summary
QA+review at d03d4ed. All 8 amended criteria proven: account_id marker cases with a person's token (id must match) and the workflow's installation token (bot id, github.com, gh's token == GITHUB_TOKEN); 8 bad values exit 2 config with no gh call, Config.load and hook denial unchanged; unset unchanged; GHE --hostname; fresh-checkout sync creates nothing; sk-ant- refused/redacted, prose untouched (existing _ANTHROPIC_KEY). hostcli.py and all contract tests unchanged (diff is 4 in-scope files). yanf check PASS 82.2s/120s, clean tree, no new subprocess allowance. Both harness rounds' [high] findings closed with tests that failed before the fix.

## Findings
- [low] plugins/yanf/lib/yanf/trackers/github.py:190 — a workflow step that sets GITHUB_TOKEN to another App's token is accepted as github-actions[bot]. Needs a deliberate, person-reviewed workflow edit; acceptable under the owner's criterion (agent error, not bypass). T-107's workflow test should pin GITHUB_TOKEN to secrets.GITHUB_TOKEN
- [low] plugins/yanf/lib/yanf/trackers/github.py:732 — once yanf.toml sets account_id = 41898282, a hand-run PM pass (report post, keyed tracker comment) exits 2 config; the epic's owner decision 1 expected a second comment instead. Matches the amended task; T-111's docs/pm-schedule.md must say so
- [low] docs/cli.md:420,569 and docs/design.md — still say an installation token isn't supported; out of scope, owned by T-111
- [low] .yanf/epics/pm-schedule/epic.md interface row and AC1 wording were amended to match the code; the epic's Technical note 'not a default in code' now has GITHUB_ACTIONS_BOT_ID as a constant (used only as an allowed value, not a default)

## Review Guide

- trackers/github.py _gh_uses_the_workflow_token: the trust boundary for the bot id is environment-based (GITHUB_ACTIONS, GH_TOKEN/GITHUB_TOKEN equality). Decide whether that residual is acceptable before the scheduled workflow lands
- trackers/github.py _account_id: always one gh api user call; person's token must match account_id; installation 403 identified by status + GitHub's message text — a wording change on GitHub's side turns the scheduled pass into gh-failed (fails closed)
- Owner workflow: setting account_id in the committed yanf.toml blocks local hand runs of the PM pass; confirm that is the intended trade-off vs. the epic's decision 1
- tests/test_account_id.py: env isolation via mock.patch.dict so a CI runner's own GITHUB_TOKEN can't reach a case; worth a glance since CI runs in Actions
