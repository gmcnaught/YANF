---
name: test-suite-speed
title: Keep the test suite well inside its feedback budget
status: in-review
created: 2026-12-03T16:31:13Z
updated: 2026-12-03T16:40:58Z
approved_by:
approved_at:
intake: I-017
---

# PRD: Keep the test suite well inside its feedback budget

## Summary
YANF's own unit suite now takes about 99s of the 120s `[feedback]
budget_seconds`, so a few more test files will push `yanf check` over budget
and every builder and verifier run gets slower. This PRD makes the suite fast
again without testing less: the full suite must finish in 60s or less (50% of
the budget) on the dev container, with the same 576 test ids, the same
assertions, and no change to engine or hook code. The work is test-side only:
shared fixtures, cached project templates, fewer git subprocesses, and
optionally a stdlib-only parallel runner. It also adds a deterministic guard so
the next slowdown is caught by a failing test, not by someone noticing a
number. Why now: I-017 (promoted by the owner) records the suite doubling from
about 46s after T-012 to about 92s during epic/guardrails-push-verify, and
I-008 already flagged slow test setup at about 45s.

## Problem
Builders and verifiers run `yanf check` on every task, and the verify gate
reads its evidence. A slow loop costs agent time and wall-clock on every task,
and the closer it sits to the budget, the sooner `check` reports
`over_budget` and readiness marks feedback-speed as `warn`
(readiness.py:106-114: `pass` at or under the budget, `warn` up to 3x).

**History (sources: I-008, I-017).** About 17s before M3, about 45s across M3
(I-008, T-006 review: "~0.4s project setup per test plus a process per host
call"), about 46s after T-012, about 92s after T-017 (I-017).

**Measured for this PRD** on 2026-12-03 in the dev container (4 vCPU,
Python 3.13.18, git 2.43.0). A scratch runner wrapped `unittest discover -s
tests` and recorded `time.perf_counter` per test. A second run counted
subprocesses by wrapping `subprocess.Popen.__init__`.
- Full suite: 576 tests, all pass, **99.3s** wall time standalone.
  `yanf check` reported 101.5s total (`test` 101.3s, `validate` 0.1s,
  `components` 0.1s; `over_budget: false`).
- The suite starts **22,541 subprocesses, 20,753 of them `git`**. Per test,
  the median is 20, p90 62, p99 624, max 1,452.
- Top files by time (run 1; run 2 had the same five, each within ±2.5s):

  | File | Seconds | Tests | s/test | git procs |
  |---|---|---|---|---|
  | test_hooks_push | 14.0 | 34 | 0.41 | 5,371 |
  | test_forge_restack | 13.7 | 50 | 0.27 | 2,123 |
  | test_inpr_binding | 10.9 | 26 | 0.42 | 1,504 |
  | test_hooks_gitconfig | 10.5 | 12 | 0.88 | 3,562 |
  | test_forge_open | 9.1 | 52 | 0.17 | 1,637 |
  | test_verify_binding | 8.5 | 44 | 0.19 | 1,339 |
  | test_forge_drivers | 7.2 | 76 | 0.09 | 958 |
  | test_tracker_github | 5.8 | 46 | 0.13 | 1,145 |

  The top five files take 58.2s, 59% of the run. test_hooks_evidence, which
  I-017 named as a suspect, takes only 1.7s.
- Top tests by time:
  - 4.70s `test_hooks_gitconfig.FailClosedConfigTest.test_push_check_error_denies_config_commands`
  - 3.27s `test_hooks_push.FailClosedTest.test_hook_runs_no_git`
  - 3.22s `test_hooks_push.NoBaseBranchTest.test_hook_runs_no_git`
  - 2.47s `test_hooks_gitconfig.FailClosedConfigTest.test_hook_runs_no_subprocess`
  - 1.81s `test_hooks_push.AllowListTest.test_denied_pushes_show_the_allowed_form`
- **Causes found by cProfile:**
  1. Hook tests call `hooks.handle` hundreds of times per test. Each call
     loads the config and finds the root, which costs about 4 `git`
     subprocesses (config.py `_git`, `main_worktree`). For example,
     `test_hook_runs_no_git` starts 1,452 git processes because it runs every
     case once unpatched before the patched pass.
  2. `test_push_check_error_denies_config_commands` mocks with
     `side_effect=RuntimeError("boom")`. That raises the *same* exception
     instance 97 times, so its traceback grows on each raise, and
     `traceback.format_exc` in the hook formats about 390 frames per call.
     This was about 7.6s of 9.6s under the profiler. It is a test artifact,
     not engine behaviour.
  3. Per-test project builds. In test_inpr_binding, `setUp` (init, PRD
     approval, git init, bare origin, worktree, check, review) is about 0.41s
     per test, about 10s of the file. test_hooks_push `setUp` is about 3.2s
     over 33 tests. test_forge_restack already copies a per-host fixture; its
     time is in the test bodies (real restacks against a local remote).

## Users
- **Builder and verifier agents** run `yanf check` and the suite on every
  task. They gain a faster loop. They must not gain any way to run fewer
  tests: no skip flag, environment variable or "fast" suite that drops tests
  from the default `[feedback]` run.
- **The owner and contributors** run `python3 -m unittest discover -s tests`
  by hand and read readiness. Plain serial discovery must keep working
  exactly as today.
- **CI** (.github/workflows/test.yml) runs `python3 -m unittest discover -s
  tests -v` on Python 3.11 and 3.13. It must keep passing unchanged on both.
- **The harness engineer** reviews any change to `yanf.toml` (impact rule,
  min risk high). That review still applies if this work touches
  `[feedback]`.

## Requirements
R1. **Target.** Median `total_seconds` over 3 consecutive `yanf check` runs
  in the dev container (4 vCPU, Python 3.13, git 2.43) is **≤ 60s**, which is
  ≤ 50% of `budget_seconds = 120`. Serial `python3 -m unittest discover -s
  tests` (median of 3) is ≤ 80s, so contributors and CI benefit even
  without parallelism.
R2. **Same tests.** The set of test ids from `unittest discover -s tests` is
  identical before and after: 576 ids, compared against a list saved from
  the pre-change tree. No test is removed, renamed, merged, skipped or marked
  `expectedFailure`. No test gains a `skipIf`/`skipUnless` condition.
R3. **Same assertions.** Every `self.assert*` and `self.fail` call in
  `tests/` before the change still exists after it, compared as a multiset of
  AST-unparsed call sources. Moving a call (for example from `setUp` into a
  fixture builder) is allowed. Removing or loosening one is not, for example
  `assertEqual` becoming `assertIn`. The subTest cases of each parametrized
  loop (`DENIED`, `ALLOWED`, `expected`, …) are unchanged.
R4. **No product change.** No file under `plugins/`, `yanf.toml` excepted as
  in R7, changes. That includes `hooks.py`, `config.py`, `check.py` and
  `readiness.py`. Hook and engine behaviour, and each subprocess they start,
  stay as they are.
R5. **Stdlib only.** Test helpers, fixtures and any runner import only the
  Python 3.11 standard library.
R6. **Allowed techniques.**
  - Shared fixtures: build once per class (`setUpClass`) or per module, then
    give each test its own copy (`shutil.copytree`, as test_forge_restack
    already does). A shared fixture is either read-only or copied per test.
    No test may see another test's writes.
  - Cached project templates in helpers.py, for example an initialized,
    git-committed project with an approved PRD, copied per test.
  - Fewer git subprocesses in test code: build history with one script or
    `git fast-import` instead of many commands, and build a fixture's git
    history once rather than per test. The unpatched passes in the
    `test_hook_runs_no_*` tests stay: they check decisions with git present,
    which the patched pass can't (R3).
  - Fresh exception instances in mocks (`side_effect` as a function that
    raises a new exception) in place of one reused instance.
  - Parallelism only through the standard library, for example a runner
    module under `tests/` that runs discovered modules in worker processes
    with `concurrent.futures` or `multiprocessing`.
R7. **Parallel runner, if used.** If the target needs parallelism, the
  `[feedback] test` command in `yanf.toml` may change to that runner. The
  runner must:
  - discover tests exactly as `unittest discover -s tests` does;
  - fail (exit 1) if any discovered test id did not run or did not report a
    result;
  - print each failure and error with its test id and traceback;
  - print a final `Ran N tests` line;
  - exit 0 only when every test passed.
  The change to `yanf.toml` is high impact under the existing impact rule.
  It goes through plan approval and the harness-engineer review like any
  other `yanf.toml` change. CI keeps plain serial discovery.
R8. **Isolation.** Each of the five top files passes run alone, passes with
  its test methods run in reverse order, and passes when any single test id
  from it runs alone. No test leaves a directory under the system temp dir
  after the suite finishes (class and module fixtures register
  `addClassCleanup` or `addModuleCleanup`).
R9. **Regression guard (deterministic).** The suite includes a test-side
  guard that counts subprocesses each test starts (wrapping
  `subprocess.Popen`) and fails that test when it starts more than **100**.
  The message names the test id, the count and the limit. A test may run
  above the limit only if it is listed in one allowance table in
  `tests/helpers.py` with its own limit and a one-line reason. When this work
  lands, the table holds no more than 10 entries. The guard counts but never
  blocks or alters a subprocess, and tests that patch `subprocess.run` keep
  working.
R10. **Regression report.** A stdlib script `tests/timings.py` (not
  collected as a test) runs the suite with per-test `time.perf_counter`
  timing and prints:
  - wall time and the configured `budget_seconds`;
  - the top 10 files and the top 10 tests by seconds.
  It exits 1 when wall time exceeds 50% of `budget_seconds` read from
  `yanf.toml`, and 0 otherwise. `yanf check` keeps reporting `total_seconds`
  against `budget_seconds` as it does today (check.py:58-65).

## Acceptance Criteria
- [ ] Median `total_seconds` of 3 consecutive `yanf check --json` runs in the dev container is ≤ 60s; all three runs are `ok: true`
- [ ] Median of 3 serial `python3 -m unittest discover -s tests` runs is ≤ 80s and reports `Ran 576 tests` and `OK`
- [ ] The sorted list of discovered test ids is byte-identical to the list saved before the change (576 ids)
- [ ] An AST comparison script finds every pre-change `assert*`/`fail` call source in `tests/` present after the change (multiset superset), and the diff adds no `skip`, `skipIf`, `skipUnless` or `expectedFailure`
- [ ] `git diff <base> -- plugins/` is empty; any `yanf.toml` diff touches only the `[feedback] test` line
- [ ] `grep` of new or changed test code finds only standard-library imports, and the suite passes on Python 3.11 and 3.13 in CI
- [ ] Each of test_hooks_push, test_forge_restack, test_inpr_binding, test_hooks_gitconfig and test_forge_open passes alone, in reverse method order, and for one sampled test id each run alone
- [ ] After a full run, no new `yanf-test-*` or `yanf-remote-*` directories remain in the temp dir
- [ ] A scratch test that starts 101 `true` subprocesses fails with a message naming its id, `101` and `100`; the same test passes when it is added to the allowance table with limit 150
- [ ] The allowance table has ≤ 10 entries, each with a reason
- [ ] `python3 tests/timings.py` prints wall time, the budget and two top-10 lists. It exits 0 on the sped-up suite and 1 when `budget_seconds` in a scratch copy of yanf.toml is set below twice the measured wall time
- [ ] If the parallel runner is used: removing one test's result from a worker (fault injected in a scratch copy) makes the runner exit 1 and name the missing id, and a failing test makes it exit 1 with that test's id and traceback
- [ ] Breaking the push allow-list in a scratch copy of hooks.py (allow `git push origin main`) still makes test_hooks_push fail, so the shared fixtures still bite

## Failure Behavior
- **Fixture build fails** (git missing, disk full, a yanf command errors in
  `setUpClass`): every test in that class reports an error naming the
  failing step. No test is silently skipped, and cleanups still remove the
  temp directories.
- **A test mutates a shared fixture:** per-test copies (R6) keep other tests
  isolated. The reverse-order and single-id runs (R8) catch leaks.
- **Parallel worker crashes or hangs:** the runner reports the module and
  exits 1. A hang is bounded by the existing `[feedback] timeout_seconds`
  (default 600s, check.py:23), and `check` reports the timeout as today.
- **A discovered test doesn't run** (import error, worker lost): the runner
  exits 1 and lists the missing ids (R7). Plain discovery reports the import
  error as today.
- **Slower machine or CI:** a suite over 60s but under 120s still passes
  `yanf check`. `tests/timings.py` exits 1 and names the slowest files, and
  readiness keeps its existing pass/warn/fail rule. Nothing is skipped to
  meet a time.
- **A new slow test:** the subprocess guard (R9) fails it at once,
  regardless of machine speed, until its cost is reduced or it gets a
  reasoned allowance entry that a reviewer sees in the diff.
- **Abuse:** an agent can't buy speed by skipping tests. R2 and R3 are
  checked in review against saved baselines, and no environment flag or
  alternate default suite exists.

## Verification Plan
- **Before any change**, save the baselines: the sorted test-id list from
  discovery, the multiset of assert-call sources (an AST script under the
  task's scratch area), and the timing table above.
- **Unit level:** the suite itself, including the guard's own tests for the
  >100 failure and the allowance path (R9), and tests for the parallel
  runner if one is added (R7): missing id, failing test, worker crash.
- **Comparisons:** the test-id diff (R2), the assert multiset check (R3),
  and `git diff -- plugins/` (R4), with results attached to the verify
  report.
- **Timing:** 3 consecutive `yanf check --json` runs and 3 serial discovery
  runs in the dev container, medians recorded in the task's check evidence
  (R1). `tests/timings.py` output is attached.
- **Isolation:** run each top file alone, in reverse order, and one id alone
  (R8). Check the temp dir for leftovers.
- **Mutation spot check:** break the push allow-list in a scratch copy and
  confirm test_hooks_push fails. This shows that shared fixtures and fewer
  git calls didn't hollow out the guardrail tests.
- **CI:** the existing workflow passes on Python 3.11 and 3.13.
- **Strangers:** no new access surface. The change adds no network use,
  credentials or permissions. Any `yanf.toml` change is high impact and gets
  harness-engineer review (R7).

## Out of Scope
- Changing engine or hook code for speed, for example caching the root or
  config lookup that costs about 4 git subprocesses per `hooks.handle` call.
  It would help, but it changes guardrail code. If wanted, it needs its own
  intake item and high-risk review.
- Splitting a fast default suite from a slow one, or any opt-out flag. The
  default `[feedback]` run keeps all tests (option rejected from I-017).
- Raising or lowering `budget_seconds`, or changing how `check` and
  readiness judge the budget.
- Third-party runners or plugins (pytest, pytest-xdist).
- Changing CI's command or matrix.
- The other I-008 bullets (github.py epic links, repeated body,
  `_first_party` host trust). Only its slow-tests bullet is absorbed here.

## Open Questions
None
