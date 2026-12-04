"""T-030: the per-test subprocess guard and its allowance table (PRD R9).

The guard's own behaviour is shown with scratch test cases run inside these
tests, under a module name that isn't imported, so the real allowance table is
never edited: a scratch entry is patched in for one run.
"""

import ast
import importlib
import importlib.util
import subprocess
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

import helpers
from helpers import (
    SUBPROCESS_ALLOWANCE,
    SUBPROCESS_LIMIT,
    ProjectTest,
    TemplateBuildError,
    class_template,
    module_template,
    subprocesses_started,
    template_steps,
)

TESTS = Path(__file__).resolve().parent
INNER = "yanf_guard_inner"  # not in sys.modules, so the inner runs skip module fixtures

#: The allowance when the guard landed (R9, amended by the owner to at most 20): test id -> limit.
#: The table may only shrink: an entry can leave it or lower its limit, but a new id or a higher
#: limit needs a person's approval.
FROZEN_ALLOWANCE = {
    "test_hooks_gitconfig.FailClosedConfigTest.test_push_check_error_denies_config_commands": 860,
    "test_hooks_push.FailClosedTest.test_hook_runs_no_git": 860,
    "test_hooks_push.NoBaseBranchTest.test_hook_runs_no_git": 860,
    "test_hooks_gitconfig.FailClosedConfigTest.test_hook_runs_no_subprocess": 680,
    "test_hooks_push.AllowListTest.test_denied_pushes_show_the_allowed_form": 510,
    "test_hooks_gitconfig.ConfigBashTest.test_denied_with_the_rule_and_the_allowed_form": 350,
    "test_hooks_gitconfig.ConfigBashTest.test_allowed": 330,
    "test_hooks_push.AllowListTest.test_allowed": 210,
    "test_hooks_push.NoBaseBranchTest.test_allowed_push_needs_the_base_branch_set": 210,
    "test_hooks_push.AllowListTest.test_fallback_denies_and_says_how_to_get_around_it": 140,
    "test_hooks_evidence.EvidenceHookTest.test_shell_writes_denied": 210,
    "test_forge_restack.RestackMergeOptionsTest.test_merge_options_dont_change_the_merges": 300,
    "test_forge_restack.RestackChainTest.test_restacks_the_chain": 150,
    "test_forge_drivers.StatusTest.test_ci": 150,
    "test_forge_open.NativeGitHubTest.test_an_ancestor_without_a_verified_commit_proceeds_only_when_on_origin": 130,
}


def scratch(body):
    """A scratch test case whose one test runs `body(test)`; its id is yanf_guard_inner.Scratch.test_it."""
    cls = type("Scratch", (unittest.TestCase,), {"__module__": INNER, "test_it": lambda self: body(self)})
    return cls("test_it")


def run_inner(test):
    result = unittest.TestResult()
    test.run(result)
    return result


def start_true(n):
    def body(test):
        for _ in range(n):
            subprocess.run(["true"], check=True)
    return body


SCRATCH_ID = f"{INNER}.Scratch.test_it"


def start_60(path):
    start_true(60)(None)


def start_101(path):
    start_true(101)(None)


# Declared templates: bound at module level here, before this module's first test runs.
DECLARED = template_steps(start_60)
DECLARED_FOR_MODULE = template_steps(start_60)
DECLARED_OVER = template_steps(start_101)
DECLARED_IN = {"over": template_steps(start_101)}


class GuardTest(unittest.TestCase):
    def assertPassed(self, result):
        self.assertEqual((result.testsRun, result.failures, result.errors), (1, [], []))

    def test_over_the_limit_fails_naming_the_test_the_count_and_the_limit(self):
        result = run_inner(scratch(start_true(101)))
        self.assertEqual(result.testsRun, 1)
        self.assertEqual(result.errors, [])
        self.assertEqual(len(result.failures), 1)
        test, text = result.failures[0]
        self.assertEqual(test.id(), SCRATCH_ID)
        self.assertIn(f"{SCRATCH_ID} started 101 subprocesses; limit 100", text)
        self.assertIn("SUBPROCESS_ALLOWANCE in tests/helpers.py", text)

    def test_an_allowance_entry_raises_that_tests_limit(self):
        with mock.patch.dict(SUBPROCESS_ALLOWANCE, {SCRATCH_ID: (150, "scratch: starts 101")}):
            self.assertPassed(run_inner(scratch(start_true(101))))
        with mock.patch.dict(SUBPROCESS_ALLOWANCE, {SCRATCH_ID: (100, "scratch: a lower limit")}):
            result = run_inner(scratch(start_true(101)))
        self.assertIn("limit 100", result.failures[0][1])

    def test_exactly_the_limit_passes(self):
        seen = []

        def body(test):
            start_true(SUBPROCESS_LIMIT)(test)
            seen.append(subprocesses_started())

        self.assertPassed(run_inner(scratch(body)))
        self.assertEqual(seen, [SUBPROCESS_LIMIT])

    def test_counts_setup_and_cleanups_and_a_failed_start(self):
        seen = []

        def body(test):
            test.addCleanup(lambda: seen.append(subprocesses_started()))
            subprocess.run(["true"])
            subprocess.check_output(["true"])
            with self.assertRaises(FileNotFoundError):
                subprocess.run(["yanf-no-such-command-x"])

        test = scratch(body)
        type(test).setUp = lambda self: subprocess.call(["true"])
        self.assertPassed(run_inner(test))
        self.assertEqual(seen, [4])

    def test_mocked_subprocess_run_and_popen_are_not_counted(self):
        seen = []

        def body(test):
            with mock.patch("subprocess.run") as run:
                for _ in range(SUBPROCESS_LIMIT + 50):
                    subprocess.run(["true"])
            self.assertEqual(run.call_count, SUBPROCESS_LIMIT + 50)
            with mock.patch("subprocess.Popen") as popen:
                for _ in range(SUBPROCESS_LIMIT + 50):
                    subprocess.Popen(["true"]).communicate()
            self.assertEqual(popen.call_count, SUBPROCESS_LIMIT + 50)
            subprocess.run(["true"])  # the real one again once the mocks are gone
            seen.append(subprocesses_started())

        self.assertPassed(run_inner(scratch(body)))
        self.assertEqual(seen, [1])

    def test_an_inner_test_isnt_charged_to_the_outer_one(self):
        subprocess.run(["true"])
        run_inner(scratch(start_true(3)))
        self.assertEqual(subprocesses_started(), 1)

    def test_a_subprocess_still_runs_and_returns_as_without_the_guard(self):
        p = subprocess.run(["sh", "-c", "echo out; echo err >&2; exit 3"], capture_output=True, text=True)
        self.assertEqual((p.returncode, p.stdout, p.stderr), (3, "out\n", "err\n"))
        with subprocess.Popen(["cat"], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as p:
            self.assertEqual(p.communicate(b"x")[0], b"x")

    def test_a_run_without_a_result_still_checks(self):
        test = scratch(start_true(101))
        result = test.run()
        self.assertEqual(len(result.failures), 1)
        self.assertIn("started 101 subprocesses; limit 100", result.failures[0][1])

    def test_installed_once_whatever_the_module_name(self):
        self.assertIs(unittest.TestCase.__dict__["_yanf_subprocess_guard"], helpers._GUARD)
        run, init = unittest.TestCase.run, subprocess.Popen.__init__
        again = self.load_helpers_again()
        self.assertIs(again._GUARD, helpers._GUARD)
        self.assertIs(again.SUBPROCESS_ALLOWANCE, helpers.SUBPROCESS_ALLOWANCE)
        self.assertIs(unittest.TestCase.run, run)
        self.assertIs(subprocess.Popen.__init__, init)


    def load_helpers_again(self):
        spec = importlib.util.spec_from_file_location("yanf_helpers_again", TESTS / "helpers.py")
        again = importlib.util.module_from_spec(spec)
        path = list(sys.path)
        try:
            spec.loader.exec_module(again)
        finally:
            sys.path[:] = path
        return again

    def test_a_removed_wrapper_makes_the_next_import_fail_loudly(self):
        guard = helpers._GUARD
        with mock.patch.object(unittest.TestCase, "run", guard.run.__wrapped__):
            self.assertFalse(guard.installed())
            with self.assertRaisesRegex(RuntimeError, "subprocess guard .* was removed"):
                self.load_helpers_again()
        with mock.patch.object(subprocess.Popen, "__init__", guard.popen_init.__wrapped__):
            self.assertFalse(guard.installed())
            with self.assertRaisesRegex(RuntimeError, "subprocess guard .* was removed"):
                self.load_helpers_again()
        self.assertTrue(guard.installed())

    def test_a_file_run_as_main_is_named_and_allowed_by_its_module(self):
        for name, main in (
            ("test_scratch_file", types.SimpleNamespace(__spec__=None, __file__="/x/tests/test_scratch_file.py")),
            ("test_scratch_mod", types.SimpleNamespace(__spec__=types.SimpleNamespace(name="test_scratch_mod"),
                                                       __file__="/x/tests/test_scratch_mod.py")),
        ):
            with self.subTest(main=name):
                test = scratch(start_true(SUBPROCESS_LIMIT + 1))
                type(test).__module__ = "__main__"
                self.assertEqual(test.id(), "__main__.Scratch.test_it")
                with mock.patch.dict(sys.modules, {"__main__": main}):
                    self.assertEqual(helpers.guard_test_id(test), f"{name}.Scratch.test_it")
                    failed = run_inner(test)
                    with mock.patch.dict(SUBPROCESS_ALLOWANCE, {f"{name}.Scratch.test_it": (150, "scratch")}):
                        self.assertPassed(run_inner(test))
                self.assertIn(f"{name}.Scratch.test_it started 101 subprocesses; limit 100", failed.failures[0][1])

    def test_active_in_a_plain_test_case(self):
        self.assertTrue(helpers._GUARD.installed())
        self.assertEqual(helpers._GUARD.test, self.id())
        before = subprocesses_started()
        subprocess.run(["true"])
        self.assertEqual(subprocesses_started(), before + 1)

    def test_installed_when_a_plain_module_is_run_alone(self):
        code = ("import subprocess, sys, unittest; sys.path.insert(0, sys.argv[1]); import test_measure_tools; "
                "g = unittest.TestCase.__dict__['_yanf_subprocess_guard']; assert g.installed(); "
                "assert 'helpers' in sys.modules; print('guarded')")
        p = subprocess.run([sys.executable, "-c", code, str(TESTS)], capture_output=True, text=True)
        self.assertEqual((p.returncode, p.stdout.strip()), (0, "guarded"), p.stderr)



class TemplateBuildTest(unittest.TestCase):
    """A declared template's first build in its scope is counted on its own; anything else is the test's."""

    def run_scratch(self, body, *, times=1, cls=None):
        """Run `body` as the one test of a scratch class, `times` times; return the result and each count."""
        cls = cls or type(scratch(None))
        seen = []

        def test_it(test):
            body(test)
            seen.append(subprocesses_started())

        cls.test_it = test_it
        result = unittest.TestResult()
        unittest.TestSuite([cls("test_it") for _ in range(times)]).run(result)
        return result, seen

    def assertChargedOver(self, result):
        self.assertEqual(result.errors, [])
        self.assertEqual(len(result.failures), 1, result.failures)
        self.assertIn(f"{SCRATCH_ID} started 110 subprocesses; limit 100", result.failures[0][1])

    def test_a_declared_templates_first_build_isnt_charged_in_any_order(self):
        def body(test):
            class_template(type(test), DECLARED)  # 60, built by whichever test runs first
            start_true(50)(test)

        shared = helpers._GUARD.shared
        result, seen = self.run_scratch(body, times=2)
        self.assertEqual((result.testsRun, result.failures, result.errors), (2, [], []))
        self.assertEqual(seen, [50, 50])
        self.assertEqual(helpers._GUARD.shared - shared, 60)

    def test_a_declared_module_template_isnt_charged(self):
        def body(test):
            module_template(DECLARED_FOR_MODULE)
            start_true(50)(test)

        result, seen = self.run_scratch(body)
        self.assertEqual((result.failures, result.errors, seen), ([], [], [50]))

    def test_a_declared_build_over_its_limit_fails_naming_the_template(self):
        for template, name in ((DECLARED_OVER, "test_subprocess_guard.DECLARED_OVER"),
                               (DECLARED_IN["over"], "test_subprocess_guard.DECLARED_IN[over]")):
            with self.subTest(template=name):
                self.assertEqual(helpers._GUARD.declared_name(template), name)
                result, _ = self.run_scratch(lambda test: class_template(type(test), template))
                self.assertEqual(result.failures, [])
                self.assertEqual(len(result.errors), 1)
                self.assertIn(f"template:{name} started 101 subprocesses; limit 100 "
                              "(see SUBPROCESS_ALLOWANCE in tests/helpers.py)", result.errors[0][1])
                with mock.patch.dict(SUBPROCESS_ALLOWANCE, {f"template:{name}": (150, "scratch")}):
                    result, seen = self.run_scratch(lambda test: class_template(type(test), template))
                self.assertEqual((result.failures, result.errors, seen), ([], [], [0]))

    # The ways around the exemption: each is charged to the test, which then fails.

    def test_a_template_made_in_the_test_is_charged(self):
        result, _ = self.run_scratch(lambda test: (class_template(type(test), template_steps(start_60)),
                                                   start_true(50)(test)))
        self.assertChargedOver(result)

    def test_a_lambda_template_is_charged(self):
        result, _ = self.run_scratch(lambda test: (class_template(type(test), lambda path: start_60(path)),
                                                   start_true(50)(test)))
        self.assertChargedOver(result)

    def test_a_module_level_binding_made_in_a_test_is_charged(self):
        def body(test):
            globals()["LATE"] = template_steps(start_60)
            try:
                class_template(type(test), LATE)  # noqa: F821
            finally:
                del globals()["LATE"]
            start_true(50)(test)

        result, _ = self.run_scratch(body)
        self.assertChargedOver(result)

    def test_a_rebuild_of_a_declared_template_is_charged(self):
        def body(test):
            class_template(type(test), DECLARED)  # the first build: not charged
            type(test)._yanf_templates.clear()  # forget it, so it builds again
            class_template(type(test), DECLARED)  # charged: 60
            start_true(50)(test)

        result, _ = self.run_scratch(body)
        self.assertChargedOver(result)

    def test_a_template_for_another_class_is_charged(self):
        other = type("Other", (unittest.TestCase,), {"__module__": INNER})
        result, _ = self.run_scratch(lambda test: (class_template(other, DECLARED), start_true(50)(test)))
        self.assertChargedOver(result)

    def test_no_way_to_count_a_block_as_shared(self):
        self.assertFalse(hasattr(helpers, "shared_fixture"))
        self.assertEqual([n for n in vars(helpers) if "shared" in n.lower()], [])


class GuardInProjectTest(ProjectTest):
    def test_active_in_a_project_test(self):
        self.assertTrue(helpers._GUARD.installed())
        self.assertEqual(helpers._GUARD.test, self.id())
        before = subprocesses_started()
        self.git("init", "-q")
        self.assertEqual(subprocesses_started(), before + 1)


class AllowanceTableTest(unittest.TestCase):
    def test_table_is_frozen_it_may_only_shrink(self):
        added = sorted(set(SUBPROCESS_ALLOWANCE) - set(FROZEN_ALLOWANCE))
        self.assertEqual(added, [], "SUBPROCESS_ALLOWANCE is frozen (PRD R9): a new entry needs a person's "
                                    "approval; make the test start fewer subprocesses instead")
        raised = {tid: (limit, FROZEN_ALLOWANCE[tid]) for tid, (limit, _) in SUBPROCESS_ALLOWANCE.items()
                  if tid in FROZEN_ALLOWANCE and limit > FROZEN_ALLOWANCE[tid]}
        self.assertEqual(raised, {}, "SUBPROCESS_ALLOWANCE is frozen (PRD R9): a higher limit needs a "
                                     "person's approval; make the test start fewer subprocesses instead")

    def test_at_most_20_entries_each_with_a_limit_over_100_and_a_one_line_reason(self):
        self.assertLessEqual(len(SUBPROCESS_ALLOWANCE), 20)
        for test_id, entry in SUBPROCESS_ALLOWANCE.items():
            with self.subTest(test=test_id):
                limit, reason = entry
                self.assertIsInstance(limit, int)
                self.assertGreater(limit, SUBPROCESS_LIMIT)
                self.assertIsInstance(reason, str)
                self.assertTrue(reason.strip())
                self.assertNotIn("\n", reason)

    def test_every_entry_names_a_test_or_template_that_exists(self):
        for entry in SUBPROCESS_ALLOWANCE:
            with self.subTest(entry=entry):
                template = entry.startswith("template:")
                module, _, rest = entry.removeprefix("template:").partition(".")
                module = importlib.import_module(module)
                if template:
                    var, _, key = rest.partition("[")
                    value = vars(module)[var]
                    if key:
                        value = value[key.rstrip("]")]
                    self.assertEqual(helpers._GUARD.declared_name(value), entry.removeprefix("template:"))
                    continue
                cls, method = rest.split(".")
                case = getattr(module, cls)
                self.assertTrue(issubclass(case, unittest.TestCase))
                self.assertTrue(callable(getattr(case, method, None)), entry)

class EveryModuleGuardedTest(unittest.TestCase):
    def test_every_test_module_imports_helpers(self):
        """So a module run alone is guarded too: the guard installs when helpers is imported."""
        files = sorted(TESTS.glob("test_*.py"))
        self.assertIn(Path(__file__).resolve(), files)
        for path in files:
            with self.subTest(module=path.name):
                tree = ast.parse(path.read_text(), str(path))
                imported = {a.name for n in tree.body if isinstance(n, ast.Import) for a in n.names}
                imported |= {n.module for n in tree.body if isinstance(n, ast.ImportFrom)}
                self.assertIn("helpers", imported)


if __name__ == "__main__":
    unittest.main()
