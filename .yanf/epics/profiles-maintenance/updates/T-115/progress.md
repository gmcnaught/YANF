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

## 2026-12-09, second build (after the owner's decision)
- Did: built the task in one commit, `07c3098`, on
  `yanf/profiles-maintenance/T-115`: `cli.py` (`_task_intake`, `--intake`),
  `schemas.py` (`intake` in the task's `fields`, type `intake`), `validate.py`
  (`_intake`, `_is_intake_id`), `packet.py` (`intake_line`, `_bug`),
  `tests/test_maintenance_task.py` (36 tests) and the `tests/test_plan_hold.py`
  setup edit.
- **The `tests/test_plan_hold.py` edit (for the review guide and T-142's
  builder).** Setup only; no assertion changed, no test removed or skipped.
  - `HoldProject.bug()` (new): a triaged bug.
  - `HoldProject.is_maintenance(epic)` (new): whether `epic` is the
    `[maintenance]` epic; `False` under a malformed table.
  - `HoldProject.task`: for the maintenance epic it adds `--intake <a new
    bug>`, and gives `--scope tests/**`, `--impact low`, `--likelihood low`
    for whichever the test left out, then clears those fields by hand with
    `self.edit` (`scope: []`, `impact`/`likelihood`: none, and `risk`: none
    when either rating was cleared). The task file ends as the old command
    wrote it, plus `intake`.
  - `MaintenanceHoldTest.test_hints_follow_the_rule`: its two direct `new
    task` calls gain `--scope tests/**` and `--intake self.bug()`.
  - `MaintenanceTiersTest.test_an_impact_rule_floor_counts`: its two tasks
    gain `--impact low`; the impact rule raises it to medium as it raised the
    missing rating before, so the stored values are the same.
- Decided:
  - The "Open" item above, settled from the task text: `usage` applies only
    to a command given `--intake` for the maintenance epic. The table's order
    puts it after `no-maintenance`, `not-maintenance` and `needs-intake`, so
    nothing else reaches it, and the third criterion says another epic without
    `--intake` works as today.
  - An eighth refusal, `invalid` (exit 1), after `gated`: the item fails its
    own contract, so the later advance would fail and leave a task without a
    promoted item. Room for `in-discovery` is marked between `gated` and it.
  - The three validate errors are per task (in `validate_artifact`), so
    `yanf advance` also refuses a maintenance task without `intake`, and they
    are reported only with a `[maintenance]` table ("nothing for a project
    without `[maintenance]`"). The field's type (`I-` and three or more
    digits) is checked everywhere, as `bad-value`; a value of another form
    gets no `dangling-ref` on top.
  - `needs-intake` applies to every status, as the task text says. A project
    that turns `[maintenance]` on for an epic that already has tasks would
    get errors for them; T-119 creates a new epic, so it doesn't arise there.
  - The pull request line is the second block of the body, before the
    Description, so `forge open` cutting a long body keeps it. `Fixes #N` is
    the whole line. `origin` is read (one `git remote get-url origin`) only
    when the source has the form `https://host/owner/repo/issues/N`; host,
    owner and name are compared without case.
  - A source holding `fixes`, `closes` or `resolves` is shown as code in the
    `Intake:` line, so the source's text can't name an issue to close. Not
    checked against GitHub here; it follows GitHub's documented handling of
    references in code.
  - The end-to-end tests use the fixture's own origin
    (`github.invalid:example/textkit.git`) with a matching issue URL, rather
    than repointing origin at `github.com/o/r`; `github.com/o/r` is covered
    in `PullRequestLineTest` against `packet.pr_body` with a real `origin`.
  - `data` of `new task --intake` gains `"intake": "I-NNN"`; without
    `--intake` the output is unchanged.
- Check: `yanf check --task T-115` fails on one test, 105 s; validate,
  components and hygiene pass.
- Blocked: the required schema change fails a test outside scope.
  - Observed: `tests/test_task_contract_m3.py:47`,
    `SchemaTest.test_pr_declared_as_optional_url`, asserts
    `SCHEMAS["task"]["fields"] == {"pr": "url"}`. T-115's item 2 requires the
    task schema to declare `intake`; with it the map is
    `{"pr": "url", "intake": "intake"}` and the test fails. It is the only
    failure.
  - That file isn't in T-115's scope. The epic's Contracts don't name it.
  - Not done: declaring the field somewhere other than `fields` to keep the
    assertion passing. `fields` is where the schema declares optional typed
    fields, and `validate` reads types from it.
  - Options:
    1. Add `tests/test_task_contract_m3.py` to scope for one line: line 47
       becomes `{"pr": "url", "intake": "intake"}`. Nothing else in the file
       changes (`test_every_declared_field_type_has_a_checker` already
       passes). Recommended.
    2. Leave `intake` out of `fields` and check its form in
       `validate._intake` only. The schema then doesn't declare the field,
       against item 2.
- Not in scope, for a later task: `docs/cli.md` doesn't list `--intake`.
