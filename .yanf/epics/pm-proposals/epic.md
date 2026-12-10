---
name: pm-proposals
title: "PM loop: read the tracker back (tracker pull) and raise proposals a person accepts"
prd: pm-proposals
status: in-progress
created: 2026-12-08T19:46:32Z
updated: 2026-12-09T18:14:19Z
tracker_ref: "70"
---

# Epic: PM loop: read the tracker back (tracker pull) and raise proposals a person accepts

## Overview
Delivers prd/pm-proposals (R1 to R8). An agent can raise a proposal, a
person decides it with one command, and on a `github` project the proposal
travels as a comment that `yanf tracker pull` brings back.

| Task | Delivers | PRD |
|---|---|---|
| T-063 | The `proposal` artifact: schema, loading, validate, `yanf advance` gated | R1 |
| T-064 | Hook rules: no agent accepts, rejects or edits a proposal; their docs | R5 |
| T-065 | `yanf proposal new` and `list`, on `markdown`; the adapter methods T-066 and T-067 build on | R2 |
| T-066 | `yanf proposal show`, `accept`, `reject`; the inbox item; `proposals_open` | R3, R6 |
| T-067 | GitHub writes: the proposal comment and label; marking it decided | R2, R3 |
| T-068 | GitHub reads: `yanf tracker pull` and what it trusts | R4 |
| T-069 | `yanf inbox` and `yanf status` pull first, within 10 seconds | R4 |
| T-070 | `pm-pass` skill and charter; documentation | R7, R8 |

**What later epics can depend on.** T-063: the schema (a new kind is one
enum entry). T-066: the `kind -> applier` table. T-067 and T-068: the
comment's data line and its field checks. prd/pm-schedule's allowlist names
`yanf proposal new` (T-065) and `yanf tracker pull` (T-068).

**Order.** T-064 stands alone, from `main`. The rest is one chain: T-063,
T-065, T-067, T-066, T-068, T-069, T-070.
- The chain is linear because the engine stacks a task on one branch (the
  first of its dependencies still in review) and a `gh stack` has no
  branches: two tasks on the same unmerged parent fail in `yanf forge open`
  with `needs-person`.
- T-067 comes before T-066 so that the GitHub code doesn't wait for T-064's
  release. T-066 also depends on T-064, and its plan approval is held until
  T-064 is installed (Owner's steps).

## Approach
**Reuse.** Status changes go through `lifecycle.advance`. Agent text goes
through `cli._read_body` (location rule) and `common.outgoing_body` (size,
credentials). GitHub calls go through `GitHubTracker._gh` / `_gh_raw` and
`hostcli`; comments through `_account_id`, `_comments` and the own-account
marker match. Nothing in this epic calls `gh api user` itself.

**Module boundaries.**
- `schemas.py`, `artifacts.py`, `validate.py` (T-063): the contract only.
- `proposals.py` (new; T-065, extended by T-066 and T-068): field checks,
  building and saving a proposal file, `new`, `listing`, `show`, `accept`,
  `reject`, the `APPLIERS` table. It knows no tracker by name; it asks the
  adapter.
- Adapter methods (`trackers/base.py`):
  - `post_proposal(fields, rationale) -> dict | None` (T-065 declares it;
    T-067 implements it for `github`). `None` means "the local files are
    the record", and `proposals.py` writes the file. Until T-067 the
    `github` method raises YanfError `not-implemented`.
  - `proposal_decided(art) -> dict` with `warnings` (T-065 declares it,
    doing nothing; T-067 implements it for `github`). It raises on failure;
    `proposals.py` (T-066) turns that into the `tracker-write-failed`
    warning.
  - `pull() -> dict` (T-068).
- `trackers/github_proposals.py` (new; T-067 writes, T-068 reads): the
  comment's format and the GitHub calls for it, so `github.py` gains only
  thin methods. All calls are `gh api` REST.
- `hostcli` time limit (T-069): off unless a caller turns it on.

**ADR: a proposal file that YANF writes always passes `yanf validate`.**
*Context:* `yanf validate` is part of `yanf check`, and `Repo.scan` loads
every artifact for every command. One bad proposal file, including one built
from a comment somebody edited on GitHub, would fail every task's checks or
stop every command.
*Decision:* one builder in `proposals.py` makes the file for `new` and for
pull. Before writing, it checks that the frontmatter reads back equal to
what was written and that `validate_artifact` reports no error. `new` then
refuses; pull counts the comment as `ignored`. A target that doesn't exist
locally is a validate warning, not an error, because R4 keeps such a target.
*Alternatives considered:* trusting the field checks alone (a rationale
holding a `## ` line or only an HTML comment still gives an empty section).
*Consequences:* `## ` lines in a rationale are stored one level down
(`### `), so they can't end the section.

**ADR: the rationale travels between two hidden marker lines.**
*Context:* R2's data line doesn't hold the rationale, R4 says nothing is
parsed out of the readable text, and R4 also says pull stores the rationale.
*Decision:* the engine puts a hidden begin line before the rationale and a
hidden end line after it. Pull copies the text between the first begin line
and the last end line as opaque text; every field comes from the data line.
*Alternatives considered:* the rationale inside the data line as JSON (it
doubles the comment and can pass GitHub's size limit).
*Consequences:* a collaborator who edits the comment can change the text
the owner reads, which the PRD already accepts.

**ADR: `close` checks its own destination at accept time.**
*Context:* the stored `close_to` can come from a comment a collaborator
edited, and `lifecycle.advance` allows moves such as `in-pr` to `done`.
*Decision:* the schema limits `close_to` to `discarded`, `rejected` and
`duplicate`, and the applier also checks that it fits the target's type
(task: `discarded`; intake: the other two), whatever the file says.
*Consequences:* no proposal can move anything towards `done`, `approved` or
`in-pr`.

**Interpretations of the PRD** (for the person approving the plans):
- *The 20-open limit on `github`.* `new` writes no local file there, so
  counting local files alone would miss proposals not yet pulled. It counts
  local open proposals plus the posting account's open proposals on the
  issue it is about to write to that have no local file. Proposals spread
  over other issues and not yet pulled aren't counted.
- *A target whose issue is closed.* R2 posts on that issue and R4 reads open
  issues only, so pull never finds the proposal. This is the normal case for
  `revert`, whose target is usually `done`. Built as written, with a warning
  in the result. Nothing raises `revert` yet (prd/watch-stage leaves it to a
  later PRD), so it can be settled before that. The plan's reviewer
  recommends amending R4 to read `state=all`; that is the owner's decision.
- *No `learning` kind.* This overrides prd/pm-proposals, whose R1 lists the
  kind and whose R2 and criteria refuse it as `not-implemented`. The owner's
  Decision in prd/learnings-tune (Q1) says the kind is never built, because
  a `proposed` learning is its own artifact, and that PRD's R9 says
  pm-proposals omits the kind if it hasn't landed. So `--kind learning` is an
  unknown kind: exit 2 `usage`.
- *The message of the `gated` refusal.* `yanf advance P-001 accepted` says
  to use `yanf gate approve`, which doesn't handle proposals. The wording is
  in `lifecycle.py`, which the PRD says is not changed.

**Known residual risks** (for the owner):
- *A proposal can change between `show` and `accept`*, through
  `yanf proposal new` with the same key or an automatic pull. Accept applies
  what the file says at that moment: at most, one task or intake item is
  closed, which can be reopened. Tying accept to what was shown needs an
  option the PRD doesn't have.
- *The 20-open limit can be passed on `github`.* An unkeyed `yanf tracker
  comment` can post a well-formed proposal comment, and pull has no limit.

## Contracts
These must keep passing. An implementer may not edit them.
- Every test in `tests/test_hooks*.py` and `tests/test_chat_approvals.py`
  (new hook tests go in `tests/test_hooks_proposals.py`).
- `tests/test_tracker_comment.py`, `tests/test_report_post.py`,
  `tests/test_tracker_github.py`, `tests/test_body_file.py`,
  `tests/test_outgoing_body.py`, `tests/test_hostcli.py`: the commands that
  write to the tracker today, and their exact `gh` calls, are unchanged.
- `tests/test_report_digest.py`: the digest's key set is unchanged.
- `tests/test_lifecycle.py` and the `cli.COMMANDS` ==
  `components.KNOWN_SCRIPTS` tests.
- `tests/test_subprocess_guard.py`: no new entry in
  `SUBPROCESS_ALLOWANCE` or `FROZEN_ALLOWANCE`. A test may start 100
  subprocesses, and one hook call starts about three, so split hook tables
  across test methods.
- `yanf check` within its 120-second budget.
- The `--json` envelope `{ok, data, errors, next}` and exit codes 0, 1, 2.
- `tracker = "jira"` still exits 2 `not-implemented`.

Two exact-value assertions change on purpose, and nothing else in their
files: `GATED` in `tests/test_task_contract_m3.py` (T-063) and `RAW_CALLS`
in `tests/test_hostcli.py` (T-067).

## Owner's steps
- **Approve T-066's plan only after T-064 is merged and released, the plugin
  is updated and running sessions are restarted.** In this repository agents
  run the engine from the checkout or a task worktree, and a worktree's
  engine acts on the control checkout's state. So `yanf proposal accept`
  reaches agents when T-066's build starts, not when it merges, while
  T-064's rule applies only from the installed plugin.
- [ ] **Owner's check (the PRD's last criterion), after T-070 merges and the
      plugin is updated, on gmcnaught/YANF:** a hand-run
      `/yanf-sdlc:pm-pass` or `yanf proposal new` raises one `close`
      proposal against a scratch task; the comment and label appear on its
      issue; `yanf inbox` lists it; asking the agent to accept it is denied
      by the hook; `yanf proposal accept` in the owner's terminal discards
      the task, the comment shows the decision and the label is gone. No
      agent runs this.
