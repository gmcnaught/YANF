"""An unattended run (YANF_UNATTENDED set) can't approve anything."""

import contextlib
import io
import os
import unittest
from unittest import mock

import helpers
from helpers import (
    FILLED_PRD,
    ProjectTest,
    approve_prd,
    fill_sections_in,
    init_project,
    module_template,
    run_yanf,
    template_project,
    template_steps,
)

from yanf import cli, gates
from yanf.errors import YanfFail

VAR = "YANF_UNATTENDED"
CHAT = ("--via", "chat", "--as", "x", "--quote", "y")


def high_risk_task_and_prd_in_review(path):
    """A high-risk task T-001 in `open`, and the PRD `second` in review; chat approvals on."""
    root = template_project(path)
    run_yanf(root, "new", "epic", "login")
    run_yanf(root, "new", "task", "login", "Auth", "--impact", "high", "--likelihood", "high")
    fill_sections_in(root / ".yanf/epics/login/T-001.md",
                     {"Description": "Build it.", "Acceptance Criteria": "- [ ] It works"})
    run_yanf(root, "new", "prd", "second")
    fill_sections_in(root / ".yanf/prds/second.md", FILLED_PRD)
    run_yanf(root, "advance", "prd/second", "in-review")
    cfg = root / "yanf.toml"
    cfg.write_text(cfg.read_text() + "\n[gates]\nchat_approvals = true\n")


TEMPLATE = template_steps(init_project, approve_prd, high_risk_task_and_prd_in_review)


def unattended(value="1"):
    return mock.patch.dict(os.environ, {VAR: value})


class UnattendedTest(ProjectTest):
    init = False  # the template is an initialized project

    def setUp(self):
        template = module_template(TEMPLATE)
        super().setUp()
        self.use_template(template)

    def snapshot(self):
        """Every file in the project, as bytes."""
        return {str(p.relative_to(self.tmp)): p.read_bytes() for p in sorted(self.tmp.rglob("*")) if p.is_file()}

    def test_the_fixture_is_approvable(self):
        self.assertEqual(self.ok("show", "prd/second")["meta"]["status"], "in-review")
        self.assertEqual(self.ok("show", "T-001")["meta"]["status"], "open")
        self.assertIn(".yanf/log.jsonl", self.snapshot())

    def test_refuses_every_ref_and_every_via(self):
        before = self.snapshot()
        for ref in ("prd/second", "T-001"):
            for extra in ((), CHAT, ("--via", "terminal"), ("--as", "Pat")):
                with self.subTest(ref=ref, extra=extra), unattended():
                    self.fails("gate", "approve", ref, *extra, code=1, error="unattended")
                    self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.snapshot(), before)

    def test_any_non_empty_value_refuses(self):
        before = self.snapshot()
        for value in ("1", "0", "false", "no", " "):
            with self.subTest(value=value), unattended(value):
                self.fails("gate", "approve", "prd/second", code=1, error="unattended")
        self.assertEqual(self.snapshot(), before)

    def test_empty_and_unset_approve_as_today(self):
        self.assertNotIn(VAR, os.environ)  # ProjectTest clears it
        g = self.ok("gate", "approve", "prd/second")
        self.assertEqual((g["approved"], g["approved_by"], g["approved_via"]), (True, "Test Person", "terminal"))
        with unattended(""):
            g = self.ok("gate", "approve", "T-001", *CHAT)
        self.assertEqual((g["approved"], g["approved_by"], g["approved_via"]), (True, "x", "chat"))
        entries = self.ok("log", "--limit", "2")
        self.assertEqual([(e["event"], e["ref"]) for e in entries],
                         [("gate-approve", "prd/second"), ("gate-approve", "T-001")])

    def test_empty_approves_a_prd_and_unset_a_task(self):
        with unattended(""):
            self.assertTrue(self.ok("gate", "approve", "prd/second")["approved"])
        self.assertTrue(self.ok("gate", "approve", "T-001")["approved"])

    def test_the_refusal_comes_before_the_ref_is_read(self):
        self.fails("gate", "approve", "T-999", code=2, error="not-found")
        before = self.snapshot()
        with unattended():
            for ref in ("T-999", "prd/nope", "epic/login"):
                with self.subTest(ref=ref):
                    self.fails("gate", "approve", ref, code=1, error="unattended")
            # ... and before the other refusals an approval can get.
            self.fails("gate", "approve", "prd/login", code=1, error="unattended")  # already approved
            self.fails("gate", "approve", "prd/second", "--via", "chat", "--as", "x", code=1, error="unattended")
        self.assertEqual(self.snapshot(), before)

    def test_gate_check_is_unchanged(self):
        self.ok("gate", "approve", "prd/second")
        for ref in ("prd/second", "prd/login", "T-001", "T-999", "epic/login"):
            with self.subTest(ref=ref):
                plain = self.y("gate", "check", ref)
                with unattended():
                    self.assertEqual(self.y("gate", "check", ref), plain)
                self.assertEqual(self.text("gate", "check", ref), self.text("gate", "check", ref, env="1"))

    def test_json_envelope(self):
        with unattended():
            code, res = self.y("gate", "approve", "prd/second")
        self.assertEqual(code, 1)
        self.assertEqual(sorted(res), ["data", "errors", "next", "ok"])
        self.assertIs(res["ok"], False)
        self.assertEqual(len(res["errors"]), 1)
        self.assertEqual(res["errors"][0]["code"], "unattended")

    def test_the_message_names_no_command(self):
        with unattended():
            res = self.fails("gate", "approve", "T-001", error="unattended")
            code, out, err = self.text("gate", "approve", "T-001")
        message = res["errors"][0]["message"]
        self.assertIn("unattended", message)
        self.assertIn("person", message)
        self.assertIn("own session", message)
        for word in ("yanf", "gate approve", "--", "`"):
            self.assertNotIn(word, message)
        self.assertEqual(code, 1)
        self.assertIn(message, out + err)

    def test_every_caller_of_gates_approve_is_refused(self):
        # Refused in gates.approve itself, before the repo is touched: no repo is needed.
        with unattended():
            for kwargs in ({}, {"as_": "x", "via": "chat", "quote": "y"}, {"via": "nonsense"}):
                with self.subTest(kwargs=kwargs), self.assertRaises(YanfFail) as cm:
                    gates.approve(None, "prd/second", **kwargs)
                self.assertEqual((cm.exception.code, cm.exception.exit_code), ("unattended", 1))

    def text(self, *argv, env=None):
        """Run a command without --json; return (exit code, stdout, stderr)."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.ExitStack() as stack:
            if env is not None:
                stack.enter_context(unattended(env))
            stack.enter_context(contextlib.redirect_stdout(out))
            stack.enter_context(contextlib.redirect_stderr(err))
            code = cli.main([*argv, "--root", str(self.tmp)])
        return code, out.getvalue(), err.getvalue()


class HelpersClearTheVariableTest(unittest.TestCase):
    """A value in the developer's shell can't change a test's result."""

    def test_project_test_clears_and_restores_it(self):
        seen = {}

        class Scratch(ProjectTest):
            init = False

            def test_it(self):
                seen["value"] = os.environ.get(VAR, "<unset>")

        with unattended("1"):
            result = unittest.TestResult()
            Scratch("test_it").run(result)
            self.assertTrue(result.wasSuccessful(), result.errors + result.failures)
            self.assertEqual(seen, {"value": "<unset>"})
            self.assertEqual(os.environ.get(VAR), "1")  # put back afterwards

    def test_template_builds_clear_and_restore_it(self):
        with unattended("1"):
            with helpers._project_env():
                self.assertNotIn(VAR, os.environ)
            self.assertEqual(os.environ.get(VAR), "1")

    def test_an_approval_in_setup_works_with_it_set_in_the_shell(self):
        class Scratch(ProjectTest):
            def test_it(self):
                self.approved_prd()

        with unattended("1"):
            result = unittest.TestResult()
            Scratch("test_it").run(result)
        self.assertTrue(result.wasSuccessful(), result.errors + result.failures)


if __name__ == "__main__":
    unittest.main()
