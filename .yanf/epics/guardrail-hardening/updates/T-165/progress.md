# T-165 progress

## 2026-12-08
- Did: one commit on `yanf/guardrail-hardening/T-165`, `9ecedb7`.
  - `util.py`: `REFUSED_CHARS`, `has_refused`, `check_value(value, what)` (exit 2 `bad-value`,
    names `what`, never the value). `actor(check=True)` checks the name as given and says
    whether it came from `YANF_ACTOR`, git's `user.name` or `USER`.
  - `cli.py`: checks at the top of `new`, `advance` (only to `blocked`), `gate approve`
    (`--as`, `--quote`, the actor when `--as` is absent), `review record` (the actor, first),
    `risk set`, `tracker record`; all before the project is loaded. `Parser` subclass with
    `allow_abbrev=False`, used for the root, the shared parent and every subparser.
  - `roles.py`: `--description` checked first in `roles.new`.
  - `frontmatter.py`: `dump` raises `bad-value` (`YanfError`) for a refused character in a
    scalar, a list entry or a key.
  - `artifacts.py`: `save` builds the text, parses it, compares keys and values with types,
    and only then makes the directory and writes.
  - `validate.py`: `bad-value` for a loaded value that holds a refused character, and for a
    carriage return at a frontmatter line end, read from the bytes.
  - `config.py`: `work_dir` is a property computed when asked for; `Config.load` starts no
    process.
  - Tests: `tests/test_bad_values.py` (new, 11 tests) and `tests/test_frontmatter.py`
    (10 added). Table-driven, in-process; one test starts git (the worktree check).
- Timing of `yanf check --task T-165`, same machine, one run each:
  before 103.85 s (test 103.44 s); after 80.89 s (test 80.5 s). `over_budget` false.
- Decided:
  - Carriage returns on disk: a file whose every line ends `\r\n` isn't reported. Any other
    file with a carriage return at a frontmatter line end is, including one `\r\n` line in a
    file that otherwise uses `\n`. That is the task's wording ("for all its line ends"); it
    is strict for files with mixed line ends. A carriage return in the body isn't reported.
  - Other refused characters on disk are judged on the loaded value, so a tab used as
    spacing after the colon, or one that loading strips from the end, isn't reported.
  - The on-disk check is in `validate_artifact`, so it also stops `advance` and
    `gate approve` on such a file (`invalid`), not only `yanf validate`.
  - `save` compares types too (`True` isn't `1`, `1.5` isn't `"1.5"`). A list entry holding
    both a double quote and a comma doesn't read back today and is now refused at save.
  - `work_dir` isn't memoized: it is read at most twice per command, and no cache can drift.
  - git's `user.name`: the one line end git prints is dropped before the check; anything
    else in it is refused.
  - `gate check` doesn't check `--as` or `--quote`: it writes nothing.
- Changed rows in existing tests: none. No contract test changed; `SUBPROCESS_ALLOWANCE` and
  `tests/baseline/` untouched.
- Open:
  - Values with no row in R1's table (`--prd` with a trailing break, which `normalize_ref`
    strips before the lookup) get no check at the command; the writer refuses them, before
    anything is written.
  - `docs/cli.md` doesn't mention `bad-value` or the single spelling yet (T-170).
  - The worktree is based on `db70a55` (local `main`). Whether that is the remote's `main`
    wasn't checked.

## 2026-12-08, after the first verify
- Did: merged `origin/main` (`94795b7`; the branch was 16 commits behind), then `68a9d0d`.
  - Names: `check_name` and `validate.py`'s `bad-name` use `NAME_RE.fullmatch`. A name ending
    in a line feed, a carriage return or the pair is exit 2 `bad-name` for `role new`,
    `new prd` and `new epic`; nothing is created and `yanf.toml` is unchanged. The same
    change for the other end-anchored patterns in scope: `artifacts._ID` (`next_id`), the id
    pattern in `normalize_ref`, and `frontmatter._INT`.
  - `Artifact.save` encodes the text before making the directory; text that isn't UTF-8 is
    exit 2 `bad-value`, and the file is written with `write_bytes`. `roles.new` does the same
    for the agent and skill files, which it writes itself.
  - `util.REFUSED_CHARS` and the tests write U+0085, U+2028 and U+2029 as escapes; a test
    reads `util.py` and fails on a literal one.
  - Tests: 3 added in `tests/test_bad_values.py` (`NameTest`), 3 in `tests/test_frontmatter.py`.
- Timing: `yanf check --task T-165` 82.25 s (test 81.86 s), `over_budget` false. Before the
  task: 103.85 s.
- Decided: `frontmatter._KEY` and `artifacts._EMPTY_ITEM` keep `match`: both run on lines
  already split on line feeds.
- Open: `lifecycle.py:344` partial save (out of scope; the lead files it as intake).
