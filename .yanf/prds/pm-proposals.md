---
name: pm-proposals
title: "PM loop: read the tracker back (tracker pull) and raise proposals a person accepts"
status: approved
created: 2026-12-08T17:34:27Z
updated: 2026-12-08T19:40:45Z
approved_by: Grant McNaught
approved_at: 2026-12-08T19:40:45Z
approved_via: chat
approved_quote: approve all 13 PRDs
---

# PRD: PM loop: read the tracker back (tracker pull) and raise proposals a person accepts

## Summary

Third slice of M4 (design §9.1, §5, §8), for the owner of a YANF project.
The PM pass can report and comment, but it has no way to suggest a change
to plan, priority or scope that a person can accept with one command. This
PRD adds the `proposal` artifact, `yanf proposal new/list/show/accept/reject`,
the tracker route for `github` projects (a marked comment plus the
`yanf-proposal` label), `yanf tracker pull` to bring those proposals into
`.yanf/proposals/`, a `decide-proposal` item in `yanf inbox`, and hook rules
that deny every agent `yanf proposal accept` and `reject`. The `pm-pass`
skill and charter gain two commands (`yanf tracker pull`,
`yanf proposal new`). Why now: prd/pm-schedule, prd/watch-stage and
prd/role-proposals build on the commands. It depends on no sibling slice.
Of the M4 done-when "the loop raises a proposal and can't apply it", this
slice supplies "raises a proposal" and the accept/reject gate. "Can't
apply it" is met for the PM pass only when prd/pm-schedule R2 lands (the
enforced allowlist that denies the pass `yanf advance`); that PRD owns
that part. That limit covers the `yanf-sdlc:pm-pass` agent and PM
sessions, not a hand run of the same steps in an ordinary main
conversation, where `yanf advance` stays available as it is today. The
slice map's "triage notes/labels" (`yanf tracker label`) is not delivered
by this or any other M4 slice.

## Problem

- **There is no proposal command or artifact.** `yanf proposal` is not in
  `cli.COMMANDS` (argparse rejects it); `components.PLANNED_SCRIPTS` lists
  `proposal` as "M4". `schemas.SCHEMAS` has no `proposal` type and
  `Repo.scan` (`artifacts.py`) reads no `.yanf/proposals/`. Design §9.1
  lists proposals under "Not built".
- **The pass may only describe a problem.** The `pm-pass` charter's Never
  list ends "Propose a new plan, priority or scope in a comment or digest".
  `inbox.items` gives a task that failed verify three times the action
  "consider splitting or re-scoping", and the person writes that change
  from nothing. A duplicate intake item is listed under NEW INTAKE every
  day until a person triages it by hand.
- **Nothing is read back from the tracker.** `yanf tracker` has four
  actions (`preflight`, `sync`, `record`, `comment`); there is no `pull`.
  Design §7: "nothing flows back from the tracker yet". On a `github`
  project a scheduled session writes to the tracker only (§9.1, "Where it
  writes"), so a proposal raised there can reach the owner's checkout only
  through a read.
- **The Proposals gate (§8) has no enforcement.** `hooks.py` has rules for
  `gate approve`, `risk set --lower` and merges, and none naming `proposal`.
- **Evidence.** The code and design named above, and I-002 (the M4
  milestone). No user ticket or metric exists for this; the need comes from
  the milestone's done-when.

## Users

- **The project owner.** Sees open proposals in `yanf inbox` and the
  digest, reads one with `yanf proposal show`, and accepts or rejects it in
  their own terminal. Is the only one who can.
- **The agent running a pass (`yanf-sdlc:pm-pass`).** May run
  `yanf tracker pull` and `yanf proposal new`. Must not accept, reject or
  edit a proposal; the hook denies the first two and any tool edit under
  `.yanf/proposals/`.
- **Every other agent, the main conversation included.** May raise a
  proposal (`yanf proposal new`) and read them. Denied accept, reject and
  edits, the same way.
- **Later slices.** prd/watch-stage raises `revert` proposals (R1);
  prd/role-proposals (role and overlay proposals) adds kinds through R1's
  interface; prd/pm-schedule lists R4's and R2's commands in its allowlist.
- **Anyone who can comment on the repository's issues.** Nothing they write
  is read as a proposal, shown in the inbox, or copied into `.yanf/`.
- **Collaborators with write access to the repository.** They can add the
  `yanf-proposal` label and can edit other people's comments on GitHub.
  Neither applies anything: see R4 and Failure Behavior.

## Requirements

**R1. The `proposal` artifact.** `schemas.SCHEMAS` gains `proposal`:
- Path `.yanf/proposals/P-<n>.md`, ref `P-<n>`, prefix `P`. The id is
  `P-` plus 3 or more digits, with no upper length: `yanf validate`,
  `yanf show` and `normalize_ref` accept `P-007` and `P-2567890123` (a
  GitHub comment id, R2).
- **Markdown limit.** On `markdown` the number is the next free one in the
  checkout, so two branches can each create the same `P-<n>`; the second
  to merge conflicts on the file and a person renames one. On a markdown
  project a proposal raised in an unattended run reaches the owner's inbox
  only once a rolling `yanf/pm` pull request merges. That mechanism
  (`yanf pm commit`) is not built by any current PRD; until it is,
  markdown proposals are for runs in the owner's own checkout.
- Required fields: `id`, `title`, `kind`, `status`, `targets` (list),
  `key`, `created`, `updated`. Optional: `raised_by`, `close_to`,
  `duplicate_of`, `decided_by`, `decided_at`, `decided_why`, `applied`
  (list of `<ref>: <from> → <to>` strings), `tracker_ref` (issue number),
  `tracker_comment` (comment id).
- `kind`: `reprioritize`, `split`, `close`, `scope`, `learning` (§5), and
  `revert` (§9.2; prd/watch-stage raises it).
- `status`: `open`, `accepted`, `rejected`. Transitions: `open` to
  `accepted` or `rejected`; both are final. `schemas.GATED` gains
  `"proposal": {"accepted", "rejected"}`, so `yanf advance P-<n> accepted`
  exits 1 `gated`.
- Sections: `Rationale` (required text), `Evidence` (may be empty).
- `yanf validate`, `yanf show` and `yanf log` handle the type as they do
  the others.
- **Interface for later slices:** a new kind is one entry in the `kind`
  enum and, when a script can apply it, one function registered in a
  `kind -> applier` table in the new module `proposals.py`. A kind with no
  applier is accepted as a recorded decision only (R3).

**R2. `yanf proposal new`.**
`yanf proposal new --kind K --target REF [--target REF]… --title "…" --body-file F [--evidence REF_OR_PATH]… [--duplicate-of REF] [--key KEY] --json`
- `--kind`: a value outside R1's enum is exit 2 `usage`.
- `--title`: one line, 1 to 120 characters. `--body-file`: the rationale.
  It must be a regular file whose resolved path is in the temp directory
  and outside the project, checked as prd/pm-hardening R4 checks it.
  Unlike `yanf tracker comment` and `yanf report post`, `-` (standard
  input) is refused with exit 2 `usage`: this is a third command that
  writes agent text to a public tracker, and without standard input the
  redirect and pipe route of I-039 does not exist for it. Title and
  rationale pass `common.outgoing_body` on both trackers (refused
  `secret-in-body`, `body-too-long`), before anything is written.
- `--target`: 1 to 10 refs, each an existing intake item, PRD, epic or
  task; anything else is exit 1 `bad-target`. `--evidence`: up to 10, each
  an existing ref or an existing file path inside the project, written
  relative to its root; an absolute path, `..` or a URL is exit 2 `usage`.
- `close` takes exactly one target: a task (accept moves it to
  `discarded`) or an intake item (to `rejected`, or to `duplicate` with
  `--duplicate-of <existing ref>`). `close_to` records which. A PRD or
  epic target, or a target whose current status has no such transition in
  `schemas.py`, is exit 1 `not-applicable`.
- `revert` takes exactly one target, which must be a task; anything else
  is exit 1 `bad-target`. It has no applier: accept records the decision
  and a person reverts through a pull request (§9.2).
- `learning` is exit 2 `not-implemented`, naming prd/learnings-tune (the
  `learning` artifact does not exist yet).
- `--key`: `[a-z0-9][a-z0-9.-]{0,63}`; default `<kind>-<first target>`
  lowercased with `/` as `-` (`close-t-019`). One proposal per key: an
  open one with the key is replaced in place (`action: updated`, same id);
  a decided one with the key is exit 1 `already-decided`, so a rejected
  proposal is not raised again under the same key.
- Limit: with 20 open proposals (`[pm] max_open_proposals`, default 20,
  read by `config.py`; the template is not changed) a new one is exit 1
  `too-many-open`.
- `markdown`: writes `.yanf/proposals/P-<n>.md`, `n` the next free number
  (three digits, as other ids), status `open`, `raised_by` from
  `util.actor()`. Not committed.
- `github`: writes no local file. It posts one comment and returns
  `{id, key, kind, targets, action, tracker_ref, url}`:
  - **Transport.** Every host call of `yanf proposal new`, of the
    accept/reject write-back (R3) and of `yanf tracker pull` (R4) is
    `gh api repos/<owner>/<name>/…` (issues, labels, comments) or the
    account lookup. None uses a `gh issue`, `gh label` or `gh pr`
    subcommand: those are GraphQL-backed, and prd/pm-schedule establishes
    that a cloud session's GitHub proxy refuses them.
  - The issue is that of the first target that is an epic or task with a
    numeric `tracker_ref`; with none, the lowest-numbered open issue
    labelled `yanf-digest` (`gh api …/issues?labels=yanf-digest&state=open`,
    pull requests skipped). With no such issue the command exits 1
    `no-digest-issue` and posts nothing; `yanf report post` creates that
    issue, and this command does not.
  - The account id is read first, before any write, as the tracker
    driver's `_account_id` resolves it (today one `gh api user` call;
    prd/pm-schedule R5 may supply it from `[tracker] account_id` in
    config).
  - The comment's first line is `<!-- yanf-proposal:<key> -->`; its second
    line is a hidden data line the engine writes (JSON: version, kind,
    targets, `close_to`, `duplicate_of`, title, evidence, created,
    raised_by, with `<`, `>` and `&` escaped); then readable text: title,
    kind, targets, what accepting does, the rationale, and a line saying
    it is decided in a checkout with `yanf proposal accept` and cannot be
    accepted on GitHub.
  - A comment by the posting account already carrying the open marker for
    the key is edited; one carrying the decided marker (R3) gives
    `already-decided`. Marker comments by other accounts are ignored and
    counted in `warnings`, as in prd/pm-hardening R1.
  - The issue gets the label `yanf-proposal` (`gh api …/labels` to create
    it, "already exists" accepted; `gh api …/issues/<n>/labels` to add
    it). It is not one of the labels `yanf tracker sync` manages, so sync
    leaves it.
  - `id` is `P-<comment id>`: the id GitHub gave the comment. Two
    checkouts that pull the same comment get the same file name with no
    coordination.
- Every `new` is logged (`proposal-new`: id or key, kind, targets, actor).

**R3. `yanf proposal accept|reject`, `show`, `list`.**
- `yanf proposal accept P-<n> [--as NAME] [--why "…"]` and
  `yanf proposal reject P-<n> --why "…" [--as NAME]` work only on a local
  file with status `open`. `--why` is 1 to 500 characters, required for
  reject, and passes `common.outgoing_body` (it is posted on `github`).
- `accept`: runs the kind's applier, then sets `status: accepted`,
  `decided_by` (`--as`, else `util.actor()`), `decided_at`, `decided_why`,
  `applied`, and logs `proposal-accept`. In this slice only `close` has an
  applier: it calls `lifecycle.advance(target, close_to, why="proposal
  P-<n> accepted by <who>")`, so the transition table, validation and side
  effects are those of `yanf advance`. For `reprioritize`, `split`,
  `scope` and `revert`, accept records the decision, applies nothing, sets `applied`
  empty, and its `next` says the change is still to be made
  (`yanf proposal show P-<n>`).
- If the applier fails (the target is gone, or its status no longer allows
  the move), nothing is changed, the proposal stays `open`, and the
  command exits 1 `not-applicable`.
- `reject`: sets `status: rejected` and the `decided_*` fields, applies
  nothing, logs `proposal-reject`.
- On `github`, after the local decision is saved, the comment
  (`tracker_comment` on issue `tracker_ref`) is edited: its first line
  becomes `<!-- yanf-proposal-decided:<key> -->`, and a visible line says
  accepted or rejected, by whom, when and why. The `yanf-proposal` label
  is removed (`gh api --method DELETE …/issues/<n>/labels/yanf-proposal`)
  when no open-marker comment by the posting account remains on the
  issue. All of it goes through `gh api` (R2, Transport). If this write fails, the local decision stands, the
  command exits 0 with a `warnings` line (`tracker-write-failed` and
  hostcli's code), and running the same command again on the decided
  proposal changes nothing locally and retries the write.
- Running `accept` on a rejected proposal, or `reject` on an accepted one,
  is exit 1 `already-decided`.
- `yanf proposal show P-<n>`: fields, each target's current status, the
  exact change accept would make (`T-019: in-progress → discarded`, or
  "records the decision only"), rationale and evidence. `--json` has the
  same as `apply_plan`. This is the gate's approval packet (§8).
- `yanf proposal list [--status open|accepted|rejected]`: default `open`.
- `proposal` is registered in `cli.COMMANDS` and `components.KNOWN_SCRIPTS`
  and removed from `PLANNED_SCRIPTS`.

**R4. `yanf tracker pull`: what is read and what is trusted.**
- `markdown`: no call, returns the empty result.
- `github` reads, in this order, and writes nothing to the tracker:
  1. One `gh api
     repos/<owner>/<name>/issues?labels=yanf-proposal&state=open&per_page=100`
     (REST; no `gh issue` subcommand, R2 Transport). Entries with a
     `pull_request` key are skipped. With no issue left, pull ends here
     (one call). When the reply holds 100 entries, those are read and
     `warnings` says more may exist.
  2. The account id, once, as the tracker driver's `_account_id` resolves
     it (today `gh api user`; prd/pm-schedule R5 may supply it from
     `[tracker] account_id`, in which case this is no host call).
  3. Each listed issue's comments (`_comments`, already `gh api`:
     unredacted output, at most 500 per issue).
- **Trusted:** a comment is a proposal only when its author's `user.id`
  equals that account id, its first line is the open marker with a valid
  key, and its data line parses and passes R1's and R2's field checks
  (kind in the enum, 1 to 10 well-formed refs, title length). Nothing is
  parsed out of the readable text.
- **Not trusted, not read as anything:** issue titles and bodies; comments
  by any other account, whatever they contain; labels other than
  `yanf-proposal` as the list filter; issue state; `yanf:*` and `risk:*`
  labels. Pull changes no status and no field of any artifact other than
  proposals. A label or comment in the tracker never accepts or rejects a
  proposal: a decision exists only where `yanf proposal accept|reject`
  wrote it locally.
- For each trusted comment: no local file with that `tracker_comment`
  creates `.yanf/proposals/P-<comment id>.md` (`open`); a local `open` file
  whose content differs is rewritten from the comment; a local decided
  file is never changed (it is listed in `pending_writeback`, with a
  `next` line naming the command that retries). The rationale is stored
  after `hostcli.redact`. A target that does not exist locally is kept and
  reported in `warnings`; accept then fails `not-applicable`.
- A local `open` proposal with a `tracker_comment` that pull did not find
  (comment deleted, label removed, issue closed) stays `open` and is
  listed in `missing`. Pull deletes nothing.
- Result: `{tracker, created, updated, unchanged, pending_writeback,
  missing, ignored, warnings}`; `ignored` is the count of marker comments
  by other accounts and of own comments whose data line failed the
  checks, without their text or authors.
- `yanf inbox` and `yanf status` run pull first on a `github` project
  (§9.1), skipped with `--no-pull`. This automatic pull has a 10-second
  limit over all its host calls; reaching it is a failed pull (code
  `timeout`). If the pull fails, they print what the local files hold,
  exit as they would have, and add one `next` line naming the failure
  code: a warning, never a failure of the command. `yanf status --json`
  and `yanf inbox --json` as the conductor calls them keep the default
  (they pull). `yanf next` and `yanf report digest` never pull. A direct
  `yanf tracker pull` has no 10-second limit.

**R5. The Proposals gate (§8).** In `hooks.py`:
- Bash: a command matching `yanf … proposal accept` or
  `yanf … proposal reject` is denied for every caller the hook sees, the
  main conversation included, with a reason telling the agent to ask the
  person to run it in their own terminal. Like the merge rule, it reads
  the command text, so a command that only mentions the words is denied
  too; that false denial is accepted.
- Edit, Write, MultiEdit, NotebookEdit: any path under `.yanf/proposals/`
  is denied (proposals are written by `yanf proposal` and `yanf tracker
  pull` only).
- Bash: a shell write (`SHELL_WRITE`) in a command that names
  `.yanf/proposals` is denied.
- The rules in this slice fail open on an internal error, as today's
  non-push rules do (prd/pm-schedule makes some others fail closed). No
  existing rule is changed or removed.

**R6. Inbox, status and digest.**
- `inbox.items` adds one `decide-proposal` item per local `open` proposal:
  `ref`, `title`, `why` written by the engine (`proposal: <kind>
  <targets>`), `action` (`yanf proposal show <id>`, then the accept and
  reject commands), `since` the proposal's `created`. Priority: after
  `review-pr`, before `blocked`.
- `yanf status --json` gains `proposals_open`.
- `yanf report digest` needs no new key: the items arrive in `needs_you`.

**R7. The `pm-pass` skill and charter.**
- The charter's command list gains `yanf tracker pull` and
  `yanf proposal new`, whatever else that list holds when this lands (it
  does not depend on prd/pm-schedule's order). `yanf tracker pull` runs
  after `yanf tracker preflight` and before `yanf tracker sync`; a failure
  stops the pass.
- After the stuck-task comments the pass may raise at most 3 proposals:
  `split` for a `verify-failing` task, `close` for a task whose progress
  log says it is no longer wanted, `close --duplicate-of` for a new intake
  item that repeats another artifact. Each names the file and entry it
  rests on as `--evidence`. `already-decided`, `too-many-open` and
  `no-digest-issue` are not retried and are reported.
- The pass writes each rationale with Write to a new file under
  `/tmp/yanf-pm-pass/` and passes that path as `--body-file`; it never
  gives `yanf proposal new` standard input (the engine refuses it, R2).
- Intake status is never changed by the pass, and NEW INTAKE lines are
  unchanged.
- NEEDS YOU prints a `decide-proposal` item as its ref and the engine's
  `why`, not the title.
- The Never list keeps "no plan, priority or scope in a comment or
  digest" and adds: no `yanf proposal accept` or `reject`, no edit under
  `.yanf/proposals/`, and no `yanf advance` to carry out a proposal.
- The charter states which of these the hook enforces (accept, reject,
  edits) and which are still instructions (`yanf advance`, the count).

**R8. Documentation.** `docs/cli.md`: `yanf proposal`, `yanf tracker
pull`, the new inbox kind, the hook rules. `docs/design.md`: §5 (the
proposal row's fields and the `P-<comment id>` name on `github`), §7 (pull;
what is trusted), §8 (the Proposals row as built), §9.1 (moved from "Not
built" to "Built so far"; `yanf advance` by the pass is still an
instruction), §12 (M4 row).

**High-impact files this slice changes** (plan approval and the
`harness-engineer` in verify): `plugins/yanf/lib/yanf/schemas.py` (R1),
`plugins/yanf/lib/yanf/hooks.py` (R5), `plugins/yanf-sdlc/agents/pm-pass.md`
(R7). Not changed: `gates.py`, `risk.py`, `lifecycle.py` (its `GATED`
check already covers R1), `hooks/hooks.json`, `yanf.toml`, the template.

### Decisions

Decided by the owner on 2026-12-08, in chat ("accept the proposed defaults on the three drafts so far"): the
proposed default of each open question. The requirements above already
assume them.

- **Q1: Whose tracker comments does `yanf tracker pull` accept as proposals?** Decided: only comments by the one account the machine that pulls posts as (R4): the account id as the tracker driver's `_account_id` resolves it, today the account `gh` is authenticated as (prd/pm-schedule R5 may supply it from `[tracker] account_id` in config). So the scheduled session must post with the same account the owner's checkout resolves. Not taken: a `[tracker] proposal_authors = [<user ids>]` list in `yanf.toml`, so a separate bot account can raise proposals; it adds a second trusted identity and a `yanf.toml` key under the high-impact rule.
- **Q2: Which kinds does accepting apply by script in this slice?** Decided: `close` only (task to `discarded`, intake to `rejected` or `duplicate`); `reprioritize`, `split` and `scope` are recorded as accepted and the change is made afterwards through the normal lifecycle (`revert`, added for prd/watch-stage, is recorded the same way); `learning` is refused until prd/learnings-tune. Not taken: build appliers for `split` and `reprioritize` now, which needs a priority field on tasks and a format for the new tasks' text, about 2 or 3 more tasks.
- **Q3: Can a proposal be accepted by a chat reply, as PRDs can with `[gates] chat_approvals = true`?** Decided: no; accept and reject are denied to every agent including the main conversation (R5), so a decision needs the owner's terminal. Not taken: allow the main conversation `yanf proposal accept P-<n> --via chat --as NAME --quote "…"` when chat approvals are on, recorded as a chat decision; the owner can decide from a phone, at the same lower assurance chat approvals already have, and R5's Bash rule gains that one exception.

## Acceptance Criteria

- [ ] `yanf validate` accepts a proposal file with R1's fields and reports
      an error for an unknown `kind`, an unknown `status`, an empty
      `targets` and a missing `Rationale`.
- [ ] `yanf validate` and `yanf show` accept `.yanf/proposals/P-2567890123.md`
      (id `P-2567890123`), and `yanf proposal show p-2567890123` finds it;
      a file named `P-12.md` is reported as an error.
- [ ] `yanf advance P-001 accepted` and `… rejected` exit 1 `gated` and
      leave the file unchanged.
- [ ] On `markdown`, `yanf proposal new --kind close --target T-019 …`
      creates `.yanf/proposals/P-001.md` with status `open`, key
      `close-t-019`, `close_to: discarded`; T-019 is unchanged; the log has
      one `proposal-new` row.
- [ ] The same command again while P-001 is open returns `action: updated`
      and there is still one proposal file.
- [ ] `yanf proposal new` exits without writing for: an unknown target
      (`bad-target`), 11 targets, `close` on a PRD, `close` on a `done`
      task (`not-applicable`), `--kind merge` (exit 2 `usage`),
      `--kind learning` (`not-implemented`), `revert` on an epic and
      `revert` with two tasks (`bad-target`), a 121-character title, a
      rationale holding a GitHub token (`secret-in-body`), `--body-file`
      naming a project file (`usage`), `--body-file -` with text on
      standard input (`usage`; standard input is not read),
      `--evidence /etc/passwd` and `--evidence ../x` (`usage`), and a
      21st open proposal (`too-many-open`).
- [ ] `yanf proposal new --kind revert --target T-019 …` creates an open
      proposal; accepting it sets `status: accepted` with `applied` empty
      and changes neither T-019 nor git.
- [ ] `yanf proposal accept P-001` on the `close` proposal moves T-019 to
      `discarded`, sets `status: accepted`, `decided_by`, `decided_at` and
      `applied: ["T-019: in-progress → discarded"]`, and the log has an
      `advance` row whose `why` names P-001 and a `proposal-accept` row.
- [ ] `close` on an intake item with `--duplicate-of I-029`, accepted,
      moves it to `duplicate`; without the flag, to `rejected`.
- [ ] Accepting a `split` proposal sets `status: accepted` with `applied`
      empty, changes no other artifact, and `next` has the follow-up line.
- [ ] Accepting a `close` proposal whose task has since become `done`
      exits 1 `not-applicable`; the proposal is still `open` and the task
      still `done`.
- [ ] `yanf proposal reject P-002` without `--why` exits 2; with it, the
      status is `rejected`, `decided_why` is set, and no target changed.
- [ ] `accept` on a rejected proposal and `reject` on an accepted one exit
      1 `already-decided`. `new` with the key of a decided proposal exits
      1 `already-decided`.
- [ ] `yanf proposal show P-001 --json` returns `apply_plan` naming the
      target, its current status and the status accept would set.
- [ ] `yanf inbox --json` has one `decide-proposal` item per open proposal
      and none for decided ones; it sorts after `review-pr` and before
      `blocked`. `yanf report digest --json` lists it in `needs_you`.
- [ ] Hook: `yanf proposal accept P-001` and `yanf proposal reject P-001
      --why x` are denied as a subagent and as the main conversation, with
      `[gates] chat_approvals = true` and without, and with `python3
      plugins/yanf/bin/yanf` in place of `yanf`. `yanf proposal new …`,
      `list` and `show` are allowed.
- [ ] Hook: Edit and Write to `.yanf/proposals/P-001.md` are denied for a
      subagent and the main conversation; `sed -i`, `tee` and `>` naming
      `.yanf/proposals/P-001.md` are denied.
- [ ] Every test in `tests/test_hooks*.py` and `tests/test_chat_approvals.py`
      passes unchanged.
- [ ] On `github` (fake host, account id 7), `yanf proposal new --kind
      close --target T-019 …` posts one comment on T-019's issue whose
      first line is `<!-- yanf-proposal:close-t-019 -->`, adds the label
      `yanf-proposal`, writes no file under `.yanf/proposals/`, and
      returns `id: P-<the comment's id>`.
- [ ] With an account call that fails with an auth error, that command
      exits 1 `auth` and makes no other call.
- [ ] A proposal whose targets have no issue is posted on the open
      `yanf-digest` issue; with no open digest issue the command exits 1
      `no-digest-issue` and makes no write call.
- [ ] With the fake host in the mode that refuses GraphQL-backed
      subcommands (`gh issue`, `gh label`, `gh pr`), `yanf tracker pull`,
      `yanf proposal new` (target issue and digest issue) and the
      accept and reject write-back, label removal included, all succeed.
      The fake mode is shared with prd/pm-schedule; whichever epic lands
      first adds it.
- [ ] Pull skips a listed entry that has a `pull_request` key.
- [ ] With `[tracker] account_id` absent, the commands resolve the account
      through `_account_id` and no code in this slice calls `gh api user`
      itself (checked by the reviewer).
- [ ] `yanf tracker pull` with one open-marker comment by id 7 on a
      labelled issue creates `.yanf/proposals/P-<comment id>.md` with the
      comment's kind, targets, title and rationale. A second pull reports
      it `unchanged` and writes nothing.
- [ ] The same marker and a well-formed data line in a comment by id 9
      creates no file; `ignored` is 1; the result, output and log contain
      none of that comment's text.
- [ ] A comment by id 7 with the marker and a data line that is not JSON,
      names kind `merge`, or has 11 targets creates no file and counts in
      `ignored`.
- [ ] An issue labelled `yanf-proposal` with no marker comment by id 7
      creates nothing. An issue with 501 comments is skipped with a
      warning and the other issues are still read.
- [ ] Pull with no labelled issue makes exactly one host call. Pull on
      `markdown` makes none.
- [ ] After pull, a task whose issue was closed and relabelled `yanf:done`
      in the fake host has the same local status as before.
- [ ] On `github`, `yanf proposal accept` on a pulled `close` proposal
      discards the task, edits the comment so its first line is the
      decided marker, and removes the label when it was the issue's only
      open proposal; with a second open proposal on the issue the label
      stays.
- [ ] When that comment edit fails, the command exits 0 with a
      `tracker-write-failed` warning, the local proposal is `accepted`,
      the next pull lists it in `pending_writeback` and leaves it
      `accepted`, and rerunning accept makes the edit and no second
      `advance`.
- [ ] `yanf inbox` on a `github` project makes the pull's calls first;
      with `--no-pull` it makes none; when the list call fails it still
      prints the local items, exits 0, and `next` names the code.
- [ ] With a fake host whose calls take longer than 10 seconds in total
      (by the injected clock), `yanf inbox` and `yanf status` return the
      local state, exit 0, and `next` names `timeout`; `yanf tracker pull`
      with the same host completes.
- [ ] `yanf next` on a `github` project makes no host call.
- [ ] `proposal` is in `cli.COMMANDS` and `components.KNOWN_SCRIPTS` and
      not in `PLANNED_SCRIPTS`; the test that compares them passes.
- [ ] The skill and charter contain each item of R7 (checked by the
      reviewer); `claude plugin validate` passes.
- [ ] `docs/cli.md` and `docs/design.md` say what R8 lists (checked by the
      reviewer).
- [ ] `yanf check` passes within its 120-second budget, with no new
      subprocess allowance entry.
- [ ] Owner's check on gmcnaught/YANF, one session: a hand-run
      `/yanf-sdlc:pm-pass` (or `yanf proposal new` by hand) raises one
      `close` proposal against a scratch task; the comment and label
      appear on its issue; `yanf inbox` lists it; asking the agent to
      accept it is denied by the hook; `yanf proposal accept` in the
      owner's terminal discards the task, the comment shows the decision
      and the label is gone.

## Failure Behavior

- **Bad input to `new`** (unknown ref, wrong count, bad key, long title,
  bad evidence path): exit 1 or 2 as R2 says; nothing is written or posted.
- **Credential in a title, rationale or `--why`:** `secret-in-body`,
  naming line numbers only; nothing is written or posted.
- **Tracker unreachable, auth failure or rate limit during `new`:** exit 1
  through `hostcli`; no local file exists on `github`, so nothing is half
  made. If the comment was posted and the label call then failed, the
  command exits 0 with a warning; the comment is not found by pull until
  the label is there, and running `new` again with the same key edits the
  comment and adds the label.
- **Pull fails part way:** files already created stay (each is complete);
  the command exits 1 with hostcli's code; the next pull continues.
- **Target changed between raising and accepting:** accept applies only a
  transition `schemas.py` allows from the target's current status;
  otherwise `not-applicable` and nothing changes. `show` prints the
  current status first.
- **Accept succeeds locally, tracker write fails:** covered in R3; the
  decision is never lost and never applied twice.
- **A stranger posts a comment that looks like a proposal:** ignored and
  counted. It cannot create a file, reach the inbox or stop a pull, short
  of the 500-comment limit on one issue (that issue is skipped with a
  warning; a known residual from prd/pm-hardening).
- **A collaborator with write access adds the label, or edits the posting
  account's comment:** the label alone creates nothing. An edited comment
  can change a pulled open proposal's text or targets; it still needs the
  owner's accept, `show` prints the exact change first, and accept can
  only make a transition the schema allows. Accepted residual; such an
  account can already push branches and edit issues.
- **Someone edits the comment's marker to the decided form:** pull no
  longer lists it; a local `open` copy shows in `missing`. Nothing is
  applied.
- **An agent tries to apply a proposal:** `accept` and `reject` are denied
  by the hook; `yanf advance P-<n> accepted` is `gated`; editing the file
  is denied, and an edited file would apply nothing, since only `accept`
  runs an applier. An agent running `yanf advance T-019 discarded` itself
  is not stopped by this slice (Summary).
- **An agent floods proposals:** the 20-open limit; each `new` is logged
  with its actor.
- **Same proposal pulled in two checkouts:** both write the same file name
  with the same content.
- **Hook internal error:** the rules in this slice allow the call and log
  the error, as today's non-push rules do (prd/pm-schedule makes some
  others fail closed).
- **No open digest issue for a proposal with no issue of its own:**
  `no-digest-issue`, nothing posted; the pass reports it and goes on.
- **The automatic pull is slow or the host is down:** after 10 seconds, or
  on the first failed call, `yanf inbox` and `yanf status` show the local
  files with one `next` line. Proposals not yet pulled are missing from
  that output until a pull succeeds.
- **Two markdown branches create the same `P-<n>`:** a file conflict at
  merge; a person renames one (R1).

## Verification Plan

- Automated, in-process on a `ProjectTest` project: schema and validate
  tests; `proposal new/accept/reject/show/list` on `markdown`, including
  each refusal in the criteria; inbox and digest tests.
- Automated, against the fake `gh` (`tests/fake_github.py`, which gains
  the REST issue list by label, label add and remove on an issue through
  `gh api`, and a mode that refuses GraphQL-backed subcommands, shared
  with prd/pm-schedule): the
  comment and label route, pull's trust table (own id, other id, bad data
  line, label without comment, 501 comments), decision write-back and its
  failure, and exact host-call counts for pull and for `yanf inbox`.
- Automated hook tests: table tests for the Bash rule (both commands, both
  callers, chat approvals on and off, wrapper forms) and for the edit and
  shell-write rules; the existing hook suites run unchanged.
- `schemas.py`, `hooks.py` and the `pm-pass` charter fall under the
  high-impact rule: those tasks need the owner's plan approval and the
  `harness-engineer` in verify.
- Reviewer's check: skill, charter and documentation text (R7, R8).
- Owner's check: the one session in the last criterion, against
  gmcnaught/YANF. Nothing else needs the real repository.
- A stranger is kept out by R4 (only the posting account's comments are
  read, by `user.id`) and R5 (no agent can accept, reject or edit).

## Out of Scope

- The schedule and its allowlist (prd/pm-schedule).
- `yanf pm commit` and the rolling `yanf/pm` pull request: not built by
  any current PRD (it is being moved out of prd/pm-schedule into a later
  one). Until then a markdown proposal raised in an unattended run does
  not reach the owner (R1).
- A hook or allowlist that stops an agent running `yanf advance`
  (prd/pm-schedule R2, for the pass and PM sessions only).
- `yanf tracker label`, a `stale` label, and triage labels: not needed for
  the done-when. No M4 slice delivers them; they need their own intake
  item.
- Triage suggestions on the digest's NEW INTAKE lines (kind, likely
  duplicate, likely epic or PRD): cut for size; the pass raises a `close`
  proposal for a duplicate and otherwise lists intake as today.
- Creating or pinning the digest issue from `yanf proposal new`, and
  moving `yanf tracker sync`, `yanf tracker comment` or `yanf report post`
  off GraphQL-backed `gh` subcommands.
- Intake from issues people open in the tracker: it copies strangers' text
  into `.yanf/` and needs its own PRD.
- Reading status changes people made in the tracker (closed issues,
  `yanf:*` labels): §7 says a label carries no state, and applying one
  would skip verify and the merge gate.
- Accepting or rejecting in the tracker (a label or a comment by a
  person): §7, "approvals given in the tracker are a later PRD".
- Appliers for `reprioritize`, `split` and `scope` (there is no priority
  field, and a split needs task text a script can't write); the `learning`
  kind (prd/learnings-tune); an applier for `revert` (a person reverts
  through a pull request); `role` and `overlay` kinds
  (prd/role-proposals).
- A withdrawn or expired status; deleting proposals; `jira`.
- `yanf next` offering work for an accepted proposal that has no applier.

## Open Questions

None.
