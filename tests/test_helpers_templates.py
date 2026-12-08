"""T-025: cached project templates and fresh-exception mocks in helpers.py.

Some tests here run small inner test classes through their own suite, to see
what a class or module that uses a template reports and leaves behind. Those
inner classes get a module name that isn't imported, so the inner run doesn't
set up or tear down this module's fixtures.
"""

import os
import subprocess
import sys
import tempfile
import traceback
import types
import unittest
from pathlib import Path
from unittest import mock

import helpers
from helpers import (
    GIT_TEMPLATE,
    ORIGIN_TEMPLATE,
    PRD_TEMPLATE,
    PROJECT_TEMPLATE,
    TEMPLATE_PROJECT,
    ProjectTest,
    TemplateBuildError,
    class_template,
    fresh_raise,
    module_template,
    run_yanf,
    template_steps,
)

INNER = "yanf_inner_tests"  # not in sys.modules, so the inner runs skip module fixtures


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


def run_inner(*tests):
    """Run test instances, in this order, in a top-level suite of their own."""
    result = unittest.TestResult()
    unittest.TestSuite(tests).run(result)
    return result


def track_dirs(test):
    """Record every yanf-test-* dir (projects and templates) made while `test` runs."""
    made = []
    real = tempfile.mkdtemp

    def mkdtemp(*args, **kwargs):
        path = real(*args, **kwargs)
        if kwargs.get("prefix", "").startswith("yanf-test-"):
            made.append(Path(path).resolve())  # as the helpers hold it
        return path

    patcher = mock.patch.object(helpers.tempfile, "mkdtemp", side_effect=mkdtemp)
    patcher.start()
    test.addCleanup(patcher.stop)
    return made


def templates(made):
    return [p for p in made if p.name.startswith("yanf-test-tpl-")]


def started_task(path):
    """Template step: a task with its worktree, made by `yanf start`."""
    root = Path(path) / TEMPLATE_PROJECT
    run_yanf(root, "new", "epic", "login")
    run_yanf(root, "new", "task", "login", "Model")
    helpers.fill_sections_in(root / ".yanf/epics/login/T-001.md",
                             {"Description": "Build it.", "Acceptance Criteria": "- [ ] It works"})
    run_yanf(root, "start", "T-001")


STARTED_TEMPLATE = template_steps(*ORIGIN_TEMPLATE.steps, started_task)


def failing_step(path):
    raise RuntimeError("disk full")


def bad_gate_step(path):
    run_yanf(Path(path) / TEMPLATE_PROJECT, "gate", "approve", "prd/nope")


# -- isolation -----------------------------------------------------------------


def make_pair():
    class Pair(ProjectTest):
        init = False
        seen = []

        def setUp(self):
            super().setUp()
            self.use_template(GIT_TEMPLATE)  # built once for the class
            Pair.seen.append(self.tmp)

        def test_writer(self):
            (self.tmp / "leak.txt").write_text("mine\n")
            (self.tmp / "yanf.toml").write_text("changed\n")
            git(self.tmp, "-c", "user.name=T", "-c", "user.email=t@example.com",
                "commit", "-q", "--allow-empty", "-m", "writer")

        def test_reader(self):
            self.assertFalse((self.tmp / "leak.txt").exists())
            self.assertNotEqual((self.tmp / "yanf.toml").read_text(), "changed\n")
            self.assertEqual(git(self.tmp, "rev-list", "--count", "HEAD").strip(), "1")
            self.ok("gate", "check", "prd/login")

    Pair.__module__ = INNER
    return Pair


class IsolationTest(unittest.TestCase):
    def test_writes_dont_reach_the_next_test_in_either_order(self):
        for order in (("test_writer", "test_reader"), ("test_reader", "test_writer")):
            with self.subTest(order=order):
                Pair = make_pair()
                made = track_dirs(self)
                result = run_inner(*(Pair(name) for name in order))
                self.assertEqual((result.testsRun, result.errors, result.failures), (2, [], []))
                self.assertEqual(len(templates(made)), 1, "one build for the class")
                self.assertEqual(len(set(Pair.seen)), 2, "each test has its own copy")
                self.assertEqual([p for p in made if p.exists()], [], "every dir is removed")


# -- cleanup and build failures ------------------------------------------------


class CleanupTest(unittest.TestCase):
    def test_class_template_is_removed_after_the_class(self):
        made = track_dirs(self)

        class Uses(ProjectTest):
            init = False

            @classmethod
            def setUpClass(cls):
                cls.tpl = class_template(cls, ORIGIN_TEMPLATE)

            def setUp(self):
                super().setUp()
                self.use_template(self.tpl)
                type(self).dirs = (self.tmp, self.origin)

            def test_one(self):
                self.assertTrue(self.origin.is_dir())

            def test_two(self):
                self.assertTrue(self.tpl.is_dir())

        Uses.__module__ = INNER
        result = run_inner(Uses("test_one"), Uses("test_two"))
        self.assertEqual((result.testsRun, result.errors, result.failures), (2, [], []))
        self.assertEqual(templates(made), [Uses.tpl])
        for d in (*made, *Uses.dirs):
            self.assertFalse(d.exists(), d)

    def test_module_template_is_removed_after_the_module(self):
        made = track_dirs(self)
        name = "yanf_inner_module"
        module = types.ModuleType(name)
        sys.modules[name] = module
        self.addCleanup(sys.modules.pop, name, None)
        seen = {}

        class First(ProjectTest):
            init = False

            def setUp(self):
                super().setUp()
                self.use_template(module_template(PROJECT_TEMPLATE))

            def test_it(self):
                seen.setdefault("paths", []).append(module_template(PROJECT_TEMPLATE))
                self.ok("status")

        class Second(First):
            pass

        First.__module__ = Second.__module__ = name
        result = run_inner(First("test_it"), Second("test_it"))
        self.assertEqual((result.testsRun, result.errors, result.failures), (2, [], []))
        self.assertEqual(len(templates(made)), 1, "both classes share the module's template")
        self.assertEqual(seen["paths"], templates(made) * 2)
        self.assertEqual([p for p in made if p.exists()], [])

    def test_a_failing_build_names_the_step_in_every_test_and_leaves_no_dir(self):
        made = track_dirs(self)
        build = template_steps(*PRD_TEMPLATE.steps, failing_step)

        class Lazy(ProjectTest):
            init = False

            def setUp(self):
                super().setUp()
                self.use_template(build)  # class_template(type(self), build), cleaning up on failure

            def test_one(self):
                pass

            def test_two(self):
                pass

        Lazy.__module__ = INNER
        result = run_inner(Lazy("test_one"), Lazy("test_two"))
        self.assertEqual(len(result.errors), 2, "every test reports the failure")
        for _test, text in result.errors:
            self.assertIn("TemplateBuildError", text)
            self.assertIn("failing_step", text)
            self.assertIn("disk full", text)
        self.assertEqual(len(templates(made)), 1, "the build isn't retried for each test")
        self.assertEqual(len(made), 3, "the template and each test's project")
        self.assertEqual([p for p in made if p.exists()], [], "nothing is left behind")
        self.assertNotIn(build, Lazy.__dict__.get("_yanf_templates", {}))

    def test_a_failing_build_in_setupclass_names_the_step(self):
        made = track_dirs(self)
        build = template_steps(*PROJECT_TEMPLATE.steps, bad_gate_step)

        class Eager(ProjectTest):
            @classmethod
            def setUpClass(cls):
                cls.tpl = class_template(cls, build)

            def test_one(self):
                pass

        Eager.__module__ = INNER
        result = run_inner(Eager("test_one"))
        self.assertEqual(len(result.errors), 1)
        text = result.errors[0][1]
        self.assertIn("bad_gate_step", text)
        self.assertIn("yanf gate approve prd/nope", text)
        self.assertEqual(len(templates(made)), 1)
        self.assertEqual([p for p in made if p.exists()], [])

    def test_build_restores_the_environment(self):
        saved = {k: os.environ.get(k) for k in ("YANF_ACTOR", "YANF_NOW", "YANF_ROOT")}
        self.addCleanup(lambda: [os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
                                 for k, v in saved.items()])
        os.environ.update(YANF_ACTOR="Someone Else", YANF_NOW="2020-01-01T00:00:00Z", YANF_ROOT="/nowhere")
        seen = {}

        def look(path):
            seen.update({k: os.environ.get(k) for k in ("YANF_ACTOR", "YANF_NOW", "YANF_ROOT")})

        class Env(unittest.TestCase):
            pass

        class_template(Env, template_steps(look))
        Env.doClassCleanups()
        self.assertEqual(seen, {"YANF_ACTOR": "Test Person", "YANF_NOW": None, "YANF_ROOT": None})
        self.assertEqual((os.environ["YANF_ACTOR"], os.environ["YANF_NOW"], os.environ["YANF_ROOT"]),
                         ("Someone Else", "2020-01-01T00:00:00Z", "/nowhere"))


# -- copies of git templates ---------------------------------------------------


class GitCopyTest(ProjectTest):
    init = False

    @classmethod
    def setUpClass(cls):
        cls.tpl = class_template(cls, STARTED_TEMPLATE)

    def setUp(self):
        super().setUp()
        self.use_template(self.tpl)
        self.wt = self.tmp / ".yanf" / "worktrees" / "T-001"

    def test_copy_carries_no_template_path(self):
        needles = {os.fsencode(self.tpl), os.fsencode(self.tpl.resolve())}
        checked = 0
        for top in (self.tmp, self.origin):
            for dirpath, dirnames, filenames in os.walk(top):
                for name in dirnames + filenames:
                    p = Path(dirpath, name)
                    if p.is_symlink():
                        data = os.fsencode(os.readlink(p))
                    elif p.is_file():
                        data = p.read_bytes()
                    else:
                        continue
                    checked += 1
                    for needle in needles:
                        self.assertNotIn(needle, data, p)
        self.assertGreater(checked, 50)
        self.assertTrue((self.tmp / ".git" / "config").is_file())
        self.assertTrue((self.wt / ".git").is_file())

    def test_origin_points_at_the_copy_and_works(self):
        self.assertEqual(self.origin, self.tmp.with_name(self.tmp.name + "-origin.git"))
        self.assertEqual(git(self.tmp, "remote", "get-url", "origin").strip(), str(self.origin))
        git(self.tmp, "fetch", "-q", "origin")
        git(self.tmp, "-c", "user.name=T", "-c", "user.email=t@example.com",
            "commit", "-q", "--allow-empty", "-m", "more")
        git(self.tmp, "push", "-q", "origin", "main:refs/heads/copied")
        head = git(self.tmp, "rev-parse", "HEAD").strip()
        self.assertEqual(git(self.origin, "rev-parse", "refs/heads/copied").strip(), head)
        tpl_origin = self.tpl / helpers.TEMPLATE_ORIGIN
        self.assertNotIn("copied", git(tpl_origin, "branch", "--list"))

    def test_worktree_is_valid_at_the_copy(self):
        listed = git(self.tmp, "worktree", "list", "--porcelain")
        paths = [line.split(" ", 1)[1] for line in listed.splitlines() if line.startswith("worktree ")]
        self.assertEqual(paths, [str(self.tmp.resolve()), str(self.wt.resolve())])
        self.assertEqual(git(self.wt, "rev-parse", "--show-toplevel").strip(), str(self.wt.resolve()))
        self.assertEqual(git(self.wt, "branch", "--show-current").strip(), "yanf/login/T-001")
        self.assertEqual(git(self.wt, "status", "--porcelain"), "")
        self.assertNotIn("prunable", git(self.tmp, "worktree", "list", "--porcelain"))

    def test_yanf_runs_against_the_copy(self):
        task = self.ok("show", "T-001")
        self.assertEqual(task["status"], "in-progress")
        self.assertTrue(task["path"].startswith(str(self.tmp)), task["path"])
        again = self.ok("start", "T-001")
        self.assertEqual(Path(again["worktree"]), self.wt.resolve())
        self.assertFalse(again["created"])


class PrdCopyTest(ProjectTest):
    init = False

    def setUp(self):
        super().setUp()
        self.use_template(class_template(type(self), PRD_TEMPLATE))

    def test_gate_check_passes_in_the_copy(self):
        self.ok("gate", "check", "prd/login")

    def test_copy_answers_like_a_fresh_build(self):
        copied = self.ok("show", "prd/login")
        class Fresh(ProjectTest):  # a project built the slow way
            def runTest(self):
                pass

        fresh = Fresh()
        fresh.setUp()
        try:
            fresh.approved_prd()
            built = fresh.ok("show", "prd/login")
        finally:
            fresh.tearDown()
        for d in (copied, built):  # drop what depends on where and when it was built
            d.pop("path", None)
            for key in ("created", "updated", "approved_at"):
                d["meta"].pop(key, None)
        self.assertEqual(copied, built)
        self.assertNotIn(str(self.tmp.parent / "yanf-test-tpl-"), str(self.ok("show", "prd/login")))

    def test_project_template_needs_no_git(self):
        tpl = class_template(type(self), PROJECT_TEMPLATE)
        self.use_template(tpl)
        self.assertFalse((self.tmp / ".git").exists())
        self.assertFalse(hasattr(self, "origin"))
        self.assertEqual(sorted(p.name for p in tpl.iterdir()), [TEMPLATE_PROJECT])
        self.fails("gate", "check", "prd/login", code=2, error="not-found")

    def test_git_template_has_one_commit_with_a_fixed_identity(self):
        self.use_template(class_template(type(self), GIT_TEMPLATE))
        self.assertEqual(git(self.tmp, "rev-list", "--count", "HEAD").strip(), "1")
        who = git(self.tmp, "log", "-1", "--format=%an <%ae>|%cn <%ce>").strip()
        self.assertEqual(who, "T <t@example.com>|T <t@example.com>")
        self.assertEqual(git(self.tmp, "branch", "--show-current").strip(), "main")
        self.assertEqual(git(self.tmp, "status", "--porcelain"), "")


# -- fresh_raise -----------------------------------------------------------------


class Target:
    def call(self):
        raise AssertionError("patched out")


class FreshRaiseTest(unittest.TestCase):
    def test_each_call_raises_a_new_instance(self):
        side_effect = fresh_raise(RuntimeError, "boom")
        seen = []
        for _ in range(3):
            with self.assertRaises(RuntimeError) as cm:
                side_effect("any", key="args")
            seen.append(cm.exception)
        self.assertEqual([e.args for e in seen], [("boom",)] * 3)
        self.assertEqual(len({id(e) for e in seen}), 3)

    def tb_lengths(self, side_effect):
        lengths = []
        with mock.patch.object(Target, "call", side_effect=side_effect):
            for _ in range(100):
                try:
                    Target().call()
                except RuntimeError as e:
                    lengths.append(len(traceback.extract_tb(e.__traceback__)))
        return lengths

    def test_tracebacks_stay_the_same_length(self):
        lengths = self.tb_lengths(fresh_raise(RuntimeError, "boom"))
        self.assertEqual(len(lengths), 100)
        self.assertEqual(set(lengths), {lengths[0]})
        # A reused instance is what fresh_raise avoids: its traceback grows on each raise.
        grown = self.tb_lengths(RuntimeError("boom"))
        self.assertGreater(grown[-1], grown[0])


if __name__ == "__main__":
    unittest.main()
