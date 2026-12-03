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

The `git` double records argv and runs the real git, so tests can push to a
local bare repository and then assert on what was pushed and how. A test can
also script `git` the same way (`hosts.script("git", ["ls-remote"], ...)`):
a call matching a scripted prefix gets the response; every other call still
runs the real git.

The doubles are `/bin/sh` scripts, not Python, because the suite runs a few
thousand of them and a shell starts about ten times faster. `script()`
regenerates the host double from the response table, so the double only
compares arguments and prints; it never parses anything. Each call appends
one record to `calls.log`: the program name, the argument count and the
arguments, each followed by a NUL byte (no argument can contain one).
"""

import os
import shutil
import sys
import tempfile
from pathlib import Path

SENTINEL = "ghp_TESTSENTINEL"
ENV = "YANF_TEST_DOUBLES"
HOST_CLIS = ("gh", "glab")
LOG = "calls.log"

# Appends `<name> NUL <argc> NUL <arg> NUL ...` to the call log.
_RECORD = 'printf \'%s\\0\' {name} "$#" "$@" >> "${{{env}:?}}/{log}"\n'

_GIT_SCRIPT = "#!/bin/sh\n" + _RECORD + 'exec {git} "$@"\n'

# The unscripted message quotes argv exactly as shlex.join does; it is the rare
# path, so it pays for a Python start rather than reimplementing the quoting.
_UNSCRIPTED = ('exec {python} -I -S -c '
               '\'import shlex, sys; sys.stderr.write("unscripted: " + shlex.join(sys.argv[1:]) + "\\n"); '
               'sys.exit(1)\' {name} "$@"\n')


def _q(text):
    """Quote `text` as one /bin/sh word."""
    return "'" + text.replace("'", "'\"'\"'") + "'"


def _emit(resp):
    """Shell lines that print one response and exit with its code."""
    lines = []
    if resp["stdout"]:
        lines.append(f"printf '%s' {_q(resp['stdout'])}")
    if resp["stderr"]:
        lines.append(f"printf '%s' {_q(resp['stderr'])} >&2")
    lines.append(f"exit {resp['code'] & 0xFF}")
    return lines


def _default_table():
    status = {"stdout": f"Logged in to the host as test\n  - Token: {SENTINEL}\n", "stderr": "", "code": 0}
    return {cli: [{"prefix": ["auth", "status"], "response": dict(status)}] for cli in HOST_CLIS}


def _normalize(resp):
    if isinstance(resp, list):
        return [_normalize(r) for r in resp]
    return {"stdout": resp.get("stdout", ""), "stderr": resp.get("stderr", ""), "code": int(resp.get("code", 0))}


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
        self._saved = {k: os.environ.get(k) for k in ("PATH", ENV)}
        os.environ["PATH"] = str(self.bin) + os.pathsep + os.environ.get("PATH", "")
        os.environ[ENV] = str(self.dir)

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
        """Generate the double for `cli`: one branch per prefix, longest first.

        An unmatched call is unscripted, except for `git`, which runs the real git."""
        lines = ["#!/bin/sh", _RECORD.format(name=cli, env=ENV, log=LOG).rstrip("\n")]
        entries = sorted(self._table.get(cli, []), key=lambda e: -len(e["prefix"]))  # stable: first wins a tie
        for i, e in enumerate(entries):
            prefix = e["prefix"]
            test = [f'[ "$#" -ge {len(prefix)} ]'] + [f'[ "${{{n}}}" = {_q(a)} ]' for n, a in enumerate(prefix, 1)]
            lines.append(("if " if i == 0 else "elif ") + " && ".join(test) + "; then")
            resp = e["response"]
            if isinstance(resp, list):
                c = _q(e["counter"])
                lines += [f"  n=0; if [ -f {c} ]; then read n < {c}; fi",
                          f"  echo $((n + 1)) > {c}",
                          "  case $n in"]
                for k, r in enumerate(resp):
                    lines.append(f"  {k})")
                    lines += ["    " + s for s in _emit(r)]
                    lines.append("    ;;")
                lines.append("  esac")
            else:
                lines += ["  " + s for s in _emit(resp)]
        if entries:
            lines.append("fi")
        if cli == "git":
            lines.append(f'exec {_q(self._real_git)} "$@"')
        else:
            lines.append(_UNSCRIPTED.format(python=_q(sys.executable), name=cli).rstrip("\n"))
        self._script_file(cli, "\n".join(lines) + "\n")

    def script(self, cli, prefix, response=None, *, stdout="", stderr="", code=0):
        """Answer `cli <prefix…>` with a response dict, a list of them, or the keywords."""
        if response is None:
            response = {"stdout": stdout, "stderr": stderr, "code": code}
        entries = [e for e in self._table.setdefault(cli, []) if e["prefix"] != list(prefix)]
        entries.append({"prefix": list(prefix), "response": _normalize(response), "counter": self._counter()})
        self._table[cli] = entries
        scriptable = cli in HOST_CLIS or (cli == "git" and self._real_git)
        if scriptable and (self.bin / cli).exists():  # a test may have removed a double
            self._write_host(cli)

    def all_calls(self):
        """Every call any double received, in order, as `[cli, *argv]`."""
        fields = (self.dir / LOG).read_bytes().split(b"\0")
        out, i = [], 0
        while i < len(fields) - 1:
            name, argc = fields[i], int(fields[i + 1])
            args = fields[i + 2:i + 2 + argc]
            out.append([os.fsdecode(f) for f in (name, *args)])
            i += 2 + argc
        return out

    def calls(self, cli):
        """Every argv (without the program name) the double for `cli` received, in order.

        Recorded verbatim, not redacted: this log is test-only, lives in the
        doubles' temporary directory (never under `.yanf/`) and is deleted on
        cleanup, and tests need the raw argv to assert that no token reaches it.
        """
        return [c[1:] for c in self.all_calls() if c[0] == cli]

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
