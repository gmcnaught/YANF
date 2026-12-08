# T-053 progress

## 2026-12-08
- Did: `Tracker.post_digest(date, body_md)` in `base`, `github`
  (`post_digest`, `_digest_issues`, `_create_digest_issue`) and `markdown`
  (`.yanf/reports/<date>.md`, no commit). `report.post(repo, body, date)` and
  `report.digest_date`; `cli.cmd_report` reads the file. `docs/cli.md`: the
  command-table row and a "Posting the digest" section. Commit 24f9776.
- Tests: `tests/test_report_post.py` (38, in-process through FakeGitHub; the
  markdown tests use the git double). No subprocess allowance entry.

- Decided (review item 1): `report.post` calls `common.outgoing_body` as its
  first statement, before the date check, before the tracker is loaded and
  before any host call, so no caller of `post` can skip it. Tests assert
  `hostcli._exec` never ran, an empty FakeGitHub call log, and that the token
  is in neither the JSON nor the text output nor the audit log.
- Decided (review item 2): `post(repo, body, date)` takes the text. The CLI
  reads the file with `_read_body`, as `tracker comment` does (`-` is standard
  input; missing, a directory or not UTF-8 is exit 2 `usage`).
- Decided: `cmd_report` checks `--date` before reading the body, so a bad date
  is refused without consuming standard input. `--date` must match
  `[0-9]{4}-[0-9]{2}-[0-9]{2}` and be a real day; `date.fromisoformat` alone
  accepts `20261208`. An empty `--date ""` is a bad date, not "today".
- Decided: the result carries `issue_created` (true when this run created the
  digest issue) and `warnings`, beyond the task's `{tracker, date, action,
  issue, url}`. That is how "the result says so" is met, with no second list
  read for closed issues. The text output prints "new digest issue #N".
- Decided: a pin that fails is a warning whatever the reason, including
  hostcli's own `auth` and `rate-limited` refusals: the issue exists by then,
  and stopping would leave it without the day's comment.
- Decided: the label is created with one `gh label create` ("already exists"
  is fine), no label list read. A label or issue create that fails otherwise
  is `gh-failed` and nothing is posted.
- Decided: `--repo` is `remote.repo` (`github.com/o/r`), as every other call
  in the adapter passes it. The epic's call shape is otherwise followed word
  for word.
- Decided: a list reply that isn't a list of `{"number": <int>}` is
  `gh-failed`; nothing is created on a reply YANF can't read.
- Decided: the markdown file holds the trimmed body and a final newline, no
  marker line.

- Fake (`tests/fake_github.py`, low findings from T-051's review, both needed
  by these tests or made safe for them):
  - `serve_digest_issues` now also scripts the `--repo github.com/o/r`
    spelling; it answered only `--repo o/r`, which the adapter never sends.
    Still one argument order (the epic's); the double matches by prefix.
  - `pins()` reads the number as the positional argument, so
    `gh issue pin --repo o/r 9` no longer raises.
  - The catch-all `gh api` reply is unchanged; every test asserts on the
    calls made.

- Out of scope, needs a person: `tests/test_report_digest.py`
  `EmptyProjectTest.test_post_is_not_implemented_yet` (T-054's) asserts
  `yanf report post` exits 2 `not-implemented`. The task says that holds
  "until this task", so the test is now wrong: the command exits 2 `usage`
  with no `--body-file`. The file is not in T-053's `scope` and is not in the
  epic's Contracts list. The one-test removal is proposed through the scope
  hook; `tests/test_report_post.py` covers the new behaviour
  (`GuardTest.test_a_missing_or_unreadable_body_file_exits_2_with_no_call`).
- Did: the edit was accepted with no prompt shown to me. The test is now
  `test_post_needs_a_body_file` (exit 2 `usage`), in its own commit 6d2ecdc so
  it can be reviewed or reverted alone. Reviewer: confirm this out-of-scope
  change.
- Check: `yanf check --task T-053` passes, 99.15 s of the 120 s budget
  (test 98.91 s). The new module takes about 4 s run alone.

- Open: more than 100 open `yanf-digest` issues: the read returns 100
  (`--limit 100`, the epic's shape), so the lowest number could be missed.
- Open: the marker lookup matches a comment by any author (as T-052's):
  someone who can comment on the digest issue can plant a date marker and
  have that comment overwritten.
- Open: a GitHub Enterprise host is not covered by a `report post` test; the
  host arguments come from T-052's `_api` and `Remote.repo`, tested there.
