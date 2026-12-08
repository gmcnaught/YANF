---
name: fixture-compare
title: "Fixture repos: run two bindings of a stage side by side and compare the outputs"
prd: fixture-compare
status: in-progress
created: 2026-12-08T21:00:15Z
updated: 2026-12-08T23:41:03Z
tracker_ref: "52"
---

# Epic: Fixture repos: run two bindings of a stage side by side and compare the outputs

## Overview
Delivers prd/fixture-compare (R1 to R10): sample projects under `fixtures/`, a
`yanf compare` command that sets up one fixture twice, measures and reports, and
a skill that has agents do the writing and the scoring. Stage `define` only.

| Task | Delivers | PRD |
|---|---|---|
| T-128 | The fixture format; `yanf compare fixtures`; the command's registration | R1, part of R10 |
| T-129 | `fixtures/textkit` and `fixtures/ledger`; `make_fixture.sh` reads textkit | R2 |
| T-130 | Building a comparison and its workspaces; the rubric; `clean` | R3 (workspaces), R6, part of R7 |
| T-131 | `measure` | R4 |
| T-132 | `score` and `report` | R5, R7 |
| T-133 | `setup`: the two sides from profiles; the whole path as one test | R3 (the command) |
| T-134 | The `compare` skill; documentation | R8, R10 |
| T-135 | The six hook tests | R9 |

Eight tasks, the PRD's limit.

**"Two PRD writers can be compared on fixtures"** (M5's done-when):

| Step | Who | Built by |
|---|---|---|
| Two writers exist: `[stage.define].skill` and one bound in a `[profile.<x>]` | owner | profiles epic; the owner's check uses a throwaway |
| The same input for both | fixture author | T-128 (format), T-129 (two fixtures) |
| `/yanf-sdlc:compare define --b <x>` | owner | T-134 |
| One workspace per fixture and writer | engine | T-133, on T-130 |
| Each writer drafts the PRD in its workspace | two agents | T-134's brief; T-135 shows neither can approve it |
| Objective checks | engine | T-131 |
| Rubric scores | `reviewer` agent | T-134's brief, recorded by T-132 |
| The report | engine | T-132 |
| Which to bind | owner | nothing here changes a binding |

T-133's `tests/test_compare_flow.py` covers it without a model, with the test
writing the PRDs and scores. The owner's check covers it with one.

**Order.** T-135 stands alone, from `main`, and can be built at any time. The rest
is one chain, T-128 to T-134, because two tasks stacked on the same unmerged branch
can't both be opened. T-128 depends on T-075, the end of the profiles epic. Only
T-133 reads a profile, but a second dependency there could start its branch from
one without the profile code or without this epic's, and a branch isn't rebuilt
once made.

**What later epics can depend on.** One task: T-134.

## Approach
**Reuse.** A workspace is made with the code behind `yanf init`, `new` and
`advance`; `review_ready` is `validate_artifact` on an unsaved copy whose status
is `in-review`; the scores file is read by `yanf tracker comment`'s reader; the
sides come from `Config.with_profile` (T-071).

**Module boundaries.** A package, `plugins/yanf/lib/yanf/compare/`, as `forge/`
is. It declares its own arguments, so `cli.py` and `components.py`, which 26
tasks of other epics also edit, change in T-128 only. `validate.py`, which the
PRD expected to change, doesn't.

**Interfaces** (later tasks are written against these):

| Name | Meaning |
|---|---|
| `compare.add_parser(sub, common)`, `compare.run(args, read_file)` (T-128) | Called by `cli.py`. `read_file(path, config)` is its body-file reader. `run` loads the base config itself and never reads `--profile` or `YANF_PROFILE` |
| `fixtures.load(root)` (T-128) | Every fixture, in name order: `name`, `path`, `description`, `stages`, `issues`, `text` (of `fixture.toml`) and `data` (parsed; `None` if it can't be) |
| `workspace.create(repo, stage, sides, fixtures, rubric)` (T-130) | Builds a comparison; returns what it wrote to `comparison.json`. `sides` is `{"a": {"profile", "binding"}, "b": …}`; a `binding` is `{skill, role, agent, steps}` |
| `store.load(repo, id)` (T-130) | A checked comparison, or exit 1 `not-found` or `bad-comparison` |
| `gitrun` (T-130) | Every git call of `compare`: no inherited environment or configuration, a timeout, an exception on any failure |
| `store.rubric(root, stage)` (T-130) | `[{id, text}, …]`, or exit 1 `no-rubric` or `bad-rubric` |

Files: `comparison.json` (T-130), `measure.json` and `output/prd.md` (T-131),
`scores.json` and `report.md` (T-132), as R3 to R7 name them.

**Scripts never call a model.** The engine arranges inputs and reads outputs;
every dispatch is in the skill. Where that could slip:
- *T-131* runs a fixture's `[feedback]` commands. A fixture that names `claude`
  there would make a script call a model. T-129 tests that the shipped ones are
  Python's unittest, and T-134's fixture documentation forbids it. The engine doesn't look for it: fixtures are
  reviewed like code.
- *T-132* must not choose a winner or summarize the scorer's reasons.
- *T-133* must not start the runs it lists. Its flow test records every
  subprocess.

**ADR: `measure` trusts only the fixture.**
*Context:* an agent can write anything in a workspace and in `comparison.json`. R4
says commands never come from there. Each of these ran a planted command when
tried: git in the workspace (`core.fsmonitor` in its `.git/config`); a throwaway
git directory over the workspace, when the recorded base has a nested repository;
ignored bytecode, when the checks run in the workspace; and the agent's own commit
recorded as the base, when they run in an export of it.
*Decision:* read a snapshot of the workspace that has regular files and no `.git`;
do git's work in throwaway directories; require the base commit's code to equal
`fixtures/<name>/repo/`; and run the checks in an export of that. T-131 is rated
high for this.
*Alternatives considered:* overriding each dangerous git setting (the list is
open-ended); an export of the workspace's own index (the last route above).
*Consequences:* a fixture's `repo/` edited between `setup` and `measure` is
`fixture-changed` too. The snapshot also settles links, FIFOs and upward searches.

**ADR: side `b` is a copy of side `a`.**
*Context:* R3 wants two identical workspaces.
*Decision:* build one per fixture and copy the directory, `.git` included.
*Consequences:* same base commit and timestamps on both sides, and half the
subprocesses, so five fixtures stay under a test's limit of 100.

**R9 was checked while planning.** On 2026-12-08, against this checkout's
`hooks.py`, all six decisions came out as required, with the working directory
at the project root and inside a workspace. So no task changes `hooks.py`.

**Interpretations of the PRD** (for the person approving the plan):
- *Uncommitted after `setup`:* `log.jsonl` too, since R7 has `setup` log.
- *`fixture-changed`* covers the fixture's `repo/` as well as its `fixture.toml`.
- *`measure-failed`* (exit 1) is new: a run that git can't measure, or that is too
  large. R4 has no code for it.
- *A bad fixture stops `setup`* when it is one `setup` would use: a named one,
  or any when none is named. R3 could be read as skipping it silently.
- *More fixture issues than R1 lists* (T-128): a line break in a one-line field,
  because of I-047; a `yanf.toml` or `.yanf` at the top of `repo/`, which `setup`
  creates itself; and a `.git` anywhere in it.
- *`no-output`* also covers a PRD file that is gone, or isn't a regular UTF-8
  file of at most 1 MiB. There is nothing to score.
- *The scorer's `why`* stays in `scores.json`. In the report, free text could
  hold the recommendation R7 rules out.
- *`git` missing* exits 2 `no-git`.
- *`YANF_PROFILE` unset for workspace calls* is `--profile ""` on each call,
  which prd/profiles defines as the base composition, whatever the variable
  says. The command still starts with `yanf`, so it needs no extra permission.
- *A side with a skill and no agent* is run by `general-purpose`. R3 allows such
  a side, and R8 doesn't say who runs it.
- *Only a person can start the skill* (`disable-model-invocation`): Q1's budget
  is for a run a person started.

**For the owner to confirm, by approving T-131's plan: where the checks run.** R4
says in the workspace. Ignored files there can run an agent's code while the
workspace looks unchanged, outside the session's permission rules and hooks.
- *As planned:* not at all if the run changed code (`check.ok` null); otherwise in a
  clean export of the fixture. The cost: for `define`, where a run shouldn't change
  code, a check says only that the fixture is sound, the same for both sides.
- *As R4 is worded:* in the workspace, accepting that the run agent's code then runs
  on your machine. To have that, say so instead of approving; T-131 changes.

**Known residual risks** (accepted, or a fix would change the PRD):
- *An agent edits the fixture before `setup`.* The PRD accepts it.
- *The JSON files can be edited by hand.* No hook rule guards them (R9). A forged
  score or `comparison.json` can make the report wrong. The report is advice and
  changes no binding, and T-131 keeps a forged record from running anything.
- *A command given a workspace that is gone acts on the project*, because `--root`
  searches upward. `measure` doesn't; run agents are told to stop (T-134). The
  engine's fallback is a bug of its own, outside this epic.
- *I-047 inside a workspace:* a run agent could forge `approved_by` on the
  fixture's PRD. It shows as the `approved` violation and reaches nothing else.
- *Run agents the planning-role edit rule doesn't hold:* `general-purpose`, which is
  in no role slot, anywhere; and, from inside a workspace, an agent bound only in a
  profile, which isn't in that workspace's `yanf.toml`. They could edit the
  project's code; the approval rules hold both.

## Raised by T-112
T-128 touches `cli.py` and is rated medium × low. Raised to high × low it is a
medium risk: the `harness-engineer` joins its verify, and it still needs no plan
approval. No other task touches `cli.py` or `hostcli.py`.

## Contracts
These must keep passing. An implementer may not edit them.
- `tests/test_e2e_fixture.py`, unchanged: `make_fixture.sh` behaves as before.
- Every test in `tests/test_hooks*.py` and `tests/test_chat_approvals.py`.
- `tests/test_check_inbox_readiness.py` (with the test that `cli.COMMANDS` and
  `components.KNOWN_SCRIPTS` match), `tests/test_body_file.py`,
  `tests/test_report_digest.py`, `tests/test_statecommit.py`, and the profiles
  epic's `tests/test_profiles_*.py`.
- `tests/test_subprocess_guard.py`: no new entry in `SUBPROCESS_ALLOWANCE` or
  `FROZEN_ALLOWANCE` (a test may start 100 subprocesses).
- Not changed: `hooks.py`, `hooks/hooks.json`, `gates.py`, `risk.py`,
  `schemas.py`, `lifecycle.py`, `validate.py`, `check.py`, `config.py`, every
  agent file, `yanf.toml`, the template `yanf.toml`, `CLAUDE.md`.
- No `yanf compare` subcommand makes a network call, writes to the tracker or
  the code host, or changes `yanf.toml`.
- With a comparison present, `yanf validate`, `status`, `next`, `inbox` and
  `report digest` print what they did before it, apart from timestamps.
- `yanf check` within its 120-second budget.
- The `--json` envelope `{ok, data, errors, next}` and exit codes 0, 1, 2.

## Owner's steps
1. **Approve T-131's plan** (the only high-risk task) any time, having decided where
   the checks run (above).
   T-128 needs no approval, so it may start as soon as T-075 is in review. While
   T-075 is unmerged, only one task can stack on it: approve the others that build
   on it (T-088, T-113) after it merges.
2. **Release once T-134 has merged**, within the other epics' limits: not
   between the merges of T-079 and T-081. Update the plugins and restart running
   sessions: the skill runs from the installed plugin.
- [ ] **Owner's check (the PRD's last criterion; M5's evidence).** On a scratch
      branch that won't be merged:
      1. copy `plugins/yanf-sdlc/skills/write-prd/` to
         `.claude/skills/write-prd-b/`, and change its `name` and one
         instruction;
      2. add to `yanf.toml`:
         `[profile.writer-b.stage.define]` with `skill = "local:write-prd-b"`, and
         restart the session so that it sees the new skill;
      3. run `/yanf-sdlc:compare define --b writer-b`. Expect 4 run and 2 scoring
         dispatches, and no interview question;
      4. `report.md` shows both fixtures, both sides' checks and scores, and no
         `approved` violation.

      To keep the evidence, bring over `.yanf/comparisons/C-001/` only. `yanf
      commit` also commits `yanf.toml`, so a commit made on the scratch branch
      carries the profile.

**Rollback:** revert the pull requests. The comparisons are files nothing else
reads.
