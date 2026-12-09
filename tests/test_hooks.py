"""Hook rules: what agents can't do, whatever a prompt says."""

import json
import subprocess

from helpers import BIN, ProjectTest, module_template, template_project

from yanf import hooks

IMPL = "yanf-sdlc:implementer"
PM = "yanf-sdlc:senior-product-manager"


def login_project(base=None):
    """A template build function for the hook tests' project: `test = "true"` feedback, `[git] base`
    when given, an approved PRD `login`, epic `login` and task T-001. It runs ProjectTest's own helpers
    on the template, so their checks still run, once per module instead of once per test."""

    def build(path):
        builder = ProjectTest()  # not run as a test; lends its helpers to the build
        builder.tmp = template_project(path)
        builder.tmp.mkdir()
        builder.ok("init")
        builder.set_feedback('test = "true"')
        if base:
            cfg = builder.tmp / "yanf.toml"
            cfg.write_text(cfg.read_text() + f'\n[git]\nbase = "{base}"\n')
        builder.approved_prd()
        builder.ok("new", "epic", "login")
        builder.ok("new", "task", "login", "Model", "--scope", "src/models/**,tests/*.py")
        builder.fill_task("T-001", "login")

    build.__name__ = f"login_project(base={base!r})"
    return build


LOGIN = login_project()
LOGIN_DEVELOP = login_project("develop")


class HookTest(ProjectTest):
    init = False  # the template is an initialized project

    def setUp(self):
        super().setUp()
        self.use_template(module_template(LOGIN))

    def pre(self, tool, agent=None, **tool_input):
        payload = {"hook_event_name": "PreToolUse", "cwd": str(self.tmp), "tool_name": tool,
                   "tool_input": tool_input}
        if agent:
            payload["agent_type"] = agent
        out, code = hooks.handle("pre-tool-use", payload)
        self.assertEqual(code, 0)
        return out["hookSpecificOutput"]["permissionDecision"] if out else "allow"

    def bash(self, command, agent=None):
        return self.pre("Bash", agent, command=command)

    # -- Bash ---------------------------------------------------------------

    def test_people_only_commands(self):
        self.assertEqual(self.bash("yanf gate approve prd/login"), "deny")
        self.assertEqual(self.bash("python3 plugins/yanf/bin/yanf advance T-001 in-verify --allow-unchecked"), "deny")
        self.assertEqual(self.bash("yanf review record T-001 --verdict PASS --allow-unchecked"), "deny")
        self.assertEqual(self.bash("gh pr merge 12 --squash"), "deny")
        self.assertEqual(self.bash("cd x && glab mr merge 3"), "deny")
        self.assertEqual(self.bash("yanf gate check prd/login"), "allow")
        self.assertEqual(self.bash("yanf advance T-001 in-progress"), "allow")

    def test_merge_through_the_host_api_is_denied(self):
        merge = "Merging is for people. Leave the pull request for the user to review and merge."
        mutation = "gh api graphql -f query='mutation { %s(input: {...}) { clientMutationId } }'"
        cases = [
            # the existing commands
            ("gh pr merge 12 --squash", "deny"),
            ("gh stack merge", "deny"),
            ("cd x && glab mr merge 3", "deny"),
            # REST
            ("gh api -X PUT repos/o/r/pulls/9/merge", "deny"),
            ("gh api -X PUT /repos/o/r/pulls/9/merge-async", "deny"),
            ("gh api --method PUT /repos/o/r/pulls/9/merge -f merge_method=squash", "deny"),
            ("gh api pulls/9/merge", "deny"),
            ("cd x && gh  api -X PUT repos/o/r/pulls/9/merge", "deny"),
            ("gh api repos/o/r/pulls/9/merge", "deny"),  # a GET: accepted false positive
            ("glab api -X PUT projects/1/merge_requests/9/merge", "deny"),
            ("glab api --method PUT /projects/o%2Fr/merge_requests/9/merge", "deny"),
            # REST with a shell variable or a placeholder where the number goes
            ("gh api -X PUT repos/o/r/pulls/$N/merge", "deny"),
            ("gh api -X PUT repos/o/r/pulls/${N}/merge", "deny"),
            ("gh api -X PUT repos/o/r/pulls/{n}/merge", "deny"),
            ("gh api -X PUT repos/o/r/pulls/$N/merge-async", "deny"),
            ("gh api -X PUT repos/o/r/pulls/${N}/merge-async", "deny"),
            ("gh api -X PUT repos/o/r/pulls/{n}/merge-async", "deny"),
            ("glab api -X PUT projects/1/merge_requests/$N/merge", "deny"),
            ("glab api -X PUT projects/1/merge_requests/${N}/merge", "deny"),
            ("glab api -X PUT projects/1/merge_requests/{n}/merge", "deny"),
            # GraphQL
            (mutation % "mergePullRequest", "deny"),
            (mutation % "enqueuePullRequest", "deny"),
            ("gh api graphql -F query=@q.graphql -f name=mergePullRequest", "deny"),
            ("gh api graphql -f query='\nmutation {\n  mergePullRequest(input: {}) { clientMutationId }\n}'", "deny"),
            ("gh api -H 'X-Flag: 1' graphql -f query='mutation { enqueuePullRequest(input: {}) { x } }'", "deny"),
            # reads
            ("gh api repos/o/r/pulls/9", "allow"),
            ("gh api repos/o/r/pulls/9/commits", "allow"),
            ("gh api repos/o/r/pulls", "allow"),
            ("gh pr view 9", "allow"),
            ("gh api graphql -f query='{ viewer { login } }'", "allow"),
            ("glab api projects/1/merge_requests/9", "allow"),
            ("glab api projects/1/merge_requests/9/notes", "allow"),
            ("glab mr view 9", "allow"),
        ]
        for command, want in cases:
            with self.subTest(command=command):
                # One hooks.handle call per case, as bash() makes it, keeping the whole output
                # so the denial's message can be checked too.
                out, code = hooks.handle("pre-tool-use", {
                    "hook_event_name": "PreToolUse", "cwd": str(self.tmp), "tool_name": "Bash",
                    "tool_input": {"command": command}})
                self.assertEqual(code, 0)
                if want == "deny":
                    self.assertIsNotNone(out)
                    self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
                    self.assertEqual(out["hookSpecificOutput"]["permissionDecisionReason"], merge)
                else:
                    self.assertIsNone(out)

    def test_the_hook_reads_no_git_commands(self):
        # T-175: the code host's ruleset holds the base branch, and Claude Code permission rules
        # refuse the usual wrong pushes. The hook has no rule about pushes or git settings, so the
        # commands the old shell reader denied by mistake run, for every caller.
        for command in (
            "grep -rn 'git push' docs/",
            "cat > notes.md <<'EOF'\nSet it once with git config alias.co checkout, then git push.\nEOF",
            "git log --format=%s -5 | python3 -c 'import sys; print(sys.stdin.read())'",
            "git push origin refs/heads/yanf/login/T-001:refs/heads/yanf/login/T-001",
            "git log --oneline main",
        ):
            for agent in (None, IMPL):
                with self.subTest(command=command, agent=agent):
                    self.assertEqual(self.bash(command, agent), "allow")

    def test_merges_and_approvals_are_denied_to_subagents_too(self):
        for command in ("gh pr merge 12 --squash", "gh stack merge", "glab mr merge 3",
                        "gh api -X PUT repos/o/r/pulls/9/merge", "yanf gate approve prd/login",
                        'yanf gate approve prd/login --via chat --as Pat --quote "approve prd/login"'):
            for agent in (IMPL, PM):
                with self.subTest(command=command, agent=agent):
                    self.assertEqual(self.bash(command, agent), "deny")

    def test_shell_writes_to_approval_fields(self):
        self.assertEqual(self.bash("grep -n approved_by .yanf/prds/login.md"), "allow")
        self.assertEqual(self.bash("sed -i 's/approved_by: null/approved_by: me/' .yanf/prds/x.md"), "deny")
        self.assertEqual(self.bash("echo 'status: approved' > .yanf/prds/x.md"), "deny")

    # -- edits in the control checkout ---------------------------------------

    def test_approval_fields_only_by_gate(self):
        prd = self.tmp / ".yanf/prds/new.md"
        self.assertEqual(self.pre("Write", file_path=str(prd), content="---\nstatus: draft\napproved_by: null\n---\n"),
                         "allow")
        self.assertEqual(self.pre("Write", file_path=str(prd), content="---\nstatus: draft\napproved_by: Me\n---\n"),
                         "deny")
        self.assertEqual(self.pre("Edit", file_path=str(prd), old_string="draft", new_string="status: approved"),
                         "deny")
        task = self.tmp / ".yanf/epics/login/T-001.md"
        self.assertEqual(self.pre("Edit", file_path=str(task), old_string="x",
                                  new_string="plan_approved_by: 'Someone'"), "deny")

    def test_existing_approval_can_be_kept(self):
        # Rewriting an approved PRD keeps its approval lines; that adds nothing new.
        prd = self.tmp / ".yanf/prds/login.md"
        text = prd.read_text()
        self.assertIn("status: approved", text)
        self.assertEqual(self.pre("Write", file_path=str(prd), content=text + "\nmore\n"), "allow")
        self.assertEqual(self.pre("Write", file_path=str(prd),
                                  content=text.replace("approved_by: Test Person", "approved_by: Someone Else")), "deny")

    def test_audit_log_is_append_only(self):
        self.assertEqual(self.pre("Write", file_path=str(self.tmp / ".yanf/log.jsonl"), content=""), "deny")

    def test_planning_roles_dont_write_code(self):
        self.assertEqual(self.pre("Write", PM, file_path=str(self.tmp / "src/app.py"), content="x"), "deny")
        self.assertEqual(self.pre("Edit", PM, file_path=str(self.tmp / ".yanf/prds/login.md"),
                                  old_string="a", new_string="b"), "allow")
        self.assertEqual(self.pre("Write", None, file_path=str(self.tmp / "src/app.py"), content="x"), "allow")

    def test_implementer_stays_in_its_worktree(self):
        self.assertEqual(self.pre("Write", IMPL, file_path=str(self.tmp / "src/app.py"), content="x"), "deny")
        progress = self.tmp / ".yanf/epics/login/updates/T-001/progress.md"
        self.assertEqual(self.pre("Write", IMPL, file_path=str(progress), content="## today"), "allow")
        self.assertEqual(self.pre("Write", IMPL, file_path="/elsewhere/notes.md", content="x"), "allow")

    # -- edits in a task worktree -------------------------------------------

    def test_worktree_rules(self):
        wt = self.tmp / ".yanf/worktrees/T-001"
        self.assertEqual(self.pre("Write", IMPL, file_path=str(wt / "src/models/user.py"), content="x"), "allow")
        self.assertEqual(self.pre("Write", IMPL, file_path=str(wt / "tests/test_user.py"), content="x"), "allow")
        self.assertEqual(self.pre("Write", IMPL, file_path=str(wt / "src/api/routes.py"), content="x"), "ask")
        self.assertEqual(self.pre("Write", IMPL, file_path=str(wt / ".yanf/epics/login/T-001.md"), content="x"),
                         "deny")
        self.assertEqual(self.pre("Write", PM, file_path=str(wt / "src/models/user.py"), content="x"), "deny")

    def test_lifecycle_config_changes_ask(self):
        self.assertEqual(self.pre("Edit", None, file_path=str(self.tmp / "yanf.toml"),
                                  old_string="a", new_string="b"), "ask")
        wt = self.tmp / ".yanf/worktrees/T-001"
        self.assertEqual(self.pre("Edit", IMPL, file_path=str(wt / "yanf.toml"), old_string="a", new_string="b"),
                         "ask")
        self.assertEqual(self.pre("Write", IMPL, file_path=str(wt / "src/models/yanf.toml"), content="x"), "allow")

    def test_glob_match(self):
        g = hooks.glob_match
        self.assertTrue(g("src/**", "src/a/b.py"))
        self.assertTrue(g("src/**/*.py", "src/b.py"))
        self.assertTrue(g("*.md", "README.md"))
        self.assertFalse(g("*.md", "docs/README.md"))
        self.assertTrue(g("tests/test_?.py", "tests/test_a.py"))

    # -- SubagentStop -------------------------------------------------------

    def stop(self, agent, message, active=False):
        out, _ = hooks.handle("subagent-stop", {"hook_event_name": "SubagentStop", "cwd": str(self.tmp),
                                                "agent_type": agent, "last_assistant_message": message,
                                                "stop_hook_active": active})
        return out

    def test_implementer_cant_stop_mid_task(self):
        self.ok("advance", "T-001", "in-progress")
        out = self.stop(IMPL, "I finished T-001.")
        self.assertEqual(out["decision"], "block")
        self.assertIn("yanf check --task T-001", out["reason"])
        self.assertIsNone(self.stop(IMPL, "I finished T-001.", active=True))
        self.assertIsNone(self.stop(PM, "Wrote T-001."))
        self.ok("check", "--task", "T-001")
        self.ok("advance", "T-001", "in-verify")
        self.assertIsNone(self.stop(IMPL, "T-001 is ready for verify."))

    # -- plumbing -----------------------------------------------------------

    def test_not_a_yanf_project_allows_everything(self):
        out, code = hooks.handle("pre-tool-use", {"cwd": "/", "tool_name": "Bash",
                                                  "tool_input": {"command": "gh pr merge 1"}})
        self.assertEqual((out, code), (None, 0))

    def test_hook_command_speaks_hook_json(self):
        payload = {"hook_event_name": "PreToolUse", "cwd": str(self.tmp), "tool_name": "Bash",
                   "tool_input": {"command": "yanf gate approve prd/login"}}
        p = subprocess.run([str(BIN), "hook", "pre-tool-use"], input=json.dumps(payload), capture_output=True,
                           text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        out = json.loads(p.stdout)
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        p = subprocess.run([str(BIN), "hook", "pre-tool-use"], input="not json", capture_output=True, text=True)
        self.assertEqual((p.returncode, p.stdout), (0, ""))
