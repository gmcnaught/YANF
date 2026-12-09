# T-145 progress

## 2026-12-08
- Did: wrote `tests/test_worktree_remove.py` first (25 tests; 18 failed against the old
  `worktree.remove`), then rewrote `worktree.remove` and added the kept cases to
  `docs/cli.md` ("Task worktrees"). All tests use scratch repositories under the test's
  temporary directory.
- Did: `remove` now checks, in order: `.yanf/worktrees` or the path is a symlink; the path is
  registered with this repository (`git worktree list --porcelain` in the project root,
  compared with `os.path.samefile`) on the task's branch; no other registered worktree is under
  it and a walk (`os.walk`, symlinks not followed) finds no `.git` below the top and no bare
  repository; the caller's directory isn't in it; `git status --porcelain
  --untracked-files=all --ignore-submodules=none` succeeds and is empty. Then plain
  `git worktree remove`, no force, no prune, no ref deleted.
- Decided: the removal itself runs as `git -c status.showUntrackedFiles=all worktree remove`.
  Git checks again before deleting, and that check otherwise follows the user's setting.
  Verified in a scratch repository: with `status.showUntrackedFiles=no` in the repository and
  an untracked file, this exits 128 and keeps the file.
- Decided: `is_clean` and `is_clean_strict` are untouched (other commands use them).
- Decided: no guard from prd/guardrail-hardening exists in the engine yet (searched for
  `samefile`, `getcwd`, I-048), so `remove` has its own `_caller_inside`.
- Decided: `git status` is made to fail in the test by corrupting the worktree's index
  (`.git/worktrees/T-001/index`), not by a mock. A removal git refuses is a locked worktree.
- Decided: the dirty and removed notes are word for word what they were.
  `tests/test_worktrees.py` and `tests/test_forge_restack.py` are unchanged and pass.
- Open (behaviour changes a reviewer should know):
  - A worktree with an initialized submodule (a `.git` file below the top) is now kept with a
    note. Before, git refused to remove it and the command failed with `git`.
  - A plain directory at the task's path is kept with a note. Before, the command failed with
    `git`.
  - A tracked directory holding `HEAD`, `objects` and `refs` together (a committed repository
    fixture) reads as a bare repository, so such a worktree is kept.
  - A directory in the worktree that can't be read keeps it ("couldn't read all of it").
  - The walk visits every directory in the worktree, ignored ones included, on each `done` or
    `discarded`. Not measured on a large tree.
  - Between the checks and git's removal, another process can still add an ignored nested
    repository; nothing here closes that window.
- Check: `yanf check --task T-145` PASS (validate, components, test). No entry added to
  `SUBPROCESS_ALLOWANCE`; `tests/helpers.py` is unchanged.

## 2026-12-08 (after verify FAIL at 90f413e)
- Did (medium): the uncommitted check now runs before the caller-inside check, so a dirty
  worktree gets "it has uncommitted changes" and no command to run. The caller-inside note
  and `docs/cli.md` give `git -c status.showUntrackedFiles=all worktree remove <path>`
  (path shell-quoted). Tests: `test_untracked_file_from_the_worktree_says_uncommitted`,
  `test_the_command_in_the_note_counts_untracked_files` (runs the printed form against an
  untracked file with the setting `no`: git refuses, file kept).
- Did (low): `docs/cli.md` now says `yanf advance` gives the reason in its side effects and
  `yanf forge restack` keeps the worktree but doesn't print the reason. Restack's code
  (`forge/restack.py` drops `advance`'s side effects) is outside this task's scope: not changed.
- Did (low): a directory at a registered path without a regular `.git` file is kept as "not
  a worktree of this repository" (was exit 1 `git`). Test:
  `test_a_plain_directory_where_a_worktree_was_registered`.
- Did (low): a nested registration whose directory no longer exists is ignored. Test:
  `test_a_nested_registration_whose_directory_is_gone`.
- Open: restack not surfacing the kept note needs its own task.
