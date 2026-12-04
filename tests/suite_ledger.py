"""Measurement baseline for condensing the suite (PRD test-suite-speed R2(b), R2(c), R3).

Not collected by discovery (the name doesn't start with ``test``). Standard library only.

    python3 tests/suite_ledger.py capture OUTDIR [--root DIR] [--base SHA]
    python3 tests/suite_ledger.py check [--root DIR]
    python3 tests/suite_ledger.py mutate FILE OLD NEW [TEST ...]

``capture`` writes ``test_ids.txt``, ``asserts.txt`` and ``cases.txt`` for the tree at
``--root``. ``check`` compares the tree with ``tests/baseline/`` and the mapping in
``tests/condensed/*.txt`` and exits 1 on any finding. ``mutate`` applies one change to a
file under ``plugins/`` in a temporary copy of the repo and runs tests there; it exits 0
when at least one test failed (the mutation was caught) and 1 when all passed.

The ledger is recorded by running the suite in a child process in which
``unittest.TestCase``'s ``assert*``/``fail``/``subTest`` and four ``yanf.hooks`` functions
are wrapped. Nothing is patched in the default suite run.
"""

import argparse
import ast
import collections
import contextlib
import datetime
import fnmatch
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path, PurePath

HERE = Path(__file__).resolve().parent
DEFAULT_ROOT = HERE.parent

#: Tests PRD R11 keeps explicit and un-merged: the fail-closed tests, the no-git/no-subprocess
#: tests, the real-git oracle and the e2e tests. No id-level line may name one as its source or
#: target, and their cases are only ever matched under their own id. The case-table tests (R11's
#: first bullet) are found from the source at capture time (`table_tests`) and stored in cases.txt.
KEPT = ("*.FailClosedTest.*", "*.FailClosedConfigTest.*", "*NoGitTest.*", "*.test_hook_runs_no_*",
        "*_no_git*", "*_no_subprocess*", "*_without_git*", "*fail*_closed*", "*.OracleTest.*",
        "test_e2e_fixture.*")
#: Module-level case tables in test_hooks*.py (ALLOWED, DENIED_PUSH, DENIED_FILES_NO_GIT, ...).
TABLE_NAME = re.compile(r"(ALLOWED|DENIED)(_[A-Z_]+)?")
INLINE_TABLE = 5  # a literal list, tuple, set or dict of at least this many items is a case table too
#: Hook functions that read the caller (agent_type); a caller-drop line may not drop a case they ran in.
CALLER_RULES = ("_gate_approve_violation", "_edit", "subagent_stop")
#: Short names a caller-drop comment may use for a caller (the tests' own constants).
CALLERS = {"IMPL": "yanf-sdlc:implementer", "PM": "yanf-sdlc:senior-product-manager"}
SKIP_NAMES = ("skip", "skipIf", "skipUnless", "expectedFailure", "SkipTest", "skipTest")
OUTSIDE = "(outside a test)"
#: Ordering asserts compare a measured value (a length, a count) with a bound. The bound is the
#: expectation and is kept; a numeric measured side is recorded as <n>, since it can move with
#: timings printed into the measured text (e.g. a check table's `0.0s` under load). A measured
#: set or other collection is kept literal: its contents are the case.
ORDERING = ("assertGreater", "assertGreaterEqual", "assertLess", "assertLessEqual")


class _Measured:
    def __repr__(self):
        return "<n>"


MEASURED = _Measured()
LONG = 2000  # normalised argument text longer than this is stored as its sha256

MAPPING_HEADER = """\
# Condensed-test mapping ({group}). Read with the other files in tests/condensed/ as one
# mapping (the PRD's tests/condensed.txt); `python3 tests/suite_ledger.py check` enforces it.
# Lines are one of three kinds; `#` starts a comment, and every line ends with `  # <reason>`.
#
#   id-level, one per removed or merged baseline id:
#     <baseline id> -> <target id>[ [<k>=<v>, ...]]  # reason
#   caller-drop, running a caller-independent rule under one caller:
#     <baseline id> [<k>=<v>, ...|*] -> <target id> [<k>=<v>, ...|*]  # caller-drop <agent>: <rule>
#   helper-assert, for an assert that lives in a helper rather than a test:
#     assert <file>::<qualname> <source> -> <target id>  # reason
#
# Brackets select subTest parameters (a case matches when it has all of them); `*` is every
# case of the id. A value is a Python literal or bare text, e.g. [agent=None] or
# [command='git push origin a:a # main']. A caller-drop <agent> is the dropped caller: IMPL,
# PM or a full agent_type, and it must be a baseline caller of every case the line selects.
"""
GROUPS = ("hooks", "forge", "binding", "rest")


# ---------------------------------------------------------------------------
# Normalisation

#: `yanf --version` prints `yanf X.Y.Z`, so a release bump changes the text a test sees. Only that
#: exact form is replaced: `yanf` as its own word (not a path's or another name's tail) and three
#: dot-separated numbers that end there. Python versions, shas and other numbers stay literal.
YANF_VERSION = re.compile(r"(?<![\w./-])yanf \d+\.\d+\.\d+(?![\w.])")


def normalise_version(s):
    """`yanf X.Y.Z` -> `yanf <version>`. Applied when a ledger is captured and again when one is
    read, so a baseline stored before the rule compares equal to a tree on a later release."""
    return YANF_VERSION.sub("yanf <version>", s)



class Normaliser:
    """Canonical text for a value, with per-run values replaced by a small, explicit rule list.

    Rules, in order: the repo root -> <repo>; a path component under the temp dir -> <tmp>;
    40- and 64-hex shas -> <sha>; a 7-12 lowercase hex word where git or yanf print an
    abbreviated commit id (`X..Y`, `[branch X]`, after `commit `, ` at `, ` for `, or the whole
    string) -> <sha>; other hex runs of 13 or more with a digit and a letter -> <hexN>; float
    seconds (`"..._seconds": 0.05`, `0.05s`, and dict values under a `*seconds` key) -> <secs>;
    ISO timestamps -> <ts>; the run's own dates -> <today>; `yanf X.Y.Z` -> `yanf <version>`
    (see `normalise_version`); os.environ itself -> <os.environ>.
    Everything else stays literal, so reason text compares exactly. Sets and dict items are
    sorted and object addresses dropped, so a value's text doesn't depend on hashing or memory.
    """

    def __init__(self, repo=None, tmpdir=None, today=()):
        rules = []
        for root in _variants(repo):
            rules.append((re.compile(re.escape(root) + r"(?![\w.-])"), "<repo>"))
        for tmp in _variants(tmpdir):
            rules.append((re.compile(re.escape(tmp.rstrip("/")) + r"/[^/\s'\"\\:,)\]}]+"), "<tmp>"))
        # Commits carry their time, so their ids change per run: full ids, git's and yanf's
        # abbreviations, and test inputs cut from or padded onto a real id (kept apart by length).
        rules.append((re.compile(r"(?<![0-9A-Za-z])(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})(?![0-9A-Za-z])"), "<sha>"))
        short = r"[0-9a-f]{7,12}(?![0-9A-Za-z])"
        rules.append((re.compile(r"(?<![0-9A-Za-z])" + short + r"(?=\.\.)"), "<sha>"))  # X..Y
        rules.append((re.compile(r"(?<=\.\.)" + short), "<sha>"))
        rules.append((re.compile(r"(\[[^\]\s]+ )[0-9a-f]{7,12}(?=\])"), r"\1<sha>"))  # [main X] subject
        rules.append((re.compile(r"((?:\bcommit| at| for) '?)" + short), r"\1<sha>"))
        rules.append((re.compile(r"\A[0-9a-f]{7,12}\Z"), "<sha>"))  # a value cut from a commit id
        rules.append((re.compile(r"(?<![0-9A-Za-z])(?=[0-9a-f]*[a-f])(?=[0-9a-f]*[0-9])[0-9a-f]{13,}(?![0-9A-Za-z])"),
                      lambda m: f"<hex{len(m.group(0))}>"))
        # Measured durations in check evidence.
        rules.append((re.compile(r"(['\"]\w*seconds['\"]:\s*)\d+\.\d+"), r"\1<secs>"))
        rules.append((re.compile(r"(?<![\w.])\d+\.\d+s\b"), "<secs>s"))
        rules.append((re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?"),
                      "<ts>"))
        for day in sorted(set(today)):
            rules.append((re.compile(re.escape(day)), "<today>"))
        rules.append((YANF_VERSION, "yanf <version>"))
        self.rules = rules

    @classmethod
    def for_run(cls, repo):
        now = datetime.datetime.now()
        utc = datetime.datetime.now(datetime.timezone.utc)
        days = {d.strftime("%Y-%m-%d") for d in (now, utc)}
        return cls(repo, tempfile.gettempdir(), days)

    def text(self, s):
        for rx, sub in self.rules:
            s = rx.sub(sub, s)
        return s

    def value(self, o, _seen=None):
        seen = _seen if _seen is not None else set()
        if o is None or isinstance(o, (bool, int, float, complex)):
            return repr(o)
        if isinstance(o, str):
            return repr(self.text(o))
        if isinstance(o, (bytes, bytearray)):
            return self.text(repr(bytes(o)))
        if o is os.environ:
            return "<os.environ>"  # the whole environment differs per process
        if isinstance(o, PurePath):
            return f"Path({self.value(str(o))})"
        if isinstance(o, type):
            return f"<class {o.__module__}.{o.__qualname__}>"
        if isinstance(o, (types.FunctionType, types.BuiltinFunctionType, types.MethodType)):
            return f"<fn {getattr(o, '__module__', None)}.{getattr(o, '__qualname__', type(o).__name__)}>"
        if id(o) in seen:
            return "<cycle>"
        seen.add(id(o))
        try:
            if isinstance(o, BaseException):
                return f"{type(o).__name__}({', '.join(self.value(a, seen) for a in o.args)})"
            if isinstance(o, (list, tuple)):
                parts = [self.value(x, seen) for x in o]
                if isinstance(o, list):
                    return "[" + ", ".join(parts) + "]"
                return "(" + ", ".join(parts) + ("," if len(parts) == 1 else "") + ")"
            if isinstance(o, dict):
                items = sorted(f"{self.value(k, seen)}: {self._item(k, v, seen)}" for k, v in o.items())
                prefix = "" if type(o) is dict else type(o).__name__
                return prefix + "{" + ", ".join(items) + "}"
            if isinstance(o, (set, frozenset)):
                prefix = "" if type(o) in (set, frozenset) else type(o).__name__
                return prefix + "{" + ", ".join(sorted(self.value(x, seen) for x in o)) + "}"
        finally:
            seen.discard(id(o))
        try:
            r = repr(o)
        except Exception as e:  # noqa: BLE001 - a broken repr is still a value
            r = f"<{type(o).__name__} repr failed: {type(e).__name__}>"
        r = re.sub(r" at 0x[0-9a-fA-F]+", "", r)
        r = re.sub(r" id='\d+'", "", r)
        return self.text(r)

    def _item(self, key, v, seen):
        if isinstance(key, str) and key.endswith("seconds") and isinstance(v, float):
            return "<secs>"  # measured, so it changes per run and under load
        return self.value(v, seen)

    def call(self, args, kwargs):
        parts = [self.value(a) for a in args] + [f"{k}={self.value(v)}" for k, v in sorted(kwargs.items())]
        s = "(" + ", ".join(parts) + ")"
        if len(s) > LONG:
            s = f"<sha256 {hashlib.sha256(s.encode('utf-8', 'backslashreplace')).hexdigest()} len {len(s)}>"
        return s

    def params(self, mapping):
        return tuple(sorted((str(k), self.value(v)) for k, v in mapping.items()))


def _variants(path):
    if not path:
        return []
    out = {str(path)}
    with contextlib.suppress(OSError):
        out.add(os.path.realpath(path))
    return sorted(out, key=len, reverse=True)


# ---------------------------------------------------------------------------
# Static: the assert multiset and skip markers


def scan_asserts(tests_dir):
    """Counter of (file::qualname, source) for each `self.assert*(...)` / `self.fail(...)` call in
    tests/*.py, and a Counter of skip-marker names used."""
    asserts, skips = collections.Counter(), collections.Counter()
    for path in sorted(Path(tests_dir).glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), str(path))
        for qual, node in _walk(tree):
            if _is_assert(node):
                asserts[(f"{path.name}::{qual}", ast.unparse(node))] += 1
            name = node.id if isinstance(node, ast.Name) else node.attr if isinstance(node, ast.Attribute) else None
            if name in SKIP_NAMES:
                skips[name] += 1
    return asserts, skips


def live_asserts(tests_dir, sites):
    """Counters (live, dead) of (file::qualname, source) for the assert calls in tests/*.py: live
    are the calls that ran (`sites` holds the (file, line, method) the recorder saw), dead the rest."""
    hit = collections.defaultdict(set)
    for fname, line, method in sites:
        hit[fname].add((line, method))
    live, dead = collections.Counter(), collections.Counter()
    for path in sorted(Path(tests_dir).glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), str(path))
        for qual, node in _walk(tree):
            if _is_assert(node):
                ran = {(node.lineno, node.func.attr), (node.func.end_lineno, node.func.attr)} & hit[path.name]
                (live if ran else dead)[(f"{path.name}::{qual}", ast.unparse(node))] += 1
    return live, dead


def table_tests(tests_dir, defs):
    """{test id: why} for the tests that run a hook case table: a test_hooks*.py test whose method,
    or a function it calls by name, reads a module-level ALLOWED*/DENIED* table or holds a literal
    list, tuple, set or dict of INLINE_TABLE or more items (an inline case table)."""
    out = {}
    for path in sorted(Path(tests_dir).glob("test_hooks*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), str(path))
        tables = {t.id for n in tree.body if isinstance(n, ast.Assign) for t in n.targets
                  if isinstance(t, ast.Name) and TABLE_NAME.fullmatch(t.id)}
        funcs = {}  # qualname -> (why or None, names it calls)
        for qual, node in _walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            name = f"{qual}.{node.name}" if qual != "<module>" else node.name
            why, calls = None, set()
            for sub in ast.walk(node):
                if isinstance(sub, ast.Name) and sub.id in tables:
                    why = why or f"reads {sub.id}"
                elif isinstance(sub, (ast.Tuple, ast.List, ast.Set)) and len(sub.elts) >= INLINE_TABLE:
                    why = why or f"holds {len(sub.elts)} inline cases"
                elif isinstance(sub, ast.Dict) and len(sub.keys) >= INLINE_TABLE and all(
                        isinstance(v, (ast.Constant, ast.Tuple, ast.List, ast.Set)) for v in sub.values):
                    why = why or f"holds {len(sub.keys)} inline cases"
                elif isinstance(sub, ast.Call):
                    f = sub.func
                    calls.add(f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else "")
            funcs[name] = (why, calls)
        whys = {q: w for q, (w, _) in funcs.items() if w}
        changed = True
        while changed:
            changed = False
            for q, (_, calls) in funcs.items():
                if q in whys:
                    continue
                via = sorted(o for o in whys if o.rsplit(".", 1)[-1] in calls)
                if via:
                    whys[q] = f"calls {via[0].rsplit('.', 1)[-1]}, which {whys[via[0]].split(', which ')[0]}"
                    changed = True
        for tid, d in defs.items():
            fname, _, qual = d.partition("::")
            if fname == path.name and qual in whys:
                out[tid] = whys[qual]
    return out


def assert_sites(path):
    """{(line, method): source} for the assert calls in one file, keyed on each line a call may
    report as its own (its first line and the line of the method name)."""
    tree = ast.parse(Path(path).read_text(encoding="utf-8"), str(path))
    out = {}
    for _, node in _walk(tree):
        if _is_assert(node):
            src = ast.unparse(node)
            for line in (node.lineno, node.func.end_lineno):
                out.setdefault((line, node.func.attr), src)
    return out


def _is_assert(node):
    return (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name) and node.func.value.id == "self"
            and (node.func.attr.startswith("assert") or node.func.attr == "fail"))


def _walk(tree):
    """(qualname, node) for every node, with qualnames as `co_qualname` spells them."""
    def visit(node, qual, in_func):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                base = f"{qual}.<locals>." if in_func else (f"{qual}." if qual else "")
                name = base + child.name
                yield qual or "<module>", child
                yield from visit(child, name, not isinstance(child, ast.ClassDef))
            elif isinstance(child, ast.Lambda):
                yield qual or "<module>", child
                yield from visit(child, (f"{qual}.<locals>." if in_func else (f"{qual}." if qual else ""))
                                 + "<lambda>", True)
            else:
                yield qual or "<module>", child
                yield from visit(child, qual, in_func)
    yield from visit(tree, "", False)


# ---------------------------------------------------------------------------
# Runtime: the case ledger


class Recorder:
    """Records, per (test id, subTest params): each assertion's method, normalised arguments and
    call site; the agent_type values passed to hooks.handle and its inputs; and which of the
    caller-reading hook functions ran. Install it with `with recorder.installed(hooks):`."""

    def __init__(self, normaliser, tests_dir):
        self.norm = normaliser
        self.tests_dir = Path(tests_dir).resolve()
        self.cases = {}
        self.defs = {}
        self.current = None
        self.sites = set()  # (file, line, method) of every assert call that ran in tests/*.py
        self.fixture = False  # inside setUp/tearDown
        self._depth = 0
        self._sites = {}

    # -- state ---------------------------------------------------------------

    def _key(self, test=None):
        test = test if test is not None else self.current
        if test is None:
            return OUTSIDE, ()
        sub = getattr(test, "_subtest", None)
        params = {}
        if sub is not None:
            params = dict(sub.params)
            msg = getattr(sub, "_message", None)
            if isinstance(msg, str):
                params["(msg)"] = msg
        return test.id(), self.norm.params(params)

    def _case(self, test=None):
        key = self._key(test)
        if key not in self.cases:
            self.cases[key] = {"agents": set(), "ran": set(), "entries": set(), "fixture": set()}
        return self.cases[key]

    def _add(self, entry, test=None):
        key = self._key(test)
        case = self._case(test)
        case["fixture" if self.fixture or key[0] == OUTSIDE else "entries"].add(entry)

    def _site(self, frame, method):
        code = frame.f_code
        path = Path(code.co_filename)
        try:
            rel = path.resolve().relative_to(self.tests_dir)
        except (ValueError, OSError):
            rel = None
        loc = f"{rel or path.name}::{getattr(code, 'co_qualname', code.co_name)}"
        if rel is not None and len(rel.parts) == 1:
            self.sites.add((str(rel), frame.f_lineno, method))
        if path not in self._sites:
            try:
                self._sites[path] = assert_sites(path)
            except (OSError, SyntaxError, ValueError):
                self._sites[path] = {}
        return loc, self._sites[path].get((frame.f_lineno, method), "")

    # -- wrappers ------------------------------------------------------------

    def _assert_wrapper(self, name, orig):
        rec = self

        def wrapper(self, *args, **kwargs):
            loc, src = rec._site(sys._getframe(1), name)
            if rec._depth == 0:
                numeric = args and isinstance(args[0], (int, float)) and not isinstance(args[0], bool)
                shown = (MEASURED, *args[1:]) if name in ORDERING and numeric else args
                rec._add((name, rec.norm.call(shown, kwargs), loc, src), self)
            rec._depth += 1
            try:
                return orig(self, *args, **kwargs)
            finally:
                rec._depth -= 1

        wrapper.__name__ = name
        wrapper.__wrapped__ = orig
        return wrapper

    def wrap_helpers(self, suite, stack):
        """Record the call sites of the test classes' own assert*/fail helpers (assertBash,
        assert_no_sentinel, ...), so `self.assert_x()` in a test counts as a call that ran."""
        rec, seen = self, set()
        for test in _tests(suite):
            for cls in type(test).__mro__:
                if cls in seen or cls is unittest.TestCase or not issubclass(cls, unittest.TestCase):
                    continue
                seen.add(cls)
                for name, fn in list(vars(cls).items()):
                    if not (name.startswith("assert") or name == "fail") or not isinstance(fn, types.FunctionType):
                        continue

                    def helper(*args, _name=name, _fn=fn, **kwargs):
                        rec._site(sys._getframe(1), _name)
                        return _fn(*args, **kwargs)

                    helper.__wrapped__ = fn
                    setattr(cls, name, helper)
                    stack.callback(setattr, cls, name, fn)

    def installed(self, hooks=None):
        stack = contextlib.ExitStack()
        rec = self
        tc = unittest.TestCase
        names = [n for n in dir(tc) if (n.startswith("assert") or n == "fail") and callable(getattr(tc, n))]
        for name in names:
            orig = tc.__dict__.get(name)
            if orig is None:
                continue
            setattr(tc, name, self._assert_wrapper(name, orig))
            stack.callback(setattr, tc, name, orig)

        orig_sub = tc.__dict__["subTest"]

        @contextlib.contextmanager
        def subTest(self, *args, **params):
            with orig_sub(self, *args, **params):
                rec._case(self)
                yield

        subTest.__wrapped__ = orig_sub
        tc.subTest = subTest
        stack.callback(setattr, tc, "subTest", orig_sub)

        orig_run = tc.__dict__["run"]

        def run(self, result=None):
            outer, rec.current = rec.current, self
            try:
                cls = type(self)
                meth = getattr(cls, self._testMethodName, None)
                qual = getattr(meth, "__qualname__", self._testMethodName)
                mod = sys.modules.get(getattr(meth, "__module__", ""), None)
                fname = Path(getattr(mod, "__file__", "") or "").name or "?"
                rec.defs[self.id()] = f"{fname}::{qual}"
                return orig_run(self, result)
            finally:
                rec.current = outer

        run.__wrapped__ = orig_run
        tc.run = run
        stack.callback(setattr, tc, "run", orig_run)

        for name in ("_callSetUp", "_callTearDown"):
            orig = tc.__dict__[name]

            def phase(self, _orig=orig):
                outer, rec.fixture = rec.fixture, True
                try:
                    return _orig(self)
                finally:
                    rec.fixture = outer

            phase.__wrapped__ = orig
            setattr(tc, name, phase)
            stack.callback(setattr, tc, name, orig)

        if hooks is not None:
            self._wrap_hooks(hooks, stack)
        return stack

    def _wrap_hooks(self, hooks, stack):
        rec = self
        orig_handle = hooks.handle

        def handle(event, payload, *a, **k):
            case = rec._case()
            p = payload if isinstance(payload, dict) else {}
            case["agents"].add(p.get("agent_type"))
            rec._add(("hooks.handle", rec.norm.call((event, p.get("tool_name"), p.get("tool_input")), {}), "", ""))
            return orig_handle(event, payload, *a, **k)

        handle.__wrapped__ = orig_handle
        hooks.handle = handle
        stack.callback(setattr, hooks, "handle", orig_handle)
        for name in CALLER_RULES:
            orig = getattr(hooks, name)

            def wrapper(*a, _name=name, _orig=orig, **k):
                rec._case()["ran"].add(_name)
                return _orig(*a, **k)

            wrapper.__wrapped__ = orig
            setattr(hooks, name, wrapper)
            stack.callback(setattr, hooks, name, orig)

    def ledger(self, header=""):
        cases = {}
        for key, c in self.cases.items():
            cases[key] = Case(frozenset(c["agents"]), frozenset(c["ran"]),
                              frozenset(c["entries"]), frozenset(c["fixture"]))
        return Ledger(header, dict(self.defs), cases, {})


#: A case: the callers (agent_type) hooks.handle saw, the caller-reading hook functions that ran,
#: the entries made in the test body, and those made in setUp/tearDown or a class/module fixture.
Case = collections.namedtuple("Case", "agents ran entries fixture", defaults=(frozenset(),))


class Ledger:
    """The runtime ledger: test definitions, cases, run counts and the R11 table tests."""

    def __init__(self, header, defs, cases, run, kept=None):
        self.header, self.defs, self.cases, self.run = header, defs, cases, run
        self.kept = kept if kept is not None else {}

    def dumps(self):
        lines = [self.header]
        lines.append(json.dumps({"run": self.run}, sort_keys=True))
        for tid in sorted(self.defs):
            lines.append(json.dumps({"test": tid, "def": self.defs[tid]}))
        for tid in sorted(self.kept):
            lines.append(json.dumps({"kept": tid, "why": self.kept[tid]}))
        for (tid, params) in sorted(self.cases):
            c = self.cases[(tid, params)]
            lines.append(json.dumps({
                "case": tid, "params": [list(p) for p in params],
                "agents": sorted(c.agents, key=lambda a: (a is not None, a or "")),
                "ran": sorted(c.ran), "entries": sorted([list(e) for e in c.entries]),
                **({"fixture": sorted([list(e) for e in c.fixture])} if c.fixture else {}),
            }))
        return "\n".join(lines) + "\n"

    @classmethod
    def loads(cls, text):
        header, defs, cases, run, kept = "", {}, {}, {}, {}
        for i, line in enumerate(text.splitlines()):
            if i == 0 and line.startswith("#"):
                header = line
                continue
            if not line.strip():
                continue
            rec = json.loads(line)
            if "run" in rec:
                run = rec["run"]
            elif "test" in rec:
                defs[rec["test"]] = rec["def"]
            elif "kept" in rec:
                kept[rec["kept"]] = rec["why"]
            else:
                key = (rec["case"], tuple(tuple(p) for p in rec["params"]))
                cases[key] = Case(frozenset(rec["agents"]), frozenset(rec["ran"]),
                                  frozenset(_read_entry(e) for e in rec["entries"]),
                                  frozenset(_read_entry(e) for e in rec.get("fixture", ())))
        return cls(header, defs, cases, run, kept)


def _read_entry(e):
    """A stored entry, with rules added since it was captured applied to its argument text."""
    method, args, *rest = e
    return (method, normalise_version(args), *rest)


def record(root):
    """Run root's suite (in this process) with the recorder installed. Returns (ids, ledger, sites)."""
    root = Path(root).resolve()
    tests = root / "tests"
    here = str(HERE)
    sys.path[:] = [p for p in sys.path if os.path.realpath(p or ".") != os.path.realpath(here)]
    sys.path.insert(0, str(root / "plugins" / "yanf" / "lib"))
    sys.path.insert(0, str(tests))
    os.chdir(root)
    from yanf import hooks  # noqa: E402 - from root's plugins, after the path is set

    rec = Recorder(Normaliser.for_run(root), tests)
    with rec.installed(hooks) as stack:
        suite = unittest.TestLoader().discover(start_dir=str(tests), top_level_dir=str(tests))
        rec.wrap_helpers(suite, stack)
        ids = sorted(_ids(suite))
        result = unittest.TestResult()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            suite.run(result)
    ledger = rec.ledger()
    ledger.run = {
        "tests": result.testsRun, "skipped": len(result.skipped),
        "expected_failures": len(result.expectedFailures),
        "unexpected_successes": len(result.unexpectedSuccesses),
        "failed": sorted({_test_id(t) for t, _ in result.failures + result.errors}),
    }
    return ids, ledger, sorted(rec.sites)


def _tests(suite):
    for t in suite:
        if isinstance(t, unittest.TestSuite):
            yield from _tests(t)
        else:
            yield t


def _ids(suite):
    return (t.id() for t in _tests(suite))


def _test_id(t):
    return t.test_case.id() if hasattr(t, "test_case") else t.id()


# ---------------------------------------------------------------------------
# Snapshots: what capture writes and check compares


class Snapshot:
    """A tree's ids, its live assert multiset (calls that ran; `dead` holds the rest, for reading
    only), its skip markers and its runtime ledger."""

    def __init__(self, header, ids, asserts, skips, ledger, dead=None):
        self.header, self.ids, self.asserts, self.skips, self.ledger = header, ids, asserts, skips, ledger
        self.dead = dead if dead is not None else collections.Counter()

    def write(self, outdir):
        out = Path(outdir)
        out.mkdir(parents=True, exist_ok=True)
        (out / "test_ids.txt").write_text(self.header + "\n" + "".join(f"{i}\n" for i in self.ids))
        lines = [self.header]
        lines += [f"skip\t{name}\t{n}" for name, n in sorted(self.skips.items())]
        lines += [f"assert\t{n}\t{loc}\t{_escape(src)}" for (loc, src), n in sorted(self.asserts.items())]
        lines += [f"dead\t{n}\t{loc}\t{_escape(src)}" for (loc, src), n in sorted(self.dead.items())]
        (out / "asserts.txt").write_text("\n".join(lines) + "\n")
        self.ledger.header = self.header
        (out / "cases.txt").write_text(self.ledger.dumps())

    @classmethod
    def read(cls, outdir):
        out = Path(outdir)
        id_lines = (out / "test_ids.txt").read_text().splitlines()
        header = id_lines[0] if id_lines and id_lines[0].startswith("#") else ""
        ids = [i for i in id_lines if i and not i.startswith("#")]
        asserts, dead, skips = collections.Counter(), collections.Counter(), collections.Counter()
        for line in (out / "asserts.txt").read_text().splitlines():
            parts = line.split("\t")
            if parts[0] == "skip":
                skips[parts[1]] = int(parts[2])
            elif parts[0] in ("assert", "dead"):
                (asserts if parts[0] == "assert" else dead)[(parts[2], _unescape(parts[3]))] = int(parts[1])
        ledger = Ledger.loads((out / "cases.txt").read_text())
        return cls(header, ids, asserts, skips, ledger, dead)


def _escape(s):
    return s.replace("\\", "\\\\").replace("\t", "\\t").replace("\n", "\\n")


def _unescape(s):
    return re.sub(r"\\(.)", lambda m: {"t": "\t", "n": "\n"}.get(m.group(1), m.group(1)), s)


def header(root, base=None):
    sha = base or _git_head(root) or "unknown"
    v = sys.version_info
    return f"# base {sha} python {v.major}.{v.minor}.{v.micro}"


def _git_head(root):
    p = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True)
    return p.stdout.strip() if p.returncode == 0 else None


def snapshot(root, base=None):
    """Run the suite under the recorder in a child process and return the tree's Snapshot."""
    root = Path(root).resolve()
    with tempfile.TemporaryDirectory(prefix="suite-ledger-") as d:
        out = Path(d) / "ledger.json"
        # A fixed hash seed: some hook reasons name the first item of a set of strings.
        env = {**os.environ, "PYTHONHASHSEED": "0"}
        p = subprocess.run([sys.executable, str(Path(__file__).resolve()), "_record", str(root), str(out)],
                           cwd=root, capture_output=True, text=True, env=env)
        if p.returncode != 0 or not out.exists():
            raise SystemExit(f"recording the suite failed:\n{p.stdout}\n{p.stderr}")
        data = json.loads(out.read_text())
    ledger = Ledger.loads(data["ledger"])
    ledger.kept = table_tests(root / "tests", ledger.defs)
    _, skips = scan_asserts(root / "tests")
    live, dead = live_asserts(root / "tests", [tuple(x) for x in data["sites"]])
    return Snapshot(header(root, base), data["ids"], live, skips, ledger, dead)


# ---------------------------------------------------------------------------
# The mapping


Line = collections.namedtuple("Line", "kind src sparams tgt tparams reason agent rule where loc source")


def parse_params(text):
    """`k=v, k2=v2` -> {k: value}, or None for `*`. Values are Python literals or bare text."""
    text = text.strip()
    if text == "*":
        return None
    out = {}
    if not text:
        return out
    for part in re.split(r",\s*(?=[A-Za-z_()][\w()]*=)", text):
        k, eq, v = part.partition("=")
        if not eq or not k.strip():
            raise ValueError(f"not k=v: {part!r}")
        v = v.strip()
        try:
            val = ast.literal_eval(v)
        except (ValueError, SyntaxError):
            val = v
        if k.strip() in out:
            raise ValueError(f"{k.strip()} given twice")
        out[k.strip()] = val
    return out


def _tokens(line):
    """Words, [bracket groups] and a trailing comment, quote-aware."""
    toks, i, n = [], 0, len(line)
    while i < n:
        c = line[i]
        if c.isspace():
            i += 1
        elif c == "#":
            toks.append(("comment", line[i + 1:].strip()))
            break
        elif c == "[":
            depth, j, quote = 0, i, None
            while j < n:
                ch = line[j]
                if quote:
                    if ch == "\\":
                        j += 1
                    elif ch == quote:
                        quote = None
                elif ch in "'\"":
                    quote = ch
                elif ch == "[":
                    depth += 1
                elif ch == "]":
                    depth -= 1
                    if depth == 0:
                        break
                j += 1
            if j >= n:
                raise ValueError("unclosed [")
            toks.append(("params", line[i + 1:j]))
            i = j + 1
        else:
            j = i
            while j < n and not line[j].isspace():
                j += 1
            toks.append(("word", line[i:j]))
            i = j
    return toks


def parse_mapping(text, name="mapping"):
    """Returns (lines, errors). See MAPPING_HEADER for the format."""
    lines, errors = [], []
    for no, raw in enumerate(text.splitlines(), 1):
        where = f"{name}:{no}"
        s = raw.strip()
        if not s or s.startswith("#"):
            continue
        try:
            if s.startswith("assert "):
                lines.append(_parse_assert_line(s, where))
            else:
                lines.append(_parse_map_line(s, where))
        except ValueError as e:
            errors.append(f"{where}: can't parse ({e}): {s}")
    return lines, errors


def _parse_assert_line(s, where):
    rest = s[len("assert "):].strip()
    loc, _, rest = rest.partition(" ")
    if "::" not in loc:
        raise ValueError("expected <file>::<qualname> after `assert`")
    for m in re.finditer(r"\s->\s", rest):
        left, right = rest[:m.start()].strip(), rest[m.end():].strip()
        tm = re.fullmatch(r"(\S+)(?:\s+#\s?(.*))?", right)
        if not tm:
            continue
        try:
            node = ast.parse(left, mode="eval").body
        except SyntaxError:
            continue
        return Line("assert", None, None, tm.group(1), None, (tm.group(2) or "").strip(), None, None, where,
                    loc, ast.unparse(node))
    raise ValueError("expected `assert <file>::<qualname> <source> -> <target id>`")


def _parse_map_line(s, where):
    toks = _tokens(s)
    comment = toks.pop()[1] if toks and toks[-1][0] == "comment" else ""
    kinds = [k for k, _ in toks]
    if kinds[:1] != ["word"] or "->" not in [v for _, v in toks]:
        raise ValueError("expected `<id> [params] -> <id> [params]`")
    arrow = [v for _, v in toks].index("->")
    left, right = toks[:arrow], toks[arrow + 1:]
    if not right or right[0][0] != "word" or len(left) > 2 or len(right) > 2 \
            or any(k != "params" for k, _ in left[1:] + right[1:]):
        raise ValueError("expected `<id> [params] -> <id> [params]`")
    src, tgt = left[0][1], right[0][1]
    sparams = parse_params(left[1][1]) if len(left) == 2 else {}
    tparams = parse_params(right[1][1]) if len(right) == 2 else {}
    if len(left) == 1:
        if tparams is None:
            raise ValueError("`*` only on a caller-drop line")
        if comment.startswith("caller-drop"):
            raise ValueError("a caller-drop line selects source cases with [..] or [*]")
        return Line("id", src, {}, tgt, tparams, comment, None, None, where, None, None)
    m = re.fullmatch(r"caller-drop\s+(\S+):\s+(.+)", comment)
    if not m:
        raise ValueError("a line with source [params] is a caller-drop line: `# caller-drop <agent>: <rule>`")
    return Line("drop", src, sparams, tgt, tparams, comment, m.group(1), m.group(2).strip(), where, None, None)


def read_mapping(condensed_dir):
    lines, errors = [], []
    d = Path(condensed_dir)
    for f in sorted(d.glob("*.txt")) if d.is_dir() else []:
        ls, es = parse_mapping(f.read_text(), f"tests/condensed/{f.name}")
        lines += ls
        errors += es
    return lines, errors


# ---------------------------------------------------------------------------
# The check


def _params_of(norm, given):
    return {} if given is None else dict(norm.params(given))


def _covers(have, want):
    """A case with params `have` holds a case with params `want` (every wanted k=v is there)."""
    h = dict(have)
    return all(h.get(k, _MISSING) == v for k, v in want.items())


_MISSING = object()


def _kept(tid, tables=None, defs=None):
    """Why R11 keeps `tid` explicit, or None. `tables` is the baseline's {id: why} of table tests;
    `defs` its {id: file::qualname}, so a test a subclass inherits is kept as its defining class's."""
    for p in KEPT:
        if fnmatch.fnmatchcase(tid, p):
            return f"matches {p}"
    d = (defs or {}).get(tid, "")
    fname, _, qual = d.partition("::")
    if fname.endswith(".py") and qual:
        defined = f"{fname[:-3]}.{qual}"
        for p in KEPT:
            if defined != tid and fnmatch.fnmatchcase(defined, p):
                return f"defined as {defined}, which matches {p}"
    return (tables or {}).get(tid)


def compare(base, cur, lines, norm=None, stray=False):
    """Every finding from comparing Snapshot `cur` with Snapshot `base` under mapping `lines`."""
    norm = norm or Normaliser()
    findings = []
    base_ids, cur_ids = set(base.ids), set(cur.ids)
    idl = [ln for ln in lines if ln.kind == "id"]
    drops = [ln for ln in lines if ln.kind == "drop"]
    helpers = [ln for ln in lines if ln.kind == "assert"]

    cur_cases_by_test = collections.defaultdict(list)
    for (tid, params), c in cur.ledger.cases.items():
        cur_cases_by_test[tid].append((params, c))
    base_cases_by_test = collections.defaultdict(list)
    for (tid, params), c in base.ledger.cases.items():
        base_cases_by_test[tid].append((params, c))

    # -- rule 1: ids ------------------------------------------------------------
    mapped = {}
    for ln in idl:
        if ln.src in mapped:
            findings.append(f"rule 1: {ln.where}: {ln.src} is mapped twice (also {mapped[ln.src].where})")
            continue
        mapped[ln.src] = ln
    drop_keys = {}
    for ln in drops:
        key = (ln.src, None if ln.sparams is None else norm.params(ln.sparams))
        if key in drop_keys:
            findings.append(f"rule 1: {ln.where}: {ln.src} {_fmt_sel(ln.sparams)} is mapped twice "
                            f"(also {drop_keys[key].where})")
        drop_keys[key] = ln
        if ln.src in mapped:
            findings.append(f"rule 1: {ln.where}: {ln.src} has an id-level line ({mapped[ln.src].where}) "
                            "and a caller-drop line")
    for tid in sorted(base_ids - cur_ids):
        if tid not in mapped:
            findings.append(f"rule 1: {tid} is no longer discovered and has no mapping line")
    for ln in idl + drops:
        if ln.src not in base_ids:
            findings.append(f"rule 1: {ln.where}: {ln.src} is not a baseline test id")
    for ln in idl:
        if ln.src in cur_ids:
            findings.append(f"rule 1: {ln.where}: {ln.src} is mapped as removed or merged but still exists")
    for ln in idl + drops + helpers:
        if ln.tgt not in cur_ids:
            findings.append(f"rule 1: {ln.where}: target {ln.tgt} is not a discovered test id")
        elif ln.tparams:
            want = _params_of(norm, ln.tparams)
            if not any(_covers(p, want) for p, _ in cur_cases_by_test[ln.tgt]):
                findings.append(f"rule 1: {ln.where}: no subTest of {ln.tgt} has {_fmt_sel(ln.tparams)}")

    # -- rule 5: refusals -------------------------------------------------------
    kept = base.ledger.kept
    for ln in idl:
        for end, tid in (("source", ln.src), ("target", ln.tgt)):
            why = _kept(tid, kept, base.ledger.defs)
            if why:
                findings.append(f"refused: {ln.where}: {end} {tid} is kept explicit by R11 ({why}); "
                                "it can't be removed or merged")
    for ln in drops:
        why = _kept(ln.src, kept, base.ledger.defs)
        if why and ln.tgt != ln.src:
            findings.append(f"refused: {ln.where}: {ln.src} is kept explicit by R11 ({why}); its cases stay "
                            "under its own id")
        want = _params_of(norm, ln.sparams)
        sources = [(p, c) for p, c in base_cases_by_test[ln.src] if _covers(p, want)]
        if not sources and ln.src in base_ids:
            findings.append(f"rule 1: {ln.where}: no baseline case of {ln.src} has {_fmt_sel(ln.sparams)}")
        caller = _caller(ln.agent)
        for p, c in sources:
            if caller is _MISSING or caller not in c.agents:
                findings.append(f"refused: {ln.where}: `caller-drop {ln.agent}` names no caller of {ln.src} "
                                f"{_fmt_params(p)} (its callers: {', '.join(map(repr, sorted(c.agents, key=repr)))})")
            if c.ran & set(CALLER_RULES):
                findings.append(f"refused: {ln.where}: {ln.src} {_fmt_params(p)} ran "
                                f"{', '.join(sorted(c.ran))}, which reads the caller; keep every caller")
    by_rule = collections.defaultdict(list)
    for ln in drops:
        by_rule[ln.rule].append(ln)
    for rule, rls in sorted(by_rule.items()):
        # One input run under both callers: group the rule's cases by their params without the keys
        # its lines select callers by (e.g. `agent`), and look for a group with two callers.
        ids = {ln.src for ln in rls} | {ln.tgt for ln in rls}
        keys = {k for ln in rls for sel in (ln.sparams, ln.tparams) if sel for k in sel}
        callers = collections.defaultdict(set)
        for tid in ids:
            for p, c in cur_cases_by_test[tid]:
                callers[(tid, tuple(kv for kv in p if kv[0] not in keys))] |= c.agents
        if not any(len(a) >= 2 for a in callers.values()):
            findings.append(f"refused: caller-drop lines for rule {rule!r} ({', '.join(ln.where for ln in rls)}) "
                            "leave it no case run under both callers")
    if stray:
        findings.append("refused: tests/condensed.txt exists; mappings live only in tests/condensed/")

    # -- rule 2: cases ------------------------------------------------------------
    # A baseline case is matched only by current cases of its own id, or of the id its id-level
    # line names, whose params hold all of its params (plus the line's). Every entry the test body
    # made, and every caller it ran under, must still be there. Setup checks (setUp/tearDown and
    # class or module fixtures) may move to any fixture, e.g. a cached template.
    helper_sites = {(ln.loc, ln.source) for ln in helpers}
    fixture_seen = {(e[0], e[1]) for c in cur.ledger.cases.values() for e in c.fixture}

    def candidates(tid, params):
        want = dict(params)
        out = [c for p, c in cur_cases_by_test.get(tid, ()) if _covers(p, want)]
        ln = mapped.get(tid)
        if ln is not None and not _kept(tid, kept, base.ledger.defs):
            want.update(_params_of(norm, ln.tparams))
            out += [c for p, c in cur_cases_by_test.get(ln.tgt, ()) if _covers(p, want)]
        return out

    for (tid, params), c in sorted(base.ledger.cases.items()):
        cands = candidates(tid, params)
        have = {(e[0], e[1]) for k in cands for e in k.entries | k.fixture}
        lost = [e for e in sorted(c.entries) if (e[0], e[1]) not in have]
        lost += [e for e in sorted(c.fixture) if (e[0], e[1]) not in have and (e[0], e[1]) not in fixture_seen]
        if not cands and not c.entries and not c.fixture:
            lost.append(("(case)", "", "", ""))
        callers = set().union(*(k.agents for k in cands)) if cands else set()
        lost += [("(caller)", a, "", "") for a in sorted(c.agents - callers, key=repr)]
        lost = [e for e in lost if not _dropped_ok(tid, params, c, e, drops, cur_cases_by_test, norm,
                                                   helper_sites)]
        for e in lost:
            if e[0] == "(caller)":
                findings.append(f"rule 2: {tid} {_fmt_params(params)}: caller {e[1]!r} no longer runs")
                continue
            what = "the case" if e[0] == "(case)" else f"{e[0]}{e[1]}"
            findings.append(f"rule 2: {tid} {_fmt_params(params)}: {what} is no longer seen")

    # -- rule 3: the assert multiset -------------------------------------------------
    mapped_defs = set()
    for tid in set(mapped) | {ln.src for ln in drops}:
        d = base.ledger.defs.get(tid)
        if d:
            mapped_defs.add(d)
    # Calls that ran (an assert left in code nothing runs doesn't count), and, so a failure-path
    # check like `self.fail(...)` can't be deleted unseen, all calls in the source as well.
    reported = set()
    for kind, b, c in (("", base.asserts, cur.asserts),
                       (" from the source", base.asserts + base.dead, cur.asserts + cur.dead)):
        by_src_base, by_src_cur = collections.Counter(), collections.Counter()
        for (loc, src), n in b.items():
            by_src_base[src] += n
        for (loc, src), n in c.items():
            by_src_cur[src] += n
        for src in sorted(by_src_base):
            deficit = by_src_base[src] - by_src_cur.get(src, 0)
            if deficit <= 0 or src in reported:
                continue
            allowed = sum(n for (loc, s), n in b.items() if s == src
                          and (_in_mapped_test(loc, mapped_defs) or (loc, s) in helper_sites))
            if deficit > allowed:
                reported.add(src)
                locs = sorted(loc for (loc, s) in b if s == src)
                findings.append(f"rule 3: {src} lost {deficit - allowed} of {by_src_base[src]}{kind} "
                                f"(in {', '.join(locs)}) outside mapped tests")
    for ln in helpers:
        if (ln.loc, ln.source) not in base.asserts + base.dead:
            findings.append(f"rule 3: {ln.where}: {ln.loc} has no baseline assert {ln.source}")
        if ln.tgt in cur_ids and not any(e[3] == ln.source for _, c in cur_cases_by_test[ln.tgt]
                                         for e in c.entries | c.fixture):
            findings.append(f"rule 3: {ln.where}: {ln.tgt} no longer calls {ln.source}")

    # -- rule 4: skips ----------------------------------------------------------------
    for name in SKIP_NAMES:
        if cur.skips.get(name, 0) > base.skips.get(name, 0):
            findings.append(f"rule 4: `{name}` appears {cur.skips[name]} times in tests/*.py "
                            f"(baseline {base.skips.get(name, 0)})")
    for k in ("skipped", "expected_failures", "unexpected_successes"):
        if cur.ledger.run.get(k, 0) > base.ledger.run.get(k, 0):
            findings.append(f"rule 4: {cur.ledger.run[k]} tests {k.replace('_', ' ')} at runtime "
                            f"(baseline {base.ledger.run.get(k, 0)})")
    for tid in cur.ledger.run.get("failed", []):
        findings.append(f"failed: {tid} fails or errors in the current tree")
    return findings


def _dropped_ok(tid, params, case, entry, drops, cur_cases_by_test, norm, helper_sites):
    """Is a lost entry of baseline case (tid, params) covered by a caller-drop line?"""
    for ln in drops:
        if ln.src != tid:
            continue
        sel = _params_of(norm, ln.sparams)
        if not _covers(params, sel):
            continue
        target = {k: v for k, v in params if k not in sel}
        target.update(_params_of(norm, ln.tparams))
        tcases = [c for p, c in cur_cases_by_test.get(ln.tgt, ()) if _covers(p, target)]
        if not tcases or case.ran & set(CALLER_RULES):
            continue
        remaining = set().union(*(c.agents for c in tcases))
        if not remaining or not (set(case.agents) - remaining):
            continue
        if entry[0] == "(caller)":
            if entry[1] == _caller(ln.agent) and entry[1] in set(case.agents) - remaining:
                return True
            continue
        if entry[0] == "(case)":
            return True
        if any((e[0], e[1]) == (entry[0], entry[1]) for c in tcases for e in c.entries):
            return True
        if (entry[2], entry[3]) in helper_sites:
            return True
    return False


def _caller(name):
    """The agent_type a caller-drop comment names (a full name or a CALLERS short name), or _MISSING."""
    if name in CALLERS:
        return CALLERS[name]
    return name if ":" in name else _MISSING


def _in_mapped_test(loc, mapped_defs):
    for d in mapped_defs:
        if loc == d or loc.startswith(d + "."):
            return True
    return False


def _fmt_params(params):
    return "[" + ", ".join(f"{k}={v}" for k, v in params) + "]"


def _fmt_sel(sel):
    return "[*]" if sel is None else "[" + ", ".join(f"{k}={v!r}" for k, v in sel.items()) + "]"


# ---------------------------------------------------------------------------
# mutate


_RUN = r"""
import json, sys, unittest
names = json.loads(sys.argv[1])
loader = unittest.TestLoader()
suite = loader.loadTestsFromNames(names) if names else loader.discover(".", top_level_dir=".")
result = unittest.TestResult()
suite.run(result)
def tid(t):
    return t.test_case.id() if hasattr(t, "test_case") else t.id()
print(json.dumps({"run": result.testsRun,
                  "failed": sorted({tid(t) for t, _ in result.failures + result.errors})}))
"""


def mutate(root, file, old, new, tests, out=print):
    """Returns 0 when a test failed under the mutation, 1 when all passed. Raises ValueError when
    the mutation can't be applied. The real tree is only read."""
    root = Path(root).resolve()
    rel = Path(file)
    if rel.is_absolute():
        rel = rel.resolve().relative_to(root)
    if rel.parts[:1] != ("plugins",) or ".." in rel.parts:
        raise ValueError(f"{file}: mutate only changes files under plugins/")
    text = (root / rel).read_text()
    if text.count(old) != 1:
        raise ValueError(f"{file}: OLD occurs {text.count(old)} times; it must occur exactly once")
    with tempfile.TemporaryDirectory(prefix="yanf-mutate-") as d:
        copy = Path(d) / "repo"
        def ignore(d, names):
            left_out = {"__pycache__"} & set(names)
            if Path(d) == root:
                left_out |= {".git"} & set(names)
            elif Path(d) == root / ".yanf":
                left_out |= {"worktrees", "cache"} & set(names)
            return left_out

        shutil.copytree(root, copy, symlinks=True, ignore=ignore)
        # A fresh repository, so tests that need a work tree run, and nothing reaches the real .git.
        subprocess.run(["git", "init", "-q", str(copy)], capture_output=True)
        (copy / rel).write_text(text.replace(old, new, 1))
        p = subprocess.run([sys.executable, "-c", _RUN, json.dumps(list(tests))], cwd=copy / "tests",
                           capture_output=True, text=True)
        try:
            res = json.loads(p.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            raise ValueError(f"the test run didn't report:\n{p.stdout}\n{p.stderr}") from None
    for tid in res["failed"]:
        out(f"FAILED {tid}")
    out(f"{len(res['failed'])} of {res['run']} tests failed under the mutation"
        + (" (caught)" if res["failed"] else " (not caught)"))
    return 0 if res["failed"] else 1


# ---------------------------------------------------------------------------
# CLI


def main(argv=None):
    ap = argparse.ArgumentParser(prog="suite_ledger.py", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("capture", help="write test_ids.txt, asserts.txt and cases.txt to OUTDIR")
    c.add_argument("outdir")
    c.add_argument("--root", default=str(DEFAULT_ROOT))
    c.add_argument("--base", help="the sha to name in the header (default: the root's HEAD)")
    k = sub.add_parser("check", help="compare the tree with tests/baseline/ and tests/condensed/")
    k.add_argument("--root", default=str(DEFAULT_ROOT))
    m = sub.add_parser("mutate", help="run tests against one change to a file under plugins/ in a copy")
    m.add_argument("file")
    m.add_argument("old")
    m.add_argument("new")
    m.add_argument("tests", nargs="*")
    m.add_argument("--root", default=str(DEFAULT_ROOT))
    r = sub.add_parser("_record")  # internal: the child process that runs the suite
    r.add_argument("root")
    r.add_argument("out")
    a = ap.parse_args(argv)

    if a.cmd == "_record":
        ids, ledger, sites = record(a.root)
        Path(a.out).write_text(json.dumps({"ids": ids, "ledger": ledger.dumps(), "sites": sites}))
        return 0
    if a.cmd == "capture":
        snap = snapshot(a.root, a.base)
        snap.write(a.outdir)
        print(f"{len(snap.ids)} ids, {sum(snap.asserts.values())} assert calls, "
              f"{len(snap.ledger.cases)} cases -> {a.outdir}")
        if snap.ledger.run.get("failed"):
            print("warning: failing tests: " + ", ".join(snap.ledger.run["failed"]))
        return 0
    if a.cmd == "check":
        root = Path(a.root).resolve()
        base = Snapshot.read(root / "tests" / "baseline")
        lines, errors = read_mapping(root / "tests" / "condensed")
        cur = snapshot(root)
        bv, cv = base.header.rsplit(" ", 1)[-1], cur.header.rsplit(" ", 1)[-1]
        if bv.rsplit(".", 1)[0] != cv.rsplit(".", 1)[0]:
            print(f"note: baseline recorded on Python {bv}, this run is {cv}; argument text may differ")
        findings = errors + compare(base, cur, lines, Normaliser.for_run(root),
                                    stray=(root / "tests" / "condensed.txt").exists())
        for f in findings:
            print(f)
        print(f"{len(findings)} finding(s); {len(cur.ids)} tests now, {len(base.ids)} in the baseline")
        return 1 if findings else 0
    if a.cmd == "mutate":
        try:
            return mutate(a.root, a.file, a.old, a.new, a.tests)
        except ValueError as e:
            print(f"error: {e}", file=sys.stderr)
            return 2
    return 2


if __name__ == "__main__":
    sys.exit(main())
