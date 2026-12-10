# YANF design (draft v1)

Status: M1 (engine core) and M2 (conductor, default roles, hooks) are built, and M2.5 (dogfooding) is done: M3 was planned and built through YANF's own lifecycle. M3 adds the GitHub tracker and `yanf forge` for GitHub and GitLab; the Jira tracker is deferred (§12). See `docs/cli.md`. The rest is design.

## 1. Goal

YANF is a product and software factory for Claude Code. It carries work from
an idea to a merged pull request, with a person approving the two decisions
that matter most: **what gets built** (the PRD) and **what reaches main** (the
merge).

YANF is **not** a fixed pipeline. It is a small engine plus a way to
**compose** skills, roles (subagents) and scripts into a lifecycle. The
lifecycle that ships with it is one composition. You can add stages and roles
nobody has thought of yet, and replace any component when a better one turns
up, without changing the engine.

## 2. Design principles

1. **Scripts do the rote work; agents do the judgment.** Anything that gives
   the same output for the same input (state, validation, status reports,
   tracker sync, gate checks) is a Python script. It runs, and its output goes
   to an agent. Scripts are executed rather than loaded, so their source never
   uses context, and they behave the same every time.
2. **Components talk only through artifacts.** Stages read and write typed
   files in `.yanf/` (PRD, epic, task, verify report…) that pass a validator.
   No component calls another directly. That's what makes them replaceable:
   if the replacement produces a valid artifact, the rest of the lifecycle
   doesn't care who made it.
3. **The lifecycle is configuration.** `yanf.toml` maps each stage to the
   component that runs it. Swapping a component, or adding a stage or role, is
   a config change.
4. **Rules that must always hold are hooks, not prose.** Gates are enforced by
   `PreToolUse` hooks and permissions. Instructions in a skill are not
   guaranteed to be followed.
5. **Use Claude Code's own extension points.** Skills, subagents, hooks,
   plugins, `bin/` and marketplaces. No custom agent runtime.
6. **State comes from files.** Status is computed from artifact frontmatter
   and git, so there's no separate database to drift out of sync. An
   append-only `.yanf/log.jsonl` records who did what.
7. **The habits are built in.** People direct and judge; agents execute.
   Every habit in [habits.md](habits.md) has a feature that makes it the
   default: precise PRDs, whole-task handoff, a single inbox, fast feedback,
   limits instead of watching, and continuous tuning.

## 3. Building blocks

Every component is one of five kinds. Choosing the right kind is most of the
design work.

| Kind | Claude Code mechanism | Use it when | Examples |
|---|---|---|---|
| **Script** | Python command run through Bash; JSON output | Same input → same output, no judgment needed | `yanf status`, `yanf validate`, `yanf next`, tracker sync, `yanf report standup` |
| **Skill** | `SKILL.md` + `references/` + `scripts/` | A procedure that needs judgment, run in the current context or a forked one (`context: fork`) | write-prd, decompose-epic, open-pr |
| **Role** | Subagent (`agents/*.md`): `tools`, `model`, `skills`, `isolation: worktree`; bound to a slot in `[roles]` | Work that needs its own context, limited tools, a different model, or parallel copies | Senior Product Manager, Software Architect, Principal Reviewer, implementer, qa (§3.1) |
| **Gate** | `PreToolUse` hook + `yanf gate` + permission rules | Something must never happen without a person | PRD approval, merge |
| **Conductor** | One skill: `/yanf:run` | Routing only: ask `yanf next`, invoke the component it names, check the output | — |

The **conductor never does stage work itself.** It loops:

```
yanf next --json            # script: which stage, which component, which inputs
→ invoke that component     # skill / role / script
→ yanf validate <artifact>  # script: does the output meet the contract?
→ yanf advance <ref>        # script: record the transition (`yanf tracker sync` mirrors it)
```

You can also skip the conductor and call any stage directly
(`/yanf-sdlc:write-prd`), as in ccpm today.

### 3.1 Roles

A role is a subagent with a charter: what it owns, what it produces, what
tools it gets, and what it must never do. Stages refer to **role slots**
(`architect`, `reviewer`, …), not to specific agent files. `[roles]` in
`yanf.toml` binds each slot to an agent, so a role can be replaced, or a new
one added, without touching any stage.

```toml
[roles]
product-manager = "yanf-sdlc:senior-product-manager"
architect       = "yanf-sdlc:software-architect"
reviewer        = "yanf-sdlc:principal-reviewer"
implementer     = "yanf-sdlc:implementer"
qa              = "yanf-sdlc:principal-reviewer"   # QA is a step by default; see below
security        = "local:security-reviewer"   # project-defined; see §3.2
research        = "Explore"                   # a built-in agent can fill a slot directly
```

**How roles extend Claude Code's built-in agents.** Claude Code's agent
files don't inherit from one another, so "extends" means: start from the
built-in agent's tool set and purpose, then add a charter, preloaded skills
and narrower permissions. Each role has two parts:

- **Agent file** (`agents/<role>.md`): frontmatter for `tools`, `model`,
  `effort` and `skills`, and a body with the charter.
- **Practice skill** (`skills/practice-<area>/`): the role's working
  knowledge, such as rubrics, checklists, templates and scripts. It's
  preloaded into the agent through `skills:`, and the same skill can be loaded
  in your main conversation for interactive work.

That split matters because a subagent runs to completion and returns a result;
it can't hold a back-and-forth conversation with you. Work that needs your
input, like the PRD interview, runs in the main conversation with the
practice skill loaded. Work that doesn't, such as critiquing a draft, rating
risk or reviewing a diff, is delegated to the agent.

**Roles write artifacts through `yanf`, not freely.** Planning and review
roles can edit only `.yanf/**`, enforced by the task-scope hook. Where an
artifact has a command (`yanf new`, `yanf review record`, `yanf risk set`),
roles use it rather than editing frontmatter by hand.

#### Senior Product Manager (`product-manager`)

| | |
|---|---|
| **Extends** | `general-purpose`, with a narrower tool set |
| **Owns** | intake triage, define (PRD), the PM loop's judgment step (§9.1), PRD approval packets |
| **Produces** | PRDs, triage decisions on intake items, proposals, digest narrative |
| **Practice skill** | `practice-product`: PRD template and quality rubric (testable acceptance criteria, failure behavior, verification plan, explicit out-of-scope), interview questions, prioritization method |
| **Tools** | Read, Grep, Glob; Edit/Write on `.yanf/**` only; WebSearch, WebFetch for research; `yanf` commands for intake, proposals, reports |
| **Never** | Approve a PRD, accept a proposal, change priority directly, edit code |
| **Habit it carries** | Habit 1: refuses to send a PRD for approval while acceptance criteria are vague or a failure case is unaddressed |

#### Software Architect (`architect`)

| | |
|---|---|
| **Extends** | `Plan` (read-only research for planning) |
| **Owns** | plan: epic, task decomposition, `depends_on` / `conflicts_with`, task `scope`, risk rating (§8.1), contracts at the system's edges; designs the variants when a PRD is contested |
| **Produces** | Epic, tasks, contract artifacts, variant briefs, readiness fixes for the codebase |
| **Practice skill** | `practice-architecture`: decomposition guidance (small tasks, ≤10 per epic, written requirements), boundary and interface checklist, risk-rating guide, ADR template |
| **Tools** | Read, Grep, Glob; read-only Bash (`git log`, `git show`, `yanf deps`, `yanf risk assess`); Edit/Write on `.yanf/**` only |
| **Never** | Write production code, lower a risk rating, approve its own plan |
| **Habit it carries** | Habit 5: spends the effort on direction and contracts between modules; habit 3: flags codebase readiness gaps as tasks |

#### Principal Reviewer (`reviewer`)

| | |
|---|---|
| **Extends** | `Explore` (read-only) plus the built-in `/code-review` approach |
| **Owns** | first-pass code review in verify; plan review (always for high-risk tasks); the review guide in each pull request; decision artifacts comparing variants |
| **Produces** | Review records (PASS/FAIL with findings ranked by severity), review guide, decisions, fix-task drafts |
| **Checks** | Correctness against the task's acceptance criteria; security; common bugs; edits outside the task's `scope`; whether the actual diff justifies a higher risk rating; contract tests still pass |
| **Practice skill** | `practice-review`: review checklist, severity scale, review-guide template. The project's rules (`.claude/rules/`) are loaded by Claude Code, not by the skill; the verify skill lists a task's rules in the reviewer's brief (`yanf tune --task`, §10) |
| **Tools** | Read, Grep, Glob; read-only Bash (`git diff`, `git log`, `yanf check`, `yanf risk assess`); `yanf review record`. **No Edit or Write**: it reports, it doesn't fix |
| **Never** | Review work produced in its own context; fix the code it's reviewing; approve or merge |
| **Habit it carries** | Habit 7: takes the first pass so your review can focus on design, effects on other systems and security boundaries |

**Model and effort.** The architect and reviewer default to the most capable
model at high effort, since mistakes there are the costliest. The product
manager and implementer default to `inherit`. All of these are
per-role settings in the agent file, so they can be tuned without touching
stages.

**Separation of duties.** The author of an artifact never reviews it: the
architect's plan is reviewed by the reviewer, the implementer's code by the
reviewer, and the reviewer's verdict by a person at the merge gate. The
conductor enforces this by never sending an artifact back to the role that
produced it for review.

#### Implementer (`implementer`)

| | |
|---|---|
| **Extends** | `general-purpose`, run with `isolation: worktree` |
| **Owns** | build: one task, in its own worktree and branch, from requirements to a passing `yanf check` |
| **Produces** | Commits on the task's branch; a progress log (`updates/T-NNN/progress.md`) recording what was done, decisions made and anything left open |
| **Works by** | Reading the task and its contract tests, with the project rules Claude Code loads from `.claude/rules/` for the files it reads or edits (§10), then working test-first: write the failing test, make it pass, run `yanf check`, repeat. Uses Superpowers' test-driven and subagent-driven skills when installed (§6) |
| **Practice skill** | `practice-implementation`: test-first loop, commit conventions (`T-NNN: <change>`), when to stop and ask, how to write the progress log |
| **Tools** | Read, Grep, Glob, Edit, Write, Bash, limited by the task's `scope` (hook asks before edits outside it); `yanf check`, `yanf advance` to `in-verify` |
| **Stops and reports, instead of guessing, when** | a requirement is ambiguous; the change needs files outside `scope`; a contract test would have to change; the same check fails three times for different reasons. It writes the blocker to the progress log and sets the task to `blocked`, which puts it in `yanf inbox` |
| **Never** | Edit `.yanf/` planning artifacts (PRD, epic, other tasks), change or delete contract tests, push to `main`, open the pull request (ship does that after verify), report done without a passing `yanf check` (hook-enforced) |
| **Habits it carries** | Habit 2: takes a whole task with its checks built in and works it to done without you; habit 4: uses the feedback loop rather than asking you to test |

Several implementers can run at once, one per task, as long as their tasks
have no `depends_on` between them and no overlap in `conflicts_with`.

#### QA: a step, not (yet) a separate agent

QA's job differs from code review: it checks that the *running* system
behaves as the acceptance criteria say, rather than reading the code. But
most of that work can be scripted, which suits YANF's split between scripts
and judgment:

- **Running the behavior checks is scripted.** End-to-end tests, app smoke
  tests, browser checks and contract tests are `[feedback]` suites, run by
  `yanf check --suite qa`, which saves the evidence (output, screenshots) with
  the verify report.
- **Judging the evidence against the acceptance criteria is review work**,
  so by default the `qa` slot is bound to the Principal Reviewer, which loads
  a `practice-qa` skill for that step.
- It must **not** be the implementer: the author doesn't verify its own work
  beyond `yanf check`.

```toml
[roles]
qa = "yanf-sdlc:principal-reviewer"   # default: same agent, practice-qa step
# qa = "local:qa-explorer"            # a project can bind a dedicated agent later
```

A project that needs exploratory testing, such as clicking through a UI
looking for what the tests don't cover, can bind `qa` to a dedicated agent
with browser tools. Nothing else changes.

**Settled in M2.** `practice-review` carries its own review procedure, so it
doesn't depend on preloading Claude Code's built-in `/code-review`. End-to-end
runs (`tests/e2e/`) confirmed the rest:
- Plugin agents are dispatched as `subagent_type: "yanf-sdlc:<agent>"`.
- Hooks receive the same name as `agent_type`, so role-based rules match
  subagents.
- The conductor runs independent builds in parallel worktrees.
- QA and review share one dispatch when the same agent fills both slots.

`yanf check` always uses the control checkout's `[feedback]`, so a task branch
can't change the checks it's judged by. Agents' edits to `yanf.toml` ask a
person.

### 3.2 Project-specific roles

Each project will need roles YANF doesn't ship: a payments reviewer, an
accessibility specialist, a data-migration expert, a "skill author" for
YANF itself. There are two ways to add one.

**1. A new role.** `yanf role new <slot>` scaffolds:

```
.claude/agents/<slot>.md                 # charter, tools, model; Claude Code loads it as a project agent
.claude/skills/practice-<slot>/SKILL.md  # the role's working knowledge
```

and adds `<slot> = "local:<slot>"` to `[roles]`. The project then uses the
slot as a stage step, an `[[extend]]` (e.g. only when certain paths change),
or as the reviewer for an impact rule (§8.1). `yanf components` checks the
files exist and the slot is used.

**2. Adapting a default role to the project, without forking it.** A
project often wants the Principal Reviewer as it is, plus knowledge of its own
API conventions. An overlay describes the difference:

```toml
# .yanf/roles/reviewer.toml
base          = "yanf-sdlc:principal-reviewer"
add_skills    = ["practice-our-api"]          # project skill in .claude/skills/
add_charter   = "roles/reviewer-extra.md"     # appended to the charter
model         = "inherit"                     # override a setting
# tools can only be narrowed, never widened, by an overlay
```

`yanf roles build` turns the base agent file plus the overlay into a
generated project agent (`.claude/agents/yanf-reviewer.md`) and points the
slot at it. Project agents take precedence over plugin agents in Claude
Code, and generating a plain agent file keeps this a normal Claude Code
mechanism. When the base role changes in a YANF update, rebuilding picks up
the change and keeps the project's additions.

**Discovering roles you didn't know you needed.** The PM loop watches for
clusters: the same kind of review finding repeatedly (e.g.
accessibility), or failures concentrated in one area. When they see one,
they raise a **proposal** for a new role or overlay, with the evidence. You
accept it, and `yanf role new` scaffolds it.

## 4. The `yanf` engine (Python)

A single command-line tool, shipped in the plugin's `bin/` so it's on
`PATH` whenever the plugin is enabled. It's also runnable outside Claude Code,
from cron, CI or a terminal.

**Conventions every command follows**

- Python ≥ 3.11. The engine imports only the standard library today
  (`tomllib`, `json`, `subprocess`, `urllib`), so nothing needs installing.
  That is not a rule: prefer a maintained library, a Claude Code feature or a
  code-host feature over hand-written parsers and enforcement (§8).
- `--json` prints one object for agents to read:
  `{"ok": bool, "data": …, "errors": [...], "next": [...]}`. Without
  `--json`, it prints short readable markdown.
- Exit codes: 0 ok, 1 validation or gate failure (expected, readable), 2 usage
  or environment error.
- Read commands have no side effects. Write commands accept `--dry-run` and are
  safe to repeat.
- No model calls inside scripts. If something needs judgment, the script
  reports the facts and an agent decides.
- No secrets in arguments. Credentials come from the environment or `gh`.

**Initial commands**

| Command | Purpose |
|---|---|
| `yanf init` | Create `.yanf/` and `yanf.toml` from a template |
| `yanf status` / `next` / `blocked` | Current state, computed from artifacts |
| `yanf validate [path]` | Check artifacts against their contracts |
| `yanf new <type> <name>` | Create an artifact with a skeleton and correct frontmatter (IDs, timestamps) |
| `yanf advance <ref> <status>` | Change an artifact's status; enforces allowed transitions; logs it |
| `yanf gate check <ref>` / `gate approve <ref>` | Gate state; **approve is human-only** (see §8) |
| `yanf deps <epic>` | Dependency order and parallel groups for an epic's tasks |
| `yanf tracker preflight / sync / record / comment` | Tracker adapter operations (§7). `pull` is planned for the PM loop (§9.1) |
| `yanf forge preflight / status / open / restack` | The code host (§7): pull request state and CI, opening a task's pull request, restacking after a merge. No merge command |
| `yanf report standup / digest` | Material for the PM loop |
| `yanf proposal new / accept / reject` | Record a proposed change to plan, priority or scope; **accept and reject are human-only** and apply or discard it through scripts |
| `yanf pm commit` | Markdown-only projects: commit PM-loop changes and push to the `yanf/pm` branch, opening or updating the rolling pull request; refuses any other branch |
| `yanf components` | List registered components; check that each stage binding exists |
| `yanf check [--task T-NNN]` | Run the `[feedback]` commands (lint, tests, app launch, browser checks); return short failure summaries and timings |
| `yanf inbox` | Everything waiting on a person: approvals, pull requests to review, blocked tasks, failed verifies. The one place to look. Command line only for now; `--json` is the stable interface a future web view will read |
| `yanf readiness` | Score the repo for agent work (docs, tests, feedback-loop time, error-message quality, module boundaries) and list fixes |
| `yanf tune [--days N] [--min-reports N] [--candidates]` | List the project's Claude Code rules (`.claude/rules/**/*.md`) with each rule's age and the verify reports and findings in its area; flag `paths-gone` and `quiet` rules as candidates to remove (§10). Writes nothing. `yanf tune --task T-NNN` lists the rules whose `paths` match a task's files, for a reviewer's brief |
| `yanf risk assess <task> [--diff]` | Apply risk rules and signals; report the floor for impact and likelihood and the resulting tier |
| `yanf risk set <task> impact=… likelihood=… --why "…"` | Record a rating; raising is open to anyone, **lowering is human-only** |
| `yanf review record <ref> --verdict PASS|FAIL` | Record a review (findings, severity, review guide) as an artifact; the only way the reviewer writes |
| `yanf role new <slot>` | Scaffold a project role: agent file, practice skill, `[roles]` slot |
| `yanf roles build` | Generate project agents from base roles plus `.yanf/roles/*.toml` overlays |
| `yanf discard <ref>` | Drop a task or prototype branch and mark its records discarded |

Skills pre-approve the commands they use, e.g.
`allowed-tools: Bash(yanf status *) Bash(yanf validate *)`, so routine calls
don't prompt.

## 5. Artifacts (the contracts)

All artifacts are markdown with frontmatter under `.yanf/`, with
schemas defined in the engine:

| Artifact | Path | Key fields |
|---|---|---|
| intake item | `.yanf/intake/I-NNN.md` | source, kind (idea/bug), triage status |
| PRD | `.yanf/prds/<name>.md` | status, approved_by, approved_at; required sections include acceptance criteria, failure behavior and a verification plan |
| epic | `.yanf/epics/<name>/epic.md` | prd, status, tracker_ref |
| task | `.yanf/epics/<name>/T-NNN.md` | status, depends_on, conflicts_with, parallel, tracker_ref, branch, `pr` (its pull request's http(s) URL, written by `yanf forge open`), `scope` (path globs it may edit), `impact`, `likelihood`, `risk` (tier from the matrix), `risk_why` (§8.1) |
| decision | `.yanf/epics/<name>/decisions/D-NNN.md` | the variants built, evidence for each, choice, chosen_by |
| contract | `.yanf/contracts/<name>.md` | edge tests (end-to-end, load) and the commands that run them; outlives rewrites |
| verify report | `.yanf/epics/<name>/updates/T-NNN/verify.md` | result PASS/FAIL, `yanf check` output, contract results, evidence links |
| restack conflict note | `.yanf/epics/<name>/updates/T-NNN/restack.json` | `{parent, base, files, at}`: written by `yanf forge restack` when merging the new base into the task's branch conflicts, deleted when a later restack of it succeeds. While it exists, `yanf inbox` shows a `restack-conflict` item. A JSON file, like `check.json`, not frontmatter |
| open failure note | `.yanf/epics/<name>/updates/T-NNN/open.json` | `{code, message, at, branch, commit}`: written by `yanf forge open` when it fails with `needs-person`, `host-error`, `push-rejected`, `push-failed` or `unsafe-push` (the message redacted; `commit` is the verified commit it was opening), deleted by the next `yanf forge open` of the task that succeeds. While it exists and `commit` is still the task's verified commit, `yanf inbox` shows an `open-failed` item and `yanf next` offers no ship action for the task (§7) |
| rule | `.claude/rules/<slug>.md` (outside `.yanf/`) | Claude Code's format, not a YANF schema: optional `paths` (the files it applies to) and the rule's text. Approved by merging the pull request that adds it, removed by one that deletes it. YANF stores nothing about it (§10) |
| proposal | `.yanf/proposals/P-NNN.md` (or a labelled tracker comment) | kind (reprioritize/split/close/scope), target refs, rationale, evidence, status (open/accepted/rejected), decided_by |
| report | `.yanf/reports/YYYY-MM-DD.md` (markdown-only projects) | the digest for that day |

IDs are local and **never renamed** (`T-001` stays `T-001`). The tracker key
goes in `tracker_ref`. This replaces ccpm's rename-and-`sed` step.

New artifact types can be added by projects or plugins: a schema file in
`.yanf/schemas/` registers it with `yanf validate`.

## 6. Composition: `yanf.toml`

The lifecycle is a list of stages. Each stage names the component that runs
it, what it consumes and produces, and an optional gate. Component references
use Claude Code's namespacing: `plugin:skill`, `plugin:agent`, or a script
command.

```toml
[lifecycle]
stages = ["intake", "define", "plan", "sync", "build", "verify", "ship"]

# [roles] binds role slots to agents; see §3.1.

[stage.define]
skill    = "yanf-sdlc:write-prd"
role     = "product-manager"            # role slot; see [roles] and §3.1
consumes = ["intake?"]
produces = ["prd"]
gate     = "human-approval"            # nothing downstream starts until approved

[stage.plan]
skill    = "yanf-sdlc:plan-epic"
role     = "architect"
consumes = ["prd:approved"]
produces = ["epic", "task"]

[stage.sync]
script   = "yanf tracker sync"          # deterministic: no agent

[stage.build]
per      = "task"                       # fan out; respects depends_on / conflicts_with
skill    = "yanf-sdlc:build"              # runs `yanf start`: one worktree per task
role     = "implementer"
consumes = ["task:open"]
produces = ["branch"]

[stage.verify]
per      = "task"
steps    = [
  { script = "yanf verify run-tests" },
  { role   = "reviewer" },
  { role   = "qa" },
]
produces = ["verify-report"]

[stage.ship]
per      = "task"
skill    = "yanf-sdlc:open-pr"          # one PR per task, with a review guide: design, cross-system effects, security boundaries
gate     = "human-merge"

# No stage follows a task after merge (§9.2): the ruleset's required checks
# test each change before it merges, and the digest reports CI on `main`.

# Feedback loop: every check a person would run, runnable by agents.
# Build can't report done until `yanf check` passes.
[feedback]
lint = "ruff check ."
test = "pytest -q"
app  = "make run-smoke"
budget_seconds = 120                    # readiness flags a slower loop

# When two designs both look right, build both and compare on evidence.
[stage.plan.variants]
when = "prd.contested"
count = 2
role = "reviewer"                       # writes the decision artifact; a person picks

# Risk = impact × likelihood; see §8.1 for the full [risk] configuration.

# Extension point: add a stage or step without editing the defaults.
[[extend]]
after = "verify"
role  = "security"                    # a project-defined slot (see [roles])
when  = "paths:src/auth/**"
```

There is no `learn` stage, and `yanf next` never offers one: the learn skill
(`/yanf-sdlc:learn`, §10) is run by hand in the main conversation, weekly
next to `yanf tune`.

**How the kinds of change map onto this:**

| You want to… | You do… |
|---|---|
| Replace a component (e.g. a better PRD writer) | Point `stage.define.skill` at it. It must produce a valid `prd`. |
| Add a role nobody planned for (security, data, docs, UX) | Write an agent file (plus an optional practice skill), add a slot in `[roles]`, use it as a step or an `[[extend]]` |
| Replace a role (e.g. a better reviewer) | Point its slot in `[roles]` at the new agent; no stage changes |
| Add a whole stage (threat-model, release notes, deploy) | Add it to `stages` with consumes/produces; add a schema if it produces a new artifact type |
| Try two components on the same input | `yanf.toml` profiles (`[profile.experimental]`) + fixture repos (§10) |
| Turn a stage off for small changes | A lighter `[profile.quick]`, e.g. no plan stage |
| Prototype before committing to a PRD | `[profile.discovery]`: build a throwaway prototype, then write the PRD from what you learned |
| Let agents fix bugs and clean up debt in the background | `[profile.maintenance]`: run on a schedule; picks low-risk items; still ends in a pull request |

`yanf components` checks every binding exists and reports what each stage
would run, before anything does.

## 7. Tracker adapters

The tracker adapter is a Python module in `trackers/` with a fixed interface
(`trackers/base.py`):

```python
class Tracker(Protocol):
    def preflight(self) -> dict: ...
    def sync(self, repo) -> dict: ...                          # created, updated, closed, operations, warnings
    def record(self, art, key, replace=False) -> dict: ...     # save a tracker key on an epic or task
    def create_epic(self, epic) -> Ref: ...
    def create_task(self, task, parent: Ref) -> Ref: ...
    def comment(self, art, body_md: str, key=None) -> dict: ... # ref, tracker, tracker_ref, action (and url, warnings)
    def transition(self, ref: Ref, status: str) -> None: ...   # canonical YANF status
    def get(self, ref: Ref) -> Issue: ...
    def is_approved(self, ref: Ref) -> Approval: ...           # who approved, when
```

`sync` is the operation that matters in M3: it brings the tracker in line
with the local files. The local files stay the source of truth, and nothing
flows back from the tracker yet. An adapter saves each `tracker_ref` right
after the item is created, so an interrupted sync keeps what it made.

| Adapter | How it talks to the tracker |
|---|---|
| `markdown` | No-op: the local files are the record. `comment` appends to the artifact's `updates/<ref>/log.md` |
| `github` (M3) | `gh` CLI, through `hostcli` (rate-limit retries after 2, 4 and 8 seconds; auth and network failures mapped to `auth` and `unreachable`; tokens and URL credentials redacted). One issue per epic and task, task issues linked to their epic as sub-issues (or listed in the epic's body when GitHub refuses), status and risk as `yanf:<status>` and `risk:<tier>` labels, closed when done, discarded or archived. An artifact that is already done, discarded or archived and has no issue gets none (prd/pm-digest R6: no create-then-close per finished item when a project with history switches tracker), and `yanf next` offers no sync for it. Bodies carry the title, status, risk and a link; artifact text only with `[tracker] sync_bodies = true`, since issues are often wider-shared than the repository. `preflight` warns when the repository is public. `comment` is implemented (`yanf tracker comment`): it adds a comment to the artifact's issue, or with a key keeps one comment per key, found again by a hidden marker (`<!-- yanf-note:<key> -->`) on its first line and edited in place. A keyed comment's marker, and the digest's date marker (`yanf report post`), match only comments written by the posting account: the account `gh` is authenticated as is read first (`gh api user`), and a comment is ours when its author's `user.id` is that account's id (the id survives a rename). Anyone else's comment carrying the marker is never edited and never stops the post; `warnings` gives their count. The comment list and the account reply are parsed from unredacted output (`hostcli.run_for_parse`, used by these two reads only), so text in someone's comment can't break the parse; what is parsed is compared and never shown, logged or put in an error. The body is guarded: before any call it is checked for size and for credentials (`common.outgoing_body`, `hostcli.check_body`). These refuse the comment (`secret-in-body`), naming line numbers only: a GitHub or GitLab token; an Anthropic API key, an OpenAI API key (plain or project; 32 or more characters after the prefix, holding a digit; neither key prefix counts mid-word or mid-path), an AWS access key id (long-term or temporary), a Slack token (bot, user, app, refresh or session) or a Google API key; the BEGIN line of a PEM private key (any label) or of a PGP private key block; a URL with userinfo; and a credential query parameter: `access_token`, `private_token`, `oauth_token`, `token` or `password` followed by `=` and any value at all, whatever it starts with (a quote, an angle bracket and a backslash included; only `&`, `#` or whitespace right after the `=` means no value), and `api_key`, `apikey`, `secret` or `client_secret` with a value of 8 or more characters, in quotes or not. The two looser patterns are sent redacted with a warning naming the line: a bare `user:secret@host`, and an authorization header value, including a quoted one (`"Authorization": "Bearer …"`, single or double quotes; a quoted name counts only with a quoted value, so `"Authorization": Bearer x` is not redacted, as before). Redaction can lengthen the text, so the size limits are checked again on what will be sent (`body-too-long`). `hostcli.redact` replaces the same formats in everything a host prints, and is narrower than the refusal in one place, because it runs over JSON it must not break: a query value is replaced up to its first quote, backslash or angle bracket (or `&`, `#`, whitespace), so what follows one of those stays visible (in a `password` value of `a`, a double quote, then `b`, the quote and the `b`); a value that starts with one of them stays visible whole (a `token` value in angle brackets, or one that starts with a backslash) unless it is quoted and holds none of `,:{}[]`, when it is replaced with its quotes; all of these are still refused in an outgoing body. An unquoted header value takes a backslash and the character after it together, so replacing it leaves an escaped quote in JSON whole. One known residual: an unquoted `Authorization: Digest …` value is replaced to the end of its line, as before this task, which in a one-line JSON reply can take the rest of the reply with it (the reads that must parse other people's text use `run_for_parse` for that reason). A PEM or PGP key is replaced through its END line when all that lies between is base64, whitespace or backslashes; otherwise the header and the lines of base64 directly after it (runs of 16 or more characters), so a key with no END line is covered, two comments in one reply are never joined, and a key with header lines after BEGIN (`Proc-Type: …`) loses only its BEGIN line. Tokens and keys are also found right after a JSON escape (`\n`, `\t`, `é`) |
| `jira` | **Deferred by the owner; not in M3's release.** `tracker = "jira"` exits 2 with `not-implemented`. The design stands: **ccpm-jira's approach**, through the Atlassian MCP connector. The script prints the operations as JSON (a `yanf-ref` search, then create, comment and transition, with ADF bodies already built), the agent performs them through MCP, then `yanf tracker record` saves the resulting keys |
| `jira-rest` (optional) | Jira REST with an API token from the environment, for runs with no agent at all (CI, cron). Same operations, applied directly. Reserved; a later PRD |

Adapters are chosen by name in `yanf.toml` (`tracker = "github"`). A project
that needs settings writes a `[tracker]` table with `type = "github"` instead
(TOML can't hold both): `sync_bodies`, `[tracker.status_map]` (YANF status to
the tracker's name for it, overriding only what it names) and
`[tracker.jira]` (reserved). Credentials never come from `yanf.toml`;
credential-like keys there are ignored with a warning. Loading an adapter
from a project or another plugin (`tracker = "./.yanf/adapters/linear.py"`),
so that adding Linear doesn't touch the engine, is still design.

**The `yanf-ref` label.** Every issue the GitHub tracker manages carries two
labels: `yanf-ref`, so one `gh issue list --label yanf-ref` read finds them
all, and `yanf-ref:<ref>` (`yanf-ref:T-004`, `yanf-ref:epic/login`), which
says which artifact the issue mirrors. Sync reads them this way:

- An artifact with a `tracker_ref` is matched to that issue number. If that
  issue isn't in the read (it lost its `yanf-ref` label, or was deleted or
  transferred), or its `yanf-ref:<ref>` label names a different artifact, the
  artifact is skipped with a warning and never created again; a person fixes
  the labels or runs `yanf tracker record <ref> <n> --replace`.
- An artifact with no `tracker_ref` is matched by its `yanf-ref:<ref>` label,
  and that number is recorded: an issue created by a run that stopped before
  saving its key is found, not duplicated. If several carry the label, the
  lowest number wins, with a warning.
- Only YANF's own labels (`yanf-ref`, `yanf-ref:*`, `yanf:*`, `risk:*`) are
  added or removed; other labels on an issue are left alone.

The label is a pointer from the issue to the local artifact. It carries no
state and no approval: a label a person adds in the tracker changes nothing
in `.yanf/` (approvals given in the tracker are a later PRD).

### Code-host adapters (pull requests)

Where pull requests live is configured separately from where issues live,
because the two are often different (e.g. Jira issues, GitHub pull requests).
`yanf.toml` sets `forge = "github" | "gitlab"` independently of `tracker`.
`yanf forge` (the `forge/` package) has a thin driver per host, one method
per host call, all through `hostcli`:

| Operation | github | gitlab |
|---|---|---|
| auth | `gh auth status` | `glab auth status` |
| stacking | `gh stack --help`, and `gh extension list` to rule out a third-party `stack` extension | `glab stack --help` |
| find a pull request for a branch | `gh pr list --head <b> --state all` (this repository's only, not a fork's) | `glab mr list --source-branch <b> --all` |
| view (state, review, CI, base) | `gh pr view --json …` (check runs and commit statuses) | `glab mr view -F json` (head pipeline) and the approvals API |
| create | `gh pr create --base --head --title --body-file` | `glab mr create --target-branch --source-branch --description` |
| retarget | `gh pr edit --base` | `glab mr update --target-branch` |
| edit title and body | `gh pr edit --title --body-file` (native stacking only: after submit, or on a rerun that finds the pull request open) | none |
| native stack membership | `gh stack view --json`, then `gh stack init --base <base> <branches…>` or `gh stack add <branch>` for a branch in no stack; none of them pushes | none |
| native submit | `gh stack submit --auto --open`: pushes every branch of the stack with `--force-with-lease`. YANF runs it only after its own guarded push of the same commits, so that push changes nothing, and checks every remote ref afterwards | `glab stack sync`: force-pushes, so never run (`needs-person`) |
| native restack | `gh stack sync`: rewrites, never run. With native stacking, `yanf forge restack` runs the chained restack instead. On merge GitHub rewrites and retargets the rest of a native stack itself; restack sets a local branch GitHub rewrote to `origin/<branch>` first (`synced`) | `glab stack sync`: rewrites, never run (`needs-person`) |
| CI at the tip of a branch (`commit_ci`) | `gh api repos/{owner}/{repo}/commits/<branch>/status`, then `…/commits/<sha>/check-runs`, each with `--jq`; reads only, called by `yanf report digest --main` only (§9.1) | Not implemented (`not-implemented`, no host call) |
| `deploy_status(sha, env)` | Not built and not planned (§9.2) | Not built and not planned (§9.2) |

A driver has no merge method and no push method.

One pull request per task. Dependent tasks are submitted as a stack, so each
pull request shows only its own task's changes. `yanf forge open` bases each
task's pull request on its stack base: the branch of a prerequisite still in
review (`in-pr`), else the base branch.

Native stacking isn't stable on either host yet: GitHub's `gh stack` is in
preview and GitLab's `glab stack` is experimental. So:

- `yanf forge preflight` detects whether native stacking is available, and
  every `forge` command checks again rather than caching it.
- **Fallback (chained):** plain chained branches, with each pull request's
  base set to its prerequisite's branch, plus `yanf forge restack`. After a
  merge, it reads the merged pull request's actual base from the host, moves
  the task to `done`, then for each dependent **merges** the new base into
  its branch (never a rebase), pushes it and retargets its pull request. On a
  conflict it aborts the merge, pushes nothing for that branch or anything
  stacked on it, and writes the `restack.json` note (§5), which `yanf inbox`
  shows until a person resolves the merge and reruns restack.
- **YANF's own pushes are never forced** (decided for M3; wording corrected
  by prd/forge-open-fixes). Restack merges rather than rebases, so it
  never needs a forced push. One command YANF runs does
  push with `--force-with-lease`: `gh stack submit` (see "The one push YANF
  doesn't make itself"). Native commands that rewrite branches are never
  run: everything native on GitLab (`glab stack sync` force-pushes; with
  native stacking there, `open` and `restack` return `needs-person` with
  the command) and, on GitHub, `gh stack sync`.
- **Restack on GitHub with native stacking** is the chained restack: merge,
  guarded unforced push, retarget. It runs no `gh stack` command, so gh's
  local stack record isn't updated and may still list a merged branch; the
  checks `open` makes before and after submit exist for that.
- **GitHub restacks a native stack itself on merge** (prd/restack-native-merge):
  it rewrites each remaining branch onto the new base and retargets its
  pull request, so the local branch and `origin/<branch>` diverge. Restack
  syncs first, on the GitHub driver whatever stacking was detected. It
  records `refs/remotes/origin/<branch>` for every dependent before its
  first fetch. After the fetch, when the two have diverged, the local tip
  is that recorded sha or the `commit` of the task's PASS verify report (so
  every local commit was on origin) and the worktree is clean (untracked
  files count), it sets the branch and worktree to `origin/<branch>`,
  checks the result, and puts the branch back (`needs-person`) if it didn't
  land. The chained steps then run from that commit; when GitHub also
  retargeted, they do nothing and the row is `synced`, with `synced_from`
  and `synced_to`. The sync sends nothing to origin. Diverged without that
  match is `needs-person`, naming the local sha, the recorded one and
  origin's. GitLab never syncs. This is a check in `forge/restack.py`
  against the driver's name, not a driver capability: it describes what
  GitHub does on merge. Not known: GitHub's restack is asynchronous, and
  if `yanf forge restack` runs before it lands the branch hasn't diverged,
  so the chained steps run (merge, unforced push, retarget); whether that
  can happen, and what GitHub then does, hasn't been observed.
- **A dependent that merged too.** Merging one stacked pull request also
  merges the open ones below it, so a parent and its dependent can merge in
  one step. Restack checks a merged dependent as it checks the parent (its
  own pull request, merged into the base branch or a prerequisite's
  branch), moves it to `done` in the same call (row `done`; nothing is
  fetched, merged, pushed or retargeted for it) and restacks what is
  stacked on it onto the same new base. Merged anywhere else, or closed
  without merging: `needs-person`.
- **Native open (GitHub).** After the guarded pushes, `yanf forge open`
  reads the stack with `gh stack view --json`; for a branch in no stack it
  runs `gh stack init` (in the task's worktree) or `gh stack add` (in the
  nearest ancestor's worktree, when that ancestor tops its own stack);
  checks that the stack is exactly the task's chain on the base branch; and
  runs `gh stack submit --auto --open`. Exit 9 from submit (stacked pull
  requests not enabled on the repository) falls back to a chained
  `gh pr create`; any other failure is `host-error`. It then reads the base
  of every pull request in the stack (submit sets bases from the local
  record, which can be stale) and sets the task's own title and body. The
  steps and codes are in `docs/cli.md`.
- **The `gh stack` commands.** YANF runs `gh stack --help` (detection),
  `view --json`, `init --base`, `add` and `submit --auto --open`, the last
  four only in a task's worktree on that task's branch, never in the control
  checkout. It never runs `sync`, `rebase`, `modify`, `merge`, `push`,
  `unstack` or `link`. A driver runs only the commands it declares, and none
  that is declared as rewriting.
- **What `gh stack` does beyond the pull request.** `init` and `add` write
  a local stack record, which YANF doesn't undo when it refuses afterwards;
  around each, YANF compares every local branch and every worktree's branch
  and stops (`needs-person`) on any difference. gh-stack's README says
  `init` may turn on `git rerere`; v0.3.0 did not when tried. YANF doesn't
  police git config, but restack refuses a merge that git resolved on its
  own. `--open` marks every pull request in the stack ready for review, an
  ancestor's draft included: a host write that no ref check can see.
- **Failed opens reach a person.** A failed `open` that a person has to look
  at writes the `open.json` note (§5): `yanf inbox` shows `open-failed`, and
  `yanf next` stops offering that task's ship action until an open succeeds.
- **Evidence so far.** gh-stack's exit codes and JSON come from v0.3.0 in
  throwaway repositories, and the tests use a fake `gh`. Scratch runs
  against GitHub on 2026-12-06 and 2026-12-07 (gh-stack v0.3.0) went
  through the native path: `init`, `add` and `submit --auto --open` worked
  through `yanf forge open`. Pull requests 4 and 5 of the scratch
  repository merged in one step, as one merge commit on `main`: merging one
  stacked pull request also merges the open ones below it. After pull
  request 9 (the bottom of a stack) merged, GitHub rewrote the dependent's
  branch on origin from 68e6c3d to 157ed28, a new commit on top of the
  merge commit, and retargeted pull request 10 to `main`. `gh pr merge`
  failed on a stacked pull request (GitHub requires its asynchronous merge
  API). On 2026-12-07 this repository's own pull requests 3, 4 and 5 were
  opened through the native path, each as a single-branch stack. Still not
  exercised against GitHub: submit's exit 9, and restack running before
  GitHub's own restack has landed.
- **One guarded push.** Every push YANF makes goes through `hostcli.push`:
  the task's own branch only, as `<V>:refs/heads/<b>` for `open` (the verified
  commit, with no upstream set) or `refs/heads/<b>:refs/heads/<b>` for
  `restack`, never
  forced, never to `main`, `master` or the base branch, with no tags,
  submodules or push options, and only when `origin` has exactly one fetch
  URL and one push URL, the same one. These pushes run inside `yanf`, where
  neither Claude Code's hooks nor its permission rules see them; the guard is
  their limit.
- **The one push YANF doesn't make itself.** With native stacking on GitHub,
  `yanf forge open` sends the verified commit of the task and of each
  ancestor through the guard first and then runs
  `gh stack submit --auto --open`, which pushes every branch of the stack
  with `--force-with-lease` from inside `gh`, where neither the guard nor
  the hooks see it. Because the same commits are already on origin, that
  push has nothing to change. YANF can't prevent it doing more; it compares
  the heads and tags of every remote from before the first `gh stack`
  command with after submit (and after any failure in between), and stops
  with `needs-person` naming any ref that moved.
- **Push reach (declared).** Any agent allowed `Bash(yanf *)`, including the
  conductor, can push task branches through `yanf forge` without a prompt:
  its own branch on `open`, and dependents' branches (merge commits only) on
  `restack`. The conductor runs restack without asking, once
  `yanf forge status` shows the parent merged; the owner approved this.
- **Merging stays with people.** Agents may open and restack pull requests;
  `yanf forge` has no merge command, and the merge commands (`gh stack
  merge`, `gh pr merge`, `glab mr merge`) are denied to agents by hook and
  permission rules. The hook also denies the same merge through the host's
  API: `gh api` with a path matching `pulls/<n>/merge` (which covers
  `merge-async`), `gh api graphql` with `mergePullRequest` or
  `enqueuePullRequest`, and `glab api` with `merge_requests/<n>/merge`. It
  doesn't cover `curl`, a script file or the web session; the server-side
  control is the repository's ruleset (§8). A person merges a stacked pull
  request in GitHub's web or mobile app: `gh pr merge` fails on one, and
  merging one also merges the open pull requests below it. GitHub then
  restacks the rest of the stack itself (above).

## 8. Gates

| Gate | Check | Enforcement |
|---|---|---|
| **PRD approval** | `yanf gate check prd/<name>`: approval recorded with a person's identity (tracker label or transition by a non-bot user; for markdown, `yanf gate approve` run by a person) | A `PreToolUse` hook denies agents `yanf gate approve *` and any edit that sets `approved_by`. Stages that consume `prd:approved` refuse to start otherwise. |
| **Merge** | Pull request approved by a person, on the commit that was verified | Branch protection on `main` is the control: for YANF's own repository, the "Protect Main" ruleset requires a pull request, dismisses stale reviews when new commits are pushed, and blocks force-pushes and deletion. In front of it, to catch mistakes early: a hook for `gh pr merge`, `gh stack merge`, `glab mr merge` and the same merge through the host's API (`gh api` with `pulls/<n>/merge` or `merge-async`, `gh api graphql` with `mergePullRequest` or `enqueuePullRequest`, `glab api` with `merge_requests/<n>/merge`), and Claude Code permission deny rules for the usual merge, force-push and push-to-base commands. The hook has no push rule. `in-pr` and `yanf forge open` need the verify report's `commit` at the branch's tip, and `open` pushes that commit. The merge hook rule reads the command text, so it also denies a command that only mentions a merge command or endpoint (in a commit message, say) and a `gh api` GET of `pulls/<n>/merge`; that false denial is accepted. It doesn't cover `curl`, a script file or the web session: the ruleset is the control. |
| **Proposals** | Changes to plan, priority or scope are applied only after a person accepts them | A `PreToolUse` hook denies agents `yanf proposal accept *` and `yanf proposal reject *`; the PM loop's allowlist omits them as well |
| **Risk-based extras** | Extra gates and requirements by risk tier (§8.1) | Same mechanism as PRD approval. Agents and scripts can only raise risk; only a person can lower it |
| **Task scope** | Edits stay inside the task's `scope` globs | A `PreToolUse` hook on Edit/Write returns `ask` for paths outside scope, so an agent can't wander across the codebase unnoticed |
| **Done means checked** | Build can't report done without a passing `yanf check` | A `SubagentStop` hook on the implementer role runs `yanf check` and blocks the stop on failure |

Every gate produces a short **approval packet** (what changed, the evidence,
what to look at) and lands in `yanf inbox`. As agents get faster, approvals
become the bottleneck, so making them quick to decide matters as much as
making them safe.

**Shared, managed tools hold what they can (owner's decision, 2026-12-08).**
A person reviews every pull request to `main`, the risk to cover is agent
error rather than a deliberate bypass, and maintained components are preferred
to hand-written ones. So each concern sits with the tool built for it:

| Concern | Held by |
|---|---|
| The base branch: pull request required, no force push, no deletion | the code host's ruleset |
| Tests and file hygiene on every pull request | CI, as required status checks |
| Secrets and broken files at commit time | pre-commit, pre-commit-hooks, gitleaks |
| Early refusal of the usual wrong commands | Claude Code permission rules |
| YANF's own rules (approvals, roles, task scope) | a small hook |

On YANF's own repository the ruleset is "Protect Main" (pull request required,
stale reviews dismissed on push, no force pushes, no deletion, nobody exempt).
`yanf forge preflight` reports whether the base branch has that control
(`base_protection`, read from GitHub's rulesets; classic branch protection
isn't read, so a repository protected only that way gets a false warning). It
is a report: nothing gates on it and YANF changes no host setting.

The hook used to read every git command: a shell tokenizer, a git command
parser, one allowed push form, and rules about git settings and check
evidence. That was removed (T-175). It denied harmless commands (a search for
the words `git push`, git output piped to `python3`), and everything it
guarded is held above. **What got looser:** a project whose host doesn't
protect its base branch has no check on pushes to it; `/yanf:init` tells the
person to protect it, and `yanf readiness` reports whether CI runs a
pre-commit config. Permission rules match command text and aren't a security
boundary; they catch mistakes. Every hook rule fails open on an internal
error, with one exception: a `yanf.toml` that exists but doesn't load
(`bad-config`) fails closed, because an invalid `yanf.toml` would otherwise
turn every rule off. PreToolUse then denies every Bash and edit call, except
an Edit, Write or MultiEdit of the control checkout's `yanf.toml`, which asks
the person. Looked at and not
used: cc-safety-net, longline, hook-rs, claude-code-guardian,
destructive_command_guard and claude-safety-guard (fit, maintenance or
license); bashlex and tree-sitter-bash (no shell parser is needed once the
rules above hold). docs/cli.md lists what the hook still denies.

**Verify is bound to a commit.** `yanf check --task` records the `head`,
`branch` and `clean` state it checked. A PASS from `yanf review record` needs
that evidence to match the tip of the task's branch, and records the tip as
the report's `commit`, read from git, never from an argument. `in-pr` (by hand
or through `yanf forge open`) requires that commit at the branch's local tip.
Origin's branch must be absent, at that commit, or at an ancestor of it.
`forge open` pushes that sha, not the branch, so commits made after verify
never ship as verified. In a native stack, each ancestor must be at its
verified commit or already on origin. No hook guards `check.json` or a
report's `commit:` against a hand edit: CI runs the whole suite on each pull
request, so evidence written by hand can't merge a failing change.

**Limits, not watching.** Each role's agent file declares only the tools it
needs, scheduled sessions run on allowlists, and credentials are scoped per
environment. A deny always wins, so long runs don't depend on someone
watching.

The person approves in their own terminal (`yanf gate approve prd/x`) or in
the tracker. Agents may *request* approval (comment, notify) and may *check*
it, but never grant it.

**Chat approvals (opt-in, M2.5).** A person away from a terminal, for example
on a phone, can approve by replying in the conversation. With
`[gates] chat_approvals = true`, the main conversation records it with
`yanf gate approve <ref> --via chat --as NAME --quote "<their words>"`. The
hook allows exactly that form, from the main conversation only; subagents
never can. yanf can't verify a chat approval, so it is always recorded as one:
the channel and the quote go on the artifact and in the log. It trades some
assurance for availability, so it's off by default and turning it on is a
`yanf.toml` change, which asks the person.

### 8.1 Risk: impact × likelihood

Each task is rated on two axes, each `low`, `medium` or `high`:

- **Impact:** how bad it would be if this change went wrong. Examples: who
  is affected, whether data or money is involved, whether it can be undone,
  how many other parts of the system depend on it.
- **Likelihood:** how likely it is to go wrong. Examples: how large and
  novel the change is, how well the touched code is tested, how often this
  area has broken before.

A matrix in `yanf.toml` turns the pair into a tier:

| Impact ↓ / Likelihood → | low | medium | high |
|---|---|---|---|
| **high** | medium | high | high |
| **medium** | low | medium | high |
| **low** | low | low | medium |

**The two axes call for different responses.** A tier says how much
oversight a task needs; the axis says what kind:

- **High likelihood** → more verification: more tests, contract tests,
  build variants, a second reviewer.
- **High impact** → less damage when it goes wrong: feature flag, staged
  rollout, a rollback plan, a reversible migration.

**Who rates it, and when**

| When | How |
|---|---|
| **Plan** | `yanf risk assess T-NNN --json` (script) applies the project's rules and computes signals; this sets a **floor** for each axis. The architect role then rates impact and likelihood with a short rationale, never below the floor. |
| **Verify** | `yanf risk assess T-NNN --diff` re-runs the rules against the actual diff. If the change touched more than planned, risk goes up, and the gates for the new tier apply before the pull request opens. |
| **Anytime (person)** | `yanf risk set T-NNN impact=… likelihood=… --why "…"` records a person's rating. **Lowering is human-only** (hook-enforced, like approvals). Raising is allowed for anyone. |

The rating, rationale and tier are stored on the task (`impact`,
`likelihood`, `risk`, `risk_why`) and mirrored to the tracker (a
`risk:high` label on GitHub; a label or custom field on Jira).

**Signals the script computes**

| Axis | Signal | Source |
|---|---|---|
| Impact | Touched paths match impact rules (auth, payments, migrations, public API, infrastructure) | `[[risk.impact_rule]]` globs |
| Impact | Blast radius: how many modules depend on the touched code | Import graph or a configured module map |
| Impact | Irreversible changes: schema migrations, deleting data, public API removal | Path rules + diff patterns |
| Likelihood | Size of the planned or actual change | Task estimate, then the diff |
| Likelihood | Touched code with no tests | `yanf check` coverage output, where available |
| Likelihood | Area history: past failed verifies, reverts, bugs linked to this area | `.yanf/` records and git history |
| Likelihood | Novelty: new dependency, first change in a module, contested design | Diff + PRD `contested` flag |

**What each tier changes** (defaults, configurable)

| Tier | Gates | Verification | Rollout | Runs unattended? |
|---|---|---|---|---|
| **low** | PRD + merge | Standard `yanf check` + AI reviewer | Normal | Yes; eligible for the `maintenance` profile |
| **medium** | PRD + merge | + contract tests; + specialist reviewer for the matched impact rule (e.g. security for auth paths) | Rollback notes in the pull request | Yes, but not in `maintenance` |
| **high** | PRD + **plan approval** + merge + **release approval** | + all of the above; variants if likelihood is high | Required feature flag or staged rollout if impact is high; rollback plan | No: one at a time, with plan approved first |

**Configuration**

```toml
[risk.matrix]                      # rows = impact; columns = likelihood low, medium, high
high   = ["medium", "high", "high"]
medium = ["low",    "medium", "high"]
low    = ["low",    "low",    "medium"]

[[risk.impact_rule]]
paths = ["src/auth/**", "src/payments/**"]
min   = "high"
why   = "security and money"
reviewer = "security"               # a role slot: added as a verify step when the rule matches

[[risk.impact_rule]]
paths = ["migrations/**"]
min   = "high"
why   = "data changes are hard to undo"

[[risk.likelihood_rule]]
signal = "untested_paths"           # touched code with no tests
min    = "medium"

[risk.tier.high]
extra_gates = ["approve-plan", "approve-release"]
require     = ["rollback-plan"]
require_if_impact_high = ["feature-flag-or-staged-rollout"]
maintenance = false
```

## 9. Runtime

| Mode | How it runs |
|---|---|
| **Interactive** | `/yanf:run` (conductor) or individual stage skills, in Claude Code locally or in the cloud |
| **Scheduled PM loop** | Cloud scheduled sessions; see §9.1 |
| **Outside Claude** | Every `yanf` command works in CI or cron with no model, e.g. `yanf validate` as a required check on pull requests |

### 9.1 The PM loop

**Built so far** (prd/pm-digest, the first slice of M4). The rest of this
section is the design; these parts of it exist:

- **Digest facts:** `yanf report digest`, from the local files and the audit
  log, with no host call and nothing from the tracker. With `--main` it also
  fills `main_health` from GitHub's CI for the tip of the base branch (two
  REST reads; `ci` is `success`, `failure`, `pending` or `none`, with the
  failing checks). A read that fails is reported in the digest
  (`unavailable`), not as an error; GitLab is `not-implemented`. Without
  `--main`, `main_health` is `not-requested`.
- **Stuck-task notes:** `yanf tracker comment <ref> --key stuck-<date>`, one
  comment per task per day, on `github` and `markdown`. It is the only kind
  of note; there are no labels.
- **Digest post:** `yanf report post`, one per day: a comment on the pinned
  "YANF digest" issue (`github`) or `.yanf/reports/<date>.md` (`markdown`,
  not committed).
- **Run by hand:** a person starts the pass with `/yanf-sdlc:pm-pass`. Its
  digest has the sections NEEDS YOU, MOVED, AT RISK and NEW INTAKE; it lists
  new intake and does not triage it. It runs the digest with `--main`, and
  AT RISK gains one line when CI on the base branch is failing: the branch,
  the commit and how many checks fail, with no check name or URL (anyone who
  can write to the repository names a check, and the digest is public).
- **Its own role:** the pass runs as the agent `yanf-sdlc:pm-pass`, not the
  `product-manager` slot. Its tool list is narrower (Read, Grep, Glob, Bash,
  Write; no Edit, web, skills or agents), and its charter allows five
  commands and forbids status changes, approvals, triage and edits. Those
  command limits are still instructions: no hook or allowlist enforces them
  yet (the allowlist below comes with the schedule).
- **Body-file limit, one part enforced by the engine** (prd/pm-hardening
  R4): `yanf tracker comment` and `yanf report post` take `--body-file` only
  as `-` or a regular file in the temp directory outside the project, and
  refuse anything else with exit 2 `usage`. Which temp file the pass names
  (its instructions say one it just wrote under `/tmp/yanf-pm-pass/`) and
  what it sends on standard input are still instructions.
- **Markers match the posting account:** a stuck-task note or a day's digest
  is replaced only when the comment carrying its marker was written by the
  account `gh` is authenticated as (§7).

Not built: `yanf tracker pull` (nothing is read back from the tracker),
proposals (`yanf proposal`, the `yanf-proposal` label), the schedule (cloud
sessions, their allowlist, push notifications) and `yanf pm commit` with the
rolling pull request.

**When it runs**

| Run | When | Job |
|---|---|---|
| Daily | Weekday mornings | Full pass: sync, triage, health check, digest |
| Light (optional) | Every few hours | Sync and triage only, so new intake doesn't wait a day |

Each run is a scheduled cloud session on a fresh clone, limited to `yanf`
commands and tracker access. No edits to code, no pushes to `main`, no
approvals, no merges, never `--dangerously-skip-permissions`.

**Step 1: Gather (scripts, no model)**

```
yanf tracker pull --json     # bring in what people changed in the tracker since the last run
yanf report digest --json    # compute the state of everything
```

The digest script computes facts only:

- new untriaged intake (issues created directly in the tracker, and
  `.yanf/intake/` items)
- tasks that became unblocked because their dependencies closed
- stale work: in-progress tasks with no commits or updates for N days
  (`stale_days` in `yanf.toml`)
- what's waiting on people: failed verifies, pull requests waiting for review
  and for how long, PRDs waiting for approval, open proposals
- epic progress and the trend since the last run
- health of `main`: CI at the tip of the base branch, read from the code
  host on `--main` (`main_health`; built, see above). Deploy status is not
  read (§9.2)

**Step 2: Judge (agent)**

The agent reads the JSON and only does what needs judgment:

- **Triage:** idea or bug, duplicate or not, which epic or PRD it belongs to,
  suggested impact and likelihood (§8.1)
- **Diagnosis:** why a task is stuck, from its progress log and verify report
- **Grooming:** split a task that keeps failing verify, re-order after new
  information, close what's no longer relevant. (A review comment that keeps
  coming up becomes a rule through the learn skill's pull request, §10, not
  through this loop)
- **Narrative:** what moved, what's at risk, what needs a person

**Step 3: Act, with authority matched to judgment**

| Kind of output | Examples | Applied by | Destination |
|---|---|---|---|
| **A. Facts** | Epic progress, unblocked tasks, status changes people made in the tracker | Scripts (deterministic) | Tracker and local files (sync) |
| **B. Notes that only add information** | Triage labels on intake, a `stale` flag, a comment on a stuck issue explaining why | Agent, without asking: reversible, and changes no plan, priority or scope | Tracker comment or label; YANF log |
| **C. Proposals** | Re-prioritize, split a task, close an issue, change scope | **Never the agent.** Written as a `proposal` artifact; a person runs `yanf proposal accept P-NNN`, and a script applies it | `yanf inbox` |
| **D. Digest** | The daily summary | Agent writes it | Push notification from the scheduled session, plus a stored copy (below) |

**The loop never changes plan, priority or scope by itself.** It reports
facts, adds notes and proposes. The allowlist enforces this: the loop may run
`yanf proposal new` but not `yanf proposal accept`, and may not run
`yanf advance` for any planning status.

**Where it writes**

A scheduled session runs in a temporary container, so anything written to
`.yanf/` disappears unless it's committed, and the loop may not push to
`main`. What happens depends on the tracker:

| Tracker | Behavior |
|---|---|
| **Jira or GitHub Issues** | **Writes to the tracker only; never commits.** Facts, notes and proposals all go to the tracker. Proposals become a comment plus a `yanf-proposal` label, which `yanf inbox` reads. Local `.yanf/` files catch up on the next `yanf tracker pull`, which `inbox` and `status` run automatically. **Digest:** GitHub gets a comment per day on one pinned "YANF digest" issue; Jira gets a comment on a designated digest issue (`digest_issue` in `yanf.toml`). |
| **Markdown only** | The files are the tracker, so it must commit. It commits to a `yanf/pm` branch and keeps **one rolling pull request** open (e.g. "PM updates: week of Dec 7"). Facts and notes are commits; proposals appear in the diff and in `yanf inbox`; digests are written to `.yanf/reports/YYYY-MM-DD.md`. Merging the pull request accepts the batch, so the existing merge gate covers it. |

**Example digest**

```
YANF digest — Wed Dec 9                               needs you: 4
────────────────────────────────────────────────────────────────
NEEDS YOU
  [approve] PRD notifications-v2 — waiting 2d
  [review]  PR #212 T-014 rate limiter (stack 2/3) — waiting 1d, verify PASS
  [decide]  P-007 split T-019 "sync engine": failed verify 3× (2 causes)
  [decide]  P-008 close I-031 — duplicate of T-022
MOVED
  checkout-redesign 60% → 80% (T-011, T-012 merged)
  T-016 unblocked by T-012 → build started 07:10
AT RISK
  T-015 stale 4d — waiting on an API decision noted in its progress log
  main CI red since 02:14 (flaky e2e test login.spec, 2 of the last 5 runs)
TRIAGED (3 new)
  I-033 bug → checkout-redesign, risk medium
  I-034 idea → new, no PRD yet
  I-035 duplicate of I-029 (labelled, not closed)
```

**Allowlist for the scheduled session** (indicative):
`Bash(yanf tracker pull *)`, `Bash(yanf report *)`, `Bash(yanf tracker comment *)`,
`Bash(yanf tracker label *)`, `Bash(yanf proposal new *)`, `Read`, and for
markdown-only projects `Bash(yanf pm commit *)`, which commits and pushes only
to the `yanf/pm` branch.

### 9.2 After merge: CI on `main`

**The watch stage is not built, and is not planned for M4** (prd/watch-stage,
re-planned 2026-12-08). What covers a merged change instead:

- **Before merge:** the ruleset on `main` requires a pull request and its
  required checks, so each change was tested before it merged.
- **After merge:** GitHub keeps the check runs of every commit on `main` and
  notifies about failed runs.
- **In the digest:** `yanf report digest --main` reads CI at the tip of the
  base branch (`main_health`, §9.1), and the PM pass puts a failing `main`
  first under AT RISK.

Accepted limits: a failure is reported for `main`, not for the task whose
merge caused it (the commit in the digest leads to its pull request on
GitHub); `main_health` is a snapshot taken when the digest runs; no inbox
item is raised.

**Not built.** The rest of this section is the earlier design, kept as a
record. None of it exists: there is no `in-watch` status, no `yanf watch`
command, no `[stage.watch]` table, no reading of deployments, none of the
failure steps below, and nothing "runs from the PM loop's light run".

Ownership doesn't end at merge. After a task's pull request merges, the
watch stage follows its merge commit on two signals, both read from the code
host's API by the code-host adapter:

| Signal | Source | States |
|---|---|---|
| **CI on `main`** | Check runs and statuses (GitHub) or pipelines (GitLab) for the merge commit | pending, passed, failed |
| **Deploy status** | Deployments for each environment in `environments`, in order | pending, deployed, failed |

**How it runs**

- `yanf watch` is a script; detecting a problem needs no model. It runs from
  the PM loop's light run, and can also be run by hand
  (`yanf watch T-014`).
- A task is watched until it is deployed to the last listed environment, or
  until `timeout`. Then the task is marked `done`. A timeout doesn't fail
  the task; it lands in `yanf inbox` as "deploy not confirmed".
- With no CI or no deployments configured, the watch stage records that
  and completes immediately, so projects without them aren't blocked.

**On failure**

1. The script records the failure on the task (`watch: failed`, with the
   failing check or environment and a link) and adds it to `yanf inbox`.
2. The reviewer role reads the failure log and drafts a **fix task**, linked
   to the original as a bug (`bug_for: T-014`), with a diagnosis. The fix
   task gets the same scope and at least the original's risk rating, and
   goes through the normal lifecycle (build → verify → pull request).
3. If the failure looks unrelated to the change (for example, a flaky test
   that also fails on earlier commits), it's labelled as such and raised as a
   note, not a fix task.
4. **Reverting is a decision for a person.** For tasks with high impact, the
   watch stage raises a *proposal* to revert. It never reverts by itself.

**When several tasks merge together**

If a CI run or deployment covers several merged tasks, a failure is linked to
all of them. The diagnosis says which change most likely caused it.

## 10. Swapping components safely

Replaceable only means something if you can tell the replacement is better.

- **Contract tests:** `yanf validate` is the minimum bar. A replacement whose
  output doesn't validate is rejected before anything downstream runs.
- **Fixture repos:** small sample projects with known intake, used to run two
  bindings of a stage side by side (`yanf.toml` profiles) and compare the
  outputs: rubric scoring by a reviewer agent plus objective checks such as
  tests passing, diff size and task count.
- **Learnings:** a learning is a Claude Code project rule,
  `.claude/rules/<slug>.md`, with `paths:` naming the files it applies to.
  Claude Code loads it; no stage hands it over, so lessons stay with the
  project even when you swap the component. Adding a learning is a pull
  request that adds a rule; removing one is a pull request that deletes it.
  The merge is the approval, and YANF keeps no record of its own. The learn
  skill (`/yanf-sdlc:learn`, §6) drafts that pull request: at most three
  rules, each from a finding of the same kind in the verify reports of at
  least two tasks, plus a deletion for every rule `yanf tune` flags. It
  never merges.
- **Where rules load** ([rules-loading.md](rules-loading.md), observed with
  Claude Code 2.1.340): a rule with `paths` loads when an agent reads or
  edits a matching file with the Read or Edit tool, in the main conversation
  and in a subagent, and for files in a task worktree
  (`.yanf/worktrees/T-NNN/`), where both the worktree's copy of the rules
  and the control checkout's load. So a build agent gets its rules without
  help. A reviewer that reads a change only through `git diff` and
  `git show` gets none, so the verify skill puts the output of
  `yanf tune --task T-NNN` (the rules whose `paths` match the task's files)
  in each reviewer's brief.
- **Pruning:** instructions are never finished, and newer models need fewer
  of them. Nothing records when a rule loaded or whether it helped, so
  `yanf tune` reports facts from git and the verify reports and flags two
  cases for a person to judge. `paths-gone`: the rule's `paths` match no
  tracked file. `quiet`: the rule hasn't changed for `--days` (default 30),
  at least `--min-reports` (default 5) verify reports since then were for
  tasks in its area, and no finding in them names a file its `paths` match.
  `quiet` is coarse: a rule that works and a rule nobody needs both leave
  no finding. After a model change, run the fixtures with and without a
  rule to see whether it still earns its place.

## 11. Packaging

One repo, one marketplace, separate plugins so the defaults can be replaced
as a whole:

```
.claude-plugin/marketplace.json
plugins/
  yanf/                      # core — the only required plugin
    .claude-plugin/plugin.json
    bin/yanf                 # engine entry point (Python)
    lib/yanf/…               # engine package: artifacts, lifecycle, trackers/, gates
    skills/run/SKILL.md      # conductor (/yanf:run)
    skills/init/SKILL.md
    hooks/hooks.json         # gate enforcement
  yanf-sdlc/                 # default stage skills + roles (replaceable pack)
    .claude-plugin/plugin.json   # dependencies: ["yanf"]
    skills/{intake,write-prd,plan-epic,build,open-pr,learn}/   # learn is run by hand, not a stage
    skills/{practice-product,practice-architecture,practice-review,practice-implementation,practice-qa}/
    agents/{senior-product-manager,software-architect,principal-reviewer,implementer}.md
templates/yanf.toml          # default lifecycle composition
fixtures/                    # sample repos for comparing components
docs/
```

Other packs (e.g. a `yanf-ccpm` that uses ccpm's own skills, or a team's
in-house pack) plug in the same way. Plugin `dependencies` declares hard
requirements. Optional components such as Superpowers are bound in
`yanf.toml` with a `fallback`.

**Reuse from ccpm / ccpm-jira (MIT):** the PRD and epic templates, the
decomposition and parallel-stream guidance (rewritten as `yanf-sdlc` skills),
and the bash reporting scripts (ported to Python in the engine).

### 11.1 YANF builds YANF

The goal is for YANF to plan, build and maintain itself. That's
dogfooding, and it also means the factory must not be able to break or
weaken itself.

**From M2 on, YANF's own work goes through YANF.** The YANF repo has its
own `yanf.toml` and `.yanf/`, starting with the markdown tracker (GitHub
Issues once M3 lands). Remaining milestones are written as PRDs, planned
into epics and built as tasks like any other project.

**The factory runs a released version, never the code it's changing.** The
conductor, hooks and `yanf` engine come from the installed plugin, pinned to
a release tag (`vX.Y.Z`). The working copy being edited is only ever
run *as the thing under test*, inside the task's worktree, by `yanf check`.
A broken change can fail its own tests, but it can't break the run that's
building it. The factory upgrades itself only after a person releases a new
version.

**Changes to the factory's safety rules are always high risk.** YANF's own
`yanf.toml` has impact rules for its gates, hooks, permission settings, risk
logic and role tool lists:

```toml
[[risk.impact_rule]]
paths = ["plugins/yanf/hooks/**", "plugins/yanf/lib/yanf/hooks.py",
         "plugins/yanf/lib/yanf/gates.py", "plugins/yanf/lib/yanf/risk.py",
         "plugins/yanf/lib/yanf/schemas.py", "plugins/yanf/lib/yanf/lifecycle.py",
         "plugins/yanf/lib/yanf/hostcli.py", "plugins/yanf/lib/yanf/cli.py",
         "plugins/*/agents/**", ".claude/agents/**", ".claude/settings*.json",
         "plugins/yanf/templates/yanf.toml", "yanf.toml", "CLAUDE.md",
         ".github/workflows/**"]
min      = "high"
why      = "changes what agents are allowed to do"
reviewer = "harness-engineer"
```

(The full set is in YANF's own `yanf.toml`.)

So any change that could loosen a constraint needs plan approval, review,
merge approval and release approval from a person. Agents can propose
weakening their own limits; they can't do it.

**Fixtures are YANF's end-to-end tests.** The sample repos used to compare
components (§10) also run as YANF's own contract tests: a change to the
engine or a default role must still take each fixture from idea to pull
request.

**Project roles for YANF itself** (§3.2), as examples of what a project adds:

- `skill-author`: writes and revises SKILL.md files and agent charters to
  Claude Code's conventions (concise, progressive disclosure, scripts for
  rote work). It's a second **builder**: `[stage.build] roles` lists it, and
  a task picks it with `yanf new task … --role skill-author`
- `harness-engineer`: hooks, permissions and the engine's command contract;
  reviews every change covered by the impact rule above

## 12. Milestones

| # | Scope | Done when |
|---|---|---|
| M0 | This design | Open questions answered |
| M1 ✅ | Engine core: artifacts, schemas, `status/next/validate/new/advance`, lifecycle loader, `components`, `check`, `inbox`, `readiness`; markdown adapter; unit tests | `yanf` runs a full lifecycle by hand with no Claude; `readiness` scores a sample repo |
| M2 ✅ | Conductor + `yanf-sdlc` default skills and roles (ported from ccpm); gate, scope and done-means-checked hooks; approval packets; PR review guide; `yanf role new`; first release tag | `/yanf:run` takes a fixture from idea to pull request with both gates, touching you only through `yanf inbox` |
| M2.5 ✅ | **Dogfooding:** YANF's own `yanf.toml` and `.yanf/`, committing lifecycle state (§13.10), safety impact rules, `skill-author` and `harness-engineer` roles; remaining milestones entered as PRDs | M3 is planned and built through YANF, using the released M2 version |
| M3 ✅ | Built: the `github` tracker adapter (`yanf tracker preflight/sync/record`, `[tracker]` table, `yanf-ref` labels); `yanf forge preflight/status/open/restack` for `github` and `gitlab`, with native stacking where it doesn't rewrite branches (corrected by prd/forge-open-fixes: `gh stack submit` pushes with `--force-with-lease` after YANF's own push of the same commits, §7) and the chained fallback; the task's `pr` field and the `restack.json` conflict note; one guarded push path (`hostcli`); `open-pr` and the conductor use `yanf forge`. **Deferred by the owner:** the `jira` (MCP) adapter (`tracker = "jira"` exits `not-implemented`). `jira-rest` is a later PRD | The `tests/e2e` fixture with `tracker = "github"` syncs its issues and reaches pull requests through `yanf forge open`; the owner's check against a scratch GitHub repository opens a two-task stack and restacks it after the bottom pull request merges |
| M4 | Scheduled PM loop (§9.1): digest, triage, proposals, `pm commit`; `maintenance` profile; CI on `main` in the digest (`yanf report digest --main`, built; the `watch` stage was dropped, §9.2). **First slice built** (prd/pm-digest): digest facts, stuck-task comments and the digest post, run by hand with `/yanf-sdlc:pm-pass`; see §9.1 | A daily digest arrives without anyone at the terminal; the loop raises a proposal and can't apply it; a low-risk bug goes to a pull request unprompted |
| M5 | Fixture comparisons, variants + decisions, contracts, learnings, `tune`, `[[extend]]`, `discovery` profile, role overlays (`yanf roles build`), role proposals | Two PRD writers can be compared on fixtures; a new role can be added with config alone; a stale rule is flagged and removed; the PM loop proposes a role from a cluster of findings |

## 13. Open questions

1. ~~Pull request granularity~~ **Decided:** one pull request per task,
   because smaller pull requests are easier to review. Dependent tasks are
   submitted as a native stack on GitHub or GitLab (see §7, code-host
   adapters); independent tasks branch from `main`. Merging the last task's
   pull request is what completes the epic.
2. ~~Where the PM loop posts~~ **Decided:** with Jira or GitHub Issues, to the
   tracker only (facts, notes, proposals, and a digest on a pinned or
   designated issue); with markdown only, to one rolling `yanf/pm` pull
   request. See §9.1. Slack or email could be added later as another
   digest destination.
3. ~~Relationship to ccpm-jira~~ **Decided:** ccpm-jira stays as it is,
   separate from YANF. YANF's `jira` adapter follows the same approach
   (Atlassian MCP connector) and reuses its conventions: config fields, ADF
   bodies, transition lookup, bug linking. `jira-rest` is only for runs with
   no agent.
4. ~~Python version~~ **Decided:** Python 3.11 or later. The
   standard-library-only rule was dropped (owner, 2026-12-08): reuse maintained
   components.
5. **Profiles:** are per-change profiles (`quick`, `full`) useful from day
   one, or later?
6. ~~Where `yanf inbox` lives~~ **Decided:** command line only for now. A
   web view can come later, built on `yanf inbox --json` so it needs no
   engine changes.
7. ~~Risk levels~~ **Decided:** risk is a matrix of impact × likelihood
   (§8.1). Scripts set a floor from path rules and signals, the architect
   role rates above it, verify re-checks against the actual diff, and only a
   person can lower a rating. Each project defines its own path rules in
   `yanf.toml`.
8. ~~Watch stage signals~~ **Decided, then re-planned (2026-12-08):** no
   watch stage. The digest reports CI at the tip of `main`, read from the
   code host's API (§9.2). Deploy status, error rates and other production
   metrics are left out.
9. ~~Default build skill~~ **Decided (M2):** `yanf-sdlc:build` is the
   default. It builds in `yanf start`'s worktree and holds to "done means
   checked". Superpowers' `subagent-driven-development` doesn't know about
   either, so it's an optional swap in `[stage.build]`, and the implementer
   uses Superpowers' test-driven skill for its inner loop when it's installed.
10. ~~Who commits lifecycle state~~ **Decided (M2):** for now, the
   conductor leaves `.yanf/` changes uncommitted and lists them at the end of
   every run. Committing them is part of M2.5, because YANF's own work needs
   it first and scheduled runs (M4) can't do without it.

## 14. Prior art

- Clare Liguori, *The Ten Principles of the Frontier Engineer* (AWS,
  re:Invent 2026): the habits in [habits.md](habits.md)
- ccpm / ccpm-jira: lifecycle core and templates (MIT)
- MasonGeloso/factory: intake, QA proof, scheduled PM agents
- obra/superpowers: build discipline (bound as an optional component)
- github/spec-kit, Fission-AI/OpenSpec: spec formats
- EveryInc/compound-engineering-plugin: learnings
- strands-agents/agent-sop: writing stage instructions with explicit
  MUST/SHOULD constraints
