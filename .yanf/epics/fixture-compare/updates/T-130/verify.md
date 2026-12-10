---
task: T-130
result: PASS
created: 2026-12-10T02:28:37Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/fixture-compare/updates/T-130/check.json
checks_passed: true
unchecked: false
commit: ea7bc83470b830a0497655756ae231e78890fc5df65d62770151d802feebfe78
---

# Verify T-130: PASS

## Summary
Fourth verify at ea7bc83: check.json PASS (head ea7bc83, clean tree, 89s); 32 in-process tests pass (rerun); script 254 lines (limit 260); diff is the two scoped files. All six third-verify findings fixed, each with a test: lone surrogates refused naming the field (7 printed fields x 2 escapes), duplicate run grader names, nameless graders, partial/aborted/skippedPaidGraders as bools, --help --json in the result shape, identical NaN in config pinned. Verify-1/2 fixes hold (their tests still pass). Builder's extra decisions accepted: run grader names required (an unnamed result can't be attributed), aborted as bool (inferred; a wrong type is a named exit 1, not a wrong number), non-string error marked without text, unprinted lone surrogates ignored, non-UTF-8 label exit 2, unencodable stdout exit 2 with nothing written (both re-run as real processes). 33 extra probes in both modes (lone surrogates in model/judgeModel/suite.model/schemaVersion/config key/type/arms.without/dict error; null vs missing at every container; null run/grader/case name; 900-995-deep config; 100k-deep unknown field): all exit 0 or 1 with a named reason and strict JSON, no traceback. AC1-AC7 proven by named tests: sample_against_a_changed_copy, a_different_suite_is_refused_naming_the_difference, a_partial_side_with_an_error_and_skipped_graders_is_reported_marked, no_recommendation_and_no_grader_explanation, unknown_fields_are_ignored, the subprocess assertion in run_script, check.json. No qa suite in [feedback]. Risk medium fits the diff.

## Findings
- [low] plugins/yanf-sdlc/skills/compare/side_by_side.py:111-112 — grader definitions are compared with Python equality, so a config value changed between 1, 1.0 and true reads as the same suite (probe: exit 0). Compare json.dumps(value, sort_keys=True) per field if type changes should count.
- [low] plugins/yanf-sdlc/skills/compare/side_by_side.py:121 — recorded(): a top-level model: null shadows suite.model, so two sides with different suite.model and null top-level model get no warning (probe: exit 0, no warning). Fall back to suite when the top-level value is null. The field names are guessed anyway (MODELS).
- [low] plugins/yanf-sdlc/skills/compare/side_by_side.py:149 — a run grader's passed that isn't a bool (e.g. "true") silently counts as not passed; passed and scored aren't in SHAPE. Add them as bools so a format change is a named refusal, not a wrong rate.
- [low] plugins/yanf-sdlc/skills/compare/side_by_side.py:189,210 — a label with a newline breaks the Markdown title and the flags list (row() escapes it, these lines don't). Labels come from the operator; cosmetic.

## Review Guide

- side_by_side.py:29 RUN: aborted is typed bool by inference (no sample has it) and run grader names are required; if a real eval result differs, the script refuses naming the field rather than misreporting. Confirm that trade-off.
- side_by_side.py:147-151 pass_rate: denominator is all runs; no result, scored: false, or a non-bool passed counts as not passed. scored: false is still unobserved.
- side_by_side.py:22 MODELS: model and judgeModel names are guessed; a model difference isn't detected until a real file shows the field.
- side_by_side.py:100-103 same_suite: a partial side missing a case is refused as a different suite, not reported as partial; T-134's skill will hit this when a cost ceiling cuts a run.
