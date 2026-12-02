---
name: practice-implementation
description: Implementation practice for YANF: the test-first loop in a task worktree, commit conventions, the progress log, and when to stop and ask instead of guessing. Load when building a task as the implementer.
user-invocable: false
---

# Implementation practice

## The loop

1. Pick the next acceptance criterion.
2. Write a test that fails for the right reason. Run it and see it fail.
3. Make the smallest change that passes it.
4. `yanf check --task T-NNN`. Read the `summary` lines of any failure; they're
   short on purpose.
5. Tidy up while green, then commit.
6. Repeat until every criterion has a passing test.

Run `yanf check` early and often; it is the project's whole feedback loop, not
just the tests. Run single checks through it (`yanf check --only lint`) rather
than calling the tools directly: `yanf` is pre-approved, so it doesn't stop
for a permission prompt. Checks come from the control checkout's `yanf.toml`,
so changing `yanf.toml` in your worktree doesn't change what you're checked
against. Never weaken a check to get a pass (skip markers, loosened
assertions, lint ignores) unless the task says to.

## Commits

- On the task branch in the worktree, one logical change each:
  `git -C <worktree> add <paths>`, then `git -C <worktree> commit -m "…"`.
- Message: `T-NNN: <what changed, imperative>`.
- Don't commit generated files, secrets or local config.

## Progress log

`.yanf/epics/<epic>/updates/T-NNN/progress.md` in the control checkout. Append,
don't rewrite:

```
## <date>
- Did: …
- Decided: … (why)
- Open: …
```

The reviewer and the person reading the PR use it to understand your choices.

## Stop and ask, don't guess

Stop, log it, and `yanf advance T-NNN blocked --why "…"` when:
- a requirement is ambiguous, or the code contradicts it
- the work needs files outside `scope`
- a contract test would have to change
- the same check fails three times for different reasons
- you'd need a secret, a service or a decision you don't have

A good blocker says what you tried, what you need, and the options you see.
