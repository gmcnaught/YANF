---
name: pm-schedule
title: "PM loop on a schedule: enforced command allowlist and an unattended daily digest"
prd: pm-schedule
status: in-progress
created: 2026-12-08T20:33:11Z
updated: 2026-12-09T13:14:19Z
tracker_ref: "79"
---

# Epic: PM loop on a schedule: enforced command allowlist and an unattended daily digest

## Overview
Delivers prd/pm-schedule as re-planned on 2026-12-08 (the PRD's Decisions
say what changed): the daily PM pass runs unattended in GitHub Actions with
`anthropics/claude-code-action`, on a weekday schedule, with the YANF plugins
loaded and the owner's subscription token, limited by the workflow's
`--allowedTools` to the pass's `yanf` commands. No hook rule changes.

| Task | Delivers | PRD |
|---|---|---|
| T-107 | `.github/workflows/pm-pass.yml` and a test pinning its limits | R2, R3 (by the workflow) |
| T-108 | `[tracker] account_id`; Anthropic token formats in the body check; a pin that sync from a fresh checkout creates no duplicates | R5 (what remains) |
| T-109 | `yanf report digest --since last-digest` | R6 |
| T-111 | The `pm-pass` skill and charter; `docs/pm-schedule.md`, `docs/cli.md`, `docs/design.md` | R8, R10 |
| T-112 | `cli.py` and `hostcli.py` join YANF's high-impact rule | R9 |

Discarded: T-105, T-106 (hook rules; the owner's "no new hook rules"), T-110
(`yanf pm preflight`).

**Order.** Wave 1: T-108, T-112 (T-112 after its owner's steps), and T-107.
Wave 2: T-109 on T-108. Wave 3: T-111 on T-109, started once T-107 has
merged. *Changed 2026-12-09:* T-107 no longer depends on profiles-maintenance's
T-114. Maintenance moved to a cloud scheduled task (that epic's decision 4,
option B), so T-114 no longer probes Actions. T-107 reads the plugin ref
form from the action's source, always puts the release clone on PATH, and
its canary shows the plugin version, YANF's hook and the `/proc/` denial.

**Shared workflow setup.** The parts every unattended workflow has in common
(the action pinned by SHA, the plugins at the latest release tag, the
checkout with the token removed, `/proc/` denied, one Python version, `yanf`
on PATH, secrets in the `main`-only `yanf-unattended` environment) are
written once, in profiles-maintenance's epic under "Shared workflow setup".
T-107 follows it and adds only what is particular to the PM pass.

**What later epics can depend on.** T-107's allowlist: a pass step that runs
a new `yanf` command needs an entry there (and in its test), not a hook
change. It already lists `yanf tracker pull`, `yanf proposal new`
(pm-proposals) and `yanf report clusters` (role-proposals' T-163).

## Approach
**Reuse.** The schedule, the session and the tool limits are
claude-code-action's and Claude Code's. `gh` keeps its GraphQL-backed calls:
in Actions they work with the workflow's token. The digest window uses the
reads `report post` already makes; whose comment counts is decided by
`_account_id` alone. `hooks.py` doesn't change.

**ADR: GitHub Actions instead of a claude.ai cloud scheduled task.**
*Context:* the PRD chose a cloud scheduled task, which has no per-task tool
allowlist and whose proxy refuses GraphQL, so it needed three hook rules
(R1 to R4), a REST rewrite of the tracker (R5) and `yanf pm preflight` (R7).
The owner then asked for maintained tools over YANF's own code and no new
hook rules.
*Decision:* a workflow with claude-code-action, `schedule` and
`workflow_dispatch` triggers only, `contents: read`, `issues: write`,
`checks: read` and `statuses: read` (the digest reads `main`'s CI, watch-stage
T-090), `--allowedTools` listing the pass's `yanf` commands and Write to
`/tmp/yanf-pm-pass/`, and the shared workflow setup.
*Alternatives considered:* the cloud scheduled task (the PRD's; needs the
hook rules and REST); a cron job with `claude -p` on a machine of the
owner's (needs the machine on).
*Consequences:* a long-lived credential (the subscription token) now sits in
the run's environment, where the PRD's design had none; it is an
environment secret only workflow code on `main` can read, T-107 denies reads
of `/proc/`, and T-108 adds Anthropic's token format to the body check.
Comments post as `github-actions[bot]`, so `[tracker] account_id` is needed.
A hand run in a local session is bounded by instructions only, as today.

**ADR: the workflow's limits are pinned by a test.**
*Context:* `.github/workflows/**` has no impact rule, and an agent could
widen the allowlist in a change that reads as routine.
*Decision:* `tests/test_pm_workflow.py` parses the file and fails on any
trigger, permission, secret or allowed tool outside a constant list.
*Alternatives considered:* an impact rule for workflows (a `yanf.toml`
change, the owner's call; listed below); actionlint in pre-commit (checks
syntax, not limits).
*Consequences:* a change to the limits changes the test too, which the
reviewer sees.

**Interfaces** (later tasks are written against these):

| Name | Meaning |
|---|---|
| `GitHubTracker._account_id(remote)` (T-108) | one `gh api user` call; `[tracker] account_id`, when set, must match it, or with an installation token be `github-actions[bot]`'s id (amended 2026-12-09) |
| `tracker.last_digest()` (T-109) | When the newest digest was posted: an aware UTC datetime, or `None` |
| The `--allowedTools` list in `pm-pass.yml` and the constant in `tests/test_pm_workflow.py` (T-107) | The commands a scheduled pass may run |

**Interpretations of the PRD** (for the person approving the plans):
- *R2 and R3 by the workflow.* Bash limited to the listed commands, Write to
  `/tmp/yanf-pm-pass/`, Edit and web tools denied. The session's main thread
  and the `pm-pass` agent share these limits. R2's finer points (no `--root`,
  no redirect, no variable in front) depend on how Claude Code matches
  `Bash(yanf tracker sync:*)`; its documentation says a prefix rule doesn't
  allow a second command after `&&`. Not verified for redirects.
- *R2's list grows by `yanf report clusters`* (read-only; role-proposals'
  T-162, which would have added it to the hook, is discarded).
- *R6's newest digest* is the one with the newest date in its marker. By
  `updated_at`, fixing a typo in an old digest would move the window.
- *R8's "a denied call ends the pass"*: the pass writes every body as a file
  from the start, so a here-document is never what gets denied.
- *R10's steps* become the workflow's: a secret, `account_id`, the canary
  through `workflow_dispatch`. `CLAUDE.md` and the hook docstring don't
  change (nothing new fails closed).

**Known residual risks:**
- *A hand run is bounded by its instructions only*, as today (accepted with
  the discarded hook rules).
- *I-039 stays open*: nothing stops an agent in an ordinary session piping a
  file into `yanf report post`. The scheduled pass writes bodies as files.
- *What the agent can retype* from a file it read into a public body is not
  prevented by any tool limit; the body check catches credential formats only.
- *The action's own behaviour* (tools it adds, how it passes `claude_args`) is
  read from its source at a pinned SHA (T-107) and checked by the canary, not
  by CI.

## Contracts
These must keep passing. An implementer may edit only what is named here.
- Every test in `tests/test_hooks*.py` and `tests/test_chat_approvals.py`,
  unchanged; `hooks.py` and `hooks.json` are not edited.
- `tests/test_hostcli.py`, `tests/test_secret_formats.py`,
  `tests/test_tracker_comment.py`, `tests/test_body_file.py`,
  `tests/test_outgoing_body.py`, `tests/test_risk_rules.py`,
  `tests/test_tracker_github.py`, `tests/test_report_post.py`, unchanged.
- `tests/test_report_digest.py`: T-109 adds `since_source` to the expected
  keys.
- `tests/test_pm_workflow.py` (T-107), once merged: a change to the
  workflow's limits changes its constant in the same pull request.
- The test that `cli.COMMANDS` and `components.KNOWN_SCRIPTS` match.
- `tests/test_subprocess_guard.py`: no new entry in `SUBPROCESS_ALLOWANCE` or
  `FROZEN_ALLOWANCE`.
- Not changed: `cli.py`, `gates.py`, `risk.py`, `schemas.py`,
  `lifecycle.py`, the template, permission settings, `.github/workflows/test.yml`.
- `yanf check` within its 120-second budget.
- The `--json` envelope `{ok, data, errors, next}` and exit codes 0, 1, 2.

## For the owner to decide
**Decided 2026-12-08** (the owner, in chat: "all recommendations"): 1 the workflow's
token; 2 the latest release tag where the action accepts a ref; 3 keep both files,
cost accepted; 4 yes, in T-112. T-112 also carries learnings-tune's decided addition
of `.claude/rules/**` to the medium rule.

1. **Which GitHub identity posts.** Recommended: the workflow's token. It
   expires with the job and reaches only this repository's code (read) and
   issues (write). Comments appear as `github-actions[bot]`, and
   `[tracker] account_id` must name that account; a hand run's digest then
   isn't recognised as YANF's by later runs (a second comment that day).
   Not recommended: a fine-grained personal access token as a second secret,
   which posts as you and needs no `account_id`, but is a long-lived
   credential in the run's environment.
2. **Which plugin version the workflow loads.** Recommended: this
   repository's marketplace at the latest release tag, updated by each
   release pull request (§11.1: the factory runs a released version), if the
   action accepts a ref; otherwise `main`, said in the docs.
3. **T-112, as decided, now costs more:** twelve tasks that aren't done
   rise to high impact (recounted 2026-12-09 with the added paths; T-112
   lists them). Recommended: keep both files (the reason is in T-112).
4. **An impact rule for `.github/workflows/**`** (optional, a `yanf.toml`
   change): routes workflow changes to the `harness-engineer`. Recommended:
   yes, as part of T-112's edit if you approve both together; otherwise the
   test in T-107 is the only guard.

## Owner's steps
1. **T-112**, in this order: approve its plan if you accept its cost; have
   the conductor raise the ratings (count again first; `yanf risk set --why`
   with the existing `risk_why` plus "Raised to high impact: edits cli.py or
   hostcli.py (prd/pm-schedule R9)"; wait for any task that is `in-progress`
   or `in-verify`); merge that state to `main`; then start T-112.
2. **Approve T-108.** Approve T-107's plan (items 1 and 2 above are decided;
   it no longer waits for profiles-maintenance's T-114).
3. **Approve T-111** once T-107 has merged.
4. **Release** once T-111 has merged; update the plugins.
5. **Secret:** run `claude setup-token` and add the output as the secret
   `CLAUDE_CODE_OAUTH_TOKEN` of the `yanf-unattended` environment (Settings →
   Environments; deployment branches `main` only, no required reviewers; see
   profiles-maintenance's "Shared workflow setup" item 7). Not a repository
   secret. No other secret.
6. **`[tracker] account_id`** in `yanf.toml`: the id of
   `github-actions[bot]`, read from a comment it posted or as
   `docs/pm-schedule.md` says.
- [ ] **Owner's check: canary**, after T-107 merges and before the
      repository variable `YANF_PM_SCHEDULE` is set (until then scheduled
      runs start no job). Actions → `pm-pass` → Run workflow with `canary` ticked.
      The log shows `git status` and the `/proc/` read denied, `yanf tracker
      preflight` run with `ok: true`, the plugin version equal to the release
      tag the workflow names, and the `.yanf/log.jsonl` write denied with
      YANF's audit-log message. If it does, set the repository variable
      `YANF_PM_SCHEDULE` to `on`. If it doesn't, leave it unset and report
      it.
- [ ] **Owner's check: arrival.** The next weekday, with nobody at a
      terminal: one comment dated that day on the pinned digest issue, by
      `github-actions[bot]`, with MOVED covering the time since the previous
      digest. This is also the first evidence that a `schedule` run reads
      the `yanf-unattended` environment's secret.

**To turn it off:** delete the variable `YANF_PM_SCHEDULE`, disable the
workflow in the Actions tab, or `gh workflow disable pm-pass.yml`.
