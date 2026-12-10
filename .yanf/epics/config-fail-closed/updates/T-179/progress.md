## 2026-12-09
- Did: updated the three places that said every hook rule fails open
  (`CLAUDE.md` hook sentence, `docs/design.md` near line 707, `docs/cli.md`
  "When a hook fails"). Each now says rules fail open on an internal error
  and that a `yanf.toml` that exists but doesn't load (`bad-config`) fails
  closed: PreToolUse denies Bash and edit calls; an Edit, Write or MultiEdit
  of the control checkout's `yanf.toml` asks. `docs/cli.md` also has what a
  person sees, the repair steps, exit 2 `bad-config` for `yanf` commands,
  missing `yanf.toml` = no enforcement, unattended runs, SubagentStop, the
  parent-folder case and the escape for a wrongly rejected valid file.
- Confirmed against the branch's code before writing: `hooks.py` `handle`,
  `_bad_config`, `_is_repair`, `BAD_CONFIG_TOOLS`, `REPAIR_TOOLS`;
  `config.py` `TOP_LEVEL_TYPES`, the BOM handling in `Config.load`, and
  `find_root`.
- Decided: `docs/cli.md` lists `forge` as a string, as `TOP_LEVEL_TYPES`
  has it. PRD R1 lists `forge` among the tables; the PRD is outside this
  task's scope, so it is unchanged.
- Decided: the parent-folder bullet says a broken `~/yanf.toml` blocks
  projects below it "that have no `yanf.toml` of their own". The task text
  says "every project below it"; `find_root` returns the nearest `yanf.toml`
  walking up, so a project with its own file is not affected by a parent's.
- Decided: the escape names the scope to disable the plugin at (user scope,
  or project scope if the project's `.claude/settings.json` enables it), per
  the team lead's brief. Not verified at runtime here.
- Check: `yanf check --task T-179` PASS (validate, components, test, hygiene).
- Open: PRD R1's `forge` wording is still wrong; needs a person or a task
  whose scope includes the PRD.
