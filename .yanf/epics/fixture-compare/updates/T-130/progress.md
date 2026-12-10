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

## 2026-12-09 (after verify FAIL at c46297c)
- Did: all five reviewer findings, test-first, in commit `d008163` (WIP). The
  test file has 18 tests; 17 pass. `test_shipped_shape` fails: the script is
  220 lines and the task's Technical Notes say "Under 200 lines".
  `yanf check --task T-130` was not run on this commit (the test check would
  fail on that one test).
  1. Wrong types: `load()` checks every field the script reads against one
     declared `SHAPE` and refuses with exit 1 naming the file and the field,
     e.g. ``b.json: `cases[0].arms.with[0].graders` is not a list``. 14 rows
     (arms, arms.with, a run, aggregates, score as string and as `true`, case
     graders, run graders, grader names, costUsd, durationSeconds,
     claudeVersion, partialReason), each for side a and b, with and without
     `--json`.
  2. Non-finite: a `NaN`, `Infinity`, `-Infinity`, `1e999`, or a number of
     1e100 or more in a field the script reads is refused (exit 1). `--json`
     output uses `allow_nan=False`; the tests parse it with a strict parser.
  3. Duplicate case names: exit 1, "case … appears more than once".
  4. `--json` with exit 2 (missing file, bad arguments) prints
     `{"ok": false, "data": null, "errors": [...], "next": []}` on stdout.
  5. `meanScore` covers only the cases scored on both sides. New
     `totals.comparedCases`; the Markdown line reads "Mean case score over the
     N case(s) scored on both sides: …" and, when cases are left out,
     "not compared: K (left out of both means)".
- Decided: a score of the wrong type (a string, `true`) is now refused; before
  it was shown as `n/a`. A missing or `null` score is still `n/a` and counted
  under `notCompared`.
- Decided: a non-finite number in a field the script does not read is ignored,
  like any unknown field (it is never printed).
- Decided: `--help` now raises `SystemExit(0)` from `main()` (argparse's own
  behaviour) instead of returning 0; as a script the exit code is the same.
- **Blocked: the 200-line limit and the five fixes don't both fit.** Observed:
  c46297c was 199 lines; the fixes add 21 net (type table and checker 18,
  duplicate check 3, exit-2 JSON 5, less 5 from removed guards). Tried: two
  designs for the validation (per-field calls: 253 lines; one declared shape
  with a recursive checker: 220). Remaining ways under 200 that I did not
  take, because each changes a requirement or the code's style:
  - A. Raise the limit in the task and in `test_shipped_shape` (e.g. to 230).
    No code change; needs a person, since it loosens an assertion that
    encodes a task requirement.
  - B. Replace field-naming validation with one `except (TypeError,
    AttributeError, ValueError)` that refuses naming only the file (the
    reviewer's first suggested fix). About 205 lines; still needs trimming,
    and the refusal no longer names the field.
  - C. One blank line between functions instead of two (saves about 17) plus
    joining wrapped lines to about 125 characters. Meets the number, not the
    intent of the limit.

## 2026-12-09 (finding from T-131's review)
- Did: a grader's pass rate is now passed runs over **all** the case's runs. A
  run with no result for a grader (the judge erred, or the run has no grader
  results) counts as not passed. Errored runs are still listed under
  "Incomplete or failed runs". The Markdown heading is "passed runs / runs".
  This reverses the earlier decision (passed over graded runs). 19 tests, 18
  pass; the script is still 220 lines.
- Decided: a result with `scored: false` also counts as not passed (before, it
  was left out of the rate). Still Unknown what `scored: false` means; no
  sample has it.
- Still blocked on the 200-line limit (options A, B, C above). `yanf check`
  not run; T-130 not advanced to in-verify.

## 2026-12-09 (unblocked: option A)
- Did: the team lead raised the task's limit to under 260 lines;
  `test_shipped_shape` now asserts the same (commit after `81e56f3`). The
  script is 220 lines. Field-named refusals kept.
- Verified: 19 tests pass; `yanf check --task T-130` PASS (89s).

## 2026-12-09 (after the second verify FAIL at 669f583)
- Did: the five findings, test-first, in commit `6d282f5`. Each new test failed
  before the fix (the null-vs-missing row with `StopIteration`). The script is
  227 lines (limit 260); 23 tests.
  1. A definition key that is null on one side and missing on the other is a
     difference: exit 1, e.g. ``grader 'in-review': `config.multiline`
     differs``. This holds for `type`, `weight` and `config` themselves and for
     the keys of `config`. The key is found with a sentinel and a list, so no
     `next()` can raise.
  2. `schemaVersion` must be an `int` that isn't a `bool`: `true` and `1.0` are
     refused (exit 1).
  3. A grader name that appears twice in a case's `graders` is refused: exit 1,
     "case … : grader … appears more than once".
  4. `weight` is in `SHAPE`, so a `NaN`, `Infinity` or `1e999` weight is
     refused naming the file and field (``a.json: `cases[0].graders[5].weight`
     is not a finite number…``) before the sides are compared.
  5. `--json=VALUE` is detected as `--json`: exit 2 with the
     ok/data/errors/next object on stdout.
- Decided: `weight` of the wrong type (a string, `true`) is now refused too,
  since it shares the `SHAPE` check. The same check applies to a `weight` on a
  per-run grader result, if a file has one.
- Open: a `NaN` inside `config` that is the same on both sides is still
  reported as "`config.<key>` differs" (NaN is not equal to itself). `config`
  keys aren't in `SHAPE` because their names depend on the grader type.
- Open: `--help --json` prints argparse's help text, not JSON (exit 0).
- Open: duplicate grader names within one run's results (`arms.with[].graders`)
  are not refused; `pass_rate` counts the run as passed if any of them passed.
- Verified: `yanf check --task T-130` PASS (89s) at `6d282f5`, clean tree.

## 2026-12-09 (after the third verify FAIL at 6d282f5)
- Did: the six findings, test-first, in commit `ea7bc83`. Each new test failed
  before the fix, except the NaN one (it pins existing behaviour). The script
  is 254 lines (limit 260); 32 tests.
  1. Lone surrogate: `check()` (called from `load()`) refuses a string field of
     `SHAPE` that holds one, exit 1 in both modes, e.g. ``a.json:
     `cases[0].arms.with[0].error` has a lone surrogate (half a character),
     which can't be printed``. Rows: case name, run error, claudeVersion, case
     grader name, run grader name, partialReason, suite.judgeModel, each with
     `\ud800` and `\udfff`. `cases[].name` and the run's `error` are now in
     `SHAPE`.
  2. Duplicate grader names in one run's results: exit 1, "case … run N:
     grader … appears more than once".
  3. A grader with no name (missing or null): exit 1, ``…`cases[0].graders[5].name`
     is missing or null``, raised in `check()`.
  4. `partial` is in `SHAPE` as a bool: `"false"`, `1`, `0`, `[]` are refused
     ("is not true or false"). `null` reads as absent.
  5. `--help --json` (and `-h`) prints `{"ok": true, "data": {"help": "<usage
     text>"}, "errors": [], "next": []}`, exit 0.
  6. Closed: the earlier open item about an identical `NaN` in `config`. It
     does not read as "differs": `json.loads` returns one shared NaN object, so
     the two configs compare equal by identity (exit 0). A test pins this, and
     that NaN on one side only is still "`config.<key>` differs".
- Decided: the name is required on per-run grader results too, not only on
  case graders (they share one `SHAPE` entry; an unnamed result can't be
  counted for any grader).
- Decided: `aborted` and `skippedPaidGraders` are bools in `SHAPE`, like
  `partial`. Observed: `skippedPaidGraders: false` in the T-128 sample.
  Inferred, not observed: `aborted` is a bool (the sample has no such key). If
  a real file records it as a string, the script refuses it naming the field.
- Decided: a run `error` may be any type. A string is printed (and checked for
  lone surrogates); any other type is marked `error` with no detail text.
  Before, it was printed with `str()`.
- Decided: a lone surrogate in a field the script never prints (a grader
  `explanation`, a `config` value, an unknown field) is ignored. A truncated
  explanation is the likeliest place for one, and it is never read.
- Did (found by probing, not in the verify): a label with bytes that aren't
  UTF-8 is exit 2 naming `--label-a`/`--label-b`; a stdout whose encoding
  can't hold the report (e.g. `PYTHONIOENCODING=ascii` and an accented case
  name) is exit 2, "stdout (ascii) can't print the report; use --json", with
  nothing written, where it was a traceback. Files are read as UTF-8
  explicitly.
- Probed: 2223 hostile `b` files, each against the sample and against itself,
  with and without `--json`, run as real processes (8892 runs): at every path
  of the sample (first and last list item) the values `"@@"`, 5, 5.5, true,
  false, [], [1], {}, {"x": 1}, "", null, and the key deleted; NaN, Infinity,
  -Infinity, 1e999, ±1e200, 400- and 5000-digit ints; `\ud800`, `x\udfff`,
  `\udc00\ud800`; 990-deep lists and objects. Whole-file: empty, whitespace,
  BOM, UTF-16, bad UTF-8, overlong UTF-8, raw surrogate bytes, NUL bytes,
  truncated, 100k-deep list and object, scalar top levels, two documents,
  duplicate keys, trailing comma, a surrogate in an unknown key, a `config`
  key, a `config` value and a grader `type`. Result: 0 tracebacks; every run
  exits 0 (5186) or 1 (3706); every exit 1 has a reason on stderr or a strict
  JSON `errors` entry. 13 argument probes in both modes (bad-bytes label,
  empty label, missing file, `/dev/null`, a directory, `--help`, `-h`, no
  arguments, `--json=1`, `--jso`, an extra file, a repeated label, ASCII
  stdout): exit 0 or 2, no traceback after the stdout fix above.
- Open (unchanged): model and judge model field names are guessed; `scored:
  false` is unobserved; a partial side missing a case is refused as a
  different suite.
- Verified: `yanf check --task T-130` PASS (102s) at `ea7bc83`, clean tree.
