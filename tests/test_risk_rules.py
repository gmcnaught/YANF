"""Impact rules: floors from scope and diff; raising is open, lowering is human-only."""

import subprocess
from pathlib import Path

from helpers import (
    ProjectTest,
    approve_prd,
    init_project,
    module_template,
    run_yanf,
    template_project,
    template_steps,
)

from yanf import hooks, risk

RULES = '''
[[risk.impact_rule]]
paths = ["src/auth/**"]
min   = "high"
why   = "security"

[[risk.impact_rule]]
paths = ["docs/**"]
min   = "low"
why   = "docs"
'''


def rules_and_epic(path):
    """RiskRuleTest's project: RULES, test = "true", the approved PRD and the epic `login`."""
    root = template_project(path)
    cfg = root / "yanf.toml"
    cfg.write_text(cfg.read_text() + RULES)
    cfg.write_text(cfg.read_text().replace("[feedback]\nbudget_seconds = 120\n",
                                           '[feedback]\nbudget_seconds = 120\ntest = "true"\n', 1))
    approve_prd(path)
    run_yanf(root, "new", "epic", "login")


RULES_TEMPLATE = template_steps(init_project, rules_and_epic)  # built once per module, copied per test


class GlobOverlapTest(ProjectTest):
    init = False

    def test_overlap(self):
        o = risk.globs_overlap
        self.assertTrue(o("src/auth/**", "src/**"))
        self.assertTrue(o("src/auth/**", "src/auth/login.py"))
        self.assertTrue(o("src/auth/**", "src/auth/*.py"))
        self.assertFalse(o("src/auth/**", "src/api/**"))
        self.assertFalse(o("src/auth/**", "README.md"))
        self.assertTrue(o("**/*.sql", "migrations/001.sql"))


class RiskRuleTest(ProjectTest):
    init = False  # the template is an initialized project

    def setUp(self):
        template = module_template(RULES_TEMPLATE)  # before super().setUp(): a failed build leaves no dirs
        super().setUp()
        self.use_template(template)

    def test_new_task_is_raised_to_the_floor(self):
        d = self.ok("new", "task", "login", "Session", "--scope", "src/auth/**,tests/**",
                    "--impact", "low", "--likelihood", "low")
        self.assertEqual(d["risk"], "medium")  # impact raised to high: high × low = medium
        self.assertEqual(self.ok("show", "T-001")["meta"]["impact"], "high")
        self.assertEqual(self.ok("new", "task", "login", "Copy", "--scope", "docs/**",
                                 "--impact", "low", "--likelihood", "low")["risk"], "low")

    def test_unscoped_task_gets_every_floor(self):
        self.ok("new", "task", "login", "Anything")
        self.assertEqual(self.ok("show", "T-001")["meta"]["impact"], "high")

    def test_validate_and_set(self):
        self.ok("new", "task", "login", "Session", "--scope", "src/auth/**", "--impact", "high",
                "--likelihood", "low")
        self.fails("risk", "set", "T-001", "impact=medium", "--why", "small change", error="lowering")
        self.fails("risk", "set", "T-001", "impact=medium", "--why", "small", "--lower", error="below-risk-floor")
        d = self.ok("risk", "set", "T-001", "likelihood=medium", "--why", "touches token refresh")
        self.assertEqual(d["risk"], "high")
        self.ok("risk", "set", "T-001", "likelihood=low", "--why", "person says so", "--lower")
        a = self.ok("risk", "assess", "T-001")
        self.assertEqual((a["floor"], a["below_floor"]), ("high", False))
        # A hand edit below the floor is a validation error.
        p = self.tmp / ".yanf/epics/login/T-001.md"
        p.write_text(p.read_text().replace("impact: high", "impact: low"))
        self.assertIn("below-risk-floor", [i["code"] for i in self.fails("validate", "T-001")["data"]["issues"]])

    def test_hook_blocks_lowering(self):
        self.ok("new", "task", "login", "Session", "--scope", "src/api/**", "--impact", "medium",
                "--likelihood", "medium")
        task = self.tmp / ".yanf/epics/login/T-001.md"

        def edit(old, new):
            out, _ = hooks.handle("pre-tool-use", {"cwd": str(self.tmp), "tool_name": "Edit", "tool_input": {
                "file_path": str(task), "old_string": old, "new_string": new}})
            return out["hookSpecificOutput"]["permissionDecision"] if out else "allow"

        def bash(cmd):
            out, _ = hooks.handle("pre-tool-use", {"cwd": str(self.tmp), "tool_name": "Bash",
                                                   "tool_input": {"command": cmd}})
            return out["hookSpecificOutput"]["permissionDecision"] if out else "allow"

        self.assertEqual(edit("impact: medium", "impact: low"), "deny")
        self.assertEqual(edit("likelihood: medium", "likelihood: high"), "allow")
        self.assertEqual(bash("yanf risk set T-001 impact=low --why x --lower"), "deny")
        self.assertEqual(bash("yanf risk set T-001 impact=high --why x"), "allow")
        self.assertEqual(bash("sed -i 's/impact: medium/impact: low/' .yanf/epics/login/T-001.md"), "deny")


class DiffFloorTest(ProjectTest):
    """A change that touches more than its scope said can't open its PR at the old rating."""

    def setUp(self):
        super().setUp()
        p = self.tmp / "yanf.toml"
        p.write_text(p.read_text() + RULES)
        self.set_feedback('test = "true"')
        self.approved_prd()
        self.ok("new", "epic", "login")
        self.ok("new", "task", "login", "Copy", "--scope", "src/ui/**", "--impact", "low", "--likelihood", "low")
        self.fill_task("T-001", "login")
        for args in (("init", "-q", "-b", "main"), ("add", "-A"), ("commit", "-q", "-m", "start")):
            self.g(*args)

    def g(self, *args, cwd=None):
        return subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.com", *args],
                              cwd=cwd or self.tmp, check=True, capture_output=True, text=True).stdout

    def test_diff_raises_risk_before_pr(self):
        wt = Path(self.ok("start", "T-001")["worktree"])
        (wt / "src/auth").mkdir(parents=True)
        (wt / "src/auth/session.py").write_text("x = 1\n")
        self.g("add", "-A", cwd=wt)
        self.g("commit", "-q", "-m", "T-001: oops", cwd=wt)
        self.ok("check", "--task", "T-001")
        self.ok("advance", "T-001", "in-verify")
        a = self.fails("risk", "assess", "T-001", "--diff")["data"]
        self.assertEqual(a["outside_scope"], ["src/auth/session.py"])
        self.ok("review", "record", "T-001", "--verdict", "PASS")
        self.fails("advance", "T-001", "in-pr", error="risk-raised")
        self.ok("risk", "set", "T-001", "impact=high", "likelihood=medium", "--why", "touches auth")
        self.fails("advance", "T-001", "in-pr", error="gated")
        self.ok("gate", "approve", "T-001")
        self.ok("advance", "T-001", "in-pr")
