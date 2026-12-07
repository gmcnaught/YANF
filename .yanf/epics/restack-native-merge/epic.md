---
name: restack-native-merge
title: Restack after a native stack merges; merge by API is gated
prd: restack-native-merge
status: in-progress
created: 2026-12-07T20:26:03Z
updated: 2026-12-07T20:31:34Z
tracker_ref:
---

# Epic: Restack after a native stack merges; merge by API is gated

## Overview
Delivers prd/restack-native-merge (I-030, I-031, I-032), R1 to R6, in four
tasks. Kept small at the owner's direction (chat 2026-12-07): no
requirement beyond the PRD.

- **T-044** (R1, R2): restack syncs a dependent whose origin branch GitHub
  already rewrote, when every local commit was on origin and the worktree
  is clean. High risk: it moves a local branch.
- **T-045** (R3): a dependent whose pull request already merged is moved to
  `done` in the same call. Conflicts with T-044 (same files); either first.
- **T-046** (R4): the merge hook rule also denies `gh api` / `glab api`
  merges. Independent of the others.
- **T-047** (R5, R6): docs, the run and open-pr skills, and the one
  sentence in prd/forge-open-fixes R7. Last; role `skill-author`.

The harness engineer reviews T-044 and T-046 in verify (PRD Verification
Plan); T-046 is routed there by the hooks.py impact rule, T-044 is not, so
the verifier adds it.

## Approach
**Where the sync sits (T-044).** `run` records the sha of
`refs/remotes/origin/<branch>` for every dependent `_descendants` returns,
right after `_check_worktrees` and before any `git fetch` (linked worktrees
share `refs/remotes`, so the first dependent's fetch moves every later
dependent's ref). `_Restack` carries that map. In `_one`, after the fetch,
the sync is tried before `_catch_up`: local and origin diverged (neither an
ancestor of the other), local tip equal to the recorded sha or to
`lifecycle.verified_commit(repo, child)`, worktree clean (untracked files
count). Then the branch and worktree are set to `origin/<branch>`, and the
rest of `_one` runs unchanged from that commit (merge `origin/<onto>` if
missing, unforced `hostcli.push` if the tip differs from origin, retarget if
the base isn't `onto`). Diverged without the sha match falls through to
`_catch_up`'s existing `needs-person`, whose message gains the three shas.
No driver, preflight, `gh stack` or GitLab change.

**Merged dependent (T-045).** `_one` today raises `needs-person` for any
non-open dependent. A `merged` one gets the parent's checks instead
(`_check_own_pr`, base in `_expected_bases(repo, child)`), is advanced to
`done` (`lifecycle.advance`), and its children are walked with `onto` = the
new base and `bases` = {new base, the merged dependent's branch, the
parent's branch}. Closed, or merged elsewhere: `needs-person` as today.

**Hook (T-046).** Extend the existing merge entry in `hooks.BASH_RULES`
(same message) or add entries with the identical message; no new hook
mechanism and no change to the other rules.

**Reuse:** `_descendants`, `_check_worktrees`, `_rev`, `_is_ancestor`,
`_undo` (its put-back-and-verify logic is the model for undoing a failed
sync), `worktree.is_clean`, `lifecycle.verified_commit`,
`lifecycle.advance`, `_expected_bases`, `_check_own_pr`, `_skip_below`.

**ADR: sync is a precondition check in restack, not a driver capability.**
*Context:* R1 applies to GitHub whatever preflight detects and runs no
`gh stack` command. *Decision:* the sync lives in `restack.py` and is
host-neutral in code; it can only trigger when origin's branch was
rewritten under a local tip origin already had. *Alternatives:* a driver
flag like `restack_native_chained` (adds a declaration for behaviour that
is pure git); calling `gh stack sync` (rewrites branches; out of scope).
*Consequences:* without a host check, a GitLab dependent whose origin
branch someone rewrote would also sync, and R2 says GitLab is unchanged.
T-044 gates the sync on `driver.name == "github"` and adds one GitLab test
showing `needs-person` as today. This departs from forge-open-fixes' ADR
(declare host behaviour on the driver, don't name the host) on purpose:
the sync describes what GitHub itself does on merge, not a YANF driver
capability, and a declaration would put the driver files in scope for one
boolean. `restack_native_chained` is not reused: it means something else.

**Damage limits (T-044).** The local move happens only when the local tip
is a commit origin had (pre-fetch ref or the verified commit that `forge
open` sent), the worktree is clean, and `_check_worktrees` already passed.
A move that fails or lands elsewhere is put back to the old tip and
verified, else `needs-person` says it couldn't be. Nothing new is sent to
origin by the sync itself. Rollback: revert T-044; restack returns to
`needs-person` for a rewritten branch (today's behaviour). No setting or
flag.

**Out of this epic:** the §12 M3 row is marked done by the owner after the
scratch check (PRD Verification Plan), not by T-047, because no task can
observe that check.

## Contracts
Implementers may not change these; a change needs its own task.

- `tests/test_hooks.py`'s existing assertions, `tests/test_hooks_push.py`,
  `tests/test_hooks_gitconfig.py` and `tests/test_hooks_evidence.py` pass
  unchanged. Only T-046 edits `hooks.py`; no task edits `hooks/hooks.json`.
- Existing tests in `tests/test_forge_restack.py` pass unchanged, GitLab's
  included, with one named exception:
  `RestackNativeGitHubTest.test_rewritten_remote_branch_needs_a_person`
  describes exactly the case R1 changes; T-044 replaces it with the sync
  test and keeps a needs-person variant where the local tip has a commit
  origin never had.
- Row dicts of non-synced dependents keep today's exact keys (`synced`,
  `synced_from`, `synced_to` appear only on synced rows), so existing
  exact-row assertions stay valid.
- No `git push` made by `yanf forge` carries `--force*` or a `+` refspec,
  or targets the base branch. Restack runs no `gh stack` command.
- The output contract: `{ok, data, errors, next}`; exit 0 ok, 1 expected
  failure, 2 usage/environment. `restack.json` and the `restack-conflict`
  inbox item are unchanged.
- `cli.COMMANDS` equals `components.KNOWN_SCRIPTS` (no command is added).
- `python3 -m unittest discover -s tests` passes within `[feedback]
  budget_seconds`; the doubles stay `/bin/sh` scripts with no network.
