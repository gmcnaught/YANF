# T-175 progress

## 2026-12-08

### Status
Blocked on one file outside scope: `tests/helpers.py`. Everything else is built and committed
on `yanf/managed-guardrails/T-175` (3 commits on 2266d60: `ec84eb1` tools, `6bdda58`
deletions, `0a67381` docs).

### The blocker
- Observed: `yanf check --task T-175` fails in `test` only (validate and components pass;
  80 s, inside the 120 s budget). 1,162 tests run; the one failing test is
  `test_subprocess_guard.AllowanceTableTest.test_every_entry_names_a_test_or_template_that_exists`.
- Cause: `SUBPROCESS_ALLOWANCE` in `tests/helpers.py` names 11 tests this task deletes (10 in
  `test_hooks_push` / `test_hooks_gitconfig`, and
  `test_hooks_evidence.EvidenceHookTest.test_shell_writes_denied`). The test imports each
  entry's module.
- Fix needed: delete those 11 entries (lines 436-458 of `tests/helpers.py`, the block under
  "The hook tables"). The table's own rule allows it ("an entry may be removed").
  Verified without editing the file: with the 11 entries removed in memory, the three
  `AllowanceTableTest` tests pass.
- Not done because `tests/helpers.py` is not in the task's scope. `FROZEN_ALLOWANCE` in
  `tests/test_subprocess_guard.py` (in scope) is left as it is: it records the allowance when
  the guard landed and may be a superset.

### Did
- Confirmed both tools work in a SHA-256 repository: pre-commit 4.7.0 (through
  `uvx pre-commit@4.7.0`) and gitleaks 8.30.1 (built by pre-commit). Nothing installed
  globally; `pre-commit install` was run only in temporary repositories made by tests.
- `.pre-commit-config.yaml`: pre-commit-hooks v6.0.0 (check-merge-conflict with
  `--assume-in-merge`, check-yaml, check-toml, check-json, check-added-large-files,
  detect-private-key), gitleaks v8.30.1, and a local `yanf validate` hook. Checks only.
- CI: a `hygiene` job (plain-git checkout, `pip install pre-commit==4.7.0`,
  `pre-commit run --all-files`, then the directory scan). The test job installs pre-commit
  too, for `tests/test_hooks_tools.py`.
- `yanf.toml`: a `hygiene` feedback entry. It uses `pre-commit` if installed, else
  `uvx pre-commit@4.7.0`, else prints `error: pre-commit is not installed. Fix: …` and exits 1.
  1.1 s on this branch once the tool environments are cached.
- `.claude/settings.json`: 28 Bash deny rules (merge commands and API paths, forced and
  mirrored updates, updates to `main`, `--no-verify` commits, with `git -C <path>` forms).
  Syntax checked against https://code.claude.com/docs/en/permissions.md (fetched today):
  `*` is any text, a single trailing ` *` also matches the bare command, compound commands
  are split first.
- `hooks.py`: 1,674 lines to 332. No shell tokenizer, git command parser or git settings
  rule; no evidence rule; no fail-closed path.
- `yanf readiness`: a `hygiene` check (5 points): fail with no `.pre-commit-config.yaml`,
  warn when no CI file mentions `pre-commit`, pass otherwise.
- Docs: `docs/cli.md`, `docs/design.md`, `README.md`, `CHANGELOG.md`, and the `init`, `run`
  and `open-pr` skills.

### Decided
- **gitleaks under pre-commit reads staged changes only** (observed: a committed fake token
  passes `pre-commit run --all-files`). So the config has a second, manual-stage hook,
  `gitleaks-dir`, which runs the same pinned binary as `gitleaks dir .`; CI runs it. It is
  not in the feedback entry: a directory scan also reads files git ignores and, in the
  control checkout, every task worktree. `gitleaks dir` skips `.git/` (observed), so the
  token in CI's remote URL isn't scanned.
- **No `.gitleaks.toml`.** The directory scan finds nothing in this repository
  (`tests/test_secret_formats.py` builds its values at run time), so there is no path to allow.
- **Tools tests run the real pre-commit** in a temporary SHA-256 repository
  (`tests/test_hooks_tools.py`, about 5 s). If neither `pre-commit` nor `uvx` is on PATH they
  fail with the install command; they don't skip.
- **`test_hooks_evidence.py` is kept** with its two tests that aren't about the evidence
  rule (`test_existing_approval_rule_unchanged`, `test_yanf_check_still_writes_evidence`),
  assertions unchanged.
- Readiness test: `test_prepared_project_scores_high` keeps its assertions (score 100); its
  prepared project now has a pre-commit config that CI runs.

### Decisions that are now looser, by rule (for the review guide)
All apply to every agent and the main conversation.
1. **Push form (R1-R4).** The hook no longer denies any `git push`: to `main`, `master`, the
   base branch or `HEAD`; forced (`--force*`, `-f`, `+ref`); `--mirror`, `--all`, `--tags`,
   `--delete`; without an explicit `<src>:<dst>`; behind wrappers, `xargs`, `sh -c` or `eval`;
   `git send-pack` / `git http-push`. Held instead by the "Protect Main" ruleset (control) and,
   for the plain spellings, `.claude/settings.json`.
2. **Every-git rules.** No longer denied: git aliases and non-builtin subcommands (`git lfs`,
   `git submodule`), unknown global options, a quoted or shell-built subcommand, git output
   piped to anything (`python3`, `sh`, `xargs`), git inside `$(…)` assigned to a variable, and
   any command whose text has the word `push` after `git` (a search, a commit message, a
   here-document).
3. **Fail closed.** An internal hook error no longer denies commands containing `git`; every
   rule fails open and logs to `.yanf/cache/hook-errors.log`.
4. **Base branch unknown.** Pushes are no longer denied when git's files can't be read.
5. **Git settings (R5-R7).** No longer denied: `-c` / `--config-env` with `alias.*`,
   `include*`, `push.pushOption`, `remote.*.push|mirror`, `help.autocorrect`; `GIT_CONFIG*`
   variables; `git config` writes and `--edit`; shell writes and Edit/Write/MultiEdit/
   NotebookEdit of `.git/config`, `config.worktree`, `.gitconfig`, `gitconfig`, the XDG file
   and a `.git` file.
6. **Check evidence.** No longer denied: Edit/Write/MultiEdit/NotebookEdit of
   `.yanf/**/updates/*/check.json`; edits that change a verify report's frontmatter `commit:`;
   shell writes to either. Held by CI running the whole suite on each pull request.
7. **Order effect on kept rules: none looser.** The push check ran before the kept Bash
   rules, so a command it denied could never reach them; they now decide alone, with the same
   patterns and messages.

Not looser: merge commands and API merges, `yanf gate approve` (and the chat form, main
conversation only), `--allow-unchecked`, `risk set --lower`, approval fields (edits and shell
writes), lowered ratings, `log.jsonl`, `yanf.toml` ask, worktree `.yanf/` copy, task scope
ask, planning roles, implementers outside worktrees, `subagent-stop`.

### Existing assertions changed
- Kept rules: none. `test_chat_approvals.py`, `test_builder_roles.py`, `test_risk_rules.py`
  untouched; `test_hooks.py` keeps every test but `test_git_push_rules`.
- Removed with their rules (items 1 and 2): `test_hooks_push.py`, `test_hooks_gitconfig.py`,
  `test_hooks.HookTest.test_git_push_rules`, the evidence tests of `test_hooks_evidence.py`,
  and the two hook comparisons in `test_hostcli` (`test_protected_set_agrees_with_the_hook`
  is now `test_protected_set_is_refused`, with its `hostcli` assertions unchanged).

### Acceptance criteria
- [x] `hooks.py` ≤ 500 lines (332), no tokenizer, git parser or git settings rule.
- [x] Kept hook tests pass unchanged; looser decisions listed above.
- [x] Mistaken denials now allowed (`test_the_hook_reads_no_git_commands`).
- [x] Merge and approval commands denied to subagents; chat approval allowed in the main
      conversation (`test_merges_and_approvals_are_denied_to_subagents_too`,
      `test_chat_approvals`).
- [x] `pre-commit run --all-files` passes on the branch; planted key, conflict marker and
      broken TOML each fail (`PreCommitTest`).
- [x] CI's scan fails on a planted committed secret with the same command
      (`test_ci_scan_fails_on_a_committed_secret`, pinned to the workflow by
      `test_ci_runs_these_commands`). The job itself has not run on GitHub: nothing is pushed.
- [~] `yanf commit` with git hooks installed: tested in a temporary repository
      (`GitHooksInstalledTest`). `yanf forge restack`: the existing restack tests pass
      unchanged; it was not run with git hooks installed (restack merges skip git hooks by
      design, `forge/restack.py:567`).
- [x] `.claude/settings.json` valid; doesn't stop `yanf forge open`, the conductor's update
      form or a chat approval (`PermissionRulesTest`, which models the documented matching;
      not run against a live Claude Code session).
- [ ] `yanf check` passes within 120 s: 80 s, but fails on the blocker above. Names the fix
      when pre-commit is missing: yes (`test_feedback_entry_names_the_fix_…`). The `hygiene`
      entry takes effect once this branch's `yanf.toml` is the control checkout's.
- [x] No document in scope says the hook denies something it no longer denies.

### Open, outside scope
- `tests/helpers.py`: the blocker.
- `plugins/yanf-sdlc/skills/pm-pass/SKILL.md:174` says a hook denies a here-document whose
  text looks like a push. No longer true once this release is installed.
- `tests/baseline/*` and `tests/condensed/hooks.txt` (the suite ledger's data) still name the
  deleted tests. `python3 tests/suite_ledger.py check` is not part of `yanf check` or CI.
- `CLAUDE.md` on this branch still says "standard library only" (the control checkout has the
  replacement, uncommitted).
- Permission rules read command text: a commit message that contains ` push ` and
  ` --force` after `git -C <path>` is refused. Reword, or use `git commit -F <file>`.
- Owner's step after merge (task item 6): add `test` and `hygiene` to the ruleset's required
  status checks; turn on GitHub's push protection for secrets if it is off.

## 2026-12-08 (after unblock)
- Did: scope gained `tests/helpers.py` and `plugins/yanf-sdlc/skills/pm-pass/SKILL.md`.
  Commit `ca8c135` removes the 11 `SUBPROCESS_ALLOWANCE` entries of deleted tests (no limit
  raised, nothing else changed in that file) and corrects the pm-pass skill's sentence about a
  denied here-document.
- Did: the restack criterion, as a test
  (`test_hooks_tools.RestackWithGitHooksTest.test_restack_passes_with_git_hooks_installed`).
  In a temporary project on the suite's fake GitHub host, with `pre-commit install` run there:
  an ordinary commit in B's worktree is refused by the hook (the hook is live), and
  `yanf forge restack` exits 0 with B and C `restacked`, A `done`, and both merges on the
  remote. Restack's merges don't run git hooks, so the installed hook doesn't affect them.
  The install guard asserts the hooks directory is the temporary project's; this
  repository's hooks directory still holds only samples.
- Check: `yanf check --task T-175` PASS in 81.04 s (validate, components, test) at `ca8c135`.
  Advanced to `in-verify`.
- Open, outside scope: `plugins/yanf-sdlc/agents/pm-pass.md:32` says "If a hook denies the
  here-document, Write the body to a new file". It names no cause, so it stays true (the merge
  rule can still deny one). Left as it is; no change needed.
- Open, unchanged: `tests/baseline/*`, `tests/condensed/hooks.txt`, `CLAUDE.md`, and the
  owner's step after merge. The acceptance criteria marked `[~]` and `[ ]` above are now met.

## 2026-12-08 (harness review fixes)
- Did (`db7a1d6`), scope gained `.github/workflows/release.yml` and
  `plugins/yanf/lib/yanf/__init__.py`:
  - `release.yml`: the `test` job installs `pre-commit==4.7.0` before the suite, as `test.yml`
    does. Its permissions and other jobs are untouched; `tests/test_release_info.py` passes.
    New test `test_every_workflow_that_runs_the_suite_installs_pre_commit_first` pins it for
    every workflow that runs `unittest discover`.
  - `CHANGELOG.md` and `/yanf:init`: checks are required by the names shown on a pull request
    (`test (3.11)`, `test (3.13)`, never `test`). Only `hygiene` is left for the owner to add;
    push protection is already on. The "Owner's step" lines earlier in this log that say
    "`test` and `hygiene`" are superseded by this. `docs/cli.md` and `docs/design.md` name no
    check, so they needed no change.
  - `yanf/__init__.py`: "Standard library only" dropped.
- Check: `yanf check --task T-175` PASS in 80.68 s at `db7a1d6`. Advanced to `in-verify`.

## 2026-12-08 (verify FAIL fix)
- Finding: the config `/yanf:init` offered other projects ran gitleaks on staged changes only,
  so their CI never scanned committed files for secrets.
- Did (`d2fb1de`): the skill now shows this repository's config, with the manual-stage
  `gitleaks-dir` hook, and both CI commands; it says the second belongs in CI, not in
  `[feedback]`. `yanf readiness`'s `hygiene` fix text names the second command.
- Test: `test_the_config_init_offers_is_in_step_with_this_one` compares the skill's config,
  line for line without comments, with `.pre-commit-config.yaml` minus its local
  `yanf validate` hook, and checks both commands are in the skill.
- Not changed: readiness still passes `hygiene` when a CI file mentions `pre-commit`; it
  doesn't check that the second command is there.
- Check: `yanf check --task T-175` PASS in 81.16 s at `d2fb1de`. Advanced to `in-verify`.
