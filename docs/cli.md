# `yanf` command reference

`yanf` does the rote lifecycle work (state, validation, scheduling, checks,
reports) and returns results an agent can act on. It never calls a model.

## Output contract

Every command accepts `--json` and then prints exactly one object:

```json
{"ok": true, "data": {}, "errors": [{"code": "gated", "message": "...", "ref": "prd/login"}], "next": ["yanf next"]}
```

| Exit code | Meaning |
|---|---|
| 0 | ok |
| 1 | expected failure: validation, gate, refused transition, failing check (`errors` explains) |
| 2 | usage or environment error (no `yanf.toml`, unknown artifact, bad config) |

Without `--json`, commands print short markdown for people. `--root DIR` points
at a project; otherwise `yanf` searches upward for `yanf.toml` (or uses
`YANF_ROOT`). `YANF_ACTOR` sets the name recorded in the log and approvals
(default: `git config user.name`).

## Artifacts and references

| Artifact | Path | Ref |
|---|---|---|
| intake item | `.yanf/intake/I-001.md` | `I-001` |
| PRD | `.yanf/prds/<name>.md` | `prd/<name>` |
| epic | `.yanf/epics/<name>/epic.md` | `epic/<name>` |
| task | `.yanf/epics/<epic>/T-001.md` | `T-001` |
| verify report | `.yanf/epics/<epic>/updates/T-001/verify.md` | `verify/T-001` |

IDs never change. `t-1`, `prd:login` and similar spellings are accepted.

## Statuses

| Artifact | Flow |
|---|---|
| intake | `new` → `triaged` → `promoted` · or `rejected` / `duplicate` |
| PRD | `draft` → `in-review` → **`approved`** (gate only) → `done` · `archived` |
| epic | `open` → `in-progress` → `done` (rolled up automatically from tasks) |
| task | `open` → `in-progress` → `in-verify` → `in-pr` → `done` · `blocked` · `discarded` |

Transitions are checked against the contract:
- A PRD can't enter review with empty sections, placeholders or open questions.
- A task can't start without a description and acceptance criteria, or before
  its dependencies are in `in-pr`/`done`.
- **Done means checked.** A task can't enter `in-verify` until
  `yanf check --task` has passed since it last changed status.
- A task can't enter `in-pr` without a passing verify report.

## Commands

| Command | What it does |
|---|---|
| `yanf init [--tracker T] [--force]` | Create `yanf.toml` and `.yanf/` |
| `yanf new intake "<title>" [--type idea\|bug] [--source S]` | New intake item |
| `yanf new prd <name> [--title T] [--intake I-001]` | New PRD (draft) from the template |
| `yanf new epic <name> [--prd P]` | New epic; refused unless the PRD is approved |
| `yanf new task <epic> "<title>" [--depends ..] [--conflicts ..] [--scope ..] [--impact L --likelihood L] [--serial]` | New task; risk tier computed from the matrix |
| `yanf show <ref>` | Print an artifact (`--json`: meta and sections) |
| `yanf validate [ref...]` | Check artifacts against their contracts; detect dependency cycles |
| `yanf status` | Counts, epic progress, blocked tasks, inbox size |
| `yanf next [--stage S] [--limit N]` | What can run now, and which skill/role/script is bound to it; `base` is the branch to build on (stacking) |
| `yanf advance <ref> <status> [--why ..] [--allow-unchecked]` | Change status; enforces transitions and contracts; logs. `--allow-unchecked` (**human only**, logged) enters `in-verify` without passing checks |
| `yanf start <task> [--base B]` | Create the task's worktree (`.yanf/worktrees/T-001`) and branch, stacked on a prerequisite still in review or on the base branch; mark it `in-progress` |
| `yanf gate check <ref>` | Is the PRD (or high-risk task plan) approved? Exit 1 if not |
| `yanf gate approve <ref> [--as NAME] [--via chat --quote ".."]` | **Human only.** Approve a PRD in review, or a high-risk task's plan. `--via chat` records an approval the person gave in the conversation (opt-in; see below) |
| `yanf deps <epic>` | Dependency waves: tasks in a wave can run in parallel |
| `yanf components` | What each stage runs; checks every binding and role slot |
| `yanf check [--suite S] [--only a,b] [--task T] [--cwd DIR]` | Run `[feedback]` checks; short failure summaries; `--task` saves evidence for verify and runs in the task's worktree |
| `yanf review record <task> --verdict PASS\|FAIL [--summary ..] [--finding ..] [--guide ..]` | Record a verify review; PASS needs passing check evidence; FAIL sends the task back to `in-progress`; `--guide` lines tell the human reviewer where to look |
| `yanf risk assess <task> [--diff]` | The rating and the impact-rule floors from the task's scope; `--diff` adds what its branch actually changed, and files outside scope. Exit 1 if below a floor |
| `yanf risk set <task> impact=L likelihood=L --why ".." [--lower]` | Change a rating. Raising is open; lowering needs `--lower` (**human only**) and never goes below a floor |
| `yanf commit [--if-auto] [--dry-run] [--trailer "K: V"]` | Commit `.yanf/` and `yanf.toml` only, with a message from the audit log. `--if-auto` commits only when `[lifecycle] commit_state = "auto"` |
| `yanf packet <ref>` | What a person needs to decide: the PRD approval packet, a high-risk plan packet, or a verified task's pull request body |
| `yanf role new <slot> [--description D]` | Scaffold `.claude/agents/<slot>.md` and `.claude/skills/practice-<slot>/`, and bind the slot in `[roles]` |
| `yanf hook pre-tool-use\|subagent-stop` | Claude Code hook handler (used by the plugin's `hooks.json`). Reads hook JSON on stdin and prints hook JSON, not the output contract |
| `yanf inbox` | Everything waiting on a person, oldest first within each kind |
| `yanf readiness [--run]` | Score the repo for agent work and list fixes |
| `yanf tracker preflight\|sync` | Tracker adapter operations (markdown only until M3) |
| `yanf log [--limit N]` | Recent audit log entries |

## A lifecycle by hand

```sh
yanf init
yanf new prd login --title "Password login"      # then fill in .yanf/prds/login.md
yanf advance prd/login in-review
yanf gate approve prd/login                      # a person
yanf new epic login
yanf new task login "User model"
yanf new task login "Login endpoint" --depends T-001 --impact high --likelihood medium
yanf gate approve T-002                          # high risk: a person approves the plan
yanf next                                        # build T-001
yanf start T-001                                 # worktree + branch, in-progress
# ... change code in .yanf/worktrees/T-001, commit ...
yanf check --task T-001                          # must pass before verify
yanf advance T-001 in-verify
yanf review record T-001 --verdict PASS --guide "src/user.py: the password hashing"
yanf packet T-001                                # the pull request body
yanf advance T-001 in-pr                         # PR opened; T-002 can now stack on it
yanf advance T-001 done                          # after a person merges; removes the worktree
yanf inbox
```

## Task worktrees

`yanf start` gives each task its own git worktree under `.yanf/worktrees/`
(gitignored), so several tasks can be built at once. The control checkout,
where `yanf.toml` lives, holds the lifecycle state. Run `yanf` from inside a
worktree and it reads and writes the control checkout's state; `yanf check`
runs against the worktree's code, using the control checkout's `[feedback]`,
so a branch can't change the checks it's judged by. When a task is done or discarded, its
worktree is removed if it has no uncommitted changes. The branch is kept.

## Hooks (with the plugin enabled)

The `yanf` plugin's hooks apply to Claude's tool calls, never to your own
terminal. In a project with a `yanf.toml`, they:

| Rule | Applies to |
|---|---|
| Deny `yanf gate approve`, `--allow-unchecked`, `yanf risk set --lower`, and merging PRs/MRs | all agents and the main conversation (except recorded chat approvals; see below) |
| Deny edits that lower `impact`, `likelihood` or `risk` | all agents and the main conversation |
| Deny force pushes, `--all`/`--mirror`, and pushes to main, master or the base branch | all agents and the main conversation |
| Deny writes that add approval fields or `status: approved`; deny edits to `.yanf/log.jsonl` | all agents and the main conversation |
| Deny edits to a task worktree's own `.yanf/` copy | all agents and the main conversation |
| Ask before an edit outside the task's `scope` | edits in a task worktree |
| Ask before editing `yanf.toml` (control checkout or a task worktree) | all agents and the main conversation |
| Deny code edits by planning roles (product manager, architect, reviewer, qa) | those roles |
| Deny implementer edits outside task worktrees (`.yanf/` progress logs are fine) | the implementer |
| Block the implementer from stopping while its task is still `in-progress` | the implementer |

## Risk rules

`[[risk.impact_rule]]` entries in `yanf.toml` set an impact floor for any task
whose `scope` could touch their paths (an unscoped task could touch anything,
so every rule applies). `yanf new task` raises impact to the floor, `yanf
validate` flags a task below it, and `in-pr` re-checks against the branch's
actual diff: a change that strayed into a higher-impact area has to be
re-rated, and approved if it's now high risk, before its pull request opens.

```toml
[[risk.impact_rule]]
paths = ["src/auth/**", "migrations/**"]
min   = "high"
why   = "security and data"
```

## Chat approvals

With `[gates] chat_approvals = true`, a person can approve by replying in the
conversation (handy from a phone). The main conversation records it with
`yanf gate approve <ref> --via chat --as NAME --quote "<their words>"`; the
hook allows that and nothing looser, and subagents can never record one. yanf
can't verify a chat approval, so it's always marked as one: `approved_via:
chat` and the quote on the artifact, and `via`/`quote` in the log. It's off by
default.

If a hook hits an internal error it allows the call and writes the error to
`.yanf/cache/hook-errors.log`, so a bug can't lock you out.
