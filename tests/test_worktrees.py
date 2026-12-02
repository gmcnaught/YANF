"""Task worktrees: `yanf start`, shared state from inside a worktree, cleanup."""

import contextlib
import io
import json
import os
import subprocess
from pathlib import Path

from helpers import ProjectTest

from yanf import cli


class WorktreeTest(ProjectTest):
    def setUp(self):
        super().setUp()
        self.set_feedback('test = "test -f built.txt"')
        self.approved_prd()
        self.ok("new", "epic", "login")
        self.ok("new", "task", "login", "Model")
        self.ok("new", "task", "login", "API", "--depends", "T-001")
        for t in ("T-001", "T-002"):
            self.fill_task(t, "login")
        self.g("init", "-q", "-b", "main")
        self.g("add", "-A")
        self.g("commit", "-q", "-m", "start")

    def g(self, *args, cwd=None):
        return subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.com", *args],
                              cwd=cwd or self.tmp, check=True, capture_output=True, text=True).stdout

    def y_in(self, cwd, *argv):
        """Run yanf from a directory, without --root (as an agent in a worktree would)."""
        out = io.StringIO()
        saved = os.getcwd()
        os.chdir(cwd)
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                code = cli.main([*argv, "--json"])
        finally:
            os.chdir(saved)
        return code, json.loads(out.getvalue())

    def test_start_creates_worktree_and_shares_state(self):
        d = self.ok("start", "T-001")
        wt = Path(d["worktree"])
        self.assertEqual(wt, (self.tmp / ".yanf/worktrees/T-001").resolve())
        self.assertEqual((d["branch"], d["base"], d["status"]), ("yanf/login/T-001", "main", "in-progress"))
        self.assertEqual(self.g("branch", "--show-current", cwd=wt).strip(), "yanf/login/T-001")
        self.assertNotIn("worktrees", self.g("status", "--porcelain"))  # ignored in the control checkout

        # From inside the worktree, yanf reads and writes the control checkout's state.
        code, res = self.y_in(wt, "show", "T-001")
        self.assertEqual(code, 0)
        self.assertEqual(res["data"]["status"], "in-progress")
        self.assertTrue(res["data"]["path"].startswith(str(self.tmp.resolve() / ".yanf")))

        # Checks run against the worktree's code.
        self.fails("check", "--task", "T-001")
        (wt / "built.txt").write_text("ok")
        rep = self.ok("check", "--task", "T-001")
        self.assertEqual(Path(rep["cwd"]), wt)
        code, res = self.y_in(wt, "advance", "T-001", "in-verify")
        self.assertEqual(code, 0, res)

        # Starting again reuses the worktree.
        self.fails("start", "T-001", error="bad-state")

    def test_stacked_start_and_cleanup(self):
        wt = Path(self.ok("start", "T-001")["worktree"])
        self.fails("start", "T-002", error="blocked-by-deps")
        (wt / "built.txt").write_text("ok")
        self.g("add", "-A", cwd=wt)
        self.g("commit", "-q", "-m", "T-001", cwd=wt)
        self.ok("check", "--task", "T-001")
        self.ok("advance", "T-001", "in-verify")
        self.ok("review", "record", "T-001", "--verdict", "PASS")
        self.ok("advance", "T-001", "in-pr")

        d = self.ok("start", "T-002")
        self.assertEqual(d["base"], "yanf/login/T-001")
        self.assertTrue((Path(d["worktree"]) / "built.txt").is_file())  # built on T-001's work

        side = self.ok("advance", "T-001", "done")["side_effects"]
        self.assertTrue(any("removed worktree T-001" in s for s in side), side)
        self.assertFalse(wt.exists())
        self.assertIn("yanf/login/T-001", self.g("branch"))  # the branch is kept

    def test_dirty_worktree_is_kept(self):
        wt = Path(self.ok("start", "T-001")["worktree"])
        (wt / "scratch.txt").write_text("unsaved")
        side = self.ok("advance", "T-001", "discarded")["side_effects"]
        self.assertTrue(any("uncommitted" in s for s in side), side)
        self.assertTrue(wt.exists())

    def test_high_risk_needs_plan_approval_to_start(self):
        self.ok("new", "task", "login", "Payments", "--impact", "high", "--likelihood", "high")
        self.fill_task("T-003", "login")
        self.fails("start", "T-003", error="gated")
        self.assertFalse((self.tmp / ".yanf/worktrees/T-003").exists())


class NoGitTest(ProjectTest):
    def test_start_needs_git(self):
        self.approved_prd()
        self.ok("new", "epic", "login")
        self.ok("new", "task", "login", "Model")
        self.fill_task("T-001", "login")
        self.fails("start", "T-001", error="no-git")
        self.assertEqual(self.ok("show", "T-001")["status"], "open")
