---
name: guardrails-push-verify
title: "Guardrails: close push-hook gaps and tie verify to the reviewed commit"
status: approved
created: 2026-12-03T02:10:37Z
updated: 2026-12-03T02:27:38Z
approved_by: gmcnaught
approved_at: 2026-12-03T02:27:38Z
intake: I-005
approved_via: chat
approved_quote: approve prd/guardrails-push-verify
---

# PRD: Guardrails: close push-hook gaps and tie verify to the reviewed commit

## Summary
This PRD closes two gaps in YANF's own guardrails. Both let an agent's commits
reach a place a person hasn't checked. (1) The push hook
(`hooks._git_push_violation`) reads a `git push` from the command text alone,
so pushes can still reach `main` or the base branch: through `heads/main`,
`HEAD`, `@`, a bare `git push`, a configured refmap, a push option that merges
on GitLab, or a `git` the hook doesn't recognize as one (I-005). (2) A PASS
verify report isn't tied to the commit it reviewed. So `yanf forge open` and
`yanf advance … in-pr` ship commits made after verify as verified, for the
task and for its stack ancestors (I-010, I-011 second bullet). The fix
replaces the push hook's denylist with an allowlist: it allows one explicit
push form and denies the rest. It also binds the check evidence and the
verify report to a commit sha. `in-pr` and `forge open` check that sha
against the local branch and against origin, and the hook protects it from
hand edits. Why now: the owner asked for I-005 and I-010 next, and
`forge open` (T-007) made I-010 live. Every change tightens a rule; none
loosens one.

## Problem
**Push hook (I-005).** `_git_push_violation` (hooks.py:172) handles only a
`git` that is the first word of a segment. It takes each positional after the
remote, strips `refs/heads/`, and compares what's left with
`{main, master, base_branch}`. Anything git reads differently gets through.
Sources: the harness-engineer review of T-001 (I-005, dry runs on git 2.43),
and the harness-engineer critique of this PRD. Reproduced for this PRD on git
2.43.0: `git push --dry-run --porcelain` ran against a local bare remote with
`main` checked out, and the current hook was run on the same commands. Every
command below updates `refs/heads/main`, or would, and the hook allows every
one:
- **Destination forms:** `git push origin heads/main`,
  `git push origin HEAD:heads/main`, `git push origin HEAD`,
  `git push origin @`, `git push`, `git push origin` (`heads/<base>` is the
  same gap for the base branch). Also `git push origin :` and
  `git push origin 'refs/heads/*:refs/heads/*'`, which reach every branch
  that has a match.
- **Config:**
  `git -c remote.origin.push=refs/heads/feat:refs/heads/main push origin feat`,
  the same refmap through `GIT_CONFIG_COUNT/KEY/VALUE`, and
  `push.default=upstream` with `branch.feat.merge=refs/heads/main`.
  `git config remote.origin.push …` isn't guarded at all.
- **Options:** `git push -uf origin <b>`, `--mirr`, `--al` and `--branches`
  all get past the force/all rule. `git push -o
  merge_request.merge_when_pipeline_succeeds origin feat` asks GitLab to merge
  once CI passes. hostcli clears push options for exactly this reason.
- **Detection:** `true & git push origin main`, `env git push origin main`,
  `command git push origin main`, `echo $(git push origin main)`,
  `` echo `git push origin main` ``, `sh -c 'git push origin main'`,
  `git --git-dir .git push origin main` and
  `(cd /x && git push origin main)`.

The cost: an agent can land commits on `main` or the base branch with no PRD,
review or merge gate, unless the remote happens to protect the branch. In the
control checkout `main` is usually checked out, so `git push origin HEAD` is
enough.

**Verify isn't tied to a commit (I-010, I-011).** The `in-pr` precondition
(lifecycle.py:137) accepts any verify report whose `result` is PASS. Neither
the report (cli.py:427, `review record`) nor the check evidence (check.py:113,
`check.json`) records which commit was checked or reviewed. `yanf forge open`
runs that precondition, then pushes the branch's current tip, so commits made
after verify go out labelled verified. With native stacking, `_send_ancestors`
(forge/open.py:230) also pushes each `in-pr` ancestor's local branch, with no
check that its commits were verified. The hooks allow edits anywhere under
`.yanf/` except approval fields and the log, so an agent could also edit
`check.json` (`ok`, and any future `head`) by hand. Sources: the T-007
harness-engineer and reviewer findings (I-010); T-007's round-2 verify
report, finding 2 (I-011); and the harness-engineer critique of this PRD. The
cost: the person reviewing the pull request believes everything in it passed
`yanf check` and the AI reviewer, and some of it may not have.

No incident has been reported; review found both gaps. There is no usage
metric.

## Users
- **Agents (every role, subagents and the main conversation):** run `git`
  through the Bash tool, which the hook sees, and run `yanf check`,
  `yanf review record`, `yanf advance` and `yanf forge open`. They normally
  push through `yanf forge`, which uses its own guarded push and isn't
  hooked. After this change a direct `git push` from an agent must use the one
  explicit form, with a destination that isn't protected. Agents can't ship a
  commit that wasn't verified.
- **People (the owner):** hooks never apply to their own terminal, so a
  person can still push anything. The lifecycle and `forge open` checks do
  apply to people: a person who wants to ship post-verify commits re-verifies
  them, and can do that alone in a few commands. People approve this PRD and
  the high-risk tasks it produces.
- **Harness-engineer reviewer:** reviews every task from this PRD.
  `hooks.py` and `lifecycle.py` match YANF's impact rule (§11.1), so the tasks
  are high risk and need plan approval, review, merge approval and release
  approval.
- **Must not:** no agent can change the protected set or add a bypass flag.
  No agent can supply the verified commit: `review record` reads it from git
  and takes no argument for it. The hook denies Edit and Write of
  `check.json` and of a verify report's `commit:` line, plus shell writes to
  them that it can detect (R10). Shell writes are found by the same pattern
  match the approval fields use today, so they aren't caught in every form
  (see Out of Scope).

## Requirements
### A. Push hook: an allowlist (I-005)
These rules apply where the push rule applies today: Claude's Bash calls from
all agents and the main conversation, in a project with `yanf.toml`. The
protected set stays `{main, master, base_branch}`. Every push denied today
stays denied; the allowed form is a subset of what's allowed today.

1. **Find every git invocation.** The command is split into simple commands
   at `;`, `&`, `&&`, `|`, `||`, `|&`, newlines, `(`, `)`, `{`, `}`, `$(` and
   backticks, outside quotes. In each simple command, any token whose
   basename is `git` starts a git invocation, wherever it appears. So `env`,
   `command`, `exec`, `time`, `nice`, `xargs`, `sudo` or assignments before
   it don't hide it. After git's global options, a subcommand of `push` makes
   it a push.
2. **The one allowed push** is
   `git [-C <path>]… push [opts] <remote> <src>:<dst> [<src>:<dst>…]`, where:
   - `opts` are only these exact tokens, in any position: `-u`,
     `--set-upstream`, `-n`, `--dry-run`, `-v`, `--verbose`, `-q`, `--quiet`,
     `--porcelain`, `--no-follow-tags`, `--no-recurse-submodules`. Clusters
     (`-uv`) and abbreviations aren't accepted.
   - The only global option is `-C <path>`. Any other (`-c`, `--config-env`,
     `--git-dir`, `--work-tree`, `--namespace`, …) is outside the form.
   - There is exactly one `<remote>`, then at least one refspec.
   - Each refspec has a non-empty `src`, a `:`, and a non-empty `dst`, with
     no leading `+` and no `*` anywhere.
   - `dst`, normalized by stripping leading `refs/heads/` and `heads/`
     repeatedly (as `hostcli._branch_name` does), is not in the protected set
     and is not `HEAD` or `@`.
   With an explicit `dst`, git ignores `remote.*.push`, `push.default` and
   `branch.*`, and mirror config refuses refspecs, so the destination is
   exactly what's written. The hook runs no git and reads no git config.
3. **Every other push is denied:** no refspec, a `src` with no `:dst`,
   `HEAD`/`@` alone, `-f`/`--force*`, `--mirror`, `--all`, `--branches`,
   `--tags`, `--delete`, `-o`/`--push-option`, `--repo`, `--exec`/
   `--receive-pack`, `--recurse-submodules=…`, `--no-verify`, any other
   option, cluster or abbreviation, and any global option except `-C`.
4. **Fallback for hidden pushes.** If the raw command contains the word
   `git` and, later, the word `push` (whole words), each such `push` must be
   accounted for. It is accounted for when it is the subcommand of a push
   that R1 parsed, or when it sits inside the `-m`/`--message` value of a
   parsed `git commit` or `git tag`. Any other `push` denies the command.
   This catches `sh -c '…'`, `eval "…"`, `g=git; $g push …`,
   `git rebase --exec 'git push …'` and `git submodule foreach '…push…'`.
5. **Config overrides.** Deny any git invocation whose `-c` or
   `--config-env` sets `alias.*` or `push.pushOption`, compared
   case-insensitively as git does. (On a push, any `-c` is already outside
   R2.) Also deny a command that contains a git invocation and assigns any
   `GIT_CONFIG*` variable: inline, through `env`, or with an earlier `export`
   in the same command.
6. **Config writes.** Deny `git config` invocations that write
   `remote.<r>.push`, `remote.<r>.mirror`, `push.pushOption`, `alias.*`,
   `include.*` or `includeIf.*`. This covers every form (`git config <key>
   <value>`, `set`, `--add`, `--replace-all`) and every target (`--file`,
   `--global`, `--local`, `--worktree`, `--system`). Keys are compared
   case-insensitively. Reads (`--get*`, `-l`/`--list`, `get`, `list`) and
   removals (`--unset*`, `unset`) are allowed.
7. **Git config files.** Deny Edit, Write, MultiEdit and NotebookEdit of
   `.git/config`, `.git/config.worktree`, `.git/worktrees/*/config.worktree`,
   `~/.gitconfig` and `~/.config/git/config` (or under `$XDG_CONFIG_HOME`).
   Also deny shell commands that match the existing `SHELL_WRITE` pattern and
   name one of those paths. Without this rule, an alias or push option
   written straight into config (`git p`) would get around R2 and R6.
8. **Deny reasons** say which rule matched and show the allowed form:
   `git push origin refs/heads/<task-branch>:refs/heads/<task-branch>`, or
   `yanf forge open <task>`. A reason from the fallback also says to use the
   Grep tool to search text, and `git commit -F <file>` for messages.
9. **The push checks fail closed.** R1–R7 run on every Bash command whose
   text contains `git`. Any exception inside them denies that call and appends
   the traceback to `.yanf/cache/hook-errors.log`. The rest of the hook keeps
   the documented fail-open contract (docs/cli.md); a command without `git`
   never reaches the push checks.

### B. Evidence can't be forged by hand
10. **Protect the binding.** For all agents and the main conversation, the
    hook denies:
    - Edit, Write, MultiEdit and NotebookEdit of any
      `.yanf/**/updates/*/check.json`, creation included;
    - edits to `.yanf/**/updates/*/verify*.md` whose new text adds, removes
      or changes a frontmatter `commit:` value. The old and new text are
      compared the way `approvals()` compares APPROVAL_LINE matches, so an
      edit that keeps `commit:` as it is passes;
    - shell commands that match `SHELL_WRITE`, mention `.yanf`, and mention
      `check.json` or `commit:`, extending the existing approval-field rule.

    `yanf check` and `yanf review record` write these files themselves, and
    those writes aren't hooked.

### C. Verify is bound to the commit it reviewed (I-010, I-011)
A "git project" is one whose root (`config.root`) contains `.git`. Outside a
git project nothing below adds a refusal, and the new fields are null: there's
no commit to bind and nothing for yanf to push.

11. **Check evidence records the commit.** `yanf check --task T` adds three
    fields to `check.json`, all read before the checks run:
    - `head`: the full sha of `HEAD` in the directory the checks ran in;
    - `branch`: the checked-out branch, or null if HEAD is detached;
    - `clean`: true when `git status --porcelain` is empty, the same test as
      `worktree.is_clean`, untracked files included.

    If `HEAD` differs after the run, `head` is null. `yanf check` without
    `--task` is unchanged.
12. **PASS records the commit.** In a git project,
    `yanf review record T --verdict PASS`:
    - reads the tip of `refs/heads/<branch>` in the control checkout. A
      missing branch → `no-branch`; git failing → `git`;
    - refuses `dirty` if the task's worktree exists and isn't clean;
    - refuses `not-checked` unless `check.json` has `head` equal to the tip
      and `clean: true`. The message names both shas and says to run
      `yanf check --task T` again. `--allow-unchecked` (people only; the hook
      already denies it to agents) skips only this check, and is recorded as
      today. It doesn't skip `dirty`, `no-branch` or `git`;
    - writes `commit: <full sha of the tip>` to the report's frontmatter.

    A FAIL report also records `commit` when the tip resolves. A FAIL is never
    refused because the commit is stale or missing.
13. **`in-pr` needs the verified commit, locally and on origin.** In a git
    project, the `in-pr` precondition (`lifecycle._preconditions`) requires
    two things, checked in this order:
    - **Local tip:** the PASS report's `commit` (V) equals the current tip of
      `refs/heads/<branch>`. A report with no `commit` (made before this
      change) or a different tip → `not-verified`. The message names V (or
      "none recorded") and the tip, and gives the way back:
      `yanf advance T in-progress`, `yanf check --task T`,
      `yanf advance T in-verify`, then verify again. A missing branch →
      `no-branch`; git failing → `git`.
    - **Origin:** after the local check passes, `origin`'s branch, read with
      `git ls-remote origin refs/heads/<branch>` through `hostcli.run`, is
      absent, equal to V, or an ancestor of V (an earlier verified push of
      the same branch, e.g. the first `forge open` before review fixes),
      checked locally with `git merge-base --is-ancestor O V`. Any other sha,
      including one not present locally, → `not-verified`, naming it. A
      project with no `origin` remote counts as absent. (Amended by the
      owner in chat, 2026-12-03: "amend R14"; strict equality deadlocked a
      PR after its first round of review fixes.) `auth`,
      `unreachable` and `rate-limited` refuse with those codes and change
      nothing.

    This covers `yanf advance T in-pr` and `yanf forge open`, where it runs
    at step 2. A stale local tip is refused before any host call.
14. **`forge open` pushes the verified commit itself.** The push of the
    task's own branch sends V (`<V>:refs/heads/<branch>`), not whatever the
    branch points to at push time, so a commit added between the
    precondition and the push is never sent. Every other guard of
    `hostcli.push` stays: no force, no tags, no submodules, cleared push
    options, the origin URL pin. Because the push names a sha, `-u` no longer
    sets an upstream. Nothing in yanf reads the upstream (restack uses
    `refs/remotes/origin/<branch>`). The native-submit check that origin's
    branch is still at the pushed commit compares with V. Restack's pushes
    are unchanged.
15. **Ancestors are verified or already on origin.** Before `_send_ancestors`
    pushes an `in-pr` ancestor A (native stacking), it reads three shas:
    - L: A's local tip;
    - V: the `commit` on A's PASS report;
    - O: origin's current tip for A's branch, from `git ls-remote`. The
      remote-tracking ref isn't used, because it can be stale.

    It proceeds when L = V (push V) or L = O (nothing new to push).
    Otherwise it stops with `needs-person` naming A, L, V and O: A and the
    ancestors after it aren't pushed, and submit doesn't run. An ancestor
    with no report, or a report with no `commit`, proceeds only when L = O.
16. **Contracts and docs.**
    - The verify report gains an optional `commit` field, declared in
      `schemas.py` and not required, so archived and done reports stay valid.
    - `check.json` gains `head`, `branch` and `clean`.
    - docs/cli.md is updated: the hooks table (the allowed push form, the
      config and evidence rules, fail-closed push checks), `review record`
      and its refusals, the `not-verified` meaning, and "What `yanf forge`
      pushes".
    - design.md §8's Merge row names the allowlist.
    - No new commands, flags, statuses, transitions or error codes.

## Acceptance Criteria
Hook cases run through `hooks.handle` in a test project with
`base_branch = "develop"` in `yanf.toml`, as the main conversation and as
`yanf-sdlc:implementer`, with the same result for both.

- [ ] Allowed: `git push origin refs/heads/yanf/login/T-001:refs/heads/yanf/login/T-001`, `git push -u origin HEAD:yanf/login/T-001`, `git -C /x push -n --porcelain origin a:refs/heads/a`, `git push --no-follow-tags --no-recurse-submodules -q origin a:a b:b`.
- [ ] Denied (destinations): `git push origin heads/main`, `git push origin HEAD:heads/main`, `git push origin x:heads/develop`, `git push origin HEAD`, `git push origin @`, `git push`, `git push origin`, `git push -u origin yanf/login/T-001`, `git push origin :`, `git push origin :yanf/login/T-001`, `git push origin 'refs/heads/*:refs/heads/*'`, `git push origin +a:a`, `git push origin a:HEAD`.
- [ ] Denied (options): `git push -uf origin a:a`, `git push --mirr origin`, `git push --al origin`, `git push --branches origin`, `git push -o merge_request.merge_when_pipeline_succeeds origin a:a`, `git push -ofoo origin a:a`, `git push --push-option=x origin a:a`, `git push -uv origin a:a`, `git push --tags origin a:a`, `git push --receive-pack=x origin a:a`.
- [ ] Denied (global options): `git -c push.pushOption=x push origin a:a`, `git --config-env=push.pushOption=V push origin a:a`, `git --git-dir .git push origin a:a`, `git --work-tree . push origin a:a`, `git --namespace n push origin a:a`.
- [ ] Denied (detection): `true & git push origin main`, `env git push origin main`, `command git push origin main`, `nice git push origin main`, `echo x | xargs git push origin main`, `echo $(git push origin main)`, `` echo `git push origin main` ``, `{ git push origin main; }`, `(cd /tmp && git push origin main)`, `git status |& git push origin main`.
- [ ] Denied (fallback): `sh -c 'git push origin a:a'`, `bash -c "git push origin main"`, `eval "git push origin main"`, `g=git; $g push origin main`, `git rebase --exec 'git push origin main' develop`, `git status; echo push`, `grep -n "git push" docs/cli.md`.
- [ ] Allowed (fallback doesn't fire): `git commit -m "fix the git push hook"`, `git tag -a v1 -m "push rules"`, `git log --oneline`, `echo push; git status`, `ls`.
- [ ] Denied (config): `git -c alias.p='push origin x:main' p`, `git config alias.p 'push origin x:main'`, `git config remote.origin.push refs/heads/x:refs/heads/main`, `git config --add remote.origin.push x:main`, `git config set remote.up.mirror true`, `git config --global push.pushOption x`, `git config include.path /tmp/x`, `git config --file .git/config Remote.origin.Push x:main`, `GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=push.pushOption GIT_CONFIG_VALUE_0=x git push origin a:a`, `export GIT_CONFIG_PARAMETERS="'alias.p=push'"; git p`.
- [ ] Allowed (config): `git config --get-all remote.origin.push`, `git config --unset remote.origin.push`, `git config user.name X`, `git -c core.pager=cat log`.
- [ ] Denied (config files): Write to `<root>/.git/config`, Edit of `<root>/.git/worktrees/T-001/config.worktree`, Write to `~/.gitconfig`, `echo '[alias] p = push' >> .git/config`. Allowed: `cat .git/config`.
- [ ] Every push deny reason contains `refs/heads/<task-branch>:refs/heads/<task-branch>` or `yanf forge open`, and fallback reasons mention the Grep tool and `git commit -F`.
- [ ] Today's `test_git_push_rules` deny assertions all still deny. Its one allow, `git push -u origin yanf/login/T-001`, becomes a deny (no explicit `dst`), and the test is updated to say so.
- [ ] With the push check patched to raise, `git push origin a:a` and `git status` are denied and a traceback is appended to `.yanf/cache/hook-errors.log`; `ls` is allowed. With the Edit check patched to raise, an Edit is still allowed and logged (contract unchanged).
- [ ] With `subprocess.run` and `subprocess.Popen` patched to raise, every Bash hook case above gives the same decision: the hook runs no git.
- [ ] Denied: Write of `.yanf/epics/login/updates/T-001/check.json` (existing and new); an Edit of `.yanf/epics/login/updates/T-001/verify.md` that changes `commit:`; a Write that creates `verify.md` with a `commit:` line; `echo '{"ok": true}' > .yanf/epics/login/updates/T-001/check.json`; `sed -i 's/commit: a/commit: b/' .yanf/epics/login/updates/T-001/verify.md`. Allowed: an Edit of that report's Summary that leaves `commit:` as is.
- [ ] After `yanf check --task T-001`, `check.json` has `head` equal to `git rev-parse HEAD` in the worktree, `branch` `yanf/login/T-001` and `clean: true`; with an untracked file in the worktree, `clean` is false.
- [ ] A commit made after `yanf check --task T-001` makes `yanf review record T-001 --verdict PASS` fail with `not-checked` and both shas in the message. Re-running the check lets it record, and the report's `commit` equals the branch tip.
- [ ] Uncommitted changes in the worktree make PASS fail with `dirty`, with and without `--allow-unchecked`.
- [ ] PASS with `--allow-unchecked` and no `check.json` records `commit` and `unchecked: true`.
- [ ] FAIL is recorded on a stale check, with `commit` set.
- [ ] With the task's branch deleted, PASS fails with `no-branch`, and so does `yanf advance T-001 in-pr` on an existing PASS. With a `git` double failing `rev-parse`, both fail with `git`.
- [ ] A commit added after PASS makes `yanf advance T-001 in-pr` fail with `not-verified`, naming the verified sha and the tip, before any `ls-remote`. After in-progress, check, in-verify and a new PASS, the same advance succeeds.
- [ ] A PASS report with no `commit` field fails `in-pr` with `not-verified` and "none recorded" in a git project.
- [ ] With the local tip equal to the verified sha but origin's branch holding an extra commit (pushed directly), `in-pr` fails with `not-verified`, naming origin's sha. It succeeds when origin has no such branch, when origin equals the verified sha, when origin is an ancestor of the verified sha (re-entering in-pr after review fixes), and when there's no `origin` remote. Origin at a sha not present locally fails with `not-verified`.
- [ ] With an `ls-remote` double failing as unreachable, `in-pr` fails with `unreachable` and the task stays `in-verify`.
- [ ] In a project that isn't a git repository, PASS records `commit: null` and `in-pr` behaves as today. The existing non-git tests in test_task_contract_m3, test_tracker_common and test_packet_role pass unchanged.
- [ ] `yanf forge open` on a task with a commit after PASS fails with `not-verified`, with no push and no host call (preflight not run).
- [ ] `yanf forge open` with the branch moved between the precondition and the push (patched between steps) leaves origin's branch at the verified sha, not at the new tip.
- [ ] Native stacking: an ancestor whose local tip has a commit after its PASS, not on origin, gives `needs-person` naming the ancestor and its three shas. Submit doesn't run and the ancestor's branch isn't pushed.
- [ ] Native stacking: an ancestor whose local tip equals origin's (a restacked merge) proceeds, and one whose verified commit isn't on origin yet is pushed at that sha.
- [ ] Native stacking: an ancestor with no verify report proceeds when its local tip equals origin's, and gives `needs-person` when it doesn't.
- [ ] `yanf validate` reports no new errors on this repository's existing verify reports, which have no `commit`.

## Failure Behavior
- **False deny by the hook.** The allowlist denies forms that are safe today:
  `git push -u origin <branch>`, a bare `git push` on a task branch, a Bash
  `grep "git push"`, and `git log --grep push`. The cost is low:
  - agents normally push through `yanf forge`, whose guarded push isn't
    hooked;
  - people push from their own terminal, which the hook never sees;
  - an agent that must push directly uses the explicit form shown in the
    reason, which works from any directory and doesn't depend on config;
  - text searches go through the Grep tool, and commit messages that mention
    `git push` go through `-m` or `-F <file>`.

  No bypass flag is added.
- **False allow** is the bug. Anything outside the one form is denied,
  including forms nobody has thought of yet.
- **Bug in the push checks.** These checks fail closed (R9): an exception
  denies that Bash call and is logged. The impact is limited to commands that
  contain `git`, and a person can still run anything in their own terminal.
  The factory runs a released version (§11.1), so such a bug ships only in a
  release a person approved, and can be undone by going back to the previous
  release. Every other hook rule still fails open, as documented.
- **Bad input.** Unbalanced quotes fall back to whitespace splitting, as
  today. Whatever comes out still has to match the allowed form or be denied.
  A NUL byte or other characters that can't be parsed raise inside the push
  check, which denies (R9).
- **Stale verify** (commits after PASS on the task's branch, on origin, or on
  an ancestor): refused before any push (`not-verified`, or `needs-person`
  for an ancestor), with the shas and the steps back. Nothing is pushed.
- **Host outage while checking origin:** `auth`, `unreachable` or
  `rate-limited` (after hostcli's retries). The task doesn't move. Rerun
  later.
- **Reports from before this change** (no `commit`) count as not bound:
  - tasks in `in-verify` re-verify before `in-pr`;
  - ancestors already `in-pr` proceed only if their local branch matches
    origin;
  - this repository has no task in `in-verify` or `in-pr` today (11 done,
    1 blocked), so the cost here is nil;
  - other projects re-verify once.
- **Partial failure in `forge open`:** unchanged. A failure after the push
  leaves the task `in-verify`, and a rerun pushes the same verified sha (a
  no-op). If an ancestor is refused, ancestors before it stay pushed (they
  passed the check) and submit doesn't run.
- **Race** (a commit lands while `forge open` runs): only the verified sha is
  pushed; the new commit stays local.
- **Abuse:**
  - an agent can't supply the commit (it's read from git);
  - an agent can't edit `check.json` or a report's `commit:` with Edit or
    Write, or with the shell forms R10 detects;
  - an agent can't redirect a push through config (`-c`, env, `git config`,
    or editing a config file);
  - an agent can't hide a push from the hook behind a wrapper or in a string.

  The remaining gaps are listed in Out of Scope.

## Verification Plan
- **Unit (tests/test_hooks.py):** table-driven tests run every hook case in
  the Acceptance Criteria through `hooks.handle`, for the main conversation
  and for a subagent, including the fail-closed and no-subprocess cases.
- **Oracle check:** for each denied push in the I-005 corpus that git
  accepts, the test also runs `git push --dry-run --porcelain` against a local
  bare remote with `main` checked out, and asserts git would update `main` or
  the base branch. This proves each case is a real gap, and catches drift if
  git changes.
- **Command level (tests/helpers.py, in process):** the `check.json` fields,
  `review record` refusals and its `commit` field, both halves of the `in-pr`
  precondition (with an `ls-remote` double), and the non-git path.
- **Forge (tests/test_forge_open.py):** using the existing host doubles and
  bare `origin`: the stale-verify refusal (nothing run beyond the read-only
  set), the sha push, the race, and the four ancestor cases.
- **Keeping strangers out:** the tests cover each channel found that
  redirects or hides a push, or forges evidence. These include separators,
  wrappers, strings, options, global options, `-c`, env, `git config` writes,
  config files, and hand edits to `check.json` and `commit:`. They also
  assert that no argument lets a caller supply the verified commit.
- **Whole loop:** `yanf check` (validate, components and the full unittest
  suite) passes in each task's worktree, and `yanf validate` stays clean on
  this repository.
- **Review:** every task from this PRD is high risk under YANF's impact rule
  and gets the harness-engineer reviewer, plan approval and release approval
  (§8.1, §11.1).

## Out of Scope

- **Owner decision, 2026-12-03 (chat): "I think we're putting too much effort into per push controls - we'll disallow pushes to main and reset reviews on prs on changes".** The push hook is defense in depth, not the control. The control is server-side: branch protection that disallows pushes to `main`, and pull-request reviews dismissed when new commits arrive. Routes that attach config the hook can't see to an otherwise allowed push (a crafted repo's config, `git clone -c`, `init --template`, shell-built `GIT_CONFIG_*` names) are accepted residuals and tracked in I-016; no further per-push hardening is planned in this PRD.
- **I-012 (re-verify a child after a restack conflict resolution).** Left
  out because it is a second feature, not the false allow these gaps are
  about:
  - Re-verifying a task that's already `in-pr` needs a new transition or
    state. The schema allows `in-pr` to move only to `in-progress`, `done` or
    `discarded`.
  - The resolution goes to a pull request that is already open and still
    needs a person's review and merge approval.
  - Restack already limits a resolution to the conflicted files, using
    `git merge-tree`.

  R15 also stops `forge open` from carrying an unpushed resolution on an
  ancestor. I-012 stays open as its own item.
- **Commits pushed straight to an ancestor's branch on origin.** The
  allowlist still lets an agent push a task branch directly, and R15's
  L = O case accepts such commits on an ancestor's branch. They land on an
  already-open pull request that a person reviews and merges. For the task
  being opened, R13 does check origin.
- **Pushes outside the command text:** script files, Makefiles, interpreters
  calling git (`python -c` with `subprocess`, which the fallback catches only
  when `git` and `push` appear as words), and `GIT_*` variables already in
  the session's environment. The backstop is branch protection on `main`
  and the person's merge approval (§8).
- **Other forged evidence:** shell writes that `SHELL_WRITE` doesn't match
  (`cp`, `mv`, `git checkout -- <file>`), and edits to a report's `result:`.
  A hand-written report with no `commit` already fails `in-pr` in a git
  project. Worth its own intake item.
- **I-011's other bullets:** comparing gh's own stack before submit, refs
  outside heads and tags, `GH_REPO`, the host's missing head-repo fields.
- **Changing what's protected:** the set stays `main`, `master` and the base
  branch. Tags, other remotes and case variants of names aren't protected.
- **New bypass or override flags**, and changes to restack's pushes.
- **Flagging stale verify reports in `yanf next` or `yanf inbox`** before
  `in-pr` is tried.
- **Configuring branch protection on the host.**

## Open Questions
None.
