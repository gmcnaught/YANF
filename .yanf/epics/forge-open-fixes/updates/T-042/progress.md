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
