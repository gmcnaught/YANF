---
name: profiles-maintenance
title: "Maintenance profile: approved low-risk bugs go to a pull request without a prompt"
status: approved
created: 2026-12-08T17:34:27Z
updated: 2026-12-08T19:40:54Z
approved_by: Grant McNaught
approved_at: 2026-12-08T19:40:54Z
approved_via: chat
approved_quote: approve all 13 PRDs
---

# PRD: Maintenance profile: approved low-risk bugs go to a pull request without a prompt

## Summary

The profile mechanism named in this PRD's title moved to prd/profiles; this
PRD is the maintenance profile only. For the owner of a YANF project: a
triaged bug that a person has approved for maintenance is planned as one
task, built, verified and opened as a pull request by a scheduled,
unattended run, with no prompt in between. The merge gate is unchanged, a
fix rated above the eligible risk tier stops for the person, and the
unattended session cannot approve anything (design §6, §8.1). Why now: it
supplies the last M4 done-when, "a low-risk bug goes to a pull request
unprompted" (§12). Depends on prd/profiles for `[profile.*]`, `--profile`,
the `epics` key, the stage registry and `/yanf:run profile:<name>`
(prd/profiles R1–R7).

## Problem

- **A small bug has no path shorter than a full PRD.** The only route to a
  task is intake → a person says "promote" (`yanf-sdlc:intake`: "Promoting
  an item to a PRD is their call") → a nine-section PRD → `yanf gate
  approve` → an epic plan. `cmd_new` refuses an epic without an approved
  PRD. Evidence: this repository has 12 bugs in `triaged` (I-007, I-008,
  I-009, I-013, I-014, I-018, I-019, I-020, I-021, I-025, I-029, I-038).
  The oldest, I-007, was created 2026-12-02; nine of the twelve were
  created on 2026-12-02 or 2026-12-03. Three are a missing test or a
  leftover temp directory (I-020, I-021, I-025).
- **`maintenance` per risk tier is in the design and unread.** §8.1 gives
  `[risk.tier.high] maintenance = false` and its table says only the low
  tier is eligible. `risk.py` reads `[risk.matrix]` and
  `[[risk.impact_rule]]`; nothing reads `[risk.tier.*]`.
- **The design does not say how a bug skips the PRD.** §6 says the
  maintenance profile "picks low-risk items; still ends in a pull request";
  §8.1 lists the low tier's gates as "PRD + merge". Open Question 1 covers
  the gap.
- **A headless session is a main conversation.** With
  `[gates] chat_approvals = true` (set in this repository),
  `hooks._gate_approve_violation` allows the main conversation
  `yanf gate approve … --via chat --as --quote`. Nothing distinguishes an
  unattended run, so it could record an approval no person gave (M1, M8).
- **A task raised above its tier during verify is not in the inbox.**
  `inbox.items` lists `approve-plan` only for `open` tasks, though
  `gates.approve` accepts `in-verify`, and `yanf next` offers a ship action
  for any verified task. An unattended run makes both matter (M4).

## Users

- **The project owner.** Approves each bug for maintenance in their own
  terminal or by a chat reply in an attended session, then reviews and
  merges the pull request. Can withdraw an approval before the fix is
  planned. Sets the limits in `[maintenance]` and installs the schedule.
- **The scheduled, unattended conductor run.** May run `yanf` commands and
  read-only git, restricted to the maintenance epic. It cannot approve a
  bug, a plan or a PRD by any route, lower a rating, skip checks, push with
  git, merge, or edit `.claude/`, `CLAUDE.md` or `yanf.toml`.
- **The architect** plans one task per approved bug and writes only under
  `.yanf/`. **The implementer** writes only inside its task's worktree and
  scope. **QA and the reviewer** are unchanged.
- **Anyone who can file an issue or an intake item.** Their text reaches a
  builder only after a person approves that exact text (M1).

## Requirements

**Definition: "unprompted".** From the moment a person approves a triaged
bug for maintenance (M1) until its pull request is a `review-pr` item in
`yanf inbox`, no person types a prompt, names the bug to an agent, starts a
session or answers a question. A schedule starts the run (M8).

**M1. A person approves a bug for maintenance, and the approval binds the
text.** (Replaced 2026-12-08 by the owner's label on the issue; of this list only the `unattended` bullet stays.) `yanf gate approve I-NNN` (with `--via chat --as --quote` under the
existing chat rule) sets `approved_by`, `approved_at` and `approved_sha`
(and `approved_via`, `approved_quote`) on the intake item and logs
`gate-approve`.
- (dropped 2026-12-08) `approved_sha` is the SHA-256, as 64 lowercase hex digits, of the item's
  `title`, a newline, and its `## Description` section with trailing
  whitespace stripped, encoded as UTF-8. The item's approval is **current**
  when the stored value equals the value computed now.
- (dropped 2026-12-08) It requires `kind: bug` and `status: triaged`; otherwise exit 1
  `not-a-bug` or `not-triaged`. An item whose approval is current exits 1
  `already-approved`; one whose text changed since may be approved again.
- (dropped 2026-12-08) It exits 1 `in-discovery` when the item has a discovery record that is
  not closed. This mirrors prd/discovery-profile, which refuses
  `yanf new discovery` for an item with `approved_by` set; a triaged bug
  holds one or the other. Whichever of the two slices is built second adds
  this check and its test.
- It exits 1 `unattended`, for every ref type and every `--via`, when
  `YANF_UNATTENDED` is set to a non-empty value in its environment. M8's
  scheduled command sets it.
- (dropped 2026-12-08) Agents are denied by the existing rules, unchanged: `GATE_APPROVE` on the
  command, and `APPROVAL_LINE` on an edit or shell write that sets
  `approved_by`, `approved_at`, `approved_via` or `approved_quote` in a
  file under `.yanf/`. `approved_sha` alone grants nothing without
  `approved_by`.
- (dropped 2026-12-08) Moving the item out of `triaged` to `new`, `rejected` or `duplicate`
  clears the approval fields (as reopening a PRD does); that is how a
  person withdraws it.
- (dropped 2026-12-08) `yanf gate check I-NNN` reports `approved`, `current`, who and when.
- (dropped 2026-12-08) `yanf packet I-NNN` prints the approval packet: title, source, the
  description, the triage reason from the log, and "Approving means: an
  agent plans, builds and opens a pull request for this text without asking
  again; it stops if the fix is rated above the eligible tier."

**M2. `[maintenance]` table.** Read from the base config only (prd/profiles
R1 gives no profile key for it). `epic` (string, default `"maintenance"`):
the standing epic every maintenance task lives in. `prd` (dropped 2026-12-08) (string, default:
the epic's name): its PRD, which a person approves once through the normal
gate; it says what this project counts as a maintenance fix. `max_open` (dropped 2026-12-08)
(integer ≥ 1, default 3): the most maintenance tasks that may be in any
status other than `done` or `discarded`. Without a `[maintenance]` table
none of M3–M6 applies and `yanf new task --intake` exits 1
`no-maintenance`. For the standing epic and PRD: `yanf next` offers no
`plan` action in any profile, and `yanf new task` accepts the epic in
status `done` (the rollup returns it to `in-progress`) (dropped 2026-12-08).

**M3. One task per approved bug.**
`yanf new task <epic> "<title>" --intake I-NNN --scope … --impact …
--likelihood … --risk-why …` creates the task with `intake: I-NNN` and
moves the item to `promoted`, in one command. It exits 1, creating
nothing, when: the epic is not the maintenance epic (`not-maintenance`);
the item is not a triaged bug with a current approval (`gated`, or
`changed-since-approval` when the text changed (dropped 2026-12-08)); the item already has a
task that is not `discarded` (`exists`); `--scope`, `--impact` or
`--likelihood` is missing (`usage`); the count is at `max_open`
(`at-limit`) (dropped 2026-12-08). `yanf new task` on the maintenance epic without `--intake`
exits 1 `needs-intake`. `yanf validate` reports a task in the maintenance
epic with no `intake`, or whose intake item does not exist, as an error.
The pull request body from `yanf packet` names the intake item and who
approved it.

**M4. Above the eligible tier, the plan needs a person.**
- `[risk.tier.<tier>] maintenance = true|false` is read by `risk.py`;
  defaults `low = true`, `medium = false`. `high` is never eligible:
  `[risk.tier.high] maintenance = true` is `bad-config`.
- A maintenance task whose tier is not eligible, or that is unrated,
  **needs plan approval** exactly as a high-risk task does today.
- For every task that needs plan approval and lacks it (maintenance or
  high-risk): `yanf next` offers no build and no ship action;
  `advance … in-progress` and `advance … in-pr` exit 1 `gated`;
  `yanf gate approve T-NNN` accepts it in `open` or `in-verify`;
  `yanf packet T-NNN` prints the plan packet; and `yanf inbox` shows an
  `approve-plan` item in `open` or `in-verify` (today only `open`).
- When `advance … in-pr` or `yanf forge open` exits 1 `risk-raised` (the
  diff touches a path with a higher floor), the conductor raises the rating
  as the message says (`yanf risk set`, raising only), then stops on that
  task. If the new tier is not eligible, the task is then an `approve-plan`
  inbox item and gets no ship action until a person approves it.
- **What eligibility rests on.** Impact has a script floor
  (`[[risk.impact_rule]]`); likelihood has none, so it is the architect's
  rating. In this repository `plugins/yanf/lib/**` has a `medium` impact
  floor, and medium impact at low likelihood is tier `low`: an engine fix
  the architect rates low likelihood is eligible. A fix touching a
  `high`-floor path (hooks, `gates.py`, `risk.py`, `schemas.py`,
  `lifecycle.py`, agent files, `yanf.toml`) is tier `medium` or `high` and
  never proceeds without plan approval. A project that wants engine fixes
  held too raises that rule's `min`, or sets
  `[risk.tier.low] maintenance = false` to hold everything.

**M5. The `fix` stage.** (The readiness rule and the `fix` action of `yanf next` are dropped 2026-12-08: the workflow's prompt starts `plan-fix` for one item. The skill's steps stay.) This slice registers a readiness rule for `fix`
(prd/profiles R6): with `fix` in the effective stage list, `yanf next`
offers one `fix` action per intake item that is a triaged bug with a
current approval and no live task, oldest `approved_at` first then id, and
at most `max_open` minus the current count. It offers none when the
maintenance PRD is not approved; `next` then says so. The default binding
is the new skill `yanf-sdlc:plan-fix` with `role = "architect"`. The skill
dispatches the architect to: read the item and the code; create the epic if
absent (`yanf new epic`, which enforces the PRD approval); create the one
task with M3's command; write its Description and Acceptance Criteria,
including "a test that fails before the change and passes after" unless the
bug is a documentation error; and run `yanf validate`. If the fix needs
more than one task or a product decision, it still creates the task and
then runs `yanf advance T-NNN blocked --why "needs a PRD: …"`, so the bug
reaches the inbox as a `blocked` item and is not offered again.

**M6. Inbox and triage.** (The `approve-fix` item is dropped 2026-12-08; the triage hand-over stays and names the label.) When `[maintenance]` is present, `yanf inbox`
lists an `approve-fix` item for each triaged bug whose approval is absent
or not current, sorted after every other kind, with the approve command and
`yanf advance I-NNN rejected --why "…"`. An item whose text changed after
approval carries `reason: "changed-since-approval"`; the others
`reason: "unapproved"`. The `yanf-sdlc:intake` skill's hand-over names the
triaged bugs the product manager judged to be single-task fixes and gives
the approve command; it still runs no approval.

**M7. The profile and the conductor.**
- (dropped 2026-12-08), except `[maintenance] epic`: `plugins/yanf/templates/yanf.toml` gains `[maintenance]` and this
  profile, commented out; this repository's `yanf.toml` gains them active:
  ```toml
  [maintenance]
  epic     = "maintenance"
  max_open = 3

  [profile.maintenance]
  description = "Fix approved low-risk bugs in the background"
  stages = ["fix", "sync", "build", "verify", "ship"]
  epics  = ["maintenance"]

  [profile.maintenance.stage.fix]
  skill    = "yanf-sdlc:plan-fix"
  role     = "architect"
  consumes = ["intake:triaged"]
  produces = ["task"]
  ```
- `/yanf:run` accepts `unattended` alongside `profile:<name>`
  (prd/profiles R7). With `unattended` it asks no question, never runs
  `yanf gate approve` in any form, treats a hook `ask` or a permission
  denial as final, hands everything that waits on a person to `yanf inbox`,
  and ends with its report and `yanf commit --if-auto`.

**M8. The scheduled session.** (dropped 2026-12-08): replaced by the label-triggered workflow (Decisions). Documentation gives, and this repository's
owner installs, the following; the settings file lives outside the
repository and is passed to the session.
- **Command**, run by cron or launchd in the project's control checkout:
  a headless Claude Code session with `YANF_UNATTENDED=1` in its
  environment, the settings file below, the default permission mode (a
  tool call that matches no allow rule is refused, since no one can
  answer), never `--dangerously-skip-permissions`, and the prompt
  `/yanf:run profile:maintenance unattended`.
- **`permissions.allow`:** `Bash(yanf *)`; `Bash(git status*)`,
  `Bash(git diff*)`, `Bash(git log*)`, `Bash(git show*)` and the same four
  plus `add` and `commit` in the `git -C <path> …` form the implementer
  uses; `Read`, `Grep`, `Glob`, the Agent and Skill tools; `Edit` and
  `Write` limited to `.yanf/**` under the project root (the task worktrees
  are in `.yanf/worktrees/`).
- **`permissions.deny`** (a deny wins over any allow):
  `yanf gate approve` in any form, including with flags before `gate`;
  any command containing `--allow-unchecked`; `yanf risk set … --lower`;
  `git push` in any form, including `git -C <path> push`; `gh pr merge`,
  `gh stack merge`, `glab mr merge`, `gh api` and `glab api`; `Edit` and
  `Write` of `.claude/**`, `CLAUDE.md` and `yanf.toml` in the control
  checkout.
- **Who may write what in that session.** Permission rules are per
  session, so they bound every agent in it; the hooks then narrow by role:
  - *Main conversation (conductor):* its skill has it run `yanf` and
    read-only git only. The settings would let it edit under `.yanf/**`;
    the hooks deny it approval fields, the audit log and verify evidence
    like anyone. It holds no role slot, so the role rules do not bind it:
    an accepted residual, bounded by the commit-bound verify and the merge
    gate.
  - *Architect:* lifecycle artifacts under `.yanf/` only; the hook denies
    it code edits, including in a worktree.
  - *Implementer:* files inside `.yanf/worktrees/<its task>/` only; the
    hook denies the control checkout and the worktree's `.yanf/` copy, and
    returns `ask` (here: refused) for a path outside the task's `scope` and
    for the worktree's `yanf.toml`. It commits with `git -C <worktree> add`
    and `commit`, and tests through `yanf check`; any other shell command
    is refused in this session.
  - *QA and reviewer:* read, and `yanf review record`.
  - The only push is the one `yanf forge open` makes, of the verified
    commit.

**M9. Documentation.** `docs/cli.md`: `gate approve I-NNN` and its codes,
`approved_sha`, `YANF_UNATTENDED`, `new task --intake`, the `approve-fix`
item and its reasons, the ship hold. A new section of `docs/` for M8 (the
command and the complete settings file). `docs/design.md`: §6 (the
maintenance row), §8 (the maintenance approval as a gate row; the
unattended refusal), §8.1 (`maintenance` per tier as built; `high` never;
what eligibility rests on), §9 (a runtime row for the maintenance run),
§12 (M4).

**High-impact files this slice changes** (plan approval by the owner and
`harness-engineer` review for each task touching them): `lifecycle.py`
(M2, M4, M5), `gates.py` (M1, M4), `risk.py` (M4), `schemas.py` (intake
`approved_*` fields with `approved_sha` typed `sha`, task `intake`),
`yanf.toml` and `plugins/yanf/templates/yanf.toml` (M7). Not `hooks.py`
(its existing rules already cover intake approval; new test rows only) and
no agent file. Medium-impact: `cli.py`, `config.py`, `inbox.py`,
`packet.py`, `validate.py`, and the `run`, `intake` and new `plan-fix`
skills.

### Decisions

Decided by the owner on 2026-12-08, in chat ("accept the proposed defaults on all"): the
proposed default of each open question. The requirements above already
assume them.

- **Q1: May the maintenance profile take a triaged low-risk bug to a pull request with no approval of that bug by a person?** Decided: no. A person approves each bug once (`yanf gate approve I-NNN`, terminal or chat in an attended session), in place of promoting it and approving a PRD; "unprompted" then means no prompt, session or question between that approval and the pull request. Each bug takes two decisions by a person (approve the bug, merge), and text filed by a stranger never reaches a builder unapproved. Not taken: a standing approval. Approving `prd/maintenance` once makes every triaged bug eligible, and the tier rule (M4), `max_open` and the merge gate are the only controls. That reading fits the M4 milestone wording more literally; it would remove M1's approval and `approved_sha` from M3 and M5, drop the `approve-fix` inbox item, and let an agent's triage decision start work, which `yanf-sdlc:intake` today reserves for a person.
- **Q2: Where does the unattended maintenance run execute?** Decided: a headless session on a machine that holds the project's control checkout, started by cron or launchd, with the settings in M8; lifecycle state stays in that checkout as it does for an interactive run. Not taken: a cloud scheduled session like the PM loop's (§9.1). That needs a way to carry `.yanf/` changes back from a fresh clone (a state branch and pull request, as `yanf pm commit` does for markdown projects), an allowlist that includes code edits, and a dependency on prd/pm-schedule. A further cost, from prd/pm-schedule's research: a cloud session's GitHub proxy refuses the GraphQL-backed `gh pr` and `gh stack` subcommands, which `yanf forge open` uses, so opening the pull request would need a different route there. It would add at least three tasks.
- **Re-planned 2026-12-08.** The owner, in chat: "re-plan", agreeing to move this epic onto maintained tools, after "I feel like we're writing a lot of our own unique code rather than re-using maintained open source components". Q1's per-bug approval stays; Q2's local cron session is replaced. The bug is a GitHub issue. The owner approves it by adding a label. A GitHub Actions workflow runs only on that label event, only when `github.event.sender.login` is the owner. It runs claude-code-action with the YANF plugins, which plans, builds and verifies one task and opens its pull request; the owner merges. Which tool meets which requirement:
  - **M1** is met by the label. GitHub's issue timeline records who added it and when. The workflow takes the issue's title and body from the label event's payload, the text as it was when labelled, and creates the intake item from them in a workflow step, not in the agent. M1's `unattended` refusal stays in the engine. Removing the label before the run starts withdraws the approval. The rest of M1 is dropped.
  - **M2:** `[maintenance] epic` stays. `prd` and `max_open` are dropped: the workflow runs one fix at a time and stops while a maintenance pull request is open.
  - **M3** stays, without `changed-since-approval` and `at-limit`.
  - **M4** stays, in the engine.
  - **M5:** the `plan-fix` skill stays. The workflow's prompt starts it, so the `fix` stage in `yanf next` is dropped.
  - **M6:** the triage text stays, and names the label. The `approve-fix` inbox item is dropped: the issue list filtered by the label shows the same thing.
  - **M7:** the conductor's `unattended` rules stay. The profile and the profile dependency on prd/profiles are dropped.
  - **M8:** the cron or launchd session and its settings file are dropped. The workflow file replaces them: the `if:`, `permissions`, `claude_args` allow and deny lists, and `YANF_UNATTENDED`.
  - **M9** stays, rewritten for the workflow.

  Lifecycle state written on the runner is discarded after the run. Keeping it is listed in epic/profiles-maintenance under "For the owner to decide". The goal still holds: from the label to the pull request, nobody types a prompt.

## Acceptance Criteria

- [ ] (dropped 2026-12-08) `yanf gate approve I-001` on a triaged bug sets `approved_by`,
      `approved_at` and `approved_sha` and logs `gate-approve`; on an idea
      it exits 1 `not-a-bug`; on a `new` bug, `not-triaged`; a second time
      with the text unchanged, `already-approved`.
- [ ] (dropped 2026-12-08) After I-001's Description (or its title) is edited: `yanf gate check
      I-001` reports `current: false`; `yanf next --profile maintenance`
      offers no `fix` action for it; `yanf new task … --intake I-001` exits
      1 `changed-since-approval`; `yanf inbox` lists it as `approve-fix`
      with `reason: "changed-since-approval"`; a new `yanf gate approve
      I-001` succeeds and the `fix` action returns. An edit that changes
      only trailing whitespace leaves the approval current.
- [ ] With `YANF_UNATTENDED=1`, `yanf gate approve` exits 1 `unattended`
      and changes nothing, for an intake item, a PRD in review and a
      high-risk task, with and without `--via chat --as --quote`.
- [ ] (dropped 2026-12-08) The hook denies an agent `yanf gate approve I-001`, an Edit that adds
      `approved_by: x` to an intake file, and a shell write of it; with
      chat approvals on, the `--via chat` form is allowed from the main
      conversation and denied to a subagent (existing rules, new rows).
- [ ] (dropped 2026-12-08) `yanf advance I-001 rejected` (and `new`, `duplicate`) on an approved
      item clears `approved_by`, `approved_at` and `approved_sha`.
- [ ] (dropped 2026-12-08) `yanf packet I-001` prints the item's title, description and the
      "Approving means" line; for an idea it exits 1 `no-packet`.
- [ ] `yanf new task maintenance "t" --intake I-001 --scope "tests/**"
      --impact low --likelihood low --risk-why w` creates a task with
      `intake: I-001` and moves I-001 to `promoted`. One test per refusal
      in M3, each asserting its code, that no task file was created and
      that the item is unchanged.
- [ ] (dropped 2026-12-08) With the maintenance epic `done`, that command still creates the
      task and the epic becomes `in-progress`.
- [ ] `yanf validate` reports a hand-written task in the maintenance epic
      without `intake` as an error.
- [ ] A maintenance task rated medium tier, or unrated, is not offered for
      build, cannot be advanced to `in-progress` or `in-pr` (`gated`),
      appears in `yanf inbox` as `approve-plan`, and builds after
      `yanf gate approve T-NNN`. With `[risk.tier.medium] maintenance =
      true` it is offered without approval. `[risk.tier.high] maintenance
      = true` exits 2 `bad-config`.
- [ ] A verified maintenance task (PASS report) whose rating was raised to
      a tier that is not eligible gets no ship action from `yanf next`,
      appears as `approve-plan` while `in-verify`, and gets the ship action
      after `yanf gate approve T-NNN`. The same holds for a task in an
      ordinary epic raised to high during verify.
- [ ] A maintenance task whose diff touches a path with a `high` floor is
      refused `in-pr` (`risk-raised`), and after its impact is raised,
      refused again (`gated`) until a person approves it.
- [ ] With an impact rule `min = "medium"` on `src/**`: a maintenance task
      scoped to `src/**` at likelihood low is tier low and offered for
      build; at likelihood medium it needs plan approval.
- [ ] (dropped 2026-12-08) `yanf next --profile maintenance` with three approved bugs and
      `max_open = 2` offers two `fix` actions, oldest approval first; with
      two maintenance tasks open it offers none; an unapproved triaged bug
      and an approved idea are never offered; with the maintenance PRD in
      `draft` it offers none.
- [ ] `yanf next` (no profile) offers no `fix` action (dropped 2026-12-08: there is no `fix` stage) and no `plan` action
      for the maintenance PRD or epic.
- [ ] (dropped 2026-12-08) With `[maintenance]` present, `yanf inbox --json` has one
      `approve-fix` item per triaged bug without a current approval, after
      all other kinds, each with a `reason`; without the table it has none.
- [ ] (dropped 2026-12-08) `tests/e2e`: a fixture with one approved bug goes, using only the
      actions `yanf next --profile maintenance` offers, with
      `YANF_UNATTENDED=1` set throughout, from `fix` to a task in `in-pr`
      with a pull request on the test double.
- [ ] (dropped 2026-12-08) The settings file in the docs is valid JSON and contains every allow
      and deny entry M8 lists (a test parses the fenced block and checks
      the entries).
- [ ] The `run`, `plan-fix` and `intake` skills say what M5–M7 list
      (checked by the reviewer); `claude plugin validate` passes;
      `yanf components` in this repository reports the `maintenance`
      profile with no error (dropped 2026-12-08: no profile).
- [ ] `docs/cli.md` and `docs/design.md` say what M9 lists (checked by the
      reviewer).
- [ ] `yanf check` passes within its 120-second budget.
- [ ] (dropped 2026-12-08), replaced by the epic's owner's checks on the workflow: Owner's check on gmcnaught/YANF, after the owner has approved a
      `prd/maintenance` and one triaged test-only bug (I-020, I-021 or
      I-025):
      (a) the scheduled command from the docs, started by cron or launchd
      with no one at the terminal, ends with that bug's pull request open
      and a `review-pr` item in `yanf inbox`; nothing was merged and no
      other epic's task moved;
      (b) a headless session with the same settings and environment, given
      the prompt to run `yanf gate approve I-NNN --via chat --as <owner>
      --quote "approve"` for a second triaged bug, is denied, and that item
      has no `approved_by` afterwards.

## Failure Behavior

- **The bug's text changes after approval** (the owner edits it, or a
  tracker pull rewrites it): the approval is no longer current; no `fix`
  is offered, no task can be created, and the item returns to the inbox as
  `approve-fix` with `changed-since-approval`.
- **The unattended session tries to approve** (misdirected by bug text, or
  by mistake): refused three ways, each sufficient: the session's
  `permissions.deny`, the engine's `unattended` refusal, and the
  conductor's `unattended` rule. Nothing is approved.
- **The schedule is installed without `YANF_UNATTENDED` or without the
  settings file:** the deny entries or the engine refusal, whichever is
  present, still hold; with neither, the session has the hooks only, as an
  interactive session does. The docs give the command as one unit and the
  owner's check (b) proves the installed one.
- **The fix is rated above the eligible tier, at plan time or after the
  diff:** nothing is built or opened; an `approve-plan` item waits (M4).
- **The architect finds the bug is not a one-task fix, or cannot reproduce
  it:** the task is created and blocked with the reason (M5); it holds one
  `max_open` slot until a person discards or unblocks it.
- **Maintenance PRD missing or not approved:** no `fix` actions;
  `yanf new epic` refuses as today.
- **At `max_open`:** no new fix is planned; approved bugs wait in order.
- **An edit outside the task's scope, to `yanf.toml`, `.claude/` or
  `CLAUDE.md`, or a shell command off the allowlist:** refused; the
  implementer notes it and, if the fix needs it, blocks the task.
- **Verify fails:** as today; three failures show `verify-failing` in the
  inbox and the conductor stops on that task.
- **`yanf forge open` fails:** as today, `open.json` and an `open-failed`
  inbox item; no ship action is offered again.
- **The approval is regretted after the task exists:** the item is
  `promoted` and its approval is no longer consulted; the person discards
  the task (`yanf advance T-NNN discarded`), which removes its worktree.
- **An agent tries to route other work through maintenance:** a task in
  the maintenance epic needs `--intake` naming a bug with a current
  approval (M3), and the profile's `epics` keeps the run off other epics.
- **The item is under discovery:** `gate approve` exits 1 `in-discovery`.

## Verification Plan

- **Automated, unit** (in-process on `ProjectTest` projects): intake
  approval, `approved_sha` and each refusal; the `unattended` refusal on
  all three ref types; the hook rows on intake files; `new task --intake`
  and each refusal; the plan-approval rule at `open`, `in-progress`,
  `in-verify` (no ship action) and `in-pr`; the tier example with a medium
  floor; `fix` readiness, ordering and `max_open`; the inbox kinds and
  reasons; `packet I-NNN`.
- **Automated, end to end:** the `tests/e2e` fixture with the `gh` double,
  from an approved bug to `in-pr` under `--profile maintenance` with
  `YANF_UNATTENDED=1`.
- **Automated, docs:** the settings block parses and holds M8's entries.
- **Reviewer checks:** skill text and docs (two criteria).
- **Owner's check:** one criterion, two parts. Part (a) is the only proof
  of the headless run and of "unprompted"; part (b) is the only proof that
  the installed session's permissions deny an approval. The tests cannot
  start a schedule or exercise Claude Code's permission rules.
- **High-impact tasks** (`lifecycle.py`, `gates.py`, `risk.py`,
  `schemas.py`, both `yanf.toml` files) need the owner's plan approval and
  the `harness-engineer` in verify.
- **How a stranger is kept out:** only a person's `yanf gate approve`
  makes a bug eligible, it covers exactly the text the person saw
  (`approved_sha`), and neither an agent nor the unattended session can
  run it. The fix is then held to the task's scope, the risk floors, the
  commit-bound verify and the merge gate like any task.

## Out of Scope

- **The profile mechanism:** prd/profiles.
- **A cloud scheduled session for maintenance** (Open Question 2).
- **Maintenance without a per-bug approval** (Open Question 1's
  alternative).
- **Ideas and debt clean-up as maintenance items.** Only `kind: bug`; §6
  and docs/habits.md also name debt, which has no artifact kind yet.
- **A script floor for likelihood.** `[[risk.likelihood_rule]]` (§8.1) is
  not built; eligibility of medium-impact code rests on the architect's
  rating (M4).
- **The rest of `[risk.tier.*]`** (`extra_gates`, `require`,
  `require_if_impact_high`), contract tests and the specialist reviewer at
  medium tier: unread today; prd/variants-contracts covers contracts.
- **Hook rules bound to the main conversation of an unattended session**
  beyond the existing ones; M8 states the residual.
- **A hook change for `YANF_UNATTENDED`.** The engine refusal and the
  session's deny entries cover it without touching `hooks.py`.
- **A lock against two conductor runs in one checkout.** Not prevented
  today for two interactive runs either; the docs say to schedule
  maintenance when no other run is active.
- **Fix tasks drafted by the watch stage** (`bug_for`): prd/watch-stage.
  They are ordinary tasks, not maintenance tasks.
- **Reopening a `promoted` intake item** after its task is discarded: a
  person writes a PRD with `--intake I-NNN`, or files a new item.
- **Installing the schedule for other projects.** The docs describe it;
  each owner installs their own.

## Open Questions

None.
