"""Chat approvals: opt-in, main conversation only, always recorded as such."""

from helpers import (
    FILLED_PRD,
    ProjectTest,
    fill_sections_in,
    init_project,
    module_template,
    run_yanf,
    template_project,
    template_steps,
)

from yanf import hooks


def prd_in_review(path):
    """The PRD `login`, filled and in review."""
    root = template_project(path)
    run_yanf(root, "new", "prd", "login")
    fill_sections_in(root / ".yanf/prds/login.md", FILLED_PRD)
    run_yanf(root, "advance", "prd/login", "in-review")


IN_REVIEW_TEMPLATE = template_steps(init_project, prd_in_review)  # built once per module, copied per test


class ChatApprovalTest(ProjectTest):
    init = False  # the template is an initialized project

    def setUp(self):
        template = module_template(IN_REVIEW_TEMPLATE)  # before super().setUp(): a failed build leaves no dirs
        super().setUp()
        self.use_template(template)

    def enable(self):
        p = self.tmp / "yanf.toml"
        p.write_text(p.read_text() + "\n[gates]\nchat_approvals = true\n")

    def bash(self, command, agent=None):
        payload = {"cwd": str(self.tmp), "tool_name": "Bash", "tool_input": {"command": command}}
        if agent:
            payload["agent_type"] = agent
        out, _ = hooks.handle("pre-tool-use", payload)
        return out["hookSpecificOutput"]["permissionDecision"] if out else "allow"

    def test_off_by_default(self):
        self.fails("gate", "approve", "prd/login", "--via", "chat", "--as", "Pat", "--quote", "approve",
                   error="chat-approvals-off")
        cmd = 'yanf gate approve prd/login --via chat --as Pat --quote "approve prd/login"'
        self.assertEqual(self.bash(cmd), "deny")
        self.assertNotIn("reply in chat", self.ok("packet", "prd/login")["markdown"])

    def test_recorded_as_chat(self):
        self.enable()
        self.fails("gate", "approve", "prd/login", "--via", "chat", "--as", "Pat", error="needs-quote")
        g = self.ok("gate", "approve", "prd/login", "--via", "chat", "--as", "Pat", "--quote", "approve prd/login")
        self.assertEqual((g["approved_by"], g["approved_via"]), ("Pat", "chat"))
        meta = self.ok("show", "prd/login")["meta"]
        self.assertEqual(meta["approved_quote"], "approve prd/login")
        entry = self.ok("log", "--limit", "1")[-1]
        self.assertEqual((entry["via"], entry["quote"]), ("chat", "approve prd/login"))

    def test_terminal_approval_says_so(self):
        g = self.ok("gate", "approve", "prd/login")
        self.assertEqual(g["approved_via"], "terminal")

    def test_hook_allows_only_the_main_conversation(self):
        self.enable()
        good = 'yanf gate approve prd/login --via chat --as Pat --quote "approve prd/login"'
        self.assertEqual(self.bash(good), "allow")
        self.assertEqual(self.bash(good, agent="yanf-sdlc:senior-product-manager"), "deny")
        self.assertEqual(self.bash("yanf gate approve prd/login"), "deny")
        self.assertEqual(self.bash("yanf gate approve prd/login --via chat --as Pat"), "deny")
        self.assertEqual(self.bash(good + " && yanf gate approve T-001"), "deny")

    def test_hints_offer_chat(self):
        self.enable()
        self.assertIn("reply in chat: **approve prd/login**", self.ok("packet", "prd/login")["markdown"])
        self.assertIn("reply in chat: approve prd/login", self.ok("inbox")[0]["action"])

    def test_agents_cant_edit_the_channel(self):
        self.enable()
        self.ok("gate", "approve", "prd/login", "--via", "chat", "--as", "Pat", "--quote", "approve")
        prd = self.tmp / ".yanf/prds/login.md"
        out, _ = hooks.handle("pre-tool-use", {"cwd": str(self.tmp), "tool_name": "Edit", "tool_input": {
            "file_path": str(prd), "old_string": "approved_via: chat", "new_string": "approved_via: terminal"}})
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
