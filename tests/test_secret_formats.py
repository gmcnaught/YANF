"""T-059 (PRD pm-hardening R2, R3): the outgoing-body guard, through the two commands that post.

`yanf tracker comment` and `yanf report post` on the github tracker, against the FakeGitHub
double. The same cases run for both (the mixins below; `CommentCase` and `PostCase` say how each
command is run). Bodies go in on standard input. A refusal asserts the exit code, the error
code, that `hostcli` ran nothing and that the value is in no output and not in the log.

The pure-function rows are in test_outgoing_body.py and test_hostcli.py; the credentials come
from there, built from parts when the module loads, so no line of this file holds one.
"""

import contextlib
import io
import json
from unittest import mock

import helpers  # noqa: F401  (every test module imports it: it installs the subprocess guard)
import test_outgoing_body as rows  # the rows only: its test classes are not imported
from fake_github import GitHubTest
from yanf import cli, hostcli

DATE = "2026-12-08"
WARNING = "line {}: redacted a credential-shaped value"
HEADER_VALUE = "abc" + "123"


@contextlib.contextmanager
def no_host_call(test):
    """Fail if `hostcli` runs anything: every `gh` call and remote read goes through `_exec`."""
    with mock.patch.object(hostcli, "_exec", side_effect=AssertionError("a host CLI was run")) as run:
        yield
    test.assertEqual(run.call_count, 0)


def refused_bodies():
    """name -> (the body, the parts that must never be shown, the line the error names)."""
    tokens = rows.new_tokens()
    names = ["anthropic key", "openai key", "openai project key", "aws access key id",
             "aws temporary access key id", "google api key", *(f"slack xox{kind} token" for kind in "bpars")]
    out = {name: (f"stuck on review:\nthe key is {tokens[name]}\nmore\n", [tokens[name]], 2) for name in names}
    out["pem header (no label)"] = (f"a\nb\n{rows.pem_header()}\n", [rows.pem_header()], 3)
    out["pem block (RSA)"] = ("the key:\n" + rows.pem_block("RSA ") + "\n", [rows.pem_header("RSA "), rows.B64], 2)
    out["pgp private key block"] = (f"a\n{rows.pgp_block()}\n", [rows.pgp_header(), rows.B64], 2)
    for name, (param, value) in rows.new_query_parameters().items():
        out[f"{name} query parameter"] = (f"GET https://example.com/x?a=1&{param}{value}\n", [value], 1)
    # refused before T-059 too: a value that starts with a quote must stay refused
    out["token query parameter, quoted value"] = ('see x?token="' + rows.TAIL + '"\n', [rows.TAIL], 1)
    return out


class Case(GitHubTest):
    """What the two commands share. A subclass sets `argv` and `event`, and defines `serve`,
    `bodies`, `sent` and `keyed`."""

    def run_with(self, body, *args, as_json=True):
        """Run the command with `body` on standard input: (exit code, everything it printed)."""
        out, err = io.StringIO(), io.StringIO()
        with mock.patch("sys.stdin", io.StringIO(body)), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            code = cli.main([*self.argv, *args, *(["--json"] if as_json else []), "--root", str(self.tmp)])
        return code, out.getvalue() + err.getvalue()

    def posted(self, body, *args):
        code, text = self.run_with(body, *args)
        self.assertEqual(code, 0, text)
        return json.loads(text)["data"]

    def calls(self):
        return self.hosts.calls("gh")[self.start:]

    def log(self):
        path = self.tmp / ".yanf/log.jsonl"
        return path.read_text() if path.exists() else ""


class CommentCase(Case):
    """`yanf tracker comment T-001`, the task recorded as issue 7."""

    N = 7
    argv = ("tracker", "comment", "T-001", "--body-file", "-")
    event = "tracker-comment"
    keyed = ("--key", "stuck")

    def setUp(self):
        super().setUp()
        self.epic_with_tasks("A")
        self.ok("tracker", "record", "T-001", str(self.N))
        self.serve()
        self.start = len(self.hosts.calls("gh"))

    def serve(self, extra=()):
        self.gh.serve_comments(self.N, extra=extra)

    def sent(self, text, keyed=False):
        return ("<!-- yanf-note:stuck -->\n" if keyed else "") + text


class PostCase(Case):
    """`yanf report post --date 2026-12-08`, with issue 4 the open digest issue."""

    N = 4
    argv = ("report", "post", "--body-file", "-", "--date", DATE)
    event = "report-post"
    keyed = ()  # every post is found again by its date marker

    def setUp(self):
        super().setUp()
        self.serve()
        self.start = len(self.hosts.calls("gh"))

    def serve(self, extra=()):
        self.gh.serve_digest_issues(open=[self.N], closed=[])
        self.gh.serve_comments(self.N, extra=extra)

    def sent(self, text, keyed=False):
        return f"<!-- yanf-digest:{DATE} -->\n" + text


class RefusedRows:
    """Each new format exits 1 with `secret-in-body`, makes no host call and is never shown."""

    def test_each_new_format_is_refused_with_no_host_call_and_never_shown(self):
        bodies = refused_bodies()
        for name, (body, hidden, line) in bodies.items():
            with self.subTest(name):
                with no_host_call(self):
                    code, text = self.run_with(body)
                self.assertEqual(code, 1, text)
                res = json.loads(text)
                self.assertEqual((res["ok"], res["data"]), (False, None))
                self.assertEqual([e["code"] for e in res["errors"]], ["secret-in-body"])
                self.assertRegex(res["errors"][0]["message"], rf"\bline {line}\b")
                for part in hidden:
                    self.assertNotIn(part, text)
                    self.assertNotIn(part, self.log())
        # The text output prints the same error, which carries line numbers and nothing of the
        # body whatever the format; so one run, with every format in the body, a line each.
        with self.subTest("text output"):
            lines = [body.splitlines()[line - 1] for body, _, line in bodies.values()]
            with no_host_call(self):
                code, text = self.run_with("\n".join(lines) + "\n", as_json=False)
            self.assertEqual(code, 1, text)
            self.assertIn("credential-shaped text", text)
            every = ", ".join(str(n) for n in range(1, len(lines)))
            self.assertIn(f"on lines {every} and {len(lines)} (", text)  # each line, and no other
            for _, hidden, _ in bodies.values():
                for part in hidden[:1]:
                    self.assertNotIn(part, text)
                    self.assertNotIn(part, self.log())
        self.assertEqual(self.calls(), [])
        self.assertEqual(self.gh.comments(self.N), [])
        self.assertNotIn(self.event, self.log())


class SentRows:
    """What is sent, and what a stranger's comment or a longer redacted body does to a post."""

    def bodies(self):
        return [c["body"] for c in self.gh.comments(self.N)]

    def test_text_near_a_format_is_sent_unchanged_with_no_warning(self):
        body = "\n".join(rows.ORDINARY)
        for phrase in ("task-sk-01", "AKIAH", "risk-averse", rows.PR_URL, "the secret is to split the task",
                       "?secretary=1", "yanf/sk-rotate-anthropic-key-handling/T-061",
                       "tests/sk-proj-fixture-generator-helper.py", "sk-learn-pipeline-refactor-notes"):
            self.assertIn(phrase, body)
        data = self.posted(body + "\n")
        self.assertEqual(data["warnings"], [])
        self.assertEqual(self.bodies(), [self.sent(body)])
        self.assertNotIn("[redacted]", json.dumps(self.calls()))

    def test_a_quoted_header_value_is_sent_redacted_with_a_warning_naming_its_line(self):
        body = (f'the request had\n"Authorization": "Bearer {HEADER_VALUE}"\nand then\n'
                f"'Authorization': 'Bearer {HEADER_VALUE}'\n")
        code, text = self.run_with(body, *self.keyed)
        self.assertEqual(code, 0, text)
        sent = ('the request had\n"Authorization": "Bearer [redacted]"\nand then\n'
                "'Authorization': 'Bearer [redacted]'")
        self.assertEqual(self.bodies(), [self.sent(sent, keyed=True)])
        self.assertEqual(json.loads(text)["data"]["warnings"], [WARNING.format(2), WARNING.format(4)])
        self.assertNotIn(HEADER_VALUE, text)
        self.assertNotIn(HEADER_VALUE, json.dumps(self.hosts.calls("gh")))
        self.assertNotIn(HEADER_VALUE, self.log())

    def test_a_strangers_comment_holding_a_secret_parameter_before_ours_still_gives_updated(self):
        first = self.posted("first draft", *self.keyed)
        self.assertEqual(first["action"], "created")
        theirs = ("see https://example.com/?secret=abcdefgh", "see https://example.com/?token=x",
                  '"Authorization": "Bearer x"', rows.pem_header("RSA "))
        # ids 3 to 6: all listed before the comment we added
        self.serve(extra=[{"id": 3 + i, "body": body} for i, body in enumerate(theirs)])
        data = self.posted("second draft", *self.keyed)
        self.assertEqual((data["action"], data["url"]), ("updated", first["url"]))
        self.assertEqual(data["warnings"], [])
        self.assertEqual(self.bodies(), [self.sent("second draft", keyed=True)])

    def test_a_body_that_redaction_takes_over_the_limit_is_refused_with_no_host_call(self):
        lines = ["Authorization: Bearer x"] * 100
        body = "\n".join(lines + ["y" * (59_990 - len("\n".join(lines)) - 1)])
        self.assertEqual(len(body), 59_990)  # under both limits as given
        with no_host_call(self):
            code, text = self.run_with(body)
        self.assertEqual(code, 1, text[:300])
        self.assertEqual([e["code"] for e in json.loads(text)["errors"]], ["body-too-long"])
        self.assertIn("60,890", text)
        self.assertNotIn("Bearer", text)
        self.assertEqual(self.calls(), [])
        self.assertEqual(self.bodies(), [])
        self.assertNotIn(self.event, self.log())


class CommentRefusedTest(RefusedRows, CommentCase):
    pass


class PostRefusedTest(RefusedRows, PostCase):
    pass


class CommentSentTest(SentRows, CommentCase):
    pass


class PostSentTest(SentRows, PostCase):
    pass


if __name__ == "__main__":
    import unittest

    unittest.main()
