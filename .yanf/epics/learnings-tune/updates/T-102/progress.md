# T-102 progress

## 2026-12-09
- Did: added `plugins/yanf-sdlc/skills/learn/SKILL.md` (b258bef) and updated
  `docs/design.md` and `docs/habits.md` (60bfbac). No engine, agent, hook or
  other skill file changed.
- Result: `claude plugin validate plugins/yanf-sdlc` passed;
  `yanf check --task T-102` passed (tests 89s, within budget).
- Decided: the skill gets the forge and the base branch from
  `yanf forge preflight --json` (`data.forge`,
  `data.base_protection.branch`), which resolves `[git] base`, else the
  repository default. A failed preflight stops the run before anything is
  drafted.
- Decided: the worktree is created from `origin/<base>` after
  `git fetch origin <base>`, not from the local base branch, so local
  unpushed commits (lifecycle state commits) don't enter the rules pull
  request. A flagged rule that isn't on `origin/<base>` is skipped and
  reported.
- Decided: the pull request body is written with Write to a file in the temp
  directory and passed with `gh pr create --body-file`; on GitLab it goes in
  `--description`.
- Decided: if the branch or worktree for today exists, or the push or the
  pull request command fails, the skill stops and leaves everything as it
  is; `git worktree remove` is never forced.
- Decided: design §3.2 ("Discovering roles") named "the learn stage"; it now
  names only the PM loop. §3.1's reviewer row (`practice-review`) and §10
  name `yanf tune --task` (T-098 was built, for the verify side only).
- Open: `glab` is not installed here, so the `glab mr create` flags
  (`--source-branch`, `--target-branch`, `--title`, `--description`,
  `--yes`) were not checked against `--help`. The `gh pr create` and
  `gh pr list` flags were.
- Open: the skill was not run end to end (it pushes a branch and opens a
  pull request). The epic's "Owner's check" covers that.
- Open: the comment `# "learn" arrives in M5` on the `stages` line of
  `yanf.toml` and the template is now wrong; both files are outside this
  task's scope and the epic's contract says they don't change.
- Open: today's date and "30 days before today" come from the session, not
  from a command; `date` is not in the skill's `allowed-tools`.

## 2026-12-09 (I-056 fixes, from the review of T-102)
- Did: (1) the GitLab command now passes the body with
  `--description-file <body file>`; the skill forbids the body on any
  command line. (2) "Must not" now says the body file is in the temp
  directory, as step 7.6 does. (3) Step 7.1 checks each removal with
  `git cat-file -e origin/<base>:<file>` before any branch or worktree
  exists, and stops with nothing created when nothing is left to change.
- Source for `--description-file` ("Read the merge request description from
  a file. Use "-" to read from standard input."): GitLab CLI docs,
  `docs/source/mr/create.md` on `main` of gitlab.com/gitlab-org/cli, read
  2026-12-09. `glab` is still not installed here, so the flag was not run;
  which glab release first has it was not checked. The skill says to stop
  if `glab` rejects the flag.
- Not changed: the `"learn" arrives in M5` comment in `yanf.toml` and
  `plugins/yanf/templates/yanf.toml`. Both are outside the task's scope,
  match a high impact rule, and the epic's contract lists them as not
  changed; editing them would raise this task's risk at verify.
