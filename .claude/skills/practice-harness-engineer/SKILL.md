---
name: practice-harness-engineer
description: Review checklist for changes to YANF's guardrails (hooks, gates, risk, permissions, tool lists, command contract). Load when reviewing as the harness engineer.
user-invocable: false
---

# Practice: Harness Engineer

## What counts as the harness

| Area | Files |
|---|---|
| Hooks | `plugins/yanf/hooks/hooks.json`, `plugins/yanf/lib/yanf/hooks.py` |
| Gates and approvals | `gates.py`, `lifecycle.py` preconditions, `schemas.py` (`GATED`, transitions) |
| Risk | `risk.py`, `[risk]` in any `yanf.toml` |
| Permissions | `.claude/settings*.json`, skills' `allowed-tools`, agents' `tools` |
| Contract | `cli.py` output and exit codes, `output.py` |

## Checklist

- [ ] **Deny rules:** none removed, narrowed, or made easier to bypass
      (try quoting, `env`, `git -C`, chained commands, another tool)
- [ ] **Fail-open stays honest:** errors still allow and log to
      `.yanf/cache/hook-errors.log`; nothing new fails open silently
- [ ] **Agent vs person:** anything only a person may do still checks
      `agent_type` or is denied outright; chat approvals stay main-conversation-only
- [ ] **Gates:** no new path to `approved`, `in-pr` or `done` that skips a precondition
- [ ] **Risk:** floors can't be lowered by an agent; a diff can only raise risk
- [ ] **Tools:** no agent or skill gained a tool without the task saying why
- [ ] **Tests:** every changed rule has a test that would fail if it were loosened
- [ ] **Docs:** `docs/cli.md` hook table matches the code

## Severity

Anything that loosens a constraint is **[high]**, even when intended: the
person approving must see it. Missing tests for a changed rule are **[medium]**.
