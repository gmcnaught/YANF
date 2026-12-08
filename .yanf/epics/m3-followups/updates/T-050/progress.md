# T-050 progress

## 2026-12-07
- Did: `yanf forge preflight` reports `base_protection`
  (`branch`, `pull_request_required`, `force_push_blocked`,
  `deletion_blocked`, `source`). Commit `ee7f303` on
  `yanf/m3-followups/T-050`.
  - `forge/base.py`: `Driver.branch_protection(branch) -> dict` in the
    protocol; `PROTECTION_FLAGS` and `protection(branch, source, flags)`
    build the five-key dict.
  - `forge/github.py`: `branch_protection` makes one call,
    `gh api repos/{owner}/{repo}/rules/branches/<branch>`, through
    `self._json` (so `hostcli.run`: retries, `auth`/`unreachable` mapping,
    redaction). The branch goes through `check_branch`. Raises `host-error`
    on a non-zero exit, output that isn't JSON, or JSON that isn't a list.
  - `forge/gitlab.py`: three `null`, `source: "not-implemented"`, no call.
  - `forge/__init__.py`: `run` passes `repo.config.base_branch` to
    `_preflight(driver, base_branch)`. The shared `preflight(driver)` is
    unchanged. Rendering: today's line, one `base protection (...)` line,
    and a `warning:` line only when `pull_request_required` is `false`.
  - Tests in `tests/test_forge_drivers.py`: `BaseProtectionTest` (7 tests)
    and two `DriverTest` tests; `write_calls` treats the two-argument rules
    GET on `gh` as a read. No test id removed; `SUBPROCESS_ALLOWANCE` and
    `tests/doubles.py` untouched.
  - Docs: docs/cli.md (summary table row, `preflight` paragraph under
    "Code hosts"), docs/design.md §8 (push guardrails paragraph).
- Decided:
  - When the rules call fails, `_preflight` writes `source: "rulesets"`
    itself (the task's wording), rather than asking the driver for its
    source name. Only GitHub's method can raise today.
  - List entries that aren't objects, and a `type` that isn't one of the
    three strings (case-sensitive), are ignored rather than treated as a
    failed call. Output that isn't a list at all (an object, empty output,
    non-JSON) is a failed call: three `null`.
  - On authentication failure the result has no `render` (as before), so
    the human output for that case is unchanged; `base_protection` with
    `source: "not-checked"` is in the JSON data only.
  - GitLab's human line shows the three flags as `unknown` with source
    `not-implemented`; "couldn't be checked" is used only after a failed
    call.
  - Tests set `[git] base = "release/1.x"` in the copied project's
    yanf.toml, so the expected branch is explicit and a name containing
    `/` is shown to be passed as it is.
- Guard-removal runs (each guard removed in turn, `test_forge_drivers.py`
  run, file restored; every run exited 1):
  - rules call made on auth failure: `BaseProtectionTest.test_auth_failure_makes_no_rules_call`
  - failed rules call not caught: `BaseProtectionTest.test_a_failed_rules_call_is_unknown_not_a_failure`
    and 9 existing `PreflightTest`/`PreflightGitHubTest` tests (their rules
    call is unscripted, so it exits 1)
  - rules call moved into the shared `preflight(driver)`:
    `BaseProtectionTest.test_only_the_preflight_command_asks`,
    `StatusTest.test_ci` (over its frozen subprocess allowance) and 4 more
  - unknown rule types counted (any rule sets every flag):
    `BaseProtectionTest.test_github_rule_types`, `test_no_pull_request_rule_warns`,
    `DriverTest.test_branch_protection`
  - non-rule entries not filtered: `BaseProtectionTest.test_github_rule_types`
  - non-list output accepted: `test_a_failed_rules_call_is_unknown_not_a_failure`
  - `warning:` also for `null`: `test_gitlab_is_not_implemented_and_makes_no_call`
  - error code dropped from the rendering: `test_a_failed_rules_call_is_unknown_not_a_failure`
  - branch not passed through `check_branch`:
    `DriverTest.test_a_protection_branch_that_reads_as_a_flag_is_never_sent`
  - GitLab makes a host call: `test_gitlab_is_not_implemented_and_makes_no_call`,
    `DriverTest.test_branch_protection`
- Live run (worktree engine, `--root` the control checkout,
  `forge preflight --json`): `ok: true`, and
  `"base_protection": {"branch": "main", "pull_request_required": true,
  "force_push_blocked": true, "deletion_blocked": true, "source": "rulesets"}`.
- Check: `yanf check --task T-050` (with the I-028 `TMPDIR`) passes: all
  three checks ok, on commit `ee7f303`, clean tree.
- Open:
  - Timing. The check ran while T-048's suite and Spotlight indexing were
    using the machine (load average 13 to 21): 153s, 140s, then 127s, each
    reported `over_budget: true` against the 120s budget. The new tests
    take 2.3s run serially on their own. A timing on a quiet machine is
    still needed to confirm the 120s criterion; see the last entry below.
  - Fourth run of the check: 143s, `ok: true`, `over_budget: true`, load
    average 16 to 19. Straight after it, the unchanged suite in the control
    checkout (`python3 tests/parallel.py`, 878 tests, same `TMPDIR`) took
    140s under the same load. So the machine, not this change, accounts
    for the overrun; the 120s criterion is not shown on this machine today
    and the reviewer should time the check when nothing else is running.
  - The reviewer records the manual evidence line in the verify report
    (acceptance criterion); the live run above is the implementer's.
