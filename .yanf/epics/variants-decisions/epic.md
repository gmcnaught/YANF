---
name: variants-decisions
title: "Variants and decisions: build two designs of a contested task, compare on evidence, a person picks"
prd: variants-decisions
status: in-progress
created: 2026-12-08T21:24:08Z
updated: 2026-12-08T21:51:09Z
tracker_ref: "130"
---

# Epic: Variants and decisions: build two designs of a contested task, compare on evidence, a person picks

## Overview
Delivers prd/variants-decisions (R1 to R13). For a PRD a person approved as
contested, the architect plans one task twice, as two variants under a decision.
Both are built and verified, the reviewer compares them, a person picks one, and
only that one ships.

| Task | Delivers | PRD |
|---|---|---|
| T-145 | Removing a worktree never takes another's files with it | part of R8 |
| T-146 | The hook rules | R9 |
| T-147 | A PRD approved as contested; the `[stage.plan.variants]` table | R2, R3, R10 |
| T-148 | The `decision` artifact; `yanf new decision`; `--variant-of` | R4, part of R5 |
| T-149 | Tasks that depend on a decision; the validate rules | the rest of R5 |
| T-150 | Variants in `yanf next` and `yanf start`; held until the choice | R6 |
| T-151 | The comparison: `yanf decision`, its action, packet and inbox item | R7 |
| T-152 | The choice | R8 |
| T-153 | Skills and charters; the table in the template | R11, part of R3 |

R12's documentation is written in each task, as the PRD says. Nine tasks: the
PRD's eight, and T-145, a bug that exists today and would have made T-152 too large.

**Order.** T-145 stands alone and is built now. The rest is one chain, T-146 to T-153,
from T-144, the end of variants-contracts. T-152 also depends on T-145, which has merged
long before.

**Nothing here is in force until a person turns it on.** Without a
`[stage.plan.variants]` table no PRD is approved as contested, so no decision can
be made. This repository's table is the owner's to add.

**What later epics can depend on.** One task: T-153, the end of the chain.

## Approach
**Reuse.** A variant is an ordinary task, so `start`, `check`, `review record`
and `forge open` aren't changed for it. The choice goes through `gates.approve`.
Plan approval stays `risk.awaits_approval` (T-113, T-142). The hook rules use
T-141's comparison of a file before and after an edit. Decisions need nothing in
`contracts.py`.

**Interfaces** (later tasks are written against these). `decisions.py` is new. It
imports neither `gates` nor `lifecycle`, so that both can import it.

| Name | Meaning |
|---|---|
| `decisions.settings(config)` (T-147) | `None` without the table, else its five keys with R3's defaults. Raises `YanfError` `bad-config` |
| `decisions.contested(repo, prd)` (T-147) | `None`, or the approved `variant_count` and `max_decisions`. Field and log must agree |
| `decisions.of(repo, task)` (T-148) | The ref of the decision the task is a variant of, or `None`: a decision lists it, or the task's `new` log entry has `variant_of` |
| `decisions.choice(repo, decision)` (T-148) | `None`, a task ref or `"none"`. File and log must agree |
| `deps.prerequisites(task, repo)` (T-149) | The artifacts `depends_on` stands for: a decision with a chosen task gives that task |
| `decisions.ship_refusal(repo, task)` (T-150) | `None`, or the code and message of R6's refusal |
| `decisions.evidence(repo, decision)`, `.stale(…)`, `.comparable(…)` (T-151) | R7's facts; whether the recorded ones are out of date; whether a comparison may be recorded |

**ADR: an approval or a choice counts only if the log agrees.**
*Context:* R2 trusts `approved_contested`, and R6 a `decision-choose` entry "for
the decision". A field can be written by a route the hook doesn't see, and
changing `choice` from one variant to the other after a real choice would leave an
entry in place.
*Decision:* `contested` needs the PRD's last approval event to carry the same
values, with no later move to `draft`. `choice` needs the last `decision-choose`
event to name the same choice, after the decision's last `new` event.
*Alternatives considered:* the fields, and any entry at all, as worded.
*Consequences:* if the log is lost, an unfinished contested PRD is approved again.

**ADR: the choice waits for prd/guardrail-hardening.**
*Context:* a worktree's engine acts on the control checkout, so agents could choose from
the start of T-152's build. What stops them is the installed hook, and the audit log that
T-150 trusts. Both can be got round today: by how the command is spelled (I-044), by a
shell append to the log or another case of its path, and from a deleted directory (I-048).
*Decision:* T-152's plan is approved only once that PRD and T-146 are released and
installed. Its first criteria prove it.
*Alternatives considered:* waiting for I-044's fix alone (leaves the log open); closing
them here (the PRD freezes the rule's logic).
*Consequences:* T-146 to T-151 don't wait for it on their own account: nothing they add
records a choice.

**Interpretations of the PRD** (for the person approving the plans):
- *One decision per contested PRD*, not only per epic (T-148): several epics can
  name one PRD, and the approved cost is per PRD.
- *`contested-undescribed`* also applies to a PRD approved as contested, and not
  to one that merely got the flag after approval (T-147). Otherwise that edit would
  fail everyone's checks, where R2 says it has no effect.
- *"Has a PASS"* in R7 means `in-verify` with a PASS: what can be chosen (T-151).
- *`bad-note`* also covers an HTML comment, which would hide other text (T-151).
- *A hook denies any change of a decision's status by an edit*, `ready` included
  (T-146).
- *The compare action is in `lifecycle.py`*, so T-146 to T-153 are all high impact,
  not seven of eight as in R13. T-112 would have raised T-151 anyway.
- *The template's table moves to the last task* (T-153), so that a release made
  halfway doesn't give new projects half a feature.
- *The branch of a losing variant is kept*, as R8 says. Nothing here deletes one.
- *Three new refusals of the choice* (T-152). `inside-worktree`: the command was run from
  inside the worktree it would remove, which would leave that session in a deleted
  directory. `variant-mismatch` and `variant-shipped-undecided`: a decision edited by hand
  could otherwise get a task discarded that isn't its variant.
- *A chat approval with an assignment or `env` in front is denied* (T-146), for every kind
  of ref. R9 relies on `YANF_UNATTENDED`, which such a command could take off.

**A bug found while planning, fixed in T-145.** `yanf advance … done` and `discarded`
remove a worktree without force, which was thought safe. It can still delete another
worktree or a clone inside it, in an ignored directory; through a symlink, the worktree
the link points to; and, with one git setting, the task's own untracked files. All were
run in a scratch repository.

**Known residual risks** (the PRD accepts the first three):
- *An agent pushing a variant's branch by hand.*
- *A chat choice recorded with no person present.*
- *A write to the log from a script or an interpreter* can forge an event.
  prd/guardrail-hardening denies the plain shell write only.
- *A contested PRD can be named by an unrelated epic.* The epic's `prd` field is
  an agent's to write. It gains that epic the PRD's one decision, no more.

## Raised by T-112
None: every task here that touches `cli.py` is high impact already, and none
touches `hostcli.py`.

## Contracts
These must keep passing. An implementer may edit only what is named here.
- Every test in `tests/test_hooks*.py` and `tests/test_chat_approvals.py`,
  unchanged (new ones go in `tests/test_hooks_decisions.py` and
  `tests/test_hooks_choose.py`).
- `tests/test_task_contract_m3.py`: T-148 changes the line that fixes `GATED`.
- `tests/test_lifecycle.py`, `tests/test_worktrees.py`,
  `tests/test_inpr_binding.py`, `tests/test_verify_binding.py`,
  `tests/test_packet_role.py`, `tests/test_check_inbox_readiness.py`,
  `tests/test_forge_open*.py`, `tests/test_forge_restack.py`,
  `tests/test_e2e_fixture.py`, and the tests of T-073, T-113 and T-137 to T-142,
  unchanged.
- No id in `tests/baseline/test_ids.txt` is removed.
- `tests/test_subprocess_guard.py`: no new entry in `SUBPROCESS_ALLOWANCE` or
  `FROZEN_ALLOWANCE` (a test may start 100 subprocesses).
- Not changed: `risk.py`, `hooks/hooks.json`, this repository's `yanf.toml`,
  `CLAUDE.md`.
- In a project with no decision and no contested PRD, every command's output is as
  before, except the new fields: `contested` in the approval of a PRD, `decision`
  and `sibling_variants` in `yanf start`. And a worktree is kept in the cases T-145
  lists.
- `yanf check` within its 120-second budget; `yanf validate` clean here.
- The `--json` envelope `{ok, data, errors, next}` and exit codes 0, 1, 2.

## Owner's steps
**Before anything else: build T-145.** It needs no approval, depends on nothing and fixes
data loss that can happen today, so it goes ahead of every other epic, and of
prd/guardrail-hardening, whose sequencing is to exempt it.

**Approving once.** From T-142 on, a high-risk plan's approval counts only if it recorded
the tier. T-154 makes it do so. Every task that needs approval here comes after T-144, so
after both: approve with the checkout's engine (`python3 plugins/yanf/bin/yanf`, in chat
too) until a release with T-154 is installed, and nothing needs approving twice.

**A withheld approval only holds once the fix is installed.** T-113 fixes I-046 and part of
I-047 on `main`. Bare `yanf` is the installed plugin, which an agent can still use to start
a task through `blocked`. Only a release closes that.

1. **Approve T-146 once T-144 has merged.** Another epic may build on T-144 too, and two
   tasks on one unmerged parent can't both open a pull request. T-147 to T-151 can be
   approved with it.
2. **Make a release with prd/guardrail-hardening and T-146**, or one for each. Install it
   and restart running sessions.
3. **Approve T-152 only when all of these hold:** T-151 and T-145 have merged, with
   guardrail-hardening on `main` before T-151's branch was cut or merged into it; step 2
   is done; and, **recommended, T-114 is released too.** This repository has chat approvals
   on, and until T-114 nothing stops a session with no person present from recording a
   choice with an invented quote. You may waive that: PRDs and plans have the same gap.
4. **Approve T-153 any time after step 1.**
5. **Release once T-153 has merged.** Releases in between are safe, as long as nobody
   adds `[stage.plan.variants]` before this one.
6. **To use it here**, add the table to `yanf.toml`. Before the first decision, let
   the open task branches that lack T-149's code finish, or merge `main` into those
   that are `in-progress`: `yanf check` runs a branch's own engine, and an older
   one rejects `D-001` in `depends_on`.

**To turn it off:** close open decisions by choosing `none`, then remove the
table. To go back further, reinstall the previous release.
