"""T-108 (PRD pm-schedule R5): Anthropic token formats in the outgoing-body check and in redaction.

A scheduled pass has the owner's subscription token in its environment. `hostcli.check_body`
refuses a body holding one (`secret-in-body`) and `hostcli.redact` replaces one in what a host
prints. The shapes below are the two rules gitleaks v8.30.1 publishes (`anthropic-api-key` and
`anthropic-admin-api-key`: the prefix, 93 characters of `[a-zA-Z0-9_-]`, then `AA`), the
`sk-ant-oat01-` form of the token `claude setup-token` prints, which gitleaks has no rule for,
and the task's own case: the prefix and 20 letters and digits.

Every value is put together from parts when the module loads, so no line of this file holds a
token and no scanner reads it as a leak.
"""

import json
import unittest

import helpers  # noqa: F401  (every test module imports it: it installs the subprocess guard)
import test_secret_formats as sf  # the cases only: its test classes are not collected again
from yanf import hostcli
from yanf.errors import YanfFail

PREFIX = "sk-" + "ant-"
RUN = "a1B2c3D4e5"  # letters and digits
REDACTED = "[redacted]"
PROSE = ("the " + PREFIX + " prefix", "task-" + "ant-colony")


def gitleaks_shape(kind):
    """A value the gitleaks rule for `kind` matches: `sk-ant-<kind>-`, 93 characters, `AA`."""
    return PREFIX + kind + "-" + (RUN + "_-") * 7 + RUN[:9] + "AA"


def tokens():
    """name -> a value in one of the Anthropic formats (nothing around it)."""
    return {
        "the prefix and 20 letters and digits": PREFIX + RUN * 2,
        "an api key (gitleaks anthropic-api-key)": gitleaks_shape("api03"),
        "an admin api key (gitleaks anthropic-admin-api-key)": gitleaks_shape("admin01"),
        "an oauth token (claude setup-token)": PREFIX + "oat01-" + (RUN + "_-") * 7 + RUN,
    }


class ShapesTest(unittest.TestCase):
    """The rows are what they say they are."""

    def test_the_gitleaks_shapes_are_93_characters_then_AA_after_their_prefix(self):
        for kind in ("api03", "admin01"):
            value = gitleaks_shape(kind)
            rest = value.removeprefix(PREFIX + kind + "-")
            self.assertEqual((len(rest), rest[-2:]), (95, "AA"))
            self.assertRegex(rest, r"\A[a-zA-Z0-9_-]{93}AA\Z")

    def test_the_tasks_case_is_exactly_20_letters_and_digits(self):
        rest = tokens()["the prefix and 20 letters and digits"].removeprefix(PREFIX)
        self.assertRegex(rest, r"\A[A-Za-z0-9]{20}\Z")


class CheckBodyTest(unittest.TestCase):
    def test_each_format_is_refused_naming_the_line_and_never_the_text(self):
        for name, value in tokens().items():
            for where, body in (("alone", value), ("in a sentence", f"first\n\nthe key is {value} for now\nlast"),
                                ("in backticks", f"a\nb\n`{value}`"), ("after an equals sign", f"KEY={value}")):
                with self.subTest(name, where=where):
                    with self.assertRaises(YanfFail) as cm:
                        hostcli.check_body(body)
                    self.assertEqual((cm.exception.code, cm.exception.exit_code), ("secret-in-body", 1))
                    line = body[:body.index(value)].count("\n") + 1
                    self.assertRegex(cm.exception.message, rf"\bline {line}\b")
                    self.assertNotIn(value, cm.exception.message)
                    self.assertNotIn(value[-12:], cm.exception.message)

    def test_prose_naming_the_prefix_is_neither_refused_nor_changed(self):
        for text in (*PROSE, "\n".join(PROSE)):
            with self.subTest(text):
                self.assertEqual(hostcli.check_body(text), (text, []))


class RedactTest(unittest.TestCase):
    def test_each_format_is_replaced_in_a_hosts_output(self):
        for name, value in tokens().items():
            with self.subTest(name):
                self.assertEqual(hostcli.redact(value), REDACTED)
                self.assertEqual(hostcli.redact(f"error: bad key {value}\nretry"), f"error: bad key {REDACTED}\nretry")
                # in a host's JSON, at the start of a line: after the two characters `\n`
                reply = json.dumps({"body": f"key\n{value}", "id": 3})
                self.assertEqual(json.loads(hostcli.redact(reply)), {"body": f"key\n{REDACTED}", "id": 3})

    def test_prose_naming_the_prefix_is_not_redacted(self):
        for text in (*PROSE, json.dumps({"body": "\n".join(PROSE)})):
            with self.subTest(text):
                self.assertEqual(hostcli.redact(text), text)


class Commands:
    """Through a command that posts (`sf.CommentCase` and `sf.PostCase` say how each is run)."""

    def test_a_body_holding_each_format_is_refused_with_no_host_call_and_never_shown(self):
        for name, value in tokens().items():
            for as_json in (True, False):
                with self.subTest(name, json=as_json):
                    with sf.no_host_call(self):
                        code, text = self.run_with(f"stuck on review:\nthe key is {value}\nmore\n", *self.keyed,
                                                   as_json=as_json)
                    self.assertEqual(code, 1, text)
                    if as_json:
                        res = json.loads(text)
                        self.assertEqual([e["code"] for e in res["errors"]], ["secret-in-body"])
                        self.assertRegex(res["errors"][0]["message"], r"\bline 2\b")
                    else:
                        self.assertIn("credential-shaped text on line 2 (", text)
                    self.assertNotIn(value, text)
                    self.assertNotIn(value[-12:], text)
                    self.assertNotIn(value[-12:], self.log())
        self.assertEqual(self.calls(), [])
        self.assertEqual(self.gh.comments(self.N), [])
        self.assertNotIn(self.event, self.log())

    def test_prose_naming_the_prefix_is_sent_unchanged_with_no_warning(self):
        body = "\n".join(PROSE)
        data = self.posted(body + "\n", *self.keyed)
        self.assertEqual(data["warnings"], [])
        self.assertEqual([c["body"] for c in self.gh.comments(self.N)], [self.sent(body, keyed=True)])
        self.assertNotIn(REDACTED, json.dumps(self.calls()))

    def test_a_token_in_what_gh_prints_is_redacted_in_the_error(self):
        for name, value in tokens().items():
            with self.subTest(name):
                self.gh.fail_comments(self.N, stderr=f"gh: bad request for {value} (HTTP 400)\n")
                code, text = self.run_with("an ordinary body\n", *self.keyed)
                self.assertEqual(code, 1, text)
                self.assertEqual([e["code"] for e in json.loads(text)["errors"]], ["gh-failed"])
                self.assertIn(f"bad request for {REDACTED} (HTTP 400)", text)
                self.assertNotIn(value[-12:], text)
                self.assertNotIn(value[-12:], self.log())
        self.assertEqual(self.gh.comments(self.N), [])


class CommentTest(Commands, sf.CommentCase):
    pass


class PostTest(Commands, sf.PostCase):
    pass
