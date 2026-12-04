"""Run the whole suite with one worker process per CPU (PRD test-suite-speed, R7).

    python3 tests/parallel.py

Discovers tests exactly as ``python3 -m unittest discover -s tests`` does and
records every discovered test id. Then it runs each test module in a worker
process, ``os.cpu_count()`` at a time and longest first (by the last section
of ``tests/baseline/timings.txt``, when there is one), so a module's class and
module fixtures stay inside one process. Workers report each test's outcome as
it happens.

It prints each failure and error with its test id and traceback, then a final
``Ran N tests`` line. It exits 1 when any test failed or errored, when any
discovered test didn't run or didn't report a result (it lists their ids), or
when a worker died (it names the module). It exits 0 only when every
discovered test ran and passed. It takes no options: it always runs every
test. It adds no timeout; ``[feedback] timeout_seconds`` bounds the run.

Not collected by unittest discovery: the file name doesn't start with "test".
Standard library only.
"""

import multiprocessing
import multiprocessing.connection
import os
import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
TIMINGS = HERE / "baseline" / "timings.txt"
LINE = "-" * 70
DOUBLE = "=" * 70


# -- discovery -----------------------------------------------------------------------

def discover(start=HERE):
    """The suite ``unittest discover -s <start>`` builds: one sub-suite per module."""
    return unittest.TestLoader().discover(start_dir=str(start), top_level_dir=str(start))


def leaves(suite):
    """Every test case in a suite, in run order."""
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from leaves(test)
        else:
            yield test


def jobs(suite):
    """[(module name, its sub-suite, its test ids)], one per module discovery found."""
    found = []
    for sub in suite:
        ids = [t.id() for t in leaves(sub)] if isinstance(sub, unittest.TestSuite) else [sub.id()]
        if ids:
            found.append((ids[0].split(".", 1)[0], sub, ids))
    return found


def module_seconds(path=TIMINGS):
    """{module: seconds} from the last section of a timings file; {} if there is none."""
    seconds = {}
    try:
        lines = path.read_text().splitlines()
    except OSError:
        return seconds
    for line in lines:
        if line.startswith("# yanf-timings"):
            seconds = {}
        parts = line.split()
        if len(parts) == 4 and parts[0] == "F":
            try:
                seconds[parts[3]] = float(parts[1])
            except ValueError:
                pass
    return seconds


def longest_first(found, seconds):
    """Jobs ordered by their last measured seconds, longest first; unmeasured last, by name."""
    return sorted(found, key=lambda job: (-seconds.get(job[0], 0.0), job[0]))


# -- the worker side -------------------------------------------------------------------

class Reporter(unittest.TestResult):
    """Sends each event to the parent as it happens, so a worker that dies has still reported."""

    def __init__(self, conn):
        super().__init__()
        self.conn = conn

    def send(self, *event):
        self.conn.send(event)

    def startTest(self, test):
        super().startTest(test)
        self.send("start", test.id())

    def stopTest(self, test):
        super().stopTest(test)
        self.send("stop", test.id())

    def problem(self, kind, test, err):
        self.send(kind, owner_id(test), str(test), self._exc_info_to_string(err, test))

    def addError(self, test, err):
        super().addError(test, err)
        self.problem("ERROR", test, err)

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self.problem("FAIL", test, err)

    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, err)
        if err is not None:
            self.problem("FAIL" if issubclass(err[0], test.failureException) else "ERROR", subtest, err)

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self.send("skip", test.id())

    def addExpectedFailure(self, test, err):
        super().addExpectedFailure(test, err)
        self.send("expected", test.id())

    def addUnexpectedSuccess(self, test):
        super().addUnexpectedSuccess(test)
        self.send("UNEXPECTED SUCCESS", test.id(), str(test), "")


def owner_id(test):
    """The id of the test a problem belongs to: a subTest's own test, or the error holder's description."""
    case = getattr(test, "test_case", None)
    return case.id() if isinstance(case, unittest.TestCase) else test.id()


def work(conn, module, suite):
    """Run one module's suite as a whole run of its own and report to `conn`."""
    try:
        if suite is None:  # spawned: load the module afresh
            if str(HERE) not in sys.path:
                sys.path.insert(0, str(HERE))
            suite = unittest.TestLoader().loadTestsFromName(module)
        result = Reporter(conn)
        result.startTestRun()
        try:
            suite.run(result)
        finally:
            result.stopTestRun()
        conn.send(("done",))
    finally:
        conn.close()


# -- the parent side -------------------------------------------------------------------

class Outcome:
    """What the workers reported, by test id."""

    def __init__(self, discovered):
        self.discovered = discovered  # {module: [ids]}
        self.started = []
        self.stopped = set()
        self.problems = []  # (kind, owner id, description, traceback)
        self.skipped = 0
        self.expected = 0
        self.crashed = {}  # module -> why
        self.seconds = {}  # module -> wall seconds in its worker

    def take(self, module, event):
        kind = event[0]
        if kind == "start":
            self.started.append(event[1])
        elif kind == "stop":
            self.stopped.add(event[1])
        elif kind == "skip":
            self.skipped += 1
        elif kind == "expected":
            self.expected += 1
        elif kind in ("FAIL", "ERROR", "UNEXPECTED SUCCESS"):
            self.problems.append(event)
        # "done" is handled by the caller

    def missing(self):
        """{module: [ids]} of discovered tests that didn't run or didn't report a result."""
        out = {}
        for module, ids in self.discovered.items():
            gone = [i for i in ids if i not in self.stopped]
            if gone:
                out[module] = gone
        return out

    def unexpected(self):
        """Ids that reported a result but weren't discovered."""
        known = {i for ids in self.discovered.values() for i in ids}
        return sorted(i for i in self.stopped if i not in known)

    def ok(self):
        return not (self.problems or self.crashed or self.missing() or self.unexpected())


def run(found, workers, stream=sys.stdout):
    """Run the jobs, `workers` at a time; return the Outcome."""
    outcome = Outcome({module: ids for module, _, ids in found})
    ctx = multiprocessing.get_context("fork" if "fork" in multiprocessing.get_all_start_methods() else "spawn")
    forked = ctx.get_start_method() == "fork"
    queue = list(found)
    running = {}  # conn -> (module, process, started, done)
    stream.flush()
    sys.stderr.flush()
    try:
        while queue or running:
            while queue and len(running) < workers:
                module, suite, _ = queue.pop(0)
                recv, send = ctx.Pipe(duplex=False)
                proc = ctx.Process(target=work, args=(send, module, suite if forked else None),
                                   name=f"yanf-test-{module}")
                proc.start()
                send.close()
                running[recv] = [module, proc, time.monotonic(), False]
            for conn in multiprocessing.connection.wait(list(running)):
                entry = running[conn]
                try:
                    event = conn.recv()
                except (EOFError, OSError):
                    finish(outcome, conn, entry)
                    del running[conn]
                    continue
                if event[0] == "done":
                    entry[3] = True
                else:
                    outcome.take(entry[0], event)
    finally:
        for conn, (_, proc, _, _) in running.items():
            proc.terminate()
            proc.join()
            conn.close()
    return outcome


def finish(outcome, conn, entry):
    module, proc, started, done = entry
    conn.close()
    proc.join()
    outcome.seconds[module] = time.monotonic() - started
    if not done or proc.exitcode != 0:
        how = f"exit code {proc.exitcode}" if proc.exitcode >= 0 else f"signal {-proc.exitcode}"
        outcome.crashed[module] = f"worker for {module} died before finishing the module ({how})"


def report(outcome, wall, stream=sys.stdout):
    """Unittest-style output: each problem with its id and traceback, then Ran N tests and a verdict."""
    w = stream.write
    for kind, owner, desc, text in outcome.problems:
        w(f"{DOUBLE}\n{kind}: {desc}\n")
        if desc != owner and owner not in desc:
            w(f"test id: {owner}\n")
        w(f"{LINE}\n{text}")
        if text and not text.endswith("\n"):
            w("\n")
        w("\n")
    for module, why in sorted(outcome.crashed.items()):
        w(f"{DOUBLE}\nCRASH: {module}\n{LINE}\n{why}\n\n")
    missing = outcome.missing()
    if missing:
        count = sum(len(ids) for ids in missing.values())
        w(f"{DOUBLE}\nMISSING: {count} discovered tests didn't run or didn't report a result\n{LINE}\n")
        for module in sorted(missing):
            for test_id in missing[module]:
                w(f"{test_id}\n")
        w("\n")
    extra = outcome.unexpected()
    if extra:
        w(f"{DOUBLE}\nUNEXPECTED: {len(extra)} reported tests weren't discovered\n{LINE}\n")
        w("".join(f"{test_id}\n" for test_id in extra) + "\n")
    w(f"{LINE}\nRan {len(outcome.started)} tests in {wall:.3f}s\n\n")
    counts = [("failures", sum(p[0] == "FAIL" for p in outcome.problems)),
              ("errors", sum(p[0] == "ERROR" for p in outcome.problems)),
              ("unexpected successes", sum(p[0] == "UNEXPECTED SUCCESS" for p in outcome.problems)),
              ("missing", sum(len(ids) for ids in missing.values())),
              ("crashed", len(outcome.crashed)),
              ("undiscovered", len(extra)),
              ("skipped", outcome.skipped),
              ("expected failures", outcome.expected)]
    detail = ", ".join(f"{name}={n}" for name, n in counts if n)
    verdict = "OK" if outcome.ok() else "FAILED"
    w(f"{verdict} ({detail})\n" if detail else f"{verdict}\n")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv:
        sys.stderr.write("usage: python3 tests/parallel.py  (it takes no options and always runs every test)\n")
        return 2
    started = time.monotonic()
    found = jobs(discover())
    found = longest_first(found, module_seconds())
    workers = max(1, min(os.cpu_count() or 1, len(found)))
    total = sum(len(ids) for _, _, ids in found)
    sys.stderr.write(f"parallel: {total} tests in {len(found)} modules, {workers} workers\n")
    outcome = run(found, workers)
    report(outcome, time.monotonic() - started)
    return 0 if outcome.ok() else 1


if __name__ == "__main__":
    sys.exit(main())
