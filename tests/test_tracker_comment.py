"""T-052: `yanf tracker comment` (PRD pm-digest R1, R2, R5).

The command runs in-process against the FakeGitHub double; every test asserts on the `gh`
calls made, because the double's catch-all `gh api` reply would let an unscripted call
succeed. A refusal asserts three things: the exit code and error code, that `hostcli` ran
nothing (it is the only way the engine reaches `gh` or a remote; see `no_host_call`), and
that the matched text is in neither the JSON nor the text output. The secrets are built from parts, so no scanner reads this file as a leak.
"""

import contextlib
import io
import json
from unittest import mock

import helpers  # noqa: F401  (every test module imports it: it installs the subprocess guard)
from fake_github import GitHubTest
from helpers import ProjectTest
from yanf import cli, hostcli
from yanf.trackers import github

API = "repos/o/r"
ISSUE = 7
TAIL = "a1B2c3D4e5F6g7H8"
PR_URL = "https://github.com/o/r/pull/5"
NOT_FOUND = "gh: Not Found (HTTP 404)\n"

# name -> (the body, the text that must never be shown, the line the error names)
SECRETS = {
    "github token": ("stuck:\n" + "ghp_" + TAIL, "ghp_" + TAIL, 2),
    "gitlab token": ("glpat-" + TAIL + "\nmore", "glpat-" + TAIL, 1),
    "url with user and password": ("a\nb\nclone https://user:" + "hunter2pw" + "@example.com/o/r", "hunter2pw", 3),
    "ssh url with a user": ("remote is ssh://git@host/x", "git@host", 1),
    "token query parameter": ("a\nGET https://example.com/api?token=" + TAIL, TAIL, 2),
}


@contextlib.contextmanager
def no_host_call(test):
    """Fail if `hostcli` runs anything: every `gh` call and remote read goes through `_exec`.

    (Loading a project's settings runs two local `git` commands for every command, so a
    count of subprocesses can't tell a refusal from a call.)
    """
    with mock.patch.object(hostcli, "_exec", side_effect=AssertionError("a host CLI was run")) as run:
        yield
    test.assertEqual(run.call_count, 0)


def marker(key):
    return f"<!-- yanf-note:{key} -->"


class CommentCase(GitHubTest):
    """A github project with task T-001 recorded as issue 7 and that issue's comments served."""

    def setUp(self):
        super().setUp()
        self.epic_with_tasks("A")
        self.ok("tracker", "record", "T-001", str(ISSUE))
        self.gh.serve_comments(ISSUE)
        self.start = len(self.hosts.calls("gh"))

    def calls(self):
        """The `gh` calls made since setUp, or since the last `mark`."""
        return self.hosts.calls("gh")[self.start:]

    def mark(self):
        self.start = len(self.hosts.calls("gh"))

    def body_file(self, text):
        path = self.tmp / "body.md"
        path.write_text(text, encoding="utf-8")
        return str(path)

    def comment(self, text, *args, ref="T-001"):
        return self.y("tracker", "comment", ref, "--body-file", self.body_file(text), *args)

    def commented(self, text, *args, ref="T-001"):
        code, res = self.comment(text, *args, ref=ref)
        self.assertEqual(code, 0, res["errors"])
        return res["data"]

    def raw(self, *argv, as_json=True):
        """Run a command; return (exit code, everything it printed, on either stream)."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main([*argv, *(["--json"] if as_json else []), "--root", str(self.tmp)])
        return code, out.getvalue() + err.getvalue()

    def refused(self, text, *args, code=1, error=None, ref="T-001"):
        """The command fails with `error` and runs no host CLI."""
        with no_host_call(self):
            res = self.fails("tracker", "comment", ref, "--body-file", self.body_file(text), *args,
                             code=code, error=error)
        self.assertEqual(self.calls(), [])
        return res

    def add_call(self, text, n=ISSUE):
        return ["api", f"{API}/issues/{n}/comments", "--method", "POST", "-f", f"body={text}"]

    def edit_call(self, cid, text):
        return ["api", f"{API}/issues/comments/{cid}", "--method", "PATCH", "-f", f"body={text}"]

    def page_call(self, k, n=ISSUE):
        return ["api", f"{API}/issues/{n}/comments?per_page=100&page={k}"]

    def bodies(self, n=ISSUE):
        return [c["body"] for c in self.gh.comments(n)]

    def writes(self, calls=None):
        calls = self.calls() if calls is None else calls
        return [c for c in calls if "POST" in c or "PATCH" in c or c[:2] == ["issue", "create"]]

    def state(self):
        """Every file under .yanf/ and yanf.toml, with its bytes."""
        files = [p for p in (self.tmp / ".yanf").rglob("*") if p.is_file()] + [self.tmp / "yanf.toml"]
        return {str(p.relative_to(self.tmp)): p.read_bytes() for p in files}


class CreateTest(CommentCase):
    def test_adds_one_comment_and_returns_its_url(self):
        data = self.commented("stuck on review\n")
        self.assertEqual(self.calls(), [self.add_call("stuck on review")])  # no list read without a key
        self.assertEqual(data, {"ref": "T-001", "tracker": "github", "tracker_ref": str(ISSUE), "action": "created",
                                "url": self.gh.comment_url(ISSUE, 7001), "warnings": []})
        self.assertEqual(self.bodies(), ["stuck on review"])

    def test_without_a_key_every_call_adds_a_comment(self):
        self.commented("one")
        self.gh.serve_comments(ISSUE)
        data = self.commented("one")
        self.assertEqual(data["action"], "created")
        self.assertEqual(self.bodies(), ["one", "one"])
        self.assertEqual(self.calls(), [self.add_call("one")] * 2)

    def test_an_epic_gets_the_comment_on_its_issue(self):
        self.ok("tracker", "record", "epic/login", "3")
        self.gh.serve_comments(3)
        data = self.commented("two tasks left", ref="epic/login")
        self.assertEqual(self.calls(), [self.add_call("two tasks left", n=3)])
        self.assertEqual((data["ref"], data["tracker_ref"], data["action"]), ("epic/login", "3", "created"))
        self.assertEqual(self.bodies(3), ["two tasks left"])
        self.assertEqual(self.bodies(), [])

    def test_the_body_goes_as_a_raw_field_never_a_file_field(self):
        # `gh api -F body=@path` would send that file's contents; `-f` sends the text
        self.commented("\n@/etc/passwd\n-F body=@x\n")
        self.assertEqual(self.calls(), [self.add_call("@/etc/passwd\n-F body=@x")])
        self.assertNotIn("-F", self.calls()[0])
        self.assertEqual(self.bodies(), ["@/etc/passwd\n-F body=@x"])

    def test_body_file_dash_reads_standard_input(self):
        with mock.patch("sys.stdin", io.StringIO("from standard input\nline two\n")):
            data = self.ok("tracker", "comment", "T-001", "--body-file", "-")
        self.assertEqual(self.calls(), [self.add_call("from standard input\nline two")])
        self.assertEqual(data["action"], "created")
        self.assertEqual(self.bodies(), ["from standard input\nline two"])

    def test_a_body_at_the_character_limit_is_posted_whole(self):
        text = "x" * 60_000
        self.commented(text)
        self.assertEqual(self.calls(), [self.add_call(text)])

    def test_text_output_names_the_ref_the_action_and_the_url(self):
        code, text = self.raw("tracker", "comment", "T-001", "--body-file", self.body_file("note"), as_json=False)
        self.assertEqual(code, 0, text)
        self.assertIn("T-001", text)
        self.assertIn("created", text)
        self.assertIn(self.gh.comment_url(ISSUE, 7001), text)
        self.assertNotIn("!", text)

    def test_the_log_records_the_comment_without_its_body(self):
        self.commented("a body nobody logs", "--key", "stuck-2026-12-08")
        log = (self.tmp / ".yanf/log.jsonl").read_text()
        event = json.loads(log.splitlines()[-1])
        self.assertEqual(event["event"], "tracker-comment")
        self.assertEqual({k: event.get(k) for k in ("ref", "tracker", "action", "key")},
                         {"ref": "T-001", "tracker": "github", "action": "created", "key": "stuck-2026-12-08"})
        self.assertNotIn("nobody logs", log)

    def test_a_host_other_than_github_com_is_named_on_every_call(self):
        remote = github.Remote("ghe.example.com", "o", "r")
        with mock.patch.object(github.GitHubTracker, "remote", return_value=remote):
            self.commented("one", "--key", "k")
            self.gh.serve_comments(ISSUE)
            self.commented("two", "--key", "k")
        host = ["--hostname", "ghe.example.com"]
        text = marker("k") + "\n"
        self.assertEqual(self.calls(), [
            [*self.page_call(1), *host],
            ["api", f"{API}/issues/{ISSUE}/comments", *host, "--method", "POST", "-f", f"body={text}one"],
            [*self.page_call(1), *host],
            ["api", f"{API}/issues/comments/7001", *host, "--method", "PATCH", "-f", f"body={text}two"],
        ])
        self.assertEqual(self.bodies(), [text + "two"])


class KeyTest(CommentCase):
    def test_the_same_key_twice_leaves_one_comment_holding_the_second_body(self):
        first = self.commented("first diagnosis", "--key", "stuck-2026-12-08")
        self.assertEqual(self.calls(), [self.page_call(1), self.add_call(marker("stuck-2026-12-08") + "\nfirst diagnosis")])
        self.assertEqual((first["action"], first["url"]), ("created", self.gh.comment_url(ISSUE, 7001)))

        self.gh.serve_comments(ISSUE)
        self.mark()
        second = self.commented("second diagnosis", "--key", "stuck-2026-12-08")
        self.assertEqual(self.calls(), [self.page_call(1),
                                        self.edit_call(7001, marker("stuck-2026-12-08") + "\nsecond diagnosis")])
        self.assertEqual((second["action"], second["url"]), ("updated", self.gh.comment_url(ISSUE, 7001)))
        self.assertEqual(self.bodies(), [marker("stuck-2026-12-08") + "\nsecond diagnosis"])

    def test_another_authors_comment_carrying_the_marker_is_the_one_edited(self):
        theirs = {"id": 900, "body": marker("stuck") + "\r\nwritten by someone else", "author": "octocat"}
        self.gh.serve_comments(ISSUE, extra=[{"id": 899, "body": "unrelated"}, theirs])
        data = self.commented("ours now", "--key", "stuck")
        self.assertEqual(self.calls(), [self.page_call(1), self.edit_call(900, marker("stuck") + "\nours now")])
        self.assertEqual((data["action"], data["url"]), ("updated", self.gh.comment_url(ISSUE, 900)))
        self.assertEqual(self.bodies(), [])  # nothing was added

    def test_the_first_comment_with_the_marker_is_edited_when_several_carry_it(self):
        extra = [{"id": 902, "body": marker("k") + "\nlater"}, {"id": 901, "body": "  " + marker("k") + "  \nearlier"}]
        self.gh.serve_comments(ISSUE, extra=extra)
        self.commented("new", "--key", "k")
        self.assertEqual(self.writes(), [self.edit_call(901, marker("k") + "\nnew")])

    def test_only_a_first_line_that_is_exactly_the_marker_counts(self):
        extra = [{"id": 901, "body": "see below\n" + marker("stuck")},  # not the first line
                 {"id": 902, "body": marker("stuck-2") + "\nanother key"},
                 {"id": 903, "body": marker("stuck") + " and more\nnot the whole line"},
                 {"id": 904, "body": ""}, {"id": 905, "body": None}]
        self.gh.serve_comments(ISSUE, extra=extra)
        data = self.commented("ours", "--key", "stuck")
        self.assertEqual(self.writes(), [self.add_call(marker("stuck") + "\nours")])
        self.assertEqual(data["action"], "created")

    def test_the_marker_is_found_on_a_later_page(self):
        self.gh.serve_comments(ISSUE, extra=[{"id": 2150, "body": marker("k") + "\nold"}])
        filler = [{"id": 2000 + i, "body": f"comment {i}"} for i in range(100)]
        last = [{"id": 2150, "body": marker("k") + "\nold", "html_url": self.gh.comment_url(ISSUE, 2150)}]
        self.hosts.script("gh", self.page_call(1), stdout=json.dumps(filler))
        self.hosts.script("gh", self.page_call(2), stdout=json.dumps(last))
        data = self.commented("new", "--key", "k")
        self.assertEqual(self.calls(), [self.page_call(1), self.page_call(2), self.edit_call(2150, marker("k") + "\nnew")])
        self.assertEqual(data["action"], "updated")

    def test_a_key_of_64_allowed_characters_is_accepted(self):
        key = ("Az09._-" * 10)[:64]
        self.commented("x", "--key", key)
        self.assertEqual(self.writes(), [self.add_call(marker(key) + "\nx")])

    def test_a_key_outside_the_pattern_exits_2_and_makes_no_call(self):
        for key in ("", "a b", "a/b", "x" * 65, "café", "a\nb", "k-->", "k:1", "<!--"):
            with self.subTest(key):
                res = self.refused("fine", "--key", key, code=2, error="usage")
                self.assertIn("[A-Za-z0-9._-]{1,64}", res["errors"][0]["message"])
        self.assertEqual(self.bodies(), [])


class GuardTest(CommentCase):
    def test_a_credential_is_refused_before_any_call_and_never_shown(self):
        for name, (body, secret, line) in SECRETS.items():
            for args in ((), ("--key", "stuck")):
                with self.subTest(name, args=args):
                    res = self.refused(body, *args, error="secret-in-body")
                    self.assertRegex(res["errors"][0]["message"], rf"\bline {line}\b")
                    path = self.body_file(body)
                    for as_json in (True, False):
                        with no_host_call(self):
                            code, text = self.raw("tracker", "comment", "T-001", "--body-file", path, *args,
                                                  as_json=as_json)
                        self.assertEqual(code, 1)
                        self.assertNotIn(secret, text)
                        self.assertIn(f"line {line}", text)
        self.assertEqual(self.calls(), [])
        self.assertEqual(self.bodies(), [])
        self.assertNotIn("tracker-comment", (self.tmp / ".yanf/log.jsonl").read_text())

    def test_a_credential_on_standard_input_is_refused_too(self):
        token = "ghp_" + TAIL
        with mock.patch("sys.stdin", io.StringIO(f"one\n{token}\n")), no_host_call(self):
            code, text = self.raw("tracker", "comment", "T-001", "--body-file", "-")
        self.assertEqual(code, 1)
        self.assertIn("secret-in-body", text)
        self.assertNotIn(token, text)
        self.assertEqual(self.calls(), [])

    def test_the_scp_form_of_a_remote_is_posted_unchanged_with_no_warning(self):
        data = self.commented("clone git@host:o/r first")
        self.assertEqual(self.calls(), [self.add_call("clone git@host:o/r first")])
        self.assertEqual(data["warnings"], [])

    def test_prose_the_loose_pattern_matches_is_posted_redacted_with_a_warning(self):
        body = f"Verify failed.\nreviewer:principal-reviewer@yanf-sdlc asked for a test\nPR: {PR_URL}\n"
        sent = f"Verify failed.\n[redacted]@yanf-sdlc asked for a test\nPR: {PR_URL}"
        code, text = self.raw("tracker", "comment", "T-001", "--body-file", self.body_file(body), as_json=False)
        self.assertEqual(code, 0, text)
        self.assertEqual(self.calls(), [self.add_call(sent)])
        self.assertIn(PR_URL, self.bodies()[0])
        self.assertIn("! line 2: redacted a credential-shaped value", text)
        self.assertNotIn("principal-reviewer", text)

        self.gh.serve_comments(ISSUE)
        data = self.commented(body, "--key", "stuck")
        self.assertEqual(data["warnings"], ["line 2: redacted a credential-shaped value"])
        self.assertEqual(self.bodies()[1], marker("stuck") + "\n" + sent)

    def test_an_authorization_header_value_is_redacted_in_what_is_sent(self):
        value = "abc123" + "def456"
        data = self.commented(f"the request had\nAuthorization: Bearer {value}\n")
        self.assertEqual(self.calls(), [self.add_call("the request had\nAuthorization: Bearer [redacted]")])
        self.assertEqual(data["warnings"], ["line 2: redacted a credential-shaped value"])
        self.assertNotIn(value, json.dumps(self.hosts.calls("gh")))

    def test_a_body_too_long_is_refused_with_no_call(self):
        for name, body in (("60,001 characters", "x" * 60_001),
                           ("40,001 three-byte characters", "€" * 40_001)):
            for args in ((), ("--key", "stuck")):
                with self.subTest(name, args=args):
                    self.refused(body, *args, error="body-too-long")

    def test_an_empty_body_exits_2_with_no_call(self):
        for body in ("", "\n  \n\t\n"):
            with self.subTest(repr(body)):
                self.refused(body, code=2, error="usage")
                self.refused(body, "--key", "stuck", code=2, error="usage")

    def test_a_missing_or_unreadable_body_file_exits_2_with_no_call(self):
        (self.tmp / "binary.md").write_bytes(b"\xff\xfe not utf-8")
        with no_host_call(self):
            for path in (self.tmp / "no-such-file.md", self.tmp / ".yanf", self.tmp / "binary.md"):
                with self.subTest(path.name):  # missing; a directory; not UTF-8
                    self.fails("tracker", "comment", "T-001", "--body-file", str(path), code=2, error="usage")
            self.fails("tracker", "comment", "T-001", code=2, error="usage")  # no --body-file
            self.fails("tracker", "comment", "--body-file", self.body_file("x"), code=2, error="usage")  # no ref
        self.assertEqual(self.calls(), [])


class FailureTest(CommentCase):
    def test_an_artifact_with_no_issue_is_not_synced_and_makes_no_call(self):
        self.ok("new", "task", "login", "B")
        for args in ((), ("--key", "stuck")):
            with self.subTest(args=args):
                res = self.refused("stuck", *args, ref="T-002", error="not-synced")
                self.assertIn("yanf tracker sync", res["errors"][0]["message"])

    def test_only_an_epic_or_task_takes_a_comment(self):
        self.refused("note", ref="prd/login", error="bad-type")

    def test_an_unknown_ref_makes_no_call(self):
        code, _ = self.comment("note", ref="T-099")
        self.assertNotEqual(code, 0)
        self.assertEqual(self.calls(), [])

    def test_a_404_on_the_comment_read_is_not_found_and_creates_nothing(self):
        self.gh.fail_comments(ISSUE, NOT_FOUND)
        res = self.fails("tracker", "comment", "T-001", "--body-file", self.body_file("stuck"), "--key", "stuck",
                         error="not-found")
        self.assertIn(f"#{ISSUE}", res["errors"][0]["message"])
        self.assertEqual(self.calls(), [self.page_call(1)])
        self.assertEqual(self.gh.issues(), {})
        self.assertEqual(self.bodies(), [])

    def test_a_404_on_the_add_is_not_found_and_creates_nothing(self):
        self.gh.script_comment_adds(ISSUE, [{"code": 1, "stderr": NOT_FOUND}])
        res = self.fails("tracker", "comment", "T-001", "--body-file", self.body_file("stuck"), error="not-found")
        self.assertIn(f"#{ISSUE}", res["errors"][0]["message"])
        self.assertEqual(self.calls(), [self.add_call("stuck")])
        self.assertEqual(self.gh.issues(), {})
        self.assertEqual(self.bodies(), [])

    def test_a_rate_limited_read_is_retried_then_fails_and_adds_nothing(self):
        self.gh.fail_comments(ISSUE, "HTTP 429: API rate limit exceeded\n")
        self.fails("tracker", "comment", "T-001", "--body-file", self.body_file("stuck"), "--key", "stuck",
                   error="rate-limited")
        self.assertEqual(self.clock.sleeps, [2, 4, 8])
        self.assertEqual(self.calls(), [self.page_call(1)] * 4)

    def test_a_rate_limited_add_is_retried_then_fails(self):
        self.gh.script_comment_adds(ISSUE, [{"code": 1, "stderr": "HTTP 429: API rate limit exceeded\n"}] * 4)
        self.fails("tracker", "comment", "T-001", "--body-file", self.body_file("stuck"), error="rate-limited")
        self.assertEqual(self.clock.sleeps, [2, 4, 8])
        self.assertEqual(self.bodies(), [])

    def pages(self, total):
        """Script the list pages of an issue holding `total` comments, none with a marker."""
        items = [{"id": 5000 + i, "body": f"comment {i}"} for i in range(total)]
        pages = [items[i:i + 100] for i in range(0, total, 100)] + ([[]] if total % 100 == 0 else [])
        for k, page in enumerate(pages, 1):
            self.hosts.script("gh", self.page_call(k), stdout=json.dumps(page))
        return len(pages)

    def test_more_than_500_comments_is_too_many_and_adds_nothing(self):
        self.assertEqual(self.pages(501), 6)
        res = self.fails("tracker", "comment", "T-001", "--body-file", self.body_file("stuck"), "--key", "stuck",
                         error="too-many-comments")
        self.assertIn("500", res["errors"][0]["message"])
        self.assertEqual(self.calls(), [self.page_call(k) for k in range(1, 7)])

    def test_exactly_500_comments_are_read_and_the_comment_is_added(self):
        self.assertEqual(self.pages(500), 6)
        data = self.commented("stuck", "--key", "stuck")
        self.assertEqual(self.calls(), [*(self.page_call(k) for k in range(1, 7)),
                                        self.add_call(marker("stuck") + "\nstuck")])
        self.assertEqual(data["action"], "created")

    def test_a_read_that_fails_another_way_exits_1_and_adds_nothing(self):
        self.gh.fail_comments(ISSUE, "HTTP 500: Server Error\n")
        self.fails("tracker", "comment", "T-001", "--body-file", self.body_file("stuck"), "--key", "stuck",
                   error="gh-failed")
        self.assertEqual(self.calls(), [self.page_call(1)])

    def test_a_read_that_is_not_a_list_exits_1_and_adds_nothing(self):
        # issue 8's pages aren't scripted, so GitHubTest's catch-all `gh api` answers "4242"
        self.ok("new", "task", "login", "B")
        self.ok("tracker", "record", "T-002", "8")
        for reply in (None, '{"message": "odd"}', "not json"):
            with self.subTest(reply):
                if reply is not None:
                    self.hosts.script("gh", self.page_call(1, n=8), stdout=reply)
                self.mark()
                self.fails("tracker", "comment", "T-002", "--body-file", self.body_file("stuck"), "--key", "stuck",
                           error="gh-failed")
                self.assertEqual(self.calls(), [self.page_call(1, n=8)])

    def test_a_failed_edit_exits_1_and_does_not_add_instead(self):
        self.commented("first", "--key", "stuck")
        self.gh.serve_comments(ISSUE)
        self.gh.fail_comment_edit(7001, "HTTP 403: Forbidden\n")
        self.mark()
        self.fails("tracker", "comment", "T-001", "--body-file", self.body_file("second"), "--key", "stuck",
                   error="gh-failed")
        self.assertEqual(self.calls(), [self.page_call(1), self.edit_call(7001, marker("stuck") + "\nsecond")])
        self.assertEqual(self.bodies(), [marker("stuck") + "\nfirst"])

    def test_unauthenticated_gh_is_auth_and_changes_no_local_file(self):
        unauthenticated = "gh: Bad credentials (HTTP 401)\n"
        self.gh.fail_comments(ISSUE, unauthenticated)
        self.gh.script_comment_adds(ISSUE, [{"code": 1, "stderr": unauthenticated}] * 2)
        before = self.state()
        for args in ((), ("--key", "stuck")):
            with self.subTest(args=args):
                self.fails("tracker", "comment", "T-001", "--body-file", self.body_file("stuck"), *args, error="auth")
        self.assertEqual(self.state(), before)
        self.assertEqual(self.calls(), [self.add_call("stuck"), self.page_call(1)])
        self.assertEqual(self.bodies(), [])

    def test_jira_is_not_implemented(self):
        self.set_tracker('tracker = "jira"')
        self.refused("stuck", code=2, error="not-implemented")
        self.refused("stuck", "--key", "stuck", code=2, error="not-implemented")

    def test_the_other_actions_take_no_body_file_or_key(self):
        for argv in (("sync", "--key", "k"), ("preflight", "--body-file", self.body_file("x")),
                     ("record", "T-001", "9", "--key", "k"), ("comment", "T-001", "9", "--body-file", "-"),
                     ("comment", "T-001", "--body-file", self.body_file("x"), "--replace")):
            with self.subTest(argv[0]):
                self.fails("tracker", *argv, code=2, error="usage")
        self.assertEqual(self.calls(), [])
        self.assertEqual(self.meta("T-001")["tracker_ref"], str(ISSUE))


class MarkdownTest(ProjectTest):
    def setUp(self):
        super().setUp()
        self.approved_prd("login")
        self.ok("new", "epic", "login")
        self.ok("new", "task", "login", "A")

    def comment(self, ref, text, *args):
        path = self.tmp / "body.md"
        path.write_text(text, encoding="utf-8")
        return self.y("tracker", "comment", ref, "--body-file", str(path), *args)

    def test_appends_to_the_tasks_log_and_accepts_a_key(self):
        log = self.tmp / ".yanf/epics/login/updates/T-001/log.md"
        code, res = self.comment("T-001", "first note\n")
        self.assertEqual(code, 0, res["errors"])
        self.assertEqual(res["data"], {"ref": "T-001", "tracker": "markdown", "tracker_ref": None,
                                       "action": "appended", "warnings": []})
        self.assertIn("first note", log.read_text())
        code, res = self.comment("T-001", "second note\n", "--key", "stuck")
        self.assertEqual((code, res["data"]["action"]), (0, "appended"))
        text = log.read_text()
        self.assertLess(text.index("first note"), text.index("second note"))
        self.assertEqual(text.count("### "), 2)
        self.assertNotIn("yanf-note", text)  # the key is ignored

    def test_an_epic_gets_its_own_log(self):
        code, res = self.comment("epic/login", "epic note")
        self.assertEqual((code, res["data"]["action"]), (0, "appended"))
        self.assertIn("epic note", (self.tmp / ".yanf/epics/login/updates/epic-login/log.md").read_text())

    def test_the_guard_runs_for_markdown_too(self):
        token = "ghp_" + TAIL
        self.fails("tracker", "comment", "T-001", "--body-file", self._body(f"x\n{token}"), error="secret-in-body")
        self.fails("tracker", "comment", "T-001", "--body-file", self._body("x" * 60_001), error="body-too-long")
        self.fails("tracker", "comment", "T-001", "--body-file", self._body(" \n"), code=2, error="usage")
        self.assertFalse((self.tmp / ".yanf/epics/login/updates").exists())
        code, res = self.comment("T-001", "reviewer:principal-reviewer@yanf-sdlc said no")
        self.assertEqual(res["data"]["warnings"], ["line 1: redacted a credential-shaped value"])
        text = (self.tmp / ".yanf/epics/login/updates/T-001/log.md").read_text()
        self.assertIn("[redacted]@yanf-sdlc said no", text)
        self.assertNotIn("principal-reviewer", text)

    def _body(self, text):
        path = self.tmp / "body.md"
        path.write_text(text, encoding="utf-8")
        return str(path)

    def test_a_bad_key_exits_2_and_writes_nothing(self):
        self.fails("tracker", "comment", "T-001", "--body-file", self._body("x"), "--key", "a b", code=2,
                   error="usage")
        self.assertFalse((self.tmp / ".yanf/epics/login/updates").exists())
