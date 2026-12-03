# T-028 progress

## Done
- Commit abbb2a3 (fixtures): every class in test_verify_binding.py and test_inpr_binding.py that built a
  project per test now builds it once per class and copies it per test (`use_template` with a build
  function that runs the old setUp commands and checks as the first test, so the setup asserts still run
  and are recorded). The in-pr template keeps its bare origin beside the project (`origin.git`), copied
  per test to the same `<tmp>-origin.git` name as before; worktree links and the origin URL are repointed
  by use_template. A copy was grepped for the template path: none left.
  VerifyBindingNoGitTest and InPrNoGitTest: fixture caching only, same tests, still no `.git`.
- Commit c7c4c14 (merges): 12 review record refusal tests -> 4 (not-checked evidence, no-branch, dirty,
  git); 6 ls-remote refusal tests -> 1. Each old test is a subTest `old=<old name>` that restores the
  fixture state (evidence, undone edits, fresh doubles call log and clock) and still asserts its code
  and that no report or status change was written. 18 ids mapped in tests/condensed/binding.txt.

## Decisions
- "Each refusal keeps its own case" is met with one subTest per old test, per the approved plan's
  subTest merges; tests whose setup differs (diverged/ancestor origin, re-entering in-pr, get-url,
  merge-base) stay separate.
- FAIL-records-null tests not merged: a FAIL changes the task's status, so they'd need more undoing.

## Proofs
- suite_ledger.py check: 0 findings (639 tests now, 576 in the baseline).
- coverage: captured in clean exports of base fafb27c and HEAD c7c4c14 (Python 3.13): base vs HEAD lost 0,
  gained 0; baseline vs HEAD lost 0 (8682 -> 8689). A capture run inside the linked T-028 worktree shows
  2 config.py main_worktree items lost against the baseline; that depends on the capture's cwd being a
  linked worktree, not on this change (the clean-export comparison of base and HEAD is identical).
- mutate: 24 of 24 mutations caught (cli.py PASS binding x9, lifecycle.py in-pr checks x7, hostcli x3,
  worktree.py x5), each failing at least one remaining test in the two files.
- isolation: test_inpr_binding alone, both files reversed, single ids, no-git classes: all pass; a run
  with a private TMPDIR leaves nothing behind.
- timings (per file, s): idle before 9.83 + 8.41 = 18.2, after 2.74 + 2.25 = 5.0; full-suite run under
  load (load avg ~3): inpr 4.14, verify 2.46 vs baseline/timings.txt 10.19 + 7.43 = 17.6 (saving ~11s).
