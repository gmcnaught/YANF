---
name: variants-decisions
title: "Variants and decisions: build two designs of a contested task, compare on evidence, a person picks"
status: draft
created: 2026-12-08T17:44:31Z
updated: 2026-12-08T17:44:31Z
approved_by:
approved_at:
---

# PRD: Variants and decisions: build two designs of a contested task, compare on evidence, a person picks

## Summary

Second half of M5's "variants + decisions, contracts" (design §12; the first
half is prd/variants-contracts, contracts only), for the owner of a YANF
project and the roles that plan, build and verify in it. When a person
approves a PRD marked `contested`, the architect may plan the contested task
as two variant tasks under one `decision` artifact
(`.yanf/epics/<name>/decisions/D-NNN.md`, §5). Each variant is built and
verified in its own worktree and branch, the reviewer role records a
comparison on evidence the engine computes, and a person picks with
`yanf gate approve D-NNN --choose T-NNN`. Only the chosen variant can open a
pull request (§13.1); the others are discarded by the choice. Cost: each
variant is one more build run and one more verify run, plus one compare run
per decision; at the defaults that is one extra build, one extra verify and
one compare per contested PRD, and it is shown on the PRD approval packet
before anything is planned. Why now: §6, §8.1, §3.1 and `docs/habits.md`
(habit 5) all describe variants and decisions and the engine has none of
it. No dependency on a sibling slice. It follows the gate fixed in
prd/variants-contracts' Out of Scope note (`choice` and `chosen_by` are
written only by a person's command, as `approved_by` is), and reads that
PRD's `contracts` block in `check.json` when present, without requiring it.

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
  ordinary tasks, and both would get a pull request.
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
- **The architect role.** Creates the decision and its variant tasks; each
  variant task's Description is its brief. Cannot create a decision for a
  PRD that was not approved as contested, cannot exceed the configured
  counts, cannot choose, and cannot discard a variant before the choice.
- **Builder roles.** Build one variant task exactly as any task. They are
  told which decision it belongs to and do not read the sibling's worktree.
- **The reviewer role.** Verifies each variant as an ordinary task, then
  records the comparison with `yanf decision record`. Cannot choose.
- **Any agent, including the main conversation.** Never runs
  `yanf gate approve D-NNN --choose …` (the main conversation may record a
  choice the person gave in chat, where the project has chat approvals on,
  in the same form as any chat approval), and never sets `choice`,
  `chosen_*`, `status: chosen` or `approved_contested` by an edit.
- **Someone without write access to the repository.** Reaches none of
  this: decisions are files in the control checkout and are not mirrored to
  the tracker.

## Requirements

**R1. What a variant is.** A variant is an ordinary task that a decision
lists. It has its own id, branch (`yanf/<epic>/T-NNN`), worktree
(`.yanf/worktrees/T-NNN`), check evidence and verify report, so
`yanf start`, `yanf check --task`, `yanf review record`, the scope hook
and the done-means-checked hook work on it unchanged. The decision's
`variants` list is the only record of membership; a task carries no field
for it. (Q1.)

**R2. The PRD's `contested` flag.**
- The `prd` schema gains two optional booleans: `contested` and
  `approved_contested`. `yanf new prd <name> --contested` sets `contested:
  true`; anyone may edit `contested` on a PRD.
- A PRD with `contested: true` cannot enter `in-review` without a
  non-empty `## Contested Design` section naming the designs to compare
  (`yanf validate` error `contested-undescribed`).
- `yanf gate approve prd/<name>` writes `approved_contested` as the value
  of `contested` at that moment (true or false). `approved` → `draft`
  clears it with the other approval fields. Everything below reads
  `approved_contested`, never `contested`, so changing the flag after
  approval has no effect until a person approves again.
- The PRD approval packet (`packet._prd`) for a contested PRD gains a
  "Cost of contested" line with the configured `count` and
  `max_decisions` and the extra runs of R10. When no
  `[stage.plan.variants]` table exists it says variants are off and the
  flag will do nothing.

**R3. Configuration.** `[stage.plan.variants]` in `yanf.toml`:

| Key | Values | Default |
|---|---|---|
| `when` | `"prd.contested"` only | required |
| `count` | integer 2 or 3: variants per decision | 2 |
| `max_decisions` | integer 1 to 3: decisions per epic | 1 |
| `role` | a bound role slot: who records the comparison | `"reviewer"` |
| `skill` | a skill reference | `"yanf-sdlc:compare-variants"` |

No table means variants are off. `yanf components` reports the binding
and exits 1 on any other `when`, a `count` or `max_decisions` out of
range, an unbound `role` or a missing `skill`. The template
`plugins/yanf/templates/yanf.toml` gains the table with the defaults. This
repository's `yanf.toml` is not changed by this epic.

**R4. The `decision` artifact.** Path
`.yanf/epics/<epic>/decisions/D-NNN.md`; ref `D-NNN` (ids unique per
project, never renamed; `decision/D-001` normalises to `D-001`).
- Frontmatter, required: `id`, `title`, `epic`, `status`, `created`,
  `updated`. Optional: `variants` (list of task refs), `recommend`,
  `evidence_at`, `choice` (a task ref or `none`), `chosen_by`, `chosen_at`,
  `chosen_via`, `chosen_quote`, `chosen_why`.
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
  approved again), 1 `too-many-decisions` at `max_decisions` for the
  epic, and 2 `bad-config` on an invalid table.
- `yanf new task <epic> "<title>" --variant-of D-NNN …` creates a task as
  today and appends it to the decision's `variants`; the `new` audit entry
  carries `variant_of`. It exits 1 `dangling-ref` (no such decision),
  `bad-epic` (decision is in another epic), `bad-state` (decision not
  `open`), or `too-many-variants` (the decision already has `count`).
  Nothing else adds to or removes from `variants`.
- A task may list a decision in `depends_on` (`--depends D-NNN`). That
  dependency is satisfied when the decision is `chosen` with a task as its
  choice and that task is `in-pr` or `done` (`deps.blockers`);
  `lifecycle.stack_base` then uses the chosen task's branch as it would a
  prerequisite's. `yanf deps` orders the task after every variant of the
  decision. A choice of `none` never satisfies it.
- `yanf validate`:
  - `variant-mismatch` (error): the variants of one decision differ in
    their `Acceptance Criteria` section (compared with whitespace runs
    collapsed) or in `depends_on`; one variant depends on or conflicts
    with another; a task is listed by two decisions; a variant is in
    another epic.
  - `variant-count` (warning): an `open` decision with a number of
    variants other than `count`.
  - `variant-unlisted` (error): the audit log has a `new` entry with
    `variant_of: D-NNN` for a task that D-NNN's `variants` does not list.
  - `decision-chosen-unlogged` (error): a decision has `status: chosen`,
    `choice` or `chosen_by` set and the audit log has no `decision-choose`
    entry for it.
  - `variant-shipped-undecided` (error): a variant is `in-pr` or `done`
    and its decision is not `chosen` with that task.
  - `dangling-ref` (error): `variants`, `choice`, `recommend` or a
    `depends_on` entry names an artifact that does not exist.

**R6. Building and verifying variants.**
- `yanf next` offers each variant for build under the existing rules
  (dependencies, conflicts, plan approval at the high tier). The action
  gains `decision`, `variant_index` and `variant_count`, and `why` reads
  `variant 1 of 2 for D-001`. Variants of one decision may be offered in
  the same pass.
- `yanf start T-NNN --json` gains `decision` (the ref, or null) and
  `sibling_variants` (refs).
- Verify is per variant and unchanged. A verified variant is not offered
  for ship, and `in-pr` (by hand or through `yanf forge open`) exits 1
  `gated`, until its decision is `chosen` with that task; the message
  names the decision and the choose command.
- `yanf advance <variant> discarded` exits 1 `gated` while its decision is
  not `chosen`. Variants are discarded only by R8.
- A variant rated high still needs its own plan approval, as any task
  does; its plan packet names the decision and the sibling.

**R7. The comparison (`yanf decision`).** `decision` is registered in
`cli.COMMANDS` and `components.KNOWN_SCRIPTS`.
- `yanf decision evidence D-NNN [--json]` is read-only. Per variant it
  returns: `ref`, `title`, `status`, `blocked_reason`, `branch`, `tip`,
  `verify` (`PASS`, `FAIL` or null), `verified_commit`, `verify_failures`
  (FAIL reports for the task, archived ones included), `check` (`ok`,
  `total_seconds`, `ran_at`, each check's `name`, `ok`, `seconds`, and
  `contracts_ok`: the evidence's `contracts.ok` when it has that block,
  else null), `diff` (`files`, `insertions`, `deletions`, `outside_scope`,
  against `lifecycle.stack_base`; null outside a git project or when git
  fails), and `risk` (`impact`, `likelihood`, `tier`). It also returns
  `stale` (R8) and `recommend`. The engine computes all of it from files
  and git; no value comes from an argument.
- `yanf next` offers a compare action (`stage: "plan"`, `step:
  "decision"`, `ref: D-NNN`, the component from R3's `role` and `skill`)
  when a decision is `open` or `ready` with stale evidence, has at least
  two variants, every variant is `in-verify` with a PASS report or
  `blocked`, and at least one has a PASS.
- `yanf decision record D-NNN --recommend <T-NNN|none> --summary "…"
  --note T-NNN="…"` (one `--note` per variant) is allowed under the same
  conditions (`variants-not-finished` naming the variants otherwise;
  `too-few-variants` under two). `--recommend` must be a variant with a
  PASS, or `none` (`bad-recommend`). A missing note exits 1
  `missing-note`; the summary or a note over 2,000 characters exits 1
  `too-long`. It rewrites `Evidence` (the engine's table of the values
  above, then each note under its variant) and `Recommendation` (the
  summary), sets `recommend` and `evidence_at`, moves the decision to
  `ready` and logs `decision-record`. Running it again replaces both
  sections.
- `yanf packet D-NNN` returns kind `variant-choice` for a `ready`
  decision: the `Question`, the evidence table recomputed at that moment
  (not read from the file), the reviewer's notes and recommendation, and
  the commands: choose each PASS variant, choose `none`, send back.
- `yanf inbox` gains `choose-variant` (priority 1, with `approve-plan`)
  for each `ready` decision: `why` names the variants and the
  recommendation; `action` is the choose command, with the chat hint when
  chat approvals are on.

**R8. The choice is a person's gate.**
- `yanf gate approve D-NNN --choose <T-NNN|none> [--why "…"]`, with
  `--via chat --as NAME --quote "…"` under exactly the existing chat
  approval rules. `--choose` on a PRD or task, or a decision without
  `--choose`, exits 2 `usage`.
- For a task: the decision must be `ready` (`not-ready`), the task one of
  its variants (`not-a-variant`), `in-verify` with a PASS report
  (`not-verified`), and the evidence not stale. Evidence is stale when any
  variant's `updated`, or its verify report's `created`, is later than
  `evidence_at`; then exit 1 `stale-evidence` and the compare action is
  offered again. Choosing a variant the reviewer did not recommend is
  allowed.
- For `none`: the decision is `open` or `ready`, and `--why` is required
  (`needs-reason`).
- Effects, in this order: write `choice`, `chosen_by` (`util.actor`, or
  `--as`), `chosen_at`, `chosen_why`, the chat fields, `status: chosen`;
  write `Outcome` (the choice, and for every other variant its branch and
  branch tip sha, or `unknown` when git can't say); save; log
  `decision-choose` with the choice, who and the channel; then move every
  other variant that is not already discarded to `discarded` with the
  reason `not chosen in D-NNN`.
- Discarding a variant does what discarding a task does today
  (`worktree.remove`): its worktree is removed when it has no uncommitted
  changes and kept with a note otherwise; its branch is kept locally. No
  engine path pushes a discarded task's branch (`yanf forge open` refuses
  a task that is not `in-verify` or `in-pr`), so it never gets a pull request. A
  person deletes the branch with git when they want to. (Q3.)
- Repeating the command with the same choice on a `chosen` decision
  changes no `chosen_*` field and finishes any discard that failed. A
  different choice exits 1 `already-chosen`.
- `yanf gate check D-NNN` returns `{ref, gate: "variant-choice", required:
  true, approved, choice, chosen_by, chosen_at, chosen_via, status}`.
- After the choice the chosen variant is offered for ship as any verified
  task; its pull request body (`packet.pr_body`) gains one line: the
  decision, who chose, and the discarded variants.

**R9. Hook rules (`hooks.py`), all denials.**
- Bash: the existing `GATE_APPROVE` rule already matches
  `yanf gate approve D-NNN --choose …`; it must deny it for every subagent
  and for the main conversation, and allow only the chat form from the
  main conversation when `[gates] chat_approvals = true`. Rows are added
  to prove it; the rule's logic is not loosened.
- Edit/Write under `.yanf/` in the control checkout: denied when the
  result newly sets `choice`, any `chosen_*` field, `status: chosen` or
  `approved_contested: true` (the `APPROVAL_LINE` rule, extended), or
  changes a decision's `variants`, `recommend` or `evidence_at`, or
  changes any part of a decision that is `ready` or `chosen`. Editing the
  `Question` and `Variants` sections of an `open` decision is allowed.
- The shell-write rule beside it (`SHELL_WRITE` with `.yanf`) also
  matches `choice:`, `chosen_`, `status: chosen` and `approved_contested`.
- These fail open like every rule but the push check. The engine checks
  behind them are R5's `decision-chosen-unlogged`, `variant-unlisted` and
  `variant-shipped-undecided`, and R6's `in-pr` precondition.

**R10. Cost, stated before dispatch.** A decision with N variants uses N
build runs and N verify runs (a verify run is the check, the qa and
reviewer steps, and any specialist reviewer an impact rule adds) plus one
compare run, where the same task uncontested uses one build and one
verify. Fix rounds after a FAIL are per variant. At the defaults (`count =
2`, `max_decisions = 1`) a contested PRD costs one extra build run, one
extra verify run and one compare run, and one extra item for the owner
(the choice); a high-tier contested task also costs one extra plan
approval. At the limits (`count = 3`, `max_decisions = 3`): six extra
builds, six extra verifies, three compares. Where it is shown:
- the PRD approval packet (R2), before anything is planned;
- `yanf new decision`'s `next` lines, and `yanf deps <epic> --json`, which
  gains `decisions: [{ref, variants, extra_builds, extra_verifies}]`;
- the build action's `variant_index` / `variant_count` (R6); the conductor
  prints one line before it dispatches a variant build: the decision, the
  variants and the run counts above.
No new approval is asked for at these points: PRD approval with
`contested: true` is the approval of the cost. (Q2.)

**R11. Skills and charters.**
- `write-prd`, `practice-product`: when to mark a PRD contested (two
  designs both meet the requirements and the choice depends on evidence a
  build would give), the `## Contested Design` section, and the cost.
- `plan-epic`, `practice-architecture`, architect charter: at most
  `max_decisions` decisions, only for a PRD approved as contested; one
  decision, then `count` variant tasks with identical acceptance criteria
  and `depends_on`, each Description a brief that states the design to
  take and what not to borrow from the other; dependents use `--depends
  D-NNN`; the hand-over lists the extra runs.
- `build`, implementer charter: a variant is built from its own brief;
  the sibling's worktree and branch are not read.
- `verify`, `practice-review`, reviewer charter: each variant is verified
  on its own, without comparing; then the new skill
  `yanf-sdlc:compare-variants`: run `yanf decision evidence`, read both
  diffs, write one note per variant against the decision's `Question`,
  recommend one or `none`, record with `yanf decision record`. The
  reviewer never chooses.
- `plugins/yanf/skills/run` (conductor): the compare action, the
  `choose-variant` packet, the cost line of R10, and that it never runs
  the choose command except as a chat approval.

**R12. Documentation.** `docs/cli.md`: the decision type and statuses,
`yanf new decision`, `--variant-of`, `--depends D-NNN`, `yanf decision
evidence|record`, `yanf gate approve … --choose`, the new error and
validate codes, the hook rows. `docs/design.md`: §5 (decision row: fields
and statuses; PRD row: `contested`, `approved_contested`), §6 (the table's
keys), §8 (a "Variant choice" gate row), §8.1 (the `contested` flag exists
and gates variants; it does not yet raise likelihood), §13.1 (only the
chosen variant gets a pull request), §4 (the `yanf discard` row is
replaced: a task is discarded with `yanf advance`, a losing variant by
the choice). `docs/habits.md`: `variants = N` becomes
`[stage.plan.variants]`.

**R13. High-impact files this slice changes** (plan approval, and the
`harness-engineer` in verify, for each task that touches one):
`plugins/yanf/lib/yanf/schemas.py` (R2, R4),
`plugins/yanf/lib/yanf/lifecycle.py` (R2, R4, R5, R6, R7),
`plugins/yanf/lib/yanf/gates.py` (R2, R8),
`plugins/yanf/lib/yanf/hooks.py` (R9),
`plugins/yanf/templates/yanf.toml` (R3), and the architect, reviewer and
implementer files under `plugins/yanf-sdlc/agents/` (R11). Not changed:
`risk.py`, `hooks/hooks.json`, this repository's `yanf.toml`, `CLAUDE.md`.
Every hook and gate change adds a refusal; the one widening is that
`yanf gate approve` accepts a decision ref. `cli.py` is changed too; it
becomes high-impact if prd/pm-schedule lands first. Both this PRD and
prd/variants-contracts change `schemas.py`, `lifecycle.py`, `gates.py`
and `hooks.APPROVAL_LINE`; whichever epic is planned second rebases on
the first.

## Acceptance Criteria

- [ ] `yanf new prd x --contested` creates a PRD with `contested: true`;
      `yanf advance prd/x in-review` exits 1 `invalid`
      (`contested-undescribed`) until a non-empty `## Contested Design`
      section exists.
- [ ] `yanf gate approve prd/x` on a contested PRD writes
      `approved_contested: true`; on an uncontested one, `false`;
      `yanf advance prd/x draft` clears it.
- [ ] `yanf packet prd/x` for a contested PRD in review contains the
      "Cost of contested" line with the configured `count` and
      `max_decisions`; for an uncontested PRD it does not.
- [ ] `yanf new decision e "…"` exits 1 `variants-off` with no
      `[stage.plan.variants]` table; 1 `not-contested` when the PRD was
      approved uncontested, and still when `contested: true` is added to
      the file after approval; 1 `too-many-decisions` on a second decision
      at the default; and creates
      `.yanf/epics/e/decisions/D-001.md` with status `open` otherwise.
- [ ] `yanf components` exits 1 for `when = "always"`, `count = 1`,
      `count = 4`, `max_decisions = 0`, and a `role` with no binding (one
      test row each), and reports the binding for a valid table.
- [ ] `yanf new task e "A" --variant-of D-001` appends the task to
      D-001's `variants`; a third at `count = 2` exits 1
      `too-many-variants`; `--variant-of D-999` exits 1 `dangling-ref`; a
      decision in another epic exits 1 `bad-epic`.
- [ ] `yanf validate` reports each of `variant-mismatch` (differing
      acceptance criteria; differing `depends_on`; one variant depending
      on the other), `variant-count`, `variant-unlisted`,
      `decision-chosen-unlogged` and `variant-shipped-undecided` on a
      project built to trigger it (one test per case), and none of them on
      a project with no decision.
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
- [ ] `yanf advance <variant> discarded` exits 1 `gated` before the
      choice.
- [ ] `yanf decision evidence D-001 --json` returns, for each variant, the
      fields of R7 from files and git (a test with two task branches of
      different diff sizes asserts `diff.files`, `insertions` and
      `verified_commit` for each); with a `contracts` block in one
      `check.json`, that variant's `check.contracts_ok` is its `ok`, the
      other's is null; outside a git project `diff` is null and the
      command exits 0.
- [ ] `yanf next` offers the compare action, with the `role` and `skill`
      from the table, only when every variant is `in-verify` with a PASS
      or `blocked` and at least one has a PASS.
- [ ] `yanf decision record D-001 --recommend T-A --summary s --note
      T-A=a --note T-B=b` writes the `Evidence` and `Recommendation`
      sections, sets `recommend` and `evidence_at`, moves D-001 to
      `ready` and logs `decision-record`. It exits 1
      `variants-not-finished` while a variant is `in-progress`, 1
      `missing-note` without T-B's note, 1 `bad-recommend` for a variant
      with no PASS, 1 `too-long` for a 2,001-character note.
- [ ] `yanf advance D-001 ready` exits 1 `gated-by-record`;
      `yanf advance D-001 chosen` exits 1 `gated` and names the choose
      command.
- [ ] `yanf inbox --json` has one `choose-variant` item for a `ready`
      decision, naming both variants and the recommendation;
      `yanf packet D-001` returns kind `variant-choice` with the evidence
      table and the three commands.
- [ ] `yanf gate approve D-001 --choose T-A` sets `choice`, `chosen_by`,
      `chosen_at` and `status: chosen`, logs `decision-choose`, moves T-B
      to `discarded`, removes T-B's clean worktree, leaves branch
      `yanf/e/T-B` in place, and writes T-B's branch and tip sha in
      `Outcome`. `yanf next` then offers ship for T-A and
      `yanf advance T-A in-pr` passes this gate.
- [ ] The same with T-B's worktree holding an uncommitted change: T-B is
      discarded, the worktree is kept, and the result says so.
- [ ] `--choose T-B` when the reviewer recommended T-A succeeds.
- [ ] `--choose` exits 1 `not-ready` on an `open` decision, `not-a-variant`
      for a task outside it, `not-verified` for a variant without a PASS,
      `stale-evidence` when a variant was re-verified after the record,
      and `already-chosen` for a different choice on a chosen decision.
      Repeating the same choice exits 0 and changes no `chosen_*` field.
- [ ] `--choose none --why "…"` on an `open` or `ready` decision discards
      every variant and sets `choice: none`; without `--why` it exits 1
      `needs-reason`; a task that depends on the decision stays blocked.
- [ ] `yanf gate approve D-001` without `--choose`, and `--choose` with a
      PRD or task ref, exit 2 `usage`.
- [ ] With `[gates] chat_approvals = true`,
      `yanf gate approve D-001 --choose T-A --via chat --as N --quote
      "…"` records `chosen_via: chat` and the quote; with it off it exits
      1 `chat-approvals-off`.
- [ ] Hook table tests through `hooks.handle`: `yanf gate approve D-001
      --choose T-A` is denied for a subagent and for the main
      conversation, also behind `python3 plugins/yanf/bin/yanf` and after
      `cd … &&`; with chat approvals on, the chat form is allowed from the
      main conversation only; `yanf decision evidence` and
      `yanf decision record` are allowed.
- [ ] Hook: an Edit that sets `choice`, `chosen_by`, `status: chosen` or
      `approved_contested: true`, that changes `variants`, or that touches
      a `ready` or `chosen` decision, is denied; an Edit to the `Question`
      section of an `open` decision is allowed; a Bash `sed -i` writing
      `chosen_by:` into a file under `.yanf` is denied.
- [ ] The chosen task's pull request body names the decision, who chose,
      and the discarded variant.
- [ ] `yanf deps e --json` returns `decisions` with `extra_builds: 1` and
      `extra_verifies: 1` for a two-variant decision.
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
      lists (checked by the reviewer).
- [ ] `yanf check` on this repository passes within its 120-second
      budget; `yanf validate` reports no new issue here.

## Failure Behavior

- **`contested` set after approval, by anyone:** ignored; `yanf new
  decision` exits 1 `not-contested` until the PRD is reopened and approved
  again.
- **Invalid `[stage.plan.variants]`:** `yanf components` exits 1 naming
  the key; `yanf new decision` exits 2 `bad-config`. Decisions that
  already exist keep working with the defaults for the invalid key.
- **The table is removed while a decision is open:** the decision can
  still be recorded and chosen; no new decision or variant can be created.
- **One variant is blocked or keeps failing verify:** it shows in the
  inbox as `blocked` or `verify-failing`, as today. Once every other
  variant has a PASS and the stuck one is `blocked`, the comparison can be
  recorded and the person can choose a PASS variant or `none`. A variant
  left `in-progress` holds the decision open; nothing times out.
- **No variant passes:** no comparison can be recorded. The person closes
  the decision with `--choose none --why "…"`; dependents stay blocked
  until the architect re-plans them.
- **A variant changes after the comparison** (sent back to
  `in-progress`, verified again): the choice exits 1 `stale-evidence`;
  `yanf next` offers the compare action again.
- **The chosen variant's branch moves after the choice:** the existing
  `in-pr` binding refuses (`not-verified`); it is verified again and
  ships without a second choice. The decision stays `chosen`.
- **Discarding a loser fails part way** (a git error removing a
  worktree): the decision is already `chosen` and logged; the command
  exits 1 naming the task; repeating it finishes the discards.
- **A loser's worktree has uncommitted changes:** kept and reported;
  never deleted by the engine.
- **An agent sets `choice` or `status: chosen` by a route the hook can't
  see** (`python -c`, a script): `yanf validate` errors
  `decision-chosen-unlogged`, which fails `yanf check`; `in-pr` for the
  variant also requires a `decision-choose` log entry for the decision and
  exits 1 `gated` without one.
- **An agent removes a task from `variants` by such a route** to ship it
  as an ordinary task: `variant-unlisted` fails `yanf validate`, and
  `in-pr` treats a task whose `new` log entry has `variant_of` as a
  variant of that decision.
- **An agent appends to the audit log by such a route** to forge a
  `decision-choose` entry: not detected by the engine. The hook denies
  Edit/Write to `log.jsonl`; a shell append is the same residual every
  approval has today, visible in the state commit's diff.
- **Abuse: an agent creates decisions to multiply builds.** Bounded by
  `max_decisions` and `count` (at most nine variant tasks per epic at the
  limits, two at the defaults) and only for a PRD a person approved as
  contested.
- **The reviewer records a misleading note or recommendation:** the
  packet's evidence table is recomputed from files and git, not read from
  the reviewer's text; the person may choose against the recommendation.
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
  `next`, `start`, `in-pr` and `discarded` tests for R6; gate tests for
  every exit code of R8, including the repeat and the chat form; inbox and
  packet tests for R7 and R8.
- **Automated, on a temporary git repository:** two variant branches with
  different diffs for `yanf decision evidence`; the choice removing the
  loser's worktree and keeping its branch; the dirty-worktree case;
  `yanf forge open` on an undecided variant against the fake host
  (`tests/fake_github.py`) asserting no push and no host call.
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
  agents, with the edit rules of R9 and the validate and `in-pr` checks of
  R5 and R6 behind it.

## Out of Scope

- **One task id with several worktrees** (`T-010/a`, `T-010/b`). Variants
  are tasks (R1, Q1); `yanf start` and `config.worktree_for` are not
  changed.
- **Starting variants from risk.** §8.1's "variants if likelihood is high"
  at the high tier, a likelihood floor from the `contested` flag, and
  `[[risk.likelihood_rule]]`: `risk.py` computes no likelihood signal
  today. The only trigger here is `when = "prd.contested"` (§6).
- **Variants of anything but a task:** two PRD writers or two bindings of
  a stage are prd/fixture-compare; a throwaway prototype is
  prd/discovery-profile.
- **Contracts, `check.json` suites and `--contracts`:**
  prd/variants-contracts. This PRD only displays `contracts.ok` when the
  evidence has it.
- **Changing a choice once made.** A person who wants the other variant
  reopens the discarded task by hand and re-plans; no command reverses a
  decision.
- **Deleting a losing branch**, and `yanf discard` (§4): the branch is
  kept (Q3); the doc row is corrected (R12).
- **Scoring or ranking by the engine.** It reports facts; the reviewer
  writes the notes; a person chooses.
- **Running both variants against a shared benchmark or load test.** The
  comparison uses each variant's own check evidence and diff.
- **Mirroring decisions to the tracker, decisions in `yanf report digest`
  and `yanf status`, and a tracker-side choice** (a label or comment).
  Variant tasks sync as ordinary tasks; a discarded one is closed as not
  planned, as today.
- **A timeout on an open decision**, and reminders beyond the inbox item.
- **Project-defined artifact types from `.yanf/schemas/`** (§5).
- **Adding the table to this repository's `yanf.toml`.** The owner adds
  it when they want variants here.

## Open Questions

- **Q1: Is a variant its own task, or a second build of one task id?** Proposed: its own task (T-010 and T-011 listed by D-001), so each has the one worktree, branch, check evidence and verify report a task has today, and `yanf start`, `yanf check --task`, `yanf review record`, `yanf forge open` and the scope hook are unchanged. Costs: one extra task file and, on a tracker project, one extra issue per variant, closed as not planned when it loses. Alternative: one task with variants `T-010/a` and `T-010/b` (two worktrees and branches per task in `yanf start`); this changes every command and hook rule that takes a task ref or reads `updates/T-NNN/`, including the verified-commit binding and the push check's task-branch lookup, and is roughly a second epic of guardrail changes.
- **Q2: Is PRD approval with `contested: true` enough approval for the extra runs?** Proposed: yes. The approval packet shows the cost (at the defaults: one extra build run, one extra verify run, one compare run per contested PRD); limits are `count` (2 or 3) and `max_decisions` (1 to 3, default 1); the conductor prints the cost before dispatch without stopping. Alternative: every variant task needs plan approval whatever its tier, which adds `count` inbox items per decision before any build and lets the owner stop the spend after seeing the briefs.
- **Q3: What happens to a losing variant's branch?** Proposed: the choice discards the task and removes its worktree when clean; the local branch is kept, never pushed, and its name and tip sha are written in the decision's `Outcome`; the owner deletes it with git when they want to. Alternative: the choice deletes the branch (`git branch -D`); nothing is left behind, but the losing code is recoverable only from the sha until git prunes it, and the engine gains its first branch-deleting path.
