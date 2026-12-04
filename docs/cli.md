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
- A task can't enter `in-pr` without a passing verify report for the commit
  its branch is at (see [Verify is bound to a commit](#verify-is-bound-to-a-commit)).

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
| `yanf advance <ref> <status> [--why ..] [--allow-unchecked]` | Change status; enforces transitions and contracts; logs. `in-pr` needs the verified commit at the branch's local tip and on origin ([below](#verify-is-bound-to-a-commit)). `--allow-unchecked` (**human only**, logged) enters `in-verify` without passing checks |
| `yanf start <task> [--base B]` | Create the task's worktree (`.yanf/worktrees/T-001`) and branch, stacked on a prerequisite still in review or on the base branch; mark it `in-progress` |
| `yanf gate check <ref>` | Is the PRD (or high-risk task plan) approved? Exit 1 if not |
| `yanf gate approve <ref> [--as NAME] [--via chat --quote ".."]` | **Human only.** Approve a PRD in review, or a high-risk task's plan. `--via chat` records an approval the person gave in the conversation (opt-in; see below) |
| `yanf deps <epic>` | Dependency waves: tasks in a wave can run in parallel |
| `yanf components` | What each stage runs; checks every binding and role slot |
| `yanf check [--suite S] [--only a,b] [--task T] [--cwd DIR]` | Run `[feedback]` checks; short failure summaries; `--task` runs in the task's worktree and saves evidence for verify (`check.json`, with the `head`, `branch` and `clean` it checked) |
| `yanf review record <task> --verdict PASS\|FAIL [--summary ..] [--finding ..] [--guide ..] [--allow-unchecked]` | Record a verify review; PASS needs passing check evidence for the branch's tip and records that tip as `commit`; FAIL sends the task back to `in-progress`; `--guide` lines tell the human reviewer where to look |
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
| `yanf forge open <task>` | Push a verified task's verified commit to its branch, open its pull request against its stack base with the `yanf packet` body (or record the one already open), save `pr`, move it to `in-pr` |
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

## Verify is bound to a commit

In a git project (one whose root holds `.git`), a PASS is tied to the commit
it covered, so commits made after verify can't ship as verified. Outside a git
project nothing below refuses, and the fields are `null`.

**`yanf check --task T`** saves `.yanf/epics/<epic>/updates/T/check.json`
with three fields read before the checks run, in the directory they run in
(the task's worktree):

| Field | Value |
|---|---|
| `head` | the full sha of `HEAD`; `null` if `HEAD` or a tracked file changed during the run |
| `branch` | the checked-out branch; `null` when `HEAD` is detached |
| `clean` | `true` when `git status --porcelain` is empty, untracked files included |

`yanf check` without `--task` saves nothing and is unchanged.

**`yanf review record T --verdict PASS`** reads the tip of
`refs/heads/<branch>` in the control checkout from git (no argument supplies
it) and writes it to the report as `commit`. It refuses:

| Code (exit 1) | When |
|---|---|
| `no-branch` | the task's branch doesn't exist locally, or isn't a plain branch name |
| `git` | git failed reading the tip or the worktree's status |
| `dirty` | the task's worktree has uncommitted changes |
| `not-checked` | `check.json` didn't pass, or doesn't cover the tip: its `head` isn't the tip, its `branch` is another branch, or `clean` isn't `true`. The message names both shas; run `yanf check --task T` again |

`--allow-unchecked` (**human only**; the hook denies it to agents) skips only
`not-checked`, and the report records `unchecked: true`. It never skips
`dirty`, `no-branch` or `git`. A FAIL records `commit` when the tip resolves
and is never refused over the commit.

**`yanf advance T in-pr`** (and `yanf forge open`, which runs the same
precondition) then needs the verified commit V, the PASS report's `commit`:

1. **Locally**, before any host call: the tip of `refs/heads/<branch>` must
   be V. A report with no `commit` ("none recorded", e.g. one written before
   this check existed) or a different tip is `not-verified`; a missing branch
   is `no-branch`; a git failure is `git`.
2. **On origin**, read with `git ls-remote origin refs/heads/<branch>`: the
   branch must be absent, at V, or at an ancestor of V (an earlier verified
   push, such as the first `forge open` before review fixes). Any other sha,
   including one this checkout doesn't have, is `not-verified`, naming it. No
   `origin` remote counts as absent. `auth`, `unreachable` and
   `rate-limited` refuse with those codes and change nothing; rerun later.

The way back from `not-verified` is to verify the tip:
`yanf advance T in-progress`, `yanf check --task T`,
`yanf advance T in-verify`, then a new verify. This includes a task already
`in-pr` with no `pr` whose report records no `commit` or a stale one:
`yanf forge open` refuses it with `not-verified` until it is verified again.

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
   (`unsafe-push`); its worktree is clean (`dirty`).
3. The `in-pr` precondition: the checks on the branch's actual diff
   (`risk-raised`, `gated`), then the verified commit V at the local tip and
   on origin (`not-verified`, `no-branch`, `git`, `auth`, `unreachable`,
   `rate-limited`; see [Verify is bound to a commit](#verify-is-bound-to-a-commit)).
   A stale local tip is refused before any host call.
4. Preflight, then a lookup of a pull request already open from this
   repository for the branch. One is recorded instead of opening another; a
   closed or merged one is `needs-person`.
5. With native stacking whose submit rewrites branches (always on GitLab:
   `glab stack sync` force-pushes): `needs-person`, before any push. With
   native stacking on GitHub, every `in-pr` task below it in the stack is
   checked before anything is pushed (see below).
6. Push V to the task's branch (see below).
7. Chained: open the pull request against the stack base (`base`, the branch
   of an `in-pr` prerequisite, else the base branch), titled `T-NNN: <title>`,
   with the `yanf packet` body. A body over 65,536 characters is cut at a line
   with a note to see `yanf packet T-NNN` (`truncated: true`). Native (GitHub):
   push the checked branches of the tasks below it, run `gh stack submit`,
   then compare every remote's branches and tags with before; if anything
   moved, or origin's branch is no longer at V, `needs-person`.
8. Save `pr`, then move the task to `in-pr`. `next` is `yanf commit`. If the
   branch moved during the run, that move refuses `not-verified`: only V was
   pushed, and the task stays `in-verify` with `pr` saved.

A failure after the push leaves the task `in-verify`; rerunning is safe (it
pushes the same V, a no-op, and an open pull request is found and recorded).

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
  `git -c push.pushOption= push --no-follow-tags --no-recurse-submodules [-u] origin <src>:refs/heads/<b>`,
  where `<b>` is a task's own branch and `<src>` is a verified sha (`open`)
  or `refs/heads/<b>` with `-u` (`restack`): never forced, never `main`, `master` or
  the base branch, no tags, no push options. It is refused (`unsafe-push`)
  unless `origin` has exactly one fetch URL and one push URL, and they are
  the same, or when `<src>` is a sha that isn't a full commit sha.
- **`open`** pushes the verified commit, not the branch:
  `<V>:refs/heads/<b>`, with no `-u`, so a commit added after verify (even
  while `open` runs) stays local. Because the source is a sha, no upstream is
  set; nothing in YANF reads one. With native stacking it first checks each
  `in-pr` task A below it, nearest first, reading A's local tip L, the
  `commit` V on A's PASS report and origin's tip O (from `git ls-remote`, not
  the remote-tracking ref). L = V: it pushes V. L = O: nothing new to send.
  Anything else, including an ancestor with no report or no `commit` whose L
  isn't O, is `needs-person` naming A, L, V and O, and nothing is pushed, the
  task's own branch included. Then it runs `gh stack submit`, which can push
  from inside `gh`, where neither the guard nor Claude Code's hooks see it.
  YANF only detects such a push afterwards, by comparing the remote's refs,
  and stops with `needs-person`; it can't prevent it.
- **GitLab native stacking** always returns `needs-person`: `glab stack sync`
  force-pushes, so YANF never runs it, for `open` or `restack`.
- **`restack`** pushes merge commits to the dependents' branches, as
  `-u origin refs/heads/<b>:refs/heads/<b>` (unchanged). It only merges,
  never rebases or force-pushes, and on a conflict pushes nothing.
- These pushes run inside `yanf`, so the hooks' push rules don't see them;
  the guard applies the same limits. The conductor runs `yanf forge open` and
  `yanf forge restack` under its `Bash(yanf *)` permission, without a prompt;
  the owner approved this for restack.

| Code (exit 1) | From | Meaning |
|---|---|---|
| `auth`, `unreachable`, `rate-limited` | all | the host check failed (rate limits are retried after 2, 4 and 8 seconds first) |
| `no-pr` | status, restack | the task has no `pr` |
| `not-verified` | open | no PASS verify report, no `commit` on it, or the branch's local tip or origin's branch isn't the verified commit (origin may be an ancestor of it); the message names the shas and the way back ([Verify is bound to a commit](#verify-is-bound-to-a-commit)) |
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
| Allow one push form and deny every other push, wherever `git` appears in a command; deny git commands the hook can't read (see [The push rule](#the-push-rule)) | all agents and the main conversation |
| Deny git config that can turn a command into a push or change one: `-c`/`--config-env`, `GIT_CONFIG*` variables, `git config` writes, and edits or shell writes to git's config files | all agents and the main conversation |
| Deny writes to verify evidence: `check.json`, and a verify report's `commit:` | all agents and the main conversation |
| Deny writes that add approval fields or `status: approved`; deny edits to `.yanf/log.jsonl` | all agents and the main conversation |
| Deny edits to a task worktree's own `.yanf/` copy | all agents and the main conversation |
| Ask before an edit outside the task's `scope` | edits in a task worktree |
| Ask before editing `yanf.toml` (control checkout or a task worktree) | all agents and the main conversation |
| Deny code edits by planning roles (product manager, architect, reviewer, qa) | those roles |
| Deny implementer edits outside task worktrees (`.yanf/` progress logs are fine) | the implementer |
| Block the implementer from stopping while its task is still `in-progress` | the implementer |

### The push rule

The hook is defense in depth, not the control: what keeps unreviewed commits
off `main` is the host's branch protection (design §8). It reads the command
text only and runs no git. The one push it allows is

```
git [-C <path>]… push [opts] <remote> <src>:<dst> [<src>:<dst>…]
```

- `opts` are only these exact words, anywhere after `push`: `-u`,
  `--set-upstream`, `-n`, `--dry-run`, `-v`, `--verbose`, `-q`, `--quiet`,
  `--porcelain`, `--no-follow-tags`, `--no-recurse-submodules`. Clusters
  (`-uv`), abbreviations and every other option (`-f`, `--force*`,
  `--mirror`, `--all`, `--branches`, `--tags`, `--delete`, `-o`,
  `--push-option`, `--receive-pack`, `--no-verify`, …) are denied.
- `-C <path>` is the only global option; `-c`, `--config-env`, `--git-dir`,
  `--work-tree`, `--namespace` and the rest are denied on a push.
- One remote, then at least one refspec. Each has a non-empty `src`, a `:`
  and a non-empty `dst`, with no leading `+` or `^` and no `*`.
- `dst`, with leading `refs/heads/` and `heads/` removed and compared without
  case, isn't `main`, `master`, the base branch, `HEAD` or `@`.
- `git` is the command itself, with nothing before it (no `env`, `nice` or
  other wrapper, no assignments, no `xargs`); every word is written out (no
  `$`, globs, braces, `~` or backslashes); and nothing in the same command
  defines a function or alias or changes `PATH`.

With both ends named, git ignores `remote.*.push`, `push.default` and
`branch.*`, so the destination is the one written. The base branch is
`[git] base`, or else is read from git's files the way YANF reads it
elsewhere; if they can't be read, every push is denied until a person sets
`[git] base` in `yanf.toml`.

Agents ship with `yanf forge open <task>`. To push a task branch by hand,
use the explicit form: `git push origin refs/heads/B:refs/heads/B`. A push
that would need `-c` (for example `-c push.negotiate=true`) sets it once
instead, with `git config push.negotiate true`, then pushes in that form.

**Every git is found.** The command is split into simple commands at `;`,
`&`, `&&`, `|`, `||`, `|&`, newlines, `(`, `)`, `{`, `}`, `$(`, `<(`, `>(`
and backticks, outside quotes, and any word whose basename is `git` starts a
git invocation, wherever it is. Beyond the push form, for every git that
runs:

- **Builtins only.** The subcommand must be one of git's built-in commands
  (git 2.43's list): no aliases, `git submodule`, `git lfs` or other
  `git-<name>` programs, since an alias can come from config the hook can't
  see. Run the builtin it stands for. A subcommand that is quoted, escaped or
  built by the shell, a global option the hook doesn't know (put options after
  the subcommand), and `git send-pack` or `git http-push` are denied.
- **No hidden arguments.** git run by `xargs`, `parallel` or `find -exec` is
  denied.
- **Pipes.** In a command that runs git, a pipe may lead only into `grep`,
  `egrep`, `fgrep`, `head`, `tail`, `wc`, `sort`, `uniq`, `cut`, `tr`, `cat`,
  `less`, `column`, `jq`, `nl`, `tac`, `tee`, or `sed` whose script uses only
  `s`, `y`, `p`, `d`, `q` and similar (no `e` command or `w` flag). Anything
  else could run text from git's output, such as a commit message, as a push.
- **Substitutions.** `$(…)`, backticks, `<(…)` or `>(…)` holding git may feed
  only `git`, `echo`, `printf`, `test`, `[`, `[[`, `cd` and the filters above
  (plus `diff`, `cmp` and `comm` for `<(…)` and `>(…)`). An assignment isn't
  one of them, so `sha=$(git rev-parse HEAD)` is denied: run the git command
  on its own, then use its output. A shell or `eval` fed by a pipe,
  substitution or here-document in a command with git is denied too.
- **The fallback.** A `push` word after a `git` word (or in the same simple
  command, or anywhere once the command runs a shell, `eval`, `source`,
  `exec`, `xargs`, `parallel`, `find -exec` or `env -S`) must be the subcommand of a push checked
  above, or sit in the literal `-m`/`--message` of a command that is only one
  `git commit`, `git tag` or `git merge`. Any other denies the command:
  `sh -c 'git push …'`, `eval "git push …"`, `g=git; $g push …`,
  `git rebase --exec 'git push …'`, and also `grep "git push" docs/cli.md`.
  Search text with the Grep tool and write commit messages with
  `git commit -F <file>`; otherwise rephrase the text or put it in a file.

Every push denial shows the allowed form and `yanf forge open <task>`.

### Git config

Config can turn a command into a push (`alias.*`, `include.*`,
`includeIf.*`, `help.autocorrect`) or change one (`push.pushOption`,
`remote.<r>.push`, `remote.<r>.mirror`). For all agents and the main
conversation the hook denies:

- `-c` or `--config-env` that sets one of those keys, on any git command
  (keys compared without case), or whose key the shell builds;
- a command with git in it that assigns or exports a `GIT_CONFIG*` variable
  (inline, through `env`, or with `export` or `declare`);
- `git config` writes of those keys, in every form (`<key> <value>`, `set`,
  `--add`, `--replace-all`, `--rename-section` of their sections) and to every
  file (`--file`, `--global`, `--local`, `--worktree`, `--system`), plus
  `git config --edit`, options the hook doesn't know and keys it can't read.
  Reads (`--get*`, `--list`, `get`, `list`) and removals (`--unset*`,
  `unset`) are fine, as is any other key, like `push.negotiate`;
- Edit, Write, MultiEdit and NotebookEdit of git's config files
  (`.git/config`, `config.worktree`, `~/.gitconfig`, `gitconfig`,
  `~/.config/git/config` or under `$XDG_CONFIG_HOME`, and a `.git` file),
  and shell writes to them (redirects, `tee`, `sed -i`, `cp`/`mv` targets,
  `dd of=`, file-writing code), whether or not the command runs git. Reading
  them is fine.

### Verify evidence

`check.json` and a verify report's `commit:` bind a verify to the commit it
covered ([Verify is bound to a commit](#verify-is-bound-to-a-commit)). Only
`yanf check --task` and `yanf review record` write them, and those writes
aren't hooked. For all agents and the main conversation the hook denies:

- Edit, Write, MultiEdit and NotebookEdit of `.yanf/**/updates/*/check.json`,
  creating one included;
- edits to `.yanf/**/updates/*/verify*.md` that add, remove or change the
  frontmatter's `commit:`. An edit that leaves it as it is (a fix to the
  Summary, say) is fine;
- shell writes it can detect: a redirect into `check.json`, or into a verify
  report in a command that mentions `commit:`, and in-place writers (`sed -i`,
  `perl -i`, `tee`, `write_text`, a write-mode `open`, `os.O_*` flags) in a
  command that names `check.json`, or names a verify report and mentions
  `commit:`. Read them with the Read or Grep tool, `jq` or
  `cat`.

### When a hook fails

Every rule but one fails open: if a hook hits an internal error it allows the
call and writes the error to `.yanf/cache/hook-errors.log`, so a bug can't
lock you out. The push checks fail closed. They run on every Bash command
whose text contains `git`, and an internal error there denies the call (and
logs the traceback), because a false allow could land unreviewed commits on a
protected branch. Commands without `git` are unaffected, and your own
terminal never is.

If a bug locks agents out of git, read `.yanf/cache/hook-errors.log`, then
roll back from your own terminal: revert the release's merge on main
(`git revert -m 1 <merge>`) and reinstall the previous yanf release, or
disable the yanf plugin in `/plugin` until then.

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

## Releasing

Releases are published by `.github/workflows/release.yml`; nobody tags by
hand. To release version `X.Y.Z`:

1. Bump the three version strings to `X.Y.Z`: `__version__` in
   `plugins/yanf/lib/yanf/__init__.py`, and `version` in
   `plugins/yanf/.claude-plugin/plugin.json` and
   `plugins/yanf-sdlc/.claude-plugin/plugin.json`.
2. Add a `## X.Y.Z` section to `CHANGELOG.md` (a suffix such as
   ` — 2026-12-03` is fine). Its body, up to the next `## ` heading, becomes
   the release notes.
3. Merge to `main`.
4. Check the Releases page for `vX.Y.Z`.

On every push to `main` (or a manual run from `main`), the workflow checks
that the three versions agree and the section exists and isn't empty
(`.github/scripts/release_info.py`). If tag `vX.Y.Z` and its release already
exist, it stops there, so merges without a bump publish nothing. Otherwise it
runs the same checks as `test.yml`, then creates the tag on the pushed commit
and the release. A failure at any step publishes nothing, except that a
release that fails after its tag was created gets created on a re-run. A tag
that already points at another commit fails the run, naming both commits; a
person decides what to do.
