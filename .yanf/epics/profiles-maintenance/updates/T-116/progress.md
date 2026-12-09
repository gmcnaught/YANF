## 2026-12-09
- Did: `gates.approve` now refuses first, before `repo.get(ref)`, when
  `YANF_UNATTENDED` is non-empty: `YanfFail` code `unattended`, exit 1, nothing
  written or logged. `tests/helpers.py` clears and restores `YANF_UNATTENDED`
  in `ProjectTest.setUp` and in `_project_env` (template builds). New
  `tests/test_unattended.py` (13 tests). Commit `0a1af6a`.
- Did: saw the tests fail before the engine change (20 failures, 2 errors),
  then pass. `yanf check --task T-116` PASS in 114.89s (test step 113.02s).
- Decided: any non-empty value refuses, `0`, `false` and a single space
  included (the task says "non-empty"; a test pins it). No truthiness parsing,
  so a misspelt "off" value can't turn the refusal off.
- Decided: the message is "approvals are refused in an unattended run; a
  person approves from their own session". No `ref` on the error, since the ref
  isn't read. A test checks it contains no command text.
- Decided: byte-for-byte check compares every file in the temporary project
  (artifacts, `yanf.toml`, `.yanf/log.jsonl`), not only the two artifacts.
- Decided: no existing test or assertion changed. `SUBPROCESS_ALLOWANCE` has
  no new entry.
- Open (for the reviewer): `cli.cmd_gate` runs its own checks before it calls
  `gates.approve`: `check_value` on `--as`/`--quote`, `actor(check=True)`, and
  loading the project. With the variable set, a bad `--as` value, an unusable
  actor name or a missing `yanf.toml` still gives that earlier error (exit 2)
  and not `unattended`. Each is still a refusal and nothing is approved. Moving
  the read ahead of them needs `cli.py`, which is outside this task's scope and
  against its technical note ("read the variable in `gates.approve`, not in
  `cli.py`").
- Open: the test step took 113s of the 120s `yanf check` budget on this
  machine while other builds ran alongside. The new file adds about 0.3s.
