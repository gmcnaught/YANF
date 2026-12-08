# T-061 progress

## 2026-12-08
- Did: `report.digest` returns `moved_summary` (`_summarize`, built from the
  `moved` rows only); the text MOVED section prints it through `_moved_line`,
  then the unblocked lines. `tests/test_report_digest.py`: `KEYS` gains
  `moved_summary` (the deliberate T-054 change), six new tests, and
  `test_no_log_file` asserts `moved_summary == []`. `docs/cli.md` digest
  section: a `moved_summary` row, the MOVED line formats, the no-log sentence.
  Commit ca54cf3.
- Decided: order the summary by the position of each ref's last row in
  `moved`, not by a second sort on `last_at`. `moved` is already sorted by
  the parsed times with the log's order within a tie, so the last row's
  position is the order by `last_at` with ties in last-row order, which is
  what the description asks. A stable sort of the first-seen dict by
  `last_at` (the Technical Notes' wording) would put ties in first-row
  order instead; a test covers the difference, and one covers a `ts` written
  with a `+02:00` offset (parsed times, not strings).
- Decided: `from` null with `to` null is printed as the null-`from` case, not
  as "back to".
- Decided: no existing MOVED text assertion needed changing; the one T-054
  asserts (`T-001 First: in-pr → done`) is a prefix of the old line and the
  whole of the new one.
- Open: the text output no longer shows a move's time (the description's
  formats have none); the times are in `moved` with `--json`. Said so in
  `docs/cli.md`.
