# T-046 progress

## 2026-12-07
- Did: added `MERGE_REASON` (the existing merge message, unchanged text) and three
  entries to `hooks.BASH_RULES` in `plugins/yanf/lib/yanf/hooks.py`: `gh api` with a
  `pulls/<n>/merge` path, `gh api` + `graphql` with `mergePullRequest` or
  `enqueuePullRequest`, and `glab api` with a `merge_requests/<n>/merge` path. The
  existing pattern is untouched. Commit 54dab24.
- Did: `test_merge_through_the_host_api_is_denied` in `tests/test_hooks.py`, a table
  of 28 commands through `hooks.handle`, asserting deny + the merge message, or no
  output (allow). Seen failing (13 cases) before the change.
- Decided: the rules are applied with `search`, so each new pattern is `\A` plus
  lookaheads with `(?s)`, which makes the two conditions order-independent and
  multi-line.
- Decided: the GraphQL rule matches `gh api`, the word `graphql` and the mutation
  name anywhere in the command, not only the adjacent text `gh api graphql`. This is
  a superset of the task's wording; it also denies the form with flags between `api`
  and `graphql` (e.g. `gh api -H … graphql …`). Deny-only. Reviewer: narrow it to
  `gh\s+api\s+graphql` if the literal wording is wanted.
- Decided: the test calls `hooks.handle` directly, with the payload `bash()` builds,
  instead of calling `bash()`, because the message has to be read from the output and
  a second call per case exceeds the per-test subprocess limit (144 > 100).
  `HookTest.pre` is left as it was: `test_hooks_push.py` and `test_hooks_evidence.py`
  borrow it as a function, so it can't depend on a new helper method.
- Observed: the four hook test modules pass (73 tests, OK).
- Blocked: `yanf check --task T-046` fails in `test` on 4 tests in
  `tests/test_e2e_fixture.py` (3) and `tests/test_helpers_templates.py` (1), all
  `/var/folders/…` vs `/private/var/folders/…` path comparisons (I-028). The same
  tests fail on the unmodified base with this change stashed. Both files are outside
  this task's scope. lint, validate and components pass.
- Open: I-028 has to be fixed (or the check run where TMPDIR isn't a symlink) before
  this task can go to in-verify. No further code change is expected in T-046.
