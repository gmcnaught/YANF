---
name: extend-role-overlays
title: "Add verify steps with [[extend]], checked by the engine"
status: approved
created: 2026-12-08T17:34:28Z
updated: 2026-12-08T19:40:48Z
approved_by: Grant McNaught
approved_at: 2026-12-08T19:40:48Z
approved_via: chat
approved_quote: approve all 13 PRDs
---

# PRD: Add verify steps with [[extend]], checked by the engine

## Summary

This PRD now covers `[[extend]]` only; role overlays and `yanf roles build`
moved to prd/role-overlays (the title above could not be changed). M5 slice
(design §12: "a new role can be added with config alone"), for the owner of
a YANF project who needs a role YANF doesn't ship. Today a project can
scaffold a role (`yanf role new`), but the engine never runs it unless
someone edits a stage's `steps`. This PRD makes it work from configuration:
`[[extend]]` in `yanf.toml` adds a role step to a stage, optionally only
when a task's changed paths match (`when = "paths:…"`, design §6); the
engine, not skill prose, computes the verify steps a task needs, including
impact-rule reviewers (§8.1); a PASS verdict is refused until those steps
are declared done; and the declaration on the verify report cannot be
edited by hand. Why now: the M4 slices are specified, and three sibling
PRDs build on the interfaces defined here. Depends on no sibling slice.
Provides: the changed-files helper (R13) to prd/variants-contracts and
prd/learnings-tune; the refusal order of `yanf review record` (R4) and the
verify-report frontmatter rule (R12) to prd/role-proposals,
prd/learnings-tune and prd/variants-contracts. `[[extend]]` is a top-level
table and applies under every profile of prd/profiles.

## Problem

No intake ticket or user report exists for this; the evidence is the design
(§6, §8.1, §12 M5; intake I-003) and the code.

- **`[[extend]]` is not read.** Nothing under `plugins/yanf/lib/yanf/`
  references `extend`. `lifecycle.binding()` returns `[stage.<name>].steps`
  as written, the same for every task; `components.report()` ignores the
  table. A project that follows §6's example gets no step, no error and no
  warning.
- **Conditional steps live in skill prose.** The impact rule's `reviewer`
  (§8.1: "added as a verify step when the rule matches") is applied by
  `yanf-sdlc:verify` section 2, which tells the conductor to read
  `yanf risk assess --diff` and add the step. `yanf next` does not list
  it, and `cmd_review` (`cli.py`) records a PASS without checking that it
  ran. In this repository that step is the `harness-engineer` review of
  every guardrail change (`yanf.toml`, first impact rule): it depends on an
  agent following a paragraph.
- **A role used only as a review step can edit code.** The hook's
  no-code-edits rule covers `PLANNING_SLOTS` in `hooks.py` (four fixed slot
  names). A slot from `yanf role new` is not in it; only its `tools` line
  limits it.
- **A verify report's frontmatter is editable.** The hook denies hand
  edits that change `commit:` only (`hooks._changes_commit`). Any other
  field written by `yanf review record` can be changed with Edit or Write
  after the fact.
- **The diff is read from the worktree only.** `risk.changed_files`
  returns `None` when the task has no worktree, although the task's branch
  is in the control checkout's repository; callers then fall back to the
  task's `scope`.

## Users

- **The project owner.** Adds `[[extend]]` entries. Reads the specialist
  steps on each pull request body.
- **The conductor and the `yanf-sdlc:verify` skill.** Read the resolved
  step list from `yanf next --json` and declare completed steps to
  `yanf review record`. They no longer compute conditional steps.
- **An agent in a role slot.** A slot used only for review cannot edit
  project files with Edit/Write (R10). No agent can change a verify
  report's frontmatter with Edit/Write (R12).
- **CI and `yanf check`.** `yanf components` fails on an invalid
  `[[extend]]` entry.

## Requirements

Numbers R6–R9 are in prd/role-overlays; the numbering is kept so references
between the two PRDs hold.

**R1. `[[extend]]` format.** Each entry in the top-level `[[extend]]` array
of `yanf.toml` has exactly these keys:
- `after` (required): a stage in `[lifecycle].stages` whose `[stage.<name>]`
  has `steps`. With the default composition that is `verify`.
- `role` (required): a slot bound in `[roles]`.
- `when` (optional): a string `paths:<glob>` or a list of such strings.
  Globs use `util.glob_match` (`**`, `*`, `?`). Omitted means always.
Any other key, a missing key, an unbound slot, an `after` stage that is
unknown or has no `steps`, or a `when` not of that form makes the entry
invalid. An entry whose slot is in `config.builder_slots`, or resolves to
the same agent as a builder slot, is invalid (the author never verifies
its own work, §3.1). At most 20 entries; more is invalid configuration for
the whole table. The table is top-level only: it applies under every
profile, and a `[profile.<name>]` cannot add, remove or change an entry.

**R2. Step resolution in the engine.** A new function (in `lifecycle.py`,
next to `binding()`) returns the steps a stage runs for one task:
1. the stage's own `steps`, in order, up to but not including its last
   role step;
2. one role step per impact rule with a `reviewer` that the task matches,
   in rule order. A rule matches when `risk.floor` matches it against the
   task's changed files (R13, `exact=True`) or against its `scope`
   (`exact=False`);
3. one role step per valid `[[extend]]` entry for that stage whose `when`
   matches, in file order;
4. the stage's last role step (in verify, the one that records the
   verdict). A stage with no role step gets 2 and 3 appended at the end.
A `when` matches when any of the task's changed files (R13) matches any
glob. When R13 returns no file list, the test uses the task's `scope`
(`risk.globs_overlap`), and a task with no `scope` matches: the fallback
errs towards running the step. A slot already present in the list is not
added again. Each step carries `role`, `agent`, `source` (`stage`,
`impact-rule` or `extend`) and, for the last two, `why` (the rule's `why`
or the matching glob). An invalid `[[extend]]` entry for the stage is
included for every task as `{"source": "extend", "status": "error",
"message": …}`.

**R3. `yanf next` returns the resolved steps.** For a per-task action on a
stage with `steps`, `component.steps` is R2's list for that task. Actions
for other stages are unchanged. Impact rules are applied only to the
`verify` stage (§8.1); `[[extend]]` to the stage it names.

**R4. A PASS needs the conditional steps declared.**
`yanf review record <task> --verdict PASS` gains a repeatable
`--step <slot>`. The command computes R2's list for the verify stage
itself. If any step with source `impact-rule` or `extend` is not named by a
`--step`, it exits 1 with `steps-missing`, names the missing slots and
writes no report. If the list contains an error step, it exits 1 with
`bad-extend`. `--step` naming a slot not in `[roles]` exits 2 `usage`. The
declared slots are stored on the verify report as `steps` (a list; new
optional field in `schemas.py`) and `yanf packet` prints one line per
conditional step in the pull request body, `Specialist review: <slot>
(<why>)`. A FAIL verdict needs no `--step`. The declaration is the
recorder's statement; the engine cannot observe a subagent dispatch
(accepted residual, visible to the person on the pull request).

`yanf review record` refuses in this order, reporting the first that
applies and writing nothing (sibling PRDs cite this list; codes they add
are named here so the order is defined once):
1. usage errors, exit 2: a malformed `--finding`, an unknown `--step`;
2. `bad-learning` (prd/learnings-tune);
3. `bad-extend`;
4. `steps-missing`;
5. `not-checked` (existing: no passing check evidence at the branch tip);
6. `contracts-not-run`, `contracts-failing` (prd/variants-contracts);
7. `contract-changed` (prd/variants-contracts).
The existing `bad-type`, `bad-state` and `exists` refusals stay before all
of these.

**R5. `yanf components` covers extensions.** One row per `[[extend]]`
entry (`extend N`), with the slot, the agent and its status. Each invalid
entry (R1) is an issue with severity `error`, so the command exits 1. Slots
named by `[[extend]]` count as used for `unused_roles`. The builder check
in R1 also applies to impact-rule `reviewer` slots.

**R10. Review-only slots can't edit with Edit/Write.** The hook treats a
slot as a planning slot (its existing deny for code and docs edits) when it
is in `PLANNING_SLOTS`, or is named by a role step of `[stage.verify]`, an
`[[extend]]` entry or an impact rule's `reviewer`, and is not in
`config.builder_slots`.

**R11. Skills, template, docs** (the overlay half is in prd/role-overlays).
- `yanf-sdlc:verify`: section 2 is replaced by "run the steps
  `yanf next --json` lists". The recorder passes `--step <slot>` for each
  conditional step that ran to completion, with or without findings. A
  step that did not complete is not declared. A step with `status: error`
  stops the verify with the message. The conductor (`yanf:run`) says the
  same in its steps paragraph.
- `plugins/yanf/templates/yanf.toml`: a commented `[[extend]]` example.
- `docs/cli.md`: `--step`, the refusal order, the R10 and R12 hook rows.
  `docs/design.md` §6 and §8.1: role-only extensions, the step order, the
  engine computing impact-rule reviewer steps, top-level only.

**R12. Verify-report frontmatter is written by the engine only
(`hooks.py`).** Edit, Write, MultiEdit or NotebookEdit on
`.yanf/**/updates/*/verify*.md` (the files `hooks._evidence_kind` calls
`verify`) is denied when it adds, removes or changes any frontmatter line,
not only `commit:` as today. The file is compared before and after the
edit, as `_changes_commit` does now; a Write that creates such a file with
a frontmatter block is denied; an edit that cannot be replayed is denied
when its old and new text differ in any `key: value` line. Edits to the
body only are allowed as today. The rule applies to every caller and fails
open like the other non-push rules. It protects `steps` here and the
fields prd/learnings-tune (`learnings`) and prd/variants-contracts
(`contracts`) add later. Writes through Bash are not seen (existing
residual).

**R13. One helper for a task's changed files.** A function in
`worktree.py` returns the files a task's branch changed: `git diff
--name-only <base>...<branch>` run in the control checkout, with `<base>`
from `lifecycle.stack_base` and `<branch>` the task's `branch` field. It
returns `None` only when the task has no `branch` or the branch does not
exist in the control checkout's repository. Any other git failure raises
`YanfFail` `git`; R2 treats that as "every `when` and every reviewer rule
matches". It needs no worktree. prd/variants-contracts and
prd/learnings-tune call the same helper; whichever epic is built first
adds it, and the others use it unchanged. `risk.changed_files` and
`risk.assess` are not changed by this PRD.

**Files under the high-impact rule that must change** (owner's plan
approval and `harness-engineer` review): `plugins/yanf/lib/yanf/lifecycle.py`
(R2, R3), `plugins/yanf/lib/yanf/schemas.py` (R4), `plugins/yanf/lib/yanf/hooks.py`
(R10, R12), `plugins/yanf/templates/yanf.toml` (R11). Not changed:
`gates.py`, `risk.py` (called, not edited), `hooks/hooks.json` (its matcher
already covers the edit tools), this repository's `yanf.toml`,
`.claude/agents/**`, `plugins/*/agents/**`. Medium-impact: `components.py`,
`config.py`, `cli.py`, `packet.py`, `worktree.py`, the `verify` and `run`
skills. If prd/pm-schedule lands first, `cli.py` is high-impact too.

### Decisions

Decided by the owner on 2026-12-08, in chat ("accept the proposed defaults on the three drafts so far"): the
proposed default of each open question. The requirements above already
assume them. (Q3 concerned `yanf roles build` and is recorded in
prd/role-overlays.)

- **Q1: Where does an `[[extend]] after = "verify"` step run?** Decided: inside verify, before the last role step, returning findings to the step that records the one verdict (the position impact-rule reviewers have today); `after` names the stage the step belongs to. Not taken: a separate step after the verdict and before ship; that needs its own record and a new precondition on `in-pr` in `lifecycle.py`, and a second FAIL path.
- **Q2: Should a PASS be refused until conditional steps are declared (R4)?** Decided: yes; `yanf review record --verdict PASS` exits `steps-missing` unless each matched `[[extend]]` and impact-rule reviewer slot is passed as `--step`, which also makes this repository's `harness-engineer` step engine-checked. Not taken: leave it to the verify skill's prose as today; drops R4, the `schemas.py` change and one task, and a skipped specialist step stays invisible.

## Acceptance Criteria

- [ ] In a test project: `yanf role new security`, then an `[[extend]]`
      with `after = "verify"`, `role = "security"`,
      `when = "paths:src/auth/**"`, with no other file edited. For an
      in-verify task whose branch changed `src/auth/login.py`,
      `yanf next --json` lists the verify steps as check, `qa`,
      `security` (`source: extend`, `agent: local:security`), `reviewer`.
      For a task that changed only `docs/x.md`, `security` is absent.
- [ ] The same entry without `when` adds the step for both tasks.
- [ ] `when` given as a list of two `paths:` strings matches when a
      changed file matches either.
- [ ] R13's helper returns the branch's changed files after the task's
      worktree directory is removed and the branch kept; the `security`
      step is still decided by those files, not by `scope`.
- [ ] With the task's branch deleted (or no `branch` field), the helper
      returns `None`; the step is present when the task's `scope` overlaps
      the glob or is empty, and absent when the scope is `docs/**` only.
- [ ] When git fails for another reason (the test replaces the base with
      a ref that does not exist), the helper raises `git` and
      `yanf next --json` includes the `security` step.
- [ ] A task matching an impact rule with `reviewer = "harness-engineer"`
      gets that step with `source: impact-rule`, placed before any
      `extend` step and before the last role step; a slot named by both
      appears once.
- [ ] `yanf review record T --verdict PASS` for a task with a matched
      `extend` step exits 1 `steps-missing`, names `security`, and no
      verify report exists; with `--step security` it records, the
      report's `steps` is `[security]`, and `yanf packet T` contains
      `Specialist review: security`.
- [ ] The same refusal holds for a matched impact-rule reviewer.
- [ ] `--verdict FAIL` records without `--step`; `--step nosuchslot`
      exits 2.
- [ ] Refusal order: a PASS with an unknown `--step` and a missing
      required step exits 2 `usage`; with an invalid `[[extend]]` entry
      and a missing step, `bad-extend`; with a missing step and no check
      evidence, `steps-missing`.
- [ ] Each invalid entry of R1 (unknown key, missing `role`, unbound slot,
      unknown stage, stage without `steps`, `when = "prd.contested"`, a
      builder slot, 21 entries) makes `yanf components` exit 1 with an
      issue naming `extend N`; `yanf next --json` still exits 0 and the
      verify action carries a step with `status: error`;
      `yanf review record --verdict PASS` exits 1 `bad-extend`.
- [ ] An impact rule whose `reviewer` is a builder slot makes
      `yanf components` exit 1.
- [ ] A project with no `[[extend]]` and no impact-rule reviewer: `yanf
      next --json` verify steps equal `[stage.verify].steps` with `agent`
      and `source: stage` added, and `review record --verdict PASS` works
      without `--step`.
- [ ] Hook (R10): an Edit to `src/a.py` from a `security` slot used only
      in `[[extend]]` is denied as a planning role; so is one from an
      impact rule's `reviewer` slot; a slot that is also a builder slot is
      not treated as review-only.
- [ ] Hook (R12): on a verify report, an Edit that changes `steps:`, one
      that changes `result:`, one that adds a new frontmatter key, one
      that deletes a frontmatter line, and a Write of a new
      `updates/T-001/verify.md` with a frontmatter block are each denied;
      an Edit that changes only the body's Findings section is allowed;
      the same Edit on `verify-1.md` is decided the same way.
- [ ] `tests/test_hooks*.py` pass, changed only where a test asserts that
      a frontmatter edit other than `commit:` on a verify report is
      allowed.
- [ ] The `verify` and `run` skills, the template and the docs contain
      each item of R11, including "ran to completion, with or without
      findings" (checked by the reviewer); `claude plugin validate`
      passes.
- [ ] `yanf check` passes within its 120-second budget.
- [ ] Owner's check, once, in a scratch project made by
      `tests/e2e/make_fixture.sh` with the released plugins installed:
      `yanf role new security`, the `[[extend]]` above, a new session,
      `/yanf:run` on a task that touches `src/auth/`. Pass when the run
      dispatches `security` and the pull request body has the
      `Specialist review: security` line.

## Failure Behavior

- **Invalid `[[extend]]` entry:** `yanf components` exits 1 naming it.
  `yanf next` keeps working for every stage; the affected stage's verify
  cannot record a PASS (`bad-extend`) until the entry is fixed. A typo
  never silently drops a step.
- **Task branch missing:** the `when` test and the reviewer rules use the
  task's scope and err towards including the step.
- **Git fails while reading the diff:** every conditional step for the
  stage is included; `yanf review record` then requires all of them.
- **Recorder omits a step:** `steps-missing`, no report; the task stays
  in-verify and the conductor runs the missing step.
- **A conditional step's agent stops without finishing:** it is not
  declared, so PASS is refused; the conductor runs it again or the
  recorder records FAIL.
- **Recorder declares a step that did not run:** not detectable by the
  engine. The slot is printed on the pull request body, where the person
  at the merge gate sees it.
- **Someone edits `steps` on a report afterwards:** denied by R12 for
  Edit/Write. Through Bash it is not seen by the hook; the verify report
  is committed lifecycle state, so the change shows in the state commit's
  diff.
- **Engine updated, `yanf-sdlc` skills not:** the old verify skill passes
  no `--step`; PASS is refused with a message naming the flag and slots.
- **A review-only role needs to write a file:** denied by R10; it reports
  findings as text, as the reviewer does.

## Verification Plan

- **Automated, in-process (`tests/helpers.py` `ProjectTest`):** table tests
  for R1 validity and `when` matching; step resolution and order (R2, R3)
  on projects with a real git repository, with and without a worktree and
  with the branch deleted (R13); `review record`, its refusal order and
  `packet` (R4); `components` (R5).
- **Automated, hooks:** `tests/test_hooks.py`-style payload tests for R10
  and R12, each rule with a test that fails if the rule is loosened.
- **Regression:** the existing verify, packet, components and e2e fixture
  tests pass, changed only where they assert the exact shape of
  `component.steps` or allow a non-`commit` frontmatter edit of a verify
  report.
- **Review:** tasks touching `lifecycle.py`, `schemas.py`, `hooks.py` and
  the template are high-impact here: owner's plan approval, and
  `harness-engineer` in verify. Skill changes are built by `skill-author`.
- **Shared files:** prd/role-proposals, prd/learnings-tune and
  prd/variants-contracts also change `cmd_review` (`cli.py`), the `verify`
  entry in `schemas.py`, the `yanf-sdlc:verify` skill and
  `practice-review`; prd/role-overlays also changes `hooks.py`,
  `components.py` and the docs. A task of this epic that touches one of
  those files is not built in parallel with another epic's task on the
  same file; the later one rebases onto the earlier.
- **Owner's check:** the last criterion, one run. It shows that the
  conductor follows the step list from `yanf next` with a role added by
  configuration alone.
- **A stranger is kept out:** this slice reads no tracker or network
  input. Its inputs are `yanf.toml` (edits already ask a person) and the
  task's own branch. A task's diff can add conditional steps to its own
  verify but cannot remove one: scope and diff matches are unioned for
  impact rules, and the fallbacks include the step.

## Out of Scope

- Role overlays and `yanf roles build`: prd/role-overlays.
- `[[extend]]` with `script` or `skill`, and `before = …`: roles only this
  slice; script steps have no recorded result to enforce.
- `[[extend]]` on a stage without `steps` (define, plan, build, ship):
  needs a step model for those stages first.
- Adding a whole stage: already done by editing `[lifecycle].stages` (§6).
- `when` forms other than `paths:` (risk tier, `prd.contested`): the
  latter belongs to prd/variants-contracts.
- Per-profile `[[extend]]`: prd/profiles defines profiles (and that a
  profile may not rebind impact-rule reviewer slots); extensions apply in
  all of them.
- Proving a step's agent was dispatched (a record written by the step
  itself): R4 is a declaration.
- Requiring `--step` for a stage's own configured steps (`qa`).
- Covering Bash writes by review-only roles or to verify reports: the
  hook reads Edit/Write for these.
- Moving `risk.assess` and the `in-pr` floor check onto R13's helper.
- The `learnings` and `contracts` report fields and their refusal codes:
  prd/learnings-tune and prd/variants-contracts; only their place in the
  order is fixed here.
- Role proposals from clusters of findings (prd/role-proposals).

## Open Questions

None.
