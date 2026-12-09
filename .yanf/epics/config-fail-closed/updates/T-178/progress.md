# T-178 progress

## 2026-12-09
- Did: `roles.new` builds the new `yanf.toml` text, parses it with
  `tomllib.loads` and confirms `roles[slot] == "local:<slot>"` before any
  `mkdir` or write. On failure it raises `YanfFail` `roles-header` (exit 1);
  the message contains `[roles]` and says to add `<slot> = "local:<slot>"`
  under `[roles]` by hand. The agent/skill `mkdir` and `write_bytes` calls
  moved after the check; the `UnicodeEncodeError` handling stayed where it was.
- Did: `cmd_init` parses the template text (after the `--tracker`
  replacement) and raises `YanfError` `bad-config` (exit 2) naming the
  template path, before writing `yanf.toml` or creating `.yanf/`.
- Did: `tests/test_role_new_header.py` (8 tests): the five forms (indented,
  `[ roles ]`, `["roles"]`, dotted, inline) each exit 1 `roles-header` with
  `yanf.toml` byte-identical and no `.claude/` directory; the plain header
  writes the same agent, skill and `yanf.toml` bytes as before (literal
  fixtures for the two files, the template plus one line for `yanf.toml`);
  a `yanf.toml` with no roles table still gets `[roles]` appended; `init`
  with and without `--tracker` writes the same bytes; a non-TOML template is
  refused with nothing written.
- Observed: before the change, all five forms exited 0 and wrote the files
  (the test failed with exit 0 for the first form). After: 8 tests pass and
  `yanf check --task T-178` passes (validate, components, test, hygiene).
- Decided: `import tomllib` is inside `cmd_init`, not at the top of `cli.py`
  (the task limits the `cli.py` edit to `cmd_init`'s body; T-071 also edits
  `cli.py`).
- Decided: no `schemas.py` change. `roles-header` is an error code, and no
  error codes are registered there.
- Decided: all five forms fail at the parse step (the appended second
  `[roles]` table is a duplicate), so the "parses but binding missing" branch
  has no test of its own; it is kept because the task requires it.
- Open: T-158 (role-proposals) plans an overlapping parse check with
  `bad-config`; per the task notes, whichever lands second keeps
  `roles-header` for the header case.
