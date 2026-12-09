## 2026-12-09
- Did: `plugins/yanf-sdlc/skills/pm-pass/SKILL.md`: the facts step runs
  `yanf report digest --main --json`; AT RISK gains the base branch's
  `CI failing` line (first, only for `source: github` and `ci: failure`, no
  check name or URL); the three contradicting rules corrected; the warnings
  note covers both warnings. No frontmatter change (the skill has no
  `allowed-tools`); no agent file changed.
- Did: `docs/cli.md`: `--main` in the command table and the digest section,
  a new subsection "The base branch's CI (`--main`)" (each `source` and its
  keys, the two REST reads, the `main_health unavailable: <code>` warning,
  the `MAIN` text heading), `yanf report post` refusing `--since`/`--main`,
  and "no network call" limited to runs without `--main`.
- Did: `docs/design.md`: §9.1 built list and the digest facts list; §9.2
  retitled and marked not built (`in-watch`, `yanf watch`, `[stage.watch]`,
  deployments, the failure steps, the light run); the `[stage.watch]` table
  removed from the §6 example; the code-host table gains `commit_ci` and
  `deploy_status` is "not built and not planned"; reviewer role row, §12 M4
  row and §13 question 8 corrected.
- Checked: `claude plugin validate plugins/yanf-sdlc` passes (one icon
  warning, there before). A live read-only run of the worktree engine,
  `yanf report digest --main`, printed `MAIN` / `main success at 07c808d7e9c1`,
  matching the documented text. Other output statements were taken from
  `tests/test_main_health.py` and `tests/test_commit_ci.py`.
- Decided: `<n>` in the skill's line is the length of `main_health.checks`,
  written `at least <n>` at 20 or when `truncated` is true. The task says
  only `<n> failing check(s)`; the engine caps `checks` at 20, so a bare
  count could understate.
- Decided: the old §9.2 design text is kept under a "Not built" notice
  rather than deleted (the task says "mark ... as not built").
- Differences from the task text: none in keys, codes or warning text.
  The engine also refuses `--since` on `post` in the same message; documented.
- T-111 has not merged (status `open`), so there is no scheduled-session
  allowlist to check `--main` against yet.
- Open: `docs/habits.md:17` still says "A `watch` stage monitors after merge
  and opens a fix task if something breaks". It is outside this task's scope
  and was not edited. It names none of the four terms in the acceptance
  criterion literally, but it describes the dropped stage as existing.
- Open: the example digest in §9.1 still shows the older design's line
  `main CI red since 02:14 (flaky e2e test …)`; it is in the design part of
  the section, not the "built so far" list, and was left.

## 2026-12-09 (merge of origin/main)
- Did: merged `origin/main` into `yanf/watch-stage/T-094` as merge commit
  `ee3e677` (no rebase). One conflict, `docs/cli.md`, two hunks:
  - command table: kept this task's `yanf report digest [--since <when>]
    [--main]` and `yanf report post` rows (main's copies of those two rows
    were the unchanged base text) and added main's `yanf tune` row after them;
  - body: kept this task's "The base branch's CI (`--main`)" subsection,
    followed by main's "Stale rules (`yanf tune`)" section, before "Trackers".
- Checked: every other file in the merge came from main without conflict
  (`docs/rules-loading.md`, `rules.py`, `cli.py`, `components.py`, `gates.py`,
  `trackers/github.py`, `worktree.py`, `tests/helpers.py` and six new test
  files). Nothing under `plugins/yanf-sdlc` changed in the merge, so
  `claude plugin validate` was not rerun.
- Checked: `yanf check --task T-094` PASS (validate, components, test,
  hygiene), run on the resolved tree before the merge was committed; the
  committed tree is the same content.
- Then: `yanf advance T-094 in-verify` (previous verify report archived as
  `verify-1.md`).
