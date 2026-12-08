# T-055 progress

## 2026-12-08
- Did: `done` added to `github.NOT_CREATED`; `done` added to the status
  exclusion in `lifecycle.py`'s `on("sync")` block. No other engine change.
- Did: replaced `CreateTest.test_done_task_without_issue_is_created_then_closed`
  (the epic's one contract change, item 3) with
  `test_done_task_without_issue_is_not_created` (criteria 1 and 3: two
  creates, empty `tracker_ref`, no close, epic task list has T-002 and not
  T-001, rerun writes nothing). Added
  `test_done_task_with_a_labelled_issue_is_recorded_and_closed` (criterion 2,
  label half). The `tracker_ref` half of criterion 2 is covered by the
  unchanged `StatusTest.test_status_label_follows_the_task_and_done_closes`.
- Did: `IntakeAndStatusTest.test_next_offers_no_sync_for_done_work` in
  `tests/test_lifecycle.py` (criterion 4), in-process, no host call.
- Did: `docs/cli.md` sync bullet and `docs/design.md` §7 GitHub row.
- Decided: `tests/fake_github.py` not touched (not in scope, not needed).
- Open: a done artifact with no `tracker_ref` whose issue exists by label is
  no longer offered by `yanf next`; it is still recorded and closed by any
  sync run for another reason or by hand. The task asks for exactly this
  exclusion; noted for the reviewer.
