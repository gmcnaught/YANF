"""Approval packets, PR bodies and project roles."""

import tomllib

from helpers import ProjectTest


class PacketTest(ProjectTest):
    def setUp(self):
        super().setUp()
        self.set_feedback('test = "true"')

    def test_prd_packet(self):
        from helpers import FILLED_PRD
        self.ok("new", "prd", "login")
        self.fill_sections(".yanf/prds/login.md", FILLED_PRD)
        self.ok("advance", "prd/login", "in-review")
        d = self.ok("packet", "prd/login")
        self.assertEqual(d["kind"], "prd-approval")
        self.assertIn("yanf gate approve prd/login", d["markdown"])
        self.assertIn("Valid credentials create a session", d["markdown"])
        self.assertIn("meets the contract", d["markdown"])

    def test_plan_packet_and_pr_body(self):
        self.approved_prd()
        self.ok("new", "epic", "login")
        self.ok("new", "task", "login", "Payments", "--impact", "high", "--likelihood", "high",
                "--risk-why", "moves money", "--scope", "src/pay/**")
        self.fill_task("T-001", "login")
        d = self.ok("packet", "T-001")
        self.assertEqual(d["kind"], "plan-approval")
        self.assertIn("moves money", d["markdown"])
        self.assertIn("src/pay/**", d["markdown"])

        self.ok("gate", "approve", "T-001")
        self.fails("packet", "T-001", error="no-packet")
        self.ok("advance", "T-001", "in-progress")
        self.ok("check", "--task", "T-001")
        self.ok("advance", "T-001", "in-verify")
        self.ok("review", "record", "T-001", "--verdict", "PASS", "--summary", "Looks right.",
                "--guide", "src/pay/refund.py: the rounding", "--guide", "migration is irreversible")
        d = self.ok("packet", "T-001")
        self.assertEqual(d["kind"], "pull-request")
        md = d["markdown"]
        self.assertIn("### Review guide", md)
        self.assertIn("- src/pay/refund.py: the rounding", md)
        self.assertIn("| `test` | ✓ pass |", md)
        self.assertIn("Risk: high", md)
        self.assertLess(md.index("Review guide"), md.index("Verification"))


class RoleTest(ProjectTest):
    def test_role_new_scaffolds_and_binds(self):
        d = self.ok("role", "new", "security-reviewer", "--description", "Reviews auth changes.")
        self.assertEqual(d["agent"], ".claude/agents/security-reviewer.md")
        agent = (self.tmp / d["agent"]).read_text()
        self.assertIn("description: Reviews auth changes.", agent)
        self.assertIn("skills: [practice-security-reviewer]", agent)
        self.assertTrue((self.tmp / d["skill"]).is_file())
        with open(self.tmp / "yanf.toml", "rb") as f:
            cfg = tomllib.load(f)
        self.assertEqual(cfg["roles"]["security-reviewer"], "local:security-reviewer")
        self.assertIn("implementer", cfg["roles"])
        self.assertIn("lifecycle", cfg)  # later tables untouched
        comps = self.ok("components")
        self.assertIn("security-reviewer", comps["unused_roles"])
        self.fails("role", "new", "security-reviewer", error="exists")
        self.fails("role", "new", "Bad Name", code=2)
