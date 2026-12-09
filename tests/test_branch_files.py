"""worktree.branch_files: the files a task's branch changed since it left its base (T-076, PRD R13)."""

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from helpers import ProjectTest, _run_git, commit_all, template_project, template_steps
from test_verify_binding import _git_failing

from yanf import worktree
from yanf.errors import YanfFail

ODD_NAME = "src/é x.py"  # NFC, so the name is the same bytes on macOS and Linux
CHANGED = ["edit.txt", "gone.txt", "new.txt", "src/auth/login.py", "src/other/login.py", ODD_NAME]


def seed(path):
    """Files on `main` for the branches to change."""
    root = template_project(path)
    (root / "src/auth").mkdir(parents=True)
    for name in ("keep.txt", "edit.txt", "gone.txt", "base-only.txt"):
        (root / name).write_text(f"{name}\n")
    (root / "src/auth/login.py").write_text("def login():\n    return True\n")


def branches(path):
    """`task` adds, edits, deletes and renames; `quiet` has one commit with no changes; then `main` moves on."""
    root = template_project(path)
    _run_git(root, "checkout", "-q", "-b", "task")
    (root / "new.txt").write_text("new\n")
    (root / "edit.txt").write_text("edited\n")
    (root / ODD_NAME).write_text("x = 1\n")
    _run_git(root, "rm", "-q", "gone.txt")
    (root / "src/other").mkdir()
    _run_git(root, "mv", "src/auth/login.py", "src/other/login.py")
    _run_git(root, "add", "-A")
    _run_git(root, "commit", "-q", "-m", "task")
    _run_git(root, "checkout", "-q", "-b", "quiet", "main")
    _run_git(root, "commit", "-q", "--allow-empty", "-m", "nothing")
    _run_git(root, "checkout", "-q", "main")
    (root / "base-only.txt").write_text("changed on main after the branches left\n")
    _run_git(root, "commit", "-q", "-am", "main moves on")


BUILD = template_steps(seed, commit_all, branches)


def task(branch):
    return SimpleNamespace(ref="T-001", meta={"branch": branch})


class BranchFilesTest(ProjectTest):
    init = False

    def setUp(self):
        super().setUp()
        self.use_template(BUILD)
        self.config = SimpleNamespace(root=self.tmp)

    def files(self, branch="task", base="main"):
        return worktree.branch_files(self.config, task(branch), base)

    def code(self, fn):
        with self.assertRaises(YanfFail) as cm:
            fn()
        return cm.exception.code

    def test_added_edited_deleted_renamed_and_oddly_named_files(self):
        self.assertEqual(sorted(self.files()), sorted(CHANGED))

    def test_a_file_changed_only_on_base_is_not_listed(self):
        self.assertNotIn("base-only.txt", self.files())
        self.assertNotIn("keep.txt", self.files())

    def test_same_list_after_the_worktree_is_removed(self):
        wt = self.tmp.with_name(self.tmp.name + "-wt")
        self.addCleanup(shutil.rmtree, wt, True)
        self.git("worktree", "add", str(wt), "task")
        with_worktree = self.files()
        self.git("worktree", "remove", str(wt))
        self.assertFalse(wt.exists())
        self.assertEqual(self.files(), with_worktree)
        self.assertEqual(sorted(with_worktree), sorted(CHANGED))

    def test_a_commit_with_no_changes_is_an_empty_list(self):
        self.assertEqual(self.files("quiet"), [])

    def test_none_without_a_usable_branch(self):
        for branch in ("", None, "main~1", "never-made"):
            with self.subTest(branch=branch):
                self.assertIsNone(self.files(branch))
        self.git("branch", "-D", "task")
        self.assertIsNone(self.files("task"))

    def test_a_bad_base_is_git(self):
        for base in ("never-made", "-task", "--output=x", "main~1", "", None):
            with self.subTest(base=base):
                self.assertEqual(self.code(lambda: self.files(base=base)), "git")
        self.assertFalse((self.tmp / "x").exists())

    def test_git_missing_timing_out_or_failing_is_git(self):
        failures = (OSError("no git"), subprocess.TimeoutExpired(["git"], 120), (128, b"", b"fatal: x"))
        for match in ("rev-parse", "diff"):
            for failure in failures:
                with self.subTest(match=match, failure=failure):
                    with mock.patch("yanf.worktree.subprocess.run", _git_failing(match, failure)):
                        self.assertEqual(self.code(self.files), "git")

    def test_not_a_git_repository_is_git(self):
        outside = Path(tempfile.mkdtemp(prefix="yanf-test-"))
        self.addCleanup(shutil.rmtree, outside, True)
        self.config.root = outside
        self.assertEqual(self.code(self.files), "git")

    def test_a_name_that_is_not_utf8_does_not_raise(self):
        out = b"a\xff.py\0src/b.py\0"
        with mock.patch("yanf.worktree.subprocess.run", _git_failing("diff", (0, out, b""))):
            self.assertEqual(self.files(), ["a\udcff.py", "src/b.py"])

    def test_the_diff_is_against_the_tip_sha_not_the_name(self):
        tip = worktree.branch_tip(self.tmp, "task")
        real, seen = subprocess.run, []

        def run(argv, *a, **kw):
            seen.append(list(argv))
            return real(argv, *a, **kw)

        with mock.patch("yanf.worktree.subprocess.run", run):
            self.files()
        diff = [argv for argv in seen if "diff" in argv]
        self.assertEqual(diff, [["git", "diff", "--name-only", "-z", "--no-renames",
                                 f"refs/heads/main...{tip}", "--"]])

    def test_a_tag_named_like_the_base_does_not_win(self):
        # The tag `main` points at the task's tip. Read as the base, it would give no changed files.
        self.git("tag", "main", "task")
        self.assertEqual(sorted(self.files()), sorted(CHANGED))


if __name__ == "__main__":
    unittest.main()
