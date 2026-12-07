# T-041 progress

## 2026-12-06
- Did: `forge/open.py` step 7 (native): after `_send_ancestors`, snapshot every remote's refs, then
  `_stack` (worktree, `view`, `init`/`add` inside the local ref guard, `view`, R3 check), then submit
  in the task's worktree; the remote comparison stays in the `finally` and now covers `_stack` too.
  New helpers: `_stack`, `_join`, `_in_worktree`, `_view`, `_parse_view`, `_stack_problem`,
  `_wrong_stack`, `_record`, `_local_state`, `_worktrees`, `_local_changes`. Module docstring steps 5
  and 7 updated.
- Did: `tests/test_forge_open.py`: `stack_json` helper; `NativeGitHubTest.setUp` scripts `gh stack
  view` as "already in the expected stack" so its tests still reach submit; the one pinned list of
  `gh stack` commands gains `view --json`. No other existing assertion changed.
- Did: `tests/test_forge_open_stack.py` (new): one or more tests per acceptance criterion. Every
  test ends with `assert_stack_contract` (cleanup): only declared `gh stack` commands, `init`/`add`
  only in a directory directly under `.yanf/worktrees/`, never the control checkout, no forced push.
- Did: mutation checks with `tests/suite_ledger.py mutate` on the main guards (isMerged strictness,
  local ref guard, working directory, trunk/top/order checks, exit codes, ancestor check before
  `add`, wrong-branch worktree, stale naming).
- Decided: only the driver's checked methods are called (`stack_view`, `stack_init`, `stack_add`);
  submit stays on `run_native(native_submit)` as the task says (T-042 moves it). open.py builds no
  `gh` argv; the command text in messages is display only.
- Decided: `_in_worktree` checks `git worktree list --porcelain` rather than trusting the directory:
  the path must be listed, must not be the control checkout, and must be on the owner's branch. A
  plain directory at the worktree path inside the control checkout would otherwise pass
  `worktree.create`'s branch check when the control checkout is on that branch. `worktree.create`
  is called only to recreate a missing worktree, and only when the branch exists locally (it would
  otherwise create the branch from the base).
- Decided: when the first `view` exits 0 its result is the one checked (R3); `view` is not run a
  second time. After `init`/`add`, `view` runs again; exit 2 there is `needs-person`.
- Decided: with ancestors, the nearest ancestor's `view` is read first. Stacked: its stack must pass
  the R3 check for it (base trunk, it is the top, its own chain below), then `add`; the farther
  ancestors are not viewed (they must be in that same stack to pass). Not stacked: every farther
  ancestor is viewed; any stacked one is the mixed state (`needs-person`); none: `init` the chain.
- Decided: the local ref guard also compares when the `init`/`add` call raises (auth, unreachable,
  rate-limited), like the remote comparison; a local change wins over that error.
- Decided: the remote-ref message no longer says "`gh stack submit --auto --open` moved refs": the
  comparison now also runs when submit never ran. It says refs changed on a remote while YANF ran
  `gh stack`, and still lists `remote refname` for each.
- Decided: stack descriptions in messages use ASCII `main <- a <- b`.
- Decided: three-task chains in tests add a task Z *below* A by editing task files (in-pr, branch on
  origin at main, no worktree), instead of building a third task through `yanf start`: a full build
  per test, or a larger template, would pass the frozen 100-subprocess limit in tests/helpers.py
  (out of scope).
- Did: commit 8c07eef; `yanf check --task T-041` PASS (test 68.6s of the 120s budget) on that commit.
- Open: `python3 tests/suite_ledger.py check` (not part of `yanf check`) reports 863 findings, "826
  tests now, 576 in the baseline". The ones read (the last 14 lines) name assertions changed by
  earlier tasks (T-038's submit argv, test_hostcli); `tests/baseline/` is out of this task's scope
  and was not compared against the base commit.
- Open: `trunk` is read as a string (PRD evidence table and the epic list the key, not its type). If
  gh-stack prints an object there, every native open stops with `needs-person` ("its trunk is not a
  branch name"); the owner check in the scratch repository will show it.
- Open: `gh stack view` exit 2 is taken to mean "in no stack" (PRD table). gh-stack may use 2 for
  other usage errors; in that case open goes on to `init`/`add`, whose own exit code and the view
  afterwards decide.

## 2026-12-06, after the review FAIL at 8c07eef
- Did (finding 1): `_in_worktree` now asks git for the top level of the worktree directory (through
  `hostcli.run`) and requires its realpath to be the worktree's realpath. A worktree whose `.git`
  file is gone (still listed, prunable, on its branch) is refused `needs-person` before any `view`,
  `init` or `add`. Tests: an ancestor's worktree end to end (the open reaches it; nothing runs for
  it), and the task's own through `_in_worktree` directly.
- Did (finding 2): the control-checkout check is now the first thing `_in_worktree` does (the path's
  realpath is the root's). Test: a symlink at the worktree path to the control checkout, which is on
  the task's branch; only that check refuses.
- Did (finding 3): tests for a missing worktree whose branch doesn't exist locally (`worktree.create`
  not called, no branch made) and for an `add` that raises `auth` after moving a branch (the local
  change wins; with nothing moved, `auth` is kept).
- Did (finding 4): tests for a listed worktree whose directory is gone and for a detached HEAD.
- Did (finding 5): the local ref guard records `a detached HEAD at <sha>` for a detached worktree, so
  a detached HEAD that moves is reported. `_worktrees` returns `(branch, head sha)` per path.
- Did (criterion 7): end-to-end cases for another trunk after `init`, the task under its ancestor
  after `add`, and the ancestors out of order after `init` (three tasks).
- Decided: where an open can't reach a case in the test project, the test calls `_in_worktree` as
  open does. The task's own worktree: step 2 answers `dirty` first, because the test project's
  control checkout has uncommitted `.yanf/` changes (in a clean project step 2 passes and
  `_in_worktree` is what refuses). An ancestor whose branch is gone: `_check_ancestors` refuses first.
- Decided: the top-level check, not a `prunable` parse: it asks git what it would act on in that
  directory, which is the hazard itself. It costs one git call per worktree used.
- Decided: `test_a_rerun_after_a_failed_submit…` loads the repo once instead of four times; with the
  top-level call it started 101 subprocesses (limit 100, frozen in tests/helpers.py). No assertion
  was dropped: the final status is read from the command's result.
- Left alone, as the review says: the local ref guard does not snapshot tags or `refs/remotes`, and
  a worktree switched between `_in_worktree` and the guard's first snapshot is not seen (the guard
  compares before/after `init`/`add` only). gh-stack v0.3.0 isn't known to do either.
