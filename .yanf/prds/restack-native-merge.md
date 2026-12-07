---
name: restack-native-merge
title: Restack after a native stack merges; merge by API is gated
status: approved
created: 2026-12-07T20:16:11Z
updated: 2026-12-07T20:24:39Z
approved_by: gmcnaught
approved_at: 2026-12-07T20:24:39Z
intake: I-030
approved_via: chat
approved_quote: "approved, plan the epic"
---

# PRD: Restack after a native stack merges; merge by API is gated

## Summary
Three fixes from the M3 scratch rerun (2026-12-07, intakes I-030, I-031 and
I-032), for owners who merge stacked pull requests on GitHub and for the
conductor that runs `yanf forge restack` afterwards. With native stacking,
GitHub restacks the remaining pull requests itself when one merges, so
restack stops treating the rewritten branch as a divergence and brings the
local branch level with origin instead. A dependent whose pull request merged
in the same step is moved to `done`. The merge hook also denies a merge made
through `gh api` or `glab api`. Why now: native stacking stays the default
(owner, chat 2026-12-07), and with it every merge of a stacked pull request
ends in a false `needs-person`; this is the last functional gap before M3's
done-when check passes.

## Problem
- **I-030.** After the bottom pull request of a native stack merges, GitHub
  rewrites each remaining branch onto the new base and retargets its pull
  request. `yanf forge restack` then moves the merged task to `done` and
  stops on the first dependent with `needs-person` ("has diverged from
  origin"). Evidence: yanf-scratch pull requests 9 and 10, gh-stack v0.3.0:
  after 9 merged, origin's `yanf/ab-files/T-004` went from 68e6c3d to
  157ed28 (a new commit on top of the merge commit) and pull request 10
  targeted `main` showing only `d.txt`. Nothing was pushed, but the owner
  is stopped after every stacked merge, and R7 of prd/forge-open-fixes
  (restack as chained: merge, push, retarget) describes work GitHub has
  already done.
- **I-031.** When a whole stack merges in one step (yanf-scratch pull
  requests 4 and 5, one merge commit on `main`), `yanf forge restack T-001`
  moves T-001 to `done` and exits 1 with `needs-person` for T-002 because its
  pull request "has already merged". `yanf forge restack T-002` then exits 0.
  Nothing was wrong; the first call reports an error and the owner has to
  find the second command.
- **I-032.** The merge gate is "a person merges". The Protect Main ruleset
  requires a pull request but zero approvals, so on YANF's own repository
  the only thing between an agent and a merge is the hook rule, which
  matches the `gh pr`, `gh stack` and `glab mr` merge commands only. A merge
  through `gh api` is not matched: one was run in the scratch repository
  (pull request 9, a PUT to `pulls/9/merge-async`, at the owner's direction
  after the owner's own `gh pr` merge attempt failed). That command fails on
  a stacked pull request (GraphQL: use the asynchronous merge API), and
  `docs/design.md` §7 names it as a merge command without saying so.

## Users
- **Owner (merges pull requests):** merges in GitHub's web or mobile app.
  After a merge they expect `yanf forge restack` to finish without asking
  them anything when GitHub has already restacked.
- **Conductor and agents:** run `yanf forge restack <task>` once
  `yanf forge status` reports `merged`. They can push task branches through
  `yanf forge`; they must not merge a pull request by any command, the host
  API included.
- **Who must not do what:** no agent merges. No `yanf` command moves a local
  branch to a commit that drops local work: the local move in R1 happens
  only when the local tip is a commit origin already had.

## Requirements
R1. **Host already restacked.** `yanf forge restack` records the sha of
  `refs/remotes/origin/<branch>` for every dependent it may touch before its
  first `git fetch`. For a dependent whose pull request is open, when after
  the fetch all of these hold:
  (a) the local branch has diverged from `origin/<branch>`;
  (b) the local tip equals that recorded pre-fetch sha, or the `commit` of
  the task's PASS verify report (the commit `forge open` sent to origin), so
  every local commit was on origin;
  (c) the dependent's worktree is clean (untracked files count as dirty);
  restack sets the local branch and worktree to `origin/<branch>` and then
  carries on with today's steps from that commit: it merges `origin/<onto>`
  when the branch lacks it, sends the branch to origin through the guard
  (unforced) when the local tip differs from origin, and retargets when the
  base isn't `onto`. When GitHub has already rewritten and retargeted, none
  of those steps does anything. The row gains `synced: true` and the old and
  new shas; its `status` is `synced` when nothing was sent or retargeted,
  else `restacked`. This applies to the GitHub driver whatever stacking
  preflight detects, and runs no `gh stack` command. Dependents stacked on
  that one are handled the same way, one by one.
R2. **Everything else is unchanged.** Diverged without (b) is `needs-person`
  as today, and the message names the local, pre-fetch and origin shas. A
  dirty worktree is caught where it is today (`_check_worktrees`, before the
  parent moves to `done`): exit 1, `dirty`, nothing changes. A dependent
  that hasn't diverged takes today's path. GitLab is unchanged.
R3. **Dependent already merged.** A dependent whose pull request is `merged`
  is checked with the test `restack <that dependent>` applies today (it
  merged into the base branch or the branch of a task it depends on). If it
  passes, the dependent is moved to `done` in the same call (row
  `status: "done"`), and its own dependents are restacked onto the new base,
  accepting a pull request base of the new base, the merged dependent's
  branch or the parent's branch. The call exits 0 when nothing else fails.
  A pull request closed without merging, or merged anywhere else, is
  `needs-person` as today.
R4. **Merge hook covers the host API.** The Bash hook rule that denies the
  `gh pr`, `gh stack` and `glab mr` merge commands also denies, with the
  same message: a command containing `gh api` and a path matching
  `pulls/<number>/merge` (which covers `merge-async`); `gh api graphql` with
  `mergePullRequest` or `enqueuePullRequest` in its text; and `glab api`
  with a path matching `merge_requests/<number>/merge`. No existing rule is
  loosened.
R5. **Docs and skills.** `docs/cli.md` (restack steps, codes, the row
  fields), `docs/design.md` §7 and §8, `plugins/yanf/skills/run/SKILL.md`
  and `plugins/yanf-sdlc/skills/open-pr/SKILL.md` describe R1 to R4, and
  say: GitHub restacks a native stack itself on merge; a stacked pull
  request is merged in GitHub's web or mobile app, the `gh pr` merge command
  fails on one, and merging one also merges the open pull requests below
  it. The "Evidence so far" paragraph in §7 records the 2026-12-06 and
  2026-12-07 scratch runs.
R6. **Superseded wording.** R7 of `.yanf/prds/forge-open-fixes.md` gains
  one sentence: "Superseded for a branch GitHub has rewritten by
  prd/restack-native-merge R1." Its restack acceptance criterion is left as
  it is. The M3 milestone row in `docs/design.md` §12 is marked done once
  the owner's check below passes.

## Acceptance Criteria
- [ ] Parent merged, dependent's pull request retargeted to `main`, origin's
  dependent branch rewritten onto `main`, local tip equal to the pre-fetch
  remote-tracking ref, clean worktree: `restack` exits 0, the parent is
  `done`, the dependent's local branch and worktree are at origin's commit,
  the row is `synced`, and no push and no retarget call was made.
- [ ] Same, but `refs/remotes/origin/<branch>` was already updated by an
  earlier fetch and the local tip is the verified commit: same result.
- [ ] Same as the first, but the local branch has one commit origin never
  had: exit 1, `needs-person`, the message names the shas, the local branch
  and worktree are unchanged, nothing is sent to origin.
- [ ] Same as the first, but the worktree has an uncommitted or untracked
  file: exit 1, `dirty`, the parent is still `in-pr`, nothing changes.
- [ ] Same as the first, but the pull request's base is still the parent's
  branch: the branch is synced, then retargeted; the row is `restacked` with
  `synced: true`, and nothing is sent to origin.
- [ ] Same as the first, but `main` gained a commit after the host's
  rewrite: the branch is synced, `origin/main` is merged in and the branch
  is sent to origin unforced; the row is `restacked` with `synced: true`.
- [ ] Three-task stack, bottom merged, both remaining branches rewritten by
  the host: one `restack` call syncs both and exits 0.
- [ ] Three-task stack, bottom merged, the second synced, the third with a
  local commit origin never had: the second stays synced, the third is
  `needs-person`, exit 1; a rerun reports the second `up-to-date`.
- [ ] Parent and dependent merged in one merge commit: one
  `restack <parent>` call exits 0 and both tasks are `done`.
- [ ] Dependent's pull request closed without merging: `needs-person`, as
  today.
- [ ] A dependent that hasn't diverged is restacked exactly as today: the
  existing restack tests pass unchanged, GitLab's included.
- [ ] After a sync, `yanf forge open` for a task stacked on the synced
  dependent accepts that dependent (local tip already on origin) and opens.
- [ ] The hook denies a `gh api` PUT to `repos/o/r/pulls/9/merge` and to
  `/repos/o/r/pulls/9/merge-async`, a `gh api graphql` call whose query
  holds `mergePullRequest` or `enqueuePullRequest`, and a `glab api` PUT to
  `projects/1/merge_requests/9/merge`.
- [ ] The hook still allows `gh api repos/o/r/pulls/9` and `gh pr view 9`.
  A `gh api` GET of `pulls/9/merge` (which only reads merge state) is
  denied too; that denial is accepted.
- [ ] `docs/cli.md`, `docs/design.md` §7 and §8 and the two skills state
  each of R1 to R4 and the three merge facts in R5; R7 of
  prd/forge-open-fixes carries the R6 sentence.
- [ ] `yanf check` passes within its budget.

## Failure Behavior
- `git fetch` fails, or the host can't be read: today's codes (`git`,
  `auth`, `unreachable`, `rate-limited`); nothing local moves.
- Setting the local branch to origin's commit fails or doesn't land on it:
  the branch is put back to its old tip and the result is `needs-person`
  naming the worktree; if it can't be put back, the message says so (as
  `_undo` does today).
- A sync that succeeded for one dependent and a refusal on the next: the
  first stays synced, the next and anything stacked on it are reported
  `skipped`, exit 1. A rerun is safe: a synced dependent is `up-to-date`.
- The parent was moved to `done` before a dependent was refused: it stays
  `done`, as today.
- Moving a merged dependent to `done` fails: its row is `failed` with the
  error, anything stacked on it is `skipped`, exit 1; a rerun tries again.
- Restack runs before GitHub has finished its own restack (the stacked
  merge is asynchronous): the dependent hasn't diverged, so today's path
  runs (merge, unforced send, retarget). Whether this window can be hit is
  not known; the owner's check records it, and a finding becomes an intake
  item.
- An agent tries a merge through the API: the hook denies the command with
  "Merging is for people…"; nothing reaches the host.
- A command that only mentions a merge endpoint in text (a commit message,
  an intake description) is also denied. That false denial already exists
  for the three merge commands and is accepted; the person or agent
  rewords.

## Verification Plan
- Unit tests in `tests/test_forge_restack.py` against a real bare origin
  with the fake `gh`: a helper rewrites the dependent's origin branch onto
  the new base (a rebase done in a scratch clone and force-pushed to the
  bare origin, standing in for GitHub) and the fake reports the retargeted
  base. One test per acceptance criterion above; each refusal test asserts
  the local sha, the worktree and the recorded calls (no push, no retarget).
- Hook tests: the denied and allowed commands above as a table, through
  `hooks.handle`.
- The harness-engineer reviews the hook change and the restack change
  (impact rules route both).
- Owner's check in the scratch repository with gh-stack installed: (1) open
  a two-task native stack, merge the bottom pull request in GitHub's app,
  run `yanf forge restack <bottom>`: exit 0, dependent `synced`, `git
  status` in its worktree clean and level with origin; (2) open another
  two-task stack, merge the top pull request (which merges both), run
  `yanf forge restack <bottom>`: exit 0, both `done`. In (1), run restack
  as soon as `yanf forge status` reports `merged` and note whether GitHub's
  rewrite had already landed.
- A stranger is kept out as today: restack makes no push in the new path,
  and the merge deny covers the API forms.

## Out of Scope
- Denying merges made by other means (`curl` with a token, a script file,
  the web session). The server-side control is the repository's ruleset.
- Narrowing the merge rule so text that only mentions a merge command is
  allowed (the false denials in I-032). It needs command parsing; accepted.
- Checking that the host's rewritten commit carries the same change as the
  verified commit. The person reviewing the pull request sees the diff.
  After a sync the verify report's commit is no longer the branch's tip, so
  rerunning `yanf forge open` on the synced task itself returns
  `not-verified`; it is already `in-pr` and needs no rerun.
- Proving that a merged dependent's commits reached the base branch, beyond
  the base test restack applies today.
- Updating gh's local stack record after a merge, `gh stack sync`, or any
  other `gh stack` command in restack.
- A preflight or readiness check that the base branch is protected
  (planned separately).
- GitLab native stacking.
- The other follow-ups in I-029.

## Open Questions
None
