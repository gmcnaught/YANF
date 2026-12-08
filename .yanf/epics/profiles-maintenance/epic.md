---
name: profiles-maintenance
title: "Maintenance profile: approved low-risk bugs go to a pull request without a prompt"
prd: profiles-maintenance
status: open
created: 2026-12-08T20:41:43Z
updated: 2026-12-08T20:41:43Z
tracker_ref: "94"
---

# Epic: Maintenance profile: approved low-risk bugs go to a pull request without a prompt

## Overview
Delivers prd/profiles-maintenance (M1 to M9). A person approves a triaged bug.
A scheduled session with nobody watching plans, builds and verifies the fix and
opens its pull request; a person merges it.

| Task | Delivers | PRD |
|---|---|---|
| T-113 | One rule for which tasks need plan approval; held at build and at ship | M4, part of M2 |
| T-114 | Approving a bug; `approved_sha`; the unattended refusal; the packet | M1 |
| T-115 | `yanf new task --intake`; validation; the pull request's line | M3, part of M2 |
| T-116 | The `fix` stage; `approve-fix` items; the end-to-end test | M5, M6, part of M2 |
| T-117 | The `plan-fix` skill; unattended runs; the `intake` and `open-pr` skills | M4 to M7 |
| T-118 | The scheduled session's command and settings; the template; documentation | M7 to M9 |
| T-119 | YANF's own `yanf.toml` | M7 |

**From an approved bug to a pull request** (the M4 milestone's "a low-risk bug
goes to a pull request unprompted"):

| Step | Who | Built by |
|---|---|---|
| A person approves the bug | owner | T-114; asked for by T-116's inbox item and T-117's triage text |
| A schedule starts `/yanf:run profile:maintenance unattended` | cron or launchd | T-118 (command, settings), T-119 (profile), T-117 (argument) |
| `yanf next` offers `fix` | engine | T-116 |
| The bug becomes one rated task | architect | T-117 (skill), T-115 (command) |
| `sync`, `build`, `verify` | as today | profiles epic; T-113 holds a task above the eligible tier |
| `yanf forge open` | conductor | as today; T-113 holds a task whose rating was raised |
| `review-pr` in `yanf inbox` | owner merges | as today |

T-116's end-to-end test covers it from the approval on, without a model or a
schedule. The owner's check (a) covers the rest.

**Order.** One chain, T-113 to T-119, because two tasks stacked on the same
unmerged branch can't both be opened. T-113 depends on T-075, the end of the
profiles epic.

**What later epics can depend on.** One task: T-118. T-119 starts only after
T-118 is released, and no epic needs it. M1's `in-discovery` refusal is a task of
the discovery-profile epic, which depends on T-118.

## Approach
**Reuse.** Approval goes through `gates.approve` and the hook rules that guard
it; status changes through `lifecycle.advance`; the stage through
`lifecycle.READINESS` (T-073); pull requests through `yanf forge open`. Nothing
here pushes, merges or changes a hook.

**Interfaces** (later tasks are written against these):

| Name | Meaning |
|---|---|
| `Config.maintenance` (T-113) | `None`, or `epic`, `prd`, `max_open`. Base config only. Raises `YanfError` `bad-config` |
| `risk.plan_approval(config, task)` (T-113) | `"high-risk"`, `"maintenance"` or `None` |
| `risk.awaits_approval(config, task)` (T-113) | It needs a plan approval and lacks the field or the log event |
| `log.last_approval(config, ref)` (T-113) | The last `gate-approve` event for a ref, or `None`. Skips bad lines |
| `maintenance.text_sha(item)` (T-114) | M1's SHA-256 of an item's text |
| `maintenance.approval(repo, item)` (T-114) | `{approved, current, by, at, via}`: `approved` is field and log, not withdrawn; `current` is also the same text. Never raises for a bad item or log line |

`maintenance.py` is new. It imports neither `gates` nor `lifecycle`, which
import it.

**ADR: what stops an unattended approval.**
*Context:* a session nobody watches reads text that strangers wrote. The hook
allows a main conversation to record a chat approval, and I-044 shows spellings
the hook misses.
*Decision:* three independent refusals: the engine's, when `YANF_UNATTENDED` is
set (T-114); the session's deny list (T-118); the conductor's rule (T-117). The
engine's doesn't depend on how the command is spelled.
*Alternatives considered:* a hook rule (the PRD rules it out).
*Consequences:* code that `yanf check` runs can get round all three (residual
risks). In attended sessions, where the variable isn't set, the hook alone
stops a subagent, so T-114 waits for I-044's fix.

**ADR: an approval counts only if the log has it too.**
*Context:* hooks keep agents off `approved_by`, not off `approved_sha`, and the
PRD leaves `hooks.py` alone. An agent could change an approved bug's text and
its sha together, copy the file to a new id, or restore a withdrawn approval
from git. And by I-047 a line break in `--why` writes any field at all.
*Decision:* every approval this epic relies on (a bug's, a task plan's, the
maintenance PRD's) also needs its `gate-approve` log event. For a bug the event
carries the sha, and a later withdrawal cancels it.
*Alternatives considered:* the fields alone, as M1 is worded (leaves every one
of those routes open).
*Consequences:* if the log is lost, whatever isn't built yet needs approving
again. The log is JSON, so a line break can't forge an event.

**Interpretations of the PRD** (for the person approving the plans):
- *M1's Description is the raw text* (T-114). The engine's usual reading drops
  HTML comments, so an agent could be given text the hash doesn't cover. Other
  sections of an item aren't covered; the packet says so, and `plan-fix` reads
  the packet.
- *The log check* above goes beyond M1's wording.
- *Two validation errors beyond M3's* (T-115): a maintenance task whose bug
  nobody approved, or that shares its bug with another. Without them a task
  file written by hand needs no approval, against "only a person's approval
  makes a bug eligible".
- *`in-progress` is gated from `open` and `blocked`* (T-113). Today a task
  reaches it unapproved through `blocked`. It isn't gated from `in-verify`,
  where it would stop a FAIL from being recorded.
- *M4 without a `[maintenance]` table:* M2 says M4 then doesn't apply, and M4's
  own text covers every high-risk task. The holds apply to high-risk tasks
  everywhere; the tiers only with the table.
- *`usage` from `yanf new task --intake` exits 1*, as M3 says, not 2.
- *A profile's `epics`* limits `fix` too.
- *A `fix` action runs once per item in a run* (T-117). One that fails is
  offered again, and the conductor would repeat it without end.
- *Extra deny entries* (T-118) beyond M8's list, so that M8's own limits hold.
- *An interrupted run is resumed* (T-116, T-117). The PRD doesn't say what
  happens to a task left `in-progress` or half planned; nothing would pick it
  up again.
- *The run's approvals are compared before and after* (T-118): detection, for
  the question below.

**For the owner to decide, before approving T-119: which account the scheduled
run uses.** `yanf check` runs code the implementer wrote, outside the session's
permission rules and as the same user. Misled, it could write an approval and
its log event directly, or merge with your `gh` login: the ruleset on `main`
requires a pull request but **0 approvals**. So the PRD's "three ways, each
sufficient" doesn't hold on this route, and no task here can close it. (Letting
only a terminal approve would end chat approvals.)
- *The reviewer's recommendation:* before the schedule is turned on, run it as a
  separate OS user with a bot GitHub account, and require one approval on
  `main`. The bot opens the pull requests, so you can approve them.
- *As the PRD has it:* your own user and account. What limits it then is that a
  person approved the bug's text, and T-118's comparison after the run.

**Known residual risks** (accepted, or a fix would change the PRD):
- *The log isn't protected from a shell append*, so a forged event is possible
  for an agent that also copies an approved file. The scheduled session's
  settings don't allow it; an attended one's may.
- *The text can change between the packet and the approval*, which covers what
  the file says at that moment.
- *An approval given at medium tier* still counts if the rating is later raised
  to high.
- *Restack* pushes branches stacked on a merged maintenance task, so M8's "the
  only push" holds only while no other task depends on one.
- *The inbox and the public digest get one item per triaged bug.* Here that is
  about 12 at once; the titles are already public in this repository.

## Raised by T-112
None. The tasks that touch `cli.py` (T-113 to T-116) are high impact already,
and none touches `hostcli.py`. Once T-112 has merged, its rule adds T-115's
`harness-engineer` step.

## Contracts
These must keep passing. An implementer may edit only what is named here.
- Every test in `tests/test_hooks*.py` and `tests/test_chat_approvals.py`,
  unchanged (new ones go in `tests/test_hooks_intake.py`).
- `tests/test_task_contract_m3.py`: T-114 changes the line that says the intake
  schema has no typed fields.
- `tests/helpers.py`: T-114 adds `YANF_UNATTENDED` to the variables it clears;
  nothing else.
- `tests/test_lifecycle.py`, `tests/test_risk_rules.py`,
  `tests/test_packet_role.py`, `tests/test_check_inbox_readiness.py`,
  `tests/test_verify_binding.py`, `tests/test_inpr_binding.py`,
  `tests/test_check_evidence.py`, `tests/test_forge_open*.py`,
  `tests/test_report_digest.py`, `tests/test_e2e_fixture.py` and the profiles
  epic's `tests/test_profiles_*.py`, unchanged.
- `tests/test_subprocess_guard.py`: no new entry in `SUBPROCESS_ALLOWANCE` or
  `FROZEN_ALLOWANCE` (a test may start 100 subprocesses).
- Not changed: `hooks.py`, `hooks/hooks.json`, `hostcli.py`, `forge/`, every
  agent file, `.claude/`, `CLAUDE.md`.
- In a project with no `[maintenance]` table, every command's output is as
  before, except T-113's holds on unapproved high-risk tasks, its `depends_on`
  check from `blocked` and its handling of line breaks, the approval and packet of a bug, and the unattended refusal.
- `tests/test_frontmatter.py`, unchanged.
- `yanf check` within its 120-second budget.
- The `--json` envelope `{ok, data, errors, next}` and exit codes 0, 1, 2.

## Owner's steps
0. **Fix I-047 ahead of this epic.** It is a bug today: any agent can write an
   approval field through a line break in `--why`. T-113 carries the fix in case
   it hasn't been made, but nothing protects the other epics until then.
1. **Approve T-113's plan once T-075 has merged.** Two other epics also build
   on T-075, and two tasks on one unmerged parent can't both open a pull
   request. T-113 closes I-046 in full: moving a task through `blocked` skips
   plan approval and `depends_on` today, and T-113 checks both.
2. **Approve T-114's plan only after I-044's fix is merged, released and
   installed, and T-113 has merged.** Its branch has to start from a `main` with
   the fix, because it tests the hook as it is there. It goes `blocked` if a
   spelling it lists still gets through. Approve T-115 to T-118 any time.
3. **Release once T-118 has merged**, within the other epics' limits: not
   between the merges of T-079 and T-081, nor of T-072 and T-075. Update the
   plugins and restart running sessions.
4. **Decide which account the run uses** (above), and set it up. **Then approve
   T-119's plan.** If T-120 has merged by then, first wait until the
   discovery-profile task that adds the `in-discovery` refusal is merged,
   released and installed. Otherwise one bug could be in discovery and in
   maintenance at once.
5. **After T-119 merges:** bring `main` into the control checkout's branch; the
   engine reads `yanf.toml` there. Write `prd/maintenance` (what counts as a
   maintenance fix here) and approve it. Approve one test-only bug: I-020,
   I-021 or I-025. Install the settings file, the script and the schedule as
   `docs/maintenance.md` says. Check that your own Claude Code settings don't
   add permissions to that session.
- [ ] **Owner's check: logins.** Started by cron or launchd, with nobody logged
      in at the screen if it is to run that way, `claude` and `gh` both find
      their logins. They may be in the macOS keychain; nobody has tried it.
- [ ] **Owner's check (b), before the schedule is turned on:** the PRD's
      attempt to approve a second bug from a headless session is denied and
      leaves no `approved_by`. Try it as well with an option between the two
      command words, and with `YANF_UNATTENDED=` in front.
- [ ] **Owner's check (a):** the scheduled run ends with the bug's pull request
      open and a `review-pr` item; nothing was merged, and no other epic's task
      moved.

**To turn it off:** remove the schedule. That is enough. To go further, finish
or discard the open maintenance tasks, then revert T-119's pull request.
