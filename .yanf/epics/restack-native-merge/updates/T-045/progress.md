## 2026-12-07
- Did: `_Restack._one` handles a dependent whose pull request is `merged`:
  `_check_own_pr`, `view["base"]` in `_expected_bases(repo, child)`, then
  `lifecycle.advance(..., "done")`, row `status: "done"`, returns True.
  `_Restack.restack` then walks that dependent's children with `onto` = the
  `onto` it was walked with and `bases` = {onto, its branch, the parent's
  branch}. Module docstring step 5 updated. No fetch, merge, push or retarget
  for the merged dependent.
- Did: `RestackMergedDependentTest` (5 tests) in
  `tests/test_forge_restack.py`; existing tests unchanged. One new import
  (`YanfFail`) in the test file.
- Checked: each new guard removed in turn (own-pr check, base check, `bases`
  used in place of `_expected_bases`, the advance, each of the three accepted
  bases, `onto`, the `done` flag, closed treated as merged) makes at least one
  test fail.
- Decided: `_one` returns True/False rather than a second view call or a new
  method on the walk (keeps the change in the two places the task names).
- Decided: no `restack` log event for the merged dependent; `lifecycle.advance`
  already records the move to `done`. The task doesn't ask for one.
- Decided: the needs-person message for "merged elsewhere" names the base and
  the expected bases (the parent's message, reworded for a dependent); the
  closed message is unchanged.
- Interpreted: "the parent's branch" in the accepted bases is the branch of
  the task `restack` was called for (`self.parent`), at every depth.
- Interpreted: the three accepted bases for the third task are tested in one
  project: the first call restacks it from the merged dependent's branch; the
  other two bases are shown by putting the dependent back to `in-pr` (test
  setup) and calling again, because a rerun no longer visits a `done`
  dependent (task Technical Notes).
- Note: `lifecycle.advance(..., "done")` removes the merged dependent's
  worktree, as it does for any task reaching `done`.
- Open: none.
