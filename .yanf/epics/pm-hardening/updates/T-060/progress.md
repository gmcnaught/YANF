# T-060 progress

## 2026-12-08
- Did: `cli._read_body(path, config)` (commit 4d3e4c0). `-` reads standard
  input. Otherwise `_body_file_path` resolves the path and checks the
  location (inside resolved `tempfile.gettempdir()` or resolved `/tmp`; not
  inside resolved `config.root` or `config.work_dir`), then the resolved path
  is opened with `os.open(resolved, O_RDONLY | O_NOFOLLOW | O_NONBLOCK)`,
  `os.fstat` confirms a regular file (else the descriptor is closed), and the
  text is read from that descriptor. Both callers pass `repo.config`.
  Messages: location refusal `--body-file must be - (standard input) or a
  file in the temp directory outside the project`; missing or non-regular
  `the body file isn't a readable regular file`; not-UTF-8 and read errors
  keep `can't read the body file: …`. All `usage`, exit 2, no path.
- Did: `tests/test_body_file.py` (20 tests): both commands on `github`
  (FakeGitHub) and `markdown`, plus direct tests of `_read_body` (flags and
  the single open by resolved path, a link swapped in between check and
  open, descriptor closed for a directory and a FIFO, NUL/empty path, temp
  directory read per call).
- Did: `docs/cli.md`, Comments and Posting-the-digest sections (the
  `--body-file` bullets and exit-2 lines). The two `--body-file` argparse
  help strings in `cli.py` now say "in the temp directory".
- Existing tests changed (Description item 3; nothing else in these files):
  - `tests/test_tracker_comment.py`: new module helper `body_dir(test)` (one
    `tempfile.mkdtemp()` per test, removed with `addCleanup`);
    `CommentCase.body_file`, `MarkdownTest.comment` and `MarkdownTest._body`
    write `body.md` there;
    `test_a_missing_or_unreadable_body_file_exits_2_with_no_call` builds its
    missing path, directory (`a-directory`, was `self.tmp / ".yanf"`) and
    not-UTF-8 file there. Imports: `shutil`, `tempfile`, `Path`.
  - `tests/test_report_post.py`: `PostMixin.body_dir()` the same;
    `PostMixin.body_file` writes `digest.md` there; the missing/unreadable
    test as above; the `(self.tmp / "digest.md").unlink()` line in
    `test_unauthenticated_on_the_lookup_is_auth_and_changes_no_local_file`
    is dropped. Imports: `shutil`, `tempfile`, `Path`.
  - No other existing test passed a project body file to these commands
    (`tests/test_report_digest.py` line 349 passes `x.md` to `report digest`,
    which refuses the flag before any read).
- Decided: one addition beyond the task text. After the `is_relative_to`
  checks, each parent of the resolved path is compared with the project root
  and `work_dir` by `os.path.samefile`. Why: on a case-insensitive volume
  (macOS default) `Path.resolve()` keeps the spelling given, so a project
  that lives in the temp directory could be reached as
  `/private/tmp/YANF-TEST-…/file` and pass the string comparison. It only
  refuses more. Test:
  `test_the_project_is_recognised_under_another_spelling_of_its_path`
  (skips on a case-sensitive file system).
- Decided: a path that can't be resolved (NUL byte, symlink loop) or is empty
  gets the location refusal, since nothing about it can be shown or checked.
- Check: `yanf check --task T-060` ok, 105.68 s of 120 (alone).
  `test_body_file` takes about 6 s serial.
- Open (residuals, none new to the plan): `O_NOFOLLOW` guards only the last
  component, so a parent directory replaced by a link between the check and
  the open is followed; a hard link in the temp directory to a file elsewhere
  on the same volume is a regular file there and is accepted; `TMPDIR` is
  read as set (PRD R4).

## 2026-12-08, after the harness-engineer's review (commit a3c8eae)
- Did (1): the dot-dot case in `tests/test_body_file.py` climbs
  `len(d.resolve().parts)` levels and asserts it reaches `/`. Passes with the
  default TMPDIR and with one six levels deeper under the temp directory.
- Did (2): `must_not_hang(seconds=5)` in `tests/test_body_file.py`
  (`signal.alarm`, handler raises AssertionError, old handler restored and
  alarm cancelled) wraps both FIFO cases. Checked once by hand that it fires
  on a blocking FIFO open.
- Did (3): `docs/cli.md` Comments section lists the three limits of the path
  rule (TMPDIR as set, a hard link in the temp directory, a parent directory
  swapped between check and open); the post section points to them.
- Did (4): `cli.BODY_READ_LIMIT` = 1 MiB. A file whose `st_size` is over it
  is refused after the fstat, unread, descriptor closed; standard input is
  read with `read(limit + 1)`. Message `the body is larger than 1 MiB`,
  `usage`, exit 2. Tests for both, through the commands on both trackers and
  on `_read_body`. Documented in both `docs/cli.md` sections.
- Decided: the read from the file is bounded the same way as standard input
  (`read(limit + 1)`, then refused if over), because the file can grow
  between the fstat and the read. Text reads count characters, so the result
  is also measured in UTF-8 bytes and refused if over the limit; a read can
  therefore hold up to about 4 MiB of multi-byte text before it is refused.
- Check: `yanf check --task T-060` PASS in 102.27 s (alone).
