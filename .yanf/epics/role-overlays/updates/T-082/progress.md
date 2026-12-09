# T-082 progress

## 2026-12-09
- Did: added `plugins/yanf/lib/yanf/agentfile.py` (`find_base`, `parse`, `generate`, `marker`,
  plus `content_sha256`) and `tests/test_agentfile.py` (33 tests, one or more per acceptance
  criterion). No other file changed; `schemas.py`, `components.py` and every agent file are
  untouched. Nothing calls the module yet.
- Did: compared `parse` with PyYAML on about 304,000 generated frontmatter blocks in a scratch
  script (not in the suite; the engine and the tests import no YAML library). Of the 8,566
  blocks `parse` accepted, none differed from PyYAML in keys, `tools`, `skills`, `model` or
  `effort`.

Interface, for T-083 to T-085:
- `parse(text)` takes str or bytes and returns a frozen dataclass `AgentFile(tools, skills,
  model, effort, body, keys)`. `tools` is `None` without a `tools` line and `[]` for an empty
  one; `skills` is `[]` in both cases.
- `generate(base_text, slot, base, *, tools=None, model=None, effort=None, add_skills=None,
  charter=None, overlay_sha256=None)` returns the text.
- `marker(text)` returns `{"base", "base_sha256", "overlay_sha256", "content_sha256"}` or `None`.
- `content_sha256(text)` is the hash T-085 compares with the marker's.
- `REF_RE` is the plain-reference pattern; `MARKER_PREFIX` is `<!-- yanf-generated`.

Decisions:
- Decided: `parse` refuses more than the criteria list, always as `bad-base`: a frontmatter
  line containing `---`; a tab, a carriage return, U+0085, U+2028 or U+2029 in the
  frontmatter; any key twice (not only `tools`); a value of any key that opens a quote or a
  bracket and doesn't close on the same line; a value that starts with `&`, `*` or `!`.
  Why: PyYAML reads `description: "a` / `tools: Read"` (second line in the first column) as
  one description and no `tools` key, so a line scan can't trust a `tools:` line after an
  open quote. The exact rule Claude Code uses to find the closing `---` is unknown here, so a
  `---` inside the frontmatter is refused instead of guessed.
- Decided: of the criterion's "YAML's list or `bad-base`" cases, the quoted strings
  (`tools: "Read, Edit"`) give the list; every form with `#`, a block scalar, a multi-line
  flow list, an anchor or an alias is `bad-base`.
- Decided: in `[...]` and block lists, an item with a comma (`[Read, "Edit, Write"]`,
  `[Bash(a, b)]`) is `bad-base`: YAML makes it one item, and Claude Code may split it again.
- Decided: a tool name with a quote character in it (`Bash(echo "x")`) is `bad-base`.
- Decided: `find_base` stops at the first place that is named for the plugin. A
  `plugin_roots` entry, or a `plugins/<plugin>` directory in the repository, that lacks the
  agent is `base-not-found`; `installed_plugins.json` is not tried. `components._resolve`
  does the same for the repository directory. `local:` never uses `plugin_roots`.
- Decided: in `installed_plugins.json`, one malformed entry under a `<plugin>@…` key makes the
  whole lookup `base-not-found`, even when another entry is good. A relative `installPath`
  and a JSON key given twice are `base-not-found` too. Paths are compared after resolving
  symlinks.
- Decided: `generate` raises `ValueError`, not `YanfFail`, for a value the overlay's checks
  (T-083) should have refused: a slot or skill that isn't kebab-case, a tool name outside
  `[A-Za-z0-9_-]{1,128}`, an empty `tools`, a `tools` name the base lacks, a model or effort
  outside R6's pattern, a base reference that isn't plain. It then parses its own output and
  raises if the values don't read back. Why: this module decides the tools of the generated
  agent, so it doesn't rely on its caller alone. The R6 codes stay T-083's.
- Decided: a model or effort that YAML wouldn't read as a string (`[1m]`, `true`, `1.5`) is
  written in double quotes.
- Decided: with no `add_skills` to add, the base's `skills` lines are kept as they are, even a
  block list. They are rewritten as `skills: [a, b]` only when a skill is added.
- Decided: keys the base lacks are added at the end of the frontmatter, in the order `name`,
  `tools`, `model`, `effort`, `skills`.

Open:
- The task says of `generate`'s values "any value may be absent", which includes
  `overlay_sha256`, but the marker needs four values. Without one, `generate` writes the
  SHA-256 of zero bytes. If the reviewer prefers a required argument, it is a one-line change.
- The task's example shows no marker line in the output; the description and R7 put it after
  the frontmatter. The test for the example expects the marker there.
- Unknown: how Claude Code splits a `tools` string and where it ends the frontmatter. The
  parser follows the task's rule (commas outside parentheses) and refuses the unclear forms.
  The PRD's last criterion (the scratch-project run) is the check against Claude Code itself.
- The technical notes ask for `harness-engineer` as a verify step; no impact rule adds it.

## 2026-12-09, after the harness review
- Did: `parse` now also reads `disallowedTools` (`AgentFile.disallowed_tools`, `[]` without
  the key; an unclear value is `bad-base`). `generate` raises `ValueError` for an overlay
  tool the base disallows, and checks the same on the text it reads back.
- Decided: a disallowed entry with a pattern (`Bash(rm *)`) refuses the tool's name (`Bash`)
  too. Why: if `tools` wins over `disallowedTools` in Claude Code (unknown), writing
  `tools: Bash` would drop the pattern's limit.
- Decided: without an overlay `tools`, a base that lists a tool in both `tools` and
  `disallowedTools` is copied as it is: the generated agent then says what the base says.
- Did: `overlay_sha256` is a required keyword argument of `generate`. This closes the first
  Open item above; the hash of zero bytes is no longer written.
- Did: the `AgentFile` docstring says an empty `tools:` line reads as `[]` here although YAML
  reads null and Claude Code may give every tool, so T-083 and T-085 must not report such a
  base as having no tools. The subset check against `[]` stays, with a test.
- Did (second harness review): a `disallowedTools` entry now also covers every tool of an
  MCP server it names (`mcp__gh` covers `mcp__gh__create_issue`) and every name its `*`
  matches (`mcp__gh__*`, `Web*`). Tests cover each form, with and without a base `tools`
  line, and one test turns the first check off to reach the read-back check.
- Open, for the owner at T-083's plan approval (the epic's second decision): `generate`
  still copies a base's `permissionMode`, `hooks` and `mcpServers` lines byte for byte, as R7
  says. Claude Code ignores those keys in a plugin's agent and honors them in a project's,
  so a generated agent could get permissions its base never had in effect. The harness
  review rated this high; it is left unchanged here by the team lead's instruction.
