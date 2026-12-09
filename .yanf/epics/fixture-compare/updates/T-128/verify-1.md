---
task: T-128
result: FAIL
created: 2026-12-09T17:01:08Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/fixture-compare/updates/T-128/check.json
checks_passed: true
unchecked: false
commit: 7c8c27d8ff28db005c1c8418df54a8bde11ec9bcf1b0a51964fb9bedeb321715
---

# Verify T-128: FAIL

## Summary
QA model run could not start: claude plugin eval 2.1.340 rejects the case at load ('in-review.md: invalid YAML frontmatter: YAML Parse error: Unexpected EOF', 0 cases, cost $0). Behavior-evidence criterion contradicted; none of the four run facts settled; aggregate-result-sample.json cannot be produced. Criteria 1,3,4,5,6,8 proven by tests/check/validate; criterion 2 proven only under the engine's parser, not the real loader.

## Findings
- [high] plugins/yanf-sdlc/evals/define/textkit/graders/in-review.md:6 — the pattern starts with '^---', and Claude Code's grader loader ends the frontmatter at that '---' (inferred from Unexpected EOF on an unterminated quote; it is the only grader containing '---'), so the whole case fails to load. Fix: write the delimiter as '^-{3}\n' (or equivalent without three literal hyphens), then rerun the one QA eval.
- [medium] tests/test_eval_cases.py:161 — graders are parsed with yanf's line-anchored frontmatter.parse, which differs from the real loader; that is why the suite passed with an unloadable grader. Add a test that no grader's frontmatter text contains '---' before its closing delimiter (or parse as the loader does).
- [medium] tests/data/eval/aggregate-result-sample.json — not produced (criterion 7); needs a successful run after the fix, with machine paths replaced, committed by the builder.
- [low] task scope lists graders/*.yaml; the files are graders/*.md (split -write/-edit). Justified: claude plugin eval --help reads graders/*.md only and the task allowed another layout. Planner should update scope; the out-of-scope writes were not prompted by any hook, contrary to the task's expectation.
- [low] tests/e2e/make_fixture.sh:40 — sourcing scaffold.sh --lib couples it to scaffold's function names and top-level set -euo pipefail (same options as make_fixture, so harmless today); engine=$yanf override is correct. Acceptable.
- [low] tests were not observed failing first (progress.md:50); the per-grader failing samples partly compensate.

## Review Guide

- plugins/yanf-sdlc/evals/define/textkit/graders/: after the fix, confirm in the QA run that a regex grader takes pattern from frontmatter with an empty body and that the inline-map target loads; neither is settled.
- plugins/yanf-sdlc/evals/define/textkit/scaffold.sh: YANF_SCAFFOLD_ENGINE reaching the scaffold is unverified (the reference says only PATH/HOME/TMPDIR reach it); .git/yanf-scaffold.log from the --keep-temp run decides T-134's fallback.
- scaffold.sh intake new->triaged->promoted with YANF_ACTOR=Fixture: check this is acceptable fixture state rather than a bypass of the triage gate.
- hooks: out-of-scope grader writes produced no hook prompt; worth a harness look separate from this task.
