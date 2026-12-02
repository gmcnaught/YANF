"""Shared test helpers: run yanf in-process against a temporary project."""

import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
LIB = REPO / "plugins" / "yanf" / "lib"
BIN = REPO / "plugins" / "yanf" / "bin" / "yanf"
sys.path.insert(0, str(LIB))

from yanf import cli  # noqa: E402

FILLED_PRD = {
    "Summary": "Add password login.",
    "Problem": "Users can't sign in.",
    "Users": "Registered users.",
    "Requirements": "Email and password; sessions expire after 24 hours.",
    "Acceptance Criteria": "- [ ] Valid credentials create a session\n- [ ] Invalid credentials are rejected",
    "Failure Behavior": "An expired session redirects to the login page.",
    "Verification Plan": "Unit tests, plus an end-to-end test that a stranger can't reach /account.",
    "Out of Scope": "Single sign-on.",
    "Open Questions": "None",
}


class ProjectTest(unittest.TestCase):
    """Each test gets a fresh project directory with yanf initialized."""

    init = True

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="yanf-test-"))
        self._env = {k: os.environ.get(k) for k in ("YANF_ACTOR", "YANF_NOW", "YANF_ROOT")}
        os.environ["YANF_ACTOR"] = "Test Person"
        os.environ.pop("YANF_NOW", None)
        os.environ.pop("YANF_ROOT", None)
        if self.init:
            self.ok("init")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    # -- running commands ---------------------------------------------------

    def y(self, *argv):
        """Run a command; return (exit_code, parsed JSON)."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main([*argv, "--json", "--root", str(self.tmp)])
        text = out.getvalue()
        try:
            return code, json.loads(text)
        except ValueError:
            self.fail(f"not JSON from {argv}: {text!r} {err.getvalue()!r}")

    def ok(self, *argv):
        code, res = self.y(*argv)
        self.assertEqual(code, 0, f"{argv} failed: {res['errors']}")
        self.assertTrue(res["ok"])
        return res["data"]

    def fails(self, *argv, code=1, error=None):
        got, res = self.y(*argv)
        self.assertEqual(got, code, f"{argv}: expected exit {code}, got {got}: {res}")
        self.assertFalse(res["ok"])
        if error:
            self.assertIn(error, [e["code"] for e in res["errors"]], res["errors"])
        return res

    # -- editing artifacts --------------------------------------------------

    def fill_sections(self, rel, sections):
        p = self.tmp / rel
        s = p.read_text()
        for name, text in sections.items():
            s = re.sub(
                r"(## " + re.escape(name) + r"\n)(<!--.*?-->\n)?(- \[ \]\n)?",
                lambda m: m.group(1) + text + "\n",
                s,
                flags=re.S,
            )
        p.write_text(s)

    def fill_task(self, task_id, epic):
        self.fill_sections(f".yanf/epics/{epic}/{task_id}.md",
                           {"Description": "Build it.", "Acceptance Criteria": "- [ ] It works"})

    def approved_prd(self, name="login"):
        self.ok("new", "prd", name)
        self.fill_sections(f".yanf/prds/{name}.md", FILLED_PRD)
        self.ok("advance", f"prd/{name}", "in-review")
        self.ok("gate", "approve", f"prd/{name}")

    def set_feedback(self, body):
        cfg = self.tmp / "yanf.toml"
        s = cfg.read_text()
        s = s.replace("[feedback]\nbudget_seconds = 120\n", "[feedback]\nbudget_seconds = 120\n" + body + "\n", 1)
        cfg.write_text(s)

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.tmp, check=True, capture_output=True)
