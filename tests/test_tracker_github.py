"""T-004: the GitHub tracker adapter, against the recording `gh` double.

The double answers from a static table, so `FakeGitHub` rebuilds the issues
and labels GitHub would hold from the recorded `gh` calls and serves them to
the next run's one read. The project's tasks are A, B and C (T-001…T-003)
under the epic `login`.
"""

import json
import re
import subprocess
import unittest
from unittest import mock

import doubles
from helpers import (
    ProjectTest,
    approve_prd,
    fill_sections_in,
    init_project,
    module_template,
    run_yanf,
    template_project,
    template_steps,
)
from yanf import hostcli
from yanf.artifacts import Repo
from yanf.config import Config
from yanf.trackers import github

GITHUB_REMOTE = "https://github.com/o/r.git"
TOKEN_REMOTE = "https://x-access-token:ghs_TESTSENTINEL@github.com/o/r.git"
BODY_SECRET = "UNIQUE-PRIVATE-DESCRIPTION-4004"
WRITES = {("issue", "create"), ("issue", "edit"), ("issue", "close"), ("issue", "reopen"), ("label", "create")}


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


class FakeGitHub:
    """Rebuilds GitHub's state from the recorded calls and the scripted create responses."""

    def __init__(self, hosts):
        self.hosts = hosts
        self.segments = []  # (create calls before this script, responses)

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


def epic_with_task_a(path):
    """BodyTest's project: the epic `login` with task A, whose description is BODY_SECRET."""
    root = template_project(path)
    run_yanf(root, "new", "epic", "login")
    run_yanf(root, "new", "task", "login", "A")
    fill_sections_in(root / ".yanf/epics/login/T-001.md", {"Description": BODY_SECRET})


TEMPLATES = {remote: template_steps(init_project, _git_repo(remote)) for remote in (GITHUB_REMOTE, TOKEN_REMOTE)}
BODY_TEMPLATE = template_steps(init_project, _git_repo(GITHUB_REMOTE), approve_prd, epic_with_task_a)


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


# ---------------------------------------------------------------------------
# preflight


class PreflightTest(GitHubTest):
    def test_visibility(self):
        # Merged from three tests (tests/condensed/rest.txt). Preflight only reads, and each case
        # scripts its own `gh repo view` answer, so the cases share one project.
        with self.subTest(case="ok_when_authenticated"):
            self.hosts.script("gh", ["repo", "view"], stdout='{"visibility":"PRIVATE"}')
            d = self.ok("tracker", "preflight")
            self.assertTrue(d["ok"])
            self.assertEqual(d["repository"], "o/r")
            self.assertEqual(d["warnings"], [])
            self.assertIn(["auth", "status", "--hostname", "github.com"], self.hosts.calls("gh"))
        with self.subTest(case="warns_when_public"):
            self.hosts.script("gh", ["repo", "view"], stdout='{"visibility":"PUBLIC"}')
            d = self.ok("tracker", "preflight")
            self.assertEqual(d["visibility"], "public")
            self.assertTrue(any("public" in w for w in d["warnings"]), d["warnings"])
            self.assertIn("public", d["detail"])
        with self.subTest(case="unknown_visibility_warns"):
            self.hosts.script("gh", ["repo", "view"], code=1, stderr="GraphQL: something")
            d = self.ok("tracker", "preflight")
            self.assertTrue(any("couldn't tell" in w for w in d["warnings"]))

    def test_auth_failure_is_exit_1_with_reason(self):
        self.hosts.script("gh", ["auth", "status"], code=1,
                          stderr="You are not logged into any GitHub hosts. Token: ghp_TESTSENTINEL\n")
        res = self.fails("tracker", "preflight", code=1, error="auth")
        self.assertIn("not logged into", res["errors"][0]["message"])
        self.assertNotIn("ghp_TESTSENTINEL", json.dumps(res))

    def test_no_origin_remote(self):
        self.git("remote", "remove", "origin")
        self.fails("tracker", "preflight", code=1, error="no-remote")


# ---------------------------------------------------------------------------
# creating and linking


class CreateTest(GitHubTest):
    def test_epic_and_three_tasks(self):
        self.epic_with_tasks()
        d, calls = self.synced()
        creates = self.created(calls)
        self.assertEqual(len(creates), 4)
        self.assertEqual([_opt(c, "--title") for c in creates],
                         ["epic/login: Login", "T-001: A", "T-002: B", "T-003: C"])
        self.assertIn("yanf-ref:epic/login", _opts(creates[0], "--label"))  # epic first
        self.assertEqual({r: self.meta(r)["tracker_ref"] for r in ("epic/login", "T-001", "T-002", "T-003")},
                         {"epic/login": "1", "T-001": "2", "T-002": "3", "T-003": "4"})
        links = [c for c in calls if c[:1] == ["api"] and "POST" in c]
        self.assertEqual([c[1] for c in links], ["repos/o/r/issues/1/sub_issues"] * 3)
        self.assertTrue(all("sub_issue_id=4242" in c for c in links))
        self.assertEqual([e.get("linked") for e in d["created"]], [None] + ["sub-issue"] * 3)
        # linked in the same run, right after each child's create
        kinds = [tuple(c[:2]) if c[0] != "api" else ("api", "POST" in c) for c in calls]
        first_task = kinds.index(("issue", "create"), kinds.index(("issue", "create")) + 1)
        self.assertEqual(kinds[first_task + 1:first_task + 3], [("api", False), ("api", True)])
        for c in creates:
            self.assertIn("yanf-ref", _opts(c, "--label"))

    def test_labels_on_create(self):
        self.epic_with_tasks("A", "B", A=("--impact", "high", "--likelihood", "high"))
        _, calls = self.synced()
        a = self.created(calls)[1]
        self.assertEqual(set(_opts(a, "--label")), {"yanf-ref", "yanf-ref:T-001", "yanf:open", "risk:high"})
        self.assertNotIn("risk:high", _opts(self.created(calls)[2], "--label"))

    def test_sub_issue_failure_lists_tasks_in_epic_body(self):
        self.epic_with_tasks()
        self.hosts.script("gh", ["api"], code=1, stderr="HTTP 404: Not Found")
        d, calls = self.synced()
        self.assertEqual([e.get("linked") for e in d["created"]], [None, "task-list", "task-list", "task-list"])
        # written right after each failed link, so a run that stops later keeps the list
        edits = [c for c in calls if c[:3] == ["issue", "edit", "1"]]
        self.assertEqual(len(edits), 3)
        self.assertIn("- [ ] #2 T-001: A", _opt(edits[0], "--body"))
        self.assertNotIn("#3", _opt(edits[0], "--body"))
        body = _opt(edits[-1], "--body")
        self.assertIn("- [ ] #2 T-001: A", body)
        self.assertIn("- [ ] #3 T-002: B", body)
        self.assertIn("- [ ] #4 T-003: C", body)
        # the task list stays: a second run with no changes writes nothing
        _, calls = self.synced()
        self.assertEqual(calls, [c for c in calls if c[:2] == ["issue", "list"]])
        self.assertEqual(len(calls), 1)
        # and its checkboxes follow the tasks
        self.set_status("T-002", "done")
        _, calls = self.synced()
        body = _opt([c for c in calls if c[:3] == ["issue", "edit", "1"]][0], "--body")
        self.assertIn("- [x] #3 T-002: B", body)

    def test_sub_issue_post_failure_falls_back(self):
        self.epic_with_tasks("A")
        self.hosts.script("gh", ["api", "repos/o/r/issues/2"], stdout="99\n")
        self.hosts.script("gh", ["api", "repos/o/r/issues/1/sub_issues"], code=1, stderr="HTTP 422: nope")
        d, _ = self.synced()
        self.assertEqual(d["created"][1]["linked"], "task-list")
        self.assertIn("#2 T-001: A", self.issue_for("epic/login")["body"])

    def test_links_only_in_the_creating_run(self):
        self.epic_with_tasks("A")
        self.synced()
        self.ok("new", "task", "login", "B")
        _, calls = self.synced()
        self.assertEqual(len(self.created(calls)), 1)
        self.assertEqual([c[1] for c in calls if c[:1] == ["api"] and "POST" in c], ["repos/o/r/issues/1/sub_issues"])
        self.assertNotIn(["api", "repos/o/r/issues/2", "--jq", ".id"], calls)

    def test_done_task_without_issue_is_created_then_closed(self):
        self.epic_with_tasks("A")
        self.set_status("T-001", "done")
        d, calls = self.synced()
        self.assertEqual([c[:3] for c in calls if c[:2] == ["issue", "close"]], [["issue", "close", "2"]])
        self.assertEqual(d["closed"], [{"ref": "T-001", "tracker_ref": "2"}])

    def test_discarded_task_without_issue_is_not_created(self):
        self.epic_with_tasks("A", "B")
        self.ok("advance", "T-002", "discarded", "--why", "not needed")
        _, calls = self.synced()
        self.assertEqual(len(self.created(calls)), 2)
        self.assertIsNone(self.meta("T-002")["tracker_ref"])


# ---------------------------------------------------------------------------
# diff-only reruns


class RerunTest(GitHubTest):
    def test_no_changes_is_one_read_and_no_writes(self):
        self.epic_with_tasks()
        self.synced()
        d, calls = self.synced()
        self.assertEqual(len(calls), 1, calls)
        self.assertEqual(calls[0][:2], ["issue", "list"])
        self.assertEqual(calls[0], ["issue", "list", "--repo", "github.com/o/r", "--label", "yanf-ref",
                                    "--state", "all", "--limit", "1000", "--json", "number,title,state,labels,body"])
        self.assertEqual((d["created"], d["updated"], d["closed"]), ([], [], []))

    def test_stopped_after_two_creates_then_rerun(self):
        self.epic_with_tasks()
        self.gh.script_creates([ok_create(1), ok_create(2), {"code": 1, "stderr": "HTTP 502: Bad Gateway"}])
        code, res, _ = self.sync()
        self.assertEqual(code, 1)
        self.assertEqual(res["errors"][0]["code"], "gh-failed")
        self.assertEqual(self.meta("T-001")["tracker_ref"], "2")
        self.assertIsNone(self.meta("T-002")["tracker_ref"])
        self.gh.script_creates([ok_create(3), ok_create(4)])
        _, calls = self.synced()
        self.assertEqual([_opt(c, "--title") for c in self.created(calls)], ["T-002: B", "T-003: C"])
        self.assertEqual(self.meta("T-003")["tracker_ref"], "4")

    def test_created_but_not_recorded_is_found_by_label(self):
        self.epic_with_tasks()
        self.synced()
        p = self.tmp / ".yanf/epics/login/T-002.md"
        p.write_text(re.sub(r"^tracker_ref: .*$", "tracker_ref:", p.read_text(), count=1, flags=re.M))
        self.assertIsNone(self.meta("T-002").get("tracker_ref"))
        d, calls = self.synced()
        self.assertEqual(self.created(calls), [])
        self.assertEqual(self.writes(calls), [])
        self.assertEqual(self.meta("T-002")["tracker_ref"], "3")
        self.assertEqual(d["updated"], [{"ref": "T-002", "tracker_ref": "3", "changes": ["recorded"]}])

    def test_recorded_issue_missing_from_the_read_is_not_recreated(self):
        self.epic_with_tasks("A")
        self.ok("tracker", "record", "T-001", "77")
        d, calls = self.synced()
        self.assertEqual([_opt(c, "--title") for c in self.created(calls)], ["epic/login: Login"])
        warning = next(w for w in d["warnings"] if "#77" in w)
        self.assertIn("`yanf-ref`", warning)
        self.assertIn("`yanf-ref:T-001`", warning)

    def test_too_many_issues_writes_nothing(self):
        self.epic_with_tasks()
        before = {p: p.read_bytes() for p in (self.tmp / ".yanf").rglob("*") if p.is_file()}
        items = [{"number": n, "title": "x", "state": "OPEN", "labels": [{"name": "yanf-ref"}], "body": ""}
                 for n in range(1, 1001)]
        self.hosts.script("gh", ["issue", "list"], stdout=json.dumps(items))
        code, res, calls = self.sync(serve=False)
        self.assertEqual(code, 1)
        self.assertEqual(res["errors"][0]["code"], "too-many-issues")
        self.assertEqual(len(calls), 1)
        after = {p: p.read_bytes() for p in (self.tmp / ".yanf").rglob("*") if p.is_file()}
        self.assertEqual(after, before)

    def test_labels_are_created_once(self):
        self.epic_with_tasks()
        _, calls = self.synced()
        made = [c[2] for c in calls if c[:2] == ["label", "create"]]
        self.assertEqual(len(made), len(set(made)))
        for name in ("yanf-ref", "yanf:open", "yanf:in-progress", "yanf:done", "risk:high", "yanf-ref:T-003"):
            self.assertIn(name, made)
        self.fill_task("T-001", "login")
        self.ok("advance", "T-001", "in-progress")
        _, calls = self.synced()
        self.assertTrue(self.writes(calls))
        self.assertEqual([c for c in calls if c[:2] == ["label", "create"]], [])
        self.ok("new", "task", "login", "D")
        _, calls = self.synced()
        self.assertEqual([c[2] for c in calls if c[:2] == ["label", "create"]], ["yanf-ref:T-004"])

    def test_label_list_only_on_runs_that_write(self):
        self.epic_with_tasks("A")
        self.synced()
        _, calls = self.synced()
        self.assertNotIn(["label", "list"], [c[:2] for c in calls])


# ---------------------------------------------------------------------------
# status, risk and state


class StatusTest(GitHubTest):
    def test_status_label_follows_the_task_and_done_closes(self):
        self.epic_with_tasks()
        self.synced()
        self.fill_task("T-001", "login")
        self.ok("advance", "T-001", "in-progress")
        d, calls = self.synced()
        edit = [c for c in calls if c[:3] == ["issue", "edit", "2"]]
        self.assertEqual(len(edit), 1)
        self.assertEqual(_opts(edit[0], "--add-label"), ["yanf:in-progress"])
        self.assertEqual(_opts(edit[0], "--remove-label"), ["yanf:open"])
        self.assertIn({"ref": "T-001", "tracker_ref": "2", "changes": ["body", "labels"]}, d["updated"])
        # the epic rolls up to in-progress too; nothing else is written
        self.assertEqual([c[:3] for c in self.writes(calls)], [["issue", "edit", "1"], ["issue", "edit", "2"]])
        self.set_status("T-001", "done")
        d, calls = self.synced()
        self.assertIn(["issue", "close", "2", "--repo", "github.com/o/r", "--reason", "completed"], calls)
        self.assertEqual(d["closed"], [{"ref": "T-001", "tracker_ref": "2"}])
        self.assertEqual(self.issue_for("T-001")["state"], "CLOSED")
        self.assertIn("yanf:done", self.issue_for("T-001")["labels"])
        _, calls = self.synced()
        self.assertEqual(self.writes(calls), [])

    def test_discarded_task_is_closed(self):
        self.epic_with_tasks()
        self.synced()
        self.ok("advance", "T-003", "discarded", "--why", "not needed")
        d, calls = self.synced()
        self.assertIn(["issue", "close", "4", "--repo", "github.com/o/r", "--reason", "not planned"], calls)
        self.assertEqual(d["closed"], [{"ref": "T-003", "tracker_ref": "4"}])
        # reopening the task reopens its issue
        self.ok("advance", "T-003", "open")
        _, calls = self.synced()
        self.assertIn(["issue", "reopen", "4", "--repo", "github.com/o/r"], calls)

    def test_status_map_override(self):
        self.set_tracker('[tracker]\ntype = "github"\n\n[tracker.status_map]\nin-progress = "doing"\n')
        self.epic_with_tasks("A")
        self.synced()
        self.fill_task("T-001", "login")
        self.ok("advance", "T-001", "in-progress")
        _, calls = self.synced()
        edit = [c for c in calls if c[:3] == ["issue", "edit", "2"]][0]
        self.assertEqual(_opts(edit, "--add-label"), ["yanf:doing"])
        self.assertIn("yanf:doing", self.issue_for("T-001")["labels"])

    def test_other_labels_are_left_alone(self):
        self.epic_with_tasks("A")
        self.synced()
        issues = self.gh.issues()
        issues[2]["labels"].add("bug")
        items = [{**i, "labels": [{"name": n} for n in sorted(i["labels"])]} for i in issues.values()]
        self.hosts.script("gh", ["issue", "list"], stdout=json.dumps(items))
        _, _, calls = self.sync(serve=False)
        self.assertEqual(self.writes(calls), [])

    def test_title_change_is_written(self):
        self.epic_with_tasks("A")
        self.synced()
        p = self.tmp / ".yanf/epics/login/T-001.md"
        p.write_text(re.sub(r"^title: .*$", "title: Renamed", p.read_text(), count=1, flags=re.M))
        _, calls = self.synced()
        edit = [c for c in calls if c[:3] == ["issue", "edit", "2"]][0]
        self.assertEqual(_opt(edit, "--title"), "T-001: Renamed")


# ---------------------------------------------------------------------------
# bodies and links


class BodyTest(GitHubTest):
    SECRET = BODY_SECRET

    def template(self):
        return BODY_TEMPLATE  # the epic with task A, filled with SECRET, as epic_with_tasks("A") makes it

    def test_minimal_body_by_default(self):
        _, calls = self.synced()
        body = _opt(self.created(calls)[1], "--body")
        self.assertNotIn(self.SECRET, body)
        self.assertNotIn(self.SECRET, json.dumps(calls))
        self.assertIn("T-001", body)
        self.assertIn("open", body)
        self.assertIn("https://github.com/o/r/blob/main/.yanf/epics/login/T-001.md", body)

    def test_sync_bodies_adds_the_text(self):
        self.set_tracker('[tracker]\ntype = "github"\nsync_bodies = true\n')
        _, calls = self.synced()
        self.assertIn(self.SECRET, _opt(self.created(calls)[1], "--body"))

    def test_long_bodies_are_cut(self):
        self.set_tracker('[tracker]\ntype = "github"\nsync_bodies = true\n')
        self.fill_sections(".yanf/epics/login/T-001.md", {"Technical Notes": "é" * 100_000})
        _, calls = self.synced()
        body = _opt(self.created(calls)[1], "--body")
        self.assertLessEqual(len(body), github.BODY_MAX_CHARS)
        self.assertLessEqual(len(body.encode()), github.BODY_MAX_BYTES)
        self.assertIn("Cut to fit", body)
        _, calls = self.synced()
        self.assertEqual(self.writes(calls), [])


class LinkTest(GitHubTest):
    remote = TOKEN_REMOTE

    def test_credentials_never_leave(self):
        self.epic_with_tasks()
        self.hosts.script("gh", ["repo", "view"], stdout='{"visibility":"PUBLIC"}')
        self.ok("tracker", "preflight")
        self.hosts.script("gh", ["api"], code=1, stderr="HTTP 404")  # the epic body gets a task list too
        d, calls = self.synced()
        self.assertEqual(len(self.created(calls)), 4)
        blob = json.dumps(self.hosts.calls("gh")) + json.dumps(d)
        for secret in ("ghs_TESTSENTINEL", "x-access-token", doubles.SENTINEL):
            self.assertNotIn(secret, blob)
        self.assertIn("https://github.com/o/r/blob/main/.yanf/epics/login/T-001.md",
                      _opt(self.created(calls)[1], "--body"))
        for p in [*(self.tmp / ".yanf").rglob("*"), self.tmp / "yanf.toml"]:
            if p.is_file():
                text = p.read_text(errors="replace")
                for secret in ("ghs_TESTSENTINEL", "x-access-token", doubles.SENTINEL):
                    self.assertNotIn(secret, text, p)

    def test_ssh_remote_gives_the_same_link(self):
        self.git("remote", "set-url", "origin", "git@github.com:o/r.git")
        self.epic_with_tasks("A")
        _, calls = self.synced()
        self.assertIn("https://github.com/o/r/blob/main/.yanf/epics/login/T-001.md",
                      _opt(self.created(calls)[1], "--body"))

    def test_hostname_has_no_port(self):
        self.git("remote", "set-url", "origin", "https://ghe.example.com:8443/team/r.git")
        self.epic_with_tasks("A")
        self.hosts.script("gh", ["repo", "view"], stdout='{"visibility":"PRIVATE"}')
        self.ok("tracker", "preflight")
        self.assertIn(["auth", "status", "--hostname", "ghe.example.com"], self.hosts.calls("gh"))
        _, calls = self.synced()
        api = [c for c in calls if c[:1] == ["api"]]
        self.assertEqual(len(api), 2)
        for c in api:
            self.assertEqual(_opt(c, "--hostname"), "ghe.example.com")
        self.assertIn("https://ghe.example.com:8443/team/r/blob/main/.yanf/epics/login/T-001.md",
                      _opt(self.created(calls)[1], "--body"))

    def test_github_on_port_443_is_github(self):
        self.git("remote", "set-url", "origin", "https://github.com:443/o/r.git")
        self.epic_with_tasks("A")
        _, calls = self.synced()
        api = [c for c in calls if c[:1] == ["api"]]
        self.assertEqual(len(api), 2)
        self.assertTrue(all("--hostname" not in c for c in api))

    def test_bad_remote_is_not_echoed(self):
        self.git("remote", "set-url", "origin", "https://x-access-token:ghs_TESTSENTINEL@example.com/just-one")
        self.epic_with_tasks("A")
        code, res, calls = self.sync()
        self.assertEqual(code, 1)
        self.assertEqual(res["errors"][0]["code"], "no-remote")
        self.assertNotIn("TESTSENTINEL", json.dumps(res))
        self.assertEqual(calls, [])


class ParseRemoteTest(unittest.TestCase):
    def test_forms(self):
        want = github.Remote("github.com", "o", "r")
        for url in ("https://github.com/o/r.git", "https://github.com/o/r", "https://github.com/o/r/",
                    TOKEN_REMOTE, "https://user:p%40ss@github.com/o/r.git", "git@github.com:o/r.git",
                    "ssh://git@github.com/o/r.git", "ssh://git@ssh.github.com:443/o/r.git", "github.com:o/r"):
            self.assertEqual(github.parse_remote(url), want, url)
        self.assertEqual(github.parse_remote("https://ghe.example.com/team/my.repo.git"),
                         github.Remote("ghe.example.com", "team", "my.repo"))

    def test_unparseable(self):
        for url in ("", "/srv/git/r.git", "https://github.com/o", "file:///tmp/r.git", "https://github.com/../r"):
            self.assertIsNone(github.parse_remote(url), url)

    def test_ports(self):
        ghe = github.parse_remote("https://u:ghs_TESTSENTINEL@ghe.example.com:8443/team/r.git")
        self.assertEqual(ghe.host, "ghe.example.com")
        self.assertEqual(ghe.repo, "ghe.example.com/team/r")
        self.assertEqual(ghe.web, "https://ghe.example.com:8443/team/r")
        for url in ("https://github.com:443/o/r.git", "ssh://git@github.com:22/o/r.git"):
            r = github.parse_remote(url)
            self.assertEqual((r.host, r.web), ("github.com", "https://github.com/o/r"), url)

    def test_web_link_has_no_credentials(self):
        r = github.parse_remote(TOKEN_REMOTE)
        self.assertEqual(r.web, "https://github.com/o/r")
        self.assertEqual(r.repo, "github.com/o/r")


# ---------------------------------------------------------------------------
# failures


class FailureTest(GitHubTest):
    def test_task_list_survives_an_interrupted_run(self):
        self.epic_with_tasks()
        self.hosts.script("gh", ["api"], code=1, stderr="HTTP 404: Not Found")  # no sub-issues (older GHE)
        self.gh.script_creates([ok_create(1), ok_create(2), {"code": 1, "stderr": "HTTP 502: Bad Gateway"}])
        code, res, _ = self.sync()
        self.assertEqual(code, 1)
        self.assertIn("- [ ] #2 T-001: A", self.issue_for("epic/login")["body"])  # written before the stop
        self.gh.script_creates([ok_create(3), ok_create(4)])
        _, calls = self.synced()
        body = self.issue_for("epic/login")["body"]
        for line in ("- [ ] #2 T-001: A", "- [ ] #3 T-002: B", "- [ ] #4 T-003: C"):
            self.assertIn(line, body)
        _, calls = self.synced()
        self.assertEqual(self.writes(calls), [])

    def test_failed_task_list_write_names_the_task(self):
        self.epic_with_tasks("A")
        self.hosts.script("gh", ["api"], code=1, stderr="HTTP 404: Not Found")
        self.hosts.script("gh", ["issue", "edit"], code=1, stderr="dial tcp: connection refused")
        code, res, _ = self.sync()
        self.assertEqual(code, 1)
        self.assertEqual(res["errors"][0]["code"], "unreachable")
        self.assertIn("T-001", res["errors"][0]["message"])
        self.assertIn("#2", res["errors"][0]["message"])

    def test_long_label_is_refused_before_any_write(self):
        self.approved_prd("login")
        self.ok("new", "epic", "login")
        self.set_tracker('[tracker]\ntype = "github"\n\n[tracker.status_map]\nopen = "' + "x" * 50 + '"\n')
        before = {p: p.read_bytes() for p in (self.tmp / ".yanf").rglob("*") if p.is_file()}
        code, res, calls = self.sync()
        self.assertEqual(code, 1)
        self.assertEqual(res["errors"][0]["code"], "label-too-long")
        self.assertIn("50", res["errors"][0]["message"])
        self.assertEqual(self.writes(calls), [])
        self.assertNotIn(["label", "list"], [c[:2] for c in calls])
        after = {p: p.read_bytes() for p in (self.tmp / ".yanf").rglob("*") if p.is_file()}
        self.assertEqual(after, before)

    def test_fifty_character_label_is_fine(self):
        self.approved_prd("login")
        self.ok("new", "epic", "login")
        self.set_tracker('[tracker]\ntype = "github"\n\n[tracker.status_map]\nopen = "' + "x" * 45 + '"\n')
        _, calls = self.synced()
        self.assertIn("yanf:" + "x" * 45, _opts(self.created(calls)[0], "--label"))

    def test_rate_limited_waits_then_fails(self):
        self.epic_with_tasks("A")
        self.hosts.script("gh", ["issue", "list"], code=1, stderr="API rate limit exceeded for user")
        code, res, calls = self.sync(serve=False)
        self.assertEqual(code, 1)
        self.assertEqual(res["errors"][0]["code"], "rate-limited")
        self.assertEqual(self.clock.sleeps, [2, 4, 8])
        self.assertEqual(self.writes(calls), [])

    def test_unreachable(self):
        self.epic_with_tasks("A")
        self.hosts.script("gh", ["issue", "list"], code=1, stderr="dial tcp: lookup api.github.com: no such host")
        code, res, _ = self.sync(serve=False)
        self.assertEqual(code, 1)
        self.assertEqual(res["errors"][0]["code"], "unreachable")
        self.assertIn("no such host", res["errors"][0]["message"])

    def test_auth_fails_part_way(self):
        self.epic_with_tasks()
        self.gh.script_creates([ok_create(1), {"code": 1, "stderr": "HTTP 401: Bad credentials (ghp_TESTSENTINEL)"}])
        code, res, _ = self.sync()
        self.assertEqual(code, 1)
        self.assertEqual(res["errors"][0]["code"], "auth")
        self.assertNotIn(doubles.SENTINEL, json.dumps(res))
        self.assertEqual(self.meta("epic/login")["tracker_ref"], "1")
        for ref in ("T-001", "T-002", "T-003"):
            self.assertIsNone(self.meta(ref).get("tracker_ref"), ref)
        log = (self.tmp / ".yanf/log.jsonl").read_text()
        self.assertNotIn(doubles.SENTINEL, log)


# ---------------------------------------------------------------------------
# lifecycle state


class StateTest(GitHubTest):
    def test_commit_dry_run_lists_the_recorded_files(self):
        self.epic_with_tasks()
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "start")
        self.synced()
        d = self.ok("commit", "--dry-run")
        for rel in (".yanf/epics/login/epic.md", ".yanf/epics/login/T-001.md", ".yanf/epics/login/T-002.md",
                    ".yanf/epics/login/T-003.md"):
            self.assertIn(rel, d["files"])

    def test_sync_logs_what_changed(self):
        self.epic_with_tasks("A")
        self.synced()
        entries = [json.loads(ln) for ln in (self.tmp / ".yanf/log.jsonl").read_text().splitlines()]
        syncs = [e for e in entries if e["event"] == "tracker-sync"]
        self.assertEqual(len(syncs), 1)
        self.assertEqual([c["ref"] for c in syncs[0]["created"]], ["epic/login", "T-001"])
        records = [e["ref"] for e in entries if e["event"] == "tracker-record"]
        self.assertEqual(records, ["epic/login", "T-001"])

    def test_record_takes_issue_numbers(self):
        self.epic_with_tasks("A")
        self.assertEqual(self.ok("tracker", "record", "T-001", "#12")["tracker_ref"], "12")
        self.fails("tracker", "record", "T-001", "PROJ-12", "--replace", code=1, error="bad-key")


if __name__ == "__main__":
    unittest.main()
