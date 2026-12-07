---
name: m3-followups
title: "M3 follow-ups: tests pass under macOS TMPDIR, API merge rule matches any id, preflight reports base-branch protection"
status: approved
created: 2026-12-07T23:09:37Z
updated: 2026-12-07T23:45:32Z
approved_by: gmcnaught
approved_at: 2026-12-07T23:45:32Z
intake: I-028
approved_via: chat
approved_quote: approve prd/m3-followups
---

# PRD: M3 follow-ups: tests pass under macOS TMPDIR, API merge rule matches any id, preflight reports base-branch protection

## Summary
Three small follow-ups to M3, for the owner and for agents building on the
owner's Mac (intakes I-028 and I-033, and the owner's direction in chat on
2026-12-07 that server-side branch protection, not the push hook, is the
control). The test suite passes under macOS's default temp directory; the
hook rules that deny a merge through the host API match any id, not only
digits; and `yanf forge preflight` reports whether the base branch is
protected on the host, so a project without that control finds out. Why
now: every build on the owner's machine fails `yanf check` until the first
is fixed, and the third replaces further shell parsing in the push hook.

## Problem
- **I-028.** Under macOS's default `TMPDIR` (`/var/folders/…`, a symlink to
  `/private/var/folders/…`) the suite fails: on 2026-12-07 at main 7ba43e3,
  `python3 tests/parallel.py` ran 878 tests with 5 failures, four in
  `tests/test_e2e_fixture.py` and
  `test_helpers_templates.GitCopyTest.test_yanf_runs_against_the_copy`. Each
  compares an unresolved temp path with a resolved one. The implementer of
  T-046 marked the task blocked on it, and every build that day needed
  `TMPDIR` set to a symlink-free directory.
- **I-033.** The two REST rules added by T-046 (hooks.py, `BASH_RULES`)
  need digits where the pull or merge request number goes (`\d+`). The same
  call with a shell variable or a placeholder there is allowed (harness
  review of T-046). An agent looping over pull requests would write it that
  way.
- **No report of the control.** `docs/design.md` §8 says branch protection
  on the base branch is what keeps unreviewed commits off it, and the owner
  accepted the push hook's residuals on that basis. Nothing in YANF tells a
  project whether its base branch has that protection. On YANF's own
  repository it was checked by hand through the API (I-016).

## Users
- **Owner and implementers on macOS:** run `yanf check` with no environment
  workaround.
- **Agents:** can't merge through the host API by writing the id as a
  variable.
- **A person setting up YANF in a repository:** reads `yanf forge
  preflight` and sees whether the base branch
  requires a pull request and refuses forced updates. YANF reports; it
  changes no host setting and refuses nothing on this basis.

## Requirements
R1. **Suite under a symlinked temp directory.** With `TMPDIR` pointing at a
  directory reached through a symlink, `python3 tests/parallel.py` passes.
  The fix is in the tests and `tests/helpers.py` (compare resolved paths on
  both sides, or resolve the temp directory once where it is made). Engine
  code changes only if a test shows the engine itself returns an
  inconsistent path; say so in the task if it does. No test is removed or
  skipped, and the subprocess allowance table is unchanged.
R2. **A test that keeps it fixed.** One test points `tempfile.tempdir` at a
  symlink to a real directory (made by the test, on any platform), then
  builds a project the way the suite's `ProjectTest` does and runs
  `yanf start` and `yanf show` there, asserting the paths agree. It goes
  through the same helper code the fix changes (the temp directories made in
  `tests/helpers.py`), fails on today's code, and stays inside the existing
  per-test subprocess limit.
R3. **API merge rules match any id.** In the two REST rules, the id is any
  run of characters other than `/` and whitespace. The GraphQL rule and the
  three merge-command rules are unchanged. The table test gains rows for a
  shell variable, a braced variable and a `{placeholder}` in the id's place
  (denied), for `gh` and `glab`. No rule is loosened: every command denied
  today is still denied.
R4. **Preflight reports base-branch protection.** `yanf forge preflight`
  adds `base_protection` to its data:
  `{"branch", "pull_request_required", "force_push_blocked", "deletion_blocked", "source"}`,
  each of the three flags `true`, `false` or `null` (unknown). For GitHub
  it reads the rules that apply to the base branch
  (`gh api repos/{owner}/{repo}/rules/branches/<base>`, which returned
  `deletion`, `non_fast_forward` and `pull_request` for this repository on
  2026-12-07) through `hostcli`, as one declared driver method; `source` is
  `"rulesets"`. A branch with no rules reports the three flags `false`.
  Classic branch protection isn't read (it needs admin rights); the docs
  say so. For GitLab the flags are `null` and `source` is
  `"not-implemented"`. The human rendering prints one line, and a second
  line starting `warning:` when `pull_request_required` is `false`.
  Preflight's exit code doesn't change. The call is made only by the
  `yanf forge preflight` command, with the base branch taken from the
  project's configuration; the preflight that `forge status`, `open` and
  `restack` run internally makes no new host call. When authentication
  fails, preflight returns what it returns today and `base_protection` is
  present with three `null` flags and `source: "not-checked"`.
R5. **Docs.** `docs/cli.md` describes `base_protection`; `docs/design.md`
  §8 says preflight reports the control and that classic protection isn't
  read.

## Acceptance Criteria
- [ ] The R2 test passes in CI (Linux) and fails there when the fix is
  reverted.
- [ ] Manual evidence, recorded by the implementer in the progress log and
  repeated by the reviewer in the verify report: on the owner's Mac with no
  `TMPDIR` override, `python3 tests/parallel.py` exits 0.
- [ ] `yanf check` passes within its 120s budget; no test id is removed and
  the subprocess allowance table is unchanged.
- [ ] The hook denies a `gh api` PUT whose path has `$N`, `${N}` or `{n}`
  where the pull request number goes, with and without `-async`, and the
  `glab api` form with each of the same three; it still denies the digit
  forms; it still
  allows `gh api repos/o/r/pulls/9` and `gh pr view 9`.
- [ ] `yanf forge preflight --json` in a GitHub project whose fake `gh`
  returns `pull_request`, `non_fast_forward` and `deletion` rules reports
  all three flags `true`, `source: "rulesets"` and the base branch.
- [ ] The same with an empty rule list reports three `false` flags, and the
  human rendering has a line starting `warning:`.
- [ ] The same when the rules call fails (404, unreachable, rate-limited
  after the usual retries): three `null` flags, `source: "rulesets"`,
  preflight's `ok` and exit code as today.
- [ ] When authentication fails: preflight's result is as today, with
  `base_protection` holding three `null` flags and `source: "not-checked"`,
  and no rules call is made.
- [ ] A GitLab project reports `null` flags and `source: "not-implemented"`,
  and makes no extra host call.
- [ ] `yanf forge status`, `open` and `restack` make no rules call: their
  existing tests pass with the subprocess allowance table unchanged.
- [ ] Manual evidence, recorded by the reviewer in the verify report: run
  against this repository, `yanf forge preflight --json` reports
  `pull_request_required: true`, `force_push_blocked: true`,
  `deletion_blocked: true`.

## Failure Behavior
- The rules call fails for any reason: the failure is caught, the flags are
  `null`, the rendering says "couldn't be checked" with the code, and
  preflight otherwise behaves as today. Error text is redacted as other
  host output is.
- The host returns rule types YANF doesn't know: they are ignored; the
  three flags come only from `pull_request`, `non_fast_forward` and
  `deletion`.
- A repository protected only by classic branch protection reports three
  `false` flags from rulesets. That is a false warning; the docs name it,
  and it errs toward telling the person to look.
- The id pattern in R3 also denies text that mentions such a path with any
  word in the id's place. That false denial is accepted, as for the
  existing merge rules.
- A temp directory that can't be resolved (R1): the test errors as any
  failed setup does; nothing is skipped.

## Verification Plan
- R1, R2: the suite run twice in the task's worktree, once with the default
  temp directory and once through a symlink made for the run; both results
  recorded in the progress log. The R2 test is shown failing with the fix
  reverted.
- R3: rows in the existing table test through `hooks.handle`; the
  harness-engineer reviews the hook change (impact rules route it).
- R4: unit tests with the fake `gh` (rules present, empty, call fails,
  authentication fails; GitLab), asserting the recorded host calls. One run
  against this repository, recorded in the verify report.
- A stranger is kept out as today: the new host call is a read; no setting
  on the host is changed and no gate depends on the result.

## Out of Scope
- Refusing `forge open`, restack or any other command when the base branch
  is unprotected. This PRD reports only.
- Reading classic branch protection, required approvals or bypass actors.
- A `yanf readiness` finding for branch protection. Readiness reads files
  only and makes no host call; a person runs `yanf forge preflight`.
- GitLab protected-branch settings.
- Turning protection on for the person.
- Further changes to the push or merge hook rules, including the false
  denials of text that mentions a merge command (I-032), quoted paths and
  the auto-merge mutations (I-033's lows).
- The other untriaged intake items (I-020 to I-025, I-029).

## Open Questions
None
