---
name: pm-hardening
title: "Harden public tracker writes: own-comment markers, wider secret check, body-file limit, digest summary"
prd: pm-hardening
status: in-progress
created: 2026-12-08T12:37:42Z
updated: 2026-12-08T12:53:19Z
tracker_ref:
---

# Epic: Harden public tracker writes: own-comment markers, wider secret check, body-file limit, digest summary

## Overview
Delivers prd/pm-hardening (R1 to R7), the second slice of M4: four fixes to
the public tracker writes added by epic/pm-digest, and the `pm-pass` skill
brought in line with them. No new command.

- **T-058** (R1): a marker comment counts only when its author's `user.id`
  is the id of the account `gh` is authenticated as (`gh api user`, the
  first call). The comment list and the account reply are parsed from
  unredacted output through a new `hostcli` helper that redacts only error
  text, so no one else's comment can break the parse. The fake GitHub
  learns the account call and comment authors' ids.
- **T-059** (R2, R3): `hostcli` refuses and redacts more credential formats,
  query-parameter values stop at quotes, quoted header values are redacted,
  and `outgoing_body` measures the size again after redaction.
- **T-060** (R4): `--body-file` is `-` or a regular file in the temp
  directory and outside the project, checked before it is opened and
  opened by its resolved path with `O_NOFOLLOW`.
- **T-061** (R5): `yanf report digest` gains `moved_summary`; the text
  MOVED section prints it.
- **T-062** (R6, R7 §9.1): the `pm-pass` skill and charter, built by
  `skill-author`, last.

**Docs (R7) ride with the behaviour:** T-058 writes `docs/cli.md` for R1
and design §7's marker sentence; T-059 writes design §7's list of refused
formats; T-060 writes `docs/cli.md` for R4; T-061 writes `docs/cli.md` for
R5; T-062 writes design §9.1. No separate docs task.

**Order.** `conflicts_with` only keeps two tasks from being in progress or
in verify together; it doesn't order merges. So shared files are ordered
with dependencies instead:
- T-058 and T-061 start from `main`.
- T-059 depends on T-058 (`hostcli.py`, `tests/test_hostcli.py`, the
  one-line `github` cell in design §7).
- T-060 depends on T-058 (`cli.py`, `test_tracker_comment.py`,
  `test_report_post.py`, the same `docs/cli.md` sections).
- T-059 and T-060 share no file and build in parallel.
- T-062 depends on T-058, T-059, T-060 and T-061, so it merges last: its
  §9.1 text describes T-058's behaviour, its `check_body` run needs T-059's
  patterns, it states T-060's rule as enforced and reads T-061's
  `moved_summary`.
- T-061 touches only the digest's files and the digest section of
  `docs/cli.md`.

**Deviation from the PRD, accepted by approving T-059's plan:** R2's
query-parameter value set `[A-Za-z0-9._~%+-]+` leaves value tails visible
(`?token=AbC/dEf+gH==`, `?password=p@ss!w0rd`). T-059 uses
`[^&\s#"'\\<>]+`, which still stops at quotes (R2's reason) and covers the
rest of the value.

## Acceptance Criteria
The engine closes an epic when all its tasks are done (`lifecycle._epic_rollup`);
it does not read this section. The owner ticks this item, and it is listed
here so the epic is not reported finished without it.
- [ ] **Owner's check (PRD's last criterion), after T-058 merges, run by
      the owner on gmcnaught/YANF:** `yanf report post` for today's date
      still edits the day's existing comment on issue #23 (`action:
      updated`, one comment for the day). If the owner has a second
      account: a comment carrying another date's digest marker, posted on
      #23 from that account, is left unchanged by a post for that date,
      which adds its own comment and reports the warning. Without a second
      account that half rests on T-058's unit tests. No agent in this epic
      runs it.

## Notes for the next slice (out of scope here)
- Other skills (`build`, `verify`, `open-pr`, `plan-epic`, `intake`,
  `write-prd`, `yanf:init`, `yanf:run`) pre-approve `Bash(yanf *)`, so the
  main conversation can still run `yanf tracker comment` and `yanf report
  post` without asking. Removing `pm-pass`'s `allowed-tools` (T-062) does
  not change that. The scheduled-session allowlist (next slice) should.

## Approach
**Reuse.** GitHub calls go through `GitHubTracker._gh` / `hostcli.run`
(retries; `auth`, `unreachable`, `rate-limited`; redaction) and `_api(remote)`
for `--hostname`. The marker lookup stays in `_upsert_marked` and
`_comments` (paging, 500-comment limit). Patterns stay in `hostcli`, shared
by `redact` and `check_body`. Body reading stays in `cli._read_body`. The
digest's `moved_summary` is built from the `moved` rows `digest()` already
collects.

**Module boundaries.**
- `GitHubTracker._account_id(remote) -> int` (T-058): one
  `gh api user [--hostname <host>]` call; a non-zero exit that `hostcli`
  doesn't map (403 for an installation token) is `gh-failed`; a reply
  without an integer `id` is `gh-failed`. `_upsert_marked(remote, number,
  marker, body, account_id)` returns `(action, url, ignored)`, where
  `ignored` counts marker comments by other authors. `comment(art, body,
  key)` and `post_digest(date, body)` call `_account_id` before any other
  `gh` call, and return a `warnings` list (empty when nothing was ignored).
  `comment` without `key` makes no account call. Every marker comment by
  another account is counted, including those after the one edited.
- `hostcli` parse helper (T-058; a guardrail change, for the owner's plan
  approval and the `harness-engineer`): built on `_run_raw`, same retries
  and error mapping as `run`, returns raw stdout and redacted stderr. Only
  `_comments` and `_account_id` use it. Comment bodies from that parse
  never reach a Result, an error, the log or stderr; a URL taken from it is
  passed through `redact`.
- `hostcli` patterns (T-059): new compiled patterns join `_STRICT`
  (refuse) and `redact`; `_QUERY_TOKEN`'s value becomes `[^&\s#"'\\<>]+`;
  PEM redaction spans BEGIN to END only over base64, whitespace and
  backslash; `_AUTH_HEADER` accepts a quoted header name and value and
  stays loose (redact and warn). `check_body` keeps its signature.
  `common.outgoing_body` keeps its signature and adds the size check on the
  redacted text.
- `cli._read_body(path, config)` (T-060): location check on the resolved
  path, then `os.open(resolved, O_RDONLY | O_NOFOLLOW | O_NONBLOCK)` and
  `fstat` (regular file), then read from that descriptor; both `tracker
  comment` and `report post` pass `repo.config` (project root and
  `work_dir`). Exit 2 `usage`, path never shown.
- `report.digest` (T-061): adds `moved_summary`; `moved` is untouched.

**Tests.** T-059's and T-060's new posting tests give the body on standard
input (`--body-file -`) or in a temp file outside the project, and assert
on posted bodies and "no host call" rather than exact `gh` call lists.
T-058's fake answers `gh api user` by default in `GitHubTest.setUp` and
gives comments added through the double the account's id.

**ADR: a marker comment is ours when its author id equals the
authenticated account's id.**
*Context:* gmcnaught/YANF is public; anyone can comment a marker line, and
today `_upsert_marked` edits the first comment carrying it. prd/pm-digest
says text written by others is never read.
*Decision:* one `gh api user` call before any write; compare each marker
comment's `user.id` with that id; ignore (and count) the rest. Parse the
comment list and the account reply from unredacted output (redaction of
another person's text, e.g. `Authorization: Digest x` or `?token=x"`, can
otherwise make the JSON invalid and stop the post); only error text is
redacted, and nothing from the parsed bodies is ever shown or logged.
*Alternatives considered:* compare `user.login` (breaks on a rename);
`author_association` OWNER/MEMBER (collaborators are still other people);
a signed marker (needs a stored secret); skip the lookup and fail on a 403
edit (a stranger then blocks the post).
*Consequences:* one more call per keyed comment and post; installation
tokens (Actions' `GITHUB_TOKEN`) can't read `/user` and are unsupported
(`gh-failed`, nothing posted); a stranger's comment, marker or not, never
blocks a post short of the 500-comment limit; `hostcli` gains a second,
unredacted read path, which the harness engineer reviews.

**ADR: the body file is opened by its resolved path.** *Decision:* check
the resolved path's location, open that path with `O_NOFOLLOW |
O_NONBLOCK`, `fstat` the descriptor, read from it. *Alternative
considered:* check, then open the original path (a symlink swapped in
between is followed). *Consequence:* no window in which the checked file
and the read file differ.

**ADR: the body-file limit is a location rule, not a content rule.**
*Context:* `_read_body` opens any path; a misdirected agent could post
`.env` or a key file, and R2 deliberately doesn't match env-style lines.
*Decision:* allow only `-` or a regular file whose resolved path is inside
the resolved `tempfile.gettempdir()` or resolved `/tmp`, and outside the
resolved project root; check before opening.
*Alternatives considered:* a denylist of names (`.env`, `*.pem`; endless);
refusing everything but standard input (breaks the pass's hook fallback,
which writes under `/tmp/yanf-pm-pass/`).
*Consequences:* people running by hand pipe or write to the temp
directory; a `TMPDIR` pointed at a sensitive directory defeats it (accepted
residual, R4).

## Contracts
These must keep passing; an implementer may not edit them except as listed:
- `tests/test_hostcli.py`: every existing test unchanged (`redact()` and
  `run()` keep today's results for today's inputs). T-058 adds tests for
  the parse helper; T-059 adds rows. Neither edits an existing test.
- `tests/test_outgoing_body.py`: every existing test unchanged; T-059 adds.
- `tests/test_tracker_github.py`: every test unchanged.
- `tests/test_tracker_comment.py`, `tests/test_report_post.py`,
  `tests/test_fake_github.py`: changed only where the PRD reverses
  behaviour: (a) T-058 replaces
  `test_another_authors_comment_carrying_the_marker_is_the_one_edited` with
  the R1 behaviour, adds the account call to exact call-list assertions and
  served-comment shapes, and gives the account's id to served comments
  that stand for YANF's own (e.g. the "first of several markers is edited"
  cases), so they keep asserting what they assert today; (b) T-060 moves
  body files from the project root to a temp directory outside it and
  drops the `(self.tmp / "digest.md").unlink()` line in
  `test_report_post.py` (T-060 lists each change). Nothing else in them
  changes.
- `tests/test_report_digest.py`: changed only by T-061, deliberately: the
  exact key set `KEYS` gains `moved_summary`, and MOVED text lines now
  print the summary.
  `moved` keeps its rows and keys.
- The `cli.COMMANDS` == `components.KNOWN_SCRIPTS` tests (no command is
  added or removed).
- `tests/test_subprocess_guard.py`: `FROZEN_ALLOWANCE` and
  `helpers.SUBPROCESS_ALLOWANCE` gain no entry; new tests run in-process
  (`ProjectTest.y` / `ok`), reach `gh` only through the FakeGitHub double,
  and each stays under `SUBPROCESS_LIMIT` (100).
- `yanf check` within its 120-second budget (about 95 s today). The whole
  epic should add a few seconds at most: table rows use `subTest`, split so
  no method nears the subprocess limit, refused rows run with no host
  call, and must-pass phrases share one post per command.
- `tracker = "jira"` keeps exiting 2 with `not-implemented` for every
  tracker and report command that loads a tracker.
- The `--json` envelope `{ok, data, errors, next}` and exit codes 0/1/2.
