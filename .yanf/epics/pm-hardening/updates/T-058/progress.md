# T-058 progress

## 2026-12-08
- Did: `hostcli.run_for_parse(argv, cwd=None, clock=None)`: built on `_run_raw`, returns
  `Completed(code, raw stdout, redacted stderr)`; same retries and `no-cli`, `auth`,
  `unreachable`, `rate-limited` errors as `run`. `run`, `redact` and the push guard are
  unchanged.
- Did: `GitHubTracker._gh_raw`, `_account_id(remote)`, `_upsert_marked(..., account_id)`
  returning `(action, url, ignored)`, module helpers `_raw_reason` and `ignored_warnings`.
  `comment` (keyed) and `post_digest` read the account first; `comment` returns `warnings`.
  `cli._tracker_comment` merges the adapter's warnings after the body check's.
- Did: fake GitHub: `account_id` 7 / `login` `yanf-test`, `serve_account(id, login, reply)`,
  `fail_account(stderr, code)`, extras take `author_id` (default 9), `comments(n)` reports
  `author_id`, `redactable_texts()` shared by both command test files.
- Did: tests in `test_hostcli.py` (`RunForParseTest`), `test_fake_github.py`,
  `test_tracker_comment.py` and `test_report_post.py` (`OwnCommentTest`, `AccountTest`);
  existing tests changed only as item 8 says (account call in exact call lists, the
  account's id on extras standing for YANF's own comments, the replaced any-author test).
- Did: `docs/cli.md` (Comments, Posting the digest), design §7 (`github` row, interface
  block), `base.py` interface comment.
- Decided: `_run_raw` takes a `reason=` function (default `_reason`, so `run` and the push
  guard behave as before). `run_for_parse` passes a stderr-only reason, so an `auth`,
  `unreachable` or `rate-limited` message raised on its path can never carry stdout, even
  redacted. `run` falls back to redacted stdout when stderr is empty; on the parse path the
  message then says `exit <code>`. With non-empty stderr the two messages are identical
  (tested). This is stricter than the task's "same errors"; it follows the helper's rule
  that nothing from raw stdout reaches an error message.
- Decided: `_raw_reason` in `github.py` (stderr or exit code, never stdout) for the two raw
  reads, since `_reason` falls back to stdout.
- Decided: a source-level test pins the helper's use to its definition, `_gh_raw`, and the
  two `_gh_raw` calls, so a third caller fails a test.
- Decided: the listed `html_url` is used only when the edit's reply has no URL (as before),
  checked to be a non-empty string and passed through `hostcli.redact`.
- Decided: a marker comment by the account whose comment `id` isn't an int is skipped and
  not counted as another account's (before: skipped). It can't be edited without an id.
- Check: `yanf check --task T-058` passes (test suite about 100 s, budget 120 s).
- Open: none in scope. `_missing_issue` still looks for `HTTP 404` in stderr and stdout of
  the comment read (a comparison; its message carries the issue number only).
- After the harness-engineer's review (three findings, no leak):
  - Did (1): the caller test is now an `ast` scan of `plugins/yanf/lib` (`raw_uses`,
    `RawCallersTest` in `tests/test_hostcli.py`) for `run_for_parse`, `_gh_raw` and
    `_run_raw`: any `Name`, `Attribute`, argument, import (aliased or not) or bare string of
    those names. Allowed: the three definitions and six direct calls (`run`,
    `run_for_parse`, `_remote_urls`, `_gh_raw`, `_account_id`, `_comments`). Each of the
    reviewer's four mutations was applied to the real file, seen to fail the test, and
    reverted; the same four and six more run permanently against the real sources in
    `test_every_way_around_the_list_is_caught`.
  - Did (2): `test_a_failed_read_with_nothing_on_stderr_never_shows_its_stdout` in both
    command test files: account read and comment-list read, exit 1, empty stderr, a
    sentinel on stdout, absent from the `--json` and text output and the log. A stdout
    fall-back put into `_raw_reason` failed 10 assertions before it was reverted.
  - Did (3): `run_for_parse` returns `hostcli.Unredacted`, not `Completed`.
    `github._reason` gives stderr or the exit code for anything that isn't a `Completed`,
    so the wrong name at a raw call site is harmless. Messages on the redacted path are
    unchanged.
- For review (harness-engineer): `hostcli.run_for_parse`, `_stderr_reason`, the `reason=`
  parameter of `_run_raw`; `github._gh_raw`, `_account_id`, `_comments`, `_upsert_marked`.
