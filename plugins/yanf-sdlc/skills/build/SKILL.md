---
name: build
description: Build one YANF task. Creates its worktree and branch with `yanf start`, dispatches the implementer there, and confirms it ended either in verify (checks passing) or blocked with a reason. Use when `yanf next` offers a build action.
argument-hint: "T-NNN [agent]"
allowed-tools: Bash(yanf *), Bash(git -C *)
---

# Build a task

Task: first word of `$ARGUMENTS`. Agent: the second word, if given; otherwise
the one bound to the `implementer` slot (default `yanf-sdlc:implementer`).

## 1. Start

```
yanf start T-NNN --json
```

This creates `.yanf/worktrees/T-NNN` on the task branch. The branch is stacked
on a prerequisite that's still in review, or else on the base branch. It also
moves the task to in-progress. On failure, report `errors[].code`
(`blocked-by-deps`, `gated`, `conflict`, `no-git`) and stop.

## 2. Dispatch

Dispatch the implementer agent with:

> Build T-NNN in the worktree at <worktree> (branch <branch>, based on <base>).
> Follow your charter: test-first, commit as you go, and finish with
> `yanf check --task T-NNN` passing and `yanf advance T-NNN in-verify`, or
> `yanf advance T-NNN blocked --why "…"` if you can't.

For several tasks from the same `yanf next` pass, start each one and dispatch
the agents together. Each has its own worktree.

## 3. Confirm

`yanf show T-NNN --json`. The status must be `in-verify` or `blocked`.
- `in-verify`: done. The conductor runs verify next.
- `blocked`: report the reason. It's in `yanf inbox`.
- still `in-progress`: the agent stopped early. Resume it once with what's
  missing (usually a passing `yanf check`). If it stops again, report it.
