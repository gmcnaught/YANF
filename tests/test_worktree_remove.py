"""`worktree.remove` (a task goes to done or discarded): what it keeps, and what it still removes.

Every repository here is a scratch one under the test's temporary directory.
"""

import contextlib
import io
import json
import os
import shutil
import subprocess
from pathlib import Path
from unittest import mock

from helpers import (
    GIT_IDENTITY,
    ProjectTest,
    approve_prd,
    commit_all,
    fill_sections_in,
    init_project,
    run_yanf,
    template_project,
    template_steps,
)

from yanf import cli


def three_tasks(path):
    """Tasks T-001..T-003 with no dependencies, test = "test -f built.txt", and `build/` ignored."""
    root = template_project(path)
    cfg = root / "yanf.toml"
    cfg.write_text(cfg.read_text().replace("[feedback]\nbudget_seconds = 120\n",
                                           '[feedback]\nbudget_seconds = 120\ntest = "test -f built.txt"\n', 1))
    run_yanf(root, "new", "epic", "login")
    for n, title in enumerate(("Model", "API", "Page"), 1):
        run_yanf(root, "new", "task", "login", title)
        fill_sections_in(root / f".yanf/epics/login/T-00{n}.md",
                         {"Description": "Build it.", "Acceptance Criteria": "- [ ] It works"})
    with open(root / ".gitignore", "a", encoding="utf-8") as f:
        f.write("build/\n")


BUILD = template_steps(init_project, approve_prd, three_tasks, commit_all)


def git_env():
    """The environment for a git subprocess: the current one plus a fixed author and committer.

    A clone made in a test has no identity of its own, and the machine may have none either (CI
    has none), so a commit there needs one from here. Built on each call, because a test may
    change os.environ (no_untracked does).
    """
    name, email = GIT_IDENTITY
    return {**os.environ, "GIT_AUTHOR_NAME": name, "GIT_AUTHOR_EMAIL": email,
            "GIT_COMMITTER_NAME": name, "GIT_COMMITTER_EMAIL": email}


class RemoveTest(ProjectTest):
    init = False  # the template is an initialized project

    def setUp(self):
        super().setUp()
        self.use_template(BUILD)
        self.worktrees = self.tmp / ".yanf/worktrees"

    # -- helpers ------------------------------------------------------------------------

    def g(self, *args, cwd=None):
        return subprocess.run(["git", *args], cwd=cwd or self.tmp, env=git_env(),
                              check=True, capture_output=True, text=True).stdout

    def start(self, ref="T-001"):
        return Path(self.ok("start", ref)["worktree"])

    def y_from(self, cwd, *argv, root=False):
        """Run yanf from `cwd`: without --root, as an agent in a worktree would, or with it."""
        out = io.StringIO()
        saved = os.getcwd()
        os.chdir(cwd)
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                code = cli.main([*argv, "--json", *(["--root", str(self.tmp)] if root else [])])
        finally:
            os.chdir(saved)
        res = json.loads(out.getvalue())
        self.assertEqual(code, 0, res)
        return res["data"]

    def refs(self):
        return self.g("for-each-ref")

    def note(self, data, ref):
        notes = [s for s in data["side_effects"] if s.startswith(f"{ref}: ") and "worktree" not in s.split(": ")[0]]
        self.assertEqual(len(notes), 1, data["side_effects"])
        return notes[0]

    def assert_kept(self, data, ref, says, files):
        """The note for `ref` starts `kept` and contains `says`; each of `files` is still there; `ref` moved on."""
        note = self.note(data, ref)
        self.assertTrue(note.startswith(f"{ref}: kept {ref}: "), note)
        self.assertIn(says, note)
        for f in files:
            self.assertTrue(os.path.lexists(f), f"{f} is gone")
        self.assertEqual(self.ok("show", ref)["status"], data["status"])

    def discard(self, ref="T-001"):
        data = self.ok("advance", ref, "discarded")
        self.assertEqual(data["status"], "discarded")
        return data

    def to_in_pr(self, ref, wt):
        (wt / "built.txt").write_text("ok")
        self.g("add", "-A", cwd=wt)
        self.g("commit", "-q", "-m", ref, cwd=wt)
        self.ok("check", "--task", ref)
        self.ok("advance", ref, "in-verify")
        self.ok("review", "record", ref, "--verdict", "PASS")
        self.ok("advance", ref, "in-pr")

    def no_untracked(self, where):
        """Set status.showUntrackedFiles=no in the repository ("repo") or the user's settings ("user")."""
        if where == "repo":
            self.g("config", "status.showUntrackedFiles", "no")
            return
        user = self.tmp.with_name(self.tmp.name + "-gitconfig")
        user.write_text("[status]\n\tshowUntrackedFiles = no\n")
        self.addCleanup(user.unlink)
        patch = mock.patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": str(user)})
        patch.start()
        self.addCleanup(patch.stop)


class KeptTest(RemoveTest):
    """Item 1, 2, 3 and 5: the directory stays, with a note, and the task is discarded."""

    def test_path_is_a_symlink_to_another_tasks_worktree(self):
        wt1 = self.start("T-001")
        link = self.worktrees / "T-002"
        os.symlink(wt1, link)
        before = self.refs()
        data = self.discard("T-002")
        self.assert_kept(data, "T-002", "symlink", [link, wt1 / "yanf.toml", wt1 / ".git"])
        self.assertTrue(link.is_symlink())
        self.assertEqual(self.g("branch", "--show-current", cwd=wt1).strip(), "yanf/login/T-001")
        self.assertEqual(self.refs(), before)

    def test_worktrees_dir_is_a_symlink(self):
        held = self.tmp.with_name(self.tmp.name + "-held")
        held.mkdir()
        self.addCleanup(shutil.rmtree, held, True)
        if self.worktrees.exists():
            self.worktrees.rmdir()
        os.symlink(held, self.worktrees)
        wt = self.start()
        self.assertTrue((held / "T-001/yanf.toml").is_file())
        data = self.discard()
        self.assert_kept(data, "T-001", "symlink", [wt / "yanf.toml", held / "T-001/yanf.toml", held / "T-001/.git"])

    def test_on_another_branch(self):
        wt = self.start()
        self.g("checkout", "-q", "-b", "other", cwd=wt)
        data = self.discard()
        self.assert_kept(data, "T-001", "yanf/login/T-001", [wt / "yanf.toml", wt / ".git"])
        self.assertIn("other", self.note(data, "T-001"))

    def test_on_a_detached_head(self):
        wt = self.start()
        self.g("checkout", "-q", "--detach", cwd=wt)
        data = self.discard()
        self.assert_kept(data, "T-001", "detached", [wt / "yanf.toml", wt / ".git"])

    def test_a_plain_directory(self):
        plain = self.worktrees / "T-002"
        plain.mkdir(parents=True)
        (plain / "notes.txt").write_text("only copy")
        data = self.discard("T-002")
        self.assert_kept(data, "T-002", "not a worktree of this repository", [plain / "notes.txt"])

    def test_a_separate_clone_on_a_branch_of_that_name(self):
        clone = self.worktrees / "T-002"
        self.worktrees.mkdir(parents=True, exist_ok=True)
        self.g("clone", "-q", str(self.tmp), str(clone))
        self.g("checkout", "-q", "-b", "yanf/login/T-002", cwd=clone)
        data = self.discard("T-002")
        self.assert_kept(data, "T-002", "not a worktree of this repository", [clone / "yanf.toml", clone / ".git/HEAD"])

    def test_another_tasks_worktree_nested_in_it(self):
        wt2 = self.start("T-002")
        wt3 = wt2 / ".yanf/worktrees/T-003"
        self.g("worktree", "add", "-q", "-b", "yanf/login/T-003", str(wt3), "main")
        (wt3 / "draft.txt").write_text("uncommitted")
        self.assertEqual(self.g("status", "--porcelain", cwd=wt2), "")  # ignored: T-002 looks clean
        data = self.discard("T-002")
        self.assert_kept(data, "T-002", "inside it", [wt3 / "draft.txt", wt3 / ".git", wt2 / "yanf.toml"])
        self.assertIn(".yanf/worktrees/T-003", self.note(data, "T-002"))

    def test_a_clone_in_an_ignored_directory(self):
        wt = self.start("T-002")
        clone = wt / "build/clone"
        self.g("clone", "-q", str(self.tmp), str(clone))
        (clone / "local.txt").write_text("x")
        self.g("add", "-A", cwd=clone)
        self.g("commit", "-q", "-m", "only here", cwd=clone)
        self.assertEqual(self.g("status", "--porcelain", cwd=wt), "")
        data = self.discard("T-002")
        self.assert_kept(data, "T-002", "inside it", [clone / "local.txt", clone / ".git/HEAD", wt / "yanf.toml"])
        self.assertIn("build/clone", self.note(data, "T-002"))

    def test_a_bare_clone_in_an_ignored_directory(self):
        wt = self.start("T-002")
        bare = wt / "build/copy.git"
        self.g("clone", "-q", "--bare", str(self.tmp), str(bare))
        self.assertEqual(self.g("status", "--porcelain", cwd=wt), "")
        data = self.discard("T-002")
        self.assert_kept(data, "T-002", "inside it", [bare / "HEAD", bare / "objects", wt / "yanf.toml"])
        self.assertIn("build/copy.git", self.note(data, "T-002"))

    def test_a_plain_directory_where_a_worktree_was_registered(self):
        wt = self.start()
        shutil.rmtree(wt)  # the registration stays, stale
        wt.mkdir()
        (wt / "build").mkdir()
        (wt / "build/notes.txt").write_text("only copy")
        data = self.discard()
        self.assert_kept(data, "T-001", "not a worktree of this repository", [wt / "build/notes.txt"])

    def test_untracked_file_with_show_untracked_off_in_the_repository(self):
        self.no_untracked("repo")
        wt = self.start()
        (wt / "scratch.txt").write_text("unsaved")
        self.assertEqual(self.g("status", "--porcelain", cwd=wt), "")  # git's own answer: clean
        data = self.discard()
        self.assert_kept(data, "T-001", "uncommitted changes", [wt / "scratch.txt", wt / ".git"])

    def test_untracked_file_with_show_untracked_off_in_the_users_settings(self):
        self.no_untracked("user")
        wt = self.start()
        (wt / "scratch.txt").write_text("unsaved")
        self.assertEqual(self.g("status", "--porcelain", cwd=wt), "")
        data = self.discard()
        self.assert_kept(data, "T-001", "uncommitted changes", [wt / "scratch.txt", wt / ".git"])

    def test_git_status_fails(self):
        wt = self.start()
        (wt / "scratch.txt").write_text("unsaved")
        (self.tmp / ".git/worktrees/T-001/index").write_bytes(b"not an index")
        self.assertNotEqual(subprocess.run(["git", "status"], cwd=wt, env=git_env(), capture_output=True).returncode, 0)
        data = self.discard()
        self.assert_kept(data, "T-001", "git couldn't say", [wt / "scratch.txt", wt / "yanf.toml", wt / ".git"])


class RemovedTest(RemoveTest):
    """A clean worktree goes, as before; refs don't change."""

    def assert_removed(self, data, wt, ref="T-001"):
        self.assertEqual(self.note(data, ref), f"{ref}: removed worktree {ref} (branch yanf/login/{ref} kept)")
        self.assertFalse(os.path.lexists(wt))

    def test_clean_worktree_and_refs_unchanged(self):
        wt = self.start()
        (wt / "built.txt").write_text("ok")
        self.g("add", "-A", cwd=wt)
        self.g("commit", "-q", "-m", "work", cwd=wt)
        before = self.refs()
        self.assertIn("refs/heads/yanf/login/T-001", before)
        self.assert_removed(self.discard(), wt)
        self.assertEqual(self.refs(), before)

    def test_dirty_worktree_keeps_todays_note(self):
        wt = self.start()
        (wt / "yanf.toml").write_text("changed")
        before = self.refs()
        data = self.discard()
        self.assertEqual(self.note(data, "T-001"), "T-001: kept T-001: it has uncommitted changes")
        self.assertEqual((wt / "yanf.toml").read_text(), "changed")
        self.assertEqual(self.refs(), before)

    def test_ordinary_ignored_files(self):
        wt = self.start()
        (wt / "build").mkdir()
        (wt / "build/out.o").write_text("object")
        self.assert_removed(self.discard(), wt)

    def test_ordinary_ignored_files_with_show_untracked_off(self):
        self.no_untracked("repo")
        wt = self.start()
        (wt / "build/deep").mkdir(parents=True)
        (wt / "build/deep/out.o").write_text("object")
        self.assert_removed(self.discard(), wt)

    def test_a_nested_registration_whose_directory_is_gone(self):
        wt2 = self.start("T-002")
        wt3 = wt2 / ".yanf/worktrees/T-003"
        self.g("worktree", "add", "-q", "-b", "yanf/login/T-003", str(wt3), "main")
        shutil.rmtree(wt2 / ".yanf/worktrees")  # T-003's registration stays, stale
        self.assertIn(str(wt3), self.g("worktree", "list", "--porcelain"))
        self.assert_removed(self.discard("T-002"), wt2, "T-002")

    def test_from_another_tasks_worktree(self):
        wt1, wt2 = self.start("T-001"), self.start("T-002")
        data = self.y_from(wt2, "advance", "T-001", "discarded")
        self.assert_removed(data, wt1)
        self.assertTrue((wt2 / "yanf.toml").is_file())

    def test_done_removes_a_clean_worktree(self):
        wt = self.start()
        self.to_in_pr("T-001", wt)
        self.assert_removed(self.ok("advance", "T-001", "done"), wt)

    def test_a_removal_git_refuses_fails_the_command(self):
        wt = self.start()
        self.g("worktree", "lock", str(wt))
        self.fails("advance", "T-001", "discarded", error="git")
        self.assertTrue((wt / "yanf.toml").is_file())
        self.assertEqual(self.ok("show", "T-001")["status"], "discarded")  # as before: the status is saved first


class CallerInsideTest(RemoveTest):
    """Item 4: the directory the command runs from is in the worktree."""

    def assert_kept_inside(self, data, wt):
        self.assert_kept(data, "T-001", "from the project root", [wt / "yanf.toml", wt / ".git"])
        self.assertIn("git -c status.showUntrackedFiles=all worktree remove", self.note(data, "T-001"))
        self.assertNotIn("git worktree remove", self.note(data, "T-001"))

    def test_from_the_worktree(self):
        wt = self.start()
        self.assert_kept_inside(self.y_from(wt, "advance", "T-001", "discarded"), wt)

    def test_from_a_subdirectory(self):
        wt = self.start()
        self.assert_kept_inside(self.y_from(self.tracked_subdir(wt), "advance", "T-001", "discarded"), wt)

    def test_from_a_subdirectory_with_root(self):
        wt = self.start()
        self.assert_kept_inside(self.y_from(self.tracked_subdir(wt), "advance", "T-001", "discarded", root=True), wt)

    def test_from_a_subdirectory_through_a_symlink(self):
        wt = self.start()
        link = self.tmp.with_name(self.tmp.name + "-link")
        os.symlink(self.tracked_subdir(wt), link)
        self.addCleanup(link.unlink)
        self.assert_kept_inside(self.y_from(link, "advance", "T-001", "discarded"), wt)

    def test_the_command_in_the_note_counts_untracked_files(self):
        # Plain `git worktree remove` follows status.showUntrackedFiles; the note's command must not.
        wt = self.start()
        note = self.note(self.y_from(wt, "advance", "T-001", "discarded"), "T-001")
        self.assertIn(f"`git -c status.showUntrackedFiles=all worktree remove {wt}`", note)
        self.no_untracked("repo")
        (wt / "scratch.txt").write_text("only copy")
        p = subprocess.run(["git", "-c", "status.showUntrackedFiles=all", "worktree", "remove", str(wt)],
                           cwd=self.tmp, env=git_env(), capture_output=True, text=True)
        self.assertNotEqual(p.returncode, 0, p.stdout)
        self.assertEqual((wt / "scratch.txt").read_text(), "only copy")

    def test_untracked_file_from_the_worktree_says_uncommitted(self):
        self.no_untracked("repo")
        wt = self.start()
        (wt / "scratch.txt").write_text("only copy")
        data = self.y_from(wt, "advance", "T-001", "discarded")
        self.assert_kept(data, "T-001", "uncommitted changes", [wt / "scratch.txt", wt / ".git"])
        self.assertNotIn("worktree remove", self.note(data, "T-001"))

    def test_done_from_the_worktree(self):
        wt = self.start()
        self.to_in_pr("T-001", wt)
        self.assert_kept_inside(self.y_from(wt, "advance", "T-001", "done"), wt)

    def tracked_subdir(self, wt):
        """A directory of tracked files in the worktree, so that being in it leaves the worktree clean."""
        sub = wt / ".yanf/epics/login"
        self.assertTrue(sub.is_dir())
        return sub


class DoneTest(RemoveTest):
    def test_done_keeps_a_worktree_with_another_nested_in_it(self):
        wt2 = self.start("T-002")
        self.to_in_pr("T-002", wt2)
        wt3 = wt2 / ".yanf/worktrees/T-003"
        self.g("worktree", "add", "-q", "-b", "yanf/login/T-003", str(wt3), "main")
        (wt3 / "draft.txt").write_text("uncommitted")
        data = self.ok("advance", "T-002", "done")
        self.assertEqual(data["status"], "done")
        self.assert_kept(data, "T-002", "inside it", [wt3 / "draft.txt", wt3 / ".git", wt2 / "yanf.toml"])
