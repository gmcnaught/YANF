---
name: config-fail-closed
title: An invalid yanf.toml fails closed
prd: config-fail-closed
status: in-progress
created: 2026-12-09T17:29:54Z
updated: 2026-12-09T17:58:01Z
tracker_ref: "183"
---

# Epic: An invalid yanf.toml fails closed

## Overview
Delivers prd/config-fail-closed (R1 to R10). A `yanf.toml` that exists but
doesn't load stops agent work instead of turning every hook rule off, and
`yanf role new` / `yanf init` stop writing one.

| Task | Delivers | PRD |
|---|---|---|
| T-176 | `Config.load`: non-UTF-8 and wrong-typed top-level keys are `bad-config`; commands exit 2 | R1, R8 |
| T-177 | PreToolUse denies on `bad-config`; the control checkout's `yanf.toml` edit asks; hooks.py docstring | R2-R7, R10 (docstring) |
| T-178 | `role new` and `init` parse the text before writing anything | R9 |
| T-179 | CLAUDE.md, docs/design.md, docs/cli.md | R10 |

**Order.** T-176 and T-178 are independent (wave 1). T-177 needs T-176's
load-time checks for its wrong-type and non-UTF-8 criteria, so it is stacked
on it. T-179 follows T-177 so the docs don't land before the behavior.

## Approach
**Context.** `hooks.handle` treats any `YanfError` from loading as "not a
YANF project". `Config` raises `bad-config` only for a syntax error; other
bad input surfaces later as `AttributeError`/`TypeError`, which the hook's
fail-open `except Exception` allows.

**Decision.** One error code carries the signal: `Config.load` raises
`YanfError(code="bad-config")` for every invalid-input case the PRD lists
(`config.py`), and the hook keys its fail-closed path on that code alone
(`hooks.py`). `no-config` and every other exception keep today's behavior.
Type checks are a small table of top-level key types in `config.py`, not a
schema. `role new` and `init` reuse `tomllib` (already used by `Config.load`)
to parse the text they are about to write.

**Alternatives considered.** A full `yanf.toml` schema (PRD Out of Scope).
Failing closed on every hook exception (rejected by the PRD: a hook bug would
lock everyone out). Replacing `role new`'s regex with tomlkit (needs a
shipping decision for the engine's first third-party import; Out of Scope).

**Consequences.** Any new `bad-config` raised anywhere a hook rule reads a
setting now denies agent work; future `Config` properties should raise
`bad-config` only for input a person must fix. Hand-written configs that
loaded before but carry a wrong-typed top-level key now stop agents until
fixed. A broken `yanf.toml` in a parent folder (e.g. `~/yanf.toml`) blocks
agents in non-YANF projects below it; the denial names its path (T-179
documents it). A bug that rejects a valid file can't be repaired by editing
it, since commands exit 2 too; the escape is `claude plugin disable
yanf@yanf` (or reinstalling the previous release) and a session restart.

**PRD interpretation.** R1 lists `forge` among keys that must be tables, but
every config writes `forge = "github"` and the engine reads it as a name.
T-176 checks `forge` as a string. T-176's pull request description states
this correction to PRD R1.

**Post-release smoke test** (PRD Verification Plan, extended): in a temporary
project with the installed plugin, break `yanf.toml`; confirm a Bash call is
denied and the repair edit of `yanf.toml` is asked; then run
`claude plugin disable yanf@yanf`, restart the session, and confirm the Bash
call is allowed (the escape works); re-enable with
`claude plugin enable yanf@yanf`.

## Contracts
Implementers may not change these; they must keep passing:
- The command contract: `--json` prints exactly `{"ok", "data", "errors",
  "next"}`; exit 0 / 1 (`YanfFail`) / 2 (`YanfError`).
- The hook protocol: `yanf hook` exits 0 and prints hook JSON or nothing,
  for every payload.
- No `yanf.toml` above the cwd: the hook returns no decision.
- Internal errors other than `bad-config` fail open and append to
  `.yanf/cache/hook-errors.log`.
- Existing hook tests (`tests/test_hooks.py`, `tests/test_hooks_tools.py`,
  `tests/test_hooks_evidence.py`, `tests/test_builder_roles.py`) pass
  unchanged.
- The shipped template and YANF's own `yanf.toml` load, and a successful
  `yanf role new` / `yanf init` writes the same bytes as before.
