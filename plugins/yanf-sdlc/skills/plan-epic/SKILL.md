---
name: plan-epic
description: Plan an approved YANF PRD into an epic and small tasks with dependencies, conflicts, file scope and risk ratings, then get high-risk plans reviewed. Use when `yanf next` offers a plan action (an approved PRD without an epic, or an epic without tasks).
argument-hint: "prd/<name> | epic/<name>"
allowed-tools: Bash(yanf *)
---

# Plan an epic

Target: `$ARGUMENTS`. Run `yanf gate check prd/<name>` first. Planning starts
only after a person has approved the PRD.

## 1. Plan (architect)

Dispatch the agent bound to `architect` (default
`yanf-sdlc:software-architect`):

> Plan prd/<name>: create epic `<name>` and its tasks, following your charter
> and practice-architecture. Every task needs scope, acceptance criteria and an
> impact × likelihood rating with a reason. Finish with `yanf deps <name>` and a
> clean `yanf validate --json`.

## 2. Check the plan (reviewer)

Separation of duties: the architect doesn't review its own plan. For every task
rated **high** risk, and for the epic as a whole if it has more than ten tasks,
dispatch the agent bound to `reviewer`:

> Review the plan for epic/<name> (read-only). For each high-risk task: is the
> scope as narrow as it can be, do the acceptance criteria cover the failure
> cases, is the rating right, and does the plan limit the damage (flag, staged
> rollout, rollback)? Return findings; don't edit.

Send the findings to the architect once to address. Report any that are left.

## 3. Hand over

- `yanf deps <name>`: show the waves.
- For each high-risk task, `yanf packet T-NNN`. A person approves it with
  `yanf gate approve T-NNN` before it can be built.
- If the tracker isn't markdown, `yanf next` will offer a sync action next.
