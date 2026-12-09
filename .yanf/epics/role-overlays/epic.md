---
name: role-overlays
title: "Role overlays: adapt a default role without forking it"
prd: role-overlays
status: in-progress
created: 2026-12-08T20:06:31Z
updated: 2026-12-09T18:14:10Z
tracker_ref: "102"
---

# Epic: Role overlays: adapt a default role without forking it

## Overview
Delivers prd/role-overlays (R6 to R9 and R11). A project writes a small file,
`.yanf/roles/<slot>.toml`, and `yanf roles build` generates a project agent
from the base role plus that file. The generated agent can have fewer tools
than its base and never more.

| Task | Delivers | PRD |
|---|---|---|
| T-082 | Finding and reading a base agent file; generating an agent file; the marker line | R7 |
| T-083 | Reading an overlay file, with every refusal | R6 |
| T-084 | `yanf roles build` and `--dry-run`; the reserved `yanf-` prefix | R7 |
| T-085 | `yanf roles build --check`; the same states in `yanf components` | R8 |
| T-086 | The hook rules, with their rows in `docs/cli.md` | R9, part of R11 |
| T-087 | The rest of the documentation | R11 |

**What prd/role-proposals can depend on.** Until this chain has merged, only
T-087, its last task: T-083, T-084 and T-085 each already have a task stacked
on them, and a second one couldn't open its pull request. Once the chain has
merged, depending on the specific task is enough:
- T-083: the overlay format and `overlays.load`, which raises the R6 codes.
- T-084: the command, and `roles.py` as it changes there.
- T-085: `--check`.

## Approach
One chain, T-082 to T-085 and then T-087, and T-086 alone beside it. T-086
reads only the command text, the edited path and the file being edited, so it
needs no other task.

Four plans need a person's approval. T-086 changes `hooks.py`. T-082, T-083 and
T-084 match no high-impact rule but are rated high by hand, because
`agentfile.py` and `overlays.py` decide which tools a generated agent has. T-085
only reads and reports, so it stays medium.

**Modules.** Two new ones, so that `roles.py` stays about scaffolding:
- `agentfile.py` knows agent files: where they are, their frontmatter, and
  how to write a generated one. It knows nothing about overlays.
- `overlays.py` knows overlay files, and does the build and the check.

**Interfaces** (later tasks are written against these):

| Name | Meaning |
|---|---|
| `agentfile.find_base(config, ref, plugin_roots)` (T-082) | The path of the base's file. `plugin_roots` is `{plugin: directory}`. Raises `YanfFail` `base-not-found` or `base-ambiguous` |
| `agentfile.parse(text)` (T-082) | The file's `tools`, `skills`, `model`, `effort`, body and frontmatter key names. `tools` is `None` when there is no `tools` line. Raises `YanfFail` `bad-base` |
| `agentfile.generate(...)` (T-082) | The generated file's text, from the base's text and the overlay's values |
| `agentfile.marker(text)` (T-082) | The marker's four values, or `None` when it is missing or malformed |
| `overlays.load(config, slot, plugin_roots)` (T-083) | The checked overlay of one slot. Raises `YanfFail` with an R6 code, or one of `find_base`'s and `parse`'s |
| `overlays.build(config, plugin_roots, dry_run)` (T-084) | R7's data |
| `overlays.states(config, plugin_roots)` (T-085) | R8's state of each slot. Never raises because of an overlay, an agent file or a skill |

**The marker**, always the line after the frontmatter's closing `---`:
```
<!-- yanf-generated base=<ref> base_sha256=<hex> overlay_sha256=<hex> content_sha256=<hex> -->
```
T-086 looks for a line that starts with `<!-- yanf-generated`. T-082 writes
it. Each has a test with the literal text, so neither imports the other.

**ADR: agent frontmatter is edited line by line, and unclear input is refused.**
*Context:* R7 copies the base's other frontmatter lines byte for byte. The
engine's own parser (`frontmatter.py`) accepts a small subset of YAML and
would reject or rewrite valid agent files.
*Decision:* `agentfile.py` finds the few keys it needs by line and leaves the
rest alone. A file where it can't be sure what those keys say (a duplicate
key, a quoted key, no closing `---`) is refused with a new code, `bad-base`.
*Alternatives considered:* a full YAML reader (no third-party imports);
guessing (a wrong guess about `tools` widens a role).
*Consequences:* an unusual base needs tidying before it can have an overlay.

**Interpretations of the PRD** (T-087 documents the ones users can see):
- *`bad-base`* is not in R6's list. See the ADR.
- *Tool names.* R6 accepts "any non-empty list" when the base has no `tools`
  line. A name with a newline could then add a frontmatter line, which the
  Verification Plan rules out. Names must match `[A-Za-z0-9_-]{1,128}`,
  otherwise `bad-overlay`. Patterns like `Bash(git *)` are out of scope anyway.
- *`base`* must be one plugin or `local`, one colon and one plain file name.
  Anything else, such as `local:../x`, is `bad-overlay`. A `local:yanf-…` base
  is `generated-base` even when its marker is gone.
- *`stale` needs an overlay.* Otherwise every orphan would be `stale`, which
  comes first in R8's list, and no orphan would fail the check.
- *`stale` covers the binding too.* A generated file that matches its overlay
  has no effect while its slot is bound to the base, so that is not `current`.
- *Symlinks.* An overlay file or `.yanf/roles` that is a symlink is
  `bad-overlay`: edits to its target wouldn't ask (R9).
- *`unbuilt` and `orphan`* are reported even when the base can't be found:
  they come before `unknown` in R8's list. `base-ambiguous` counts as "can't
  be found".
- *A generated file whose frontmatter can't be read* although its hash matches
  is `widened`: its tools can't be shown to be within the base's.
- *Deletions come after `yanf.toml` is rewritten.* R7 writes `yanf.toml` last.
  Deleting a generated file before that would leave its slot bound to nothing
  if the run stopped in between.
- *Profiles.* The build reads and writes the base `[roles]` table only,
  whatever profile is selected.

**For the owner to decide:**
- *Before T-082 starts: the impact rule.* The plan's reviewer recommends adding
  `plugins/yanf/lib/yanf/agentfile.py` and `plugins/yanf/lib/yanf/overlays.py`
  to the high-impact rule in `yanf.toml`. The verify skill adds
  `harness-engineer` only from a matched rule; until then T-082, T-083 and
  T-084 ask for that step by name. The edit is the owner's.
- *When approving T-083's plan: keys that Claude Code ignores in plugin
  agents.* Its sub-agents documentation (checked by the plan's reviewer) says
  `permissionMode`, `hooks` and `mcpServers` are ignored in a plugin's agent
  and honored in a project's. R7 copies a base's lines as they are, so a build
  could give an agent permissions its base never had in effect. Recommended:
  refuse such a plugin base as `bad-base`. That changes R7, so it isn't
  planned; T-083 says where it would go. No `yanf-sdlc` agent has these keys,
  so saying no leaves a risk only with other plugins' agents.

## Contracts
These must keep passing unchanged.
- `tests/test_hooks*.py`, `tests/test_chat_approvals.py`.
- `tests/test_builder_roles.py`, `tests/test_lifecycle.py`,
  `tests/test_check_inbox_readiness.py`, `tests/test_frontmatter.py`,
  `tests/test_e2e_fixture.py`.
- The test that `cli.COMMANDS` and `components.KNOWN_SCRIPTS` match.
- `tests/test_subprocess_guard.py`: no new entry in `SUBPROCESS_ALLOWANCE` or
  `FROZEN_ALLOWANCE` (a test may start 100 subprocesses).
- In a project with no overlay and no generated agent, every command's output
  is as before, and nothing under `~/.claude` is read.
- Not changed: `lifecycle.py`, `schemas.py`, `gates.py`, `risk.py`,
  `hooks/hooks.json`, the template, this repository's `yanf.toml` and every
  agent file.
- `yanf check` within its 120-second budget.
- The `--json` envelope `{ok, data, errors, next}` and exit codes 0, 1, 2.

Tests never read the developer's own `~/.claude`: every test that looks up a
plugin's agent sets `CLAUDE_CONFIG_DIR` to a temporary directory.

## Owner's steps
- **Approve four plans:** T-082, T-083, T-084 and T-086. The two decisions
  above go with them.
- **Merge T-086, release it and update the plugins before T-084 starts.** Hooks
  run from the installed plugin, and an engine in a task's worktree acts on
  the control checkout. Without the hook installed, an agent could run the
  build there without anyone being asked.
- **Release and update again after T-085 merges.**
- **The PRD's last criterion**, once, after that: the scratch-project run with
  a reviewer overlay. It is the only proof that Claude Code dispatches the
  generated agent and reports it to hooks as `yanf-reviewer`.
