---
task: T-130
result: FAIL
created: 2026-12-09T19:52:45Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/fixture-compare/updates/T-130/check.json
checks_passed: true
unchecked: false
commit: 6d282f548a4da05548b52a01dbba5dd1687a9ea15e694d4f9e4c055b6dbb6133
---

# Verify T-130: FAIL

## Summary
Third verify at 6d282f5: check.json PASS (clean tree, 89s); 23 in-process tests pass; script 227 lines (limit 260); scope is the two files. All five second-verify findings fixed with a test each. 75 hostile-input probes, each with and without --json (wrong types at every level SHAPE covers, null vs missing at every level, NaN/Infinity/1e999/1e200, a 5000-digit int, 100k-deep and 990-deep nesting, non-object top level, bad UTF-8, BOM, missing file, --json=1). All exit 1 or 2 with a named reason and strict JSON, except one: a JSON string escape for a lone surrogate (\ud800) in a case name, run error or claudeVersion gives a UnicodeEncodeError traceback in Markdown mode. AC1-AC7 are proven by named tests (sample_against_a_changed_copy, different_suite_is_refused, partial_side...reported_marked, no_recommendation, unknown_fields_are_ignored, the subprocess assertion, check.json). No qa suite in [feedback].

## Findings
- [medium] [correctness] plugins/yanf-sdlc/skills/compare/side_by_side.py:222 — a lone-surrogate escape (\ud800 or \udfff) in any printed string (case name, run error, claudeVersion, grader name) is valid JSON to json.loads, but print(render(data)) raises UnicodeEncodeError: a traceback, exit 1, no named reason. --json is unaffected (ensure_ascii). Plausible: Claude Code is JavaScript, and JSON.stringify writes a surrogate pair split by truncation as exactly these escapes. Fix: refuse such strings in load() naming the field (exit 1), or print with errors=backslashreplace; add a test row.
- [low] [correctness] side_by_side.py:132 — duplicate grader names within one run's results are accepted; pass_rate counts the run as passed if any copy passed, so a contradicting pair reads 1/1. Unlikely now that duplicate names in a case are refused; refuse or count it as not passed.
- [low] [correctness] side_by_side.py:79 — a case grader with no name is accepted; its row is named None (two unnamed graders are refused as duplicates). Require the name in check().
- [low] [correctness] side_by_side.py:113,119 — partial is read by truthiness, so partial: "false" marks the side partial. Conservative; add partial to SHAPE as a bool.
- [low] [contract] side_by_side.py:203 — --help --json prints argparse help text, not JSON (exit 0).
- [low] [docs] progress.md open item — the identical-NaN-in-config case does not read as differs: json.loads returns one shared NaN object, so dict equality matches by identity (probe exit 0). The open item can be closed.

## Review Guide

- side_by_side.py:201-223 main: where to reject or escape lone surrogates; choose between refusing at load (names the field) and backslashreplace on stdout (reports the text altered).
- side_by_side.py:94-100 same_suite: null and missing are now different definitions (decided at the second verify); confirm that holds for files from different Claude Code versions.
- side_by_side.py:130-134 pass_rate: the denominator is all runs; no result or scored: false counts as not passed. scored: false is still unobserved in any sample.
- side_by_side.py:22 MODELS: model and judgeModel are looked up by guessed names; a model difference isn't detected until a real file shows the field.
- side_by_side.py:86-87: a partial side missing a case is refused as a different suite, not reported as partial; T-134 will hit this when a cost ceiling cuts a run.
