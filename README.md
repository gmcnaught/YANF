# YANF

A composable product and software factory for Claude Code.

YANF is a small Python engine plus a way to compose **skills**, **roles**
(subagents) and **scripts** into a software development lifecycle: idea →
PRD → epic → tasks → pull request. A person approves the PRD and merges the
pull request; components do the rest.

- **Scripts do the rote work, agents do the judgment.** The `yanf` CLI handles
  state, validation, scheduling, checks and reports, and returns JSON for
  agents to act on.
- **Every stage can be swapped.** `yanf.toml` maps stages to components; add
  roles and stages, or replace components, with a config change.
- **Trackers:** GitHub Issues, Jira, or markdown files only, via adapters.
- **Gates are enforced by hooks and branch protection**, not instructions.
- **Built for how people work best with agents:** you set direction and
  judge results; `yanf inbox` is the only place you need to look. See
  [docs/habits.md](docs/habits.md).

## Status

**M2 is done.** `/yanf:run` takes an idea to a pull request with Claude Code:
- the conductor skill
- the default roles: Senior Product Manager, Software Architect, Principal
  Reviewer and Implementer
- stage and practice skills
- one git worktree per task
- approval packets and PR bodies with a review guide
- hooks that keep approvals, merges and skipped checks with people

The engine (M1) still runs a whole lifecycle by hand with no Claude. M2.5 is done:
YANF planned and built M3 (the GitHub tracker and `yanf forge`) through its own
lifecycle; the Jira tracker is deferred. See the milestones in [docs/design.md](docs/design.md).

## Try it

Requires Python 3.11 or later; nothing to install.

```sh
alias yanf="python3 $PWD/plugins/yanf/bin/yanf"
cd /path/to/your/project
yanf init
yanf readiness
```

Then follow [A lifecycle by hand](docs/cli.md#a-lifecycle-by-hand).

As Claude Code plugins:

```
/plugin marketplace add gmcnaught/yanf
/plugin install yanf@yanf          # engine on PATH, /yanf:run, /yanf:init, hooks
/plugin install yanf-sdlc@yanf     # default roles and stage skills
```

Then `/yanf:init` in your project, add an idea (`yanf new intake "…"`) and
`/yanf:run`. You approve PRDs and high-risk plans with `yanf gate approve` in
your own terminal, and merge the pull requests.

## Layout

| Path | What |
|---|---|
| `plugins/yanf/bin/yanf` | Entry point |
| `plugins/yanf/lib/yanf/` | The engine |
| `plugins/yanf/hooks/hooks.json` | Guardrail hooks (`yanf hook …`): YANF's own rules (approvals, merges, roles, task scope) |
| `.pre-commit-config.yaml`, `.claude/settings.json` | File hygiene and secret scanning (pre-commit, gitleaks), and permission rules for the usual wrong commands |
| `plugins/yanf/skills/` | `/yanf:run` (conductor) and `/yanf:init` |
| `plugins/yanf/templates/yanf.toml` | Default lifecycle composition |
| `plugins/yanf-sdlc/` | Default roles (`agents/`), stage and practice skills (`skills/`) |
| `tests/` | Test suite; `tests/e2e/` builds a fixture for runs with Claude |
| `docs/design.md` | Design |
| `docs/habits.md` | Habits YANF is built around |
| `docs/cli.md` | Command reference |

## Development

```sh
python3 -m unittest discover -s tests
```

YANF uses itself: `yanf check` runs the tests through its own feedback loop,
and `yanf readiness` scores this repo.

Releases are published from CI when a version bump reaches `main`; see
[Releasing](docs/cli.md#releasing).
