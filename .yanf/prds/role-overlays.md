---
name: role-overlays
title: "Role overlays: adapt a default role without forking it (yanf roles build)"
status: approved
created: 2026-12-08T17:50:41Z
updated: 2026-12-08T19:40:49Z
approved_by: Grant McNaught
approved_at: 2026-12-08T19:40:49Z
approved_via: chat
approved_quote: approve all 13 PRDs
---

# PRD: Role overlays: adapt a default role without forking it (yanf roles build)

## Summary

M5 slice (design §3.2, §12: "role overlays (`yanf roles build`)"), split
out of prd/extend-role-overlays, for the owner of a YANF project who wants
a default role as it is plus project knowledge. Today the only way is to
copy the role's agent file, which stops receiving updates and has no check
on its `tools` line. This PRD adds `.yanf/roles/<slot>.toml` overlays and
`yanf roles build`, which generates a project agent
(`.claude/agents/yanf-<slot>.md`) from a base role plus the overlay and
binds the slot to it. An overlay can narrow the base's tools and never
widen them; a hand-edited or widened generated file is detected; changing
an overlay or running the build asks a person. Why now: prd/role-proposals
scaffolds overlays and needs this format and command. Depends on no
sibling slice. Provides to prd/role-proposals: the overlay format and its
refusal codes (R6), `yanf roles build` (R7) and `--check` (R8).

## Problem

No intake ticket or user report exists for this; the evidence is the design
(§3.2, §4 command table, §12 M5; intake I-003) and the code.

- **Overlays don't exist.** `yanf roles build` is not a command (exit 2,
  `invalid choice: 'roles'`); `components.KNOWN_SCRIPTS` has `role` only,
  and `roles.py` implements `new` only. To give the Principal Reviewer one
  project skill, a project copies the 52-line
  `plugins/yanf-sdlc/agents/principal-reviewer.md` and stops receiving
  updates to it.
- **Nothing limits what a copied role's `tools` line says**, and nothing
  detects a later edit to it. This repository's two project roles
  (`.claude/agents/skill-author.md`, `harness-engineer.md`) are
  hand-written and reviewed under the high-impact rule; projects without
  that rule have no check.
- **The engine cannot read an installed plugin's agent file.**
  `components._resolve` reports plugin references as `unverified`
  ("installed plugins aren't visible to the engine") unless the plugin's
  source is in the repository. A build needs the base file.
- **Planning roles can write anywhere under `.yanf/`.** The hook limits
  the product manager and architect to `.yanf/**` (`hooks._edit`); a
  directory there that defines agent charters would be open to them.

## Users

- **The project owner.** Writes overlay files, runs `yanf roles build`,
  approves the prompts R9 raises, and reads what each build changed in
  its `data`.
- **An agent in any role, and the main conversation.** Cannot run
  `yanf roles build` in write mode or edit `.yanf/roles/**` without a
  person's approval; cannot edit a generated agent file with Edit/Write
  at all (R9). May run `--check` and `--dry-run`.
- **Planning roles (product manager, architect).** May still write under
  `.yanf/`, except `.yanf/roles/**`, which asks a person.
- **prd/role-proposals.** Checks a proposed overlay against R6's refusals
  at `proposal new` and calls `yanf roles build` after a person accepts.
- **CI and `yanf check`.** `yanf components` and `yanf roles build --check`
  report an edited generated file without needing the plugin cache.

## Requirements

Numbers continue from prd/extend-role-overlays (R1–R5, R10, R12, R13 are
there) so references between the two PRDs hold.

**R6. Overlay format.** `.yanf/roles/<slot>.toml`; the file stem is the
slot. Keys are `base`, `add_skills`, `add_charter`, `model`, `effort`,
`tools`; nothing else. Every refusal below exits 1 with the code shown,
before anything is written.
- The slot must pass `util.check_name` (`bad-overlay`), must not start
  with the reserved prefix `yanf-` (`reserved-name`), and must be bound
  in `[roles]` (`unbound-slot`).
- `base` (required): `plugin:agent` or `local:name`. A built-in agent
  (`config.BUILTIN_AGENTS`; no file to read) is `builtin-base`. A
  `local:` agent whose file has a `yanf-generated` marker is
  `generated-base`.
- The slot's current binding must be `base` or `local:yanf-<slot>`;
  anything else is `slot-mismatch` (the person decides which agent the
  slot means). When it is `local:yanf-<slot>`, `base` must equal the
  `base` in the generated file's marker; a different base, or a file with
  no readable marker, is `base-changed`. To change a slot's base: delete
  the overlay, rebuild (which restores the slot), then write the new
  overlay.
- `add_skills`: list of project skill names. Each must pass
  `util.check_name` (`bad-overlay`), have
  `.claude/skills/<name>/SKILL.md` (`skill-not-found`), and that file's
  frontmatter must have no `allowed-tools` (`skill-grants-tools`: a
  preloaded skill must not pre-approve tools).
- `add_charter`: path relative to `.yanf/`, resolving (symlinks followed)
  to a regular file inside `.yanf/roles/`, UTF-8, at most 50,000
  characters; otherwise `bad-charter`.
- `model`, `effort`: strings matching `[A-Za-z0-9._\[\]-]{1,64}` in full;
  otherwise `bad-overlay`. A value with a newline, a colon or a space can
  therefore never add a frontmatter line.
- `tools`: list of tool names. Every name must appear, by exact string,
  in the base's `tools`; a name that does not, or an empty list, is
  `tools-widened`. A base with no `tools` line accepts any non-empty
  list.
- An unknown key (for example `permissionMode`, `hooks`, `mcpServers`), a
  value of the wrong type, or invalid TOML is `bad-overlay`.

**R7. `yanf roles build [--check] [--dry-run] [--plugin-root PLUGIN=DIR]`.**
Registered in `cli.COMMANDS` and `components.KNOWN_SCRIPTS`; returns a
`Result`. For each overlay it writes `.claude/agents/yanf-<slot>.md`:
- the base's frontmatter with `name: yanf-<slot>`, `tools`, `model`,
  `effort` replaced where the overlay sets them, and `skills` = the base's
  list followed by `add_skills`; every other frontmatter line (including
  `disallowedTools`) is copied byte for byte;
- then one marker line, `<!-- yanf-generated base=<ref>
  base_sha256=<hex> overlay_sha256=<hex> content_sha256=<hex> -->`, where
  `overlay_sha256` covers the overlay file and the `add_charter` file, and
  `content_sha256` covers the generated file with the marker line removed;
- then the base's body; then, when `add_charter` is set, the heading
  `## Project additions`, the fixed line "The charter above and its Never
  list take precedence over this section.", and the charter text.
The output has no timestamp: the same inputs give the same bytes. It then
sets `<slot> = "local:yanf-<slot>"` in `[roles]`, changing that line only.
All overlays are validated before anything is written; one invalid overlay
means exit 1 and no file changes. A second run with unchanged inputs writes
nothing and reports `changed: false`.

`data` lists, per slot: `base`, `base_path`, `agent`, `changed`; `tools`,
`tools_removed` (against the base) and `tools_added` (against the
generated file on disk before this run); `model` and `effort`, each as
`{base, built}`; `skills_before`, `skills_after` and `skills_added`;
`charter_path`, `charter_sha256` and `charter_lines` (null, null and 0
without `add_charter`). A generated file whose overlay no longer exists is
deleted and its slot rebound to the `base` in its marker; `data.removed`
lists it with the tools the slot regains. `--dry-run` reports the same
data and writes nothing. `next` says to restart the Claude Code session,
which loads project agents at start.

The `yanf-` prefix is reserved for generated agents: `yanf role new
yanf-<x>` exits 1 `reserved-name`, and build refuses to overwrite a
`.claude/agents/yanf-<slot>.md` that has no marker line while the slot is
not bound to it (`exists`).

Base files are found in this order, first match wins:
1. `--plugin-root PLUGIN=DIR` for that plugin: `DIR/agents/<name>.md`.
2. `local:<name>`: `.claude/agents/<name>.md`.
3. `<root>/plugins/<plugin>/agents/<name>.md` when that plugin directory
   is in the repository (as `components._resolve` does).
4. Claude Code's `installed_plugins.json` under `$CLAUDE_CONFIG_DIR/plugins`
   (default `~/.claude/plugins`). It is read only when it parses as a JSON
   object whose top-level `version` is the number 2. The candidates are
   every entry under the keys of `plugins` of the form `<plugin>@*`; of
   each entry only `installPath` is read. Exactly one distinct
   `installPath` containing `agents/<name>.md` is used; two or more is
   `base-ambiguous`. No candidate, any other `version`, a non-object, or
   unreadable JSON is `base-not-found`. Both messages name `--plugin-root`.

**R8. Drift detection.** `yanf roles build --check` writes nothing. It
validates every overlay as R6 does and classifies each slot; the first
state that applies is reported:
- `invalid`: the overlay fails an R6 check now (for example a skill in
  `add_skills` gained `allowed-tools` after the build); reported with the
  R6 code.
- `edited`: the generated file's marker is missing or malformed, or
  `content_sha256` does not match the file. Needs no base file.
- `widened`: the generated file's `tools` line names a tool the current
  base's `tools` lacks, or the base has a `tools` line and the generated
  file has none. Needs the base file.
- `stale`: the hashes of the current base or overlay differ from the
  marker's, or a regenerated file differs from the one on disk byte for
  byte.
- `orphan`: a generated file with no overlay. `unbuilt`: an overlay with
  no generated file.
- `unknown`: the base can't be found, so only the `invalid` and `edited`
  tests ran.
Any `invalid`, `edited`, `widened`, `orphan` or `unbuilt` gives exit 1
`roles-drift`, with the states in `data`; `stale` and `unknown` are
warnings with exit 0. `yanf components` runs the same classification:
the first five are `error` issues, `stale` is a `warning`, `unknown` is a
note. A slot bound to `local:yanf-<slot>` with no such file is already an
error there.

**R9. Hook rules for overlays and generated agents (`hooks.py`).**
- Bash `yanf roles build` without `--check` or `--dry-run`: `ask`, in the
  main conversation and in subagents, because it rewrites agent files and
  `yanf.toml`. The reason text names `yanf roles build --dry-run`. When
  the command has `--plugin-root` or sets `CLAUDE_CONFIG_DIR` (as an
  assignment prefix, through `env`, or by `export` in the same command),
  the reason also names the directory and says base agents will be read
  from it.
- Edit/Write/MultiEdit to `.yanf/roles/**`, in the control checkout:
  `ask`, for every caller including planning roles.
- Edit/Write/MultiEdit to a file under `.claude/agents/` whose current
  content has a `yanf-generated` marker, in the control checkout or a task
  worktree: `deny`; the reason says to change the overlay and rebuild.
These rules fail open like the other non-push rules (§8). No existing rule
changes. `hooks._slots_for` already maps `agent_type` `yanf-<slot>` to the
slot through `local:yanf-<slot>`, so a rebuilt `reviewer` or `qa` keeps
its role rules; a test pins that. Writes through other Bash commands are
not seen by the hook (same residual as for `yanf.toml`); R8 detects the
result.

**R11. Docs** (the `[[extend]]` half is in prd/extend-role-overlays).
`docs/cli.md`: `yanf roles build` with its flags, `data` fields, refusal
codes and drift states; the R9 hook rows. `docs/design.md` §3.2 and §4:
the overlay keys, the generated file's name and marker, the reserved
prefix, how the base file is found, and that the slot is rebound (the
sentence about project agents taking precedence over plugin agents does
not describe the mechanism).

**Files under the high-impact rule that must change** (owner's plan
approval and `harness-engineer` review): `plugins/yanf/lib/yanf/hooks.py`
(R9). Not changed: `lifecycle.py`, `schemas.py`, `gates.py`, `risk.py`,
`hooks/hooks.json` (its matcher already covers Bash and the edit tools),
the template, this repository's `yanf.toml`, `.claude/agents/**` and
`plugins/*/agents/**` (this repository gets no overlay). Medium-impact:
`roles.py`, `components.py`, `cli.py`. In a project that uses overlays,
every build changes `.claude/agents/**` and `yanf.toml`. If
prd/pm-schedule lands first, `cli.py` is high-impact too.

### Decisions

Decided by the owner on 2026-12-08, in chat ("accept the proposed defaults on the three drafts so far"): the
proposed default of the open question. The requirements above already
assume it.

- **Q3: Who may run `yanf roles build` and edit `.yanf/roles/**`?** Decided: both return `ask` from the hook for every caller, like `yanf.toml` edits, so an unattended run cannot change an agent file or a slot binding. Not taken: allow them unprompted, relying on tools-only-narrowed and the `.claude/agents/**` impact rule; fewer prompts, but an agent could rewrite another role's charter and model without a person seeing it in projects that lack that rule.

## Acceptance Criteria

- [ ] With an overlay `.yanf/roles/reviewer.toml` (`base` = the bound
      agent, `add_skills`, `add_charter`, `model = "inherit"`),
      `yanf roles build` writes `.claude/agents/yanf-reviewer.md` with
      `name: yanf-reviewer`, the base's `tools` line unchanged, both skill
      lists, the marker line, the base body, `## Project additions`, the
      fixed precedence line, then the charter text; and `[roles] reviewer`
      is `local:yanf-reviewer` with every other line of `yanf.toml`
      byte-identical.
- [ ] That build's `data` for the slot has `model` `{base, built}`,
      `effort`, `skills_before`, `skills_after`, `skills_added`,
      `charter_path`, `charter_sha256` (the file's SHA-256) and
      `charter_lines` (its line count).
- [ ] A second `yanf roles build` reports `changed: false` and leaves both
      files' bytes and modification times unchanged.
- [ ] `tools = ["Read", "Grep"]` against a base with
      `Read, Grep, Glob, Bash, Skill` builds, and `tools_removed` is
      `[Glob, Bash, Skill]`.
- [ ] `tools = ["Read", "Edit"]` against that base exits 1
      `tools-widened` naming `Edit`; no file is written and `yanf.toml` is
      unchanged. Same for `tools = []`.
- [ ] `model = "opus\ntools: Read, Edit, Write"` exits 1 `bad-overlay`
      and nothing is written; so do `model = "a b"`, `effort = "x: y"`, a
      65-character `model`, and an `add_skills` name `../x`.
      `model = "claude-opus-4[1m]"` builds.
- [ ] One test row each, all exit 1 with the code shown and nothing
      written: an unknown key `permissionMode` (`bad-overlay`); invalid
      TOML (`bad-overlay`); `base = "Explore"` (`builtin-base`); `base`
      naming a generated agent (`generated-base`); an overlay file
      `yanf-x.toml` (`reserved-name`); a file stem `Bad_Name`
      (`bad-overlay`); a slot not in `[roles]` (`unbound-slot`); a slot
      bound to a third agent (`slot-mismatch`); a missing skill
      (`skill-not-found`); a skill with `allowed-tools`
      (`skill-grants-tools`); `add_charter` of `../../CLAUDE.md`, as a
      symlink leaving `.yanf/roles/`, and over 50,000 characters (each
      `bad-charter`).
- [ ] After a build, changing the overlay's `base` to another agent exits
      1 `base-changed` and changes nothing; deleting the overlay,
      rebuilding, then adding the overlay with the new base builds.
- [ ] Two overlays, one invalid: exit 1 and neither generated file is
      written.
- [ ] After the base file gains a line, `yanf roles build --check` reports
      `stale` with exit 0; a rebuild contains the new line and still the
      added charter.
- [ ] After one character of the generated file is changed by hand,
      `--check` reports `edited` and exits 1 `roles-drift`, with the base
      resolvable and with it not resolvable; `yanf components` exits 1.
- [ ] After the generated file's `tools` line gains `Edit` by hand and
      `content_sha256` is recomputed, `--check` exits 1 `roles-drift` with
      `widened`, and `yanf components` exits 1. Same when the `tools` line
      is deleted and the hash recomputed.
- [ ] After a skill named in `add_skills` gains an `allowed-tools` line,
      `--check` exits 1 `roles-drift` with `invalid` and
      `skill-grants-tools`.
- [ ] Deleting the overlay and running `yanf roles build` deletes the
      generated file, rebinds the slot to the marker's `base` and lists it
      in `removed`; before the build, `--check` reports `orphan`.
- [ ] `--dry-run` reports the same `data` as a build and changes no file.
- [ ] `yanf role new yanf-x` exits 1 `reserved-name` and creates nothing;
      build refuses to overwrite a hand-made
      `.claude/agents/yanf-reviewer.md` (`exists`).
- [ ] Base resolution: `--plugin-root` wins; a repository plugin directory
      is used next; a fake `installed_plugins.json` (`version` 2, one
      entry) resolves; two entries with the same `installPath` resolve;
      two distinct install paths that both hold the agent exit 1
      `base-ambiguous`; two paths of which one holds the agent resolve to
      that one.
- [ ] Each of these gives `base-not-found`: no `installed_plugins.json`;
      `version` 1; `version` 3; a JSON array; text that is not JSON; no
      key `<plugin>@…`. A test whose fake file has an extra unknown
      top-level key and unknown per-entry keys resolves as before.
- [ ] Hook: `yanf roles build` returns `ask` with and without an
      `agent_type`; `yanf roles build --check` and `--dry-run` return no
      decision; `yanf roles build --plugin-root yanf-sdlc=/tmp/p` and
      `CLAUDE_CONFIG_DIR=/tmp/c yanf roles build` return `ask` with the
      directory in the reason.
- [ ] Hook: an Edit to `.yanf/roles/reviewer.toml` by the
      `product-manager` slot returns `ask`, and so does one from the main
      conversation; an Edit to a generated agent file returns `deny`, in
      the control checkout and in a task worktree; an Edit to a
      hand-written `.claude/agents/x.md` is decided as today.
- [ ] Hook: an Edit to `src/a.py` from `agent_type` `yanf-reviewer` (slot
      bound to `local:yanf-reviewer`) is denied as a planning role.
- [ ] `tests/test_hooks*.py` pass unchanged.
- [ ] `cli.COMMANDS` and `components.KNOWN_SCRIPTS` both contain `roles`
      (the existing sync test passes).
- [ ] `docs/cli.md` and `docs/design.md` say what R11 lists (checked by
      the reviewer).
- [ ] `yanf check` passes within its 120-second budget.
- [ ] Owner's check, once, in a scratch project made by
      `tests/e2e/make_fixture.sh` with the released plugins installed: a
      reviewer overlay with one added charter line, `yanf roles build`, a
      new session, `/yanf:run` on a task in verify. Pass when the build
      call prompted for approval, the base was found without
      `--plugin-root`, and the run dispatches `yanf-reviewer`.

## Failure Behavior

- **Overlay invalid, base missing or ambiguous, tools widened:** exit 1
  with the code from R6/R7, before any write. Existing generated files and
  `yanf.toml` are untouched.
- **Write fails partway (disk, permissions):** agent files are written to
  a temporary name and renamed; `yanf.toml` is rewritten last. A run that
  stops before that leaves the slot on its previous binding; the next
  `--check` reports `stale` or `unbuilt` and a rebuild completes it.
- **`installed_plugins.json` missing, unreadable, not an object, or with
  a `version` other than 2:** `base-not-found` naming `--plugin-root`;
  nothing in the file is used. `--check` reports `unknown` and still
  tests for `invalid` and `edited`. If Claude Code changes the file's
  format, builds stop with that message until the engine is updated or
  the person passes `--plugin-root`; a wrong base is never guessed.
- **`--plugin-root` or `CLAUDE_CONFIG_DIR` points at a directory someone
  prepared:** the base read from it could carry any `tools` line. The R9
  prompt names the directory; `base_path` in `data` shows where each base
  came from. A person who sets `CLAUDE_CONFIG_DIR` in their shell before
  starting the session is not seen by the hook (accepted residual;
  `base_path` still shows it).
- **Generated file edited by hand:** `edited` (exit 1) from `--check` and
  `yanf components`; the next build overwrites it from base plus overlay,
  after R9's prompt.
- **Generated file's tools widened and its hash recomputed:** `widened`
  wherever the base resolves. Where it does not (CI without the plugin),
  not caught by this command; in a repository with an impact rule on
  `.claude/agents/**` the change is also a high-risk diff.
- **Slot bound to `local:yanf-<slot>` and the generated file deleted or
  its marker destroyed:** build exits `base-changed`; the person sets the
  slot back to the base in `yanf.toml`, deletes the file and rebuilds.
- **Charter text that contradicts the base** ("you may approve"): not
  refused; the engine does not judge prose. The hooks and the `tools`
  line still hold, the fixed precedence line precedes it, and the text is
  visible in the Edit prompt for `.yanf/roles/**` and as `charter_path`,
  `charter_sha256` and `charter_lines` in the build data.
- **Abuse: an agent tries to widen a role.** An overlay cannot add a tool
  or a tool-granting key (R6). Removing an overlay's `tools` line, or the
  overlay, restores at most the base's tools, needs R9's prompts for the
  overlay edit and the build, and is listed in `tools_added`. A base that
  gains tools in a plugin update passes them to overlays that set no
  `tools`; `tools_added` shows it at the rebuild.
- **`qa` and `reviewer` share an agent and only one gets an overlay:**
  they resolve to different agents and verify dispatches two; correct, at
  the cost of a second dispatch.
- **Unattended run meets an R9 `ask`:** not granted; the command or edit
  does not happen and the agent reports it.

## Verification Plan

- **Automated, overlay build (`tests/helpers.py` `ProjectTest`):** temp
  projects with a base under `plugins/<plugin>/agents/`, a fake
  `installed_plugins.json` through `CLAUDE_CONFIG_DIR`, and
  `--plugin-root`; byte comparisons for idempotence and for `yanf.toml`;
  one row per refusal code in R6; the `installed_plugins.json` shapes in
  R7; every drift state in R8, including the recomputed-hash cases.
- **Automated, hooks:** `tests/test_hooks.py`-style payload tests for R9,
  each rule with a test that fails if the rule is loosened; the existing
  hook tests pass unchanged.
- **Review:** the `hooks.py` task is high-impact here: owner's plan
  approval, and `harness-engineer` in verify.
- **Shared files:** prd/extend-role-overlays also changes `hooks.py`,
  `components.py`, `cli.py` and the docs. A task of this epic that
  touches one of those files is not built in parallel with another
  epic's task on the same file; the later one rebases onto the earlier.
- **Owner's check:** the last criterion, one run. It is the only proof
  that Claude Code dispatches a generated project agent under the name
  `yanf-<slot>`, reports that name to hooks as `agent_type` (the unit
  tests assume it, inferred from M2's finding in §3.1), and that the
  real `installed_plugins.json` has the shape R7 reads.
- **A stranger is kept out:** this slice reads no tracker or network
  input. Its inputs are `.yanf/roles/**` and `yanf.toml` (edits ask a
  person), project skills, and a base agent file from the repository or
  an installed plugin. The property tested is that no overlay content
  can produce a generated agent with a tool its base lacks or a
  frontmatter line the engine did not write, and that a file changed
  afterwards to have one is reported.

## Out of Scope

- `[[extend]]`, engine-computed verify steps and `--step`:
  prd/extend-role-overlays.
- Role proposals, and checking an overlay at `proposal new`:
  prd/role-proposals (it applies R6's refusals).
- Overlays for built-in agents (`Explore`, `Plan`), overlays on overlays,
  removing a base skill, replacing the charter, widening tools by any
  means.
- Changing a built slot's `base` in place (R6: delete, rebuild, start
  again).
- Tool patterns (`Bash(git *)`), `disallowedTools` edits and MCP server
  settings in overlays.
- Judging charter text for contradiction with the base.
- Per-profile overlays: prd/profiles defines profiles; a profile that
  rebinds a slot away from `local:yanf-<slot>` leaves its overlay unused
  under that profile.
- Detecting plugin updates automatically or rebuilding on session start:
  `--check` and `yanf components` report `stale`; a person rebuilds.
- Reading any Claude Code file other than `installed_plugins.json`
  version 2, or a later version of it.
- Covering Bash writes to overlays and generated files: the hook reads
  Edit/Write for these; R8 detects the result.
- Converting this repository's `skill-author` and `harness-engineer` to
  overlays; they are new roles, not adapted ones.

## Open Questions

None.
