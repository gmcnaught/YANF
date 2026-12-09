"""The GitHub double the tracker tests share: `FakeGitHub` and the `GitHubTest` base.

The recording `gh` double (tests/doubles.py) answers from a static table, so
`FakeGitHub` rebuilds what GitHub would hold (issues, labels, issue comments,
pins) from the recorded `gh` calls, and its `serve*` methods script the next
run's reads from that state:

    self.gh.serve_comments(7)                 # before each command run
    self.ok("tracker", "comment", "T-001", ...)
    self.assertEqual([c["body"] for c in self.gh.comments(7)], [...])

The call shapes are the ones in the pm-digest epic (`<api>` is `repos/o/r`):

- add a comment: `gh api <api>/issues/<n>/comments --method POST -f body=<text>`
- edit one: `gh api <api>/issues/comments/<id> --method PATCH -f body=<text>`
- list them: `gh api <api>/issues/<n>/comments?per_page=100&page=<k>`
- the account `gh` is authenticated as: `gh api user` (`{"login", "id"}`)
- digest issues: `gh issue list --repo o/r --label yanf-digest --state open …`
- pin: `gh issue pin <n> --repo o/r`

This module holds no test cases (it isn't a `test_*` module, and `GitHubTest`
has no tests of its own), so importing it adds nothing to a test run.
"""

import json
import re
import shlex
import subprocess
import sys
from unittest import mock

import doubles
from helpers import ProjectTest, init_project, module_template, template_project, template_steps
from yanf import hostcli
from yanf.artifacts import Repo
from yanf.config import Config

GITHUB_REMOTE = "https://github.com/o/r.git"
TOKEN_REMOTE = "https://x-access-token:ghs_TESTSENTINEL@github.com/o/r.git"
WRITES = {("issue", "create"), ("issue", "edit"), ("issue", "close"), ("issue", "reopen"), ("label", "create")}
DIGEST_LABEL = "yanf-digest"
PAGE = 100  # comments per list page

# What the double runs to answer a comment add or edit: GitHub's reply carries the body it was
# sent, and a static response can't. Run as `python -c <this> <id> <url> <the call's argv…>`.
_ECHO_COMMENT = """\
import json, sys
argv = sys.argv[3:]
bodies = [v[5:] for f, v in zip(argv, argv[1:]) if f == "-f" and v.startswith("body=")]
if not bodies:
    sys.exit("the fake needs the comment as `-f body=<text>`")
sys.stdout.write(json.dumps({"id": int(sys.argv[1]), "html_url": sys.argv[2], "body": bodies[-1]}))
"""


_TAIL = "a1B2c3D4e5F6g7H8"


def redactable_texts():
    """name -> text `hostcli.redact` rewrites (and a PEM header, which a later pattern will).

    For a comment another account wrote: redacting any of these inside the JSON of a comment
    list can cut or swallow what follows it. Built from parts at run time, so no scanner reads
    this file as a leak.
    """
    return {
        "token": "ghp_" + _TAIL,
        "url userinfo": "clone https://user:" + "hunter2pw" + "@example.com/o/r",
        "token query parameter": "GET https://example.com/api?token=" + _TAIL,
        "token query parameter before a quote": 'see "https://example.com/?token=x"',
        "bare userinfo": "deploy:" + "correcthorsebattery" + "@host",
        "authorization header": "Authorization: Bearer " + _TAIL,
        "digest authorization header": "Authorization: Digest x",
        "authorization value with a quote": 'Authorization: Bearer a"b',
        "pem private key": "-----BEGIN " + "OPENSSH PRIVATE KEY-----\nb3BlbnNzaC1rZXk\n-----END "
                           + "OPENSSH PRIVATE KEY-----",
    }


class RecordingClock:
    def __init__(self):
        self.sleeps = []

    def sleep(self, seconds):
        self.sleeps.append(seconds)


def _opts(argv, flag):
    return [argv[i + 1] for i, a in enumerate(argv[:-1]) if a == flag]


def _opt(argv, flag):
    got = _opts(argv, flag)
    return got[-1] if got else None


def _body_field(argv):
    """The text of `-f body=<text>`, or None when the call has none."""
    got = [v[len("body="):] for v in _opts(argv, "-f") if v.startswith("body=")]
    return got[-1] if got else None


class FakeGitHub:
    """Rebuilds GitHub's state from the recorded calls and the scripted create responses."""

    repo = "o/r"  # what `gh --repo` takes
    host_repo = "github.com/o/r"  # the same with its host, as the tracker passes it
    api = "repos/o/r"
    web = "https://github.com/o/r"
    login = "yanf-test"  # the account `gh` is authenticated as: the author of every comment
    account_id = 7       # added through the double, and what `gh api user` answers
    stranger_id = 9      # the author id of a served `extra` comment that names none
    stranger = "someone-else"

    def __init__(self, hosts):
        self.hosts = hosts
        self.segments = []  # (create calls before this script, responses)
        self._adds = {}  # issue number -> [(adds on it before this script, responses)]
        self._edit_fails = {}  # comment id -> edits of it before they were scripted to fail
        self._pages = {}  # issue number -> the most list pages ever scripted for it
        self.script_pin()

    def script_creates(self, responses):
        self.segments.append((self.count(("issue", "create")), responses))
        self.hosts.script("gh", ["issue", "create"], responses)

    def count(self, cmd):
        return sum(1 for a in self.hosts.calls("gh") if tuple(a[:2]) == cmd)

    def _create_response(self, k):
        start, responses = [s for s in self.segments if s[0] <= k][-1]
        return responses[k - start] if k - start < len(responses) else {"code": 1}

    def issues(self):
        issues, k = {}, 0
        for argv in self.hosts.calls("gh"):
            cmd = tuple(argv[:2])
            if cmd == ("issue", "create"):
                resp = self._create_response(k)
                k += 1
                if resp.get("code", 0):
                    continue
                n = int(re.search(r"/issues/(\d+)", resp["stdout"]).group(1))
                issues[n] = {"number": n, "title": _opt(argv, "--title"), "body": _opt(argv, "--body"),
                             "labels": set(_opts(argv, "--label")), "state": "OPEN"}
            elif cmd in {("issue", "edit"), ("issue", "close"), ("issue", "reopen")}:
                issue = issues.get(int(argv[2]))
                if issue is None:
                    continue
                if cmd == ("issue", "close"):
                    issue["state"] = "CLOSED"
                elif cmd == ("issue", "reopen"):
                    issue["state"] = "OPEN"
                else:
                    issue["title"] = _opt(argv, "--title") or issue["title"]
                    issue["body"] = _opt(argv, "--body") or issue["body"]
                    issue["labels"] |= set(_opts(argv, "--add-label"))
                    issue["labels"] -= set(_opts(argv, "--remove-label"))
        return issues

    def labels(self):
        return {a[2] for a in self.hosts.calls("gh") if tuple(a[:2]) == ("label", "create")}

    def serve(self, extra=()):
        """Script the next run's reads from the current state."""
        items = [{**i, "labels": [{"name": n} for n in sorted(i["labels"])]} for i in self.issues().values()]
        items += list(extra)
        self.hosts.script("gh", ["issue", "list"], stdout=json.dumps(items))
        self.hosts.script("gh", ["label", "list"], stdout=json.dumps([{"name": n} for n in sorted(self.labels())]))

    # -- the account -------------------------------------------------------------

    def serve_account(self, id=None, login=None, reply=None):
        """Answer `gh api user [--hostname <host>]` with the account, `{"login", "id"}`.

        `id` and `login` change the account from then on: comments added through the double
        are its. `reply` is the text to print instead (a reply without an id, or not JSON);
        the account stays as it was.
        """
        if id is not None:
            self.account_id = id
        if login is not None:
            self.login = login
        if reply is None:
            reply = json.dumps({"login": self.login, "id": self.account_id})
        self.hosts.script("gh", ["api", "user"], stdout=reply)

    def fail_account(self, stderr, code=1):
        """Make every `gh api user` call fail (a 401, a 403 for an installation token, a rate limit)."""
        self.hosts.script("gh", ["api", "user"], stderr=stderr, code=code)

    # -- issue comments ----------------------------------------------------------

    def comment_url(self, n, cid):
        return f"{self.web}/issues/{n}#issuecomment-{cid}"

    def _comment_call(self, argv):
        """`("add", issue number)` or `("edit", comment id)` for a comment write, else None."""
        if argv[:1] != ["api"] or len(argv) < 2 or _body_field(argv) is None:
            return None
        method, base = _opt(argv, "--method"), re.escape(self.api)
        m = re.fullmatch(rf"{base}/issues/(\d+)/comments", argv[1])
        if m and method == "POST":
            return "add", int(m.group(1))
        m = re.fullmatch(rf"{base}/issues/comments/(\d+)", argv[1])
        if m and method == "PATCH":
            return "edit", int(m.group(1))
        return None

    def _comment_calls(self):
        return [(c, argv) for c, argv in ((self._comment_call(a), a) for a in self.hosts.calls("gh")) if c]

    def _echo(self, n, cid):
        """A response that prints `{"id", "html_url", "body"}` with the body the call sent."""
        words = [sys.executable, "-I", "-S", "-c", _ECHO_COMMENT, str(cid), self.comment_url(n, cid)]
        return {"sh": shlex.join(words) + ' "$@"'}

    def _script_edit(self, n, cid):
        if cid not in self._edit_fails:
            self.hosts.script("gh", ["api", f"{self.api}/issues/comments/{cid}"], self._echo(n, cid))

    def script_comment_adds(self, n, responses=None):
        """Script the next adds on issue `n`, in order: a comment id (the add succeeds and gets
        that id) or a response dict for an add that fails (`{"code": 1, "stderr": "HTTP 403"}`).

        An add past the end fails. By default the next 20 adds get ids `n * 1000 + 1`, `+ 2`, …
        `serve_comments` calls this for an issue nothing was scripted for. Each id's edit is
        scripted too, so a comment can be edited as soon as it exists.
        """
        done = sum(1 for (kind, key), _ in self._comment_calls() if (kind, key) == ("add", n))
        if responses is None:
            responses = [n * 1000 + done + i for i in range(1, 21)]
        self._adds.setdefault(n, []).append((done, list(responses)))
        self.hosts.script("gh", ["api", f"{self.api}/issues/{n}/comments"],
                          [self._echo(n, r) if isinstance(r, int) else r for r in responses])
        for r in responses:
            if isinstance(r, int):
                self._script_edit(n, r)

    def _add_response(self, n, k):
        """What the `k`th add on issue `n` was answered with: an id, or None when it failed."""
        segments = [s for s in self._adds.get(n, []) if s[0] <= k]
        if not segments:
            return None
        start, responses = segments[-1]
        got = responses[k - start] if k - start < len(responses) else None
        return got if isinstance(got, int) else None

    def fail_comment_edit(self, cid, stderr, code=1):
        """Make every later edit of comment `cid` fail; its body stays as it is."""
        done = sum(1 for (kind, key), _ in self._comment_calls() if (kind, key) == ("edit", cid))
        self._edit_fails[cid] = done
        self.hosts.script("gh", ["api", f"{self.api}/issues/comments/{cid}"], stderr=stderr, code=code)

    def _all_comments(self):
        by_issue, by_id, adds, edits = {}, {}, {}, {}
        for (kind, key), argv in self._comment_calls():
            body = _body_field(argv)
            if kind == "add":
                k = adds.get(key, 0)
                adds[key] = k + 1
                cid = self._add_response(key, k)
                if cid is not None:
                    by_id[cid] = {"id": cid, "body": body, "author": self.login, "author_id": self.account_id,
                                  "url": self.comment_url(key, cid)}
                    by_issue.setdefault(key, []).append(by_id[cid])
            else:
                k = edits.get(key, 0)
                edits[key] = k + 1
                if key in by_id and k < self._edit_fails.get(key, k + 1):
                    by_id[key]["body"] = body
        return by_issue

    def comments(self, n):
        """Issue `n`'s comments in order, each `{"id", "body", "author", "author_id", "url"}`,
        edits applied. The author is the account (`login`, `account_id`).

        Only the comments added through the double: what `serve_comments` was given as `extra`
        is served, not kept.
        """
        return self._all_comments().get(n, [])

    def _list_url(self, n, k):
        return f"{self.api}/issues/{n}/comments?per_page={PAGE}&page={k}"

    def serve_comments(self, n, extra=()):
        """Script the next run's paged list reads of issue `n`'s comments, and its writes.

        `extra` is comments the double didn't see added (`{"id", "body"}`, with `"author"`,
        `"author_id"` and `"url"` if they matter): other people's, or filler for the
        500-comment limit. Without `"author_id"` the author is a stranger (`stranger_id`); give
        `account_id` for a comment that stands for one the account wrote. Each is served with
        `user: {login, id}` and its body unchanged. An extra's `"updated_at"` is served as
        given, whatever it is; a comment without one (every comment added through the double)
        is served without the key. The list is in id order, 100 to a page; a
        full last page is followed by an empty one, as on GitHub. A page the list no longer
        has fails.
        """
        if n not in self._adds:
            self.script_comment_adds(n)
        extra = [{"author": self.stranger, "author_id": self.stranger_id, "url": self.comment_url(n, c["id"]), **c}
                 for c in extra]
        for c in extra:
            self._script_edit(n, c["id"])
        items = sorted(self.comments(n) + extra, key=lambda c: c["id"])
        items = [{"id": c["id"], "body": c["body"], "user": {"login": c["author"], "id": c["author_id"]},
                  "html_url": c["url"], **({"updated_at": c["updated_at"]} if "updated_at" in c else {})}
                 for c in items]
        pages = [items[i:i + PAGE] for i in range(0, len(items), PAGE)]
        if len(items) % PAGE == 0:
            pages.append([])
        for k, page in enumerate(pages, 1):
            self.hosts.script("gh", ["api", self._list_url(n, k)], stdout=json.dumps(page))
        for k in range(len(pages) + 1, self._pages.get(n, 0) + 1):
            self.hosts.script("gh", ["api", self._list_url(n, k)], code=1,
                              stderr=f"fake: issue {n} has no comments page {k}\n")
        self._pages[n] = max(len(pages), self._pages.get(n, 0))

    def fail_comments(self, n, stderr, code=1):
        """Make the list read of issue `n`'s comments fail (a 404, a rate limit, an auth failure)."""
        self.hosts.script("gh", ["api", self._list_url(n, 1)], stderr=stderr, code=code)
        self._pages[n] = max(1, self._pages.get(n, 0))

    # -- the digest issue --------------------------------------------------------

    def serve_digest_issues(self, open=None, closed=None):
        """Script `gh issue list --repo o/r --label yanf-digest --state <open|closed|all> …`.

        `open` and `closed` are issue numbers; left out, they are the issues created with the
        label, by state. This prefix is longer than `serve`'s, so the two don't answer for
        each other.
        """
        mine = [i for i in self.issues().values() if DIGEST_LABEL in i["labels"]]
        if open is None:
            open = [i["number"] for i in mine if i["state"] == "OPEN"]
        if closed is None:
            closed = [i["number"] for i in mine if i["state"] == "CLOSED"]
        for state, numbers in (("open", open), ("closed", closed), ("all", sorted([*open, *closed]))):
            for repo in (self.repo, self.host_repo):  # `--repo` takes either spelling
                self.hosts.script("gh", ["issue", "list", "--repo", repo, "--label", DIGEST_LABEL, "--state", state],
                                  stdout=json.dumps([{"number": n} for n in numbers]))

    def script_pin(self, code=0, stderr=""):
        """Answer `gh issue pin`; it succeeds unless a test scripts it to fail."""
        self.hosts.script("gh", ["issue", "pin"], code=code, stderr=stderr)

    def pins(self):
        """The issue numbers `gh issue pin <n>` was called for, in order, failed attempts included."""
        out = []
        for a in self.hosts.calls("gh"):
            if a[:2] != ["issue", "pin"]:
                continue
            rest, skip = [], False
            for word in a[2:]:  # the number is the positional argument, wherever `--repo o/r` sits
                if skip or word.startswith("-"):
                    skip = not skip and word in ("--repo", "-R")
                else:
                    rest.append(word)
            out.append(int(rest[0]))
        return out


def ok_create(n):
    return {"stdout": f"https://github.com/o/r/issues/{n}\n"}


# -- cached projects -------------------------------------------------------------
# Built once per module and copied into each test (helpers.module_template). The
# tracker line stays "markdown" in the template: setUp sets it, as set_tracker
# rewrites the copy's yanf.toml from what it first reads.


def _git_repo(remote):
    def git_repo_with_origin(path):
        root = template_project(path)
        for args in (("init", "-q", "-b", "main"), ("config", "user.email", "test@example.com"),
                     ("config", "user.name", "Test"), ("remote", "add", "origin", remote)):
            subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)
    return git_repo_with_origin


TEMPLATES = {remote: template_steps(init_project, _git_repo(remote)) for remote in (GITHUB_REMOTE, TOKEN_REMOTE)}


class GitHubTest(ProjectTest):
    remote = GITHUB_REMOTE
    init = False  # the template is an initialized project

    def template(self):
        return TEMPLATES[self.remote]

    def setUp(self):
        template = module_template(self.template())  # before super().setUp(): a failed build leaves no dirs
        super().setUp()
        self.use_template(template)
        self.hosts = doubles.install(self, git=False)  # no test asserts on git calls
        self.gh = FakeGitHub(self.hosts)
        self.clock = RecordingClock()
        p = mock.patch.object(hostcli, "CLOCK", self.clock)
        p.start()
        self.addCleanup(p.stop)
        self.set_tracker('tracker = "github"')
        self.hosts.script("gh", ["api"], stdout="4242\n")  # child id, then the sub-issue link
        self.gh.serve_account()  # `gh api user`: a longer prefix than the catch-all, so it wins
        for cmd in (["label", "create"], ["issue", "edit"], ["issue", "close"], ["issue", "reopen"]):
            self.hosts.script("gh", cmd, stdout="")
        self.gh.script_creates([ok_create(n) for n in range(1, 20)])

    # -- project -----------------------------------------------------------------

    def set_tracker(self, toml):
        cfg = self.tmp / "yanf.toml"
        if not hasattr(self, "_template"):
            self._template = cfg.read_text()
        top, _, rest = self._template.partition('tracker = "markdown"\n')
        if toml.startswith("tracker ="):
            cfg.write_text(top + toml + "\n" + rest)
        else:
            cfg.write_text(top + rest + "\n" + toml + "\n")

    def epic_with_tasks(self, *names, **opts):
        self.approved_prd("login")
        self.ok("new", "epic", "login")
        for name in names or ("A", "B", "C"):
            self.ok("new", "task", "login", name, *opts.get(name, ()))

    def meta(self, ref):
        return Repo(Config.load(self.tmp)).get(ref).meta

    def set_status(self, ref, status):
        """Put a task in a status advance can't reach without a whole build (test project only)."""
        p = self.tmp / ".yanf/epics/login" / f"{ref}.md"
        p.write_text(re.sub(r"^status: .*$", f"status: {status}", p.read_text(), count=1, flags=re.M))

    # -- calls -------------------------------------------------------------------

    def sync(self, serve=True):
        if serve:
            self.gh.serve()
        start = len(self.hosts.calls("gh"))
        code, res = self.y("tracker", "sync")
        return code, res, self.hosts.calls("gh")[start:]

    def synced(self):
        code, res, calls = self.sync()
        self.assertEqual(code, 0, res["errors"])
        return res["data"], calls

    def writes(self, calls):
        return [c for c in calls if tuple(c[:2]) in WRITES or (c[:1] == ["api"] and "POST" in c)]

    def created(self, calls):
        return [c for c in calls if c[:2] == ["issue", "create"]]

    def issue_for(self, ref):
        return next(i for i in self.gh.issues().values() if f"yanf-ref:{ref}" in i["labels"])
