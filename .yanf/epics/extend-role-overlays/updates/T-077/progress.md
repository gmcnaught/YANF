# T-077 progress

## 2026-12-09
- Did: `Config.extensions` and `Config.builds(slot)` in `config.py`; `[[extend]]`
  rows, errors and the per-task warning in `components.report`; the builder
  check on impact-rule reviewers. Tests in `tests/test_extend_config.py`
  (28). Commit `86dd595`.
- Did, outside this task's `scope`, at the team lead's instruction (T-076's
  review finding): `worktree.branch_files` now passes the base to git as
  `refs/heads/<base>`, the form `create()` checks, so a tag named like the
  base branch can't be read instead. Files: `plugins/yanf/lib/yanf/worktree.py`,
  `tests/test_branch_files.py`. One new test
  (`test_a_tag_named_like_the_base_does_not_win`); the existing test that pins
  the git arguments now expects `refs/heads/main...<sha>`. Commit `777189f`.
- Checked by hand: `yanf components --json` from the control checkout's engine
  and from this worktree's engine is byte-identical for this repository and
  for a fresh `yanf init` project (neither has `[[extend]]`).
- Decided: an entry's `problem` joins every problem found with `; `, not only
  the first, so one run of `yanf components` shows everything to fix.
- Decided: `extend` that isn't an array (`extend = "x"`, a plain `[extend]`
  table) is one entry, `n` 1, `after` `None`, with a problem. T-078 then gets
  an error step for every stage, as for any entry with no usable stage.
- Decided: with more than 20 entries each entry's `problem` starts with the
  limit message and keeps its own problems after it; `after` is still
  computed.
- Decided: a `when` glob is stripped of surrounding whitespace
  (`"paths: src/**"` gives `src/**`); a glob that is empty after that is
  invalid. An invalid `when` gives `[]`.
- Decided: a stage whose `steps` is an empty list counts as having no `steps`.
- Decided: an invalid entry that names a string `role` still counts that slot
  as used, so it isn't also listed under unused roles.
- Decided: an invalid impact-rule reviewer gets a row `risk rule N` with status
  `error` and an issue with stage `risk`, as `check_role` already uses for
  rules. Its message starts `impact rule N`.
- Decided: `impact_rule` that isn't an array (a plain `[risk.impact_rule]`
  table) is an error in `yanf components`. Before, it raised a traceback;
  `risk.impact_rules` ignores such a value, so no floor applies to it.
- Open: `risk.impact_rules` (`risk.py`, not to be changed in this epic) still
  calls `.get` on each rule, so a rule that isn't a table raises there for
  commands that compute a floor. `yanf components` now reports it.
- Observed: `yanf check --task T-077` at `777189f` ran three times: PASS
  (95.9s, before the commits), FAIL (138.3s, over the 120s budget), PASS
  (90.6s). The one failure was
  `test_hostcli.NewFormatRedactionTest.test_long_adversarial_text_is_redacted_quickly`
  (2.11s against its 2s limit) in a run that took 135s for the tests instead
  of about 90s. That test doesn't touch the files changed here. Inferred, not
  verified: the machine was loaded during that run.
- Open: `Config.roles` and `Config.stage` still raise if `[roles]` or
  `[stage]` is not a table. `extensions` is only safe against what `extend`
  holds, as the task asks.

## 2026-12-09 (merge of main)
- Did: merged `origin/main` into the branch as merge commit `94371df` (no
  rebase). One conflict, in `plugins/yanf/lib/yanf/components.py`.
- Decided: the conflict was three edits to adjacent lines. Kept all three:
  main's `"tune"` in `KNOWN_SCRIPTS` (T-101), main's `PLANNED_SCRIPTS`
  without `"watch"` (T-090), and this branch's `PER_TASK_STAGES`. The rest of
  this branch's change to `components.report` merged without conflict.
- Observed: no other file is changed on both sides. This branch's other files
  (`config.py`, `worktree.py`, `tests/test_branch_files.py`,
  `tests/test_extend_config.py`) are untouched by main.
- Observed: `yanf check --task T-077` on the merged tree: PASS, all four
  checks, tests 136.1s (total 138.1s, over the 120s budget). The run covers
  both sides' tests, including `tests/test_extend_config.py`,
  `tests/test_tune.py` and `tests/test_main_health.py`.
