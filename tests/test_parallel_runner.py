"""T-032: the parallel runner, tests/parallel.py (PRD test-suite-speed, R7).

Every run here is of a scratch copy of the runner in a scratch dir holding at
most two small test modules, so at most two workers start and the real suite
never runs. A fault is injected by editing the scratch copy of the runner.
"""

import contextlib
import io
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

import helpers  # noqa: F401  (installs the subprocess guard, PRD R9)
import parallel

TESTS = Path(__file__).resolve().parent
RUNNER = TESTS / "parallel.py"

PASSING = """
    import unittest

    class A(unittest.TestCase):
        def test_one(self):
            self.assertEqual(1, 1)

        def test_two(self):
            self.assertTrue(True)
"""

PASSING_B = """
    import unittest

    class B(unittest.TestCase):
        def test_three(self):
            self.assertIn(1, [1])
"""


class ScratchRunnerTest(unittest.TestCase):
    def scratch(self, modules, edits=()):
        """A scratch dir with a copy of the runner (with `edits` applied) and these test modules."""
        self.assertLessEqual(len(modules), 2, "two modules at most, so at most two workers")
        root = Path(tempfile.mkdtemp(prefix="yanf-test-parallel-"))
        self.addCleanup(shutil.rmtree, root, True)
        source = RUNNER.read_text()
        for old, new in edits:
            self.assertEqual(source.count(old), 1, f"the fault can't be injected: {old!r}")
            source = source.replace(old, new)
        (root / "parallel.py").write_text(source)
        for name, body in modules.items():
            (root / f"{name}.py").write_text(textwrap.dedent(body))
        return root

    def run_runner(self, modules, edits=()):
        root = self.scratch(modules, edits)
        p = subprocess.run([sys.executable, str(root / "parallel.py")], cwd=root, capture_output=True,
                           text=True, timeout=60)
        return p.returncode, p.stdout, p.stderr

    def test_all_pass(self):
        code, out, err = self.run_runner({"test_a": PASSING, "test_b": PASSING_B})
        self.assertEqual(code, 0, out + err)
        self.assertRegex(out, r"^-{70}\nRan 3 tests in \d+\.\d{3}s\n\nOK\n$")
        self.assertIn("3 tests in 2 modules, 2 workers", err)

    def test_failing_test(self):
        code, out, err = self.run_runner({"test_a": PASSING, "test_b": """
            import unittest

            class B(unittest.TestCase):
                def test_bad(self):
                    self.assertEqual(1, 2)

                def test_rows(self):
                    for n in (1, 2):
                        with self.subTest(n=n):
                            self.assertEqual(n, 1)
        """})
        self.assertEqual(code, 1, out + err)
        self.assertIn("FAIL: test_bad (test_b.B.test_bad)\n" + "-" * 70 + "\nTraceback (most recent call last):\n",
                      out)
        self.assertIn("self.assertEqual(1, 2)", out)
        self.assertIn("AssertionError: 1 != 2", out)
        self.assertIn("FAIL: test_rows (test_b.B.test_rows) (n=2)", out)
        self.assertIn("AssertionError: 2 != 1", out)
        self.assertRegex(out, r"Ran 4 tests in \d+\.\d{3}s\n\nFAILED \(failures=2\)\n$")

    def test_erroring_test(self):
        code, out, err = self.run_runner({"test_a": """
            import unittest

            class A(unittest.TestCase):
                def test_one(self):
                    pass

                def test_boom(self):
                    1 / 0
        """})
        self.assertEqual(code, 1, out + err)
        self.assertIn("ERROR: test_boom (test_a.A.test_boom)\n" + "-" * 70 + "\nTraceback", out)
        self.assertIn("ZeroDivisionError: division by zero", out)
        self.assertRegex(out, r"Ran 2 tests in \d+\.\d{3}s\n\nFAILED \(errors=1\)\n$")

    def test_fixture_error_is_reported(self):
        code, out, err = self.run_runner({"test_a": """
            import unittest

            class A(unittest.TestCase):
                @classmethod
                def setUpClass(cls):
                    raise RuntimeError("no fixture")

                def test_one(self):
                    pass
        """})
        self.assertEqual(code, 1, out + err)
        self.assertIn("ERROR: setUpClass (test_a.A)", out)
        self.assertIn("RuntimeError: no fixture", out)
        self.assertIn("MISSING: 1 discovered tests didn't run or didn't report a result\n" + "-" * 70
                      + "\ntest_a.A.test_one\n", out)

    def test_missing_result(self):
        code, out, err = self.run_runner(
            {"test_a": PASSING, "test_b": PASSING_B},
            edits=[('        self.send("stop", test.id())',
                    '        if not test.id().endswith("test_two"): self.send("stop", test.id())')])
        self.assertEqual(code, 1, out + err)
        self.assertIn("MISSING: 1 discovered tests didn't run or didn't report a result\n" + "-" * 70
                      + "\ntest_a.A.test_two\n", out)
        self.assertRegex(out, r"Ran 3 tests in \d+\.\d{3}s\n\nFAILED \(missing=1\)\n$")

    def test_test_that_did_not_run(self):
        code, out, err = self.run_runner(
            {"test_a": PASSING, "test_b": PASSING_B},
            edits=[("            suite.run(result)",
                    "            unittest.TestSuite([t for t in leaves(suite)"
                    " if not t.id().endswith('test_one')]).run(result)")])
        self.assertEqual(code, 1, out + err)
        self.assertIn("\ntest_a.A.test_one\n", out)
        self.assertRegex(out, r"Ran 2 tests in \d+\.\d{3}s\n\nFAILED \(missing=1\)\n$")

    def test_worker_crash(self):
        code, out, err = self.run_runner({"test_a": PASSING, "test_b": """
            import os
            import unittest

            class B(unittest.TestCase):
                def test_1(self):
                    pass

                def test_2(self):
                    os._exit(3)

                def test_3(self):
                    pass
        """})
        self.assertEqual(code, 1, out + err)
        self.assertIn("CRASH: test_b\n" + "-" * 70
                      + "\nworker for test_b died before finishing the module (exit code 3)\n", out)
        self.assertIn("MISSING: 2 discovered tests didn't run or didn't report a result\n" + "-" * 70
                      + "\ntest_b.B.test_2\ntest_b.B.test_3\n", out)
        self.assertNotIn("test_a.A", out)
        self.assertRegex(out, r"Ran 4 tests in \d+\.\d{3}s\n\nFAILED \(missing=2, crashed=1\)\n$")

    def test_subprocess_guard_still_fails_an_over_limit_test(self):
        code, out, err = self.run_runner({"test_g": f"""
            import subprocess
            import sys
            import unittest

            sys.path.insert(0, {str(TESTS)!r})
            import helpers  # installs the guard (PRD R9)

            class G(unittest.TestCase):
                def test_many(self):
                    for _ in range(101):
                        subprocess.run(["true"], check=True)
        """})
        self.assertEqual(code, 1, out + err)
        self.assertIn("FAIL: test_many (test_g.G.test_many)", out)
        self.assertIn("AssertionError: test_g.G.test_many started 101 subprocesses; limit 100 "
                      "(see SUBPROCESS_ALLOWANCE in tests/helpers.py)", out)
        self.assertRegex(out, r"Ran 1 tests in \d+\.\d{3}s\n\nFAILED \(failures=1\)\n$")


class DiscoveryTest(unittest.TestCase):
    def test_discovers_the_same_ids_as_unittest_discover(self):
        expected = [t.id() for t in parallel.leaves(unittest.TestLoader().discover(str(TESTS)))]
        found = parallel.jobs(parallel.discover(TESTS))
        ids = [i for _, _, job_ids in found for i in job_ids]
        self.assertEqual(sorted(ids), sorted(expected))
        self.assertEqual(len(ids), len(set(ids)))
        self.assertIn("test_parallel_runner.DiscoveryTest.test_discovers_the_same_ids_as_unittest_discover", ids)
        for module, suite, job_ids in found:
            self.assertEqual({i.split(".", 1)[0] for i in job_ids}, {module})
            self.assertEqual([t.id() for t in parallel.leaves(suite)], job_ids)

    def test_longest_first_from_the_last_timings_section(self):
        root = Path(tempfile.mkdtemp(prefix="yanf-test-parallel-"))
        self.addCleanup(shutil.rmtree, root, True)
        timings = root / "timings.txt"
        timings.write_text("# yanf-timings before\nF 9.0 1 test_c\nF 1.0 1 test_a\n"
                           "# yanf-timings after\n# F <seconds> <tests> <file>\nF 5.0 2 test_a\nF 2.5 1 test_b\n")
        seconds = parallel.module_seconds(timings)
        self.assertEqual(seconds, {"test_a": 5.0, "test_b": 2.5})
        found = [(name, None, [name]) for name in ("test_c", "test_b", "test_d", "test_a")]
        self.assertEqual([j[0] for j in parallel.longest_first(found, seconds)],
                         ["test_a", "test_b", "test_c", "test_d"])
        self.assertEqual(parallel.module_seconds(root / "none.txt"), {})

    def test_takes_no_options(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(parallel.main(["--fast"]), 2)
        self.assertIn("takes no options and always runs every test", err.getvalue())


if __name__ == "__main__":
    unittest.main()
