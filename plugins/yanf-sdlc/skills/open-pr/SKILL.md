---
name: open-pr
description: Open the pull request for a verified YANF task through `yanf forge open`, one PR per task, stacked on a prerequisite's branch when one is still in review. The PR body comes from `yanf packet` (review guide, evidence, risk). Use when `yanf next` offers a ship action.
argument-hint: "T-NNN"
allowed-tools: Bash(yanf *)
---

# Open the pull request

Task: `$ARGUMENTS`.

`yanf forge open` does all of it: checks the PASS verify report, the risk
floors and a clean worktree, pushes the task branch (never forced; with
native stacking, also the branches of the in-pr tasks below it), opens the
pull request against the task's stack base with the `yanf packet` body (or
records the one already open for the branch), saves `pr` and moves the task
to `in-pr`. With native stacking on GitHub it also puts the branch into a
`gh stack` and runs `gh stack submit --auto --open` itself. You never push
or call `gh` / `glab`, `gh stack` included. The hooks deny force pushes and
merges, a merge through `gh api` or `glab api` (`pulls/<n>/merge`,
`merge-async`, GraphQL `mergePullRequest` / `enqueuePullRequest`,
`merge_requests/<n>/merge`) included.

1. `yanf forge open T-NNN --json`
2. If `ok` is true, report from `data` and stop:
   - `pr` (the URL), `base`, and `created` (opened) or `reused` (already open)
   - if `truncated`: the description was cut to fit; the full text is
     `yanf packet T-NNN`
   - if `note` isn't null: say it as is (for example, why a chained pull
     request was opened instead of a stacked one)
   - the pull request is ready for the person's review; merging is theirs
3. If `ok` is false, act on `errors[0].code`. Don't retry in a loop; a rerun
   is safe once the cause is fixed (it reuses the branch and any open PR).
   After `needs-person`, `host-error`, `unsafe-push`, `push-failed` or
   `push-rejected` the failure is in `yanf inbox` as `open-failed`, and
   `yanf next` stops offering this task's ship action. The rerun waits for
   the person: don't run `yanf forge open` again until they say the cause
   is fixed.

| Code | What to do |
|---|---|
| `not-verified` | No PASS verify report. Stop; the task goes back through verify. |
| `dirty` | Uncommitted changes in the worktree: the build isn't finished. `yanf advance T-NNN in-progress --why "uncommitted changes at ship"`, then stop. |
| `auth` | The `gh` / `glab` CLI isn't logged in. Stop; tell the person to run `gh auth login` (or `glab auth login`) in their terminal. |
| `rate-limited` | YANF already waited and retried. Stop; say to run it again later. |
| `unreachable` | The code host can't be reached. Stop; say to run it again later. |
| `needs-person` | Show the person the message as is; it names what to check or correct (for example a stack that isn't the task's chain, a pull request on the wrong base, a branch out of line with origin, or on GitLab `glab stack sync`). Don't correct it or run a command it names. Say it is in `yanf inbox` as `open-failed`. Stop. |
| `risk-raised`, `gated` | The diff needs a person's decision. Show the command from the message (`yanf risk set …`, `yanf gate approve …`); don't run it. Stop. |
| `host-error`, `unsafe-push`, `push-failed`, `push-rejected` | Stop and show the message; say it is in `yanf inbox` as `open-failed`. |
| anything else | (`no-cli`, `bad-state`, `no-branch`, `git`…) Stop and show the message. |

Report in a few short lines, decision first, for example:

```
T-004: PR ready for your review
https://github.com/o/r/pull/12 (base yanf/login/T-003, stacked)
```

A person merges. On GitHub with native stacking, a stacked pull request is
merged in GitHub's web or mobile app (`gh pr merge` fails on one), merging
one also merges the open pull requests below it, and GitHub then restacks
the rest of the stack itself.

After the pull request merges, the conductor's `yanf forge restack T-NNN`
moves the task to `done` and brings the pull requests stacked on it up to
date: a branch GitHub already rewrote is set to `origin/<branch>` (row
`synced`), and a dependent whose pull request merged too is moved to `done`
in the same call. Nobody needs to run `yanf advance T-NNN done` by hand.
