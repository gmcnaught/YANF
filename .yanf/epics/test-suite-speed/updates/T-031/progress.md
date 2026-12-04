## 2026-12-03
- Did: tests/timings.py exits 1 when wall time is over 50% of `[feedback] budget_seconds`
  (exactly 50% passes; no budget set never fails) and then prints "OVER BUDGET" with the
  slowest files. `--config PATH` reads another yanf.toml (default: the repo's). `--save PATH
  --append` adds a new section after the file's content (the "before" section stays
  byte-identical). `main()` takes an injectable clock for tests. 16 new tests in
  tests/test_measure_tools.py (threshold, config, append). Commits 3cf3751, d0655ef.
- Tree measured: merged T-023..T-029 + T-033 + this task's commits. T-030 is NOT merged
  (built in parallel), so the guard isn't in these numbers.
- R1 serial (`python3 -m unittest discover -s tests`, py3.13.18, 606 tests, all OK):
  61.7s (load 0.53->1.22), 59.3s (1.10->1.21), 57.2s (1.21->0.99). Median 59.3s <= 80s.
- R1 `yanf check --task T-031 --json` (all ok: true, over_budget false):
  60.24s (load 0.91->0.83), 61.78s (0.83->1.07), 63.78s (1.01->1.54).
  **Median 61.78s > 60s: R1 not met; T-032 goes ahead.** A sibling agent (T-030) was running
  suite runs between and possibly during runs 2-3; I waited for its runs to end before each start.
- timings.py: repo config -> wall 60.6s, exit 1 (OVER BUDGET, 60.6 > 60); scratch config
  budget 200 -> 59.8s, exit 0; scratch budget 100 (< 2x wall) -> 61.9s, exit 1 naming the
  slowest files. The AC's "exits 0 on the sped-up suite" can't hold until the suite is <= 60s.
  After section appended from the 60.6s run (header sha 3cf3751, budget_seconds=120).
- N = 576 - 93 ids mapped in tests/condensed/*.txt (all 93 removed ids are mapped) + 123 new ids
  = 606. Added-id list: scratchpad T-031-ids-added.txt (reviewer can recompute by diffing
  discovery against tests/baseline/test_ids.txt).
- Proofs: coverage_diff compare from a plain clone: 8682 -> 8689, lost 0, gained 7 (from the
  linked worktree it loses config.py:67 main_worktree, the known cwd effect T-027/T-029 noted).
  suite_ledger.py check: 0 findings, 606 tests. Full run with a private TMPDIR leaves 0 dirs
  (shared /tmp has others' in-flight dirs). git diff cc7c068 -- tests/e2e tests/test_e2e_fixture.py
  plugins/ yanf.toml: empty. Stdlib imports only.
- CI: not run on GitHub (no push from here; ship links the run). Locally: py3.11.18 606 tests OK
  (61.0s), validate and components exit 0 on 3.11; py3.13 as above.
- Open: R1 is 1.8s over at the median -> T-032 (parallel runner) is needed, a person's call on
  the yanf.toml line. CI run link to be added once the branch is pushed.

## 2026-12-03 (review 1 fix)
- Did: every config problem now exits 2 with one stderr line naming the path, before any test
  runs: missing file, unreadable (e.g. a directory), malformed TOML (incl. non-UTF-8), no
  [feedback] table, budget_seconds unset, not a number (strings, bools, arrays), or not a finite
  number > 0 (0, -5, nan). Exit 1 stays for failing tests and over-budget. Commit 6dd41d5.
- Tests: 10 new (read_budget per case, main() exit 2 for six cases with no suite run); the old
  "missing budget/file is None" test is replaced (not a baseline id). 616 tests now.
- Proofs: ledger check 0 findings (616 tests, plain clone); yanf check --task T-031 PASS 62.38s.
  R1 conclusion unchanged (reviewer median 63.37s); not re-measured.
