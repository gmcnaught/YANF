"""T-052: the outgoing-body guard, as pure functions (PRD pm-digest R2 and the size limit).

`hostcli.check_body` refuses a body holding a token, a URL with userinfo or a token query
parameter, and redacts the two looser patterns with a warning. `common.outgoing_body` trims,
refuses an empty or oversized body, then runs that check. Nothing here runs a command or a
subprocess. The secrets below are built from parts, so no scanner reads this file as a leak.
"""

import unittest

import helpers  # noqa: F401  (every test module imports it: it installs the subprocess guard)
from yanf import hostcli
from yanf.errors import YanfError, YanfFail
from yanf.trackers import common, github

TAIL = "a1B2c3D4e5F6g7H8"
PR_URL = "https://github.com/o/r/pull/5"

# name -> (the line holding it, the secret part that must never be shown)
STRICT = {
    "github token": ("token " + "ghp_" + TAIL, "ghp_" + TAIL),
    "fine-grained token": ("see " + "github_pat_" + TAIL + ".", "github_pat_" + TAIL),
    "gitlab token": ("glpat-" + TAIL, "glpat-" + TAIL),
    "url with user and password": ("clone https://deploy:" + "hunter2pw" + "@example.com/o/r.git", "hunter2pw"),
    "url with a user only": ("ssh://git@host/x", "git@"),
    "token query parameter": ("GET https://example.com/api?token=" + TAIL, TAIL),
    "access_token query parameter": ("https://example.com/x?a=1&access_token=" + TAIL + "&b=2", TAIL),
    "password query parameter": ("https://example.com/x?password=" + "hunter2pw", "hunter2pw"),
}

# name -> (the line, the secret part, the line as it is sent)
LOOSE = {
    "authorization bearer": ("Authorization: Bearer " + "abc123def456", "abc123def456",
                             "Authorization: Bearer [redacted]"),
    "authorization basic": ("authorization: basic " + "dXNlcjpwYXNz", "dXNlcjpwYXNz",
                            "authorization: basic [redacted]"),
    "private-token header": ("PRIVATE-TOKEN: " + "abc123def456", "abc123def456", "PRIVATE-TOKEN: [redacted]"),
    "bare user:secret@host": ("push to deploy:" + "correcthorsebattery" + "@example.com", "correcthorsebattery",
                              "push to [redacted]@example.com"),
    "known token user": ("oauth2:" + "S3" + "@example.com", "oauth2:S3", "[redacted]@example.com"),
    "prose the pattern takes for one": ("reviewer:principal-reviewer@yanf-sdlc", "principal-reviewer",
                                        "[redacted]@yanf-sdlc"),
}

UNTOUCHED = (
    "git@host:o/r",  # the scp form of a remote
    "git@github.com:o/r.git",
    PR_URL,
    "mail bob@example.com about it",
    "Note:bob@example.com",  # a short word before @ is prose (hostcli._bare)
    "the branch fix-glpat-check",  # a token prefix inside a word
    "ghp_short",  # under 8 characters past the prefix
    "see docs/cli.md#trackers and `yanf tracker sync`",
    "progress: 3/5 tasks @ 60%",
)


class CheckBodyTest(unittest.TestCase):
    def refused(self, text):
        with self.assertRaises(YanfFail) as cm:
            hostcli.check_body(text)
        self.assertEqual(cm.exception.code, "secret-in-body")
        self.assertEqual(cm.exception.exit_code, 1)
        return cm.exception

    def test_each_strict_pattern_is_refused_naming_the_line_and_never_the_text(self):
        for name, (line, secret) in STRICT.items():
            with self.subTest(name):
                err = self.refused(f"first line\n\n{line}\nlast line")
                self.assertRegex(err.message, r"\bline 3\b")
                self.assertNotIn(secret, err.message)
                self.assertNotIn(secret, str(err))
                self.assertNotIn(secret, str(err.as_dict()))
                for word in line.split():  # nothing of the line is quoted back
                    if len(word) > 5:
                        self.assertNotIn(word, err.message)

    def test_every_line_with_a_strict_match_is_named_once_in_order(self):
        token = "ghp_" + TAIL
        err = self.refused(f"{token} and {token}\nfine\nhttps://u:{'p' * 9}@h/x\nfine\nx?token={TAIL}")
        self.assertRegex(err.message, r"\blines 1, 3 and 5\b")
        self.assertNotIn(token, err.message)
        self.assertNotIn(TAIL, err.message)

    def test_a_strict_match_wins_over_a_loose_one(self):
        token = "ghp_" + TAIL
        err = self.refused(f"reviewer:principal-reviewer@yanf-sdlc\nAuthorization: Bearer {token}")
        self.assertRegex(err.message, r"\bline 2\b")
        self.assertNotIn(token, err.message)

    def test_each_loose_pattern_is_redacted_with_its_line(self):
        for name, (line, secret, sent) in LOOSE.items():
            with self.subTest(name):
                text, lines = hostcli.check_body(f"first line\n{line}\nlast line")
                self.assertEqual(text, f"first line\n{sent}\nlast line")
                self.assertEqual(lines, [2])
                self.assertNotIn(secret, text)

    def test_loose_lines_are_each_named_once_in_order(self):
        body = "\n".join(["Authorization: Bearer " + "abc123def456", "fine",
                          "deploy:" + "correcthorsebattery" + "@a.example deploy:" + "correcthorsebattery" + "@b.example",
                          PR_URL, "private-token: " + "abc123def456"])
        text, lines = hostcli.check_body(body)
        self.assertEqual(lines, [1, 3, 5])
        self.assertEqual(text.splitlines()[3], PR_URL)
        self.assertEqual(text.count("[redacted]"), 4)
        self.assertEqual(len(text.splitlines()), 5)

    def test_ordinary_text_passes_unchanged_with_no_warning(self):
        for line in UNTOUCHED:
            with self.subTest(line):
                self.assertEqual(hostcli.check_body(f"a\n{line}\nb"), (f"a\n{line}\nb", []))
        body = "\n".join(UNTOUCHED)
        self.assertEqual(hostcli.check_body(body), (body, []))

    def test_text_already_redacted_gets_no_second_warning(self):
        body = "Authorization: Bearer [redacted]\n[redacted]@example.com"
        self.assertEqual(hostcli.check_body(body), (body, []))

    def test_crlf_lines_are_counted_as_lines(self):
        err = self.refused("one\r\ntwo\r\n" + "ghp_" + TAIL)
        self.assertRegex(err.message, r"\bline 3\b")

    def test_redact_is_unchanged_by_the_split(self):
        # the contract in the epic: redact() still replaces all five patterns
        text = "\n".join(line for line, _ in STRICT.values()) + "\n" + "\n".join(v[0] for v in LOOSE.values())
        out = hostcli.redact(text)
        for _, secret in STRICT.values():
            if secret != "git@":
                self.assertNotIn(secret, out)
        for _, secret, _ in LOOSE.values():
            self.assertNotIn(secret, out)


class OutgoingBodyTest(unittest.TestCase):
    def test_limits_live_in_common_and_github_uses_them(self):
        self.assertEqual((common.BODY_MAX_CHARS, common.BODY_MAX_BYTES), (60_000, 120_000))
        self.assertIs(github.BODY_MAX_CHARS, common.BODY_MAX_CHARS)
        self.assertIs(github.BODY_MAX_BYTES, common.BODY_MAX_BYTES)

    def test_trims_and_returns_no_warnings_for_ordinary_text(self):
        self.assertEqual(common.outgoing_body("\n\n  stuck on review\nsee " + PR_URL + "  \n\n"),
                         ("stuck on review\nsee " + PR_URL, []))

    def test_empty_is_a_usage_error(self):
        for text in ("", "   ", "\n\n\t\n", None):
            with self.subTest(repr(text)):
                with self.assertRaises(YanfError) as cm:
                    common.outgoing_body(text)
                self.assertEqual((cm.exception.code, cm.exception.exit_code), ("usage", 2))

    def test_a_nul_character_is_a_usage_error(self):
        with self.assertRaises(YanfError) as cm:
            common.outgoing_body("a\x00b")
        self.assertEqual((cm.exception.code, cm.exception.exit_code), ("usage", 2))

    def too_long(self, text):
        with self.assertRaises(YanfFail) as cm:
            common.outgoing_body(text)
        self.assertEqual((cm.exception.code, cm.exception.exit_code), ("body-too-long", 1))
        return cm.exception

    def test_60000_characters_pass_and_60001_are_refused(self):
        self.assertEqual(common.outgoing_body("x" * 60_000), ("x" * 60_000, []))
        self.assertEqual(common.outgoing_body("\n" + "x" * 60_000 + "\n\n")[0], "x" * 60_000)  # counted after trimming
        err = self.too_long("x" * 60_001)
        self.assertIn("60,001", err.message)

    def test_over_120000_bytes_is_refused_under_60000_characters(self):
        three_bytes = "€"
        self.assertEqual(common.outgoing_body(three_bytes * 40_000), (three_bytes * 40_000, []))
        err = self.too_long(three_bytes * 40_001)
        self.assertIn("120,003", err.message)

    def test_the_size_is_checked_before_the_secret(self):
        self.too_long("ghp_" + TAIL + "\n" + "x" * 60_000)

    def test_a_secret_is_refused_with_the_line_as_the_file_has_it(self):
        token = "ghp_" + TAIL
        with self.assertRaises(YanfFail) as cm:
            common.outgoing_body(f"\n\nline three\n{token}\n")
        self.assertEqual(cm.exception.code, "secret-in-body")
        self.assertRegex(cm.exception.message, r"\bline 4\b")
        self.assertNotIn(token, cm.exception.message)

    def test_loose_matches_are_redacted_and_warned_about_by_line(self):
        body = f"\nwho: reviewer:principal-reviewer@yanf-sdlc\nwhere: {PR_URL}\n"
        text, warnings = common.outgoing_body(body)
        self.assertEqual(text, f"who: [redacted]@yanf-sdlc\nwhere: {PR_URL}")
        self.assertEqual(warnings, ["line 2: redacted a credential-shaped value"])
        self.assertNotIn("principal-reviewer", " ".join(warnings))


# -- T-059: more credential formats (PRD pm-hardening R2, R3) ------------------------------
#
# Every value is put together when the module loads, from parts that are not credentials on
# their own, so no line of this file holds one.

B64 = "QUJDREVGR0hJSktMTU5PUFFSU1RVVldYWVo" + "/+0123456789abcdefghijklmnopq=="
PEM_LABELS = ("", "RSA ", "EC ", "OPENSSH ", "ENCRYPTED ")


def pem_header(label="", end=False):
    return "-----" + ("END " if end else "BEGIN ") + label + "PRIVATE " + "KEY-----"


def pem_block(label="", sep="\n"):
    return sep.join([pem_header(label), B64, B64[:40], pem_header(label, end=True)])


def pgp_header(end=False):
    return "-----" + ("END " if end else "BEGIN ") + "PGP PRIVATE " + "KEY BLOCK-----"


def pgp_block(sep="\n"):
    return sep.join([pgp_header(), "", B64, B64[:40], "=AbCd", pgp_header(end=True)])


def refused_query_forms():
    """Query parameters `check_body` refuses whatever the value starts with: it refused each
    of the first seven before T-059, and `redact`'s narrower value must not let them through."""
    return (
        '?token="abc"',
        "?token='abc'",
        "?token=<abc>",
        "?token=\\abc",
        '&access_token="x"',
        'curl "https://h/x?token="$TOK',
        "?private_token='" + TAIL + "'",
        '?password="',
        "?oauth_token=>",
        '?secret="' + TAIL[:8] + '"',
        "?api_key='" + TAIL[:8] + "'",
        '&client_secret="' + TAIL[:8],
    )


def new_tokens():
    """name -> a credential in one of T-059's token formats (nothing around it)."""
    eight = "a1B2c3D4"
    rows = {
        "anthropic key": "sk-" + "ant-" + "api03-" + eight * 2,  # 22 past the prefix
        "anthropic key of exactly 20": "sk-" + "ant-" + "abcdefghij" * 2,  # needs no digit
        "openai key": "sk-" + eight * 4,
        "openai project key": "sk-" + "proj-" + eight * 4,
        "openai key with dashes and underscores": "sk-" + "svcacct-" + "aB_cD-e9" * 4,
        "aws access key id": "AKIA" + "A1B2C3D4" * 2,
        "aws temporary access key id": "ASIA" + "Z9Y8X7W6" * 2,
        "google api key": "AIza" + "Sy" + "a1B2c3D4e5_" * 3,
    }
    for kind in "bpars":
        rows[f"slack xox{kind} token"] = "xox" + kind + "-" + "1234567890"
    rows["slack token with parts"] = "xox" + "b-" + "12345-67890-" + eight
    return rows


def new_query_parameters():
    """name -> (the parameter with its `=`, its value)."""
    return {name: (name + "=", TAIL[:8]) for name in ("api_key", "apikey", "secret", "client_secret")}


def new_refused():
    """name -> (a line `check_body` refuses, the part that must never be shown)."""
    rows = {name: (f"the key is {value} for now", value) for name, value in new_tokens().items()}
    for label in PEM_LABELS:
        rows[f"pem header ({label.strip() or 'no label'})"] = (pem_header(label), pem_header(label))
    rows["pgp private key block header"] = (pgp_header(), pgp_header())
    for name, (param, value) in new_query_parameters().items():
        rows[f"{name} query parameter"] = (f"GET https://example.com/x?a=1&{param}{value}&b=2", value)
        rows[f"{name} query parameter, upper case"] = (f"https://example.com/x?{param.upper()}{value}", value)
    return rows


# Text that looks a little like one of the formats and is none of them (the task's list first).
ORDINARY = (
    "task-sk-01",
    "AKIAH",
    "risk-averse",
    PR_URL,
    "the secret is to split the task",
    "https://example.com/list?secretary=1",
    "yanf/sk-rotate-anthropic-key-handling/T-061",
    "tests/sk-proj-fixture-generator-helper.py",
    "sk-learn-pipeline-refactor-notes",
    "sk-" + "ant-" + "short1",  # under 20 past the prefix
    "sk-" + "abcdefgh" * 5,  # long enough, no digit
    "sk-" + "a1B2c3D4" * 3,  # a digit, under 32
    "ask-" + "a1B2c3D4" * 4,  # `sk-` inside a word
    "path/sk-" + "a1B2c3D4" * 4,
    "x_sk-" + "ant-" + "a1B2c3D4" * 4,
    "AKIA" + "A1B2C3D4" * 2 + "E",  # 17 after the prefix
    "AKIA" + "A1B2C3D4" + "A1B2C3D",  # 15
    "XAKIA" + "A1B2C3D4" * 2,
    "AKIA" + "a1b2c3d4" * 2,  # lower case
    "ASIA" + "A1B2C3D4" * 2 + "x",
    "xox" + "b-" + "123456789",  # 9
    "xox" + "z-" + "1234567890",  # not a Slack kind
    "AIza" + "a1B2c3D4" * 4,  # 32
    "AIza" + "a1B2c3D4e" * 4,  # 36
    "-----BEGIN CERTIFICATE-----",
    "-----BEGIN PUBLIC KEY-----",
    "the private key header is documented",
    "https://example.com/x?secret=short12",  # 7 characters
    "https://example.com/x?api_key=&next=1",
    "https://example.com/x?apikeys=abcdefghij",
    "https://example.com/x?my_secret=abcdefghij",
    'the "authorization" setting',
    "https://example.com/x?token=&next=1",  # no value at all
    "https://example.com/x?token=#top",
    "run it with ?password= and a value",
    'https://example.com/x?secret="short12"',  # 7 characters in quotes
    "https://example.com/x?secret=<abcdefghij>",
    "-----BEGIN PGP PUBLIC KEY BLOCK-----",
    '{"authorization": {"scheme": 1}}',  # a quoted name needs a quoted value
    '{"private-token":null}',
    "the title ends in Authorization:\"}",  # that quote closes a JSON string
    "then authorization: ':x'",
)


class NewFormatsTest(unittest.TestCase):
    """T-059: `check_body` refuses the new formats and leaves near misses alone."""

    def refused(self, text):
        with self.assertRaises(YanfFail) as cm:
            hostcli.check_body(text)
        self.assertEqual((cm.exception.code, cm.exception.exit_code), ("secret-in-body", 1))
        return cm.exception

    def test_each_new_format_is_refused_naming_the_line_and_never_the_text(self):
        for name, (line, secret) in new_refused().items():
            with self.subTest(name):
                err = self.refused(f"first line\n\n{line}\nlast line")
                self.assertRegex(err.message, r"\bline 3\b")
                for shown in (err.message, str(err), str(err.as_dict())):
                    self.assertNotIn(secret, shown)
                for word in line.split():
                    if len(word) > 5:
                        self.assertNotIn(word, err.message)

    def test_a_token_is_refused_wherever_it_sits_on_the_line(self):
        for name, value in new_tokens().items():
            for line in (value, f"({value})", f'"{value}"', f"key={value}", f"{value}.", f"a:{value},b"):
                with self.subTest(name, line=line.replace(value, "<value>")):
                    self.assertRegex(self.refused(f"a\n{line}").message, r"\bline 2\b")

    def test_a_pem_block_is_refused_on_its_header_line(self):
        for label in PEM_LABELS:
            with self.subTest(label):
                err = self.refused("the key:\n\n" + pem_block(label) + "\nend")
                self.assertRegex(err.message, r"\bline 3\b")
                self.assertNotIn("lines", err.message)
                self.assertNotIn(B64, err.message)

    def test_the_message_names_the_kinds_in_words(self):
        message = self.refused("x " + new_tokens()["aws access key id"]).message
        for kind in ("a token or API key", "a private key", "a URL carrying a user or password",
                     "a credential query parameter"):
            self.assertIn(kind, message)
        self.assertIn("nothing was sent", message)

    def test_near_misses_pass_unchanged_with_no_warning(self):
        for line in ORDINARY:
            with self.subTest(line):
                self.assertEqual(hostcli.check_body(f"a\n{line}\nb"), (f"a\n{line}\nb", []))
        body = "\n".join(ORDINARY)
        self.assertEqual(hostcli.check_body(body), (body, []))
        self.assertEqual(common.outgoing_body(body), (body, []))

    def test_a_query_value_ends_at_a_quote_a_backslash_or_an_angle_bracket(self):
        # the short value before the stop is all there is to match: the old four take any length,
        # the new four need 8
        for stop in ('"', "'", "\\", "<", ">"):
            with self.subTest(stop):
                self.refused(f"x?token=ab{stop}cdefghijkl")
                long = f"x?secret=ab{stop}cdefghijkl"
                self.assertEqual(hostcli.check_body(long), (long, []))
                self.refused(f"x?secret=abcdefgh{stop}")

    def test_a_query_parameter_is_refused_whatever_its_value_starts_with(self):
        for form in refused_query_forms():
            with self.subTest(form):
                err = self.refused(f"first\n{form}\nlast")
                self.assertRegex(err.message, r"\bline 2\b")
                self.assertNotIn(form, err.message)

    def test_check_body_refuses_every_query_value_redact_replaces(self):
        # the refusal is never narrower than the redaction, for any first character of the value
        for name in ("token", "access_token", "private_token", "oauth_token", "password",
                     "api_key", "apikey", "secret", "client_secret"):
            for first in ('"', "'", "<", ">", "\\", "a", "/", "%", "=", "{", "$", "é"):
                text = f"x?{name}={first}" + TAIL[:8] + (first if first in "\"'" else "")
                with self.subTest(name, first=first):
                    if hostcli.redact(text) != text or name in ("token", "access_token", "private_token",
                                                                "oauth_token", "password"):
                        self.refused(text)

    def test_a_quoted_digest_value_is_redacted_to_its_quote(self):
        for name, line, sent in (
            ("both quoted", "'Authorization': 'Digest abc' and more", "'Authorization': 'Digest [redacted]' and more"),
            ("value quoted", "Authorization: 'Digest abc' tail", "Authorization: 'Digest [redacted]' tail"),
            ("double quotes holding single ones", "\"Authorization\": \"Digest username='bob', response='abc'\" x",
             '"Authorization": "Digest [redacted]" x'),
            ("unquoted, as before", 'Authorization: Digest username="bob", response="abc"',
             "Authorization: Digest [redacted]"),
        ):
            with self.subTest(name):
                self.assertEqual(hostcli.check_body(f"first\n{line}\nlast"), (f"first\n{sent}\nlast", [2]))

    def test_a_quoted_header_is_redacted_with_its_line(self):
        value = "abc" + "123"
        for name, line, sent in (
            ("double quotes", f'"Authorization": "Bearer {value}"', '"Authorization": "Bearer [redacted]"'),
            ("single quotes", f"'Authorization': 'Bearer {value}'", "'Authorization': 'Bearer [redacted]'"),
            ("no space", f'{{"authorization":"token {value}"}}', '{"authorization":"token [redacted]"}'),
            ("no scheme", f'"PRIVATE-TOKEN": "{value}",', '"PRIVATE-TOKEN": "[redacted]",'),
            ("a quoted value only", f'Authorization: "Basic {value}"', 'Authorization: "Basic [redacted]"'),
        ):
            with self.subTest(name):
                text, lines = hostcli.check_body(f"first\n{line}\nlast")
                self.assertEqual((text, lines), (f"first\n{sent}\nlast", [2]))
                self.assertNotIn(value, text)
                self.assertEqual(hostcli.check_body(text), (text, []))  # nothing more to redact
                self.assertEqual(hostcli.redact(line), sent)


class SizeAfterRedactionTest(unittest.TestCase):
    """T-059 (R3): the limits hold for the text that is sent, which redaction can lengthen."""

    HEADER = "Authorization: Bearer x"  # 23 characters; sent as 32

    def too_long(self, text):
        with self.assertRaises(YanfFail) as cm:
            common.outgoing_body(text)
        self.assertEqual((cm.exception.code, cm.exception.exit_code), ("body-too-long", 1))
        return cm.exception

    def test_a_body_under_the_character_limit_that_redaction_takes_over_it_is_refused(self):
        lines = [self.HEADER] * 100
        body = "\n".join(lines + ["y" * (59_990 - len("\n".join(lines)) - 1)])
        self.assertEqual(len(body), 59_990)
        err = self.too_long(body)
        self.assertIn("60,890", err.message)  # 100 values, 9 characters longer each
        self.assertIn("redact", err.message)
        self.assertIn("nothing was sent", err.message)
        self.assertNotIn("Bearer", err.message)
        self.assertNotIn("Authorization", err.message)

    def test_a_body_under_the_byte_limit_that_redaction_takes_over_it_is_refused(self):
        body = self.HEADER + "\n" + "€" * 39_990  # 119,994 bytes, 40,014 characters
        self.assertLess(len(body.encode()), common.BODY_MAX_BYTES)
        err = self.too_long(body)
        self.assertIn("120,003", err.message)
        self.assertIn("redact", err.message)

    def test_a_redacted_body_still_within_both_limits_is_sent(self):
        lines = [self.HEADER] * 100
        body = "\n".join(lines + ["y" * (59_000 - len("\n".join(lines)) - 1)])
        text, warnings = common.outgoing_body(body)
        self.assertEqual(len(text), 59_900)
        self.assertEqual(len(warnings), 100)
        exact = self.HEADER + "\n" + "y" * (60_000 - 33)
        self.assertEqual(len(common.outgoing_body(exact)[0]), 60_000)  # at the limit after redaction
        self.too_long(exact + "y")

    def test_a_secret_is_still_refused_before_the_second_size_check(self):
        body = "\n".join([self.HEADER] * 100 + ["x " + new_tokens()["openai key"], "y" * 57_000])
        with self.assertRaises(YanfFail) as cm:
            common.outgoing_body(body)
        self.assertEqual(cm.exception.code, "secret-in-body")


if __name__ == "__main__":
    unittest.main()
