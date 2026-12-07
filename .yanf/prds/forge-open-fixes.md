---
name: forge-open-fixes
title: "Forge open: create the native stack, failures reach the inbox"
status: approved
created: 2026-12-06T21:26:13Z
updated: 2026-12-06T23:51:49Z
approved_by: gmcnaught
approved_at: 2026-12-06T23:51:49Z
intake: I-026
approved_via: chat
approved_quote: yanf gate approve
---

# PRD: Forge open: create the native stack, failures reach the inbox

## Summary
Two fixes from the owner's M3 scratch-repo check (2026-12-06), from intakes
I-026 and I-027. First, when native stacking is available, `yanf forge open`
puts the task's branch into a `gh stack` itself (initialising the stack, or
adding the branch on top of the one its prerequisite is in) before it
submits, so a branch YANF made can be opened natively. Second, an `open`
that fails in a way only a person can fix leaves a note that `yanf inbox`
shows, and `yanf next` stops offering the action that will fail again.
Owner's decisions in chat, 2026-12-06: "fix I-026 I-027"; no opt-in setting;
when native stacking is available, initialise the stack if one doesn't exist.

## Problem
- **I-026.** With GitHub's `gh-stack` extension installed, preflight reports
  `stacking: native`, so `forge open T-001` pushed the verified commit and
  ran `gh stack submit`, which failed: "not part of a stack". YANF never
  creates a gh stack, so every rerun fails the same way. Bare
  `gh stack submit` also can't run without a terminal (it needs `--auto`),
  and YANF's docs call it non-rewriting although it pushes with
  `--force-with-lease`.
- **I-027.** After that failure, `yanf status` and `yanf inbox` showed 0
  items, and `yanf next` still offered the same ship action. Only
  `restack-conflict` reaches the inbox today.

Evidence for the design, from runs of gh-stack v0.3.0 on 2026-12-06 in
throwaway repositories (local bare remote, branches `a` from `main` and `b`
from `a`, in one checkout and in separate worktrees). In every run no local
or remote branch sha changed and the repository's git config was unchanged;
only the `gh-stack` file in git's common directory was written.

| Command | Where | Result |
|---|---|---|
| `gh stack view --json` | on a branch in no stack | exit 2 |
| `gh stack view --json` | on any branch of a stack, any worktree | exit 0; `trunk`, `branches[].name` bottom to top |
| `gh stack init --base main a` | a's worktree | exit 0, stack `main ← a` |
| `gh stack init --base main a b` | b's worktree, none stacked | exit 0, stack `main ← a ← b` |
| `gh stack init --base main a b` | `a` already stacked | exit 5, nothing changed |
| `gh stack init --base a b` | `a` already stacked | exit 0, but a second stack with trunk `a` (wrong) |
| `gh stack add b` (b exists) | a's worktree, `a` the top | exit 0, "Adopted existing branch", stack `main ← a ← b`, `b`'s base recorded as `a`'s tip |
| `gh stack add b` | b's worktree (`b` in no stack) | exit 2 |
| `gh stack add c` | a's worktree, `a` not the top | exit 5 |
| `gh stack add b` | control checkout on `main`, `b` checked out nowhere | exit 0, but the control checkout is switched to `b` |
| `gh stack init --base main a b` | a checkout where `b` is checked out nowhere | exit 0, but that checkout is switched to `b` |
| `gh stack unstack --local`, then `init` with `a b` | a's worktree | works, but it deletes the stack record first; not used |

`add` and `init` leave a checkout alone when the branch they would switch to
is checked out in another worktree. `add` does not check that the branch
descends from the top of the stack. `gh stack submit` was not run (it needs
GitHub); its flags and push behaviour are from its help and README.

## Users
- **Owners** install or remove the `gh-stack` extension; that alone selects
  native or chained. They see a stuck `open` in `yanf inbox`.
- **The conductor and agents** run `yanf forge open` and follow `yanf next`.
  They never run `gh stack` themselves, and `yanf forge` runs only the
  `gh stack` commands named in R1 to R4: never `sync`, `rebase`, `modify`,
  `merge`, `push`, `unstack` or `link`.

## Requirements
R1. **Membership check.** With native stacking (GitHub), after the existing
  ancestor checks and the guarded push of the verified commit, `open` runs
  `gh stack view --json` in the task's worktree. Exit 0 with the task's
  branch in `branches`: go to R3. Exit 2: go to R2. Any other exit:
  `host-error` with the exit code and gh's message.
R2. **Create or extend the stack.** The chain is the branches of the task's
  `in-pr` ancestors (`_stack_ancestors`, bottom first) and then the task's
  branch; the stack base is the project's base branch.
  - No ancestor: `gh stack init --base <base> <branch>` in the task's
    worktree.
  - Ancestors, none of them in a stack (`view` in each one's worktree exits
    2): `gh stack init --base <base> <chain>` in the task's worktree.
  - The nearest ancestor is the top of a stack that R3 would accept for it:
    `gh stack add <branch>` in that ancestor's worktree.
  - Anything else (some ancestors stacked and others not, the nearest
    ancestor not the top): `needs-person`, naming the stack and the chain.
  `init` and `add` run only in a worktree checked out on the branch named
  above (a missing worktree is recreated on its existing branch, as restack
  does); if that can't be had, `needs-person`. They never run in the control
  checkout. A non-zero exit from `init` or `add` is `needs-person` with the
  exit code, except exit 8 (stack file locked), which is `host-error`
  saying to rerun.
R3. **Verify before submit.** `gh stack view --json` in the task's worktree
  must show: trunk is the project's base branch; the task's branch is the
  top; the branches below it that aren't merged are exactly the chain's
  ancestors, in order. Otherwise `needs-person`, and submit doesn't run.
R4. **Submit.** `open` runs `gh stack submit --auto --open` in the task's
  worktree. Exit 9 (stacked pull requests not enabled on the repository):
  `open` creates the pull request with `gh pr create` against the task's
  stack base, as chained stacking does, and reports why. After a successful
  submit `open` sets the task's pull request title (`<T-NNN>: <title>`) and
  body (`yanf packet`), as the chained path does; no other pull request is
  edited.
R5. **Guards.** Unchanged: the ancestor checks before any push, the guarded
  push of each ancestor and of the verified commit, and origin's branch
  still at the verified commit afterwards. Extended: the remote-ref
  snapshot is taken before R2 and compared after submit (and after any
  failure in R2 to R4). New: around each `init` or `add`, every local
  branch's sha and every worktree's checked-out branch are recorded before
  and compared after; any difference is `needs-person` naming what moved,
  and submit doesn't run.
R6. **Declaration.** The driver's submit command becomes
  `gh stack submit --auto --open`, and its note says what is true: it
  pushes every stack branch with `--force-with-lease`; YANF runs it only
  after sending the same commits through its own guarded push, so that push
  changes nothing, and checks every remote ref afterwards. `init` and `add`
  are declared as native commands that don't push. `run_native` still
  refuses any command not declared.
R7. **Restack with native stacking (GitHub).** `yanf forge restack` no
  longer returns `needs-person` just because native stacking is available.
  It never runs `gh stack sync` or `rebase`. It restacks as chained
  stacking does (merge, guarded non-forced push, retarget only if the host
  hasn't already), with every existing check; a dependent branch that
  GitHub has rewritten is `needs-person`, as a diverged branch is today.
  GitLab is unchanged. Superseded for a branch GitHub has rewritten by
  prd/restack-native-merge R1.
R8. **Failure note.** When `open` fails with `needs-person`, `host-error`,
  `push-rejected`, `push-failed` or `unsafe-push`, it writes
  `.yanf/epics/<epic>/updates/T-NNN/open.json` with the code, the message
  (redacted as error output already is), the time and the task's branch.
  `auth`, `unreachable` and `rate-limited` (a rerun may succeed) and the
  refusals made on local state before any push (`not-verified`,
  `bad-state`, `dirty`, `risk-raised`, `gated`, `worktree-mismatch`) write
  no note.
R9. **Inbox.** `yanf inbox` shows an `open-failed` item for each such note,
  with the code, the message and the action: fix what the message names,
  then rerun `yanf forge open T-NNN`. It sorts with `restack-conflict`.
R10. **Next.** While a task has an `open.json` note, `yanf next` doesn't
  offer that task's ship action; it points to `yanf inbox`. A successful
  `yanf forge open` deletes the note.
R11. **Docs.** `docs/cli.md` and `docs/design.md` §7 describe R1 to R10,
  list the `gh stack` commands YANF runs, and say that `gh stack init` may
  turn on `git rerere` (its README says so; v0.3.0 did not).
R12. **M3 PRD wording.** `.yanf/prds/m3-trackers-forges.md` is corrected,
  and this PRD records the change: "No force pushes, ever" becomes "YANF's
  own pushes are never forced. `gh stack submit` pushes with
  `--force-with-lease`; YANF sends the same commits first and checks every
  remote ref afterwards, so it changes nothing"; "With native stacking,
  `forge open` submits through `gh stack submit`" adds "after putting the
  branch into a stack"; and the restack criterion and failure entry say
  that on GitHub restack merges and pushes without the native tool. The
  hook rule against force pushes is unchanged.

## Acceptance Criteria
- [ ] Bottom task, native available, branch in no stack: `open` runs
  `gh stack init --base <base> <branch>` then
  `gh stack submit --auto --open`, records the pull request and moves the
  task to `in-pr`.
- [ ] Dependent task whose prerequisite is `in-pr` and stacked: `open` runs
  `gh stack add <branch>` in the prerequisite's worktree, not `init`, then
  submits.
- [ ] Dependent task, no ancestor stacked: one `gh stack init` naming the
  whole chain, bottom first.
- [ ] Branch already in the expected stack: neither `init` nor `add` runs.
- [ ] A stack whose trunk, top or order differs from the chain:
  `needs-person`, and submit doesn't run.
- [ ] A fake `gh stack init`/`add` that moves a local branch, or switches a
  worktree's branch: `needs-person` naming it, and submit doesn't run.
- [ ] `init` and `add` are never run with the control checkout as the
  working directory.
- [ ] Submit exit 9: the pull request is created with `gh pr create`
  against the stack base and the result says why.
- [ ] After a native open, the task's pull request has the `T-NNN: title`
  title and the packet body.
- [ ] A remote ref that differs between the snapshot before R2 and the one
  after submit: `needs-person`, as today.
- [ ] `restack` with native available on GitHub merges, pushes unforced and
  retargets, and never runs `gh stack sync`; GitLab native restack is still
  `needs-person`.
- [ ] No `git push` made by `yanf forge` includes `--force` or a `+`
  refspec; the hook tests are unchanged and pass.
- [ ] Each R8 failure code writes `open.json` and `yanf inbox` shows one
  `open-failed` item naming the code and the rerun command; `auth`,
  `unreachable`, `rate-limited` and the local refusals write none.
- [ ] With a note present, `yanf next` offers no ship action for that task;
  after a successful rerun the note is gone and the item leaves the inbox.
- [ ] The note and the inbox item carry no credentials from a remote URL.
- [ ] `yanf check` passes; the suite ledger shows no lost test.

## Failure Behavior
- **`init` or `add` fails, or the stack isn't the chain:** `needs-person`
  with the exit code and the stack found; the verified commit is already
  pushed, the task stays `in-verify`, and the note (R8) reaches the inbox.
  A rerun pushes nothing new and starts again at R1.
- **Stack file locked (exit 8), GitHub API failure (exit 4):**
  `host-error` saying to rerun; the note is deleted by the rerun that
  succeeds.
- **Stacked pull requests not enabled (exit 9):** chained pull request in
  the same run; not an error.
- **Submit fails after `init`/`add` succeeded:** the local stack record
  stays; the rerun finds the branch in the stack (R1) and submits again.
- **Extension removed between runs:** preflight says chained, and `open`
  creates a chained pull request; the unused stack record is left alone.
- **`--open` and other pull requests:** `gh stack submit --open` marks
  every pull request in the stack ready for review, including an
  ancestor's that a person set to draft.
- **`open.json` unreadable:** the inbox item still appears, saying the note
  can't be read (as `restack.json` does).
- **Task discarded or archived with a note:** no inbox item.

## Verification Plan
- Unit tests with the fake `gh` used by the forge tests, extended with
  `stack view/init/add/submit` and their exit codes: every acceptance
  criterion above, including the working directory of each `gh stack` call.
- A test that runs the real `git` with a fake `gh stack add` that resets a
  branch, proving the local-ref guard.
- The harness engineer reviews every task: `open` decides which `gh stack`
  commands run, the driver's declaration changes, and restack's native
  refusal is removed.
- The owner reruns the M3 scratch-repo check with the extension installed:
  the two-PR stack opens (T-001 by `init`, T-002 by `add`), and after
  T-001's pull request merges with a merge commit, `yanf forge restack
  T-001` leaves T-002 targeting `main` with only its own commits. This is
  the first run of `gh stack submit` and of restack against a real GitHub
  stack; a failure there comes back as an intake.

## Out of Scope
- A `yanf.toml` setting to choose native or chained (rejected by the owner).
- `gh stack link`, `unstack`, `sync`, `rebase`, `modify` and `merge`.
- Keeping the local stack record current after a restack (`gh stack view`
  may show a merged or needs-rebase branch).
- Policing git config written by `gh stack`.
- Inbox notes for `restack` failures other than conflicts, and for
  `forge status`.
- GitLab's native behaviour (it stays `needs-person`).

## Open Questions
None.
