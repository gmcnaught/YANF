---
name: profiles
title: "Profiles: named overrides of stages and bindings in yanf.toml, selected per run"
prd: profiles
status: in-progress
created: 2026-12-08T19:53:10Z
updated: 2026-12-09T16:37:17Z
tracker_ref: "88"
---

# Epic: Profiles: named overrides of stages and bindings in yanf.toml, selected per run

## Overview
Delivers prd/profiles (R1 to R8): `[profile.<name>]` tables in `yanf.toml`,
selected per command with `--profile` or `YANF_PROFILE`, and per run with
`/yanf:run profile:<name>`. No profile is shipped.

| Task | Delivers | PRD |
|---|---|---|
| T-071 | Reading a profile, its limits, selecting it; the log field; gates unchanged under a profile | R1, R2, R3, R4 |
| T-072 | Hooks use every profile's role bindings; the template's commented example | R4, R8 |
| T-073 | The stage registry; the `epics` filter | R1, R6 |
| T-074 | `yanf components` reports profiles; `epic` on inbox task items | R5, R6, R7 |
| T-075 | `/yanf:run profile:<name>`; documentation | R7, R8 |

Five tasks where the PRD estimated about four: T-072 and T-073 are separate
so that each high-impact change is reviewed alone.

**Order.** T-071 → T-072 → T-073 → T-074 → T-075, one chain. T-073 doesn't
need T-072's code. It depends on it because two tasks stacked on the same
unmerged branch can't both be opened: `gh stack` is one line of branches, so
the second `yanf forge open` would stop with `needs-person`.

**What later epics can depend on.**
- prd/profiles-maintenance: T-073 (register `fix`), T-075 (the conductor
  argument), and the owner's step below before its profile is made active.
- prd/discovery-profile: T-073 (register `discover`), T-074.
- prd/fixture-compare: T-071 (`Config.load(root, profile=…)` reads no
  environment variable), T-074 (`yanf components --profile`).
- prd/watch-stage: its T-088 depends on T-075, the end of this chain, for
  T-073's registry (register `watch`).

## Approach
**Reuse.** Every consumer already reads the composition through
`Config.stages`, `Config.stage()`, `Config.roles` and
`Config.builder_slots`. T-071 makes those return the effective values, so
`yanf next` and `yanf new task --role` follow a profile with no change of
their own. Only `components.py` reads `raw["stage"]` directly; T-074 moves it
to the accessor.

**Module boundaries.**
- `config.py` (T-071): everything about a profile table. Other modules never
  read `raw["profile"]`.
- `cli.py` (T-071): the only place that reads `--profile` and
  `YANF_PROFILE`. `hooks.py` calls `Config.load(root)`, so it can't see a
  selection.
- `lifecycle.py` (T-073): the registry. `gates.py`, `risk.py`, `schemas.py`
  and the transition half of `lifecycle.py` are not changed.

**The interface T-071 provides** (T-072 to T-074 are written against it):

| Name on `Config` | Meaning |
|---|---|
| `Config.load(root, profile=None)` | `None` is the base composition. Raises `unknown-profile` or `bad-config` |
| `profile`, `epics` | The selected name and its `epics` list; each `None` when there is none |
| `stages`, `stage(name)`, `roles`, `builder_slots`, `stage_tables` | Effective values. `stage_tables` is new: every stage table by name |
| `profile_names` | Names defined in `yanf.toml`, in file order, valid or not |
| `profile_problems(name)` | R1 and R2 violations, as a list of `{key, message}`; never raises |
| `with_profile(name)` | A copy with that profile selected; same errors as `load` |
| `any_roles`, `any_builder_slots` | The R4 union over the base and every profile: `{slot: [agent, …]}` and a list of slots, every slot and agent from a profile a string. Never raise on a malformed profile table |

**ADR: the selection is an argument, not ambient state.**
*Context:* R4 needs hooks and gates to be independent of the selection, and
`YANF_PROFILE` is inherited by every child process.
*Decision:* only `cli.py` reads the flag and the variable, and passes the
name to `Config.load`. `yanf check` removes `YANF_PROFILE` from the
environment of the checks it runs.
*Alternatives considered:* `Config.load` reading the variable (hooks would
then have to opt out, and a forgotten opt-out would be silent).
*Consequences:* without the removal in `yanf check`, a `yanf components` or
test check would run under the profile, so R3's "`yanf check` behaves the
same" would not hold.

**ADR: `epics` filters inside the readiness rules.**
*Context:* `next_actions` offers one of two conflicting tasks and holds the
other back.
*Decision:* a task outside `epics` is skipped before it is considered, not
removed from the finished list.
*Alternatives considered:* filtering the result (a task outside the profile
could be "offered", hold back one inside it, and then be dropped, leaving
nothing).
*Consequences:* dependencies and conflicts with work in progress still count
across all epics.

**The registry T-073 provides:** `lifecycle.READINESS`, a plain dict of
`stage name -> (rule, per_task)`. `rule(repo)` returns a list of actions.
Later epics add their stage with one entry, and T-074 tests membership.

**Interpretations of the PRD** (for the person approving the plans):
- *`yanf init`* accepts `--profile` and ignores the selection: there is no
  `yanf.toml` yet to define one.
- *`epics` and `plan`:* an approved PRD with no epic is matched by the PRD's
  name, which is the default name of its epic.
- *`epics = []`* offers nothing for the five filtered stages. Leaving the key
  out means no filter.
- *The "failed `yanf forge open`" line of `yanf next`* follows `epics` too.
- *A stage table's own keys:* the known ones are type-checked; unknown ones
  are allowed, as in a base `[stage.*]` table.
- *The verdict step.* R2 lets a profile insert a verify step after the last
  base step, and the last role step records the verdict, so such a profile
  would hand the verdict to the new slot, against R2.4's intent. The profile
  stays valid, as R2 says. `yanf components` warns about it (T-074), and the
  conductor runs the base's last role step last (T-075). To find that step it
  makes one `yanf` call for the base composition, the one exception to R7's
  "`--profile <name>` on every call".
- *An agent in both a planning and a builder slot.* R4's union means that
  binding the implementer's agent to a planning slot in any profile stops it
  editing code in every run. Built as written; `yanf components` warns
  (T-074).

## Contracts
These must keep passing. An implementer may not edit them.
- `tests/test_lifecycle.py` and `tests/test_forge_open_note.py`: `yanf next`
  with no profile is unchanged, held ship actions included.
- Every test in `tests/test_hooks*.py` and `tests/test_chat_approvals.py`.
- `tests/test_risk_rules.py`, `tests/test_verify_binding.py`,
  `tests/test_inpr_binding.py`, `tests/test_check_evidence.py`: the gates.
- `tests/test_check_inbox_readiness.py`, `tests/test_builder_roles.py`,
  `tests/test_report_digest.py`.
- `tests/test_subprocess_guard.py`: no new entry in `SUBPROCESS_ALLOWANCE`
  or `FROZEN_ALLOWANCE` (a test may start 100 subprocesses).
- `yanf check` within its 120-second budget.
- The `--json` envelope `{ok, data, errors, next}` and exit codes 0, 1, 2.

## Owner's steps
- **Release after T-075 merges**, not between tasks: T-072's template names
  `/yanf:run profile:<name>`, which T-075 builds.
- **Make no profile active in a `yanf.toml` until a release that contains
  T-072 is installed.** Here agents run the engine from the checkout, but
  hooks run from the installed plugin, so T-072's rule applies only after the
  update. Until then an agent bound only in a profile is held by no role
  rule. This epic makes no profile active.
