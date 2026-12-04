"""T-032: the parallel runner, tests/parallel.py (PRD test-suite-speed, R7).

Every run here is of a scratch copy of the runner in a scratch dir of small
test modules, capped at two workers, so the real suite never runs. A fault is
injected by editing the scratch copy. To stay fast, each class shares one
scratch tree and one runner run where it can: the failure modes all run
together, and each test checks that the output names its own failure. Which
outcomes fail the run is checked in-process, one kind at a time.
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
RULE = "-" * 70
#: Every scratch run uses at most two workers.
TWO_WORKERS = ("    workers = max(1, min(os.cpu_count() or 1, len(found)))",
               "    workers = max(1, min(2, len(found)))")
#: The stop tests check for a lost parent more often, so they finish sooner.
FAST_WATCH = ("WATCH_SECONDS = 0.2\n", "WATCH_SECONDS = 0.02\n")

PASSING = """
    import unittest

    class A(unittest.TestCase):
        def test_one(self):
            self.assertEqual(1, 1)

        def test_two(self):
            self.assertTrue(True)
"""

PASSING_C = """
    import unittest

    class C(unittest.TestCase):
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

#: One module per failure mode, all run together by FailureModesTest.
FAILURES = {
    "test_ok": PASSING,
    "test_fail": """
        import unittest

        class F(unittest.TestCase):
            def test_bad(self):
                self.assertEqual(1, 2)

            def test_rows(self):
                for n in (1, 2):
                    with self.subTest(n=n):
                        self.assertEqual(n, 1)
    """,
    "test_error": """
        import unittest

        class E(unittest.TestCase):
            def test_fine(self):
                pass

            def test_boom(self):
                1 / 0
    """,
    "test_cls": """
        import unittest

        class K(unittest.TestCase):
            @classmethod
            def setUpClass(cls):
                raise RuntimeError("no class fixture")

            def test_k(self):
                pass
    """,
    "test_mod": """
        import unittest

        def setUpModule():
            raise RuntimeError("no module fixture")

        class M(unittest.TestCase):
            def test_m(self):
                pass
    """,
    "test_unexpected": """
        import unittest

        class U(unittest.TestCase):
            @unittest.expectedFailure
            def test_should_fail(self):
                pass
    """,
    "test_import": "import no_such_module_t032\n",
    "pkg/__init__": "",
    "pkg/test_sub": "import no_such_module_t032\n",
    "test_crash": """
        import os
        import unittest

        class X(unittest.TestCase):
            def test_1(self):
                pass

            def test_2(self):
                os._exit(3)

            def test_3(self):
                pass
    """,
    "test_killed": """
        import os
        import signal
        import unittest

        class S(unittest.TestCase):
            def test_killed(self):
                os.kill(os.getpid(), signal.SIGKILL)
    """,
    "test_guard": f"""
        import subprocess
        import sys
        import unittest

        sys.path.insert(0, {str(TESTS)!r})
        import helpers  # installs the guard (PRD R9)

        class G(unittest.TestCase):
            def test_many(self):
                for _ in range(101):
                    subprocess.run(["true"], check=True)
    """,
}


def make_tree(owner, modules, edits=()):
    """A scratch dir with a copy of the runner (two workers at most, plus `edits`) and these modules.

    `owner` is a test or a test class; the dir is removed in its cleanup.
    """
    root = Path(tempfile.mkdtemp(prefix="yanf-test-parallel-"))
    add_cleanup = owner.addClassCleanup if isinstance(owner, type) else owner.addCleanup
    add_cleanup(shutil.rmtree, root, True)
    source = RUNNER.read_text()
    for old, new in (TWO_WORKERS, *edits):
        if source.count(old) != 1:
            raise AssertionError(f"the scratch runner can't be edited: {old!r}")
        source = source.replace(old, new)
    (root / "parallel.py").write_text(source)
    for name, body in modules.items():
        path = root / f"{name}.py"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(body))
    return root


def run_tree(root, *command):
    """Run the scratch runner (or `command`) in `root`; return (exit code, stdout, stderr)."""
    p = subprocess.run(list(command) or [sys.executable, str(root / "parallel.py")], cwd=root,
                       capture_output=True, text=True, timeout=60)
    return p.returncode, p.stdout, p.stderr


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
        time.sleep(0.01)
    return True


class FailureModesTest(unittest.TestCase):
    """Every failure mode in one run of the runner; each test finds its own in the output."""

    @classmethod
    def setUpClass(cls):
        cls.root = make_tree(cls, FAILURES)
        cls.code, cls.out, cls.err = run_tree(cls.root)

    def block(self, heading):
        """The output from `heading` up to the next ====== line."""
        self.assertIn(heading, self.out)
        return self.out.split(heading, 1)[1].split("=" * 70, 1)[0]

    def test_fails_counting_every_kind(self):
        self.assertEqual(self.code, 1, self.out + self.err)
        self.assertIn("16 tests in 11 modules, 2 workers", self.err)
        self.assertRegex(self.out, rf"\n{RULE}\nRan 13 tests in \d+\.\d{{3}}s\n\nFAILED \(failures=3, errors=3, "
                                   r"import errors=2, unexpected successes=1, missing=5, crashed=2\)\n$")
        self.assertNotIn("test_ok.A", self.out)

    def test_failing_test_and_subtest(self):
        text = self.block("FAIL: test_bad (test_fail.F.test_bad)\n")
        self.assertTrue(text.startswith(f"{RULE}\nTraceback (most recent call last):\n"), text)
        self.assertIn("self.assertEqual(1, 2)", text)
        self.assertIn("AssertionError: 1 != 2", text)
        self.assertIn("AssertionError: 2 != 1", self.block("FAIL: test_rows (test_fail.F.test_rows) (n=2)\n"))

    def test_erroring_test(self):
        text = self.block("ERROR: test_boom (test_error.E.test_boom)\n")
        self.assertTrue(text.startswith(f"{RULE}\nTraceback"), text)
        self.assertIn("ZeroDivisionError: division by zero", text)

    def test_setupclass_error(self):
        self.assertIn("RuntimeError: no class fixture", self.block("ERROR: setUpClass (test_cls.K)\n"))
        self.assertIn("\ntest_cls.K.test_k\n", self.block("FAIL: missing:"))

    def test_setupmodule_error(self):
        self.assertIn("RuntimeError: no module fixture", self.block("ERROR: setUpModule (test_mod)\n"))
        self.assertIn("\ntest_mod.M.test_m\n", self.block("FAIL: missing:"))

    def test_unexpected_success(self):
        self.assertEqual(self.block("UNEXPECTED SUCCESS: test_should_fail (test_unexpected.U.test_should_fail)\n"),
                         f"{RULE}\nThe test is marked expectedFailure, but it passed.\n\n")

    def test_import_error(self):
        text = self.block("IMPORT ERROR: test_import.py\n")
        self.assertTrue(text.startswith(f"{RULE}\nFailed to import test module: test_import\n"), text)
        self.assertIn("ModuleNotFoundError: No module named 'no_such_module_t032'", text)
        self.assertNotIn("not discovered", self.out)

    def test_import_error_in_a_subpackage(self):
        text = self.block(f"IMPORT ERROR: {os.path.join('pkg', 'test_sub.py')}\n")
        self.assertIn("Failed to import test module: pkg.test_sub", text)

    def test_worker_crash(self):
        self.assertIn("FAIL: crashed: worker for test_crash died before finishing the module (exit code 3)\n",
                      self.out)
        self.assertIn("\ntest_crash.X.test_2\ntest_crash.X.test_3\n", self.block("FAIL: missing:"))
        self.assertNotIn("test_crash.X.test_1", self.out)

    def test_worker_killed_by_a_signal(self):
        self.assertIn("FAIL: crashed: worker for test_killed died before finishing the module "
                      f"(signal {int(signal.SIGKILL)})\n", self.out)
        self.assertIn("\ntest_killed.S.test_killed\n", self.block("FAIL: missing:"))

    def test_missing_block_lists_exactly_the_tests_without_a_result(self):
        text = self.block("FAIL: missing: 5 discovered tests didn't run or didn't report a result\n")
        self.assertEqual(text.split("\n\n", 1)[0], f"{RULE}\ntest_cls.K.test_k\ntest_crash.X.test_2\n"
                         "test_crash.X.test_3\ntest_killed.S.test_killed\ntest_mod.M.test_m")

    def test_subprocess_guard_still_fails_an_over_limit_test(self):
        text = self.block("FAIL: test_many (test_guard.G.test_many)\n")
        self.assertIn("AssertionError: test_guard.G.test_many started 101 subprocesses; limit 100 "
                      "(see SUBPROCESS_ALLOWANCE in tests/helpers.py)", text)


class PassingRunTest(unittest.TestCase):
    """A passing tree with a subpackage and fixture skips: the runner passes it as a serial run does."""

    @classmethod
    def setUpClass(cls):
        cls.root = make_tree(cls, {
            "test_a": PASSING,
            "pkg/__init__": "",
            "pkg/test_c": PASSING_C,
            "test_skips": """
                import unittest

                class Skipped(unittest.TestCase):
                    @classmethod
                    def setUpClass(cls):
                        raise unittest.SkipTest("no tool")

                    def test_needs_the_tool(self):
                        pass
            """,
            "test_modskip": """
                import unittest

                def setUpModule():
                    raise unittest.SkipTest("no service")

                class B(unittest.TestCase):
                    def test_needs_the_service(self):
                        pass
            """,
        })

    def test_passes_and_counts_fixture_skips_as_serially(self):
        code, out, err = run_tree(self.root)
        self.assertEqual(code, 0, out + err)
        self.assertIn("5 tests in 4 modules, 2 workers", err)
        self.assertRegex(out, rf"^{RULE}\nRan 3 tests in \d+\.\d{{3}}s\n\nOK \(skipped=2\)\n$")
        code, out, err = run_tree(self.root, sys.executable, "-m", "unittest", "discover", "-s", str(self.root))
        self.assertEqual(code, 0, err)
        self.assertRegex(err, r"\nRan 3 tests in \d+\.\d{3}s\n\nOK \(skipped=2\)\n$")


class InjectedFaultTest(unittest.TestCase):
    def test_missing_results_fail_the_run(self):
        # One result dropped from a worker's report, and one test the worker never runs.
        root = make_tree(self, {"test_a": PASSING, "test_c": PASSING_C}, edits=[
            ('        self.send("stop", test.id())',
             '        if not test.id().endswith("test_two"): self.send("stop", test.id())'),
            ("            suite.run(result)",
             "            unittest.TestSuite([t for t in leaves(suite)"
             " if not t.id().endswith('test_three')]).run(result)"),
        ])
        code, out, err = run_tree(root)
        self.assertEqual(code, 1, out + err)
        self.assertIn("FAIL: missing: 2 discovered tests didn't run or didn't report a result\n"
                      f"{RULE}\ntest_a.A.test_two\ntest_c.C.test_three\n", out)
        self.assertRegex(out, r"Ran 2 tests in \d+\.\d{3}s\n\nFAILED \(missing=2\)\n$")


class SpawnTest(unittest.TestCase):
    def test_spawned_workers_load_modules_by_name(self):
        root = make_tree(self, {"test_a": PASSING, "pkg/__init__": "", "pkg/test_c": PASSING_C}, edits=[
            ('    return "fork" if "fork" in multiprocessing.get_all_start_methods() else "spawn"',
             '    return "spawn"')])
        code, out, err = run_tree(root)
        self.assertEqual(code, 0, out + err)
        self.assertRegex(out, rf"^{RULE}\nRan 3 tests in \d+\.\d{{3}}s\n\nOK\n$")


class StopTest(unittest.TestCase):
    """Whatever stops the runner stops its workers too, and the run fails."""

    def start(self, *prefix):
        """Start the scratch runner on WAITS; return (process, worker pid, runner pid) once the test waits."""
        root = make_tree(self, {"test_w": WAITS}, edits=[FAST_WATCH])
        p = subprocess.Popen([*prefix, sys.executable, str(root / "parallel.py")], cwd=root,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(reap, p)
        self.assertTrue(wait_for((root / "pids").exists), "the scratch test didn't start")
        worker, runner = map(int, (root / "pids").read_text().split())
        self.addCleanup(lambda: gone(runner) or os.kill(runner, signal.SIGKILL))
        self.addCleanup(lambda: gone(worker) or os.kill(worker, signal.SIGKILL))
        return p, worker, runner

    def test_sigterm_kills_the_workers_and_fails(self):
        p, worker, runner = self.start()
        self.assertEqual(runner, p.pid)
        p.send_signal(signal.SIGTERM)
        out, err = p.communicate(timeout=10)
        self.assertEqual(p.returncode, 1, out + err)
        self.assertIn(f"FAIL: stopped: signal {int(signal.SIGTERM)} (SIGTERM); the workers were killed\n", out)
        self.assertIn("\ntest_w.W.test_waits\n", out)
        self.assertRegex(out, r"FAILED \(missing=1, stopped=1\)\n$")
        self.assertTrue(gone(worker))

    def test_workers_exit_when_the_runner_is_killed(self):
        p, worker, runner = self.start()
        p.kill()
        p.wait(timeout=10)
        self.assertTrue(wait_for(lambda: gone(worker), 5), "the worker outlived the runner")

    def test_runner_stops_when_the_shell_that_started_it_is_killed(self):
        # As `yanf check` does on a timeout: it kills the shell that runs the [feedback] command.
        sh, worker, runner = self.start("sh", "-c", '"$0" "$@"; true')
        self.assertNotEqual(runner, sh.pid)
        sh.kill()
        out, err = sh.communicate(timeout=10)  # the pipes close when the runner and worker have exited
        self.assertIn(f"FAIL: stopped: the process that started the runner (pid {sh.pid}) is gone; "
                      "the workers were killed\n", out)
        self.assertTrue(wait_for(lambda: gone(runner) and gone(worker), 5))


class OutcomeTest(unittest.TestCase):
    """Which outcomes fail the run, one kind at a time, in-process."""

    def outcome(self, *events, ids=("test_a.A.test_one",)):
        o = parallel.Outcome([parallel.Job("test_a", None, list(ids))] if ids else [])
        for event in events:
            o.take(event)
        return o

    def text(self, outcome):
        out = io.StringIO()
        parallel.report(outcome, 0.0, out)
        return out.getvalue()

    def test_a_passing_test_passes(self):
        o = self.outcome(("start", "test_a.A.test_one"), ("stop", "test_a.A.test_one"))
        self.assertTrue(o.ok())
        self.assertEqual(self.text(o), f"{RULE}\nRan 1 tests in 0.000s\n\nOK\n")

    def test_each_problem_fails_the_run(self):
        ran = [("start", "test_a.A.test_one"), ("stop", "test_a.A.test_one")]
        for kind in ("FAIL", "ERROR", "IMPORT ERROR", "UNEXPECTED SUCCESS"):
            with self.subTest(kind=kind):
                o = self.outcome(*ran, (kind, "test_a.A.test_one", "desc", "text\n"))
                self.assertFalse(o.ok())
                self.assertRegex(self.text(o), r"\nFAILED \([^)]+\)\n$")
        with self.subTest(kind="missing"):
            self.assertFalse(self.outcome(("start", "test_a.A.test_one")).ok())
        with self.subTest(kind="not discovered"):
            o = self.outcome(*ran, ("start", "test_a.B.test_x"), ("stop", "test_a.B.test_x"))
            self.assertFalse(o.ok())
            self.assertIn("FAIL: not discovered: 1 test ids reported a result but weren't in discovery\n", self.text(o))
        with self.subTest(kind="crashed"):
            o = self.outcome(*ran)
            o.crashed.append(("test_a", "worker for test_a died before finishing the module (exit code 0)"))
            self.assertFalse(o.ok())
        with self.subTest(kind="stopped"):
            o = self.outcome(*ran)
            o.stopped_by = "signal 15 (SIGTERM)"
            self.assertFalse(o.ok())

    def test_no_tests_discovered_fails(self):
        o = parallel.run([], 2)
        self.assertFalse(o.ok())
        self.assertEqual(self.text(o), f"{'=' * 70}\nFAIL: no tests discovered; nothing ran\n\n"
                                       f"{RULE}\nRan 0 tests in 0.000s\n\nFAILED (no tests=1)\n")

    def test_skipped_by_a_fixture_counts_as_reported(self):
        o = self.outcome(("skip", "setUpClass (test_a.A)"), ("skipped by fixture", "test_a.A.test_one"))
        self.assertTrue(o.ok())
        self.assertEqual(o.missing(), [])

    def test_modules_with_the_same_name_keep_their_own_ids(self):
        o = parallel.Outcome([parallel.Job("test_a", None, ["test_a.A.test_one"]),
                              parallel.Job("test_a", None, ["test_a.B.test_two"])])
        o.take(("stop", "test_a.A.test_one"))
        self.assertEqual(o.missing(), ["test_a.B.test_two"])


class DiscoveryTest(unittest.TestCase):
    def test_discovers_the_same_ids_as_unittest_discover(self):
        expected = [t.id() for t in parallel.leaves(unittest.TestLoader().discover(str(TESTS)))]
        found = parallel.jobs(parallel.discover(TESTS))
        ids = [i for job in found for i in job.ids]
        self.assertEqual(sorted(ids), sorted(expected))
        self.assertEqual(len(ids), len(set(ids)))
        self.assertIn("test_parallel_runner.DiscoveryTest.test_discovers_the_same_ids_as_unittest_discover", ids)
        self.assertEqual(len({job.module for job in found}), len(found))
        for job in found:
            self.assertIsNone(job.import_error, job.module)
            self.assertEqual({i.split(".", 1)[0] for i in job.ids}, {job.module})
            self.assertEqual([t.id() for t in parallel.leaves(job.suite)], job.ids)

    def test_a_module_is_named_by_its_file_not_by_the_classes_it_imports(self):
        class Imported(unittest.TestCase):
            def test_x(self):
                pass

        Imported.__module__ = "test_elsewhere"
        module = type(sys)("test_here")
        module.Imported = Imported
        found = parallel.jobs(unittest.TestSuite([parallel.Loader().loadTestsFromModule(module)]))
        self.assertEqual([job.module for job in found], ["test_here"])
        self.assertEqual(found[0].ids, ["test_elsewhere.DiscoveryTest.test_a_module_is_named_by_its_file_not_by_the_"
                                        "classes_it_imports.<locals>.Imported.test_x"])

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
