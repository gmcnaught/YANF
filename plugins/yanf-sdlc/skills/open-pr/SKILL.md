---
name: open-pr
description: Open the pull request for a verified YANF task, one PR per task, stacked on a prerequisite's branch when one is still in review. The PR body comes from `yanf packet` (review guide, evidence, risk). Use when `yanf next` offers a ship action.
argument-hint: "T-NNN"
allowed-tools: Bash(yanf *), Bash(git -C * push *), Bash(git -C * status *), Bash(gh pr create *), Bash(gh pr view *), Bash(glab mr create *)
---

# Open the pull request

Task: `$ARGUMENTS`.

1. `yanf show T-NNN --json`: the task must be `in-verify` with a PASS verify
   report. Note the `branch` and the worktree (`.yanf/worktrees/T-NNN`).
2. Find the base: the `base` field of this task's ship action in
   `yanf next --json`. It's a prerequisite's branch if that one is still in
   review (a stacked PR), else the base branch.
3. Make sure the worktree is clean (`git -C <worktree> status --porcelain`).
   If it isn't, the build isn't finished: send the task back to in-progress
   and stop.
4. Push the task branch, and only that branch:
   `git -C <worktree> push -u origin <branch>`
5. Write the body: `yanf packet T-NNN --json`, take `data.markdown`, and save
   it to a temporary file.
6. Open the pull request, using the forge from `yanf.toml`:
   - GitHub: `gh pr create --base <base> --head <branch> --title "T-NNN: <title>" --body-file <file>`
   - GitLab: `glab mr create --target-branch <base> --source-branch <branch> --title "T-NNN: <title>" --description "$(cat <file>)"`
7. `yanf advance T-NNN in-pr --why "<PR URL>"`

Then tell the user the PR is ready for their review. Merging is theirs. When a
stacked parent merges, GitHub and GitLab retarget the child. After a PR
merges, `yanf advance T-NNN done` records it and removes the worktree.
