"""T-051: the FakeGitHub double's comments, comment edits, digest issues and pins.

No `yanf` command runs here: each test calls the `gh` double the way the tracker
will (the call shapes in the pm-digest epic) and reads the double's state back.
"""

import json
import subprocess
import unittest

import doubles
import helpers  # noqa: F401  (every test module imports it: it installs the subprocess guard)
from fake_github import FakeGitHub, ok_create

API = "repos/o/r"


class FakeGitHubTest(unittest.TestCase):
    def setUp(self):
        self.hosts = doubles.install(self, git=False)
        self.gh = FakeGitHub(self.hosts)

    def run_gh(self, *argv):
        return subprocess.run(["gh", *argv], capture_output=True, text=True)

    def add(self, n, body, *more):
        return self.run_gh("api", f"{API}/issues/{n}/comments", *more, "--method", "POST", "-f", f"body={body}")

    def edit(self, cid, body):
        return self.run_gh("api", f"{API}/issues/comments/{cid}", "--method", "PATCH", "-f", f"body={body}")

    def page(self, n, k):
        return self.run_gh("api", f"{API}/issues/{n}/comments?per_page=100&page={k}")


class CommentTest(FakeGitHubTest):
    def test_two_adds_give_two_comments_with_distinct_ids_and_urls(self):
        self.gh.serve_comments(7)
        first, second = self.add(7, "one"), self.add(7, "two")
        self.assertEqual((first.returncode, second.returncode), (0, 0), first.stderr + second.stderr)
        a, b = json.loads(first.stdout), json.loads(second.stdout)
        self.assertEqual(set(a), {"id", "html_url", "body"})
        self.assertEqual((a["body"], b["body"]), ("one", "two"))
        self.assertNotEqual(a["id"], b["id"])
        self.assertNotEqual(a["html_url"], b["html_url"])
        got = self.gh.comments(7)
        self.assertEqual(got, [{"id": a["id"], "body": "one", "author": self.gh.login, "author_id": 7,
                                "url": a["html_url"]},
                               {"id": b["id"], "body": "two", "author": self.gh.login, "author_id": 7,
                                "url": b["html_url"]}])
        self.assertEqual(self.gh.comments(8), [])

    def test_ids_come_from_the_scripted_sequence(self):
        self.gh.script_comment_adds(7, [501, {"code": 1, "stderr": "HTTP 403: Forbidden"}, 502])
        got = [self.add(7, body) for body in ("one", "refused", "three")]
        self.assertEqual([r.returncode for r in got], [0, 1, 0])
        self.assertIn("HTTP 403", got[1].stderr)
        self.assertEqual([(c["id"], c["body"]) for c in self.gh.comments(7)], [(501, "one"), (502, "three")])
        self.assertNotEqual(self.add(7, "past the end").returncode, 0)  # the sequence is used up
        self.assertEqual(len(self.gh.comments(7)), 2)
        self.gh.serve_comments(7)  # a later serve keeps the sequence where it was
        self.assertNotEqual(self.add(7, "still past the end").returncode, 0)

    def test_issues_have_their_own_comments(self):
        self.gh.serve_comments(7)
        self.gh.serve_comments(8)
        a, b = json.loads(self.add(7, "on seven").stdout), json.loads(self.add(8, "on eight").stdout)
        self.assertNotEqual(a["id"], b["id"])
        self.assertEqual([c["body"] for c in self.gh.comments(7)], ["on seven"])
        self.assertEqual([c["body"] for c in self.gh.comments(8)], ["on eight"])
        self.assertIn("/issues/8#issuecomment-", b["html_url"])

    def test_body_is_kept_verbatim(self):
        body = '<!-- yanf-note:k -->\n@file "quoted" \\ back\'tick` $HOME é\n\nlast line\n'
        self.gh.serve_comments(7)
        r = self.add(7, body, "--hostname", "ghe.example.com")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["body"], body)
        self.assertEqual(self.gh.comments(7)[0]["body"], body)

    def test_edit_replaces_that_comments_body_and_nothing_else(self):
        self.gh.serve_comments(7)
        a, b = json.loads(self.add(7, "one").stdout), json.loads(self.add(7, "two").stdout)
        before = self.gh.comments(7)
        self.gh.serve_comments(7)
        r = self.edit(a["id"], "one, edited")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), {"id": a["id"], "html_url": a["html_url"], "body": "one, edited"})
        self.assertEqual(self.gh.comments(7), [{**before[0], "body": "one, edited"}, before[1]])
        self.assertEqual(b["id"], before[1]["id"])

    def test_failed_edit_changes_nothing(self):
        self.gh.serve_comments(7)
        a = json.loads(self.add(7, "one").stdout)
        self.gh.serve_comments(7)
        self.assertEqual(self.edit(a["id"], "first edit").returncode, 0)
        self.gh.fail_comment_edit(a["id"], "HTTP 403: Forbidden")
        r = self.edit(a["id"], "second edit")
        self.assertEqual(r.returncode, 1)
        self.assertIn("HTTP 403", r.stderr)
        self.gh.serve_comments(7)  # a later serve doesn't undo the scripted failure
        self.assertEqual(self.edit(a["id"], "third edit").returncode, 1)
        self.assertEqual([c["body"] for c in self.gh.comments(7)], ["first edit"])


class ListTest(FakeGitHubTest):
    def test_served_list_is_the_state_in_the_rest_shape(self):
        self.gh.serve_comments(7)
        a = json.loads(self.add(7, "one").stdout)
        self.gh.serve_comments(7)
        self.edit(a["id"], "edited")
        self.gh.serve_comments(7, extra=[{"id": 5, "body": "hello", "author": "octocat"}])
        r = self.page(7, 1)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), [
            {"id": 5, "body": "hello", "user": {"login": "octocat", "id": 9},
             "html_url": "https://github.com/o/r/issues/7#issuecomment-5"},
            {"id": a["id"], "body": "edited", "user": {"login": self.gh.login, "id": 7}, "html_url": a["html_url"]},
        ])
        self.assertEqual(len(self.gh.comments(7)), 1)  # `extra` is served, not kept

    def test_an_extra_takes_an_author_id_and_its_body_is_served_unchanged(self):
        body = 'Authorization: Bearer a"b\n?token=x"'
        self.gh.serve_comments(7, extra=[{"id": 5, "body": body, "author": "old-name", "author_id": 7},
                                         {"id": 6, "body": "theirs"}])
        self.assertEqual([(c["body"], c["user"]) for c in json.loads(self.page(7, 1).stdout)],
                         [(body, {"login": "old-name", "id": 7}), ("theirs", {"login": "someone-else", "id": 9})])

    def test_an_extras_updated_at_is_served_as_given_and_left_out_when_it_has_none(self):
        self.gh.serve_comments(7, extra=[{"id": 5, "body": "a", "updated_at": "2026-12-04T12:07:00Z"},
                                         {"id": 6, "body": "b", "updated_at": None}, {"id": 8, "body": "c"}])
        got = json.loads(self.page(7, 1).stdout)
        self.assertEqual([c.get("updated_at", "absent") for c in got], ["2026-12-04T12:07:00Z", None, "absent"])
        self.assertNotIn("updated_at", got[2])

    def test_150_comments_are_two_pages(self):
        extra = [{"id": i, "body": f"filler {i}"} for i in range(1, 151)]
        self.gh.serve_comments(7, extra=extra)
        one, two = json.loads(self.page(7, 1).stdout), json.loads(self.page(7, 2).stdout)
        self.assertEqual((len(one), len(two)), (100, 50))
        self.assertEqual([c["id"] for c in one + two], list(range(1, 151)))

    def test_a_full_last_page_is_followed_by_an_empty_one(self):
        self.gh.serve_comments(7, extra=[{"id": i, "body": "x"} for i in range(1, 101)])
        self.assertEqual(len(json.loads(self.page(7, 1).stdout)), 100)
        self.assertEqual(json.loads(self.page(7, 2).stdout), [])
        self.gh.serve_comments(8)
        self.assertEqual(json.loads(self.page(8, 1).stdout), [])

    def test_a_shorter_list_drops_the_pages_it_no_longer_has(self):
        self.gh.serve_comments(7, extra=[{"id": i, "body": "x"} for i in range(1, 151)])
        self.gh.serve_comments(7, extra=[{"id": 1, "body": "x"}])
        self.assertEqual(len(json.loads(self.page(7, 1).stdout)), 1)
        self.assertNotEqual(self.page(7, 2).returncode, 0)

    def test_failed_list_is_a_non_zero_exit_with_the_reason(self):
        self.gh.serve_comments(7)
        self.gh.fail_comments(7, "gh: Not Found (HTTP 404)\n")
        r = self.page(7, 1)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("HTTP 404", r.stderr)
        self.gh.fail_comments(7, "gh: API rate limit exceeded (HTTP 403)\n", code=4)
        self.assertEqual(self.page(7, 1).returncode, 4)


class AccountTest(FakeGitHubTest):
    def user(self, *more):
        return self.run_gh("api", "user", *more)

    def test_the_account_is_id_7_by_default_and_answers_with_a_hostname_too(self):
        self.hosts.script("gh", ["api"], stdout="4242\n")  # GitHubTest's catch-all: the longer prefix wins
        self.gh.serve_account()
        for more in ((), ("--hostname", "ghe.example.com")):
            r = self.user(*more)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(json.loads(r.stdout), {"login": "yanf-test", "id": 7})

    def test_another_account_is_the_author_of_what_the_double_adds(self):
        self.gh.serve_account(id=12, login="renamed")
        self.assertEqual(json.loads(self.user().stdout), {"login": "renamed", "id": 12})
        self.gh.serve_comments(7)
        self.add(7, "one")
        self.assertEqual([(c["author"], c["author_id"]) for c in self.gh.comments(7)], [("renamed", 12)])
        self.gh.serve_comments(7)
        self.assertEqual(json.loads(self.page(7, 1).stdout)[0]["user"], {"login": "renamed", "id": 12})

    def test_a_reply_without_an_id_is_served_as_given(self):
        for reply in ("{}", '{"login": "x"}', "not json"):
            self.gh.serve_account(reply=reply)
            self.assertEqual(self.user().stdout, reply)
        self.assertEqual((self.gh.account_id, self.gh.login), (7, "yanf-test"))

    def test_a_failed_account_read_is_a_non_zero_exit_with_the_reason(self):
        self.gh.fail_account("gh: Resource not accessible by integration (HTTP 403)\n")
        r = self.user()
        self.assertEqual(r.returncode, 1)
        self.assertIn("HTTP 403", r.stderr)
        self.gh.fail_account("gh: Bad credentials (HTTP 401)\n", code=4)
        self.assertEqual(self.user().returncode, 4)


class DigestTest(FakeGitHubTest):
    LIST = ("issue", "list", "--repo", "o/r", "--label", "yanf-digest", "--state")

    def numbers(self, state):
        r = self.run_gh(*self.LIST, state, "--json", "number", "--limit", "100")
        self.assertEqual(r.returncode, 0, r.stderr)
        return [i["number"] for i in json.loads(r.stdout)]

    def test_scripted_digest_issues(self):
        self.gh.serve_digest_issues(open=[4], closed=[2, 3])
        self.assertEqual(self.numbers("open"), [4])
        self.assertEqual(self.numbers("closed"), [2, 3])
        self.gh.serve_digest_issues()
        self.assertEqual(self.numbers("open"), [])

    def test_a_created_digest_issue_is_an_issue_and_is_served(self):
        self.gh.script_creates([ok_create(9)])
        r = self.run_gh("issue", "create", "--repo", "o/r", "--title", "YANF digest", "--body", "b",
                        "--label", "yanf-digest")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.gh.issues()[9]["labels"], {"yanf-digest"})
        self.assertEqual(self.gh.issues()[9]["title"], "YANF digest")
        self.gh.serve_digest_issues()
        self.assertEqual(self.numbers("open"), [9])
        self.gh.serve()  # the tracker's own list read doesn't answer the digest read
        self.assertEqual(self.numbers("open"), [9])

    def test_pins(self):
        self.assertEqual(self.gh.pins(), [])
        self.assertEqual(self.run_gh("issue", "pin", "9", "--repo", "o/r").returncode, 0)
        self.assertEqual(self.gh.pins(), [9])

    def test_a_failed_pin_is_still_recorded(self):
        self.gh.script_pin(code=1, stderr="GraphQL: Resource not accessible by integration (pinIssue)\n")
        r = self.run_gh("issue", "pin", "9", "--repo", "o/r")
        self.assertEqual(r.returncode, 1)
        self.assertIn("not accessible", r.stderr)
        self.assertEqual(self.gh.pins(), [9])


if __name__ == "__main__":
    unittest.main()
