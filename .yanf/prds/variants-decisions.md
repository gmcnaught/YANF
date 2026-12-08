---
name: variants-decisions
title: "Variants and decisions: build two designs of a contested task, compare on evidence, a person picks"
status: approved
created: 2026-12-08T17:44:31Z
updated: 2026-12-08T19:40:58Z
approved_by: Grant McNaught
approved_at: 2026-12-08T19:40:58Z
approved_via: chat
approved_quote: approve all 13 PRDs
---

# PRD: Variants and decisions: build two designs of a contested task, compare on evidence, a person picks

## Summary

Second half of M5's "variants + decisions, contracts" (design §12), for the
owner of a YANF project and the roles that plan, build and verify in it.
When a person approves a PRD marked `contested`, the architect may plan the
contested task as two variant tasks under one `decision` artifact
(`.yanf/epics/<name>/decisions/D-NNN.md`, §5). Each variant is built and
verified in its own worktree and branch, the reviewer role records a
comparison on evidence the engine computes, and a person picks with
`yanf gate approve D-NNN --choose T-NNN`. Only the chosen variant is
shipped by the engine (§13.1); the other is discarded by the choice. Cost:
one extra build run, one extra verify run and one compare run per contested
PRD, shown on the PRD approval packet before anything is planned. Why now:
§6, §8.1, §3.1 and `docs/habits.md` (habit 5) all describe variants and
decisions and the engine has none of it. This PRD is the second half of the
original variants/contracts slice: it shares `schemas.py`, `lifecycle.py`,
`gates.py` and the approval-field hook rule with prd/variants-contracts,
and whichever epic is planned later rebases on the other. It follows the
gate fixed in that PRD's Out of Scope note (`choice` and `chosen_by` are
written only by a person's command, as `approved_by` is). It uses that
PRD's plan-gate function, `changes_contracts` field and `contracts` /
`suite` evidence fields where they exist and requires none of them.

## Problem

- **There is no decision artifact.** `schemas.SCHEMAS` has `intake`, `prd`,
  `epic`, `task`, `verify`; `Repo.scan` (`artifacts.py`) reads no
  `decisions/` directory; no command writes one. §5 lists it.
- **`[stage.plan.variants]` is read by nothing.** No file under
  `plugins/yanf/lib/`, `plugins/yanf-sdlc/` or `plugins/yanf/templates/`
  contains `variants` or `contested` (grep). The `prd` schema has no
  `contested` field, so §6's `when = "prd.contested"` and §8.1's "PRD
  `contested` flag" signal have nothing to read.
- **The roles are promised work they cannot do.** §3.1 gives the architect
  "variant briefs" and the reviewer "decision artifacts comparing
  variants". The reviewer's only write path is `yanf review record`, which
  records one PASS or FAIL for one task (`cli.cmd_review`). The plan-epic,
  build and verify skills do not mention variants.
- **Nothing holds a task back for a person's choice.** The only human
  gates in the engine are PRD approval and plan approval for a high tier
  (`gates.py`); a verified task is offered for ship at once
  (`lifecycle.next_actions`). Two builds of the same task today are two
  ordinary tasks, and both would be offered a pull request.
- **A contested design is settled without evidence today.** The architect
  picks one design in the epic's `## Approach` prose and the other is never
  built. The project owner carries this: the first evidence about the
  choice is the pull request.
- **The documents disagree on the setting.** `docs/habits.md` writes
  `variants = N`; §6 writes a `[stage.plan.variants]` table with `count`.
  §4 lists `yanf discard`, which is not in `cli.COMMANDS`.

No user ticket exists; the evidence is the code and documents named above
and the M5 row of §12 (intake I-003). This repository has not yet had a PRD
its owner called contested, so there is no measured cost of the gap.

## Users

- **The project owner.** Marks a PRD contested (or agrees when the
  product-manager role proposes it), sees the cost on the approval packet,
  and is the only one who can choose a variant or close a decision with no
  choice. Sees one `choose-variant` item in `yanf inbox` per decision.
- **The architect role.** Creates the decision and its two variant tasks;
  each variant task's Description is its brief. Cannot create a decision
  for a PRD that was not approved as contested, cannot exceed one decision
  per epic or two variants, cannot choose, and cannot discard or reopen a
  variant around the choice.
- **Builder roles.** Build one variant task exactly as any task. They are
  told which decision it belongs to and do not read the sibling's worktree.
- **The reviewer role.** Verifies each variant as an ordinary task, then
  records the comparison with `yanf decision record`. Cannot choose.
- **Any agent, including the main conversation.** Never runs
  `yanf gate approve D-NNN --choose …` (the main conversation may record a
  choice the person gave in chat, where the project has chat approvals on,
  in the same form as any chat approval), and never sets `choice`,
  `chosen_*`, `status: chosen` or an `approved_*` field by an edit.
- **Someone without write access to the repository.** Reaches none of
  this: decisions are files in the control checkout and are not mirrored to
  the tracker.

## Requirements

**R1. What a variant is.** A variant is an ordinary task that a decision
lists. It has its own id, branch (`yanf/<epic>/T-NNN`), worktree
(`.yanf/worktrees/T-NNN`), check evidence and verify report. The code
decides this: the worktree (`config.worktree_for`), the evidence and
verify report paths (`updates/T-NNN/`), the verified-commit binding and
the scope hook's lookup are all keyed by task ref, so `yanf start`,
`yanf check --task`, `yanf review record`, `yanf forge open` and the hooks
work on a variant unchanged. The decision's `variants` list is the only
record of membership; a task carries no field for it. A decision has
exactly two variants and an epic at most one decision in this slice (R3).

**R2. The PRD's `contested` flag.**
- The `prd` schema gains the optional boolean `contested` and three fields
  written only by `yanf gate approve`: `approved_contested`,
  `approved_variant_count`, `approved_max_decisions`.
  `yanf new prd <name> --contested` sets `contested: true`; anyone may edit
  `contested` on a PRD.
- A PRD with `contested: true` cannot enter `in-review` without a
  non-empty `## Contested Design` section naming the two designs to
  compare (`yanf validate` error `contested-undescribed`).
- `yanf gate approve prd/<name>` on a PRD with `contested: true` and a
  valid `[stage.plan.variants]` table writes `approved_contested: true`,
  `approved_variant_count` and `approved_max_decisions` (the table's
  `count` and `max_decisions` at that moment). Otherwise it writes none of
  the three. Its `data` gains `contested` and, when true, `extra_builds`,
  `extra_verifies`, `compares`; its text line states them. `approved` →
  `draft` clears the three with the other approval fields. Everything
  below reads `approved_contested`, never `contested`, so changing the
  flag after approval has no effect until a person approves again.
- The PRD approval packet (`packet._prd`) for a contested PRD gains a
  "Cost of contested" line: the runs of R10, one extra task file, and on a
  tracker project one extra issue, closed as not planned when its variant
  loses. When no `[stage.plan.variants]` table exists it says variants
  are off and the flag will do nothing. The packet is the one place the
  cost is shown before spend.

**R3. Configuration.** `[stage.plan.variants]` in `yanf.toml`:

| Key | Values accepted in this slice | Default |
|---|---|---|
| `when` | `"prd.contested"` | required |
| `count` | `2` | 2 |
| `max_decisions` | `1` | 1 |
| `role` | a bound role slot: who records the comparison | `"reviewer"` |
| `skill` | a skill reference | `"yanf-sdlc:compare-variants"` |

No table means variants are off. `yanf components` reports the binding
and exits 1 on any other `when`, `count` or `max_decisions`, an unbound
`role` or a missing `skill`. The engine uses the lower of the configured
value and the value stored at approval (R2), so widening these keys later
cannot raise the cost of a PRD already approved. The template
`plugins/yanf/templates/yanf.toml` gains the table with the defaults. This
repository's `yanf.toml` is not changed by this epic.

**R4. The `decision` artifact.** Path
`.yanf/epics/<epic>/decisions/D-NNN.md`; ref `D-NNN` (ids unique per
project, never renamed; `decision/D-001` normalises to `D-001`).
- Frontmatter, required: `id`, `title`, `epic`, `status`, `created`,
  `updated`. Optional: `variants` (list of task refs), `recommend`,
  `evidence_at`, `evidence_for` (list, one entry per variant: task ref,
  verdict, verified commit), `choice` (a task ref or `none`),
  `chosen_commit`, `chosen_by`, `chosen_at`, `chosen_via`, `chosen_quote`,
  `chosen_why`.
- Sections: `Question` (what is contested and what would settle it;
  architect), `Variants` (one paragraph per variant: its task and the
  design it takes; architect), `Evidence` and `Recommendation` (written
  only by R7), `Outcome` (written only by R8).
- Statuses: `open` → `ready` → `chosen`; `ready` → `open`; `open` →
  `chosen` only for a choice of `none`. `chosen` is terminal.
  `schemas.GATED` gains `"decision": {"chosen"}`; `yanf advance D-NNN
  chosen` exits 1 `gated` and the message names
  `yanf gate approve D-NNN --choose <task>`. `ready` is entered only by
  R7; `yanf advance D-NNN ready` exits 1 `gated-by-record`.
  `yanf advance D-NNN open --why "…"` (send back) is open to anyone.
- `Repo.scan`, `path_for`, `next_id` and `normalize_ref` learn the type;
  `yanf show D-NNN` works as for any artifact.

**R5. Creating a decision and its variants.**
- `yanf new decision <epic> "<title>"` creates an `open` decision. It
  exits 1 `variants-off` with no `[stage.plan.variants]` table, 1
  `not-contested` unless the epic's PRD has `approved_contested: true`
  (the message says to reopen the PRD, set `contested`, and have it
  approved again), 1 `too-many-decisions` when the epic has one, and 2
  `bad-config` on an invalid table.
- `yanf new task <epic> "<title>" --variant-of D-NNN …` creates a task as
  today and appends it to the decision's `variants`; the `new` audit entry
  carries `variant_of`. It exits 1 `dangling-ref` (no such decision),
  `bad-epic` (decision is in another epic), `bad-state` (decision not
  `open`), or `too-many-variants` (the decision has two). Nothing else
  adds to or removes from `variants`.
- A task may list a decision in `depends_on` (`--depends D-NNN`). That
  dependency is satisfied when the decision is `chosen` with a task as its
  choice and that task is `in-pr` or `done` (`deps.blockers`);
  `lifecycle.stack_base` then uses the chosen task's branch as it would a
  prerequisite's. `yanf deps` orders the task after both variants. A
  choice of `none` never satisfies it.
- `yanf validate` (the bounds hold however the files were written):
  - `decision-unlogged` (error): a decision file with no `new` audit
    entry for its ref.
  - `decision-not-contested` (error): the decision's epic's PRD lacks
    `approved_contested: true` (never approved as contested, or reopened
    and approved again uncontested).
  - `too-many-decisions` (error): an epic with more than one decision.
  - `variant-count` (error above two variants; warning for an `open`
    decision with fewer).
  - `variant-mismatch` (error): the variants of one decision differ in
    their `Acceptance Criteria` section (compared with whitespace runs
    collapsed) or in `depends_on`; one variant depends on or conflicts
    with the other; a task is listed by two decisions; a variant is in
    another epic; a task that is not a variant of D-NNN lists one of its
    variants in `depends_on` (it must use `D-NNN`).
  - `variant-unlisted` (error): the audit log has a `new` entry with
    `variant_of: D-NNN` for a task that D-NNN's `variants` does not list.
  - `decision-chosen-unlogged` (error): a decision has `status: chosen`,
    `choice` or `chosen_by` set and the audit log has no `decision-choose`
    entry for it.
  - `variant-shipped-undecided` (error): a variant is `in-pr` or `done`
    and its decision is not `chosen` with that task.
  - `decision-none-unplanned` (warning): a decision is `chosen` with
    `none` and its epic has no task created after `chosen_at` (R8, Failure
    Behavior).
  - `dangling-ref` (error): `variants`, `choice`, `recommend` or a
    `depends_on` entry names an artifact that does not exist.

**R6. Building and verifying variants.**
- `yanf next` offers each variant for build under the existing rules
  (dependencies, conflicts, and plan approval whenever the plan gate
  requires it: today the high tier; with prd/variants-contracts R7, that
  PRD's one plan-gate function). The action gains `decision`,
  `variant_index` and `variant_count`, and `why` reads `variant 1 of 2
  for D-001`. Both variants may be offered in the same pass.
- `yanf start T-NNN --json` gains `decision` (the ref, or null) and
  `sibling_variants` (refs).
- Verify is per variant and unchanged. A verified variant is not offered
  for ship, and `in-pr` (by hand or through `yanf forge open`) exits 1
  `gated`, unless all hold: its decision is `chosen` with that task; the
  audit log has a `decision-choose` entry for the decision; the decision
  has a `new` audit entry (`decision-unlogged` otherwise); the epic's PRD
  has `approved_contested: true` (`decision-not-contested` otherwise).
  The message names the decision and the choose command. For this check a
  task is a variant of D-NNN when D-NNN lists it or its own `new` audit
  entry carries `variant_of: D-NNN`.
- `yanf advance <variant> discarded` exits 1 `gated` while its decision is
  not `chosen`. `yanf advance <variant> open` from `discarded` exits 1
  `gated` when its decision is `chosen` with the other task or with
  `none`. Variants are discarded only by R8.
- A variant that needs plan approval gets its own, as any task does; its
  plan packet names the decision and the sibling.

**R7. The comparison (`yanf decision`).** `decision` is registered in
`cli.COMMANDS` and `components.KNOWN_SCRIPTS`.
- `yanf decision evidence D-NNN [--json]` is read-only. Per variant it
  returns: `ref`, `title`, `status`, `blocked_reason`, `branch`, `tip`,
  `verify` (`PASS`, `FAIL` or null), `verified_commit`, `verify_failures`
  (FAIL reports for the task, archived ones included), `check` (`ok`,
  `suite`, `total_seconds`, `ran_at`, each check's `name`, `ok`,
  `seconds`, and `contracts_ok`: the evidence's `contracts.ok` when it
  has that block, else null; `suite` is null when the evidence has none),
  `changes_contracts` (the task's list, empty when the field is absent),
  `diff` (`files`, `insertions`, `deletions`, `outside_scope`, against
  `lifecycle.stack_base`; null outside a git project or when git fails),
  and `risk` (`impact`, `likelihood`, `tier`). It also returns `stale`
  (below) and `recommend`. The engine computes all of it from files and
  git; no value comes from an argument.
- Evidence is **stale** when any variant's verdict or `verified_commit`
  now differs from its `evidence_for` entry (not a timestamp comparison).
- `yanf next` offers a compare action (`stage: "plan"`, `step:
  "decision"`, `ref: D-NNN`, the component from R3's `role` and `skill`)
  when a decision is `open`, or `ready` with stale evidence, has two
  variants, each is `in-verify` with a PASS report or `blocked`, and at
  least one has a PASS.
- `yanf decision record D-NNN --recommend <T-NNN|none> --summary "…"
  --note T-NNN="…"` (one `--note` per variant) is allowed under the same
  conditions: `variants-not-finished` naming the variants otherwise;
  `too-few-variants` under two; `bad-state` on a `chosen` decision and on
  a `ready` one whose evidence is not stale. `--recommend` must be a
  variant with a PASS, or `none` (`bad-recommend`). A missing note exits
  1 `missing-note`; the summary or a note over 2,000 characters exits 1
  `too-long`; a summary or note with a line starting `#` or `---` exits 1
  `bad-note` (it could forge a section or frontmatter). It rewrites
  `Evidence` (the engine's table of the values above, then each note
  under its variant) and `Recommendation` (the summary), sets
  `recommend`, `evidence_at` and `evidence_for`, moves the decision to
  `ready` and logs `decision-record`. It never writes `choice`, a
  `chosen_*` field or `status: chosen`.
- `yanf packet D-NNN` returns kind `variant-choice` for a `ready`
  decision: the `Question`, the evidence table recomputed at that moment
  (not read from the file), the reviewer's notes and recommendation, and
  the commands: choose each PASS variant, choose `none`, send back.
- `yanf inbox` gains `choose-variant` (priority 1, with `approve-plan`)
  for each `ready` decision: `why` names the variants and the
  recommendation; `action` is the choose command from
  `gates.approve_hint`, which for a decision ref prints
  `yanf gate approve D-NNN --choose <task>` (and the chat hint when chat
  approvals are on).

**R8. The choice is a person's gate.**
- `yanf gate approve D-NNN --choose <T-NNN|none> [--why "…"]`, with
  `--via chat --as NAME --quote "…"` under exactly the existing chat
  approval rules. The chat form exists for the choice because §8 defines
  chat approval for `yanf gate approve`; `yanf contract retire`
  (prd/variants-contracts R9) is a separate command with no chat form.
  `--choose` on a PRD or task, or a decision without `--choose`, exits 2
  `usage`.
- For a task: the decision must be `ready` (`not-ready`), the task one of
  its variants (`not-a-variant`), `in-verify` with a PASS report
  (`not-verified`), the evidence not stale (`stale-evidence`; the compare
  action is offered again), the decision logged (`decision-unlogged`) and
  the PRD approved as contested (`decision-not-contested`). Choosing the
  variant the reviewer did not recommend is allowed.
- For `none`: the decision is `open` or `ready`, and `--why` is required
  (`needs-reason`). The result's `next` gains a line telling the person
  the contested work is unbuilt and naming the re-plan
  (`/yanf-sdlc:plan-epic epic/<name>`).
- Effects, in this order: write `choice`, `chosen_commit` (the chosen
  task's verified commit; empty for `none`), `chosen_by` (`util.actor`,
  or `--as`), `chosen_at`, `chosen_why`, the chat fields, `status:
  chosen`; write `Outcome` (the choice, and for the other variant its
  branch and branch tip sha, or `unknown` when git can't say); save; log
  `decision-choose` with the choice, who and the channel; then move each
  other variant that is not already discarded to `discarded` with the
  reason `not chosen in D-NNN`.
- Discarding a variant does what discarding a task does today
  (`worktree.remove`): its worktree is removed when it has no uncommitted
  changes and kept with a note otherwise; its local branch is kept (the
  existing behaviour for every discarded task), with its name and tip sha
  in `Outcome`. A person deletes the branch with git when they want to.
- No engine path pushes a losing or undecided variant: `forge/open.py`
  takes only a task that is `in-verify` or `in-pr`, and R6 refuses an
  undecided one. An agent can still push such a branch with the one
  allowed raw `git push` form and open a pull request with `gh`; that is
  the residual every task branch has (§8: push guardrails are defense in
  depth). It cannot reach `main` without a person's merge, and the task
  stays `discarded`.
- Repeating the command with the same choice on a `chosen` decision
  changes no `chosen_*` field and finishes any discard that failed. A
  different choice exits 1 `already-chosen`.
- After the choice the chosen variant is offered for ship as any verified
  task; its pull request body (`packet.pr_body`) gains one line: the
  decision, who chose and by which channel (with the quote for a chat
  choice), the discarded variant, and, when the commit being shipped
  differs from `chosen_commit`, that it was changed and verified again
  after the choice.

**R9. Hook rules (`hooks.py`), all denials.**
- Bash: the existing `GATE_APPROVE` rule already matches
  `yanf gate approve D-NNN --choose …`; it must deny it for every subagent
  and for the main conversation, and allow only the chat form from the
  main conversation when `[gates] chat_approvals = true`. Rows are added
  to prove it; the rule's logic is not loosened. For a decision ref the
  deny text prints the `--choose <task>` form.
- Edit/Write under `.yanf/` in the control checkout, denied when the
  result newly sets:
  - `approved_contested`, `approved_variant_count` or
    `approved_max_decisions`, in any file (`APPROVAL_LINE`, extended);
  - `choice`, a `chosen_*` field or `status: chosen`, in a file under
    `.yanf/epics/*/decisions/` only. A bare `choice:` key must not be
    added to `APPROVAL_LINE` for every `.yanf` file, since it would match
    body lines; `approvals()` special-cases `status: chosen` for decision
    files as it does `status: approved`.
  Also denied: a change to a decision's `variants`, `recommend`,
  `evidence_at` or `evidence_for`, and any change to a decision that is
  `ready` or `chosen`. Editing the `Question` and `Variants` sections of
  an `open` decision is allowed.
- The shell-write rule beside it (`SHELL_WRITE` with `.yanf`) also
  matches `chosen_`, `status: chosen`, `approved_contested`,
  `approved_variant_count`, `approved_max_decisions`, and `choice:` when
  the command names a `decisions/` path.
- These fail open like every rule but the push check. The engine checks
  behind them are R5's validate errors and R6's `in-pr` precondition.
- **Unattended chat approval.** With chat approvals on, a main
  conversation running with no person present can record a choice with an
  invented quote. This is the residual PRD approval and plan approval
  already have (§8). The choice is stored with `chosen_via: chat` and the
  quote, and shown by `yanf show` and in the pull request body (R8).
  Scheduled sessions exclude `yanf gate approve` (prd/pm-schedule's
  allowlist), and prd/profiles-maintenance makes `yanf gate approve` exit
  1 `unattended` for every ref type when `YANF_UNATTENDED` is set; the
  choose form goes through `yanf gate approve` and is covered by that
  same check with no further work.

**R10. Cost.** A decision uses two build runs and two verify runs (a
verify run is the check, the qa and reviewer steps, and any specialist
reviewer an impact rule adds) plus one compare run, where the same task
uncontested uses one build and one verify. Fix rounds after a FAIL are
per variant. So a contested PRD costs one extra build run, one extra
verify run and one compare run; one extra item for the owner (the
choice); one extra plan approval when the contested task needs one; one
extra task file and, on a tracker project, one extra issue. The PRD
approval packet and `yanf gate approve prd/x`'s output state this (R2);
approving the PRD with `contested: true` is the approval of the cost,
and the stored counts bound it (R3). (Q1.)

**R11. Skills and charters.**
- `write-prd`, `practice-product`: when to mark a PRD contested (two
  designs both meet the requirements and the choice depends on evidence a
  build would give), the `## Contested Design` section, and the cost.
- `plan-epic`, `practice-architecture`, architect charter: one decision
  at most, only for a PRD approved as contested; one decision, then two
  variant tasks with identical acceptance criteria and `depends_on`, each
  Description a brief that states the design to take and what not to
  borrow from the other; dependents use `--depends D-NNN`.
- `build`, implementer charter: a variant is built from its own brief;
  the sibling's worktree and branch are not read.
- `verify`, `practice-review`, reviewer charter: each variant is verified
  on its own, without comparing; then the new skill
  `yanf-sdlc:compare-variants`: run `yanf decision evidence`, read both
  diffs, write one note per variant against the decision's `Question`,
  recommend one or `none`, record with `yanf decision record`. The
  reviewer never chooses.
- `plugins/yanf/skills/run` (conductor): the compare action, the
  `choose-variant` packet, and that it never runs the choose command
  except as a chat approval.

**R12. Documentation**, written in the task that builds each part, not as
a task of its own. `docs/cli.md`: the decision type and statuses,
`yanf new decision`, `--variant-of`, `--depends D-NNN`, `yanf decision
evidence|record`, `yanf gate approve … --choose`, the new error and
validate codes, the hook rows. `docs/design.md`: §5 (decision row: fields
and statuses; PRD row: `contested` and the three approval fields), §6
(the table's keys and the values accepted), §8 (a "Variant choice" gate
row, with the push residual of R8), §8.1 (the `contested` flag exists and
gates variants; it does not yet raise likelihood), §13.1 (the engine
ships only the chosen variant), §4 (the `yanf discard` row is replaced: a
task is discarded with `yanf advance`, a losing variant by the choice).
`docs/habits.md`: `variants = N` becomes `[stage.plan.variants]`.

**R13. Size and high-impact files.** Planned as one epic of eight tasks:
(1) schemas, artifact loading, `yanf new decision`, `--variant-of`, the
config table, `yanf components` and the template; (2) the PRD flag, its
approval fields, the packet line; (3) the validate rules; (4) decisions in
scheduling: `--depends D-NNN`, the build action fields, `yanf start`
output, the `in-pr`, `discarded` and reopen gates, the ship hold;
(5) `yanf decision evidence|record`, the compare action, the packet and
inbox item; (6) the choice; (7) the hook rules; (8) skills and charters.
High-impact files changed (plan approval, and the `harness-engineer` in
verify, for each task that touches one):
`plugins/yanf/lib/yanf/schemas.py` (R2, R4),
`plugins/yanf/lib/yanf/lifecycle.py` (R2, R4, R5, R6, R7),
`plugins/yanf/lib/yanf/gates.py` (R2, R7, R8),
`plugins/yanf/lib/yanf/hooks.py` (R9),
`plugins/yanf/templates/yanf.toml` (R3), and the architect, reviewer and
implementer files under `plugins/yanf-sdlc/agents/` (R11). That is seven
of the eight tasks (all but 5, if `approve_hint` moves to task 6). Not
changed: `risk.py`, `hooks/hooks.json`, this repository's `yanf.toml`,
`CLAUDE.md`. Every hook and gate change adds a refusal; the one widening
is that `yanf gate approve` accepts a decision ref. `cli.py` is changed
too; it becomes high-impact if prd/pm-schedule lands first.

### Decisions

Decided by the owner on 2026-12-08, in chat ("accept the proposed defaults on all"): the
proposed default of each open question. The requirements above already
assume them.

- **Q1: Is PRD approval with `contested: true` enough approval for the extra runs?** Decided: yes. The approval packet and the approve command's output state the cost (one extra build run, one extra verify run, one compare run, one extra task file and tracker issue per contested PRD); approval stores `approved_variant_count: 2` and `approved_max_decisions: 1`, and the engine never builds more than the stored counts whatever `yanf.toml` says later; nothing else stops between approval and the choice. Not taken: every variant task also needs plan approval whatever its tier, which adds two inbox items per decision before any build and lets the owner stop the spend after seeing the briefs.

## Acceptance Criteria

- [ ] `yanf new prd x --contested` creates a PRD with `contested: true`;
      `yanf advance prd/x in-review` exits 1 `invalid`
      (`contested-undescribed`) until a non-empty `## Contested Design`
      section exists.
- [ ] `yanf gate approve prd/x` on a contested PRD with a valid table
      writes `approved_contested: true`, `approved_variant_count: 2` and
      `approved_max_decisions: 1`, and its `data` has `contested: true`,
      `extra_builds: 1`, `extra_verifies: 1`, `compares: 1`; on an
      uncontested PRD, or with no table, it writes none of the three
      fields and `data.contested` is false; `yanf advance prd/x draft`
      clears them.
- [ ] `yanf packet prd/x` for a contested PRD in review contains the
      "Cost of contested" line with the run counts and the extra issue;
      for an uncontested PRD it does not.
- [ ] `yanf new decision e "…"` exits 1 `variants-off` with no
      `[stage.plan.variants]` table; 1 `not-contested` when the PRD was
      approved uncontested, and still when `contested: true` is added to
      the file after approval; 1 `too-many-decisions` on a second
      decision; and creates `.yanf/epics/e/decisions/D-001.md` with
      status `open` otherwise.
- [ ] `yanf components` exits 1 for `when = "always"`, `count = 1`,
      `count = 3`, `max_decisions = 2`, and a `role` with no binding (one
      test row each), and reports the binding for a valid table.
- [ ] `yanf new task e "A" --variant-of D-001` appends the task to
      D-001's `variants`; a third exits 1 `too-many-variants`;
      `--variant-of D-999` exits 1 `dangling-ref`; a decision in another
      epic exits 1 `bad-epic`.
- [ ] `yanf validate` reports each of these on a project built to trigger
      it (one test per case), and none of them on a project with no
      decision: `decision-unlogged` (a decision file written by hand);
      `decision-not-contested` (PRD reopened and approved uncontested);
      `too-many-decisions` (a second file written by hand);
      `variant-count` as an error for three listed variants;
      `variant-mismatch` (differing acceptance criteria; differing
      `depends_on`; one variant depending on the other; an outside task
      depending on a variant); `variant-unlisted`;
      `decision-chosen-unlogged`; `variant-shipped-undecided`;
      `decision-none-unplanned`.
- [ ] A task created with `--depends D-001` is not offered by `yanf next`
      and `yanf start` exits 1 `blocked-by-deps` until D-001 is chosen and
      the chosen task is `in-pr`; then `yanf start --json` returns the
      chosen task's branch as `base`. `yanf deps e` puts it in a later
      wave than both variants.
- [ ] `yanf next --json` offers both open variants for build in one pass,
      each with `decision: "D-001"`, `variant_count: 2` and its
      `variant_index`; `yanf start` gives each its own worktree and
      branch and returns `decision` and `sibling_variants`.
- [ ] A variant in `in-verify` with a PASS report, decision not chosen:
      `yanf next` offers no ship action for it; `yanf advance T in-pr` and
      `yanf forge open T` exit 1 `gated`, the message containing `D-001`
      and `--choose`; no push is made.
- [ ] `yanf advance T-A in-pr` exits 1 `gated` when D-001's file says
      `status: chosen`, `choice: T-A` and the audit log has no
      `decision-choose` entry for D-001.
- [ ] A task whose `new` audit entry has `variant_of: D-001`, removed
      from D-001's `variants` by hand, still exits 1 `gated` at `in-pr`
      while D-001 is not chosen with it.
- [ ] `yanf advance <variant> discarded` exits 1 `gated` before the
      choice. After `--choose T-A`, `yanf advance T-B open` exits 1
      `gated`; after `--choose none`, the same for both.
- [ ] `yanf decision evidence D-001 --json` returns, for each variant, the
      fields of R7 from files and git (a test with two task branches of
      different diff sizes asserts `diff.files`, `insertions` and
      `verified_commit` for each); with `suite` and a `contracts` block in
      one `check.json`, that variant's `check.suite` and
      `check.contracts_ok` carry them and the other's are null; outside a
      git project `diff` is null and the command exits 0.
- [ ] `yanf next` offers the compare action, with the `role` and `skill`
      from the table, only when each variant is `in-verify` with a PASS
      or `blocked` and at least one has a PASS.
- [ ] `yanf decision record D-001 --recommend T-A --summary s --note
      T-A=a --note T-B=b` writes the `Evidence` and `Recommendation`
      sections, sets `recommend`, `evidence_at` and `evidence_for`, moves
      D-001 to `ready`, logs `decision-record`, and leaves `choice`, every
      `chosen_*` field and `status: chosen` unset. It exits 1
      `variants-not-finished` while a variant is `in-progress`, 1
      `missing-note` without T-B's note, 1 `bad-recommend` for a variant
      with no PASS, 1 `too-long` for a 2,001-character note, 1 `bad-note`
      for a note containing a line `## Outcome` or `---`, and 1
      `bad-state` on a `chosen` decision and on a `ready` one with
      current evidence.
- [ ] `yanf advance D-001 ready` exits 1 `gated-by-record`;
      `yanf advance D-001 chosen` exits 1 `gated` and names the choose
      command.
- [ ] `yanf inbox --json` has one `choose-variant` item for a `ready`
      decision, naming both variants and the recommendation, whose
      `action` contains `--choose`; `yanf packet D-001` returns kind
      `variant-choice` with the evidence table and the three commands.
- [ ] `yanf gate approve D-001 --choose T-A` sets `choice`,
      `chosen_commit` (T-A's verified commit), `chosen_by`, `chosen_at`
      and `status: chosen`, logs `decision-choose`, moves T-B to
      `discarded`, removes T-B's clean worktree, leaves branch
      `yanf/e/T-B` in place, and writes T-B's branch and tip sha in
      `Outcome`. `yanf next` then offers ship for T-A and
      `yanf advance T-A in-pr` passes this gate.
- [ ] The same with T-B's worktree holding an uncommitted change: T-B is
      discarded, the worktree is kept, and the result says so.
- [ ] With the removal of T-B's worktree made to fail (a git error), the
      command exits 1 naming T-B and D-001 is `chosen`; repeating the
      same command exits 0, discards T-B, and changes no `chosen_*`
      field.
- [ ] `--choose T-B` when the reviewer recommended T-A succeeds.
- [ ] `--choose` exits 1 `not-ready` on an `open` decision, `not-a-variant`
      for a task outside it, `not-verified` for a variant without a PASS,
      `stale-evidence` when a variant's verified commit differs from its
      `evidence_for` entry, `decision-unlogged` and
      `decision-not-contested` in the cases above, and `already-chosen`
      for a different choice on a chosen decision.
- [ ] `--choose none --why "…"` on an `open` or `ready` decision discards
      both variants, sets `choice: none`, and its `next` names the
      re-plan; without `--why` it exits 1 `needs-reason`; a task that
      depends on the decision stays blocked.
- [ ] With the `[stage.plan.variants]` table removed while D-001 is
      `open`: `yanf decision record` and `--choose` still work;
      `yanf new decision` exits 1 `variants-off`.
- [ ] `yanf gate approve D-001` without `--choose`, and `--choose` with a
      PRD or task ref, exit 2 `usage`.
- [ ] With `[gates] chat_approvals = true`,
      `yanf gate approve D-001 --choose T-A --via chat --as N --quote
      "…"` records `chosen_via: chat` and the quote; with it off it exits
      1 `chat-approvals-off`.
- [ ] Hook table tests through `hooks.handle`: `yanf gate approve D-001
      --choose T-A` is denied for a subagent and for the main
      conversation, also behind `python3 plugins/yanf/bin/yanf` and after
      `cd … &&`, and the deny text contains `--choose`; with chat
      approvals on, the chat form is allowed from the main conversation
      only; `yanf decision evidence` and `yanf decision record` are
      allowed.
- [ ] Hook: an Edit to a decision file that sets `choice`, `chosen_by` or
      `status: chosen`, that changes `variants` or `evidence_for`, or
      that touches a `ready` or `chosen` decision, is denied; an Edit
      that sets `approved_contested: true` or `approved_variant_count` on
      a PRD is denied; an Edit to the `Question` section of an `open`
      decision is allowed; an Edit adding a body line `choice: option B`
      to a PRD or task file is allowed; a Bash `sed -i` writing
      `chosen_by:` into a file under `.yanf` is denied.
- [ ] The chosen task's pull request body names the decision, who chose,
      the channel (and the quote for a chat choice) and the discarded
      variant; when the task was verified again at a new commit after the
      choice, it says the shipped commit differs from `chosen_commit`.
- [ ] `cli.COMMANDS` and `components.KNOWN_SCRIPTS` both contain
      `decision` (the existing sync test passes); every new command's
      `--json` output has exactly `ok`, `data`, `errors`, `next`.
- [ ] Every existing test passes unchanged; no id in
      `tests/baseline/test_ids.txt` is removed; every existing row in
      `tests/test_hooks.py`, `tests/test_hooks_push.py`,
      `tests/test_hooks_gitconfig.py`, `tests/test_hooks_evidence.py` and
      `tests/test_chat_approvals.py` passes unchanged.
- [ ] The skills and charters contain each item of R11, and
      `yanf-sdlc:compare-variants` exists (checked by the reviewer);
      `claude plugin validate` passes.
- [ ] `docs/cli.md`, `docs/design.md` and `docs/habits.md` say what R12
      lists (checked by the reviewer of the task that built each part).
- [ ] `yanf check` on this repository passes within its 120-second
      budget; `yanf validate` reports no new issue here.

## Failure Behavior

- **`contested` set after approval, by anyone:** ignored; `yanf new
  decision` exits 1 `not-contested` until the PRD is reopened and approved
  again.
- **A decision file written without `yanf new`, or a PRD re-approved
  uncontested under an existing decision:** `yanf validate` errors
  (`decision-unlogged`, `decision-not-contested`), and the choice and the
  variants' `in-pr` refuse with the same codes.
- **Invalid `[stage.plan.variants]`:** `yanf components` exits 1 naming
  the key; `yanf new decision` exits 2 `bad-config`.
- **The table is removed while a decision is open:** the decision can
  still be recorded and chosen; no new decision can be created.
- **One variant is blocked or keeps failing verify:** it shows in the
  inbox as `blocked` or `verify-failing`, as today. Once the other has a
  PASS and the stuck one is `blocked`, the comparison can be recorded and
  the person can choose the PASS variant or `none`. A variant left
  `in-progress` holds the decision open and shows as `stale` in the inbox
  and digest after `[pm] stale_days`, as any task does; nothing times
  out.
- **No variant passes:** no comparison can be recorded. The person closes
  the decision with `--choose none --why "…"`.
- **`--choose none` leaves the contested work unbuilt.** Dependents on
  the decision stay blocked. If nothing depends on it and every other
  task is done, the epic rolls up to `done` (discarded tasks are not
  counted, as today): the command's `next` line names the re-plan and
  `yanf validate` warns `decision-none-unplanned` until a new task exists
  in the epic.
- **A variant changes after the comparison** (sent back to `in-progress`
  and verified again at another commit): the choice exits 1
  `stale-evidence`; `yanf next` offers the compare action again.
- **The chosen variant's branch moves after the choice:** the existing
  `in-pr` binding refuses (`not-verified`); it is verified again and
  ships without a second choice, and the pull request body says the
  shipped commit differs from the chosen one.
- **Discarding the loser fails part way** (a git error removing a
  worktree): the decision is already `chosen` and logged; the command
  exits 1 naming the task; repeating it finishes the discard.
- **The loser's worktree has uncommitted changes:** kept and reported;
  never deleted by the engine.
- **An agent pushes a losing or undecided variant's branch and opens a
  pull request with `gh`:** not prevented; the push rule allows the raw
  refspec form for any non-protected branch and nothing denies
  `gh pr create`. This is the residual every task branch has (§8). It
  cannot reach `main` without a person's merge, the task stays
  `discarded` or held, and `variant-shipped-undecided` covers the engine's
  own statuses only.
- **An agent sets `choice` or `status: chosen` by a route the hook can't
  see** (`python -c`, a script): `yanf validate` errors
  `decision-chosen-unlogged`, which fails `yanf check`; `in-pr` for the
  variant requires the `decision-choose` log entry and exits 1 `gated`.
- **An agent removes a task from `variants` by such a route** to ship it
  as an ordinary task: `variant-unlisted` fails `yanf validate`, and
  `in-pr` reads `variant_of` from the task's `new` log entry (R6).
- **An agent appends to the audit log by such a route** to forge a
  `decision-choose` entry: not detected by the engine. The hook denies
  Edit/Write to `log.jsonl`; a shell append is the same residual every
  approval has today, visible in the state commit's diff.
- **An unattended main conversation records a chat choice with an
  invented quote** (chat approvals on): the residual PRD and plan
  approval already have (§8). It is recorded as `chosen_via: chat` with
  the quote and shown in the pull request body; scheduled sessions are
  covered by prd/pm-schedule's allowlist and prd/profiles-maintenance's
  `unattended` refusal (R9).
- **Abuse: an agent creates decisions to multiply builds.** One decision
  per epic and two variants, only for a PRD a person approved as
  contested, enforced at `yanf new`, in `yanf validate`, at the choice
  and at `in-pr`.
- **The reviewer records a misleading note or recommendation:** the
  packet's evidence table is recomputed from files and git, not read from
  the reviewer's text; notes cannot add sections (`bad-note`); the person
  may choose against the recommendation.
- **Outside a git project:** variants have no worktrees or branches
  (`yanf start` exits 1 `no-git`, as today); `evidence` returns null
  `diff`, `tip` and `verified_commit`; record and choice still work for
  projects driven by hand.
- **The hook errors:** it fails open and logs to
  `.yanf/cache/hook-errors.log`; the engine checks above still hold.

## Verification Plan

- **Automated, in-process** (`tests/helpers.py` `ProjectTest` projects, no
  network): schema, `new` and validate tests for R2, R4 and R5, one per
  code; config and `yanf components` table tests for R3; dependency tests
  for a `D-NNN` in `depends_on` (`blockers`, `stack_base`, `yanf deps`);
  `next`, `start`, `in-pr`, `discarded` and reopen tests for R6, including
  the two log-backed cases; gate tests for every exit code of R8,
  including the repeat after a failed discard and the chat form; inbox
  and packet tests for R7 and R8.
- **Automated, on a temporary git repository:** two variant branches with
  different diffs for `yanf decision evidence`; staleness by verified
  commit; the choice removing the loser's worktree and keeping its
  branch; the dirty-worktree case; `yanf forge open` on an undecided
  variant against the fake host (`tests/fake_github.py`) asserting no
  push and no host call.
- **Automated, hook tables** through `hooks.handle` for every row of R9,
  with all existing rows unchanged.
- **Reviewer's reading** for R11 and R12, and `claude plugin validate`.
- **Guardrail review.** Tasks touching the files in R13 are high impact:
  the owner approves each plan and the `harness-engineer` reviews in
  verify. The epic's contract (prose): the existing hook and chat-approval
  test files pass unchanged.
- **Owner's check:** none required. Nothing here writes to GitHub, and the
  factory runs the released engine, so the feature reaches this repository
  only after the owner's next release and a `yanf.toml` edit. The first
  contested PRD the owner approves afterwards is the live trial.
- **Keeping a stranger out.** Nothing is read from a host or the tracker.
  Inside the project the one person-only action added is the choice; it
  goes through `yanf gate approve`, which the hook already denies to
  agents, with the edit rules of R9 and the validate, choice and `in-pr`
  checks of R5, R6 and R8 behind it. What is not kept out: an agent
  pushing a variant's branch by the allowed raw form and opening a pull
  request with `gh`, and a chat choice recorded with no person present;
  both are existing residuals (§8), neither reaches `main` without a
  person's merge.

## Out of Scope

- **One task id with several worktrees** (`T-010/a`, `T-010/b`). Variants
  are tasks (R1); `yanf start` and `config.worktree_for` are not changed.
- **More than two variants, or more than one decision per epic.** The
  keys exist and only `2` and `1` are accepted; widening them is a later
  PRD.
- **Starting variants from risk.** §8.1's "variants if likelihood is high"
  at the high tier, a likelihood floor from the `contested` flag, and
  `[[risk.likelihood_rule]]`: `risk.py` computes no likelihood signal
  today. The only trigger here is `when = "prd.contested"` (§6).
- **Variants of anything but a task:** two PRD writers or two bindings of
  a stage are prd/fixture-compare; a throwaway prototype is
  prd/discovery-profile.
- **Contracts, `check.json` suites and `--contracts`:**
  prd/variants-contracts. This PRD only displays those fields.
- **Changing a choice once made.** A discarded variant cannot be reopened
  (R6). A person who wants the other design has a new ordinary task
  created from the branch and sha in the decision's `Outcome`.
- **Deleting a losing branch**, and `yanf discard` (§4): the branch is
  kept; the doc row is corrected (R12).
- **`yanf gate check D-NNN`** (it exits `no-gate` as for any type without
  one), **a `decisions` block in `yanf deps --json`, and a cost line
  printed by the conductor before dispatch.** The approval packet is the
  cost surface; `yanf show D-NNN` gives the gate state.
- **Scoring or ranking by the engine.** It reports facts; the reviewer
  writes the notes; a person chooses.
- **Running both variants against a shared benchmark or load test.** The
  comparison uses each variant's own check evidence and diff.
- **Mirroring decisions to the tracker, decisions in `yanf report digest`
  and `yanf status`, a tracker-side choice** (a label or comment), and
  flagging a verified variant that waits a long time for its sibling
  (neither the inbox nor the digest marks an `in-verify` task stale
  today). Variant tasks sync as ordinary tasks; a discarded one is closed
  as not planned, as today.
- **A timeout on an open decision**, and reminders beyond the inbox item.
- **Denying `gh pr create` or raw pushes of non-chosen branches** (§8's
  accepted residual).
- **Project-defined artifact types from `.yanf/schemas/`** (§5).
- **Adding the table to this repository's `yanf.toml`.** The owner adds
  it when they want variants here.

## Open Questions

None.
