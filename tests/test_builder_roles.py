"""Tasks can name a builder role; hooks treat every builder like the implementer."""

from helpers import ProjectTest

from yanf import hooks


class BuilderRoleTest(ProjectTest):
    def setUp(self):
        super().setUp()
        self.ok("role", "new", "skill-author")
        p = self.tmp / "yanf.toml"
        s = p.read_text().replace('role     = "implementer"\nconsumes = ["task:open"]',
                                  'role     = "implementer"\nroles    = ["skill-author"]\nconsumes = ["task:open"]')
        p.write_text(s)
        self.approved_prd()
        self.ok("new", "epic", "login")

    def test_task_routes_to_its_builder(self):
        self.ok("new", "task", "login", "Skill", "--role", "skill-author", "--scope", "skills/**")
        self.fill_task("T-001", "login")
        act = self.ok("next")[0]
        self.assertEqual((act["component"]["role"], act["component"]["agent"]),
                         ("skill-author", "local:skill-author"))
        self.fails("new", "task", "login", "Nope", "--role", "reviewer", error="bad-role")
        self.assertNotIn("skill-author", self.ok("components")["unused_roles"])

    def test_builders_stay_in_worktrees(self):
        out, _ = hooks.handle("pre-tool-use", {"cwd": str(self.tmp), "tool_name": "Write", "agent_type": "skill-author",
                                               "tool_input": {"file_path": str(self.tmp / "skills/x.md"),
                                                              "content": "x"}})
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
