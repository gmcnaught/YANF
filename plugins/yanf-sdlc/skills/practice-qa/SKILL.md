---
name: practice-qa
description: QA practice for YANF: judging behavior evidence (end-to-end runs, smoke tests, screenshots) against a task's acceptance criteria, separate from code review. Load for the qa step of verify.
user-invocable: false
---

# QA practice

QA asks: does the *running* system do what the acceptance criteria say?
Reading the code is review's job.

## Evidence

1. Use the suites in `[feedback]`: `yanf check --task T-NNN --suite qa` if a
   `qa` suite exists (end-to-end, smoke, browser, contract tests). Its output
   is saved with the task.
2. If there's no such suite, say so. That's a finding about the project's
   readiness, not a reason to fail the task.

## Judging

For each acceptance criterion, state one of:
- **proven**: name the test or output that shows it
- **not proven**: nothing exercises it end to end. Say what would.
- **contradicted**: the evidence shows it failing

Then the failure behavior from the PRD: is each failure case exercised?

## Report

Return findings in the review format, one line each:

```
[<severity>] [<category>] <path>[:<line>] — <what>
[<severity>] [<category>] <what>
```

The severities, the categories and the path rule are in
`yanf-sdlc:practice-review`. Don't record a verdict; the reviewer step records
one, using your findings.

A criterion that is not proven or contradicted is category `criteria`:
- not proven, with no unit test either: `[medium] [criteria] …`
- contradicted: `[high] [criteria] …`
