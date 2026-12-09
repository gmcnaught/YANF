# T-177 progress

## 2026-12-09
- Did: `hooks.handle` split in two steps. `find_root_from` raising `YanfError`
  is still "no decision". `Config.load` raising `bad-config` on `pre-tool-use`
  returns `_bad_config(root, payload, err)`; so does a `bad-config` raised
  inside `pre_tool_use`. Any other `YanfError` from inside a rule is re-raised
  into the existing fail-open `except Exception` (logged). Commit 2703017.
- Did: `_bad_config`: `Edit`/`Write`/`MultiEdit` whose `file_path` resolves to
  `(root / "yanf.toml").resolve()` gets `ask`; every other `Bash`, `Edit`,
  `Write`, `MultiEdit`, `NotebookEdit` gets `deny`; other tools get no
  decision. Both reasons hold the error message, the control checkout's
  `yanf.toml` path and the repair.
- Did: module docstring (last paragraph) describes fail-open on internal
  errors and fail-closed on `bad-config`, with the repair path.
- Did: `tests/test_hooks_bad_config.py`, 29 tests: every acceptance criterion,
  the four repair-path forms, a real git worktree (the redirect to the
  control checkout), and the `forge = 3` case from T-176's harness review
  (`gh pr merge 12` and `yanf gate approve prd/x` are denied with the
  `bad-config` message).
- Decided: `_bad_config` and `_is_repair` can't raise. An exception there
  would reach `handle`'s fail-open path and allow the call, so a `file_path`
  that is missing, not a string, or can't be resolved is "not the repair
  path" and is denied. `tool_input` that isn't an object is denied too.
- Decided: `NotebookEdit` naming `yanf.toml` is denied (the task lists only
  Edit, Write, MultiEdit as the repair tools).
- Decided: a non-`bad-config` `YanfError` from `Config.load` keeps today's
  result (no decision, not logged). `Config.load` without a profile raises
  only `bad-config` today, so this path has no known trigger.
- Decided: SubagentStop and other events with `bad-config` at load return no
  decision, unlogged, as before.
- Open (not changed, outside the task's description): `_task_scope` catches
  every `YanfError` from `Repo(config).find`, a `bad-config` one included,
  and returns no scope. No `bad-config` is raised on that path today
  (config.py, trackers, forge only); a reviewer may want it re-raised.
- Open: after this task, a `bad-config` raised by any setting a rule reads
  locks agents out of the project; the escape for a false one is
  `claude plugin disable yanf@yanf` (T-179 documents it).
- Check: `yanf check --task T-177` PASS at 2703017 (validate, components,
  test, hygiene). Existing `tests/test_hooks*.py` unchanged and passing.
