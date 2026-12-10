# T-101 progress

## 2026-12-09
- Did: added `plugins/yanf/lib/yanf/rules.py` (`load`, `pathspecs`,
  `rule_pathspecs`, `tracked`, `changed_dates`, `tune`), `cmd_tune` and its
  parser in `cli.py`, `tune` in `cli.COMMANDS` and `components.KNOWN_SCRIPTS`,
  `tests/test_tune.py` (32 tests) and the "Stale rules (`yanf tune`)" section
  of `docs/cli.md`. One commit on `yanf/learnings-tune/T-101`: e5df823.
- Did: `yanf check --task T-101` passes (validate, components, test, hygiene;
  89 s of the 120 s budget).
- Subprocess guard: no entry added to `SUBPROCESS_ALLOWANCE` or
  `FROZEN_ALLOWANCE`. `rules.py` starts no process itself and doesn't import
  the process module: every git call goes through `worktree._git` (the helper
  `lifecycle.py` already uses). The heaviest new test starts about 15
  processes; the limit is 100.
- Git calls per run, as planned: one `git log -z --no-show-signature
  --format=<marker>%cI --name-only -- .claude/rules`, one `git ls-files -z --
  <pathspecs>` per rule with `paths`, one per task whose report is counted
  (cached per task, and skipped when the rule's own file list is empty).

- Decided: a rule with a pattern that couldn't be handed to git in full
  (`unsupported-pattern`, over the 1,000-pathspec budget, or a pathspec git
  refuses) is listed and **not flagged**. The task text read literally would
  flag it `paths-gone` (no pathspec, so no tracked file), which advises
  removing a rule only because YANF couldn't read its pattern. The task's
  `risk_why` names that as the risk. No acceptance criterion covers the case;
  `docs/cli.md` states it. A reviewer may want to confirm this reading.
- Decided: `remove` is `"git rm " + shlex.quote(file)`. For an ordinary name
  that is exactly `git rm <file>`; a name with a space or `;` is quoted, so
  the printed command can be pasted.
- Decided: the text output replaces control characters from rule files with
  `?` (`util.REFUSED_CHARS`), so a pattern can't send terminal escapes.
  `--json` is unchanged (JSON escapes them).
- Decided: `--days` and `--min-reports` are parsed as text and checked in
  `cmd_tune`, so a bad value is a `usage` error in the JSON envelope (exit 2)
  and not argparse's own message.
- Decided: a comma-separated `paths` string is split on commas outside brace
  groups (`"src/*.{ts,tsx}, docs/**"` is two patterns). `util.as_list` would
  split inside the braces.
- Decided: brace handling beyond the task text: a `{` never closed and a
  group without a comma (`{a}`) go to git as written; several groups in one
  pattern expand to their product, built lazily and cut at the budget; a
  backslash escapes a brace or comma. An empty pattern (`""`, `/`) is
  `unsupported-pattern`: git reads an empty `:(glob)` pathspec as "every
  file" (Observed in a scratch repository).
- Decided: `.claude/rules` (or `.claude`) itself being a symlink is skipped
  with a warning, like a symlink inside it; a symlinked directory inside is
  not followed.
- Decided: reports and task files are read with `frontmatter.parse` directly,
  not through `Repo.scan()`, which raises on the first unparseable verify
  report and would turn the required warning into exit 1. A report's `task`
  must look like `T-<digits>` before it is used in a path.
- Decided: "git project" is `worktree.is_git_project` (a `.git` at the
  project root, no process started), as `cmd_review` does. A project root
  below a repository's top level is reported as not a git project.
- Decided: with rules present but none flagged, `--candidates` text output is
  "No flagged rules."; "No rules in .claude/rules/." is kept for no rule file.

- Open: none blocking. Not verified against Claude Code's own matcher (the
  epic accepts this as a residual risk); brace ranges such as `{1..3}` go to
  git as written and are named in `docs/cli.md` as a possible difference.
- Open: frontmatter with CRLF line ends is read by `frontmatter.py` as "no
  frontmatter", so such a rule is listed with `paths: null` and no warning.
  It is never flagged. Changing `frontmatter.py` is outside this task's scope.

## 2026-12-09, after T-100's finding
- Why: T-100's probe (`docs/rules-loading.md` on `yanf/learnings-tune/T-100`,
  cases 8 and 9) observed Claude Code 2.1.340 matching `paths: src/**`
  against `pkg/src/b.py` as well as `src/a.py`, and `src/*.py` only at the
  root. `rules.pathspecs` anchored `src/**` at the root, so it listed fewer
  files than Claude Code matches (a rule on a nested `src/` would have been
  flagged `paths-gone`). The team lead asked for the two to agree.
- Did: moved T-101 back to `in-progress`; `rules.pathspecs` now ignores a
  trailing `/**` when deciding whether a pattern has a `/`. `src/**` becomes
  `:(glob)**/src/**`; `src/auth/**`, `src/*.py` and `**/src/**` are
  unchanged; `/src/**` stays anchored. Commit 2 on the task branch.
- Did: tests for the nested match (`PathspecTest
  .test_a_directory_pattern_matches_that_directory_at_any_depth`, git doing
  the matching, and `.test_a_rule_on_a_nested_directory_is_not_paths_gone`
  through `yanf tune`); translation table extended. 34 tests in
  `tests/test_tune.py`. `docs/cli.md` table and matcher paragraph updated.
- Decided: this departs from the task's and the epic's wording ("a pattern
  with no `/` gets `**/` in front": `src/**` has a `/`). The acceptance
  criterion "`src/**` → the three `src/` files" still passes unchanged (that
  repository has no nested `src/`). The epic's interface table and T-101's
  text weren't edited (not an implementer's files); a planner may want to
  update them.
- Inferred, not probed: a leading `/` anchors (`/src/**`), and a directory
  pattern with another `/` (`src/auth/**`) is anchored. T-100 infers the same
  rule (gitignore-style). `docs/cli.md` says which parts are observed.
- Not done: T-100 also infers that the stripped `src` could match a *file*
  named `src` at any depth. Not observed, so no pathspec was added for it.
- Open: `docs/cli.md` links to `rules-loading.md`, which is on T-100's
  branch and not on this one; the link resolves once T-100 merges.
- Check: `yanf check --task T-101` PASS on the final commit in 87 s. Two
  earlier runs of the same commit passed in 128 s and 122 s, over the 120 s
  budget, while two other tasks' test suites ran on the machine (load
  average 32, Observed with `uptime` and `ps`); `tests/test_tune.py` takes
  about 3 s on its own.
