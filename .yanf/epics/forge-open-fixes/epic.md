---
name: forge-open-fixes
title: "Forge open: create the native stack, failures reach the inbox"
prd: forge-open-fixes
status: in-progress
created: 2026-12-06T23:56:19Z
updated: 2026-12-07T00:16:22Z
tracker_ref:
---

# Epic: Forge open: create the native stack, failures reach the inbox

## Overview
Delivers prd/forge-open-fixes (I-026, I-027), R1 to R12. Three tracks:

- **Native open (I-026), one stack of branches:** T-037 (readiness: the test
  doubles record each call's working directory, can answer by directory and
  can run a side effect) → T-038 (the GitHub driver declares `gh stack
  view/init/add`, submits with `--auto --open`, and can edit a pull
  request's title and body) → T-041 (`forge open` puts the branch into a
  stack, verifies it and guards local refs: R1, R2, R3, R5) → T-042 (submit
  exit 9 falls back to `gh pr create`; the title and body are set: R4).
- **Open failures reach a person (I-027):** T-039 writes the `open.json`
  note, adds the `open-failed` inbox item and holds the ship action in
  `yanf next` (R8 to R10).
- **Restack on GitHub with native stacking:** T-040 runs the chained
  restack instead of refusing (R7).
- **T-043** last: `docs/cli.md`, `docs/design.md` §5 and §7, the open-pr
  and run skills, and the M3 PRD wording (R11, R12).

Every task but T-037 and T-043 is rated high: each changes which host
commands `yanf forge` runs, where it runs them, or what `yanf next` offers.
Each needs a person's plan approval, and the harness engineer reviews every
task in verify (the PRD's Verification Plan), including T-037 and T-043.

## Approach
**Order inside `forge open` (native, GitHub), after T-041 and T-042.**
Steps 1 to 6 are unchanged (local refusals, preflight, ancestor checks,
the guarded push of V). Then: send the checked ancestors
(`_send_ancestors`, unchanged) → snapshot every remote's refs
(`_remote_refs`, moved here from just before submit) → make sure the task's
worktree exists → R1 `view` → R2 `init` or `add` (each wrapped in the local
ref guard) → R3 `view` and compare with the chain → R4 submit (exit 9:
chained `gh pr create`) → compare the remote snapshot (also in a `finally`
covering R1 to R4) → origin's branch still at V → find the pull request →
check every stack pull request's base (`view_pr` on each `in-pr`
ancestor's and the task's own; each must equal `lifecycle.stack_base`) →
set the task's title and body → record `pr` → advance. Chained stacking
and GitLab keep today's path.

**Stale stack records.** After a restack (T-040), gh-stack's local record
still lists the merged branch, possibly as `isMerged: false`, and `gh stack
submit` "updates base branches for existing PRs" from that record. A
retarget is a host write, not a ref, so the remote-ref comparison can't see
it. Two checks cover it: T-041's stack check counts a missing or non-bool
`isMerged` as unmerged and refuses a stack that lists a `done` task's
branch as unmerged (naming it); T-042 reads every stack pull request's base
after submit and refuses (`needs-person`, nothing recorded) when one isn't
where `lifecycle.stack_base` says.

**ADR: declared driver methods for each `gh stack` call.** *Context:*
`run_native` runs only declared, non-rewriting `NativeCommand`s with fixed
argv and raises on any non-zero exit; R1 to R4 need branch arguments and
the exit codes (2, 5, 8, 9). *Decision:* T-038 declares `view`, `init` and
`add` as `NativeCommand`s with a `pushes` flag and a `note`, and adds
`stack_view()`, `stack_init(base, branches)`, `stack_add(branch)` and
`stack_submit()` to `GitHubDriver`. Each goes through the same declaration
guard, validates every branch with `check_branch`, and returns the
`hostcli.Completed` (exit code included) instead of raising. *Alternatives:*
open.py building argv and calling `hostcli.run` (bypasses the declaration
guard the PRD keeps, R6); `run_native(cmd, *args)` with free arguments (a
caller could pass any flag). *Consequences:* `forge preflight`'s `native`
object gains `view`, `init` and `add` on GitHub and `note`/`pushes` on
every entry; `run_native` keeps its behaviour for existing callers.

**ADR: the open note is written at `open.run`'s boundary.** *Context:* R8
names failure codes, not places; T-041 and T-042 add new `needs-person`
paths. *Decision:* T-039 wraps `open.run`: any `YanfFail` whose code is in
the R8 set writes `updates/T-NNN/open.json`, any successful result deletes
it. *Alternatives:* writing the note at each raise (every new path would
have to remember it). *Consequences:* T-041 and T-042 get notes for their
failures without code of their own; T-039 conflicts with them only in
open.py's entry point.

**ADR: restack's native behaviour is a driver declaration.** *Context:*
R7 changes GitHub only; GitLab stays `needs-person`. *Decision:* T-040 adds
a class attribute on each driver saying whether restack, with native
stacking available, runs the chained restack (`github`: yes, `gitlab`:
no); `restack.run` reads it instead of naming a host. *Alternatives:*
`driver.name == "github"` in restack.py. *Consequences:* T-040 edits the
driver files too, so it conflicts with T-038.

**Reuse, not new code:** `_stack_ancestors` (chain, reversed to bottom
first), `_check_ancestors`/`_send_ancestors`, `_remote_refs`/`_moved`,
`worktree.create` (recreates a missing worktree on its existing branch;
refuses `worktree-mismatch`), `lifecycle.stack_base`, `packet.pr_body` and
`fit`, `hostcli.redact`, and inbox.py's `_restack_item` as the model for
`_open_failed_item`. No `config.py` change: there is no setting to choose
native or chained. No `schemas.py` change: `open.json` is a JSON note like
`restack.json` and `check.json`, documented in design §5 (T-043).

**Observed while planning (gh-stack v0.3.0, local repo, no remote):**
`gh stack view --json` returns `{"trunk", "currentBranch", "branches":
[{"name", "base", "isCurrent", "isMerged", "isQueued", "needsRebase"}]}`.
R3's "branches that aren't merged" reads `isMerged`. `gh stack submit
--help`: "With --auto, new PRs are created as drafts unless you pass
--open"; submit also "updates base branches for existing PRs".

**Damage limits for the high-risk tasks.** Nothing new in `forge open`
runs without native stacking available (`gh stack --help` and a
first-party extension), so a person turns the native open path (T-038,
T-041, T-042) off by removing the extension; open then takes the chained
path (tested today). Every YANF push still goes through `hostcli.push`.
`init`/`add` never run in the control checkout, and any local branch or
worktree change around them stops the run before submit. Every remote ref
is compared before R2 and after submit or a failure, and every stack pull
request's base after submit.

**Rollback.** T-042 builds on T-041, so revert T-042 before T-041 (and
both before T-038). T-039 reverts on its own (leftover `open.json` files
are then ignored; delete them). T-040 doesn't switch off with the
extension: without the extension restack already takes the chained path
T-040 extends to native, so its only rollback is a revert, which restores
`needs-person` for native restack on GitHub.

**Owner check (PRD Verification Plan, extended).** In the M3 scratch
repository with the extension installed, three tasks T-001 ← T-002 ←
T-003: `forge open T-001` (by `init`), `forge open T-002` (by `add`);
merge T-001's pull request with a merge commit; `forge restack T-001`
(T-002 targets `main` with only its own commits); then `forge open T-003`
(by `add` onto T-002, with T-001's branch stale in the local record). Its
pull request targets T-002's branch, T-002's still targets `main`, or the
run stops with `needs-person` naming the stale branch or the moved base.
Any other result comes back as an intake.

## Contracts
Implementers may not change these; a change needs its own task.

- `tests/test_hooks.py`, `tests/test_hooks_push.py` and
  `tests/test_hooks_gitconfig.py` are unchanged and pass; no task edits
  `hooks.py` or `hooks/hooks.json`. Merges and force pushes stay denied.
- No `git push` made by `yanf forge` carries `--force*` or a `+` refspec,
  or targets the base branch (asserted through the `git` double).
- `yanf forge` runs only these `gh stack` commands: `--help`, `view
  --json`, `init --base <base> <branches…>`, `add <branch>`, `submit --auto
  --open`. Never `sync`, `rebase`, `modify`, `merge`, `push`, `unstack` or
  `link`; never `gh pr merge`. Tests assert the absence. Every test
  assertion about whether submit ran (positive or negative) matches by
  prefix (`c[:2] == ["stack", "submit"]`, one helper in
  `tests/test_forge_open.py`), never by exact argv, so a changed flag
  can't make a "submit didn't run" assertion pass vacuously.
- The output contract: every `yanf forge …` returns a `Result`; with
  `--json` exactly `{ok, data, errors, next}`; exit 1 for expected failures
  (`needs-person`, `host-error`, `push-failed`, `unsafe-push`,
  `restack-conflict`, …), exit 2 for usage or a missing CLI.
  `yanf next --json`'s `data` stays a list of actions.
- Chained `forge open` and `forge restack` on both hosts behave as today:
  the existing tests in `tests/test_forge_open.py` and
  `tests/test_forge_restack.py` keep passing, except the assertions the
  PRD changes (the submit argv in T-038; GitHub native restack in T-040),
  each named in its task.
- `restack.json` and the `restack-conflict` inbox item are unchanged.
- The sentinel `ghp_TESTSENTINEL` and URL credentials never appear under
  `.yanf/` (notes included) or in `.yanf/log.jsonl`.
- `cli.COMMANDS` equals `components.KNOWN_SCRIPTS` (no command is added).
- The suite passes (`python3 -m unittest discover -s tests`) within
  `[feedback] budget_seconds = 120`, the suite ledger shows no lost test,
  and the doubles stay `/bin/sh` scripts with no network access.
