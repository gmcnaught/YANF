"""`yanf check --task` records the git state it checked: head, branch and clean (PRD R11)."""

import json
import subprocess
from pathlib import Path
from unittest import mock

from helpers import (
    ProjectTest,
    approve_prd,
    fill_sections_in,
    init_project,
    module_template,
    run_yanf,
    template_project,
    template_steps,
)

from yanf import worktree

GIT_ID = ["-c", "user.name=T", "-c", "user.email=t@example.com"]


# -- cached projects (helpers.module_template): built once, copied into each test ---


def _git(root, *args):
    subprocess.run(["git", *GIT_ID, *args], cwd=root, check=True, capture_output=True)


def feedback_true(path):
    """`[feedback] test = "true"`, as ProjectTest.set_feedback writes it."""
    cfg = template_project(path) / "yanf.toml"
    cfg.write_text(cfg.read_text().replace("[feedback]\nbudget_seconds = 120\n",
                                           '[feedback]\nbudget_seconds = 120\ntest = "true"\n', 1))


def started_task(path):
    """Task T-001 (Model) under the epic `login`, committed on main and started in its worktree."""
    root = template_project(path)
    run_yanf(root, "new", "epic", "login")
    run_yanf(root, "new", "task", "login", "Model")
    fill_sections_in(root / ".yanf/epics/login/T-001.md",
                     {"Description": "Build it.", "Acceptance Criteria": "- [ ] It works"})
    _git(root, "init", "-q", "-b", "main")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "start")
    run_yanf(root, "start", "T-001")


def empty_commit(path):
    """A git repo on main with one empty commit; the project's files stay untracked."""
    root = template_project(path)
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=root, check=True)
    subprocess.run(["git", *GIT_ID, "commit", "-q", "--allow-empty", "-m", "start"], cwd=root, check=True)


STARTED_TEMPLATE = template_steps(init_project, feedback_true, approve_prd, started_task)
EMPTY_COMMIT_TEMPLATE = template_steps(init_project, empty_commit)


class CheckEvidenceGitTest(ProjectTest):
    init = False  # the template is an initialized project

    def setUp(self):
        template = module_template(STARTED_TEMPLATE)  # before super().setUp(): a failed build leaves no dirs
        super().setUp()
        self.use_template(template)
        self.wt = (self.tmp / ".yanf/worktrees/T-001").resolve()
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

    def test_head_is_null_when_the_checks_change_tracked_files(self):
        self.set_check("echo x >> yanf.toml")
        rep = self.check_task()
        self.assertIs(rep["clean"], True)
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


class HeadStateFailureTest(ProjectTest):
    """When git can't answer, the fields are null, never a guess."""

    init = False  # the template is an initialized project

    def setUp(self):
        template = module_template(EMPTY_COMMIT_TEMPLATE)  # before super().setUp(): a failed build leaves no dirs
        super().setUp()
        self.use_template(template)

    def test_status_failure_gives_null_clean(self):
        real = worktree._git

        def fake(cwd, *args, check=True):
            if args[0] == "status":
                return subprocess.CompletedProcess(["git", *args], 128, "", "fatal: broken")
            return real(cwd, *args, check=check)

        with mock.patch.object(worktree, "_git", fake):
            state = worktree.head_state(self.tmp)
            self.assertIsNone(worktree.tracked_changes(self.tmp))
        self.assertIsNone(state["clean"])
        self.assertIsNotNone(state["head"])
        self.assertEqual(state["branch"], "main")

    def test_missing_git_gives_all_null(self):
        with mock.patch.object(worktree, "_git", side_effect=FileNotFoundError("git")):
            self.assertEqual(worktree.head_state(self.tmp), {"head": None, "branch": None, "clean": None})
            self.assertIsNone(worktree.head_sha(self.tmp))
            self.assertIsNone(worktree.tracked_changes(self.tmp))

    def test_git_timeout_gives_all_null(self):
        err = subprocess.TimeoutExpired(["git"], 120)
        with mock.patch.object(worktree, "_git", side_effect=err):
            self.assertEqual(worktree.head_state(self.tmp), {"head": None, "branch": None, "clean": None})
            self.assertIsNone(worktree.head_sha(self.tmp))
            self.assertIsNone(worktree.tracked_changes(self.tmp))

    def test_check_records_null_head_when_git_times_out_after_the_run(self):
        self.set_feedback('test = "true"')
        self.approved_prd()
        self.ok("new", "epic", "login")
        self.ok("new", "task", "login", "Model")
        real = worktree._git
        seen = {"tracked": 0}

        def times_out_after_the_run(cwd, *args, check=True):
            if "--untracked-files=no" in args:
                seen["tracked"] += 1
                if seen["tracked"] > 1:
                    raise subprocess.TimeoutExpired(["git", *args], 120)
            return real(cwd, *args, check=check)

        with mock.patch.object(worktree, "_git", times_out_after_the_run):
            rep = self.ok("check", "--task", "T-001")
        self.assertEqual(seen["tracked"], 2)
        self.assertIsNone(rep["head"])
        self.assertEqual(rep["branch"], "main")
