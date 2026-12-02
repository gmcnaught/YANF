---
name: practice-architecture
description: Architecture practice for YANF: decomposing an epic into small tasks, setting dependencies, conflicts and scope, rating risk as impact × likelihood, and writing contracts. Load when planning or re-planning as the architect.
user-invocable: false
---

# Architecture practice

## Decomposition

- **Small:** one implementer finishes it and one reviewer reads it in a sitting.
  A few hundred changed lines at most. Ten tasks or fewer per epic; if you need
  more, split the epic.
- **Whole:** each task ships something checkable, with its tests. Don't
  split by layer ("models", then "API", then "tests"). Split by behavior.
- **Written requirements:** the Description and Acceptance Criteria stand on
  their own. The implementer won't see this conversation.
- **Reuse first:** name the existing modules a task should extend.
- **Readiness gaps are tasks:** missing tests or lint around code the epic
  touches become the first tasks, so later ones have a feedback loop.

## Dependencies, conflicts and scope

- `--depends`: B can't start until A is at least in review. B is then built
  on A's branch as a stacked PR. Use it only when B needs A's code.
- `--conflicts`: the two tasks would edit the same files. They won't be built
  at the same time, but either can go first.
- `--serial`: nothing else may build alongside it (sweeping renames, formatting).
- `--scope`: path globs the task may edit (`src/auth/**`, `tests/auth/*.py`).
  Edits outside it make the hook ask a person. Keep it narrow but real:
  include the tests.
- Aim for wide waves (`yanf deps`): parallel work is the speed-up.

## Checks and what a task can prove

`yanf check` always runs the control checkout's `[feedback]` against the
task's code. A branch can't redefine the gate it's judged by. So:
- A task can't be verified by a check it adds. Write the criterion as "the
  command passes when run directly" and treat the `yanf.toml` change as a
  separate decision for a person. Agents' edits to `yanf.toml` ask first.
- If the feedback loop itself is broken (tests don't run), say so first. A
  person fixes `[feedback]`, or the first task makes the existing command pass
  without changing it.

## Risk: impact × likelihood

Rate both, and say why in `--risk-why`. The tier comes from `[risk.matrix]`.

| | Impact means… |
|---|---|
| high | data loss, money, security or auth, user-facing outage, irreversible migration |
| medium | a visible feature breaks for some users; recoverable with a deploy |
| low | internal, cosmetic or easily reverted |

| | Likelihood means… |
|---|---|
| high | new territory, no tests around it, concurrency, external systems |
| medium | changes existing behavior with partial test coverage |
| low | additive, well-tested area, a pattern used before |

When unsure, rate higher. High-risk tasks need a person's approval of the
plan, so make the Technical Notes say how the damage is limited: a flag, a
staged rollout, or a rollback path.

## Contracts

The epic's Contracts section lists the edge tests that must keep passing:
end-to-end flows, API schemas, load limits. Implementers may not change them.
If the PRD needs a contract to change, make that its own task, rated at least
medium impact.

## ADR (when a decision needs recording)

In the epic's Approach section: **Context**, **Decision**, **Alternatives
considered**, **Consequences**. Three to six lines each.
