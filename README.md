# YANF

A composable product and software factory for Claude Code.

YANF is a small Python engine plus a way to compose **skills**, **roles**
(subagents) and **scripts** into a software development lifecycle: idea →
PRD → epic → tasks → pull request. A person approves the PRD and merges the
pull request; components do the rest.

- **Scripts do the rote work, agents do the judgment.** The `yanf` CLI handles
  state, validation, tracker sync and reports, and returns JSON for agents to
  act on.
- **Every stage can be swapped.** `yanf.toml` maps stages to components; add
  roles and stages, or replace components, with a config change.
- **Trackers:** GitHub Issues, Jira, or markdown files only, via adapters.
- **Gates are enforced by hooks and branch protection**, not instructions.

- **Built for how people work best with agents:** you set direction and
  judge results; `yanf inbox` is the only place you need to look. See
  [docs/habits.md](docs/habits.md).

Status: design phase. See [docs/design.md](docs/design.md).
