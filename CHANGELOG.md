# Changelog

## 0.3.0 — 2026-12-03

### Trackers and code hosts (M3)
- **`yanf tracker sync` for GitHub** (`tracker = "github"`): preflight
  checks, then a sync that only sends what changed through `gh`; a
  `[tracker]` table with a status map; each epic and task records its issue
  in `tracker_ref`.
- **`yanf forge`** with GitHub and GitLab drivers: preflight and status.
  - `yanf forge open` pushes the verified commit and opens or reuses the
    task's pull request, recording its URL in the task's `pr` field. Every
    stacked ancestor must be verified or already on origin.
  - `yanf forge restack`: after a merge, retargets the child PRs and merges
    the new base into them.
- **Host CLI runner** with backoff, token redaction and a push guard: it
  refuses unless origin has exactly one URL.
- The skills use them: `open-pr` calls `yanf forge open`, and the conductor
  syncs the tracker and restacks.
- An end-to-end fixture with `tracker = "github"`, plus docs for trackers and
  forges.

### Guardrails: pushes and verify bound to a commit
- **Push rule:** the hook allows one explicit form,
  `git [-C path] push [safe flags] <remote> <src>:<dst>`. It finds every git
  invocation in a command and fails closed. Agents may run only git
  builtins.
- **Git config:** the hook denies config overrides, config writes and edits
  to config files.
- **Verify evidence:**
  - `check.json` records the head, branch and whether the tree was clean.
  - The hook denies hand edits to `check.json` and to a verify report's
    `commit:`.
- **Commit binding:**
  - `review record --verdict PASS` binds the verified commit; the verify
    schema gains `commit`.
  - `in-pr` requires that commit at the local tip, with origin absent, equal
    to it, or an ancestor of it.

### Test suite
- `yanf check` runs in about 25–35s, down from about 105s, without losing
  any behaviour: cached project templates, subTests for near-identical
  cases, one caller where a rule ignores the caller, and a stdlib parallel
  runner (`tests/parallel.py`) as the `[feedback]` test command. CI still
  runs the suite serially.
- A per-test subprocess guard fails any test that starts more than 100
  subprocesses, unless it is in a frozen allowance table.
- New tools under `tests/`:
  - `timings.py`: per-test timings; it exits 1 above half of the
    `[feedback]` budget.
  - `coverage_diff.py`: line coverage capture and compare.
  - `suite_ledger.py`: proves a change keeps every test id, assert, case and
    caller, or maps it in `tests/condensed/`.
- Fixed a CI-only failure (a git commit in a test had no identity) and a
  flaky template-copy test.

### Releases
- Releases publish from CI: when a new version reaches `main`, the release
  workflow tags `v<version>` and creates a GitHub Release with that
  version's section of this changelog.

### Known gaps
- **Jira tracker deferred** (T-005).
- **Evidence-edit bypasses** (I-015): the hook can be talked around. A
  structural fix (signing or recomputing evidence) is planned.
- **Push-hook residuals** (I-016) are accepted. The server-side "Protect
  Main" ruleset is the control: no direct pushes to main, PRs required, and
  stale reviews dismissed.

## 0.2.0 — 2026-12-02
- **M2:** the conductor (`/yanf:run`), default roles, guardrail hooks,
  per-task worktrees, approval packets and chat approvals.

## 0.1.0
- **M1:** the yanf engine core: artifacts, validation, lifecycle, gates,
  `yanf check`, inbox and readiness.
