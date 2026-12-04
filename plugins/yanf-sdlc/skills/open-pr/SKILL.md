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
native stacking, also the branches of the in-pr tasks below it), opens the pull request against the task's stack base with the
`yanf packet` body (or records the one already open for the branch), saves
`pr` and moves the task to `in-pr`. You don't push or call `gh` / `glab`
yourself: you don't, and must not. The hooks deny merges and force pushes.

1. `yanf forge open T-NNN --json`
2. If `ok` is true, report from `data` and stop:
   - `pr` (the URL), `base`, and `created` (opened) or `reused` (already open)
   - if `truncated`: the description was cut to fit; the full text is
     `yanf packet T-NNN`
   - the pull request is ready for the person's review; merging is theirs
3. If `ok` is false, act on `errors[0].code`. Don't retry in a loop; a rerun
   is safe once the cause is fixed (it reuses the branch and any open PR).

| Code | What to do |
|---|---|
| `not-verified` | No PASS verify report. Stop; the task goes back through verify. |
| `dirty` | Uncommitted changes in the worktree: the build isn't finished. `yanf advance T-NNN in-progress --why "uncommitted changes at ship"`, then stop. |
| `auth` | The `gh` / `glab` CLI isn't logged in. Stop; tell the person to run `gh auth login` (or `glab auth login`) in their terminal. |
| `rate-limited` | YANF already waited and retried. Stop; say to run it again later. |
| `unreachable` | The code host can't be reached. Stop; say to run it again later. |
| `needs-person` | Show the person the message as is; it names the command (for example `gh stack sync`, a native stack command that rewrites branches) or the branch to check. Don't run that command. Stop. |
| `risk-raised`, `gated` | The diff needs a person's decision. Show the command from the message (`yanf risk set …`, `yanf gate approve …`); don't run it. Stop. |
| anything else | (`unsafe-push`, `push-failed`, `host-error`, `no-cli`, `bad-state`…) Stop and show the message. |

Report in a few short lines, decision first, for example:

```
T-004: PR ready for your review
https://github.com/o/r/pull/12 (base yanf/login/T-003, stacked)
```

After the pull request merges, the conductor's `yanf forge restack T-NNN`
moves the task to `done` and brings the pull requests stacked on it up to
date. Nobody needs to run `yanf advance T-NNN done` by hand.
