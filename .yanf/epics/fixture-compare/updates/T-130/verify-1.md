---
task: T-130
result: FAIL
created: 2026-12-09T19:31:51Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/fixture-compare/updates/T-130/check.json
checks_passed: true
unchecked: false
commit: c46297ce4fc15f760a1e681ab4d4fd9d4e3602f188142f70783b9af1111d88aa
---

# Verify T-130: FAIL

## Summary
Acceptance criteria 1-7 are proven by the 12 in-process tests (rerun at c46297c: OK) and by check.json (PASS at c46297c, clean tree). Deltas are b - a, and a lower b counts as 'a higher' (probe: b 0.5 vs a 1 gives diff -0.5, aHigher 1). No subprocess, no model, no file writes. FAIL on one medium finding: a document that is valid JSON but has the wrong types gives an uncaught traceback, not a named exit-1 refusal, and with --json stdout is empty.

## Findings
- [medium] [correctness] plugins/yanf-sdlc/skills/compare/side_by_side.py:42,46,99,105,135,189 — valid JSON with wrong types gives an uncaught traceback instead of a named exit-1 refusal. Probes: arms=[1] or aggregates=[1] (AttributeError), graders=5 or a run's graders=5 (TypeError), a grader name that is a list (unhashable TypeError), costUsd='abc' (ValueError in render, Markdown only). With --json, stdout is empty, so the T-134 skill gets no {ok,errors}. Fix: run compare and render inside the try and turn TypeError/AttributeError/ValueError into a Refuse that names the file, or add type guards. Add one test row per shape.
- [low] [correctness] side_by_side.py:106,121-129 — a NaN or Infinity score (Python's json accepts them) is counted in none of aHigher/bHigher/ties/notCompared, and --json prints a bare NaN token, which is invalid JSON. Fix: math.isfinite in score().
- [low] [correctness] side_by_side.py:51,118 — duplicate case names are accepted. Each of a's duplicates is compared with b's last case of that name. Fix: refuse a duplicate in load().
- [low] [contract] side_by_side.py:182-186 — with --json, exit 2 (missing file, bad arguments) prints text on stderr and nothing on stdout, while exit 1 prints {ok:false}. State this in the docstring or emit JSON for both.
- [low] [correctness] side_by_side.py:126-127 — when one side's case score is missing, the two means are taken over different sets of cases. notCompared is printed, but the means aren't marked.

## Review Guide

- side_by_side.py:20 DEFINITION and :21 MODELS: suite identity is type/weight/config per grader (all keys of the sample's definitions). Model and judge model are looked up as model/judgeModel and the T-128 sample records neither, so a model difference between the sides is not detected until a real file shows where eval records them (Unknown).
- side_by_side.py:97-101 pass_rate: the denominator is runs with a scored result for that grader, so an errored run with no grader results drops out of the denominator and is listed under 'Incomplete or failed runs' rather than counted as a failure. Decide whether that is the reading you want.
- side_by_side.py:76 runsPerCase counts the runs present in the file, not cases[].runsPerCase (the sample says 3 and holds 1).
- Open from progress.md: a partial side that is missing a case is refused by the same-suite rule rather than reported as partial. The task doesn't say which rule wins; T-134's skill will hit this when a cost ceiling cuts a run.
