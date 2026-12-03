"""`in-pr` needs the verified commit at the local tip and on origin (PRD R13).

In a git project, after the risk floors, plan approval and a PASS report, the
`in-pr` precondition requires the PASS report's `commit` to be the tip of the
task's branch (checked first, with no host call), then origin's branch, read
with `git ls-remote` through hostcli, to be absent or the same commit. Outside
a git project `in-pr` behaves as before.
"""

import os
import shutil
import subprocess
from pathlib import Path
from unittest import mock

import doubles
from helpers import TEMPLATE_ORIGIN, ProjectTest, template_project

from yanf import frontmatter, hostcli, lifecycle
from yanf.artifacts import Repo
from yanf.config import Config

GIT_ID = ["-c", "user.name=T", "-c", "user.email=t@example.com"]
BRANCH = "yanf/login/T-001"
REF = f"refs/heads/{BRANCH}"


class RecordingClock:
    def __init__(self):
        self.sleeps = []

    def sleep(self, seconds):
        self.sleeps.append(seconds)


_BUILDING = []  # the test whose setUp is building its class's fixture


def build_class_fixture(path):
    """Build the class's starting state once, in the template dir `path`, with the yanf commands
    and checks its setUp ran per test before (`build_fixture`), as the test that asked for it."""
    test = _BUILDING[-1]
    own, test.tmp = test.tmp, template_project(path)
    test.tmp.mkdir()
    try:
        test.build_fixture(path)
    finally:
        test.tmp = own


class CachedFixtureTest(ProjectTest):
    """Each test gets its own copy of a starting state built once for its class (PRD R6)."""

    init = False  # the copy brings its own initialized project

    def setUp(self):
        super().setUp()
        _BUILDING.append(self)
        try:
            self.use_template(build_class_fixture)
        finally:
            _BUILDING.pop()

    def build_fixture(self, path):
        raise NotImplementedError


class InPrBindingTest(CachedFixtureTest):
    def build_fixture(self, path):
        """A verified T-001 with a PASS for its tip, in a git project whose `origin` (a bare repo
        beside it, copied per test as `<tmp>-origin.git`) doesn't have the branch yet."""
        self.ok("init")
        self.set_feedback('test = "true"')
        self.approved_prd()
        self.ok("new", "epic", "login")
        self.ok("new", "task", "login", "Model")
        self.fill_task("T-001", "login")
        self.bare = Path(path) / TEMPLATE_ORIGIN
        subprocess.run(["git", "init", "-q", "--bare", str(self.bare)], check=True)
        self.g("init", "-q", "-b", "main")
        self.g("add", "-A")
        self.g("commit", "-q", "-m", "start")
        self.g("remote", "add", "origin", str(self.bare))
        self.wt = Path(self.ok("start", "T-001")["worktree"])
        type(self).wt_rel = os.path.relpath(self.wt.resolve(), self.tmp.resolve())
        self.commit_in_worktree("work.txt")
        self.ok("check", "--task", "T-001")
        self.ok("advance", "T-001", "in-verify")
        self.ok("review", "record", "T-001", "--verdict", "PASS")

    def setUp(self):
        super().setUp()
        self.bare = self.origin
        self.wt = self.tmp / self.wt_rel
        self.updates = self.tmp / ".yanf/epics/login/updates/T-001"
        self.verified = self.tip()
        self.assertEqual(self.report()["commit"], self.verified)

        self.hosts = doubles.install(self)
        self.clock = RecordingClock()
        patcher = mock.patch.object(hostcli, "CLOCK", self.clock)
        patcher.start()
        self.addCleanup(patcher.stop)

    # -- helpers ------------------------------------------------------------

    def g(self, *args, cwd=None):
        return subprocess.run(["git", *GIT_ID, *args], cwd=cwd or self.tmp, check=True,
                              capture_output=True, text=True).stdout

    def tip(self):
        return self.g("rev-parse", REF).strip()

    def commit_in_worktree(self, name="later.txt"):
        (self.wt / name).write_text(name + "\n")
        self.g("add", name, cwd=self.wt)
        self.g("commit", "-q", "-m", name, cwd=self.wt)
        return self.tip()

    def report(self):
        meta, _ = frontmatter.parse((self.updates / "verify.md").read_text())
        return meta

    def status(self):
        return self.ok("show", "T-001")["status"]

    def ls_remotes(self):
        return [c for c in self.hosts.calls("git") if c[:1] == ["ls-remote"]]

    def refused(self, code):
        res = self.fails("advance", "T-001", "in-pr", error=code)
        self.assertEqual(self.status(), "in-verify")
        return " ".join(e["message"] for e in res["errors"])

    def push_to_origin(self, sha):
        self.g("push", "-q", str(self.bare), f"{sha}:{REF}")

    def extra_commit_on_origin(self):
        """A commit on origin's branch that isn't on the local branch (pushed straight to origin)."""
        clone = self.tmp.parent / (self.tmp.name + "-clone")
        self.addCleanup(shutil.rmtree, clone, True)
        subprocess.run(["git", "clone", "-q", "-b", BRANCH, str(self.bare), str(clone)], check=True)
        (clone / "extra.txt").write_text("extra\n")
        self.g("add", "extra.txt", cwd=clone)
        self.g("commit", "-q", "-m", "extra", cwd=clone)
        self.g("push", "-q", "origin", f"{REF}:{REF}", cwd=clone)
        return self.g("rev-parse", "HEAD", cwd=clone).strip()

    # -- local tip ----------------------------------------------------------

    def test_verified_tip_with_no_origin_branch_advances(self):
        self.ok("advance", "T-001", "in-pr")
        self.assertEqual(self.status(), "in-pr")
        self.assertEqual(self.ls_remotes(), [["ls-remote", "origin", REF]])

    def test_commit_after_pass_is_not_verified_before_any_ls_remote(self):
        new = self.commit_in_worktree()
        msg = self.refused("not-verified")
        self.assertIn(self.verified, msg)
        self.assertIn(new, msg)
        for step in ("yanf advance T-001 in-progress", "yanf check --task T-001", "yanf advance T-001 in-verify"):
            self.assertIn(step, msg)
        self.assertEqual(self.ls_remotes(), [])
        self.assertEqual(self.hosts.calls("gh") + self.hosts.calls("glab"), [])

        self.ok("advance", "T-001", "in-progress")
        self.ok("check", "--task", "T-001")
        self.ok("advance", "T-001", "in-verify")
        self.ok("review", "record", "T-001", "--verdict", "PASS")
        self.assertEqual(self.report()["commit"], new)
        self.ok("advance", "T-001", "in-pr")
        self.assertEqual(self.status(), "in-pr")

    def test_report_without_commit_is_not_verified_none_recorded(self):
        p = self.updates / "verify.md"
        for value in (..., None, ""):
            with self.subTest(value=value):
                meta, body = frontmatter.parse(p.read_text())
                if value is ...:
                    meta.pop("commit", None)
                else:
                    meta["commit"] = value
                p.write_text(frontmatter.dump(meta, body))
                msg = self.refused("not-verified")
                self.assertIn("none recorded", msg)
                self.assertNotIn("is for none", msg)
                self.assertIn(self.verified, msg)  # the tip
                self.assertIn("yanf advance T-001 in-progress", msg)
        self.assertEqual(self.ls_remotes(), [])

    def test_report_commit_that_differs_from_the_tip_is_not_verified(self):
        p = self.updates / "verify.md"
        for value in ("a" * 40, self.verified.upper(), self.verified[:12], " " + self.verified):
            with self.subTest(value=value):
                meta, body = frontmatter.parse(p.read_text())
                meta["commit"] = value
                p.write_text(frontmatter.dump(meta, body))
                self.refused("not-verified")
        self.assertEqual(self.ls_remotes(), [])

    def test_missing_branch_is_no_branch(self):
        self.g("worktree", "remove", str(self.wt))
        self.g("branch", "-D", BRANCH)
        self.refused("no-branch")
        self.assertEqual(self.ls_remotes(), [])

    def test_git_failing_rev_parse_is_git(self):
        self.hosts.script("git", ["rev-parse", "--verify", "--quiet", f"{REF}^{{commit}}"],
                          stderr="fatal: bad object\n", code=128)
        self.refused("git")
        self.assertEqual(self.ls_remotes(), [])

    # -- origin -------------------------------------------------------------

    def test_origin_at_the_verified_commit_advances(self):
        self.push_to_origin(self.verified)
        self.ok("advance", "T-001", "in-pr")
        self.assertEqual(self.status(), "in-pr")

    def test_origin_with_an_extra_commit_is_not_verified(self):
        # The extra commit was pushed straight to origin: this checkout doesn't have it,
        # so its ancestry can't be proved.
        self.push_to_origin(self.verified)
        theirs = self.extra_commit_on_origin()
        self.assertEqual(self.tip(), self.verified)
        with self.assertRaises(subprocess.CalledProcessError):
            self.g("cat-file", "-e", theirs)
        msg = self.refused("not-verified")
        self.assertIn(theirs, msg)
        self.assertIn(self.verified, msg)
        self.assertIn("origin", msg)
        self.assertIn("present locally", msg)

    def test_origin_at_a_diverged_commit_is_not_verified(self):
        self.g("checkout", "-q", "-b", "side", "main")
        (self.tmp / "side.txt").write_text("side\n")
        self.g("add", "side.txt")
        self.g("commit", "-q", "-m", "side")
        other = self.g("rev-parse", "side").strip()
        self.g("checkout", "-q", "main")
        self.push_to_origin(other)
        msg = self.refused("not-verified")
        self.assertIn(other, msg)
        self.assertIn("not an ancestor", msg)

    def test_origin_at_an_ancestor_of_the_verified_commit_advances(self):
        self.push_to_origin("main")
        self.ok("advance", "T-001", "in-pr")

    def test_reentering_in_pr_after_review_fixes_advances(self):
        # forge open pushed V1; review asked for fixes; V2 is verified on top of it.
        self.push_to_origin(self.verified)
        self.ok("advance", "T-001", "in-pr")
        self.ok("advance", "T-001", "in-progress")
        v2 = self.commit_in_worktree("fix.txt")
        self.ok("check", "--task", "T-001")
        self.ok("advance", "T-001", "in-verify")
        self.ok("review", "record", "T-001", "--verdict", "PASS")
        self.assertEqual(self.report()["commit"], v2)
        self.ok("advance", "T-001", "in-pr")
        self.assertEqual(self.status(), "in-pr")

    def test_merge_base_failing_otherwise_is_git(self):
        self.push_to_origin("main")
        self.hosts.script("git", ["merge-base", "--is-ancestor"], stderr="fatal: odd\n", code=2)
        self.refused("git")

    def test_no_origin_remote_advances_without_a_host_call(self):
        self.g("remote", "remove", "origin")
        self.ok("advance", "T-001", "in-pr")
        self.assertEqual(self.ls_remotes(), [])

    def test_only_the_exact_ref_counts(self):
        # ls-remote matches patterns by tail, so refs/x/refs/heads/<branch> also matches.
        self.g("push", "-q", str(self.bare), f"main:refs/x/{REF}")
        self.ok("advance", "T-001", "in-pr")

    def forget_host_calls(self):
        """Start the doubles' call log and the clock's sleeps afresh, for the next subTest."""
        (self.hosts.dir / doubles.LOG).write_bytes(b"")
        self.clock.sleeps.clear()

    def test_ls_remote_failures_refuse(self):
        """Each way `git ls-remote` on origin fails refuses in-pr with its own code, writing nothing.

        Merged from six tests (T-028). Each subTest, named by `old` (the test it was), scripts
        ls-remote afresh and starts with an empty call log; a refusal leaves the task in-verify."""
        with self.subTest(old="test_ls_remote_unreachable_refuses"):
            self.forget_host_calls()
            self.hosts.script("git", ["ls-remote"], stderr="fatal: unable to access: Could not resolve host: x\n",
                              code=128)
            msg = self.refused("unreachable")
            self.assertIn("Could not resolve host", msg)
            self.assertEqual(len(self.ls_remotes()), 1)
        with self.subTest(old="test_ls_remote_auth_refuses"):
            self.forget_host_calls()
            self.hosts.script("git", ["ls-remote"], stderr="remote: HTTP 401\n", code=128)
            self.refused("auth")
        with self.subTest(old="test_ls_remote_rate_limited_refuses_after_retries"):
            self.forget_host_calls()
            self.hosts.script("git", ["ls-remote"], stderr="error: 429 Too Many Requests\n", code=128)
            self.refused("rate-limited")
            self.assertEqual(self.clock.sleeps, list(hostcli.BACKOFF))
            self.assertEqual(len(self.ls_remotes()), len(hostcli.BACKOFF) + 1)
        with self.subTest(old="test_ls_remote_other_failure_is_git"):
            self.forget_host_calls()
            self.hosts.script("git", ["ls-remote"],
                              stderr="fatal: '/nowhere' does not appear to be a git repository\n", code=128)
            self.refused("git")
        with self.subTest(old="test_ls_remote_output_that_is_not_a_sha_is_git"):
            self.forget_host_calls()
            self.hosts.script("git", ["ls-remote"], stdout=f"nonsense\t{REF}\n")
            self.refused("git")
        with self.subTest(old="test_ls_remote_with_two_lines_for_the_exact_ref_is_git"):
            # Taking the first would pass: it is the verified commit.
            self.forget_host_calls()
            self.hosts.script("git", ["ls-remote"], stdout=f"{self.verified}\t{REF}\n{'b' * 40}\t{REF}\n")
            self.refused("git")

    def test_get_url_failing_other_than_no_such_remote_is_git(self):
        self.hosts.script("git", ["remote", "get-url", "origin"],
                          stderr="fatal: bad config line 1 in file .git/config\n", code=128)
        self.refused("git")
        self.assertEqual(self.ls_remotes(), [])

    def test_origin_is_read_where_forge_open_pushes_from(self):
        real = hostcli.run
        cwds = []

        def spy(argv, cwd=None, clock=None):
            if list(argv[:2]) == ["git", "ls-remote"]:
                cwds.append(Path(cwd).resolve())
            return real(argv, cwd=cwd, clock=clock)

        with mock.patch.object(hostcli, "run", spy):
            self.ok("advance", "T-001", "in-progress")
            self.ok("check", "--task", "T-001")
            self.ok("advance", "T-001", "in-verify")
            self.ok("review", "record", "T-001", "--verdict", "PASS")
            self.ok("advance", "T-001", "in-pr")
            self.assertEqual(cwds, [self.wt.resolve()])
            self.ok("advance", "T-001", "in-progress")
            self.g("worktree", "remove", str(self.wt))
            self.ok("check", "--task", "T-001")
            self.ok("advance", "T-001", "in-verify")
            # Without a worktree the check runs in the root, not on the branch.
            self.ok("review", "record", "T-001", "--verdict", "PASS", "--allow-unchecked")
            self.ok("advance", "T-001", "in-pr")
        self.assertEqual(cwds, [self.wt.resolve(), self.tmp.resolve()])

    # -- helpers T-021 reuses -----------------------------------------------

    def test_verified_commit_and_origin_tip(self):
        repo = Repo(Config.load(self.tmp))
        task = repo.get("T-001")
        self.assertEqual(lifecycle.verified_commit(repo, task), self.verified)
        self.assertIsNone(lifecycle.origin_tip(repo.config, BRANCH))
        self.push_to_origin(self.verified)
        self.assertEqual(lifecycle.origin_tip(repo.config, BRANCH), self.verified)
        self.g("remote", "remove", "origin")
        self.assertIsNone(lifecycle.origin_tip(repo.config, BRANCH))

    def test_verified_commit_is_none_without_a_pass(self):
        repo = Repo(Config.load(self.tmp))
        report = repo.verify_for("T-001")
        report.meta["result"] = "FAIL"
        report.save()
        repo = Repo(Config.load(self.tmp))
        self.assertIsNone(lifecycle.verified_commit(repo, repo.get("T-001")))
        report.path.unlink()
        repo = Repo(Config.load(self.tmp))
        self.assertIsNone(lifecycle.verified_commit(repo, repo.get("T-001")))

    # -- states the check doesn't touch -------------------------------------

    def test_done_from_in_pr_doesnt_recheck(self):
        self.ok("advance", "T-001", "in-pr")
        self.commit_in_worktree()
        p = self.updates / "verify.md"
        meta, body = frontmatter.parse(p.read_text())
        meta.pop("commit")
        p.write_text(frontmatter.dump(meta, body))
        n = len(self.ls_remotes())
        self.ok("advance", "T-001", "in-pr")  # already there: no-op
        self.ok("advance", "T-001", "done")
        self.assertEqual(len(self.ls_remotes()), n)


class InPrNoGitTest(CachedFixtureTest):
    """Outside a git project `in-pr` needs only a PASS, as before."""

    def build_fixture(self, path):
        self.ok("init")
        self.set_feedback('test = "true"')
        self.approved_prd()
        self.ok("new", "epic", "login")
        self.ok("new", "task", "login", "Model")
        self.fill_task("T-001", "login")
        self.ok("advance", "T-001", "in-progress")
        self.ok("check", "--task", "T-001")
        self.ok("advance", "T-001", "in-verify")

    def setUp(self):
        super().setUp()
        self.hosts = doubles.install(self)

    def test_pass_with_null_commit_advances(self):
        self.assertFalse((self.tmp / ".git").exists())
        self.fails("advance", "T-001", "in-pr", error="not-verified")
        self.ok("review", "record", "T-001", "--verdict", "PASS")
        self.ok("advance", "T-001", "in-pr")
        self.assertEqual([c for c in self.hosts.calls("git") if c[:1] in (["ls-remote"], ["remote"])], [])
