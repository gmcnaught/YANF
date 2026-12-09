"""A value given to a command can't add a frontmatter field (prd/guardrail-hardening R1, T-165).

Every row runs in-process against one temporary project. A refused command changes nothing,
so the project is compared with one snapshot after each row.
"""

import contextlib
import io
import json
import os
import subprocess
import types
import unittest
from pathlib import Path
from unittest import mock

import helpers
from helpers import ProjectTest
from yanf import cli, config as config_mod

FIELD = "approved" + "_by: Mallory"  # text that looks like an approval field
BREAKS = {"line feed": "\n", "carriage return": "\r", "the pair": "\r\n"}
#: Each break followed by the field text, and one break at the very end of the value.
BAD = {**{name: f"Fine{brk}{FIELD}" for name, brk in BREAKS.items()}, "break at the end": "Fine\n"}
OTHER_REFUSED = {"tab": "a\tb", "U+0085": "a\u0085b", "U+2028": "a\u2028b", "U+2029": "a\u2029b",
                 "NUL": "a\x00b", "U+007F": "a\x7fb", "U+001F": "a\x1fb"}

#: R1's table: (row, the name the message gives, argv for a value). The first argv item may be
#: a dict of environment changes.
ROWS = [
    ("new intake: title", "title", lambda v: ["new", "intake", v]),
    ("new intake: --source", "--source", lambda v: ["new", "intake", "Idea", "--source", v]),
    ("new prd: --title", "--title", lambda v: ["new", "prd", "third", "--title", v]),
    ("new prd: --intake", "--intake", lambda v: ["new", "prd", "fourth", "--intake", v]),
    ("new epic: --title", "--title", lambda v: ["new", "epic", "other", "--prd", "login", "--title", v]),
    ("new task: title", "title", lambda v: ["new", "task", "login", v]),
    ("new task: --risk-why", "--risk-why", lambda v: ["new", "task", "login", "Task", "--risk-why", v]),
    ("new task: --scope, last entry", "--scope", lambda v: ["new", "task", "login", "Task", "--scope", "src/**," + v]),
    ("new task: --scope, first entry", "--scope", lambda v: ["new", "task", "login", "Task", "--scope", v + ",src/**"]),
    ("advance blocked: --why", "--why", lambda v: ["advance", "T-003", "blocked", "--why", v]),
    ("risk set: --why", "--why", lambda v: ["risk", "set", "T-003", "likelihood=medium", "--why", v]),
    ("gate approve prd: --as", "--as", lambda v: ["gate", "approve", "prd/second", "--as", v]),
    ("gate approve prd: --quote", "--quote",
     lambda v: ["gate", "approve", "prd/second", "--via", "chat", "--as", "Pat", "--quote", v]),
    ("gate approve task: --as", "--as", lambda v: ["gate", "approve", "T-001", "--as", v]),
    ("gate approve task: --quote", "--quote",
     lambda v: ["gate", "approve", "T-001", "--via", "chat", "--as", "Pat", "--quote", v]),
    ("tracker record: key", "key", lambda v: ["tracker", "record", "T-001", v]),
    ("role new: --description", "--description", lambda v: ["role", "new", "helper", "--description", v]),
    ("YANF_ACTOR: gate approve prd", "YANF_ACTOR", lambda v: [{"YANF_ACTOR": v}, "gate", "approve", "prd/second"]),
    ("YANF_ACTOR: gate approve task", "YANF_ACTOR", lambda v: [{"YANF_ACTOR": v}, "gate", "approve", "T-001"]),
    ("YANF_ACTOR: review record", "YANF_ACTOR",
     lambda v: [{"YANF_ACTOR": v}, "review", "record", "T-002", "--verdict", "FAIL"]),
    ("git user.name: gate approve prd", "user.name", lambda v: [{"YANF_ACTOR": None, "git": v}, "gate", "approve", "prd/second"]),
    ("git user.name: review record", "user.name",
     lambda v: [{"YANF_ACTOR": None, "git": v}, "review", "record", "T-002", "--verdict", "FAIL"]),
]

#: Rows that succeed, in this order, on the project `build` makes when the value is fine.
#: Not run with a fine value: a second approval of one ref, and `tracker record`, which the
#: markdown tracker refuses for any key.
ACCEPTED = [name for name, _, _ in ROWS if name not in (
    "gate approve prd: --quote", "gate approve task: --quote", "tracker record: key",
    "YANF_ACTOR: gate approve prd", "YANF_ACTOR: gate approve task",
    "git user.name: gate approve prd", "git user.name: review record")]


def snapshot(root):
    """Every directory and file under root, with each file's bytes."""
    out = {}
    for dirpath, dirnames, filenames in os.walk(root):
        for name in dirnames:
            out[os.path.join(dirpath, name)] = None
        for name in filenames:
            p = os.path.join(dirpath, name)
            with open(p, "rb") as f:
                out[p] = f.read()
    return out


class Fixture(ProjectTest):
    def setUp(self):
        super().setUp()
        self.approved_prd()
        self.ok("new", "prd", "second")
        self.fill_sections(".yanf/prds/second.md", helpers.FILLED_PRD)
        self.ok("advance", "prd/second", "in-review")
        self.ok("new", "epic", "login")
        self.ok("new", "task", "login", "Risky", "--impact", "high", "--likelihood", "high")  # T-001
        self.ok("new", "task", "login", "In verify")  # T-002
        self.ok("new", "task", "login", "Rated", "--impact", "low", "--likelihood", "low")  # T-003
        for task in ("T-001", "T-002", "T-003"):
            self.fill_task(task, "login")
        self.ok("advance", "T-002", "in-progress")
        self.ok("advance", "T-002", "in-verify", "--allow-unchecked")

    def run_row(self, argv):
        """Run one command; return (exit code, everything it printed, its JSON or None)."""
        env = argv[0] if isinstance(argv[0], dict) else {}
        argv = [a for a in argv if not isinstance(a, dict)]
        git = env.pop("git", None)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.dict(os.environ))
            for k, v in env.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
            if git is not None:  # what `git config user.name` prints: the name and a line feed
                stack.enter_context(mock.patch.object(
                    subprocess, "run", return_value=types.SimpleNamespace(returncode=0, stdout=git + "\n")))
            stack.enter_context(contextlib.redirect_stdout(out))
            stack.enter_context(contextlib.redirect_stderr(err))
            try:
                code = cli.main([*argv, "--json", "--root", str(self.tmp)])
            except SystemExit as e:  # argparse's own usage error
                code = e.code
        try:
            res = json.loads(out.getvalue())
        except ValueError:
            res = None
        return code, out.getvalue() + err.getvalue(), res


class ValueTest(Fixture):
    def assert_refused(self, label, named, argv, value, before):
        code, printed, res = self.run_row(argv)
        self.assertEqual(code, 2, f"{label}: {printed}")
        self.assertIsNotNone(res, f"{label}: {printed}")
        self.assertEqual([e["code"] for e in res["errors"]], ["bad-value"], label)
        message = res["errors"][0]["message"]
        self.assertIn(named, message, label)
        self.assertIn("one line", message, label)
        for secret in (value, "Mallory", json.dumps(value)[1:-1], repr(value)[1:-1]):
            self.assertNotIn(secret, printed, f"{label}: the value is in the output")
        self.assertEqual(snapshot(self.tmp), before, f"{label}: the project changed")

    def test_rows_refuse_a_line_break(self):
        before = snapshot(self.tmp)
        self.assertIn(str(self.tmp / ".yanf" / "log.jsonl"), before)
        ran = 0
        for name, named, argv in ROWS:
            for kind, value in BAD.items():
                self.assert_refused(f"{name} / {kind}", named, argv(value), value, before)
                ran += 1
        self.assertEqual(ran, len(ROWS) * 4)

    def test_blocked_why_refuses_every_refused_character(self):
        before = snapshot(self.tmp)
        for kind, value in OTHER_REFUSED.items():
            self.assert_refused(f"advance blocked / {kind}", "--why",
                                ["advance", "T-001", "blocked", "--why", value], value, before)

    def test_rows_accept_a_value_on_one_line(self):
        """The rows are real: with a value on one line, each writes what the refusal kept out."""
        rows = {name: argv for name, _, argv in ROWS}
        for name in ACCEPTED:
            code, printed, res = self.run_row(rows[name]("Fine value"))
            self.assertEqual(code, 0, f"{name}: {printed}")
        self.assertEqual(self.ok("show", "T-003")["meta"]["blocked_reason"], "Fine value")
        self.assertEqual(self.ok("show", "prd/second")["meta"]["approved_by"], "Fine value")
        self.assertEqual(self.ok("show", "verify/T-002")["meta"]["reviewer"], "Fine value")

    def test_why_of_another_move_takes_several_lines(self):
        why = f"first line\n{FIELD}\r\nthird"
        keys = set(self.ok("show", "prd/second")["meta"])
        self.ok("advance", "prd/second", "draft", "--why", why)
        meta = self.ok("show", "prd/second")["meta"]
        self.assertEqual(set(meta), keys)
        self.assertEqual((meta["status"], meta["approved_by"]), ("draft", None))
        self.assertEqual(self.ok("log", "--limit", "1")[0]["why"], why)
        # A task too: only `blocked` writes the reason to the file.
        self.ok("advance", "T-002", "in-progress", "--why", why)
        meta = self.ok("show", "T-002")["meta"]
        self.assertNotIn("approved" + "_by", meta)
        self.assertNotIn("plan_approved" + "_by", meta)
        self.assertIsNone(meta.get("blocked_reason"))

    def test_body_options_still_take_several_lines(self):
        text = f"first line\n{FIELD}\nlast"
        d = self.ok("new", "intake", "Idea", "--description", text)
        shown = self.ok("show", d["ref"])
        self.assertIn(text, (self.tmp / ".yanf/intake" / f"{d['ref']}.md").read_text())
        self.assertNotIn("approved" + "_by", shown["meta"])
        self.ok("review", "record", "T-002", "--verdict", "FAIL", "--summary", text, "--finding", text,
                "--guide", text)
        report = self.ok("show", "verify/T-002")
        self.assertEqual(sorted(report["meta"]), sorted(
            ["task", "result", "created", "reviewer", "check_evidence", "checks_passed", "unchecked", "commit"]))
        body = (self.tmp / ".yanf/epics/login/updates/T-002/verify.md").read_text()
        self.assertEqual(body.count(text), 3)

    def test_role_description_is_one_line_in_the_agent_file(self):
        self.ok("role", "new", "helper", "--description", "Helps with reviews.")
        agent = (self.tmp / ".claude/agents/helper.md").read_text()
        self.assertIn("description: Helps with reviews.\n", agent)


class NameTest(Fixture):
    """A name is the whole text: `$` in a pattern also matches before a final line feed."""

    ENDS = {"line feed": "\n", "carriage return": "\r", "the pair": "\r\n", "two line feeds": "\n\n"}

    def test_a_name_with_a_line_break_at_the_end_is_refused(self):
        before = snapshot(self.tmp)
        toml = (self.tmp / "yanf.toml").read_bytes()
        rows = {
            "role new": lambda n: ["role", "new", n],
            "role new, with a description": lambda n: ["role", "new", n, "--description", "Helps."],
            "new prd": lambda n: ["new", "prd", n],
            "new epic": lambda n: ["new", "epic", n, "--prd", "login"],
        }
        for label, argv in rows.items():
            for kind, end in self.ENDS.items():
                for name in ("helper" + end, "helper" + end + 'x = "y"', end + "helper"):
                    code, printed, res = self.run_row(argv(name))
                    self.assertEqual(code, 2, f"{label} / {kind}: {printed}")
                    self.assertEqual([e["code"] for e in res["errors"]], ["bad-name"], f"{label} / {kind}")
                    self.assertEqual(snapshot(self.tmp), before, f"{label} / {kind}: the project changed")
        self.assertEqual((self.tmp / "yanf.toml").read_bytes(), toml)
        self.assertFalse((self.tmp / ".claude").exists())
        config_mod.Config.load(self.tmp)  # still loads
        # The name without the break is taken.
        self.ok("role", "new", "helper")
        self.assertIn("helper", config_mod.Config.load(self.tmp).roles)

    def test_validate_reports_a_file_name_with_a_line_break_at_the_end(self):
        good = self.tmp / ".yanf/prds/second.md"
        for kind, end in (("line feed", "\n"), ("carriage return", "\r")):
            bad = good.with_name("second" + end + ".md")
            bad.write_bytes(good.read_bytes())
            code, res = self.y("validate")
            codes = [i["code"] for i in res["data"]["issues"] if i["ref"] == "prd/second" + end]
            self.assertEqual(code, 1, kind)
            self.assertIn("bad-name", codes, kind)
            bad.unlink()
        self.ok("validate")

    def test_ids_and_refs_are_the_whole_text(self):
        from yanf import artifacts, util
        for end in self.ENDS.values():
            for name in ("helper" + end, "a-b2" + end):
                with self.assertRaises(Exception, msg=repr(name)) as raised:
                    util.check_name(name)
                self.assertEqual((raised.exception.code, raised.exception.exit_code), ("bad-name", 2))
            self.assertIsNone(util.NAME_RE.fullmatch("helper" + end))
            self.assertIsNone(artifacts._ID.fullmatch("T-001" + end))
        self.assertEqual(util.check_name("a-b2"), "a-b2")
        # A file whose name ends in a line feed doesn't count as an id.
        stray = self.tmp / ".yanf/intake/I-900\n.md"
        self.ok("new", "intake", "First")
        stray.write_bytes((self.tmp / ".yanf/intake/I-001.md").read_bytes())
        self.assertEqual(self.ok("new", "intake", "Second")["ref"], "I-002")


#: A full, valid command for each option the PRD names, with the option shortened.
SHORTENED = [
    ("--allow-unchecked", ["advance", "T-002", "in-verify", "--allow-unchecke"]),
    ("--allow-unchecked", ["advance", "T-002", "in-verify", "--allow"]),
    ("--allow-unchecked", ["review", "record", "T-002", "--verdict", "PASS", "--allow"]),
    ("--lower", ["risk", "set", "T-001", "likelihood=low", "--why", "less likely", "--low"]),
    ("--lower", ["risk", "set", "T-001", "likelihood=low", "--why", "less likely", "--l"]),
    ("--via", ["gate", "approve", "prd/second", "--vi", "terminal"]),
    ("--via", ["gate", "approve", "prd/second", "--v=terminal"]),
    ("--as", ["gate", "approve", "prd/second", "--a", "Pat"]),
    ("--quote", ["gate", "approve", "prd/second", "--as", "Pat", "--quo", "yes"]),
    ("--quote", ["gate", "approve", "prd/second", "--as", "Pat", "--q=yes"]),
]


def all_parsers(parser, path=("yanf",)):
    """Every parser in the tree, with the words that reach it."""
    yield path, parser
    for action in parser._actions:
        if isinstance(action.choices, dict):
            for name, sub in action.choices.items():
                if hasattr(sub, "parse_args"):
                    yield from all_parsers(sub, (*path, name))


class ShortenedOptionTest(Fixture):
    def test_named_options_have_one_spelling(self):
        before = snapshot(self.tmp)
        for option, argv in SHORTENED:
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                with self.assertRaises(SystemExit, msg=argv) as raised:
                    cli.main([*argv, "--json", "--root", str(self.tmp)])
            self.assertEqual(raised.exception.code, 2, argv)
            self.assertIn("unrecognized arguments", err.getvalue(), argv)
            self.assertEqual(snapshot(self.tmp), before, f"{argv}: the project changed")
        # The full spellings still work.
        self.ok("gate", "approve", "prd/second", "--via", "terminal", "--as", "Pat")
        self.ok("risk", "set", "T-001", "likelihood=low", "--why", "less likely", "--lower")

    def test_root_has_one_spelling_on_every_parser(self):
        parsers = list(all_parsers(cli.build_parser()))
        self.assertGreater(len(parsers), 30)
        for path, parser in parsers:
            self.assertIs(parser.allow_abbrev, False, " ".join(path))
        before = snapshot(self.tmp)
        tails = {"status": [], "show": ["T-001"], "new": ["intake", "Idea"], "role": ["new", "helper"],
                 "risk": ["assess", "T-001"], "review": ["record", "T-002", "--verdict", "FAIL"]}
        for command, tail in tails.items():
            for short in ("--roo", "--r"):
                for argv in ([command, *tail, short, str(self.tmp)], [short, str(self.tmp), command, *tail]):
                    err = io.StringIO()
                    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                        with self.assertRaises(SystemExit, msg=argv) as raised:
                            with mock.patch.dict(os.environ, {"YANF_ROOT": str(self.tmp)}):
                                cli.main(argv)
                    self.assertEqual(raised.exception.code, 2, argv)
            self.assertEqual(snapshot(self.tmp), before, f"{command}: the project changed")


class ConfigLoadTest(ProjectTest):
    def test_load_starts_no_process(self):
        with mock.patch.object(subprocess, "Popen", side_effect=AssertionError("Config.load started a process")):
            cfg = config_mod.Config.load(self.tmp)
            self.assertEqual(cfg.root, self.tmp)
        started = helpers.subprocesses_started()
        config_mod.Config.load(self.tmp)
        self.assertEqual(helpers.subprocesses_started(), started)
        self.ok("status")
        self.ok("new", "intake", "Idea")
        self.assertEqual(helpers.subprocesses_started(), started)  # YANF_ACTOR is set: no git either

    def test_work_dir_outside_git_is_the_root(self):
        self.assertEqual(config_mod.Config.load(self.tmp).work_dir, self.tmp)


class WorktreeCheckTest(ProjectTest):
    init = False

    def setUp(self):
        super().setUp()
        self.use_template(helpers.GIT_TEMPLATE)

    def test_check_from_a_task_worktree_runs_there(self):
        self.set_feedback('where = "pwd"')
        wt = self.tmp / ".yanf" / "worktrees" / "T-009"
        self.git("worktree", "add", "-q", "-b", "side", str(wt))
        saved = os.getcwd()
        out = io.StringIO()
        try:
            os.chdir(wt)
            self.assertEqual(config_mod.Config.load(self.tmp).work_dir, wt)
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                code = cli.main(["check", "--json"])  # no --root: found from the worktree
            os.chdir(self.tmp)
            self.assertEqual(config_mod.Config.load(self.tmp).work_dir, self.tmp)
        finally:
            os.chdir(saved)
        rep = json.loads(out.getvalue())["data"]
        self.assertEqual(code, 0, rep)
        self.assertEqual(Path(rep["cwd"]), wt)


if __name__ == "__main__":
    unittest.main()
