---
name: pm-hardening
title: "Harden public tracker writes: own-comment markers, wider secret check, body-file limit, digest summary"
status: approved
created: 2026-12-08T07:59:37Z
updated: 2026-12-08T12:33:53Z
approved_by: gmcnaught
approved_at: 2026-12-08T12:33:53Z
intake: I-036
approved_via: chat
approved_quote: Approve prd/pm-hardenin
---

# PRD: Harden public tracker writes: own-comment markers, wider secret check, body-file limit, digest summary

## Summary

Second slice of M4, for the owner of a YANF project that writes to a public
GitHub repository. Since prd/pm-digest, `yanf tracker comment` and
`yanf report post` post agent-written text to gmcnaught/YANF. Verify and the
owner's check on that PRD left four weaknesses (I-035, I-036, I-037). This
PRD closes them in the engine and the `pm-pass` skill: a comment marker
matches only the posting account's own comments, the secret check covers
more key formats, `--body-file` reads only from standard input or the temp
directory, and the digest script supplies one line per moved artifact. Why
now: the repository takes these writes today, and the unattended schedule
(next slice) should not be built on them as they are.

## Problem

- **Markers match any author (I-036).** `_upsert_marked`
  (`plugins/yanf/lib/yanf/trackers/github.py`) edits the first comment whose
  first line is the marker, whoever wrote it. gmcnaught/YANF is public:
  anyone can comment `<!-- yanf-digest:2026-12-09 -->` on issue #23. That
  day's post then fails (`gh-failed`: the account can't edit it) or, with an
  admin login, replaces the stranger's comment. Evidence: T-052 and T-053
  verify reports. prd/pm-digest's own Failure Behavior says text written by
  others is never read.
- **The secret check covers two providers (I-035).** `hostcli._STRICT`
  refuses GitHub and GitLab tokens, URL userinfo and four query parameters.
  An Anthropic or OpenAI key, an AWS access key id, a Slack token, a Google
  API key, a PEM private key, `?api_key=` and a quoted header value
  (`"Authorization": "Bearer x"`) are posted unchanged. Evidence: T-052
  verify report, finding 2; harness review of T-056.
- **Size is checked before redaction (I-035).** Redaction lengthens text
  (`[redacted]`), so a body under the limit can pass and then fail at
  GitHub as `gh-failed`. Evidence: T-052 verify report, finding 1 (a
  59,999-character body sent as 93,749).
- **`--body-file` reads any path (I-035).** `cli._read_body` opens whatever
  it is given. An agent that is misdirected can post `.env` or a private key
  file; the skill forbids it in words only. Evidence: harness review of
  T-056.
- **The digest is too long to read (I-037).** The first pass on this repo
  posted 100 MOVED lines, one per status change. A second pass told to
  write one line per artifact posted 38. The skill doesn't say to collapse,
  doesn't name `verify-*.md`, has no rule for a task that is both stale and
  failing verify, and its `allowed-tools` pre-approves the public-write
  commands for the main conversation, which the skill tells not to run them.
  Evidence: issue #23's first comment; the trial and T-056 verify report.

## Users

- **The project owner.** Reads the digest and comments on GitHub. Nothing
  changes in how a pass is started.
- **The agent running a pass (`yanf-sdlc:pm-pass`).** Same five commands.
  It can no longer hand `--body-file` a path outside the temp directory.
- **Anyone who can comment on the repository's issues.** Their comments are
  never edited by YANF and never stop YANF from posting, whatever markers
  they contain.
- **A person running the commands by hand.** Pipes the body on standard
  input or writes it in the temp directory first.

## Requirements

**R1. A marker matches only the posting account's comments.** On `github`,
`yanf tracker comment --key` and `yanf report post` look up the account `gh`
is authenticated as (one `gh api user` call per command, with `--hostname`
as `_api` builds it) and treat a comment as theirs only when its author's
`user.id` equals that account's `id` (the id survives a rename; the login
does not). The lookup runs first, before any write, so `report post` never
creates the digest issue and then fails. A token that can't read `/user`
(a GitHub App installation token such as Actions' `GITHUB_TOKEN`) is
unsupported: exit 1 `gh-failed`, nothing posted. A
comment by anyone else that carries the marker is ignored: never edited,
never a reason to fail. The result's `warnings` gains one line with the
count of such comments, without their text or authors. If the account can't
be read, the command exits 1 (`auth`, `unreachable` or `gh-failed`) and
posts nothing. The 500-comment limit is unchanged.

**R2. More credential formats are refused.** `hostcli` gains patterns, used
by both `check_body` (refuse, `secret-in-body`) and `redact` (replace with
`[redacted]` in host output):
- Anthropic keys: `sk-ant-`, then at least 20 of `[A-Za-z0-9_-]`.
- OpenAI keys: `sk-` (optionally `sk-proj-`), then at least 32 of
  `[A-Za-z0-9_-]` including a digit. Neither `sk-` form matches when
  preceded by `[A-Za-z0-9_/-]`, so branch and file names such as
  `yanf/sk-rotate-anthropic-key-handling/T-061` pass.
- AWS access key ids: `AKIA` or `ASIA`, then exactly 16 of `[A-Z0-9]`, not
  inside a longer word.
- Slack tokens: `xoxb-`, `xoxp-`, `xoxa-`, `xoxr-`, `xoxs-`, then at least
  10 of `[A-Za-z0-9-]`.
- Google API keys: `AIza`, then exactly 35 of `[A-Za-z0-9_-]`.
- PEM private keys: a line `-----BEGIN … PRIVATE KEY-----` (any label).
- Query parameters, added to the existing four: `api_key`, `apikey`,
  `secret`, `client_secret`, with a value of at least 8 characters.
- For every query parameter, old and new, the value matched is
  `[A-Za-z0-9._~%+-]+` only. Today's `[^&\s#]+` runs through quotes, so
  redacting compact JSON from the host can swallow the next comment in a
  list: a stranger's `?token=x` comment would hide YANF's own comment that
  follows it.
A quoted header value (`"Authorization": "Bearer x"`, single or double
quotes) is handled like the unquoted one: sent redacted with a warning.
Error text names line numbers only, as now.

**R3. Size is checked on the text that will be sent.** `outgoing_body`
applies the 60,000-character and 120,000-byte limits after redaction as
well as before, so a body that grows past them is `body-too-long` and
nothing is sent.

**R4. `--body-file` is standard input or a file in the temp directory.**
For `yanf tracker comment` and `yanf report post`, the path must be `-`,
or a regular file whose resolved path (symlinks followed) lies inside the
resolved system temp directory (`tempfile.gettempdir()`) or the resolved
`/tmp`, and not inside the resolved project root (a project that itself
lives in the temp directory, as test projects do, is still off limits).
`TMPDIR` is read as set; a person who points it at a sensitive directory
defeats the limit, an accepted residual. Anything else exits 2 with `usage`, before the file is opened, and
the message does not echo the path. The limit applies on both trackers.

**R5. The digest script supplies one line per moved artifact.**
`yanf report digest --json` gains `moved_summary`: one entry per artifact
in `moved`, as `{ref, title, from, to, moves}`, where `from` is the status
before its first move in the window, `to` its status after the last, and
`moves` the count; each entry carries `last_at`; ordered by `last_at`.
`from` may equal `to` (moved and came back); the text line then reads
`<ref> <title>: back to <to> (<moves> moves)`. `moved` is unchanged. The
text rendering's MOVED section prints `moved_summary`.

**R6. The `pm-pass` skill and charter.**
- MOVED is written from `moved_summary`, one line per artifact.
- Verify reports are named: `updates/<ref>/verify.md` and `verify-<n>.md`.
- A task that is both stale and failing verify gets one comment and one AT
  RISK line, which states both.
- The skill's `allowed-tools` line is removed.
- The body-file rule states R4's limit as enforced, not as an instruction.
- The pass never quotes a credential pattern or a placeholder for one
  (`xoxb-your-token-here`, a PEM header); it names the format in words, or
  its own post is refused.

**R7. Documentation.** `docs/cli.md` for R1, R4 and R5; `docs/design.md`
§7 (markers match the posting account; the patterns refused) and §9.1
(the body-file limit is enforced by the engine; the pass's command limits
are still instructions).

## Acceptance Criteria

- [ ] With the fake host answering account id 7, a marker comment whose
      author id is 7 is edited (`action: updated`); the same marker on a
      comment by author id 9 only gives `action: created`, no edit call is
      made, and `warnings` has one line counting 1 ignored comment.
- [ ] A comment by id 7 whose login differs from the account's current
      login (a rename) is still edited.
- [ ] The same cases hold for `yanf report post`'s date marker.
- [ ] When the account call fails with an auth error, both commands exit 1
      with `auth` and make no other call; `report post` with no digest
      issue creates none.
- [ ] An account reply without an id exits 1 `gh-failed` with no comment
      call.
- [ ] With a comment by id 9 containing `?secret=abcdefgh` listed before
      id 7's marker comment, the post gives `action: updated`.
- [ ] `--body-file` naming a missing file or a directory exits 2 with no
      host call.
- [ ] Each new format in R2, in a body given to `yanf tracker comment` and
      to `yanf report post`, exits 1 with `secret-in-body`, makes no host
      call, and the output and audit log do not contain the value (one
      test row per format: `sk-ant-…`, `sk-…`, `sk-proj-…`, `AKIA…`,
      `ASIA…`, each `xox?-`, `AIza…`, a PEM header, each new query
      parameter).
- [ ] These are sent unchanged, with no warning: the words `task-sk-01`,
      `AKIAH` (too short), `risk-averse`, a pull request URL, the sentence
      "the secret is to split the task", `?secretary=1`,
      `yanf/sk-rotate-anthropic-key-handling/T-061`,
      `tests/sk-proj-fixture-generator-helper.py`,
      `sk-learn-pipeline-refactor-notes`.
- [ ] `"Authorization": "Bearer abc123"` in a body is sent as redacted
      text with a warning naming its line.
- [ ] `hostcli.redact` replaces each new format with `[redacted]` (one
      test row per format).
- [ ] A body under both limits that exceeds one after redaction exits 1
      with `body-too-long` and makes no host call.
- [ ] `--body-file` given a file under the project root (including a
      project that lives in the temp directory), `~`, `/etc`, or a
      symlink in the temp directory that points outside it, exits 2 with
      `usage` on both commands and both trackers; the output does not
      contain the path; no host call is made.
- [ ] `--body-file -` and a regular file in the temp directory work as
      before.
- [ ] `yanf report digest --json` returns `moved_summary`; an artifact
      moved three times in the window appears once with its first `from`,
      last `to` and `moves: 3`; `moved` still has three rows.
- [ ] Without `--json`, MOVED prints one line per artifact.
- [ ] The existing tests of T-052, T-053 and T-054 pass, changed only
      where they asserted behaviour this PRD reverses (marker matching by
      any author; body files outside the temp directory) or asserted exact
      host-call lists, which gain the account call.
- [ ] The skill and charter contain each item of R6 and no `allowed-tools`
      line (checked by the reviewer); `claude plugin validate` passes.
- [ ] `docs/cli.md` and `docs/design.md` say what R7 lists (checked by the
      reviewer).
- [ ] `yanf check` passes within its 120-second budget, with no new
      subprocess allowance entry.
- [ ] Owner's check on gmcnaught/YANF: `yanf report post` for today's date
      still edits the day's existing comment on issue #23 (`action:
      updated`, one comment for the day). If the owner has a second
      account: a comment carrying another date's digest marker, posted on
      #23 from that account (not the one `gh` uses), is left unchanged by a
      post for that date, which adds its own comment and reports the
      warning. Without a second account that half rests on the unit tests.

## Failure Behavior

- **Login lookup fails (auth, network, rate limit):** exit 1 through
  `hostcli`'s handling; nothing is posted or edited.
- **The login reply has no login:** exit 1 `gh-failed`; nothing is posted.
- **A stranger floods an issue with marker comments:** they are ignored;
  past 500 comments on the issue the command exits 1 `too-many-comments`
  as today. That limit is a known way to stop posting on one issue; it is
  out of scope here and named in Out of Scope.
- **A new pattern matches ordinary text:** the command refuses and names
  the line; the person or the pass rewrites it (the pass's retry-once
  rule is unchanged). The must-pass phrases in the criteria guard the
  likely cases.
- **Body file outside the temp directory, missing, a directory, or a
  symlink out of it:** exit 2, nothing read or sent.
- **Body grows past the limit on redaction:** `body-too-long`, nothing
  sent.
- **Audit log unreadable in places:** `moved_summary` is built from the
  rows `moved` has, with the existing warning.

## Verification Plan

- Unit tests in-process against the fake `gh` (`tests/fake_github.py`),
  which gains an answer for `gh api user` and an author on each comment.
- Table tests for the R2 patterns on both `check_body` and `redact`,
  including the must-pass phrases.
- Path tests for R4 using real temp files and a symlink, on both commands
  and both trackers, asserting no host call.
- Digest tests on a `ProjectTest` project for `moved_summary`.
- `hostcli.py` and the pm-pass charter fall under this project's
  high-impact rules: those tasks need the owner's plan approval and the
  `harness-engineer` in verify.
- The owner's check (last criterion), run at the owner's request.
- A stranger is kept out by R1: no comment of theirs is read as YANF's,
  edited, or able to block a post short of the 500-comment limit.

## Out of Scope

- Hook enforcement of what the pass agent may run (the scheduled-session
  allowlist; next slice).
- The 500-comment limit as a way to block one issue.
- Neutralising `@mentions` in the engine (the skill's backtick rule stays).
- Checking the digest issue's author or protecting its label.
- Retrying a failed pin; more than 100 open digest issues; archived epics
  in the digest; the low findings on the test double.
- `tracker pull`, proposals, the schedule, `pm commit`, the watch stage.
- Entropy-based or generic "looks like a secret" detection.
- Formats still not matched: env-style `NAME=value` lines outside a URL
  (the `.env` case, which R4 addresses by path), `x-api-key:` headers, AWS
  secret access keys, Stripe, npm, Google OAuth and JWT formats.
- GitHub App installation tokens (they can't read `/user`).

## Open Questions

None.
