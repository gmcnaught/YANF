# T-078 progress

## 2026-12-09
- Did: `lifecycle.steps_for(repo, task, stage)` with helpers `_added_steps`,
  `_reviewer_rules`, `_matched_rules`, `_entry_match`; `next_actions` uses
  `_task_action` for build, verify and ship, which replaces `component.steps`
  with the task's list when the stage has `steps`. `schemas.py`: verify gets
  `"lists": ["steps"]` and a docstring line. Template: a commented `[[extend]]`
  example after `[stage.ship]`. Tests: `tests/test_extend_steps.py` (36).
  Transition code, `risk.py`, `gates.py`, hooks and contract tests untouched.
- Decided: error-step messages for a bad rule reviewer name the rule by its
  `why` (or paths), not its number: `risk.impact_rules` drops rules without
  `min`/`paths`, so its positions aren't the file's rule numbers.
- Decided: the rules also count as unreadable (one `impact-rule` error step
  for every task) when `impact_rule` isn't an array, or a rule's `paths` list
  holds a non-string. The task names only "one isn't a table"; the first is an
  error in `yanf components` already, the second would make `risk.floor` raise
  inside `yanf next`. When the rules are unreadable, every table rule with a
  reviewer is included (it can't be matched).
- Decided: unreadable rules don't make `[[extend]]` entries match; only a git
  failure does.
- Decided: when an entry is included without a test (git failure, or no branch
  and an empty scope), its `why` is all its globs joined with ", ".
- Decided: an error step has exactly `source`, `status`, `message`; an extend
  message is prefixed `extend N: `.
- Decided: any `YanfFail` from `worktree.branch_files` counts as the git
  failure (it only raises `git` today).
- Open: `yanf next` and `yanf status` now run two git commands per in-verify
  task when a reviewer rule or an entry with `when` exists (this repository
  has reviewer rules).
- Open: a rule whose `paths` is a string (not a list) is still read
  character by character by `risk.impact_rules`, as before.
