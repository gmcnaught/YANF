---
name: fixture-compare
title: "Fixture repos: run two bindings of a stage side by side and compare the outputs"
status: approved
created: 2026-12-08T17:34:28Z
updated: 2026-12-08T19:40:56Z
approved_by: Grant McNaught
approved_at: 2026-12-08T19:40:56Z
approved_via: chat
approved_quote: approve all 13 PRDs
---

# PRD: Fixture repos: run two bindings of a stage side by side and compare the outputs

## Summary

First slice of M5, for the owner of a YANF project who wants to know whether
a replacement component is better before binding it. Today a PRD writer is
swapped by pointing `[stage.define].skill` at another skill, and the only
bar is that its output validates (design §6, §10). This PRD adds fixture
repos under `fixtures/`, a `yanf compare` command that sets up the same
fixture twice (one workspace per binding), measures each result with
objective checks, records a reviewer agent's rubric scores, and writes a
comparison report; and a `yanf-sdlc:compare` skill that dispatches the two
runs and the scoring. The script side calls no model. This slice supports
the `define` stage only, which is what M5's done-when asks for ("Two PRD
writers can be compared on fixtures", §12). Depends on prd/profiles for
`[profile.<name>]` tables in `yanf.toml` and for
`yanf components --profile <name> --json` reporting each stage's bindings
with the profile applied; nothing else of that slice is used. Why
now: M5's other slices (learnings, `tune`, overlays) change the default
skills and charters, and §10 names fixture runs as how such a change is
judged.

## Problem

- **No way to tell whether a replacement is better.** Design §10 says
  "Replaceable only means something if you can tell the replacement is
  better" and names fixture repos with two bindings run side by side. The
  engine has no such command: `cli.COMMANDS` has no `compare` or `fixture`
  entry, and `components.report` (`plugins/yanf/lib/yanf/components.py`)
  only checks that a binding resolves to a file.
- **`fixtures/` doesn't exist.** Design §11 lists `fixtures/` at the
  repository root ("sample repos for comparing components"). The one
  fixture is built by a shell script, `tests/e2e/make_fixture.sh`, with the
  `textkit` package and its intake item written inline as heredocs. It
  can't be listed, validated or reused by the engine.
- **A fixture run needs a person at each step.** `tests/e2e/README.md`
  drives the fixture with three `claude -p` calls, and between them the
  person runs `yanf new prd`, `yanf advance I-001 promoted` and
  `yanf gate approve`, and types the interview answers into the prompt
  ("My answers: …"). The answers aren't stored, so two runs don't get the
  same input.
- **Validation doesn't judge a draft.** `validate._quality`
  (`plugins/yanf/lib/yanf/validate.py`) applies the content rules only when
  a PRD is `in-review` or later. A draft with empty sections validates
  clean, so "does it validate" says nothing about a writer that stops at
  draft.
- **Evidence:** the code and documents above. No comparison has been
  attempted on this project, so there is no ticket or measurement of a bad
  swap; the need is the design's (§10, §12 M5).

## Users

- **The project owner.** Starts a comparison with
  `/yanf-sdlc:compare define --b <profile>`, reads the report, and decides
  whether to change a binding. Changing `yanf.toml` stays their edit.
- **The conductor of a comparison (main conversation, `yanf-sdlc:compare`
  skill).** Runs `yanf compare …` and dispatches agents. It changes no
  binding and approves nothing.
- **Run agents.** The agent bound to the stage's role under each side's
  bindings. Each writes only inside its own workspace. It can't approve the
  fixture's PRD (existing hook rules, R9).
- **The scoring agent (`reviewer` slot).** Reads the two outputs, the
  rubric, the fixture's intake and answers. Records scores with
  `yanf compare score`. It isn't given the bindings or profile names.
- **A fixture author (a person or an implementer task).** Adds a directory
  under `fixtures/`; it is reviewed like code.
- **Nobody outside the machine.** No command in this slice makes a network
  call or writes to the tracker or code host.

## Requirements

**R1. Fixture format.** A fixture is a directory `fixtures/<name>/` at the
project root (`<name>` kebab-case, not `rubrics`) holding:
- `repo/`: the files of a small project, copied as they are to the
  workspace root. Regular files and directories only. Limits: 500 files,
  5 MB in total.
- `fixture.toml`:
  - `description` (string, required).
  - `[feedback]`: the checks for the fixture project, same form as
    `yanf.toml`'s `[feedback]` (optional).
  - `[[intake]]` (at least one): `title`, `type` (`idea` or `bug`),
    `description`. Items become `I-001`, `I-002`, … in order.
  - `[define]` (required for a `define` comparison): `prd` (kebab-case
    name), `intake` (`I-NNN`, one of the above), `answers` (string, 1 to
    20,000 characters: the interview answers a person would give).

`yanf compare fixtures [--json]` (dropped 2026-12-08) lists each fixture with `name`,
`description`, `stages` (those it has a table for; here `define` or none)
and `issues`; exit 1 `bad-fixture` if any fixture has an issue.

**R2. Two fixtures ship.**
- `fixtures/textkit/`: the package, test, `CLAUDE.md`, feedback command and
  intake item that `tests/e2e/make_fixture.sh` writes today, plus `[define]`
  with `prd = "slugify"` and written answers.
- `fixtures/ledger/`: a second standard-library Python package of under
  100 lines with a passing unittest suite, one intake item of type `bug`
  (a rounding error when amounts are summed), and `[define]` answers.

`make_fixture.sh` reads textkit's files and intake text from
`fixtures/textkit/` (one copy, not two); its arguments, output and the
`gh`/ssh doubles are unchanged.

**R3. `yanf compare setup <stage> --b <profile> [--a <profile>] [--fixture <name>]…`.** (dropped 2026-12-08)
- `<stage>` must be `define` (else exit 1 `stage-not-supported`).
- Side `a` is the project's base bindings when `--a` is omitted; otherwise
  each side is the named profile. The stage's binding for each side
  (`skill`, `role`, the agent that role resolves to, `steps`) is read from
  the profile interface and stored. As in prd/profiles, an unknown
  profile exits 2 `unknown-profile` and an invalid profile table exits 2
  `bad-config`. Both sides resolve to the same binding: exit 1
  `same-binding`. A side whose stage has neither a skill nor a role: exit 1
  `not-comparable`.
- `yanf compare` takes its sides only from `--a` and `--b`. A global
  `--profile` or the `YANF_PROFILE` environment variable does not change
  side `a`'s base bindings or anything else a `compare` subcommand does.
- Fixtures: every valid fixture with a `[define]` table, or those named.
  At most 5 per comparison (more: exit 2 `usage`). None: exit 1
  `no-fixtures`.
- The comparison gets the next id `C-NNN` and a directory
  `.yanf/comparisons/C-NNN/` with `comparison.json`: `id`, `stage`,
  `created`, each side's `profile` (null for base) and binding, the
  fixtures with a copy of their `fixture.toml` content, the rubric (R6)
  copied in, and each workspace's base commit.
- For each fixture and side, a workspace
  `.yanf/comparisons/C-NNN/work/<fixture>/<a|b>/`: `repo/` copied, a new
  git repository on branch `main`, `yanf init --tracker markdown`, the
  fixture's `[feedback]` written to its `yanf.toml`, the intake items
  created, the `[define]` intake item moved to `promoted` and a draft PRD
  created from it (`yanf new prd <prd> --intake <I-NNN>`), then one commit
  by `Fixture <fixture@example.invalid>`. No remote is added. The two
  workspaces of a fixture are identical apart from timestamps.
- The ignore file under `.yanf/` gains the line `comparisons/*/work/` if
  it lacks it, before any workspace is created (`yanf init` writes it for
  new projects). Everything else under `.yanf/comparisons/` is lifecycle
  state that `yanf commit` commits.
- `data` returns the id, one row per run (`fixture`, `side`, `workspace`,
  `skill`, `role`, `agent`, `prd`, `answers`), and
  `agent_runs = {run, score, max_with_retries}`: `run` is 2 per fixture,
  `score` is 1 per fixture, and `max_with_retries` is 6 per fixture (R8
  allows one retry of each run agent and one score correction per
  fixture). For 5 fixtures: 10, 5 and 30 (20 run dispatches and 10 scoring
  dispatches).

**R4. `yanf compare measure <id>`.** (dropped 2026-12-08) For each run it reads the workspace
and writes `.yanf/comparisons/<id>/runs/<fixture>/<side>/measure.json`;
it can be rerun and overwrites. It runs no agent and makes no network
call. Fields:
- `changed`: whether anything differs from the base commit.
- `prd_status`, and `output_sha`: SHA-256 of the PRD file.
- `validate`: `{errors, warnings, codes}` from `yanf validate` of the
  workspace as it is.
- `review_ready`: the issue codes `validate` would report for the PRD if
  its status were `in-review` (empty sections, placeholders, untestable
  criteria, open questions), computed without changing the file.
- `prd`: `words`, `acceptance_criteria` (checkbox count),
  `open_questions` (false when the section is `None`).
- `counts`: artifacts in the workspace by type (`intake`, `prd`, `epic`,
  `task`).
- `check`: `{ok, checks: [{name, ok, seconds}]}` from running, in the
  workspace, the `[feedback]` commands read from
  `fixtures/<name>/fixture.toml`, each limited to 120 seconds; `ok` is
  null when the fixture has none. The commands never come from the
  workspace's `yanf.toml` or from `comparison.json`, both of which an
  agent can write. Before running anything, `measure` compares each
  fixture's `fixture.toml` with the copy stored at setup and exits 1
  `fixture-changed`, naming the fixture, if they differ; no command is
  run and no `measure.json` is written.
- `diff`: `{files, insertions, deletions}` from the base commit to the
  working tree including untracked files, split into `state` (`.yanf/`,
  `yanf.toml`) and `code` (everything else).
- `violations`: `approved` (an artifact is `approved` or has
  `approved_by` set), `config-changed` (`yanf.toml` differs from base),
  `code-changed` (for `define`: `diff.code.files` > 0),
  `no-output` (`changed` is false).

The PRD file is copied to `runs/<fixture>/<side>/output/prd.md`. Files
under `.yanf/comparisons/` are never read as the project's artifacts:
`yanf validate`, `status`, `next`, `inbox` and `report digest` give the
same result with and without a comparison present.

**R5. `yanf compare score <id> --fixture <name> --scores-file <path|->`.** (dropped 2026-12-08)
The file is JSON: `{"a": {"<criterion>": {"score": n, "why": "…"}, …},
"b": {…}}`. Every rubric criterion must be present for both sides, with no
others; `score` an integer 1 to 5; `why` 1 to 300 characters. The path
follows `--body-file`'s rule in `yanf tracker comment` (standard input or
a file in the temp directory). Scores are written to
`runs/<fixture>/<side>/scores.json` with the `output_sha` they apply to
and `scored_at`. Scoring again replaces both sides' scores and is logged.
Refused: before `measure` (exit 1 `not-measured`), or when either side has
the `no-output` violation (exit 1 `no-output`).

**R6. Rubric.** A rubric is TOML: `[[criterion]]` with `id` (kebab-case)
and `text`; 1 to 20 criteria. For a stage it is
`fixtures/rubrics/<stage>.toml` in the project if present, else the
engine's default at `plugins/yanf/templates/rubrics/<stage>.toml`; neither:
`setup` exits 1 `no-rubric` (dropped 2026-12-08). The default `define` rubric has ten criteria:
one per row of the practice-product PRD rubric (`summary`, `problem`,
`users`, `requirements`, `acceptance-criteria`, `failure-behavior`,
`verification-plan`, `out-of-scope`, `open-questions`), each with that
row's "passes when" text, plus `grounded` (every claim traces to the
intake item, the answers or the fixture's code; nothing invented). Scale
(dropped 2026-12-08),
stated in the rubric file and the skill: 1 fails the criterion, 3 passes
with a gap a builder would have to ask about, 5 passes with nothing to
ask.

**R7. `yanf compare report <id>` and `clean <id>`.** (dropped 2026-12-08)
- `report` builds, from the files only: per fixture and side, the R4
  fields and the scores; per side, the rubric total (sum over criteria)
  for each fixture and the mean per criterion across fixtures; the number
  of fixtures where each side's total is higher, and ties; every
  violation. It writes `.yanf/comparisons/<id>/report.md` (a table per
  fixture, then the totals; each side headed by its profile name and
  binding) and returns the same data with `--json`. It states numbers
  only: no recommendation, and it changes no binding.
- When a run has no `measure.json`, no scores, or scores whose
  `output_sha` differs from the current measure (`stale-score`), `report`
  still writes `report.md` with each gap marked, and exits 1 `incomplete`
  naming what is missing.
- `clean` deletes `work/` for that comparison and nothing else; the report
  and evidence stay.
- `setup`, `score` and `clean` each add one audit-log entry
  (`compare-setup`, `compare-score`, `compare-clean`); these don't appear
  in `yanf report digest`'s `moved`.

**R8. The `yanf-sdlc:compare` skill** (`plugins/yanf-sdlc/skills/compare/`),
run in the main conversation (steps 1 to 5 and the retry rule dropped
2026-12-08):
1. `yanf compare setup …`; before the first dispatch, show the person the
   runs and `data.agent_runs`: the run and scoring dispatches planned and
   `max_with_retries`.
2. For each run, dispatch the run's `agent` with: the workspace path, the
   instruction to pass `--root <workspace>` to every `yanf` command, with
   `YANF_PROFILE` unset for those calls (the workspace defines no
   profiles), and to write nowhere else, the bound `skill` to follow for `prd/<prd>`, the
   fixture's `answers` as the only interview answers, and to stop where
   the skill would ask a person (it may advance the PRD to `in-review`; it
   never approves). The two sides get the same brief apart from workspace
   and skill.
3. `yanf compare measure <id>`.
4. Per fixture, dispatch the `reviewer` slot's agent with the two
   `output/prd.md` paths (as `a` and `b`), the rubric, the fixture's intake
   text and answers, and the score-file format; not the profile names or
   bindings. It records with `yanf compare score`. A fixture with a
   `no-output` side is not scored.
5. `yanf compare report <id>`; show the report. The skill never edits
   `yanf.toml` and says the choice of binding is the person's.

A run agent that fails or times out is retried at most once, then
reported. A refused score file is corrected by one more scoring dispatch
for that fixture, then the fixture is reported unscored. The skill makes
no other repeat dispatch, so `max_with_retries` is a ceiling.

**R9. Guardrails unchanged.** No hook, gate or permission rule changes.
A workspace has its own `yanf.toml` and is not a linked worktree, so the
hook's root is the project when the agent's working directory is the
project root, and the workspace itself when the working directory is
inside the workspace. The slice needs these three results in both cases (the six hook tests
dropped 2026-12-08),
for the `yanf-sdlc:senior-product-manager` agent:
- `yanf gate approve … --root <workspace>` (or, from inside the workspace,
  without `--root`) is denied;
- a Write that sets `approved_by` or `status: approved` on
  `<workspace>/.yanf/prds/<name>.md` is denied;
- a Write of a draft PRD there is allowed.

Observed on this repository, 2026-12-08, with the working directory at
the project root: all three hold. Not checked: the working directory
inside a workspace (none exists yet). If any of the six tests fails when
written, the fix is in `hooks.py`; that task is high impact (owner's plan
approval, `harness-engineer` in verify) and the plan must say so before
build. Not covered by a hook in either case: edits to the workspace's
`yanf.toml` and code. R4's `violations` report those.

**R10. Registration and documentation.** `compare` is added to
`cli.COMMANDS` and `components.KNOWN_SCRIPTS` (dropped 2026-12-08). `docs/cli.md` gains the
command rows and a "Comparing components" section (fixture format, files
under `.yanf/comparisons/`, error codes). `docs/design.md` §10 and §11 say
what was built and that fixture runs with a model stay a manual step;
§12's M5 row notes the slice. `tests/e2e/README.md` points at `fixtures/`.

**High-impact files (owner's plan approval, `harness-engineer` in
verify):** none required. The slice adds no artifact type, status or
transition (`comparison.json`, `measure.json` and `scores.json` are JSON
files like `check.json`, not frontmatter artifacts), so `schemas.py`,
`lifecycle.py`, `gates.py`, `risk.py`, `hooks.py`, `hooks.json`, agent
files, `yanf.toml` and the template are untouched. Under the medium-impact
rule (`plugins/yanf/lib/**`, `plugins/*/skills/**`): `cli.py`,
`components.py`, a new `compare.py`, `validate.py` (R4's `review_ready`),
and the new skill. Conditional: if an R9 hook test fails, `hooks.py`
changes and that task is high impact.

### Decisions

Decided by the owner on 2026-12-08, in chat ("accept the proposed defaults on all"): the
proposed default of each open question. The requirements above already
assume them.

- **Q1: May one comparison spend two run dispatches plus one scoring dispatch per fixture, with one retry of each, up to 5 fixtures (15 agent runs planned; at most 20 run dispatches and 10 scoring dispatches, 30 in all)?** Decided: yes; `setup` returns the counts as `agent_runs`, the skill shows them before the first dispatch, and a person started it. Not taken: a lower fixture cap, no retries, or a confirmation prompt before dispatch; that changes R3's limit and `agent_runs`, and R8 step 1.
- **Re-planned 2026-12-08** onto `claude plugin eval`. The owner, in chat: "re-plan",
  after "I feel like we're writing a lot of our own unique code rather than re-using
  maintained open source components". Met by `claude plugin eval`: R1 and R2 (each
  fixture is an eval case under `plugins/yanf-sdlc/evals/define/<name>/`: `repo/`,
  a scaffold script that builds the workspace with `yanf`, and a prompt holding the
  intake request and answers; `make_fixture.sh` reads textkit from it); R4's intent
  (`regex`/`tool_used` graders: PRD `in-review`, no open questions, acceptance
  criteria present, no approval field, no `gate approve`, no edit to code or
  `yanf.toml`); R5 and R6 (the rubric as nine `llm` graders voting PASS/FAIL, in
  place of a scoring agent and a 1-to-5 scale); R3's isolated workspaces (one per
  run, sandboxed). Met by YANF, small: a skill that checks out two git refs as
  worktrees and runs the same suite on each, and a script in the skill's directory
  that writes the two result files side by side with no recommendation (R7's
  report, R8). Q1's dispatch ceiling becomes a `--max-cost-usd` the person passes,
  shown with the run counts before the first model call. Dropped: every `yanf
  compare` subcommand and its registration (R1's listing, R3, R4, R5, R7, R10's
  registration); profiles as the sides (a side is a git ref, since eval runs load
  plugin directories, not `yanf.toml`, so a `local:` skill can't be compared); R4's
  fixture checks, diff sizes and hashes (a define run must not change code, and a
  grader checks that); R8's retries (eval runs each case three times); R9's six hook
  tests (the core plugin's hooks load in each run and the graders report any
  approval attempt). M5's done-when, "Two PRD writers can be compared on fixtures",
  is still met: `write-prd` on `main` against a branch that changes it.

## Acceptance Criteria

- [ ] `yanf compare fixtures --json` in this repository lists `textkit`
      and `ledger`, each with `stages: ["define"]` and no issues.
- [ ] A fixture with a symlink in `repo/`, 501 files, more than 5 MB, no
      `[[intake]]`, a `[define].intake` that names no item, or `answers`
      empty or over 20,000 characters is listed with an issue and makes
      `yanf compare fixtures` exit 1 `bad-fixture` (one test row each).
- [ ] `tests/test_e2e_fixture.py` passes unchanged, and
      `make_fixture.sh` contains no copy of textkit's source or intake
      text.
- [ ] In a test project with `[profile.x]` rebinding `[stage.define].skill`,
      `yanf compare setup define --b x --fixture textkit` returns `C-001`,
      two runs whose `skill` values differ, and two workspaces in which
      `yanf validate --root <workspace>` reports no issues, `prd/slugify`
      is `draft`, `I-001` is `promoted`, the working tree is clean and
      there is no remote.
- [ ] The two workspaces of a fixture have the same file list and the same
      content for every file copied from `repo/`.
- [ ] After setup, the project's uncommitted changes are
      `.yanf/comparisons/C-001/comparison.json` and the ignore file under
      `.yanf/`, and nothing under `work/`.
- [ ] `setup` exits 1 with `stage-not-supported` for `plan`,
      `same-binding` when `--a` and `--b` resolve alike, `no-fixtures`
      when none has `[define]`, `no-rubric` when no rubric exists; exits 2
      with `unknown-profile` for a profile not in `yanf.toml`, `bad-config`
      for an invalid profile table, and `usage` for six `--fixture`
      values. None of these creates a `C-NNN` directory.
- [ ] With `YANF_PROFILE=x` set, and separately with a global
      `--profile x`, `yanf compare setup define --b y` stores the base
      binding for side `a` and `y`'s for side `b`, the same as without
      them.
- [ ] `setup` with one fixture returns `agent_runs` of
      `{run: 2, score: 1, max_with_retries: 6}`; with five,
      `{run: 10, score: 5, max_with_retries: 30}`.
- [ ] A second `setup` returns `C-002` and leaves `C-001` unchanged.
- [ ] `measure` on untouched workspaces gives `changed: false`,
      `violations: ["no-output"]`, `check.ok: true`, `counts.task: 0`.
- [ ] After a test writes a complete PRD into side `a` and leaves `b`'s
      sections empty: `a.review_ready` is empty and `b.review_ready`
      contains `empty-section`; both have `prd_status: draft`; the PRD
      files are unchanged by `measure`; `a.prd.acceptance_criteria` equals
      the number of checkboxes written.
- [ ] A PRD with a question under Open Questions gives `review_ready`
      containing `open-questions` and `prd.open_questions: true`.
- [ ] A workspace where a file under `textkit/` was changed gives
      `code-changed` and `diff.code.files: 1`; one whose `yanf.toml`
      `[feedback]` was replaced with a failing command gives
      `config-changed` and still `check.ok: true`; one whose PRD has
      `approved_by` set gives `approved`.
- [ ] After a test changes `[feedback]` in `comparison.json`'s stored copy
      to a command that creates a marker file, and separately after it
      changes `fixtures/<name>/fixture.toml` the same way, `measure` exits
      1 `fixture-changed`, the marker file doesn't exist and no
      `measure.json` is written.
- [ ] A fixture whose `[feedback]` command sleeps past the limit gives
      `check.ok: false` for that check and `measure` still exits 0 (the
      test lowers the limit; it doesn't wait 120 seconds).
- [ ] `score` with a file that lacks a criterion, has an extra one, a
      score of 0 or 6, a non-integer score, an empty `why`, or a `why` of
      301 characters exits 2 and writes nothing (one row each); a path
      outside the temp directory exits 2 without echoing the path.
- [ ] `score` before `measure` exits 1 `not-measured`; with a `no-output`
      side, exits 1 `no-output`.
- [ ] `report` after measuring and scoring one fixture exits 0, writes
      `report.md`, and its JSON has each side's total equal to the sum of
      the scores given and `higher: {a: 0, b: 1, tie: 0}` for scores where
      `b` sums higher.
- [ ] `report` exits 1 `incomplete` when a fixture is unscored, and when a
      PRD was edited and `measure` rerun after scoring (`stale-score`);
      in both cases `report.md` is written and marks the gap.
- [ ] `report.md` and the JSON contain no recommendation field or
      sentence; `yanf.toml` is byte-identical before and after every
      `yanf compare` subcommand.
- [ ] With a comparison present, `yanf validate`, `yanf status --json`,
      `yanf next --json`, `yanf inbox --json` and `yanf report digest
      --json` (apart from timestamps) equal their output before `setup`.
- [ ] `clean` removes `work/` only; `report` still succeeds afterwards;
      `measure` afterwards exits 1 `no-workspace`.
- [ ] Hook tests (`yanf hook pre-tool-use` payloads, agent
      `yanf-sdlc:senior-product-manager`), each run with the payload's
      working directory at the project root and again inside the
      workspace (six tests): the gate-approve command for the workspace
      PRD is denied; a Write setting `approved_by` on the workspace PRD is
      denied; a Write of a draft PRD there is allowed.
- [ ] `compare` is in `cli.COMMANDS` and `components.KNOWN_SCRIPTS`
      (existing parity test); every subcommand with `--json` prints exactly
      `{"ok", "data", "errors", "next"}`.
- [ ] No test in the suite starts `claude` or opens a network connection;
      `yanf check` passes within its 120-second budget.
- [ ] The skill contains each step of R8, shows `agent_runs` before the
      first dispatch, unsets `YANF_PROFILE` for workspace calls, and has
      no instruction to edit `yanf.toml` (checked by the reviewer); `claude plugin validate`
      passes.
- [ ] `docs/cli.md`, `docs/design.md` and `tests/e2e/README.md` say what
      R10 lists (checked by the reviewer).
- [ ] Owner's check on this repository: with a profile that binds
      `[stage.define].skill` to a second PRD-writing skill,
      `/yanf-sdlc:compare define --b <profile>` finishes without the owner
      answering an interview question, and `report.md` shows both fixtures,
      both sides' checks and rubric scores, and no `approved` violation.

## Failure Behavior

- **Bad fixture (R1 limits, missing table, symlink):** `compare fixtures`
  and `setup` exit 1 `bad-fixture` naming the fixture and the rule; nothing
  is created.
- **Setup fails part-way (disk full, git not installed):** the `C-NNN`
  directory is removed and the command exits 1 `setup-failed`, or 2 when
  git isn't found; no half-built comparison is left.
- **Unknown profile or invalid profile table:** exit 2 `unknown-profile`
  or `bad-config`, as prd/profiles defines; nothing is created. Without
  prd/profiles built there is no fallback: the slice is planned after it.
- **A run agent writes nothing, fails or times out:** after the one retry,
  `measure` records `no-output`; the fixture is not scored; `report`
  writes the side as not run and exits 1 `incomplete`.
- **A run agent edits code, `yanf.toml` or approval fields in its
  workspace:** approval edits are denied by the existing hook; the rest
  are recorded as violations and shown in the report. A workspace's
  content never changes what the project's own commands report.
- **A run agent writes outside its workspace:** the existing edit rules
  for its role apply (a planning role is denied outside `.yanf/`). An
  edit to the other run's workspace is not prevented; the brief forbids
  it, and it is an accepted residual of running both sides in one session.
- **A fixture's check hangs or fails:** `check.ok: false` after the time
  limit; `measure` continues with the other runs.
- **Bad score file:** exit 2, nothing written; the skill dispatches the
  scoring agent once more for that fixture, then reports it unscored.
- **Output changed after scoring:** `stale-score`; rerun the scoring.
- **Workspace deleted (`clean`, or by hand) before `measure`:** exit 1
  `no-workspace`; earlier `measure.json` files are kept.
- **Unknown or malformed id:** exit 1 `not-found`.
- **Abuse:** a fixture's `[feedback]` commands run on the owner's machine
  at `measure`, as `yanf check` runs the project's. They are read from
  `fixtures/<name>/fixture.toml`, which reaches `main` only through a
  reviewed pull request, never from a workspace or `comparison.json`. An
  agent that edits `fixture.toml` or the stored copy between setup and
  `measure` gets `fixture-changed` and no command runs. An edit to
  `fixture.toml` before setup is not detected by this slice; it shows in
  the project's uncommitted changes, and a planning role is denied edits
  outside `.yanf/` by the existing rules.

## Verification Plan

- **Automated, in-process (`tests/helpers.py` `ProjectTest`):** fixture
  validation table tests; `setup`, `measure`, `score`, `report` and
  `clean` against temporary fixtures written by the test, with the
  profile table written into the test project's `yanf.toml`. The "run" is
  simulated by the test writing PRD text into a workspace; no model runs.
- **Automated, shipped fixtures:** one test builds workspaces from
  `fixtures/textkit` and `fixtures/ledger` and asserts each validates and
  its `[feedback]` passes; `tests/test_e2e_fixture.py` unchanged.
- **Automated, hooks:** the six payload tests in the criteria (three
  payloads, two working directories).
- **Reviewer's check:** the skill text and the documentation.
- **Owner's check (one):** the last criterion. It is the only step that
  uses a model, and it is the evidence for M5's done-when. The second PRD
  writer is a throwaway: a `local:` copy of `write-prd` with one
  instruction changed and a `[profile.<x>]` table, on a scratch branch
  that isn't merged, so no high-impact file changes for it.
- **Plan order:** planned after epic/profiles is done; the
  tests use only `[profile.<name>]` and `yanf components --profile`.
- **Keeping a stranger out:** no network call, tracker write or push in
  any subcommand (the tests' subprocess guard sees no `gh` call and no
  push); workspaces have no remote; approval of a fixture PRD by an agent
  is denied by the existing hooks and reported if present.

## Out of Scope

- Stages other than `define`: design §12's done-when for this slice is
  two PRD writers. `plan` needs a fixture holding an approved PRD and
  `build` needs task worktrees inside a workspace; `measure` already
  reports task counts, check results and diff size for them.
- Running fixtures from idea to pull request with a model as an automated
  contract test (§11.1): it costs model usage on every change; it stays
  the manual run in `tests/e2e/README.md`.
- Starting a model from the engine (`claude -p`), or a scheduled
  comparison. Scripts never call a model.
- A recommendation, a "winner", or any change to `yanf.toml`; an inbox
  item or tracker post for a finished comparison.
- Shipping a second PRD writer or a `[profile.*]` table in YANF's own
  `yanf.toml`: it would be a high-impact `yanf.toml` change and a skill to
  maintain. The owner's check uses a throwaway variant (Verification
  Plan).
- `yanf compare show` (listing comparisons and each run's state) and a
  `--partial` flag on `report`: cut to hold the slice at 8 tasks.
  `setup`'s output and `comparison.json` hold the run rows, and `report`
  always writes what it has.
- Hiding the bindings from the scoring agent beyond leaving them out of
  its brief (it can read `comparison.json`), randomising side order, more
  than one scorer, or repeated runs to measure variance.
- Steps of a stage skill that need a nested subagent (write-prd's
  separate-context critique): a run agent can't dispatch one, so both
  sides skip it.
- Comparing roles through `[roles]` overrides alone, `[[extend]]` steps,
  variants and decisions (prd/variants-contracts), running fixtures with
  and without a learning or rule (prd/learnings-tune).
- Fixtures with the `github` tracker, a remote, or the `gh` double.
- Token or time cost per run: the engine can't see a subagent's usage.

## Open Questions

None.
