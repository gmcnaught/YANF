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
