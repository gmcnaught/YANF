"""Run the whole suite with one worker process per CPU (PRD test-suite-speed, R7).

    python3 tests/parallel.py

Discovers tests exactly as ``python3 -m unittest discover -s tests`` does and
records every discovered test id. Then it runs each test module in a worker
process, ``os.cpu_count()`` at a time and longest first (by the last section
of ``tests/baseline/timings.txt``, when there is one), so a module's class and
module fixtures stay inside one process. Workers report each test's outcome as
it happens.

It prints each failure and error with its test id and traceback, each module
that failed to import with its path, then a final ``Ran N tests`` line. It
exits 1 when any test failed or errored, when a module failed to import, when
any discovered test didn't run or didn't report a result (it lists their ids),
when a worker died (it names the module), or when discovery found no tests
at all (a serial run fails that too, on Python 3.12+). Tests that a ``SkipTest`` in
``setUpClass`` or ``setUpModule`` kept from running count as skipped, as they
do in a serial run. It exits 0 only when every discovered test ran and passed
(or was skipped, as unittest counts it). It takes no options: it always runs
every test.

It adds no timeout of its own; ``[feedback] timeout_seconds`` bounds the run.
When that timeout (or anything else) stops it, the workers stop too: on
SIGTERM, SIGHUP or Ctrl-C the runner kills them and exits 1, and if the runner
or the shell that started it is killed outright, the workers and the runner
notice that their parent is gone and exit within a fraction of a second.

Not collected by unittest discovery: the file name doesn't start with "test".
Standard library only.
"""

import multiprocessing
import multiprocessing.connection
import os
import re
import signal
import sys
import threading
import time
import unittest
import unittest.util
from pathlib import Path

HERE = Path(__file__).resolve().parent
TIMINGS = HERE / "baseline" / "timings.txt"
LINE = "-" * 70
DOUBLE = "=" * 70
#: How often the runner and its workers check that whoever started them is still there.
WATCH_SECONDS = 0.2
#: The description unittest gives a class or module fixture's error or skip.
FIXTURE = re.compile(r"^(setUpClass|setUpModule) \((.+)\)$")


# -- discovery -----------------------------------------------------------------------

class Loader(unittest.TestLoader):
    """unittest's loader, which also tags each module's suite with the module's name."""

    def loadTestsFromModule(self, module, *args, **kwargs):
        suite = super().loadTestsFromModule(module, *args, **kwargs)
        suite.yanf_module = module.__name__
        return suite


def discover(start=HERE):
    """The suite ``unittest discover -s <start>`` builds: one sub-suite per module."""
    return Loader().discover(start_dir=str(start), top_level_dir=str(start))


def leaves(suite):
    """Every test case in a suite, in run order."""
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from leaves(test)
        else:
            yield test


class Job:
    """One module's tests, as discovery found them."""

    def __init__(self, module, suite, ids, import_error=None):
        self.module = module  # its dotted name
        self.suite = suite
        self.ids = ids
        self.import_error = import_error  # the loader's message, when the module failed to import


def failed_import(test):
    """The loader's message when `test` stands for a module that failed to import; else None."""
    if not isinstance(test, unittest.loader._FailedTest):
        return None
    exc = getattr(test, "_exception", None)
    return str(exc) if isinstance(exc, ImportError) else None


def jobs(suite):
    """[Job], one per module discovery found, in discovery order."""
    found = []
    for sub in suite:
        tests = list(leaves(sub)) if isinstance(sub, unittest.TestSuite) else [sub]
        if not tests:
            continue
        first = tests[0]
        message = failed_import(first) if len(tests) == 1 else None
        # A module that failed to import is a _FailedTest named after the module's dotted name.
        if getattr(sub, "yanf_module", None):
            module = sub.yanf_module
        elif isinstance(first, unittest.loader._FailedTest):
            module = first._testMethodName
        else:
            module = type(first).__module__
        found.append(Job(module, sub, [t.id() for t in tests], message))
    return found


def module_path(start, module):
    """A module's file (or package dir) under `start`, relative to the working dir when it can be."""
    base = Path(start, *module.split("."))
    path = base.with_name(base.name + ".py") if not base.is_dir() else base
    try:
        return os.path.relpath(path)
    except ValueError:
        return str(path)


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
    return sorted(found, key=lambda job: (-seconds.get(job.module, 0.0), job.module))


# -- the worker side -------------------------------------------------------------------

class Reporter(unittest.TestResult):
    """Sends each event to the parent as it happens, so a worker that dies has still reported."""

    def __init__(self, conn):
        super().__init__()
        self.conn = conn
        self.skipped_scopes = set()  # ("setUpClass", class name) or ("setUpModule", module)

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
        if not isinstance(test, unittest.TestCase):  # SkipTest in setUpClass or setUpModule
            m = FIXTURE.match(test.id())
            if m:
                self.skipped_scopes.add(m.groups())
        self.send("skip", test.id())

    def addExpectedFailure(self, test, err):
        super().addExpectedFailure(test, err)
        self.send("expected", test.id())

    def addUnexpectedSuccess(self, test):
        super().addUnexpectedSuccess(test)
        self.send("UNEXPECTED SUCCESS", test.id(), str(test),
                  "The test is marked expectedFailure, but it passed.\n")


def owner_id(test):
    """The id of the test a problem belongs to: a subTest's own test, or the error holder's description."""
    case = getattr(test, "test_case", None)
    return case.id() if isinstance(case, unittest.TestCase) else test.id()


def watch_parent(ppid, interval=WATCH_SECONDS):
    """Exit this process at once when its parent (pid `ppid`) is gone, so nothing runs on orphaned."""

    def watch():
        while True:
            time.sleep(interval)
            if os.getppid() != ppid:
                os._exit(70)

    threading.Thread(target=watch, name="yanf-parent-watch", daemon=True).start()


def work(conn, start, module, suite, ppid):
    """Run one module's suite as a whole run of its own and report to `conn`."""
    for signum in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(signum, signal.SIG_DFL)  # not the runner's handlers: a stopped worker just stops
    watch_parent(ppid)
    try:
        if suite is None:  # spawned: load the module afresh
            if str(start) not in sys.path:
                sys.path.insert(0, str(start))
            suite = unittest.TestLoader().loadTestsFromName(module)
        planned = [(t.id(), unittest.util.strclass(type(t)), type(t).__module__) for t in leaves(suite)]
        result = Reporter(conn)
        result.startTestRun()
        try:
            suite.run(result)
        finally:
            result.stopTestRun()
        # Tests a SkipTest in setUpClass or setUpModule kept from running are skipped, as unittest
        # counts them; any other test that didn't run stays missing.
        for test_id, cls, mod in planned:
            if ("setUpClass", cls) in result.skipped_scopes or ("setUpModule", mod) in result.skipped_scopes:
                conn.send(("skipped by fixture", test_id))
        conn.send(("done",))
    finally:
        conn.close()


# -- the parent side -------------------------------------------------------------------

class Stopped(Exception):
    """The runner was told to stop (a signal) or lost its parent; the workers are killed."""


class Outcome:
    """What the workers reported, by test id."""

    def __init__(self, found):
        self.discovered = [(job.module, job.ids) for job in found]  # a list: modules never merge
        self.started = []
        self.stopped = set()
        self.fixture_skipped = set()  # ids that didn't run because their class or module skipped
        self.problems = []  # (kind, owner id, description, text)
        self.skipped = 0
        self.expected = 0
        self.crashed = []  # (module, why)
        self.stopped_by = None  # why the run was stopped early

    def take(self, event):
        kind = event[0]
        if kind == "start":
            self.started.append(event[1])
        elif kind == "stop":
            self.stopped.add(event[1])
        elif kind == "skip":
            self.skipped += 1
        elif kind == "skipped by fixture":
            if event[1] not in self.started:
                self.fixture_skipped.add(event[1])
        elif kind == "expected":
            self.expected += 1
        elif kind in ("FAIL", "ERROR", "IMPORT ERROR", "UNEXPECTED SUCCESS"):
            self.problems.append(event)
        # "done" is handled by the caller

    def missing(self):
        """Ids of discovered tests that didn't run or didn't report a result, in discovery order."""
        return [i for _, ids in self.discovered for i in ids
                if i not in self.stopped and i not in self.fixture_skipped]

    def total(self):
        return sum(len(ids) for _, ids in self.discovered)

    def undiscovered(self):
        """Ids that reported a result but weren't discovered."""
        known = {i for _, ids in self.discovered for i in ids}
        return sorted(i for i in self.stopped if i not in known)

    def ok(self):
        return bool(self.total()) and not (self.problems or self.crashed or self.stopped_by or self.missing()
                                           or self.undiscovered())


def start_method():
    return "fork" if "fork" in multiprocessing.get_all_start_methods() else "spawn"


def run(found, workers, start=HERE, method=None):
    """Run the jobs, `workers` at a time; return the Outcome.

    When the runner's parent is gone, or a signal handler raises Stopped, it kills every
    worker and returns at once with `stopped_by` set, which fails the run.
    """
    outcome = Outcome(found)
    for job in found:
        if job.import_error is not None:  # nothing to run: report it as serial discovery does
            outcome.take(("start", job.ids[0]))
            outcome.take(("IMPORT ERROR", job.ids[0], module_path(start, job.module), job.import_error))
            outcome.take(("stop", job.ids[0]))
    queue = [job for job in found if job.import_error is None]
    ctx = multiprocessing.get_context(method or start_method())
    forked = ctx.get_start_method() == "fork"
    ppid, me = os.getppid(), os.getpid()
    running = {}  # conn -> [job, process, done]
    sys.stdout.flush()
    sys.stderr.flush()
    try:
        while queue or running:
            while queue and len(running) < workers:
                job = queue.pop(0)
                recv, send = ctx.Pipe(duplex=False)
                proc = ctx.Process(target=work, args=(send, str(start), job.module, job.suite if forked else None, me),
                                   name=f"yanf-test-{job.module}")
                proc.start()
                send.close()
                running[recv] = [job, proc, False]
            for conn in multiprocessing.connection.wait(list(running), timeout=WATCH_SECONDS):
                entry = running[conn]
                try:
                    event = conn.recv()
                except (EOFError, OSError):
                    finish(outcome, conn, entry)
                    del running[conn]
                    continue
                if event[0] == "done":
                    entry[2] = True
                else:
                    outcome.take(event)
            if os.getppid() != ppid:
                raise Stopped(f"the process that started the runner (pid {ppid}) is gone")
    except Stopped as e:
        outcome.stopped_by = str(e)
    except KeyboardInterrupt:
        outcome.stopped_by = "interrupted (KeyboardInterrupt)"
    finally:
        for conn, (_, proc, _) in running.items():
            proc.kill()
        for conn, (_, proc, _) in running.items():
            proc.join()
            conn.close()
    return outcome


def finish(outcome, conn, entry):
    job, proc, done = entry
    conn.close()
    proc.join()
    if not done or proc.exitcode != 0:
        how = f"exit code {proc.exitcode}" if proc.exitcode >= 0 else f"signal {-proc.exitcode}"
        outcome.crashed.append((job.module, f"worker for {job.module} died before finishing the module ({how})"))


def report(outcome, wall, stream=None):
    """Unittest-style output: each problem with its id and traceback, then Ran N tests and a verdict."""
    w = (stream or sys.stdout).write
    for kind, owner, desc, text in outcome.problems:
        w(f"{DOUBLE}\n{kind}: {desc}\n")
        if kind != "IMPORT ERROR" and owner not in desc:
            w(f"test id: {owner}\n")
        w(f"{LINE}\n{text}")
        if text and not text.endswith("\n"):
            w("\n")
        w("\n")
    # Every heading starts "FAIL:" or names an error, so `yanf check`'s summary lines name it.
    for module, why in sorted(outcome.crashed):
        w(f"{DOUBLE}\nFAIL: crashed: {why}\n\n")
    if outcome.stopped_by:
        w(f"{DOUBLE}\nFAIL: stopped: {outcome.stopped_by}; the workers were killed\n\n")
    if not outcome.total():
        w(f"{DOUBLE}\nFAIL: no tests discovered; nothing ran\n\n")
    missing = outcome.missing()
    if missing:
        w(f"{DOUBLE}\nFAIL: missing: {len(missing)} discovered tests didn't run or didn't report a result\n{LINE}\n")
        w("".join(f"{test_id}\n" for test_id in missing) + "\n")
    extra = outcome.undiscovered()
    if extra:
        w(f"{DOUBLE}\nFAIL: not discovered: {len(extra)} test ids reported a result but weren't in discovery\n"
          f"{LINE}\n")
        w("".join(f"{test_id}\n" for test_id in extra) + "\n")
    w(f"{LINE}\nRan {len(outcome.started)} tests in {wall:.3f}s\n\n")
    kinds = [p[0] for p in outcome.problems]
    counts = [("failures", kinds.count("FAIL")),
              ("errors", kinds.count("ERROR")),
              ("import errors", kinds.count("IMPORT ERROR")),
              ("unexpected successes", kinds.count("UNEXPECTED SUCCESS")),
              ("missing", len(missing)),
              ("crashed", len(outcome.crashed)),
              ("not discovered", len(extra)),
              ("stopped", int(bool(outcome.stopped_by))),
              ("no tests", int(not outcome.total())),
              ("skipped", outcome.skipped),
              ("expected failures", outcome.expected)]
    detail = ", ".join(f"{name}={n}" for name, n in counts if n)
    verdict = "OK" if outcome.ok() else "FAILED"
    w(f"{verdict} ({detail})\n" if detail else f"{verdict}\n")


def _stop(signum, frame):
    raise Stopped(f"signal {signum} ({signal.Signals(signum).name})")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv:
        sys.stderr.write("usage: python3 tests/parallel.py  (it takes no options and always runs every test)\n")
        return 2
    for signum in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(signum, _stop)
    started = time.monotonic()
    found = longest_first(jobs(discover()), module_seconds())
    workers = max(1, min(os.cpu_count() or 1, len(found)))
    total = sum(len(job.ids) for job in found)
    sys.stderr.write(f"parallel: {total} tests in {len(found)} modules, {workers} workers\n")
    sys.stderr.flush()
    outcome = run(found, workers)
    try:
        report(outcome, time.monotonic() - started)
    except OSError:  # nobody is reading any more (the caller timed out and went away)
        pass
    return 0 if outcome.ok() else 1


if __name__ == "__main__":
    sys.exit(main())
