# T-054 progress

## 2026-12-07
- Did: `log.read_tolerant`; `report.py` (`digest`, `parse_since`, text render, `post` stub exiting 2
  `not-implemented`); `cli.cmd_report` and the `report` parser (`action` in digest/post, `--since`,
  `--body-file`, `--date`); `report` moved from `PLANNED_SCRIPTS` to `KNOWN_SCRIPTS` and
  `cli.COMMANDS`; `docs/cli.md` entry and section; `tests/test_report_digest.py` (19 tests,
  in-process, about 1.6 s alone). Commit 4714df9 on yanf/pm-digest/T-054.
- Decided: `gate-approve` is in `moved` only for a `prd/` ref, as `from: in-review, to: approved`
  (coordinator's change from the plan review; a test covers a real task plan approval being absent).
- Decided: `digest(repo, since)` takes the `--since` text (None means `1d`) and returns a `Result`,
  as the epic's Approach says.
- Decided: `done_since` and `unblocked` use "moved to done in the window and still done", so they
  agree with `done`.
- Decided: data has a `warnings` list (always present), holding the skipped-lines warning.
- Decided: `unblocked` rows are `{ref, title, depends_on}`; in text they print under MOVED, since
  R3 says the text shows the same facts under five headings.
- Decided: `digest` refuses `--body-file` / `--date`, and `post` refuses `--since` (exit 2 `usage`).
- Decided: an epic is left out only when its status is `done` and it has no `advance … done` event
  in the window. An `archived` epic is therefore listed (the literal reading of "not already done").
- Open (blocker): the criterion "the command starts no subprocess" can't be met inside scope.
  `Config.__init__` (`config.py`, not in scope) runs `git rev-parse` twice to find the checkout a
  command was run from, for every command; `yanf inbox` starts the same two. The test asserts
  what is true: `report.digest(repo)` starts none, and the command starts exactly what
  `Config.load` starts. Options: (a) reword the criterion to "adds no subprocess to config
  loading; no host call"; (b) add `config.py` to scope and make `work_dir` lazy.
- Open: `yanf check --task T-054` passes but took 147 s, 147 s and 148 s against the 120 s budget,
  with the machine's load average at 16 the whole time. Not shown to be caused by this change;
  needs one run on a quiet machine.
