---
name: discovery-profile
title: "Discovery profile: prototype first, then write the PRD from what was learned"
status: approved
created: 2026-12-08T17:34:28Z
updated: 2026-12-08T19:40:55Z
approved_by: Grant McNaught
approved_at: 2026-12-08T19:40:55Z
approved_via: chat
approved_quote: approve all 13 PRDs
---

# PRD: Discovery profile: prototype first, then write the PRD from what was learned

## Summary

Part of M5 (design §12), for the owner of a YANF project who has a triaged
intake item and can't yet write its PRD because a question is open that only
running code answers ("can the forge API give us this?", "is this approach
workable in 200 lines?"). Design §6 names the answer in one table row:
`[profile.discovery]`, "build a throwaway prototype, then write the PRD from
what you learned". Nothing else defines it. This PRD defines it: a
`discovery` artifact keyed by the intake item, which holds the question and
the findings; a prototype worktree and branch that `yanf start --prototype`
creates and `yanf discard` deletes; hook and engine rules that deny an
agent the direct ways to push the prototype branch or open a pull request
for it (residuals are listed in Failure Behavior), and that keep the PRD's
epic from being planned while the prototype exists; and the `discover` stage, skill and profile
table. The PRD that follows is an ordinary draft: it goes through PRD
approval, and its code is built from the base branch through plan, build,
verify and the merge gate. Depends on prd/profiles for
`[profile.<name>]` tables in `yanf.toml` and per-run selection of a profile
(interface in R9). Why now: M5 lists the profile, and the sibling slice
that makes profiles exist is being specified at the same time.

## Problem

- **The row in design §6 has nothing behind it.** `Config`
  (`plugins/yanf/lib/yanf/config.py`) reads `[lifecycle].stages` and
  `[stage.<name>]` only; there is no `profile` key. `lifecycle.next_actions`
  knows seven stage names and none is a discovery stage. `SCHEMAS`
  (`schemas.py`) has no artifact that could carry findings.
- **`yanf start` builds tasks only.** `cmd_start` (`cli.py`) exits with
  `bad-type` for anything but a task, and a task needs an epic, which
  `cmd_new` refuses to create until the PRD is approved (`gated`). So
  exploratory code today has two routes: write it outside YANF in the
  control checkout (the `_edit` hook denies that to builder roles and
  nothing records what was learned), or get a PRD approved first, which is
  the commitment the prototype was meant to inform.
- **`yanf discard` is in the design's command table (§4: "Drop a task or
  prototype branch and mark its records discarded") and is not built.** It
  is not in `cli.COMMANDS`, `components.KNOWN_SCRIPTS` or
  `PLANNED_SCRIPTS`.
- **Nothing stops a prototype branch from being pushed.** The push rule
  (`hooks._refspec_violation`) allows
  `git push origin refs/heads/B:refs/heads/B` for any `B` that is not a
  protected branch, and `BASH_RULES` has no rule for `gh pr create`. An
  agent holding a prototype branch can push it and open a pull request
  without a PRD, a task or a verify report. The merge would still need a
  person (branch protection, §8), but the person would be looking at a pull
  request that skipped PRD approval and verify.
- **Evidence.** No user report or metric exists for this; the profile has
  never been available. The evidence is the design (§6, §12 M5), intake
  I-003, and the code named above.

## Users

- **The project owner.** Chooses which intake item gets a prototype and
  states the question. Reads the findings, can run the prototype in its
  worktree, decides whether a PRD is written, and approves that PRD as
  today. Can discard a prototype at any time.
- **The conductor (`/yanf:run`) with the discovery profile selected.** May
  create a discovery record when the owner names the item, start the
  prototype, dispatch the builder, and discard. It is denied pushing the
  prototype branch by name or from its worktree and opening a pull request
  for it (R7), cannot approve the PRD, and cannot plan an epic while the
  prototype exists.
- **The builder agent (the `implementer` slot).** Edits code only inside
  the prototype worktree, and writes the findings into the discovery
  record. It is not held to `yanf check`; the prototype is not verified.
- **The product manager role.** Writes the PRD draft from the discovery
  record. Reads the prototype; never copies it into the PRD as a design.
- **Runs without the profile (default, scheduled, maintenance).** Never
  offered a `discover` action. The commands themselves (`yanf new
  discovery`, `yanf start --prototype`) are not denied to them: that a
  discovery starts only at the owner's word is skill text (Decision Q3).
- **Anyone with access to the code host.** Discovery records are not
  synced to the tracker, and YANF itself never pushes a prototype branch.

## Requirements

**R1. The `discovery` artifact.** `schemas.py` gains type `discovery`, at
`.yanf/discoveries/<I-NNN>.md`, ref `discovery/<I-NNN>`. One record per
intake item, named by the intake id.
- Required frontmatter: `intake`, `title`, `status`, `created`, `updated`.
  Optional, written only by `yanf`: `branch`, `base`, `started`,
  `reported`, `commit` (type `sha`; the prototype branch's tip when it was
  last reported or discarded), `discard_why`.
- Status: `open` (question recorded) → `prototyping` → `reported` →
  `closed`; `discarded` from `open` or `prototyping`. Transitions:
  `open` → `prototyping`, `discarded`; `prototyping` → `reported`,
  `discarded`; `reported` → `prototyping`, `closed`; `closed` → none;
  `discarded` → `open`.
- `prototyping` is entered only by `yanf start --prototype` (R3); `closed`
  and `discarded` only by `yanf discard` (R5). `yanf advance` to any of the
  three exits 1 with `use-start` or `use-discard` and names the command.
- Sections: `Question`, `Prototype` (what was built and the command that
  runs it), `Findings` (a numbered list; each finding names its evidence: a
  command and its output, a file in the prototype, or a measurement),
  `Not Learned` (what the prototype did not answer, and each shortcut it
  took that a real build cannot), `Recommendation` (one of "write the
  PRD", "write the PRD with this change: …", "drop", and one sentence
  why). All five must have content, with no placeholder markers, for
  `reported` and `closed`; only `Question` for `open` and `prototyping`.
- `Repo.scan`, `path_for`, `normalize_ref`, `yanf show` and `yanf validate`
  handle the type. `yanf commit` already covers it (`statecommit.PATHS`
  is `.yanf`).

**R2. `yanf new discovery <I-NNN> --question "<text>"`.** The intake item
must exist and be `triaged`; otherwise exit 1 `bad-state`. An intake item
with `approved_by` set (prd/profiles-maintenance's approval of an item for
the maintenance profile) is also `bad-state`, so one item is never on both
paths; the message names the field. `--question` is
required and non-empty (exit 2 `usage`). A record for that item already
existing is `exists` (exit 2, as other `yanf new` kinds). The title is the
intake item's title. The intake item's status does not change. The result's
`next` is `yanf start <I-NNN> --prototype`.

**R3. `yanf start <I-NNN> --prototype`** (also accepts
`discovery/<I-NNN>`).
- The record must be `open`, or `prototyping`/`reported` (the existing
  worktree is reused and `created` is false; from `reported` the status
  returns to `prototyping`). Any other status: exit 1 `bad-state`.
- Creates a git worktree at `.yanf/worktrees/<I-NNN>` on a new local branch
  `yanf-proto/<I-NNN>`, from the project's base branch
  (`Config.base_branch`). `--base` with `--prototype` is exit 2 `usage`.
  The branch name cannot collide with a task branch (`yanf/<epic>/<T-NNN>`).
- Sets `status: prototyping`, `branch`, `base`, `started`; logs the move.
  `branch` and `base` are a record for readers; no command reads them
  back (R5).
- Not a git repository: exit 1 `no-git`, as for tasks. Base branch absent
  locally: `no-base`. A worktree at that path on another branch:
  `worktree-mismatch`.
- `yanf start <I-NNN>` without `--prototype` stays `bad-type`. `yanf start
  <T-NNN> --prototype` is exit 2 `usage`.
- `yanf start <T-NNN> --base <b>` exits 2 `usage` when `<b>` is under
  `yanf-proto/`: a task is never built on a prototype branch.

**R4. Reporting.** `yanf advance discovery/<I-NNN> reported` requires the
five sections (R1), requires the prototype worktree to exist with no
uncommitted or untracked changes (else exit 1 `dirty-worktree`, listing up
to 10 paths), and writes `commit` (the branch tip, read from git, never
from an argument) and `reported`. No `yanf check`, verify report or risk
rating is required or recorded for a prototype.

**R5. `yanf discard discovery/<I-NNN> [--why "<text>"]`.** New
command, registered in `cli.COMMANDS` and `components.KNOWN_SCRIPTS`.
- What it removes is computed from the intake id in the ref, which must
  match `I-<digits>`: the worktree `.yanf/worktrees/<I-NNN>` and the local
  branch `yanf-proto/<I-NNN>`. It never reads a path or branch name from
  the record's frontmatter (an agent can edit that file), and it deletes
  no other branch or directory. When the worktree at that path has another
  branch checked out, exit 1 `worktree-mismatch` and nothing is removed.
- From `reported`: status becomes `closed`. From `open` or `prototyping`:
  status becomes `discarded`, and `--why` is required (exit 1
  `needs-reason` without it), stored as `discard_why`.
- Removes the worktree with force (uncommitted work in a throwaway
  prototype is lost; `data.uncommitted` gives the count of changed paths
  that were lost) and deletes the local branch (`git branch -D`). Before
  deleting, records the tip as `commit` and in the audit log, so the
  commit can be recovered by sha until git prunes it.
- Reads origin once for `refs/heads/yanf-proto/<I-NNN>` (through
  `hostcli`, as `lifecycle.origin_tip` does). `data.on_origin` is `true`,
  `false`, or `null` when origin could not be read. `true` adds a warning
  naming the branch for the person to delete on the host. The command
  never deletes or changes anything on a remote.
- Order: worktree, branch, then status. If a git step fails, exit 1 `git`
  with the status unchanged; running the command again finishes the job.
  On a record already `closed` or `discarded`: exit 0, nothing changes.
- A task ref is exit 2 `usage`, with a message naming
  `yanf advance <T-NNN> discarded`. Discarding tasks through this command
  is out of scope.
- A person or an agent may run it. It grants nothing: it only deletes a
  local branch that the other rules already keep from shipping.

**R6. The PRD is linked to the discovery, and planning waits for the
discard.**
- `yanf new prd <name> --intake <I-NNN>`: when `discovery/<I-NNN>` exists
  and is `reported` or `closed`, the PRD gets `discovery: <I-NNN>` in its
  frontmatter. When it is `open` or `prototyping`, exit 1
  `discovery-unreported`; `next` names the report and discard commands.
  When it is `discarded` or absent, the PRD is created as today, with no
  link.
- The PRD is an ordinary `draft`. `GATED`, `yanf gate approve`, the
  approval hook and `yanf advance` for PRDs are unchanged.
- `yanf new epic` for a PRD with `discovery: <I-NNN>` exits 1
  `prototype-live` unless that record is `closed`; `next` is
  `yanf discard discovery/<I-NNN>`. Since `yanf new task` needs the epic,
  no task of that PRD exists while its prototype branch or worktree does.
- `yanf packet prd/<name>` for a linked PRD adds a Discovery block: the
  record's ref and status, its `Findings` and `Recommendation` text, and
  the worktree path when it still exists. With `--json`:
  `data.discovery = {ref, status, worktree, findings, recommendation}`
  (`worktree` null when removed).

**R7. Hook rules (`hooks.py`)** (Decision Q2). What the two rules read:
the Bash command's text, as the existing push rule does (§8), plus one
more input, the `cwd` field of the hook payload, compared as a path. They
run no git and read no file. A prototype worktree is a path with the
components `.yanf/worktrees/I-<digits>` under the project root.
- **Push.** Inside the existing push check (which fails closed), a push
  that passes the existing form check is also denied when any of these
  holds:
  (a) a refspec's source or destination names a branch under
  `yanf-proto/` (case-folded, with or without `refs/heads/`);
  (b) the payload's `cwd`, or a `-C <path>` on that git call, resolves
  inside a prototype worktree;
  (c) the command text contains `worktrees/I-<digits>` anywhere (this
  covers `cd .yanf/worktrees/I-001 && git push …`, where the payload's
  `cwd` is still the directory the command started in).
  The deny message says prototypes are not pushed and names `yanf
  discard`.
- **Pull request.** `gh pr create`, `gh pr new`, `glab mr create` and
  `glab mr new` are denied when the command text contains `yanf-proto/`
  (case-insensitive) or `worktrees/I-<digits>`, or the payload's `cwd` is
  inside a prototype worktree. It also denies a pull request for another
  branch whose title or body contains either text; that false denial is
  accepted, as for the merge rule (§8). This rule fails open like the
  other `BASH_RULES`.
- Both apply to the main conversation and to every subagent. Existing
  rules are unchanged; no rule is removed or loosened. The edit hook
  already treats `.yanf/worktrees/<id>/` as a worktree: planning roles are
  denied edits there and `.yanf/` inside it is denied.
- **What the rules do not stop** (accepted; listed again in Failure
  Behavior): a push of the prototype's commit by sha from outside the
  worktree (`git push origin <sha>:refs/heads/x`; the existing rule
  checks destinations only, and the sha is in the record and the audit
  log); a `cd` into the worktree by a path the text rule can't match (a
  variable, or a relative path such as `cd I-001` from
  `.yanf/worktrees`), followed by a push from `HEAD`; a prototype branch
  renamed or copied to another local name; and the routes §8 already
  lists (script files, interpreters, the web session).
- **Engine refusals that hold whatever the hook does:** `yanf forge open`
  takes tasks only (`usage` for a discovery ref; a test pins it); `yanf
  start <T-NNN> --base yanf-proto/…` is refused (R3); `yanf discard`
  reports `on_origin` (R5); `yanf new epic` refuses while the prototype
  is live (R6).

**R8. `next` and `inbox`.**
- `lifecycle.next_actions`, when `discover` is in the effective stage
  list: one `discover` action per record in `open` ("prototype not
  started") or `prototyping` ("prototype in progress; findings not
  reported"), with the stage's bound component. With `discover` not in
  the list (the default lifecycle), no such action is ever offered.
- `discover` is registered in prd/profiles' set of stage names that have
  an engine readiness rule, so `yanf components --profile discovery`
  shows no `no readiness rule` warning for it.
- `yanf inbox` gains one kind, shown under every profile:
  `discovery-reported`, one per `reported` record. Its `why` gives the
  record's path and the worktree path; its action is `yanf new prd <name>
  --intake <I-NNN>` or `yanf discard discovery/<I-NNN>`, and when a linked
  PRD is already approved, the discard alone. It sorts after
  `approve-prd` and `approve-plan` and immediately before `approve-fix`
  (prd/profiles-maintenance's kind); where `approve-fix` does not exist
  yet, immediately before `restack-conflict`. Nothing is discarded
  automatically.

**R9. The profile.** Interface taken from prd/profiles; this slice reads
no profile internals, and follows that PRD where its spelling differs:
- `[profile.<name>]` has `stages` (the run's stage list) and a
  `description`; `[profile.<name>.stage.<stage>]` adds a stage or
  overrides a base stage's binding; a stage not overridden uses
  `[stage.<stage>]`.
- A profile cannot set `gate`, `consumes`, `produces` or `per` on a base
  stage. `discover` is not a base stage: it exists only in this profile's
  table, which is why that table may state its `consumes` and `produces`.
- A run selects a profile with `--profile <name>` on `yanf next` and
  `yanf components`, and `/yanf:run profile:<name>`. An unknown name is
  exit 2 `unknown-profile`.

This repository's `yanf.toml` gains the tables below, active.
`plugins/yanf/templates/yanf.toml` gains the same lines commented out.

```toml
[profile.discovery]
description = "Prototype an intake item to answer a question, then draft its PRD from the findings"
stages = ["discover", "define"]

[profile.discovery.stage.discover]
skill    = "yanf-sdlc:discover"
role     = "implementer"
consumes = ["discovery:open"]
produces = ["discovery:reported"]
```

The profile does not override `define`, so `gate = "human-approval"`
stays. It has no `plan`, `sync`, `build`, `verify` or `ship` stage: a run
under it offers no task, verify or pull request action. This slice adds
no other `yanf.toml` key.

**R10. Skills (`plugins/yanf-sdlc/skills/`).** No agent file changes.
- New `discover/SKILL.md`: for a `discover` action, run `yanf start
  <I-NNN> --prototype`, dispatch the agent bound to the stage's role into
  the worktree with the record's Question, and brief it to: write the
  least code that answers the question; commit in the worktree; never
  push; skip `yanf check`; fill the record's five sections with evidence
  for each finding; then `yanf advance discovery/<I-NNN> reported`. The
  skill then shows the findings and the worktree path to the user and
  stops. Creating the PRD is the user's decision.
- `intake/SKILL.md`: the ranked list may mark an item "prototype first"
  with the question to answer. Creating the record (`yanf new discovery`)
  is run only when the user names the item, as with promotion today.
- `write-prd/SKILL.md`: for a PRD with `discovery:`, read the record
  first; cite findings by number as evidence in Problem; turn each
  `Not Learned` item into an Open Question or an Out of Scope line;
  write requirements as behavior, never as "reuse the prototype's code".
- `plan-epic/SKILL.md`: on `prototype-live`, run the command in `next`,
  then continue.

**R11. Documentation.** `docs/cli.md`: `yanf new discovery`, `yanf start
--prototype`, `yanf discard`, the inbox kind and where it sorts, the two
hook rules with what they read and what they do not stop, the new error
codes. `docs/design.md`:
- §4: the `discard` row says what is built (discovery records only).
- §5: a `discovery` row.
- §6: the profile row points to this definition.
- §8, Merge row: after the push allowlist, one sentence for the prototype
  rule (R7 a–c) and one for the pull-request rule.
- §8, "Push guardrails are defense in depth": "It reads the command text
  only, runs no git" gains "except the prototype rule, which also reads
  the hook payload's `cwd`"; "No more per-push hardening is planned"
  gains "with one exception the owner decided on 2026-12-08: pushes and
  pull requests of prototype branches (prd/discovery-profile)"; the list
  of accepted residuals gains the three in R7 (push by sha, an unseen
  `cd`, a renamed branch).

**High-impact files this slice changes** (plan approval by the owner and
`harness-engineer` review for each task that touches them):
`plugins/yanf/lib/yanf/schemas.py` (R1), `plugins/yanf/lib/yanf/lifecycle.py`
(R1 transition rules, R4, R8), `plugins/yanf/lib/yanf/hooks.py` (R7),
`yanf.toml` (R9, active tables) and `plugins/yanf/templates/yanf.toml`
(R9, commented lines). Not changed: `gates.py`, `risk.py`,
`hooks/hooks.json`, any agent file, `CLAUDE.md`.

**Size: 8 tasks**, 4 of them high impact (1, 2, 5, 6):
1. The `discovery` type, validation and `yanf new discovery` (R1, R2;
   `schemas.py`).
2. `yanf start --prototype` and the `reported` transition (R3, R4;
   `lifecycle.py`).
3. `yanf discard` (R5).
4. The PRD link, the `yanf new epic` refusal and the packet block (R6).
5. The hook rules (R7; `hooks.py`).
6. `discover` in `next_actions` and the readiness set, the inbox kind,
   and the profile tables (R8, R9; `lifecycle.py`, both `yanf.toml`
   files).
7. Skills (R10).
8. Documentation (R11).

### Decisions

Decided by the owner on 2026-12-08, in chat ("accept the proposed defaults on the three drafts so far"): the
proposed default of each open question. The requirements above already
assume them.

- **Q1: When must the prototype be deleted: before the PRD goes to review,
  or before its epic is planned?** Decided: before planning (`yanf new
  epic` refuses with `prototype-live`), so the owner can run the prototype
  while deciding on the PRD. Not taken: before `in-review`; the rule
  moves into the PRD's `draft` → `in-review` transition, the packet's
  `worktree` is always null, and the owner approves from the written
  findings alone.
- **Q2: Add hook rules that deny pushing a prototype branch and opening a
  pull request for it (R7)?** Decided: yes; design §2.4 says rules that
  must hold are hooks, and without them an agent can push the branch
  today. It adds one high-impact `hooks.py` task, and the 2026-12-03
  decision said no more per-push hardening was planned. Not taken: no
  hook change; rely on `yanf forge open` taking tasks only, on the skill's
  instruction, and on branch protection. R7 and its criteria are removed,
  and a pushed prototype is caught only by discard's `on_origin` report.
- **Q3: Who may start a discovery?** Decided: only at the owner's word;
  the conductor runs `yanf new discovery` when the owner names the item,
  the rule is skill text (as promotion to a PRD is today), and no
  scheduled run selects the profile. Not taken: enforce it with a hook
  that denies agents `yanf new discovery` outside the main conversation,
  which adds to the `hooks.py` task; or let the PM loop raise a proposal
  to prototype an item, which needs prd/pm-proposals.

## Acceptance Criteria

- [ ] `yanf new discovery I-001 --question "…"` on a `triaged` item creates
      `.yanf/discoveries/I-001.md` with status `open` and the question in
      its Question section; on an item that is `new`, `rejected`,
      `duplicate` or `promoted` it exits 1 `bad-state` and creates no
      file; on a `triaged` item with `approved_by` set it exits 1
      `bad-state` and creates no file; without `--question` it exits 2;
      run twice, the second exits 2 `exists`.
- [ ] `yanf validate discovery/I-001` passes for an `open` record with
      only Question filled, and fails for a `reported` record with any of
      the five sections empty or holding a placeholder marker.
- [ ] `yanf advance discovery/I-001 prototyping` exits 1 `use-start`;
      `yanf advance discovery/I-001 closed` and `… discarded` exit 1
      `use-discard`; the record is unchanged in each case.
- [ ] In a git project, `yanf start I-001 --prototype` creates
      `.yanf/worktrees/I-001` on branch `yanf-proto/I-001` at the base
      branch's tip, sets `prototyping`, `branch`, `base` and `started`,
      and writes one audit log row. Run again, it exits 0 with
      `created: false`.
- [ ] `yanf start I-001` (no flag) exits 1 `bad-type`; `yanf start I-001
      --prototype --base x` and `yanf start T-001 --prototype` exit 2;
      `yanf start T-001 --base yanf-proto/I-001` exits 2 and creates no
      worktree.
- [ ] `yanf advance discovery/I-001 reported` with an uncommitted or
      untracked file in the worktree exits 1 `dirty-worktree`; with a
      clean worktree and five filled sections it succeeds and `commit`
      equals `git rev-parse yanf-proto/I-001`.
- [ ] `yanf discard discovery/I-001` on a `reported` record removes the
      worktree directory and the local branch, sets `closed`, keeps
      `commit`, and logs the sha. On a `prototyping` record without
      `--why` it exits 1 `needs-reason` and removes nothing; with `--why`
      it sets `discarded` and `discard_why`. Run again on either, it
      exits 0 and changes nothing.
- [ ] A record for I-001 whose frontmatter was edited to `branch: main`
      (and, in a second case, to `branch: yanf/epic/T-001`) is discarded:
      only `yanf-proto/I-001` and `.yanf/worktrees/I-001` are removed;
      `main` and the task branch still exist at the same commits.
- [ ] With `.yanf/worktrees/I-001` checked out on another branch, discard
      exits 1 `worktree-mismatch` and removes nothing.
- [ ] With a worktree holding 2 uncommitted paths, `yanf discard … --why
      x` succeeds and `data.uncommitted` is 2.
- [ ] With origin (a local bare repository in the test) holding
      `refs/heads/yanf-proto/I-001`, discard reports `on_origin: true`
      with a warning, and origin's ref is still there afterwards; with no
      such ref, `on_origin: false`; with an unreachable origin,
      `on_origin: null`, a warning, exit 0 and the local discard done.
- [ ] When `git branch -D` fails (the test makes it fail), discard exits 1
      `git` with the status unchanged; a second run completes it.
- [ ] `yanf discard T-001` exits 2 `usage` and changes nothing.
- [ ] `yanf new prd p --intake I-001`: with the record `reported` or
      `closed`, the PRD has `discovery: I-001`; with it `open` or
      `prototyping`, exit 1 `discovery-unreported` and no PRD file; with
      it `discarded` or absent, a PRD with no `discovery` field.
- [ ] For an approved PRD with `discovery: I-001`, `yanf new epic` exits 1
      `prototype-live` while the record is `reported`, with `yanf discard
      discovery/I-001` in `next`, and succeeds once it is `closed`.
- [ ] A linked PRD cannot reach `approved` by `yanf advance` (still
      `gated`), and the hook still denies an agent `yanf gate approve
      prd/p` (existing tests, rerun with a linked PRD).
- [ ] `yanf packet prd/p --json` for a linked PRD has `data.discovery`
      with the record's ref, status, findings and recommendation, and
      `worktree` null after discard.
- [ ] Hook, push: each of these is denied, from the main conversation and
      from a subagent: `git push origin
      refs/heads/yanf-proto/I-001:refs/heads/yanf-proto/I-001`;
      `git push origin refs/heads/yanf-proto/I-001:refs/heads/feature`;
      `git push origin refs/heads/feature:refs/heads/YANF-PROTO/x`;
      `git push origin HEAD:refs/heads/feature` with the payload's `cwd`
      inside `.yanf/worktrees/I-001`; the same with
      `-C .yanf/worktrees/I-001` from the project root; and
      `cd .yanf/worktrees/I-001 && git push origin HEAD:refs/heads/feature`
      from the project root.
- [ ] Hook, known residual, pinned so a change is noticed: `git push
      origin <40-hex sha>:refs/heads/feature` from the project root is
      allowed, as it is today.
- [ ] Hook, push: `git push origin
      refs/heads/yanf/epic/T-001:refs/heads/yanf/epic/T-001` from the
      project root and from `.yanf/worktrees/T-001` is still allowed, and
      the existing `tests/test_hooks_push.py` cases pass unchanged.
- [ ] Hook, pull request: `gh pr create --head yanf-proto/I-001`,
      `gh pr new` and `glab mr create` run in `.yanf/worktrees/I-001`,
      and `glab mr new --source-branch yanf-proto/I-001` are denied;
      `gh pr create --head yanf/epic/T-001` from the project root is not.
- [ ] An internal error injected into the prototype part of the push
      check denies the push (fails closed).
- [ ] `yanf forge open discovery/I-001` exits 2 `usage` and makes no host
      call.
- [ ] With the profile selected, `yanf next --json` offers a `discover`
      action for an `open` record and for a `prototyping` record, each
      with skill `yanf-sdlc:discover` and the `implementer` slot's agent,
      and offers no `plan`, `build`, `verify` or `ship` action even when
      an approved PRD and open tasks exist. Without the profile, with the
      same state, no `discover` action is offered.
- [ ] With the profile selected, the `define` stage's effective binding
      still has `gate: human-approval`.
- [ ] `yanf components --profile discovery --json` on this repository's
      `yanf.toml` reports no error and no `no readiness rule` warning for
      `discover`; `yanf components` on the template (profile lines
      commented out) reports no error; `yanf next --profile nope` exits 2
      `unknown-profile`.
- [ ] `yanf inbox --json` shows one `discovery-reported` item for a
      `reported` record, with the record's path in `why`; with an
      `approve-plan` item and a `restack-conflict` item also present, it
      is listed after the first and before the second (and before
      `approve-fix` once that kind exists).
- [ ] `discover/SKILL.md` and the three edited skills contain each item of
      R10 (checked by the reviewer); `claude plugin validate` passes.
- [ ] `docs/cli.md` and `docs/design.md` say what R11 lists (checked by
      the reviewer).
- [ ] `yanf check` passes within its 120-second budget.
- [ ] Owner's check on this repository: pick one triaged intake item, create its
      record, run `/yanf:run profile:discovery`, and confirm that the
      record reaches `reported` with five filled sections, that
      `git ls-remote origin 'refs/heads/yanf-proto/*'` prints nothing,
      and that after `yanf discard` the worktree and local branch are
      gone.

## Failure Behavior

- **Bad input.** An unknown ref is `not-found` (exit 2); a wrong-type ref
  or a flag that does not fit it is `usage` or `bad-type` as R3 and R5
  say; a record in the wrong status is `bad-state`. Nothing is created or
  removed in any of these cases.
- **Not a git repository, or the base branch is missing.** `yanf start
  --prototype` exits 1 (`no-git`, `no-base`); the record stays `open`.
- **The builder stops without findings.** The record stays `prototyping`;
  `next` keeps offering the `discover` action under the profile. Nothing
  flags its age (out of scope). A person discards it with a reason or
  lets a later run finish it.
- **The prototype cannot answer the question.** That is a finding: the
  record is reported with Recommendation "drop" and discarded to `closed`;
  no PRD is created unless the person asks for one.
- **Partial discard.** A failed git step leaves the status unchanged and
  exits 1; the command is safe to run again (R5).
- **Origin unreachable during discard.** The local discard completes;
  `on_origin` is null with a warning.
- **The prototype reached origin anyway.** R7 denies the direct ways; it
  does not deny these, and each is accepted:
  - `git push origin <sha>:refs/heads/x` from the project root. The push
    rule checks destinations, not sources, and the prototype's sha is in
    the record and the audit log.
  - `cd` into the worktree by a path the text rule can't match, then a
    push from `HEAD`. The payload's `cwd` is where the command started.
  - A prototype branch renamed or copied to another local name, then
    pushed under that name.
  - A person pushing it, a script file, an interpreter, the web session.
  `yanf discard` reports `on_origin: true` only when origin has the
  branch under its own name, and never touches the remote; a prototype
  pushed under another name is not detected. With the branch on the
  host, a pull request can be opened by a route the pull-request rule
  does not read (`gh api`, the web). None of this reaches `main` without
  a person's merge (branch protection, §8), and `yanf forge open` will
  not open a pull request without a task and a verify report.
- **The record's frontmatter was edited** (`branch`, `base`, `commit`).
  Discard ignores those fields (R5); the worst case is a wrong sha shown
  to a reader.
- **An agent copies prototype code into a task by hand or by sha.** Not
  prevented. That code is then in a task's diff under an approved PRD and
  is judged by verify and the merge review like any other code.
- **Abuse: using discovery to build without approval.** A run under the
  profile has no build, verify or ship stage; the direct pushes and pull
  requests are denied (R7), with the residuals above; one record per
  intake item bounds how many exist; `yanf new epic` refuses while one is
  linked and live.
- **A hook error.** The push part fails closed (the push is denied). The
  pull-request rule fails open like the other Bash rules and logs to
  `.yanf/cache/hook-errors.log`.
- **Two sessions start the same prototype.** The second finds the worktree
  and reuses it (`created: false`); `git worktree add` failing on a race
  is exit 1 `git` with the record unchanged.

## Verification Plan

- **Automated, unit level** (in-process, `tests/helpers.py` projects):
  schema and validator tests for `discovery` (R1); `yanf new discovery`,
  `yanf new prd --intake`, `yanf new epic` and `yanf packet` cases (R2,
  R6); `next_actions` and inbox cases with and without the profile (R8,
  R9), written against the profile interface in R9.
- **Automated, with real git** (temporary repositories, as
  `tests/test_worktrees.py` does, with a local bare repository as
  origin): `yanf start --prototype`, the `reported` precondition, and
  every `yanf discard` case including `on_origin` and the failed branch
  delete (R3–R5).
- **Automated, hook tables** (as `tests/test_hooks_push.py`): the denied
  and allowed commands in the criteria, for the main conversation and a
  subagent, plus the fail-closed case (R7). The existing push tests run
  unchanged. One test pins the push-by-sha residual as allowed, so a
  later change to it is deliberate. The other two residuals (an unseen
  `cd`, a renamed branch) are not testable in a hook table and are
  documented only (R11).
- **Reviewer's check:** the skill text (R10) and the documentation (R11).
- **Plan approval and harness review:** the tasks that touch
  `schemas.py`, `lifecycle.py`, `hooks.py` and the two `yanf.toml` files
  are high impact under this project's rules; each needs the owner's plan
  approval and the `harness-engineer` in verify.
- **Owner's check:** the last criterion, one run on this repository.
- **How a stranger is kept out:** nothing in this slice writes to the
  tracker or the code host, and it adds no input read from either. The
  one host call is a read (`git ls-remote` in discard). The party kept
  out is an agent: the direct pushes and pull requests of a prototype are
  denied (R7; not the residuals listed in Failure Behavior, which branch
  protection covers), it cannot approve the PRD (unchanged), and it
  cannot plan past a live prototype (R6).

## Out of Scope

- The profile mechanism itself (`[profile.<name>]`, selection per run,
  open design question 13.5): prd/profiles.
- Discarding tasks through `yanf discard`, and deleting a task's branch on
  discard: `yanf advance <T-NNN> discarded` stays as it is.
- Deleting anything on a remote, and detecting a prototype pushed under
  another branch name.
- Detecting prototype code copied or cherry-picked into a task branch.
- Syncing discovery records to the tracker, and discovery sections in
  `yanf report digest` or the PM pass.
- Starting a discovery from a schedule or from the PM loop, and proposing
  one as a `proposal` artifact (prd/pm-proposals could add a kind later).
- Hook enforcement of who may run `yanf new discovery` (Decision Q3).
- Cut to keep the slice at 8 tasks: an inbox item for a prototype left
  in `prototyping` too long (`prototype-stale`, `max_age_days`); a limit
  on how many prototypes are live at once (`max_live`) and any
  `[discovery]` config table; `--dry-run` on `yanf discard`.
- Closing the R7 residuals: checking push sources, following `cd`, or
  tracking renamed branches.
- More than one prototype per intake item at a time, and comparing two
  prototypes (variants are prd/variants-contracts).
- A sandbox for running prototype code: it runs with the same tools and
  permissions as a task build.
- Carrying prototype tests or code forward as a starting point for build.

## Open Questions

None.
