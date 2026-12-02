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

**M1 (engine core) is done**: artifacts and contracts, `status`, `next`,
`validate`, `new`, `advance`, `gate`, `deps`, `components`, `check`, `inbox`,
`readiness`, `review`, and the markdown tracker. A full lifecycle runs by hand
with no Claude involved. Next is M2: the conductor skill, default roles and
gate hooks. See the milestones in [docs/design.md](docs/design.md).

## Try it

Requires Python 3.11 or later; nothing to install.

```sh
alias yanf="python3 $PWD/plugins/yanf/bin/yanf"
cd /path/to/your/project
yanf init
yanf readiness
```

Then follow [A lifecycle by hand](docs/cli.md#a-lifecycle-by-hand).

As a Claude Code plugin (puts `yanf` on the Bash tool's PATH):

```
/plugin marketplace add gmcnaught/yanf
/plugin install yanf@yanf
```

## Layout

| Path | What |
|---|---|
| `plugins/yanf/bin/yanf` | Entry point |
| `plugins/yanf/lib/yanf/` | The engine (standard library only) |
| `plugins/yanf/templates/yanf.toml` | Default lifecycle composition |
| `tests/` | Test suite |
| `docs/design.md` | Design |
| `docs/habits.md` | Habits YANF is built around |
| `docs/cli.md` | Command reference |

## Development

```sh
python3 -m unittest discover -s tests
```

YANF uses itself: `yanf check` runs the tests through its own feedback loop,
and `yanf readiness` scores this repo.
