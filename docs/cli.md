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
| `yanf new task <epic> "<title>" [--depends ..] [--conflicts ..] [--scope ..] [--impact L --likelihood L] [--serial] [--intake I-001]` | New task; risk tier computed from the matrix. `--intake` links a task in the maintenance epic to the bug it fixes and promotes the item ([below](#maintenance-tasks-yanf-new-task---intake)) |
| `yanf show <ref>` | Print an artifact (`--json`: meta and sections) |
| `yanf validate [ref...]` | Check artifacts against their contracts; detect dependency cycles |
| `yanf status` | Counts, epic progress, blocked tasks, inbox size |
| `yanf next [--stage S] [--limit N]` | What can run now, and which skill/role/script is bound to it; `base` is the branch to build on (stacking). A verified task whose `yanf forge open` failed and left a note gets no ship action; `next` is then `yanf inbox` ([below](#when-open-fails-openjson)) |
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
| `yanf tracker comment <ref> --body-file <path> [--key <key>]` | Post text on an epic's or task's issue; with `--key`, one comment per key, replaced on the next call. The text is checked for size and credentials before anything is sent. See [Comments](#comments-yanf-tracker-comment) |
| `yanf forge preflight` | Is the code host's CLI (`gh`/`glab`) logged in, is native stacking available, and is the base branch protected (`base_protection`, a report only)? See [Code hosts](#code-hosts-yanf-forge) |
| `yanf forge status <task>` | The task's pull request: `state`, `review_decision`, `ci`, `base` |
| `yanf forge open <task>` | Push a verified task's verified commit to its branch, open its pull request against its stack base with the `yanf packet` body (or record the one already open), save `pr`, move it to `in-pr`. With native stacking on GitHub it puts the branch into a `gh stack` and submits it |
| `yanf forge restack <task>` | After the task's pull request merged: move it to `done`, merge the new base into each dependent's branch (never a rebase), push them, retarget their pull requests. On GitHub, a dependent's branch that GitHub already rewrote is first set to `origin/<branch>` (`synced`), and a dependent whose pull request merged too is moved to `done`. The same with native stacking on GitHub; with native stacking on GitLab, `needs-person` |
| `yanf report digest [--since <when>] [--main]` | Project facts since a time, from the local files and the audit log: what needs a person, what moved, what is stale, new intake, epic progress. Nothing written, and no network call unless `--main` is given: then it also reads CI at the tip of the base branch from the code host (`main_health`). See [The digest](#the-digest-yanf-report-digest) |
| `yanf report post --body-file <path> [--date YYYY-MM-DD]` | Store a written digest, one per day: a comment on the pinned "YANF digest" issue (`github`) or `.yanf/reports/<date>.md` (`markdown`). The text is checked for size and credentials before anything is sent. Takes no `--since` or `--main`. See [Posting the digest](#posting-the-digest-yanf-report-post) |
| `yanf tune [--days N] [--min-reports N] [--candidates]` | List the project's Claude Code rules (`.claude/rules/**/*.md`) and flag stale ones (`paths-gone`, `quiet`). No network call, nothing written; exit 0 with or without flagged rows. See [Stale rules](#stale-rules-yanf-tune) |
| `yanf tune --task T-NNN` | List the rules whose `paths` match the task's files, for a reviewer's brief. Nothing written. See [A task's rules](#a-tasks-rules-yanf-tune---task) |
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
so a branch can't change the checks it's judged by.

When a task is done or discarded, its worktree is removed with a plain
`git worktree remove`, never a forced one. No branch or other ref is deleted.
The worktree is kept when:

- its path, or `.yanf/worktrees` itself, is a symlink;
- it isn't a worktree of this repository registered at that path (a plain
  directory, a separate clone), or it is on another branch or a detached HEAD;
- another worktree or repository is inside it, ignored directories included:
  a `.git` file or directory below the top, or a bare repository;
- it has uncommitted changes or untracked files, whatever
  `status.showUntrackedFiles` says, or git can't say whether it has;
- the command was run from inside it. Remove it from the project root with
  `git -c status.showUntrackedFiles=all worktree remove <path>`; without the
  `-c`, git deletes untracked files when `status.showUntrackedFiles` is `no`.

`yanf advance` says why in its side effects. `yanf forge restack` keeps the
worktree for the same reasons but doesn't print the reason. The task's status
changes either way. Ordinary ignored files, such as a build
directory, don't keep a worktree. If git itself refuses the removal (a locked
worktree, for example), the command fails with `git` after the status is saved.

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

## The digest (`yanf report digest`)

`yanf report digest [--since <when>] [--main] [--json]` computes the facts a
daily digest is written from. No model, no file written. Without `--main` it
reads the `.yanf/` files and `.yanf/log.jsonl` only and makes no network
call. With `--main` it also reads CI at the tip of the base branch from the
code host; see [The base branch's CI](#the-base-branchs-ci---main). It covers
the log as checked out, so events not yet committed are seen only in the
checkout that made them.

`--body-file` or `--date` with `digest` exits 2 (`usage`).

`--since <when>` is where the window starts: an ISO time
(`2026-01-31T09:00:00Z`, `2026-01-31T11:00:00+02:00`; without a zone it is
UTC) or `<N>d` / `<N>h` before now. The default is `1d`. Anything else exits
2 (`usage`). An event at exactly `since` is inside the window.

Data keys:

| Key | What it holds |
|---|---|
| `as_of` | When the digest was computed (ISO, UTC) |
| `since` | The start of the window (ISO, UTC) |
| `log_last_event_at` | The `ts` of the last readable log event, or `null` |
| `needs_you` | The items `yanf inbox --json` returns, unchanged |
| `moved` | Status changes in the window, oldest first, as `{ref, title, from, to, at}`; one row per move. From `advance` events, and from a PRD's `gate-approve` event (`from: in-review`, `to: approved`). A task's plan approval changes no status and is not listed. `title` is from the artifact's current file, `null` if the file is gone |
| `moved_summary` | One entry per artifact in `moved`, as `{ref, title, from, to, moves, last_at}`: `from` is the `from` of its first move in the window (may be `null`, as in `moved`), `to` the `to` of its last, `moves` how many rows it has in `moved`, `last_at` the `at` of its last move, `title` as in `moved`. Ordered by `last_at`, oldest first; artifacts whose last moves share a time keep the order of those rows in `moved`. Built from the rows of `moved` only. An artifact that left a status and came back has `from` equal to `to` |
| `unblocked` | Open tasks whose dependencies are all `done`, where at least one of them moved to `done` in the window, as `{ref, title, depends_on}` |
| `stale` | In-progress tasks not updated for `[pm] stale_days` days (default 3), as `{ref, title, age_days}` |
| `epics` | Each epic that was not already `done` before the window: `ref`, `status`, `done`, `total`, `percent` (an integer) and `done_since` (its tasks that moved to `done` in the window and still are). `total` counts every task of the epic except `discarded` and `archived` ones |
| `intake_new` | Intake items with status `new`, as `{ref, title, kind, age_days}` |
| `main_health` | CI at the tip of the base branch. `{"source": "not-requested"}` without `--main`; with it, see [The base branch's CI](#the-base-branchs-ci---main) |
| `warnings` | Empty, or one or both of the warnings below |

Without `--json` the same facts are printed under the headings `NEEDS YOU`,
`MOVED` (`moved_summary`, then unblocked tasks), `AT RISK (stale)`,
`NEW INTAKE` and `EPICS`. A section with nothing in it prints `none`. With
`--main` a sixth heading, `MAIN`, follows `EPICS`.

`MOVED` prints one line per artifact, from `moved_summary`, not one per
move (`<count>` is `1 move` or `<n> moves`):

| Case | Line |
|---|---|
| `from` differs from `to` | `<ref> <title>: <from> → <to>`, plus ` (<count>)` after more than one move |
| `from` equals `to` | `<ref> <title>: back to <to> (<count>)`, always with the count |
| `from` is `null` | `<ref> <title>: <to>`, plus ` (<count>)` after more than one move |

The single moves and their times are in `moved` (`--json`).

The log is read line by line. A line that isn't a JSON object is skipped, the
command still exits 0, and `warnings` holds
`skipped N unreadable line(s) in .yanf/log.jsonl` (printed as a `!` line in
the text output). With no log file, `moved`, `moved_summary` and `unblocked` are empty and
`log_last_event_at` is `null`.

### The base branch's CI (`--main`)

`--main` fills `main_health` from the code host named by `forge`, for the
base branch (`[git] base` in `yanf.toml`, else the detected one). It only
reads, and nothing gates on the answer. Without `--main` no host call is
made and `main_health` is `{"source": "not-requested"}`.

| `source` | Other keys | When |
|---|---|---|
| `not-requested` | none | `--main` wasn't given |
| `github` | `branch`, `sha`, `ci`, `checks`, `truncated` | `forge = "github"` and both reads worked |
| `unavailable` | `error` | the read failed; `error` is the failure's code |
| `not-implemented` | none | `forge = "gitlab"`; no host call is made |

With `source: "github"`:

| Key | Value |
|---|---|
| `branch` | the base branch that was read |
| `sha` | the commit at its tip (the full hash) |
| `ci` | `success`, `failure`, `pending` or `none` (no check run and no commit status), as `yanf forge status` reports CI. A cancelled check counts as failed; a skipped or neutral one as passed |
| `checks` | the failing checks, at most 20, each `{"name", "url"}`. `name` is cut at 200 characters, with control characters replaced by spaces; `url` is `null` unless it is a plain `http` or `https` URL. Both are text from the host: anyone who can write to the repository names a check |
| `truncated` | `true` when the host has more than 100 commit statuses or more than 100 check runs for the commit. `ci` is then `failure` if a failing one was among those read and `pending` otherwise, never `success` |

On GitHub it is two REST reads through `gh api`, each with `--jq` so only
the fields above leave `gh`: `repos/{owner}/{repo}/commits/<branch>/status`,
which names the commit, then `repos/{owner}/{repo}/commits/<sha>/check-runs`.
It never runs `gh auth status` and makes no GraphQL call.

A read that fails never fails the digest: the command still exits 0 with
`ok: true`, `main_health` is `{"source": "unavailable", "error": "<code>"}`,
and `warnings` gains `main_health unavailable: <code>`. The host's own
message isn't included. The codes: `host-error` (a call failed, or a reply
wasn't what was asked for), `auth`, `unreachable`, `rate-limited` (after
waiting 2, 4 and 8 seconds), `no-cli` (`gh` isn't installed), `bad-branch`
(the base branch isn't a usable branch name; no host call is made) and
`bad-config` (an unknown `forge`).

In the text output the `MAIN` section holds one of:

| `source` | Lines |
|---|---|
| `github` | `<branch> <ci> at <first 12 of sha>`, then one line per failing check: its name, and its URL when it has one |
| `unavailable` | `unavailable (<code>)`; the warning is also printed as a `!` line |
| `not-implemented` | `not implemented for GitLab` |

## Stale rules (`yanf tune`)

`yanf tune [--days N] [--min-reports N] [--candidates] [--json]` lists the
project's Claude Code rules and flags the ones that look stale. A rule is a
Markdown file under `.claude/rules/` (any depth); an optional `paths:`
frontmatter field, a list or a comma-separated string, scopes it to matching
files. Claude Code loads rules by itself; YANF only reports on them.

The command reads the rule files, the verify reports
(`.yanf/epics/*/updates/T-*/verify.md` and the archived `verify-<n>.md`), the
task files and git. It makes no network call and writes nothing, the audit
log included. It exits 0 whether or not a row is flagged.

| Option | Meaning |
|---|---|
| `--days N` | `quiet` needs the rule's last change to be at least `N` days old. Default 30 |
| `--min-reports N` | `quiet` needs at least `N` verify reports in the rule's area since that change. Default 5 |
| `--candidates` | Return only the flagged rows |

`N` is a non-negative whole number; anything else exits 2 (`usage`).

`data` is `{rows, warnings, days, min_reports}`. There is one row per rule,
sorted by `file`:

| Field | Value |
|---|---|
| `file` | The rule's path relative to the project root, e.g. `.claude/rules/docs-with-cli.md` |
| `paths` | Its patterns as written, or `null` when it has none (Claude Code then loads it in every session) |
| `changed_at` | The committer date (ISO, UTC) of the last commit that touched the file; `null` if it is uncommitted or this is not a git project |
| `age_days` | Whole days from `changed_at` to now; `null` with it |
| `reports_in_area` | Verify reports created after `changed_at` for tasks in the rule's area: the tracked files the task's `scope` lists include at least one tracked file the rule's `paths` match. A task with an empty scope is in every area; a task whose scope lists no tracked file is in none |
| `findings_in_area` | Finding lines, in reports created after `changed_at`, that name a tracked file the rule's `paths` match |
| `last_finding` | `created` of the newest report with such a line, or `null` |
| `flags` | A list, from `paths-gone` and `quiet` |
| `remove` | `git rm <file>` when `flags` is not empty, else `null` |

The three counts are `null` for a rule without `paths` and for a rule with no
`changed_at`.

**Flags.** Nothing records when a rule was loaded or whether it helped, so a
flag is a fact for a person to judge, not a verdict:

- `paths-gone`: this is a git project, the rule has `paths`, and they match no
  tracked file.
- `quiet`: `age_days` is at least `--days`, `reports_in_area` is at least
  `--min-reports`, and `findings_in_area` is 0. The area was reviewed several
  times since the rule last changed and no finding named a file in it. Whether
  the rule prevents the problem or is no longer needed is the person's call.
- A rule without `paths`, an uncommitted rule, and a rule with a pattern YANF
  couldn't hand to git in full (see the warnings below) are listed and never
  flagged.

`quiet` is a coarse signal. A finding counts when it names a file in the
rule's area, whatever the finding is about, so a finding about another matter
in the same files keeps a rule unflagged. And a rule that works leaves no
finding: `quiet` can't tell that rule from one nobody needs.

**Removing a rule.** `yanf tune` removes nothing. A rule is removed by a pull
request that deletes it (`remove` gives the command for the branch), reviewed
and merged like any other change, the same way it was added.

**Finding lines** are the lines starting `- ` under a report's `## Findings`
heading, up to the next `## ` heading. A line names a file when one of its
whitespace-separated tokens, after surrounding backticks, quotes and brackets,
trailing punctuation and a trailing `:<line>` or `:<line>-<line>` are removed,
holds a `/` or a `.` and equals a tracked file exactly. In
`- [low] docs/design.md:465 and plugins/yanf/lib/yanf/hostcli.py:89 — …` the
tokens `docs/design.md` and `plugins/yanf/lib/yanf/hostcli.py` are tested. A
file deleted since doesn't count.

**How patterns are matched.** Git does the matching. Each `paths` pattern is
written as a git `:(glob)` pathspec and passed to `git ls-files`, so git's
pathspec rules (`gitglossary`, "glob" magic) are the semantics, and only
tracked files match. A task's `scope` globs are passed the same way, as
written. The translation of a rule's pattern:

| Pattern | Pathspecs |
|---|---|
| `*.md` (no `/`: any depth) | `:(glob)**/*.md` |
| `src/**` (no `/` besides the trailing `/**`: a `src` directory at any depth) | `:(glob)**/src/**` |
| `src/auth/**`, `src/*.py` (another `/`: from the root) | `:(glob)src/auth/**`, `:(glob)src/*.py` |
| `/*.md`, `/src/**` (leading `/`: the root, removed) | `:(glob)*.md`, `:(glob)src/**` |
| `src/*.{ts,tsx}` (one level of brace groups) | `:(glob)src/*.ts`, `:(glob)src/*.tsx` |
| `src/{a,{b,c}}.ts` (a nested brace group) | none; warning `unsupported-pattern` |

A rule gets at most 1,000 pathspecs; those past that are dropped with a
warning (`too-many-pathspecs`). A `{` that is never closed and a group
without a comma are passed to git as written.

Git's matcher stands in for Claude Code's, which YANF can't call. The
translation follows what a probe of Claude Code 2.1.340 observed
([rules-loading.md](rules-loading.md)): `src/**` matched `pkg/src/b.py` as
well as `src/a.py`, and `src/*.py` matched only at the root. A leading `/`
and a pattern like `src/auth/**` were not probed; reading them as anchored
is inferred. They may differ on
`[...]` classes, on dotfiles, on nested brace groups and on brace ranges
(`{1..3}`), so check a flag on a rule that uses those before acting on it.

**Warnings** go in `data.warnings` (a `!` line each in the text output); none
changes the exit code:

- a rule whose frontmatter YANF's reader can't parse, or whose `paths` is
  neither a list of strings nor a string: listed with `paths: null`, never
  flagged;
- a symlink under `.claude/rules/`, or the directory itself being one:
  skipped;
- `unsupported-pattern`, `too-many-pathspecs`, or a pattern git refuses: the
  rule is listed and not flagged, because its area isn't fully known;
- a task whose `scope` git refuses: its reports count in no area;
- verify reports that can't be parsed, lack a `task` or `created`, or belong
  to a task that no longer exists: skipped, with one warning giving the count;
- not a git project: every `changed_at` is `null` and nothing is flagged.

Without `--json` the rows are printed as one table, flagged rows first, with
`remove: git rm <file>` under each flagged row. With no rule file it prints
`No rules in .claude/rules/.`

## A task's rules (`yanf tune --task`)

`yanf tune --task T-NNN [--json]` lists the rules whose `paths` match the
task's files. It exists because Claude Code loads a path rule only when an
agent reads or edits a matching file: a reviewer that reads a change through
`git diff` and `git show` gets none ([rules-loading.md](rules-loading.md)).
The verify skill puts this list in each reviewer's brief. A build agent edits
the files, so its rules load without it.

It reads the rule files, the task file and git, and writes nothing. Git does
the matching, with the pathspecs described under
[Stale rules](#stale-rules-yanf-tune):

1. The task's files are the tracked files its `scope` globs list, plus the
   files its branch changed against the base branch (committed changes) when
   its worktree exists. Both are listed in the worktree when it exists, so a
   file the branch added counts; otherwise in the project root.
2. A rule is listed when its `paths` match at least one of those files that
   is tracked there.
3. Every rule with `paths` is listed when the task's scope is empty, when
   step 1 gives no file (a task that only creates files and has committed
   none), when this is not a git project, or when git can't list the task's
   files. A rule with a pattern YANF couldn't hand to git in full, or that
   git refuses, is listed too. The last three cases add a warning.

Rules without `paths` are left out: Claude Code loads them in every session.
The rule files are read from the project root, not from the worktree, so a
rule the task's branch adds is not listed. A file the branch deleted matches
no rule.

`data` is `{task, rules, warnings}`; each entry of `rules` is `{file, paths}`,
sorted by `file`. Without `--json`:

```
Project rules for T-098 (read each one before you start):
- .claude/rules/docs-with-cli.md (paths: plugins/yanf/lib/yanf/cli.py, docs/cli.md)
```

and nothing when no rule applies. A ref that is not a task exits 1
(`bad-type`). `--task` with `--days`, `--min-reports` or `--candidates` exits
2 (`usage`).

## Trackers

`tracker` in `yanf.toml` picks where issues live. The `.yanf/` files stay the
source of truth: `yanf tracker sync` only writes to the tracker, and nothing a
person changes there comes back.

| `tracker` | What it does |
|---|---|
| `markdown` (default) | The `.yanf/` files are the record. `sync` changes nothing; `record` refuses (`no-tracker`); `comment` appends to the artifact's `updates/<ref>/log.md` |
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
    what it made and a rerun doesn't duplicate it. Done, discarded and
    archived artifacts without an issue get none: creating an issue for
    finished work only to close it at once would send a notification per
    item when a project with history switches to `github`. So a done epic
    whose tasks are all done gets no issues at all, an open task under a
    done epic without an issue gets an issue but no parent link, and an
    epic's sub-issue progress counts only the tasks that have issues. An
    artifact that has an issue is still closed when it becomes done, and
    `yanf next` offers no sync for done work;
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

### Comments (`yanf tracker comment`)

`yanf tracker comment <ref> --body-file <path> [--key <key>]` posts text a
person or agent wrote on the issue of an epic or task.

- `<ref>` is an epic or task (`epic/name`, `T-001`); anything else exits 1
  with `bad-type`.
- `--body-file <path>` is the text, as UTF-8; `--body-file -` reads standard
  input. The text is trimmed. An empty body exits 2 (`usage`).
- `<path>` must be a regular file in the temp directory and outside the
  project, on every tracker. With symlinks followed, it has to lie inside the
  system temp directory (Python's `tempfile.gettempdir()`, which reads
  `TMPDIR`) or `/tmp`, and not inside the project root or the directory the
  command runs from (a task worktree), even when the project itself is in the
  temp directory. Anything else (`.env`, `~/.ssh/id_ed25519`, `/etc/hosts`, a
  link in the temp directory that points to one of them) exits 2 (`usage`).
  The location is checked before the file is opened. The file is then opened
  by its resolved path without following a link, and a path that is missing
  or isn't a regular file (a directory, a FIFO) exits 2 (`usage`) as well. The
  message never shows the path.
- A body larger than 1 MiB (1,048,576 bytes) exits 2 (`usage`): a file over
  that size is refused without being read, and standard input is read no
  further than one byte past it. The body check's own, smaller limits (below)
  apply to the text afterwards.
- Limits of the path rule. It stops a mistaken or instructed path; it does
  not stop a process that can already copy files:
  - `TMPDIR` is read as set: pointing it at a directory that holds private
    files defeats the rule.
  - A hard link in the temp directory to a file elsewhere on the same volume
    is a regular file in the temp directory, and is read.
  - Only the last part of the resolved path is opened without following a
    link: a parent directory swapped for a link between the check and the
    open is followed.
- `--key <key>` keeps one comment per key. `<key>` matches
  `[A-Za-z0-9._-]{1,64}`; anything else exits 2 (`usage`) and nothing is sent.
  Without `--key` every call adds a comment.

What each tracker does:

- **`github`**: without `--key`, one call,
  `gh api repos/<owner>/<repo>/issues/<n>/comments --method POST -f body=<text>`,
  where `<n>` is the artifact's `tracker_ref`. With `--key`, the comment's
  first line is the hidden marker `<!-- yanf-note:<key> -->`. The command
  first reads the account `gh` is authenticated as (`gh api user`, with
  `--hostname <host>` off github.com; one call, and only with `--key`), then
  the issue's comments (100 to a page). A comment is the account's own when
  its author's `user.id` is that account's id; the login isn't compared, so a
  renamed account still finds its comments. If one of the account's own
  comments has the marker as its first line, that comment is edited and none
  is added. The first such comment is used when there are several. If a read
  fails, nothing is written, so running it again can't leave two.

  **A comment by anyone else that carries the marker is ignored**: never
  edited, and never a reason to fail. When there are any, `warnings` gains
  `ignored <n> comment(s) by other accounts carrying this marker`: the count
  only, never their text or authors. The comment list is parsed as `gh`
  printed it, unredacted, so nothing in another person's comment can stop the
  post; nothing from it is shown or logged.

  If the account can't be read, nothing is posted: `auth`, `unreachable` or
  `rate-limited` as usual, and `gh-failed` for any other failure or a reply
  without an id. A GitHub App installation token (such as Actions'
  `GITHUB_TOKEN`) can't read `/user` and isn't supported.
- **`markdown`**: appends the text to the artifact's `updates/<ref>/log.md`
  (`updates/epic-<name>/log.md` for an epic), under a heading with the time
  and who ran it. `--key` is accepted and ignored: the log keeps every entry.

**The body check.** A comment on a public repository is public, notifies
watchers and can't be unsent, so the text is checked before the tracker is
asked to do anything, on every tracker:

- Over 60,000 characters, or over 120,000 bytes as UTF-8, exits 1 with
  `body-too-long`.
- Any of these exits 1 with `secret-in-body` (the patterns are in
  `hostcli.py`; they are named in words here, since an example would be
  refused in a body copied from this page):
  - a GitHub or GitLab token: one of the host token prefixes
    (`TOKEN_PREFIXES`) followed by 8 or more token characters;
  - another service's key: an Anthropic API key; an OpenAI API key,
    project keys included (32 or more characters after the prefix, with a
    digit among them); an AWS access key id, long-term or temporary (the
    four-letter prefix and 16 capitals or digits); a Slack token (bot,
    user, app, refresh or session); a Google API key;
  - a private key: the BEGIN line of a PEM private key with any label (RSA,
    EC, OPENSSH, ENCRYPTED or none), or of a PGP private key block;
  - a URL carrying a user or password before the host, in any scheme (an
    `ssh` URL with a `git` user is one);
  - a credential query parameter: `access_token`, `private_token`,
    `oauth_token`, `token` or `password` with any value, or `api_key`,
    `apikey`, `secret` or `client_secret` with a value of 8 or more
    characters. Names are matched without regard to case, after `?` or `&`.

  The message names the line numbers, counted from the top of the file, and
  never the text (a private key's line is its BEGIN line). Nothing is sent:
  rewrite those lines and run it again. A placeholder in one of these
  formats is refused like a real value. The scp form of a remote
  (`git@host:owner/repo`) is fine, and so are words that only resemble a
  key (`task-sk-01`, `?secretary=1`).
- An authorization-header value (`Authorization: Bearer …`) and a bare
  `user:secret@host` also match ordinary prose, such as
  `reviewer:principal-reviewer@yanf-sdlc`, so they don't refuse. The body is
  sent with each match replaced by `[redacted]`, and the result's `warnings`
  names the lines (`line 2: redacted a credential-shaped value`; printed as
  `!` lines in the text output). The tracker's own warnings (the ignored
  comments above) follow them.

`data` is `{ref, tracker, tracker_ref, action, url, warnings}`. `action` is
`created`, `updated` (a keyed comment was replaced) or `appended`
(`markdown`). `url` is the comment's address on GitHub, `null` if `gh`'s
reply didn't carry one; `markdown` has no `url` and its `tracker_ref` is
`null`. The command logs `tracker-comment` with the ref, tracker, action and
key, never the body.

| Code (exit 1) | Meaning |
|---|---|
| `not-synced` | the artifact has no `tracker_ref` (`github`); run `yanf tracker sync` first. No call is made |
| `not-found` | GitHub answered 404 for the issue (deleted or transferred); the message has its number, and no issue is created in its place |
| `too-many-comments` | the issue has more than 500 comments, the most the marker lookup reads; nothing is added |
| `secret-in-body` | the body holds a credential; see the body check |
| `body-too-long` | the body is over the size limit |
| `bad-type` | `<ref>` isn't an epic or task |
| `bad-key` | the artifact's `tracker_ref` isn't an issue number |
| `gh-failed` | a `gh` call failed (a read that failed adds nothing; a failed edit doesn't add a comment instead). With `--key`, also: the account `gh` uses can't be read (`gh api user` failed, as it does with a 403 for an installation token, or its reply has no integer `id`); nothing was posted |
| `auth`, `unreachable`, `rate-limited` | as for `sync` |

Exit 2: `usage` (no ref, no `--body-file`, a bad `--key`, an empty or
unreadable body, a body over 1 MiB, a `--body-file` path that isn't a regular file in the temp
directory outside the project; checked before the file is opened, and the
path isn't shown), `no-cli`, `not-implemented` (`tracker = "jira"`).

### Posting the digest (`yanf report post`)

`yanf report post --body-file <path> [--date YYYY-MM-DD]` stores a digest a
person or agent wrote, one per day. Posting again for the same date replaces
that day's digest. `--since` or `--main` with `post` exits 2 (`usage`):
they belong to `yanf report digest`.

- `--body-file <path>` is the text, as UTF-8; `--body-file -` reads standard
  input. The text is trimmed. An empty body exits 2 (`usage`).
- `<path>` follows [the same rule as for comments](#comments-yanf-tracker-comment),
  on every tracker: a regular file whose resolved path is inside the temp
  directory or `/tmp` and outside the project root and the directory the
  command runs from. Anything else exits 2 (`usage`); the location is checked
  before the file is opened, and the message never shows the path. The 1 MiB
  size limit and the limits of the path rule listed there apply here too.
- `--date` is the day the digest is for; the default is today's local date.
  Anything that isn't a real day written `YYYY-MM-DD` (`2026-13-40`,
  `2026-1-5`) exits 2 (`usage`) and nothing is sent.
- The text passes [the body check](#comments-yanf-tracker-comment) before the
  tracker is asked to do anything: `body-too-long`, `secret-in-body`, or sent
  with the looser matches redacted and named in `warnings`. `secret-in-body`
  refuses the same formats as for a comment: a GitHub or GitLab token; an
  Anthropic or OpenAI API key, an AWS access key id, a Slack token or a
  Google API key; the BEGIN line of a PEM private key or a PGP private key
  block; a URL carrying a user or password; and a credential query
  parameter (`access_token`, `private_token`, `oauth_token`, `token`,
  `password`; `api_key`, `apikey`, `secret`, `client_secret` with 8 or more
  value characters).

What each tracker does:

- **`github`**: first reads the account `gh` is authenticated as
  (`gh api user`, with `--hostname <host>` off github.com; one call per
  post). If that fails, nothing is posted and no issue, label or pin is
  created. Then it reads the open issues labelled `yanf-digest`
  (`gh issue list --label yanf-digest --state open`).
  - With one, the digest goes there.
  - With none, it creates the `yanf-digest` label if it is missing, creates
    an issue titled "YANF digest" with that label, and pins it
    (`gh issue pin`). A closed digest issue is never reused. The result has
    `issue_created: true`.
  - **A pin that fails is a warning, not an error** (GitHub pins at most
    three issues per repository): the command still exits 0, the digest is
    posted, and `warnings` says to pin the issue by hand.
  - With several open, it uses the lowest number and `warnings` names the
    others.

  The digest is a comment whose first line is the hidden marker
  `<!-- yanf-digest:<date> -->`. If a comment on the issue written by that
  account (its author's `user.id` is the account's id) already has the
  marker as its first line, that comment is edited; otherwise one is added.
  The lookup is the one `tracker comment --key` uses (at most 500 comments;
  a failed read writes nothing; a comment by anyone else carrying the marker
  is never edited and never stops the post, and `warnings` gains
  `ignored <n> comment(s) by other accounts carrying this marker`). The
  digest issue carries no `yanf-ref`
  label, so `yanf tracker sync` never reads or changes it.
- **`markdown`**: writes `.yanf/reports/<date>.md` (creating the directory),
  replacing that date's file. **It does not commit**: the file is left for a
  person to commit.

`data`:

| Key | What it holds |
|---|---|
| `tracker` | `github` or `markdown` |
| `date` | The digest's date |
| `action` | `created`, or `updated` when that date already had a digest |
| `issue`, `url` | `github`: the digest issue's number and the comment's address (`null` if `gh`'s reply didn't carry one) |
| `issue_created` | `github`: `true` when this run created the digest issue |
| `path` | `markdown`: the file, relative to the project |
| `warnings` | Redacted lines, a failed pin, several open digest issues, the count of ignored marker comments by other accounts |

The command logs `report-post` with the tracker, date, action and the issue
or path, never the body.

| Code (exit 1) | Meaning |
|---|---|
| `secret-in-body` | the body holds a credential; nothing was sent |
| `body-too-long` | the body is over 60,000 characters or 120,000 bytes |
| `too-many-comments` | the digest issue has more than 500 comments; nothing is added |
| `not-found` | GitHub answered 404 for the digest issue's comments; no issue is created in its place |
| `gh-failed` | a `gh` call failed. After a failed label or issue create nothing was posted; an issue that was created is found by its label on the next run. Also: the account `gh` uses can't be read (`gh api user` failed, as it does with a 403 for a GitHub App installation token such as Actions' `GITHUB_TOKEN`, which isn't supported, or its reply has no integer `id`); nothing was posted or created |
| `auth`, `unreachable`, `rate-limited`, `no-remote` | as for `sync`; no local file changes |

Exit 2: `usage` (no `--body-file`, an empty or unreadable body, a body over
1 MiB, a `--body-file` path that isn't a regular file in the temp directory outside
the project; checked before the file is opened, and the path isn't shown; a
bad `--date`, `--since`), `no-cli`, `not-implemented` (`tracker = "jira"`).

## Code hosts (`yanf forge`)

`forge = "github"` (the default) or `"gitlab"` in `yanf.toml`, independent of
`tracker`. `yanf forge` runs `gh` or `glab`, which must be installed (`no-cli`,
exit 2) and logged in. Every `forge` command checks the host again; nothing
about it is cached. There is no merge command: merging is for people.

**`preflight`** reports `authenticated` and `stacking`: `native` or
`chained`, with `stacking_reason`, and the host's native stack commands with
whether each rewrites branches and whether it pushes. GitHub stacks natively when `gh stack --help`
succeeds and no third-party `gh` extension provides `stack` (GitHub's own
`github/gh-stack` or `cli/gh-stack` count). GitLab stacks natively when
`glab stack --help` succeeds. A failed check is `ok: false` with `auth`,
`unreachable` or `rate-limited`.

`preflight` also reports `base_protection`: whether the host protects the
base branch (`[git] base`, else `origin`'s default branch, else `main` or
`master`), which is the
control that keeps unreviewed commits off it (design §8). It is a report
only: no command refuses on it, and it never changes `ok` or the exit code.
Only the `preflight` command asks for it; `status`, `open` and `restack`
don't.

| Key | Value |
|---|---|
| `branch` | the base branch that was asked about |
| `pull_request_required` | `true` when a rule of type `pull_request` applies to the branch |
| `force_push_blocked` | `true` for a `non_fast_forward` rule |
| `deletion_blocked` | `true` for a `deletion` rule |
| `source` | `rulesets`, `not-implemented` or `not-checked` |

Each flag is `true`, `false` or `null` (unknown). On GitHub, `source` is
`rulesets`: one read, `gh api repos/{owner}/{repo}/rules/branches/<base>`,
the rules every ruleset applies to the branch. A rule type that is listed
is `true`, one that isn't is `false`, and other types are ignored; a branch
with no rules has three `false`. If that call fails (not found, the host
unreachable, rate limited after the usual retries, output that isn't a list
of rules), the three flags are `null`, `source` stays `rulesets`, and the
human output says `couldn't be checked` with the error code. When
authentication fails, the rules aren't asked for: three `null`, `source:
"not-checked"`. On GitLab it isn't implemented: three `null`, `source:
"not-implemented"`, no host call.

The human output adds one line for base protection, and a second line
starting `warning:` when `pull_request_required` is `false` (never for
`null`). Classic branch protection isn't read, because reading it needs
admin rights on the repository. A repository protected only that way, with
no ruleset, reports three `false` and gets the warning although it is
protected.

**`status <task>`** reads the task's `pr` (`no-pr` without one): `state`
(`open`, `merged`, `closed`), `review_decision` (`approved`,
`changes_requested`, `review_required` or `null`), `ci` (`pending`,
`success`, `failure`, or `none` with no checks; check runs and commit
statuses on GitHub, the head pipeline on GitLab), `base` and `head`. It only
reads.

**`open <task>`**, in this order, stopping at the first refusal:

1. A PASS verify report, or `not-verified`, before any host call. A task
   already `in-pr` with `pr` returns it after preflight (`note`: "already
   open"), with no push and no write to the host.
2. The task is `in-verify` (`bad-state`); its branch is one YANF may push
   (`unsafe-push`); its worktree is clean (`dirty`).
3. The `in-pr` precondition: the checks on the branch's actual diff
   (`risk-raised`, `gated`), then the verified commit V at the local tip and
   on origin (`not-verified`, `no-branch`, `git`, `auth`, `unreachable`,
   `rate-limited`; see [Verify is bound to a commit](#verify-is-bound-to-a-commit)).
   A stale local tip is refused before any host call.
4. Preflight, then a lookup of a pull request already open from this
   repository for the branch. One is recorded instead of opening another
   (with native stacking on GitHub, see "A native rerun" below); a closed or
   merged one is `needs-person`.
5. With native stacking whose submit rewrites branches (always on GitLab:
   `glab stack sync` force-pushes): `needs-person`, before any push. With
   native stacking on GitHub, every `in-pr` task below it in the stack is
   checked before anything is pushed
   ([below](#what-yanf-forge-pushes)). No `gh stack` command has run yet.
6. Push V to the task's branch ([below](#what-yanf-forge-pushes)).
7. Chained: open the pull request with `gh pr create` (`glab mr create`)
   against the stack base (`base`, the branch of an `in-pr` prerequisite,
   else the base branch), titled `T-NNN: <title>`, with the `yanf packet`
   body. A body over 65,536 characters is cut at a line with a note to see
   `yanf packet T-NNN` (`truncated: true`). Native (GitHub): the steps in
   [Native open on GitHub](#native-open-on-github).
8. Save `pr`, then move the task to `in-pr`. `next` is `yanf commit`. If the
   branch moved during the run, that move refuses `not-verified`: only V was
   pushed, and the task stays `in-verify` with `pr` saved.

`data` is `{task, pr, created, reused, base, stacking, status, truncated,
note, side_effects}`. `note` is always present: `null`, or one sentence (the
pull request was already open, an existing pull request targets another base,
or why a native open fell back to a chained pull request).

A failure after the push leaves the task `in-verify`; rerunning is safe (it
pushes the same V, a no-op, and an open pull request is found and recorded).

#### Native open on GitHub

With `stacking: native` on GitHub and no pull request yet for the branch,
step 7 is the following, in order. Every `gh stack` command runs in a task's
worktree checked out on that task's branch, never in the control checkout
(there, `init` and `add` would switch the checked-out branch). "Push
directory" below is the task's worktree, or the control checkout when the
worktree is gone; no `gh stack` command runs there.

| # | What runs | Where | Result |
|---|---|---|---|
| a | The commits of the `in-pr` tasks below, checked at step 5, go through the guarded push | push directory | a refused push: `needs-person`; no `gh stack` command runs |
| b | `git ls-remote --heads --tags` for every remote, kept for step h | push directory | failure: `host-error` |
| c | The task's worktree must exist on the task's branch; a missing one is recreated on the existing branch | control checkout | can't be had (on another branch, detached, directory or `.git` file gone, the path is the control checkout): `needs-person` |
| d | `gh stack view --json` | task's worktree | exit 0: go to f. Exit 2 (the branch is in no stack): e. Any other exit, or output that isn't a stack: `host-error` |
| e | `gh stack init --base <base branch> <chain>` or `gh stack add <branch>` (below) | task's worktree (`init`); the nearest ancestor's worktree (`add`) | exit 8 (stack file locked): `host-error`. Any other non-zero exit: `needs-person`. Then `gh stack view --json` again; still exit 2: `needs-person` |
| f | Check the stack the view shows (below) | none | not the task's chain: `needs-person`; submit doesn't run |
| g | `gh stack submit --auto --open` | task's worktree | read at i, after h |
| h | `git ls-remote` again, compared with b; also after any failure in c to g | push directory | any head or tag created, moved or deleted on any remote: `needs-person` naming the refs, whatever else failed |
| i | Submit's exit code | none | 0: origin's branch must still be at V (`needs-person`) and the branch's pull request must exist (`host-error` if none, `needs-person` if it isn't open). 9: the chained fallback (below). Any other: `host-error` with the code and gh's message; no pull request is created or edited |
| j | `gh pr view` of the pull request of every `in-pr` task below and of the task's own (below) | push directory | a base other than the one expected, or a pull request missing: `needs-person` |
| k | `gh pr edit --title --body-file` on the task's own pull request | push directory | a failure keeps its code; `pr` isn't saved |

- **e, `init` or `add`.** The chain is the branches of the task's `in-pr`
  ancestors, bottom first, then the task's branch; the stack's base is the
  project's base branch. No ancestor, or `gh stack view --json` exits 2 in
  every ancestor's worktree: `gh stack init --base <base> <chain>` in the
  task's worktree. The nearest ancestor is the top of a stack that passes
  check f for it: `gh stack add <branch>` in that ancestor's worktree.
  Anything else (the nearest ancestor is in a stack that isn't its chain, or
  a lower ancestor is stacked and the nearest isn't): `needs-person`. Around
  each `init` or `add`, YANF reads every local branch's sha and every
  worktree's checked-out branch before and after; any difference is
  `needs-person` naming it (a commit made meanwhile in another task's
  worktree trips this too). `init` and `add` write gh's local stack record.
  YANF doesn't roll that record back when it refuses afterwards: the rerun
  reads it at d and goes to f.
- **f, the stack check.** The view's `trunk` is the base branch, the task's
  branch is the last of `branches`, and the branches under it that aren't
  merged (`isMerged` is `true` only) are exactly the chain's ancestors, in
  order. Otherwise `needs-person` naming the stack found and the chain
  expected, and any `done` task's branch the record still lists as unmerged.
- **g, submit.** `gh stack submit` pushes every branch of the stack with
  `--force-with-lease` and opens the stack's pull requests.
  `--auto` skips the editor and uses generated titles; with it, new pull
  requests are drafts unless `--open` is passed. `--open` marks new and
  existing pull requests in the stack ready for review, including an
  ancestor's that a person had set to draft.
- **i, exit 9** (stacked pull requests aren't enabled on the repository).
  Not an error. Origin's branch must still be at V, as after exit 0. If the
  branch has no pull request, YANF opens one with
  `gh pr create` on the stack base, with the title and packet body, as
  chained stacking does; if submit had opened one, it is kept. `data.note`
  says which and why.
- **j, the base check.** `gh stack submit` sets pull request bases from the
  local stack record, which can be stale (after a restack it may still list
  a merged branch), and a retarget moves no ref, so h can't see it. So YANF
  reads the base of the pull request of each `in-pr` ancestor (its `pr`; with
  none recorded, the one found for its branch) and of the task's own. Each
  must target its task's stack base. A wrong base, an ancestor's `pr` that
  isn't a pull request URL, or an ancestor with no pull request at all, is
  `needs-person`; nothing is edited or recorded. After exit 9, an ancestor
  with no pull request is left alone (submit opened none).
- **k, title and body.** Submit generates titles, so YANF sets the task's
  own pull request to `T-NNN: <title>` and the packet body. No other pull
  request is edited. Skipped when `gh pr create` at i just set them.

**A native rerun.** When stacking is native on GitHub, the task is
`in-verify` and step 4 found an open pull request for its branch, steps a to
i are skipped: no `gh stack` command runs and nothing is submitted. j and k
run, then step 8. That is how a failed base check or a failed edit is
retried. It also means a native open overwrites the title and body of any
open pull request on the task's branch, one a person opened by hand
included. Chained stacking and GitLab record an existing pull request
without j or k.

What a person does for each failure:

| Code | From | A person |
|---|---|---|
| `needs-person` | a, or step 5 | brings the named ancestor's branch in line with origin (its local tip must be its verified commit or origin's tip) |
| `needs-person` | c | frees the branch or repairs the worktree the message names |
| `needs-person` | e, f | reads the local stack record (`gh stack view`) and corrects it with `gh stack` in their own terminal, or puts back a branch or worktree that `init`/`add` moved |
| `needs-person` | h, i | checks the named remote refs: something other than YANF's push changed them |
| `needs-person` | j | retargets the named pull request to the base the message gives, or opens or records the ancestor's pull request, or corrects its `pr` |
| `host-error` | d, e (exit 8), i | reads gh's message; reruns `yanf forge open T-NNN` once the cause is gone |

Every rerun is safe: V is already on origin, nothing new is pushed, and the
run starts again at d (or, with the pull request open, at j).

Known case: if submit exits 9, the run then fails after the chained pull
request was opened, and an `in-pr` ancestor has no pull request, every rerun
is a native rerun and stops at j with `needs-person` until a person opens
that ancestor's pull request or records it in the ancestor's `pr`.

What isn't proven: gh-stack's exit codes (2, 8, 9) and the `view --json`
fields were observed with gh-stack v0.3.0 in throwaway repositories with a
local remote, and the tests use a fake `gh`. `gh stack submit` has not yet
been run against GitHub through this code.

#### When `open` fails: `open.json`

A failed `open` with `needs-person`, `host-error`, `push-rejected`,
`push-failed` or `unsafe-push` writes
`.yanf/epics/<epic>/updates/T-NNN/open.json`:
`{code, message, at, branch, commit}`, the message with credentials
redacted and `commit` the verified commit the open was for. Any other code
(for example `auth`, `unreachable`, `rate-limited`, `not-verified`,
`bad-state`, `dirty`, `risk-raised`, `gated`) writes none: a rerun may
succeed, or the message already says how to clear it.

While the note is current:

- `yanf inbox` shows an `open-failed` item for the task (sorted with
  `restack-conflict`), with the code, the message and the action: fix what
  the message names, then rerun `yanf forge open T-NNN`. An unreadable note
  still shows, saying so.
- `yanf next` offers no ship action for the task. It lists the held tasks
  and its `next` is `yanf inbox`.

A successful `yanf forge open` (opened, recorded or already open) deletes the
note. The note also stops counting, without being deleted, when the task is
`done` or `discarded`, its epic is archived, or the task's PASS report now
names another commit (it was verified again).


**`restack <task>`**, for the task whose pull request merged:

1. Refuses on local state before any host call: no `pr` (`no-pr`), not
   `in-pr` or `done` (`not-in-pr`), or a dependent's worktree that is dirty
   (`dirty`; untracked files count) or on another branch
   (`worktree-mismatch`). It then records the sha of
   `refs/remotes/origin/<branch>` for every dependent, before anything
   fetches (step 5 uses it).
2. Preflight. The host's native restack command (`gh stack sync`,
   `glab stack sync`) rewrites branches and is never run. On GitHub with
   native stacking, restack runs the chained restack below, exactly as
   without it, and no `gh stack` command; gh's local stack record is not
   updated. On GitLab with native stacking it runs nothing: `needs-person`
   with `glab stack sync` for a person to run. `data.stacking` says which
   was detected.
3. Reads the merge from the host: not merged is `not-merged`, and nothing is
   pushed. The new base is the branch it merged into; anything but the base
   branch or a prerequisite's branch is `needs-person`.
4. Moves the task to `done` (once).
5. For each dependent (`in-pr`, with a `pr`), nearest first, reads its pull
   request from the host:
   - **Merged too** (the whole stack merged in one step): it gets the test
     of step 3 (its own pull request, merged into the base branch or a
     prerequisite's branch) and is moved to `done`; its row is `done`.
     Nothing is fetched, merged, pushed or retargeted for it. The tasks
     stacked on it are restacked onto the same new base as it was; their
     pull requests may be based on that new base, on its branch or on the
     parent's branch. Merged anywhere else: `needs-person`.
   - **Closed without merging:** `needs-person`.
   - **Open:** checks it is from its own branch in this repository and
     based where expected, then fetches.
     1. *Sync (GitHub only, whatever stacking was detected).* When all of
        these hold, the branch and worktree are set to `origin/<branch>`
        (`git reset --hard`): the local branch and `origin/<branch>` have
        diverged; the local tip is the sha recorded in step 1 or the
        `commit` of the task's PASS verify report (so every local commit
        was on origin); and the worktree is clean, untracked files
        included. The result is checked; if it didn't land, the branch is
        put back and the row is `needs-person` naming the worktree. The
        steps below then run from origin's commit. No `gh stack` command
        is run.
     2. Fast-forwards a branch behind its remote. A branch that has
        diverged and wasn't synced is `needs-person`; the message names
        three shas: the local tip, what `origin/<branch>` was before this
        run's fetch, and what it is now.
     3. Merges `origin/<new base>` into it with `git merge` (never a
        rebase) if the branch lacks it.
     4. Pushes it (unforced) if its tip differs from origin's.
     5. Retargets the pull request if its base isn't the new base.

     Tasks stacked on a dependent then merge that dependent's branch.

Each row of `data.children` has `task`, `branch`, `pr`, `onto`, `merged`,
`pushed`, `retargeted` and a `status`:

| `status` | Meaning |
|---|---|
| `restacked` | the branch was pushed or the pull request retargeted |
| `synced` | the branch was set to `origin/<branch>` and nothing was pushed or retargeted: the host had already done both |
| `up-to-date` | nothing to do (a rerun reports a synced branch this way) |
| `done` | the dependent's pull request had merged too; it was moved to `done` |
| `conflict` | merging the new base conflicted (the row has `files`) |
| `needs-person`, `failed` | refused or failed; the row has `why` |
| `skipped` | stacked on a branch that wasn't restacked |

A synced row also has `synced: true`, `synced_from` (the old local sha) and
`synced_to` (origin's sha); other rows don't have these fields. A synced
branch that was then pushed or retargeted is `restacked` with `synced: true`.
Exit codes are as before: 0 when every row is `restacked`, `synced`,
`up-to-date` or `done`; 1 otherwise.

On GitHub with native stacking, GitHub restacks the stack itself when a pull
request merges: it rewrites each remaining branch onto the new base and
retargets its pull request, so restack usually finds the sync case and
reports `synced`. GitHub's restack is asynchronous. If `yanf forge restack`
runs before it lands, the dependent hasn't diverged and steps 2 to 5 run as
for chained stacking (merge, unforced push, retarget). Whether that can
happen in practice, and what GitHub then does to the branch, is not known.

On a conflict, restack aborts the merge, pushes nothing for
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
  task's own branch included.
- **`gh stack submit --auto --open`** is the one push YANF doesn't make
  itself. It pushes every branch of the stack with `--force-with-lease`,
  from inside `gh`, where neither the guard nor Claude Code's hooks see it.
  YANF runs it only after sending the same commits (V, and each ancestor's)
  through the guarded push, so submit's push has nothing to change, and it
  compares the heads and tags of every remote before and after. A ref that
  moved is `needs-person`; YANF detects that, it can't prevent it. The
  other `gh stack` commands YANF runs (`view --json`, `init`, `add`) are
  declared as not pushing, and the same comparison covers them.
- **GitLab native stacking** always returns `needs-person`: `glab stack sync`
  force-pushes, so YANF never runs it, for `open` or `restack`.
- **`restack`** pushes merge commits to the dependents' branches, as
  `-u origin refs/heads/<b>:refs/heads/<b>` (unchanged). It only merges,
  never rebases or force-pushes, and on a conflict pushes nothing. The same
  with native stacking on GitHub: restack runs no `gh stack` command. The
  sync (a branch GitHub already rewrote, set to `origin/<branch>`) is local
  only and pushes nothing; neither does moving a merged dependent to `done`.
- These pushes run inside `yanf`, where neither Claude Code's hooks nor its
  permission rules see them; the guard is their limit. The conductor runs `yanf forge open` and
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
| `needs-person` | open, restack | a step only a person may take; the message names the command or what to check. Agents don't run it. From `open` it leaves `open.json` |
| `host-error`, `bad-pr`, `no-branch`, `git` | all | the host, the `pr` value, the branch or git failed; the message says how. `host-error` from `open` leaves `open.json` |

Exit 2: `no-cli`, `bad-config` (an unknown `forge`), `usage`.

## Hooks (with the plugin enabled)

The `yanf` plugin's hooks apply to Claude's tool calls, never to your own
terminal. In a project with a `yanf.toml`, they hold YANF's own rules (what
the hook leaves to other tools is [below](#what-other-tools-hold)):

| Rule | Applies to |
|---|---|
| Deny `yanf gate approve`, `--allow-unchecked`, `yanf risk set --lower`, and merging PRs/MRs: the `gh pr merge`, `gh stack merge` and `glab mr merge` commands, and the same merge through the host's API (see [The merge rule](#the-merge-rule)) | all agents and the main conversation (except recorded chat approvals; see below) |
| Deny edits that lower `impact`, `likelihood` or `risk` | all agents and the main conversation |
| Deny writes that add approval fields or `status: approved`; deny edits to `.yanf/log.jsonl` | all agents and the main conversation |
| Deny edits to a task worktree's own `.yanf/` copy | all agents and the main conversation |
| Ask before an edit outside the task's `scope` | edits in a task worktree |
| Ask before editing `yanf.toml` (control checkout or a task worktree) | all agents and the main conversation |
| Deny code edits by planning roles (product manager, architect, reviewer, qa) | those roles |
| Deny implementer edits outside task worktrees (`.yanf/` progress logs are fine) | the implementer |
| Block the implementer from stopping while its task is still `in-progress` | the implementer |

### The merge rule

The hook denies a Bash command whose text contains any of these, with the
message "Merging is for people. Leave the pull request for the user to review
and merge.":

- `gh pr merge`, `gh stack merge` or `glab mr merge`;
- `gh api` and a path matching `pulls/<number>/merge` (which covers
  `merge-async`);
- `gh api`, the word `graphql`, and `mergePullRequest` or
  `enqueuePullRequest`;
- `glab api` and a path matching `merge_requests/<number>/merge`.

For the API forms the two (or three) parts may be anywhere in the command, in
any order. The rule reads text, not meaning, so it also denies a `gh api` GET
of `pulls/<number>/merge` (which only reads merge state) and a command that
only mentions a merge command or endpoint in a string, such as a commit
message; reword it or put the text in a file. It doesn't cover `curl` with a
token, a script file or the web session: the server-side control is the
repository's ruleset (design §8).

A person merges. With native stacking on GitHub: a stacked pull request is
merged in GitHub's web or mobile app (`gh pr merge` fails on one; GitHub
requires its asynchronous merge API), merging one also merges the open pull
requests below it in the stack, and GitHub then restacks the rest itself.

### What other tools hold

The hook holds YANF's own rules: they know YANF's files, and no shared tool
does. It doesn't read git commands. It has no rule about pushes, git settings
or check evidence, so a search for the words `git push`, a here-document that
mentions git settings, or git output piped to `python3` all run. What those
rules guarded is held by maintained tools (design §8):

| Concern | Held by |
|---|---|
| The base branch: a pull request is required; no force push, no deletion | the code host's ruleset or branch protection (`yanf forge preflight` reports it) |
| Tests and file hygiene on every pull request | CI, as required status checks |
| Secrets, private keys, conflict markers, broken YAML, TOML and JSON, large files | [pre-commit](https://pre-commit.com) with pre-commit-hooks and gitleaks (`.pre-commit-config.yaml`), run by `yanf check` and by CI |
| Early refusal of the usual wrong commands (merging, force-pushing, pushing to the base branch, committing with `--no-verify`) | Claude Code permission rules (`.claude/settings.json`) |
| Check evidence (`check.json`, a verify report's `commit:`) | CI runs the whole suite on each pull request, so evidence written by hand can't merge a failing change |

**A project whose host doesn't protect its base branch has no check on
pushes to it.** Protect the base branch on the host; `/yanf:init` says so, and
`yanf readiness` reports whether CI runs a pre-commit config.

Permission rules match the command text Claude writes and aren't a security
boundary (Claude Code's documentation says so): `git push origin main` is
refused, `sh -c 'git push origin main'` isn't. They catch mistakes; the ruleset
is the control. No permission rule covers `yanf gate approve`: a deny rule
can't tell the main conversation from a subagent, so it would end approvals in
chat. The hook holds that one.

In this repository, `pre-commit run --all-files` is the `hygiene` entry under
`[feedback]`; if pre-commit isn't installed, `yanf check` fails with the
install command. At commit time gitleaks reads staged changes only, so CI's
`hygiene` job also runs
`pre-commit run --all-files --hook-stage manual gitleaks-dir`, which scans
every file's contents. Agents ship with `yanf forge open <task>`; to push a
task branch by hand, use `git push origin refs/heads/B:refs/heads/B`.

### When a hook fails

Every rule fails open on an internal error: the hook allows the call and
writes the error to `.yanf/cache/hook-errors.log`, so a bug can't lock you
out. Your own terminal is never affected.

The one exception is a `yanf.toml` that exists but doesn't load
(`bad-config`): it fails closed, because the rules can't be applied without
it. A file doesn't load when it isn't valid TOML, isn't UTF-8 (a leading
UTF-8 byte order mark is accepted), or has a top-level key of the wrong type:
`lifecycle`, `roles`, `stage`, `feedback`, `risk`, `gates`, `git` and `pm`
must be tables, `forge` a string, and `tracker` a string or a table. Keys
inside those tables aren't checked at load.

- **What you see.** PreToolUse denies every Bash, Edit, Write, MultiEdit and
  NotebookEdit call. The denial's reason names the error and the path of the
  `yanf.toml`. Read, Grep and Glob still work. SubagentStop gives no decision.
- **How to repair it.** An Edit, Write or MultiEdit of the control checkout's
  `yanf.toml` asks instead of being denied: approve it if the result is the
  file you want. A task worktree's copy of `yanf.toml` is denied like any
  other file, and so is a Bash command that would rewrite `yanf.toml`. Or fix
  the file in your own editor. Any `yanf` command in a terminal prints the
  error and exits 2 with code `bad-config`.
- **An unattended run stops on the denials**: nobody is there to answer the
  ask, so the file stays broken until a person repairs it.
- **A missing `yanf.toml` still means no enforcement.** A directory with no
  `yanf.toml` in it or in any parent folder is not a YANF project, and the
  hook gives no decision there.
- **A broken `yanf.toml` in a parent folder** (for example `~/yanf.toml`)
  blocks agents in every project below it that has no `yanf.toml` of its own,
  YANF project or not. The denial's reason names that file's path.
- **If a valid `yanf.toml` is rejected** (a bug in the load checks, so `yanf`
  commands exit 2 too and there is nothing in the file to fix): run
  `claude plugin disable yanf@yanf`, or reinstall the previous release, then
  restart the Claude Code session. Disable the plugin at the scope where it
  is enabled: user scope, or project scope if the project's own
  `.claude/settings.json` enables it.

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

## Maintenance tasks (`yanf new task --intake`)

With a `[maintenance]` table in `yanf.toml`, a task in the maintenance epic
fixes one approved bug, and `--intake` names it:

```sh
yanf new task maintenance "Fix the crash on empty input" --intake I-001 \
  --scope "src/parse/**" --impact low --likelihood low --risk-why "one function"
```

The command creates the task with `intake: I-001` in its frontmatter, then
moves the item from `triaged` to `promoted` through the normal transition
(logged as an `advance`). `data` gains `"intake": "I-001"`. Without `--intake`,
a task in any other epic is created as before.

It refuses in this order, before anything is written; the item is unchanged:

| Code | Exit | When |
|---|---|---|
| `no-maintenance` | 1 | `--intake`, and `yanf.toml` has no `[maintenance]` table |
| `not-maintenance` | 1 | `--intake`, and another epic than the maintenance epic |
| `needs-intake` | 1 | the maintenance epic, and no `--intake` |
| `usage` | 1 | `--scope`, `--impact` or `--likelihood` missing or empty: a maintenance task is created scoped and rated |
| `not-found` | 2 | no such intake item |
| `exists` | 1 | a task that isn't `discarded` already names the item. Only this checkout's tasks are seen |
| `gated` | 1 | the item isn't `kind: bug`, or isn't `triaged` |
| `invalid` | 1 | the item doesn't meet its own contract, so it couldn't be promoted |

An `--intake` value holding a line break exits 2 `bad-value`, as the other
values do.

`yanf validate` reports, as errors and only with a `[maintenance]` table: a
task in the maintenance epic without `intake` (`needs-intake`), an `intake`
naming an item that doesn't exist (`dangling-ref`), and two tasks that aren't
`discarded` naming the same item (`intake-shared`). An `intake` that isn't an
`I-NNN` id is `bad-value` everywhere. A `done` or `discarded` task gets neither
`needs-intake` nor `dangling-ref`, so a maintenance task made without the field
can be discarded with `yanf advance T-NNN discarded`; at any other status it
can't move until `intake` names an item.

The pull request body of a task with `intake` (`yanf packet`, `yanf forge
open`) names the item. When the item's `source` is an issue URL of the
`origin` repository (`https://<host>/<owner>/<repo>/issues/<N>`), the line is
`Fixes #<N>`, so GitHub closes the issue on merge; otherwise it is
``Intake: I-001 (`<source>`)``, with the source as a code span so that its
text (`Fixes #3`, say) closes nothing. That covers this line only: a
`Fixes #N` in the task's Description or Review guide is copied into the body
as written. The plan-approval packet of a held maintenance task includes the
item's title, source and Description.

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
