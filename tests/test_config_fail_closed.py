"""Config.load fails closed (prd/config-fail-closed R1, R8).

A yanf.toml that isn't UTF-8, or whose top-level keys have the wrong type, raises
`bad-config` at load, and every command exits 2 with that code. Every yanf.toml the
project ships or generates still loads.
"""

import contextlib
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from helpers import REPO, ProjectTest

from yanf import cli
from yanf.config import CONFIG_NAME, TOP_LEVEL_TYPES, Config, template_path
from yanf.errors import YanfError

TABLE_KEYS = ("lifecycle", "roles", "stage", "feedback", "risk", "gates", "git", "pm")


class LoadTest(unittest.TestCase):
    """Config.load against a hand-written yanf.toml in a temporary directory."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="yanf-test-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def write(self, data):
        (self.tmp / CONFIG_NAME).write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))

    def bad(self, data):
        self.write(data)
        with self.assertRaises(YanfError) as caught:
            Config.load(self.tmp)
        self.assertEqual(caught.exception.code, "bad-config")
        self.assertEqual(caught.exception.exit_code, 2)
        return str(caught.exception)

    def test_a_non_utf8_file_is_bad_config(self):
        data = b'tracker = "markdown"\n# \xff\n'
        message = self.bad(data)
        self.assertIn(CONFIG_NAME, message)
        self.assertIn("UTF-8", message)
        self.assertIn(f"offset {data.index(0xff)}", message)

    def test_a_leading_utf8_bom_is_accepted(self):
        self.write(b'\xef\xbb\xbftracker = "github"\n[gates]\n')
        self.assertEqual(Config.load(self.tmp).tracker, "github")
        self.write(b"\xef\xbb\xbf")
        self.assertEqual(Config.load(self.tmp).raw, {})

    def test_a_bom_doesnt_excuse_what_follows_it(self):
        data = b'\xef\xbb\xbftracker = "markdown"\n# \xff\n'
        self.assertIn(f"offset {data.index(0xff)}", self.bad(data))
        self.assertIn("gates must be a table", self.bad(b"\xef\xbb\xbfgates = 3\n"))
        self.assertIn("is not valid TOML", self.bad(b"\xef\xbb\xbf[gates\n"))
        self.assertIn("is not valid TOML", self.bad(b'x = 1\n\xef\xbb\xbfy = 2\n'))  # only a leading one
        self.assertIn("UTF-8", self.bad(b"\xff\xfet\x00"))  # a UTF-16 BOM

    def test_a_syntax_error_keeps_its_message(self):
        message = self.bad("[gates\n")
        self.assertIn(f"{CONFIG_NAME} is not valid TOML: ", message)
        self.assertIn("line 1", message)

    def test_a_table_key_that_isnt_a_table_is_bad_config(self):
        for key in TABLE_KEYS:
            with self.subTest(key=key):
                message = self.bad(f'tracker = "markdown"\n{key} = 3\n')
                self.assertEqual(message, f"{CONFIG_NAME}: {key} must be a table ([{key}]), not an integer")

    def test_tracker_must_be_a_string_or_a_table(self):
        message = self.bad("tracker = 3\n")
        self.assertEqual(message, f"{CONFIG_NAME}: tracker must be a string or a table ([tracker]), not an integer")

    def test_forge_must_be_a_string(self):
        self.assertEqual(self.bad("forge = 3\n"), f"{CONFIG_NAME}: forge must be a string, not an integer")
        self.assertEqual(self.bad('forge = {name = "github"}\n'), f"{CONFIG_NAME}: forge must be a string, not a table")

    def test_the_message_names_the_type_found(self):
        found = {
            '"x"': "a string", "3": "an integer", "1.5": "a float", "true": "a boolean",
            "[1, 2]": "an array", "1979-05-27": "a date", "07:32:00": "a time",
            "1979-05-27T07:32:00Z": "a date-time", "[[gates]]\nx = 1": None,
        }
        for value, name in found.items():
            with self.subTest(value=value):
                if name is None:  # an array of tables
                    self.assertIn("gates must be a table ([gates]), not an array", self.bad(value + "\n"))
                else:
                    self.assertTrue(self.bad(f"gates = {value}\n").endswith(f", not {name}"))

    def test_every_checked_key_is_listed_once(self):
        self.assertEqual(set(TOP_LEVEL_TYPES), {*TABLE_KEYS, "tracker", "forge"})

    def test_valid_forms_load(self):
        valid = {
            "tracker string": 'tracker = "github"\n',
            "tracker table": '[tracker]\ntype = "jira"\nproject = "ABC"\n',
            "forge string": 'forge = "gitlab"\n',
            "none of the keys": 'title = "x"\n',
            "empty file": "",
            "every table, empty": "".join(f"[{k}]\n" for k in TABLE_KEYS),
            "inline tables": "".join(f"{k} = {{}}\n" for k in TABLE_KEYS),
            "dotted keys": 'gates.chat_approvals = true\ngit.base = "main"\n',
        }
        for name, text in valid.items():
            with self.subTest(name):
                self.write(text)
                Config.load(self.tmp)

    def test_other_keys_arent_checked(self):
        for text in ("profile = 3\n", "maintenance = 3\n", "extend = 3\n", "anything = 3\n"):
            with self.subTest(text):
                self.write(text)
                Config.load(self.tmp)

    def test_keys_inside_a_table_arent_checked(self):
        self.write('[gates]\nchat_approvals = "x"\n[stage]\nbuild = 3\n[tracker]\ntype = 3\n')
        Config.load(self.tmp)

    def test_a_missing_file_isnt_bad_config(self):
        with self.assertRaises(OSError):  # an internal error, not bad-config (PRD Failure Behavior)
            Config.load(self.tmp)


def tracker_choices():
    """The `--tracker` choices `yanf init` accepts, read from the argument parser."""
    subparsers = next(a for a in cli.build_parser()._actions if getattr(a, "choices", None) and "init" in a.choices)
    tracker = next(a for a in subparsers.choices["init"]._actions if "--tracker" in a.option_strings)
    return list(tracker.choices)


class ShippedConfigsLoadTest(ProjectTest):
    """Every yanf.toml the project ships or generates loads."""

    init = False

    def test_the_parser_has_tracker_choices(self):
        self.assertLessEqual({"markdown", "github", "jira"}, set(tracker_choices()))

    def test_the_shipped_template_loads(self):
        shutil.copy(template_path(), self.tmp / CONFIG_NAME)
        Config.load(self.tmp)

    def test_yanfs_own_config_loads(self):
        self.assertTrue((REPO / CONFIG_NAME).is_file())
        Config.load(REPO)

    def test_what_init_writes_loads(self):
        for tracker in [None, *tracker_choices()]:
            with self.subTest(tracker=tracker):
                root = Path(tempfile.mkdtemp(prefix="yanf-test-")).resolve()
                self.addCleanup(shutil.rmtree, root, True)
                self.tmp = root
                self.ok("init", *(["--tracker", tracker] if tracker else []))
                cfg = Config.load(root)
                self.assertEqual(cfg.tracker, tracker or "markdown")
                self.ok("status")


BROKEN = {
    "syntax error": b"[gates\n",
    "not UTF-8": b'tracker = "markdown"\n# \xff\n',
    "wrong type": b"gates = 3\n",
}
COMMANDS = (("status",), ("next",), ("check",), ("gate", "approve", "prd/x"))


class CommandsTest(ProjectTest):
    """Commands exit 2 with `bad-config` against a yanf.toml that doesn't load (R8)."""

    def run_json(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main([*argv, "--json", "--root", str(self.tmp)])  # an escaping exception fails the test
        return code, out.getvalue(), err.getvalue()

    def test_commands_exit_2_with_bad_config(self):
        for name, data in BROKEN.items():
            (self.tmp / CONFIG_NAME).write_bytes(data)
            for argv in COMMANDS:
                with self.subTest(config=name, command=" ".join(argv)):
                    code, out, err = self.run_json(*argv)
                    self.assertEqual(code, 2)
                    self.assertNotIn("Traceback", out + err)
                    self.assertEqual(err, "")
                    res = json.loads(out)
                    self.assertEqual(set(res), {"ok", "data", "errors", "next"})
                    self.assertFalse(res["ok"])
                    self.assertEqual(res["errors"][0]["code"], "bad-config")
                    self.assertIn(CONFIG_NAME, res["errors"][0]["message"])

    def test_without_json_the_error_goes_to_stderr(self):
        (self.tmp / CONFIG_NAME).write_bytes(BROKEN["not UTF-8"])
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["status", "--root", str(self.tmp)])
        self.assertEqual(code, 2)
        self.assertNotIn("Traceback", out.getvalue() + err.getvalue())
        self.assertIn("UTF-8", err.getvalue())


if __name__ == "__main__":
    unittest.main()
