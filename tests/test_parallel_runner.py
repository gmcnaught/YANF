"""T-032: the parallel runner, tests/parallel.py (PRD test-suite-speed, R7).

Every run here is of a scratch copy of the runner in a scratch dir holding at
most two small test modules, so at most two workers start and the real suite
never runs. A fault is injected by editing the scratch copy of the runner.
"""

import contextlib
import io
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import textwrap
import time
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

#: A test that records its worker's pid and the runner's pid in `pids`, then waits to be stopped.
WAITS = """
    import os
    import time
    import unittest
    from pathlib import Path

    class W(unittest.TestCase):
        def test_waits(self):
            here = Path(__file__).parent
            (here / "pids.tmp").write_text(f"{os.getpid()} {os.getppid()}")
            os.replace(here / "pids.tmp", here / "pids")
            time.sleep(60)
"""


def gone(pid):
    """Whether a process has exited (a zombie waiting for its reaper counts as exited)."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    try:
        with open(f"/proc/{pid}/stat") as f:
            return f.read().rsplit(")", 1)[1].split()[0] in ("Z", "X")
    except OSError:
        return True


def reap(p):
    """Kill a process if it still runs, and close its pipes."""
    if p.poll() is None:
        p.kill()
    p.communicate()


def wait_for(predicate, seconds=10.0):
    deadline = time.monotonic() + seconds
    while not predicate():
        if time.monotonic() > deadline:
            return False
        time.sleep(0.02)
    return True


class ScratchRunnerTest(unittest.TestCase):
    def scratch(self, modules, edits=()):
        """A scratch dir with a copy of the runner (with `edits` applied) and these test modules."""
        tests = [name for name in modules if Path(name).name.startswith("test")]
        self.assertLessEqual(len(tests), 2, "two test modules at most, so at most two workers")
        root = Path(tempfile.mkdtemp(prefix="yanf-test-parallel-"))
        self.addCleanup(shutil.rmtree, root, True)
        source = RUNNER.read_text()
        for old, new in edits:
            self.assertEqual(source.count(old), 1, f"the fault can't be injected: {old!r}")
            source = source.replace(old, new)
        (root / "parallel.py").write_text(source)
        for name, body in modules.items():
            (root / f"{name}.py").parent.mkdir(parents=True, exist_ok=True)
            (root / f"{name}.py").write_text(textwrap.dedent(body))
        return root

    def run_runner(self, modules, edits=()):
        root = self.root = self.scratch(modules, edits)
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


    def test_import_error(self):
        code, out, err = self.run_runner({"test_a": PASSING, "test_b": """
            import no_such_module_t032
        """})
        self.assertEqual(code, 1, out + err)
        self.assertIn("IMPORT ERROR: test_b.py\n" + "-" * 70 + "\nFailed to import test module: test_b\n", out)
        self.assertIn("ModuleNotFoundError: No module named 'no_such_module_t032'", out)
        self.assertNotIn("NOT DISCOVERED", out)
        self.assertNotIn("MISSING", out)
        self.assertRegex(out, r"Ran 3 tests in \d+\.\d{3}s\n\nFAILED \(import errors=1\)\n$")

    def test_import_error_in_a_subpackage(self):
        code, out, err = self.run_runner({"test_a": PASSING, "pkg/__init__": "", "pkg/test_c": """
            import no_such_module_t032
        """})
        self.assertEqual(code, 1, out + err)
        self.assertIn(f"IMPORT ERROR: {os.path.join('pkg', 'test_c.py')}\n", out)
        self.assertIn("Failed to import test module: pkg.test_c", out)
        self.assertNotIn("NOT DISCOVERED", out)
        self.assertRegex(out, r"Ran 3 tests in \d+\.\d{3}s\n\nFAILED \(import errors=1\)\n$")

    def test_spawned_workers_run_subpackages(self):
        code, out, err = self.run_runner(
            {"test_a": PASSING, "pkg/__init__": "", "pkg/test_c": PASSING_B.replace("class B", "class C")},
            edits=[('    return "fork" if "fork" in multiprocessing.get_all_start_methods() else "spawn"',
                    '    return "spawn"')])
        self.assertEqual(code, 0, out + err)
        self.assertRegex(out, r"^-{70}\nRan 3 tests in \d+\.\d{3}s\n\nOK\n$")

    def test_setupmodule_error(self):
        code, out, err = self.run_runner({"test_a": PASSING + """
    def setUpModule():
        raise RuntimeError("no module fixture")
""", "test_b": PASSING_B})
        self.assertEqual(code, 1, out + err)
        self.assertIn("ERROR: setUpModule (test_a)\n" + "-" * 70 + "\nTraceback", out)
        self.assertIn("RuntimeError: no module fixture", out)
        self.assertIn("MISSING: 2 discovered tests didn't run or didn't report a result\n" + "-" * 70
                      + "\ntest_a.A.test_one\ntest_a.A.test_two\n", out)
        self.assertRegex(out, r"Ran 1 tests in \d+\.\d{3}s\n\nFAILED \(errors=1, missing=2\)\n$")

    def test_unexpected_success(self):
        code, out, err = self.run_runner({"test_a": """
            import unittest

            class A(unittest.TestCase):
                @unittest.expectedFailure
                def test_should_fail(self):
                    pass
        """})
        self.assertEqual(code, 1, out + err)
        self.assertIn("UNEXPECTED SUCCESS: test_should_fail (test_a.A.test_should_fail)\n" + "-" * 70
                      + "\nThe test is marked expectedFailure, but it passed.\n", out)
        self.assertRegex(out, r"Ran 1 tests in \d+\.\d{3}s\n\nFAILED \(unexpected successes=1\)\n$")

    def test_worker_killed_by_a_signal(self):
        code, out, err = self.run_runner({"test_a": PASSING, "test_b": """
            import os
            import signal
            import unittest

            class B(unittest.TestCase):
                def test_killed(self):
                    os.kill(os.getpid(), signal.SIGKILL)
        """})
        self.assertEqual(code, 1, out + err)
        self.assertIn("CRASH: test_b\n" + "-" * 70
                      + f"\nworker for test_b died before finishing the module (signal {int(signal.SIGKILL)})\n", out)
        self.assertIn("\ntest_b.B.test_killed\n", out)
        self.assertRegex(out, r"FAILED \(missing=1, crashed=1\)\n$")

    def test_skip_in_a_class_or_module_fixture_counts_as_skipped_as_serially(self):
        modules = {"test_a": """
            import unittest

            class Skipped(unittest.TestCase):
                @classmethod
                def setUpClass(cls):
                    raise unittest.SkipTest("no tool")

                def test_needs_the_tool(self):
                    pass

            class Runs(unittest.TestCase):
                def test_runs(self):
                    pass
        """, "test_b": """
            import unittest

            def setUpModule():
                raise unittest.SkipTest("no service")

            class B(unittest.TestCase):
                def test_needs_the_service(self):
                    pass
        """}
        code, out, err = self.run_runner(modules)
        self.assertEqual(code, 0, out + err)
        self.assertRegex(out, r"^-{70}\nRan 1 tests in \d+\.\d{3}s\n\nOK \(skipped=2\)\n$")
        serial = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", str(self.root)],
                                cwd=self.root, capture_output=True, text=True, timeout=60)
        self.assertEqual(serial.returncode, 0, serial.stderr)
        self.assertRegex(serial.stderr, r"Ran 1 test in \d+\.\d{3}s\n\nOK \(skipped=2\)\n$")

    def start_waiting(self, argv_prefix=()):
        """Start the scratch runner on WAITS; return (process, worker pid, runner pid) once the test waits."""
        root = self.scratch({"test_w": WAITS})
        p = subprocess.Popen([*argv_prefix, sys.executable, str(root / "parallel.py")], cwd=root,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(reap, p)
        self.assertTrue(wait_for((root / "pids").exists), "the scratch test didn't start")
        worker, runner = map(int, (root / "pids").read_text().split())
        self.addCleanup(lambda: gone(worker) or os.kill(worker, signal.SIGKILL))
        return p, worker, runner

    def test_sigterm_kills_the_workers_and_fails(self):
        p, worker, runner = self.start_waiting()
        self.assertEqual(runner, p.pid)
        p.send_signal(signal.SIGTERM)
        out, err = p.communicate(timeout=10)
        self.assertEqual(p.returncode, 1, out + err)
        self.assertIn(f"STOPPED: signal {int(signal.SIGTERM)} (SIGTERM); the workers were killed", out)
        self.assertIn("\ntest_w.W.test_waits\n", out)
        self.assertRegex(out, r"FAILED \(missing=1, stopped=1\)\n$")
        self.assertTrue(gone(worker))

    def test_workers_exit_when_the_runner_is_killed(self):
        p, worker, runner = self.start_waiting()
        p.kill()
        p.wait(timeout=10)
        self.assertTrue(wait_for(lambda: gone(worker), 5), "the worker outlived the runner")

    def test_runner_stops_when_the_shell_that_started_it_is_killed(self):
        # As `yanf check` does on a timeout: it kills the shell that runs the [feedback] command.
        root = self.scratch({"test_w": WAITS})
        sh = subprocess.Popen(["sh", "-c", f'"{sys.executable}" parallel.py; true'], cwd=root,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(reap, sh)
        self.assertTrue(wait_for((root / "pids").exists), "the scratch test didn't start")
        worker, runner = map(int, (root / "pids").read_text().split())
        self.addCleanup(lambda: gone(runner) or os.kill(runner, signal.SIGKILL))
        self.addCleanup(lambda: gone(worker) or os.kill(worker, signal.SIGKILL))
        self.assertNotEqual(runner, sh.pid)
        sh.kill()
        out, err = sh.communicate(timeout=10)  # the pipes close when the runner and worker have exited
        self.assertIn(f"STOPPED: the process that started the runner (pid {sh.pid}) is gone; "
                      "the workers were killed", out)
        self.assertTrue(wait_for(lambda: gone(runner) and gone(worker), 5))


class DiscoveryTest(unittest.TestCase):
    def test_discovers_the_same_ids_as_unittest_discover(self):
        expected = [t.id() for t in parallel.leaves(unittest.TestLoader().discover(str(TESTS)))]
        found = parallel.jobs(parallel.discover(TESTS))
        ids = [i for job in found for i in job.ids]
        self.assertEqual(sorted(ids), sorted(expected))
        self.assertEqual(len(ids), len(set(ids)))
        self.assertIn("test_parallel_runner.DiscoveryTest.test_discovers_the_same_ids_as_unittest_discover", ids)
        for job in found:
            self.assertIsNone(job.import_error, job.module)
            self.assertEqual({i.split(".", 1)[0] for i in job.ids}, {job.module})
            self.assertEqual([t.id() for t in parallel.leaves(job.suite)], job.ids)

    def test_longest_first_from_the_last_timings_section(self):
        root = Path(tempfile.mkdtemp(prefix="yanf-test-parallel-"))
        self.addCleanup(shutil.rmtree, root, True)
        timings = root / "timings.txt"
        timings.write_text("# yanf-timings before\nF 9.0 1 test_c\nF 1.0 1 test_a\n"
                           "# yanf-timings after\n# F <seconds> <tests> <file>\nF 5.0 2 test_a\nF 2.5 1 test_b\n")
        seconds = parallel.module_seconds(timings)
        self.assertEqual(seconds, {"test_a": 5.0, "test_b": 2.5})
        found = [parallel.Job(name, None, [name]) for name in ("test_c", "test_b", "test_d", "test_a")]
        self.assertEqual([j.module for j in parallel.longest_first(found, seconds)],
                         ["test_a", "test_b", "test_c", "test_d"])
        self.assertEqual(parallel.module_seconds(root / "none.txt"), {})

    def test_takes_no_options(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(parallel.main(["--fast"]), 2)
        self.assertIn("takes no options and always runs every test", err.getvalue())


if __name__ == "__main__":
    unittest.main()
