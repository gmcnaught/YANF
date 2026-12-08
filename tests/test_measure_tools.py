"""Unit tests of the measurement tools' pure parts (tests/timings.py, tests/coverage_diff.py).

These never run the real suite or sys.monitoring: only small inputs and temp files.
"""

import contextlib
import fnmatch
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import coverage_diff
import helpers  # noqa: F401  (installs the subprocess guard when run alone)
import timings


class TimingsAggregationTest(unittest.TestCase):
    TIMES = {
        "test_a.ATest.test_one": 1.5,
        "test_a.ATest.test_two": 0.5,
        "test_a.OtherTest.test_three": 1.0,
        "test_b.BTest.test_one": 2.0,
        "pkg.test_c.CTest.test_one": 0.25,
    }

    def test_file_of_strips_class_and_method(self):
        self.assertEqual(timings.file_of("test_a.ATest.test_one"), "test_a")
        self.assertEqual(timings.file_of("pkg.test_c.CTest.test_one"), "pkg.test_c")
        self.assertEqual(timings.file_of("odd"), "odd")

    def test_per_file_sums_seconds_and_counts_tests(self):
        files = timings.per_file(self.TIMES)
        self.assertEqual(files, {
            "test_a": (3.0, 3),
            "test_b": (2.0, 1),
            "pkg.test_c": (0.25, 1),
        })

    def test_top_orders_by_seconds_and_keeps_n(self):
        times = {f"t{i:02d}": float(i) for i in range(15)}
        top = timings.top(times, 10)
        self.assertEqual(len(top), 10)
        self.assertEqual(top[0], ("t14", 14.0))
        self.assertEqual(top[-1], ("t05", 5.0))

    def test_top_breaks_ties_by_name(self):
        self.assertEqual(timings.top({"b": 1.0, "a": 1.0, "c": 2.0}, 2),
                         [("c", 2.0), ("a", 1.0)])

    def test_top_of_file_totals(self):
        files = timings.per_file(self.TIMES)
        self.assertEqual(timings.top({f: s for f, (s, _) in files.items()}, 2),
                         [("test_a", 3.0), ("test_b", 2.0)])

    def test_saved_table_has_every_test_and_file(self):
        env = {"sha": "abc", "python": "3.13.1", "git": "2.43.0"}
        text = timings.format_saved(self.TIMES, wall=5.5, budget=120, env=env)
        lines = text.splitlines()
        self.assertTrue(lines[0].startswith("# yanf-timings "))
        self.assertIn("sha=abc", lines[0])
        self.assertIn("python=3.13.1", lines[0])
        self.assertIn("wall=5.500", lines[0])
        self.assertIn("tests=5", lines[0])
        self.assertIn("budget_seconds=120", lines[0])
        self.assertIn("F 3.000 3 test_a", lines)
        self.assertIn("F 0.250 1 pkg.test_c", lines)
        self.assertIn("T 1.500 test_a.ATest.test_one", lines)
        self.assertEqual(sum(1 for line in lines if line.startswith("T ")), 5)
        self.assertEqual(sum(1 for line in lines if line.startswith("F ")), 3)

    def test_report_names_wall_budget_count_and_both_lists(self):
        text = timings.format_report(self.TIMES, wall=5.5, budget=120, tests_run=5)
        self.assertIn("wall time: 5.5s", text)
        self.assertIn("budget_seconds = 120", text)
        self.assertIn("tests: 5", text)
        self.assertIn("top 10 files", text)
        self.assertIn("top 10 tests", text)
        self.assertIn("test_b.BTest.test_one", text)

    def test_report_without_budget(self):
        text = timings.format_report({}, wall=0.1, budget=None, tests_run=0)
        self.assertIn("budget_seconds = (not set)", text)


class TimingsBudgetTest(unittest.TestCase):
    def write(self, text):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        path = Path(d.name) / "yanf.toml"
        path.write_text(text)
        return path

    def test_reads_feedback_budget(self):
        path = self.write('[feedback]\nbudget_seconds = 120\ntest = "x"\n')
        self.assertEqual(timings.read_budget(path), 120)

    def test_float_budget_is_read(self):
        self.assertEqual(timings.read_budget(self.write("[feedback]\nbudget_seconds = 90.5\n")), 90.5)

    def assertConfigError(self, path, *words):
        with self.assertRaises(timings.ConfigError) as raised:
            timings.read_budget(path)
        message = str(raised.exception)
        self.assertNotIn("\n", message)
        self.assertIn(str(path), message)
        for word in words:
            self.assertIn(word, message)

    def test_missing_file_is_an_error(self):
        path = Path(self.write("")).parent / "no-such-yanf.toml"
        self.assertConfigError(path, "no such file")

    def test_unreadable_file_is_an_error(self):
        directory = Path(self.write("")).parent / "yanf.toml.d"
        directory.mkdir()
        self.assertConfigError(directory, "can't read")

    def test_malformed_toml_is_an_error(self):
        self.assertConfigError(self.write("[feedback\nbudget_seconds = 120\n"), "malformed TOML")

    def test_non_utf8_file_is_malformed(self):
        path = self.write("")
        path.write_bytes(b"[feedback]\nbudget_seconds = 120 # \xff\n")
        self.assertConfigError(path, "malformed TOML")

    def test_missing_feedback_table_is_an_error(self):
        self.assertConfigError(self.write("[pm]\nx = 1\n"), "[feedback]")

    def test_feedback_that_is_not_a_table_is_an_error(self):
        self.assertConfigError(self.write("feedback = 3\n"), "[feedback]")

    def test_missing_budget_is_an_error(self):
        self.assertConfigError(self.write('[feedback]\ntest = "x"\n'), "budget_seconds", "not set")

    def test_non_numeric_budget_is_an_error(self):
        for value in ('"120"', "true", "[120]"):
            with self.subTest(value=value):
                self.assertConfigError(self.write(f"[feedback]\nbudget_seconds = {value}\n"),
                                       "budget_seconds", "not a number")

    def test_budget_of_zero_or_less_is_an_error(self):
        for value in ("0", "0.0", "-5", "nan"):
            with self.subTest(value=value):
                self.assertConfigError(self.write(f"[feedback]\nbudget_seconds = {value}\n"),
                                       "budget_seconds", "greater than 0")


class TimingsThresholdTest(unittest.TestCase):
    """The 50% line (R10): exactly half the budget passes, just over fails."""

    def test_exactly_half_the_budget_passes(self):
        self.assertFalse(timings.over_budget(60.0, 120))

    def test_just_over_half_the_budget_fails(self):
        self.assertTrue(timings.over_budget(60.001, 120))

    def test_under_half_passes(self):
        self.assertFalse(timings.over_budget(12.0, 120))

    def test_no_budget_never_fails(self):
        self.assertFalse(timings.over_budget(10_000.0, None))

    def test_share_is_half(self):
        self.assertEqual(timings.BUDGET_SHARE, 0.5)

    def test_exit_code_counts_the_budget(self):
        class Sample(unittest.TestCase):
            def test_pass(self):
                pass

        result, _ = timings.run(unittest.TestLoader().loadTestsFromTestCase(Sample))
        self.assertEqual(timings.exit_code(result, wall=60.0, budget=120), 0)
        self.assertEqual(timings.exit_code(result, wall=60.5, budget=120), 1)
        self.assertEqual(timings.exit_code(result, wall=60.5, budget=None), 0)

    def test_failing_test_exits_one_under_budget(self):
        class Sample(unittest.TestCase):
            def test_fail(self):
                self.fail("scratch")

        result, _ = timings.run(unittest.TestLoader().loadTestsFromTestCase(Sample))
        self.assertEqual(timings.exit_code(result, wall=1.0, budget=120), 1)

    def test_over_budget_message_names_the_slowest_files(self):
        text = timings.format_over_budget(TimingsAggregationTest.TIMES, wall=70.0, budget=120)
        self.assertIn("OVER BUDGET", text)
        self.assertIn("70.0s", text)
        self.assertIn("budget_seconds = 120", text)
        self.assertIn("60s", text)
        lines = text.splitlines()
        files = [line.split()[-1] for line in lines[lines.index("slowest files:") + 1:]]
        self.assertEqual(files, ["test_a", "test_b", "pkg.test_c"])


class TimingsMainTest(unittest.TestCase):
    """main() on a tiny stand-in suite, with the budget read from a scratch yanf.toml."""

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = Path(d.name).resolve()

    def config(self, budget):
        path = self.dir / "yanf.toml"
        path.write_text(f'[feedback]\nbudget_seconds = {budget}\ntest = "x"\n')
        return path

    def run_main(self, argv, wall=1.0):
        class Sample(unittest.TestCase):
            def test_pass(self):
                pass

        suite = unittest.TestLoader().loadTestsFromTestCase(Sample)
        clock = iter([100.0, 100.0 + wall])
        out = io.StringIO()
        with mock.patch.object(timings, "prepare"), \
                mock.patch.object(timings, "load_suite", return_value=suite), \
                contextlib.redirect_stdout(out):
            code = timings.main(argv, clock=lambda: next(clock))
        return code, out.getvalue()

    def test_budget_comes_from_config(self):
        code, out = self.run_main(["--config", str(self.config(7))], wall=1.0)
        self.assertEqual(code, 0)
        self.assertIn("budget_seconds = 7", out)
        self.assertNotIn("OVER BUDGET", out)

    def test_config_below_twice_the_wall_time_exits_one(self):
        code, out = self.run_main(["--config", str(self.config(9))], wall=5.0)
        self.assertEqual(code, 1)
        self.assertIn("OVER BUDGET", out)
        self.assertIn("slowest files:", out)

    def test_exactly_twice_the_wall_time_exits_zero(self):
        code, out = self.run_main(["--config", str(self.config(10))], wall=5.0)
        self.assertEqual(code, 0)
        self.assertNotIn("OVER BUDGET", out)

    def test_default_config_is_the_repo_yanf_toml(self):
        self.assertEqual(timings.TOML, Path(timings.__file__).resolve().parent.parent / "yanf.toml")
        code, out = self.run_main([], wall=1.0)
        self.assertEqual(code, 0)
        self.assertIn(f"budget_seconds = {timings.read_budget()}", out)

    def test_bad_config_exits_two_before_running_tests(self):
        cases = {
            "missing": self.dir / "missing.toml",
            "malformed": "[feedback\n",
            "no budget": '[feedback]\ntest = "x"\n',
            "not a number": '[feedback]\nbudget_seconds = "fast"\n',
            "zero": "[feedback]\nbudget_seconds = 0\n",
            "negative": "[feedback]\nbudget_seconds = -1\n",
        }
        for name, content in cases.items():
            with self.subTest(case=name):
                if isinstance(content, Path):
                    path = content
                else:
                    path = self.dir / "bad.toml"
                    path.write_text(content)
                out, err = io.StringIO(), io.StringIO()
                with mock.patch.object(timings, "prepare") as prepare, \
                        mock.patch.object(timings, "load_suite") as load_suite, \
                        contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = timings.main(["--config", str(path)])
                self.assertEqual(code, 2)
                self.assertEqual(out.getvalue(), "")
                self.assertEqual(len(err.getvalue().splitlines()), 1)
                self.assertIn(str(path), err.getvalue())
                load_suite.assert_not_called()
                prepare.assert_not_called()

    def test_append_needs_save(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as raised:
            timings.main(["--append"])
        self.assertEqual(raised.exception.code, 2)
        self.assertIn("--save", err.getvalue())


class TimingsSaveTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path = Path(d.name) / "sub" / "timings.txt"

    def test_save_replaces(self):
        timings.save_table(self.path, "old\n")
        timings.save_table(self.path, "new\n")
        self.assertEqual(self.path.read_text(), "new\n")

    def test_append_keeps_what_is_there_unchanged(self):
        before = "# yanf-timings sha=a\nT 1.000 x\n"
        timings.save_table(self.path, before)
        timings.save_table(self.path, "# yanf-timings sha=b\nT 0.500 x\n", append=True)
        text = self.path.read_text()
        self.assertTrue(text.startswith(before))
        self.assertEqual(text, before + "\n# yanf-timings sha=b\nT 0.500 x\n")

    def test_append_to_missing_file_writes_it(self):
        timings.save_table(self.path, "T 1.000 x\n", append=True)
        self.assertEqual(self.path.read_text(), "T 1.000 x\n")


class TimingsResultTest(unittest.TestCase):
    """The timed result class on a tiny in-memory suite (not the real one)."""

    def test_records_every_test_including_failures(self):
        class Sample(unittest.TestCase):
            def test_pass(self):
                pass

            def test_fail(self):
                self.fail("scratch")

        suite = unittest.TestLoader().loadTestsFromTestCase(Sample)
        result, times = timings.run(suite)
        self.assertEqual(len(times), 2)
        self.assertTrue(all(t >= 0 for t in times.values()))
        self.assertEqual(timings.exit_code(result), 1)

    def test_exit_code_zero_when_all_pass(self):
        class Sample(unittest.TestCase):
            def test_pass(self):
                pass

        result, _ = timings.run(unittest.TestLoader().loadTestsFromTestCase(Sample))
        self.assertEqual(timings.exit_code(result), 0)


class CoverageItemTest(unittest.TestCase):
    LINE = ("L", "plugins/yanf/lib/yanf/hooks.py", 42)
    BRANCH = ("B", "plugins/yanf/lib/yanf/hooks.py", "Rule.<locals>.check", 10, 24, 60)

    def test_line_item_round_trips(self):
        text = coverage_diff.format_item(self.LINE)
        self.assertEqual(text, "L plugins/yanf/lib/yanf/hooks.py 42")
        self.assertEqual(coverage_diff.parse_item(text), self.LINE)

    def test_branch_item_round_trips(self):
        text = coverage_diff.format_item(self.BRANCH)
        self.assertEqual(text, "B plugins/yanf/lib/yanf/hooks.py Rule.<locals>.check 10 24 60")
        self.assertEqual(coverage_diff.parse_item(text), self.BRANCH)

    def test_bad_item_is_refused(self):
        for bad in ("X a 1", "L a", "B a q 1 2", "L a b"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                coverage_diff.parse_item(bad)

    def test_header_round_trips(self):
        env = {"sha": "abc123", "python": "3.13.18", "git": "2.43.0"}
        line = coverage_diff.format_header(env)
        self.assertTrue(line.startswith("# yanf-coverage "))
        self.assertEqual(coverage_diff.parse_header(line), env)

    def test_file_is_sorted_and_reads_back(self):
        items = {self.BRANCH, self.LINE, ("L", "plugins/yanf/lib/yanf/a.py", 9),
                 ("L", "plugins/yanf/lib/yanf/a.py", 10)}
        env = {"sha": "s", "python": "3.13.0", "git": "2.43.0"}
        text = coverage_diff.format_file(env, items)
        lines = text.splitlines()
        self.assertEqual(lines[1:], [
            "B plugins/yanf/lib/yanf/hooks.py Rule.<locals>.check 10 24 60",
            "L plugins/yanf/lib/yanf/a.py 9",
            "L plugins/yanf/lib/yanf/a.py 10",
            "L plugins/yanf/lib/yanf/hooks.py 42",
        ])
        self.assertEqual(coverage_diff.parse_file(text), (env, items))

    def test_relative_path_only_under_lib(self):
        root = Path("/repo")
        lib = root / "plugins" / "yanf" / "lib"
        self.assertEqual(coverage_diff.relative("/repo/plugins/yanf/lib/yanf/x.py", lib, root),
                         "plugins/yanf/lib/yanf/x.py")
        self.assertIsNone(coverage_diff.relative("/repo/tests/helpers.py", lib, root))
        self.assertIsNone(coverage_diff.relative("/repo/plugins/yanf/library.py", lib, root))
        self.assertIsNone(coverage_diff.relative("<frozen os>", lib, root))


class CoverageCompareTest(unittest.TestCase):
    ENV = {"sha": "s", "python": "3.13.18", "git": "2.43.0"}
    ITEMS = {("L", "p/a.py", 1), ("L", "p/a.py", 2), ("B", "p/a.py", "f", 1, 4, 8)}

    def test_diff_reports_lost_and_gained(self):
        after = (self.ITEMS - {("L", "p/a.py", 2)}) | {("L", "p/b.py", 7)}
        lost, gained = coverage_diff.diff(self.ITEMS, after)
        self.assertEqual(lost, [("L", "p/a.py", 2)])
        self.assertEqual(gained, [("L", "p/b.py", 7)])

    def files(self, before_env, before, after_env, after):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        b, a = Path(d.name) / "before.txt", Path(d.name) / "after.txt"
        b.write_text(coverage_diff.format_file(before_env, before))
        a.write_text(coverage_diff.format_file(after_env, after))
        return str(b), str(a)

    def run_main(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = coverage_diff.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_identical_files_exit_zero(self):
        code, out, err = self.run_main(["compare", *self.files(self.ENV, self.ITEMS, self.ENV, self.ITEMS)])
        self.assertEqual(code, 0)
        self.assertIn("lost: 0", out)
        self.assertIn("gained: 0", out)
        self.assertIn("before: 3", out)
        self.assertEqual(err, "")

    def test_gained_items_still_pass(self):
        after = self.ITEMS | {("L", "p/c.py", 3)}
        code, out, _ = self.run_main(["compare", *self.files(self.ENV, self.ITEMS, self.ENV, after)])
        self.assertEqual(code, 0)
        self.assertIn("gained: 1", out)
        self.assertIn("after: 4", out)

    def test_one_lost_item_fails_and_is_listed(self):
        after = self.ITEMS - {("B", "p/a.py", "f", 1, 4, 8)}
        code, out, _ = self.run_main(["compare", *self.files(self.ENV, self.ITEMS, self.ENV, after)])
        self.assertEqual(code, 1)
        self.assertIn("lost: 1", out)
        self.assertIn("- B p/a.py f 1 4 8", out)

    def test_python_minor_mismatch_warns_but_does_not_fail(self):
        other = dict(self.ENV, python="3.12.4")
        code, _, err = self.run_main(["compare", *self.files(self.ENV, self.ITEMS, other, self.ITEMS)])
        self.assertEqual(code, 0)
        self.assertIn("warning", err)
        self.assertIn("3.13", err)
        self.assertIn("3.12", err)

    def test_python_patch_difference_is_silent(self):
        other = dict(self.ENV, python="3.13.2")
        code, _, err = self.run_main(["compare", *self.files(self.ENV, self.ITEMS, other, self.ITEMS)])
        self.assertEqual((code, err), (0, ""))

    def test_capture_needs_python_312(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = coverage_diff.main(["capture", "unused.txt"], version=(3, 11, 9))
        self.assertEqual(code, 2)
        self.assertIn("3.12", err.getvalue())


class NotCollectedTest(unittest.TestCase):
    def test_tool_files_are_not_test_modules(self):
        for name in ("timings.py", "coverage_diff.py"):
            with self.subTest(name=name):
                self.assertTrue((Path(__file__).parent / name).is_file())
                self.assertFalse(fnmatch.fnmatch(name, "test*.py"))


if __name__ == "__main__":
    unittest.main()
