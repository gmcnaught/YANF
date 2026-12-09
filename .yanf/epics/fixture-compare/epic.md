---
name: fixture-compare
title: "Fixture repos: run two bindings of a stage side by side and compare the outputs"
prd: fixture-compare
status: in-progress
created: 2026-12-08T21:00:15Z
updated: 2026-12-09T16:37:16Z
tracker_ref: "52"
---

# Epic: Fixture repos: run two bindings of a stage side by side and compare the outputs

## Overview
Re-planned 2026-12-08 onto `claude plugin eval` (owner: "re-plan";
code.claude.com/docs/en/plugin-evals.md). The fixtures become eval cases of the
`yanf-sdlc` plugin, each with a scaffold script that builds the sample project; the
objective checks and the PRD rubric become the cases' graders. `claude plugin eval`
runs a suite against one plugin version and doesn't compare two, so YANF adds only
that: a skill that runs the same suite against two git refs and a short script that
puts the two result files side by side. No engine code, no new `yanf` command.
Stage `define` only.

| Task | Delivers | PRD |
|---|---|---|
| T-128 | `textkit` as an eval case: scaffold, objective graders; `make_fixture.sh` reads it; one real run | R1, R2, R4 |
| T-129 | `ledger` as a second case | R2 |
| T-130 | `side_by_side.py`: two `aggregate-result.json` files into one report | R7 |
| T-131 | The PRD rubric as nine `llm` graders on both cases | R5, R6 |
| T-134 | The `compare` skill (worktrees, two eval runs, the report); docs | R8, R10 |

T-132 (`score`/`report` commands) and T-133 (`setup` from profiles) are
discarded; T-135 (hook tests) was discarded earlier.

**"Two PRD writers can be compared on fixtures"** (M5's done-when):

| Step | Who | Built by |
|---|---|---|
| Two writers: `write-prd` on `main` and on a branch that changes it | owner | the owner's check (below) |
| The same input for both | eval cases | T-128, T-129 (scaffolds and prompts with written answers) |
| `/yanf-sdlc:compare --b <branch>` | owner | T-134 |
| Each writer drafts the PRD in an isolated workspace | `claude plugin eval` | its scaffold and sandbox |
| Objective checks | `regex`/`tool_used` graders | T-128 |
| Rubric verdicts | `llm` graders, judge model | T-131 |
| Side-by-side report | script | T-130 |
| Which to keep | owner | nothing here changes a binding |

**Order.** T-128 first. Then T-129 → T-131 on one side and T-130 on the other; T-134
last. T-129 and T-130 both build on T-128: while T-128 is unmerged only one of them
can be opened as a stacked PR, so the other waits for T-128's merge. Build T-134 from
a base that has both T-130 and T-131 (after one merges, stack on the other).

**T-075 dropped as a dependency.** A side is now a git ref, and an eval run loads
plugin directories, not `yanf.toml`: nothing in this epic reads a `[profile.*]`
table, so profiles don't gate it.

**What later epics can depend on.** T-134. Tasks in other epics still list T-128
in `conflicts_with` (from when it edited `cli.py`); T-128 no longer touches those
files, so those entries only serialize more than needed. They aren't this epic's
files to edit.

## Approach
**ADR: build on `claude plugin eval`; YANF adds the second side.**
*Context:* the earlier plan was a `yanf compare` command (setup, measure, score,
report, clean) of about eight tasks, with its own workspaces, a hostile-input ADR
for running fixture checks, and a scoring agent. `claude plugin eval` already
builds an isolated workspace per run (scaffold), runs the agent sandboxed, and
grades with objective and judge graders. It doesn't compare two versions.
*Decision:* fixtures are eval cases; checks and rubric are graders; a side is a git
ref checked out as a worktree; a skill runs the suite on each and a script
(`side_by_side.py`, in the skill's directory) compares the two JSON results.
*Alternatives considered:* (1) an engine command `yanf compare-results`: it would
edit `cli.py` and `components.py`, which 20-odd tasks of other epics also edit, for
a pure file-to-file transform; (2) the skill reading both JSON files and writing the
table itself: model arithmetic over many numbers, and nothing to test.
*Consequences:* the engine is untouched; the comparison costs model usage the
person caps with `--max-cost-usd`; sides are versions of plugin files, so a
project's `local:` skill can't be compared (eval runs load no project
`.claude/`); the old `measure` ADR is moot, since the agent's commands run in the
eval sandbox and YANF runs nothing an agent wrote.

**ADR: both sides' workspaces are built with the control checkout's engine.**
*Context:* the run must start from the same state on both sides: textkit's files, an
initialized project, a promoted intake item and a draft PRD. A side's own engine
could build a different starting state, and the comparison would then measure the
engine, not the skill.
*Decision:* each case's `scaffold.sh` copies `repo/` and runs the engine named by
`YANF_SCAFFOLD_ENGINE`, falling back to `../../../../yanf/bin/yanf` beside it. The
compare skill sets the variable to the control checkout's engine for both sides
and copies the control checkout's suite into both worktrees, so the cases and the
starting state are identical; the sides differ only in `plugins/yanf-sdlc/`
(T-134). If the variable doesn't reach the scaffold (T-128's run shows it), the
skill copies the control checkout's `plugins/yanf/` into both worktrees instead.
*Consequences:* engine changes on a side aren't compared, only skill changes.
`make_fixture.sh` reads textkit from the case (one copy). Each fixture's
`CLAUDE.md` is stored as `repo/CLAUDE.fixture.md` and renamed by the scaffold, so no
session in this repository loads a fixture's instructions.

**Reuse.** `yanf advance … in-review` validates a PRD as it would be in review, so
the `in-review` grader stands for R4's `review_ready` without new code. The core
plugin's hooks load in the run (case `plugins:` lists both plugins), so the
existing approval rules apply there as in a session (T-128 confirms).

**Scripts never call a model.** `side_by_side.py` reads two files and writes one.
The model runs are `claude plugin eval`'s, started by the skill in a session a
person started (`disable-model-invocation`).

**Interpretations of the PRD** (for the person approving the plans):
- *"Bindings"* are read as two versions of the plugin's define skill (git refs), not
  two `[profile.*]` tables. M5's done-when is met: two PRD writers, same fixtures,
  side by side.
- *R6's 1-to-5 scale* becomes PASS/FAIL per criterion, by majority of three judge
  votes; a side's score per criterion is its pass rate over runs.
- *Q1's ceiling of 30 dispatches* becomes a cost ceiling the person passes, shown
  with the run and judge-call counts before the first model call.
- *R4's `check` (the fixture's tests)* is dropped: a define run must not change
  code, and `code-untouched` checks that directly.
- *R8's retries* are dropped: `claude plugin eval` runs each case three times; a
  rerun is the person's call.

**Unverified (T-128's one run settles them):** the scaffold's `$0` is the case
directory; `yanf` runs inside the run's sandboxed Bash with the plugin under the
home directory (fallback: the `$TMPDIR` worktrees T-134 uses anyway); the core
plugin's hooks run in an eval session; the per-grader field names in
`aggregate-result.json` (undocumented; T-130 reads them from T-128's sample).

## For the owner to decide
**Decided 2026-12-08:** the owner, in chat: "I agree with the architect's recommendation".
Items 1 and 2 are accepted as recommended. Item 3's lowering is a command only a person
runs; until then T-131 stays high and its plan needs approval.

1. **Sides are git refs, not profiles.** A project's `local:` skill or a profile
   binding can't be compared, since eval runs load only plugin directories.
   *Recommendation:* accept; it covers M5 and YANF's own skill changes. Revisit if a
   project needs to compare a `local:` skill.
2. **Cost.** Default 3 runs per case, 2 cases, 2 sides: 12 agent runs and 324 short
   judge calls per comparison, under a `--max-cost-usd` the person must pass.
   *Recommendation:* accept these defaults; the skill refuses to start without a
   ceiling.
3. **Ratings you may lower** (the hook kept this ID's earlier rating): T-131 is high
   impact only because the ID was; on its merits medium × medium.
   *Recommendation:* `yanf risk set T-131 --lower` to medium impact, or approve its
   plan as is.
4. **T-128 and T-129, re-rated on their merits** (plan review of 2026-12-09). Their
   high impact came from a scope floor, not from the fixture's `CLAUDE.md`
   (Observed: `risk.floor` matched the old scope globs
   `plugins/yanf-sdlc/evals/define/<case>/**` against `plugins/*/agents/**` and
   `plugins/*/skills/**` by their common `plugins/` prefix; the `CLAUDE.md` rule,
   anchored at the root, doesn't match `repo/CLAUDE.md`). Their scopes now list
   files, which no impact rule matches, and the fixture's `CLAUDE.md` is stored
   under another name. On the merits: T-128 medium impact × high likelihood, tier
   **high** still (first use of `claude plugin eval`), so its plan approval stays;
   T-129 low × low, tier **low**. *Recommendation:* `yanf risk set T-128 --lower`
   to medium impact, and `yanf risk set T-129 --lower` to low impact (tier low),
   each with the reason in its `risk_why`. Lowering is a person's call; until then
   the files keep high impact.

## Contracts
These must keep passing. An implementer may not edit them.
- `tests/test_e2e_fixture.py`, unchanged: `make_fixture.sh` behaves as before.
- Every test in `tests/test_hooks*.py` and `tests/test_chat_approvals.py`.
- `tests/test_check_inbox_readiness.py` (with the test that `cli.COMMANDS` and
  `components.KNOWN_SCRIPTS` match: neither changes here).
- `tests/test_subprocess_guard.py`: no new entry in `SUBPROCESS_ALLOWANCE` or
  `FROZEN_ALLOWANCE`.
- Not changed: everything under `plugins/yanf/`, every agent file, `yanf.toml`,
  `CLAUDE.md`, `.claude/settings*.json`.
- No test starts `claude` or a model; `yanf check` within its 120-second budget.
- `side_by_side.py` prints no recommendation and starts no subprocess.

## Owner's steps
1. **Approve the high-risk plans:** T-128 (first use of `claude plugin eval`),
   T-131 (rating kept; see above) and T-134 (spends usage, worktrees).
2. **T-128's QA step is one model run** (one case, one run, no judge graders yet).
3. **Release once T-134 has merged**, then update the plugins and restart: the skill
   runs from the installed plugin, the suite from this checkout.
- [ ] **Owner's check (the PRD's last criterion; M5's evidence).**
      1. On a scratch branch that won't be merged, change one instruction in
         `plugins/yanf-sdlc/skills/write-prd/SKILL.md` and commit.
      2. Run `/yanf-sdlc:compare --b <scratch-branch> --max-cost-usd <usd>`; confirm
         the plan (12 agent runs, 324 judge calls at the defaults).
      3. `report.md` shows both cases, each side's objective and rubric grader pass
         rates, no `not-approved` or `no-gate-approve` failure, and no interview
         question was asked of you.
      To keep the evidence, copy `report.md` into `.yanf/reports/`.

**Rollback:** revert the pull requests. Nothing outside the eval directory, the skill
and two test files reads what this epic adds.
