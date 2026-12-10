---
task: T-107
result: PASS
created: 2026-12-10T02:56:31Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/pm-schedule/updates/T-107/check.json
checks_passed: true
unchecked: false
commit: 6c96bcdef2f7cef9884d1b62a6118cf49c99a6e298add2ee6313c824e8a3d41e
---

# Verify T-107: PASS

## Summary
QA + review of 6c96bcd against the ACs as amended by the owner's split decision. Proven by tests/check: triggers, gates, per-job permissions, SHA pins, one secret only in pass's environment, release clone + PATH + commit pin, checkout token removal (scratch run; script unchanged since 42e285a), exact allowlist with no posting command, deny set, scheduled prompt word for word, failing-copy checks (Bash(git, pull_request, contents: write, secret without environment, issues: write on pass, anthropics/ in post), the manifest validator and both upload guards run from the parsed workflow on fixtures, GITHUB_TOKEN pinned to github.token. actionlint 0 findings (re-run here). Item 8 findings with file:line are in the log. yanf check PASS at head, clean, no allowance entry. Only the canary and first real runs can prove: plugins and YANF's hook load from the local marketplace, yanf on PATH in the action, dontAsk + deny rules behave as documented, the /proc rule, the env scrub, the redirect check, preflight ok with issues: read, the schedule run reading the environment secret, /usr/bin/python3 and jq on the image, and pass->post end to end (needs T-111's manifest-writing skill). The canary prompt is not the task's text: it was changed by the harness findings and owner decision item 4, and the test pins the new text. The lows don't block: each needs an unobserved bypass of Claude Code's redirect check, which canary probe 17 tests before the schedule is turned on.

## Findings
- [low] .github/workflows/pm-pass.yml:338 — 'Check every file' builds ENGINE from RUNNER_TEMP, which its env: doesn't pin, so a $GITHUB_ENV line could choose the import path. Exploiting it also needs a planted yanf-release/…/hostcli.py, which 'Only plain files' refuses (subdirectory). Fix: RUNNER_TEMP: ${{ runner.temp }} in that step's env, plus a test.
- [low] tests/test_pm_workflow.py:427 — pass_problems skips Python steps in the check for programs started by bare name. The guards start no process today, which a separate check pins for the body check only. Fix: apply the bare-name check, or a no-subprocess check, to both guards.
- [low] .github/workflows/pm-pass.yml:94,120,412 — the post steps of setup-python, claude-code-action and upload-artifact, and the runner's job-completion steps, run after the agent with any $GITHUB_ENV values applied. This file can't set env: for them, and they hold ACTIONS_RUNTIME_TOKEN. No cache is used today. This is owner residual 1.
- [low] .github/workflows/pm-pass.yml:183 — the canary prompt departs from the task's word-for-word text (17 probes, not 5), by the harness findings and owner decision item 4. The test pins the new text. The epic's canary section and T-111's docs still describe the old probes and need the 17-row table from progress.md.
- [low] .github/workflows/pm-pass.yml:126 — plugin_marketplaces is the release tag's local clone, a third form the AC didn't name (it named a URL at a tag, or main with a comment). Item 8 finding C shows the action takes no ref on a URL. The clone is held to YANF_RELEASE_SHA. A release PR has to move the tag and SHA by hand in both jobs; nothing checks them against the plugin version.

## Review Guide

- Residuals for the merge decision, in plain words: (1) An allowed command that wrote into $GITHUB_ENV could set variables for every later step of the pass job, including the post steps of the actions, which hold the artifact token. Only Claude Code's documented redirect check stops this, and nobody has observed it working; canary probe 17 tests it. (2) The subscription token can be read through /proc of the claude process, because Bash has no PID namespace here. Only the Read(//proc/**) rule stands in the way; probes 14 and 16 show whether it holds. (3) The two upload guards first run on the first real pass, because the canary skips them. (4) A token the agent can read could be written out encoded or split, which check_body can't catch. For GH_TOKEN the job's read-only permissions limit the damage; for the subscription token only the env scrub does (probe 10).
- Owner steps after merge, in order: create the yanf-unattended environment with deployment branches set to main only; add CLAUDE_CODE_OAUTH_TOKEN as an environment secret, not a repository secret; dispatch pm-pass with canary=true and check the 17 'Canary report' lines against the wanted table in progress.md. If probe 14, 16 or 17 ran, or probe 10 exited 2, leave the schedule off and fix the workflow in a new PR. Set the repository variable YANF_PM_SCHEDULE=on only after T-111 has merged, a release has been cut, and YANF_RELEASE_TAG/YANF_RELEASE_SHA have been moved to it. Until then a scheduled pass writes no manifest and posts nothing. The first scheduled run is what shows that a schedule run can read the environment's secret.
- .github/workflows/pm-pass.yml:146-170: the deny list covers only the read-only commands the docs name. sort, sed, ps and file are known members that aren't denied (file on purpose, for probe 16). Decide whether that gap is acceptable, given that the pass job's token only reads.
- .github/workflows/pm-pass.yml:480-604 (post job): it validates the whole manifest before posting anything. After validation each command is still attempted, so one failed comment doesn't stop the digest. Check that this partial-post behavior is what you want.
