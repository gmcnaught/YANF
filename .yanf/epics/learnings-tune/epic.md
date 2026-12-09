---
name: learnings-tune
title: "Learnings: review feedback that stays with the project, and yanf tune to prune stale rules"
prd: learnings-tune
status: in-progress
created: 2026-12-08T20:22:49Z
updated: 2026-12-09T13:05:35Z
tracker_ref: "61"
---

# Epic: Learnings: review feedback that stays with the project, and yanf tune to prune stale rules

## Overview
Delivers prd/learnings-tune as re-planned on 2026-12-08 (the PRD's
"Re-planned 2026-12-08" decision). A learning is a Claude Code project rule,
`.claude/rules/<slug>.md` with `paths:` frontmatter. Claude Code loads it by
itself when Claude reads or edits a matching file. A person approves a rule by
merging the pull request that adds it, and removes one by merging a pull
request that deletes it. YANF keeps two small pieces: a skill that drafts rule
candidates from repeated verify findings, and `yanf tune`, which flags stale
rules (M5: "a stale rule is flagged and removed").

| Task | Delivers | Wave |
|---|---|---|
| T-100 | Probe: do path rules load inside subagents and for files in `.yanf/worktrees/T-NNN/`? Findings in `docs/rules-loading.md` | 1 |
| T-101 | `rules.py` and `yanf tune`: list `.claude/rules/` and flag `paths-gone` and `quiet` | 1 |
| T-098 | Only if T-100 finds a gap: `yanf tune --task T-NNN`, and the build and verify skills tell the agent to read the listed rules | 2 |
| T-102 | The `yanf-sdlc:learn` skill (draft and remove rules in one pull request); `docs/design.md` and `docs/habits.md` | 2 |

Discarded in the re-plan: T-096, T-097, T-099, T-103 (the `learning`
artifact, its approval gate, `yanf learn for`, the `learn` stage in
`yanf next`).

**Order.** T-100 and T-101 run in parallel. T-098 and T-102 each depend on
T-101 (they use `rules.py`); two tasks stacked on one unmerged parent can't
both open a pull request, so the second of them starts after T-101 merges.
T-098 waits for T-100's result as well (owner's steps). No task depends on
another epic: the earlier dependencies on T-075 and T-081 are gone, because
nothing here uses profiles or the changed-file helper.

## Approach
**Reuse.** Loading and scoping: Claude Code's `.claude/rules/` (no YANF
code). Approval and removal: the pull request review that every change to
`main` already gets. Frontmatter: `frontmatter.py` (it reads inline and block
lists; `paths:` may also be a comma-separated string). Matching a
pattern to files: git's own pathspec matching, `git ls-files -z --
':(glob)<pattern>'`, against tracked files and a task's changed files; no
YANF glob matcher and no comparison of two globs. Verify reports: the files under
`.yanf/epics/*/updates/T-*/verify*.md`, read through `frontmatter.py`. Git
facts: one `git log --name-only` over `.claude/rules/` per run, one
`git ls-files` per rule with `paths`, and one per task whose verify reports
are counted. Pull requests in the learn
skill: `git` and the forge's own CLI (`gh pr create` / `glab mr create`);
`yanf forge open` is per task and isn't used.

**Module.** One new engine module, `plugins/yanf/lib/yanf/rules.py` (T-101,
extended by T-098). Only `cli.py` imports it. It never writes.

**Interfaces** (T-098 and T-102 are written against these):

| Name | Meaning |
|---|---|
| `rules.load(config)` (T-101) | `([Rule], warnings)`: every `.md` file under `<root>/.claude/rules/`, recursively, symlinks skipped with a warning. `Rule` has `file` (relative path), `paths` (list, or `None` when the rule has none), `problem` (`None`, or why its frontmatter couldn't be read: Claude Code then loads it unconditionally, so YANF reports it and treats it as having no `paths`) |
| `rules.pathspecs(pattern)` (T-101) | `(list of git pathspecs, warnings)`: a rule pattern written as git `:(glob)` pathspecs. A leading `/` anchors to the root and is removed; otherwise a pattern with no `/` gets `**/` in front (Claude Code: matches at any depth); one level of brace groups is expanded (`src/*.{ts,tsx}` → two pathspecs; at most 1,000 per rule, as Claude Code does). A nested brace group gives a warning `unsupported-pattern` and no pathspec. Git does the matching |
| `rules.tracked(config, pathspecs, cwd=None)` (T-101) | The set of tracked files git lists for those pathspecs: one `git ls-files -z -- <pathspecs>` in `cwd` (default the root). Empty pathspecs: the empty set, no call |
| `rules.task_files(config, task)` (T-098) | The files a task touches, from git: `rules.tracked` of its `scope` globs as pathspecs, plus `risk.changed_files` when its worktree exists, computed in the worktree (else the root) |
| `yanf tune --json` (T-101) | `data`: `{rows, warnings, days, min_reports}`; each row `{file, paths, changed_at, age_days, reports_in_area, findings_in_area, last_finding, flags, remove}` |

**What `yanf tune` flags.** Nothing records when a rule was loaded or helped,
so a flag is a fact a person judges, not a verdict:
- `paths-gone`: a git project, the rule has `paths`, and `git ls-files`
  lists no file for its pathspecs.
- `quiet`: `age_days` (days since the last commit that touched the rule file)
  is at least `--days` (default 30); `reports_in_area` (verify reports
  created after that commit, for tasks whose scope globs, as pathspecs, list
  at least one tracked file the rule's pathspecs also list, archived
  `verify-<n>.md` included) is at least `--min-reports`
  (default 5); and `findings_in_area` is 0 (no finding line in a report
  created after that commit names a file the rule's `paths` match). It means:
  the area was reviewed several times and the problem never came back. The
  person decides whether the rule prevents it or is no longer needed.
- A rule with no `paths` (loaded in every session) and an uncommitted rule
  (`changed_at` null) are listed and never flagged.
- `remove` is `git rm <file>` on a flagged row, else null.

**ADR: rules are Claude Code rules, approved by pull request review.**
*Context:* the approved plan built a `learning` artifact with its own
approval gate, a text digest, delivery (`yanf learn for`), fire recording and
nine high-impact file changes. Claude Code already loads `.claude/rules/*.md`
scoped by `paths:`, and every change to `main` is reviewed by a person.
*Decision:* a learning is a rule file; the pull request that adds it is its
approval; YANF adds only drafting (a skill) and staleness facts (`yanf tune`).
*Alternatives considered:* the approved plan (8 tasks, 4 high risk);
learnings as `CLAUDE.md` lines (loaded everywhere, no `paths`).
*Consequences:* no gate or hook change, no `schemas.py`, `gates.py` or
`lifecycle.py` change. A rule an agent adds inside a task's diff is reviewed
in that pull request like any other change. Whether a rule loads for a
dispatched agent is up to Claude Code, hence T-100 first.

**ADR: staleness from findings and paths, not from fire counts.**
*Context:* nothing reports which rules loaded or helped. An
`InstructionsLoaded` hook could log loads, but loading isn't helping, and
the owner asked for no new hook rules.
*Decision:* `paths-gone` and `quiet` as defined above, computed from git and
the verify reports each run, nothing stored.
*Alternatives considered:* a load log from an `InstructionsLoaded` hook (a
`hooks.json` change, high impact, and a count of loads); a stored counter
(drifts; against "state comes from files").
*Consequences:* a finding that names a file in the area keeps a rule
unflagged even when the finding is about something else; the coarse signal is
stated in `docs/cli.md`.

**Interpretations of the PRD** (for the person approving the plans):
- *"No finding in its area"* is read as: no finding line naming a file that
  the rule's `paths` match. Verify findings start `- [severity] path:line —`;
  every path-like token in the line counts (T-101 states the token rule).
- *The learn skill runs in the main conversation,* started by a person. A
  `product-manager` subagent can't write files outside `.yanf/` (the
  planning-role hook rule), and the stage wiring is dropped.
- *`[tune]` configuration* is dropped for two options with defaults in code,
  so `yanf.toml` and `config.py` don't change.
- *`[[risk.impact_rule]]` rows* are dropped from `yanf tune`; editing
  `yanf.toml` stays a person's job, and the M5 criterion is met by rules.

**Decided 2026-12-08** (the owner, in chat: "all recommendations"): 1 no stage; 2 yes,
carried by pm-schedule's T-112, the owner's `yanf.toml` task; 3 no load log.

**For the owner to decide:**
1. *The learn stage in `yanf next`.* Recommendation: no; run
   `/yanf-sdlc:learn` by hand in the weekly routine next to `yanf tune`.
   Wiring it in needs a per-epic "already mined" field (`schemas.py`), a
   `lifecycle.py` action and the stage in `yanf.toml` and the template: one
   more high-risk task.
2. *Rule files as high-impact paths.* `.claude/rules/**` instructs every
   agent, like `.claude/skills/**`, and no impact rule names it today.
   Recommendation: add `".claude/rules/**"` to the second `[[risk.impact_rule]]`
   (medium) in YANF's `yanf.toml`, by the owner's hand (agents' edits to
   `yanf.toml` ask). The template can follow in the same edit.
3. *A load log.* An `InstructionsLoaded` hook could record which rules
   loaded. Recommendation: no (a hook change, and loads don't show a rule
   helps). T-100 uses one only in a throwaway settings file for the probe.

**Known residual risks**, accepted:
- A candidate rule whose pull request was closed unmerged may be drafted
  again; the skill checks closed pull requests where the forge CLI can list
  them and says so in its result.
- Git's `:(glob)` pathspec matching stands in for Claude Code's matcher,
  which YANF can't call. They agree on `**`, `*`, `?` and anchoring as
  translated by `rules.pathspecs` (Inferred from both docs; T-101's table
  test pins git's side); where they may differ (`[...]` classes, dotfiles,
  nested braces) `docs/cli.md` says so. Matching is against tracked files, so
  a finding that names a file deleted since doesn't count.

## Contracts
These must keep passing. An implementer may edit only what is named here.
- Every existing test, unchanged, including `tests/test_hooks*.py`,
  `tests/test_chat_approvals.py`, `tests/test_task_contract_m3.py` and
  `tests/test_verify_binding.py`.
- The test that `cli.COMMANDS` and `components.KNOWN_SCRIPTS` match (T-101
  registers `tune` in both).
- `tests/test_subprocess_guard.py`: no new entry in `SUBPROCESS_ALLOWANCE` or
  `FROZEN_ALLOWANCE` (a test may start 100 subprocesses).
- Not changed: `hooks.py`, `hooks/hooks.json`, `gates.py`, `lifecycle.py`,
  `schemas.py`, `risk.py`, `config.py`, `yanf.toml`, the template, every agent
  file, `CLAUDE.md`, permission settings.
- In a project with no `.claude/rules/`, every existing command's output is
  as before, and `yanf tune` returns no rows and exits 0.
- `yanf tune` writes nothing: `.yanf/` and `.claude/` are byte-identical after
  it (log included).
- `yanf check` within its 120-second budget.
- The `--json` envelope `{ok, data, errors, next}` and exit codes 0, 1, 2.
  Warnings go in `data.warnings`.

## Owner's steps
1. **T-100 and T-101: approve their plans any time.** Both are medium risk.
   T-100 runs `claude -p` a few times on the owner's login.
2. **When T-100 is done, read `docs/rules-loading.md`.** If rules load in
   every case it lists, discard T-098
   (`yanf advance T-098 discarded --why "rules load in subagents and worktrees: docs/rules-loading.md"`).
   If not, T-098 starts after T-101 merges.
3. **T-102 any time after T-101 is in review.** It cites T-100's findings in
   `docs/design.md`, so build it after T-100 is done.
4. **Release after T-102 merges** (and T-098, if built). Update the plugins.
- [ ] **Owner's check (the PRD's last criterion, re-planned).** Merge a pull
      request adding a rule with `paths:` for an existing file; confirm a
      session that reads that file loads it (`/memory` or `/context`);
      `yanf tune --days 0 --min-reports 0` flags it `quiet` with a `remove`;
      run `/yanf-sdlc:learn --days 0 --min-reports 0`, which proposes its
      deletion; merge that pull
      request; `yanf tune` no longer lists it. No agent runs this.
