---
name: config-fail-closed
title: An invalid yanf.toml fails closed
status: approved
created: 2026-12-09T16:41:16Z
updated: 2026-12-09T17:27:39Z
approved_by: Grant McNaught
approved_at: 2026-12-09T17:27:39Z
intake: I-053
approved_via: chat
approved_quote: "approve T-128 T-134 T-131 T-114 T-107 prd/config-fail-closed, T-071 test edit"
---

# PRD: An invalid yanf.toml fails closed

## Summary
When a project's `yanf.toml` exists but can't be read, YANF's hooks today
treat the directory as "not a YANF project" and enforce nothing. This change
makes that case fail closed: the PreToolUse hook denies Bash and edit calls,
except an edit to `yanf.toml` itself, which asks the person, and the
reason names the error. It also stops `yanf role new` from writing a
`yanf.toml` that doesn't load, which is how I-053 found the gap. Why now:
T-167, the mitigation I-053 named, was discarded on 2026-12-09, so nothing
else covers it.

## Problem
- Observed (`hooks.py:83-86`): `handle` catches every `YanfError` from
  `Config.load`, `bad-config` (a TOML syntax error, `config.py:112-113`)
  included, and returns no decision. Every hook rule (merge and approval
  denials, scope, the audit log, done-means-checked) is then off for every
  session in that project.
- Observed (`roles.py:69-78`, from I-053, found in T-165's harness review):
  `yanf role new` finds `[roles]` only as a plain header at column 0. With a
  hand-written variant (indented, `[ roles ]`, `["roles"]`, dotted or inline)
  it appends a second `[roles]` table and writes the file, which then fails
  to parse.
- Observed (plan critique, 2026-12-09): a wrong-typed table the hook reads
  doesn't raise `bad-config`. `gates = 3` raises `AttributeError`, and
  `roles = 3` or `stage = 3` raise `TypeError`/`AttributeError`; the hook's
  general `except Exception` (`hooks.py:92`) then allows the call, so with
  `gates = 3` an agent's `yanf gate approve` is not denied.
- Observed (plan critique): a `yanf.toml` that isn't UTF-8 raises
  `UnicodeDecodeError`; the hook allows every call and `yanf status` exits 1
  with a traceback.
- The owner, in chat on 2026-12-09: "we should fail closed, an invalid
  yanf.toml should exit as a failure."
- No incident: no session is known to have run with an unloadable
  `yanf.toml`. The shipped template is safe.

## Users
- **Agents in a YANF project** (conductor, implementers, reviewers): with an
  invalid `yanf.toml` they can still read (Read, Grep, Glob aren't matched by
  the hook) and can propose an edit to `yanf.toml`; every other Bash, Edit,
  Write, MultiEdit or NotebookEdit call is denied until the file loads.
- **The person**: approves or refuses the repair edit when asked, or fixes
  the file in their own editor. Their own terminal is unaffected; `yanf`
  commands they run already exit 2 on `bad-config`.
- **Directories without `yanf.toml`** (any non-YANF project): unchanged; the
  hook enforces nothing there.

## Requirements
1. **What counts as invalid.** `Config.load` raises `YanfError` with code
   `bad-config` when `yanf.toml` is not valid TOML, is not UTF-8 (today a
   `UnicodeDecodeError`), or when a top-level key `Config` reads has the
   wrong type: `lifecycle`, `roles`, `stage`, `feedback`, `risk`, `gates`,
   `forge`, `git` and `pm`, when present, must be tables, and `tracker` a
   string or a table. These type checks run at load, not when a rule first
   reads the key. Keys inside those tables aren't checked here; this is not
   a full schema (Out of Scope).
2. **Hook, PreToolUse.** When `find_root_from(cwd)` finds a `yanf.toml` and
   loading it, or reading any setting while applying the rules, raises
   `bad-config`, the hook returns `deny` with a reason that contains the
   error's message, the path of the `yanf.toml`, and how to repair it (edit
   the file; any `yanf` command in a terminal prints the error).
3. **Repair path.** Exception to 2: an Edit, Write or MultiEdit whose
   `file_path` resolves to the control checkout's `yanf.toml` (the one that
   failed to load) gets `ask`, so the person confirms. Any other path is
   denied, a task worktree's copy of `yanf.toml` included (today that one
   gets `ask`), and so is every Bash command, even one that would rewrite
   `yanf.toml`.
4. **No `yanf.toml` found** (`no-config`): unchanged, no decision.
5. **Other internal errors** (any exception that isn't a `bad-config`
   `YanfError`): unchanged; the hook fails open and records the traceback in
   `.yanf/cache/hook-errors.log`.
6. **SubagentStop** is unchanged: on `bad-config` it returns no decision.
   Without a loaded config it can't tell a builder from any other subagent,
   and PreToolUse already denies the work.
7. **The hook still exits 0** and speaks Claude Code's hook protocol (deny is
   a decision on stdout, not a crash), per CLAUDE.md's hook exception.
8. **Commands.** Every `yanf` command that loads `yanf.toml` exits 2 with
   code `bad-config` and the error message when it doesn't load, the
   non-UTF-8 case included. A test pins it for `status`, `next`, `check` and
   `gate approve`.
9. **`yanf role new`** checks first, before writing any file (today it writes
   the agent and skill files, `roles.py:62-65`, before `yanf.toml`): it parses
   the `yanf.toml` text it would write with `tomllib` and confirms the new
   role is in the parsed `roles` table. If either fails it writes nothing,
   exits 1 (`YanfFail`, code `roles-header`) with a message that contains
   `[roles]` and says to add the role by hand. `yanf init` parses the
   template text it writes the same way before writing it.
10. **Docs.** CLAUDE.md's hook rule, the `hooks.py` module docstring (lines
    31-33), `docs/design.md` (around line 707) and `docs/cli.md` (around line
    1025) say that hook rules fail open on an internal error and that an
    invalid `yanf.toml` fails closed, with the repair path.

## Acceptance Criteria
- [ ] With `yanf.toml` holding a TOML syntax error, a PreToolUse payload for
      `Bash` with `ls` gets `permissionDecision: deny`, and the reason contains
      the parse error's line and the file's path.
- [ ] Same file: an `Edit` with `file_path` set to the control checkout's
      `yanf.toml` gets `ask`; an `Edit` of a task worktree's `yanf.toml` gets
      `deny`; an `Edit` of `src/x.py` gets `deny`; a `Bash` command that
      would write `yanf.toml` (`printf '' > yanf.toml`) gets `deny`.
- [ ] From a task worktree under `.yanf/worktrees/`, with the control
      checkout's `yanf.toml` broken, a Bash call is denied (the redirect to
      the control checkout still applies).
- [ ] With `gates = 3` (valid TOML, wrong type), a Bash call running
      `yanf gate approve prd/x` gets `deny` with the `bad-config` message.
      The same holds for `roles = 3`, `stage = 3`, `risk = 3` and
      `tracker = 3`, each with a plain `ls`.
- [ ] With a `yanf.toml` holding a byte that isn't UTF-8, a Bash `ls` gets
      `deny`, and `yanf status --json` exits 2 with
      `errors[0].code == "bad-config"` and no traceback.
- [ ] In a directory with no `yanf.toml` anywhere above it, the hook returns
      no decision.
- [ ] An exception other than `bad-config` inside a rule (forced in the test)
      still returns no decision and appends to `hook-errors.log`.
- [ ] SubagentStop with a broken `yanf.toml` returns no decision.
- [ ] In every case above the hook process exits 0 and prints valid hook
      JSON or nothing.
- [ ] `yanf status`, `next`, `check` and `gate approve` against a broken
      `yanf.toml` exit 2 with `errors[0].code == "bad-config"` under `--json`.
- [ ] `yanf role new` with each of these `yanf.toml` forms: an indented
      `  [roles]` header, `[ roles ]`, `["roles"]`, a dotted `roles.x = …` and
      an inline `roles = { … }`, leaves `yanf.toml` byte-for-byte unchanged,
      creates neither the agent file nor the skill file, exits 1 with code
      `roles-header`, and its message contains `[roles]`. With the template's
      plain `[roles]` it succeeds as today.
- [ ] CLAUDE.md, the `hooks.py` docstring, `docs/design.md` and `docs/cli.md`
      no longer say every hook rule fails open, and each describes the
      `yanf.toml` case.

## Failure Behavior
- **Bad input:** a syntax error or a wrong-typed setting is reported with
  its message and the file's path; nothing else proceeds until it loads.
- **An agent's bad repair:** the repair edit goes through `ask`, so the
  person sees it; if it still doesn't load, the next call is denied again.
- **The person away (unattended run):** `ask` can't be answered, so the run
  can't repair the file and stops on denials; that is the intended result.
- **`yanf.toml` not UTF-8:** `bad-config`, denied (requirement 1).
- **`yanf.toml` unreadable** (file permissions): an `OSError` is an internal
  error and stays fail open (requirement 5). Accepted residual: an agent
  can't make it unreadable without a Bash command the person sees, and the
  owner's criterion is agent error.
- **A wrong-typed key inside a table** (for example `gates.chat_approvals =
  "x"`): not caught at load; the rule that reads it fails open as an
  internal error (requirement 5) unless it already raises `bad-config`.
- **A hook bug** that raises `bad-config` wrongly would deny all work; the
  person fixes it from their own terminal, where the hook doesn't run.
- **Abuse:** deliberate bypass is out of scope, as elsewhere (owner's
  criterion: cover agent error).

## Verification Plan
- Unit tests in `tests/` (in-process via `tests/helpers.py`, temporary
  project) for each criterion: hook payloads for PreToolUse and SubagentStop
  with broken, non-UTF-8, wrong-typed, missing and valid `yanf.toml`; command
  exit codes; `role new` with each header form, checking `yanf.toml`'s bytes
  before and after and that no agent or skill file was created.
- `yanf check` passes in the task worktree.
- Harness-engineer review (the change touches `hooks.py`, a high impact rule).
- After release, a manual smoke test in a temporary project with the
  installed plugin: break `yanf.toml`, confirm a Bash call is denied and the
  repair edit is asked.

## Out of Scope
- A full schema for `yanf.toml` checked on every call. Only parse errors and
  `bad-config` raised by the settings a rule reads count.
- Failing closed on other internal hook errors, an unreadable file
  (`OSError`) included.
- A SubagentStop decision on an invalid `yanf.toml` (requirement 6).
- Replacing `role new`'s regex edit of `yanf.toml` with a maintained TOML
  editing library (such as tomlkit). That is the reuse-first fix, but it is
  the engine's first third-party import and needs a shipping decision first;
  requirement 9's parse check stops the harm without one.
- I-053's second item (`report post` with non-UTF-8 standard input emptying
  the day's markdown report, `trackers/markdown.py` near line 52); it goes
  back to intake as its own item.
- Releasing the plugin; the hook change takes effect for installed copies
  at the next release.

## Open Questions
None.
