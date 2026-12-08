---
name: m3-followups
title: "M3 follow-ups: symlinked TMPDIR, API merge rule matches any id, preflight reports base protection"
prd: m3-followups
status: in-progress
created: 2026-12-07T23:46:55Z
updated: 2026-12-07T23:50:10Z
tracker_ref:
---

# Epic: M3 follow-ups: symlinked TMPDIR, API merge rule matches any id, preflight reports base protection

## Overview
Delivers prd/m3-followups (intakes I-028, I-033; owner's chat 2026-12-07),
R1 to R5, in three independent tasks that build in parallel. Kept small at
the owner's direction (chat 2026-12-07): no requirement beyond the PRD, and
docs go in the task that changes the behaviour, not a separate docs task.

- **T-048** (R1, R2): the suite passes when the temp directory is reached
  through a symlink (macOS's default `TMPDIR`), and one new test keeps it
  that way. Tests only.
- **T-049** (R3): the two REST merge-deny rules in `hooks.BASH_RULES` take
  any id, not only digits. The harness engineer reviews it in verify
  (routed by the hooks.py impact rule).
- **T-050** (R4, R5): `yanf forge preflight` adds `base_protection`, read
  from GitHub's rules for the base branch through one declared driver
  method; docs/cli.md and docs/design.md §8.

No two tasks edit the same file, so there are no conflicts and no
dependencies: one wave.

**Environment until T-048 merges (I-028).** On the owner's Mac, `yanf
check` for T-049 and T-050 needs
`TMPDIR=/private/tmp/claude-501/s/763030440049/scratchpad/tmp`; each of
those tasks says so in its notes.

## Approach
**T-048: resolve the temp directory where the helpers make it.** The four
failures in `tests/test_e2e_fixture.py` and
`test_helpers_templates.GitCopyTest.test_yanf_runs_against_the_copy`
compare a path built from `ProjectTest.tmp` (unresolved) with one the
engine or git returns (resolved). `tests/helpers.py` makes both temp
directories: `ProjectTest.setUp` (`self.tmp`, ~line 55) and `_template`
(the template dir, ~line 318). Resolving each once where it is made
(`Path(tempfile.mkdtemp(...)).resolve()`) fixes every derived path
(`self.tmp.with_name(...)` copies, `self.origin`) at the source. `_repoint`
and `_carriers` already match both path forms, so templates keep working.
Individual tests change only if one still builds a temp path outside the
helpers. Engine code is not in scope: if a test shows the engine itself
returns an inconsistent path, the implementer stops and reports it (PRD R1).

**T-049: widen the id, nothing else.** In the two REST lookaheads,
`pulls/\d+/merge` and `merge_requests/\d+/merge` become
`pulls/[^/\s]+/merge` and `merge_requests/[^/\s]+/merge`. Every string the
digit form matches, the new form matches, so no denial is lost. The
GraphQL rule and the three merge-command rules are untouched.

**T-050: one driver method, called only by the preflight command.**
- `base.Driver` (the protocol) gains `branch_protection(branch) -> dict`
  returning the PRD's five keys. `GitHubDriver` implements it with one
  `self._run("api", "repos/{owner}/{repo}/rules/branches/<branch>")`
  (through `hostcli`, so retries, auth and unreachable mapping and
  redaction come for free). `GitLabDriver` returns three `null` flags and
  `source: "not-implemented"` without a host call.
- `forge.run` passes `repo.config.base_branch` to `_preflight(driver,
  base)`. `_preflight` calls the shared `preflight(driver)` exactly as
  today, then `driver.branch_protection(base)`. The shared
  `preflight(driver)` that `_status`, `open.run` and `restack.run` call is
  unchanged, so those make no new host call.
- The method name must not contain `merge` or `push`, and no `"merge"` or
  `"push"` argv string may appear in the forge files
  (`NoMergeNoPushTest`).

**ADR: base protection is read by the preflight command, not by the shared
preflight.**
*Context:* R4 wants preflight to report the control; `status`, `open` and
`restack` call the shared `preflight(driver)` before their first host
call, and their subprocess counts are pinned by the frozen allowance table.
*Decision:* the rules call lives in `_preflight` (the command), behind a
driver method; the shared function is not changed.
*Alternatives considered:* adding it to `preflight(driver)` (an extra host
call in every forge action, and nothing there reads it); reading it in
`yanf readiness` (readiness reads files only; PRD Out of Scope).
*Consequences:* the result is never cached or reused, and nothing can gate
on it. A project protected only by classic branch protection gets a false
`warning:`; the docs say so.

**Reuse:** `BaseDriver._run`, `hostcli.redact`, `config.base_branch`,
`check_branch`, the `tests/doubles.py` `gh`/`glab` doubles and
`hosts.script`, `ForgeProject`, the existing `test_hooks.py` table and
`bash()` helper, `class_template`/`template_steps` in `tests/helpers.py`.

## Contracts
These must keep passing. No test id in `tests/baseline/test_ids.txt` is
removed, skipped or renamed, and `SUBPROCESS_ALLOWANCE` in
`tests/helpers.py` is unchanged (pinned by `tests/test_subprocess_guard.py`;
frozen, a change needs a person).
- `yanf check` within its 120s budget. The suite is at about 99s, so new
  tests reuse existing templates and doubles rather than building new git
  fixtures where one exists.
- Hook tables: every existing row in `tests/test_hooks.py`,
  `tests/test_hooks_push.py`, `tests/test_hooks_gitconfig.py`,
  `tests/test_hooks_evidence.py`, unchanged.
- `tests/test_forge_drivers.py`: `NoMergeNoPushTest`, `StatusTest`,
  `ConfigAndLoaderTest`, and every existing `PreflightTest` /
  `PreflightGitHubTest` assertion (keys added to preflight's data, none
  removed or renamed). One helper may change: `write_calls` learns the
  rules GET is a read (T-050 notes).
- `tests/test_forge_open*.py`, `tests/test_forge_restack.py`: unchanged and
  passing with the same subprocess counts (no rules call).
- `tests/test_e2e_fixture.py`'s forge preflight assertion
  (`forge`, `authenticated`, `stacking`) unchanged in meaning.
- `yanf forge preflight --json`: `ok`, exit code and every existing key as
  today; `base_protection` is additive.
