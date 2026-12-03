---
name: guardrails-push-verify
title: "Guardrails: close push-hook gaps and tie verify to the reviewed commit"
prd: guardrails-push-verify
status: in-progress
created: 2026-12-03T02:30:11Z
updated: 2026-12-03T02:41:50Z
tracker_ref:
---

# Epic: Guardrails: close push-hook gaps and tie verify to the reviewed commit

## Overview
Delivers prd/guardrails-push-verify (I-005, I-010, I-011 second bullet). Two
independent tracks that run in parallel, then docs:

- **Hook (hooks.py), PRD §B then §A:** T-018 denies hand edits to
  `check.json` and a verify report's `commit:` (first, so the evidence is
  protected before anything binds to it). T-013 replaces the push denylist
  with an allowlist (one explicit push form), finds every git invocation,
  adds the fallback for hidden pushes and makes the push checks fail
  closed. T-017 adds the config rules (`-c`/`--config-env`, `GIT_CONFIG*`,
  `git config` writes, git config files).
- **Verify bound to a commit, PRD §C:** T-016 records `head`, `branch`,
  `clean` in `check.json`; T-019 makes `review record` bind PASS to the
  branch tip and declares `commit` on the verify schema; T-020 makes `in-pr`
  require that commit at the local tip and on origin; T-021 makes
  `forge open` push the verified sha and checks stack ancestors.
- **T-022:** docs/cli.md and docs/design.md §8.

Every task but T-022 is a guardrail change (hooks, verify recording,
`advance`, the forge push path): high risk, plan approval by a person, and
the harness engineer reviews it in verify. T-014 and T-015 were created with
references to another epic's tasks by mistake and are discarded; T-017 and
T-018 replace them.

## Approach
**Push hook layout (hooks.py only).** `_bash` calls one function for every
command whose text contains `git` (T-013): it splits the command into simple
commands, finds each git invocation (`token basename == "git"`, anywhere in
a simple command), checks each push against the allowed form (R2/R3), then
runs the fallback (R4). T-017 adds R5–R7's Bash side inside the same
function. That function runs inside its own `try/except`: an exception
denies the call and appends the traceback via `_record_error` (R9). The
outer `handle` keeps failing open for everything else, Edit rules included
(R7's and R10's Edit side). The hook runs no subprocess and reads no git
config. Protected names and branch normalisation reuse
`hostcli.protected_branches` and `hostcli._branch_name` (import only), so
the hook and YANF's own push guard can't drift.

**ADR: keep the push parser in hooks.py.** *Context:* the parser is a few
hundred lines and could be its own module. *Decision:* it stays in
`hooks.py`. *Alternatives:* a new `pushguard.py`. *Consequences:* the
`[[risk.impact_rule]]` in `yanf.toml` already routes `hooks.py` to high
impact and the harness engineer; a new module would only match the medium
`plugins/yanf/lib/**` rule until a person edits `yanf.toml`. The cost is that
T-018, T-013 and T-017 all edit `hooks.py`, so they build as one stack
(T-018 → T-013 → T-017). Each keeps its tests in its own file.

**Lockout.** The push checks fail closed, so a bug there denies every agent
Bash call containing `git`. The hook comes from the installed `yanf` plugin
(`plugins/yanf/hooks/hooks.json`, pinned to a release, §11.1; this repo has
no `.claude/settings*.json`), so a bug reaches agents only after a person
releases it, and a person reverts it from their own terminal. T-013's notes
give the steps.

**ADR: bind verify to a sha read from git.** *Context:* a PASS report isn't
tied to what was reviewed, so later commits ship as verified. *Decision:*
`check.json` records `head`/`branch`/`clean` (T-016); `review record` reads
the tip of `refs/heads/<branch>` in the control checkout and writes
`commit` (T-019); `in-pr` compares it with the local tip, then with origin
via `git ls-remote` (T-020); `forge open` pushes that sha, not the branch
(T-021). No argument supplies the sha. *Alternatives:* a tree hash (doesn't
answer "is this the commit on origin"); trusting `refs/remotes/origin/*`
(can be stale). *Consequences:* reports written before this change have no
`commit` and count as unbound: tasks re-verify once; `in-pr` ancestors
proceed only if their local branch equals origin.

**Cost to this epic.** The factory runs a released version (§11.1), so
until a release carries T-016 and T-019, this epic's own `check.json` files
have no `head` and its PASS reports have no `commit`. Once a release with
T-020 is installed, every task of this epic still in `in-verify` or
`in-pr`-bound re-runs `yanf check --task`, goes back through `in-verify`
and gets a new PASS before `in-pr`; native-stacked ancestors already
`in-pr` go through only if their local branch equals origin. Budget one
extra verify round per open task; the PRD's "cost is nil" was true only
for the tasks that existed when it was written.

**Shared helpers, each added once and reused:**
- `worktree.is_git_project(config)`: `(config.root / ".git").exists()`, and
  `worktree.head_state(path)` → `{head, branch, clean}` (T-016).
- `worktree.branch_tip(root, branch)` → full sha; `YanfFail` `no-branch` when
  the branch is missing, `git` when git fails (T-019).
- `lifecycle.origin_tip(config, branch)` → sha or None (no `origin` remote,
  or no such branch), via `hostcli.run(["git", "ls-remote", "origin",
  "refs/heads/<b>"])` so `auth`/`unreachable`/`rate-limited` map as
  elsewhere; and `lifecycle.verified_commit(repo, task)` → the PASS report's
  `commit` or None (T-020). T-021 reuses both for stack ancestors.
- `hostcli.push(..., sha=None)`: with a sha it pushes
  `<sha>:refs/heads/<b>` and drops `-u`; without one it is unchanged, so
  restack's pushes don't change (T-021).

A "git project" is one whose root contains `.git`. Outside one, nothing new
refuses and the new fields are null.

**Order.** Hook track: T-018 → T-013 → T-017 (one file; T-017 needs
T-013's git-invocation finder). Binding track: T-016 → T-019 → T-020 →
T-021, each needs the previous one's field or helper; T-019 also waits for
T-018 (ordering only), so `check.json` can't be forged by hand in the gap
between "PASS trusts `head`" and "the hook protects it". T-022 last.

## Contracts
Implementers may not change these; a change needs its own task.

- The whole suite passes (`python3 -m unittest discover -s tests`) within
  `[feedback] budget_seconds = 120` (about 46s today). Test doubles stay
  `/bin/sh` scripts; no test touches the network (bare repos in temp dirs).
- `tests/test_hooks.py` keeps every existing assertion except one:
  `test_git_push_rules`'s allow of `git push -u origin yanf/login/T-001`
  becomes a deny (T-013). Everything it denies today stays denied.
- `hooks.handle` keeps the hook protocol: hook JSON, exit 0. Every rule
  fails open as documented, except the push checks (R1–R7, Bash), which fail
  closed. The hook never runs a subprocess.
- No new commands, flags, statuses, transitions or error codes (PRD R16).
  `cli.COMMANDS` still equals `components.KNOWN_SCRIPTS`. Every command
  returns a `Result`; `--json` prints exactly `{ok, data, errors, next}`.
- No push YANF makes carries `--force*`, a `+` refspec or tags, or targets
  `main`, `master` or the base branch (existing assertions in
  `tests/test_hostcli.py`, `tests/test_forge_open.py`,
  `tests/test_forge_restack.py`). Restack's pushes are unchanged:
  `tests/test_forge_restack.py` passes unedited.
- Non-git tests in `tests/test_task_contract_m3.py`,
  `tests/test_tracker_common.py` and `tests/test_packet_role.py` pass
  unchanged.
- `yanf validate` stays clean on this repository's existing verify reports
  (no `commit`).
- No argument, flag or environment variable lets a caller supply the
  verified commit.
