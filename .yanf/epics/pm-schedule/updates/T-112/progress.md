# T-112 progress

## 2026-12-09
- Did: checked the branch's base before any edit (acceptance criterion 1).
  Branch `yanf/pm-schedule/T-112` is at `adeb861`, the same commit as `main`
  and `origin/main`. Impact of each listed task as committed there
  (`git grep -E "^(impact|status):" HEAD`):

  | Task | Status | Impact |
  |---|---|---|
  | T-065 | open | medium |
  | T-069 | open | medium |
  | T-071 | open | medium |
  | T-074 | open | medium |
  | T-085 | open | medium |
  | T-090 | open | medium |
  | T-098 | open | medium |
  | T-101 | open | medium |
  | T-138 | open | medium |
  | T-157 | open | medium |
  | T-160 | open | medium |
  | T-164 | open | medium |
  | T-003 | done | medium |
  | T-006 | done | medium |
  | T-036 | done | medium |
  | T-053 | done | medium |
  | T-054 | done | medium |
  | T-165 | done | medium |

  The control checkout's working copies of the same 18 files also say
  `impact: medium`, so the ratings have not been raised anywhere yet.
- Decided: blocked, as the criterion requires ("If one is still below high,
  the task is `blocked` instead"). With the four paths added on this base,
  `yanf validate` would report an error for each of these tasks and CI's
  `test` job would fail, so the branch could not merge.
- Not done: no edit to `yanf.toml`, `docs/design.md` or any test; no commit on
  the branch. The worktree is clean at `adeb861`.
- Open: step 2 of the task's order. The 18 ratings are raised to high impact
  (`yanf risk set --why`, as the epic's owner's steps say; count again first,
  and wait for any task that is `in-progress` or `in-verify`), that state
  reaches `main`, and this branch is then re-cut or updated from it. Raising
  ratings is lifecycle state on other tasks, outside this task's scope.

## 2026-12-09 (second start, base `5728070`)
- Did: checked the base again before any edit (acceptance criterion 1).
  Branch `yanf/pm-schedule/T-112` is at `5728070`, the same commit as `main`
  and `origin/main`; the worktree is clean. Impact of each listed task as
  committed there (`git grep -E "^(impact|status):" HEAD`):

  | Task | Status | Impact |
  |---|---|---|
  | T-065 | open | high |
  | T-069 | open | high |
  | T-071 | done | high |
  | T-074 | open | high |
  | T-085 | open | high |
  | T-090 | done | high |
  | T-098 | done | high |
  | T-101 | done | high |
  | T-138 | open | high |
  | T-157 | open | high |
  | T-160 | open | high |
  | T-164 | open | high |
  | T-003 | done | high |
  | T-006 | done | high |
  | T-036 | done | high |
  | T-053 | done | high |
  | T-054 | done | high |
  | T-165 | done | high |

  All 18 listed tasks are at high.
- Did: counted again with the engine. Copied the branch's `yanf.toml` and
  `.yanf/` to a temporary directory, added the four paths there
  (`hostcli.py`, `cli.py`, `.github/workflows/**` in the first rule;
  `.claude/rules/**` in the second) and ran `yanf --root <copy> validate`.
  Unedited, the worktree validates with no issue (375 checked). With the four
  paths, validate reports two `below-risk-floor` errors:

  | Task | Epic | Status | Impact | Likelihood | Scope path that matches |
  |---|---|---|---|---|---|
  | T-091 | watch-stage | discarded | medium | medium | `plugins/yanf/lib/yanf/cli.py` |
  | T-172 | guardrail-hardening | discarded | medium | low | `plugins/yanf/lib/yanf/cli.py` |

  The control checkout's copies of both files say the same.
- Decided: blocked. The task's count left out discarded tasks ("every task
  that isn't discarded"), but `yanf validate` checks them too, so with the
  rule added criterion 2 fails and CI's `test` job, which runs validate,
  fails on the pull request. The technical notes say to report and block
  when validate finds another task; raising another task's rating is not
  this task's to do.
- Not done: no edit to `yanf.toml`, `docs/design.md` or any test; no commit
  on the branch. The worktree is clean at `5728070`.
- Open: one of these, on `main`, before this task starts again:
  1. raise T-091 and T-172 to high impact with `yanf risk set --why`, the
     same way as the other 18 (both are discarded, so no approval follows
     from it); or
  2. change `yanf validate` so a discarded task isn't checked against the
     floor. That is an engine change outside this task's scope and needs
     its own task.
  After either, the edit is four paths in `yanf.toml`, the same in design
  §11.1, and `tests/test_own_impact_rule.py`.

## 2026-12-09 (third start, base `a18612b`)
- Did: checked the base before any edit (acceptance criterion 1). Branch
  `yanf/pm-schedule/T-112` is at `a18612b`, the same commit as `main` and
  `origin/main` (#206); the worktree is clean. Impact of each listed task,
  and of the two the second start found, as committed there
  (`git grep -E "^(impact|status|likelihood):" HEAD`):

  | Task | Status | Impact | Likelihood |
  |---|---|---|---|
  | T-065 | open | high | medium |
  | T-069 | open | high | medium |
  | T-071 | done | high | medium |
  | T-074 | open | high | medium |
  | T-085 | open | high | medium |
  | T-090 | done | high | medium |
  | T-098 | done | high | medium |
  | T-101 | done | high | medium |
  | T-138 | open | high | medium |
  | T-157 | open | high | medium |
  | T-160 | open | high | medium |
  | T-164 | open | high | medium |
  | T-003 | done | high | medium |
  | T-006 | done | high | high |
  | T-036 | done | high | medium |
  | T-053 | done | high | medium |
  | T-054 | done | high | medium |
  | T-165 | done | high | medium |
  | T-091 | discarded | high | medium |
  | T-172 | discarded | high | low |

  All 20 are at high impact, so the edit goes ahead.
- Did: wrote `tests/test_own_impact_rule.py` first and saw it fail (`cli.py`
  and `hostcli.py` at medium, `.github/workflows/**` and `.claude/rules/**`
  with no floor). It loads the checkout's own `yanf.toml` and calls
  `risk.floor`.
- Did: added the four paths. First rule (high): `hostcli.py`, `cli.py`,
  `.github/workflows/**`. Second rule (medium): `.claude/rules/**`. Design
  §11.1's copy of the first rule gains the same three, in the same order.
  Commit `14fc3a6`.
- Did: `yanf --root <worktree> validate --json` after the edit: 375 checked,
  0 issues (acceptance criterion 2). No task planned since the list was made
  falls below the floor.
- Did: `yanf check --task T-112` at `14fc3a6`: validate, components, test and
  hygiene all pass, 99.6 s, worktree clean.
- Decided: the test also covers `.github/workflows/**` and `.claude/rules/**`,
  the exact-path floor that `in-pr` uses, and that design §11.1's toml block
  equals `yanf.toml`'s first rule (so the two can't drift without a test
  failing). The criterion asked only for `cli.py`, `hostcli.py` and
  `report.py`; the rest costs nothing and covers the other two added paths.
- Decided: left §11.1's prose sentence above the block ("gates, hooks,
  permission settings, risk logic and role tool lists") as it is. The task
  asks for the paths only.
- Open: CI's `test` job on the pull request (acceptance criterion 5) can only
  be seen once ship opens the PR. `.claude/rules/` does not exist yet in this
  repository; the rule applies when prd/learnings-tune adds it.
