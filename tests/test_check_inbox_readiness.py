import unittest

from helpers import PROJECT_TEMPLATE, ProjectTest, module_template
from yanf import cli, components


class TemplateTest(ProjectTest):
    """Each test's project is a copy of an initialized project, built once per module."""

    init = False

    def setUp(self):
        template = module_template(PROJECT_TEMPLATE)  # before super().setUp(): a failed build leaves no dirs
        super().setUp()
        self.use_template(template)


class CheckTest(TemplateTest):
    def test_no_checks_is_a_failure(self):
        self.fails("check", error="no-checks")

    def test_failure_summary_and_suites(self):
        self.set_feedback('ok = "echo fine"\nbad = "echo boom; echo \'AssertionError: x != y\' >&2; exit 3"\n'
                          '[feedback.suites.qa]\ne2e = "true"')
        res = self.fails("check")
        by = {c["name"]: c for c in res["data"]["checks"]}
        self.assertTrue(by["ok"]["ok"])
        self.assertFalse(by["bad"]["ok"])
        self.assertEqual(by["bad"]["exit_code"], 3)
        self.assertIn("AssertionError: x != y", by["bad"]["summary"])
        self.assertIn("boom", by["bad"]["tail"])
        self.ok("check", "--only", "ok")
        self.ok("check", "--suite", "qa")
        self.fails("check", "--suite", "nope", error="no-suite")

    def test_timeout(self):
        self.set_feedback('slow = "sleep 5"\ntimeout_seconds = 1')
        res = self.fails("check")
        self.assertIn("timed out", res["data"]["checks"][0]["summary"][0])

    def test_over_budget(self):
        cfg = self.tmp / "yanf.toml"
        cfg.write_text(cfg.read_text().replace("budget_seconds = 120", 'budget_seconds = 0.01\nt = "sleep 0.1"'))
        self.assertTrue(self.ok("check")["over_budget"])


class InboxTest(TemplateTest):
    def test_order_and_kinds(self):
        self.ok("new", "prd", "a")
        self.fill_sections(".yanf/prds/a.md", __import__("helpers").FILLED_PRD)
        self.ok("advance", "prd/a", "in-review")
        self.approved_prd("b")
        self.ok("new", "epic", "b")
        self.ok("new", "task", "b", "Risky", "--impact", "high", "--likelihood", "high")
        self.ok("new", "task", "b", "Plain")
        self.fill_task("T-002", "b")
        self.ok("advance", "T-002", "in-progress")
        self.ok("advance", "T-002", "blocked", "--why", "need a decision")
        kinds = [(i["kind"], i["ref"]) for i in self.ok("inbox")]
        self.assertEqual(kinds, [("approve-prd", "prd/a"), ("approve-plan", "T-001"), ("blocked", "T-002")])

    def test_stale_and_repeated_failures(self):
        import os
        self.set_feedback('test = "true"')
        self.approved_prd()
        self.ok("new", "epic", "login")
        self.ok("new", "task", "login", "A")
        self.fill_task("T-001", "login")
        os.environ["YANF_NOW"] = "2026-01-01T00:00:00Z"
        self.ok("advance", "T-001", "in-progress")
        for _ in range(3):
            self.ok("check", "--task", "T-001")
            self.ok("advance", "T-001", "in-verify")
            self.ok("review", "record", "T-001", "--verdict", "FAIL")
        os.environ["YANF_NOW"] = "2026-01-10T00:00:00Z"
        kinds = {i["kind"] for i in self.ok("inbox")}
        self.assertEqual(kinds, {"verify-failing", "stale"})

    def test_empty(self):
        self.assertEqual(self.ok("inbox"), [])


class ReadinessTest(TemplateTest):
    def test_bare_project_scores_low_with_fixes(self):
        d = self.ok("readiness")
        self.assertLess(d["score"], 50)
        self.assertTrue(d["fixes"])

    def test_prepared_project_scores_high(self):
        t = self.tmp
        (t / "README.md").write_text("# Project\n" + "\n".join(f"line {i}" for i in range(25)))
        (t / "CLAUDE.md").write_text("Run tests with pytest.\n")
        (t / "ARCHITECTURE.md").write_text("Modules.\n")
        (t / "app").mkdir()
        (t / "app" / "README.md").write_text("App module.\n")
        (t / "app" / "core.py").write_text("x = 1\n")
        (t / "tests").mkdir()
        (t / "tests" / "test_core.py").write_text("def test(): pass\n")
        (t / ".github" / "workflows").mkdir(parents=True)
        (t / ".github" / "workflows" / "ci.yml").write_text("on: push\njobs: {hygiene: {steps: "
                                                            "[{run: pre-commit run --all-files}]}}\n")
        (t / ".pre-commit-config.yaml").write_text("repos: []\n")
        self.set_feedback('test = "true"')
        d = self.ok("readiness", "--run")
        self.assertEqual(d["score"], 100, [c for c in d["checks"] if c["status"] != "pass"])
        self.git("init", "-q")
        self.git("add", "-A")
        self.assertEqual(self.ok("readiness")["score"], 100)  # same answer via git ls-files

    def test_reports_whether_ci_runs_a_pre_commit_config(self):
        def hygiene():
            return next(c for c in self.ok("readiness")["checks"] if c["id"] == "hygiene")

        t = self.tmp
        self.assertEqual((hygiene()["status"], hygiene()["detail"]), ("fail", "no .pre-commit-config.yaml"))
        self.assertIn("pre-commit run --all-files", hygiene()["fix"])
        self.assertIn("--hook-stage manual gitleaks-dir", hygiene()["fix"])  # the scan of committed files
        (t / ".pre-commit-config.yaml").write_text("repos: []\n")
        (t / ".github" / "workflows").mkdir(parents=True)
        (t / ".github" / "workflows" / "ci.yml").write_text("on: push\n")
        self.assertEqual((hygiene()["status"], hygiene()["detail"]),
                         ("warn", "a pre-commit config that CI doesn't run"))
        (t / ".github" / "workflows" / "ci.yml").write_text("on: push\njobs: {hygiene: {steps: "
                                                            "[{run: pre-commit run --all-files}]}}\n")
        self.assertEqual((hygiene()["status"], hygiene()["detail"], hygiene()["fix"]),
                         ("pass", "run by .github/workflows/ci.yml", None))


class ComponentsTest(TemplateTest):
    def test_bindings(self):
        # Merged from three tests (tests/condensed/rest.txt). Each case checks the components
        # report for its own yanf.toml, written from the template's, so the cases share a project.
        cfg = self.tmp / "yanf.toml"
        default = cfg.read_text()
        with self.subTest(case="default_template_has_no_errors"):
            rep = self.ok("components")
            self.assertEqual([i for i in rep["issues"] if i["severity"] == "error"], [])
            sync = next(s for s in rep["stages"] if s["stage"] == "sync")
            self.assertEqual(sync["components"][0]["status"], "ok")
        with self.subTest(case="bad_bindings"):
            s = default
            s = s.replace('script = "yanf tracker sync"', 'script = "yanf frobnicate"')
            s = s.replace('role     = "architect"', 'role     = "nobody"')
            s += '\n[stage.extra]\nskill = "local:missing"\n'
            cfg.write_text(s)
            rep = self.fails("components")["data"]
            msgs = " ".join(i["message"] for i in rep["issues"])
            self.assertIn("frobnicate", msgs)
            self.assertIn("'nobody' isn't bound", msgs)
            self.assertIn("not in [lifecycle].stages", msgs)
        with self.subTest(case="local_and_builtin_agents_resolve"):
            (self.tmp / ".claude" / "agents").mkdir(parents=True)
            (self.tmp / ".claude" / "agents" / "sec.md").write_text("---\nname: sec\n---\n")
            s = default.replace('architect       = "yanf-sdlc:software-architect"',
                                'architect       = "Plan"\nsecurity = "local:sec"')
            cfg.write_text(s.replace('role     = "architect"', 'role     = "security"'))
            rep = self.ok("components")
            plan = next(s for s in rep["stages"] if s["stage"] == "plan")
            self.assertEqual(plan["components"][-1]["status"], "ok")
            self.assertIn("architect", rep["unused_roles"])

    def test_known_scripts_match_cli(self):
        self.assertEqual(set(cli.COMMANDS), components.KNOWN_SCRIPTS)


if __name__ == "__main__":
    unittest.main()
