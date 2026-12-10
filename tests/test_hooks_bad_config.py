"""A yanf.toml that exists but doesn't load fails closed (prd/config-fail-closed R2-R7).

PreToolUse denies Bash and edit calls and names the error; the one exception is an edit of the
control checkout's yanf.toml, which asks the person. No yanf.toml, other internal errors and
SubagentStop keep their behavior, and the hook process still exits 0.
"""

import json
import os
import shutil
import subprocess
from pathlib import Path
from unittest import mock

from helpers import BIN, ProjectTest, fresh_raise

from yanf import hooks
from yanf.config import Config
from yanf.errors import YanfError

IMPL = "yanf-sdlc:implementer"
SYNTAX_ERROR = b"a = 1\nb = = 2\n"  # the parse error is on line 2
EDIT_TOOLS = {
    "Edit": {"old_string": "a", "new_string": "b"},
    "Write": {"content": "x"},
    "MultiEdit": {"edits": [{"old_string": "a", "new_string": "b"}]},
}


class UnresolvablePath(type(Path())):
    """A path whose resolve() fails, as on a symlink loop."""

    def resolve(self, strict=False):
        raise OSError("can't resolve")


class BadConfigTest(ProjectTest):
    """A project whose yanf.toml is broken by each test (`brake`)."""

    def setUp(self):
        super().setUp()
        self.toml = self.tmp / "yanf.toml"

    def brake(self, data=SYNTAX_ERROR):
        self.toml.write_bytes(data)

    def payload(self, tool, cwd=None, agent=None, **tool_input):
        payload = {"hook_event_name": "PreToolUse", "cwd": str(cwd or self.tmp), "tool_name": tool,
                   "tool_input": tool_input}
        if agent:
            payload["agent_type"] = agent
        return payload

    def pre(self, tool, cwd=None, agent=None, **tool_input):
        """(decision, reason) for one PreToolUse call; ("allow", "") when the hook returns nothing."""
        out, code = hooks.handle("pre-tool-use", self.payload(tool, cwd, agent, **tool_input))
        self.assertEqual(code, 0)
        if out is None:
            return "allow", ""
        self.assertEqual(set(out), {"hookSpecificOutput"})
        specific = out["hookSpecificOutput"]
        self.assertEqual(specific["hookEventName"], "PreToolUse")
        return specific["permissionDecision"], specific["permissionDecisionReason"]

    def decision(self, tool, cwd=None, agent=None, **tool_input):
        return self.pre(tool, cwd, agent, **tool_input)[0]

    def bash(self, command, cwd=None, agent=None):
        return self.decision("Bash", cwd, agent, command=command)

    def edit(self, path, cwd=None, tool="Edit", agent=None):
        return self.decision(tool, cwd, agent, file_path=str(path), **EDIT_TOOLS[tool])

    def error_log(self):
        log = self.tmp / ".yanf/cache/hook-errors.log"
        return log.read_text() if log.exists() else ""


class DenyTest(BadConfigTest):
    def test_a_syntax_error_denies_bash_and_names_the_error(self):
        self.brake()
        decision, reason = self.pre("Bash", command="ls")
        self.assertEqual(decision, "deny")
        self.assertIn("line 2", reason)
        self.assertIn("not valid TOML", reason)
        self.assertIn(str(self.toml), reason)
        # the repair: edit the file, or see the error in a terminal
        self.assertIn("yanf", reason)
        self.assertIn("terminal", reason)

    def test_a_valid_file_is_not_denied(self):
        self.assertEqual(self.pre("Bash", command="ls"), ("allow", ""))
        self.assertEqual(self.edit(self.tmp / "src/x.py"), "allow")
        self.assertEqual(self.edit(self.toml), "ask")

    def test_every_bash_command_is_denied(self):
        self.brake()
        for command in ("ls", "printf '' > yanf.toml", "git checkout yanf.toml", "yanf status",
                        "gh pr merge 12", "yanf gate approve prd/x", ""):
            for agent in (None, IMPL):
                with self.subTest(command=command, agent=agent):
                    self.assertEqual(self.bash(command, agent=agent), "deny")

    def test_edits_other_than_the_control_yanf_toml_are_denied(self):
        self.brake()
        for tool in EDIT_TOOLS:
            for path in (self.tmp / "src/x.py", self.tmp / ".yanf/worktrees/T-001/yanf.toml",
                         self.tmp / "src/yanf.toml", self.tmp / ".yanf/prds/x.md", "/elsewhere/notes.md",
                         "/elsewhere/yanf.toml"):
                with self.subTest(tool=tool, path=str(path)):
                    self.assertEqual(self.edit(path, tool=tool), "deny")
        self.assertEqual(self.decision("NotebookEdit", notebook_path=str(self.tmp / "nb.ipynb"), new_source="x"),
                         "deny")
        # NotebookEdit is never the repair path, whatever it names.
        self.assertEqual(self.decision("NotebookEdit", notebook_path=str(self.toml), new_source="x"), "deny")
        self.assertEqual(self.decision("NotebookEdit", file_path=str(self.toml), new_source="x"), "deny")

    def test_an_edit_the_hook_cant_place_is_denied(self):
        self.brake()
        self.assertEqual(self.decision("Edit", old_string="a", new_string="b"), "deny")  # no file_path
        self.assertEqual(self.decision("Edit", file_path="", new_string="b"), "deny")
        self.assertEqual(self.decision("Edit", file_path=3, new_string="b"), "deny")
        self.assertEqual(self.decision("Write", file_path=["yanf.toml"], content="x"), "deny")
        self.assertEqual(self.decision("Write", file_path="yanf.toml\0", content="x"), "deny")
        with mock.patch.object(hooks, "Path", UnresolvablePath):  # the hook's paths only
            self.assertEqual(self.edit(self.toml), "deny")
            self.assertEqual(self.bash("ls"), "deny")
        # tool_input that isn't an object
        payload = self.payload("Edit")
        for tool_input in (None, "yanf.toml", [str(self.toml)]):
            payload["tool_input"] = tool_input
            out, code = hooks.handle("pre-tool-use", payload)
            self.assertEqual((out["hookSpecificOutput"]["permissionDecision"], code), ("deny", 0))
        self.assertEqual(self.error_log(), "")

    def test_other_tools_get_no_decision(self):
        self.brake()
        for tool in ("Read", "Grep", "Glob", "Task", ""):
            with self.subTest(tool=tool):
                self.assertEqual(self.pre(tool, file_path=str(self.tmp / "src/x.py")), ("allow", ""))

    def test_a_wrong_typed_key_denies(self):
        self.brake(b"gates = 3\n")
        decision, reason = self.pre("Bash", command="yanf gate approve prd/x")
        self.assertEqual(decision, "deny")
        self.assertIn("gates must be a table", reason)
        self.assertIn(str(self.toml), reason)
        for key in ("roles", "stage", "risk", "tracker", "lifecycle", "feedback", "git", "pm"):
            with self.subTest(key=key):
                self.brake(f"{key} = 3\n".encode())
                decision, reason = self.pre("Bash", command="ls")
                self.assertEqual(decision, "deny")
                self.assertIn(f"{key} must be", reason)

    def test_a_wrong_typed_forge_doesnt_turn_the_rules_off(self):
        # T-176's harness review: with T-176's load check alone, `forge = 3` raised bad-config, the
        # hook took it for "not a YANF project", and these two commands (denied on main, where the
        # file loaded) got no decision. They are denied again, now for the file.
        text = self.toml.read_text()
        self.assertIn('\nforge = "github"\n', text)
        self.brake(text.replace('\nforge = "github"\n', "\nforge = 3\n", 1).encode())
        for command in ("gh pr merge 12", "yanf gate approve prd/x"):
            with self.subTest(command=command):
                decision, reason = self.pre("Bash", command=command)
                self.assertEqual(decision, "deny")
                self.assertIn("forge must be a string", reason)
        self.assertEqual(self.edit(self.tmp / ".yanf/log.jsonl"), "deny")
        self.assertEqual(self.edit(self.tmp / "src/x.py", agent=IMPL), "deny")

    def test_a_non_utf8_file_denies(self):
        self.brake(b'a = "\xff"\n')
        decision, reason = self.pre("Bash", command="ls")
        self.assertEqual(decision, "deny")
        self.assertIn("not UTF-8", reason)
        self.assertIn(str(self.toml), reason)

    def test_a_broken_file_in_a_parent_folder_denies_below_it(self):
        self.brake()
        below = self.tmp / "other/project"
        below.mkdir(parents=True)
        decision, reason = self.pre("Bash", cwd=below, command="ls")
        self.assertEqual(decision, "deny")
        self.assertIn(str(self.toml), reason)


class RepairPathTest(BadConfigTest):
    def test_editing_the_control_yanf_toml_asks(self):
        self.brake()
        for tool in EDIT_TOOLS:
            with self.subTest(tool=tool):
                self.assertEqual(self.edit(self.toml, tool=tool), "ask")
                self.assertEqual(self.edit("yanf.toml", tool=tool), "ask")  # relative, cwd at the root
                self.assertEqual(self.edit(self.toml, tool=tool, agent=IMPL), "ask")
        decision, reason = self.pre("Edit", file_path=str(self.toml), **EDIT_TOOLS["Edit"])
        self.assertEqual(decision, "ask")
        self.assertIn("line 2", reason)
        self.assertIn(str(self.toml), reason)
        self.assertIn("terminal", reason)

    def test_path_forms(self):
        self.brake()
        (self.tmp / "src").mkdir()
        self.assertEqual(self.edit("src/../yanf.toml"), "ask")
        self.assertEqual(self.edit(self.tmp / "src/../yanf.toml"), "ask")
        self.assertEqual(self.edit("./yanf.toml"), "ask")
        self.assertEqual(self.edit("yanf.toml", cwd=self.tmp / "src"), "deny")
        self.assertEqual(self.edit("../yanf.toml", cwd=self.tmp / "src"), "ask")
        self.assertEqual(self.edit("src/yanf.toml"), "deny")

    def test_a_relative_path_from_a_task_worktree_is_denied(self):
        # Not a git worktree here: the directory is below the root, so the root is found by
        # walking up. WorktreeTest covers the redirect from a real one.
        self.brake()
        wt = self.tmp / ".yanf/worktrees/T-001"
        wt.mkdir(parents=True)
        self.assertEqual(self.edit("yanf.toml", cwd=wt), "deny")  # resolves to the worktree's copy
        self.assertEqual(self.edit(wt / "yanf.toml"), "deny")
        self.assertEqual(self.edit(wt / "yanf.toml", cwd=wt, agent=IMPL), "deny")

    def test_a_worktree_symlink_to_the_control_copy_asks(self):
        # The worktree's yanf.toml is a symlink to the control checkout's: the edit would change
        # the control copy, so it resolves to it and is the repair path.
        self.brake()
        wt = self.tmp / ".yanf/worktrees/T-001"
        wt.mkdir(parents=True)
        (wt / "yanf.toml").symlink_to(self.toml)
        self.assertEqual(self.edit(wt / "yanf.toml"), "ask")
        self.assertEqual(self.edit("yanf.toml", cwd=wt), "ask")

    def test_a_control_yanf_toml_that_is_a_symlink_asks(self):
        # Both sides are resolved, so the link and its target compare equal.
        elsewhere = self.tmp.with_name(f"{self.tmp.name}-elsewhere")
        elsewhere.mkdir()
        self.addCleanup(shutil.rmtree, elsewhere, True)
        target = elsewhere / "shared.toml"
        target.write_bytes(SYNTAX_ERROR)
        self.toml.unlink()
        self.toml.symlink_to(target)
        self.assertEqual(self.bash("ls"), "deny")
        self.assertEqual(self.edit(self.toml), "ask")
        self.assertEqual(self.edit("yanf.toml"), "ask")
        self.assertEqual(self.edit(target), "ask")  # the same file by its other name
        self.assertEqual(self.edit(elsewhere / "other.toml"), "deny")


class WorktreeTest(BadConfigTest):
    """A real task worktree: its own yanf.toml is valid, the control checkout's is broken."""

    def setUp(self):
        super().setUp()
        self.git("init", "-q", "-b", "main")
        self.git("add", "-A")
        self.git("-c", "user.name=T", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false",
                 "commit", "-q", "-m", "init")
        self.wt = self.tmp / ".yanf/worktrees/T-001"
        self.git("worktree", "add", "-q", "-b", "t-001", str(self.wt))
        self.assertTrue((self.wt / "yanf.toml").is_file())
        self.brake()

    def test_bash_in_a_worktree_is_denied_for_the_control_file(self):
        decision, reason = self.pre("Bash", cwd=self.wt, command="ls")
        self.assertEqual(decision, "deny")
        self.assertIn(str(self.toml), reason)
        self.assertNotIn(str(self.wt), reason)
        self.assertIn("line 2", reason)

    def test_the_worktrees_copy_is_not_the_repair_path(self):
        self.assertEqual(self.edit("yanf.toml", cwd=self.wt), "deny")
        self.assertEqual(self.edit(self.wt / "yanf.toml", cwd=self.wt, agent=IMPL), "deny")
        self.assertEqual(self.edit(self.wt / "src/x.py", cwd=self.wt, agent=IMPL), "deny")
        self.assertEqual(self.edit(self.toml, cwd=self.wt), "ask")

    def test_a_worktree_symlink_to_the_control_copy_asks(self):
        # As in RepairPathTest: the link resolves to the control checkout's file.
        (self.wt / "yanf.toml").unlink()
        (self.wt / "yanf.toml").symlink_to(self.toml)
        self.assertEqual(self.edit("yanf.toml", cwd=self.wt), "ask")
        self.assertEqual(self.bash("ls", cwd=self.wt), "deny")


class InRuleTest(BadConfigTest):
    """Errors raised while a rule runs, with a yanf.toml that loaded."""

    def raising(self, exc_type, *args):
        return mock.patch.object(Config, "roles", new_callable=mock.PropertyMock,
                                 side_effect=fresh_raise(exc_type, *args))

    def test_bad_config_while_reading_a_setting_denies(self):
        with self.raising(YanfError, "yanf.toml: roles is unusable", "bad-config"):
            decision, reason = self.pre("Edit", agent=IMPL, file_path=str(self.tmp / "src/x.py"),
                                        **EDIT_TOOLS["Edit"])
        self.assertEqual(decision, "deny")
        self.assertIn("roles is unusable", reason)
        self.assertIn(str(self.toml), reason)
        self.assertEqual(self.error_log(), "")

    def test_bad_config_in_a_bash_rule_denies(self):
        with mock.patch.object(hooks, "_bash", side_effect=fresh_raise(YanfError, "yanf.toml: nope", "bad-config")):
            self.assertEqual(self.bash("ls"), "deny")

    def test_another_yanf_error_fails_open_and_is_logged(self):
        with self.raising(YanfError, "something else", "other-code"):
            self.assertEqual(self.pre("Edit", agent=IMPL, file_path=str(self.tmp / "src/x.py"),
                                      **EDIT_TOOLS["Edit"]), ("allow", ""))
        log = self.error_log()
        self.assertIn("something else", log)
        self.assertIn("PreToolUse Edit", log)

    def test_another_exception_fails_open_and_is_logged(self):
        with self.raising(RuntimeError, "a hook bug"):
            self.assertEqual(self.pre("Edit", agent=IMPL, file_path=str(self.tmp / "src/x.py"),
                                      **EDIT_TOOLS["Edit"]), ("allow", ""))
        self.assertIn("RuntimeError: a hook bug", self.error_log())

    def test_an_unreadable_file_still_fails_open(self):
        # PRD Failure Behavior: an OSError from reading yanf.toml is an internal error (R5).
        with mock.patch.object(Config, "load", side_effect=fresh_raise(PermissionError, "denied")):
            self.assertEqual(self.pre("Bash", command="ls"), ("allow", ""))
        self.assertIn("PermissionError", self.error_log())


class UnchangedTest(BadConfigTest):
    def stop(self, agent=IMPL, message="I finished T-001."):
        return hooks.handle("subagent-stop", {"hook_event_name": "SubagentStop", "cwd": str(self.tmp),
                                              "agent_type": agent, "last_assistant_message": message,
                                              "stop_hook_active": False})

    def test_no_yanf_toml_is_no_decision(self):
        self.toml.unlink()
        self.assertEqual(self.pre("Bash", command="gh pr merge 1"), ("allow", ""))
        self.assertEqual(self.edit(self.tmp / "src/x.py"), "allow")
        self.assertEqual(self.edit(self.toml), "allow")
        self.assertEqual(self.stop(), (None, 0))

    def test_subagent_stop_with_a_broken_file_is_no_decision(self):
        for data in (SYNTAX_ERROR, b"gates = 3\n", b'a = "\xff"\n'):
            with self.subTest(data=data):
                self.brake(data)
                self.assertEqual(self.stop(), (None, 0))

    def test_another_event_with_a_broken_file_is_no_decision(self):
        self.brake()
        self.assertEqual(hooks.handle("session-start", {"cwd": str(self.tmp)}), (None, 0))


class ProcessTest(BadConfigTest):
    """`yanf hook` as Claude Code runs it: exit 0, and hook JSON or nothing on stdout."""

    def run_hook(self, event, payload):
        env = {k: v for k, v in os.environ.items() if k != "YANF_ROOT"}
        p = subprocess.run([str(BIN), "hook", event], input=json.dumps(payload), capture_output=True, text=True,
                           env=env)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertNotIn("Traceback", p.stderr)
        return json.loads(p.stdout) if p.stdout else None

    def test_deny(self):
        self.brake()
        out = self.run_hook("pre-tool-use", self.payload("Bash", command="ls"))
        self.assertEqual(out["hookSpecificOutput"]["hookEventName"], "PreToolUse")
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn(str(self.toml), out["hookSpecificOutput"]["permissionDecisionReason"])

    def test_ask(self):
        self.brake()
        out = self.run_hook("pre-tool-use", self.payload("Edit", file_path=str(self.toml), **EDIT_TOOLS["Edit"]))
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "ask")

    def test_no_decision(self):
        self.brake(b'a = "\xff"\n')
        self.assertIsNone(self.run_hook("pre-tool-use", self.payload("Read", file_path=str(self.toml))))
        self.assertIsNone(self.run_hook("subagent-stop", {
            "hook_event_name": "SubagentStop", "cwd": str(self.tmp), "agent_type": IMPL,
            "last_assistant_message": "I finished T-001.", "stop_hook_active": False}))
        self.toml.unlink()
        self.assertIsNone(self.run_hook("pre-tool-use", self.payload("Bash", command="ls")))
