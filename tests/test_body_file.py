"""`--body-file` is standard input or a regular file in the temp directory, outside the project (T-060).

For `yanf tracker comment` and `yanf report post`, on `github` (the FakeGitHub double) and on
`markdown`. A test project lives in the temp directory itself, so "outside the project" is the
half of the rule these tests lean on; `/etc/hosts` and a patched HOME stand for the other half.
No file is created outside the temp directory.
"""

import contextlib
import io
import json
import os
import shutil
import signal
import stat
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import helpers  # noqa: F401  (every test module imports it: it installs the subprocess guard)
from fake_github import GitHubTest
from helpers import ProjectTest
from yanf import cli, config, hostcli
from yanf.errors import YanfError

DATE = "2026-12-08"
ISSUE = 7
LOCATION = "--body-file must be - (standard input) or a file in the temp directory outside the project"
NOT_REGULAR = "the body file isn't a readable regular file"
TOO_LARGE = "the body is larger than 1 MiB"
LIMIT = 1024 * 1024
HOME = "/nonexistent-yanf-home"  # doesn't exist, and isn't in the temp directory
SYSTEM_FILE = "/etc/hosts"


@contextlib.contextmanager
def no_host_call(test):
    """Fail if `hostcli` runs anything: every `gh` call and remote read goes through `_exec`."""
    with mock.patch.object(hostcli, "_exec", side_effect=AssertionError("a host CLI was run")) as run:
        yield
    test.assertEqual(run.call_count, 0)


@contextlib.contextmanager
def must_not_hang(seconds=5):
    """Fail, rather than block for ever, if what runs inside doesn't return (a FIFO opened blocking)."""

    def expired(signum, frame):
        raise AssertionError(f"still running after {seconds} seconds: an open or read blocked")

    old = signal.signal(signal.SIGALRM, expired)
    signal.alarm(seconds)
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old)


def state(root):
    """Every file under .yanf/, with its bytes."""
    return {str(p.relative_to(root)): p.read_bytes() for p in (root / ".yanf").rglob("*") if p.is_file()}


class BodyFileCases:
    """The cases, for a class that also derives from ProjectTest and has task T-001."""

    def outside_dir(self):
        """A fresh directory in the temp directory, outside the project; removed after the test."""
        d = Path(tempfile.mkdtemp(prefix="yanf-body-"))  # not resolved: the default macOS TMPDIR is a link
        self.addCleanup(shutil.rmtree, d, True)
        return d

    def commands(self, path):
        return {"tracker comment": ["tracker", "comment", "T-001", "--body-file", str(path)],
                "report post": ["report", "post", "--body-file", str(path), "--date", DATE]}

    def raw(self, *argv, as_json=True):
        """Run a command; return (exit code, everything it printed, on either stream)."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main([*argv, *(["--json"] if as_json else []), "--root", str(self.tmp)])
        return code, out.getvalue() + err.getvalue()

    def host_calls(self):
        return []  # markdown: there is no host

    def prepare(self):
        """Before a run that should post (github: script the reads)."""

    def refused(self, cases, message):
        """Each path is refused by both commands: exit 2 `usage`, `message`, path not shown, nothing done."""
        before, calls = state(self.tmp), len(self.host_calls())
        with no_host_call(self):
            for name, path in cases.items():
                for command, argv in self.commands(path).items():
                    with self.subTest(case=name, command=command):
                        shown = {str(path), str(Path(path).resolve()), os.path.realpath(path)}
                        for as_json in (True, False):
                            code, text = self.raw(*argv, as_json=as_json)
                            self.assertEqual(code, 2, text)
                            for p in shown:
                                self.assertNotIn(p, text)
                            if as_json:
                                res = json.loads(text)
                                self.assertFalse(res["ok"])
                                self.assertEqual(res["errors"], [{"code": "usage", "message": message}])
                            else:
                                self.assertIn(message, text)
        self.assertEqual(len(self.host_calls()), calls)
        self.assertEqual(state(self.tmp), before)

    # -- refused by location -------------------------------------------------------

    def test_a_file_in_the_project_or_outside_the_temp_directory_is_refused(self):
        in_project = self.tmp / "notes-in-project.md"
        in_project.write_text("project text", encoding="utf-8")
        nested = self.tmp / "sub" / "dir"
        nested.mkdir(parents=True)
        (nested / "deep.md").write_text("deep text", encoding="utf-8")
        self.refused({"under the project root": in_project,
                      "deeper under the project root": nested / "deep.md",
                      "the project's settings": self.tmp / "yanf.toml",
                      "a missing file under the project root": self.tmp / "no-such.md",
                      "a system file": SYSTEM_FILE}, LOCATION)

    def test_a_path_under_home_is_refused_for_its_location_not_as_missing(self):
        self.assertFalse(os.path.exists(HOME))
        with mock.patch.dict(os.environ, {"HOME": HOME}):
            path = os.path.expanduser("~/.env")
            self.assertEqual(path, f"{HOME}/.env")
            self.assertEqual(str(Path.home()), HOME)
            self.refused({"under ~": path}, LOCATION)

    def test_a_link_in_the_temp_directory_to_a_file_elsewhere_is_refused(self):
        d = self.outside_dir()
        in_project = self.tmp / "notes-in-project.md"
        in_project.write_text("project text", encoding="utf-8")
        os.symlink(SYSTEM_FILE, d / "to-system.md")
        os.symlink(in_project, d / "to-project.md")
        os.symlink(self.tmp, d / "project-dir")
        climb = d.joinpath(*[".."] * len(d.resolve().parts))  # to the root, however deep TMPDIR is
        self.assertEqual(climb.resolve(), Path("/"))
        self.refused({"a link to a system file": d / "to-system.md",
                      "a link to a project file": d / "to-project.md",
                      "through a linked project directory": d / "project-dir" / "notes-in-project.md",
                      "dot-dot out of the temp directory": climb / "etc" / "hosts"},
                     LOCATION)

    def test_a_file_in_the_directory_the_command_runs_from_is_refused(self):
        worktree = self.outside_dir().resolve()  # stands for a task worktree, outside the project root
        body = worktree / "body.md"
        body.write_text("worktree text", encoding="utf-8")
        with mock.patch.object(config.Config, "work_dir", new_callable=mock.PropertyMock, create=True,
                               return_value=worktree):
            self.refused({"in the work directory": body}, LOCATION)

    def test_the_project_is_recognised_under_another_spelling_of_its_path(self):
        other = self.tmp.with_name(self.tmp.name.upper())
        if other == self.tmp or not other.exists():
            self.skipTest("this file system is case-sensitive")
        (self.tmp / "notes-in-project.md").write_text("project text", encoding="utf-8")
        self.refused({"the project root in upper case": other / "notes-in-project.md"}, LOCATION)

    # -- refused: not a readable regular file ----------------------------------------

    def test_a_missing_file_a_directory_or_a_fifo_in_the_temp_directory_is_refused(self):
        d = self.outside_dir()
        (d / "a-directory").mkdir()
        os.mkfifo(d / "a-fifo")  # nothing writes to it: a blocking open would hang here
        os.symlink(d / "nowhere.md", d / "dangling.md")
        with must_not_hang():
            self.refused({"missing": d / "no-such-file.md", "a directory": d / "a-directory", "a fifo": d / "a-fifo",
                          "a dangling link": d / "dangling.md", "the temp directory itself": tempfile.gettempdir()},
                         NOT_REGULAR)

    # -- refused: too large -----------------------------------------------------------

    def test_a_body_over_one_mebibyte_is_refused_from_a_file_or_standard_input(self):
        d = self.outside_dir()
        (d / "big.md").write_bytes(b"x" * (LIMIT + 1))
        self.refused({"a file over the limit": d / "big.md"}, TOO_LARGE)
        before, calls = state(self.tmp), len(self.host_calls())
        with no_host_call(self):
            for command, argv in self.commands("-").items():
                with self.subTest(case="standard input over the limit", command=command):
                    with mock.patch("sys.stdin", io.StringIO("x" * (LIMIT + 1))):
                        res = self.fails(*argv, code=2, error="usage")
                    self.assertEqual(res["errors"], [{"code": "usage", "message": TOO_LARGE}])
        self.assertEqual(len(self.host_calls()), calls)
        self.assertEqual(state(self.tmp), before)

    # -- accepted -----------------------------------------------------------------------

    def test_standard_input_and_a_file_or_link_in_the_temp_directory_are_posted(self):
        d = self.outside_dir()
        (d / "body.md").write_text("from a temp file\n", encoding="utf-8")
        (d / "target.md").write_text("through a link\n", encoding="utf-8")
        os.symlink(d / "target.md", d / "link.md")
        slash_tmp = Path(tempfile.mkdtemp(prefix="yanf-body-", dir="/tmp"))
        self.addCleanup(shutil.rmtree, slash_tmp, True)
        (slash_tmp / "body.md").write_text("from slash tmp\n", encoding="utf-8")
        cases = {"standard input": ("-", "from standard input"),
                 "a file in the temp directory": (d / "body.md", "from a temp file"),
                 "a link to a file in the temp directory": (d / "link.md", "through a link"),
                 "a file under /tmp": (slash_tmp / "body.md", "from slash tmp")}
        for name, (path, text) in cases.items():
            for command, argv in self.commands(path).items():
                with self.subTest(case=name, command=command):
                    self.prepare()
                    with mock.patch("sys.stdin", io.StringIO("from standard input\n")):
                        code, res = self.y(*argv)
                    self.assertEqual(code, 0, res["errors"])
                    self.assertTrue(self.stored(command, text), f"{text!r} was not stored")


class GitHubBodyFileTest(BodyFileCases, GitHubTest):
    def setUp(self):
        super().setUp()
        self.epic_with_tasks("A")
        self.ok("tracker", "record", "T-001", str(ISSUE))

    def host_calls(self):
        return self.hosts.calls("gh")

    def prepare(self):
        self.gh.serve_comments(ISSUE)
        self.gh.serve_digest_issues()
        self.gh.serve_comments(len(self.gh.issues()) or 1)

    def stored(self, command, text):
        bodies = [c["body"] for n in [ISSUE, *self.gh.issues()] for c in self.gh.comments(n)]
        marked = command == "report post"
        return any(text in b and b.startswith("<!-- yanf-digest:") == marked for b in bodies)


class MarkdownBodyFileTest(BodyFileCases, ProjectTest):
    def setUp(self):
        super().setUp()
        self.approved_prd("login")
        self.ok("new", "epic", "login")
        self.ok("new", "task", "login", "A")

    def stored(self, command, text):
        rel = f".yanf/reports/{DATE}.md" if command == "report post" else ".yanf/epics/login/updates/T-001/log.md"
        return text in (self.tmp / rel).read_text(encoding="utf-8")


class ReadBodyTest(unittest.TestCase):
    """`cli._read_body` itself: what it opens, and how."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="yanf-body-"))
        self.addCleanup(shutil.rmtree, self.dir, True)
        project = self.dir / "project"
        project.mkdir()
        self.config = types.SimpleNamespace(root=project, work_dir=project)
        self.body = self.dir / "body.md"
        self.body.write_text("the text\n", encoding="utf-8")
        os.symlink(self.body, self.dir / "link.md")

    def test_it_opens_the_resolved_path_once_without_following_a_link_or_blocking(self):
        opened, real_open = [], os.open

        def recording(path, flags, *args, **kwargs):
            opened.append((os.fspath(path), flags))
            return real_open(path, flags, *args, **kwargs)

        with mock.patch.object(cli.os, "open", recording), \
                mock.patch.object(Path, "read_text", side_effect=AssertionError("re-opened by path")), \
                mock.patch("builtins.open", side_effect=AssertionError("re-opened by path")):
            self.assertEqual(cli._read_body(str(self.dir / "link.md"), self.config), "the text\n")
        self.assertEqual([p for p, _ in opened], [str(self.body.resolve())])
        flags = opened[0][1]
        self.assertTrue(flags & os.O_NOFOLLOW)
        self.assertTrue(flags & os.O_NONBLOCK)
        self.assertEqual(flags & os.O_ACCMODE, os.O_RDONLY)

    def test_a_link_swapped_in_after_the_check_is_not_followed(self):
        real_open = os.open

        def swapping(path, flags, *args, **kwargs):
            os.unlink(path)
            os.symlink(SYSTEM_FILE, path)
            return real_open(path, flags, *args, **kwargs)

        with mock.patch.object(cli.os, "open", swapping):
            with self.assertRaises(YanfError) as caught:
                cli._read_body(str(self.body), self.config)
        self.assertEqual((caught.exception.code, str(caught.exception)), ("usage", NOT_REGULAR))

    def test_a_descriptor_that_is_not_a_regular_file_is_closed(self):
        closed, real_close = [], os.close
        (self.dir / "a-directory").mkdir()
        os.mkfifo(self.dir / "a-fifo")

        def recording(fd):
            closed.append(stat.S_IFMT(os.fstat(fd).st_mode))
            real_close(fd)

        with mock.patch.object(cli.os, "close", recording), must_not_hang():
            for name in ("a-directory", "a-fifo"):
                with self.assertRaises(YanfError) as caught:
                    cli._read_body(str(self.dir / name), self.config)
                self.assertEqual(str(caught.exception), NOT_REGULAR)
        self.assertEqual(closed, [stat.S_IFDIR, stat.S_IFIFO])

    def test_text_that_is_not_utf8_keeps_its_message(self):
        self.body.write_bytes(b"\xff\xfe not utf-8")
        with self.assertRaises(YanfError) as caught:
            cli._read_body(str(self.body), self.config)
        self.assertEqual((caught.exception.code, str(caught.exception)),
                         ("usage", "can't read the body file: it isn't UTF-8 text"))

    def test_a_file_at_the_size_limit_is_read_and_one_byte_more_is_refused_unread(self):
        self.body.write_bytes(b"x" * LIMIT)
        self.assertEqual(len(cli._read_body(str(self.body), self.config)), LIMIT)
        self.body.write_bytes(b"x" * (LIMIT + 1))
        closed, real_close = [], os.close

        def recording(fd):
            closed.append(fd)
            real_close(fd)

        with mock.patch.object(cli.os, "fdopen", side_effect=AssertionError("read a file over the limit")), \
                mock.patch.object(cli.os, "close", recording):
            with self.assertRaises(YanfError) as caught:
                cli._read_body(str(self.body), self.config)
        self.assertEqual((caught.exception.code, str(caught.exception)), ("usage", TOO_LARGE))
        self.assertEqual(len(closed), 1)

    def test_a_file_that_grows_after_the_size_check_is_still_refused(self):
        self.body.write_bytes(b"x" * 10)
        real_fdopen = os.fdopen

        def growing(fd, *args, **kwargs):
            self.body.write_bytes(b"x" * (LIMIT + 1))
            return real_fdopen(fd, *args, **kwargs)

        with mock.patch.object(cli.os, "fdopen", growing):
            with self.assertRaises(YanfError) as caught:
                cli._read_body(str(self.body), self.config)
        self.assertEqual(str(caught.exception), TOO_LARGE)

    def test_standard_input_is_read_up_to_one_byte_past_the_limit(self):
        asked = []

        class Endless:
            def read(self, n=-1):
                asked.append(n)
                return "x" * n if n >= 0 else self.fail_unbounded()

            def fail_unbounded(self):
                raise AssertionError("standard input was read without a bound")

        with mock.patch("sys.stdin", Endless()):
            with self.assertRaises(YanfError) as caught:
                cli._read_body("-", self.config)
        self.assertEqual((caught.exception.code, str(caught.exception)), ("usage", TOO_LARGE))
        self.assertEqual(asked, [LIMIT + 1])
        with mock.patch("sys.stdin", io.StringIO("x" * LIMIT)):
            self.assertEqual(len(cli._read_body("-", self.config)), LIMIT)
        with mock.patch("sys.stdin", io.StringIO("é" * (LIMIT // 2 + 1))):  # under the limit in characters, over in bytes
            with self.assertRaises(YanfError) as caught:
                cli._read_body("-", self.config)
        self.assertEqual(str(caught.exception), TOO_LARGE)

    def test_a_path_that_cannot_be_resolved_is_refused_without_being_shown(self):
        for path in ("bad\0name", ""):
            with self.subTest(repr(path)):
                with self.assertRaises(YanfError) as caught:
                    cli._read_body(path, self.config)
                self.assertEqual((caught.exception.code, str(caught.exception)), ("usage", LOCATION))

    def test_the_temp_directory_is_read_at_each_call(self):
        elsewhere = self.dir / "elsewhere"
        with mock.patch.object(tempfile, "tempdir", str(elsewhere)), \
                mock.patch.object(cli, "_SLASH_TMP", str(elsewhere)):
            with self.assertRaises(YanfError) as caught:
                cli._read_body(str(self.body), self.config)
        self.assertEqual(str(caught.exception), LOCATION)
        self.assertEqual(cli._read_body(str(self.body), self.config), "the text\n")


if __name__ == "__main__":
    unittest.main()
