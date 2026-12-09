---
name: role-proposals
title: "Role proposals: the PM loop proposes a role or overlay from a cluster of findings"
prd: role-proposals
status: in-progress
created: 2026-12-08T21:31:03Z
updated: 2026-12-09T18:32:15Z
tracker_ref: "109"
---

# Epic: Role proposals: the PM loop proposes a role or overlay from a cluster of findings

## Overview
Delivers prd/role-proposals (R1 to R11). Review findings become countable, a
command reports the kinds and places that keep coming up, and the PM pass can
propose a role or an overlay for one. A person accepts, and the engine creates
the files.

| Task | Delivers | PRD |
|---|---|---|
| T-155 | The finding line; `yanf review record` refuses others | R1 to R3, part of R5 |
| T-156 | The reviewer's skills and charter | R10 |
| T-157 | `yanf report clusters`, with its docs | R4, part of R5 and R11 |
| T-158 | `yanf role new`: all or nothing, with safe text | part of R6 and R8 |
| T-159 | The two proposal kinds; accepting one | R6, R8, the template from R5 |
| T-160 | `yanf proposal new --kind role` and `overlay`, on `markdown`; the end-to-end test | R7 |
| T-161 | The same on `github`, and what `yanf tracker pull` accepts | R7 |
| T-162 | The PM agent's hook allows `yanf report clusters` | part of R9 |
| T-163 | The PM pass; the rest of the docs | R9, R11 |
| T-164 | `yanf commit` doesn't commit a role without its files | Failure Behavior |

Ten tasks where the PRD estimated eight. T-162 is new: the PRD didn't count on
pm-schedule's allowlist. T-164 is new too: the PRD says `yanf commit` doesn't ship what
accept creates alone, and today it does. T-158 is split out so that the task that applies a
proposal can be read in one sitting. The docs and the end-to-end test aren't a
task of their own.

**The path to M5's "the PM loop proposes a role from a cluster of findings".**

| | Step | Who | Task |
|---|---|---|---|
| 1 | Writes each finding with a severity and a category | reviewer agent | T-156 |
| 2 | Refuses any other finding | engine | T-155 |
| 3 | Starts the PM pass, by hand until pm-schedule is on | **person** | |
| 4 | Counts the findings (`yanf report clusters`) | engine | T-157 |
| 5 | Reads the reports, judges, proposes a role or an overlay | PM agent | T-163, T-160 |
| 6 | Posts the proposal, and brings it back (`github` only) | engine | T-161 |
| 7 | Reads it in `yanf inbox`, and accepts or rejects it in a terminal | **person** | T-159 |
| 8 | Creates the agent or overlay file, the skill, the `[roles]` line | engine | T-159, T-158 |
| 9 | Builds the overlay, at once; commits the files in a pull request and merges it; writes the charter and the skill (or has an agent do so); binds a new slot | **person** | T-164 keeps `yanf commit` out of the way |

Step 5 is M5's condition. Steps 7 to 9 turn it into a role.

**Order.** Three lines of work and one join.
- T-156, T-155, T-157: from `main`. They can ship early, and should: an older
  report can't be counted by category.
- T-164: alone, from `main`.
- T-158: from T-087, the end of role-overlays.
- T-159 joins those three and T-070, the end of pm-proposals. **It starts only
  once T-157, T-158, T-164 and T-070 have all merged.** Its plan approval is the
  hold, and its first criterion checks it.
- T-160, T-161 and T-163 follow T-159 in one line.
- T-162 hangs from T-106 (pm-schedule). Nothing depends on it.

**What later epics can depend on.** One task: T-163, the end of the line.

## Approach
**Reuse.** Proposals, deciding one, the comment and pull are pm-proposals'. The
overlay file is role-overlays'. Creating a role is `roles.new`. The window is
`report.parse_since`.

**Modules.** Two new ones:
- `findings.py` (T-155): what a finding line means. Nothing else parses one.
- `clusters.py` (T-157): counting them. It only reads.

Neither `config.py` nor any hook reads the new tables, so a bad value there
can't affect a hook.

**Interfaces** (later tasks are written against these):

| Name | Meaning |
|---|---|
| `findings.categories(config)` (T-155) | The allowed categories. Raises `YanfError` `bad-config` |
| `findings.parse(line, categories, strict)` (T-155) | `severity`, `category`, `path` and `text`, each of the first three possibly `None` when lenient; `None` when strict and the line is malformed |
| `findings.lines(body)` (T-155) | The finding lines of a report's body |
| `clusters.settings(config)` (T-157) | The `[pm.clusters]` values. Raises `YanfError` `bad-config` |
| `clusters.compute(repo, since=None)` (T-157) | R4's `data` |
| `roles.new(config, slot, description)` (T-158) | As today, but all or nothing |
| `roles.new_skill(config, name)` (T-158) | Creates `.claude/skills/practice-<name>/SKILL.md` only |
| `roles.check_description(text)` (T-158) | R6's rule. Raises `YanfError` `usage` |
| `validate.role_fields(fields)` (T-159) | R6's formats, with no file-system check. Used by validate, `new` and pull |

**ADR: what comes from a report is a count or a name, never text.**
*Context:* findings quote contributors' code and file names. Clusters feed an
agent, a public comment, frontmatter and, at accept, file names.
*Decision:* only three things leave a report: a severity and a category from
closed lists, and a directory inside the project in R1's characters. Everything
else is dropped in `clusters.py`, so no later step has to remember to.
*Alternatives considered:* escaping the text wherever it is used (one missed
place is a hole).
*Consequences:* the person reads the reports to see what was found. The PM agent
reads them too, and only the instructions and the proposal's limits bound that.

**ADR: on GitHub these proposals always go on the digest issue.**
*Context:* pm-proposals posts on the first target's issue. Here the targets are
the cluster's newest tasks. Most are done, so their issues are closed, and pull
reads open issues only. They also change from pass to pass, so a second pass
would look for the open proposal on another issue and post it twice.
*Decision:* `role` and `overlay` proposals go on the open `yanf-digest` issue.
With none, exit 1 `no-digest-issue`, as in pm-proposals.
*Alternatives considered:* the first target's issue (above); an open target's
issue (still changes).
*Consequences:* the owner finds them in one place. The PRD's "Nothing is
duplicated" and its owner's check ("on the digest issue or a task's issue") hold.

**ADR: accepting comes before proposing.**
*Context:* in pm-proposals, a kind with no applier is accepted as a recorded
decision only.
*Decision:* T-159 adds the kinds with their appliers; T-160 then lets an agent
raise one.
*Alternatives considered:* the PRD's order (between the two, an accepted role
would be recorded and never created).
*Consequences:* T-159's tests write their proposals by hand.

**Interpretations of the PRD** (for the person approving the plans):
- *T-162 changes `hooks.py`*, which the PRD lists as unchanged. R9 has the pass run
  `yanf report clusters`, and T-106's allowlist would deny it. See "For the owner to
  decide".
- *More files than R10 lists* have the old finding format: `practice-qa` and this
  project's `harness-engineer`. T-156 changes them too.
- *Learnings.* R9 uses `yanf new learning` only if learnings-tune is built when
  this is planned. It isn't. So the pass says "a learning would fit" and raises
  nothing.
- *When a bad finding is refused:* R2 says before the other refusals, and defers
  to extend-role-overlays, which puts it after `bad-type`, `bad-state` and
  `exists`. That order is planned.
- *Old lines in `yanf validate`:* one warning per report, with a count. This
  repository's old reports would otherwise add a few hundred lines to every
  `yanf check`.
- *A second bracket that isn't an allowed category* is `uncategorized` when read
  leniently, so its text goes nowhere.
- *A path outside the project* (absolute, or with `..`) is in no area. The PRD
  doesn't say; as a cluster key it could publish someone's home directory.
- *`--since last-digest`* (T-109) is refused by `yanf report clusters`: it would
  need a network call, which R4 rules out.
- *The clusters step comes last in the pass*, after the digest is posted. It is
  still after the digest facts, and a failure can't cost the day's digest.
- *An overlay proposal's `description`* is shown to the person and used nowhere:
  R8's skill template has no place for it.
- *`cluster_counts`* is one line of JSON text in the frontmatter, which can't
  hold a table.
- *Any other open proposal for the cluster* is `exists`, not only one of the
  other kind: a pulled decision can leave an open one whose number is out of date.

**For the owner to decide:**
- *T-162: may the PM agent run `yanf report clusters`?* It changes `hooks.py`, against
  the PRD's "Not changed" list. The plan's reviewer judged it faithful to R9 and
  recommends approving it, with a one-line amendment to that list. M5 doesn't wait for
  it: T-163 doesn't depend on it, so a failed cloud probe in pm-schedule blocks nothing
  here. It matters only once T-106 is installed.
- *When approving T-159's plan: names a proposal may not use.* It refuses the built-in
  agents' names, and `review`, `qa`, `implementation`, `architecture` and `product`,
  whose `practice-` skills YANF ships. **This adds to R6.** Run in a temporary project,
  `yanf role new` accepts `general-purpose` and `review` today; that command isn't
  changed.

**Known residual risks** (accepted, or a fix would change the PRD):
- *Checks fail between accepting an overlay and building it.* An unbuilt overlay is an
  error in `yanf components` (T-085), which every task's `yanf check` runs on the control
  checkout. R8 says accept doesn't build. So `yanf proposal show` warns of it, and the
  first thing accept says is to build.
- *A proposal can change between `show` and `accept`*, as in pm-proposals. Accept
  creates the fixed template, so what can change is the name and description.
- *If saving the decision fails* after the files were created, the proposal
  stays open and the files stay. Accepting again says `exists`; reject it.
- *A hand-planted proposal file* can hide a cluster or make it count afresh. The
  hook denies the edit (T-064); nothing is created by it.
- *Any agent can run `yanf role new`* today, with no one asked. The PM agent's
  allowlist (T-106) stops that one; nothing here changes it for the others.

## Raised by T-112
T-157, T-160 and T-164: they touch `cli.py` and are medium impact. T-155 and T-159 touch
it and are high already. None touches `hostcli.py`.

## Contracts
These must keep passing. An implementer may edit only what is named here.
- Every test in `tests/test_hooks*.py` and `tests/test_chat_approvals.py`,
  unchanged, except: T-159 adds one row to `tests/test_hooks_proposals.py`, and
  T-162 may change an exact list of allowed commands in `tests/test_hooks_pm.py`.
- `tests/test_lifecycle.py`: T-155 changes the one finding it records.
- `tests/test_proposal_schema.py`: T-159 changes an expected list of kinds, if it
  has one.
- `tests/test_statecommit.py`, `tests/test_verify_binding.py`, `tests/test_packet_role.py`,
  `tests/test_builder_roles.py`, `tests/test_report_digest.py`,
  `tests/test_report_post.py`, `tests/test_hostcli.py`,
  `tests/test_e2e_fixture.py`, and the tests of T-065 to T-069 and T-082 to
  T-085, unchanged.
- No id in `tests/baseline/test_ids.txt` is removed.
- The test that `cli.COMMANDS` and `components.KNOWN_SCRIPTS` match: no new
  command.
- `tests/test_subprocess_guard.py`: no new entry in `SUBPROCESS_ALLOWANCE` or
  `FROZEN_ALLOWANCE` (a test may start 100 subprocesses).
- Not changed: `gates.py`, `risk.py`, `lifecycle.py`, `config.py`, `hostcli.py`,
  `hooks/hooks.json`, this repository's `yanf.toml`, `CLAUDE.md`.
- `yanf check` within its 120-second budget; `yanf validate` exits 0 here.
- The `--json` envelope `{ok, data, errors, next}` and exit codes 0, 1, 2.

## Owner's steps
**Before any of this:** prd/guardrail-hardening is built, released and installed.
Step 4 relies on it: until I-046 is fixed, by it or by T-113, an agent can get
round any withheld approval by moving a task through `blocked`, dependencies
included. **And T-154 has merged** (variants-contracts). Record approvals after
that, with the checkout's engine (`python3 plugins/yanf/bin/yanf`, in chat too)
until a release has it. Otherwise they have to be given again.

1. **Approve T-156 and T-155** any time. T-157 and T-164 need no approval. Merge T-164
   before role-overlays' T-084 if you can: it protects that build too.
2. **Release once T-155, T-156 and T-157 have merged**, without waiting for the rest,
   within the limits in step 7. Update the plugins and restart running sessions. Agents
   here run the installed skills, and a bare `yanf` is the installed one, so until then
   findings get no category. Clusters count the last 30 days, so the sooner the better.
3. **Approve T-158** any time. It builds once T-087 is in review.
4. **Approve T-159 only when all of these hold:** T-157, T-158, T-164 and T-070 have
   merged, and the local `main` has all four; and guardrail-hardening is installed.
   From the start of T-159's build, accepting a proposal can write agent files, and
   only the hook keeps agents from it. T-161 can be approved with it.
5. **Decide on T-162** (Approach) once T-106 is in review. If pm-schedule isn't built,
   discard it: there is no allowlist then.
6. **Approve T-163** any time after step 4, unless T-106 has merged: then T-162
   must have merged too.
7. **Release again once T-163 has merged**, within the other epics' limits (not between
   the merges of T-079 and T-081, nor of T-072 and T-075). **Never release T-106
   and T-163 without T-162**, or every pass ends with a denied command. Update the
   plugins and restart running sessions.
8. **After you accept a proposal:**
   - an overlay: run `yanf roles build` at once. Until then every task's check fails.
   - then commit the new files on a branch and open a pull request. `yanf commit` and the
     conductor leave `yanf.toml` and the overlay alone until the agent and skill are
     committed (T-164).
- [ ] **Owner's check (the PRD's last criterion; M5's evidence), after step 7.** It
      needs an open digest issue. `yanf report clusters` lists the areas the existing
      reports form. One `/yanf-sdlc:pm-pass` run names each eligible cluster, with
      the proposal raised or why none was. If one was raised, it is on the digest
      issue, `yanf inbox` shows it, and you accept or reject it. If none was, M5's
      condition isn't shown yet: run it again when there is a cluster worth a role.

**To turn it off:** set `[pm.clusters] ignore`, or stop running the pass. To go
back further, reinstall the previous release.
