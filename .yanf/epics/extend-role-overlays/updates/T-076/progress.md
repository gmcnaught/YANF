## 2026-12-08
- Did: added `worktree.branch_files(config, task, base)` and `tests/test_branch_files.py`
  (10 tests, one module template, real git). Commit `0fce02e`. `yanf check --task T-076`
  passes on that commit; no subprocess allowance entry added.
- Decided: `_git` gets a `text=True` keyword; `branch_files` passes `text=False` and decodes
  each name with `surrogateescape`. Other callers are unchanged.
- Decided: the diff command ends with `--`, so the `<base>...<sha>` argument is never read
  as a path. A test pins the exact argv.
- Decided: the branch is looked at before the base, so a task with no usable branch gives
  `None` even when `base` is bad. A base that fails `valid_branch_name` (starts with `-`,
  revision syntax, empty, not a string) raises `git` without reaching git.
- Decided: tests use `SimpleNamespace` for `config` and `task`; the helper reads only
  `config.root` and `task.meta["branch"]`.
- Decided: the non-UTF-8 name is tested with faked git output, because macOS file systems
  refuse such a name.
- Open: `base` is passed to git as given (`<base>...<sha>`, per the task's notes), not as
  `refs/heads/<base>`. A tag with the same name as the base branch would make git warn
  that the name is ambiguous and pick the tag. T-078's caller passes a branch name.
