# T-109 progress

## 2026-12-09
- Did: `last_digest()` on the adapter interface (`trackers/base.py`), `github` and `markdown`;
  `report.window_start` (`--since last-digest`, the 14-day cut with one warning, a future start
  moved to now) and the `since_source` key; the usage error names `last-digest`. The fake serves
  an extra comment's `updated_at` as given. Tests: `tests/test_digest_window.py` (new), one case
  in `tests/test_fake_github.py`, `since_source` added to `KEYS` in `tests/test_report_digest.py`.
- Decided: `github.last_digest` reuses `_account_id`, `_digest_issues` and `_comments` unchanged,
  as the task's technical notes say, rather than a new `gh api --jq` call: a new call would be a
  new read of unredacted output and would change `RAW_CALLS` in `tests/test_hostcli.py`, which the
  epic's contracts keep unchanged. No new parsing of host replies was added beyond reading two
  fields of the comments `_comments` already returns.
- Decided: the time parser (`_utc_time`) is in `trackers/github.py`, a few lines like
  `report._time`: `trackers/common.py` and `util.py` are outside the task's scope, and `report`
  imports the trackers, not the other way round.
- Decided: when two of our comments carry the same marker date, the first listed gives the time
  (the one `post_digest` edits). A comment whose `updated_at` isn't a time is skipped before the
  newest is chosen, so an older valid digest still counts.
- Decided: a `[tracker] account_id` that doesn't match the token's account fails `--since
  last-digest` as it fails `report post` (exit 2 `config`, T-108's rule); not listed in the
  acceptance criteria, pinned by a test.
- Decided: the text output is unchanged apart from the warning line (`! …`), which the existing
  renderer prints; `since_source` is in the JSON only. In text a failure prints the message, not
  the code (the existing renderer for every command); the tests assert exit 1 and no digest text.
- Open: the adapters' error messages end "nothing was posted", which is true of this command but
  reads oddly for a read; changing them would change what `tests/test_report_post.py` (a contract
  test) asserts, so they are left.

## 2026-12-09, merge of origin/main
- Did: merged `origin/main` into the branch (merge commit `a2022d4`, no rebase) after T-108 merged
  and T-090 changed `report.py`. One conflict, `plugins/yanf/lib/yanf/report.py`, in three places;
  every other file merged without conflict.
- Resolved, keeping both changes:
  - module docstring: no network call except with `--since last-digest` or `--main`; both
    described.
  - `window_start` (T-109) and `_main_health` (T-090) both kept; `digest(repo, since=None,
    main=False)` calls `window_start` for the start and `since_source`, and `_main_health` only
    with `main`. Its docstring says `--since last-digest` may still call the tracker's host.
  - `warnings`: the window's warning first, then the log's skipped lines, then
    `main_health unavailable`; `main_health` in the data is T-090's value (`not-requested` without
    `--main`), not the old `not-implemented` constant.
- Checked: full suite in the worktree, 1345 tests OK (includes `test_main_health`,
  `test_commit_ci`, `test_report_digest`, `test_digest_window`, `test_fake_github`);
  `yanf check --task T-109` PASS.
- Open: `docs/cli.md` and the `--since` help text in `cli.py` describe neither `last-digest` nor
  `--main` on the digest row ("No network call"). Both files are outside this task's scope and
  merged without conflict, so they are left as main has them.
