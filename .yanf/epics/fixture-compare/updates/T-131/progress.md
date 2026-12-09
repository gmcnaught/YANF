# T-131 progress

## 2026-12-09
- Did: added nine `llm` graders to `graders/` in both `evals/define/textkit/` and
  `evals/define/ledger/` (`summary`, `problem`, `users`, `requirements`,
  `acceptance-criteria-testable`, `failure-behavior`, `verification-plan`,
  `out-of-scope`, `grounded`), each `type: llm` with
  `focus: { source: file, path: <the case's PRD> }` and a body of one `PASS if …`
  paragraph and one `FAIL if …` paragraph. `tests/test_eval_cases.py` gains
  `LlmGraderTest` (8 tests) and three negative rows in `GraderSetTest`. Commit
  `c051730`. No model run.
- Verified: `yanf check --task T-131` PASS in 121.3s (over the 120s budget: the
  test step took 119.5s; `tests/test_eval_cases.py` alone is 61 tests in 3.1s).
  The new tests were seen failing first (4 failures, 60 errors: no grader files),
  then passing.
- Verified, $0 load-only check (Claude Code 2.1.340): an archive of `c051730`
  (`evals`, both plugins, `.claude-plugin`) in the scratchpad, both define
  scaffolds replaced with `exit 1`, `ANTHROPIC_BASE_URL` at a closed port,
  `claude plugin eval . --case 'define-*' --runs 1 --ablation none --scaffold
  --trust-plugin --no-publish --max-cost-usd 0.01`. Observed: both cases load
  with 20 graders; each `llm` grader's config is `{criteria: <the body>, focus:
  {source: file, path: .yanf/prds/<name>.md}}`; `scaffold failed (exit 1)`, 0
  turns, cost 0. Result:
  `/private/tmp/claude-501/s/550130547918/scratchpad/out/result.json`.
- Tests, by acceptance criterion:
  1. Nine graders, `llm`, file `focus`, PASS and FAIL, missing PRD:
     `test_each_is_an_llm_grader_that_reads_the_cases_prd` (the frontmatter is
     exactly `type` and `focus`),
     `test_each_body_is_a_pass_condition_then_a_fail_condition_that_covers_a_missing_prd`
     ("the PRD file is missing or empty" is in the FAIL paragraph and not in the
     PASS one), `test_the_graders_are_the_ones_the_tests_cover` (now 20 names).
  2. Byte-identical rubric graders, `grounded`'s quotes:
     `test_the_rubric_graders_differ_between_the_cases_only_in_the_prd_path`
     (bytes compared after replacing the PRD path, which occurs once; no rubric
     grader holds a case's PRD name or package name) and
     `test_grounded_quotes_its_cases_answers_and_intake_text_word_for_word` (the
     six answer lines of `prompt.md`, and the intake title and description from
     `scaffold.sh`, each once; none of the other case's).
     `GraderSetTest` now sets a case's answers and intake text aside too, so
     `grounded` must be the same in both cases outside its quotes; negative rows:
     a rubric criterion without its missing-file condition, a changed instruction
     in `grounded`, a changed number in a quoted answer.
  3. PASS text against the rubric (the reviewer's check): each rubric grader's
     frontmatter comment is its row of practice-product's table word for word
     (`test_each_rubric_grader_carries_its_row_of_the_rubric_word_for_word`,
     read from the SKILL.md), so the row and the criterion made from it are in
     one file. A change to the table fails that test until the grader follows.
  4. Names: `test_no_llm_grader_names_a_skill_a_side_or_an_expected_winner`
     (`skill`, `profile`, `branch`, `side`, `baseline`, `win…`, `better`, `worse`,
     and every hyphenated skill name under `plugins/yanf-sdlc/skills/`).
- Decided: **the rubric criteria name no fixture fact.** The task says both "made
  concrete for this fixture" and "the same in both cases". Each criterion is
  concrete for what the two fixtures share: a small library called by developers'
  scripts, with no network, storage, accounts or timers.
- Decided, where a row doesn't fit a library (the reviewer should read these
  three first):
  - `failure-behavior`: bad input (wrong type, empty, can't be processed) with
    the exact result or error; partial failure only "where one call takes
    several values"; expiry, outage and abuse by a stranger "don't apply: the
    section may say so or leave them out". It also reads the Acceptance Criteria
    section for the row's "at least one criterion covers a failure".
  - `verification-plan`: which tests and at which level; "there is no stranger
    to keep out: the section may say so or leave access out".
  - `users`: "what they mustn't" is met by saying who never calls the library,
    or that it has nothing to restrict and why.
- Decided: `out-of-scope` fails a section that says "None"; `problem` fails a
  section that only describes the missing feature or the fix; `requirements`
  lists the practice's vague words plus "correct" and "properly".
- Decided: **`grounded` doesn't quote the fixture's code.** The task has it quote
  the intake text and the answers; the judge reads only the PRD and the
  criterion. The criterion says so: a statement about existing code isn't counted
  against the PRD unless a source contradicts it. It also counts a restatement
  and "a consequence that follows directly from a source" as traced. Quoting the
  code would make that checkable and is a plan change.
- Decided: the sources sit inside the PASS paragraph (after "PASS if", before
  "FAIL if"), so the body is still one PASS and one FAIL condition; a test holds
  the order.
- Decided: the three-hyphen test now allows text after the closing line for
  `llm` graders only, and requires none in it; every other grader still ends at
  its closing line. `test_each_cases_graders_read_its_prd` counts 13 `path:`
  values per case (4 regex, 9 llm).
- Note: the 18 files were written by a throwaway script
  (`/private/tmp/claude-501/s/550130547918/scratchpad/make_graders.py`, not
  committed); the tests keep the two cases and the quotes in step.
- Open, **Unknown until a model run (T-134 or the owner's check)**: what
  `claude plugin eval` does with an `llm` grader whose `focus` file is missing:
  a FAIL verdict from the judge, or a grader error before the judge reads
  anything. The load-only check can't show it (no run reached grading). Until it
  is observed, T-130's report must count a grader error as a FAIL, as the
  acceptance criterion says.
- Open: no judge has read these criteria. `grounded`'s criterion is 2,900
  characters (textkit) and 4,100 (ledger) plus the PRD; the docs advise `llm`
  graders for short output, and the judge defaults to haiku. Vote stability is
  Unknown.
- Open (outside the scope, not changed): `evals/README.md` doesn't mention the
  judge graders or their cost (27 judge calls per run).
