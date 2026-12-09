"""T-108 (PRD pm-schedule R5): `[tracker] account_id`, the GitHub user id of the account that posts.

A scheduled pass runs with the workflow's token, an installation token, which can't read
`gh api user` (a 403). `account_id` says whose comments are ours for that token, and it is never
taken on trust past what the token allows (a repository admin's token may edit anyone's comment):

- a person's token (`gh api user` answers): `account_id` must equal the id it answered, or the
  command exits 2 `config` naming both, and nothing is written;
- an installation token: `account_id` must be the id of `github-actions[bot]` on github.com, and
  the token must be the workflow's own (`GITHUB_ACTIONS` is `true` and the token `gh` uses,
  `GH_TOKEN` then `GITHUB_TOKEN`, equals `GITHUB_TOKEN`: any GitHub App's token gets the same
  403), or the command exits 2 `config`, and nothing is written;
- any other failure of `gh api user`: `gh-failed`, as when it is unset;
- a value that isn't a positive integer: exit 2 `config` with no `gh` call at all.
After a create, a reply whose `user.id` isn't the id in use adds a warning. An edit's reply
names the comment's first author whoever edited it, so it is not compared.

The cases run against the FakeGitHub double: no network, and nothing read from the machine's git
identity (the ids are the double's). The bases are the comment and post cases of
test_tracker_comment.py and test_report_post.py, imported as modules so their test classes are
not collected a second time.
"""

import json
import os
import secrets
from unittest import mock

import helpers  # noqa: F401  (every test module imports it: it installs the subprocess guard)
import test_report_post as rp
import test_tracker_comment as tc
from yanf import hooks
from yanf.config import Config
from yanf.trackers import github

DATE = rp.DATE
FORBIDDEN = "gh: Resource not accessible by integration (HTTP 403)\n"  # `gh api user`, installation token
OWNER = 7  # the double's own account: a person, here the repository's owner
OTHER = 41  # some other account's id
BOT = 41898282  # github-actions[bot] on github.com; written out, so a changed constant fails here
IGNORED = "ignored {} comment(s) by other accounts carrying this marker"
HOST = ["--hostname", "ghe.example.com"]
DENIED = "yanf gate approve prd/login"  # a Bash command the hook denies whatever yanf.toml's tracker says
ACCOUNT_CALL = ["api", "user"]
# Stand-ins for tokens, made at run time and shaped like no real one: the workflow's own
# (`GITHUB_TOKEN` in Actions) and another GitHub App's installation token.
WORKFLOW_TOKEN = "workflow-" + secrets.token_hex(8)
OTHER_APP_TOKEN = "other-app-" + secrets.token_hex(8)

# name -> `environment`'s arguments: an installation token that isn't the workflow's own.
# Each gets the same 403 from `gh api user` as the workflow's token does.
NOT_THE_WORKFLOWS = {
    "another App's token in GH_TOKEN, which gh uses first": {"gh_token": OTHER_APP_TOKEN},
    "another App's token in GH_TOKEN and no GITHUB_TOKEN": {"gh_token": OTHER_APP_TOKEN, "github_token": None},
    "no token in the environment (gh's stored one)": {"github_token": None},
    "empty tokens": {"github_token": "", "gh_token": ""},
    "outside Actions": {"actions": None},
    "outside Actions, GH_TOKEN the same": {"actions": None, "gh_token": WORKFLOW_TOKEN},
    "GITHUB_ACTIONS false": {"actions": "false"},
    "GITHUB_ACTIONS another word": {"actions": "1"},
}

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

    def environment(self, actions=None, github_token=None, gh_token=None):
        """Set the three variables that say whose token `gh` uses, for the rest of the test
        (None: unset). The machine's own values, a CI runner's included, never reach a case."""
        patcher = mock.patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        for name, value in (("GITHUB_ACTIONS", actions), ("GITHUB_TOKEN", github_token), ("GH_TOKEN", gh_token)):
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value

    def configure(self, value=None, token="installation", **env):
        """Set `account_id` and the token `gh` holds: `"person"` (`gh api user` answers the
        double's account, OWNER; not in Actions, no token in the environment) or
        `"installation"` (it gets the 403; what the double then adds is written by BOT, as
        the workflow's token would). An installation token is the workflow's own unless
        `env` says otherwise (`environment`'s arguments): in Actions, `GITHUB_TOKEN` set,
        no `GH_TOKEN`."""
        self.set_tracker(table(value))
        if token == "person":
            self.environment(**env)
            self.gh.serve_account(id=OWNER)
        else:
            self.environment(**{"actions": "true", "github_token": WORKFLOW_TOKEN, **env})
            self.gh.fail_account(FORBIDDEN)
            self.gh.account_id = BOT

    def account_calls(self):
        return [c for c in self.calls() if c[:2] == ACCOUNT_CALL]

    def writes_made(self):
        return [c for c in self.calls() if "POST" in c or "PATCH" in c or c[:2] == ["issue", "create"]]

    def done(self, text):
        code, res = self.run_keyed(text)
        self.assertEqual(code, 0, res["errors"])
        return res["data"]

    def refused(self, code, error):
        """The command fails with `error`, having asked for the account and nothing else."""
        got, res = self.run_keyed("new")
        self.assertEqual((got, [e["code"] for e in res["errors"]]), (code, [error]), res)
        self.assertEqual((res["ok"], res["data"]), (False, None))
        self.assertEqual(self.calls(), [ACCOUNT_CALL])
        return res["errors"][0]["message"]

    def script_reply(self, path, author):
        """Answer the write at `path` with a comment whose `user.id` is `author`."""
        reply = {"id": 5, "html_url": self.gh.comment_url(self.N, 5), "user": {"login": "someone", "id": author}}
        self.hosts.script("gh", ["api", f"{self.gh.api}/{path}"], stdout=json.dumps(reply))

    # -- a person's token -----------------------------------------------------------

    def test_a_persons_token_with_its_own_id_posts_as_before(self):
        self.configure(OWNER, token="person")
        self.serve()
        first = self.done("first")
        self.assertEqual(first["action"], "created")
        self.assertEqual(self.calls()[0], ACCOUNT_CALL)  # read first, and checked against the setting
        self.assertEqual(len(self.account_calls()), 1)
        self.serve()
        second = self.done("second")
        self.assertEqual((second["action"], second["url"]), ("updated", first["url"]))
        self.assertEqual(second["warnings"], [])
        self.assertEqual(self.bodies(self.N), [self.sent("second")])

    def test_a_persons_token_edits_its_own_marker_comment_and_counts_any_other(self):
        self.configure(OWNER, token="person")
        self.serve(extra=[{"id": 899, "body": "unrelated"},
                          {"id": 900, "body": self.sent("theirs"), "author": "octocat", "author_id": OTHER},
                          {"id": 901, "body": self.sent("old"), "author_id": OWNER},
                          {"id": 902, "body": self.sent("the bot's"), "author_id": BOT}])
        data = self.done("new")
        self.assertEqual(self.writes_made(), [self.edit(901, self.sent("new"))])
        self.assertEqual((data["action"], data["warnings"]), ("updated", [IGNORED.format(2)]))

    def test_a_persons_token_with_another_id_is_refused_and_the_error_names_both(self):
        for name, value in (("another person's id", OTHER), ("the bot's id", BOT)):
            with self.subTest(name):
                self.configure(value, token="person")
                # a marker comment by the configured id: the owner's token could edit it
                self.serve(extra=[{"id": 901, "body": self.sent("old"), "author_id": value}])
                before = rp.state(self.tmp)
                message = self.refused(2, "config")
                self.assertIn(f"account_id in yanf.toml is {value},", message)
                self.assertIn(f"authenticated as account {OWNER};", message)
                self.assertEqual(self.bodies(self.N), [])
                self.assertEqual(rp.state(self.tmp), before)

    # -- the workflow's installation token ------------------------------------------

    def test_an_installation_token_with_the_bots_id_is_accepted(self):
        self.configure(BOT)
        self.serve()
        first = self.done("first")
        self.assertEqual(first["action"], "created")
        self.assertEqual(self.calls()[0], ACCOUNT_CALL)
        self.serve()
        second = self.done("second")
        self.assertEqual((second["action"], second["url"]), ("updated", first["url"]))  # the double wrote it as BOT
        self.assertEqual(second["warnings"], [])
        self.assertEqual(self.bodies(self.N), [self.sent("second")])

    def test_an_installation_token_edits_the_bots_marker_comment_and_counts_any_other(self):
        self.configure(BOT)
        self.serve(extra=[{"id": 899, "body": "unrelated"},
                          {"id": 900, "body": self.sent("the owner's"), "author_id": OWNER},
                          {"id": 901, "body": self.sent("old"), "author_id": BOT},
                          {"id": 902, "body": self.sent("theirs too")}])
        data = self.done("new")
        self.assertEqual(self.writes_made(), [self.edit(901, self.sent("new"))])
        self.assertEqual((data["action"], data["warnings"]), ("updated", [IGNORED.format(2)]))

    def test_an_installation_token_with_no_comment_by_the_bot_adds_one_and_leaves_the_owners(self):
        self.configure(BOT)
        self.serve(extra=[{"id": 900, "body": self.sent("the owner's"), "author_id": OWNER}])
        data = self.done("new")
        self.assertEqual(self.writes_made(), [self.add(self.sent("new"))])
        self.assertEqual((data["action"], data["warnings"]), ("created", [IGNORED.format(1)]))

    def test_an_installation_token_with_the_owners_id_is_refused(self):
        for name, value in (("the owner's id", OWNER), ("another id", OTHER), ("one off the bot's", BOT + 1)):
            with self.subTest(name):
                self.configure(value)
                # the owner's marker comment: what the setting would have had the pass edit
                self.serve(extra=[{"id": 901, "body": self.sent("the owner's"), "author_id": value}])
                before = rp.state(self.tmp)
                message = self.refused(2, "config")
                self.assertIn(f"account_id in yanf.toml is {value},", message)
                self.assertIn(f"only when it is {BOT},", message)
                self.assertEqual(self.bodies(self.N), [])
                self.assertEqual(rp.state(self.tmp), before)

    def test_an_installation_token_that_is_not_the_workflows_is_refused_even_with_the_bots_id(self):
        for name, env in NOT_THE_WORKFLOWS.items():
            with self.subTest(name):
                self.configure(BOT, **env)
                # the bot's marker comment: what another App's token would have had the pass edit
                self.serve(extra=[{"id": 901, "body": self.sent("the bot's"), "author_id": BOT}])
                before = rp.state(self.tmp)
                got, res = self.run_keyed("new")
                self.assertEqual((got, [e["code"] for e in res["errors"]]), (2, ["config"]), res)
                self.assertEqual((res["ok"], res["data"]), (False, None))
                self.assertEqual(self.calls(), [ACCOUNT_CALL])
                self.assertIn("GITHUB_TOKEN", res["errors"][0]["message"])
                for token in (WORKFLOW_TOKEN, OTHER_APP_TOKEN):
                    self.assertNotIn(token, json.dumps(res))
                self.assertEqual(self.bodies(self.N), [])
                self.assertEqual(rp.state(self.tmp), before)

    def test_the_workflows_token_named_in_gh_token_too_is_accepted(self):
        self.configure(BOT, gh_token=WORKFLOW_TOKEN)
        self.serve(extra=[{"id": 901, "body": self.sent("old"), "author_id": BOT}])
        data = self.done("new")
        self.assertEqual(self.writes_made(), [self.edit(901, self.sent("new"))])
        self.assertEqual((data["action"], data["warnings"]), ("updated", []))

    def test_a_persons_token_in_actions_is_checked_as_a_persons(self):
        # `gh api user` answered, so the environment isn't what decides
        self.configure(OWNER, token="person", actions="true", github_token=WORKFLOW_TOKEN, gh_token=OTHER_APP_TOKEN)
        self.serve(extra=[{"id": 901, "body": self.sent("old"), "author_id": OWNER}])
        self.assertEqual(self.done("new")["action"], "updated")

    def test_an_installation_token_on_another_host_is_refused_even_with_the_bots_id(self):
        self.configure(BOT)  # github.com's id: another host numbers its own accounts
        remote = github.Remote("ghe.example.com", "o", "r")
        with mock.patch.object(github.GitHubTracker, "remote", return_value=remote):
            self.serve()
            code, res = self.run_keyed("new")
        self.assertEqual((code, [e["code"] for e in res["errors"]]), (2, ["config"]))
        self.assertEqual(self.calls(), [[*ACCOUNT_CALL, *HOST]])

    def test_another_failure_of_the_account_read_is_not_taken_for_an_installation_token(self):
        failures = {"a server error": "gh: Server Error (HTTP 500)\n",
                    "a 403 that isn't the installation token's": "gh: Forbidden (HTTP 403)\n",
                    "the message without the 403": "gh: Resource not accessible by integration (HTTP 404)\n"}
        for name, stderr in failures.items():
            with self.subTest(name):
                self.configure(BOT)
                self.gh.fail_account(stderr)
                self.serve(extra=[{"id": 901, "body": self.sent("old"), "author_id": BOT}])
                message = self.refused(1, "gh-failed")
                self.assertIn("account_id", message)

    # -- after the write ------------------------------------------------------------

    def test_a_created_comment_by_another_account_than_the_one_in_use_is_warned_of(self):
        self.configure(BOT)
        self.serve()
        self.script_reply(f"issues/{self.N}/comments", OWNER)
        data = self.done("new")
        self.assertEqual(data["action"], "created")
        self.assertEqual(len(data["warnings"]), 1, data["warnings"])
        self.assertIn(f"written as account {OWNER}, not {BOT},", data["warnings"][0])

    def test_an_edit_warns_of_nothing_its_reply_names_the_comments_first_author(self):
        # GitHub's reply to an edit carries the comment's original author, whoever edited it:
        # here the account in use, since only its own comments are edited
        self.configure(OWNER, token="person")
        self.serve(extra=[{"id": 901, "body": self.sent("old"), "author_id": OWNER}])
        self.script_reply("issues/comments/901", OWNER)
        data = self.done("new")
        self.assertEqual((data["action"], data["warnings"]), ("updated", []))

    def test_a_reply_by_the_account_in_use_warns_of_nothing(self):
        self.configure(BOT)
        self.serve()
        self.script_reply(f"issues/{self.N}/comments", BOT)
        self.assertEqual(self.done("new")["warnings"], [])

    def test_unset_a_reply_by_another_account_is_warned_of_too(self):
        self.set_tracker(table())
        self.gh.serve_account(id=OWNER)
        self.serve()
        self.script_reply(f"issues/{self.N}/comments", OTHER)
        self.assertIn(f"written as account {OTHER}, not {OWNER},", self.done("new")["warnings"][0])

    # -- a value that isn't a positive integer --------------------------------------

    def test_a_value_that_is_not_a_positive_integer_exits_2_config_with_no_gh_call(self):
        for name, value in BAD_VALUES.items():
            for token in ("person", "installation"):
                with self.subTest(name, token=token):
                    self.configure(value, token=token)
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

    # -- unset ----------------------------------------------------------------------

    def test_unset_the_account_is_read_first_as_before(self):
        for name, toml in (("the string form", 'tracker = "github"'), ("the table form", table())):
            with self.subTest(name):
                self.set_tracker(toml)
                self.gh.serve_account(id=OWNER)
                self.serve()
                self.done("new")
                self.assertEqual(self.calls()[0], ACCOUNT_CALL)
                self.assertEqual(len(self.account_calls()), 1)

    def test_unset_an_installation_tokens_403_is_still_gh_failed(self):
        self.configure()
        self.serve()
        message = self.refused(1, "gh-failed")
        self.assertIn(str(BOT), message)  # the id to set for the workflow's token

    # -- another host ---------------------------------------------------------------

    def test_on_another_host_every_call_still_carries_the_hostname(self):
        self.configure(OWNER, token="person")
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


class CommentAccountIdTest(AccountIdMixin, tc.CommentCase):
    """`yanf tracker comment T-001 --key stuck`, the task recorded as issue 7."""

    N = tc.ISSUE
    CALLS = 3  # the account, the comment list, then the write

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

    def test_the_calls_are_the_account_the_list_read_and_the_write_only(self):
        for token, value in (("person", OWNER), ("installation", BOT)):
            with self.subTest(token):
                self.configure(value, token=token)
                self.serve()
                self.done("first")
                self.assertEqual(self.calls()[:2], [ACCOUNT_CALL, self.page_call(1)])
                self.assertEqual(len(self.calls()), 3)
                self.assertEqual(len(self.writes_made()), 1)

    def test_a_comment_without_a_key_never_reads_the_setting(self):
        self.configure('"x"')
        self.serve()
        data = self.commented("no key")
        self.assertEqual(self.calls(), [self.add_call("no key")])
        self.assertEqual(data["action"], "created")

    def test_a_comment_without_a_key_compares_no_author(self):
        self.configure(BOT)
        self.serve()
        self.script_reply(f"issues/{self.N}/comments", OTHER)  # no account is read, so none to compare with
        self.assertEqual(self.commented("no key")["warnings"], [])


class PostAccountIdTest(AccountIdMixin, rp.DigestCase):
    """`yanf report post --date 2026-12-08`, with issue 4 the open digest issue."""

    N = 4
    CALLS = 4  # the account, the digest issues, the comment list, then the write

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

    def test_the_calls_are_the_account_the_issue_list_the_comment_list_and_the_write_only(self):
        self.configure(BOT)
        self.serve()
        self.done("first")
        self.assertEqual(self.calls(), [ACCOUNT_CALL, rp.LIST_CALL, rp.page_call(1, self.N),
                                        self.add(self.sent("first"))])

    def test_a_bad_value_creates_no_digest_issue_label_or_pin(self):
        self.configure("0")
        self.gh.serve_digest_issues(open=[], closed=[])
        self.mark()
        code, res = self.run_keyed("new")
        self.assertEqual((code, [e["code"] for e in res["errors"]]), (2, ["config"]))
        self.assertEqual(self.calls(), [])
        self.assertEqual(self.gh.pins(), [])

    def test_a_refused_id_creates_no_digest_issue_label_or_pin(self):
        for name, value, token, env in (
                ("the owner's id, an installation token", OWNER, "installation", {}),
                ("the bot's id, a person's token", BOT, "person", {}),
                ("the bot's id, another App's token", BOT, "installation", {"gh_token": OTHER_APP_TOKEN}),
                ("the bot's id, outside Actions", BOT, "installation", {"actions": None})):
            with self.subTest(name):
                self.configure(value, token=token, **env)
                self.gh.serve_digest_issues(open=[], closed=[])
                self.mark()
                self.refused(2, "config")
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
