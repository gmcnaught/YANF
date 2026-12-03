---
name: test-suite-speed
title: Keep the test suite well inside its feedback budget
prd: test-suite-speed
status: in-progress
created: 2026-12-03T16:56:19Z
updated: 2026-12-03T17:06:18Z
tracker_ref:
---

# Epic: Keep the test suite well inside its feedback budget

## Overview
Delivers prd/test-suite-speed (I-017, the slow-tests bullet of I-008): the
suite from about 99s to a median `yanf check` of 60s or less, with no lost
coverage, case or assertion, and no change under `plugins/`. Test-side only.

- **Wave 1, baselines and fixtures (parallel):** T-023 timings report and
  line+branch coverage capture; T-024 test ids, assert multiset, runtime case
  ledger, the condensed-mapping checker and a mutation helper; T-025 cached
  project templates and fresh-exception mocks in `tests/helpers.py`. T-023 and
  T-024 save their baselines from the epic's base commit under
  `tests/baseline/`, so every later task is checked against the same
  before-state.
- **Wave 2, speed work by file group (parallel, file-disjoint):** T-026
  hooks_* (rated high), T-027 forge_*/hostcli, T-028 verify/in-pr binding
  (rated high), T-029 the rest. Each does its own condensing and fixture
  caching and keeps its own mapping file.
- **Wave 3:** T-030 the subprocess-count guard (R9); T-031 the budget exit in
  `tests/timings.py` (R10) and the R1 measurement.
- **Wave 4, optional:** T-032 a stdlib parallel runner (R7). Built only if
  T-031 measures a median `yanf check` over 60s; its `yanf.toml` line is a
  person's call.

Expected savings (PRD, Problem): templates and fresh mocks about 22s,
caller-loop trimming about 10s, about 55 subTest merges about 6s, 8 removals
about 1s. Rough split by group of today's 99s: hooks about 27s, forge/hostcli
about 35s, binding about 19s, the rest about 17s.

## Approach
**ADR: one mapping file per group.** *Context:* R2(b) names one mapping
file, `tests/condensed.txt`, and four group tasks all add to it. *Decision:*
the mapping is the directory `tests/condensed/`, one file per group
(`hooks.txt`, `forge.txt`, `binding.txt`, `rest.txt`), created empty with the
format header by T-024. The checker (`tests/suite_ledger.py check`) reads
every file in it as one mapping; this is what the PRD calls
`tests/condensed.txt`. *Alternatives:* one file with a `conflicts_with` chain
across T-026 to T-029, which would serialise the four groups and lose the
wave. *Consequences:* the four group tasks stay file-disjoint and build in
parallel; a reviewer reads the group's file in its diff; a baseline id may be
mapped in only one file (the checker refuses duplicates). `tests/condensed/`
is the owner-facing reading of the PRD's `tests/condensed.txt`, to be
confirmed with the owner at plan approval; the checker fails if a stray
`tests/condensed.txt` appears, so no mapping lands in a file it doesn't read.
Besides whole-id lines, the mapping has case-level caller-drop lines and
helper-assert lines (T-024), because trimming a caller loop drops cases, not
ids.

**ADR: committed baselines.** *Context:* R2/R3 compare before and after, and
the "before" disappears once the first group merges. *Decision:* T-023 and
T-024 capture from the epic's base commit and commit the results under
`tests/baseline/` with a header line (base sha, Python and git versions).
Group tasks never regenerate them. *Alternatives:* each task re-captures from
`main` (the before-state drifts as groups merge); scratch files (lost, and
reviewers can't see them). *Consequences:* coverage branch items carry
bytecode offsets, so captures compare only on the same Python minor version
(3.13, the dev container); `plugins/` doesn't change (R4), so line numbers
hold. The comparison tools import on 3.11; only the coverage capture itself
needs 3.12+ (`sys.monitoring`).

**Shared code, each owned by one task.** `tests/helpers.py` is edited only by
T-025 (additive template and mock helpers; `ProjectTest` behaves as today)
and later by T-030 (the guard and its allowance table). Group tasks don't
edit `helpers.py`; class or module fixtures specific to one file live in that
file. `tests/timings.py` is created by T-023 and extended by T-031.

**Fixtures (R6).** Build once per class (`setUpClass` +
`addClassCleanup`) or module (`setUpModule` + `addModuleCleanup`), copy per
test with `shutil.copytree(..., symlinks=True)`, as test_forge_restack,
test_forge_open and test_hostcli already do. Copies must repoint absolute
paths: `remote.origin.url`, and git worktrees (`.git/worktrees/*/gitdir`
and the worktree's `.git` file; git 2.43 has no relative worktrees).

**Condensing (R2, R3, R11).** Remove only tests whose coverage and cases
another test holds; merge near-identical tests into one test with subTests
whose parameters name the old case; run caller-independent hook rules under
one caller, keeping at least one case per rule under both. Every removed or
merged id goes in the group's mapping file. Coverage is necessary evidence,
not sufficient: the case ledger and mutation checks are the rest.

**Guard (R9).** Installed by importing `tests/helpers.py`: it wraps
`subprocess.Popen.__init__` to count per test id and fails a test over its
limit. Every `tests/test_*.py` imports helpers (T-030 adds the one missing
import, test_hooks_gitconfig, and a test that keeps it so).

**Parallelism last.** R1's 60s may be met by the serial suite. T-031
measures; only if the median `yanf check` is over 60s does T-032 go ahead,
and the `[feedback] test` change in `yanf.toml` waits for a person (impact
rule, harness-engineer review). CI keeps serial discovery either way.

## Contracts
Implementers may not change these; a change needs its own task.

- `python3 -m unittest discover -s tests` passes serially, exactly as CI
  runs it (`.github/workflows/test.yml`, Python 3.11 and 3.13, unchanged).
- No file under `plugins/` changes (`git diff <base> -- plugins/` is empty).
  `yanf.toml` changes only in T-032, only its `[feedback] test` line, only
  with a person's approval.
- No test is skipped or gains `skip`, `skipIf`, `skipUnless` or
  `expectedFailure`; no flag, environment variable or alternate suite drops
  tests from the default run.
- Kept explicit and un-merged (R11): the case tables (`ALLOWED`,
  `DENIED_PUSH`, `DENIED_FALLBACK`, `DENIED`, `DENIED_CONFIG`,
  `DENIED_FILES`, `DENIED_NOT_BUILTIN`, `DENIED_FILES_NO_GIT` and the like),
  `FailClosedTest`, `FailClosedConfigTest`, the `test_hook_runs_no_*` tests
  with their unpatched pass, `OracleTest`, `test_e2e_fixture` and
  `tests/e2e/`. Rules that read `agent_type` (`_gate_approve_violation`,
  `_edit`'s role checks, `subagent_stop`) keep every caller.
- The baselines under `tests/baseline/` are written by T-023 and T-024 only
  (T-031 may append an "after" timing section, never edit "before").
- Test helpers, tools and any runner import only the Python 3.11 standard
  library.
