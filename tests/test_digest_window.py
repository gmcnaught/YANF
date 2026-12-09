"""T-109 (PRD pm-schedule R6): `yanf report digest --since last-digest`.

The window starts when the newest digest was posted, as the tracker adapter's `last_digest()`
reports it:

- `github`: on the lowest-numbered open `yanf-digest` issue, among the comments written by the
  posting account (`_account_id`) whose first line is a digest marker with a real date, the one
  with the newest date in its marker; its `updated_at` is the start.
- `markdown`: 00:00 UTC of the newest date that names a `.yanf/reports/<date>.md`.

None found is the one-day default. A start more than 14 days back is cut to 14 days with a
warning; a start later than now is now. A tracker that can't be read fails the command.

The github cases run against the FakeGitHub double: no network, and nothing read from the
machine's git identity (the ids are the double's). Every comment body carries SENTINEL, which
must reach no output.
"""

import contextlib
import io
import json
import os

import helpers  # noqa: F401  (every test module imports it: it installs the subprocess guard)
import test_report_post as rp
from fake_github import GitHubTest
from helpers import ProjectTest
from yanf import cli

NOW = "2026-12-09T09:00:00Z"
ONE_DAY = "2026-12-08T09:00:00Z"  # the default window, 1d before NOW
POSTED = "2026-12-04T12:07:00Z"
ME, STRANGER = 7, 9  # the double's account, and the author of an extra that names none
N = 4  # the open digest issue
SENTINEL = "COMMENT" + "SENTINEL"
HEADINGS = ("NEEDS YOU", "MOVED", "EPICS")
SINCE = ("report", "digest", "--since", "last-digest")


def comment(cid, date, updated=None, by=ME, **more):
    """A served comment whose first line is the digest marker for `date`, written by account `by`."""
    c = {"id": cid, "body": f"{rp.marker(date)}\n{SENTINEL} digest text", "author_id": by, **more}
    if updated is not None:
        c["updated_at"] = updated
    return c


class GitHubCase(rp.PostMixin, GitHubTest):
    def setUp(self):
        super().setUp()
        os.environ["YANF_NOW"] = NOW  # ProjectTest.tearDown puts the environment back
        self.mark()

    def mark(self):
        self.start = len(self.hosts.calls("gh"))

    def calls(self):
        return self.hosts.calls("gh")[self.start:]

    def serve(self, *extra, open=(N,), closed=()):
        self.gh.serve_digest_issues(open=list(open), closed=list(closed))
        self.gh.serve_comments(N, extra=list(extra))
        self.mark()

    def window(self, *extra, **issues):
        self.serve(*extra, **issues)
        d = self.ok(*SINCE)
        return d["since"], d["since_source"], d["warnings"]


class GitHubWindowTest(GitHubCase):
    def test_the_window_starts_when_our_newest_digest_comment_was_updated(self):
        got = self.window(
            comment(11, "2026-12-03", "2026-12-03T08:00:00Z"),
            comment(12, "2026-12-04", POSTED),
            comment(13, "2026-12-08", "2026-12-08T08:00:00Z", by=STRANGER),  # newer, but not ours
            comment(14, "2026-13-40", "2026-12-07T08:00:00Z"),  # ours, but not a real date
        )
        self.assertEqual(got, (POSTED, "last-digest", []))
        self.assertEqual(self.calls(), [rp.ACCOUNT_CALL, rp.LIST_CALL, rp.page_call(1, N)])

    def test_an_edit_today_to_an_older_dates_digest_does_not_move_the_start(self):
        got = self.window(comment(11, "2026-12-02", "2026-12-09T08:30:00Z"), comment(12, "2026-12-04", POSTED))
        self.assertEqual(got, (POSTED, "last-digest", []))

    def test_the_time_is_parsed_and_formatted_again(self):
        self.assertEqual(self.window(comment(12, "2026-12-04", "2026-12-04T14:07:00+02:00"))[0], POSTED)

    def test_the_marker_must_be_the_first_line_and_the_author_id_an_int_equal_to_ours(self):
        late = "2026-12-08T08:00:00Z"
        second_line = {"id": 13, "body": f"{SENTINEL}\n{rp.marker('2026-12-08')}", "author_id": ME, "updated_at": late}
        note = {"id": 14, "body": "<!-- yanf-note:2026-12-08 -->\nx", "author_id": ME, "updated_at": late}
        padded = {"id": 15, "body": f"  {rp.marker('2026-12-05')}  \nx", "author_id": ME,
                  "updated_at": "2026-12-05T10:00:00Z"}
        got = self.window(comment(12, "2026-12-04", POSTED), second_line, note,
                          comment(16, "2026-12-08", late, by="7"), comment(17, "2026-12-08", late, by=True),
                          comment(18, "2026-12-08", late, by=None), comment(19, "2026-12-8", late),
                          comment(20, "٢٠٢٦-١٢-٠٨", late))
        self.assertEqual(got, (POSTED, "last-digest", []))
        # the first line is compared stripped, as `_upsert_marked` compares it
        self.assertEqual(self.window(comment(12, "2026-12-04", POSTED), padded)[0], "2026-12-05T10:00:00Z")

    def test_a_comment_whose_updated_at_is_missing_or_not_a_time_is_skipped(self):
        for bad in (None, "", "soon", "2026-13-40T00:00:00Z", 5, True, ["2026-12-08T08:00:00Z"], {"at": 1}):
            with self.subTest(bad=bad):
                newer = comment(13, "2026-12-08", **({} if bad is None else {"updated_at": bad}))
                self.assertEqual(self.window(comment(12, "2026-12-04", POSTED), newer), (POSTED, "last-digest", []))
        null = comment(13, "2026-12-08", updated_at=None)
        self.assertEqual(self.window(comment(12, "2026-12-04", POSTED), null)[0], POSTED)
        self.assertEqual(self.window(null), (ONE_DAY, "default", []))

    def test_the_lowest_numbered_open_digest_issue_is_the_one_read(self):
        got = self.window(comment(12, "2026-12-04", POSTED), open=(N, 6))
        self.assertEqual(got, (POSTED, "last-digest", []))
        self.assertEqual(self.calls()[2:], [rp.page_call(1, N)])

    def test_none_found_is_the_one_day_default(self):
        cases = {
            "no digest issue": ((), {"open": ()}),
            "only closed digest issues": ((comment(12, "2026-12-04", POSTED),), {"open": (), "closed": (N,)}),
            "no comment at all": ((), {}),
            "no comment of ours": ((comment(12, "2026-12-04", POSTED, by=STRANGER),
                                    {"id": 13, "body": SENTINEL, "author_id": ME, "updated_at": POSTED}), {}),
        }
        for name, (extra, issues) in cases.items():
            with self.subTest(name):
                self.assertEqual(self.window(*extra, **issues), (ONE_DAY, "default", []))
                if "open" in issues:  # no issue to read: closed ones are never used
                    self.assertEqual(self.calls(), [rp.ACCOUNT_CALL, rp.LIST_CALL])

    def test_a_newest_digest_30_days_old_gives_14_days_and_one_warning(self):
        since, source, warnings = self.window(comment(12, "2026-11-09", "2026-11-09T09:00:00Z"))
        self.assertEqual((since, source), ("2026-11-25T09:00:00Z", "last-digest"))
        self.assertEqual(len(warnings), 1)
        self.assertIn("14 days", warnings[0])

    def test_exactly_14_days_is_not_cut_and_a_second_more_is(self):
        self.assertEqual(self.window(comment(12, "2026-11-25", "2026-11-25T09:00:00Z")),
                         ("2026-11-25T09:00:00Z", "last-digest", []))
        since, _, warnings = self.window(comment(12, "2026-11-25", "2026-11-25T08:59:59Z"))
        self.assertEqual((since, len(warnings)), ("2026-11-25T09:00:00Z", 1))

    def test_a_start_later_than_now_is_now(self):
        self.assertEqual(self.window(comment(12, "2026-12-10", "2026-12-10T00:00:00Z")), (NOW, "last-digest", []))

    def test_the_window_decides_what_moved(self):
        self.epic_with_tasks("A")
        log = self.tmp / ".yanf/log.jsonl"
        with open(log, "a", encoding="utf-8") as f:
            for ts, to in (("2026-12-04T12:06:59Z", "blocked"), (POSTED, "in-progress")):
                f.write(json.dumps({"ts": ts, "actor": "Test Person", "event": "advance", "ref": "T-001",
                                    "frm": "open", "to": to, "why": None}) + "\n")
        self.serve(comment(12, "2026-12-04", POSTED))
        moved = self.ok(*SINCE)["moved"]
        self.assertEqual([m["to"] for m in moved if m["ref"] == "T-001"], ["in-progress"])

    def test_no_text_of_any_comment_reaches_the_result_the_output_or_the_log(self):
        log = self.tmp / ".yanf/log.jsonl"
        before = log.read_bytes() if log.exists() else None
        extra = (comment(12, "2026-12-04", POSTED), comment(13, "2026-12-08", SENTINEL),
                 comment(14, "2026-12-08", POSTED, by=STRANGER, author=SENTINEL),  # `author` is the login
                 {"id": 15, "body": f"{SENTINEL}\n{SENTINEL}", "updated_at": SENTINEL})
        for as_json in (True, False):
            with self.subTest(json=as_json):
                self.serve(*extra)
                code, text = self.raw(*SINCE, as_json=as_json)
                self.assertEqual(code, 0, text)
                self.assertNotIn(SENTINEL, text)
                self.assertNotIn("yanf-digest:", text)
                if as_json:
                    self.assertEqual(json.loads(text)["data"]["since"], POSTED)
        self.assertEqual(log.read_bytes() if log.exists() else None, before)


class GitHubFailureTest(GitHubCase):
    def refused(self, error, code=1):
        """The command fails with `error` and prints no digest, as JSON and as text."""
        res = self.fails(*SINCE, code=code, error=error)
        self.assertIsNone(res["data"])
        got, text = self.raw(*SINCE, as_json=False)
        self.assertEqual(got, code, text)
        for heading in HEADINGS:
            self.assertNotIn(heading, text)
        self.assertNotIn(SENTINEL, text + json.dumps(res))
        return res["errors"][0]["message"]

    def test_an_account_that_cant_be_read_fails_with_the_adapters_code(self):
        for error, stderr in (("auth", rp.UNAUTHENTICATED),
                              ("rate-limited", "HTTP 429: API rate limit exceeded\n"),
                              ("unreachable", "error connecting to api.github.com: dial tcp: no such host\n")):
            with self.subTest(error):
                self.serve(comment(12, "2026-12-04", POSTED))
                self.gh.fail_account(stderr)
                self.refused(error)
                self.assertEqual(set(map(tuple, self.calls())), {tuple(rp.ACCOUNT_CALL)})

    def test_a_failed_issue_list_or_comment_read_fails_too(self):
        self.serve(comment(12, "2026-12-04", POSTED))
        self.gh.fail_comments(N, rp.UNAUTHENTICATED)
        self.refused("auth")
        self.hosts.script("gh", rp.LIST_CALL[:8], code=1, stderr="error connecting: dial tcp: no such host\n")
        self.refused("unreachable")

    def test_more_than_500_comments_is_too_many(self):
        filler = [{"id": 5000 + i, "body": SENTINEL} for i in range(501)]
        self.serve(comment(12, "2026-12-04", POSTED), *filler)
        self.assertIn("500", self.refused("too-many-comments"))

    def test_an_account_id_that_is_not_the_tokens_is_refused(self):
        self.set_tracker(f'[tracker]\ntype = "github"\naccount_id = {STRANGER}\n')
        self.serve(comment(12, "2026-12-04", POSTED, by=STRANGER))
        self.refused("config", code=2)
        self.assertEqual(self.calls(), [rp.ACCOUNT_CALL] * 2)


class ArgumentTest(GitHubCase):
    """A duration, a time or no `--since` is as before: no host call, on a github project too."""

    def test_other_since_forms_make_no_host_call(self):
        for argv, since, source in ((("--since", "3d"), "2026-12-06T09:00:00Z", "argument"),
                                    (("--since", "2026-12-01T00:00:00Z"), "2026-12-01T00:00:00Z", "argument"),
                                    ((), ONE_DAY, "default")):
            with self.subTest(argv=argv), rp.no_host_call(self):
                d = self.ok("report", "digest", *argv)
                self.assertEqual((d["since"], d["since_source"], d["warnings"]), (since, source, []))
        self.assertEqual(self.calls(), [])

    def test_a_since_that_is_nothing_known_exits_2_and_names_last_digest(self):
        for bad in ("nonsense", "last-digests", "LAST-DIGEST", "last digest"):
            with self.subTest(bad), rp.no_host_call(self):
                res = self.fails("report", "digest", "--since", bad, code=2, error="usage")
                self.assertIn("last-digest", res["errors"][0]["message"])
        self.assertEqual(self.calls(), [])


class MarkdownWindowTest(ProjectTest):
    def setUp(self):
        super().setUp()
        os.environ["YANF_NOW"] = NOW
        self.reports = self.tmp / ".yanf/reports"

    def window(self, *names):
        self.reports.mkdir(exist_ok=True)
        for name in names:
            (self.reports / name).write_text(f"{SENTINEL}\n", encoding="utf-8")
        d = self.ok(*SINCE)
        return d["since"], d["since_source"], d["warnings"]

    def test_the_window_starts_at_midnight_utc_of_the_newest_report(self):
        (self.reports / "2026-12-08.md").mkdir(parents=True)  # a directory is not a report
        got = self.window("2026-12-01.md", "2026-12-04.md", "notes.md", "2026-13-40.md", "2026-12-07.txt",
                          "2026-12-07.md.bak", "x2026-12-07.md")
        self.assertEqual(got, ("2026-12-04T00:00:00Z", "last-digest", []))

    def test_no_reports_directory_or_no_dated_report_is_the_default(self):
        self.assertFalse(self.reports.exists())
        d = self.ok(*SINCE)
        self.assertEqual((d["since"], d["since_source"], d["warnings"]), (ONE_DAY, "default", []))
        self.assertFalse(self.reports.exists())
        self.assertEqual(self.window("notes.md", "2026-13-40.md"), (ONE_DAY, "default", []))

    def test_a_newest_report_30_days_old_gives_14_days_and_one_warning(self):
        since, source, warnings = self.window("2026-11-09.md")
        self.assertEqual((since, source, len(warnings)), ("2026-11-25T09:00:00Z", "last-digest", 1))

    def test_todays_report_starts_the_window_at_midnight(self):
        self.assertEqual(self.window("2026-12-09.md"), ("2026-12-09T00:00:00Z", "last-digest", []))

    def test_the_text_output_carries_the_warning_and_no_report_text(self):
        self.window("2026-11-09.md")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli.main([*SINCE, "--root", str(self.tmp)]), 0)
        self.assertIn("14 days", out.getvalue())
        self.assertNotIn(SENTINEL, out.getvalue())
