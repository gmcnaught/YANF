# Changelog

## Unreleased

### Guardrails on shared, managed tools
- **The hook holds only YANF's own rules** (`hooks.py`: 1,674 lines to 332):
  the merge commands, the approval command, approval fields, lowered ratings,
  the audit log, `yanf.toml`, planning roles, task scope, skipped checks and
  `subagent-stop`. These decide as before.
- **Removed from the hook:** the shell reader with its one allowed push form,
  the git settings rules, and the check-evidence rules (`check.json`, a verify
  report's `commit:`). Commands they denied by mistake now run: a search for
  the words `git push`, a here-document that mentions git settings, git
  output piped to `python3`. Every hook rule now fails open.
- **What got looser: a project whose code host doesn't protect its base
  branch has no check on pushes to it.** Protect the base branch on the host
  (pull request required, no force push, no deletion). `/yanf:init` says so
  and offers a pre-commit config and permission rules; `yanf readiness` has a
  new `hygiene` check that reports whether CI runs a pre-commit config. The
  hook takes effect when this release is installed.
- **In this repository:** `.pre-commit-config.yaml` (pre-commit-hooks and
  gitleaks, pinned, checks only, plus `yanf validate`), run by a `hygiene`
  entry under `[feedback]` and by a `hygiene` CI job that also scans every
  file's contents for secrets; `.claude/settings.json` denies the usual
  merge, force-push, push-to-`main` and `--no-verify` commands. Permission
  rules catch mistakes and aren't a security boundary.
- **Owner's step after merge:** add `hygiene` to the "Protect Main" ruleset's
  required status checks. `test (3.11)` and `test (3.13)` are already
  required, and GitHub's push protection for secrets is already on. Require a
  check by the name shown on a pull request: a matrix job reports as
  `test (3.11)`, never as `test`, and requiring a name that never reports
  blocks every merge.

## 0.4.0 — 2026-12-08

### PM loop on GitHub Issues, by hand (M4, first slices)
- **`yanf tracker comment <ref> --body-file <path|-> [--key K]`:** posts a
  comment on an epic's or task's issue. With `--key`, a later call with the
  same key edits that comment.
- **`yanf report digest [--since]`:** project facts since a time, from
  local files and the audit log: what needs a person, what moved, what is
  stale, epic progress, new intake. `moved_summary` has one entry per
  artifact.
- **`yanf report post --body-file <path|-> --date D`:** one digest comment
  per day on a pinned issue labelled `yanf-digest`; a second post the same
  day edits it.
- **Skill `yanf-sdlc:pm-pass` and role `pm-pass`:** one PM pass run by
  hand: read the digest, comment on stuck tasks, post the day's digest.
- `tracker sync` creates no issue for an artifact that is already done.

### Guardrails on public writes
- **Outgoing-body check** on every comment and digest: refuses host tokens,
  keys of five other services, private key blocks, URLs carrying a user or
  password, and credential query parameters (`secret-in-body`); redacts
  bare credentials and authorization headers with a warning; limits of
  60,000 characters and 120,000 bytes, checked again after redaction.
- **Markers match only the posting account's comments.** Another account's
  comment that carries a marker is ignored and counted in a warning. The
  account is read once, before any write.
- **`--body-file` is standard input or a regular file in the temp directory
  outside the project**, at most 1 MiB; anything else exits 2 `usage`
  without showing the path.
- Other people's comments can no longer stop a post by making the redacted
  comment list unreadable.
- The merge hook also denies merges through `gh api` and `glab api`, with
  any id in place of the number.

### Forge
- `forge open` creates the native GitHub stack; its failures reach the
  inbox.
- `forge restack` syncs a dependent branch GitHub already rewrote, and moves
  a dependent whose pull request already merged to done.
- `forge preflight` reports base-branch protection from GitHub rulesets.

### Fixes
- The suite passes under a symlinked `TMPDIR` (the macOS default).

### Changed behaviour
- `--body-file` no longer accepts a file inside the project, also when run
  by hand.
- With `tracker = "github"`, `/yanf:run` syncs to the repository without a
  separate stop.
- Keyed comments and `report post` exit 1 `gh-failed` under a GitHub App
  installation token, such as Actions' `GITHUB_TOKEN`: it cannot read the
  account.

### Known gaps
- **The pass's command limits are instructions, not hook-enforced.** Only
  the body-file location and the body checks are enforced by the engine. A
  file redirected into standard input is not detected (I-039).
- **Not exercised against GitHub:** a marker comment by a second account
  (unit tests only), and the `pm-pass` role itself (passes so far ran with
  a stand-in agent following its charter).
- **Redacted host output:** a credential query value is hidden only up to
  its first quote, backslash or angle bracket. The same value is refused in
  an outgoing body.
- **The URL-credentials pattern is slow** on some long inputs, about 2s at
  60,000 characters (I-038).
- No unattended schedule, `tracker pull`, proposals or watch stage yet.
- Jira tracker still deferred (T-005).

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
