---
name: practice-review
description: Review practice for YANF: the code review checklist, severity scale, the finding format and its categories, verdict rules and the review-guide format. Load when reviewing a task's change or a plan as the reviewer.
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
- **[info]**: worth knowing, nothing to fix. Never affects a verdict.

## Findings

A finding is one line, in one of two forms:

```
[<severity>] [<category>] <path>[:<line>] — <what's wrong, and what would fix it>
[<severity>] [<category>] <what's wrong, and what would fix it>
```

For example: `[high] [security] src/api/users.py:42 — the new route checks no
role; require admin`.

- Use the first form whenever the finding is about a file. The second is for
  findings with no one place (a criterion nothing exercises).
- One word in each bracket: a severity from the list above, then a category
  from the list below.
- The path is relative to the repository root: `src/x.py`, not
  `.yanf/worktrees/T-NNN/src/x.py` and not `/Users/…/src/x.py`. A path that
  isn't counts toward no area of the code.
- The dash is an em dash (`—`) with a space on each side. With a hyphen, or
  without the spaces, the engine finds no path.

### Categories

The first seven are the checklist's items.

- `criteria`: an acceptance criterion is unmet, unproven or contradicted
  (checklist item 1, Promise).
- `correctness`: the code does the wrong thing: edge cases, error paths,
  cleanup.
- `security`: validation, authorization, secrets, injection, personal data in
  logs, or a loosened guardrail.
- `scope`: the diff changes something outside the task's `scope`.
- `contracts`: a contract test or a named contract was changed or broken.
- `risk`: the diff justifies a higher rating than the task has.
- `fit`: it goes against the codebase's patterns; dead code; debugging
  leftovers.
- `tests`: a test is missing, can't fail, or checks the wrong thing.
- `docs`: documentation, comments or help text are wrong or missing.
- `other`: none of the above. The last resort.

A project can add its own in `yanf.toml` (`[review] categories =
["accessibility"]`); use one when it fits better than a default.

When two categories fit, choose the one that names what would have prevented
the finding. A missing authorization check is `security`, even though a test
would have caught it.

## Verdict

- PASS only with passing check evidence and no high findings.
- When unsure whether something is a bug, say what you'd need to know. Don't
  guess either way.

## Review guide (for the human reviewer)

Two to five `--guide` lines pointing where a person's judgment matters most:
design choices, effects on other systems, security boundaries, anything you
couldn't verify. Each is `path or area: what to look at, and why`. Don't
repeat what the checks already proved.
