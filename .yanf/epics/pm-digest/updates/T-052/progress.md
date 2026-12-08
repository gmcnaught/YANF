# T-052 progress

## 2026-12-08
- Did: `hostcli.check_body` (strict patterns refuse with `secret-in-body`, line
  numbers only; loose patterns redacted, line numbers returned) and
  `trackers/common.outgoing_body` (trim, empty -> `usage`, size ->
  `body-too-long`, then `check_body`). `BODY_MAX_CHARS` / `BODY_MAX_BYTES`
  moved to `common`; `github` re-exports them, `_cap` unchanged. Commit e777f83.
- Did: `Tracker.comment(art, body_md, key=None) -> dict` in `base`, `github`
  (`_issue_number`, `_api`, `_comments`, `_add_comment`, `_upsert_marked`) and
  `markdown`; `yanf tracker comment <ref> --body-file <path|-> [--key <key>]`
  in `cli.py` (`_tracker_comment`, `_read_body`). Commit d1d7d20.
- Did: `docs/cli.md` (command table row, a "Comments" section with the body
  check, data and exit codes; the markdown row) and `docs/design.md` §7
  (interface line, markdown row, GitHub row). Commit d1a6567.
- Tests: `tests/test_outgoing_body.py` (18, pure) and
  `tests/test_tracker_comment.py` (43, in-process through FakeGitHub). No
  subprocess allowance entry. `tests/fake_github.py` is unchanged: none of the
  four known low findings got in a test's way.
- Check: `yanf check --task T-052` passes, 97.4 s of the 120 s budget (the two
  new modules take about 9 s run alone, one module per CPU in the suite).

- Decided: line numbers count from the top of the body as given, not from the
  trimmed text, so they match the file the author edits. `outgoing_body` runs
  `check_body` on the text with only its end trimmed, then drops the leading
  blank space (which can hold no match).
- Decided: a 404 on the add (no `--key`, so no read) is `not-found` too, like
  the 404 on the comment read. The PRD's failure list says the host's 404 for
  a deleted issue is `not-found`; the task spells out only the read.
- Decided: `_upsert_marked(remote, number, marker, body)` returns
  `(action, url)` and writes `marker + "\n" + body`; T-053 can call it with the
  digest marker. `_api(remote)` returns the `repos/<owner>/<name>` path and the
  `--hostname` arguments, by the same rule `_link` uses (`_link` not touched).
- Decided: more than 500 comments refuses even when the marker is on an early
  page (the task says past 500 nothing is added). Exactly 500 is read (six
  list calls: five full pages and the empty one) and the comment is posted.
- Decided: when `gh`'s reply to an add carries no `html_url`, the command
  still exits 0 with `url: null`: the comment exists, and failing would invite
  a retry that posts it twice. An edit falls back to the listed comment's URL.
- Decided: a `tracker_ref` that isn't a number is `bad-key` (exit 1), before
  any call; a comment whose first line is the marker but whose `id` isn't an
  integer is skipped.
- Decided: `--key` is stored as `args.note_key`, because the `tracker` parser
  already has a positional `key` (for `record`). `comment` with a positional
  key or `--replace`, and the other actions with `--body-file` or `--key`, exit
  2 `usage`.
- Decided: an unreadable body (missing file, directory, not UTF-8) is exit 2
  `usage`; the message says why, never the path or contents.
- Decided (beyond the task text, small): a body holding a NUL character is
  exit 2 `usage`. It can't be passed as an argument, and without the check the
  command would end in a traceback.
- Decided (beyond item 4, one line): design §4's command table said `comment`
  was planned; it now lists `comment` with the other tracker actions.
- Decided: the tests assert "no call" with `no_host_call`, which fails if
  `hostcli._exec` runs, plus an empty FakeGitHub call log. A count of
  subprocesses can't be used: loading the config runs two local `git`
  commands for every command, refused or not.

- Open: `--key` values starting with `-` (allowed by the pattern) need the
  `--key=-x` form; argparse reads `--key -x` as a missing value (exit 2, its
  own message, not JSON). Same as every other option in the CLI.
- Open: the marker lookup matches a comment by any author, as R1 says. Anyone
  who can comment on the issue can plant a marker and have their comment
  overwritten by the next keyed call; nothing of theirs is read back into
  YANF. Named in the PRD's "Abuse" line; for the reviewer to confirm.
- Open: `check_body` refuses a body that only mentions a pattern in prose
  (for example `` `?token=abc` `` in a code span). That is the epic ADR's
  stated consequence; the pass rewrites the line.
- Open: the design's §9.2 allowlist line already names
  `Bash(yanf tracker comment *)`; no permission or hook file was changed here.
