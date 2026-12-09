# Working on YANF

YANF is a composable product and software factory for Claude Code. Read
`docs/design.md` before changing behavior; `docs/cli.md` is the command
reference.

## Layout

- `plugins/yanf/` — the core plugin. `bin/yanf` is the entry point; the engine
  is the `yanf` package in `plugins/yanf/lib/yanf/`. `hooks/hooks.json` wires
  the guardrails; `skills/run` is the conductor (`/yanf:run`).
- `plugins/yanf-sdlc/` — the default roles (`agents/`) and stage and practice
  skills (`skills/`) that `yanf.toml` binds to.
- `plugins/yanf/templates/yanf.toml` — the default lifecycle composition.
- `tests/` — unittest suite; `tests/helpers.py` runs commands in-process
  against a temporary project.
- `.yanf/` and `yanf.toml` — YANF's own lifecycle state (dogfooding). Its
  impact rules make changes to the guardrails high risk; `.claude/agents/` and
  `.claude/skills/` hold YANF's project roles (`skill-author`,
  `harness-engineer`).

## Rules

- **Python 3.11+. Reuse maintained components.** Prefer a maintained
  open-source library, a Claude Code feature or a code-host feature over
  hand-written parsers, protocol code or enforcement. There is no
  standard-library-only rule. A third-party import in the engine needs a way
  to ship with the plugin (vendored or installed); settle that before the
  first one is added.
- **Every command returns a `Result`.** With `--json` it prints exactly
  `{"ok", "data", "errors", "next"}`. Exit codes: 0 ok, 1 expected failure
  (`YanfFail`), 2 usage or environment error (`YanfError`). Don't print from
  command code; return data and a `render` function. The one exception is
  `yanf hook`, which speaks Claude Code's hook protocol: hook JSON on stdout,
  exit 0, and it fails open on an internal error (errors go to
  `.yanf/cache/hook-errors.log`). A `yanf.toml` that exists but doesn't load
  (`bad-config`) fails closed: PreToolUse denies every Bash and edit call,
  except an Edit, Write or MultiEdit of the control checkout's `yanf.toml`,
  which asks.
- **Scripts never call a model.** If something needs judgment, report the
  facts and let an agent decide.
- **State comes from files.** Don't add caches that can drift; computed data
  under `.yanf/cache/` is for timings only and is gitignored.
- **Contracts live in `schemas.py`.** New artifact types, statuses or
  transitions go there, with tests.
- When adding a command, register it in `cli.COMMANDS` and in
  `components.KNOWN_SCRIPTS` (a test checks they match).

## Commands

```
python3 -m unittest discover -s tests     # run the tests
python3 plugins/yanf/bin/yanf check       # same, through YANF's own feedback loop
python3 plugins/yanf/bin/yanf readiness   # how ready this repo is for agents
```

## Don't

- Weaken gates, hooks or permission rules without a person's approval; those
  changes are high risk by design (§11.1).
- Edit `.yanf/` artifacts' `approved_by` or `status: approved` by hand.
