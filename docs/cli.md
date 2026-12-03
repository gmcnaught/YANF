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
An epic's or task's `tracker_ref` holds its key in the tracker (a GitHub
issue number), and a task's `pr` holds its pull request's URL, written by
`yanf forge open`.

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
| `yanf tracker preflight` | Can the tracker be reached? For `github`: is `gh` logged in for `origin`'s host, and is the repository public (a warning)? See [Trackers](#trackers) |
| `yanf tracker sync` | Bring the tracker in line with `.yanf/`: create, update and close issues, recording each `tracker_ref`. A no-op for `markdown` |
| `yanf tracker record <ref> <key> [--replace]` | Save a tracker key (an issue number) on an epic or task by hand; `--replace` changes one already recorded |
| `yanf forge preflight` | Is the code host's CLI (`gh`/`glab`) logged in, and is native stacking available? See [Code hosts](#code-hosts-yanf-forge) |
| `yanf forge status <task>` | The task's pull request: `state`, `review_decision`, `ci`, `base` |
| `yanf forge open <task>` | Push a verified task's branch, open its pull request against its stack base with the `yanf packet` body (or record the one already open), save `pr`, move it to `in-pr` |
| `yanf forge restack <task>` | After the task's pull request merged: move it to `done`, merge the new base into each dependent's branch (never a rebase), push them, retarget their pull requests |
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
yanf forge open T-001                            # push, open the PR with that body, record pr, in-pr
                                                 # T-002 can now stack on it
yanf forge restack T-001                         # after a person merges: done, dependents brought up to date
yanf inbox
```

Without a code host, `yanf advance T-001 in-pr` and `yanf advance T-001 done`
make the same transitions by hand (`done` removes the worktree).

## Task worktrees

`yanf start` gives each task its own git worktree under `.yanf/worktrees/`
(gitignored), so several tasks can be built at once. The control checkout,
where `yanf.toml` lives, holds the lifecycle state. Run `yanf` from inside a
worktree and it reads and writes the control checkout's state; `yanf check`
runs against the worktree's code, using the control checkout's `[feedback]`,
so a branch can't change the checks it's judged by. When a task is done or discarded, its
worktree is removed if it has no uncommitted changes. The branch is kept.

## Trackers

`tracker` in `yanf.toml` picks where issues live. The `.yanf/` files stay the
source of truth: `yanf tracker sync` only writes to the tracker, and nothing a
person changes there comes back.

| `tracker` | What it does |
|---|---|
| `markdown` (default) | The `.yanf/` files are the record. `sync` changes nothing; `record` refuses (`no-tracker`) |
| `github` | GitHub Issues, through `gh` |
| `jira` | **Not available yet.** The owner deferred the Jira adapter. `yanf init --tracker jira` writes it, but every `yanf tracker` command then exits 2 with `not-implemented`, as do the `sync` actions `yanf next` offers. Use `markdown` or `github` |
| `jira-rest` | Reserved for a later PRD; exits 2 with `not-implemented` |

### Configuration

The short form names the tracker. To add settings, write a `[tracker]` table
with `type` instead (TOML can't hold both):

```toml
tracker = "github"

# or
[tracker]
type = "github"
sync_bodies = false        # true: issue bodies also carry the artifact's text

[tracker.status_map]       # YANF status -> the tracker's name for it; only what you override
in-verify = "review"       # GitHub: the label becomes yanf:review

[tracker.jira]             # reserved for the Jira adapter (not available yet)
```

- `status_map` keys must be YANF statuses (`open`, `in-progress`, `blocked`,
  `in-verify`, `in-pr`, `done`, `discarded`, `archived`) and values non-empty
  names; anything else exits 2 with `bad-config`. GitHub's default maps each
  status to itself.
- Credentials never come from `yanf.toml`: only `gh`/`glab` auth. A key under
  `[tracker]` named like one (`token`, `password`, `secret`, `api_key`,
  `credential`, `private_key`) is dropped unread, and `sync` warns about it.
- The default template uses the short form; a project switches to the table
  when it needs a setting.

### GitHub (`tracker = "github"`)

Issues go to the repository `origin` points at (an https or ssh URL on
github.com or a GitHub Enterprise host). Credentials in the URL are stripped
and never reach an issue, the log or an error.

- **preflight** runs `gh auth status --hostname <host>` (exit 1, `auth`, when
  not logged in) and `gh repo view --json visibility`. It warns when the
  repository is public, or when it can't tell: issues are often seen by more
  people than `.yanf/`.
- **sync** makes one read, `gh issue list --label yanf-ref --state all`, and
  matches each epic and task to its issue by `tracker_ref`, or else by its
  `yanf-ref:<ref>` label (and records that number). If nothing differs, that
  read is the only call. Otherwise it writes only the differences:
  - creates the missing `yanf-ref`, `yanf:<status>`, `risk:<tier>` and
    `yanf-ref:<ref>` labels, once;
  - creates each missing issue, epics before their tasks, and saves
    `tracker_ref` right after each create, so a run that stops halfway keeps
    what it made and a rerun doesn't duplicate it. Discarded and archived
    artifacts without an issue get none;
  - links a new task issue to its epic's issue as a sub-issue; when GitHub
    refuses, lists it in the epic issue's body as a task list instead;
  - keeps the title (`<ref>: <title>`), the `yanf:<status>` and `risk:<tier>`
    labels, the body and open/closed state in line. `done` and `archived`
    close the issue as completed, `discarded` as not planned. Labels YANF
    doesn't own are left alone.
  - Bodies hold the title, ref, status, risk and a link to the artifact on
    the base branch; the artifact's text only with `sync_bodies = true`.
- `data` is `{tracker, created, updated, closed, operations, warnings}`:
  `created` rows carry `tracker_ref` and `linked` (`sub-issue` or
  `task-list`), `updated` rows the `changes`. `operations` is empty for
  GitHub.
- **record** takes an issue number (`12` or `#12`).

| Code (exit 1) | Meaning |
|---|---|
| `auth` | `gh` isn't logged in for the host |
| `unreachable` | the host can't be reached |
| `rate-limited` | still rate limited after waiting 2, 4 and 8 seconds |
| `no-remote` | no `origin`, or not an owner/repository URL |
| `gh-failed` | a `gh` call failed; the message has its reason |
| `too-many-issues` | 1,000 or more issues carry `yanf-ref`, more than one read returns; nothing was written |
| `label-too-long` | a label would exceed GitHub's 50 characters (a long epic name or `status_map` value); checked before any call |
| `already-recorded` | `record` for an artifact that has another key; pass `--replace` |
| `bad-key`, `bad-type` | `record` with something that isn't an issue number, or for something that isn't an epic or task |

Exit 2: `no-cli` (`gh` isn't installed), `bad-config`, `not-implemented`.

## Code hosts (`yanf forge`)

`forge = "github"` (the default) or `"gitlab"` in `yanf.toml`, independent of
`tracker`. `yanf forge` runs `gh` or `glab`, which must be installed (`no-cli`,
exit 2) and logged in. Every `forge` command checks the host again; nothing
about it is cached. There is no merge command: merging is for people.

**`preflight`** reports `authenticated` and `stacking`: `native` or
`chained`, with `stacking_reason`, and the host's native stack commands with
whether each rewrites branches. GitHub stacks natively when `gh stack --help`
succeeds and no third-party `gh` extension provides `stack` (GitHub's own
`github/gh-stack` or `cli/gh-stack` count). GitLab stacks natively when
`glab stack --help` succeeds. A failed check is `ok: false` with `auth`,
`unreachable` or `rate-limited`.

**`status <task>`** reads the task's `pr` (`no-pr` without one): `state`
(`open`, `merged`, `closed`), `review_decision` (`approved`,
`changes_requested`, `review_required` or `null`), `ci` (`pending`,
`success`, `failure`, or `none` with no checks; check runs and commit
statuses on GitHub, the head pipeline on GitLab), `base` and `head`. It only
reads.

**`open <task>`**, in this order, stopping at the first refusal:

1. A PASS verify report, or `not-verified`, before any host call. A task
   already `in-pr` with `pr` returns it.
2. The task is `in-verify` (`bad-state`); its branch is one YANF may push
   (`unsafe-push`); the `in-pr` checks pass on the branch's actual diff
   (`risk-raised`, `gated`); its worktree is clean (`dirty`).
3. Preflight, then a lookup of a pull request already open from this
   repository for the branch. One is recorded instead of opening another; a
   closed or merged one is `needs-person`.
4. With native stacking whose submit rewrites branches (always on GitLab:
   `glab stack sync` force-pushes): `needs-person`, before any push.
5. Push the task's branch (see below).
6. Chained: open the pull request against the stack base (`base`, the branch
   of an `in-pr` prerequisite, else the base branch), titled `T-NNN: <title>`,
   with the `yanf packet` body. A body over 65,536 characters is cut at a line
   with a note to see `yanf packet T-NNN` (`truncated: true`). Native (GitHub):
   push the branches of the `in-pr` tasks below it, run `gh stack submit`,
   then compare every remote's branches and tags with before; if anything
   moved, `needs-person`.
7. Save `pr`, then move the task to `in-pr`. `next` is `yanf commit`.

A failure after the push leaves the task `in-verify`; rerunning is safe (the
push is a no-op, and an open pull request is found and recorded).

**`restack <task>`**, for the task whose pull request merged:

1. Refuses on local state before any host call: no `pr` (`no-pr`), not
   `in-pr` or `done` (`not-in-pr`), or a dependent's worktree that is dirty
   (`dirty`) or on another branch (`worktree-mismatch`).
2. With native stacking, on either host, it runs nothing: `needs-person` with
   the host's restack command (`gh stack sync`, `glab stack sync`), which
   rewrites branches.
3. Reads the merge from the host: not merged is `not-merged`, and nothing is
   pushed. The new base is the branch it merged into; anything but the base
   branch or a prerequisite's branch is `needs-person`.
4. Moves the task to `done` (once).
5. For each dependent with an open pull request, nearest first: checks the
   pull request is still open, from its own branch in this repository, and
   based where expected; fetches; fast-forwards a branch behind its remote;
   merges `origin/<new base>` into it with `git merge` (never a rebase);
   pushes it if it moved; retargets the pull request if the host hasn't.
   Tasks stacked on a dependent then merge that dependent's branch.

Each row of `data.children` has a `status`: `restacked`, `up-to-date`,
`conflict`, `needs-person`, `failed` or `skipped` (stacked on a branch that
wasn't restacked). On a conflict, restack aborts the merge, pushes nothing for
that branch or anything stacked on it, writes
`.yanf/epics/<epic>/updates/T-NNN/restack.json` and exits 1 with
`restack-conflict` and the files; `yanf inbox` shows a `restack-conflict`
item. A person resolves the merge on the branch, commits, and reruns
`yanf forge restack <parent>`; a clean restack deletes the note. Reruns pick
up where the last run stopped.

### What `yanf forge` pushes

- **One guarded push.** Every push YANF makes is
  `git -c push.pushOption= push --no-follow-tags --no-recurse-submodules -u origin refs/heads/<b>:refs/heads/<b>`,
  where `<b>` is a task's own branch: never forced, never `main`, `master` or
  the base branch, no tags, no push options. It is refused (`unsafe-push`)
  unless `origin` has exactly one fetch URL and one push URL, and they are
  the same.
- **`open`** pushes the task's branch. With native stacking it also pushes
  the branches of the `in-pr` tasks below it, then runs `gh stack submit`,
  which can push from inside `gh`, where neither the guard nor Claude Code's
  hooks see it. YANF only detects such a push afterwards, by comparing the
  remote's refs, and stops with `needs-person`; it can't prevent it.
- **GitLab native stacking** always returns `needs-person`: `glab stack sync`
  force-pushes, so YANF never runs it, for `open` or `restack`.
- **`restack`** pushes merge commits to the dependents' branches. It only
  merges, never rebases or force-pushes, and on a conflict pushes nothing.
- These pushes run inside `yanf`, so the hooks' push rules don't see them;
  the guard applies the same limits. The conductor runs `yanf forge open` and
  `yanf forge restack` under its `Bash(yanf *)` permission, without a prompt;
  the owner approved this for restack.

| Code (exit 1) | From | Meaning |
|---|---|---|
| `auth`, `unreachable`, `rate-limited` | all | the host check failed (rate limits are retried after 2, 4 and 8 seconds first) |
| `no-pr` | status, restack | the task has no `pr` |
| `not-verified` | open | no PASS verify report |
| `bad-state`, `not-in-pr` | open, restack | the task isn't in a status the action takes |
| `risk-raised`, `gated` | open | the diff needs a person's decision (`yanf risk set`, `yanf gate approve`) |
| `dirty`, `worktree-mismatch` | open, restack | uncommitted changes, or a worktree on the wrong branch |
| `unsafe-push`, `push-failed`, `push-rejected` | open, restack | the guard refused a push, or the host rejected it |
| `not-merged` | restack | the pull request hasn't merged; nothing was pushed |
| `restack-conflict` | restack | merging the new base conflicted; see above |
| `needs-person` | open, restack | a step only a person may take; the message names the command or what to check. Agents don't run it |
| `host-error`, `bad-pr`, `no-branch`, `git` | all | the host, the `pr` value, the branch or git failed; the message says how |

Exit 2: `no-cli`, `bad-config` (an unknown `forge`), `usage`.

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
