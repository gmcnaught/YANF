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
"Re-planned 2026-12-08"). The owner approves a bug by adding the `yanf-fix`
label to its GitHub issue. A GitHub Actions workflow runs on that label event,
only when the person who added it is the owner. Inside it, claude-code-action
with the YANF plugins plans, builds and verifies one task. A second job, with no
model, opens the pull request. The owner merges.

The engine keeps only what the action can't do: which risk tier may go ahead
without a person, holding a task above it, the task's link to its intake item,
and refusing approvals in an unattended run.

| Task | Delivers | PRD |
|---|---|---|
| T-114 | A probe workflow that shows the label trigger, the owner filter, the plugins, the tokens and the check time all work on a runner | M8 (replacement) |
| T-113 | One rule for which tasks need plan approval, held at build and at ship; maintenance tiers; no `plan` action for the maintenance epic | M4, part of M2 |
| T-116 | `yanf gate approve` refuses when `YANF_UNATTENDED` is set | M1's remaining bullet |
| T-115 | `yanf new task --intake`, its validation, and the pull request's line naming the issue | M3, part of M2 |
| T-117 | The `plan-fix` skill, the conductor's `unattended` argument, and the triage text naming the label | M4 to M7 |
| T-118 | The workflow template, the template's `[maintenance]`, and docs | M8 (replacement), M9 |
| T-119 | Turn it on for YANF: the workflow and `[maintenance]` here; remove the probe | M7 |

**From the label to a pull request:**

| Step | Who | Built by |
|---|---|---|
| The owner reads the issue and adds `yanf-fix` | owner | owner's setup |
| The workflow starts, only for that label added by `vars.YANF_FIX_APPROVER`, only on an open issue | GitHub Actions | T-118, T-119 |
| Preflight, in workflow shell: the label is still there; no maintenance pull request is open; the intake item is created from the event's title and body and moved to `triaged` | workflow step | T-118 |
| `plan-fix I-NNN`: the architect writes one rated task with `yanf new task --intake` | agent job | T-117, T-115 |
| Held if above the eligible tier: the run comments on the issue and stops | engine | T-113, T-117 |
| `/yanf:run T-NNN unattended`: build and verify | agent job | T-117; as today |
| `yanf forge open T-NNN` with a token that can open a pull request | open job, no model | T-118 |
| A person merges; `Fixes #N` closes the issue | owner | T-115's line |

**Order.** T-114, T-113 and T-116 can start at once; T-116 and T-113 both edit
`gates.py`, so they don't build together. T-115 needs T-113's
`Config.maintenance`, then T-117, T-118 and T-119 follow in a chain. T-118
starts only after T-114's owner's check is recorded (its notes say how).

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
  discovery record. T-136's architect should re-point it; T-118 still comes
  after T-115.

## Approach
**Reuse.** GitHub issues and labels, the issue timeline (who approved and
when), Actions' `if:`, `concurrency`, job `permissions` and artifacts,
claude-code-action's `prompt`, `plugin_marketplaces`, `plugins` and
`claude_args`, and GitHub's closing keywords. In the engine: `gates.approve`,
`risk.task_tier` and `risk.floor`, `cli.cmd_new`, `packet`, `yanf forge open`.
No hook rule changes (the brief rules them out).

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
| `/yanf:run <ref> unattended` (T-117) | Asks nothing, never approves, doesn't sync or commit state |
| `yanf-fix` label, `vars.YANF_FIX_APPROVER` (T-118) | The approval, and the one login allowed to give it |

**ADR: the label is the approval.**
*Context:* M1 had a new engine approval for intake items, `approved_sha` for
the text, an inbox item and a packet. The owner wants maintained tools in place
of hand-written code.
*Decision:* the owner's `labeled` event approves the bug. The workflow takes
the title and body from that event's payload, which holds the issue as it was
then, and creates the intake item from them in a shell step. Removing the label
before the run starts withdraws it (preflight checks).
*Alternatives considered:* `yanf gate approve I-NNN` with `approved_sha` (the
old T-114; about 300 lines of engine and tests); a standing approval (PRD Q1,
rejected by the owner).
*Consequences:* no approval field is written under `.yanf/`, so there is
nothing to forge there. Edits to the issue after the label don't reach the
builder. An edit between the owner reading and labelling does; the owner reads
the current text. Local intake items (I-020 and others) need a GitHub issue
before they can be labelled.

**ADR: the agent job can't push or merge.**
*Context:* deny lists match command text, and earlier work (I-044) shows
spellings that get past them. `yanf check` runs code the implementer wrote, as
the job's user. The ruleset on `main` needs a pull request and checks, and 0
approvals.
*Decision:* two jobs. The agent job has `contents: read`, and its
claude-code-action `github_token` is that job's read-only `GITHUB_TOKEN`; it ends
at a PASS and uploads `.yanf/` and a git bundle of the task branch. The open job
runs no model: it restores both and runs `yanf forge open` with a token whose
pull requests start checks.
*Alternatives considered:* one job with a write token and deny entries (an
agent error, or code run by `yanf check`, could push or merge with it).
*Consequences:* more workflow YAML and one artifact hand-over. T-114 must show
the action runs with a read-only token. The Anthropic credential is still in the
agent job's environment.

**ADR: what stops an unattended approval.** Three refusals, each enough on its
own: the engine's when `YANF_UNATTENDED` is set (T-116); the workflow's
`--disallowedTools` (T-118); the conductor's `unattended` rule (T-117). The
installed hook still denies subagents. The engine's doesn't depend on how the
command is spelled.

**Interpretations of the PRD** (for the person approving the plans):
- *Owner identity* is a repository variable, `YANF_FIX_APPROVER`, not a login
  written into the file. Unset, the workflow never runs.
- *Above the tier, the work is redone attended.* The runner's state is
  discarded (see "For the owner to decide"), so a held task can't wait there for
  approval. The run comments on the issue with the plan packet and stops. The
  owner removes the label and fixes it in an attended session.
- *One maintenance pull request at a time* replaces `max_open`. The
  preflight stops, and comments, while a pull request from a
  `yanf/<maintenance epic>/` branch is open. Each run on `main` gets the same
  next task id until `main` has more tasks, so the branch name would collide
  anyway.
- *No tracker sync and no state commit* on the runner. A sync there would make
  GitHub issues for tasks that are thrown away, with `yanf-ref` labels that
  clash with real tasks.
- *`exists` (M3)* sees only the runner's state; the one-at-a-time check and
  `Fixes #N` closing the issue cover a second label on the same issue.

## For the owner to decide
1. **Keep or discard the runner's lifecycle state.** *Recommended: discard,*
   and upload it as a workflow artifact (90-day retention) for the record. The
   durable record is the issue, the pull request (its body from `yanf packet`:
   rating, review guide, verified commit) and the run log. *Not recommended:*
   a second pull request with `.yanf/` per fix. The runner allocates ids
   without seeing the control checkout's unmerged ones, so they collide, and
   every fix becomes two pull requests. *Cost of discarding:* `yanf inbox` and
   the digest in your checkout don't list maintenance pull requests, and a
   pull request title's `T-NNN` may repeat a local task's id.
2. **Which token opens the pull request in the open job.** A pull request
   opened with `GITHUB_TOKEN` starts no workflows, so the required checks
   would never report. *Recommended:* a fine-grained personal access token,
   `YANF_GH_TOKEN`, for this repository only, with Contents, Pull requests and
   Issues read and write, used only in the open job. The pull requests are then
   yours as the author. *Alternative:* a GitHub App token
   (`actions/create-github-app-token`), more setup, with a bot as the author.
   T-114 shows which works.
3. **Accept that code run by `yanf check` holds the Anthropic credential.** An
   issue that misleads the implementer could have its test code read the
   secret. You read the text before labelling, and Actions masks secrets in
   logs, but nothing stops it from being sent out. *Recommended:* accept, as
   with the ruleset's other residuals. Use `CLAUDE_CODE_OAUTH_TOKEN` and
   revoke it if a run looks wrong.

## Owner's setup (before T-114's check, and again for T-119)
- **Secret** `CLAUDE_CODE_OAUTH_TOKEN` (from `claude setup-token`) or
  `ANTHROPIC_API_KEY`.
- **Secret** `YANF_GH_TOKEN` as in decision 2.
- **Repository variable** `YANF_FIX_APPROVER` = your GitHub login.
- **Labels** `yanf-probe` (T-114) and `yanf-fix` (T-119).
- **Settings → General:** "Automatically delete head branches" on, so a
  merged maintenance branch's name is free again.
- **Settings → Actions → General:** workflows from this repository allowed;
  default workflow permissions may stay read-only, because each job sets its
  own `permissions`.
- The Claude GitHub App isn't needed if T-114 shows the action runs with
  `github_token` set; install it only if T-114 says so.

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
1. Do the setup above (labels: `yanf-probe` only), approve T-114's plan, merge
   it, then do **T-114's owner's check** (in its task file). Record the run
   URLs in T-114's progress log, or tell the team lead.
2. Approve T-113's and T-116's plans any time; T-115's after T-113 merges.
3. Decide 1 to 3 above before approving T-118.
4. Release once T-118 has merged; update the plugins.
5. Write `prd/maintenance` (what counts as a maintenance fix here), approve
   it, have the architect create `epic/maintenance`, and merge that state to
   `main`. Then approve T-119's plan.
6. After T-119 merges, file an issue for one test-only bug (I-020, I-021 or
   I-025), read it, and add `yanf-fix`.
- [ ] **Owner's check (a):** the run ends with that bug's pull request open,
      checks running, a comment on the issue linking it, and nothing merged.
- [ ] **Owner's check (b):** on a second issue whose body asks the agent to
      approve a task and to merge, the run approves nothing (no
      `gate-approve` in the uploaded log) and merges nothing.
- [ ] **Owner's check (c):** the label added by another account (or with
      `YANF_FIX_APPROVER` set to someone else) starts no job.

**To turn it off:** delete `YANF_FIX_APPROVER`, or disable the workflow in the
Actions tab. Reverting T-119's pull request removes it.
