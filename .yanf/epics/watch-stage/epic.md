---
name: watch-stage
title: "Watch stage: follow a merged task's CI on main and report main's health"
prd: watch-stage
status: in-progress
created: 2026-12-08T20:14:44Z
updated: 2026-12-09T05:04:15Z
tracker_ref: "140"
---

# Epic: Watch stage: follow a merged task's CI on main and report main's health

## Overview
Re-planned 2026-12-08 (prd/watch-stage, Decisions, "Re-planned 2026-12-08").
The digest reports the health of `main` from GitHub's own record of CI on that
branch. There is no per-task watch: no `in-watch` status, no `yanf watch`, no
watch record, no `ack`, no new inbox kind and no hook rule.

Why that is enough: the ruleset on `main` requires a pull request and the
checks `test (3.11)`, `test (3.13)` and `hygiene`, so each merged change was
tested before it merged, and GitHub keeps the check runs of every commit on
`main` and notifies about failed runs. What YANF lacked was a line in the
digest; that is what this epic adds.

| Task | Delivers | PRD |
|---|---|---|
| T-090 | `driver.commit_ci(branch)`; `yanf report digest --main` fills `main_health` | R4, R8 |
| T-094 | The `pm-pass` skill's line about `main`; `docs/cli.md`, `docs/design.md` | R8, R10 |

Discarded in the re-plan: T-088 (status), T-091 (`yanf watch`), T-092
(restack), T-093 (inbox kinds; its `main_health` part moved to T-090), T-095
(`ack`, template), T-104 (YANF's `yanf.toml`). T-089 (hook rules) was
discarded earlier the same day.

**Order.** T-090, then T-094 (it documents T-090's keys and codes). No other
epic depends on a task of this one. T-111 (pm-schedule) uses `main_health` in
the `pm-pass` skill if T-094 has merged; that still holds.

## Approach
**Reuse.** GitHub keeps CI history and sends the failure notifications;
YANF reads the tip of the base branch only.
- Host calls go through the existing driver (`BaseDriver._json`, which runs
  `hostcli.run`, so output is redacted) and two REST reads with `gh api`.
  `gh api --jq` drops each check run's `output` (up to 64 KB of log text) on
  the client, so the reply is small and redacting it doesn't touch log text.
  No new caller of the unredacted read (`RAW_CALLS` unchanged).
- Check states go through `github._check_ci` (already folds REST's lower
  case) and `base.combine_ci`. GitLab returns `not-implemented` with no host
  call, as `branch_protection` does.
- The digest stays offline by default. `--main` asks for the two reads; the
  `pm-pass` skill passes it. The digest never calls `driver.auth()` and runs
  no GraphQL-backed `gh` command, so a session whose GitHub proxy allows REST
  only can still read it (PRD R8).

**Interfaces:**

| Name | Meaning |
|---|---|
| `driver.commit_ci(branch)` (T-090) | `{"sha", "ci", "checks", "truncated"}`; `ci` is one of `base.CI_STATES`; `checks` is the failing ones, at most 20, `{"name", "url"}`. GitLab raises `YanfFail` `not-implemented` |
| `report.digest(repo, since=None, main=False)` (T-090) | `main_health` is `{"source": "not-requested"}` without `main`; with it `github` (plus `branch`, `sha`, `ci`, `checks`, `truncated`), `unavailable` (plus `error`), or `not-implemented` |

**Interpretations of the PRD** (for the person reviewing):
- *`ci` words.* The driver's (`success`, `failure`, `pending`, `none`), as
  `yanf forge status` prints, not R6's `passed`/`failed`: R6 is dropped and a
  second vocabulary would need a mapping and documentation for nothing.
- *Opt-in `--main`* rather than a configuration key: no `yanf.toml` change,
  and `yanf report digest` keeps making no host call unless asked. T-069
  (pm-proposals) tests that the digest makes no host call on a `github`
  project; without `--main` that stays true.
- *The text rendering* gains a `MAIN` heading only when `--main` was given,
  so the existing five-heading output is unchanged.
- *The digest the skill posts* has no check name or URL: anyone with write
  access names a check, and the digest is posted publicly.

**Decided 2026-12-08** (the owner, in chat: "all recommendations"): no inbox item.

**For the owner to decide** (nothing waits on it):
- *An inbox item when CI on `main` fails.* Recommendation: none. `yanf inbox`
  reads local files only; an item there would make it call the host on every
  run. GitHub already notifies about a failed run, and the digest's AT RISK
  line shows it daily. Alternative: the digest (which has already read the
  host) adds a `main-failing` row to `needs_you`; one more condition in
  T-090, but `needs_you` would then differ from `yanf inbox --json`, which
  `docs/cli.md` promises it equals.

**Known residual risks** (accepted):
- A failure is reported for `main`, not for the task whose merge caused it.
  The sha in the digest leads to the commit and its pull request on GitHub.
- `main_health` is a snapshot when the digest runs. A failure fixed before
  the pass isn't seen; GitHub's notification covers it.
- Cancelled checks count as failed, as in `yanf forge status` today.
- With more than 100 check runs or statuses and no failure in the first 100,
  `ci` is `pending`, never `success`.

## Contracts
These must keep passing. An implementer may edit only what is named here.
- `tests/test_report_digest.py`: T-090 changes only the expected
  `main_health` value without `--main` (`not-implemented` to
  `not-requested`). The digest's key set and its five text headings without
  `--main` are unchanged.
- `tests/test_forge_drivers.py` and `tests/test_hostcli.py` unchanged
  (`RAW_CALLS` included).
- The test that `cli.COMMANDS` and `components.KNOWN_SCRIPTS` match.
- `tests/test_subprocess_guard.py`: no new entry in `SUBPROCESS_ALLOWANCE` or
  `FROZEN_ALLOWANCE`.
- The driver has no merge and no push method; every host call this epic adds
  is a read.
- Not changed: `schemas.py`, `lifecycle.py`, `hooks.py`, `gates.py`,
  `risk.py`, `hooks/hooks.json`, any agent file, permission settings,
  `yanf.toml`, the template, `CLAUDE.md`, the `run` skill.
- `yanf check` within its 120-second budget.
- The `--json` envelope `{ok, data, errors, next}` and exit codes 0, 1, 2.

## Owner's steps
- [ ] **Owner's check (the PRD's last criterion, as re-planned), after T-090
      is in an installed release:** in this repository,
      `yanf report digest --main --json` shows `main_health.source: github`,
      `ci: success` and the sha at the tip of `main`.
