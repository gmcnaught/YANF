---
name: practice-review
description: Review practice for YANF: the code review checklist, severity scale, verdict rules and the review-guide format. Load when reviewing a task's change or a plan as the reviewer.
user-invocable: false
---

# Review practice

## Checklist

Go through it in order; stop treating a change as "probably fine" at the first
real finding.

1. **Promise:** every acceptance criterion is met, and there's a test that
   would fail without the change. Map each criterion to its evidence.
2. **Correctness:** edge cases (empty, max, unicode, time zones, concurrency),
   error paths, resource cleanup, off-by-one, null handling.
3. **Security:** input validation, authorization on every new path, secrets,
   injection (SQL, shell, template), unsafe deserialization, logging of
   personal data.
4. **Scope:** the diff stays within the task's `scope`. Unrelated edits are a
   finding even if they're improvements.
5. **Contracts:** the epic's contract tests are untouched and passing.
6. **Risk:** does the actual diff justify a higher rating than the task has?
   Say so. Never suggest a lower one.
7. **Fit:** follows the codebase's patterns; no dead code, no debugging leftovers.

## Severity

- **[high]**: wrong behavior, a security hole, data loss, or an unmet
  acceptance criterion. Means **FAIL**.
- **[medium]**: a likely bug in an edge case, a missing test for a stated
  criterion, or a scope violation. FAIL unless trivial and noted.
- **[low]**: clarity, naming, small simplifications. PASS with notes.

A finding is `[severity] path:line — what's wrong, and what would fix it`.

## Verdict

- PASS only with passing check evidence and no high findings.
- When unsure whether something is a bug, say what you'd need to know. Don't
  guess either way.

## Review guide (for the human reviewer)

Two to five `--guide` lines pointing where a person's judgment matters most:
design choices, effects on other systems, security boundaries, anything you
couldn't verify. Each is `path or area: what to look at, and why`. Don't
repeat what the checks already proved.
