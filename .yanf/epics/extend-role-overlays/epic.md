---
name: extend-role-overlays
title: "Add verify steps with [[extend]], checked by the engine"
prd: extend-role-overlays
status: in-progress
created: 2026-12-08T20:00:32Z
updated: 2026-12-09T03:37:13Z
tracker_ref: "45"
---

# Epic: Add verify steps with [[extend]], checked by the engine

## Overview
Delivers prd/extend-role-overlays (R1 to R5 and R10 to R13). A project adds a
specialist review step in `yanf.toml`. The engine works out which tasks need
it, and refuses a PASS until the step is declared done.

| Task | Delivers | PRD |
|---|---|---|
| T-076 | The helper that lists the files a task's branch changed | R13 |
| T-077 | Reading `[[extend]]`; `yanf components` checks it | R1, R5 |
| T-078 | The step list for one task, in `yanf next`; the report's `steps` field; the template example | R2, R3, part of R4 and R11 |
| T-079 | `yanf review record --step` and its refusal order; the pull request line | R4 |
| T-080 | Hook rules: review-only slots, verify-report frontmatter; their rows in `docs/cli.md` | R10, R12 |
| T-081 | The `verify` and `run` skills; documentation | R11 |

**What later epics can depend on.** For prd/variants-contracts,
prd/learnings-tune and prd/role-proposals, one dependency: T-081, the end of
the chain. Its branch holds T-076 (the helper) and T-079 (the refusal order),
and those epics edit the same skill and docs. Depending on an earlier task as
well, or instead, puts a second pull request on a parent that already has one.
Once T-079 has merged, T-079 alone is enough. No code depends on T-080's
rules; a task that edits `hooks.py` lists T-080 as a conflict.
prd/role-overlays needs nothing here; it shares files with T-077, T-080 and
T-081.

## Approach
One line and one separate task. T-076 to T-079, then T-081, is a line, because
a task's branch is based on one unmerged prerequisite only. T-080 stands alone:
it reads `yanf.toml` itself, and nothing depends on it. The four high-impact
files are confined to T-078 and T-080. T-079 is rated high as well, because it
changes the command that ties a PASS to its evidence. So three plans need a
person's approval.

T-077 doesn't use T-076's code. It depends on it so that T-078, which needs
both, gets both from one parent branch.

**Interfaces** (later tasks are written against these):

| Name | Meaning |
|---|---|
| `worktree.branch_files(config, task, base)` (T-076) | The changed files as a list; `None` when the task has no branch or it doesn't exist; raises `YanfFail` `git` otherwise. The caller passes `lifecycle.stack_base(task, repo)` as `base`, because `lifecycle` imports `worktree` |
| `Config.extensions` (T-077) | One dict per `[[extend]]` entry in file order: `{n, after, role, when, problem}`. Never raises |
| `Config.builds(slot)` (T-077) | True when the slot is a builder slot or is bound to the same agent as one. False for a value that isn't a string |
| `lifecycle.steps_for(repo, task, stage)` (T-078) | R2's list of steps for that task |

In `Config.extensions`: `n` counts from 1. `when` is a list of globs, empty
for "always". `problem` is `None` for a valid entry, else the message.
`after` is the stage name, or `None` when it names no usable stage; such an
entry is an error for every stage, so a misspelled stage can't drop a step.

**ADR: renames count as a change to both paths.**
*Context:* R13 gives the command as `git diff --name-only <base>...<branch>`.
Git's rename detection then prints only the new path, so a branch that moves
`src/auth/login.py` elsewhere would not match `src/auth/**`.
*Decision:* the helper adds `--no-renames` (both paths are listed) and `-z`
(names with unusual characters are not quoted, so globs match them).
*Alternatives considered:* the bare command (a task could lose a review step
by renaming a file, which the PRD's Verification Plan rules out).
*Consequences:* a rename can add a step and never removes one.

**Interpretations of the PRD** (for the person approving the plans):
- *Own steps after the last role step* keep their place at the end. R2 as
  written would drop, for example, a script step that follows `reviewer`.
- *`exists`.* R4 says this refusal "stays" before the others; today it comes
  last. T-079 moves it up to match R4's order.
- *`no-branch`, `git` and `dirty`* aren't in R4's list. They belong to
  reading the check evidence, so they stay together with `not-checked`.
- *`below_floor`.* Section 2 of the `verify` skill also tells the conductor
  to raise a rating that is below the floor. R11 replaces that section; T-081
  keeps that instruction.
- *A bad impact-rule reviewer.* R2 and R5 don't say what verify does when a
  matched rule's `reviewer` is unbound or is a builder. Unbound, a PASS would
  be impossible with or without `--step`; a builder would verify its own work.
  T-078 lists an error step instead, as for an invalid `[[extend]]` entry, so
  T-079 refuses the PASS with `bad-extend` and the reason.
- *An entry on a stage that isn't run per task* (say `define`, if a project
  gives it `steps`) is valid under R1 but R3 never runs it. `yanf components`
  warns about it.
- *A verify stage with no `steps`:* a PASS still needs the matched steps
  declared (R4), though `yanf next` doesn't list them (R3). The refusal
  names the slots.
- *Profiles.* `after` is checked against the base `[lifecycle].stages` and
  `[stage.*]`, so a profile that leaves out `verify` doesn't make an entry
  invalid. The hook's review-only slots come from the base tables too: a
  slot that only a profile's `steps` name isn't covered.

## Contracts
These must keep passing. An implementer may edit only what is named here.
- `tests/test_verify_binding.py`: unchanged, except that T-079 adds `step` to
  the option list in `ParserTest`.
- `tests/test_hooks*.py`: unchanged, except that T-080 changes the last case
  of `test_edits_that_keep_commit_allowed` in `tests/test_hooks_evidence.py`,
  which creates a report with frontmatter by Write.
- `tests/test_lifecycle.py`, `tests/test_inpr_binding.py`,
  `tests/test_check_evidence.py`, `tests/test_risk_rules.py`,
  `tests/test_packet_role.py`, `tests/test_builder_roles.py`,
  `tests/test_check_inbox_readiness.py`, `tests/test_e2e_fixture.py`.
- `tests/test_subprocess_guard.py`: no new entry in `SUBPROCESS_ALLOWANCE` or
  `FROZEN_ALLOWANCE` (a test may start 100 subprocesses).
- `gates.py`, `risk.py`, `hooks/hooks.json`, this repository's `yanf.toml`
  and every agent file are not changed.
- `yanf check` within its 120-second budget.
- The `--json` envelope `{ok, data, errors, next}` and exit codes 0, 1, 2.

## Owner's steps
- **Release and update the plugins once, after T-080 and T-081 have both
  merged. Don't release between T-079 and T-081:** that would ship T-079's
  refusal without the skill that explains it. Hooks run from the installed
  plugin, so T-080's rules also start with that release.
- **From T-079's merge to that release, record verdicts in this repository
  with the checkout's engine** (`python3 plugins/yanf/bin/yanf`). Bare `yanf`
  on this machine is the installed 0.4.0: it doesn't know `--step` and doesn't
  require it. With the checkout's engine, a PASS on a guardrail change needs
  `--step harness-engineer`, given after that review has run.
- **The PRD's last criterion**, once, after the release: the scratch-project
  run with a `security` role.
