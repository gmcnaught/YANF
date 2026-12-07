## 2026-12-06
- Did: `forge/open.py`: submit runs through `stack_submit()` and its exit code is read after the
  remote-ref comparison. Exit 9: `gh pr create` on the stack base unless the branch already has its
  own pull request; the result's `note` (also `data.note`, a new key on every open result) says why.
  Any other non-zero exit: `host-error` with the code and gh's message. `_check_bases` reads each
  `in-pr` ancestor's pull request and the task's own with `view_pr`; a base other than
  `lifecycle.stack_base` is `needs-person`. Then `edit_pr` sets the task's title and packet body
  (`_title_body`, shared with create). Native rerun (native stacking, task `in-verify`, own pull
  request open): no `gh stack` command; base check, edit, record.
- Did: tests. `with_submit` patches `GitHubDriver.stack_submit` and returns a list each test asserts
  on (`assert_submit_effect_ran`). New `SubmitTest` in `tests/test_forge_open_stack.py`; exit-9 and
  exit-4 variants of `test_remote_sha_changed_by_submit_needs_a_person`. `gh pr view` and `gh pr edit`
  are scripted in `NativeGitHubTest.setUp` and `StackProject.setUp`.
- Decided: an `in-pr` ancestor with no `pr` recorded is skipped by the base check (the task says "its
  `pr` field"; there is nothing to view). The test template's ancestor A has none, so the existing
  native tests exercise that. A reviewer may prefer `needs-person` or a lookup by branch.
- Decided: after the exit-9 `gh pr create`, no `gh pr edit` runs (create just set the same title and
  body). When exit 9 finds the pull request submit had opened, it is edited and `created` is true.
- Decided: an ancestor's `pr` that isn't a pull request URL (`bad-pr` from the driver) is reported as
  `needs-person`, so it reaches the open note.
- Decided: tests that run more than two opens are split (the per-test subprocess limit is 100 and
  one native open starts about 38); exit codes 2, 4, 5, 8 are two tests of two runs each.
- Open: `yanf check --task T-042` took 90s against the 120s budget (about 80s before; 19 new tests).
- Open: `data.note` and the new steps are not in `docs/cli.md` or `docs/design.md`; T-043 owns those.

## 2026-12-06, rework after review FAIL at 734a252 (commit e808b7d)
- Did: `_check_bases` no longer skips an `in-pr` ancestor with no `pr`: it looks the pull request up
  with `_ours(drv.find_pr(<ancestor branch>))` and checks its base. The URL found is not written to
  the ancestor's task. None found: `needs-person` after submit exit 0 and on a native rerun. This
  replaces the first "Decided" entry above.
- Decided: after submit exit 9, an ancestor with no pull request is left alone (`chained=True`). The
  chained path opens a pull request on an `in-pr` ancestor's branch without checking that the
  ancestor has one, and gh stack opened none. An ancestor that has one is still base-checked.
- Did: the pull request found after submit must be open, else `needs-person` (review item 5).
- Did: the origin-at-V check reuses the remote listing made after submit instead of listing again
  (two fewer subprocesses per native open; T-041's two-open rerun test was at 101 against the limit
  of 100 once the ancestor lookup was added).
- Did: tests for each review item; `NativeGitHubTest.setUp` and `StackProject.setUp` script the lookup
  for A's branch (`pr_lookup`), `bottom_ancestor` scripts Z's.
- Open: a native rerun can't tell whether the earlier run's submit exited 9. With an ancestor that has
  no pull request at all, a rerun after an exit-9 run whose edit failed is `needs-person` until a
  person opens the ancestor's pull request.
- Open: `yanf check --task T-042` took 93s against the 120s budget.
