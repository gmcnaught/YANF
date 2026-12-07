# T-038 progress

## 2026-12-06
- Did: `NativeCommand` gains `pushes` (required, no default) and `note`
  (default `""`), both in `as_dict`. `BaseDriver` gains `native_names`
  (the declared commands; `native_<name>` holds each), `_declared()`,
  and the guard `_native(command, *extra)`: declared by identity, not
  rewriting, then `argv[1:] + extra`, returning the `Completed`.
  `run_native` calls the guard and raises `host-error` on a non-zero exit
  (same message as before). `native()` lists every declared command.
- Did: GitHub declares `submit` (`gh stack submit --auto --open`,
  `rewrites: false`, `pushes: true`), `restack`, `view`, `init`, `add`;
  adds `stack_view`, `stack_init`, `stack_add`, `stack_submit` and
  `edit_pr`. GitLab's two declarations gain `pushes: true` and a note.
  Docstrings of base.py, github.py and gitlab.py updated.
- Did: tests in `tests/test_forge_drivers.py` for every acceptance
  criterion; `tests/test_forge_open.py` has `submitted(calls)` and the nine
  submit assertions use it (6 negative, 3 positive including the
  `seq.index` one); one assertion pins the full argv and, with it, that an
  open runs no other `gh stack` command than `--help`.
- Commits: 168301c (drivers and their tests), e9bbda3 (open tests).
- Decided: GitHub's `restack` (`gh stack sync`) is declared `pushes: true`.
  The acceptance criterion names only `rewrites: true` for it; `gh stack
  sync` force-pushes, so `true` is what is true.
- Decided: `pushes` has no default, so a declaration can't omit it.
- Decided: "declaration removed" is tested by patching `native_names`
  without the command; "equal but undeclared" by passing a copy of each
  declaration to `run_native`. With one attribute read by both the method
  and the guard, a `stack_*` method can't be handed an equal copy.
- Decided: `stack_init` refuses an empty list, a non-list and a bare
  string for `branches` with `bad-branch` (a string would be split into
  letters; no branch would make `gh stack init` prompt).
- Decided: the guard matches by identity, so `run_native` no longer
  accepts a `NativeCommand` that is merely equal to a declared one. No
  caller in `plugins/` builds one.

### Blocked
- `yanf check --task T-038`: validate and components pass; test fails with
  exactly one failure, in a file outside `scope`:
  `tests/test_forge_restack.py:850`
  (`RestackNativeGitHubTest.test_the_choice_is_the_drivers_declaration`,
  added by T-040, merged after T-038 was planned). It asserts
  `GitHubDriver.native_restack.as_dict()` equals exactly
  `{"command", "argv", "rewrites"}`. T-038 requires `pushes` and `note` in
  `as_dict`, so the two can't both hold.
- Not done: no edit to `tests/test_forge_restack.py` (outside scope, and
  the epic's contract says existing restack tests keep passing except
  assertions named in the task; this one isn't named).
- Need: a person adds `tests/test_forge_restack.py` to T-038's scope and
  names the assertion. The change is then two lines: the expected dict at
  lines 850-851 gains `"pushes": True` and the note (or compares
  `command`/`argv`/`rewrites` only). Nothing else in the suite fails.
- Alternative (not recommended): leave `pushes`/`note` out of `as_dict`
  when unset. It contradicts "both in `as_dict`" and the preflight
  criterion.

### Unblocked (scope change in T-038.md, 2026-12-07)
- Did: the expected dict in
  `RestackNativeGitHubTest.test_the_choice_is_the_drivers_declaration`
  gains `"pushes": True` and the note's full text (exact equality kept).
  No other line of `tests/test_forge_restack.py` changed.
- `yanf check --task T-038`: PASS (validate, components, test).
- Open: the guard tests were not mutation-tested.

### Review FAIL at dd89c00 (R6: the declaration says what is true)
- Did: note text only. The submit note and the module docstring no longer say submit
  "can not run without a terminal"; they say what --auto and --open do, including that
  --open marks existing pull requests in the stack ready for review and no ref check sees
  it. The init and add notes say each creates a missing branch and switches the current
  checkout to the top branch unless it is checked out in another worktree (v0.3.0).
  The restack note is unchanged, so tests/test_forge_restack.py is unchanged.
- Did: test_preflight_declares_native_commands pins the new phrases.
- yanf check --task T-038: PASS.
