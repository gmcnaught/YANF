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

Transitions are checked against the contract: a PRD can't enter review with
empty sections, placeholders or open questions; a task can't start without a
description and acceptance criteria, or before its dependencies are in
`in-pr`/`done`; a task can't enter `in-pr` without a passing verify report.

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
| `yanf advance <ref> <status> [--why ..]` | Change status; enforces transitions and contracts; logs |
| `yanf gate check <ref>` | Is the PRD (or high-risk task plan) approved? Exit 1 if not |
| `yanf gate approve <ref> [--as NAME]` | **Human only.** Approve a PRD in review, or a high-risk task's plan |
| `yanf deps <epic>` | Dependency waves: tasks in a wave can run in parallel |
| `yanf components` | What each stage runs; checks every binding and role slot |
| `yanf check [--suite S] [--only a,b] [--task T] [--cwd DIR]` | Run `[feedback]` checks; short failure summaries; `--task` saves evidence for verify |
| `yanf review record <task> --verdict PASS\|FAIL [--summary ..] [--finding ..]` | Record a verify review; PASS needs passing check evidence; FAIL sends the task back to `in-progress` |
| `yanf inbox` | Everything waiting on a person, oldest first within each kind |
| `yanf readiness [--run]` | Score the repo for agent work and list fixes |
| `yanf tracker preflight\|sync` | Tracker adapter operations (markdown in M1) |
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
yanf advance T-001 in-progress
yanf advance T-001 in-verify
yanf check --task T-001
yanf review record T-001 --verdict PASS
yanf advance T-001 in-pr                         # open the PR; T-002 can now stack on it
yanf advance T-001 done                          # after a person merges
yanf inbox
```
