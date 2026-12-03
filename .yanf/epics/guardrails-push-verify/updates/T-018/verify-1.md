---
task: T-018
result: FAIL
created: 2026-12-03T02:56:13Z
reviewer: Claude
check_evidence: .yanf/epics/guardrails-push-verify/updates/T-018/check.json
checks_passed: true
unchecked: false
---

# Verify T-018: FAIL

## Summary
Fixes 2 and 3 hold (mutations: dropping the NotebookEdit branch fails 3 subtests; reverting to whole-file commits() fails 9). Fix 1 allows reads, and open(p,'w'), mode='a', 'r+', 'wb', file=/mode= kwargs and os.O_WRONLY are still denied, but the write-mode regex reopened a hole 21ef192 closed: a path argument containing parentheses. All ACs otherwise met; 425 tests pass; test_hooks.py unchanged; check evidence postdates 8877a49. Risk high is right.

## Findings
- [medium] plugins/yanf/lib/yanf/hooks.py:68 — \bopen\([^)]*, stops at the first ')', so a write whose path is a call is no longer denied: open(Path(P), 'w'), open(os.path.join(P), 'w'), open(str(P), 'w') with P the updates/T-001 check file. 21ef192 denied all three. Allow one level of nested parens in the argument list and add these to test_shell_writes_denied.
- [low] hooks.py:68 — also newly allowed vs 21ef192: a mode held in a variable (open(P, m)) and perl's open(F, '+<', P). Inherent to allowing reads; record them in I-015 with the other accepted shell bypasses.
- [low] tests/test_hooks_evidence.py — the O_(WRONLY|RDWR|CREAT|TRUNC|APPEND) alternative is untested: deleting it leaves the suite green. Add an os.open(P, os.O_WRONLY) deny case.

## Review Guide

- hooks.py SHELL_EDITOR/_WRITE_MODE: the write-mode open() pattern, nested-paren arguments
- hooks.py _changes_commit: replay of Edit/MultiEdit against the file, frontmatter-only compare
- hooks.py _names_evidence fallback: unresolved paths in a command mentioning .yanf (known over-denial, I-015)
