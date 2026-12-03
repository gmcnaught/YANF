"""`yanf check --task` records the git state it checked: head, branch and clean (PRD R11)."""

import json
import subprocess
from pathlib import Path

from helpers import ProjectTest

GIT_ID = ["-c", "user.name=T", "-c", "user.email=t@example.com"]


class CheckEvidenceGitTest(ProjectTest):
    def setUp(self):
        super().setUp()
        self.set_feedback('test = "true"')
        self.approved_prd()
        self.ok("new", "epic", "login")
        self.ok("new", "task", "login", "Model")
        self.fill_task("T-001", "login")
        self.g("init", "-q", "-b", "main")
        self.g("add", "-A")
        self.g("commit", "-q", "-m", "start")
        self.wt = Path(self.ok("start", "T-001")["worktree"])
        self.saved = self.tmp / ".yanf/epics/login/updates/T-001/check.json"

    def g(self, *args, cwd=None):
        return subprocess.run(["git", *GIT_ID, *args], cwd=cwd or self.tmp, check=True,
                              capture_output=True, text=True).stdout

    def set_check(self, cmd):
        cfg = self.tmp / "yanf.toml"
        cfg.write_text(cfg.read_text().replace('test = "true"\n', f"test = {json.dumps(cmd)}\n", 1))

    def check_task(self):
        rep = self.ok("check", "--task", "T-001")
        saved = json.loads(self.saved.read_text())
        for k in ("head", "branch", "clean"):
            self.assertEqual(saved[k], rep[k], k)
        return saved

    def test_records_head_branch_and_clean(self):
        rep = self.check_task()
        self.assertEqual(Path(rep["cwd"]), self.wt)
        self.assertEqual(rep["head"], self.g("rev-parse", "HEAD", cwd=self.wt).strip())
        self.assertEqual(len(rep["head"]), 40)
        self.assertEqual(rep["branch"], "yanf/login/T-001")
        self.assertIs(rep["clean"], True)

    def test_untracked_file_is_not_clean(self):
        (self.wt / "scratch.txt").write_text("x")
        rep = self.check_task()
        self.assertIs(rep["clean"], False)
        self.assertIsNotNone(rep["head"])

    def test_files_the_checks_create_do_not_count(self):
        self.set_check("touch built.txt")
        rep = self.check_task()
        self.assertTrue((self.wt / "built.txt").exists())
        self.assertIs(rep["clean"], True)

    def test_head_is_null_when_the_checks_move_head(self):
        self.set_check("git -c user.name=T -c user.email=t@example.com commit --allow-empty -q -m x")
        before = self.g("rev-parse", "HEAD", cwd=self.wt).strip()
        rep = self.check_task()
        self.assertNotEqual(self.g("rev-parse", "HEAD", cwd=self.wt).strip(), before)
        self.assertIsNone(rep["head"])
        self.assertEqual(rep["branch"], "yanf/login/T-001")

    def test_detached_head_has_null_branch(self):
        self.g("checkout", "-q", "--detach", cwd=self.wt)
        rep = self.check_task()
        self.assertIsNone(rep["branch"])
        self.assertEqual(rep["head"], self.g("rev-parse", "HEAD", cwd=self.wt).strip())

    def test_cwd_option_reads_that_directory(self):
        self.g("checkout", "-q", "-b", "other")
        rep = self.ok("check", "--task", "T-001", "--cwd", str(self.tmp))
        self.assertEqual(rep["branch"], "other")
        self.assertEqual(rep["head"], self.g("rev-parse", "HEAD").strip())

    def test_check_without_task_is_unchanged(self):
        rep = self.ok("check")
        for k in ("head", "branch", "clean"):
            self.assertNotIn(k, rep)
        self.assertFalse(self.saved.exists())


class CheckEvidenceNoGitTest(ProjectTest):
    def setUp(self):
        super().setUp()
        self.set_feedback('test = "true"')
        self.approved_prd()
        self.ok("new", "epic", "login")
        self.ok("new", "task", "login", "Model")
        self.fill_task("T-001", "login")

    def test_fields_are_null_outside_git(self):
        self.assertFalse((self.tmp / ".git").exists())
        rep = self.ok("check", "--task", "T-001")
        saved = json.loads((self.tmp / ".yanf/epics/login/updates/T-001/check.json").read_text())
        for k in ("head", "branch", "clean"):
            self.assertIn(k, rep)
            self.assertIsNone(rep[k], k)
            self.assertIsNone(saved[k], k)
