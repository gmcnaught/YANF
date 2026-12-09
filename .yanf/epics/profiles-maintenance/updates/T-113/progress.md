# T-113 progress

## 2026-12-09
- Did: `Config.maintenance` (`config.py`); `risk.maintenance_tiers`,
  `risk.check_maintenance`, `risk.plan_approval`, `risk.awaits_approval`,
  `risk.approval_subject`, `risk.unlogged_approval` (`risk.py`);
  `log.last_approval` (`log.py`). Every place that asked "high and no
  `plan_approved_by`" now asks the rule: `next_actions` (build and ship
  branches), `_preconditions` (in-progress from `open` and `blocked`, in-pr),
  `gates.check` and `gates.approve`, `packet.build`, `inbox.items`, and the
  hints of `new task` and `risk set`. `yanf next` skips the `plan` action for
  the epic `[maintenance]` names. Tests: `tests/test_plan_hold.py` (53).
- Did: commit `859ca73` on `yanf/profiles-maintenance/T-113`.
  `yanf check --task T-113`: PASS in 105.33s (validate, components, test,
  hygiene). An earlier run, before the commit, passed with the test step at
  137s while load average was 28.
- Observed: no contract test was edited; `hooks.py`, `forge/`, `schemas.py`
  and `tests/helpers.py` are untouched; no `SUBPROCESS_ALLOWANCE` entry added.
  `yanf forge open` is held through `lifecycle._preconditions`, which
  `forge/open.py` already calls before its first host call.
- Observed: run read-only against this repository's own state, the new engine
  gives the same `yanf inbox` items as the old one (46, none added or
  removed): every approved high-risk task here has its `gate-approve` event.
- Decided: `plan_approval` reads `[maintenance]` and its tiers first, for
  every task, so under a bad table every hold answers `bad-config` (exit 2)
  rather than letting a task outside the maintenance epic through unchecked.
  `new task` and `risk set` read it before they write anything.
- Decided: no `plan` action is skipped for an approved PRD that has no epic
  yet, whatever its name: "that epic's PRD" is found through the epic's `prd`
  field, and the epic's owner step 5 has the architect create
  `epic/maintenance` from that action.
- Decided: `gates.check` keeps its keys (no `reason` key added), so `gate
  check --json` is unchanged in a project without `[maintenance]`.
  `approved` is now false for a high-risk task whose file has
  `plan_approved_by` and whose log has no event; the text output says "not
  approved" for it.
- Decided: `[risk.tier.<name>]` for a name that isn't low, medium or high must
  still be a table with a boolean `maintenance`, and is otherwise ignored.
  A `risk` value that isn't a table is treated as no tiers (other code already
  fails on it; not changed here).
- Decided: T-073's stage registry is not on this branch, so the holds are in
  the build and ship branches of `next_actions`; T-073's builder carries them
  over (task's technical notes).
- Decided: profiles are on the branch (T-071), so the profile criterion is
  tested (`MaintenanceProfileTest`), not skipped.
- Wording: existing high-risk refusals and the open-task inbox text are
  unchanged. New: from `blocked` ("move it to open first (`yanf advance T-NNN
  open`), then a person must approve the plan"), maintenance ("<tier> risk,
  above what maintenance takes without asking"), in-verify inbox item ("now
  high risk: needs your approval before the pull request is opened"), and a
  note when the file names an approver but the log has no approval.
- Open: `docs/cli.md` and `docs/design.md` don't describe `[maintenance]`,
  the tiers or the log-event requirement; both are outside this task's scope
  (T-118 carries the docs).
- Open: `trackers/github.py` and `report.py` read `task_tier` for display
  only and were left, as the technical notes say.
- Open for the reviewer: an approval recorded before a rating was raised
  still counts after the raise (as before this task); the rule checks that an
  approval event exists for the ref, not when it was given.
