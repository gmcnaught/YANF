---
name: variants-contracts
title: "Contracts: edge tests that outlive rewrites, required at medium risk and above"
prd: variants-contracts
status: in-progress
created: 2026-12-08T21:10:40Z
updated: 2026-12-09T18:49:53Z
tracker_ref: "120"
---

# Epic: Contracts: edge tests that outlive rewrites, required at medium risk and above

## Overview
Delivers prd/variants-contracts (R1 to R14). A contract names the edge tests a
project must keep. The engine runs them at medium risk and above, and refuses a
change to one unless it was planned and a person approved it.

| Task | Delivers | PRD |
|---|---|---|
| T-154 | A plan approval records its tier and contracts; built first | part of R7 |
| T-137 | The `contract` artifact; `yanf new contract`; activating one; every schema change of this epic | R1, part of R2 and R3 |
| T-138 | `yanf contract list`; the rest of the validate rules; contracts in `yanf start` | R2, R3, part of R11 |
| T-139 | `yanf check --task T --contracts`; evidence that names its suite | R4 to R6 |
| T-140 | The refusals at PASS and at `in-pr`; the pull request's Contracts line | R8, part of R7 and R11 |
| T-141 | The hook rules | R10 |
| T-142 | A declared contract change needs plan approval; retiring a contract | R7, R9, part of R11 |
| T-143 | Skills and charters | R12 |
| T-144 | Documentation | R13 |

**Order.** One chain: T-137 to T-140, then T-142 to T-144. T-154 and T-141
stand alone; T-154 comes first.
The chain starts from T-081, the end of extend-role-overlays.

**Nothing here is in force until a person turns it on.** A contract can't be
activated until a person adds a check under `[feedback.suites.contracts]`.
Two things apply without it: what counts as check evidence (T-139), and from
T-142 a high-risk plan approval that recorded no tier stops counting (Owner's
steps).

**T-154 goes first, ahead of other epics' approvals.** It records what R7 asks an
approval to record; T-142 enforces it. With it in place, no plan has to be approved
twice.

**What later epics can depend on.** One task: T-144, the end of the chain.
Once T-142 has merged, T-142 alone is enough for code. For
prd/variants-decisions, the places to extend:

| For | Where |
|---|---|
| Which tasks need plan approval | `risk.plan_approval` and `risk.awaits_approval` (T-113, T-142) stay the only rule |
| A status only a person's command sets | `GATED` and its refusal text per type (T-137) |
| Fields no agent may set | the before-and-after comparison in `hooks.py` (T-141) |
| A task's contract results | `check.json`'s `suite` and `contracts` (T-139) |

Decisions need nothing in `contracts.py`.

## Approach
**Reuse.** Changed files come from `worktree.branch_files` (T-076), the plan
rule from T-113, the places in the refusal order from T-079. The engine never
runs a command read from a contract file: names only, looked up in `yanf.toml`.

**Interfaces** (later tasks are written against these). `contracts.py` is new:

| Name | Meaning |
|---|---|
| `contracts.suite(config)` (T-138) | `[feedback.suites.contracts]` as name to command, in file order. Never raises: what isn't a table of strings isn't there |
| `contracts.active(repo)` (T-138) | The active contracts, by name |
| `contracts.changes(repo, task)` (T-139) | `None` outside git; else `[{contract, files}]` for the active contracts the task changed. Raises `git` |
| `contracts.approved(config, task)` (T-139) | The names the task declares, its approval lists **and** the log's approval event lists |
| `contracts.undeclared(repo, task)` (T-139) | Names in `changes` that aren't in `approved` |
| `contracts.required(repo, task)` (T-140) | R8: whether a PASS needs the contract checks |

**ADR: T-113 goes first.**
*Context:* R7 changes what a plan approval covers. T-113 (profiles-maintenance)
turns the same test, written out in seven places, into one rule in `risk.py`,
and makes an approval count only if the audit log has it.
*Decision:* T-142 depends on T-113 and extends its two functions. T-142 is the
only task here that needs it, so it comes after T-140 rather than before.
*Alternatives considered:* T-142 first (T-113 would replace its rule, and its
plan doesn't mention contracts); a conflict, either order (two versions of one
gate, and the second builder has to reconcile them); the whole epic after T-113
(five tasks would wait for the profiles chain for nothing).
*Consequences:* between T-140 and T-142 only a high-risk task can change a covered
file, because no other task can be approved yet. No project has an active contract
by then.

**ADR: an approval counts only if the log agrees.**
*Context:* R7 stores `plan_approved_tier` and `plan_approved_contracts` on the
task. By I-047 a line break in an option can write any field.
*Decision:* the approval's log event carries `tier` and `contracts` too, and the
gate needs the field and the event to agree.
*Alternatives considered:* the fields alone, as R7 is worded.
*Consequences:* if the log is lost, what isn't shipped needs approving again.

**Interpretations of the PRD** (for the person approving the plans):
- *The gate comes after the diff check*, not before as in the PRD's size list
  (ADR above). `yanf contract retire` moves to T-142, so that the one task that
  has to wait for the hook's release holds everything the hook guards.
- *`risk.py` changes*, though R14 says it doesn't: T-113 puts the rule there.
- *Branch missing.* R5 and one criterion say the task's `scope` is used, and a
  PASS exits `contract-changed`; Failure Behavior says `no-branch`. In a git
  project a PASS already exits `no-branch` first, so **that criterion won't be
  met as written**. Planned: `yanf check --contracts` uses the scope; PASS and
  `in-pr` are refused either way. An empty scope overlaps every contract.
- *`--only` isn't a default-suite run* (R6), so it saves no evidence (T-139).
  Today one passing check can carry a task to a pull request while the rest of
  the suite fails.
- *`contracts-failing`* comes after `not-checked` in R8's order, and a failing
  contract check already makes the evidence `not-checked`. So it is seen only with
  `--allow-unchecked`.
- *Unrated* (R8) means `impact` or `likelihood` is missing, whatever the stored
  `risk` says, as in T-113.
- *A draft can't be removed.* By R3 a deleted contract file is an error unless it
  was retired, and only an active one can be retired. A draft nobody wants stays.
  An amendment could make `contract-missing` apply only after activation.
- *A re-approval in the terminal clears the earlier chat fields* (T-142).
  Re-approving becomes routine, and the old quote would be shown as its reason.

**Known residual risks** (accepted, or a fix would change the PRD):
- *The hook's retire rule reads text*, so a word the shell puts together
  (T-141 lists the forms) isn't seen.
- *The diff is against the local base branch.* A commit on the local base, or a
  `depends_on` edited to name another task in review, hides a change from it.
  Impact floors have the same limit today.
- *A shell append to the log* can forge an event, as in profiles-maintenance.
- *An unreadable contract file* makes every command fail, and the scope rule
  stop asking, as any unreadable artifact does today.
- *A helper the tests load*, and a path removed with a shell editor: the PRD
  accepts both.

## Raised by T-112
T-138 only: it touches `cli.py` and is medium impact. The other tasks that touch
it (T-137, T-139, T-140, T-142) are high already. None touches `hostcli.py`.

## Contracts
These must keep passing. An implementer may edit only what is named here.
- Every test in `tests/test_hooks*.py` and `tests/test_chat_approvals.py`,
  unchanged (new ones go in `tests/test_hooks_contracts.py`).
- `tests/test_task_contract_m3.py`: T-137 changes the line that fixes `GATED`.
- `tests/test_verify_binding.py`, `tests/test_inpr_binding.py`,
  `tests/test_check_evidence.py`, `tests/test_lifecycle.py`,
  `tests/test_risk_rules.py`, `tests/test_packet_role.py`,
  `tests/test_check_inbox_readiness.py`, `tests/test_worktrees.py`,
  `tests/test_e2e_fixture.py`, and the tests of T-076 to T-079 and T-113,
  unchanged.
- No id in `tests/baseline/test_ids.txt` is removed.
- `tests/test_subprocess_guard.py`: no new entry in `SUBPROCESS_ALLOWANCE` or
  `FROZEN_ALLOWANCE` (a test may start 100 subprocesses).
- Not changed: `hooks/hooks.json`, both `yanf.toml` files, `CLAUDE.md`.
- In a project with no contract, every command's output is as before, except the
  empty `contracts` fields, the evidence of a named-suite or `--only` run, and what
  a plan approval records and needs.
- `yanf check` within its 120-second budget; `yanf validate` clean here.
- The `--json` envelope `{ok, data, errors, next}` and exit codes 0, 1, 2.

## Owner's steps
**Don't approve this epic's plans all at once: leave T-142 out.** Withholding its
approval is what enforces its order (step 5). Until I-046 is fixed, by itself or by
T-113, an agent can get round any withheld approval by moving a task through
`blocked`.

1. **First, before any other high-risk plan in any epic: approve, build and merge
   T-154.** Then bring `main` into the control checkout's branch. When
   this was written 52 high-risk tasks in 11 epics were waiting for approval and
   none had it, so none needs approving twice if this comes first.
2. **From then on, record plan approvals with the checkout's engine**
   (`python3 plugins/yanf/bin/yanf`), in chat too, until a release with T-154
   is installed. Bare `yanf` is the installed 0.4.0, whose approvals record no
   tier. Both call themselves 0.4.0; `plan_approved_tier` in the task's file shows
   that it worked.
3. **Approve T-143 any time.** (T-141 was discarded 2026-12-09 with the other
   hook tasks, so no hook stops an agent hand-editing `plan_approved_tier`,
   `plan_approved_contracts` or `changes_contracts`; once T-142 reads them, a
   pull request that changes those lines is checked by eye. Noted at T-154's
   harness review.)
4. **Approve T-137 once T-081 has merged.** T-096 builds on T-081 too, and two
   tasks on one unmerged parent can't both open a pull request. T-139 and T-140
   can be approved with it.
5. **Approve T-142 only when all of these hold:** T-113, T-140 and T-154
   have merged and the local `main` has all three.
6. **After T-142 merges**, look at `yanf inbox` with the checkout's engine. A plan
   whose approval recorded no tier is held, and the PRD allows no exemption:
   - an `open` or `in-verify` task: approve it again;
   - an `in-progress` one can't be approved (`too-late`) until it is `in-verify`;
   - an `in-pr` one isn't held unless it goes back for fixes; then it is, until
     approved in `in-verify`.
7. **Release once T-144 has merged.** Releases for other epics in between are
   safe, as long as nobody adds `[feedback.suites.contracts]` before this one.
- [ ] **To acknowledge:** the PRD's criterion "with the branch missing … exit 1
      `contract-changed` at PASS" won't be met literally. PASS exits `no-branch`
      first; the task is refused either way.

**To turn it off:** retire each active contract. To go back further, reinstall
the previous release.
