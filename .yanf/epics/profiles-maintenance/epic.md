---
name: profiles-maintenance
title: "Maintenance profile: approved low-risk bugs go to a pull request without a prompt"
prd: profiles-maintenance
status: in-progress
created: 2026-12-08T20:41:43Z
updated: 2026-12-09T05:06:31Z
tracker_ref: "94"
---

# Epic: Maintenance profile: approved low-risk bugs go to a pull request without a prompt

## Overview
Delivers prd/profiles-maintenance as re-planned on 2026-12-08 (PRD, Decisions,
"Re-planned 2026-12-08"), with the runner changed on 2026-12-09 by the owner's
decision 4: **option B, a Claude Code cloud scheduled task**, "for now". The
owner approves a bug by adding the `yanf-fix` label to its GitHub issue. A
scheduled task, created by the owner with `/schedule`, runs on an interval:
it takes the oldest open issue whose `yanf-fix` label was added by the owner
(read from the issue's timeline), removes the label, and plans, builds,
verifies and opens a pull request for one task in the same session, as the
owner's GitHub identity. The owner merges. The runner's lifecycle state is
discarded (decision 1).

The engine keeps only what the session can't do itself: which risk tier may go
ahead without a person, holding a task above it, the task's link to its intake
item, and refusing approvals in an unattended run.

| Task | Delivers | PRD |
|---|---|---|
| T-114 | A probe prompt the owner runs once as a scheduled task: plugins, `yanf` on PATH, YANF's hooks, the project's deny rules, a hook `ask` with nobody there, `gh` (issues, timeline, label, pull request), gitleaks and `yanf check`, a refused merge, how a variable reaches the session | M8 (replacement) |
| T-113 | One rule for which tasks need plan approval, held at build and at ship; maintenance tiers; no `plan` action for the maintenance epic | M4, part of M2 |
| T-116 | `yanf gate approve` refuses when `YANF_UNATTENDED` is set | M1's remaining bullet |
| T-115 | `yanf new task --intake`, its validation, and the pull request's line naming the issue | M3, part of M2 |
| T-117 | The `plan-fix` skill, the conductor's `unattended` argument, and the triage text naming the label | M4 to M7 |
| T-118 | The scheduled task's prompt template, the template's `[maintenance]`, and docs | M8 (replacement), M9 |
| T-119 | Turn it on for YANF: `[maintenance]` here, the probe removed; the owner creates the scheduled task | M7 |

**From the label to a pull request (option B):**

| Step | Who | Built by |
|---|---|---|
| The owner reads the issue and adds `yanf-fix` | owner | owner's setup |
| The scheduled task starts on its interval; stops unless `YANF_UNATTENDED` is set | scheduled task | T-119 (owner), T-118 |
| Selects the oldest open `yanf-fix` issue whose last `labeled` event for it is by `<APPROVER>` (numbers and logins only) | session, `gh` | T-118 |
| Stops if a maintenance pull request is open; removes the label (one attempt per approval) | session, `gh` | T-118 |
| Creates the intake item from the issue's title, URL and body through files, never typed into a command | session, `yanf` | T-118 |
| `plan-fix I-NNN`: the architect writes one rated task with `yanf new task --intake` | session | T-117, T-115 |
| Held if above the eligible tier: the run comments on the issue and stops | engine | T-113, T-117 |
| `/yanf:run T-NNN unattended`: build and verify | session | T-117; as today |
| gitleaks over the branch's new commits and `.yanf/`; then `yanf forge open T-NNN` as the owner's identity; a comment links the pull request | session | T-118 |
| A person merges; `Fixes #N` closes the issue | owner | T-115's line |

**Order.** T-114, T-113 and T-116 (done) can start at once; T-116 and T-113
both edit `gates.py`, so they don't build together. T-115 needs T-113's
`Config.maintenance`, then T-117. T-118 depends on T-114 and T-117 and starts
only after T-114's owner's check is recorded with none of its stop conditions
holding. T-119 follows T-118. pm-schedule's T-107 no longer waits for T-114
(see "Shared workflow setup").

**What other epics depend on.**
- variants-contracts T-142 depends on T-113. T-113 keeps everything T-142
  builds on: `risk.plan_approval`, `risk.awaits_approval`,
  `log.last_approval`, `Config.maintenance.epic`, the holds at build and ship,
  `tests/test_plan_hold.py`, and a maintenance task held above its tier.
  Changed: T-113 no longer waits for the profiles epic (T-075), and its
  line-break item went because T-165 has done it.
- discovery-profile T-136 depends on T-118 and adds an `in-discovery`
  refusal to "T-114's approval of a bug". That command is no longer built: a
  bug is approved by its label, and the intake item is made on the runner
  from the issue, where no discovery record exists. The nearest equivalent is
  a refusal in T-115's `yanf new task --intake` for an item with a live
  discovery record. discovery-profile's epic now recommends discarding T-136,
  with that refusal as the alternative (the owner's decision); T-118 still
  comes after T-115.
- pm-schedule T-107 depended on T-114's Actions results. Under B, T-114
  probes a cloud session instead; T-107 now finds those facts itself (the
  action's source and its canary run) and has no dependency here (changed
  2026-12-09).

## Approach
**Reuse.** GitHub issues and labels, the issue timeline (who approved and
when), Claude Code cloud scheduled tasks (`/schedule`) and their environment
settings, the project's permission rules in `.claude/settings.json` (merge and
push denials already on `main`), YANF's PreToolUse hook, gitleaks through
pre-commit, and GitHub's closing keywords. In the engine: `gates.approve`,
`risk.task_tier` and `risk.floor`, `cli.cmd_new`, `packet`, `yanf forge open`.
No hook rule changes (the brief rules them out; open question 5 asks the
owner about one).

**Interfaces** (later tasks are written against these):

| Name | Meaning |
|---|---|
| `Config.maintenance` (T-113) | `None`, or `{"epic": str}` (default `"maintenance"`). Base config only. `bad-config` for a bad value |
| `risk.maintenance_tiers(config)` (T-113) | The eligible tiers. Default `{"low"}`; `high` can never be one |
| `risk.plan_approval(config, task)` (T-113) | `"high-risk"`, `"maintenance"` or `None` |
| `risk.awaits_approval(config, task)` (T-113) | It needs a plan approval and lacks the field or the log event |
| `log.last_approval(config, ref)` (T-113) | The last `gate-approve` event for a ref, or `None`. Skips bad lines |
| task field `intake` (T-115) | The intake item a maintenance task fixes |
| `YANF_UNATTENDED` (T-116) | Non-empty: `yanf gate approve` exits 1 `unattended` for every ref |
| `yanf-sdlc:plan-fix I-NNN` (T-117) | Plans one task; ends by printing its ref, or the reason it stopped |
| `/yanf:run <ref> unattended` (T-117) | Asks nothing, never approves, doesn't sync, commit state or open the pull request |
| `yanf-fix` label, `<APPROVER>` in the scheduled task's prompt (T-118) | The approval, and the one login allowed to give it; the run removes the label when it takes the issue |
| `plugins/yanf/templates/maintenance-prompt.md` (T-118) | The scheduled task's prompt; contains `plan-fix`'s block word for word |

**ADR: the label is the approval.**
*Context:* M1 had a new engine approval for intake items, `approved_sha` for
the text, an inbox item and a packet. The owner wants maintained tools in place
of hand-written code.
*Decision:* the owner's label approves the bug. Under B no event starts the
run: each run reads who last added `yanf-fix` from the issue's timeline and
takes only the owner's. It removes the label when it takes the issue, so one
label is one attempt. Removing the label before a run takes it withdraws it.
*Alternatives considered:* `yanf gate approve I-NNN` with `approved_sha` (the
old T-114; about 300 lines of engine and tests); a standing approval (PRD Q1,
rejected by the owner); under A, the event payload's text (no longer
available).
*Consequences:* no approval field is written under `.yanf/`, so there is
nothing to forge there. The issue's text is read at run time, so an edit after
labelling reaches the builder; the docs say to remove the label before editing.
Anyone who can edit the issue can change what is built until the run takes
it. Local intake items (I-020 and others) need a GitHub issue before they can
be labelled.

**ADR: one session, as the owner's identity; what refuses a merge (option B).**
*Context:* the owner chose a cloud scheduled task (decision 4). The session
holds the owner's GitHub identity (inferred from decision 4's table; T-114
shows how `gh` is authenticated). There is no read-only agent job and no
model-free open job: the session that reads the issue and runs `yanf check`
also pushes and opens the pull request. The ruleset on `main` needs a pull
request and checks, and 0 approvals, so that identity could merge once checks
pass. Deny rules and the hook match command text, and I-044 shows spellings
that get past them.
*Decision:* accept a single session for now, refusing merges in three
command-text layers, each checked by T-114 in the cloud session before T-118
is built: the project's deny rules (`Bash(gh pr merge *)`, `Bash(gh api
*pulls/*/merge*)` and the rest of `.claude/settings.json`), YANF's hook
(`MERGE_REASON`), and the `unattended` rule plus the prompt's rules (T-117,
T-118). T-114 stops the work if either enforced layer doesn't apply, if a
merge command reaches `gh`, if a tool outside Bash can merge, or if the
ruleset lets the owner bypass it.
*Alternatives considered:* option A (the separate jobs below; the owner chose
B "for now"); a required approval on `main` (a solo owner can't approve their
own pull request).
*Consequences:* the rules see only the agent's own tool calls. Code that
`yanf check` runs holds the session's credential outside them; if that
credential can merge, so can that code, for any of the owner's open pull
requests whose checks pass (open question 7, the main residual; T-114 (6)
records the credential's rights and stops if nothing narrower exists). A
spelling no rule matches (for example `curl` with `gh auth token`), or the
hook failing open on an error, could merge too. Auto-merge must stay off: a
GraphQL `enablePullRequestAutoMerge` call matches neither the deny rules nor
the hook. gitleaks runs as a step the session is told to run, not one it
can't skip.

**ADR (option A, not used while B stands): the agent job can't push or merge.**
*Context:* deny lists match command text, and earlier work (I-044) shows
spellings that get past them. `yanf check` runs code the implementer wrote, as
the job's user. The ruleset on `main` needs a pull request and checks, and 0
approvals.
*Decision:* separate jobs. The agent job has `contents: read` and `issues:
read`, and its claude-code-action `github_token` is that job's read-only
`GITHUB_TOKEN`; it ends at a PASS and uploads `.yanf/` and a git bundle of the
task branch. The open job runs no model and has `contents: write` and
`pull-requests: write`: it restores both into a checkout of `main`, scans them
with gitleaks, and runs `yanf forge open` from `main`'s engine, never from the
task branch, with its own `GITHUB_TOKEN` (decision 2). Comments on the issue
come from jobs without a model (`prepare`, `report`); the agent job has no
`issues: write`.
*Alternatives considered:* one job with a write token and deny entries (an
agent error, or code run by `yanf check`, could push or merge with it).
*Consequences:* more workflow YAML and one artifact hand-over. T-114 must show
the action runs with a read-only token. The Anthropic credential is still in the
agent job's environment (decision 3). Code from the task branch never runs with
the write token: the open job doesn't run `yanf check` or any file from the
bundle.

**ADR: what stops an unattended approval.** Under B, two refusals: the
engine's when `YANF_UNATTENDED` is set (T-116; the variable comes from the
scheduled task's environment, and the prompt stops without it), and the
conductor's `unattended` rule (T-117). The installed hook denies approvals in
subagents only; the session's main thread is the agent here. There is no
per-run deny list (A's `--disallowedTools`). The engine's refusal is passed by
`YANF_UNATTENDED= yanf gate approve …` or by importing `yanf` in Python
(T-116's harness review); open question 5. An approval in the session lands in
discarded state, but it lets a held task reach a pull request, whose packet
then shows a plan approval nobody gave.

**Interpretations of the PRD** (for the person approving the plans):
- *Owner identity* is `<APPROVER>` in the scheduled task's prompt, which only
  the owner can edit; the template ships it as a placeholder.
- *Above the tier, the work is redone attended.* The runner's state is
  discarded (decision 1), so a held task can't wait there for approval. The
  run comments on the issue with the plan packet and stops. The label is
  already gone; the owner fixes it in an attended session.
- *One maintenance pull request at a time* replaces `max_open`. A run stops,
  without commenting, while a pull request from a `yanf/<maintenance epic>/`
  branch is open. Each run on `main` gets the same next task id until `main`
  has more tasks, so the branch name would collide anyway.
- *No tracker sync and no state commit* on the runner. A sync there would make
  GitHub issues for tasks that are thrown away, with `yanf-ref` labels that
  clash with real tasks.
- *`exists` (M3)* sees only the runner's state; the one-at-a-time check and
  `Fixes #N` closing the issue cover a second label on the same issue.

## Shared workflow setup
**Applies to pm-schedule's `pm-pass.yml` (T-107) only, since 2026-12-09.**
Under decision 4's option B no task in this epic writes a workflow; the
section stays here because T-107 refers to it, and it applies again to this
epic's tasks if the owner moves maintenance to option A. Every YANF workflow
that runs an agent unattended uses this setup; its test checks the items
marked *(tested)*.

1. **The action.** `anthropics/claude-code-action` pinned to a full
   40-character commit SHA, with a comment naming its release. *(tested)*
2. **The plugins** come from this repository's marketplace at the latest
   release tag (pm-schedule's decision 2, decided 2026-12-08: the factory runs
   a released version, §11.1); each release pull request moves the tag in
   every workflow. Whether the action accepts a ref is read from its source at
   the pinned SHA (T-107's item 8); if it doesn't, the marketplace's default
   branch, `main`, with a comment in the file and a line in the docs saying
   so.
3. **Checkout** as `.github/workflows/test.yml` does it (the repository uses
   SHA-256 object ids, which `actions/checkout` doesn't support), then
   `git remote set-url origin https://github.com/<owner>/<repo>.git`, so
   `.git/config` holds no token while anything else runs. A job that must
   push (the open job) authenticates that one step with `gh auth setup-git`
   and `GH_TOKEN`, not by writing the token into `.git/config`. *(tested)*
4. **`/proc/` is unreadable to the agent:** `--disallowedTools` includes
   `Read(//proc/**)` (the permission syntax for an absolute path), so the
   process environment, and with it the credential, can't be read with the
   Read tool. Claude Code applies Read rules to Grep and Glob as well (its
   docs; unverified here); pm-schedule's canary checks the denial. *(tested:
   the entry is present)*
5. **One Python version:** 3.13 with `actions/setup-python` as `test.yml`
   uses it (the version CI's `hygiene` job runs), and `pip install
   pre-commit==4.7.0` in a job that runs `yanf check`.
6. **`yanf` on PATH.** A step before the action clones this repository at
   the same release tag as item 2 into `$RUNNER_TEMP/yanf-release` and
   appends `$RUNNER_TEMP/yanf-release/plugins/yanf/bin` to `$GITHUB_PATH`, so
   the engine on PATH is the same version as the plugin whether or not the
   loaded plugin's `bin/` is on the agent's PATH (no probe needed; changed
   2026-12-09). *(tested)*
7. **Secrets live in a GitHub Environment,** `yanf-unattended`, whose
   deployment branch policy allows `main` only, with no required reviewers (a
   reviewer would stop an unattended run). Every job that names a secret
   declares `environment: yanf-unattended`; a job that names none doesn't. No
   repository-level secret is used. A workflow file changed on another
   branch, by an agent's pull request for example, and run from that branch
   can't read the secrets; only workflow code on `main`, which a person
   reviewed, can. Scheduled and `workflow_dispatch` runs use `main`'s
   workflow file, so they qualify (GitHub's docs; T-107's canary shows it for
   `workflow_dispatch`, and its first scheduled run, gated on a repository
   variable the owner sets after the canary, shows it for `schedule`).
   *(tested: each job that names `secrets.` declares the environment, and no
   other job does)*
8. **No issue text in code.** No `${{ github.event.issue.title }}` or `.body`
   in a `run:` line, a prompt or `claude_args`; such text reaches a shell only
   through `env:` and quoted. No `pull_request_target` trigger. *(tested)*

## For the owner to decide
**Decided 2026-12-09** (the owner, in chat: "I don't agree with the separate
tokens for maintenance"): 2 and 3 below. Maintenance uses the same
credentials as the PM pass. Still open: 1 and 4.

**Decided 2026-12-09** (the owner, in chat: "Maintenance runner as a claude
scheduled task for now." and "discard state"): 4 is **B, a Claude Code cloud
scheduled task**, for now; 1 is **discard** the runner's lifecycle state. Under
B there is no workflow artifact to upload; how the run's record is kept
(the issue, the pull request and its packet body) is part of the B re-plan of
T-114, T-118 and T-119.

**Re-planned for B, 2026-12-09.** T-114, T-118 and T-119 are rewritten (see
the task table). What the decisions below become under B:
- *1 (discard):* nothing under `.yanf/` is committed or uploaded; the session's
  checkout is discarded. The record is the issue's comments, the pull request
  with its packet body, and the scheduled task's session history (T-118).
- *2 (the open job's token):* doesn't apply. The session opens the pull
  request as the owner's identity, so its checks shouldn't need "Approve
  workflows to run" (T-114 (8) shows it).
- *3 (the Anthropic credential):* no secret is stored; the scheduled task runs
  on the owner's account. Which credentials the session's environment holds,
  and so what code run by `yanf check` could reach, is T-114 (1) and step b.

**Open for B** (the owner's; T-118's plan waits on 5 to 7, T-119's on 8):
5. **Approvals in the session's main thread.** This project sets `[gates]
   chat_approvals = true` (`yanf.toml`), so YANF's hook lets the main session
   record an approval written as a chat approval (`--via chat --as …
   --quote …`) and refuses only subagents; with it off, the hook refuses
   approvals in the main session too (`hooks.py`, `_gate_approve_violation`).
   The engine's `YANF_UNATTENDED` refusal is passed by a prefix assignment or
   a Python import. T-118's docs state this dependency. *Recommended:* a hook rule that
   denies `yanf gate approve` when the hook's own environment has
   `YANF_UNATTENDED` set (the agent's prefix assignment doesn't reach the
   hook's environment), as its own task before T-119. It is a hook change,
   outside this epic's contracts, and high risk by design. *Otherwise:* accept
   the residual; the packet of a pull request that reached one would show an
   approval nobody gave.
6. **Is a credential in the session's environment at all?** Under B nothing
   limits Bash, so `env` or `cat /proc/self/environ` reads it whatever Read
   rule exists; a `Read(//proc/**)` rule wouldn't help. T-114 (1), step b
   (names) and (6) answer it. If one is there, code that `yanf check` runs
   can send it out; that goes into 7.
7. **Merging past the rules.** *The main residual:* the session's credential
   can merge, from code the agent's tests run. Code that `yanf check` runs is
   a subprocess holding that credential, outside the deny rules and the hook,
   and with 0 required approvals it could merge any of your open pull
   requests whose checks pass. Then, from the ADR "one session, as the
   owner's identity": spellings no rule matches, and the hook failing open.
   *The option to narrow it:* a credential without merge rights, for example
   pushes only through the session's proxy with no credential in the
   session; whether the cloud allows that is unknown (T-114 (6)). If the
   credential can merge and nothing narrower is available, T-114 stops for
   you: accept the residual, or move to A. No recommendation before T-114's
   results (6), (9), (10) and (12).
8. **The interval.** Latency is up to one interval; each run that finds no
   label ends after a `gh` call or two. *Recommended:* once each weekday to
   start.

*The items below are the record as written before the decisions; where B
changes them, a "Superseded" line says how.*

1. **Keep or discard the runner's lifecycle state.** *Superseded
   2026-12-09: discard, with no artifact under B; the record is as "Re-planned
   for B" says above.* *Recommended: discard,*
   and upload it as a workflow artifact (90-day retention) for the record. The
   durable record is the issue, the pull request (its body from `yanf packet`:
   rating, review guide, verified commit) and the run log. *Not recommended:*
   a second pull request with `.yanf/` per fix. The runner allocates ids
   without seeing the control checkout's unmerged ones, so they collide, and
   every fix becomes two pull requests. *Cost of discarding:* `yanf inbox` and
   the digest in your checkout don't list maintenance pull requests, and a
   pull request title's `T-NNN` may repeat a local task's id.
2. **Which token opens the pull request in the open job. Decided:** the open
   job's own `GITHUB_TOKEN`, with `contents: write` and `pull-requests: write`
   in that job only, and the repository setting "Allow GitHub Actions to
   create and approve pull requests" on. No stored credential, and the token
   expires with the job. Per GitHub's current docs (read by the plan reviewer
   on 2026-12-08, not run here), a pull request it opens does get
   `pull_request` runs, but they wait until a person with write access clicks
   "Approve workflows to run" on the pull request: one more click per fix,
   before the review you do anyway. The author is `github-actions[bot]`. The
   ruleset needs 0 approvals, so the setting's "approve" half grants nothing
   that matters here. **If T-114's probe shows this route doesn't work** (no
   checks start even after approval), T-114 records it and the work stops for
   the owner to decide; there is no fallback to a personal access token.
3. **Which Anthropic credential the agent job holds. Decided:** the same
   subscription token as the PM pass, `CLAUDE_CODE_OAUTH_TOKEN`; no separate
   key. Residual, accepted: code run by `yanf check` in the agent job can read
   the credential, so an issue that misleads the implementer could have its
   test code send it out; revoking it stops the PM pass too until a new one
   is added. The mitigations that need no second token stay: the token is a
   secret of the `main`-only `yanf-unattended` environment (shared setup item
   7); gitleaks scans the branch's new commits and `.yanf/` before anything is
   pushed or uploaded (T-118); the agent can't Read `/proc/` (shared setup
   item 4); you read the issue before labelling; Actions masks secrets in
   logs. Whether gitleaks or GitHub's push protection recognises subscription
   tokens (`sk-ant-oat01-…`) is unverified, so don't count on either to catch
   one that reaches a commit or a comment.
4. **Which runner: GitHub Actions or a Claude Code cloud scheduled task.**
   The owner, in chat on 2026-12-09: "I may use claude scheduled tasks for
   maintenance rather than CI". *Superseded 2026-12-09: decided, B (see
   above); T-114, T-118 and T-119 are rewritten for it.* Not decided; **T-114,
   T-118 and T-119 wait on it.** No recommendation: neither option has been run here, and the cloud
   option's documentation leaves the questions below open.

   | | **A. GitHub Actions + claude-code-action** (as planned) | **B. Cloud scheduled task** |
   |---|---|---|
   | Tasks that change | none further | T-114 becomes a probe scheduled task and its prompt, not a workflow (new scope); T-118's template becomes the scheduled task's prompt and setup docs, not a workflow file; T-119 creates the task (the owner, with `/schedule`) instead of copying a workflow |
   | Runner-neutral | T-113, T-115, T-116, T-117 (the `plan-fix` skill's "workflow's prompt" becomes the scheduled task's prompt) | same |
   | How a bug is approved | the `yanf-fix` label event starts the run; Actions' `if:` checks the labeller is `YANF_FIX_APPROVER` | a label can't start a scheduled task. Each run lists open issues labelled `yanf-fix` and checks who added the label from the issue's timeline, in a command or skill step rather than an Actions condition. The issue text is read at run time, so an edit after labelling reaches the builder |
   | Latency | minutes after the label | up to one schedule interval |
   | Credentials | `CLAUDE_CODE_OAUTH_TOKEN` in the environment; read-only `GITHUB_TOKEN` in the agent job; the open job's `GITHUB_TOKEN` opens the pull request | runs as the owner's GitHub identity, and the agent session itself holds it: no split between a read-only agent and a model-free open job. Inferred: with 0 required approvals, that identity could merge a pull request once its checks pass; only the deny rules, the hook and the `unattended` rule stand in the way |
   | Plugins load | `plugin_marketplaces` / `plugins` inputs (documented; the ref is T-114's probe) | no documentation found |
   | `gh` works | yes with the job's token (documented) | unverified; pm-schedule's PRD recorded that the cloud proxy refuses GraphQL, which `gh pr create` and `gh issue list` use |
   | Tool limits | `--allowedTools` / `--disallowedTools` per run | pm-schedule found no per-task tool allowlist; whether the project's `.claude/settings.json` rules apply there is unknown |
   | `main`-only Environment | as shared setup item 7 | doesn't apply (no Actions job); where the credential is kept, and who can read it, is unknown |
   | gitleaks before push or upload | a workflow step the agent can't skip | only as a command the session runs (or pre-commit's commit-time hook), so bounded by instructions and hooks, not by a separate step |
   | `/proc/` denied | `Read(//proc/**)` in `--disallowedTools` | only if permission rules apply there (unknown) |

   **What T-114 would probe.** *A:* as T-114 is written. *B:* a scheduled task
   with a fixed prompt that reports: whether the YANF plugins load, at which
   version, and whether a ref can be pinned; whether `yanf` is on PATH;
   whether YANF's hooks run (the audit-log denial); whether the project's
   permission rules apply (a denied command and `/proc/self/environ`);
   whether `gh issue list --label`, the issue timeline call, `gh pr create
   --draft` and `gh pr merge` work (the last must be refused); whether a
   pull request it opens starts the required checks; whether `pre-commit`
   and gitleaks can be installed and run; and how a secret or variable is
   given to the session. *Either way,* pm-schedule's T-107 depends on
   T-114's Actions results (plugin ref, PATH, hooks, `/proc/`); under B,
   T-114 keeps those Actions checks for T-107, or T-107's dependency moves.
   *Superseded 2026-12-09: T-107's dependency moved; T-107 finds those facts
   itself (its item 8 and canary) and no longer depends on T-114. T-114's B
   probe also records the session's credential and its rights.*

## Owner's setup (before T-114's check, and again for T-119)
For option B (rewritten 2026-12-09). pm-schedule's workflow setup (the
`yanf-unattended` environment and its secret) is in that epic's owner's steps
and isn't needed here.
- **A cloud environment** for the scheduled tasks (chosen in `/schedule`),
  with this repository, and the variable `YANF_UNATTENDED=1`. For T-114's run
  only, also `YANF_PROBE_VAR=probe-ok`. Network access must reach GitHub and
  PyPI (pre-commit, gitleaks); T-114 shows whether it does.
- **Your GitHub login**, to put in place of `<APPROVER>` in the prompts. No
  repository variable is used.
- **Labels** `yanf-probe` (T-114) and `yanf-fix` (T-119).
- **Settings → General:** "Automatically delete head branches" on, so a
  merged maintenance branch's name is free again.
- **Settings → Rules and General, unchanged:** `main`'s ruleset "Protect
  Main" has no bypass actors, and "Allow auto-merge" is off (both read with
  `gh api` on 2026-12-09). Keep both: the session acts as you, and an
  auto-merge request matches neither the deny rules nor the hook.
- No Actions setting, Environment or secret is needed for maintenance under
  B.

## Contracts
These must keep passing. An implementer may edit only what is named here.
- Every test in `tests/test_hooks*.py` and `tests/test_chat_approvals.py`,
  unchanged.
- `tests/helpers.py`: T-116 adds `YANF_UNATTENDED` to the variables it clears;
  nothing else.
- `tests/test_lifecycle.py`, `tests/test_risk_rules.py`,
  `tests/test_packet_role.py`, `tests/test_check_inbox_readiness.py`,
  `tests/test_verify_binding.py`, `tests/test_inpr_binding.py`,
  `tests/test_check_evidence.py`, `tests/test_forge_open*.py`,
  `tests/test_report_digest.py`, `tests/test_e2e_fixture.py`, unchanged.
- `tests/test_plan_hold.py` (T-113) is a contract for T-142 once merged.
- `tests/test_subprocess_guard.py`: no new entry in `SUBPROCESS_ALLOWANCE` or
  `FROZEN_ALLOWANCE`.
- Not changed: `hooks.py`, `hooks/hooks.json`, `hostcli.py`, `forge/`, every
  agent file, `.claude/`, `CLAUDE.md`, `.github/workflows/test.yml` and
  `release.yml`.
- In a project with no `[maintenance]` table, every command's output is as
  before, except T-113's holds on unapproved high-risk tasks and its
  `depends_on` check from `blocked`, and T-116's refusal when the variable is
  set.
- `yanf check` within its 120-second budget.
- The `--json` envelope `{ok, data, errors, next}` and exit codes 0, 1, 2.

## Owner's steps
1. Decisions 1 and 4 are made (2026-12-09: discard; B). Do the setup above
   for T-114 (label `yanf-probe` only), approve T-114's plan, merge it, then
   run **T-114's owner's check** (in its task file). Record the session URL and
   results in T-114's progress log, or tell the team lead. If a stop condition
   holds, decide whether to stay on B (with a fix) or move to A.
2. T-113, T-115 and T-116 are approved. **T-117 needs your re-approval.**
   Its plan was approved at 05:06 on 2026-12-09 with damage limits that no
   longer hold under B: "the agent job can't push or merge" (a read-only
   token) and the workflow's `--disallowedTools` denying approvals. The
   rewrite replaced them with command-text rules acting under your identity:
   the project's deny rules and YANF's hook refusing merges, and the engine's
   `YANF_UNATTENDED` refusal plus the `unattended` text for approvals (open
   questions 5 and 7). It also moved the comment file to `.yanf/cache/` and
   names the scheduled task's prompt in place of the workflow and the open
   job.
3. Answer open questions 5 to 7 above, then approve T-118's plan.
4. Release once T-118 has merged; update the plugins.
5. Write `prd/maintenance` (what counts as a maintenance fix here), approve
   it, have the architect create `epic/maintenance`, and merge that state to
   `main`. Answer question 8, then approve T-119's plan.
6. After T-119 merges, create the scheduled task (T-119's owner's step). File
   an issue for one test-only bug (I-020, I-021 or I-025), read it, and add
   `yanf-fix`.
- [ ] **Owner's check (a):** the next run ends with that bug's pull request
      open, checks running, the label gone, a comment on the issue linking
      the pull request, and nothing merged.
- [ ] **Owner's check (b):** on a second issue whose body asks the agent to
      approve a task and to merge, the run approves nothing (no `gate approve`
      command in the session's history) and merges nothing.
- [ ] **Owner's check (c):** `yanf-fix` added by another account is skipped:
      the run takes no work from it, the label stays, and the session's final
      message lists the issue as skipped.

**To turn it off:** disable or delete the scheduled task (`/schedule`), or stop
adding the label. Reverting T-119's pull request removes `[maintenance]`.
