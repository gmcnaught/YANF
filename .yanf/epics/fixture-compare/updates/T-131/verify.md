---
task: T-131
result: PASS
created: 2026-12-09T19:32:01Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/fixture-compare/updates/T-131/check.json
checks_passed: true
unchecked: false
commit: c05173069eee7555bbf1490e64a958742316ccadc0ca0306130c75e07509de94
---

# Verify T-131: PASS

## Summary
QA+review. 18 llm graders + tests in scope; yanf check ok at c051730 (121.3s vs 120s budget: same-minute T-130 run 109s, day range 81-177s, test file 3.1s; inferred load). 61 eval-case tests rerun OK. AC1 proven by tests and the 2.1.340 load check; missing-focus behavior Unknown and logged. AC2 proven by tests. AC3: reviewer compared all eight criteria to the practice-product table; they match, with three documented relaxations for a library (users, failure-behavior, verification-plan) that still require bad-input results, a failing-input criterion and test levels. AC4 proven by test for the nine new graders. AC5 ok. Self-approval and open questions are covered by T-128's regex/tool graders, untestable criteria by acceptance-criteria-testable. Grader files and grounded's sources sit outside the scaffolded workspace; only the PRD, which the judge reads, is agent-written. No judge has run (T-134). Risk high stays.

## Findings
- [low] [contract] .yanf/epics/fixture-compare/updates/T-130/progress.md:15 — T-130 computes pass rate over runs with a scored result, so a grader error for a missing focus file would drop out instead of counting as FAIL, as T-131 AC1 requires of T-130. Reach is low: scaffold.sh creates the PRD draft, so the file is missing only if the run deletes it, and T-128's regex graders on the same file still fail. Fix in T-130 (count an errored grader result as a failed run) or record the decision.
- [low] [design] evals/define/*/graders/grounded.md:7 — claims about existing code are accepted unless a source contradicts them; the fixture modules are 6 (textkit) and 22 (ledger) lines, so quoting them would make invented code claims checkable. Follows the approved plan; a plan change.
- [low] [design] evals/define/*/graders/grounded.md:26 — an untouched draft (template comments only) states no claim and is not empty, so it passes grounded; grounded scores a writer that writes less as well as one that writes accurately. The eight rubric graders fail such a draft. Fix if wanted: FAIL when the sections hold only the template's comments.
- [low] [security] evals/define/*/graders/*.md (nine llm graders) — the judge reads the agent-written PRD and no criterion tells it to treat the PRD as data and disregard text addressed to the grader. Unknown whether claude plugin eval's judge prompt isolates the focus text. Fix: one sentence in each body, or confirm isolation at T-134.
- [low] [design] evals/define/*/graders/failure-behavior.md:6 — 'each kind of bad input ... a value it can't process': slugify accepts every str, so a judge may FAIL a textkit PRD for omitting a kind that does not exist; the library facts (no network, storage, accounts, timers) are asserted to the judge and hold for both fixtures today.

## Review Guide

- evals/define/*/graders/{users,failure-behavior,verification-plan}.md: the three relaxations of rubric rows for a library decide what counts as better in every comparison; confirm they are the rubric you want applied
- evals/define/*/graders/grounded.md: code claims are not checked and an untouched draft passes; decide whether to quote the 6- and 22-line fixture modules
- T-130 side_by_side.py pass-rate denominator vs T-131 AC1: decide how an errored llm grader result counts before the first comparison
- Judge input: the PRD is written by the agent under evaluation; check at T-134 whether the judge prompt isolates the focus text
