---
name: pm-digest
title: "PM loop, first slice: tracker comments and a daily digest on GitHub Issues"
prd: pm-digest
status: open
created: 2026-12-08T02:34:08Z
updated: 2026-12-08T02:34:08Z
tracker_ref:
---

# Epic: PM loop, first slice: tracker comments and a daily digest on GitHub Issues

## Overview
Delivers prd/pm-digest (R1 to R9), the first slice of M4 (design §9.1):
three commands, one skill, and YANF's own project switched to GitHub Issues.

- **T-051** (R5, fake host): `FakeGitHub` moves to `tests/fake_github.py`
  and learns comments, comment edits, the digest issue and pins. Tests only;
  the feedback loop the next two tasks need.
- **T-052** (R1, R2, R5): `yanf tracker comment`, and the outgoing-body
  guard (size limit and secret check) that every body passes before any
  network call. Stacked on T-051.
- **T-053** (R4, R5): `yanf report post`. Stacked on T-052 (reuses its
  guard and its marker lookup).
- **T-054** (R3, R5): `yanf report digest`. Independent; no network.
- **T-055** (R6): `yanf tracker sync` creates no issue for work already
  `done`. Independent.
- **T-056** (R7, R9 for design §9.1 and §12): the `yanf-sdlc:pm-pass` skill,
  built by `skill-author`, after the commands it calls are in review.
- **T-057** (R8): `yanf.toml` switches to `tracker = "github"`. Last; high
  risk by the project's impact rules; closed by the owner's check.

**Docs (R9) ride with the behaviour:** each command task adds its
`docs/cli.md` entry; T-052 updates design §7 for `comment`, T-055 records R6
in design §7 and the cli.md sync bullet, T-056 updates §9.1 and the §12 note.
No separate docs task.

**One chain, the rest parallel.** Only T-051 → T-052 → T-053 is stacked,
because each needs the previous one's code. T-054 and T-055 build alongside
it. Shared files (`cli.py`, `components.py`, `report.py`, `github.py`,
`test_tracker_github.py`, `docs/*`) are declared as conflicts, so those
tasks are not built at the same time.

## Approach
**Reuse.** GitHub calls go through `GitHubTracker._gh` / `hostcli.run`
(retries, `auth`, `unreachable`, redaction). Remotes and `--hostname` come
from `GitHubTracker.remote()` and the pattern in `_link`. Secret patterns
are hostcli's (`_TOKEN`, `_URL_USERINFO`, `_QUERY_TOKEN`, `_AUTH_HEADER`,
`_BARE_USERINFO`); `redact()` itself is not changed. `needs_you` is
`inbox.items(repo)`; stale days are `Config.stale_days`; ages use
`util.age_days`.

**Module boundaries.**
- `hostcli.check_body(text) -> (text, warn_lines)` (T-052): refuses with
  YanfFail `secret-in-body` (line numbers only) on the strict patterns
  (token prefixes, URL userinfo, token query parameter); replaces the loose
  ones (authorization-header value, bare `user:secret@host`) with
  `[redacted]` and returns the line numbers to warn about.
  `trackers/common.outgoing_body(text)` (T-052) trims, refuses empty (exit
  2, `usage`), refuses over 60,000 characters or over `BODY_MAX_BYTES`
  bytes (exit 1, `body-too-long`), then calls `check_body`. Both commands
  call `outgoing_body` before any host call.
- Tracker adapter interface (`trackers/base.py`): `comment(art, body_md,
  key=None) -> dict` (T-052) and `post_digest(date, body_md) -> dict`
  (T-053), implemented by `github` and `markdown`. Command code stays in
  `cli.py` (`tracker comment`) and `report.py` (`report digest`,
  `report post`).
- **The `report` command skeleton**, written the same way by whichever of
  T-053 and T-054 lands first, so the second merge is trivial:
  `plugins/yanf/lib/yanf/report.py` holds `digest(repo, since)` and
  `post(repo, body, date)`, each returning a `Result`; `cli.cmd_report`
  dispatches on `args.action`; the `report` parser takes `action` in
  `["digest", "post"]` (an action whose task hasn't landed exits 2,
  `not-implemented`), `--since`, `--body-file`, `--date`; `report` is added
  to `cli.COMMANDS` and `components.KNOWN_SCRIPTS` and removed from
  `components.PLANNED_SCRIPTS`.

**GitHub call shapes** (T-051's fake and T-052/T-053's code agree on these;
`<api>` is `repos/<owner>/<name>`, plus `--hostname <host>` off github.com):
- list comments: `gh api <api>/issues/<n>/comments?per_page=100&page=<k>`,
  pages 1, 2, … until a page has fewer than 100; more than 500 comments in
  total is `too-many-comments`, and nothing is written.
- add: `gh api <api>/issues/<n>/comments --method POST -f body=<text>`.
- edit: `gh api <api>/issues/comments/<id> --method PATCH -f body=<text>`.
  Bodies use `-f` (raw), never `-F`: `-F` reads a file when the value
  starts with `@`.
- digest issue: `gh issue list --repo <repo> --label yanf-digest --state
  open --json number --limit 100`; `gh issue create … --title "YANF digest"
  --label yanf-digest`; `gh issue pin <n> --repo <repo>`.
- A comment-list reply containing `HTTP 404` is `not-found` with the issue
  number; no issue is created in its place.

**Markers.** `<!-- yanf-note:<key> -->` (R1) and
`<!-- yanf-digest:<YYYY-MM-DD> -->` (R4), as the comment's first line; a
comment "carries" the marker when its first line, stripped, equals it.

**ADR: the size and secret check lives in hostcli and runs before the first
call.**
*Context:* agent-written text goes to a public issue; `redact()` is built
for output, where over-matching is harmless, and its two loose patterns
match ordinary prose (`reviewer:principal-reviewer@yanf-sdlc`).
*Decision:* split the existing patterns into refuse (strict) and redact
with a warning (loose), in one hostcli function called by both commands
before any `gh` call; error text names line numbers, never the match.
*Alternatives considered:* run `redact()` on every body (silently mangles
prose and hides real tokens from the author); a new pattern set in the
tracker (two lists drift apart).
*Consequences:* one place to extend; a body mentioning `https://u:p@host`
in prose is refused and the pass must rewrite it (R7's one retry).

**ADR: the R6 change is one set membership.** `done` joins
`github.NOT_CREATED`. Matching by `tracker_ref` or `yanf-ref:<ref>` label
still runs first, so a done artifact that has an issue is still closed, and
the epic task list only ever lists tasks that have issues.

## Contracts
These must keep passing unchanged; an implementer may not edit them:
- `tests/test_tracker_github.py`, every test, except
  `CreateTest.test_done_task_without_issue_is_created_then_closed`, which
  T-055 replaces with the R6 behaviour (the only contract change in the
  epic, rated medium impact).
- `tests/test_hostcli.py`: `redact()` and `run()` behave as today.
- `log.read` returns what it returns today (the tolerant reader is new).
- `yanf inbox --json` output is unchanged; the digest reuses it.
- The `cli.COMMANDS` == `components.KNOWN_SCRIPTS` tests in
  `tests/test_check_inbox_readiness.py` and `tests/test_forge_drivers.py`.
- `tests/test_subprocess_guard.py`: `FROZEN_ALLOWANCE` and
  `helpers.SUBPROCESS_ALLOWANCE` gain no entry. New tests run the engine
  in-process (`ProjectTest.y` / `ok`), reach `gh` only through the
  FakeGitHub doubles, and each stays under `SUBPROCESS_LIMIT` (100).
- `yanf check` within its 120-second budget (about 95 s today; this epic's
  new tests should add a few seconds at most).
- `tracker = "jira"` keeps exiting 2 with `not-implemented` for every
  tracker and report command that loads a tracker.
