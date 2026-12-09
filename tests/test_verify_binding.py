"""`yanf review record` binds a PASS to the commit it verified (PRD R12, R16).

In a git project a PASS reads the tip of the task's branch, refuses a dirty
worktree, refuses check evidence that isn't for that tip or wasn't clean, and
writes the tip's full sha to the report's `commit`. A FAIL records `commit`
when it can and is never refused for it. Outside git nothing new refuses.
"""

import argparse
import json
import os
import re
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from helpers import ProjectTest, template_project

from yanf import cli, frontmatter, schemas, validate, worktree
from yanf.artifacts import Repo
from yanf.config import Config
from yanf.errors import YanfFail
from yanf.validate import validate_artifact

GIT_ID = ["-c", "user.name=T", "-c", "user.email=t@example.com"]
BRANCH = "yanf/login/T-001"
REF = f"refs/heads/{BRANCH}"


def _git_failing(match, result):
    """Wrap subprocess.run so a git call whose argv contains `match` gets `result` (or raises it)."""
    real = subprocess.run

    def run(argv, *a, **kw):
        if argv and argv[0] == "git" and any(match in str(x) for x in argv):
            if isinstance(result, BaseException):
                raise result
            return subprocess.CompletedProcess(argv, *result)
        return real(argv, *a, **kw)

    return run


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


class VerifyBindingTest(CachedFixtureTest):
    def build_fixture(self, path):
        self.ok("init")
        self.set_feedback('test = "true"')
        self.approved_prd()
        self.ok("new", "epic", "login")
        self.ok("new", "task", "login", "Model")
        self.fill_task("T-001", "login")
        self.g("init", "-q", "-b", "main")
        self.g("add", "-A")
        self.g("commit", "-q", "-m", "start")
        wt = Path(self.ok("start", "T-001")["worktree"])
        type(self).wt_rel = os.path.relpath(wt.resolve(), self.tmp.resolve())
        type(self).checked = self.ok("check", "--task", "T-001")["head"]
        self.ok("advance", "T-001", "in-verify")

    def setUp(self):
        super().setUp()
        self.wt = self.tmp / self.wt_rel
        self.updates = self.tmp / ".yanf/epics/login/updates/T-001"
        self.evidence = self.updates / "check.json"

    def g(self, *args, cwd=None):
        return subprocess.run(["git", *GIT_ID, *args], cwd=cwd or self.tmp, check=True,
                              capture_output=True, text=True).stdout

    def tip(self):
        return self.g("rev-parse", REF).strip()

    def commit_in_worktree(self, name="later.txt"):
        (self.wt / name).write_text("x\n")
        self.g("add", name, cwd=self.wt)
        self.g("commit", "-q", "-m", "later", cwd=self.wt)
        return self.tip()

    def record(self, *extra, verdict="PASS"):
        return self.ok("review", "record", "T-001", "--verdict", verdict, *extra)

    def refused(self, code, *extra, verdict="PASS"):
        res = self.fails("review", "record", "T-001", "--verdict", verdict, *extra, error=code)
        self.assertFalse((self.updates / "verify.md").exists(), "a refused review writes no report")
        return " ".join(e["message"] for e in res["errors"])

    def report(self):
        meta, _ = frontmatter.parse((self.updates / "verify.md").read_text())
        return meta

    # -- PASS ---------------------------------------------------------------

    def test_pass_records_the_branch_tip(self):
        self.assertEqual(self.checked, self.tip())
        self.record()
        meta = self.report()
        self.assertEqual(meta["commit"], self.tip())
        self.assertEqual(len(meta["commit"]), 40)
        self.assertIs(meta["unchecked"], False)
        self.assertIs(meta["checks_passed"], True)

    def test_commit_after_check_is_not_checked_until_checked_again(self):
        old = self.checked
        new = self.commit_in_worktree()
        msg = self.refused("not-checked")
        self.assertIn(old, msg)
        self.assertIn(new, msg)
        self.assertIn("yanf check --task T-001", msg)
        self.assertEqual(self.ok("check", "--task", "T-001")["head"], new)
        self.record()
        self.assertEqual(self.report()["commit"], self.g("rev-parse", REF).strip())
        self.assertEqual(self.report()["commit"], new)

    def test_unclean_check_is_not_checked(self):
        (self.wt / "scratch.txt").write_text("x")
        self.assertIs(self.ok("check", "--task", "T-001")["clean"], False)
        (self.wt / "scratch.txt").unlink()
        saved = json.loads(self.evidence.read_text())
        self.assertEqual(saved["head"], self.tip())
        self.refused("not-checked")

    def test_evidence_that_does_not_bind_the_tip_is_not_checked(self):
        """Each way saved check evidence can fail to bind the tip refuses with `not-checked`.

        Merged from five tests (T-028); each subTest starts from the class fixture's evidence
        and is named by `old`, the test it was."""
        original = self.evidence.read_text()
        with self.subTest(old="test_null_or_missing_head_is_not_checked"):
            self.evidence.write_text(original)
            for head in (None, "", self.tip()[:12], self.tip().upper()):
                with self.subTest(head=head):
                    saved = json.loads(self.evidence.read_text())
                    saved.update(head=head, clean=True, ok=True)
                    self.evidence.write_text(json.dumps(saved))
                    self.refused("not-checked")
            saved.pop("head")
            self.evidence.write_text(json.dumps(saved))
            self.refused("not-checked")
        with self.subTest(old="test_clean_must_be_exactly_true"):
            self.evidence.write_text(original)
            for clean in (None, False, "true", 1, ...):
                with self.subTest(clean=clean):
                    saved = json.loads(self.evidence.read_text())
                    saved.update(head=self.tip(), ok=True, clean=clean)
                    if clean is ...:
                        saved.pop("clean")
                    self.evidence.write_text(json.dumps(saved))
                    self.refused("not-checked")
        with self.subTest(old="test_check_of_another_branch_is_not_checked"):
            self.evidence.write_text(original)
            saved = json.loads(self.evidence.read_text())
            self.assertEqual(saved["branch"], BRANCH)
            saved.update(head=self.tip(), clean=True, ok=True, branch="other")
            self.evidence.write_text(json.dumps(saved))
            msg = self.refused("not-checked")
            self.assertIn("other", msg)
            self.assertIn(BRANCH, msg)
        with self.subTest(old="test_failing_check_is_still_not_checked"):
            self.evidence.write_text(original)
            saved = json.loads(self.evidence.read_text())
            saved["ok"] = False
            self.evidence.write_text(json.dumps(saved))
            self.refused("not-checked")
        with self.subTest(old="test_check_json_that_is_not_an_object_is_not_checked"):  # last: it records
            self.evidence.write_text(original)
            for text in ("[1, 2]", "null", "5", '"ok"', "{not json"):
                with self.subTest(text=text):
                    self.evidence.write_text(text)
                    self.refused("not-checked")
            self.record("--allow-unchecked")
            meta = self.report()
            self.assertIs(meta["unchecked"], True)
            self.assertIsNone(meta["checks_passed"])
            self.assertEqual(meta["commit"], self.tip())

    def test_check_with_detached_head_at_the_tip_counts(self):
        saved = json.loads(self.evidence.read_text())
        saved.update(head=self.tip(), clean=True, ok=True, branch=None)
        self.evidence.write_text(json.dumps(saved))
        self.record()
        self.assertEqual(self.report()["commit"], self.tip())

    def set_task_branch(self, branch):
        p = self.tmp / ".yanf/epics/login/T-001.md"
        text, n = re.subn(r"(?m)^branch: .*$", lambda m: f"branch: {json.dumps(branch)}", p.read_text(), count=1)
        self.assertEqual(n, 1)
        p.write_text(text)

    def test_bad_or_missing_branch_is_no_branch(self):
        """A task branch that isn't a plain branch name, or doesn't exist, refuses with `no-branch`.

        Merged from two tests (T-028); `old` names the test each subTest was."""
        with self.subTest(old="test_branch_names_that_are_not_plain_branches_are_no_branch"):
            self.commit_in_worktree()
            self.ok("check", "--task", "T-001")  # a parent exists, so `~1` and `^` would resolve in git
            for bad in (f"{BRANCH}~1", f"{BRANCH}^", f"{BRANCH}^{{commit}}", f"{BRANCH}@{{1}}", "HEAD",
                        f"{BRANCH}:x", f"main..{BRANCH}", f"{BRANCH} x"):
                with self.subTest(branch=bad):
                    self.set_task_branch(bad)
                    self.assertEqual(Repo(Config.load(self.tmp)).get("T-001").meta["branch"], bad)
                    msg = self.refused("no-branch")
                    self.assertIn("branch name", msg)
                    self.refused("no-branch", "--allow-unchecked")
                    self.set_task_branch(BRANCH)
        with self.subTest(old="test_missing_branch_is_no_branch"):
            self.g("update-ref", "-d", REF)
            self.refused("no-branch")
            self.refused("no-branch", "--allow-unchecked")
            (self.wt / "scratch.txt").write_text("x")
            self.refused("no-branch")  # checked before dirty

    def test_fail_with_a_bad_branch_name_records_null(self):
        self.set_task_branch(f"{BRANCH}~1")
        self.record(verdict="FAIL")
        self.assertIsNone(self.report()["commit"])

    def test_dirty_worktree_refuses(self):
        """Uncommitted changes in the task's worktree refuse a PASS with `dirty`.

        Merged from three tests (T-028); `old` names the test each subTest was, and each
        undoes its change before the next."""
        with self.subTest(old="test_dirty_worktree_refuses_with_and_without_allow_unchecked"):
            (self.wt / "yanf.toml").write_text((self.wt / "yanf.toml").read_text() + "\n# edit\n")
            self.refused("dirty")
            self.refused("dirty", "--allow-unchecked")
            self.g("checkout", "-q", "--", "yanf.toml", cwd=self.wt)
        with self.subTest(old="test_untracked_file_is_dirty"):
            (self.wt / "scratch.txt").write_text("x")
            self.refused("dirty")
            (self.wt / "scratch.txt").unlink()
        with self.subTest(old="test_dirty_is_checked_before_not_checked"):  # last: it commits
            self.commit_in_worktree()
            (self.wt / "scratch.txt").write_text("x")
            self.refused("dirty")

    def test_git_failures_are_git(self):
        """git failing to report the worktree's status or the branch tip refuses with `git`.

        Merged from two tests (T-028); `old` names the test each subTest was."""
        with self.subTest(old="test_worktree_git_failure_is_git_not_clean"):
            with mock.patch("yanf.worktree.subprocess.run",
                            _git_failing("status", (128, "", "fatal: broken"))):
                self.refused("git")
        with self.subTest(old="test_git_failing_rev_parse_is_git"):
            failures = [(128, "", "fatal: bad object"), OSError("no git"),
                        subprocess.TimeoutExpired(["git"], 120)]
            for failure in failures:
                with self.subTest(failure=failure):
                    with mock.patch("yanf.worktree.subprocess.run", _git_failing(REF, failure)):
                        self.refused("git")
                        self.refused("git", "--allow-unchecked")

    def test_no_worktree_is_not_dirty(self):
        self.g("worktree", "remove", str(self.wt))
        self.record()
        self.assertEqual(self.report()["commit"], self.tip())

    def test_allow_unchecked_without_evidence_records_commit(self):
        self.evidence.unlink()
        self.refused("not-checked")
        self.record("--allow-unchecked")
        meta = self.report()
        self.assertEqual(meta["commit"], self.tip())
        self.assertIs(meta["unchecked"], True)
        self.assertIsNone(meta["check_evidence"])

    def test_allow_unchecked_on_a_stale_check_is_recorded(self):
        new = self.commit_in_worktree()
        self.record("--allow-unchecked")
        meta = self.report()
        self.assertEqual(meta["commit"], new)
        self.assertIs(meta["unchecked"], True)

    def test_existing_report_is_still_exists(self):
        self.record()
        self.fails("review", "record", "T-001", "--verdict", "PASS", error="exists")

    # -- FAIL ---------------------------------------------------------------

    def test_fail_on_a_stale_check_records_commit(self):
        new = self.commit_in_worktree()
        self.record(verdict="FAIL")
        self.assertEqual(self.report()["commit"], new)
        self.assertEqual(self.report()["result"], "FAIL")
        self.assertEqual(self.ok("show", "T-001")["status"], "in-progress")

    def test_fail_on_a_dirty_worktree_records(self):
        (self.wt / "scratch.txt").write_text("x")
        self.record(verdict="FAIL")
        self.assertEqual(self.report()["commit"], self.tip())

    def test_fail_without_a_branch_records_null(self):
        self.g("update-ref", "-d", REF)
        self.record(verdict="FAIL")
        self.assertIn("commit", self.report())
        self.assertIsNone(self.report()["commit"])

    def test_fail_when_git_fails_records_null(self):
        with mock.patch("yanf.worktree.subprocess.run", _git_failing(REF, OSError("no git"))):
            self.record(verdict="FAIL")
        self.assertIsNone(self.report()["commit"])


class VerifyBindingNoGitTest(CachedFixtureTest):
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
        self.updates = self.tmp / ".yanf/epics/login/updates/T-001"

    def report(self):
        meta, _ = frontmatter.parse((self.updates / "verify.md").read_text())
        return meta

    def test_pass_records_null_commit(self):
        self.assertFalse((self.tmp / ".git").exists())
        self.ok("review", "record", "T-001", "--verdict", "PASS")
        meta = self.report()
        self.assertIn("commit", meta)
        self.assertIsNone(meta["commit"])
        self.assertIs(meta["unchecked"], False)

    def test_fail_records_null_commit(self):
        self.ok("review", "record", "T-001", "--verdict", "FAIL")
        self.assertIsNone(self.report()["commit"])

    def test_allow_unchecked_still_works_without_evidence(self):
        (self.updates / "check.json").unlink()
        self.fails("review", "record", "T-001", "--verdict", "PASS", error="not-checked")
        self.ok("review", "record", "T-001", "--verdict", "PASS", "--allow-unchecked")
        self.assertIs(self.report()["unchecked"], True)
        self.assertIsNone(self.report()["commit"])


class ParserTest(unittest.TestCase):
    def test_review_record_has_no_option_that_sets_the_commit(self):
        def sub(p, name):
            action = next(a for a in p._actions if isinstance(a, argparse._SubParsersAction))
            return action.choices[name]

        record = sub(sub(cli.build_parser(), "review"), "record")
        opts = [o for a in record._actions for o in a.option_strings]
        self.assertIn("--allow-unchecked", opts)
        for opt in opts:
            for word in ("commit", "sha", "head", "rev", "tip"):
                self.assertNotIn(word, opt.lower(), opt)
        dests = {a.dest for a in record._actions}
        self.assertEqual(dests, {"help", "json", "root", "profile", "task", "verdict", "summary", "finding",
                                 "allow_unchecked", "guide"})


class BranchTipTest(CachedFixtureTest):
    def build_fixture(self, path):
        self.ok("init")
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=self.tmp, check=True)
        subprocess.run(["git", *GIT_ID, "commit", "-q", "--allow-empty", "-m", "x"], cwd=self.tmp, check=True)

    def setUp(self):
        super().setUp()
        self.head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.tmp, check=True,
                                   capture_output=True, text=True).stdout.strip()

    def code(self, fn):
        with self.assertRaises(YanfFail) as cm:
            fn()
        return cm.exception.code

    def test_returns_the_full_sha(self):
        self.assertEqual(worktree.branch_tip(self.tmp, "main"), self.head)

    def test_missing_branch(self):
        self.assertEqual(self.code(lambda: worktree.branch_tip(self.tmp, "nope")), "no-branch")
        self.assertEqual(self.code(lambda: worktree.branch_tip(self.tmp, "")), "no-branch")
        self.assertEqual(self.code(lambda: worktree.branch_tip(self.tmp, None)), "no-branch")

    def test_unsafe_names_are_refused_without_running_git(self):
        bad = ["main~1", "main^", "main^0", "main^{commit}", "main:x", "main@{1}", "main@{u}", "@", "ma in",
               "a..b", "main\t", "a\x7fb", "a\x01b", "a*b", "a?b", "a[b", "a\\b", "-main", "main.lock",
               "a/b.lock/c", ".main", "a/.b", "main.", "/main", "main/", "a//b", "HEAD", "refs/heads/../x"]
        with mock.patch("yanf.worktree.subprocess.run", side_effect=AssertionError("git ran")):
            for name in bad:
                with self.subTest(name=name):
                    with self.assertRaises(YanfFail) as cm:
                        worktree.branch_tip(self.tmp, name)
                    self.assertEqual(cm.exception.code, "no-branch")
                    self.assertIn("branch name", str(cm.exception))

    def test_ordinary_names_resolve(self):
        for name in ("yanf/login/T-001", "feature/a.b_c-d", "a@b", "x.y/z", "UPPER"):
            with self.subTest(name=name):
                subprocess.run(["git", "branch", name], cwd=self.tmp, check=True)
                self.assertTrue(worktree.valid_branch_name(name))
                self.assertEqual(worktree.branch_tip(self.tmp, name), self.head)

    def test_only_branches_resolve(self):
        subprocess.run(["git", "tag", "v1"], cwd=self.tmp, check=True)
        self.assertEqual(self.code(lambda: worktree.branch_tip(self.tmp, "v1")), "no-branch")
        self.assertEqual(self.code(lambda: worktree.branch_tip(self.tmp, "HEAD")), "no-branch")

    def test_git_failures(self):
        outside = self.tmp / "not-a-repo"
        outside.mkdir()
        (self.tmp / "not-a-repo" / ".git").write_text("gitdir: /nonexistent\n")
        self.assertEqual(self.code(lambda: worktree.branch_tip(outside, "main")), "git")
        for failure in (OSError("no git"), subprocess.TimeoutExpired(["git"], 120), (128, "", "fatal: x")):
            with self.subTest(failure=failure):
                with mock.patch("yanf.worktree.subprocess.run", _git_failing("rev-parse", failure)):
                    self.assertEqual(self.code(lambda: worktree.branch_tip(self.tmp, "main")), "git")

    def test_output_that_is_not_a_sha_is_git(self):
        for out in ("", "abc\n", "x" * 40 + "\n"):
            with self.subTest(out=out):
                with mock.patch("yanf.worktree.subprocess.run", _git_failing("rev-parse", (0, out, ""))):
                    self.assertEqual(self.code(lambda: worktree.branch_tip(self.tmp, "main")), "git")


class IsCleanStrictTest(CachedFixtureTest):
    def build_fixture(self, path):
        self.ok("init")
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=self.tmp, check=True)
        subprocess.run(["git", *GIT_ID, "add", "-A"], cwd=self.tmp, check=True)
        subprocess.run(["git", *GIT_ID, "commit", "-q", "-m", "x"], cwd=self.tmp, check=True)

    def test_clean_and_dirty(self):
        self.assertIs(worktree.is_clean_strict(self.tmp), True)
        (self.tmp / "scratch.txt").write_text("x")
        self.assertIs(worktree.is_clean_strict(self.tmp), False)

    def test_git_failures_raise_git_never_clean(self):
        for failure in (OSError("no git"), subprocess.TimeoutExpired(["git"], 120), (128, "", "fatal: x")):
            with self.subTest(failure=failure):
                with mock.patch("yanf.worktree.subprocess.run", _git_failing("status", failure)):
                    with self.assertRaises(YanfFail) as cm:
                        worktree.is_clean_strict(self.tmp)
                    self.assertEqual(cm.exception.code, "git")


class ShaTypeTest(unittest.TestCase):
    def test_sha_is_40_or_64_lowercase_hex(self):
        for good in ("a" * 40, "0123456789abcdef" * 4, "f" * 64):
            with self.subTest(good=good):
                self.assertTrue(validate._is_sha(good))
        for bad in ("A" * 40, "a" * 39, "a" * 41, "a" * 63, "a" * 65, "g" * 40, " " + "a" * 40,
                    "a" * 40 + "\n", 1234, None, ["a" * 40], "HEAD", "main"):
            with self.subTest(bad=bad):
                self.assertFalse(validate._is_sha(bad))

    def test_sha_type_is_registered(self):
        self.assertIn("sha", validate._FIELD_TYPES)
        self.assertIn("sha", validate._FIELD_DESC)


class VerifySchemaTest(CachedFixtureTest):
    """The verify contract's optional `commit` field (PRD R16)."""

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
        self.ok("review", "record", "T-001", "--verdict", "PASS")

    def setUp(self):
        super().setUp()
        self.path = self.tmp / ".yanf/epics/login/updates/T-001/verify.md"

    def test_commit_declared_optional_sha(self):
        verify = schemas.SCHEMAS["verify"]
        self.assertEqual(verify["fields"], {"commit": "sha"})
        self.assertNotIn("commit", verify["required"])
        self.assertEqual(verify["required"], ["task", "result", "created"])
        self.assertIn("sha", schemas.__doc__)
        self.assertIn("`commit`", schemas.__doc__)

    def set_commit(self, value):
        meta, body = frontmatter.parse(self.path.read_text())
        if value is ...:
            meta.pop("commit", None)
        else:
            meta["commit"] = value
        self.path.write_text(frontmatter.dump(meta, body))

    def issues(self):
        repo = Repo(Config.load(self.tmp))
        return [i for i in validate_artifact(repo.get("verify/T-001"), repo) if "commit" in i["message"]]

    def test_unset_empty_or_null_commit_passes(self):
        for value in (..., None, ""):
            with self.subTest(value=value):
                self.set_commit(value)
                self.assertEqual(self.issues(), [])
        self.set_commit(...)
        self.assertEqual([i for i in self.ok("validate")["issues"] if i["severity"] == "error"], [])

    def test_a_sha_passes(self):
        for value in ("a" * 40, "b" * 64):
            with self.subTest(value=value):
                self.set_commit(value)
                self.assertEqual(self.issues(), [])

    def test_a_commit_that_is_not_a_sha_is_flagged(self):
        for value in ("HEAD", "main", "abc123", "A" * 40, "a" * 41):
            with self.subTest(value=value):
                self.set_commit(value)
                got = self.issues()
                self.assertEqual([i["code"] for i in got], ["bad-value"], got)
                self.assertIn("sha", got[0]["message"])
                code, res = self.y("validate")
                self.assertEqual(code, 1)
                self.assertIn(("verify/T-001", "bad-value"),
                              [(i["ref"], i["code"]) for i in res["data"]["issues"]])


if __name__ == "__main__":
    unittest.main()
