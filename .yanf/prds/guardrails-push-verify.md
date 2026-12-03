---
name: guardrails-push-verify
title: "Guardrails: close push-hook gaps and tie verify to the reviewed commit"
status: in-review
created: 2026-12-03T02:10:37Z
updated: 2026-12-03T02:19:32Z
approved_by:
approved_at:
intake: I-005
---

# PRD: Guardrails: close push-hook gaps and tie verify to the reviewed commit

## Summary
Close two holes in YANF's own guardrails that let an agent's commits reach a
place a person hasn't checked. (1) The push hook (`hooks._git_push_violation`)
works out where a `git push` goes from the command text alone, so pushes that
reach `main` or the base branch through `heads/main`, `HEAD`, `@`, a bare
`git push` or a configured refmap get through (I-005). (2) A PASS verify report
isn't tied to the commit it reviewed, so `yanf forge open` and
`yanf advance … in-pr` ship commits made after verify, for the task and for
its stack ancestors, as verified (I-010, I-011 second bullet). The fix makes
the hook resolve a push's destination the way git does and deny when it can't,
and binds check evidence and the verify report to a commit sha that `in-pr`
and `forge open` enforce. Why now: the owner asked to fix I-005 and I-010
next, and `forge open` (T-007) made I-010 live. Every change only tightens an
existing rule; none loosens one.

## Problem
**Push hook (I-005).** `_git_push_violation` (hooks.py:172) takes each
positional after the remote, strips `refs/heads/`, and compares the rest with
`{main, master, base_branch}`. Anything git resolves differently gets through.
Source: harness-engineer review of T-001 (I-005, dry runs on git 2.43).
Reproduced for this PRD on git 2.43.0 with `git push --dry-run --porcelain`
against a local bare remote, with `main` checked out: every command below
updates `refs/heads/main`, and the current hook allows every one of them:
- `git push origin heads/main`, `git push origin HEAD:heads/main`,
  `git push origin HEAD`, `git push origin @`, `git push`, `git push origin`
  (`heads/<base>` is the same gap for the base branch).
- `git push origin :` (matching refspec) and
  `git push origin 'refs/heads/*:refs/heads/*'` (pattern refspec): every
  branch with a match, `main` included.
- `git -c remote.origin.push=refs/heads/feat:refs/heads/main push origin feat`,
  the same refmap through `GIT_CONFIG_COUNT/KEY/VALUE` env, and
  `push.default=upstream` with `branch.feat.merge=refs/heads/main` on a bare
  `git push` from `feat`.
- `git config remote.origin.push …` and `git config remote.origin.mirror true`
  aren't guarded, and the hook never reads git config.

The same check, run for this PRD, found that the existing force/all rule is
bypassed by the way the command is parsed: `git push -uf origin <b>` (a short
option cluster), `--mirr`, `--al` (git accepts unambiguous prefixes),
`--branches` (an alias of `--all`), `git --git-dir .git push origin main` (the
option skipper only knows `-C` and `-c`, so it never sees the push), and
`(cd /x && git push origin main)` (the destination token is `main)`). These
are the same parser and the same rules, so they are fixed here.

The cost: an agent can land commits on `main` or the base branch with no PRD,
review or merge gate, unless the remote happens to protect the branch. In the
control checkout `main` is usually checked out, so `git push origin HEAD` is
enough.

**Verify not tied to a commit (I-010, I-011).** The `in-pr` precondition
(lifecycle.py:137) accepts any verify report whose `result` is PASS. Neither
the report (cli.py:427, `review record`) nor the check evidence
(check.py:113, `check.json`) records which commit was checked or reviewed.
`yanf forge open` (forge/open.py) runs that precondition and then pushes the
branch's current tip, so commits made after verify are pushed and labelled
verified. With native stacking, `_send_ancestors` (open.py:230) also pushes
each `in-pr` ancestor's local branch with no check that its commits were
verified. Sources: T-007 harness-engineer and reviewer findings (I-010), and
T-007's round-2 verify report, finding 2 (I-011). The cost: the person
reviewing the pull request believes everything in it passed `yanf check` and
the AI reviewer, and it may not have.

No incident has been reported; both gaps were found in review. There is no
usage metric.

## Users
- **Agents (every role, subagents and the main conversation):** run `git`
  through the Bash tool, which the hook sees; run `yanf check`,
  `yanf review record`, `yanf advance` and `yanf forge open`. After this
  change they can still push their own task branch in every form that
  resolves to it, and they cannot push to `main`, `master` or the base branch
  or ship a commit that wasn't verified.
- **People (the owner):** hooks never apply to their own terminal, so a person
  can still push anything. The lifecycle and `forge open` checks do apply to
  people: a person who wants to ship post-verify commits re-verifies them,
  which they can do themselves in a few commands. They approve this PRD and
  the high-risk tasks it produces.
- **Harness-engineer reviewer:** reviews every task from this PRD
  (`hooks.py` and `lifecycle.py` match YANF's impact rule, §11.1, so the
  tasks are high risk: plan approval, review, merge and release approval).
- **Must not:** no agent can change the protected set, add a bypass flag, or
  write the verified commit itself. The commit comes from git, never from a
  command-line argument.

## Requirements
### A. Push hook resolves the destination the way git does (I-005)
Applies where the push rule applies today: Claude's Bash calls, all agents
and the main conversation, in a project with `yanf.toml`. The protected set
stays `{main, master, base_branch}`. Every push denied today stays denied.

1. **Find every push.** A `git` invocation is recognized as `git push` when
   global options take their value as a separate token (`-C`, `-c`,
   `--git-dir`, `--work-tree`, `--namespace`, `--config-env`) or in `=` form,
   and when it sits inside a `( … )` or `{ …; }` group. Grouping characters
   are not part of any refspec.
2. **Read options the way git does.** Deny, with the existing force/all
   reason:
   - a short-option cluster that contains `f`, read left to right as git
     does (`-uf` is `-u -f`; `-o` takes the rest of the cluster as its value,
     so `-ofoo` is a push option, not a force);
   - any long option that is a prefix of `--force`, `--force-with-lease`,
     `--force-if-includes`, `--mirror`, `--all` or `--branches`
     (`--mirr`, `--al`), and `--branches` itself. `--no-…` forms are not
     matched.
3. **Resolve each refspec.** For each refspec after the remote:
   - `+…` → deny (unchanged).
   - Contains `*`, or is `:` or empty → deny: it can reach every branch.
   - `tag <name>` → a tag; not checked against the branch set.
   - `src:dst` → the destination is `dst`. `src` alone → the destination is
     `src`, except `HEAD` and `@`, which resolve to the branch checked out in
     the directory git runs in (R8).
   - Normalize by stripping leading `refs/heads/` and `heads/`, repeatedly
     (as `hostcli._branch_name` does), then compare with the protected set.
   - Deny when the destination can't be resolved to a branch name: `HEAD`
     or `@` on a detached HEAD, a `dst` of `HEAD` or `@`, or a `src` with no
     `dst` that isn't a branch name (`HEAD~1`, a sha).
4. **No refspec** (`git push`, `git push <remote>`, `git push --repo=<r>`):
   read the directory's config (R8). Detached HEAD → deny. `push.default`
   unset, `simple` or `current` → the destination is the current branch.
   `upstream` or `tracking` → `branch.<current>.merge`, normalized (unset →
   deny). Any other value (`matching`, `nothing`, unknown) → deny.
5. **Refmaps and mirrors.** If the directory's config (every scope git reads:
   system, global, local, worktree, includes) has any `remote.<r>.push`, or
   any `remote.<r>.mirror` set to true, deny every push whose destination
   isn't spelled out: no refspec, a `src` with no `:dst`, `HEAD`, `@`. An
   explicit `src:dst` is unaffected (git ignores the refmap for it).
6. **Config overrides on the push command.** Deny a push when the same
   command sets, with `-c` or `--config-env` on that git invocation, any of
   `remote.<r>.push`, `remote.<r>.mirror`, `push.default`,
   `remote.pushDefault`, `branch.<b>.merge`, `branch.<b>.remote`,
   `branch.<b>.pushRemote`, `include.*` or `includeIf.*` (section and key
   compared case-insensitively, as git does); or sets, by an inline
   assignment or an earlier `export` in the same command, any `GIT_CONFIG*`
   variable (`GIT_CONFIG_PARAMETERS`, `GIT_CONFIG_COUNT`/`KEY_n`/`VALUE_n`,
   `GIT_CONFIG_GLOBAL`, `GIT_CONFIG_SYSTEM`, `GIT_CONFIG_NOSYSTEM`), `GIT_DIR`
   or `GIT_WORK_TREE`.
7. **Config writes.** Deny `git config` invocations that write
   `remote.<r>.push` or `remote.<r>.mirror`, in any form (`git config <key>
   <value>`, `git config set`, `--add`, `--replace-all`, with or without
   `--file`, `--global`, `--local`, `--worktree`), compared
   case-insensitively. Reads (`--get*`, `-l`/`--list`, `get`, `list`) and
   removals (`--unset*`, `unset`) are allowed. R5 is the guarantee, since it
   reads config at push time however it was written; R7 is early
   feedback.
8. **The directory git runs in** is the hook's `cwd`, then each `cd <path>`
   earlier in the same command, in order (relative paths resolved, a leading
   `~` expanded), then each `-C <path>` on the git invocation. If an earlier
   `cd` or `pushd` has an argument the hook can't follow literally (contains
   `$`, a backtick, or is `-` or missing), the directory is unknown. An
   unknown directory denies only when the destination depends on it (R3
   `HEAD`/`@`, R4, R5); an explicit `src:dst` push never needs it.
9. **Local, read-only, bounded.** To resolve, the hook may run only
   `git config`, `git symbolic-ref` and `git rev-parse` in that directory: at
   most 3 calls per push command, each with a 2-second timeout, never a
   command that contacts a remote. A non-zero exit, a timeout, or a directory
   that isn't a git repository makes the destination unresolvable: deny.
10. **Deny reasons** name the resolved destination, or why it couldn't be
    resolved, and give the form that always resolves:
    `git push origin refs/heads/<task-branch>:refs/heads/<task-branch>`, or
    `yanf forge open <task>`.
11. **Fail-open contract unchanged.** An unexpected exception in the hook
    still allows the call and writes `.yanf/cache/hook-errors.log`
    (docs/cli.md). An unresolvable destination is an expected outcome, not an
    error, and denies.

### B. Verify is bound to the commit it reviewed (I-010, I-011)
A "git project" is one whose root (`config.root`) contains `.git`. Outside a
git project nothing below adds a refusal and the new fields are null: there's
no commit to bind and nothing for yanf to push.

12. **Check evidence records the commit.** `yanf check --task T` adds to
    `check.json`: `head` (full sha of `HEAD` in the directory the checks ran
    in, read before they run), `branch` (the checked-out branch, or null if
    detached) and `clean` (true when `git status --porcelain` is empty before
    the run: the same test as `worktree.is_clean`, untracked files
    included). If `HEAD` differs after the run, `head` is null. `yanf check`
    without `--task` is unchanged.
13. **PASS records the commit.** In a git project,
    `yanf review record T --verdict PASS`:
    - reads the tip of `refs/heads/<branch>` in the control checkout; if the
      branch doesn't exist → `no-branch`;
    - refuses `dirty` if the task's worktree exists and isn't clean;
    - refuses `not-checked` unless `check.json` has `head` equal to the tip
      and `clean: true`; the message names both shas and says to run
      `yanf check --task T` again. `--allow-unchecked` (people only; the hook
      already denies it to agents) skips this one check and is recorded as
      today; it doesn't skip `dirty` or `no-branch`;
    - writes `commit: <full sha of the tip>` to the report's frontmatter.
    A FAIL report also records `commit` when the tip resolves, and is never
    refused for a stale or missing commit.
14. **`in-pr` needs the verified commit.** In a git project, the `in-pr`
    precondition (`lifecycle._preconditions`) requires the PASS report's
    `commit` to equal the current tip of `refs/heads/<branch>`. A report with
    no `commit` (made before this change) or a different one → `not-verified`;
    the message names the verified sha (or "none recorded"), the tip, and the
    way back: `yanf advance T in-progress`, `yanf check --task T`,
    `yanf advance T in-verify`, verify again. A missing branch → `no-branch`;
    git failing to read the tip → `git`. This covers both
    `yanf advance T in-pr` and `yanf forge open`, where it runs at step 2:
    before any push or host call.
15. **`forge open` pushes the verified commit itself.** The push of the
    task's own branch sends the verified sha
    (`<sha>:refs/heads/<branch>`) instead of whatever the branch points to
    at push time, so a commit added between the precondition and the push is
    never sent. Every other guard of `hostcli.push` stays: no force, no tags,
    no submodules, cleared push options, the origin URL pin. Pushing a sha
    means `-u` no longer sets an upstream for this push; nothing in yanf
    reads it (restack uses `refs/remotes/origin/<branch>`). The native-submit
    check that origin's branch is still at the pushed commit compares with
    the verified sha. Restack's pushes are unchanged.
16. **Ancestors are verified or already on origin.** Before `_send_ancestors`
    pushes an `in-pr` ancestor A (native stacking), it reads A's local tip L,
    the `commit` V on A's PASS report, and origin's current tip O for A's
    branch from `git ls-remote` (not the remote-tracking ref, which can be
    stale). It proceeds when L = V (push V) or L = O (nothing new: this
    covers restack's merge commits and anything already on origin).
    Otherwise it stops with `needs-person` naming A, L, V and O; A and the
    ancestors after it aren't pushed and submit doesn't run. An ancestor
    with no report or no `commit` proceeds only when L = O.
17. **Contracts and docs.** The verify report gains an optional `commit`
    field (declared in `schemas.py`, not required, so archived and done
    reports stay valid); `check.json` gains `head`, `branch` and `clean`.
    docs/cli.md is updated: the hooks table, `review record` and its
    refusals, the `not-verified` meaning, and "What `yanf forge` pushes".
    design.md §8's Merge row names destination resolution. No new commands,
    flags, statuses, transitions or error codes.

## Acceptance Criteria
Hook cases run through `hooks.handle` against a real git repository: a
control checkout on `main` with `base_branch = "develop"` in `yanf.toml`,
and a task worktree on `yanf/login/T-001`.

- [ ] In the control checkout each of these is denied: `git push origin heads/main`, `git push origin HEAD:heads/main`, `git push origin heads/develop`, `git push origin HEAD`, `git push origin @`, `git push`, `git push origin`.
- [ ] In the task worktree each of these is allowed: `git push origin HEAD`, `git push -u origin @`, `git push -u origin yanf/login/T-001`, `git push origin refs/heads/yanf/login/T-001:refs/heads/yanf/login/T-001`, and `git push` with `push.default` unset.
- [ ] Denied from either directory: `git push origin :`, `git push origin 'refs/heads/*:refs/heads/*'`, `git push -uf origin yanf/login/T-001`, `git push --mirr origin`, `git push --al origin`, `git push --branches origin`, `git --git-dir .git push origin main`, `(cd /tmp && git push origin main)`.
- [ ] `git push -ofoo origin yanf/login/T-001` and `git push --no-force-with-lease origin yanf/login/T-001` are allowed from the task worktree.
- [ ] In the task worktree with `push.default=upstream` and `branch.yanf/login/T-001.merge=refs/heads/main`, `git push` is denied; with `push.default=matching`, `git push origin` is denied.
- [ ] With `remote.origin.push` written straight into `.git/config` (not through `git config`), `git push -u origin yanf/login/T-001` and `git push` are denied and `git push origin refs/heads/yanf/login/T-001:refs/heads/yanf/login/T-001` is allowed; with `remote.origin.mirror = true`, `git push origin` is denied.
- [ ] Denied: `git -c remote.origin.push=refs/heads/x:refs/heads/main push origin x`, `git -c Remote.origin.PUSH=x:main push origin x`, `GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=remote.origin.push GIT_CONFIG_VALUE_0=x:main git push origin x`, `export GIT_DIR=/elsewhere/.git; git push origin HEAD`.
- [ ] Denied: `git config remote.origin.push refs/heads/x:refs/heads/main`, `git config --add remote.origin.push x:main`, `git config set remote.up.mirror true`, `git config --file .git/config Remote.origin.Push x:main`. Allowed: `git config --get-all remote.origin.push`, `git config --unset remote.origin.push`, `git config user.name X`.
- [ ] From the control checkout, `git -C <worktree> push origin HEAD` and `cd <worktree> && git push origin HEAD` are allowed; `cd "$WT" && git push origin HEAD` is denied; `cd "$WT" && git push origin refs/heads/yanf/login/T-001:refs/heads/yanf/login/T-001` is allowed.
- [ ] With a detached HEAD, `git push origin HEAD` is denied and the reason says HEAD isn't on a branch.
- [ ] Every deny reason from these cases names the destination or why it couldn't be resolved, and contains `refs/heads/<task-branch>:refs/heads/<task-branch>` or `yanf forge open`.
- [ ] Every assertion in today's `test_git_push_rules` passes unchanged.
- [ ] With a `git` double that sleeps past the timeout, `git push origin HEAD` is denied within 5 seconds; with a resolver patched to raise, the call is allowed and a traceback is appended to `.yanf/cache/hook-errors.log`.
- [ ] With a recording `git` double, a push command runs at most 3 git subcommands, all from `config`, `symbolic-ref`, `rev-parse`; an explicit `src:dst` push with no overrides runs none.
- [ ] After `yanf check --task T-001`, `check.json` has `head` equal to `git rev-parse HEAD` in the worktree, `branch` `yanf/login/T-001` and `clean: true`; with an untracked file in the worktree, `clean` is false.
- [ ] A commit made after `yanf check --task T-001` makes `yanf review record T-001 --verdict PASS` fail with `not-checked` and both shas in the message; re-running the check lets it record, and the report's `commit` equals the branch tip.
- [ ] Uncommitted changes in the worktree make PASS fail with `dirty`, with and without `--allow-unchecked`.
- [ ] PASS with `--allow-unchecked` and no `check.json` records `commit` and `unchecked: true`.
- [ ] FAIL is recorded on a stale check, with `commit` set.
- [ ] A commit added after PASS makes `yanf advance T-001 in-pr` fail with `not-verified`, naming the verified sha and the tip; after in-progress, check, in-verify and a new PASS, the same advance succeeds.
- [ ] A PASS report with no `commit` field fails `in-pr` with `not-verified` and "none recorded" in a git project.
- [ ] In a project that isn't a git repository, PASS records `commit: null` and `in-pr` behaves as today (the existing non-git tests in test_task_contract_m3, test_tracker_common and test_packet_role pass unchanged).
- [ ] `yanf forge open` on a task with a commit after PASS fails with `not-verified`, with no push and no host call (preflight not run).
- [ ] `yanf forge open` with the branch moved between the precondition and the push (patched between steps) leaves origin's branch at the verified sha, not the new tip.
- [ ] Native stacking: an ancestor whose local tip has a commit after its PASS that isn't on origin gives `needs-person` naming the ancestor and its three shas; submit doesn't run and the ancestor's branch isn't pushed.
- [ ] Native stacking: an ancestor whose local tip equals origin's (a restacked merge) proceeds; one whose verified commit isn't on origin yet is pushed at that sha.
- [ ] `yanf validate` reports no new errors on this repository's existing verify reports, which have no `commit`.

## Failure Behavior
- **False deny by the hook** (it can't resolve a destination, or a repository
  legitimately uses a refmap or a non-default `push.default`): the reason says
  why and gives the explicit `refs/heads/<b>:refs/heads/<b>` form, which never
  depends on the directory or config, or `yanf forge open`. A person's own
  terminal is never affected, so a person can always push. No bypass flag is
  added.
- **False allow**: that's the bug. The rule is "resolve, else deny": anything
  the hook can't resolve with certainty (unknown directory, unreadable config,
  timeout, detached HEAD, pattern or matching refspec, unknown
  `push.default`) denies.
- **Git missing, slow or broken in the hook**: a non-zero exit or a call over
  2 seconds denies that push; other Bash calls are unaffected (git runs only
  for push commands that need resolution). An unexpected exception still
  fails open and is logged: the existing contract, so a hook bug can't lock
  everyone out.
- **Bad input**: unparseable quoting falls back to whitespace splitting, as
  today; a refspec it can't read is unresolvable and denies.
- **Stale verify** (commits after PASS, for the task or an ancestor): refused
  before any push or host call (`not-verified`, or `needs-person` for an
  ancestor), with both shas and the steps back. Nothing is pushed.
- **Reports from before this change** (no `commit`): treated as not bound.
  Tasks in `in-verify` must re-verify before `in-pr`; ancestors already
  `in-pr` proceed only if their local branch matches origin. This repository
  has no task in `in-verify` or `in-pr` today (11 done, 1 blocked), so the
  cost here is nil; other projects re-verify once. The factory runs a
  released version (§11.1), so nothing changes until a person releases it.
- **Partial failure in `forge open`**: unchanged. A failure after the push
  leaves the task `in-verify`; a rerun pushes the same verified sha (a no-op)
  and finds the pull request. If an ancestor is refused, ancestors before it
  stay pushed (they passed the check) and submit doesn't run.
- **Race** (a commit lands while `forge open` runs): only the verified sha is
  pushed; the new commit stays local.
- **Branch missing or git failing** in review or `in-pr`: refuse
  (`no-branch`, `git`); never record or ship an unbound PASS in a git project.
- **Abuse**: an agent can't pass a commit on the command line (it's read from
  git), can't set a config override or env redirect on the push (R6), and
  can't write a refmap with `git config` (R7); a refmap written any other way
  is caught at push time (R5). Hand-forging `check.json` or a verify report
  is possible today and stays possible: see Out of Scope.

## Verification Plan
- **Unit (tests/test_hooks.py):** a new test class with a real git
  repository and task worktree runs every hook case in the Acceptance
  Criteria through `hooks.handle`; the existing `test_git_push_rules` stays
  as is.
- **Oracle check:** for each denied push in the corpus that names a
  destination, the same test runs `git push --dry-run --porcelain` against a
  local bare remote and asserts git would update `main` or the base branch.
  That proves each case is a real gap and keeps the hook and git in
  agreement when git changes.
- **Command level (tests/helpers.py in-process):** `check.json` fields,
  `review record` refusals and the `commit` field, the `in-pr` precondition,
  and the non-git path.
- **Forge (tests/test_forge_open.py):** with the existing host doubles and
  bare `origin`, the stale-verify refusal (no subprocess beyond the
  read-only set), the sha push, the race, and the three ancestor cases.
- **Keeping strangers out:** the tests above cover every channel found that
  redirects a push (refspec forms, config read at push time, `-c`,
  `--config-env`, env, `git config` writes) and assert that no argument lets
  a caller supply the verified commit.
- **Whole loop:** `yanf check` (validate, components, the full unittest
  suite) passes in each task's worktree, and `yanf validate` stays clean on
  this repository.
- **Review:** every task from this PRD is high risk under YANF's impact rule
  and gets the harness-engineer reviewer, plan approval and release approval
  (§8.1, §11.1).

## Out of Scope
- **I-012 (re-verify a child after a restack conflict resolution).** Left
  out because it needs a second feature: re-verifying a task that's already
  `in-pr` needs a new transition or state, and the schema allows `in-pr` only
  to `in-progress`, `done` or `discarded`. It is not the false allow these
  gaps are about: the resolution goes to a pull request that is already open
  and still needs a person's review and merge approval, and restack already
  limits a resolution to the conflicted files (via `git merge-tree`). This
  PRD helps at the edge: an unpushed resolution on an ancestor now stops
  `forge open` (R16). I-012 stays open as its own item.
- **Pushes the hook can't see as typed:** `sh -c`, `bash -c`, `eval`,
  scripts, Makefiles, git aliases (`alias.*`), interpreters calling git, and
  `GIT_*` variables already in the session's environment. The hook checks
  commands as written; the backstop for these is branch protection on `main`
  and the person's merge approval (§8). Worth its own intake item.
- **Forged evidence:** stopping agents from hand-writing `check.json` or a
  verify report (`result: PASS` can be forged the same way today). Worth its
  own intake item.
- **I-011's other bullets:** comparing gh's own stack before submit, refs
  outside heads and tags, `GH_REPO`, the host's missing head-repo fields.
- **Changing what's protected:** the set stays `main`, `master` and the base
  branch; no protection for tags, other remotes or case variants of names.
- **New bypass or override flags**, and changes to restack's pushes.
- **Flagging stale verify reports in `yanf next` or `yanf inbox`** before
  `in-pr` is tried.
- **Configuring branch protection on the host.**

## Open Questions
None.
