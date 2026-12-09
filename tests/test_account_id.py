"""T-108 (PRD pm-schedule R5): `[tracker] account_id`, the GitHub user id of the account that posts.

A scheduled pass runs with the workflow's token, which can't read `gh api user` (a 403). With
`account_id` set, `GitHubTracker._account_id` returns it and that call is never made; the two
callers (`yanf tracker comment --key` and `yanf report post`) then decide whose marker comment
is ours by that id. A value that isn't a positive integer exits 2 `config` with no `gh` call.

The cases run against the FakeGitHub double. In most of them `gh api user` is scripted to fail
the way it does for an installation token, so a call that was made anyway would fail the test.
The bases are the comment and post cases of test_tracker_comment.py and test_report_post.py,
imported as modules so their test classes are not collected a second time.
"""

import json
from unittest import mock

import helpers  # noqa: F401  (every test module imports it: it installs the subprocess guard)
import test_report_post as rp
import test_tracker_comment as tc
from yanf import hooks
from yanf.config import Config
from yanf.trackers import github

DATE = rp.DATE
FORBIDDEN = "gh: Resource not accessible by integration (HTTP 403)\n"
OURS = 41  # the configured id; the fake's own account stays 7, so a comment by 7 is a stranger's here
IGNORED = "ignored {} comment(s) by other accounts carrying this marker"
HOST = ["--hostname", "ghe.example.com"]
DENIED = "yanf gate approve prd/login"  # a Bash command the hook denies whatever yanf.toml's tracker says

# name -> the TOML value: none is a positive integer
BAD_VALUES = {
    "a word": '"x"',
    "a number in quotes": '"7"',
    "a negative number": "-1",
    "zero": "0",
    "a float": "1.5",
    "true": "true",
    "an array": "[7]",
    "a table": "{ id = 7 }",
}


def table(value=None):
    """The `[tracker]` table for the github tracker, with `account_id = <value>` when given."""
    return '[tracker]\ntype = "github"\n' + ("" if value is None else f"account_id = {value}\n")


class AccountIdMixin:
    """What the comment and post cases share. A subclass defines `run_keyed(text)` (run the
    command, return `(exit code, parsed JSON)`) and `serve(extra=())` (script the next run's
    reads, and forget the calls made so far)."""

    def configure(self, value=None, account_read=False):
        self.set_tracker(table(value))
        if not account_read:
            self.gh.fail_account(FORBIDDEN)

    def account_calls(self):
        return [c for c in self.hosts.calls("gh") if c[:2] == ["api", "user"]]

    def writes_made(self):
        return [c for c in self.calls() if "POST" in c or "PATCH" in c or c[:2] == ["issue", "create"]]

    def done(self, text):
        code, res = self.run_keyed(text)
        self.assertEqual(code, 0, res["errors"])
        return res["data"]

    def test_the_configured_id_is_used_and_the_account_is_never_read(self):
        self.configure(7)
        self.serve()
        first = self.done("first")
        self.assertEqual(first["action"], "created")
        self.serve()
        second = self.done("second")
        self.assertEqual((second["action"], second["url"]), ("updated", first["url"]))  # ours: the fake's id is 7
        self.assertEqual(second["warnings"], [])
        self.assertEqual(self.bodies(self.N), [self.sent("second")])
        self.assertEqual(self.account_calls(), [])

    def test_a_marker_comment_by_the_configured_id_is_edited_and_any_other_is_counted(self):
        self.configure(OURS)
        self.serve(extra=[{"id": 899, "body": "unrelated"},
                          {"id": 900, "body": self.sent("theirs"), "author": "octocat", "author_id": 7},
                          {"id": 901, "body": self.sent("old"), "author_id": OURS},
                          {"id": 902, "body": self.sent("theirs too")}])
        data = self.done("new")
        self.assertEqual(self.writes_made(), [self.edit(901, self.sent("new"))])
        self.assertEqual((data["action"], data["warnings"]), ("updated", [IGNORED.format(2)]))
        self.assertEqual(self.account_calls(), [])

    def test_with_none_by_the_configured_id_a_comment_is_added_and_the_others_left_alone(self):
        self.configure(OURS)
        self.serve(extra=[{"id": 900, "body": self.sent("by the fake's own account"), "author_id": 7}])
        data = self.done("new")
        self.assertEqual(self.writes_made(), [self.add(self.sent("new"))])
        self.assertEqual((data["action"], data["warnings"]), ("created", [IGNORED.format(1)]))
        self.assertEqual(self.account_calls(), [])

    def test_a_value_that_is_not_a_positive_integer_exits_2_config_with_no_gh_call(self):
        for name, value in BAD_VALUES.items():
            with self.subTest(name):
                self.configure(value)
                self.serve()
                before = rp.state(self.tmp)
                code, res = self.run_keyed("new")
                self.assertEqual(code, 2, res)
                self.assertEqual((res["ok"], res["data"]), (False, None))
                self.assertEqual([e["code"] for e in res["errors"]], ["config"])
                self.assertIn("account_id", res["errors"][0]["message"])
                self.assertEqual(self.calls(), [])
                self.assertEqual(self.bodies(self.N), [])
                self.assertEqual(rp.state(self.tmp), before)

    def test_the_error_names_the_setting_and_never_the_value(self):
        self.configure('"UNIQUE-VALUE-108"')
        self.serve()
        code, res = self.run_keyed("new")
        self.assertEqual(code, 2, res)
        self.assertNotIn("UNIQUE-VALUE-108", json.dumps(res))

    def test_unset_the_account_is_read_first_as_before(self):
        for name, toml in (("the string form", 'tracker = "github"'), ("the table form", table())):
            with self.subTest(name):
                self.set_tracker(toml)
                self.gh.serve_account()
                self.serve()
                self.done("new")
                self.assertEqual(self.calls()[0], ["api", "user"])
                self.assertEqual(len([c for c in self.calls() if c[:2] == ["api", "user"]]), 1)

    def test_unset_an_installation_tokens_403_is_still_gh_failed(self):
        self.configure()
        self.serve()
        code, res = self.run_keyed("new")
        self.assertEqual((code, [e["code"] for e in res["errors"]]), (1, ["gh-failed"]))
        self.assertEqual(self.writes_made(), [])

    def test_on_another_host_every_call_still_carries_the_hostname(self):
        self.configure(7)
        remote = github.Remote("ghe.example.com", "o", "r")
        with mock.patch.object(github.GitHubTracker, "remote", return_value=remote):
            self.serve()
            self.done("one")
            first = self.calls()
            self.serve()
            self.done("two")
            second = self.calls()
        self.assertEqual(len(first), self.CALLS)
        self.assertEqual(len(second), self.CALLS)
        for call in (*first, *second):
            if call[0] == "api":  # `gh issue list --repo ghe.example.com/o/r` names the host in --repo
                self.assertEqual(call[2:4], HOST, call)
            else:
                self.assertIn("ghe.example.com/o/r", call)
        self.assertEqual(self.bodies(self.N), [self.sent("two")])
        self.assertEqual(self.account_calls(), [])


class CommentAccountIdTest(AccountIdMixin, tc.CommentCase):
    """`yanf tracker comment T-001 --key stuck`, the task recorded as issue 7."""

    N = tc.ISSUE
    CALLS = 2  # the comment list, then the write

    def serve(self, extra=()):
        self.gh.serve_comments(self.N, extra=extra)
        self.mark()

    def run_keyed(self, text):
        return self.comment(text, "--key", "stuck")

    def sent(self, text):
        return tc.marker("stuck") + "\n" + text

    def add(self, text):
        return self.add_call(text)

    def edit(self, cid, text):
        return self.edit_call(cid, text)

    def bodies(self, n=tc.ISSUE):
        return [c["body"] for c in self.gh.comments(n)]

    def test_the_calls_are_the_list_read_and_the_write_only(self):
        self.configure(7)
        self.serve()
        self.done("first")
        self.assertEqual(self.calls(), [self.page_call(1), self.add_call(self.sent("first"))])
        self.serve()
        self.done("second")
        self.assertEqual(self.calls(), [self.page_call(1), self.edit_call(7001, self.sent("second"))])

    def test_a_comment_without_a_key_never_reads_the_setting(self):
        self.configure('"x"')
        self.serve()
        data = self.commented("no key")
        self.assertEqual(self.calls(), [self.add_call("no key")])
        self.assertEqual(data["action"], "created")


class PostAccountIdTest(AccountIdMixin, rp.DigestCase):
    """`yanf report post --date 2026-12-08`, with issue 4 the open digest issue."""

    N = 4
    CALLS = 3  # the digest issues, the comment list, then the write

    def serve(self, extra=()):
        self.gh.serve_digest_issues(open=[self.N], closed=[])
        # the same read on the other host (the fake answers for github.com's spellings only)
        self.hosts.script("gh", ["issue", "list", "--repo", "ghe.example.com/o/r"],
                          stdout=json.dumps([{"number": self.N}]))
        self.gh.serve_comments(self.N, extra=extra)
        self.mark()

    def run_keyed(self, text):
        return self.post(text)

    def sent(self, text):
        return rp.marker() + "\n" + text

    def add(self, text):
        return rp.add_call(text, self.N)

    def edit(self, cid, text):
        return rp.edit_call(cid, text)

    def test_the_calls_are_the_issue_list_the_comment_list_and_the_write_only(self):
        self.configure(7)
        self.serve()
        self.done("first")
        self.assertEqual(self.calls(), [rp.LIST_CALL, rp.page_call(1, self.N), self.add(self.sent("first"))])

    def test_a_bad_value_creates_no_digest_issue_label_or_pin(self):
        self.configure("0")
        self.gh.serve_digest_issues(open=[], closed=[])
        self.mark()
        code, res = self.run_keyed("new")
        self.assertEqual((code, [e["code"] for e in res["errors"]]), (2, ["config"]))
        self.assertEqual(self.calls(), [])
        self.assertEqual(self.gh.pins(), [])


class ConfigAndHookTest(rp.DigestCase):
    """A bad `account_id` is the tracker's to refuse: the configuration still loads, and the
    hook, which loads it for every tool call, still denies what it denied."""

    def denied(self):
        payload = {"hook_event_name": "PreToolUse", "cwd": str(self.tmp), "tool_name": "Bash",
                   "tool_input": {"command": DENIED}}
        out, code = hooks.handle("pre-tool-use", payload)
        self.assertEqual(code, 0)
        return bool(out) and out["hookSpecificOutput"]["permissionDecision"] == "deny"

    def test_each_bad_value_loads_and_the_hook_still_denies(self):
        self.assertTrue(self.denied())  # today's answer, with no account_id
        for name, value in {**BAD_VALUES, "a good value": "7"}.items():
            with self.subTest(name):
                self.set_tracker(table(value))
                config = Config.load(self.tmp)
                self.assertEqual(config.tracker, "github")
                self.assertIn("account_id", config.tracker_settings)
                self.assertEqual(config.tracker_ignored_keys, [])
                self.assertTrue(self.denied())
        self.assertEqual(self.calls(), [])
