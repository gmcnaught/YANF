# T-176 progress

## 2026-12-09
- Did: `Config.load` (`plugins/yanf/lib/yanf/config.py`) now raises
  `YanfError(code="bad-config")` for a `yanf.toml` that isn't UTF-8 (message
  names `yanf.toml`, the byte offset and the decoder's reason) and for a
  wrong-typed top-level key, checked after parsing and before `Config` is
  built. Added the module-level constant `TOP_LEVEL_TYPES` next to
  `CONFIG_NAME`, the type-name table `TOML_TYPE_NAMES`, and one helper,
  `_check_top_level`. New tests in `tests/test_config_fail_closed.py`
  (17 tests). No change to `hooks.py` or `cli.py`.
- Did: tests cover each acceptance criterion: the `\xff` byte; each of the
  eight table keys, `tracker` and `forge` set to `3`, and `forge` as a table;
  the valid forms; the shipped template, YANF's own `yanf.toml`, and what
  `yanf init` writes with no `--tracker` and with each choice read from the
  argument parser; `status`, `next`, `check` and `gate approve prd/x` with
  `--json` against a syntax error, a non-UTF-8 byte and `gates = 3` (exit 2,
  `errors[0].code == "bad-config"`, empty stderr, no traceback).
- Decided: `forge` is checked as a string, not a table, as the task and epic
  say. This corrects PRD R1; the pull request description must state it.
- Decided: messages are `yanf.toml: <key> must be <expected>, not <found>`,
  e.g. `yanf.toml: gates must be a table ([gates]), not an integer`;
  `tracker` reads `a string or a table ([tracker])`. Only the first wrong key
  (in `TOP_LEVEL_TYPES` order) is reported.
- Decided: the existing `TOMLDecodeError` message is unchanged (T-177 reads
  the parse error's line from it). `OSError` isn't caught: a missing or
  unreadable file stays an internal error; a test pins it.
- Decided: `profile`, `maintenance`, `extend` and unknown keys aren't checked;
  a test pins that they still load with a wrong type.
- Check: `yanf check --task T-176` PASS (validate, components, test, hygiene)
  before the commit; rerun after it, see the task's `check.json`.
- Open: none. For the reviewer: T-177 makes any `bad-config` from here deny
  agent Bash and edit calls, so a key in `TOP_LEVEL_TYPES` with a type some
  valid config doesn't use would lock a project out. The harness-engineer
  step in verify is added by hand (task Technical Notes).

## 2026-12-09 (harness review fix)
- Did: `Config.load` accepts a leading UTF-8 byte order mark (commit
  `aca1982`). It reads the bytes, drops a leading `EF BB BF`, decodes as
  UTF-8 and parses with `tomllib.loads`. Before, tomllib rejected the BOM as
  a syntax error, which T-177 would turn into a lockout for a project whose
  editor writes one.
- Decided: only a leading BOM is dropped; one later in the file is still a
  syntax error, and a UTF-16 BOM is still not UTF-8 (`bad-config`). The
  non-UTF-8 message's byte offset counts from the start of the file, BOM
  included. Tests pin each (19 tests in the file now).
- Check: `yanf check --task T-176` PASS on `aca1982`.
- Open: none.
