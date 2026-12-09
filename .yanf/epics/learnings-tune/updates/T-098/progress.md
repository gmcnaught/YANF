# T-098 progress

## 2026-12-09
- Did: `rules.task_files` and `rules.task_rules` in `rules.py`; `yanf tune
  --task T-NNN` in `cli.py` (an option on the existing `tune` command, so no
  new entry in `cli.COMMANDS` or `components.KNOWN_SCRIPTS`);
  `tests/test_tune_task.py` (19 tests); the verify skill's role-step section
  runs the command and adds the list to each brief; `docs/cli.md` section
  "A task's rules". Commit `8bca25e`.
- Decided: **the build skill is unchanged.** T-100's probe
  (`docs/rules-loading.md` on `yanf/learnings-tune/T-100`, cases 3, 4 and 7)
  observed rules loading for a build agent that reads or edits a worktree
  file. Only case 6 (a reviewer using `git diff`/`git show` alone) loaded
  none, so only the verify half was built, as the team lead instructed. The
  task's acceptance criterion "the build and verify skills contain the
  paragraphs" is therefore met for verify only.
- Decided: matching is git's. A rule applies when `rules.tracked` of
  `rules.rule_pathspecs(rule)`, run in the task's worktree (else the root),
  shares a file with `task_files`. No glob code added; `rules.py` still has
  no `subprocess`, `fnmatch` or `glob_match`.
- Decided: the base for changed files is `config.base_branch`
  (`risk.changed_files(config, task, base)` needs one). For a stacked task
  the diff then includes the parent branch's files, which lists more rules,
  never fewer.
- Decided: every rule with `paths` is listed, with a warning, in cases the
  task doesn't name: not a git project, git can't list the task's files
  (`risk.changed_files` returns None), a rule with an `unsupported-pattern`
  or `too-many-pathspecs` warning, a rule whose pathspecs git refuses. Same
  reason as the task's step 3: leaving a rule out is the costly mistake.
- Decided: `--task T-999` (no such task) exits 2 `not-found`, the engine's
  existing behaviour for an unknown artifact. `--task prd/x` exits 1
  `bad-type` whether or not the PRD exists (the ref is checked first).
- Open: rule files are read from the control checkout (`rules.load(config)`,
  as the task specifies), so a rule the task's own branch adds is not
  listed. Documented in `docs/cli.md`.
- Open: a file the branch deleted is in the changed files but is not tracked
  in the worktree, so it matches no rule. Documented in `docs/cli.md`.
- Open: uncommitted files in the worktree don't count (`git diff
  <base>...HEAD`); the task says "added and committed".
- Open: `docs/rules-loading.md` is cited by `docs/cli.md` but is on T-100's
  branch, not this one; the link resolves once T-100 merges.
- Check: `yanf check --task T-098` PASS (validate, components, test,
  hygiene); `claude plugin validate plugins/yanf-sdlc` passed. No
  `SUBPROCESS_ALLOWANCE` entry added; no skill's `allowed-tools` changed.
