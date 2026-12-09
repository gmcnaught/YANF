---
name: watch-stage
title: "Watch stage: follow a merged task's CI on main and report main's health"
prd: watch-stage
status: open
created: 2026-12-08T20:14:44Z
updated: 2026-12-08T20:14:44Z
tracker_ref: "140"
---

# Epic: Watch stage: follow a merged task's CI on main and report main's health

## Overview
Delivers prd/watch-stage (R1 to R10). After a pull request merges, its task is
`in-watch` until CI for the merge commit passes or time runs out. A failure
goes to `yanf inbox`, and the digest reports the health of `main`.

| Task | Delivers | PRD |
|---|---|---|
| T-088 | The `in-watch` status: contract, transitions, `yanf next` | R2, R3 |
| T-089 | Hook rules: no agent acknowledges an item or edits the record; their docs | R7 |
| T-090 | Driver calls: the merge commit of a pull request, CI for a commit | R4 |
| T-091 | `yanf watch`, its configuration and its record | R1, R6 |
| T-092 | `yanf forge restack` moves a merged task into the watch | R5 |
| T-093 | The two inbox kinds; `main_health` | R7, R8 |
| T-094 | The `run` and `pm-pass` skills; documentation | R8, R10 |
| T-095 | `yanf watch ack`; the template | R1, R7 |
| T-104 | YANF's own `yanf.toml` | R10 |

**Order.** T-089 stands alone, from `main`. The rest is one chain: T-088,
T-090, T-091, T-092, T-093, T-094, T-095, T-104. The
chain is linear because two tasks stacked on the same unmerged branch can't both be opened. T-090 doesn't
need T-088's code; it follows it so that T-091, which needs both, gets both
from one parent.

**T-104 turns the watch stage on for YANF.** It depends on T-095, and its scope
is `yanf.toml` only: `"watch"` in `stages`, after
`"ship"`, and a `[stage.watch]` with `script = "yanf watch"` and nothing else.
High risk (`yanf.toml` floor). The owner approves its plan after the second
release (Owner's steps).

That makes nine tasks where the PRD estimated eight. Turning the stage on has
to wait until the installed `yanf` has `ack`, which the inbox items name. And
it must be possible to revert it without removing `ack` while items remain.

**What later epics can depend on.** One task: T-095. T-104 can't collide with
it, because it starts only after T-095 has been released, and no epic needs
T-104.
Once T-094 has merged, T-094 alone is enough for anything except `yanf watch
ack`. No planned PRD needs this epic's code; prd/pm-schedule edits the same
skill and docs as T-094, which is a conflict, not a dependency.

## Approach
**Reuse.** Status changes go through `lifecycle.advance`. The stage registers
in `lifecycle.READINESS` (T-073). Host calls go through the code-host driver
and `hostcli`; check states through `github._check_ci` and `base.combine_ci`.
The hook protects the record with the rule that protects `check.json`.

**Two changes from the PRD's list of eight tasks.**
- *The inbox kinds move to the digest task (T-093), and `yanf watch ack` to
  the last (T-095).* A worktree's engine acts on the control checkout's
  state, so agents could run `ack` as soon as its build starts. Only T-089's
  hook stops them, and hooks run from the installed plugin. `ack` therefore
  waits for a release, and nothing else should wait with it.
- *YANF's `yanf.toml` waits for a second release*, with T-094 and T-095. With
  the stage on, `yanf next` offers a `watch` action for as long as CI is
  pending. The `run` skill installed before T-094 would repeat it without
  end.

**Interfaces** (later tasks are written against these):

| Name | Meaning |
|---|---|
| `lifecycle.watch_on(config)` (T-088) | True when the base `[lifecycle].stages` is a list that holds `"watch"`. Ignores the selected profile. Never raises |
| `driver.commit_ci(ref)` (T-090) | `{"sha", "ci", "checks", "truncated"}`; `ci` is one of `base.CI_STATES` |
| `watch.settings(config)` (T-091) | R1's values with defaults. Raises `YanfError` `bad-config` |
| `watch.start(task, sha, merged_at)` (T-091) | Writes a new record for a task entering the watch |
| `watch.read_record(task)` (T-091) | The record as a dict with every key present and of the right type, or `None` when it is missing or unreadable. Never raises |
| `watch.state_of(task)` (T-091) | The task's watch state: the record's `state`, or the task's `watch` field when there is no usable record, or `None`. Never raises |
| `watch.CI_WORDS` (T-091) | The driver's CI words to the watch's: `success` to `passed`, `failure` to `failed`, the other two unchanged |

**ADR: a selected profile doesn't turn the watch off.**
*Context:* `Config.stages` returns the selected profile's list (T-071). A
profile for bug fixes may well leave `watch` out.
*Decision:* whether the stage is on is read from the base
`[lifecycle].stages`, as R1 says. A profile only decides whether `yanf next`
offers the action.
*Alternatives considered:* the profile's list (a restack run under that
profile would send merged tasks to `done`, unwatched, without saying so).
*Consequences:* `watch_on` reads `config.raw`, not `config.stages`.

**ADR: the record is trusted over the task's fields.**
*Context:* R3 and the PRD's Abuse section say that no agent clears an item.
Agents may edit a task's file, so `watch: passed` or another `merge_commit`
written there would clear one.
*Decision:* hooks keep agents off `watch.json` (T-089), and the engine takes
the commit and the state from it. The fields are written for people and for
`yanf validate`, and are read only when there is no usable record.
*Alternatives considered:* a hook rule for the fields (the PRD has none, and
an edit to a task file would have to be replayed to judge it).
*Consequences:* T-089 also denies replacing or deleting the record, because
without it the fields count again.

**Interpretations of the PRD** (for the person approving the plans):
- *A pending read of a `done` task* leaves its `watch` value and its record
  alone. Read literally, R6 would set `failed` to `pending` on a `done` task
  while a check reruns; the item would vanish and the task could never be
  read again. R3 says only a passing read or an acknowledgement clears it.
- *`ci_grace` not set, `timeout` under 10 minutes:* the default grace is the
  shorter of the two, so a valid `timeout` alone is never `bad-config`.
- *`yanf watch ack` with the stage off* works. Items outlive the stage, so
  there has to be a way to clear them.
- *The digest* reads no `[stage.watch]` key, so a bad value there can't stop
  it, and `ci = false` doesn't change it.
- *A profile's `epics`* limits `watch` actions as it limits the other task
  stages. prd/profiles lists five stages because `watch` didn't exist.
- *The label.* `yanf tracker sync` creates every status label up front, so
  each GitHub project gets an unused `yanf:Merged` label on its next sync,
  with the stage on or off. That slightly contradicts the PRD's "projects
  without the stage … see no change". The Jira map gets no entry (out of
  scope).
- *The digest line about `main`* holds counts, refs and a short sha, not
  check names: anyone with write access writes those, and the digest is
  public.

**For the owner to decide** (nothing here waits for it):
- *Stacked pull requests merged in one step.* In the yanf-scratch repository,
  GitHub gave both pull requests the same merge commit, and the upper one's
  base stayed the lower one's branch. Under R5 the lower task is watched and
  the upper goes to `done`, unwatched.
  - R5 as written (planned, and the reviewer's recommendation): the lower
    task still raises the item if that commit fails.
  - Also watch a dependent that shares its parent's merge commit: one more
    condition in T-092, but the PRD's Out of Scope excludes it.

**Known residual risks** (accepted; a fix would change the PRD):
- *The hook doesn't see every route to the record.* Copying or deleting the
  directory that holds it, or a script file that does, isn't caught. The same
  is true of `check.json`.
- *A rerun in progress hides a failure.* While it runs, an `in-watch` task
  reads `pending`. Advanced to `done` by hand at that moment, it keeps
  `pending`, has no item and isn't read again.
- *A commit can pass early.* If one workflow finishes before another has
  registered its checks, what is there has passed.
- *Cancelled checks count as failed*, as in `yanf forge status` today. This
  repository's `release` workflow may cancel a queued run when merges follow
  each other quickly.

## Contracts
These must keep passing. An implementer may edit only what is named here.
- `tests/test_forge_restack.py`, unchanged: with the stage off, restack is as
  before.
- Every test in `tests/test_hooks*.py` and `tests/test_chat_approvals.py`,
  unchanged (new ones go in `tests/test_hooks_watch.py`).
- `tests/test_lifecycle.py`, `tests/test_inpr_binding.py`,
  `tests/test_verify_binding.py`, `tests/test_forge_open*.py`,
  `tests/test_tracker_*.py`, `tests/test_check_inbox_readiness.py`, unchanged.
- `tests/test_task_contract_m3.py`: T-088 updates the cases that list the
  task schema's values, for R2's additions only.
- `tests/test_forge_drivers.py`: T-090 adds the merge commit to the expected
  `gh pr view` call and results.
- `tests/test_hostcli.py`: T-090 adds its caller to `RAW_CALLS`.
- `tests/test_report_digest.py`: T-093 updates the expected `main_health` and
  the list of headings. The digest's key set is unchanged.
- The test that `cli.COMMANDS` and `components.KNOWN_SCRIPTS` match.
- `tests/test_subprocess_guard.py`: no new entry in `SUBPROCESS_ALLOWANCE` or
  `FROZEN_ALLOWANCE` (a test may start 100 subprocesses).
- The driver has no merge method and no push method, and every host call this
  epic adds is a read.
- Not changed: `gates.py`, `risk.py`, `hooks/hooks.json`, any agent file,
  permission settings, `CLAUDE.md`.
- `yanf check` within its 120-second budget.
- The `--json` envelope `{ok, data, errors, next}` and exit codes 0, 1, 2.

## Owner's steps
1. **Approve T-088's plan once T-075 has merged.** Other epics may also build
   on T-075. If two do while it is unmerged, the second can't open its pull
   request.
2. **First release: once T-089 has merged.** Update the plugins and restart
   running sessions. Other epics limit when any release may be made: not
   between the merges of T-079 and T-081 (extend-role-overlays), and not
   between those of T-072 and T-075 (profiles).
3. **Then approve T-095's plan.**
4. **Second release: once T-094 and T-095 have merged**, within the same
   limits. Update and restart again.
5. **Then approve T-104's plan**, which turns the stage on.
6. **Before merging that task, look at the open branches that lack T-088's
   code.** `yanf check` runs a branch's own engine on the control checkout's
   state, and an older engine rejects the status `in-watch`. Its checks fail
   only while some task is in that status.
   - List them: `git branch --no-contains <T-088's merge> --list 'yanf/*'`.
     The branches of finished tasks are in the list too; ignore those.
   - Merge `main` only into branches whose task is `in-progress`. For a task
     that is `in-verify` or `in-pr`, that would move the branch off its
     verified commit; let it finish instead.
   - If `validate` then fails on `in-watch`, run `yanf watch` and check again.
- [ ] **Owner's check (the PRD's last criterion), after T-104
      merges:** the next merged task is `in-watch` after `yanf forge restack`;
      once the `test` workflow has finished, `yanf watch` moves it to `done`
      with `ci.state: passed`; `yanf report digest --json` shows
      `main_health.source: github`, `ci: passed` and the tip of `main`.

**To turn it off again:** revert T-104's pull request, then move
each `in-watch` task on with `yanf advance <task> done --why "…"`. `yanf watch
ack` still clears what is in the inbox. Revert T-088 only after that: the
older engine rejects the status.
