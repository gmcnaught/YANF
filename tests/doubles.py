"""Recording doubles for `gh`, `glab` and `git`.

`install(test)` puts small shell scripts named `gh`, `glab` and (by default)
`git` at the front of PATH for one test, and restores PATH on cleanup:

    hosts = doubles.install(self)
    hosts.script("gh", ["issue", "create"], stdout="https://github.com/o/r/issues/7\\n")
    hosts.script("gh", ["api"], [{"stderr": "HTTP 429", "code": 1}, {"stdout": "{}"}])
    ...
    self.assertEqual(hosts.calls("gh")[0][:2], ["issue", "create"])

Responses are keyed by argv prefix; the longest matching prefix wins. A single
response answers every matching call; a list answers successive calls in
order, and a call past its end is unscripted. An unscripted call exits 1 with
`unscripted: <argv>` on stderr. `gh auth status` and `glab auth status`
succeed and print the sentinel token `ghp_TESTSENTINEL` unless a test scripts
them.

The call log is test-only and unredacted (see `Doubles.calls`).

Every call is recorded with the directory it ran in (`pwd -P`: absolute, with
symlinks resolved). `calls()` and `all_calls()` leave it out;
`calls_with_cwd()` returns it:

    self.assertEqual(hosts.calls_with_cwd("gh"),
                     [(["stack", "view", "--json"], os.path.realpath(worktree))])

A response can be for one directory only (`cwd=`, resolved the same way, so
the path `tempfile` returns matches on macOS). For the same prefix, the entry
with `cwd` answers calls made in that directory and the entry without answers
the rest; each keeps its own count of calls when it is a list. The prefix
still decides first: a longer prefix without `cwd` wins over a shorter one
with.

    hosts.script("gh", ["stack", "view"], stdout=IN_STACK, cwd=worktree)
    hosts.script("gh", ["stack", "view"], stderr="not a stack\\n", code=2)

A response may carry `"sh"`: shell lines that `/bin/sh` runs in the call's
directory before the response prints and exits, for a double that has to
change something (move a branch, switch a worktree):

    hosts.script("gh", ["stack", "add"], {
        "sh": f'"$YANF_TEST_REAL_GIT" update-ref refs/heads/x {sha}', "stdout": "added\\n"})

The snippet runs as `/bin/sh -c <sh> <cli> <argv…>`, so `"$@"` is the call's
arguments. Its exit code is ignored and its output goes where the double's
does, ahead of the response. It runs with the doubles first on PATH, so a
plain `git` in it goes through the `git` double and lands in the call log
like any other call: a test that asserts on git calls (the no-force-push
assertions do) must tell its own snippet's calls apart, or keep them out of
the log by calling the real git through `$YANF_TEST_REAL_GIT`, which is
exported while the `git` double is installed.

The `git` double records argv and runs the real git, so tests can push to a
local bare repository and then assert on what was pushed and how. A test can
also script `git` the same way (`hosts.script("git", ["ls-remote"], ...)`):
a call matching a scripted prefix gets the response; every other call still
runs the real git.

The doubles are `/bin/sh` scripts, not Python, because the suite runs a few
thousand of them and a shell starts about ten times faster. `script()`
regenerates the host double from the response table, so the double only
compares arguments (and its directory) and prints; it never parses anything.
Each call appends one record to `calls.log`: the program name, the directory,
the argument count and the arguments, each followed by a NUL byte (no
argument or path can contain one). A log that doesn't parse as whole records
is a `ValueError`, never a shorter list of calls.
"""

import os
import shutil
import sys
import tempfile
from pathlib import Path

SENTINEL = "ghp_TESTSENTINEL"
ENV = "YANF_TEST_DOUBLES"
REAL_GIT_ENV = "YANF_TEST_REAL_GIT"
HOST_CLIS = ("gh", "glab")
LOG = "calls.log"

# Appends `<name> NUL <cwd> NUL <argc> NUL <arg> NUL ...` to the call log. `$yanf_cwd` is also
# what the generated branches compare a response's `cwd` with.
_RECORD = ('yanf_cwd=$(pwd -P)\n'
           'printf \'%s\\0\' {name} "$yanf_cwd" "$#" "$@" >> "${{{env}:?}}/{log}"\n')

_GIT_SCRIPT = "#!/bin/sh\n" + _RECORD + 'exec {git} "$@"\n'

# The unscripted message quotes argv exactly as shlex.join does; it is the rare
# path, so it pays for a Python start rather than reimplementing the quoting.
_UNSCRIPTED = ('exec {python} -I -S -c '
               '\'import shlex, sys; sys.stderr.write("unscripted: " + shlex.join(sys.argv[1:]) + "\\n"); '
               'sys.exit(1)\' {name} "$@"\n')


def _q(text):
    """Quote `text` as one /bin/sh word."""
    return "'" + text.replace("'", "'\"'\"'") + "'"


def _emit(resp, cli):
    """Shell lines that run one response's side effect, print it and exit with its code."""
    lines = []
    if resp["sh"]:
        lines.append(f'/bin/sh -c {_q(resp["sh"])} {_q(cli)} "$@"')
    if resp["stdout"]:
        lines.append(f"printf '%s' {_q(resp['stdout'])}")
    if resp["stderr"]:
        lines.append(f"printf '%s' {_q(resp['stderr'])} >&2")
    lines.append(f"exit {resp['code'] & 0xFF}")
    return lines


def _default_table():
    status = _normalize({"stdout": f"Logged in to the host as test\n  - Token: {SENTINEL}\n"})
    return {cli: [{"prefix": ["auth", "status"], "cwd": None, "response": dict(status)}] for cli in HOST_CLIS}


def _normalize(resp):
    if isinstance(resp, list):
        return [_normalize(r) for r in resp]
    return {"stdout": resp.get("stdout", ""), "stderr": resp.get("stderr", ""), "code": int(resp.get("code", 0)),
            "sh": resp.get("sh", "")}


class Doubles:
    def __init__(self, git=True):
        self.dir = Path(tempfile.mkdtemp(prefix="yanf-doubles-"))
        self.bin = self.dir / "bin"
        self.bin.mkdir()
        self._counters = self.dir / "counts"
        self._counters.mkdir()
        self._next_counter = 0
        self._table = _default_table()
        for entries in self._table.values():
            for e in entries:
                e["counter"] = self._counter()
        (self.dir / LOG).write_bytes(b"")
        for cli in HOST_CLIS:
            self._write_host(cli)
        self._real_git = None
        if git:
            self._real_git = shutil.which("git")
            if self._real_git is None:
                raise RuntimeError("the git double needs a real git on PATH")
            self._script_file("git", _GIT_SCRIPT.format(name="git", env=ENV, log=LOG, git=_q(self._real_git)))
        self._saved = {k: os.environ.get(k) for k in ("PATH", ENV, REAL_GIT_ENV)}
        os.environ["PATH"] = str(self.bin) + os.pathsep + os.environ.get("PATH", "")
        os.environ[ENV] = str(self.dir)
        if self._real_git:
            os.environ[REAL_GIT_ENV] = self._real_git

    def _counter(self):
        """A fresh counter file name; a re-scripted list gets a new one, so it starts again."""
        self._next_counter += 1
        return str(self._counters / str(self._next_counter))

    def _script_file(self, name, text):
        p = self.bin / name
        tmp = self.bin / f".{name}.tmp"
        tmp.write_text(text, encoding="utf-8", errors="surrogateescape")
        tmp.chmod(0o755)
        os.replace(tmp, p)

    def _write_host(self, cli):
        """Generate the double for `cli`: one branch per entry, longest prefix first, and for
        the same prefix the entries for one directory before the entry for any.

        An unmatched call is unscripted, except for `git`, which runs the real git."""
        lines = ["#!/bin/sh", _RECORD.format(name=cli, env=ENV, log=LOG).rstrip("\n")]
        # Stable: among entries of the same prefix length and kind, the first scripted wins a tie.
        entries = sorted(self._table.get(cli, []), key=lambda e: (-len(e["prefix"]), e["cwd"] is None))
        for i, e in enumerate(entries):
            prefix = e["prefix"]
            test = [f'[ "$#" -ge {len(prefix)} ]'] + [f'[ "${{{n}}}" = {_q(a)} ]' for n, a in enumerate(prefix, 1)]
            if e["cwd"] is not None:
                test.append(f'[ "$yanf_cwd" = {_q(e["cwd"])} ]')
            lines.append(("if " if i == 0 else "elif ") + " && ".join(test) + "; then")
            resp = e["response"]
            if isinstance(resp, list):
                c = _q(e["counter"])
                lines += [f"  n=0; if [ -f {c} ]; then read n < {c}; fi",
                          f"  echo $((n + 1)) > {c}",
                          "  case $n in"]
                for k, r in enumerate(resp):
                    lines.append(f"  {k})")
                    lines += ["    " + s for s in _emit(r, cli)]
                    lines.append("    ;;")
                lines.append("  esac")
            else:
                lines += ["  " + s for s in _emit(resp, cli)]
        if entries:
            lines.append("fi")
        if cli == "git":
            lines.append(f'exec {_q(self._real_git)} "$@"')
        else:
            lines.append(_UNSCRIPTED.format(python=_q(sys.executable), name=cli).rstrip("\n"))
        self._script_file(cli, "\n".join(lines) + "\n")

    def script(self, cli, prefix, response=None, *, stdout="", stderr="", code=0, cwd=None):
        """Answer `cli <prefix…>` with a response dict, a list of them, or the keywords.

        With `cwd`, answer only calls made in that directory (symlinks resolved). It replaces
        the entry for the same prefix and the same `cwd`; the others stay, counts included."""
        if response is None:
            response = {"stdout": stdout, "stderr": stderr, "code": code}
        if cwd is not None:
            cwd = os.path.realpath(cwd)
        key = (list(prefix), cwd)
        entries = [e for e in self._table.setdefault(cli, []) if (e["prefix"], e["cwd"]) != key]
        entries.append({"prefix": list(prefix), "cwd": cwd, "response": _normalize(response),
                        "counter": self._counter()})
        self._table[cli] = entries
        scriptable = cli in HOST_CLIS or (cli == "git" and self._real_git)
        if scriptable and (self.bin / cli).exists():  # a test may have removed a double
            self._write_host(cli)

    def _records(self):
        """Every record in the call log, in order, as `(cli, cwd, argv)`.

        Raises ValueError when the log isn't whole records: assertions that something was
        never called read this, so a misread must fail them, not shorten the list."""
        fields = (self.dir / LOG).read_bytes().split(b"\0")
        if fields.pop() != b"":
            raise ValueError("the call log doesn't end with a NUL byte")
        out, i = [], 0
        while i < len(fields):
            if i + 3 > len(fields):
                raise ValueError(f"the call log ends inside a record (field {i})")
            name, cwd, argc = fields[i], fields[i + 1], int(fields[i + 2])
            args = fields[i + 3:i + 3 + argc]
            if argc < 0 or len(args) != argc:
                raise ValueError(f"the call log's record at field {i} says {argc} arguments and has {len(args)}")
            out.append((os.fsdecode(name), os.fsdecode(cwd), [os.fsdecode(a) for a in args]))
            i += 3 + argc
        return out

    def all_calls(self):
        """Every call any double received, in order, as `[cli, *argv]`."""
        return [[name, *argv] for name, _, argv in self._records()]

    def calls(self, cli):
        """Every argv (without the program name) the double for `cli` received, in order.

        Recorded verbatim, not redacted: this log is test-only, lives in the
        doubles' temporary directory (never under `.yanf/`) and is deleted on
        cleanup, and tests need the raw argv to assert that no token reaches it.
        """
        return [c[1:] for c in self.all_calls() if c[0] == cli]

    def calls_with_cwd(self, cli):
        """Like `calls`, with the directory each call ran in: `[(argv, cwd)]`.

        `cwd` is what `pwd -P` printed in the double: absolute, symlinks resolved."""
        return [(argv, cwd) for name, cwd, argv in self._records() if name == cli]

    def cleanup(self):
        for k, v in self._saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.dir, ignore_errors=True)


def install(test, git=True):
    """Install the doubles for one test case; they are removed on cleanup."""
    d = Doubles(git=git)
    test.addCleanup(d.cleanup)
    return d
