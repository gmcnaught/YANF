## 2026-12-06
- Did: `forge/open.py`: today's `run` is now `_run`; the new `run` writes
  `updates/T-NNN/open.json` (`code`, `message`, `at`, `branch`, `commit`) when
  `_run` fails with `needs-person`, `host-error`, `push-rejected`,
  `push-failed` or `unsafe-push`, re-raises the failure unchanged, and deletes
  the note on any returned `Result`. Written through a temp file and
  `os.replace`; `message` goes through `hostcli.redact`.
- Did: `lifecycle.py`: `open_note_path(task)`, `open_failure(repo, task)` (the
  one place that decides whether a note is current), `held_ships(repo)`;
  `next_actions` skips the ship action while `open_failure` returns a value.
- Did: `inbox.py`: `open-failed` item (`PRIORITY` 2, same as
  `restack-conflict`), built by `_open_failed_item`.
- Did: `cli.py` `cmd_next`: `next` is `["yanf inbox"]` and the text names the
  held tasks when any are held; otherwise output is as before.
- Did: `tests/test_forge_open_note.py`, 35 tests, written first and seen
  failing (19 failures, 8 errors) before the implementation.
- Decided: the path helper lives in `lifecycle.py`, not `inbox.py`. The stale
  check needs `lifecycle.verified_commit`, and `next_actions` needs the same
  check, so `inbox` imports `lifecycle` (no cycle: `lifecycle` imports neither
  `inbox` nor `gates`).
- Decided: `yanf next` holds a ship action exactly when `yanf inbox` shows the
  item. So a note on a task whose epic is archived holds nothing (the task
  text only names staleness for `next`); otherwise a ship action could vanish
  with nothing in the inbox to say why.
- Decided: with `--stage` other than `ship`, `yanf next` doesn't add
  `yanf inbox` to `next` (the held action wouldn't have been listed anyway).
- Decided: a failure to write or delete the note (`OSError`) doesn't replace
  the open's own result.
- Decided: the inbox redacts the note's message again when it shows it, in
  case the file was edited by hand.
- Decided (acceptance criterion 5): a successful rerun moves B to `in-pr`,
  which adds B's `review-pr` item, so `yanf status`'s inbox count is the same
  before and after (one item left, one arrived). The literal "drops by one" is
  asserted where nothing else changes: a note on a task already `in-pr`,
  removed by an "already open" rerun.
- Open: `yanf check --task T-039` passes only with `TMPDIR` given by its
  canonical path (`/private/var/folders/…/T/`). With this shell's default
  (`/var/folders/…/T/`, a symlink) four tests in `tests/test_e2e_fixture.py`
  fail at `self.assertEqual(r.stdout.strip(), str(self.tmp.resolve()))`:
  `make_fixture.sh` prints the logical path. The same four fail in the control
  checkout without this change, and T-037's `check.json` shows the same
  failure. Not in this task's scope; needs its own fix.
- Open: `worktree-mismatch` and `push-rejected` aren't raised by `open.py`
  today, so their tests raise them through a patch (`_run`, `hostcli.push`).
