# T-130 progress

## 2026-12-09
- Did: added `plugins/yanf-sdlc/skills/compare/side_by_side.py` (199 lines;
  imports `argparse`, `json`, `sys`, `pathlib` only) and
  `tests/test_compare_side_by_side.py` (12 tests, 0.1s, in-process, each run
  asserts 0 subprocesses started). Commit `c46297c`.
- Verified: `yanf check --task T-130` PASS (109s). The test file was run before
  the script existed and failed (first on the missing script, then on the
  200-line limit, twice) before it passed.
- Decided: **`--json` prints `{"ok", "data", "errors", "next"}`**, the engine's
  shape, though this isn't a `yanf` command. A refusal with `--json` prints
  `ok: false` and the message in `errors` on stdout (exit 1); without `--json`
  the message goes to stderr and stdout is empty.
- Decided: **a grader's pass rate is passed runs over the runs that have a
  result for it** (and whose result doesn't say `scored: false`), not over all
  runs. A run that erred and has no grader results is then listed under
  "Incomplete or failed runs" rather than counted as a failure of every grader.
  The Markdown column heading says "passed runs / graded runs".
- Decided: **"runs per case" in the header is the number of runs in the file**
  (`arms.with`), not `cases[].runsPerCase`. Observed: the T-128 sample records
  `runsPerCase: 3` for a run started with `--runs 1` and holds one run.
- Decided: two grader definitions are the same when `type`, `weight` and
  `config` are equal. Other keys of a definition are ignored (the
  unknown-fields criterion). A difference inside `config` is named by key
  (`config.pattern`), without printing either value.
- Decided: a case whose `aggregates.score` isn't a number is shown as `n/a`,
  left out of that side's mean, and counted under `notCompared` (printed only
  when above 0).
- Decided: a run's `error` text is printed (whitespace collapsed, at most 200
  characters). Grader `explanation` text is never read.
- Decided: file-not-found and unreadable files are exit 2; invalid JSON, a
  non-object, `schemaVersion` other than 1, or no `cases` list of named cases
  are exit 1. `--help` is exit 0.
- Unknown: **where a result document records the model and the judge model.**
  The T-128 sample (Claude Code 2.1.340) records neither. The script looks for
  `model` and `judgeModel` at the top level and under `suite` (the `MODELS`
  table, one line to change), prints "not recorded" when absent, and warns when
  the sides differ. Until a file with those fields is seen, a model difference
  between sides isn't detected.
- Unknown: what `scored: false` on a per-run grader result means (every result
  in the sample has `scored: true`). The script leaves such results out of the
  pass rate. Inferred, not observed: it marks graders that don't count toward
  the run's score.
- Open: a partial side that is missing a case is refused (exit 1, "case … is
  only in a"), by the same-suite rule. A partial side with all its cases is
  reported and marked. The task doesn't say which wins when both apply.
- Note: `skills/compare/` holds only this script until T-134 adds `SKILL.md`.
- Note: a Bash hook refused a heredoc Python script that edited the two files
  ("git config file write denied"); the edits were made with the Edit tool.
