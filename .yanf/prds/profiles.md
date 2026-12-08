---
name: profiles
title: "Profiles: named overrides of stages and bindings in yanf.toml, selected per run"
status: approved
created: 2026-12-08T17:49:45Z
updated: 2026-12-08T19:40:47Z
approved_by: Grant McNaught
approved_at: 2026-12-08T19:40:47Z
approved_via: chat
approved_quote: approve all 13 PRDs
---

# PRD: Profiles: named overrides of stages and bindings in yanf.toml, selected per run

## Summary

For the owner of a YANF project, and for the slices that build on this one.
`[profile.<name>]` tables in `yanf.toml` hold a named set of overrides to
the stage list, the stage bindings and the role bindings. A run selects one
with `--profile`, `YANF_PROFILE` or `/yanf:run profile:<name>`. A profile
cannot change a gate, remove a verify step, or rebind a verifying role
(design §6). Why now: prd/profiles-maintenance (M4), prd/fixture-compare
and prd/discovery-profile (M5) each need the mechanism, and R1–R7 are the
interface they build on. This PRD ships the mechanism and no profile of its
own. Depends on no sibling slice.

## Problem

- **Profiles are designed and not built.** Design §6 names four
  (`experimental`, `quick`, `discovery`, `maintenance`) and §10 relies on
  them for fixture comparisons. `config.py` has no profile code:
  `Config.stages` and `Config.stage()` read `[lifecycle].stages` and
  `[stage.*]` only, `cli.build_parser` has no `--profile`, and
  `components.report` checks one composition.
- **Trying another binding means editing `yanf.toml`.** Two bindings of a
  stage can't be run on the same input without changing the file between
  runs, and every such edit asks the person (`hooks._edit`). Three drafted
  slices are blocked on this.
- **The design does not say what a profile may override.** §6 gives
  examples only. Without stated limits, selecting a profile (a flag an
  agent can pass) could run a composition with fewer checks than the one
  the owner wrote. No evidence of harm exists, since nothing is built; the
  limits in R2 and R4 are set before it is.
- **The engine's stage names are implicit.** `lifecycle.next_actions`
  hard-codes rules for seven names. A profile that adds a stage has no
  stated way to make it produce actions.

## Users

- **The project owner.** Writes profiles in `yanf.toml`; the edit asks, as
  now. Sees every profile's effective composition and its errors in
  `yanf components`.
- **The conductor and any agent running `yanf`.** May select any defined
  profile. Selecting one can change which stages run and which component
  runs a stage; it cannot get past a gate, a verify step or a hook rule.
- **Authors of prd/profiles-maintenance, prd/fixture-compare and
  prd/discovery-profile.** Get the config shape, selection, limits and the
  way to register a new stage.
- **Agents bound to a slot only in a profile.** Held by the same hook rules
  as an agent bound to that slot in the base `[roles]`.

## Requirements

**R1. Config shape.** `yanf.toml` may hold any number of `[profile.<name>]`
tables; `<name>` matches `[a-z][a-z0-9-]{0,31}`. A profile table has
exactly these keys, all optional; any other key is an error:

| Key | Type | Effect when the profile is selected |
|---|---|---|
| `description` | string | Shown by `yanf components` |
| `stages` | non-empty list of unique strings | Replaces `[lifecycle].stages`. May omit base stages and name new ones |
| `epics` | list of epic names | `yanf next` offers `plan`, `sync`, `build`, `verify` and `ship` actions only for these epics and their tasks. An epic that does not exist yet is not an error |
| `[profile.<name>.stage.<s>]` | table | Merged over `[stage.<s>]` one key at a time: a key in the profile replaces the base key whole (no merging inside `steps` or `fallback`). For a stage with no base table, this is its table |
| `[profile.<name>.roles]` | slot = agent | Merged over `[roles]` one slot at a time; may add a slot |

Nothing else in `yanf.toml` can be overridden: there is no profile key for
`tracker`, `forge`, `[lifecycle].commit_state`, `[feedback]`, `[risk]`,
`[gates]`, `[git]` or `[pm]`, nor for a table a later slice adds. A slice
that needs another profile key adds it to the allowed set in `config.py`,
with tests.

**R2. What a profile may not do.** Each of these makes the profile invalid:
1. A stage table for a stage that has a base `[stage.<s>]` table sets
   `gate`, `consumes`, `produces` or `per`. (A stage that exists only in
   the profile may set them.)
2. The base stage has `steps` and the profile's `steps` does not contain
   every base step, as an equal table, in the same relative order. Steps
   may be inserted, never removed or reordered.
3. The base stage has `steps` and the profile's table for it sets `skill`,
   `script` or `role`; or the base stage has none and the profile's table
   sets `steps`. (`lifecycle.binding` would otherwise return both forms.)
4. `[profile.<name>.roles]` rebinds a **verifying slot**: a slot named by a
   `role` step of any base stage's `steps` (in the default composition,
   `qa` and `reviewer`), or by any `[[risk.impact_rule]].reviewer` (in this
   repository, `harness-engineer`). Every other slot may be rebound
   (`product-manager`, `architect`, the builder slots, project-defined
   slots) and new slots may be added. Comparing two reviewers is done with
   a profile that inserts a step bound to a new slot, not by replacing the
   base one.
5. An unknown key, a wrong type, or a name that does not match R1.

A profile may omit a stage that has a gate. That removes work from the run,
not the gate: R4.

**R3. Selection.** Every command accepts `--profile NAME` (declared with
`--json` and `--root`); without it, `YANF_PROFILE` is read; the flag wins;
unset or empty means the base composition.
- A name not defined in `yanf.toml` exits 2 `unknown-profile`, listing the
  defined names.
- A selected profile that is invalid (R2) exits 2 `bad-config`, naming the
  profile and the key, before the command reads or writes state.
- The selection is never stored in `yanf.toml` or an artifact. Each
  audit-log row written while a profile is selected carries
  `profile: <name>`.
- With a profile selected, `Config.stages`, `Config.stage()`,
  `Config.roles` and `Config.builder_slots` return the effective values, so
  `yanf next`, `yanf status` (its `next_actions` count), `yanf components`
  and `yanf new task --role` follow the profile. Each action from
  `yanf next --json` gains `"profile": "<name>"`; without a profile the
  key is absent and the output is unchanged.
- `yanf inbox`, `yanf validate`, `yanf gate`, `yanf advance`, `yanf risk`,
  `yanf check`, `yanf review`, `yanf forge`, `yanf tracker` and
  `yanf report` accept the flag and behave the same with any valid profile.

**R4. Gates do not read the profile.** With any profile selected, these
behave exactly as with none; none of the code that decides them reads the
selection:
- `yanf advance` refuses `approved` for a PRD (`gated`), `in-progress` for
  an unapproved high-risk task (`gated`), `in-verify` without check
  evidence (`not-checked`), `in-pr` without a PASS verify report on the
  branch tip (`not-verified`) or below an impact floor (`risk-raised`).
- `yanf new epic` refuses a PRD that is not approved (`gated`).
- `yanf next` offers `plan` only for an approved PRD.
- `yanf hook` ignores `--profile` and `YANF_PROFILE`. Where a hook rule
  depends on an agent's role slot (`hooks._slots_for`, builder slots in
  `_edit` and `subagent_stop`), an agent holds a slot if the base `[roles]`
  or any profile's `roles` binds it there, and a slot is a builder if the
  base or any profile's `stage.build` names it. Malformed profile tables
  are read for what is well-formed and never raise. So binding an agent in
  a profile can add hook restrictions to it and cannot remove any.
- `yanf validate` uses the same union for a task's `role`.

**R5. `yanf components` reports profiles.**
- Without `--profile`: today's report, plus `data.profiles`, one entry per
  profile as `{name, description, stages, epics, issues}`, where `issues`
  holds R2 violations (severity `error`) and the binding checks of that
  profile's effective composition. Any error makes the command exit 1, as
  now. An invalid profile that is not selected affects no other command.
- `yanf components --profile <name> --json`: `data.stages` reports each
  stage's bindings with the profile applied (the same row shape as today),
  and `data.profile` and `data.epics` name the selection.
- Because `components` is one of this repository's `[feedback]` checks, an
  invalid profile fails `yanf check`.

**R6. Stage names with a readiness rule are a registered set.**
`lifecycle.py` holds a registry of stage name → readiness rule; `yanf next`
runs the rule of each stage in the effective list. This slice registers the
seven that exist (`intake`, `define`, `plan`, `sync`, `build`, `verify`,
`ship`) with unchanged behaviour. A stage name with no registered rule
yields no actions, and `yanf components` warns `no readiness rule` for it.
A later slice adds a stage by registering its rule there, with tests
(prd/profiles-maintenance registers `fix`).

**R7. The conductor argument.** `/yanf:run` accepts `profile:<name>`, alone
or with its other arguments (`once`, a ref, `stage:<name>`). It then passes
`--profile <name>` on every `yanf` call of the run. When the profile sets
`epics` (read from `yanf components --profile <name> --json`), its "Open
pull requests" step checks and restacks only tasks in those epics;
`yanf inbox` task items gain `epic` so it can tell. Stage skills and role
agents need no profile: the conductor hands them the component from
`yanf next`.

**R8. Template and documentation.**
- `plugins/yanf/templates/yanf.toml` gains one commented-out example
  profile with a line stating R2's limits. Profile tables are shipped
  commented out in the template and are active only in a project's own
  `yanf.toml`; this slice adds none to this repository's `yanf.toml`.
- `docs/cli.md`: `--profile`, `YANF_PROFILE`, `unknown-profile`, the
  `components` output, the `profile` key on actions and log rows.
- `docs/design.md` §6: the profile keys, the limits, selection and the
  stage registry. §13.5 is marked decided: "later, on `[profile.*]`";
  `quick` and `full` are not built now.

**High-impact files this slice changes** (plan approval by the owner and
`harness-engineer` review for each task touching them): `lifecycle.py`
(R1 `epics`, R6), `hooks.py` (R4, the slot union only),
`plugins/yanf/templates/yanf.toml` (R8). Not `gates.py`, `risk.py`,
`schemas.py`, `yanf.toml` or any agent file. Medium-impact: `config.py`,
`cli.py`, `components.py`, `validate.py`, `inbox.py`, `log.py`, the `run`
skill.

## Acceptance Criteria

- [ ] With `[profile.p] stages = ["build"]`, `yanf next --profile p --json`
      on a project with a draft PRD and an open task returns only the build
      action, carrying `"profile": "p"`; without `--profile` it returns the
      define and build actions with no `profile` key.
- [ ] `YANF_PROFILE=p yanf next` equals `yanf next --profile p`; with both
      set to different profiles the flag's is used; `YANF_PROFILE=""` is
      the base composition.
- [ ] `--profile nope` exits 2 `unknown-profile` and the message lists the
      defined names, on `next`, `components`, `status` and `advance`.
- [ ] `[profile.p.stage.define] skill = "local:other"` makes the define
      action's `component.skill` `local:other` and leaves `role`, `agent`
      and `gate` as in the base; `[profile.p.roles] product-manager =
      "local:pm2"` makes its `agent` `local:pm2`.
- [ ] One test row per R2 violation exits 2 `bad-config` when the profile
      is selected and names the profile and key:
      `gate` set to `""`; `gate` changed; `consumes`; `produces`; `per` on
      a base stage; a base verify step removed; two base steps reordered;
      `skill`, `script`, `role` each set on base `verify` (which has
      `steps`); `steps` set on base `build` (which has none);
      `roles.reviewer`; `roles.qa`; a slot named by an impact rule's
      `reviewer`; an unknown key (`feedback`, `risk`, `gates`, `tracker`);
      `stages = []`; a duplicate stage; a name with an uppercase letter.
- [ ] Valid: a profile that inserts a step with a new slot between two
      base verify steps; one that sets `gate` on a stage with no base
      table; one that rebinds `architect` and adds a slot.
- [ ] With an invalid unselected profile, `yanf next` (no profile) exits 0,
      and `yanf components` exits 1 with the violation under
      `data.profiles[].issues`.
- [ ] `yanf components --profile p --json` returns each stage's bindings
      with the profile applied, `profile: "p"` and `epics`; a profile
      binding to a skill that does not exist in this repository's plugins
      is reported as an issue.
- [ ] With profile `p` selected and omitting `define` and `verify`: a PRD
      cannot be advanced to `approved`; `yanf new epic` on an unapproved PRD
      exits 1 `gated`; a task cannot reach `in-verify` without check
      evidence or `in-pr` without a PASS report; an unapproved high-risk
      task cannot start. One test per refusal, each asserting the same
      code as without a profile.
- [ ] `hooks.handle` gives the same decision with and without
      `YANF_PROFILE` set, for an approval command, an out-of-scope edit and
      a planning-role code edit; with a malformed `[profile.x]` (a string
      where a table is expected) it returns a decision and writes nothing
      to `hook-errors.log`.
- [ ] An agent bound to `architect` only in `[profile.p.roles]` is denied a
      code edit by the planning-role rule with no profile selected; an
      agent bound to a builder slot only in a profile is held by the
      `subagent-stop` rule.
- [ ] With `epics = ["a"]`, `yanf next --profile p` offers build, verify
      and ship for epic `a`'s tasks and none for epic `b`'s.
- [ ] A profile with `stages = ["build", "zzz"]` yields the build actions
      only, and `yanf components --profile` warns `no readiness rule` for
      `zzz`; a rule registered for `zzz` in a test makes it produce its
      action.
- [ ] `yanf next --json` with no profile on the existing test projects is
      byte-for-byte what it was before R6's registry (the existing
      `test_lifecycle` cases pass unchanged).
- [ ] An `advance` run with `--profile p` writes a log row with
      `profile: "p"`; without it the row has no `profile` key.
- [ ] `yanf inbox --json` task items carry `epic`.
- [ ] The `run` skill says what R7 lists (checked by the reviewer);
      `claude plugin validate` passes.
- [ ] The template parses, its profile example is commented out, and a
      project made by `yanf init` reports no profiles; `docs/cli.md` and
      `docs/design.md` say what R8 lists (checked by the reviewer).
- [ ] `yanf check` passes within its 120-second budget.

## Failure Behavior

- **Unknown profile name:** exit 2 `unknown-profile` before any read or
  write of state.
- **Selected profile is invalid:** exit 2 `bad-config`, naming the profile
  and key; nothing runs under a partly applied profile.
- **Invalid profile that is not selected:** other commands are unaffected;
  `yanf components` exits 1 and, in this repository, `yanf check` fails
  until it is fixed.
- **`yanf.toml` is not valid TOML:** `bad-config` as today, with or
  without a profile.
- **`YANF_PROFILE` set in a hook's environment, or a malformed profile
  table:** hooks ignore the selection, read what is well-formed, and never
  raise on it.
- **A profile names a stage with no readiness rule or no binding:** no
  actions for it; `components` warns.
- **A profile's `epics` names an epic that does not exist:** nothing is
  offered for it; no error.
- **An agent selects a profile to get past a check:** it gets a different
  composition only. R2 rejects the forms that would remove a gate, a
  verify step or a verifying role; R4's checks do not read the selection.
- **A stage's bound skill is not installed:** as today, `component.fallback`
  if the profile or base gives one; otherwise the conductor stops on that
  ref.

## Verification Plan

- **Automated, unit** (in-process on `ProjectTest` projects): table tests
  for R1–R2 parsing and each violation; selection precedence; effective
  `stages`, `stage()`, `roles`, `builder_slots`; the `epics` filter; the
  registry (unknown stage, a rule registered in a test); `components`
  output; the log field.
- **Automated, gates under a profile:** the R4 refusals, each run with and
  without a profile and asserting the same error code; hook decisions with
  and without `YANF_PROFILE`; the slot-union cases; a malformed table.
- **Automated, no regression:** the existing lifecycle, hook and e2e tests
  pass unchanged with no profile selected.
- **Reviewer checks:** the `run` skill text and the docs (two criteria).
- **No owner's check.** Nothing here reaches GitHub or a schedule.
- **High-impact tasks** (`lifecycle.py`, `hooks.py`, the template) need the
  owner's plan approval and the `harness-engineer` in verify.
- **How a stranger is kept out:** a profile exists only if it is written in
  `yanf.toml`, whose edits ask the person; selecting one cannot weaken a
  gate, a verify step, a verifying role or a hook rule (R2, R4), and each
  of those has a test.

## Out of Scope

- **Any shipped profile.** `maintenance` is prd/profiles-maintenance;
  `discovery` is prd/discovery-profile; comparison runs are
  prd/fixture-compare.
- **`quick` and `full` profiles** (design §13.5, I-004): later. A `quick`
  profile that drops `plan` needs a way to make a task from a PRD without
  an epic plan, which is its own PRD. R8 records the decision in §13.5;
  I-004 stays triaged.
- **Per-profile `[feedback]`, `[risk]`, `[gates]`, tracker or forge.**
- **Enforcing `consumes`/`produces`.** They stay descriptive; R2 only stops
  a profile changing them.
- **Replacing the base `reviewer`, `qa` or an impact rule's reviewer for a
  run.** A person changes `[roles]` in `yanf.toml` for that.
- **Storing a profile on an artifact**, or a default profile in
  `yanf.toml`. Selection is per command.
- **`[[extend]]`** (prd/extend-role-overlays). A profile inserts steps
  only by restating the stage's `steps`.
- **A lock against two conductor runs in one checkout**, with or without
  profiles.

## Open Questions

None.
