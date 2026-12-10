# T-090 progress

## 2026-12-09
- Did: `driver.commit_ci(branch)` in `forge/base.py` (protocol, docstring),
  `forge/github.py` (two `gh api … --jq` reads through `BaseDriver._json`) and
  `forge/gitlab.py` (`not-implemented`, no host call). Commit 8a25633,
  `tests/test_commit_ci.py` (21 tests).
- Did: `report.digest(repo, since, main=False)`, `yanf report digest --main`,
  `yanf report post --main` exits 2, the `MAIN` text heading, and `watch`
  removed from `components.PLANNED_SCRIPTS`. Commit df7cbe9,
  `tests/test_main_health.py` (16 tests). `tests/test_report_digest.py`: one
  line, `not-implemented` to `not-requested`.
- Check: `yanf check --task T-090` passed at df7cbe9, 111.16 s of the 120 s
  budget. No entry added to `SUBPROCESS_ALLOWANCE`; `test_forge_drivers.py` and
  `test_hostcli.py` untouched.
- Decided: tests use the recording `gh` double (`tests/doubles.py`), as the
  task's technical notes say; `tests/fake_github.py` is outside `scope`. No
  test reaches the network.
- Decided: the sha from the first reply must be 40 or 64 lowercase hex before
  it goes into the second path, else `host-error`. The task doesn't state it;
  without it host text would be placed in a request path.
- Decided: the branch is quoted with `urllib.parse.quote(branch, safe="/")`,
  which also encodes `{` and `}`, so a branch named `{branch}` isn't filled in
  by `gh` as a placeholder.
- Decided: a name is made one line with `str.isprintable` (control, format
  and line-separator characters become spaces), so bidi overrides go too. A
  URL must be printable, have no space, scheme http or https, and a host.
- Decided: entry validation. `context`/`state` (statuses) and `name`/`status`
  (runs) must be strings, `conclusion` a string or null, `total_count` an
  integer (not a boolean); anything else is `host-error`. A URL of the wrong
  type is `None`, not an error.
- Decided: `checks` lists failing statuses first, then failing runs (the
  order of the calls).
- Decided: `report._main_health` maps a driver's `not-implemented` to
  `source: not-implemented` rather than testing `forge == "gitlab"`; `source`
  for a successful read is `config.forge`. An unknown forge gives
  `unavailable` with `bad-config`.
- Decided: an `auth` failure of the read is also `unavailable` (`auth`); the
  task lists only rate-limited, unreachable and no-cli, and says "any
  `YanfFail` or `YanfError`".
- Open: the text rendering doesn't say when `truncated` made `ci` `pending`;
  the JSON has `truncated`. The task gives the exact line, so nothing was
  added.
- Open: unverified on the real host, as the task notes: that
  `commits/<branch>/status` resolves a branch name with `/`, and the two
  `--jq` expressions against live replies. Only the double tests them. Say so
  in the PR; the owner's step in the epic (`yanf report digest --main --json`
  in this repository) is the live check.
- Open: `yanf check` used 111 s of 120 s on this machine; the two new modules
  add about 3 s.
