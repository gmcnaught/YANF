---
task: T-018
result: PASS
created: 2026-12-03T03:02:41Z
reviewer: Claude
check_evidence: .yanf/epics/guardrails-push-verify/updates/T-018/check.json
checks_passed: true
unchecked: false
---

# Verify T-018: PASS

## Summary
Round-2 medium fixed: Bash evidence denials now use SHELL_EVIDENCE_REASON, which names the Read/Grep tools and jq/cat for reads; the Edit-side reason is unchanged. test_shell_deny_reason_points_to_reads covers it: mutating the reason text fails 3 subtests, and so does pointing the call site back at EVIDENCE_REASON. Since round 2 only the reason constant and its use changed (986e24c..HEAD), so the rules are the same. Probed as main and implementer: the round-1 call-wrapped open() and Path.open writes, echo > and sed -i are still denied; cat 2>/dev/null, cat 2>&1|head, grep > /tmp, jq, json.load(open()) and yanf check are allowed. test_hooks.py is unchanged, the diff only adds denies, and the hook tests pass. check.json (03:01:31, ok, 57.5s of 120s) postdates the tip 9b20fb0 (03:00:33), and the worktree is clean. Risk high is right. Round-2 lows are in I-015.

## Findings
- [low] tests/test_hooks_evidence.py:208 - the reason test runs only as the main conversation, not as implementer; the reason doesn't depend on role (probed both), so it's informational.

## Review Guide

- hooks.py SHELL_EVIDENCE_REASON: the wording an agent sees when a quoted grep pattern on the evidence is denied
- hooks.py SHELL_EDITOR: the quoted-mode-literal alternative still over-denies some reads (accepted; the reason now points to Read/Grep)
- hooks.py _changes_commit: replay of Edit/MultiEdit, frontmatter-only compare
