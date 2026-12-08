# T-051 progress

## 2026-12-07
- Did: moved `FakeGitHub`, `ok_create`, `RecordingClock`, `_opt`/`_opts`, `GitHubTest`, `TEMPLATES`,
  `_git_repo` (and the constants they use: `GITHUB_REMOTE`, `TOKEN_REMOTE`, `WRITES`) to
  `tests/fake_github.py`. `tests/test_tracker_github.py` imports them; its test classes are
  byte-for-byte unchanged (the diff is deletions above `PreflightTest` plus the import block).
  `BODY_SECRET`, `epic_with_task_a` and `BODY_TEMPLATE` stay with `BodyTest`.
- Did: `FakeGitHub` gained `comments(n)`, `serve_comments(n, extra=())`, `fail_comments(n, stderr,
  code=1)`, `serve_digest_issues(open=None, closed=None)`, `pins()`, `script_pin(code=0, stderr="")`.
  `tests/test_fake_github.py` (15 tests, 0.9 s, at most 5 subprocesses each) drives the `gh`
  double directly; no `yanf` command runs.
- Decided: comment ids are scripted per issue, not globally (`script_comment_adds(n, responses)`;
  an entry is an id, or a response dict for an add that fails). Why: the doubles match on whole
  argv words and the issue number is inside argv[1], so each issue needs its own table entry,
  and a per-issue entry can't share a counter with another issue's. `serve_comments(n)` scripts
  the default sequence (`n * 1000 + 1`, …, 20 ids) for an issue nothing was scripted for.
- Decided: the add/edit reply's `body` is printed by a `sh` response that runs a short Python
  snippet over the call's argv (a static response can't echo what it was sent). It costs one
  Python start per comment write. `tests/doubles.py` is unchanged.
- Decided: the served list is in the REST shape `gh api` returns (`id`, `body`, `user.login`,
  `html_url`), in id order; `comments(n)` returns the helper shape from the task (`id`, `body`,
  `author`, `url`). `extra` takes the helper shape (`author` defaults to `someone-else`).
- Decided: a call without `-f body=<text>` (for example `-F`) is not a comment write: it changes
  no state and the reply has no JSON, so a T-052 test would fail on it.
- Added beyond the task's list, for T-052/T-053's failure tests: `script_comment_adds`,
  `fail_comment_edit(cid, stderr, code=1)`, and `serve_digest_issues` also answers
  `--state closed` and `--state all`. `FakeGitHub.__init__` scripts `gh issue pin` to succeed.
- Check: `yanf check --task T-051` PASS in 96.94 s (903 tests). Two earlier runs passed at 147 s
  and 148 s with the load average at 15-16; the control checkout's suite without this change
  took 96.5 s (888 tests) and the worktree's 95.5 s minutes later.
- Open: `comments(n)` leaves out `extra` comments, so an edit of an `extra` comment is answered
  but not kept in state. Between two `serve_comments` calls a list read sees the state as of
  the earlier call (as `serve` does for issues).
