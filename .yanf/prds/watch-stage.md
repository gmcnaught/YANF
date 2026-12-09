---
name: watch-stage
title: "Watch stage: follow a merged task's CI on main and report main's health"
status: approved
created: 2026-12-08T17:34:27Z
updated: 2026-12-08T19:40:51Z
approved_by: Grant McNaught
approved_at: 2026-12-08T19:40:51Z
approved_via: chat
approved_quote: approve all 13 PRDs
---

# PRD: Watch stage: follow a merged task's CI on main and report main's health

## Summary

For the owner of a YANF project whose pull requests live on GitHub. Today a
task is `done` the moment its pull request merges, and nothing in YANF reads
what happens to that commit on the base branch. This PRD builds the first
slice of the watch stage of design §9.2: a task whose pull request merged
enters a new status `in-watch`; the script `yanf watch` reads CI for its
merge commit through the code-host driver and moves the task to `done` when
CI passes or the timeout runs out; a failure is recorded on the task and
raised as a `watch-failed` item in `yanf inbox`. `yanf report digest`
reports `main_health` from the same driver call instead of
`not-implemented`. Deployments, the reviewer's fix task and the revert
proposal are left to a later PRD (`watch-failures`). Why now: `watch` is the
last named part of M4 (§12), and the digest has carried an empty
`main_health` since prd/pm-digest. No dependency on a sibling slice: nothing
here uses proposals, and `yanf watch` runs by hand and from the conductor,
not from the schedule. One constraint is taken from prd/pm-schedule: the
digest's host calls are ones a cloud session's GitHub proxy allows (R8).

## Problem

- **Nothing follows a merge.** `forge/restack.py` `run` calls
  `lifecycle.advance(repo, task.ref, "done")` as soon as the host reports the
  pull request merged (and `_Restack._one` does the same for a dependent that
  merged too). `schemas.py` has no task status between `in-pr` and `done`.
  If the merge commit breaks CI on `main`, the task and its epic still read
  `done`, and the owner finds out from GitHub's email or not at all. No
  incident is on record for this repository; the evidence is the code path
  and design §9.2, which was decided (§13.8) and not built.
- **The driver can't read a commit.** `forge/base.py`'s `Driver` protocol
  reads CI only through a pull request (`view_pr`, from `statusCheckRollup`
  or the head pipeline). It has no call for a commit's checks, and
  `view_pr` returns `merged_at` and not the merge commit's sha.
- **The digest reports no health of `main`.** `report.digest` returns
  `"main_health": {"source": "not-implemented"}` (`report.py`; documented in
  `docs/cli.md` and §9.1). The example digest in §9.1 has an AT RISK line
  "main CI red since 02:14" that no pass can write.
- **`yanf watch` is a planned name only.** `components.PLANNED_SCRIPTS` maps
  `watch` to "M4"; `cli.COMMANDS` has no `watch`; the template `yanf.toml`
  has no `[stage.watch]`; `lifecycle.next_actions` offers nothing after
  `ship`.

## Users

- **The project owner.** Sees `watch-failed` and `watch-timeout` items in
  `yanf inbox` and a filled `main_health` in the digest. Only the owner
  acknowledges an item (`yanf watch ack`, in their own terminal). Turning
  the stage on is an edit to `yanf.toml`, which asks a person.
- **The conductor (`/yanf:run`).** Runs `yanf forge restack` as today and
  `yanf watch` once per run. It does not wait for CI, and can't acknowledge
  an item.
- **The agent running a PM pass.** Reads `main_health` from
  `yanf report digest`; runs no `yanf watch` command.
- **Anyone with write access to the repository** can create the check runs
  and commit statuses that `yanf watch` reads. Someone without write access
  can't: a fork's pull request never attaches checks to a commit on the
  base branch. Host text (check names) is treated as data: redacted, capped
  in length, never executed.
- **Projects without the stage** (no `watch` in `[lifecycle].stages`, the
  default) and **projects on GitLab** see no change: a merged task goes
  straight to `done`.

## Requirements

**R1. `[stage.watch]` configuration.** (dropped 2026-12-08) The stage is on only when `"watch"`
is in `[lifecycle].stages`. Keys, all optional:

| Key | Type and limit | Default |
|---|---|---|
| `script` | `"yanf watch"` | none (the template sets it) |
| `role` | a role slot; checked by `yanf components`, not used in this slice | none |
| `environments` | must be absent or `[]`: deployments are not read in this slice | `[]` |
| `timeout` | `<N>m`, `<N>h` or `<N>d`, from 1 minute to 30 days | `"4h"` |
| `ci` | boolean; `false` declares the project has no CI on its base branch | `true` |
| `ci_grace` | same format as `timeout`, at most `timeout` | `"10m"` |

A value outside these limits, a non-empty `environments` included, makes
every `yanf watch` command exit 2 with `bad-config`, naming the key; a
non-empty `environments` is refused so that no task reads as passed while a
listed environment went unread. The template `yanf.toml` gains the block
commented out, and `watch` is not in its default `stages`.
`components.PLANNED_SCRIPTS` loses `watch`; `components.KNOWN_SCRIPTS` and
`cli.COMMANDS` gain it.

**R2. Task contract (`schemas.py`).** (dropped 2026-12-08)
- New task status `in-watch`. Transitions: `in-pr` gains `in-watch`;
  `in-watch: ["done"]`. `in-pr → done` stays allowed, as today.
- New optional fields: `merge_commit` (type `sha`) and `watch` (enum
  `pending`, `passed`, `failed`, `timeout`).
- `DEP_SATISFIED` gains `in-watch`: the code is on the base branch.
  `TASK_CLOSED` is unchanged, so an epic is `done` only when its tasks have
  finished their watch.

**R3. Lifecycle (`lifecycle.py`).** (dropped 2026-12-08)
- `advance` to `in-watch` requires the stage to be on and `merge_commit`
  set; otherwise exit 1 `not-merged`, with a message naming
  `yanf forge restack <task>`. It sets `watch: pending`.
- Entering `in-watch` removes the task's worktree, as entering `done` does
  today. Entering `done` from `in-watch` doesn't try again.
- **Advancing by hand.** `yanf advance <task> done` from `in-watch` needs
  `--why` (`needs-reason` without it) and is accepted from any caller, an
  agent included, as `in-pr → done` is today; this slice adds no hook rule
  for `advance`. It leaves the `watch` field and the watch record as they
  were, so a `watch-failed` item survives it (R7 shows the item for `done`
  tasks) and only `yanf watch ack` or a passing read clears it.
  `in-pr → done` directly is also still accepted from any caller with the
  stage on: the task is then never watched and has no `watch` field.
- `stack_base` and the digest's `unblocked` rule treat `in-watch` as merged
  (`unblocked` today tests `status == "done"`).
- `next_actions`, when the stage is on, offers one `watch` action per task
  in `in-watch`, bound to the stage's script.
- `trackers/common.py` maps `in-watch` to the status label text "Merged";
  on `github` the task's issue stays open until `done`.

**R4. Driver calls (`forge/`).** All through `hostcli`, all reads.
- (dropped 2026-12-08) `view_pr` also returns `merge_commit`: GitHub `mergeCommit.oid`. None when
  the host gives none.
- `commit_ci(ref)` returns `{"sha", "ci", "checks", "truncated"}`. It makes
  two REST calls through `gh api` and nothing else:
  `repos/{owner}/{repo}/commits/<ref>/check-runs` (first 100) and
  `repos/{owner}/{repo}/commits/<ref>/status`. `ci` is one of
  `base.CI_STATES`, combined with `combine_ci`. `checks` lists the failing
  ones only, at most 20, each `{"name", "url"}`. With more than 100 check
  runs `truncated` is true and a result with no failure seen is `pending`,
  never `success`. `ref` is a full sha or a branch name that passes
  `check_branch`.
- Names and URLs from the host go through `hostcli.redact`; a name is cut
  at 200 characters; a URL that isn't http(s) is dropped.
- GitLab: `merge_commit` is None and `commit_ci` raises `not-implemented`
  without a host call. The driver still has no merge and no push method.

**R5. Entering the watch (`forge/restack.py`).** (dropped 2026-12-08)
- When the stage is on, the forge is `github`, the pull request merged into
  the project's base branch and the host gave a merge commit, restack
  writes `merge_commit`, writes the watch record (R6) with the host's
  `merged_at`, and advances the task to `in-watch` in the two places it
  advances to `done` today.
- In every other case (stage off, GitLab, merged into a prerequisite's
  branch, no merge commit) it advances to `done` as today, and with the
  stage on the result row says why the task isn't watched.
- `restack.run` today refuses a status outside `in-pr` and `done` and
  advances anything not `done` to `done`. A task in `in-watch` is accepted
  and treated as already advanced (`advanced: false`); restack never moves
  `in-watch` to `done`. Its dependents are restacked as for a `done` parent.
- The `review-pr` inbox item's action text names
  `yanf forge restack <task>` instead of `yanf advance <task> done` when
  the stage is on.

**R6. `yanf watch [<task>]`.** (dropped 2026-12-08) A script: no model. With no argument it
handles every task in `in-watch`, oldest `merged_at` first, at most 50 per
run (the rest are listed as `skipped`); with a task it handles that one,
and also accepts a `done` task whose `watch` is `timeout` or `failed`
(re-reading it, never changing its status). For a task in any other state
it exits 1 `not-watched`.
- It calls `driver.auth()` first; on failure it exits 1 with nothing
  written.
- Tasks sharing a `merge_commit` are read once.
- CI: `none` with no host call when `ci = false`. Otherwise
  `commit_ci(sha)`: `success` is `passed`, `failure` is `failed`, `pending`
  is `pending`, and `none` is `pending` until `ci_grace` has passed since
  `merged_at`, then `none` (no CI ran on this commit).
- Outcome, written to the task's `watch` field: `failed` if CI is `failed`;
  `passed` if CI is `passed` or `none`; else `pending`. A failed result is
  re-read on every run, so a rerun on the host that passes turns it to
  `passed`.
- `passed` advances the task to `done`. When `timeout` has passed since
  `merged_at`: a `pending` task gets `watch: timeout` and advances to
  `done`; a `failed` task keeps `watch: failed` and advances to `done`.
  Before the timeout a `failed` or `pending` task stays `in-watch`.
- The watch record is `updates/<task>/watch.json`:
  `{"sha", "merged_at", "checked_at", "state", "ci": {"state", "checks",
  "truncated"}, "acknowledged"}`. The file is rewritten whole on each run;
  `acknowledged` is kept only while `state` and the failing checks' names
  are the same as when it was written.
- Each change of a task's `watch` value appends a `watch` event to the
  audit log (`ref`, `frm`, `to`, `sha`).
- `--json` data: `{"tasks": [{"ref", "sha", "watch", "status", "ci",
  "error"}], "skipped": [...]}`. A failed watch is not a failed command:
  exit 0, and `next` names `yanf inbox`. A host read that fails for one
  commit leaves that task's status, field and record untouched, sets its
  row's `error` to the code, and the command exits 1 after handling the
  others.
- With the stage off: exit 0, `{"tasks": [], "source": "not-configured"}`,
  no host call. On GitLab: the same with `"source": "not-implemented"`.

**R7. Inbox and acknowledgement.** (dropped 2026-12-08) `inbox.items` gains two kinds, read from
the task's `watch` field and record, for tasks in `in-watch` or `done`
whose epic isn't archived:
- `watch-failed`: while `watch` is `failed` and the record isn't
  acknowledged. `why` names each failing check and its URL. The same
  failure on several tasks gives one item per task. It sorts first, before
  `approve-prd`.
- `watch-timeout`: while `watch` is `timeout` and the record isn't
  acknowledged. `why` is "CI on `<base>` not confirmed". It sorts after
  `blocked` and before `verify-failing`.

`yanf watch ack <task> --why "…"` sets `acknowledged: {"at", "why"}` on the
record (exit 1 `nothing-to-ack` when `watch` is `pending` or `passed`;
exit 2 without `--why`). It is a person's command, run in their own
terminal: the `PreToolUse` hook denies it for every caller the hook sees,
the main conversation included, with chat approvals on or off; there is no
chat form. The rule fails open on an internal error, as today's non-push
rules do. The hook also denies edits and shell writes to
`.yanf/**/updates/*/watch.json`, by the rule that protects `check.json`.
This follows the project rule that an agent never clears something that is
waiting on a person.

**R8. `main_health` in `yanf report digest`.** With the stage on and the
forge `github`, the digest calls `commit_ci(<base branch>)` and returns
`{"source": "github", "branch", "sha", "ci", "checks", "truncated",
"watching", "unacknowledged"}` (`watching` and `unacknowledged` dropped 2026-12-08): `ci` in R6's words (`passed`, `failed`,
`pending`, `none`; no grace period applies); `watching` is
`[{"ref", "watch", "sha"}]` for tasks in `in-watch`; `unacknowledged` is
the refs with a `watch-failed` or `watch-timeout` inbox item.
- The digest's host calls are the two `gh api` REST calls of R4 and no
  others. It does not call `driver.auth()` and runs no GraphQL-backed `gh`
  subcommand (`gh pr …`, `gh api graphql`), because a cloud session's
  GitHub proxy refuses those (prd/pm-schedule) and the scheduled digest has
  to be able to report `main_health`.
- If a host call fails, `main_health` is
  `{"source": "unavailable", "error": "<code>"}` plus the two lists read
  from files, one line is added to `warnings`, and the digest still exits
  0.
- With the stage off it is `{"source": "not-configured"}` and on GitLab
  `{"source": "not-implemented"}`; neither makes a host call.
- The text rendering gains a MAIN section. The `pm-pass` skill writes an AT
  RISK line from `main_health` when `ci` is `failed` or `unacknowledged`
  isn't empty. (dropped 2026-12-08) `plugins/yanf/skills/run/SKILL.md`: after restack, run
  `yanf watch --json` once per run and report failed and timed-out tasks;
  never loop waiting on a `pending` watch; never run `yanf watch ack`.

**R9. Files under the high-impact rule that this slice changes** (dropped 2026-12-08: the slice no longer changes any) (each
task touching one needs the owner's plan approval and the harness engineer
in verify): `plugins/yanf/lib/yanf/schemas.py` (R2),
`plugins/yanf/lib/yanf/lifecycle.py` (R3),
`plugins/yanf/lib/yanf/hooks.py` (R7),
`plugins/yanf/templates/yanf.toml` (R1), and YANF's own `yanf.toml` (R10).
Not changed: `gates.py`, `risk.py`, `hooks/hooks.json`, any agent file,
permission settings, `CLAUDE.md`.

**R10. Turn it on for YANF, and document it.** (turning it on dropped 2026-12-08; the documentation is kept) The last task adds
`"watch"` to this repository's `stages` and a `[stage.watch]` with
`script = "yanf watch"` and no `environments`. It takes effect at the first
release that contains the command. `docs/cli.md` documents `yanf watch`,
`yanf watch ack`, the new status, fields, record and inbox kinds, and
`main_health`. `docs/design.md` is updated in §5 (the record), §6 (`watch`
in the `stages` listing), §7, §8 (the `ack` rule), §9.1 and §9.2 to say
what was built and what was not: in §9.2, deployments, the failure steps
1–4 beyond recording and the inbox item, and "runs from the PM loop's light
run" are each marked not built.

**Size.** Eight tasks: (1) task contract and lifecycle, R2–R3; (2) driver
calls and the fake `gh`, R4; (3) `yanf watch`, its configuration and
record, R1 and R6; (4) restack, R5; (5) inbox kinds and `watch ack`, R7;
(6) the hook rules, R7; (7) `main_health`, the `pm-pass` line and the
conductor skill, R8; (8) template, YANF's `yanf.toml` and documentation,
R10. Tasks 1, 6 and 8 touch high-impact files.

### Decisions

Decided by the owner on 2026-12-08, in chat ("accept the proposed defaults on all"): the
proposed default of each open question. The requirements above already
assume them.

- **Q1: Is GitHub-only acceptable for this slice?** Decided: yes; on
  GitLab the stage does nothing and says `not-implemented`, as
  `branch_protection` does. Not taken: build the GitLab pipeline call
  now, tested only against a fake `glab`; adds about one task, taking the
  epic to nine, with no owner's check possible.
- **Re-planned 2026-12-08.** The owner, in chat: "re-plan", agreeing to move
  this epic onto maintained tools; earlier the same day: "I feel like we're
  writing a lot of our own unique code rather than re-using maintained open
  source components". The ruleset on `main` requires a pull request and the
  checks `test (3.11)`, `test (3.13)` and `hygiene`, so a merge commit's
  tests already ran on the pull request, and GitHub records CI for each
  commit on `main` and notifies about failed runs. What is kept:
  - **R4, `commit_ci`, by branch name only**: two `gh api` REST reads of the
    tip of a branch, filtered with `gh api --jq`, through the existing
    driver. The merge commit from `view_pr` is dropped.
  - **R8, `main_health`**, read when `yanf report digest` is given `--main`
    (without it the digest makes no host call, as today, and reports
    `{"source": "not-requested"}`). Shape `{"source", "branch", "sha", "ci",
    "checks", "truncated"}`, `ci` in the driver's words
    (`success`, `failure`, `pending`, `none`, as `yanf forge status`), not
    R6's. `watching` and `unacknowledged` are dropped. The `pm-pass` AT RISK
    line about `main` is kept, written when `ci` is `failure`.
  - **R10, the documentation**, saying the watch stage of design §9.2 is not
    built and `main_health` stands in for it.
  - **Dropped:** R1, R2, R3, R5, R6, R7 and R9 (no `in-watch` status, no
    `yanf watch`, no watch record, no `ack`, no inbox kinds, no hook rule, no
    high-impact file), the conductor skill's part of R8, and R10's change to
    YANF's `yanf.toml`. `components.PLANNED_SCRIPTS` loses `watch`.
  - **Effect on the goal.** `main`'s health is reported; a failure is not
    tied to the task whose merge caused it, and a task still reads `done` on
    merge. The digest line gives the sha, and GitHub's run page links the
    pull request. The acceptance criteria for the dropped requirements are
    dropped with them; the digest criteria read "with `--main`" where they
    say "with the stage on", and the owner's check is
    `yanf report digest --main --json` showing `source: github`,
    `ci: success` and the sha at the tip of `main`.

## Acceptance Criteria

Tests run in-process against the fake `gh` unless a line says otherwise.

- [ ] With `watch` not in `stages`, `yanf forge restack` on a merged task
      moves it to `done`, and the existing restack tests pass unchanged.
- [ ] With the stage on, restack on a task whose pull request merged into
      the base branch with merge commit S moves it to `in-watch`, sets
      `merge_commit: S` and `watch: pending`, writes `watch.json` with the
      host's `merged_at`, and removes the worktree. A dependent that merged
      in the same step gets the same.
- [ ] `yanf forge restack` on a task already `in-watch` exits 0 with
      `advanced: false`, leaves it `in-watch`, logs no `advance` event for
      it, and restacks its `in-pr` dependents.
- [ ] With the stage on, a task whose pull request merged into a
      prerequisite's branch, and any task on `forge = "gitlab"`, goes to
      `done` with a row saying it isn't watched.
- [ ] `yanf advance T in-watch` without `merge_commit`, or with the stage
      off, exits 1 `not-merged` and changes nothing.
- [ ] `yanf advance T done` from `in-watch` without `--why` exits 1
      `needs-reason`; with `--why` it moves the task to `done`, and a
      `watch-failed` item the task had is still in `yanf inbox`.
- [ ] A task that depends on an `in-watch` task is offered for build by
      `yanf next`; its epic is not `done` until the watched task is.
- [ ] `yanf next` offers one `watch` action per `in-watch` task with the
      stage on, and none with it off.
- [ ] CI `success`: `yanf watch` sets `watch: passed`, moves the task to
      `done`, and logs one `watch` event and one `advance` event.
- [ ] No check runs and no statuses, merged 5 minutes ago: `pending`, still
      `in-watch`. The same merged 11 minutes ago: `passed` with
      `ci.state: none`, `done`.
- [ ] `ci = false`: no host call for CI is made; the task is `done` on the
      first run.
- [ ] One failing check run: `watch: failed`, the task stays `in-watch`,
      the record names the check and its URL, `yanf inbox` has one
      `watch-failed` item for it, listed before an `approve-prd` item, and
      the command exits 0.
- [ ] The failing check then reads `success` on the next run: `watch:
      passed`, `done`, no inbox item.
- [ ] Two tasks with the same `merge_commit` and a failing check: one set
      of host calls, two `watch-failed` items.
- [ ] `pending` past `timeout`: `watch: timeout`, `done`, a `watch-timeout`
      inbox item listed after a `blocked` item and before a
      `verify-failing` item. `failed` past `timeout`: `done`,
      `watch: failed`, the `watch-failed` item remains.
- [ ] `yanf watch T` on a `done` task with `watch: timeout` whose CI now
      reads `success` sets `watch: passed`, keeps it `done`, and the item
      is gone.
- [ ] `yanf watch ack T --why x` removes the item from `yanf inbox`;
      without `--why` it exits 2; on a `pending` task it exits 1
      `nothing-to-ack`. After an acknowledged failure, a run in which a
      different check fails shows the item again.
- [ ] The hook denies `yanf watch ack T-001 --why x` from a subagent and
      from the main conversation, each with `chat_approvals` true and
      false; it denies an Edit, a Write and a shell redirect to
      `.yanf/epics/e/updates/T-001/watch.json`; it allows `yanf watch`,
      `yanf watch T-001` and `yanf watch --json`.
- [ ] `commit_ci` with 101 check runs, none failing in the first 100,
      returns `pending` and `truncated: true`; a check name of 500
      characters is returned as 200; a `javascript:` URL is dropped.
- [ ] A host failure (`rate-limited`) reading one of two commits: that
      task's file and `watch.json` are byte-identical to before, the other
      task is handled, the command exits 1 and the row carries the code.
- [ ] An auth failure exits 1 before any task is read; no file changes.
- [ ] `timeout = "soon"`, `ci_grace` longer than `timeout`, and
      `environments = ["staging"]` each exit 2 `bad-config` naming the key,
      with no host call.
- [ ] `yanf report digest --json` with the stage on returns `main_health`
      with `source: github`, the base branch's sha and `ci`, and the
      `watching` and `unacknowledged` lists; the fake host records exactly
      two calls, both `gh api` REST paths, and no `gh auth`, `gh pr` or
      `gh api graphql` call.
- [ ] With the host unreachable the digest returns `source: unavailable`,
      both lists and one warning, and exits 0; with the stage off it
      returns `source: not-configured` and the fake host records no call.
- [ ] `yanf components` on a project with `[stage.watch] script = "yanf
      watch"` reports the script `ok`, not `planned`; the test that
      compares `cli.COMMANDS` with `KNOWN_SCRIPTS` passes.
- [ ] `yanf validate` accepts a task with `status: in-watch`,
      `merge_commit` and `watch`, and rejects `watch: red` and a
      39-character `merge_commit`.
- [ ] The conductor skill and the `pm-pass` skill contain what R8 lists
      (checked by the reviewer); `claude plugin validate` passes.
- [ ] `docs/cli.md` and `docs/design.md` say what R10 lists (checked by the
      reviewer).
- [ ] `yanf check` passes within its 120-second budget.
- [ ] Owner's check on gmcnaught/YANF, after the release that contains
      this epic and with R10 merged: the next task whose pull request the
      owner merges is `in-watch` after `yanf forge restack`; once the
      `test` workflow for the merge commit has finished, `yanf watch` moves
      it to `done` with `ci.state: passed`; and
      `yanf report digest --json` shows `main_health.source: github` with
      `ci: passed` and the sha at the tip of `main`.

## Failure Behavior

- **Host unreachable, rate-limited or logged out:** nothing is advanced on
  a failed read. `auth` stops `yanf watch` before any task; a per-commit
  failure leaves that task as it was and the command exits 1. The task is
  read again on the next run; the timeout is measured from `merged_at`, so
  an outage longer than `timeout` ends as `watch-timeout`, never as
  `passed`. The digest reports `source: unavailable` and still succeeds.
- **CI not registered yet when the merge is read:** `none` counts as
  pending for `ci_grace`. A project whose CI starts later than that sets a
  longer `ci_grace`.
- **CI never finishes:** `watch: timeout`, the task is `done`, and the
  inbox says CI wasn't confirmed. A later `yanf watch <task>` re-reads it
  and clears the item if it now passes.
- **CI fails:** recorded, and one inbox item per task. Nothing diagnoses
  it, drafts a fix or suggests a revert in this slice; the owner reads the
  check's URL from the item.
- **Flaky failure:** a rerun on the host that passes clears the item on
  the next `yanf watch`; otherwise the owner acknowledges it.
- **An agent advances a failed task to `done`:** accepted (R3); the item
  stays until a person acknowledges it.
- **`watch.json` missing or unreadable for an `in-watch` task:** `yanf
  watch` rebuilds it from `merge_commit`, with `merged_at` set to the
  task's `updated` time; until then the inbox shows the task's `watch`
  field with no check names.
- **`merge_commit` no longer exists on the host** (history rewritten): the
  host's error is the row's `error`; the task stays `in-watch` until
  someone runs `yanf advance <task> done --why "…"`.
- **Bad `[stage.watch]` values:** exit 2 `bad-config` before any host call.
- **More than 50 tasks in `in-watch`:** the oldest 50 are read; the rest
  are listed as `skipped` and read on a later run.
- **The hook rule for `ack` hits an internal error:** it fails open, as
  the other non-push rules do; the error goes to the hook error log.
- **Abuse.** A person with write access can post a failing status on a
  merge commit; the cost is an inbox item. No agent can acknowledge an item
  or edit the record through a route the hook sees. No path in this slice
  reverts, merges, pushes or writes to the host.

## Verification Plan

- **Automated, driver level:** `tests/fake_github.py` gains answers for
  `mergeCommit` and the check-runs and status calls; table tests for the
  mapping of check states, truncation, redaction and the URL filter. One
  test asserts the GitLab driver makes no host call for `commit_ci`.
- **Automated, command level:** `ProjectTest` projects with a fake clock
  for `ci_grace` and `timeout`; tests for each of R6's outcome rules, the
  record's contents, the log events, the exit codes, and that a failed
  read leaves files byte-identical.
- **Automated, lifecycle:** schema and transition tests for `in-watch`;
  restack tests with the stage on and off and on an `in-watch` task;
  `next_actions`, dependency and epic-rollup tests; inbox ordering tests.
- **Automated, digest:** `main_health` in each of its four sources, with
  an assertion on the exact list of host calls.
- **Automated, hook:** deny and allow rows for R7 in the existing hook
  test tables, for a subagent and the main conversation, with chat
  approvals on and off.
- **Reviewer-checked:** the conductor and `pm-pass` skill text and the
  documentation.
- **Owner's check:** one, the last criterion, on the path this repository
  has (CI on `main`, no deployments).
- **Plan approval:** the tasks touching the files in R9 are high risk and
  need the owner's plan approval and the `harness-engineer` in verify.
- **A stranger is kept out** because the only signal read is the checks
  and statuses of a commit on the base branch, which only people with
  write access can attach; nothing a commenter or a fork's pull request
  writes is read. This slice writes nothing to the host: every host call
  it adds is a read.

## Out of Scope

- **A later PRD (`watch-failures`):** deployments (`deploy_status`, the
  newest deployment per environment, `environments` other than `[]`,
  "deploy not confirmed"); reading a failing check's log
  (`yanf watch log`); the reviewer's failure step and its skill; fix tasks
  linked with `bug_for` and `yanf new task --bug-for`; marking a failure
  unrelated (`yanf watch note`); and raising a revert proposal for a
  high-impact task (the kind `revert` exists in prd/pm-proposals with no
  applier). No command here reverts.
- **Running `yanf watch` on a schedule.** No current PRD owns it,
  prd/pm-schedule included: a cloud run on a `github` tracker never
  commits (§9.1), so `in-watch → done` made there would be lost. It runs
  from the conductor's run and by hand; a scheduled run needs its own
  intake item.
- **GitLab signals** (pipelines): the driver returns `not-implemented`.
  There is no GitLab project to check against (Q1).
- **Hook rules for `yanf advance`** out of `in-watch` (R3 says what is
  accepted).
- **Tasks merged into a prerequisite's branch**, and tasks that were
  already `done` before the stage was turned on: not watched.
- **"Red since" and flake rates** in `main_health` (the §9.1 example's
  "since 02:14 … 2 of the last 5 runs"): needs run history.
- **Error rates and production metrics:** decided out in §13.8.
- **Mirroring `watch` to a tracker label**, and the `jira` tracker.

## Open Questions

None.
