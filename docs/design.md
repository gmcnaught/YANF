# YANF design (draft v0)

Status: draft for discussion. Nothing here is built yet.

## 1. Goal

YANF is a product and software factory for Claude Code. It takes an idea or
a pile of notes and carries it through to a merged pull request, with a
person approving the two decisions that matter most:

1. **What gets built**: the PRD (product requirements document).
2. **What reaches main**: the merge.

Everything between those two gates can run with agents doing the work.

## 2. Decisions made so far

| Decision | Choice | Why |
|---|---|---|
| Form | Claude Code plugin, building on existing tools | Reuse well-adopted workflows; write only what's missing |
| Lifecycle core | Derived from [ccpm](https://github.com/automazeio/ccpm) via [ccpm-jira](https://github.com/gmcnaught/ccpm-jira) (both MIT) | PRD → epic → tasks → tracker → parallel agents already works there |
| Tracker | Pluggable: **GitHub**, **Jira** or **markdown only** | ccpm hard-codes GitHub and ccpm-jira hard-codes Jira; YANF needs either, or neither |
| Runtime | Interactive Claude Code, plus scheduled cloud sessions for PM work | People drive delivery; the PM loop runs without anyone at the terminal |
| Human gates | Approve the PRD; approve the merge | Everything else may proceed without asking |
| Engineering discipline | Use [Superpowers](https://github.com/obra/superpowers) skills when installed (TDD, subagent-driven development, review) | Most widely adopted option; no need to rewrite it |

## 3. Lifecycle

```
 intake ──► define ──► [GATE: PRD approved] ──► plan ──► sync ──► build ──► verify ──► ship ──► [GATE: human merges] ──► learn
   ▲                                                                                                              │
   └──────────────────────────── PM loop (scheduled): triage, standup, grooming, stale-work alerts ───────────────┘
```

| Stage | What happens | Output | Source |
|---|---|---|---|
| **intake** | Turn notes, transcripts or bug reports into candidate backlog items, removing duplicates | Idea or bug items in the backlog | New (Factory has a similar step) |
| **define** | Brainstorm with the user and write the PRD | `prds/<name>.md`, `status: draft` → `in-review` | ccpm `plan.md` |
| **gate 1** | A person approves the PRD | `status: approved`, `approved_by`, `approved_at` | New |
| **plan** | Turn the PRD into a technical epic, then into tasks with dependency, parallel and conflict metadata | `epics/<name>/epic.md`, `epics/<name>/T-NNN.md` | ccpm `plan.md`, `structure.md` |
| **sync** | Push the epic and tasks to the tracker; the adapter does the work | Tracker references stored in frontmatter | ccpm / ccpm-jira `sync.md`, made generic |
| **build** | Split each task into work streams; one worktree per task; agents work test-first | Commits on `yanf/<epic>/<task>` branches | ccpm `execute.md` plus Superpowers |
| **verify** | Run tests, review with a separate agent, and collect evidence (test output, screenshots) | `updates/<task>/verify.md` with PASS/FAIL | New |
| **ship** | Open a pull request that links the task and contains the evidence | A pull request. **Agents never merge.** | New (replaces ccpm's direct merge to main) |
| **gate 2** | A person reviews and merges | The merge event closes the task | Branch protection |
| **learn** | Turn review feedback and failures into rules the later stages read | `.yanf/learnings/*.md` | Later milestone (similar to Compound Engineering) |

### Changes from ccpm / ccpm-jira

1. **Stable local IDs.** ccpm renames `001.md` to the tracker number after
   syncing, then rewrites `depends_on` with
   `sed "s/\b001\b/124/g" *.md`. That rewrites any matching number anywhere in
   any file, and the rename breaks for trackers whose keys aren't numeric.
   YANF never renames: tasks keep `T-001` forever and store the tracker
   reference separately (`tracker_ref: PROJ-124`, `#124`, or empty).
2. **Pull requests, not direct merges.** ccpm's "merge epic" step runs
   `git merge … && git push origin main`. That bypasses the merge gate, so YANF
   opens pull requests instead.
3. **Tracker calls go through an adapter.** Lifecycle skills never call `gh`
   or `mcp__…atlassian…` directly.
4. **State lives in `.yanf/`**, not `.claude/`, so it doesn't mix with
   Claude Code's own config directory.

## 4. Tracker adapters

The local markdown files are always the working copy. The tracker, when one is
configured, is the shared record that people see. The adapter maps a small set
of operations onto each backend.

| Operation | github (`gh` CLI) | jira (Atlassian MCP) | markdown |
|---|---|---|---|
| `preflight` | `gh auth status`; repo set | Project key and base URL in config; MCP connected | Directory exists |
| `create_epic` | Issue + `epic` label | Issue of the Epic type | No-op (local file is the record) |
| `create_task(parent)` | Sub-issue of the epic | Story with `parent` | No-op |
| `comment(ref, body)` | `gh issue comment` | `addComment` (ADF) | Append to `updates/<task>/log.md` |
| `transition(ref, state)` | Labels + open/closed | `getTransitions` → `doTransition` | Frontmatter `status:` |
| `get(ref)` | `gh api` | `getIssue` | Read file |
| `link_bug(ref, bug)` | Issue with "Follow-up to #N" | Bug issue + link | Local bug file with `bug_for:` |
| `is_approved(prd)` | Label `prd-approved`, added by a person (checked via the issue's events) | Transition to "Approved" by someone other than the bot account | `approved_by` set in a commit made by a person |

Statuses are canonical in YANF (`draft`, `in-review`, `approved`, `open`,
`in-progress`, `in-verify`, `in-pr`, `done`, `blocked`). Each adapter maps them
to the tracker's own labels or workflow states, configured in
`.yanf/config.md`:

```yaml
---
tracker: jira            # github | jira | markdown
jira:
  project_key: PROJ
  base_url: https://example.atlassian.net
  issue_types: { epic: Epic, task: Story, bug: Bug }
  states: { in-progress: "In Progress", in-pr: "In Review", done: "Done" }
github:
  repo: owner/name
  labels: { epic: epic, task: task, approved: prd-approved }
---
```

Each adapter is one reference file (`references/trackers/<name>.md`) that the
skills read. Deterministic reporting (status, next, blocked, standup) stays as
bash scripts that read only the local files, so they work the same with every
tracker.

## 5. Gates: how they're enforced

**Gate 1 (PRD approval).** The plan stage refuses to run unless the PRD is
approved. The approval has to come from a person:

- **Interactive:** the skill shows the PRD and asks for explicit approval. It
  records `approved_by` and `approved_at`, and the adapter mirrors the
  approval to the tracker.
- **Scheduled sessions:** never approve. They list PRDs waiting for approval
  in the digest.
- **Backstop:** a `PreToolUse` hook that blocks writes setting
  `status: approved` while running under a scheduled or headless session
  (open question: how to detect that reliably).

**Gate 2 (merge).** Enforced by GitHub rather than by prompts: branch
protection on `main` with required review. Agents are allowed to push branches
and open pull requests, and are denied `git push origin main` and
`gh pr merge` in the permission settings.

## 6. Runtime

| Mode | Used for | Permissions |
|---|---|---|
| Interactive Claude Code (local or cloud) | define, plan, build, verify, ship; slash commands such as `/yanf:define`, `/yanf:build T-004` | Normal prompts |
| Scheduled cloud sessions | PM loop: triage new intake, daily standup digest, stale or blocked detection, grooming *proposals* | Explicit allowlist: read the repo, call the tracker, comment. No pushes to main, no merges, no approvals |

YANF does **not** use `--dangerously-skip-permissions` (Factory's scheduled
agents do).

## 7. Proposed plugin layout

```
.claude-plugin/
  plugin.json
  marketplace.json
skills/
  yanf-intake/SKILL.md
  yanf-define/SKILL.md          # PRD + gate 1
  yanf-plan/SKILL.md            # epic + task decomposition
  yanf-build/SKILL.md           # streams, worktrees, agents
  yanf-verify/SKILL.md
  yanf-ship/SKILL.md            # PR creation
  yanf-pm/SKILL.md              # status, standup, next, blocked, grooming
  _shared/
    conventions.md              # frontmatter schemas, IDs, statuses
    trackers/{github,jira,markdown}.md
    scripts/*.sh                # tracker-agnostic reporting
hooks/
  hooks.json                    # gate backstops
docs/
  design.md
```

Target repository state:

```
.yanf/
  config.md
  intake/            # raw items awaiting triage
  prds/<name>.md
  epics/<name>/{epic.md, T-001.md, …, updates/T-001/…}
  learnings/
```

## 8. Milestones

| # | Scope | Done when |
|---|---|---|
| M0 | This design | The open questions below are answered |
| M1 | Plugin skeleton; port ccpm core with stable IDs; **markdown** adapter; reporting scripts | define → plan → build → ship works on a sample repo with no tracker |
| M2 | **GitHub** and **Jira** adapters (Jira ported from ccpm-jira) | The same flow syncs to both; an adapter test checklist passes |
| M3 | Gates: approval checks, PR-based ship, permission and hook backstops | An agent can't plan an unapproved PRD or merge a pull request |
| M4 | Scheduled PM loop (cloud sessions): triage, standup, stale alerts | A daily digest arrives without anyone at the terminal |
| M5 | verify / proof and learn stages | Pull requests include evidence; review feedback becomes rules the later stages apply |

## 9. Open questions

1. **Skills: one or several?** ccpm uses one large skill with phase
   references, which triggers reliably on natural language. Several skills
   give cleaner slash commands. The proposal uses several, sharing `_shared/`.
2. **Superpowers: required or optional?** Claude Code plugins can't depend on
   other plugins, as far as I know. Should build *require* it, or ship a
   minimal built-in test-first flow as a fallback?
3. **Pull request granularity:** one per task (smaller reviews) or one per epic
   (ccpm's model)? The proposal is per task, stacked on an epic branch when
   tasks depend on each other.
4. **Where the PM loop posts:** a tracker comment, Slack, email, or a file in
   the repo?
5. **Upstream relationship:** keep ccpm-jira as a separate fork and copy from
   it, or have YANF replace it?
6. **Jira access in scheduled cloud sessions:** the Atlassian MCP connector
   has to be available in scheduled sessions, or Jira needs an API token
   stored as an environment credential.

## 10. Prior art

- ccpm / ccpm-jira: lifecycle core (MIT)
- MasonGeloso/factory: intake, QA proof, scheduled PM agents
- obra/superpowers: build discipline
- github/spec-kit, Fission-AI/OpenSpec: spec formats
- EveryInc/compound-engineering-plugin: the learn stage
- strands-agents/agent-sop: writing stage instructions as SOPs with explicit
  MUST/SHOULD constraints
