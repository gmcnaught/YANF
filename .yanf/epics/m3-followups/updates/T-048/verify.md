---
task: T-048
result: PASS
created: 2026-12-08T00:21:03Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/m3-followups/updates/T-048/check.json
checks_passed: true
unchecked: false
commit: 729590e18cc5026b02edc8a65ea9229299d7d209b200a1328755e7bf22ec857c
---

# Verify T-048: PASS

## Summary
All 7 criteria met. QA+review: reviewer reran python3 tests/parallel.py in the worktree with the default symlinked TMPDIR (/var/folders/... -> /private/var/folders/...): 879 tests OK in 106.19s, exit 0 (load avg ~5-11 at start). New test fails with tests/helpers.py reverted to main on a scratch copy (show path under /private/... vs self.tmp under the -link path) and passes with the fix. Symlink-made-for-run and override runs are from the implementer's progress log, not repeated. check.json PASS 94.91s at 729590e. No engine, yanf.toml, baseline or test_subprocess_guard.py change; SUBPROCESS_ALLOWANCE untouched; skip markers 9 on main and 9 at HEAD; no test def removed. test_measure_tools.py change is only line 203, Path(d.name).resolve(). R2 test restores tempfile.tempdir via addCleanup and checks that both dirs are cleaned up. Risk rating low holds (below_floor false).

## Findings
- [low] tests/test_tmpdir_symlink.py:31 — the R2 test only covers paths that come from the helpers. Other modules still make unresolved temp dirs (test_parallel_runner.py:171,498; test_forge_restack.py:90,271; test_suite_ledger.py:88; test_measure_tools.py:89,285,393). They pass today under a symlinked TMPDIR, but nothing stops one from regressing the way TimingsMainTest did. A later task could add the symlinked-TMPDIR run to CI.

## Review Guide

- tests/helpers.py:57,320: every ProjectTest now gets a resolved self.tmp. Check that no test needs the unresolved form (for example, one testing how the engine handles a symlinked root).
- tests/test_tmpdir_symlink.py: a nested ProjectTest runs inside the test through run_inner and builds STARTED_TEMPLATE. Confirm that is acceptable against the suite's 120s budget and the per-test subprocess guard.
- tests/test_measure_tools.py:203: added to scope by the conductor for a one-line fix. The other TemporaryDirectory uses in that file are not resolved (see the low finding).
