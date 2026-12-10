# T-115 progress

## 2026-12-09
- Did: read T-115, the epic (including both "Decided 2026-12-09" records and
  Contracts), and the code in scope (`cli.cmd_new`, `schemas.py`,
  `validate.py`, `packet.py`), plus `trackers/github.parse_remote`,
  `lifecycle.advance`, `risk.py` and `tests/test_plan_hold.py`. T-113's
  `Config.maintenance` is on the branch (commit 859ca73). No code written, no
  commits.
- Blocked: the task's requirements contradict a test file outside its scope.
  - Observed: T-115 requires `yanf new task <maintenance epic> …` without
    `--intake` to exit 1 `needs-intake`, and `--scope`, `--impact` or
    `--likelihood` missing to exit 1 `usage`.
  - Observed: `tests/test_plan_hold.py` (T-113, on this branch) creates tasks
    in the maintenance epic through that command with no `--intake`, 26 times,
    under `[maintenance]` (`HoldProject.task` / `.rated`, for example
    `RuleTest.test_reasons` and every `MaintenanceHoldTest` test). Several are
    unrated or unscoped on purpose (`self.task("maintenance")`,
    `test_an_unrated_task_is_held_until_approved`).
  - Inferred: with the refusal in place those calls exit 1 and the tests fail
    in setup, so `yanf check` can't pass. Not run; read from the code.
  - `tests/test_plan_hold.py` isn't in T-115's scope (scope's only test file
    is `tests/test_maintenance_task.py`), and the epic names it a contract
    for variants-contracts T-142 once merged. T-115's last criterion says
    "the epic's contract tests pass unchanged".
  - A second, smaller effect: if validate's `needs-intake` is a per-artifact
    error, `lifecycle.advance` (which refuses on validate errors) would also
    refuse to move such hand-made tasks. Placing that check in
    `validate_repo` only would avoid it, but not the `new task` refusal.
- Options for the owner or architect:
  1. Add `tests/test_plan_hold.py` to T-115's scope, with a named edit:
     `HoldProject.task` makes a triaged bug and passes `--intake` (plus
     `--scope`) for the maintenance epic, and the unrated cases write the
     task file or clear the rating by hand (`self.edit`, as
     `test_a_stored_low_risk_without_a_rating_is_held` already does). The
     assertions stay. T-142's plan should be told.
  2. Make that helper change in T-113 (PR #190, still in review), so the
     contract file is already compatible when T-115 builds on it. It would
     need `--intake` to exist first, so it would have to write the `intake`
     field by hand; less direct than option 1.
  3. Narrow the refusals (for example `needs-intake` only when
     `YANF_UNATTENDED` is set). This weakens M3 as planned; not recommended
     without the owner's decision.
- Decided (for when it is unblocked; nothing built yet):
  - Refusal checks run in the table's order in one helper before the epic
    lookup and before any write; the item is advanced with
    `lifecycle.advance` after the task file and its `new` log event.
  - `--intake` naming a ref that isn't an intake item (for example `T-001`)
    is `not-found`, exit 2.
  - The item is validated before the task file is written, so the later
    advance can't fail on the item's contract and leave a task without a
    promoted item.
  - `schemas.py` needs a new field type for `intake` (an `I-NNN` id) next to
    `url` and `sha`, with its check in `validate._FIELD_TYPES`.
  - `packet.py` reads `origin` with `git remote get-url origin` through
    `hostcli.run` and compares host, owner and name with `parse_remote`'s
    result; no remote or an unparsed one gives the `Intake: …` line.
- Open: whether the `usage` refusal for `--scope`, `--impact` and
  `--likelihood` applies only to commands given `--intake` on the maintenance
  epic (read that way from the table's order); confirm when re-planning.
