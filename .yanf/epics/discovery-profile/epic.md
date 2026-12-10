---
name: discovery-profile
title: "Discovery profile: prototype first, then write the PRD from what was learned"
prd: discovery-profile
status: open
created: 2026-12-08T20:53:21Z
updated: 2026-12-08T20:53:21Z
tracker_ref: "35"
---

# Epic: Discovery profile: prototype first, then write the PRD from what was learned

## Overview
Delivers prd/discovery-profile (R1 to R11). For a triaged item with an open
question, an agent builds a throwaway prototype and writes down what it learned.
A PRD may be drafted from that, and the prototype is deleted before planning.

| Task | Delivers | PRD |
|---|---|---|
| T-120 | The `discovery` record; `yanf new discovery` | R1, R2 |
| T-121 | Hook rules: no push and no pull request of a prototype; their docs | R7, part of R11 |
| T-122 | `yanf start --prototype`; reporting | R3, R4 |
| T-123 | `yanf discard` | R5 |
| T-124 | The PRD's link, the refusal to plan, the packet | R6 |
| T-125 | `discover` in `yanf next`; the inbox kind | R8, part of R9 |
| T-126 | The skills; documentation | R10, R11 |
| T-127 | The profile in YANF's `yanf.toml` and in the template | R9 |
| T-136 | A bug under discovery can't be approved | prd/profiles-maintenance M1 |

Nine tasks: the eight the PRD estimated, and T-136. The PRD's last two
(skills, docs) are one here, and the two `yanf.toml` files are a task of their
own, because they have to wait for a release that has the skill.

**Order.** T-121 stands alone, from `main`. The rest is one chain: T-120, then
T-122 to T-127, because two tasks stacked on the same unmerged branch can't both
be opened. T-120 depends on T-075, the end of the profiles epic. T-122 also
depends on T-121, which by then has merged (Owner's steps).

**After both epics: T-136.** The two PRDs keep an
item from being on both paths with two refusals. T-120 has the first: no
discovery for an approved bug. The second, no approval for a bug under
discovery, changes T-114's code, and neither epic needs to wait for the other to
be useful. So it is a task of its own that follows both:
- *What:* approving a bug (`gates.py`) exits 1 `in-discovery` while the item's
  record is live (`discovery.live`), after T-114's `unattended`, `not-a-bug` and
  `not-triaged`. With a `closed` or `discarded` record, or none, it works: the
  same reading of "closed" as T-124's, and the owner's decision there applies
  here. The message names the record and its status, and no command. Plus its
  tests and a line in `docs/cli.md`.
- *Depends on* T-118 and T-126, and the owner approves it after both have merged,
  so it is stacked on neither.
- *Risk:* high impact (`gates.py` floor), medium likelihood.
- *Until then* a bug under discovery can still be approved.

**What later epics can depend on.** One task: T-126. T-127 and T-136
start only after T-126 has merged, and no epic needs them.

## Approach
**Reuse.** Status changes go through `lifecycle.advance`; the stage through
`lifecycle.READINESS` (T-073); the read of origin through
`lifecycle.origin_tip`; the push rule sits inside the existing push check.

**Interfaces** (later tasks are written against these):

| Name | Meaning |
|---|---|
| `discovery.branch(id)` (T-120) | `yanf-proto/<id>`, from the id alone |
| `discovery.find(repo, id)` (T-120) | The item's record, or `None` |
| `discovery.live(repo, id)` (T-120) | The record is `open`, `prototyping` or `reported` |
| `discovery.linked_prds(repo, id)` (T-124) | The PRDs whose `discovery` field names the item |
| `lifecycle.advance(…, command=None)` (T-122) | `"start"` allows `prototyping`, `"discard"` allows `closed` and `discarded`. `yanf advance` never passes it |

`discovery.py` is new. It imports neither `gates` nor `lifecycle`, so that they
can import it; the commands that need both are in `cli.py`. `hooks.py` doesn't
import it.

**ADR: the hook rules are released before a prototype can exist.**
*Context:* a worktree's engine acts on the control checkout, but hooks run from
the installed plugin. From the start of T-122's build an agent could create a
prototype branch, and push it.
*Decision:* T-121 needs no other task and is built first. T-122's plan approval
waits until a release with T-121 is installed, and its first criterion proves
that it is.
*Alternatives considered:* the rules in the same task as the command (they would
protect nothing while it is built).
*Consequences:* one release in the middle of the epic. The wait is only as good
as plan approval, so I-046 and I-047, which get round it, are fixed first.

**ADR: a new artifact type, so older branches keep passing.**
*Context:* `yanf check` runs a branch's own engine on the control checkout's
state. watch-stage adds a status to tasks, which older engines reject.
*Decision:* this epic adds no status to an existing type. Records are a type of
their own, in a directory of their own.
*Consequences:* an older `Repo.scan` doesn't read the directory, `yanf validate`
ignores a PRD's unknown `discovery` field, and `yanf components` gives at most a
warning for the profile. So nothing has to be merged into open branches. An older
engine doesn't enforce the new refusals either, which matters for the installed
`yanf` until the second release.

**For the owner to decide:**
- **Before approving T-121: `gh stack`.** Inside a prototype's worktree, `gh
  stack` with `submit`, `push`, `sync` or `link` can push the branch or open a
  pull request for it. R7 doesn't list it, and no hook stops it; the `run` skill
  forbids agents every `gh stack` command.
  - *The reviewer recommends* amending R7 so that the pull request rule denies
    those four too, under the same second condition. `yanf forge open` runs `gh
    stack` itself, out of the hook's sight, and isn't affected. T-121 says where
    the change goes.
  - *R7 as it is* (planned): the route stays open, and branch protection covers
    it.
- **T-136: discard it (recommended), or move its refusal.** T-136 refuses
  `yanf gate approve` for a bug under discovery. That bug-approval command is
  no longer built: after prd/profiles-maintenance's re-plan (2026-12-08) you
  approve a bug by adding the `yanf-fix` label to its GitHub issue, and the
  intake item is created on the runner from the issue, where no discovery
  record exists. You wouldn't label a bug you have under discovery, so the
  refusal guards a step that no longer happens. T-136 is still `open`, with
  `depends_on: [T-118, T-126]`; nothing else depends on it.
  - *Recommended:* discard T-136
    (`yanf advance T-136 discarded --why "…"`). The other half of R2, T-120's
    "no discovery for an approved bug", is unaffected.
  - *Alternative:* keep the second refusal by moving it into
    prd/profiles-maintenance T-115's `yanf new task --intake`: refuse
    `in-discovery` when the intake item has a live discovery record, looking
    the record up by the issue's `source` URL or its `yanf-ref` label (the
    runner's intake item is new, so its id won't match a local record). T-136
    would be rewritten to that, scoped to T-115's code instead of `gates.py`,
    with `depends_on: [T-115, T-126]`. It only works where the discovery
    record is visible, which on the maintenance runner means on `main`.
- **With T-124's approval: does a discarded prototype hold up planning?** Planned:
  no; `discarded` counts as gone, as `closed` does, here and in
  T-136. Both PRDs literally say "closed". Taken literally, a record that was
  discarded has to be reopened, started, reported and discarded again before its
  PRD can be planned or its bug approved.

**Interpretations of the PRD** (for the person approving the plans):
- *Reopening a discarded record* has the conditions of creating one (T-120).
  Without them an item could be on both paths.
- *An item that doesn't exist* is `not-found`, as Failure Behavior says, not
  R2's `bad-state`.
- *`reported` with no worktree* is `no-worktree`, and on another branch
  `worktree-mismatch` (T-122). R4 gives no code for them.
- *The task base refusal* (T-122) also covers a base that comes from a
  prerequisite's `branch` field, and the task's own `branch`.
- *Discard refuses more than R5 says*, always before removing anything (T-123):
  a record that would be invalid in its new status; a path that isn't exactly
  the prototype's worktree; another worktree inside it; and a caller whose own
  directory is inside it, because hooks don't work in a deleted directory
  (I-048).
- *`prototype-live` also looks at the PRD's `intake` field*, and at whether the
  branch or worktree is still there (T-124). R6 reads only the record's status,
  which an agent can edit.
- *`next` of `prototype-live`* depends on the record's status (T-124). R6's plain
  `yanf discard` works only for a `reported` one. So `plan-epic` runs it only
  then (T-126).
- *The hook rules are wider than R7's wording* in ways that only deny more
  (T-121): spelling, letter case, and a prototype worktree anywhere on disk.
- *`discovery-reported` sorts right after `approve-plan`* (T-125). R8 says
  immediately before `approve-fix`, which prd/profiles-maintenance sorts last.

**Known residual risks** (accepted, or a fix would change the PRD):
- *R7's own list*: a push by sha, a `cd` the text doesn't show, a renamed
  branch, and the routes design §8 lists.
- *An agent can still get past `prototype-live`* by creating the PRD without
  `--intake`, or by removing both of its fields. What it gains is a prototype
  that outlives planning; the PRD's approval, verify and the merge are
  unaffected.
- *Discard can't see other sessions.* One that is inside the worktree when it is
  removed loses its hooks until I-048 is fixed.

## Raised by T-112
None. Every task here that touches `cli.py` (T-120, T-122, T-123, T-124) is high
impact already, and none touches `hostcli.py`. Once T-112 has merged, its rule
adds the `harness-engineer` step of T-123 and T-124.

## Contracts
These must keep passing. An implementer may edit only what is named here.
- Every test in `tests/test_hooks*.py` and `tests/test_chat_approvals.py`,
  unchanged, `tests/test_hooks_push.py` above all (new ones go in
  `tests/test_hooks_prototype.py`).
- `tests/test_lifecycle.py`, `tests/test_worktrees.py`,
  `tests/test_task_contract_m3.py`, `tests/test_packet_role.py`,
  `tests/test_check_inbox_readiness.py`, `tests/test_report_digest.py`,
  `tests/test_hostcli.py`, `tests/test_forge_open*.py`, unchanged.
- The profiles epic's `tests/test_profiles_*.py`, unchanged.
- The test that `cli.COMMANDS` and `components.KNOWN_SCRIPTS` match.
- `tests/test_subprocess_guard.py`: no new entry in `SUBPROCESS_ALLOWANCE` or
  `FROZEN_ALLOWANCE` (a test may start 100 subprocesses).
- Nothing here writes to the tracker, the code host or a remote. The one host
  call is the read of origin in `yanf discard`.
- Not changed: `gates.py` (but for T-136), `risk.py`,
  `hooks/hooks.json`, `hostcli.py`, `forge/`, every agent file, `.claude/`,
  `CLAUDE.md`.
- In a project with no discovery record, every command prints what it did before,
  except that `yanf new prd --intake` refuses a value that isn't an intake id.
- `yanf check` within its 120-second budget.
- The `--json` envelope `{ok, data, errors, next}` and exit codes 0, 1, 2.

## Owner's steps
1. **Decide about `gh stack`** (above), amending R7 if you want it. **Then
   approve T-121.**
2. **First release: once T-121 has merged**, within the other epics' limits: not
   between the merges of T-079 and T-081, nor of T-072 and T-075. Update the
   plugins and restart running sessions. Any release that contains T-121 will do.
3. **Approve T-120 once T-075 has merged.** Other epics also build on T-075, and
   two tasks on one unmerged parent can't both open a pull request.
4. **Have I-046 and I-047 fixed**, and merged. Until then an agent can start a
   task without its plan approval, or its dependencies, by way of `blocked`, or
   forge the approval.
5. **Approve T-122 only after steps 2 and 4.** Approve T-123 and T-125 any time,
   and T-124 with the decision above.
6. **Second release: once T-126 has merged**, within the same limits. Update and
   restart again.
7. **Then approve T-127.**
8. **Decide about T-136** (above): discard it, or have it rewritten onto
   T-115 and approve it once T-115 and T-126 have both merged.
- [ ] **Owner's check (the PRD's last criterion), after T-127 merges:** create a
      record for one triaged item and run `/yanf:run profile:discovery`. The
      record reaches `reported` with five filled sections; `git ls-remote origin
      'refs/heads/yanf-proto/*'` prints nothing; after `yanf discard` the
      worktree and the local branch are gone.

**To turn it off again:** discard the live prototypes, then revert T-127's pull
request. Keep the hook rules: to remove those too, revert T-121 and reinstall the
release before it.
