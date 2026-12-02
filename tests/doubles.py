"""Recording doubles for `gh`, `glab` and `git`.

`install(test)` puts small Python scripts named `gh`, `glab` and (by default)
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
local bare repository and then assert on what was pushed and how.
"""

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

SENTINEL = "ghp_TESTSENTINEL"
ENV = "YANF_TEST_DOUBLES"
HOST_CLIS = ("gh", "glab")

_HOST_SCRIPT = r'''#!{python}
import json, os, shlex, sys

d = os.environ[{env!r}]
name = os.path.basename(sys.argv[0])
argv = sys.argv[1:]
with open(os.path.join(d, "calls.jsonl"), "a", encoding="utf-8") as f:
    f.write(json.dumps({{"cli": name, "argv": argv}}) + "\n")
with open(os.path.join(d, "table.json"), encoding="utf-8") as f:
    entries = json.load(f).get(name, [])
best = None
for i, e in enumerate(entries):
    p = e["prefix"]
    if argv[:len(p)] == p and (best is None or len(p) > len(entries[best]["prefix"])):
        best = i
resp = None
if best is not None:
    e = entries[best]
    if isinstance(e["response"], list):
        counts_path = os.path.join(d, "counts.json")
        try:
            with open(counts_path, encoding="utf-8") as f:
                counts = json.load(f)
        except FileNotFoundError:
            counts = {{}}
        key = name + " " + json.dumps(e["prefix"])
        n = counts.get(key, 0)
        counts[key] = n + 1
        with open(counts_path, "w", encoding="utf-8") as f:
            json.dump(counts, f)
        if n < len(e["response"]):
            resp = e["response"][n]
    else:
        resp = e["response"]
if resp is None:
    sys.stderr.write("unscripted: " + shlex.join([name, *argv]) + "\n")
    sys.exit(1)
sys.stdout.write(resp.get("stdout", ""))
sys.stderr.write(resp.get("stderr", ""))
sys.exit(int(resp.get("code", 0)))
'''

_GIT_SCRIPT = r'''#!{python}
import json, os, sys

d = os.environ[{env!r}]
with open(os.path.join(d, "calls.jsonl"), "a", encoding="utf-8") as f:
    f.write(json.dumps({{"cli": "git", "argv": sys.argv[1:]}}) + "\n")
os.execv({git!r}, [{git!r}, *sys.argv[1:]])
'''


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
        self._table = _default_table()
        self._write_table()
        (self.dir / "calls.jsonl").write_text("", encoding="utf-8")
        for cli in HOST_CLIS:
            self._script_file(cli, _HOST_SCRIPT.format(python=sys.executable, env=ENV))
        if git:
            real = shutil.which("git")
            if real is None:
                raise RuntimeError("the git double needs a real git on PATH")
            self._script_file("git", _GIT_SCRIPT.format(python=sys.executable, env=ENV, git=real))
        self._saved = {k: os.environ.get(k) for k in ("PATH", ENV)}
        os.environ["PATH"] = str(self.bin) + os.pathsep + os.environ.get("PATH", "")
        os.environ[ENV] = str(self.dir)

    def _script_file(self, name, text):
        p = self.bin / name
        p.write_text(text, encoding="utf-8")
        p.chmod(0o755)

    def _write_table(self):
        (self.dir / "table.json").write_text(json.dumps(self._table), encoding="utf-8")

    def script(self, cli, prefix, response=None, *, stdout="", stderr="", code=0):
        """Answer `cli <prefix…>` with a response dict, a list of them, or the keywords."""
        if response is None:
            response = {"stdout": stdout, "stderr": stderr, "code": code}
        entries = [e for e in self._table.setdefault(cli, []) if e["prefix"] != list(prefix)]
        entries.append({"prefix": list(prefix), "response": _normalize(response)})
        self._table[cli] = entries
        self._write_table()
        counts_path = self.dir / "counts.json"
        if counts_path.exists():  # a re-scripted list starts again from its first response
            counts = json.loads(counts_path.read_text(encoding="utf-8"))
            counts.pop(cli + " " + json.dumps(list(prefix)), None)
            counts_path.write_text(json.dumps(counts), encoding="utf-8")

    def calls(self, cli):
        """Every argv (without the program name) the double for `cli` received, in order.

        Recorded verbatim, not redacted: this log is test-only, lives in the
        doubles' temporary directory (never under `.yanf/`) and is deleted on
        cleanup, and tests need the raw argv to assert that no token reaches it.
        """
        out = []
        for line in (self.dir / "calls.jsonl").read_text(encoding="utf-8").splitlines():
            rec = json.loads(line)
            if rec["cli"] == cli:
                out.append(rec["argv"])
        return out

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
