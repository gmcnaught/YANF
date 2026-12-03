"""Hook rules that protect verify evidence: check.json and a verify report's
`commit:` are written only by `yanf check --task` and `yanf review record`."""

import contextlib

import test_hooks
from helpers import ProjectTest, module_template

IMPL = test_hooks.IMPL
PM = test_hooks.PM
UPD = ".yanf/epics/login/updates/T-001"
CHECK = f"{UPD}/check.json"
VERIFY = f"{UPD}/verify.md"
REPORT = """---
type: verify
task: T-001
result: PASS
commit: 0123456789abcdef0123456789abcdef01234567
---

# Verify T-001

## Summary
Looks good.
"""


class EvidenceHookTest(ProjectTest):
    # The same project HookTest builds; its helpers are borrowed, not inherited,
    # so test_hooks.py's own tests don't run twice.
    pre = test_hooks.HookTest.pre
    bash = test_hooks.HookTest.bash

    init = False  # the template is an initialized project
    both = None  # commands assertBash runs as both callers; None for every command

    def setUp(self):
        super().setUp()
        self.use_template(module_template(test_hooks.LOGIN))
        (self.tmp / UPD).mkdir(parents=True, exist_ok=True)

    def path(self, rel):
        return str(self.tmp / rel)

    def assertEdits(self, expected, tool, roles=(None, IMPL, PM), **tool_input):
        for agent in roles:
            with self.subTest(tool=tool, agent=agent, input=tool_input):
                self.assertEqual(self.pre(tool, agent, **tool_input), expected)

    @contextlib.contextmanager
    def main_caller_only(self, *both):
        """Run assertBash as the main conversation only, except for the commands in `both`. For loops
        over shell cases of a rule that doesn't read the caller (PRD test-suite-speed R11)."""
        self.both = both
        try:
            yield
        finally:
            self.both = None

    def assertBash(self, expected, command, cwd=None):
        for agent in (None, IMPL) if self.both is None or command in self.both else (None,):
            with self.subTest(command=command, agent=agent, cwd=cwd):
                if cwd is None:
                    self.assertEqual(self.bash(command, agent), expected)
                else:
                    from yanf import hooks
                    payload = {"hook_event_name": "PreToolUse", "cwd": str(cwd), "tool_name": "Bash",
                               "tool_input": {"command": command}}
                    if agent:
                        payload["agent_type"] = agent
                    out, code = hooks.handle("pre-tool-use", payload)
                    self.assertEqual(code, 0)
                    got = out["hookSpecificOutput"]["permissionDecision"] if out else "allow"
                    self.assertEqual(got, expected)

    def write_report(self, rel=VERIFY, text=REPORT):
        (self.tmp / rel).write_text(text)

    # -- check.json ----------------------------------------------------------

    def test_check_json_edits_denied(self):
        body = '{"ok": true, "head": "abc"}'
        self.assertEdits("deny", "Write", file_path=self.path(CHECK), content=body)  # doesn't exist yet
        (self.tmp / CHECK).write_text('{"ok": false}')
        self.assertEdits("deny", "Write", file_path=self.path(CHECK), content=body)
        self.assertEdits("deny", "Edit", file_path=self.path(CHECK), old_string="false", new_string="true")
        self.assertEdits("deny", "MultiEdit", file_path=self.path(CHECK),
                         edits=[{"old_string": "false", "new_string": "true"}])
        self.assertEdits("deny", "NotebookEdit", notebook_path=self.path(CHECK), new_source=body)
        # Any updates/<id>/ directory under .yanf, and a relative path from the project root.
        self.assertEdits("deny", "Write", file_path=self.path(".yanf/epics/other/updates/T-009/check.json"),
                         content=body)
        self.assertEdits("deny", "Write", file_path=CHECK, content=body)

    def test_check_json_elsewhere_is_not_evidence(self):
        # A project's own check.json, outside .yanf's updates, is ordinary code.
        self.assertEdits("allow", "Write", roles=(None,), file_path=self.path("src/check.json"), content="{}")
        self.assertEdits("allow", "Write", roles=(None, PM), file_path=self.path(f"{UPD}/progress.md"),
                         content="## today")

    # -- verify reports ------------------------------------------------------

    def test_changing_commit_denied(self):
        self.write_report()
        sha = "0123456789abcdef0123456789abcdef01234567"
        self.assertEdits("deny", "Edit", file_path=self.path(VERIFY), old_string=f"commit: {sha}",
                         new_string="commit: ffffffffffffffffffffffffffffffffffffffff")
        self.assertEdits("deny", "Edit", file_path=self.path(VERIFY), old_string=f"commit: {sha}\n",
                         new_string="")
        # Changing the value without quoting the key still changes `commit:`.
        self.assertEdits("deny", "Edit", file_path=self.path(VERIFY), old_string=sha, new_string="f" * 40)
        self.assertEdits("deny", "MultiEdit", file_path=self.path(VERIFY),
                         edits=[{"old_string": "Looks good.", "new_string": "Fine."},
                                {"old_string": f"commit: {sha}", "new_string": "commit: abc"}])
        self.assertEdits("deny", "Write", file_path=self.path(VERIFY),
                         content=REPORT.replace(f"commit: {sha}\n", ""))

    def test_adding_commit_denied(self):
        self.assertEdits("deny", "Write", file_path=self.path(VERIFY), content=REPORT)  # creating it
        self.write_report(text=REPORT.replace("commit: 0123456789abcdef0123456789abcdef01234567\n", ""))
        self.assertEdits("deny", "Edit", file_path=self.path(VERIFY), old_string="result: PASS",
                         new_string="result: PASS\ncommit: abc")
        self.assertEdits("deny", "Write", file_path=self.path(f"{UPD}/verify-2.md"), content=REPORT)
        self.assertEdits("deny", "NotebookEdit", notebook_path=self.path(VERIFY), new_source="commit: abc")

    def test_only_frontmatter_commit_counts(self):
        body = REPORT + "\ncommit: see the diff for details\n"
        self.write_report(text=body)
        self.assertEdits("allow", "Edit", file_path=self.path(VERIFY), old_string="commit: see the diff",
                         new_string="commit: see the second diff")
        self.assertEdits("allow", "Edit", file_path=self.path(VERIFY), old_string="commit: see the diff for details\n",
                         new_string="")
        self.assertEdits("allow", "Write", file_path=self.path(VERIFY), content=REPORT + "\ncommit: notes\n")
        # Moving the frontmatter value into the body still changes the frontmatter.
        sha_line = "commit: 0123456789abcdef0123456789abcdef01234567\n"
        self.assertEdits("deny", "Write", file_path=self.path(VERIFY),
                         content=REPORT.replace(sha_line, "") + "\n" + sha_line)

    def test_edits_that_keep_commit_allowed(self):
        self.write_report()
        self.assertEdits("allow", "Edit", file_path=self.path(VERIFY), old_string="Looks good.",
                         new_string="Looks good; one nit in the README.")
        self.assertEdits("allow", "MultiEdit", file_path=self.path(VERIFY),
                         edits=[{"old_string": "Looks good.", "new_string": "Fine."}])
        self.write_report(f"{UPD}/verify-1.md")
        self.assertEdits("allow", "Write", file_path=self.path(f"{UPD}/verify-1.md"),
                         content=REPORT.replace("Looks good.", "Archived."))
        # A report with no commit (written outside a git project) stays editable.
        self.assertEdits("allow", "Write", file_path=self.path(f"{UPD}/verify-3.md"),
                         content=REPORT.replace("commit: 0123456789abcdef0123456789abcdef01234567\n", ""))

    # -- Bash ----------------------------------------------------------------

    def test_shell_writes_denied(self):
        self.write_report()
        commands = (
            f"echo '{{\"ok\": true}}' > {CHECK}",
            f"sed -i 's/commit: a/commit: b/' {VERIFY}",
            f"echo '{{}}' >> {CHECK}",
            f"echo '{{}}' >| {CHECK}",
            f"true &> {CHECK}",
            f"true &>> {CHECK}",
            f"echo x 1> {CHECK}",
            f"echo x >{CHECK}",
            f'echo x > "{CHECK}"',
            f"echo x >& {CHECK}",
            f"exec 3<> {CHECK}",
            f"echo '{{}}' | tee {CHECK}",
            f"echo 'commit: b' > {VERIFY}",
            f"perl -pi -e 's/commit: a/commit: b/' {VERIFY}",
            f"sed -E -i.bak 's/commit: a/commit: b/' {VERIFY}",
            f"python3 -c \"import pathlib; pathlib.Path('{CHECK}').write_text('{{}}')\"",
            f"python3 -c \"open('{CHECK}', 'w').write('{{}}')\"",
            f"python3 -c \"open('{CHECK}', mode='a').write('{{}}')\"",
            f"python3 -c \"open('{CHECK}', 'r+').write('{{}}')\"",
            f"python3 -c \"import pathlib; pathlib.Path('{CHECK}').open('w').write('{{}}')\"",
            f"python3 -c \"import pathlib; pathlib.Path('{CHECK}').write_bytes(b'{{}}')\"",
            # The path argument wrapped in a call: no parenthesis matching to get past.
            f"python3 -c \"from pathlib import Path; open(Path('{CHECK}'),'w').write('x')\"",
            f"python3 -c \"import os; open(os.path.join('{CHECK}'),'w').write('x')\"",
            f"python3 -c \"open(str('{CHECK}'), \\\"ab\\\").write('x')\"",
            f"python3 -c \"import os; os.open('{CHECK}', os.O_WRONLY)\"",
            f"python3 -c \"import os; os.open('{CHECK}', os.O_CREAT | os.O_TRUNC)\"",
            f"perl -e 'open(F, \"+<\", \"{CHECK}\"); print F 1'",
            f"perl -e 'open(F, \">\", \"{CHECK}\"); print F 1'",
            f"bash -c 'echo x > {CHECK}'",
            f"cd {UPD} && echo '{{}}' > check.json",
            f"echo x > {self.tmp}/{CHECK}",
        )
        with self.main_caller_only(commands[0]):
            for command in commands:
                self.assertBash("deny", command)

    def test_shell_write_from_inside_updates_dir_denied(self):
        self.assertBash("deny", "echo '{}' > check.json", cwd=self.tmp / UPD)
        self.assertBash("deny", "echo x > ../../updates/T-001/check.json", cwd=self.tmp / UPD)

    def test_shell_reads_allowed(self):
        self.write_report()
        commands = (
            f"cat {CHECK} 2>/dev/null",
            f"cat {CHECK} 2>&1 | head",
            f'grep -n "commit:" {VERIFY} > /tmp/out.txt',
            f'grep -n "a->b" {CHECK}',
            f"cat {CHECK} >&2",
            "yanf check --task T-001",
            f"python3 -c 'import json; print(json.load(open(\"{CHECK}\")))'",
            f"python3 -c \"print(open('{CHECK}', 'r').read())\"",
            f"python3 -c \"print(open('{CHECK}', encoding='ascii').read())\"",
            f"python3 -c \"import pathlib; print(pathlib.Path('{CHECK}').open().read())\"",
            f"python3 -c \"import pathlib; print(pathlib.Path('{CHECK}').read_text())\"",
            "python3 plugins/yanf/bin/yanf review record T-001 --verdict PASS",
            # verify reports are protected only where the command mentions `commit:`.
            f"sed -i 's/Looks good/Fine/' {VERIFY}",
            # a check.json that isn't lifecycle evidence
            "echo '{}' > check.json",
            "echo '{}' > build/check.json",
        )
        with self.main_caller_only(commands[0]):
            for command in commands:
                self.assertBash("allow", command)

    def test_shell_deny_reason_points_to_reads(self):
        from yanf import hooks
        for command in (f"grep 'a' {CHECK}", f'grep "a" {CHECK}', f"echo x > {CHECK}"):
            with self.subTest(command=command):
                out, _ = hooks.handle("pre-tool-use", {"hook_event_name": "PreToolUse", "cwd": str(self.tmp),
                                                       "tool_name": "Bash", "tool_input": {"command": command}})
                reason = out["hookSpecificOutput"]["permissionDecisionReason"]
                self.assertIn("looks like a write", reason)
                self.assertIn("Read", reason)
                self.assertIn("Grep", reason)

    def test_existing_approval_rule_unchanged(self):
        self.assertBash("deny", "sed -i 's/approved_by: null/approved_by: me/' .yanf/prds/x.md")
        self.assertBash("allow", "grep -n approved_by .yanf/prds/login.md")

    # -- yanf's own writers --------------------------------------------------

    def test_yanf_check_still_writes_evidence(self):
        self.ok("advance", "T-001", "in-progress")
        self.ok("check", "--task", "T-001")
        self.assertTrue((self.tmp / CHECK).is_file())
