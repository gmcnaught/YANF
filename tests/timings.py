"""Time every test in the suite and report where the seconds go (PRD test-suite-speed, R10).

    python3 tests/timings.py [--config PATH] [--save PATH [--append]]

Runs the same discovery as ``python3 -m unittest discover -s tests`` in this
process, with a result class that times each test from startTest to stopTest
(so setUp and tearDown count). Prints the wall time, ``[feedback]
budget_seconds`` from yanf.toml (``--config PATH`` reads another one; the
default is the repo's), the test count, and the top 10 files and top 10 tests
by seconds. ``--save PATH`` writes every test's seconds and the per-file
totals; with ``--append`` it adds them as a new section after what PATH holds.

Exits 1 when any test fails or errors, or when the wall time is over 50% of
``budget_seconds`` (exactly 50% passes; it then names the slowest files).
Exits 0 otherwise. Exits 2, before running any test, when the yanf.toml is
missing, unreadable or malformed, or its budget is missing, not a number, or
not greater than 0.

Not collected by unittest discovery: the file name doesn't start with "test".
Standard library only.
"""

import argparse
import io
import math
import os
import platform
import subprocess
import sys
import time
import tomllib
import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parent
REPO = TESTS.parent
TOML = REPO / "yanf.toml"
TOP = 10
#: The suite may use at most this share of ``[feedback] budget_seconds`` (PRD R1, R10).
BUDGET_SHARE = 0.5


def file_of(test_id):
    """The module part of a test id: 'test_a.ATest.test_x' -> 'test_a'."""
    parts = test_id.rsplit(".", 2)
    return parts[0] if len(parts) == 3 else test_id


def per_file(times):
    """{test id: seconds} -> {file: (seconds, tests)}."""
    files = {}
    for test_id, seconds in times.items():
        total, count = files.get(file_of(test_id), (0.0, 0))
        files[file_of(test_id)] = (total + seconds, count + 1)
    return files


def top(seconds_by_name, n=TOP):
    """The n largest (name, seconds) pairs, slowest first, ties by name."""
    return sorted(seconds_by_name.items(), key=lambda kv: (-kv[1], kv[0]))[:n]


class ConfigError(Exception):
    """The yanf.toml can't give a usable budget; main() prints it on one line and exits 2."""


def read_budget(path=TOML):
    """``[feedback] budget_seconds`` from a yanf.toml: a finite number greater than 0.

    Raises ConfigError, naming the path, when the file is missing or unreadable, isn't
    valid TOML, or has no ``[feedback]`` table or no usable ``budget_seconds``.
    """
    try:
        with open(path, "rb") as f:
            data = tomllib.load(f)
    except FileNotFoundError:
        raise ConfigError(f"{path}: no such file") from None
    except OSError as e:
        raise ConfigError(f"{path}: can't read: {e.strerror or e}") from None
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as e:
        reason = " ".join(str(e).split())
        raise ConfigError(f"{path}: malformed TOML: {reason}") from None
    feedback = data.get("feedback")
    if not isinstance(feedback, dict):
        raise ConfigError(f"{path}: no [feedback] table")
    if "budget_seconds" not in feedback:
        raise ConfigError(f"{path}: [feedback] budget_seconds is not set")
    budget = feedback["budget_seconds"]
    if isinstance(budget, bool) or not isinstance(budget, (int, float)):
        raise ConfigError(f"{path}: [feedback] budget_seconds is not a number: {budget!r}")
    if not 0 < budget < math.inf:
        raise ConfigError(f"{path}: [feedback] budget_seconds must be a finite number greater than 0, "
                          f"not {budget!r}")
    return budget


def over_budget(wall, budget, share=BUDGET_SHARE):
    """True when the wall time is over ``share`` of the budget; never when no budget is set."""
    return budget is not None and wall > budget * share


def format_over_budget(times, wall, budget, share=BUDGET_SHARE):
    """Why the run exits 1 for time, naming the slowest files."""
    files = {name: seconds for name, (seconds, _) in per_file(times).items()}
    lines = [f"OVER BUDGET: wall time {wall:.1f}s is over {share:.0%} of budget_seconds = "
             f"{budget} ({budget * share:g}s)", "slowest files:"]
    lines += [f"  {seconds:7.2f}s  {name}" for name, seconds in top(files)]
    return "\n".join(lines) + "\n"


def environment(repo=REPO):
    """The git sha, Python version and git version, for file headers."""
    def git(*args):
        try:
            out = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=True)
        except (OSError, subprocess.CalledProcessError):
            return "unknown"
        return out.stdout.strip()

    version = git("--version").split()
    return {
        "sha": git("rev-parse", "HEAD"),
        "python": platform.python_version(),
        "git": version[2] if len(version) >= 3 else "unknown",
    }


class TimedResult(unittest.TextTestResult):
    """Records perf_counter seconds per test id in ``self.times``."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.times = {}
        self._started = {}

    def startTest(self, test):
        self._started[test.id()] = time.perf_counter()
        super().startTest(test)

    def stopTest(self, test):
        super().stopTest(test)
        started = self._started.pop(test.id(), None)
        if started is not None:
            self.times[test.id()] = time.perf_counter() - started


def load_suite(tests=TESTS):
    """The suite ``unittest discover -s tests`` would build."""
    return unittest.TestLoader().discover(start_dir=str(tests), top_level_dir=str(tests))


def run(suite, result_class=TimedResult):
    """Run a suite quietly; return (result, {test id: seconds})."""
    runner = unittest.TextTestRunner(stream=io.StringIO(), verbosity=0, resultclass=result_class)
    result = runner.run(suite)
    return result, result.times


def exit_code(result, wall=None, budget=None):
    """1 when a test failed or errored, or the wall time is over budget; else 0."""
    if result.failures or result.errors or result.unexpectedSuccesses:
        return 1
    return 1 if wall is not None and over_budget(wall, budget) else 0


def prepare(repo=REPO, tests=TESTS):
    """Run from the repo root with tests/ importable, as discover -s tests does."""
    os.chdir(repo)
    if str(tests) not in sys.path:
        sys.path.insert(0, str(tests))


def format_report(times, wall, budget, tests_run):
    files = {name: seconds for name, (seconds, _) in per_file(times).items()}
    counts = {name: count for name, (_, count) in per_file(times).items()}
    lines = [
        f"wall time: {wall:.1f}s",
        f"budget_seconds = {budget if budget is not None else '(not set)'}",
        f"tests: {tests_run}",
        "",
        f"top {TOP} files by seconds:",
    ]
    lines += [f"  {seconds:7.2f}s {counts[name]:4d} tests  {name}" for name, seconds in top(files)]
    lines += ["", f"top {TOP} tests by seconds:"]
    lines += [f"  {seconds:7.2f}s  {name}" for name, seconds in top(times)]
    return "\n".join(lines) + "\n"


def format_saved(times, wall, budget, env):
    """The full table: a header, per-file totals (F) and per-test seconds (T)."""
    lines = [
        f"# yanf-timings sha={env['sha']} python={env['python']} git={env['git']} "
        f"wall={wall:.3f} tests={len(times)} budget_seconds={budget}",
        "# F <seconds> <tests> <file>",
    ]
    files = per_file(times)
    lines += [f"F {seconds:.3f} {files[name][1]} {name}"
              for name, seconds in top({n: s for n, (s, _) in files.items()}, len(files))]
    lines.append("# T <seconds> <test id>")
    lines += [f"T {seconds:.3f} {name}" for name, seconds in top(times, len(times))]
    return "\n".join(lines) + "\n"


def save_table(path, text, append=False):
    """Write a saved table to path; with append, keep what is there and add it after a blank line."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if append and path.exists() and path.read_text():
        old = path.read_text()
        text = old + ("" if old.endswith("\n") else "\n") + "\n" + text
    path.write_text(text)


def format_problems(result):
    lines = []
    for kind, entries in (("FAIL", result.failures), ("ERROR", result.errors)):
        for test, trace in entries:
            lines += ["=" * 70, f"{kind}: {test.id()}", "-" * 70, trace.rstrip()]
    for test in result.unexpectedSuccesses:
        lines.append(f"UNEXPECTED SUCCESS: {test.id()}")
    return "\n".join(lines) + "\n" if lines else ""


def main(argv=None, clock=time.perf_counter):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--config", metavar="PATH", default=str(TOML),
                        help="the yanf.toml to read [feedback] budget_seconds from (default: the repo's)")
    parser.add_argument("--save", metavar="PATH", help="write per-test and per-file seconds to PATH")
    parser.add_argument("--append", action="store_true",
                        help="with --save, add a new section after what PATH holds instead of replacing it")
    args = parser.parse_args(argv)
    if args.append and not args.save:
        parser.error("--append needs --save PATH")
    save = Path(args.save).resolve() if args.save else None
    config = Path(args.config).resolve()

    try:
        budget = read_budget(config)
    except ConfigError as e:
        sys.stderr.write(f"timings.py: {e}\n")
        return 2

    prepare()
    started = clock()
    result, times = run(load_suite())
    wall = clock() - started

    sys.stdout.write(format_report(times, wall, budget, result.testsRun))
    problems = format_problems(result)
    if problems:
        sys.stdout.write("\n" + problems)
        sys.stdout.write(f"\nFAILED (failures={len(result.failures)}, errors={len(result.errors)})\n")
    if over_budget(wall, budget):
        sys.stdout.write("\n" + format_over_budget(times, wall, budget))
    if save:
        save_table(save, format_saved(times, wall, budget, environment()), append=args.append)
        sys.stdout.write(f"saved {len(times)} tests to {save}\n")
    return exit_code(result, wall, budget)


if __name__ == "__main__":
    sys.exit(main())
