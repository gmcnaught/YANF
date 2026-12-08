"""T-053: `yanf report post` (PRD pm-digest R4, R2, R5).

The command runs in-process against the FakeGitHub double. Every test asserts on the `gh`
calls made: `GitHubTest`'s catch-all `gh api` reply would let an unscripted call succeed. A
refusal asserts the exit code and error code, that `hostcli` ran nothing (`no_host_call`),
and that the matched text is in neither the JSON nor the text output. The secrets are built
from parts, so no scanner reads this file as a leak.
"""

import contextlib
import io
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from unittest import mock

import doubles
import helpers
from fake_github import GitHubTest, redactable_texts
from helpers import ProjectTest, module_template
from yanf import cli, components, hostcli, report
from yanf.trackers import github

API = "repos/o/r"
ACCOUNT_CALL = ["api", "user"]  # T-058: the first call of every post
ME = 7  # the id the fake answers `gh api user` with
IGNORED = "ignored {} comment(s) by other accounts carrying this marker"
REPO = "github.com/o/r"  # what the tracker passes to `gh --repo`
DATE = "2026-12-08"
TAIL = "a1B2c3D4e5F6g7H8"
UNAUTHENTICATED = "gh: Bad credentials (HTTP 401)\n"
LIST_CALL = ["issue", "list", "--repo", REPO, "--label", "yanf-digest", "--state", "open", "--json", "number",
             "--limit", "100"]
LABEL_CALL = ["label", "create", "yanf-digest", "--repo", REPO, "--color", github.DIGEST_LABEL_COLOR,
              "--description", "Managed by YANF"]
CREATE_CALL = ["issue", "create", "--repo", REPO, "--title", "YANF digest", "--body", github.DIGEST_ISSUE_BODY,
               "--label", "yanf-digest"]
BAD_DATES = ("2026-13-40", "2026-02-30", "20261208", "2026-1-5", "today", "", "2026-12-08T00:00", " 2026-12-08",
             "2026-12-08\n", "٢٠٢٦-١٢-٠٨")


@contextlib.contextmanager
def no_host_call(test):
    """Fail if `hostcli` runs anything: every `gh` call and remote read goes through `_exec`."""
    with mock.patch.object(hostcli, "_exec", side_effect=AssertionError("a host CLI was run")) as run:
        yield
    test.assertEqual(run.call_count, 0)


def marker(date=DATE):
    return f"<!-- yanf-digest:{date} -->"


def pin_call(n):
    return ["issue", "pin", str(n), "--repo", REPO]


def page_call(k, n):
    return ["api", f"{API}/issues/{n}/comments?per_page=100&page={k}"]


def add_call(text, n):
    return ["api", f"{API}/issues/{n}/comments", "--method", "POST", "-f", f"body={text}"]


def edit_call(cid, text):
    return ["api", f"{API}/issues/comments/{cid}", "--method", "PATCH", "-f", f"body={text}"]


def state(root):
    """Every file under .yanf/ and yanf.toml, with its bytes."""
    files = [p for p in (root / ".yanf").rglob("*") if p.is_file()] + [root / "yanf.toml"]
    return {str(p.relative_to(root)): p.read_bytes() for p in files}


class PostMixin:
    def body_dir(self):
        """The test's directory for body files: in the temp directory, outside the project (T-060)."""
        if not hasattr(self, "_body_dir"):
            self._body_dir = Path(tempfile.mkdtemp(prefix="yanf-body-"))
            self.addCleanup(shutil.rmtree, self._body_dir, True)
        return self._body_dir

    def body_file(self, text):
        path = self.body_dir() / "digest.md"
        path.write_text(text, encoding="utf-8")
        return str(path)

    def post(self, text, *args, date=DATE):
        return self.y("report", "post", "--body-file", self.body_file(text), *(["--date", date] if date else []), *args)

    def posted(self, text, *args, date=DATE):
        code, res = self.post(text, *args, date=date)
        self.assertEqual(code, 0, res["errors"])
        return res["data"]

    def raw(self, *argv, as_json=True):
        """Run a command; return (exit code, everything it printed, on either stream)."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main([*argv, *(["--json"] if as_json else []), "--root", str(self.tmp)])
        return code, out.getvalue() + err.getvalue()


class DigestCase(PostMixin, GitHubTest):
    """A github project. `serve(n)` scripts the reads for a run that will use issue `n`."""

    def setUp(self):
        super().setUp()
        self.start = len(self.hosts.calls("gh"))

    def calls(self):
        """The `gh` calls made since setUp, or since the last `mark`."""
        return self.hosts.calls("gh")[self.start:]

    def mark(self):
        self.start = len(self.hosts.calls("gh"))

    def serve(self, n, **issues):
        """The digest-issue read (from the double's state, or `open=` / `closed=`) and issue `n`'s comments."""
        self.gh.serve_digest_issues(**issues)
        self.gh.serve_comments(n)

    def refused(self, text, *args, code=1, error=None, date=DATE):
        """The command fails with `error` and runs no host CLI."""
        argv = ["report", "post", "--body-file", self.body_file(text), *(["--date", date] if date is not None else []),
                *args]
        with no_host_call(self):
            res = self.fails(*argv, code=code, error=error)
        self.assertEqual(self.calls(), [])
        return res

    def bodies(self, n):
        return [c["body"] for c in self.gh.comments(n)]

    def events(self):
        log = self.tmp / ".yanf/log.jsonl"
        return [json.loads(ln) for ln in log.read_text().splitlines()] if log.exists() else []


class FirstPostTest(DigestCase):
    def test_no_digest_issue_creates_one_labelled_and_pinned_then_adds_the_comment(self):
        self.serve(1)
        data = self.posted("NEEDS YOU\n- T-001 waits on review\n")
        text = marker() + "\nNEEDS YOU\n- T-001 waits on review"
        self.assertEqual(self.calls(), [ACCOUNT_CALL, LIST_CALL, LABEL_CALL, CREATE_CALL, pin_call(1), page_call(1, 1),
                                        add_call(text, 1)])
        issue = self.gh.issues()[1]
        self.assertEqual((issue["title"], issue["labels"], issue["state"]), ("YANF digest", {"yanf-digest"}, "OPEN"))
        self.assertIn("yanf report post", issue["body"])
        self.assertEqual(self.gh.pins(), [1])
        self.assertEqual(self.bodies(1), [text])
        self.assertEqual(self.bodies(1)[0].split("\n", 1)[0], "<!-- yanf-digest:2026-12-08 -->")
        self.assertEqual(data, {"tracker": "github", "date": DATE, "action": "created", "issue": 1,
                                "url": self.gh.comment_url(1, 1001), "issue_created": True, "warnings": []})

    def test_the_digest_issue_carries_no_yanf_ref_label_so_sync_leaves_it_alone(self):
        self.serve(1)
        self.posted("digest")
        self.assertFalse(any(lb.startswith("yanf-ref") or lb.startswith("yanf:") for lb in self.gh.issues()[1]["labels"]))
        self.assertEqual(self.gh.labels(), {"yanf-digest"})

    def test_a_label_that_already_exists_is_fine(self):
        self.hosts.script("gh", ["label", "create"], code=1, stderr='label with name "yanf-digest" already exists\n')
        self.serve(1)
        data = self.posted("digest")
        self.assertEqual(self.calls(), [ACCOUNT_CALL, LIST_CALL, LABEL_CALL, CREATE_CALL, pin_call(1), page_call(1, 1),
                                        add_call(marker() + "\ndigest", 1)])
        self.assertEqual((data["action"], data["issue"], data["warnings"]), ("created", 1, []))

    def test_a_label_create_that_fails_another_way_exits_1_and_creates_no_issue(self):
        self.hosts.script("gh", ["label", "create"], code=1, stderr="HTTP 403: Forbidden\n")
        self.serve(1)
        self.fails("report", "post", "--body-file", self.body_file("digest"), "--date", DATE, error="gh-failed")
        self.assertEqual(self.calls(), [ACCOUNT_CALL, LIST_CALL, LABEL_CALL])
        self.assertEqual(self.gh.issues(), {})

    def test_an_issue_create_that_fails_exits_1_and_posts_nothing(self):
        self.serve(1)
        self.gh.script_creates([{"code": 1, "stderr": "HTTP 422: Validation Failed\n"}])
        self.fails("report", "post", "--body-file", self.body_file("digest"), "--date", DATE, error="gh-failed")
        self.assertEqual(self.calls(), [ACCOUNT_CALL, LIST_CALL, LABEL_CALL, CREATE_CALL])
        self.assertEqual(self.gh.pins(), [])
        self.assertEqual(self.bodies(1), [])
        self.assertNotIn("report-post", [e["event"] for e in self.events()])

    def test_a_second_post_for_the_date_edits_the_comment_and_another_date_adds_one(self):
        self.serve(1)
        self.posted("first draft")
        self.serve(1)
        self.mark()
        second = self.posted("second draft")
        self.assertEqual(self.calls(), [ACCOUNT_CALL, LIST_CALL, page_call(1, 1),
                                        edit_call(1001, marker() + "\nsecond draft")])
        self.assertEqual(second, {"tracker": "github", "date": DATE, "action": "updated", "issue": 1,
                                  "url": self.gh.comment_url(1, 1001), "issue_created": False, "warnings": []})
        self.assertEqual(self.bodies(1), [marker() + "\nsecond draft"])

        self.serve(1)
        self.mark()
        third = self.posted("the next day", date="2026-12-09")
        self.assertEqual(self.calls(), [ACCOUNT_CALL, LIST_CALL, page_call(1, 1),
                                        add_call(marker("2026-12-09") + "\nthe next day", 1)])
        self.assertEqual((third["action"], third["issue"], third["date"]), ("created", 1, "2026-12-09"))
        self.assertEqual(self.bodies(1), [marker() + "\nsecond draft", marker("2026-12-09") + "\nthe next day"])
        self.assertEqual(len(self.gh.issues()), 1)
        self.assertEqual(self.gh.pins(), [1])  # pinned once, when it was created

    def test_a_failed_pin_is_a_warning_and_the_comment_is_posted(self):
        for stderr in ("GraphQL: Maximum 3 pinned issues per repository (pinIssue)\n", UNAUTHENTICATED,
                       "HTTP 429: API rate limit exceeded\n"):
            with self.subTest(stderr.strip()):
                n = len(self.gh.issues()) + 1
                self.gh.serve_digest_issues(open=[])
                self.gh.serve_comments(n)
                self.gh.script_pin(code=1, stderr=stderr)
                self.mark()
                code, res = self.post("digest")
                self.assertEqual(code, 0, res["errors"])
                data = res["data"]
                self.assertEqual(len(data["warnings"]), 1)
                self.assertIn(f"#{n}", data["warnings"][0])
                self.assertIn("pin", data["warnings"][0])
                self.assertEqual((data["action"], data["issue"], data["issue_created"]), ("created", n, True))
                self.assertEqual(self.bodies(n), [marker() + "\ndigest"])
                self.assertEqual(self.calls()[-1], add_call(marker() + "\ndigest", n))
                self.assertIn(pin_call(n), self.calls())

    def test_body_file_dash_reads_standard_input(self):
        self.serve(1)
        with mock.patch("sys.stdin", io.StringIO("from standard input\nline two\n")):
            data = self.ok("report", "post", "--body-file", "-", "--date", DATE)
        text = marker() + "\nfrom standard input\nline two"
        self.assertEqual(self.calls()[-1], add_call(text, 1))
        self.assertEqual(self.bodies(1), [text])
        self.assertEqual(data["action"], "created")

    def test_the_body_goes_as_a_raw_field(self):
        self.serve(1)
        self.posted("@/etc/passwd")
        self.assertEqual(self.calls()[-1], add_call(marker() + "\n@/etc/passwd", 1))
        self.assertNotIn("-F", self.calls()[-1])

    def test_text_output_names_the_date_the_issue_and_the_url(self):
        self.serve(1)
        code, text = self.raw("report", "post", "--body-file", self.body_file("digest"), "--date", DATE, as_json=False)
        self.assertEqual(code, 0, text)
        for part in (DATE, "#1", "created", self.gh.comment_url(1, 1001)):
            self.assertIn(part, text)
        self.assertNotIn("!", text)

    def test_the_log_records_the_post_without_its_body(self):
        self.serve(1)
        self.posted("a body nobody logs")
        event = self.events()[-1]
        self.assertEqual({k: event.get(k) for k in ("event", "tracker", "date", "action", "issue")},
                         {"event": "report-post", "tracker": "github", "date": DATE, "action": "created", "issue": 1})
        self.assertNotIn("nobody logs", (self.tmp / ".yanf/log.jsonl").read_text())

    def test_prose_the_loose_pattern_matches_is_posted_redacted_with_a_warning(self):
        self.serve(1)
        url = "https://github.com/o/r/pull/5"
        data = self.posted(f"MOVED\nreviewer:principal-reviewer@yanf-sdlc passed T-001\nPR: {url}\n")
        self.assertEqual(self.bodies(1), [marker() + f"\nMOVED\n[redacted]@yanf-sdlc passed T-001\nPR: {url}"])
        self.assertEqual(data["warnings"], ["line 2: redacted a credential-shaped value"])


class IssueChoiceTest(DigestCase):
    def test_two_open_digest_issues_use_the_lower_number_with_a_warning(self):
        self.serve(4, open=[9, 4], closed=[])
        data = self.posted("digest")
        self.assertEqual(self.calls(), [ACCOUNT_CALL, LIST_CALL, page_call(1, 4), add_call(marker() + "\ndigest", 4)])
        self.assertEqual((data["issue"], data["action"], data["issue_created"]), (4, "created", False))
        self.assertEqual(len(data["warnings"]), 1)
        self.assertIn("#9", data["warnings"][0])
        self.assertIn("#4", data["warnings"][0])
        self.assertEqual(self.bodies(9), [])
        self.assertEqual(self.gh.issues(), {})
        code, text = self.raw("report", "post", "--body-file", self.body_file("digest"), "--date", DATE, as_json=False)
        self.assertEqual(code, 0, text)
        self.assertIn("! ", text)
        self.assertIn("#9", text)

    def test_only_a_closed_digest_issue_means_a_new_one_and_the_result_says_so(self):
        self.serve(1, open=[], closed=[3])
        data = self.posted("digest")
        self.assertEqual(self.calls(), [ACCOUNT_CALL, LIST_CALL, LABEL_CALL, CREATE_CALL, pin_call(1), page_call(1, 1),
                                        add_call(marker() + "\ndigest", 1)])
        self.assertEqual((data["issue"], data["issue_created"]), (1, True))
        self.assertEqual(self.bodies(3), [])
        self.assertFalse([c for c in self.calls() if c[:2] in (["issue", "reopen"], ["issue", "edit"])])
        self.serve(2, open=[], closed=[3])
        code, text = self.raw("report", "post", "--body-file", self.body_file("digest"), "--date", DATE, as_json=False)
        self.assertEqual(code, 0, text)
        self.assertIn("new digest issue #2", text)

    def test_a_list_reply_that_is_not_a_list_of_numbers_exits_1_and_writes_nothing(self):
        for reply in ("not json", '{"number": 4}', '[{"number": "4"}]', "[4]"):
            with self.subTest(reply):
                self.hosts.script("gh", LIST_CALL[:8], stdout=reply)
                self.mark()
                self.fails("report", "post", "--body-file", self.body_file("digest"), "--date", DATE,
                           error="gh-failed")
                self.assertEqual(self.calls(), [ACCOUNT_CALL, LIST_CALL])

    def test_an_unscripted_list_fails_and_creates_nothing(self):
        self.fails("report", "post", "--body-file", self.body_file("digest"), "--date", DATE, error="gh-failed")
        self.assertEqual(self.calls(), [ACCOUNT_CALL, LIST_CALL])


class GuardTest(DigestCase):
    def test_a_token_is_refused_before_any_call_and_never_shown(self):
        token = "ghp_" + TAIL
        body = f"NEEDS YOU\n{token}\n"
        res = self.refused(body, error="secret-in-body")
        self.assertRegex(res["errors"][0]["message"], r"\bline 2\b")
        path = self.body_file(body)
        for as_json in (True, False):
            with no_host_call(self):
                code, text = self.raw("report", "post", "--body-file", path, "--date", DATE, as_json=as_json)
            self.assertEqual(code, 1)
            self.assertIn("secret-in-body" if as_json else "line 2", text)  # the text output has no codes
            self.assertNotIn(token, text)
            self.assertNotIn(TAIL, text)
        self.assertEqual(self.calls(), [])
        self.assertNotIn("report-post", [e["event"] for e in self.events()])
        self.assertNotIn(TAIL, json.dumps(self.events()))

    def test_a_token_on_standard_input_is_refused_too(self):
        token = "ghp_" + TAIL
        with mock.patch("sys.stdin", io.StringIO(f"one\n{token}\n")), no_host_call(self):
            code, text = self.raw("report", "post", "--body-file", "-", "--date", DATE)
        self.assertEqual(code, 1)
        self.assertIn("secret-in-body", text)
        self.assertNotIn(token, text)
        self.assertEqual(self.calls(), [])

    def test_other_credentials_are_refused_with_no_call(self):
        for body, secret in (("clone https://user:" + "hunter2pw" + "@example.com/o/r", "hunter2pw"),
                             ("GET https://example.com/api?token=" + TAIL, TAIL)):
            with self.subTest(secret):
                res = self.refused(body, error="secret-in-body")
                self.assertNotIn(secret, json.dumps(res))

    def test_a_body_of_60001_characters_is_too_long_and_makes_no_call(self):
        self.refused("x" * 60_001, error="body-too-long")

    def test_a_body_at_the_limit_is_posted_whole(self):
        self.serve(1)
        self.posted("x" * 60_000)
        self.assertEqual(self.bodies(1), [marker() + "\n" + "x" * 60_000])

    def test_an_empty_body_exits_2_with_no_call(self):
        for body in ("", "\n  \n\t\n"):
            with self.subTest(repr(body)):
                self.refused(body, code=2, error="usage")

    def test_a_missing_or_unreadable_body_file_exits_2_with_no_call(self):
        d = self.body_dir()
        (d / "binary.md").write_bytes(b"\xff\xfe not utf-8")
        (d / "a-directory").mkdir()
        with no_host_call(self):
            for path in (d / "no-such-file.md", d / "a-directory", d / "binary.md"):
                with self.subTest(path.name):  # missing; a directory; not UTF-8
                    self.fails("report", "post", "--body-file", str(path), "--date", DATE, code=2, error="usage")
            self.fails("report", "post", "--date", DATE, code=2, error="usage")  # no --body-file
            self.fails("report", "post", code=2, error="usage")
        self.assertEqual(self.calls(), [])

    def test_a_date_that_is_not_a_real_day_exits_2_with_no_call(self):
        for date in BAD_DATES:
            with self.subTest(date):
                res = self.refused("digest", code=2, error="usage", date=date)
                self.assertIn("YYYY-MM-DD", res["errors"][0]["message"])

    def test_post_takes_no_since(self):
        self.refused("digest", "--since", "1d", code=2, error="usage")

    def test_jira_is_not_implemented(self):
        self.set_tracker('tracker = "jira"')
        self.refused("digest", code=2, error="not-implemented")


class FailureTest(DigestCase):
    def pages(self, n, total):
        items = [{"id": 5000 + i, "body": f"comment {i}"} for i in range(total)]
        pages = [items[i:i + 100] for i in range(0, total, 100)] + ([[]] if total % 100 == 0 else [])
        for k, page in enumerate(pages, 1):
            self.hosts.script("gh", page_call(k, n), stdout=json.dumps(page))
        return len(pages)

    def test_more_than_500_comments_is_too_many_and_adds_nothing(self):
        self.gh.serve_digest_issues(open=[4], closed=[])
        self.assertEqual(self.pages(4, 501), 6)
        res = self.fails("report", "post", "--body-file", self.body_file("digest"), "--date", DATE,
                         error="too-many-comments")
        self.assertIn("500", res["errors"][0]["message"])
        self.assertEqual(self.calls(), [ACCOUNT_CALL, LIST_CALL, *(page_call(k, 4) for k in range(1, 7))])
        self.assertNotIn("report-post", [e["event"] for e in self.events()])

    def test_unauthenticated_on_the_lookup_is_auth_and_changes_no_local_file(self):
        self.hosts.script("gh", LIST_CALL[:8], code=1, stderr=UNAUTHENTICATED)
        before = state(self.tmp)
        self.fails("report", "post", "--body-file", self.body_file("digest"), "--date", DATE, error="auth")
        self.assertEqual(self.calls(), [ACCOUNT_CALL, LIST_CALL])
        self.assertEqual(state(self.tmp), before)

    def test_unauthenticated_on_the_create_path_is_auth_and_changes_no_local_file(self):
        before = state(self.tmp)
        for name, expected in (("label", [ACCOUNT_CALL, LIST_CALL, LABEL_CALL]),
                               ("issue", [ACCOUNT_CALL, LIST_CALL, LABEL_CALL, CREATE_CALL])):
            with self.subTest(name):
                self.gh.serve_digest_issues(open=[], closed=[])
                if name == "label":
                    self.hosts.script("gh", ["label", "create"], code=1, stderr=UNAUTHENTICATED)
                else:
                    self.hosts.script("gh", ["label", "create"], stdout="")
                    self.gh.script_creates([{"code": 1, "stderr": UNAUTHENTICATED}])
                self.mark()
                self.fails("report", "post", "--body-file", self.body_file("digest"), "--date", DATE, error="auth")
                self.assertEqual(self.calls(), expected)
        self.assertEqual(self.gh.issues(), {})
        self.assertEqual(self.gh.pins(), [])
        self.assertEqual(state(self.tmp), before)
        self.assertFalse((self.tmp / ".yanf/reports").exists())

    def test_unauthenticated_on_the_comment_is_auth_and_adds_nothing(self):
        self.gh.serve_digest_issues(open=[4], closed=[])
        self.gh.fail_comments(4, UNAUTHENTICATED)
        self.fails("report", "post", "--body-file", self.body_file("digest"), "--date", DATE, error="auth")
        self.assertEqual(self.calls(), [ACCOUNT_CALL, LIST_CALL, page_call(1, 4)])
        self.assertEqual(self.bodies(4), [])

    def test_a_404_on_the_comment_read_is_not_found_and_creates_no_issue(self):
        self.gh.serve_digest_issues(open=[4], closed=[])
        self.gh.fail_comments(4, "gh: Not Found (HTTP 404)\n")
        res = self.fails("report", "post", "--body-file", self.body_file("digest"), "--date", DATE,
                         error="not-found")
        self.assertIn("#4", res["errors"][0]["message"])
        self.assertEqual(self.calls(), [ACCOUNT_CALL, LIST_CALL, page_call(1, 4)])
        self.assertEqual(self.gh.issues(), {})


class OwnCommentTest(DigestCase):
    """T-058 (PRD pm-hardening R1): the date marker counts only on a comment written by the
    account `gh` is authenticated as (id 7 in the fake); a stranger's extra has author id 9."""

    N = 4  # the open digest issue

    def serve_extra(self, extra):
        self.gh.serve_digest_issues(open=[self.N], closed=[])
        self.gh.serve_comments(self.N, extra=extra)
        self.mark()

    def post_with(self, extra, text="new"):
        self.serve_extra(extra)
        return self.posted(text)

    def writes(self):
        return [c for c in self.calls() if "POST" in c or "PATCH" in c or c[:2] == ["issue", "create"]]

    def test_the_accounts_own_marker_comment_is_edited(self):
        data = self.post_with([{"id": 900, "body": marker() + "\nold", "author_id": ME}])
        self.assertEqual(self.calls(), [ACCOUNT_CALL, LIST_CALL, page_call(1, self.N),
                                        edit_call(900, marker() + "\nnew")])
        self.assertEqual(data, {"tracker": "github", "date": DATE, "action": "updated", "issue": self.N,
                                "url": self.gh.comment_url(self.N, 900), "issue_created": False, "warnings": []})

    def test_another_accounts_marker_comment_is_left_alone_and_counted(self):
        data = self.post_with([{"id": 899, "body": "unrelated"},
                               {"id": 900, "body": marker() + "\r\nwritten by someone else", "author": "octocat"}])
        self.assertEqual(self.calls(), [ACCOUNT_CALL, LIST_CALL, page_call(1, self.N),
                                        add_call(marker() + "\nnew", self.N)])
        self.assertEqual((data["action"], data["url"]), ("created", self.gh.comment_url(self.N, 4001)))
        self.assertEqual(data["warnings"], [IGNORED.format(1)])
        self.assertEqual(self.bodies(self.N), [marker() + "\nnew"])

    def test_others_marker_comments_before_and_after_ours_are_all_counted(self):
        data = self.post_with([{"id": 901, "body": marker() + "\ntheirs"},
                               {"id": 902, "body": marker() + "\nours", "author_id": ME},
                               {"id": 903, "body": marker() + "\ntheirs too", "author": "octocat", "author_id": 11},
                               {"id": 904, "body": marker("2026-12-07") + "\nanother day"}])
        self.assertEqual(self.writes(), [edit_call(902, marker() + "\nnew")])
        self.assertEqual((data["action"], data["warnings"]), ("updated", [IGNORED.format(2)]))

    def test_a_comment_by_the_account_under_an_earlier_login_is_still_edited(self):
        data = self.post_with([{"id": 900, "body": marker() + "\nold", "author": "name-before-the-rename",
                                "author_id": ME}])
        self.assertEqual(self.writes(), [edit_call(900, marker() + "\nnew")])
        self.assertEqual((data["action"], data["warnings"]), ("updated", []))

    def test_the_accounts_login_on_another_id_is_not_ours(self):
        data = self.post_with([{"id": 900, "body": marker() + "\nold", "author": self.gh.login, "author_id": 9}])
        self.assertEqual(self.writes(), [add_call(marker() + "\nnew", self.N)])
        self.assertEqual((data["action"], data["warnings"]), ("created", [IGNORED.format(1)]))

    def test_the_warning_joins_the_others_and_neither_output_names_the_ignored_comments(self):
        theirs = [{"id": 900 + i, "body": f"{marker()}\nSTRANGERWORDS {i}", "author": "octocat-the-stranger",
                   "author_id": 880000 + i} for i in range(2)]
        path = self.body_file("MOVED\nreviewer:principal-reviewer@yanf-sdlc passed T-001\n")
        for as_json in (True, False):
            with self.subTest(json=as_json):
                self.gh.serve_digest_issues(open=[self.N, 9], closed=[])
                self.gh.serve_comments(self.N, extra=theirs)
                code, text = self.raw("report", "post", "--body-file", path, "--date", DATE, as_json=as_json)
                self.assertEqual(code, 0, text)
                for hidden in ("STRANGERWORDS", "octocat", "880000", "880001"):
                    self.assertNotIn(hidden, text)
                if as_json:
                    warnings = json.loads(text)["data"]["warnings"]
                    self.assertEqual(len(warnings), 3)  # the redacted line, the second open issue, the ignored
                    self.assertEqual((warnings[0], warnings[2]),
                                     ("line 2: redacted a credential-shaped value", IGNORED.format(2)))
                else:
                    self.assertIn("  ! " + IGNORED.format(2), text)
        for hidden in ("STRANGERWORDS", "octocat", "880000"):
            self.assertNotIn(hidden, json.dumps(self.events()))

    def stranger_rows(self):
        """(name, the comment another account wrote, what must never be shown)"""
        return [(name, f"STRANGERWORDS {text}", ("STRANGERWORDS", *text.split("\n")))
                for name, text in redactable_texts().items()]

    def test_a_strangers_comment_holding_redactable_text_does_not_stop_the_edit(self):
        for i, (name, theirs, hidden) in enumerate(self.stranger_rows()):
            with self.subTest(name):
                self.serve_extra([{"id": 100 + i, "body": theirs},
                                  {"id": 900, "body": marker() + "\nold", "author_id": ME}])
                code, text = self.raw("report", "post", "--body-file", self.body_file("new"), "--date", DATE)
                self.assertEqual(code, 0, text)
                self.assertEqual(json.loads(text)["data"]["action"], "updated")
                self.assertEqual(self.writes(), [edit_call(900, marker() + "\nnew")])
                for part in hidden:
                    self.assertNotIn(part, text)
                    self.assertNotIn(part, (self.tmp / ".yanf/log.jsonl").read_text())

    def test_strangers_marker_comments_holding_redactable_text_are_counted_and_never_shown(self):
        rows = self.stranger_rows()
        extra = [{"id": 100 + i, "body": f"{marker()}\n{theirs}"} for i, (_, theirs, _) in enumerate(rows)]
        self.serve_extra([*extra, {"id": 900, "body": marker() + "\nold", "author_id": ME}])
        code, text = self.raw("report", "post", "--body-file", self.body_file("new"), "--date", DATE, as_json=False)
        self.assertEqual(code, 0, text)
        self.assertIn("updated", text)
        self.assertIn("  ! " + IGNORED.format(len(rows)), text)
        self.assertEqual(self.writes(), [edit_call(900, marker() + "\nnew")])
        log = (self.tmp / ".yanf/log.jsonl").read_text()
        for _, _, hidden in rows:
            for part in hidden:
                self.assertNotIn(part, text)
                self.assertNotIn(part, log)

    def test_a_host_other_than_github_com_is_named_on_the_account_call(self):
        remote = github.Remote("ghe.example.com", "o", "r")
        self.hosts.script("gh", ["issue", "list"], stdout=json.dumps([{"number": self.N}]))
        self.gh.serve_comments(self.N)
        with mock.patch.object(github.GitHubTracker, "remote", return_value=remote):
            self.posted("digest")
        host = ["--hostname", "ghe.example.com"]
        self.assertEqual([c for c in self.calls() if c[:2] == ACCOUNT_CALL], [[*ACCOUNT_CALL, *host]])
        self.assertEqual(self.calls()[0], [*ACCOUNT_CALL, *host])


class AccountTest(DigestCase):
    """T-058: the account read is the first call of a post; when it fails nothing is posted
    and no issue, label or pin is created, with or without an open digest issue."""

    def post_fails(self, error):
        res = self.fails("report", "post", "--body-file", self.body_file("digest"), "--date", DATE, error=error)
        self.assertEqual(self.gh.issues(), {})
        self.assertEqual(self.gh.labels(), set())
        self.assertEqual(self.gh.pins(), [])
        self.assertEqual(self.bodies(1), [])
        self.assertNotIn("report-post", [e["event"] for e in self.events()])
        return res["errors"][0]["message"]

    def setUp(self):
        super().setUp()
        self.serve(1)  # no open digest issue: a post that got further would create one
        self.mark()

    def test_an_auth_failure_is_auth_and_no_other_call_is_made(self):
        self.gh.fail_account(UNAUTHENTICATED)
        self.post_fails("auth")
        self.assertEqual(self.calls(), [ACCOUNT_CALL])

    def test_a_rate_limit_is_retried_then_fails_and_creates_nothing(self):
        self.gh.fail_account("HTTP 429: API rate limit exceeded\n")
        self.post_fails("rate-limited")
        self.assertEqual(self.clock.sleeps, [2, 4, 8])
        self.assertEqual(self.calls(), [ACCOUNT_CALL] * 4)

    def test_an_unreachable_host_is_unreachable_and_creates_nothing(self):
        self.gh.fail_account("error connecting to api.github.com: dial tcp: lookup api.github.com: no such host\n")
        self.post_fails("unreachable")
        self.assertEqual(self.calls(), [ACCOUNT_CALL])

    def test_a_403_for_an_installation_token_is_gh_failed_and_creates_nothing(self):
        self.hosts.script("gh", ACCOUNT_CALL, stdout='{"message": "STDOUTWORDS"}', code=1,
                          stderr="gh: Resource not accessible by integration (HTTP 403)\n")
        message = self.post_fails("gh-failed")
        self.assertEqual(self.calls(), [ACCOUNT_CALL])
        self.assertIn("Resource not accessible by integration", message)
        self.assertIn("nothing was posted", message)
        self.assertNotIn("STDOUTWORDS", message)

    def test_a_reply_without_an_integer_id_is_gh_failed_and_makes_no_other_call(self):
        for reply in ("{}", '{"login": "x"}', '{"id": "7"}', '{"id": true}', '{"id": 7.5}',
                      "not json STDOUTWORDS", "[7]", ""):
            with self.subTest(reply):
                self.gh.serve_account(reply=reply)
                self.mark()
                message = self.post_fails("gh-failed")
                self.assertEqual(self.calls(), [ACCOUNT_CALL])
                self.assertNotIn("STDOUTWORDS", message)

    def test_a_failed_read_with_nothing_on_stderr_never_shows_its_stdout(self):
        # the tracker's `_reason` falls back to stdout for an empty stderr; these two reads' stdout is raw
        sentinel = "STDOUT" + "SENTINEL"
        self.gh.serve_digest_issues(open=[4], closed=[])
        path = self.body_file("digest")
        for name, call, reply in (("the account", ACCOUNT_CALL, f'{{"message": "{sentinel}"}}'),
                                  ("the comment list", page_call(1, 4), f'[{{"body": "{sentinel}"}}]')):
            self.gh.serve_account()
            self.hosts.script("gh", call, stdout=reply, stderr="", code=1)
            for as_json in (True, False):
                with self.subTest(name, json=as_json):
                    code, text = self.raw("report", "post", "--body-file", path, "--date", DATE, as_json=as_json)
                    self.assertEqual(code, 1, text)
                    self.assertNotIn(sentinel, text)
                    self.assertIn("exit 1", text)
                    if as_json:
                        self.assertEqual(json.loads(text)["errors"][0]["code"], "gh-failed")
        self.assertEqual(self.bodies(4), [])
        self.assertNotIn(sentinel, json.dumps(self.events()))

    def test_an_open_digest_issue_gets_no_comment_either(self):
        self.gh.serve_digest_issues(open=[4], closed=[])
        self.gh.serve_comments(4)
        self.gh.fail_account(UNAUTHENTICATED)
        self.mark()
        self.post_fails("auth")
        self.assertEqual(self.calls(), [ACCOUNT_CALL])
        self.assertEqual(self.bodies(4), [])


class MarkdownTest(PostMixin, ProjectTest):
    init = False  # the template is an initialized project, committed to git

    def setUp(self):
        template = module_template(helpers.GIT_TEMPLATE)
        super().setUp()
        self.use_template(template)
        self.hosts = doubles.install(self)  # records git calls and runs the real git
        self.path = self.tmp / ".yanf/reports" / f"{DATE}.md"

    def test_writes_the_dated_file_and_makes_no_git_commit(self):
        data = self.posted("NEEDS YOU\n- nothing\n")
        self.assertEqual(data, {"tracker": "markdown", "date": DATE, "action": "created",
                                "path": f".yanf/reports/{DATE}.md", "warnings": []})
        self.assertEqual(self.path.read_text(encoding="utf-8"), "NEEDS YOU\n- nothing\n")
        self.assertEqual(self.hosts.calls("gh"), [])
        self.assertFalse([c for c in self.hosts.calls("git") if "commit" in c or "add" in c])
        status = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"], cwd=self.tmp,
                                capture_output=True, text=True, check=True).stdout
        self.assertIn(f"?? .yanf/reports/{DATE}.md", status.splitlines())

    def test_a_second_post_replaces_that_dates_file_and_another_date_gets_its_own(self):
        self.posted("first draft")
        again = self.posted("second draft")
        self.assertEqual(again["action"], "updated")
        self.assertEqual(self.path.read_text(encoding="utf-8"), "second draft\n")
        other = self.posted("the next day", date="2026-12-09")
        self.assertEqual((other["action"], other["path"]), ("created", ".yanf/reports/2026-12-09.md"))
        self.assertEqual(sorted(p.name for p in self.path.parent.iterdir()), [f"{DATE}.md", "2026-12-09.md"])

    def test_the_date_defaults_to_today(self):
        with mock.patch.object(report, "_today", return_value="2026-03-04"):
            data = self.posted("digest", date=None)
        self.assertEqual((data["date"], data["path"]), ("2026-03-04", ".yanf/reports/2026-03-04.md"))
        self.assertRegex(report._today(), r"^\d{4}-\d{2}-\d{2}$")

    def test_the_guard_and_the_date_check_run_before_anything_is_written(self):
        token = "ghp_" + TAIL
        res = self.fails("report", "post", "--body-file", self.body_file(f"x\n{token}"), "--date", DATE,
                         error="secret-in-body")
        self.assertNotIn(token, json.dumps(res))
        self.fails("report", "post", "--body-file", self.body_file("x" * 60_001), "--date", DATE,
                   error="body-too-long")
        self.fails("report", "post", "--body-file", self.body_file(" \n"), "--date", DATE, code=2, error="usage")
        for date in (*BAD_DATES, "../../x", "2026-12-08/../x"):
            with self.subTest(date):
                self.fails("report", "post", "--body-file", self.body_file("x"), "--date", date, code=2, error="usage")
        self.assertFalse(self.path.parent.exists())

    def test_the_log_records_the_path_not_the_body(self):
        self.posted("a body nobody logs")
        log = (self.tmp / ".yanf/log.jsonl").read_text()
        event = json.loads(log.splitlines()[-1])
        self.assertEqual({k: event.get(k) for k in ("event", "tracker", "date", "action", "path")},
                         {"event": "report-post", "tracker": "markdown", "date": DATE, "action": "created",
                          "path": f".yanf/reports/{DATE}.md"})
        self.assertNotIn("nobody logs", log)

    def test_text_output_names_the_file(self):
        code, text = self.raw("report", "post", "--body-file", self.body_file("digest"), "--date", DATE, as_json=False)
        self.assertEqual(code, 0, text)
        self.assertIn(f".yanf/reports/{DATE}.md", text)


class ComponentsTest(ProjectTest):
    def test_a_stage_bound_to_report_post_is_ok(self):
        cfg = self.tmp / "yanf.toml"
        cfg.write_text(cfg.read_text().replace('script = "yanf tracker sync"', 'script = "yanf report post"'))
        sync = next(s for s in self.ok("components")["stages"] if s["stage"] == "sync")
        self.assertEqual(sync["components"][0]["status"], "ok")
        self.assertEqual(set(cli.COMMANDS), components.KNOWN_SCRIPTS)
