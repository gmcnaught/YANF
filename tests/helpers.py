"""Shared test helpers: run yanf in-process against a temporary project."""

import contextlib
import functools
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
LIB = REPO / "plugins" / "yanf" / "lib"
BIN = REPO / "plugins" / "yanf" / "bin" / "yanf"
sys.path.insert(0, str(LIB))

from yanf import cli  # noqa: E402

FILLED_PRD = {
    "Summary": "Add password login.",
    "Problem": "Users can't sign in.",
    "Users": "Registered users.",
    "Requirements": "Email and password; sessions expire after 24 hours.",
    "Acceptance Criteria": "- [ ] Valid credentials create a session\n- [ ] Invalid credentials are rejected",
    "Failure Behavior": "An expired session redirects to the login page.",
    "Verification Plan": "Unit tests, plus an end-to-end test that a stranger can't reach /account.",
    "Out of Scope": "Single sign-on.",
    "Open Questions": "None",
}


def fill_sections_in(p, sections):
    """Replace each named section's placeholder in the artifact at `p` with text."""
    s = p.read_text()
    for name, text in sections.items():
        s = re.sub(
            r"(## " + re.escape(name) + r"\n)(<!--.*?-->\n)?(- \[ \]\n)?",
            lambda m: m.group(1) + text + "\n",
            s,
            flags=re.S,
        )
    p.write_text(s)


class ProjectTest(unittest.TestCase):
    """Each test gets a fresh project directory with yanf initialized."""

    init = True

    def setUp(self):
        # Resolved, as git and the engine report paths: the temp dir may be reached through a
        # symlink (macOS's default TMPDIR is one). test_tmpdir_symlink fails without it.
        self.tmp = Path(tempfile.mkdtemp(prefix="yanf-test-")).resolve()
        self._env = {k: os.environ.get(k) for k in ("YANF_ACTOR", "YANF_NOW", "YANF_ROOT")}
        os.environ["YANF_ACTOR"] = "Test Person"
        os.environ.pop("YANF_NOW", None)
        os.environ.pop("YANF_ROOT", None)
        if self.init:
            self.ok("init")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    # -- running commands ---------------------------------------------------

    def y(self, *argv):
        """Run a command; return (exit_code, parsed JSON)."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main([*argv, "--json", "--root", str(self.tmp)])
        text = out.getvalue()
        try:
            return code, json.loads(text)
        except ValueError:
            self.fail(f"not JSON from {argv}: {text!r} {err.getvalue()!r}")

    def ok(self, *argv):
        code, res = self.y(*argv)
        self.assertEqual(code, 0, f"{argv} failed: {res['errors']}")
        self.assertTrue(res["ok"])
        return res["data"]

    def fails(self, *argv, code=1, error=None):
        got, res = self.y(*argv)
        self.assertEqual(got, code, f"{argv}: expected exit {code}, got {got}: {res}")
        self.assertFalse(res["ok"])
        if error:
            self.assertIn(error, [e["code"] for e in res["errors"]], res["errors"])
        return res

    # -- editing artifacts --------------------------------------------------

    def fill_sections(self, rel, sections):
        fill_sections_in(self.tmp / rel, sections)

    def fill_task(self, task_id, epic):
        self.fill_sections(f".yanf/epics/{epic}/{task_id}.md",
                           {"Description": "Build it.", "Acceptance Criteria": "- [ ] It works"})

    def approved_prd(self, name="login"):
        self.ok("new", "prd", name)
        self.fill_sections(f".yanf/prds/{name}.md", FILLED_PRD)
        self.ok("advance", f"prd/{name}", "in-review")
        self.ok("gate", "approve", f"prd/{name}")

    def set_feedback(self, body):
        cfg = self.tmp / "yanf.toml"
        s = cfg.read_text()
        s = s.replace("[feedback]\nbudget_seconds = 120\n", "[feedback]\nbudget_seconds = 120\n" + body + "\n", 1)
        cfg.write_text(s)

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.tmp, check=True, capture_output=True)

    # -- templates ------------------------------------------------------------

    def use_template(self, template):
        """Make this test's project a copy of a template; return self.tmp.

        `template` is a template dir, or a build function to build one with
        class_template(type(self), build). The template's `project/` replaces
        self.tmp's contents. Each other entry is copied next to it as
        `<self.tmp>-<name>` and removed after the test; `origin.git` becomes
        self.origin. Absolute paths the copy carries (the origin URL, worktree
        links, anything else) are repointed at the copies. If this fails, the
        test's dirs and environment are cleaned up before the error is raised,
        since unittest skips tearDown after a failed setUp.
        """
        try:
            path = Path(class_template(type(self), template) if callable(template) else template)
            self._copy_template(path)
        except BaseException:
            ProjectTest.tearDown(self)
            raise
        return self.tmp

    def _copy_template(self, path):
        for child in list(self.tmp.iterdir()):
            if child.is_dir() and not child.is_symlink():
                shutil.rmtree(child)
            else:
                child.unlink()
        moves = {}
        for entry in sorted(path.iterdir()):
            if entry.name == TEMPLATE_PROJECT:
                dest = self.tmp
            else:
                dest = self.tmp.with_name(f"{self.tmp.name}-{entry.name}")
                self.addCleanup(shutil.rmtree, dest, True)
            shutil.copytree(entry, dest, symlinks=True, dirs_exist_ok=True)
            moves[entry.name] = dest
        _repoint(path, moves)
        if TEMPLATE_ORIGIN in moves:
            self.origin = moves[TEMPLATE_ORIGIN]


# -- cached project templates ------------------------------------------------------
#
# A template is a temp dir (yanf-test-tpl-*) built once per class or module and
# copied into each test with ProjectTest.use_template. The project lives in its
# `project/`; other top-level entries, such as the bare `origin.git/`, sit
# beside it. Templates are read-only: tests change only their copies.

TEMPLATE_PROJECT = "project"
TEMPLATE_ORIGIN = "origin.git"
GIT_IDENTITY = ("T", "t@example.com")
_ENV_KEYS = ("YANF_ACTOR", "YANF_NOW", "YANF_ROOT")


class TemplateBuildError(Exception):
    """A template build failed. The message names the failing step."""


@contextlib.contextmanager
def _project_env():
    """The environment ProjectTest.setUp gives a test, restored afterwards."""
    saved = {k: os.environ.get(k) for k in _ENV_KEYS}
    os.environ["YANF_ACTOR"] = "Test Person"
    os.environ.pop("YANF_NOW", None)
    os.environ.pop("YANF_ROOT", None)
    try:
        yield
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def run_yanf(root, *argv):
    """Run a yanf command in-process against `root`; return its data or raise TemplateBuildError."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main([*argv, "--json", "--root", str(root)])
    try:
        res = json.loads(out.getvalue())
    except ValueError:
        res = {"ok": False, "errors": [out.getvalue(), err.getvalue()]}
    if code != 0 or not res.get("ok"):
        raise TemplateBuildError(f"`yanf {' '.join(argv)}` exited {code}: {res.get('errors')}")
    return res["data"]


def _run_git(cwd, *args):
    p = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if p.returncode != 0:
        raise TemplateBuildError(f"`git {' '.join(args)}` exited {p.returncode}: {(p.stderr or p.stdout).strip()}")
    return p.stdout


def template_project(path):
    """The project dir inside a template dir."""
    return Path(path) / TEMPLATE_PROJECT


# Build steps. Each takes the template dir and adds to what earlier steps made.

def init_project(path):
    """`yanf init` in the template's project."""
    root = template_project(path)
    root.mkdir(exist_ok=True)
    run_yanf(root, "init")


def approve_prd(path):
    """An approved PRD `login`, filled with FILLED_PRD (as ProjectTest.approved_prd)."""
    root = template_project(path)
    run_yanf(root, "new", "prd", "login")
    fill_sections_in(root / ".yanf/prds/login.md", FILLED_PRD)
    run_yanf(root, "advance", "prd/login", "in-review")
    run_yanf(root, "gate", "approve", "prd/login")


def commit_all(path):
    """A git repo on `main` with everything committed once, by a fixed identity set in its config."""
    root = template_project(path)
    _run_git(root, "init", "-q", "-b", "main")
    name, email = GIT_IDENTITY
    with open(root / ".git" / "config", "a", encoding="utf-8") as f:
        f.write(f"[user]\n\tname = {name}\n\temail = {email}\n[commit]\n\tgpgsign = false\n")
    _run_git(root, "add", "-A")
    _run_git(root, "commit", "-q", "-m", "template")


def add_origin(path):
    """A bare `origin` holding `main`, which tracks it."""
    root, origin = template_project(path), Path(path) / TEMPLATE_ORIGIN
    _run_git(path, "init", "-q", "--bare", str(origin))
    with open(root / ".git" / "config", "a", encoding="utf-8") as f:
        f.write(f'[remote "origin"]\n\turl = {origin}\n\tfetch = +refs/heads/*:refs/remotes/origin/*\n')
    _run_git(root, "push", "-q", "-u", "origin", "main")


def template_steps(*steps):
    """A build function that runs `steps` in order. A failure names its step."""

    def build(path):
        for step in steps:
            try:
                step(path)
            except Exception as e:
                raise TemplateBuildError(f"template step {step.__name__} failed: {type(e).__name__}: {e}") from e

    build.__name__ = "+".join(step.__name__ for step in steps)
    build.__module__ = sys._getframe(1).f_globals.get("__name__", __name__)  # where it's declared
    build.steps = steps
    return build


PROJECT_TEMPLATE = template_steps(init_project)
PRD_TEMPLATE = template_steps(init_project, approve_prd)
GIT_TEMPLATE = template_steps(init_project, approve_prd, commit_all)
ORIGIN_TEMPLATE = template_steps(init_project, approve_prd, commit_all, add_origin)


_MODULE_TEMPLATES = {}  # build -> template path (or failure), for the module being run
_CARRIERS = {}  # template path -> files and symlinks in it that carry its absolute path


def class_template(cls, build):
    """Build a template once for `cls` and return its path; it's removed after the class.

    Call it from setUpClass, or from setUp so that a failed build makes every
    test in the class report the error (the build runs once either way). In a
    ProjectTest's setUp, prefer self.use_template(build), which also cleans up
    the test's own dirs when the build fails.
    """
    memo = cls.__dict__.get("_yanf_templates")
    if memo is None:
        memo = {}
        type.__setattr__(cls, "_yanf_templates", memo)
    return _template(memo, build, cls.addClassCleanup, cls.__qualname__, cls)


def module_template(build):
    """Build a template once for the running module and return its path; it's removed after the module.

    Call it from setUpModule, setUpClass or a test, never at import time:
    unittest runs module cleanups when the current module's tests finish.
    """
    return _template(_MODULE_TEMPLATES, build, unittest.addModuleCleanup, "module")


def _template(memo, build, add_cleanup, owner, cls=None):
    got = memo.get(build)
    if isinstance(got, TemplateBuildError):
        raise TemplateBuildError(*got.args)  # a fresh instance each time, so tracebacks don't grow
    if got is not None:
        return got
    path = Path(tempfile.mkdtemp(prefix="yanf-test-tpl-")).resolve()  # as ProjectTest.setUp
    scope = _GUARD.template_scope(cls)
    add_cleanup(_drop_template, memo, build, path, scope)
    try:
        with _project_env():
            _GUARD.build_template(build, path, scope)
    except Exception as e:
        shutil.rmtree(path, ignore_errors=True)
        name = getattr(build, "__name__", repr(build))
        memo[build] = TemplateBuildError(f"building template {name} for {owner} failed: {e}")
        raise TemplateBuildError(*memo[build].args) from e
    memo[build] = path
    return path


def _drop_template(memo, build, path, scope=None):
    memo.pop(build, None)
    _GUARD.template_dropped(build, scope)
    _CARRIERS.pop(str(path), None)
    shutil.rmtree(path, ignore_errors=True)


def _variants(path):
    return {os.fsencode(path), os.fsencode(Path(path).resolve())}


def _carriers(template):
    """Relative paths of the template's files and symlinks that contain its absolute path."""
    key = str(template)
    if key not in _CARRIERS:
        needles = _variants(template)
        found = []
        for dirpath, dirnames, filenames in os.walk(template):
            for name in dirnames + filenames:
                p = os.path.join(dirpath, name)
                if os.path.islink(p):
                    data = os.fsencode(os.readlink(p))
                elif name in filenames:
                    with open(p, "rb") as f:
                        data = f.read()
                else:
                    continue
                if any(n in data for n in needles):
                    found.append(os.path.relpath(p, template))
        _CARRIERS[key] = found
    return _CARRIERS[key]


def _repoint(template, moves):
    """Rewrite the template's absolute paths in a copy: `moves` maps each entry name to its copy."""
    pairs = set()
    for name, dest in moves.items():
        src = template / name
        pairs.add((os.fsencode(src), os.fsencode(dest)))
        pairs.add((os.fsencode(src.resolve()), os.fsencode(Path(dest).resolve())))
    pairs = sorted(pairs, key=lambda pair: -len(pair[0]))
    for rel in _carriers(template):
        top, _, rest = rel.partition(os.sep)
        p = Path(moves[top], rest) if rest else Path(moves[top])
        if p.is_symlink():
            data = os.fsencode(os.readlink(p))
        else:
            data = p.read_bytes()
        for old, new in pairs:
            data = data.replace(old, new)
        if p.is_symlink():
            p.unlink()
            os.symlink(os.fsdecode(data), p)
        else:
            p.write_bytes(data)


def fresh_raise(exc_type, *args):
    """A mock side_effect that raises a new exc_type(*args) on every call.

    Raising one shared instance again and again grows its traceback each time.
    """

    def side_effect(*_args, **_kwargs):
        raise exc_type(*args)

    return side_effect


# -- subprocess guard (PRD R9) -------------------------------------------------------
#
# Importing this module wraps subprocess.Popen.__init__ to count the subprocesses
# each test starts (setUp, body, tearDown and cleanups; not class or module
# fixtures), and unittest.TestCase.run to fail a test that starts more than its
# limit. It only counts: every subprocess starts as it would without it. A test
# that replaces subprocess.run or subprocess.Popen with a mock starts no real
# Popen, so its mock calls aren't counted. There is no switch to turn it off.
#
# A cached template's build is shared by the tests after it, so charging it to
# the test that happens to trigger it would make counts depend on test order.
# Instead the first build of a declared template in its scope (the running
# test's class or module) is counted on its own, against a limit of its own:
# SUBPROCESS_LIMIT, or a `template:<name>` entry in SUBPROCESS_ALLOWANCE. Over
# it, the build fails, naming the template. A declared template is one bound
# at module level (directly, or in a module-level dict, list or tuple) in the
# tests/ module that defines it, before that module's first test runs; its
# name is that binding, e.g. `test_forge_drivers.BUILD`. Any other build (a key
# made in a test, a lambda, a rebuild of a key already built in its scope, a
# class that isn't the running test's) is charged to the running test.

SUBPROCESS_LIMIT = 100

#: Tests (by id) and template builds (by `template:<name>`) that may start more than
#: SUBPROCESS_LIMIT subprocesses -> (limit, reason). No template build needs one today (the
#: largest, test_forge_open.BUILD, starts 76).
#: Each limit is about 10% over the count measured when the guard landed (the count in the
#: reason), rounded up to a multiple of 10, so real growth still fails. The counts don't depend
#: on test order: a test counts the same alone, in reverse or in the full run. Frozen (R9): an
#: entry may be removed or its limit lowered, but a new id or a higher limit needs a person's
#: approval; test_subprocess_guard pins both.
SUBPROCESS_ALLOWANCE = {
    # The hook tables (R11 keeps them whole): hooks.handle runs git for each case.
    "test_hooks_gitconfig.FailClosedConfigTest.test_push_check_error_denies_config_commands": (
        860, "every DENIED config command through hooks.handle with the push check failing (776)"),
    "test_hooks_push.FailClosedTest.test_hook_runs_no_git": (
        860, "the unpatched pass runs every push case through hooks.handle with real git (774)"),
    "test_hooks_push.NoBaseBranchTest.test_hook_runs_no_git": (
        860, "the unpatched pass runs every push case through hooks.handle with real git (774)"),
    "test_hooks_gitconfig.FailClosedConfigTest.test_hook_runs_no_subprocess": (
        680, "the unpatched pass runs every config case through hooks.handle with real git (618)"),
    "test_hooks_push.AllowListTest.test_denied_pushes_show_the_allowed_form": (
        510, "every DENIED_PUSH case through hooks.handle, which runs git for each (462)"),
    "test_hooks_gitconfig.ConfigBashTest.test_denied_with_the_rule_and_the_allowed_form": (
        350, "every DENIED and DENIED_FILES_NO_GIT case through hooks.handle (318)"),
    "test_hooks_gitconfig.ConfigBashTest.test_allowed": (
        330, "every ALLOWED config command through hooks.handle, which runs git for each (300)"),
    "test_hooks_push.AllowListTest.test_allowed": (
        210, "every ALLOWED command through hooks.handle, which runs git for each (189)"),
    "test_hooks_push.NoBaseBranchTest.test_allowed_push_needs_the_base_branch_set": (
        210, "every ALLOWED command through hooks.handle without a base branch (189)"),
    "test_hooks_push.AllowListTest.test_fallback_denies_and_says_how_to_get_around_it": (
        140, "every DENIED_FALLBACK case through hooks.handle (123)"),
    "test_hooks_evidence.EvidenceHookTest.test_shell_writes_denied": (
        210, "each shell write to the evidence files through hooks.handle (186)"),
    # Real git against a bare origin, plus the gh/glab doubles.
    "test_forge_restack.RestackMergeOptionsTest.test_merge_options_dont_change_the_merges": (
        300, "a full restack of a fresh chain for each of four merge options (268)"),
    "test_forge_restack.RestackChainTest.test_restacks_the_chain": (
        150, "one full restack of the chain on GitHub and again on GitLab (130)"),
    "test_forge_drivers.StatusTest.test_ci": (
        150, "every CI rollup case through the gh and glab doubles (136)"),
    "test_forge_open.NativeGitHubTest.test_an_ancestor_without_a_verified_commit_proceeds_only_when_on_origin": (
        130, "forge open with real git for each way an ancestor lacks a verified commit (115)"),
}


class _SubprocessGuard:
    """The count for the test now running, the shared count, and the limits to check against."""

    def __init__(self, allowance):
        self.allowance = allowance
        self.test = None  # the id of the test now running; None in shared fixtures
        self.case = None  # the test now running
        self.count = 0  # subprocesses that test has started
        self.shared = 0  # subprocesses started outside any test: fixtures and template builds
        self.popen_init = self.run = None  # the installed wrappers
        self.declared = {}  # id(template) -> (template, name), bound at module level in tests/
        self.scanned = set()  # modules looked at; the tests/ ones have their bindings in `declared`
        self.modules_seen = 0
        self.built = set()  # (scope, template): first builds done in a scope that is still live

    def limit(self, test_id):
        entry = self.allowance.get(test_id)
        return SUBPROCESS_LIMIT if entry is None else entry[0]

    def check(self, test, result, test_id, count):
        limit = self.limit(test_id)
        if count <= limit:
            return
        try:
            raise AssertionError(f"{test_id} started {count} subprocesses; limit {limit} "
                                 "(see SUBPROCESS_ALLOWANCE in tests/helpers.py)")
        except AssertionError:
            result.addFailure(test, sys.exc_info())

    def installed(self):
        """Whether both wrappers are still in place (TestCase.run may be wrapped again on top)."""
        run = unittest.TestCase.__dict__.get("run")
        while run is not None and run is not self.run:
            run = getattr(run, "__wrapped__", None)
        return run is not None and subprocess.Popen.__dict__.get("__init__") is self.popen_init

    # -- templates ---------------------------------------------------------------------

    def scan(self):
        """Record the module-level bindings of tests/ modules imported since the last scan.

        Runs before each top-level test and before a fixture's build, never during a test, so
        what a test binds at module level is never declared.
        """
        if len(sys.modules) == self.modules_seen:
            return
        self.modules_seen = len(sys.modules)
        for modname, module in list(sys.modules.items()):
            if modname in self.scanned:
                continue
            self.scanned.add(modname)
            if not _in_tests(module):
                continue
            canonical = _module_name(modname)
            for var, value in sorted(vars(module).items()):
                if isinstance(value, dict):
                    items = [(f"{var}[{k}]", v) for k, v in value.items()]
                elif isinstance(value, (list, tuple)):
                    items = [(f"{var}[{i}]", v) for i, v in enumerate(value)]
                else:
                    items = [(var, value)]
                for name, v in items:
                    if getattr(v, "__module__", None) == modname and id(v) not in self.declared:
                        self.declared[id(v)] = (v, f"{canonical}.{name}")

    def declared_name(self, template):
        got = self.declared.get(id(template))
        return got[1] if got is not None and got[0] is template else None

    def template_scope(self, cls):
        """The scope a template built now belongs to: the running test's class or module.

        None at fixture time (no test running), or when `cls` isn't the running test's class.
        """
        case = self.case
        if case is None:
            return None
        if cls is not None:
            return ("class", cls) if cls in type(case).__mro__ else None
        return ("module", type(case).__module__)

    def build_template(self, template, path, scope):
        """Run a template's build: on its own if it is exempt, else charged to the running test."""
        if self.case is not None:
            name = self.declared_name(template)
            if name is None or scope is None or (scope, template) in self.built:
                template(path)
                return
            self.built.add((scope, template))
        else:  # a class or module fixture's build: shared, like the fixture
            self.scan()
            name = self.declared_name(template) or _object_name(template)
        outer, before = (self.test, self.count, self.case), self.shared
        self.test = self.case = None
        try:
            template(path)
        finally:
            started = self.shared - before
            self.test, self.count, self.case = outer
        tid = f"template:{name}"
        limit = self.limit(tid)
        if started > limit:
            raise TemplateBuildError(f"{tid} started {started} subprocesses; limit {limit} "
                                     "(see SUBPROCESS_ALLOWANCE in tests/helpers.py)")

    def template_dropped(self, template, scope):
        """A template's cleanup: its scope (class or module) has finished, so a later run of it builds afresh."""
        if self.case is None and scope is not None:
            self.built.discard((scope, template))


def _in_tests(module):
    f = getattr(module, "__file__", None)
    return bool(f) and os.path.dirname(os.path.abspath(f)) == _TESTS_DIR


def _module_name(modname):
    """A module's name, even when its file was run as __main__."""
    if modname != "__main__":
        return modname
    main = sys.modules.get("__main__")
    spec = getattr(main, "__spec__", None)
    if spec is not None and spec.name != "__main__":
        return spec.name
    return Path(getattr(main, "__file__", "__main__")).stem


def _object_name(obj):
    qual = getattr(obj, "__qualname__", None) or type(obj).__qualname__
    return f"{_module_name(getattr(obj, '__module__', None) or '?')}.{qual}"


_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))


def guard_test_id(test):
    """A test's id, named by its module even when its file was run as __main__."""
    tid = test.id()
    if type(test).__module__ != "__main__" or not tid.startswith("__main__."):
        return tid
    return _module_name("__main__") + tid[len("__main__"):]


def _install_subprocess_guard():
    """Install the guard once per process, whatever name this module was imported under.

    If an earlier import installed it and either wrapper has since been removed, this raises:
    the guard is never silently off.
    """
    guard = unittest.TestCase.__dict__.get("_yanf_subprocess_guard")
    if guard is not None:
        if not guard.installed():
            raise RuntimeError("the subprocess guard (tests/helpers.py, PRD R9) was removed from "
                               "subprocess.Popen.__init__ or unittest.TestCase.run")
        return guard
    guard = _SubprocessGuard(SUBPROCESS_ALLOWANCE)
    popen_init = subprocess.Popen.__init__
    test_run = unittest.TestCase.run

    @functools.wraps(popen_init)
    def __init__(self, *args, **kwargs):
        if guard.test is None:
            guard.shared += 1
        else:
            guard.count += 1
        popen_init(self, *args, **kwargs)

    @functools.wraps(test_run)
    def run(self, result=None):
        if result is None:  # as TestCase.run does, so an overflow has a result to go to
            result = self.defaultTestResult()
            getattr(result, "startTestRun", lambda: None)()
            try:
                return run(self, result)
            finally:
                getattr(result, "stopTestRun", lambda: None)()
        # A test run inside another test (a scratch test case) is counted on its own, and
        # what it starts isn't charged to the outer test.
        outer = guard.test, guard.count, guard.case
        if guard.case is None:
            guard.scan()
        guard.test, guard.count, guard.case = guard_test_id(self), 0, self
        try:
            return test_run(self, result)
        finally:
            tid, count = guard.test, guard.count
            guard.test, guard.count, guard.case = outer
            guard.check(self, result, tid, count)

    guard.popen_init, guard.run = __init__, run
    subprocess.Popen.__init__ = __init__
    unittest.TestCase.run = run
    unittest.TestCase._yanf_subprocess_guard = guard
    if not guard.installed():
        raise RuntimeError("the subprocess guard (tests/helpers.py, PRD R9) failed to install")
    return guard


def subprocesses_started():
    """How many subprocesses the test now running has started so far."""
    return _GUARD.count


_GUARD = _install_subprocess_guard()
SUBPROCESS_ALLOWANCE = _GUARD.allowance  # the table the guard reads, if another import installed it
