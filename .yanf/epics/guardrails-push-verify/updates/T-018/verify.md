---
task: T-018
result: FAIL
created: 2026-12-03T02:59:56Z
reviewer: Claude
check_evidence: .yanf/epics/guardrails-push-verify/updates/T-018/check.json
checks_passed: true
unchecked: false
---

# Verify T-018: FAIL

## Summary
Round-1 hole closed: mutation back to the round-1 open() regex fails 8 subtests (all three call-wrapped forms plus Path.open), and dropping the O_* alternative fails 4. Reads stay allowed: json.load(open(...)), cat, jq, yanf check, yanf review record, yanf commit, git -C wt diff. The diff only adds denies; test_hooks.py unchanged; check evidence (02:58:10) postdates HEAD 986e24c (02:57:12). Fails on the side effect only: the deny reason gives no way out for reads, and the double-quote workaround does not work. Risk high is right.

## Findings
- [medium] plugins/yanf/lib/yanf/hooks.py:60 EVIDENCE_REASON - a read like grep with a quoted one-letter pattern (a, w, x) on the evidence file is denied with a reason that talks only about writing evidence and names no alternative. Double quotes do not help: the mode-literal alternative at hooks.py:71 matches both quote kinds, so grep "a" is denied too (probed, main conversation and implementer). Add to the reason: reading is fine with the Read or Grep tools or jq; add a test that asserts the reason text.
- [low] hooks.py:71 - yanf review record is denied when its --summary/--finding text names the evidence file and quotes a mode letter, e.g. a reviewer quoting an open() write call. Note it in the reason or I-015.
- [low] cp, mv, dd of= and shutil.copy onto the evidence file are still allowed. These were never in the AC writer list or SHELL_WRITE; record them in I-015 with the other accepted shell bypasses.

## Review Guide

- hooks.py SHELL_EDITOR: the quoted-mode-literal alternative and its over-denial of quoted grep patterns
- hooks.py EVIDENCE_REASON: what an agent is told when a read is denied
- hooks.py _changes_commit: replay of Edit/MultiEdit, frontmatter-only compare
