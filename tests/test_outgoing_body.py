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


if __name__ == "__main__":
    unittest.main()
