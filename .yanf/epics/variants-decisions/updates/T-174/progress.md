# T-174 progress

## 2026-12-08
- Did: fast-forwarded the task branch to `origin/main` (db70a55..ac867dd); the branch was cut
  from a local `main` that lacked `tests/test_worktree_remove.py`.
- Did: reproduced the CI failure. With `HOME` set to an empty directory and
  `GIT_CONFIG_NOSYSTEM=1`, `test_worktree_remove` ran 29 tests with 1 error:
  `KeptTest.test_a_clone_in_an_ignored_directory`, `git commit` exit 128 at line 191.
- Did: added `git_env()` to `tests/test_worktree_remove.py` (the current environment plus
  `GIT_AUTHOR_NAME`, `GIT_AUTHOR_EMAIL`, `GIT_COMMITTER_NAME`, `GIT_COMMITTER_EMAIL`) and passed
  it as `env` to the helper `g` and to the file's two direct `subprocess.run(["git", …])` calls
  (`git status` in `test_git_status_fails`, `git worktree remove` in
  `test_the_command_in_the_note_counts_untracked_files`).
- Decided: reuse `helpers.GIT_IDENTITY` for the name and email. `tests/helpers.py` has no
  environment-based identity; its `commit_all` writes the identity into the template
  repository's own config, which a clone made in a test does not inherit.
- Decided: build the environment on each call, not once at import. `no_untracked("user")`
  patches `GIT_CONFIG_GLOBAL` into `os.environ` during a test, and a snapshot taken at import
  would drop it.
- Decided: no test was removed or changed in what it asserts; only `env=` was added.
- Results: the file passes (29 tests) with the empty `HOME` and in the normal environment. The
  full suite passes with the empty `HOME` (1205 tests, OK). `yanf check --task T-174` passes.
- Found: no other test depends on the machine's git identity or settings; the empty-`HOME` full
  run had no failures or errors.
- Open: the acceptance criterion that the pull request's `test` workflow passes on GitHub is
  for the conductor to confirm after the pull request is opened. Not pushed here.
- Open (not changed, out of the stated fix): a machine whose user settings turn on commit
  signing would still apply that to the commit inside the test's clone, since the clone does
  not carry the template's `commit.gpgsign = false`. CI and the empty-`HOME` run are unaffected.
