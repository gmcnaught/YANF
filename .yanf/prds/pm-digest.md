---
name: pm-digest
title: "PM loop, first slice: tracker comments and a daily digest on GitHub Issues"
status: approved
created: 2026-12-08T01:39:48Z
updated: 2026-12-08T02:31:37Z
approved_by: gmcnaught
approved_at: 2026-12-08T02:31:37Z
intake: I-002
approved_via: chat
approved_quote: approve prd/pm-digest
---

# PRD: PM loop, first slice: tracker comments and a daily digest on GitHub Issues

## Summary

First slice of milestone M4 (design §9.1), for the owner of a YANF project
whose tracker is GitHub Issues. It adds three commands (`yanf tracker
comment`, `yanf report digest`, `yanf report post`) and one skill
(`yanf-sdlc:pm-pass`) that a person starts by hand. The pass syncs the
tracker, computes the project's state, comments on stuck tasks and posts one
digest per day on a pinned "YANF digest" issue. YANF's own repository switches
to `tracker = "github"` so the pass runs on real work. Why now: M1 to M3 are
done, and nothing in YANF yet reports project state to a person who isn't at
the terminal. The process is taken from ccpm (issue progress comments,
`standup.sh`), moved from prose a model follows into commands.

## Problem

- The owner learns project state only by running `yanf status` and
  `yanf inbox` in a terminal. Evidence: design §9.1 has been design only
  since M0; `components.PLANNED_SCRIPTS` lists `report`, `proposal`, `pm` and
  `watch` as "arrives in M4"; I-002.
- The GitHub tracker can't comment. `GitHubTracker.comment` returns `None`
  (`plugins/yanf/lib/yanf/trackers/github.py`), and no command reaches it.
  An issue shows a status label and nothing about why a task is stuck.
- YANF's own project runs `tracker = "markdown"`, so the GitHub tracker built
  in M3 has been exercised only on the scratch repository and the `tests/e2e`
  fixture.
- ccpm covers progress comments and a standup report, but as instructions a
  model follows while running `gh` itself, with no tests and no result
  contract (owner's question in chat, 2026-12-07: "The ccpm project has all
  of the process of tracking issues in github issues - can we use that?").

## Users

- **The project owner.** Reads the digest on GitHub, on any device. Starts
  the pass with `/yanf-sdlc:pm-pass`. Nothing in this slice runs unattended.
- **The agent in the product-manager role, during the pass.** May run
  `yanf tracker sync`, `yanf report digest`, `yanf tracker comment` and
  `yanf report post`, and read files. It must not change any artifact's
  status, approve anything, triage or close intake, edit files under
  `.yanf/`, or write to GitHub except through those commands.
- **Anyone who can see the repository's issues.** They can read every
  comment and digest. gmcnaught/YANF is public, so its digests are public.
  They can't change YANF state: nothing is read back from the tracker in
  this slice.

## Requirements

**R1. `yanf tracker comment <ref> --body-file <path> [--key <key>]`.**
`<ref>` is an epic or task. `--body-file -` reads standard input.
- `github`: posts the body as a comment on the artifact's issue
  (`tracker_ref`). With `--key`, the comment's first line is the hidden
  marker `<!-- yanf-note:<key> -->`; if a comment by any author on that issue
  already carries that marker, that comment is edited and no new one is
  added. `<key>` matches `[A-Za-z0-9._-]{1,64}`. Without `--key` every call
  adds a comment.
- `markdown`: appends to the artifact's `updates/<ref>/log.md`, as
  `MarkdownTracker.comment` does today; `--key` is accepted and ignored.
- Result data: `ref`, `tracker`, `tracker_ref`, `action` (`created`,
  `updated` or `appended`), `url` (GitHub only).
- A body is at most 60,000 characters after trimming; longer is refused.

**R2. No credentials leave in a body.** Before any network call, R1 and R4
check the body with `hostcli`'s patterns.
- A token (`ghp_…`, `glpat-…` and the other `TOKEN_PREFIXES`), a URL with
  userinfo (`https://user:pw@host`) or a token query parameter
  (`?token=…`): the command exits 1 with `secret-in-body`, names the line
  numbers and never the matched text, and sends nothing.
- The two looser patterns (an authorization-header value, a bare
  `user:secret@host`) match ordinary prose such as
  `reviewer:principal-reviewer@yanf-sdlc`, so they don't refuse: the body is
  sent with those matches replaced by `[redacted]`, and the result carries a
  warning naming the lines.

**R3. `yanf report digest [--since <when>] --json`.** Computes facts from
the local files and the audit log; no model, no network call, no file
written. `<when>` is an ISO time or `<N>d` / `<N>h`; default `1d`. Data:
- `as_of`, `since` (ISO, UTC), and `log_last_event_at`.
- `needs_you`: the items `yanf inbox --json` returns, unchanged.
- `moved`: status changes since `since` from `.yanf/log.jsonl`, as
  `{ref, title, from, to, at}`, oldest first; an artifact that moved several
  times appears once per move. It covers `advance` events (`from` is the
  log's `frm`) and `gate-approve` events (as `to: approved`). `title` comes
  from the artifact's current file, `null` if the file is gone.
- The digest covers the log as checked out: events not yet committed exist
  only in the checkout that made them, so the pass runs there. The log is
  read with a reader that skips unreadable lines; `log.read` is unchanged.
- `unblocked`: open tasks whose dependencies are all `done`, where at least
  one became `done` since `since`.
- `stale`: in-progress tasks not updated for `[pm] stale_days` days
  (default 3), with `age_days`.
- `epics`: for each epic not `done` before `since`: `ref`, `status`,
  `done`, `total`, `percent`, and `done_since` (task refs that became `done`
  since `since`).
- `intake_new`: intake items with status `new`, as `{ref, title, kind,
  age_days}`.
- `main_health`: `{"source": "not-implemented"}` until the watch stage
  exists.

Without `--json` it renders the same facts as text under the headings NEEDS
YOU, MOVED, AT RISK (stale), NEW INTAKE and EPICS. A section with nothing
in it prints "none".

**R4. `yanf report post --body-file <path> [--date YYYY-MM-DD]`.** Stores
the digest a person or agent wrote. `--date` defaults to today's local date.
- `github`: uses the open issue labelled `yanf-digest`. If there is none,
  it creates one titled "YANF digest" with that label and pins it; a pin
  that fails is a warning, not an error. If several are open, the lowest
  number is used, with a warning. The comment's first line is
  `<!-- yanf-digest:<date> -->`. If a comment with that date's marker
  exists it is edited; else one is added: one comment per day.
- `markdown`: writes `.yanf/reports/<date>.md`, replacing that date's file.
  It does not commit (`yanf pm commit` and the rolling pull request are a
  later slice).
- Result data: `tracker`, `date`, `action` (`created` or `updated`), and
  `issue` and `url` (GitHub) or `path` (markdown).
- The same size limit as R1.

**R5. Registration and contract.** `report` moves from
`components.PLANNED_SCRIPTS` to `KNOWN_SCRIPTS` and `cli.COMMANDS`. All
three commands return a `Result` with the usual exit codes, go to GitHub
only through `hostcli`, and inherit its retry, `auth` and `unreachable`
handling. `tracker = "jira"` keeps exiting 2 with `not-implemented`. The
marker lookup reads at most 500 comments on the issue; past that the command
exits 1 with `too-many-comments` and adds nothing. The fake host in
`tests/test_tracker_github.py` gains comments, comment edit and pin.

**R6. Sync does not create issues for finished work.** `yanf tracker sync`
no longer creates an issue for an artifact that is already `done` and has
no issue, by `tracker_ref` or by `yanf-ref:<ref>` label. An artifact that
has an issue is still closed when it becomes `done`. A done task with no
issue is left out of its epic's task list on GitHub, so GitHub's sub-issue
progress counts only tasks that have issues; the digest's `epics` counts
all tasks. Reason: switching a project with history would otherwise
create and at once close one issue per finished item (about 50 here), each
sending a notification.

**R7. Skill `yanf-sdlc:pm-pass`.** In `plugins/yanf-sdlc/skills/pm-pass/`,
run by the `product-manager` role, started by a person. Steps:
1. `yanf tracker preflight`, then `yanf tracker sync`. If either fails,
   stop and report; post nothing.
2. `yanf report digest --json`.
3. For each `stale` task and each `verify-failing` inbox item: read its
   progress log and last verify report, then post one comment saying why it
   is stuck and what would unblock it, with
   `yanf tracker comment <ref> --key stuck-<date>`. A task with no issue is
   skipped and named in the digest.
4. Write the digest in the layout of design §9.1 (NEEDS YOU, MOVED, AT
   RISK, NEW INTAKE), from the facts in step 2 and the diagnoses in step 3.
   Every line carries a ref. No section is invented for facts the script
   did not return.
5. `yanf report post`.

If a comment or the digest is refused (`secret-in-body`, `body-too-long`),
the pass rewrites the named lines or shortens the body once. On a second
refusal it stops and reports; it posts nothing further.

The skill states what the pass must not do (Users, above). It lists new
intake; it does not triage it.

**R8. YANF's own project uses GitHub Issues.** `yanf.toml` changes to
`tracker = "github"`. Bodies stay title, status, risk and a link
(`sync_bodies` stays off). The first sync and the first pass are run by the
owner or at the owner's request, as the check that closes this PRD.

**R9. Documentation.** `docs/cli.md` documents the three commands.
`docs/design.md` §7 says `comment` is implemented for `github` and records
R6; §9.1 says which parts of the loop exist (digest facts, notes, digest
post, by hand) and which don't (pull, proposals, schedule, `pm commit`);
§12's M4 row is unchanged except for a note that the first slice is built.

## Acceptance Criteria

- [ ] On the `github` tracker, `yanf tracker comment T-NNN --body-file f`
      adds one comment to the task's issue and returns `action: created`
      with its URL (asserted on the `gh` calls of the fake host the tracker
      tests already use).
- [ ] Two calls with the same `--key` leave one comment holding the second
      body; the second returns `action: updated`.
- [ ] A `--key` outside `[A-Za-z0-9._-]{1,64}` exits 2 and makes no call.
- [ ] `yanf tracker comment` for an artifact with no `tracker_ref` on
      `github` exits 1 with `not-synced` and makes no call.
- [ ] On `markdown`, `yanf tracker comment` appends to the artifact's
      `log.md` and returns `action: appended`.
- [ ] A body containing a `ghp_`-style token, given to `yanf tracker
      comment` or `yanf report post`, exits 1 with `secret-in-body`, makes
      no network call, and the output does not contain the token.
- [ ] A body containing `reviewer:principal-reviewer@yanf-sdlc` and a pull
      request URL is posted with exit 0; the URL is unchanged and the result
      warns about the redacted line.
- [ ] `yanf report digest --json` lists a PRD approved inside the window in
      `moved` with `to: approved`.
- [ ] On a fixture with one in-progress task older than `stale_days`, one
      epic with 1 of 2 tasks done inside the window and one `new` intake
      item: `stale` holds that task with its `age_days`; `epics` holds
      `done: 1, total: 2, percent: 50` and the task in `done_since`;
      `intake_new` holds the item; `main_health.source` is
      `not-implemented`.
- [ ] Without `--json` the output has the five headings, and an empty
      section prints "none".
- [ ] An audit log with one unreadable line gives exit 0 and a warning
      counting 1 skipped line; with no log file, exit 0 and empty `moved`.
- [ ] With two open `yanf-digest` issues, the post goes to the lower number
      with a warning; with only a closed one, a new issue is created.
- [ ] A 404 for the artifact's issue exits 1 with `not-found` and creates
      no issue; a rate-limit reply is retried, then exits 1.
- [ ] An empty body file and a `--date` of `2026-13-40` each exit 2 with no
      call.
- [ ] An issue with more than 500 comments exits 1 with
      `too-many-comments`.
- [ ] `docs/cli.md` has an entry for each of the three commands, and
      `docs/design.md` §7 and §9.1 say what R9 lists (checked by the
      reviewer against R9).
- [ ] The `pm-pass` skill names each of the five steps, the refusal rule
      and every "must not" in Users (checked by the reviewer).
- [ ] A body of 60,001 characters exits 1 with `body-too-long` on both
      commands.
- [ ] `yanf report digest --json` on a fixture project returns every key in
      R3; a task advanced inside the window is in `moved` and one advanced
      before it is not.
- [ ] A task whose only dependency became `done` inside the window is in
      `unblocked`; one whose dependency finished before the window is not.
- [ ] `needs_you` equals `yanf inbox --json`'s items for the same project.
- [ ] `yanf report digest` makes no host call and writes no file (the
      subprocess guard and a before/after listing of `.yanf/`).
- [ ] `--since` given something that is neither an ISO time nor `<N>d` /
      `<N>h` exits 2.
- [ ] `yanf report post` on `github` with no digest issue creates one
      labelled `yanf-digest`, attempts the pin, and adds a comment whose
      first line is the date marker.
- [ ] A second `yanf report post` for the same date edits that comment
      (`action: updated`); for another date it adds a second comment on the
      same issue.
- [ ] A failed pin leaves exit 0, a warning in the result and the comment
      posted.
- [ ] `yanf report post` on `markdown` writes `.yanf/reports/<date>.md`
      and makes no git commit.
- [ ] `yanf tracker sync` on a project with one open epic holding one
      `done` task that has no issue and one open task creates two issues
      (the epic and the open task) and none for the done task; a `done`
      task that has an issue is closed.
- [ ] `yanf components` reports a binding to `yanf report` as ok, and the
      test that compares `cli.COMMANDS` with `KNOWN_SCRIPTS` passes.
- [ ] With `gh` unauthenticated, each of the three network paths exits 1
      with `auth` and leaves local files unchanged.
- [ ] `yanf check` passes within its 120-second budget.
- [ ] Owner's check on gmcnaught/YANF: after R8, one `/yanf-sdlc:pm-pass`
      leaves a pinned "YANF digest" issue with one comment for the day;
      running the pass again the same day leaves one comment for that day;
      `git status` shows no change outside `tracker_ref` fields.

## Failure Behavior

- **`gh` missing, unauthenticated or GitHub unreachable:** exit 1 with
  `hostcli`'s `auth` or `unreachable`; nothing local changes. The pass
  stops at its first failed command and reports it; it does not post a
  digest built from a failed sync.
- **Rate limit:** `hostcli`'s retries (2, 4 and 8 seconds), then exit 1.
- **Artifact not synced (`not-synced`):** exit 1 naming
  `yanf tracker sync`. The pass skips that task's comment and says so in
  the digest.
- **The task's issue was deleted or transferred:** the host's 404 is
  reported as exit 1 `not-found` with the issue number; no issue is
  created in its place.
- **Marker lookup fails after the issue was found:** exit 1; no comment is
  added, so a retry can't produce a duplicate.
- **A person deleted or closed the digest issue:** the next post creates a
  new one (closed issues are not reused) and says so in its result.
- **Secret-shaped text in a body:** refused before any call, or sent
  redacted with a warning, by pattern (R2). The pass retries once (R7).
- **Empty or missing body file:** exit 2.
- **Bad `--date`:** exit 2.
- **Audit log missing or with unreadable lines:** `yanf report digest`
  still exits 0; `moved`, `unblocked` and `done_since` cover the readable
  lines and the result carries a warning with the count of lines skipped.
- **Interrupted pass:** every step is safe to run again: sync is
  idempotent, comments are keyed by date, the digest is one comment per
  date.
- **Abuse:** text in an issue or comment written by someone else is never
  read by these commands, so it can't steer the pass.

## Verification Plan

- Unit tests per command against the fake `gh` the tracker tests use
  (`tests/`), asserting the exact calls for create, edit-by-marker, pin
  failure, `auth`, 404 and rate limit.
- `yanf report digest` tests on a `ProjectTest` project with a written
  audit log: window edges, unblocked, stale, epic progress, damaged log.
- The secret and size refusals tested on both commands, asserting no call
  was made.
- A sync test for R6 beside the existing sync tests.
- The skill is reviewed by the `skill-author` conventions and by the
  `harness-engineer` if an impact rule routes it there; its "must not"
  list is checked against the Users section.
- The `yanf.toml` change is a high-risk task by this project's impact
  rules and needs the owner's approval before it is built.
- Owner's check on gmcnaught/YANF (last acceptance criterion).
- A stranger is kept out because the commands only write; nothing a
  stranger puts on an issue is read. Writing needs the `gh` login of the
  person running the pass; no credential is stored by YANF.

## Out of Scope

- `yanf tracker pull`: nothing flows from GitHub back into `.yanf/`
  (intake created as issues, status changes, approvals given in the
  tracker).
- Proposals (`yanf proposal new/accept/reject`, the `yanf-proposal` label).
- The schedule: cloud scheduled sessions, their allowlist, push
  notifications.
- `yanf pm commit` and the rolling `yanf/pm` pull request for
  markdown-only projects.
- Triage by the pass, `yanf tracker label`, and any note other than the
  stuck-task comment.
- The watch stage and the health of `main`.
- The `maintenance` profile and "a low-risk bug goes to a pull request
  unprompted".
- Progress comments from the build and verify stages (ccpm's "issue
  sync"); the command exists after this slice, the stage skills don't call
  it yet.
- Jira and GitLab issues.
- Covering a skipped day automatically. The window is `--since`, default
  one day; after a gap the person starting the pass gives a longer one.
  Reading the last digest's date from the issue comes with the schedule.
- Creating issues for work finished before the switch (R6).

## Open Questions

None.
