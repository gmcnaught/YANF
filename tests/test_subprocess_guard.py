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
import unittest
from pathlib import Path
from unittest import mock

import helpers
from helpers import SUBPROCESS_ALLOWANCE, SUBPROCESS_LIMIT, subprocesses_started

TESTS = Path(__file__).resolve().parent
INNER = "yanf_guard_inner"  # not in sys.modules, so the inner runs skip module fixtures

#: The allowance ids when the guard landed (R9, amended by the owner to at most 20). The table
#: may only shrink: an id can leave it, but a new one needs a person's approval.
FROZEN_ALLOWANCE = frozenset({
    "test_hooks_gitconfig.FailClosedConfigTest.test_push_check_error_denies_config_commands",
    "test_hooks_push.FailClosedTest.test_hook_runs_no_git",
    "test_hooks_push.NoBaseBranchTest.test_hook_runs_no_git",
    "test_hooks_gitconfig.FailClosedConfigTest.test_hook_runs_no_subprocess",
    "test_hooks_push.AllowListTest.test_denied_pushes_show_the_allowed_form",
    "test_hooks_gitconfig.ConfigBashTest.test_denied_with_the_rule_and_the_allowed_form",
    "test_hooks_gitconfig.ConfigBashTest.test_allowed",
    "test_hooks_push.AllowListTest.test_allowed",
    "test_hooks_push.NoBaseBranchTest.test_allowed_push_needs_the_base_branch_set",
    "test_hooks_push.AllowListTest.test_fallback_denies_and_says_how_to_get_around_it",
    "test_hooks_evidence.EvidenceHookTest.test_shell_writes_denied",
    "test_forge_restack.RestackMergeOptionsTest.test_merge_options_dont_change_the_merges",
    "test_forge_restack.RestackChainTest.test_restacks_the_chain",
    "test_forge_restack.RestackChainTest.test_already_retargeted_makes_no_retarget_call",
    "test_forge_drivers.StatusTest.test_ci",
    "test_forge_open.NativeGitHubTest.test_an_ancestor_without_a_verified_commit_proceeds_only_when_on_origin",
    "test_forge_open.NativeGitHubTest.test_a_host_failure_reading_an_ancestors_origin_keeps_its_code",
})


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
        spec = importlib.util.spec_from_file_location("yanf_helpers_again", TESTS / "helpers.py")
        again = importlib.util.module_from_spec(spec)
        path = list(sys.path)
        try:
            spec.loader.exec_module(again)
        finally:
            sys.path[:] = path
        self.assertIs(again._GUARD, helpers._GUARD)
        self.assertIs(again.SUBPROCESS_ALLOWANCE, helpers.SUBPROCESS_ALLOWANCE)
        self.assertIs(unittest.TestCase.run, run)
        self.assertIs(subprocess.Popen.__init__, init)


class AllowanceTableTest(unittest.TestCase):
    def test_table_is_frozen_it_may_only_shrink(self):
        added = sorted(set(SUBPROCESS_ALLOWANCE) - FROZEN_ALLOWANCE)
        self.assertEqual(added, [], "SUBPROCESS_ALLOWANCE is frozen (PRD R9): a new entry needs a person's "
                                    "approval; make the test start fewer subprocesses instead")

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

    def test_every_entry_names_a_test_that_exists(self):
        for test_id in SUBPROCESS_ALLOWANCE:
            with self.subTest(test=test_id):
                module, cls, method = test_id.split(".")
                case = getattr(importlib.import_module(module), cls)
                self.assertTrue(issubclass(case, unittest.TestCase))
                self.assertTrue(callable(getattr(case, method, None)), test_id)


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
