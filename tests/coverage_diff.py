"""Line and branch coverage of plugins/yanf/lib for the whole suite, and a before/after compare
(PRD test-suite-speed, R2(a)).

    python3 tests/coverage_diff.py capture OUT
    python3 tests/coverage_diff.py compare BEFORE AFTER

``capture`` runs the suite in this process (the same discovery as ``python3
-m unittest discover -s tests``) with ``sys.monitoring`` LINE and BRANCH
events, keeps the events from code under plugins/yanf/lib, and writes their
union as sorted text with repo-relative paths, one item per line:

    L <path> <line>
    B <path> <qualname> <firstlineno> <src offset> <dst offset>

after a header line naming the git sha, Python version and git version.
Branch items carry bytecode offsets, so captures only compare on the same
Python minor version. It needs Python 3.12+ (exit 2 on older versions) and
uses the ``BRANCH`` event, which 3.14 deprecates for BRANCH_LEFT and
BRANCH_RIGHT; the dev container runs 3.13. Recording starts before test
discovery, so lib modules' import-time lines count however the tests import
them. A LINE callback returns DISABLE
after its first hit, so each line costs one event. Commands the tests start
as subprocesses (bin/yanf) aren't recorded, before or after.

``compare`` prints the before, after, lost and gained counts and every lost
item. It exits 1 when any item is lost, else 0, and warns (without failing)
when the two headers' Python minor versions differ.

Not collected by unittest discovery: the file name doesn't start with "test".
Standard library only; importable on Python 3.11.
"""

import argparse
import os
import sys
from pathlib import Path

import timings

LIB = timings.REPO / "plugins" / "yanf" / "lib"
HEADER = "# yanf-coverage"
MIN_VERSION = (3, 12)
FREE_TOOL_IDS = (3, 4)  # 0-2 are the debugger, coverage and profiler ids; 5 is the optimizer


# -- items and files --------------------------------------------------------

def format_item(item):
    return " ".join(str(part) for part in item)


def parse_item(line):
    parts = line.split()
    try:
        if parts[0] == "L" and len(parts) == 3:
            return ("L", parts[1], int(parts[2]))
        if parts[0] == "B" and len(parts) == 6:
            return ("B", parts[1], parts[2], int(parts[3]), int(parts[4]), int(parts[5]))
    except (IndexError, ValueError):
        pass
    raise ValueError(f"not a coverage item: {line!r}")


def format_header(env):
    return f"{HEADER} sha={env['sha']} python={env['python']} git={env['git']}"


def parse_header(line):
    if not line.startswith(HEADER + " "):
        raise ValueError(f"not a coverage header: {line!r}")
    return dict(field.split("=", 1) for field in line[len(HEADER):].split())


def format_file(env, items):
    return "\n".join([format_header(env), *(format_item(i) for i in sorted(items))]) + "\n"


def parse_file(text):
    """Text -> (header fields, set of items)."""
    lines = text.splitlines()
    if not lines:
        raise ValueError("empty coverage file")
    return parse_header(lines[0]), {parse_item(line) for line in lines[1:] if line.strip()}


def relative(filename, lib=LIB, root=timings.REPO):
    """A repo-relative path for a file under lib, else None."""
    prefix = str(lib) + os.sep
    if not filename.startswith(prefix):
        filename = os.path.realpath(filename)
        if not filename.startswith(prefix):
            return None
    return os.path.relpath(filename, root)


def diff(before, after):
    """(lost, gained), each sorted."""
    return sorted(before - after), sorted(after - before)


def minor(version):
    return ".".join(version.split(".")[:2])


# -- commands ---------------------------------------------------------------

def compare(before_path, after_path):
    before_env, before = parse_file(Path(before_path).read_text())
    after_env, after = parse_file(Path(after_path).read_text())
    b_minor, a_minor = minor(before_env.get("python", "?")), minor(after_env.get("python", "?"))
    if b_minor != a_minor:
        print(f"warning: before was captured on Python {b_minor} and after on {a_minor}; "
              "branch offsets may differ between minor versions", file=sys.stderr)
    lost, gained = diff(before, after)
    print(f"before: {len(before)}")
    print(f"after: {len(after)}")
    print(f"lost: {len(lost)}")
    print(f"gained: {len(gained)}")
    for item in lost:
        print(f"- {format_item(item)}")
    return 1 if lost else 0


class Recorder:
    """Collects LINE and BRANCH items for code under lib with a sys.monitoring tool id."""

    def __init__(self, lib=LIB, root=timings.REPO):
        self.lib, self.root = lib, root
        self.items = set()
        self._paths = {}
        self.tool = None

    def _path(self, code):
        filename = code.co_filename
        if filename not in self._paths:
            self._paths[filename] = relative(filename, self.lib, self.root)
        return self._paths[filename]

    def _on_line(self, code, line):
        path = self._path(code)
        if path is not None:
            self.items.add(("L", path, line))
        return sys.monitoring.DISABLE

    def _on_branch(self, code, src, dst):
        path = self._path(code)
        if path is None:
            return sys.monitoring.DISABLE
        self.items.add(("B", path, code.co_qualname, code.co_firstlineno, src, dst))
        return None

    def start(self):
        m = sys.monitoring
        for tool in FREE_TOOL_IDS:
            if m.get_tool(tool) is None:
                break
        else:
            raise RuntimeError(f"no free sys.monitoring tool id among {FREE_TOOL_IDS}")
        m.use_tool_id(tool, "yanf-coverage")
        self.tool = tool
        m.register_callback(tool, m.events.LINE, self._on_line)
        m.register_callback(tool, m.events.BRANCH, self._on_branch)
        m.set_events(tool, m.events.LINE | m.events.BRANCH)

    def stop(self):
        m = sys.monitoring
        if self.tool is None:
            return
        m.set_events(self.tool, 0)
        m.register_callback(self.tool, m.events.LINE, None)
        m.register_callback(self.tool, m.events.BRANCH, None)
        m.free_tool_id(self.tool)
        self.tool = None


def capture(out):
    out = Path(out).resolve()
    timings.prepare()
    recorder = Recorder()
    # Record from before discovery, so a lib module's import-time lines count
    # whether a test module imports it at load time or a test imports it later.
    recorder.start()
    try:
        result, _ = timings.run(timings.load_suite())
    finally:
        recorder.stop()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(format_file(timings.environment(), recorder.items))
    print(f"tests: {result.testsRun}")
    print(f"items: {len(recorder.items)}")
    print(f"wrote {out}")
    code = timings.exit_code(result)
    if code:
        sys.stdout.write("\n" + timings.format_problems(result))
        print(f"FAILED (failures={len(result.failures)}, errors={len(result.errors)}): "
              "a capture from a failing suite is not a baseline")
    return code


def main(argv=None, version=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("capture", help="run the suite and write its line+branch items")
    p.add_argument("out")
    p = sub.add_parser("compare", help="list items lost between two captures")
    p.add_argument("before")
    p.add_argument("after")
    args = parser.parse_args(argv)

    if args.command == "compare":
        return compare(args.before, args.after)
    version = tuple(version or sys.version_info)
    if version[:2] < MIN_VERSION:
        print(f"coverage_diff.py capture needs Python {MIN_VERSION[0]}.{MIN_VERSION[1]}+ "
              f"(sys.monitoring); this is {version[0]}.{version[1]}", file=sys.stderr)
        return 2
    return capture(args.out)


if __name__ == "__main__":
    sys.exit(main())
