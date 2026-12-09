---
task: T-082
result: PASS
created: 2026-12-09T18:46:05Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/role-overlays/updates/T-082/check.json
checks_passed: true
unchecked: false
commit: 9a3315ff53475ad125de6f8ae9b4468dbee1d42d90b7c9ded08bb8a329858df1
---

# Verify T-082: PASS

## Summary
All 15 acceptance criteria proven by tests/test_agentfile.py (37 tests, rerun green) and yanf check at 9a3315f (clean tree, 88.8 s of 120). Diff stays in scope (agentfile.py, test_agentfile.py). The 9a3315f fix holds: disallowedTools entries cover exact names, Name(pattern) entries, mcp__server (all of that server's tools, not mcp__serverx), and * patterns (mcp__gh__*, mcp__*, *, Web*, mcp__*__delete_*), each tested with and without a base tools line. The read-back test patches out _checked_values and still gets a refusal. Probes agree. One high item is still open, and it is the owner's decision for the epic, not a T-082 defect: the task's criteria require copying the base's other lines byte for byte, and nothing calls this module until T-083. No qa suite exists; for a module with no callers, unit tests are the behavior evidence.

## Findings
- [high] [open owner decision, epic role-overlays; not counted against T-082] plugins/yanf/lib/yanf/agentfile.py:471-477: generate copies a base's permissionMode, hooks and mcpServers lines byte for byte (probe: permissionMode: bypassPermissions is kept). Claude Code ignores these keys in a plugin agent and honors them in a project agent, so a built yanf-<slot> could get permissions its base never had in effect. This must be decided at T-083's plan approval, before T-084 writes files. AgentFile.keys already gives T-083 what it needs to refuse such a base.
- [low] plugins/yanf/lib/yanf/agentfile.py:499-506: the read-back check compares the result with the requested values and re-checks disallowedTools, but does not re-check that the overlay tools are a subset of the base's tools. Only _checked_values enforces the subset. Add back.tools ⊆ agent.tools (when agent.tools is not None) to the read-back condition.
- [low] plugins/yanf/lib/yanf/agentfile.py:374-382: disallowed matching is case-sensitive (disallowedTools: bash does not refuse Bash), and mcp__gh__ with trailing underscores covers nothing. Claude Code's own case handling is not known here; the scratch-project run is the check.
- [low] yanf.toml:84: there is no qa suite ([feedback.suites.qa] is commented out). This is a project-readiness gap, not a T-082 defect.

## Review Guide

- agentfile.py generate / epic For the owner to decide: the permissionMode, hooks and mcpServers keys are copied into a project agent, where Claude Code honors them. Decide at T-083's plan approval whether a plugin base with these keys is refused as bad-base. This is the open high item from the harness review.
- agentfile.py:_disallowed (lines 367-384): the matching rules are a guess at Claude Code's permission-rule semantics (an MCP server prefix, * as .*, a pattern entry refusing the tool's bare name). Check that they are at least as broad as Claude Code's rules. Only the PRD's scratch-project run tests this against Claude Code.
- agentfile.py:AgentFile docstring: an empty tools: line reads as [] here, while YAML reads null and Claude Code may then give every tool. T-083 and T-085 must not report such a base as having no tools.
- agentfile.py:_entries/_check_closed: the line scanner refuses anything it can't read the way YAML would. Confirm that refusing (bad-base) rather than guessing is acceptable for other plugins' agent files.
