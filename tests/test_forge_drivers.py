"""T-006: `yanf forge` preflight and status, and the GitHub and GitLab drivers.

Every host call goes to the `gh` / `glab` doubles (tests/doubles.py). The test
project's stacked tasks are A <- B <- C; B has a pull request.
"""

import ast
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import doubles
from helpers import LIB, ProjectTest, cli, module_template, template_project
from yanf import components, forge, hostcli
from yanf.artifacts import Repo
from yanf.config import Config
from yanf.errors import YanfError, YanfFail
from yanf.forge import base
from yanf.forge.github import GitHubDriver
from yanf.forge.gitlab import GitLabDriver

SENTINEL = doubles.SENTINEL
FORGE_DIR = LIB / "yanf" / "forge"
GH_PR = "https://github.com/acme/app/pull/12"
GL_MR = "https://gitlab.com/acme/app/-/merge_requests/12"

GH_VIEW_ARGS = ["pr", "view", GH_PR, "--json",
                "state,reviewDecision,statusCheckRollup,baseRefName,headRefName,mergedAt,url,"
                "headRepositoryOwner,headRepository,isCrossRepository"]
GH_LIST_FIELDS = "url,number,state,headRepositoryOwner,headRepository,isCrossRepository"
RULES = "repos/{owner}/{repo}/rules/branches/"  # gh fills in {owner} and {repo}
FLAGS = ("pull_request_required", "force_push_blocked", "deletion_blocked")


def protection(branch, source, *flags):
    """`base_protection` as preflight reports it: the three flags in FLAGS order, all None if none given."""
    return {"branch": branch, **dict(zip(FLAGS, flags or (None, None, None))), "source": source}


def gh_head(cross=False, owner="acme"):
    return {"headRepositoryOwner": {"id": "U1", "login": owner}, "headRepository": {"id": "R1", "name": "app"},
            "isCrossRepository": cross}


def gl_head(source=7, target=7):
    return {"source_project_id": source, "target_project_id": target}


class RecordingClock:
    def __init__(self):
        self.sleeps = []

    def sleep(self, seconds):
        self.sleeps.append(seconds)


def gh_view(state="OPEN", review="APPROVED", rollup=(), base_ref="yanf/login/T-001", merged_at=None):
    return json.dumps({"state": state, "reviewDecision": review, "statusCheckRollup": list(rollup),
                       "baseRefName": base_ref, "headRefName": "yanf/login/T-002",
                       "mergedAt": merged_at, "url": GH_PR, **gh_head()})


def check_run(status="COMPLETED", conclusion="SUCCESS"):
    return {"__typename": "CheckRun", "name": "test", "status": status, "conclusion": conclusion}


def status_context(state="SUCCESS"):
    return {"__typename": "StatusContext", "context": "ci/legacy", "state": state}


def gl_view(state="opened", pipeline="success", target="yanf/login/T-001"):
    mr = {"iid": 12, "state": state, "target_branch": target, "source_branch": "yanf/login/T-002",
          "web_url": GL_MR, "merged_at": None, "head_pipeline": None, **gl_head()}
    if pipeline is not None:
        mr["head_pipeline"] = {"id": 99, "status": pipeline}
    return json.dumps(mr)


def gl_approvals(approved=True, left=0):
    return json.dumps({"approved": approved, "approvals_left": left, "approved_by": []})


FORGES = ("github", "gitlab")
CLI = {"github": "gh", "gitlab": "glab"}
OTHER_CLI = {"github": "glab", "gitlab": "gh"}
PR = {"github": GH_PR, "gitlab": GL_MR}
VIEW = {"github": ["pr", "view"], "gitlab": ["mr", "view"]}  # the status read


class AsTest:
    """A template build that runs `method(test)` as the test that first needs the template, with the
    template's project in place of the test's own, so the build's checks are that test's setup checks.
    `data` keeps what the build returned (the task refs)."""

    def __init__(self, method):
        self.method, self.test, self.data = method, None, None
        self.__name__ = method.__name__

    def __call__(self, path):
        test, root = self.test, template_project(path)
        root.mkdir()
        saved, test.tmp = test.tmp, root
        try:
            self.data = self.method(test)
        finally:
            test.tmp = saved


class ForgeProject(ProjectTest):
    """A project with tasks A <- B <- C; B has a pull request. One template, copied per test."""

    host = "github"
    init = False  # the project comes from BUILD's template

    def setUp(self):
        super().setUp()
        self.use_forge(self.host)

    def use_forge(self, host):
        """Make this test's project a fresh copy of the template, with fresh doubles and clock. Another host's
        project is the template moved to that host: B's pull request and the forge in yanf.toml."""
        self.host = host
        BUILD.test = self
        self.use_template(module_template(BUILD))
        self.A, self.B, self.C = BUILD.data
        if host != "github":
            self.set_pr(self.B, PR[host])
            self.set_forge(host)
        if getattr(self, "hosts", None) is not None:
            self.hosts.cleanup()  # a new git double would otherwise run the old one, which logs too
        self.hosts = doubles.install(self)
        self.clock = RecordingClock()
        patcher = mock.patch.object(hostcli, "CLOCK", self.clock)
        patcher.start()
        self.addCleanup(patcher.stop)

    def build_project(self):
        """The GitHub project, built once per module as a template."""
        self.ok("init")
        self.approved_prd()
        self.ok("new", "epic", "login")
        a = self.ok("new", "task", "login", "A")["ref"]
        b = self.ok("new", "task", "login", "B", "--depends", a)["ref"]
        c = self.ok("new", "task", "login", "C", "--depends", b)["ref"]
        self.set_pr(b, GH_PR)
        return a, b, c

    def set_pr(self, ref, url):
        repo = Repo(Config.load(self.tmp))
        task = repo.get(ref)
        task.meta["pr"] = url
        task.save()

    def set_forge(self, name):
        cfg = self.tmp / "yanf.toml"
        text = cfg.read_text()
        self.assertIn('forge = "github"', text)
        cfg.write_text(text.replace('forge = "github"', f'forge = "{name}"', 1))

    def stack_native(self, cli_name=None):
        cli_name = cli_name or ("gh" if self.host == "github" else "glab")
        self.hosts.script(cli_name, ["stack", "--help"], stdout="Usage: stack\n")
        if cli_name == "gh":
            self.hosts.script("gh", ["extension", "list"], stdout="")

    def assert_no_sentinel(self):
        for p in (self.tmp / ".yanf").rglob("*"):
            if p.is_file():
                self.assertNotIn(SENTINEL, p.read_text(encoding="utf-8", errors="replace"), str(p))
        self.assertNotIn(SENTINEL, (self.tmp / "yanf.toml").read_text())
        log = self.tmp / ".yanf" / "log.jsonl"
        if log.exists():
            self.assertNotIn(SENTINEL, log.read_text())

    def write_calls(self):
        """Host calls that would change something on the host."""
        reads = (["auth", "status"], ["stack", "--help"], ["extension", "list"], ["pr", "view"],
                 ["pr", "list"], ["mr", "view"], ["mr", "list"])
        out = []
        for name in ("gh", "glab"):
            for argv in self.hosts.calls(name):
                if any(argv[:len(r)] == r for r in reads):
                    continue
                if (argv[:1] == ["api"] and len(argv) == 2 and argv[1].endswith("/approvals")):
                    continue  # a GET: no method or field flags
                if name == "gh" and argv[:1] == ["api"] and len(argv) == 2 and argv[1].startswith(RULES):
                    continue  # the base branch's rules, also a GET with no flags
                out.append([name, *argv])
        return out

    def set_base(self, branch):
        """Name the base branch in yanf.toml, so the expected branch doesn't depend on git."""
        cfg = self.tmp / "yanf.toml"
        text = cfg.read_text()
        self.assertNotIn("[git]", text)
        cfg.write_text(text + f'\n[git]\nbase = "{branch}"\n')

    def rules(self, response=None, **kw):
        """Script the rules call: a list of rule types, a response (or list of them), or keywords."""
        if isinstance(response, list) and all(isinstance(t, str) for t in response):
            response, kw = None, {"stdout": json.dumps([{"type": t, "ruleset_id": 1} for t in response])}
        self.hosts.script("gh", ["api"], response, **kw)

    def rules_calls(self, cli_name="gh"):
        return [c for c in self.hosts.calls(cli_name) if c[:1] == ["api"]]

    def human(self, *argv):
        """Run a command without --json: (exit code, the lines it printed)."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main([*argv, "--root", str(self.tmp)])
        return code, out.getvalue().splitlines()


BUILD = AsTest(ForgeProject.build_project)


# ---------------------------------------------------------------------------
# preflight


class PreflightTest(ForgeProject):
    """Preflight on each host. Each test was a GitHub test and a GitLab twin; the subTest names the forge."""

    def test_reports_forge_authenticated_and_stacking(self):
        for host in FORGES:
            with self.subTest(forge=host):
                self.use_forge(host)
                data = self.ok("forge", "preflight")
                self.assertEqual(data["forge"], host)
                self.assertIs(data["authenticated"], True)
                self.assertEqual(data["stacking"], "chained")
                self.assertEqual((data["forge"], data["authenticated"], data["stacking"]), (host, True, "chained"))
                self.assertEqual(self.hosts.calls(CLI[host])[0], ["auth", "status"])
                self.assertEqual(self.hosts.calls(CLI[host])[:2], [["auth", "status"], ["stack", "--help"]])
                self.assertEqual(self.hosts.calls(OTHER_CLI[host]), [])
                self.assertNotIn(SENTINEL, json.dumps(data))
                self.assert_no_sentinel()

    def test_auth_failure_exits_1_with_reason(self):
        for host, stderr, kept in (
                ("github", f"You are not logged into any GitHub hosts. Token {SENTINEL} is invalid\n",
                 "not logged into any GitHub hosts"),
                ("gitlab", "gitlab.com: not logged in\n", "not logged in")):
            with self.subTest(forge=host):
                self.use_forge(host)
                self.hosts.script(CLI[host], ["auth", "status"], code=1, stderr=stderr)
                res = self.fails("forge", "preflight", code=1, error="auth")
                self.assertIn(kept, res["errors"][0]["message"])
                self.assertNotIn(SENTINEL, json.dumps(res))
                self.assertEqual(res["data"]["forge"], host)
                self.assertIs(res["data"]["authenticated"], False)
                self.assert_no_sentinel()

    def test_unreachable_host_exits_1_with_reason(self):
        for host, stderr, kept in (
                ("github", "error connecting to api.github.com\ncheck your internet connection\n", "api.github.com"),
                ("github", "dial tcp: lookup api.github.com: no such host\n", "api.github.com"),
                ("gitlab", "dial tcp: lookup gitlab.com: no such host\n", "gitlab.com")):
            with self.subTest(forge=host, stderr=stderr):
                if self.host != host:
                    self.use_forge(host)
                self.hosts.script(CLI[host], ["auth", "status"], code=1, stderr=stderr)
                res = self.fails("forge", "preflight", code=1, error="unreachable")
                self.assertIn(kept, res["errors"][0]["message"])

    def test_native_when_stack_help_succeeds(self):
        for host in FORGES:
            with self.subTest(forge=host):
                self.use_forge(host)
                self.stack_native()
                data = self.ok("forge", "preflight")
                self.assertEqual(data["stacking"], "native")
                self.assertIsNone(data["extension"])
                if host == "github":
                    self.assertIn(["extension", "list"], self.hosts.calls("gh"))
                else:
                    self.assertNotIn(["extension", "list"], self.hosts.calls("glab"))

    def test_preflight_declares_native_commands(self):
        def entry(*argv, rewrites, pushes):
            return {"command": " ".join(argv), "argv": list(argv), "rewrites": rewrites, "pushes": pushes}

        declared = {
            "github": {
                "submit": entry("gh", "stack", "submit", "--auto", "--open", rewrites=False, pushes=True),
                "restack": entry("gh", "stack", "sync", rewrites=True, pushes=True),
                "view": entry("gh", "stack", "view", "--json", rewrites=False, pushes=False),
                "init": entry("gh", "stack", "init", rewrites=False, pushes=False),
                "add": entry("gh", "stack", "add", rewrites=False, pushes=False),
            },
            "gitlab": {
                "submit": entry("glab", "stack", "sync", rewrites=True, pushes=True),
                "restack": entry("glab", "stack", "sync", rewrites=True, pushes=True),
            },
        }
        for host in FORGES:
            with self.subTest(forge=host):
                self.use_forge(host)
                native = self.ok("forge", "preflight")["native"]
                notes = {name: e.pop("note") for name, e in native.items()}
                self.assertEqual(native, declared[host])
                self.assertEqual(list(native), list(declared[host]))
                for name, note in notes.items():
                    self.assertIsInstance(note, str)
                    self.assertTrue(note.strip(), name)
                if host == "github":
                    for part in ("--force-with-lease", "--auto", "--open", "guarded push", "remote ref",
                                 "skips the editor", "drafts unless --open", "new and existing pull requests",
                                 "no ref check can see that"):
                        self.assertIn(part, notes["submit"])
                    self.assertNotIn("without a terminal", notes["submit"])
                    for name in ("init", "add"):
                        for part in ("moves no branch", "creates", "switches the current checkout",
                                     "another worktree", "pushes nothing"):
                            self.assertIn(part, " ".join(notes[name].split()), name)

    def test_every_call_rechecks(self):
        for host in FORGES:
            with self.subTest(forge=host):
                self.use_forge(host)
                cli = CLI[host]
                if host == "github":
                    self.hosts.script("gh", ["stack", "--help"], [{"stdout": "Usage\n"}, {"code": 1, "stderr": "gone\n"}])
                    self.hosts.script("gh", ["extension", "list"], stdout="")
                    self.hosts.script("gh", GH_VIEW_ARGS[:3], stdout=gh_view())
                else:
                    self.hosts.script("glab", ["stack", "--help"], [{"stdout": "Usage\n"}, {"code": 1, "stderr": "no\n"}])
                    self.hosts.script("glab", ["mr", "view"], stdout=gl_view())
                    self.hosts.script("glab", ["api"], stdout=gl_approvals())
                self.assertEqual(self.ok("forge", "preflight")["stacking"], "native")
                self.assertEqual(self.ok("forge", "status", self.B)["stacking"], "chained")
                self.assertEqual(self.hosts.calls(cli).count(["auth", "status"]), 2)
                self.assertEqual(self.hosts.calls(cli).count(["stack", "--help"]), 2)


class PreflightGitHubTest(ForgeProject):
    def test_third_party_stack_extension_is_not_native(self):
        self.stack_native()
        for listing in ("gh stack\tsomeone/gh-stack\tv0.4.1\n",
                        "gh dash\tdlvhdr/gh-dash\tv4.0.0\ngh stack\tsomeone/gh-stack\tv0.4.1\n",
                        "gh stack  someone/gh-stack  v0.4.1\n",
                        "gh stack\t\t\n"):
            with self.subTest(listing=listing):
                self.hosts.script("gh", ["extension", "list"], stdout=listing)
                data = self.ok("forge", "preflight")
                self.assertEqual(data["stacking"], "chained")
                self.assertTrue(data["extension"])
                self.assertIn(data["extension"], data["stacking_reason"])
        self.hosts.script("gh", ["extension", "list"], stdout="gh stack\tsomeone/gh-stack\tv0.4.1\n")
        self.assertEqual(self.ok("forge", "preflight")["extension"], "someone/gh-stack")

    def test_other_extensions_dont_block_native(self):
        self.stack_native()
        self.hosts.script("gh", ["extension", "list"], stdout="gh dash\tdlvhdr/gh-dash\tv4.0.0\n"
                                                              "gh stacked\tsomeone/gh-stacked\tv1\n")
        self.assertEqual(self.ok("forge", "preflight")["stacking"], "native")

    def test_extension_list_failing_means_chained(self):
        self.hosts.script("gh", ["stack", "--help"], stdout="Usage: stack\n")
        self.hosts.script("gh", ["extension", "list"], code=1, stderr="boom\n")
        data = self.ok("forge", "preflight")
        self.assertEqual(data["stacking"], "chained")
        self.assertIn("extension", data["stacking_reason"])

    def test_stack_help_failing_means_chained(self):
        self.hosts.script("gh", ["stack", "--help"], code=1, stderr='unknown command "stack" for "gh"\n')
        data = self.ok("forge", "preflight")
        self.assertEqual(data["stacking"], "chained")
        self.assertIn("unknown command", data["stacking_reason"])
        self.assertNotIn(["extension", "list"], self.hosts.calls("gh"))

    def test_preflight_takes_no_task(self):
        self.fails("forge", "preflight", self.B, code=2, error="usage")
        self.assertEqual(self.hosts.calls("gh"), [])

    def test_preflight_and_status_write_nothing(self):
        self.stack_native()
        self.hosts.script("gh", GH_VIEW_ARGS[:3], stdout=gh_view())
        before = {p: p.read_bytes() for p in (self.tmp / ".yanf").rglob("*") if p.is_file()}
        self.ok("forge", "preflight")
        self.ok("forge", "status", self.B)
        after = {p: p.read_bytes() for p in (self.tmp / ".yanf").rglob("*") if p.is_file()}
        self.assertEqual(before, after)
        self.assertEqual(self.write_calls(), [])
        self.assertEqual([c for c in self.hosts.calls("git") if "push" in c], [])
        self.assert_no_sentinel()


class BaseProtectionTest(ForgeProject):
    """T-050: `forge preflight` reports the base branch's protection; only that command asks for it."""

    BASE = "release/1.x"
    PREFLIGHT = [["auth", "status"], ["stack", "--help"]]  # what the shared preflight calls (chained)

    def setUp(self):
        super().setUp()
        self.set_base(self.BASE)

    def warnings(self, lines):
        return [line for line in lines if line.startswith("warning:")]

    def test_github_reports_the_rules_for_the_base_branch(self):
        self.rules(["deletion", "non_fast_forward", "pull_request", "required_signatures"])
        data = self.ok("forge", "preflight")
        self.assertEqual(data["base_protection"], protection(self.BASE, "rulesets", True, True, True))
        self.assertEqual(list(data["base_protection"]), ["branch", *FLAGS, "source"])
        self.assertEqual(self.hosts.calls("gh"), [*self.PREFLIGHT, ["api", RULES + self.BASE]])
        self.assertEqual(self.hosts.calls("glab"), [])
        code, lines = self.human("forge", "preflight")
        self.assertEqual(code, 0)
        self.assertEqual(len(lines), 2, lines)
        self.assertTrue(lines[0].startswith("github: authenticated · stacking: chained"), lines)
        for part in (self.BASE, "rulesets", "pull request required: yes", "force pushes blocked: yes",
                     "deletion blocked: yes"):
            self.assertIn(part, lines[1])
        self.assertEqual(self.warnings(lines), [])
        self.assertEqual(self.write_calls(), [])

    def test_github_rule_types(self):
        """Each flag follows its own rule type; other types, and entries that aren't rules, are ignored."""
        cases = (
            ([], (False, False, False)),
            ([{"type": "pull_request"}], (True, False, False)),
            ([{"type": "non_fast_forward"}], (False, True, False)),
            ([{"type": "deletion"}], (False, False, True)),
            ([{"type": "required_signatures"}, {"type": "PULL_REQUEST"}, {"type": "pull_request_x"}],
             (False, False, False)),
            (["pull_request", None, 7, {"type": ["deletion"]}, {"kind": "deletion"}, {"type": "deletion"}],
             (False, False, True)),
        )
        for listed, flags in cases:
            with self.subTest(rules=listed):
                self.rules(stdout=json.dumps(listed))
                self.assertEqual(self.ok("forge", "preflight")["base_protection"],
                                 protection(self.BASE, "rulesets", *flags))
        self.assertEqual(len(self.rules_calls()), len(cases))

    def test_no_pull_request_rule_warns(self):
        for listed, warned in (([], True), (["deletion", "non_fast_forward"], True), (["pull_request"], False)):
            with self.subTest(rules=listed):
                self.rules(listed)
                code, lines = self.human("forge", "preflight")
                self.assertEqual(code, 0)
                self.assertIn("pull request required: " + ("no" if warned else "yes"), lines[1])
                self.assertEqual(len(self.warnings(lines)), int(warned), lines)
                self.assertEqual(len(lines), 2 + int(warned), lines)
                if warned:
                    self.assertTrue(lines[2].startswith("warning:"), lines)
                    self.assertIn(self.BASE, lines[2])
                    self.assertIn("classic branch protection", lines[2])

    def test_a_failed_rules_call_is_unknown_not_a_failure(self):
        self.rules(["pull_request"])
        without = self.ok("forge", "preflight")
        self.assertIs(without.pop("base_protection")["pull_request_required"], True)
        failures = (
            ("host-error", {"code": 1, "stderr": f"gh: Not Found (HTTP 404) token {SENTINEL}\n"}, 1),
            ("unreachable", {"code": 1, "stderr": "dial tcp: lookup api.github.com: no such host\n"}, 1),
            ("rate-limited", {"code": 1, "stderr": "HTTP 403: API rate limit exceeded\n"}, 4),
            ("auth", {"code": 1, "stderr": "HTTP 401: Bad credentials\n"}, 1),
            ("host-error", {"stdout": "<html>not json</html>"}, 1),
            ("host-error", {"stdout": json.dumps({"message": "Not Found"})}, 1),
            ("host-error", {"stdout": ""}, 1),
        )
        for error, response, attempts in failures:
            with self.subTest(error=error, response=response):
                self.rules(response)
                before, self.clock.sleeps[:] = len(self.rules_calls()), []
                data = self.ok("forge", "preflight")  # ok and exit 0, as without the failure
                self.assertEqual(data.pop("base_protection"), protection(self.BASE, "rulesets"))
                self.assertEqual(data, without)
                self.assertEqual(len(self.rules_calls()) - before, attempts)
                self.assertEqual(self.clock.sleeps, [2, 4, 8] if attempts == 4 else [])
                code, lines = self.human("forge", "preflight")
                self.assertEqual(code, 0)
                self.assertEqual(len(lines), 2, lines)
                self.assertIn(f"couldn't be checked ({error})", lines[1])
                self.assertIn(self.BASE, lines[1])
                self.assertEqual(self.warnings(lines), [])
                self.assertNotIn(SENTINEL, json.dumps(data) + "\n".join(lines))
        self.assert_no_sentinel()

    def test_auth_failure_makes_no_rules_call(self):
        self.rules(["pull_request"])
        for error, stderr in (("auth", "You are not logged into any GitHub hosts\n"),
                              ("unreachable", "dial tcp: lookup api.github.com: no such host\n")):
            with self.subTest(error=error):
                self.hosts.script("gh", ["auth", "status"], code=1, stderr=stderr)
                res = self.fails("forge", "preflight", code=1, error=error)
                self.assertEqual([e["code"] for e in res["errors"]], [error])
                self.assertEqual(res["data"], {"forge": "github", "cli": "gh", "authenticated": False,
                                               "stacking": None,
                                               "base_protection": protection(self.BASE, "not-checked")})
                self.assertEqual(self.hosts.calls("gh"), [["auth", "status"]] * len(self.hosts.calls("gh")))
        self.assertEqual(self.rules_calls(), [])

    def test_gitlab_is_not_implemented_and_makes_no_call(self):
        self.use_forge("gitlab")
        self.set_base(self.BASE)
        self.hosts.script("glab", ["api"], stdout=json.dumps([{"type": "pull_request"}]))
        data = self.ok("forge", "preflight")
        self.assertEqual(data["base_protection"], protection(self.BASE, "not-implemented"))
        self.assertEqual(self.hosts.calls("glab"), self.PREFLIGHT)
        self.assertEqual(self.hosts.calls("gh"), [])
        code, lines = self.human("forge", "preflight")
        self.assertEqual(code, 0)
        self.assertEqual(len(lines), 2, lines)
        self.assertIn("not-implemented", lines[1])
        self.assertNotIn("couldn't be checked", lines[1])
        self.assertEqual(self.warnings(lines), [])

    def test_only_the_preflight_command_asks(self):
        """`forge status` and the shared `preflight(driver)` (open and restack call it) make no rules call."""
        self.rules(["pull_request"])
        self.hosts.script("gh", GH_VIEW_ARGS[:3], stdout=gh_view())
        self.ok("forge", "status", self.B)
        self.assertEqual(self.hosts.calls("gh"), [*self.PREFLIGHT, GH_VIEW_ARGS])
        check = forge.preflight(GitHubDriver(cwd=str(self.tmp), clock=self.clock))
        self.assertNotIn("base_protection", check)
        self.assertEqual(self.rules_calls(), [])


# ---------------------------------------------------------------------------
# status


class StatusTest(ForgeProject):
    """Status on each host. Each test was a GitHub test and a GitLab twin; the subTest names the forge."""

    def status(self, view, approvals=None):
        if self.host == "github":
            self.hosts.script("gh", GH_VIEW_ARGS[:3], stdout=view)
        else:
            self.hosts.script("glab", ["mr", "view"], stdout=view)
            self.hosts.script("glab", ["api"], stdout=approvals or gl_approvals())
        return self.ok("forge", "status", self.B)

    def test_state_review_ci_and_base(self):
        reads = {"github": [GH_VIEW_ARGS],
                 "gitlab": [["mr", "view", "12", "-F", "json"], ["api", "projects/:id/merge_requests/12/approvals"]]}
        for host, view in (("github", gh_view(rollup=[check_run(), status_context()])), ("gitlab", gl_view())):
            with self.subTest(forge=host):
                self.use_forge(host)
                data = self.status(view)
                self.assertEqual((data["state"], data["review_decision"], data["ci"], data["base"]),
                                 ("open", "approved", "success", "yanf/login/T-001"))
                self.assertEqual(data["task"], self.B)
                self.assertEqual(data["pr"], PR[host])
                for argv in reads[host]:
                    self.assertIn(argv, self.hosts.calls(CLI[host]))
                self.assertEqual(self.hosts.calls(OTHER_CLI[host]), [])
                self.assert_no_sentinel()

    def test_states(self):
        for forge_name, view, states in (
                ("github", gh_view, (("OPEN", "open"), ("MERGED", "merged"), ("CLOSED", "closed"))),
                ("gitlab", gl_view, (("opened", "open"), ("merged", "merged"), ("closed", "closed"),
                                     ("locked", "open")))):
            with self.subTest(forge=forge_name):
                self.use_forge(forge_name)
            for host, ours in states:
                with self.subTest(forge=forge_name, host=host):
                    self.assertEqual(self.status(view(state=host))["state"], ours)

    def test_review_decisions(self):  # setUp made the GitHub project
        for host, ours in (("APPROVED", "approved"), ("CHANGES_REQUESTED", "changes_requested"),
                           ("REVIEW_REQUIRED", "review_required"), ("", None), (None, None)):
            with self.subTest(forge="github", host=host):
                self.assertEqual(self.status(gh_view(review=host))["review_decision"], ours)
        with self.subTest(forge="gitlab"):
            self.use_forge("gitlab")
        for approvals, ours in ((gl_approvals(True, 0), "approved"), (gl_approvals(False, 1), "review_required"),
                                (gl_approvals(False, 0), None)):
            with self.subTest(forge="gitlab", approvals=approvals):
                self.assertEqual(self.status(gl_view(), approvals)["review_decision"], ours)

    def test_ci(self):  # setUp made the GitHub project
        cases = [
            ([], "none"),
            ([check_run()], "success"),
            ([check_run(conclusion="NEUTRAL"), check_run(conclusion="SKIPPED")], "success"),
            ([check_run(status="IN_PROGRESS", conclusion="")], "pending"),
            ([check_run(status="QUEUED", conclusion=None)], "pending"),
            ([check_run(), check_run(conclusion="FAILURE")], "failure"),
            ([check_run(conclusion="TIMED_OUT")], "failure"),
            ([check_run(conclusion="CANCELLED")], "failure"),
            ([status_context()], "success"),
            ([status_context("PENDING")], "pending"),
            ([status_context("EXPECTED")], "pending"),
            ([status_context("ERROR")], "failure"),
            ([check_run(), status_context("FAILURE")], "failure"),
            ([check_run(status="IN_PROGRESS", conclusion=""), status_context("FAILURE")], "failure"),
            ([check_run(), status_context("PENDING")], "pending"),
        ]
        for rollup, ci in cases:
            with self.subTest(forge="github", rollup=rollup):
                self.assertEqual(self.status(gh_view(rollup=rollup))["ci"], ci)
        with self.subTest(forge="github", rollup=None):
            self.assertEqual(self.status(gh_view().replace('"statusCheckRollup": []',
                                                           '"statusCheckRollup": null'))["ci"], "none")
        with self.subTest(forge="gitlab"):
            self.use_forge("gitlab")
        for pipeline, ci in ((None, "none"), ("success", "success"), ("failed", "failure"),
                             ("canceled", "failure"), ("running", "pending"), ("pending", "pending"),
                             ("created", "pending"), ("manual", "pending"), ("skipped", "none")):
            with self.subTest(forge="gitlab", pipeline=pipeline):
                self.assertEqual(self.status(gl_view(pipeline=pipeline))["ci"], ci)

    def test_no_pr_exits_1(self):
        for host in FORGES:
            with self.subTest(forge=host):
                self.use_forge(host)
                res = self.fails("forge", "status", self.A, code=1, error="no-pr")
                self.assertEqual(res["errors"][0]["ref"], self.A)
                self.assertFalse([c for c in self.hosts.calls(CLI[host]) if c[:1] == [VIEW[host][0]]])

    def test_rate_limited(self):
        for host, stderr in (("github", "HTTP 403: API rate limit exceeded\n"), ("gitlab", "429 Too Many Requests\n")):
            with self.subTest(forge=host):
                self.use_forge(host)
                self.hosts.script(CLI[host], VIEW[host], code=1, stderr=stderr)
                self.fails("forge", "status", self.B, code=1, error="rate-limited")
                self.assertEqual(self.clock.sleeps, [2, 4, 8])
                self.assertEqual(sum(1 for c in self.hosts.calls(CLI[host]) if c[:2] == VIEW[host]), 4)


class StatusGitHubTest(ForgeProject):
    def test_status_needs_a_task(self):
        self.fails("forge", "status", code=2, error="usage")

    def test_host_error_is_reported(self):
        self.hosts.script("gh", GH_VIEW_ARGS[:3], code=1, stderr="GraphQL: Could not resolve to a PullRequest\n")
        res = self.fails("forge", "status", self.B, code=1, error="host-error")
        self.assertIn("Could not resolve to a PullRequest", res["errors"][0]["message"])

    def test_rate_limit_then_success(self):
        self.hosts.script("gh", GH_VIEW_ARGS[:3], [{"code": 1, "stderr": "HTTP 429\n"}, {"stdout": gh_view()}])
        self.assertEqual(self.ok("forge", "status", self.B)["state"], "open")
        self.assertEqual(self.clock.sleeps, [2])


# ---------------------------------------------------------------------------
# config, loading and registration


class ConfigAndLoaderTest(ForgeProject):
    def test_unknown_forge_is_bad_config(self):
        self.set_forge("bitbucket")
        res = self.fails("forge", "preflight", code=2, error="bad-config")
        self.assertIn("bitbucket", res["errors"][0]["message"])
        self.assertEqual(self.hosts.calls("gh"), [])

    def test_missing_cli_is_no_cli(self):
        for host in FORGES:
            with self.subTest(forge=host):
                if host == "gitlab":
                    self.use_forge("github")
                    self.set_forge("gitlab")
                (self.hosts.bin / CLI[host]).unlink()
                with mock.patch.dict(os.environ, {"PATH": str(self.hosts.bin)}):
                    self.fails("forge", "preflight", code=2, error="no-cli")
                    self.fails("forge", "status", self.B, code=2, error="no-cli")

    def test_missing_action_module_is_not_implemented(self):
        with self.assertRaises(YanfError) as cm:
            forge.load_action("open", module="no_such_forge_action_xyz")
        self.assertEqual(cm.exception.code, "not-implemented")
        self.assertIn("open", cm.exception.message)

    def test_registered_action_with_missing_module_through_the_command(self):
        with mock.patch.dict(forge.ACTIONS, {"open": "no_such_forge_action_xyz"}):
            self.fails("forge", "open", self.B, code=2, error="not-implemented")
        self.assertEqual(self.hosts.calls("gh"), [])

    def fake_action(self, run):
        mod = types.ModuleType("yanf.forge.zz_fake_action")
        mod.run = run
        patches = (mock.patch.dict(sys.modules, {"yanf.forge.zz_fake_action": mod}),
                   mock.patch.dict(forge.ACTIONS, {"open": "zz_fake_action"}))
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def host_calls(self):
        return self.hosts.calls("gh") + self.hosts.calls("glab")

    def test_an_action_refuses_before_any_host_call(self):
        seen = {}

        def run(repo, driver, task):
            seen["calls_before"] = self.host_calls()
            raise YanfFail(f"{task.ref} has no PASS verify report", code="not-verified", ref=task.ref)

        self.fake_action(run)
        self.fails("forge", "open", self.B, code=1, error="not-verified")
        self.assertEqual(seen["calls_before"], [])
        self.assertEqual(self.host_calls(), [])

    def test_an_action_runs_preflight_itself_after_local_checks(self):
        seen = {}

        def run(repo, driver, task):
            seen["calls_before"] = self.host_calls()
            check = forge.preflight(driver)
            from yanf.output import Result
            return Result(data={"task": task.ref, "stacking": check["stacking"]})

        self.fake_action(run)
        self.stack_native()
        self.assertEqual(self.ok("forge", "open", self.B), {"task": self.B, "stacking": "native"})
        self.assertEqual(seen["calls_before"], [])
        self.assertEqual(self.hosts.calls("gh")[0], ["auth", "status"])

    def test_an_action_gets_the_auth_failure_from_its_own_preflight(self):
        self.fake_action(lambda repo, driver, task: forge.preflight(driver))
        self.hosts.script("gh", ["auth", "status"], code=1, stderr="not logged in\n")
        self.fails("forge", "open", self.B, code=1, error="auth")

    def test_broken_import_inside_an_action_is_not_hidden(self):
        missing = ModuleNotFoundError("No module named 'yanf_dep_xyz'", name="yanf_dep_xyz")
        with mock.patch("importlib.import_module", side_effect=missing), self.assertRaises(ModuleNotFoundError):
            forge.load_action("open")

    def test_actions_are_lazy_modules(self):
        self.assertEqual(forge.ACTIONS, {"open": "open", "restack": "restack"})
        self.assertEqual(forge.BUILTIN, ("preflight", "status"))

    def test_forge_is_a_known_script(self):
        self.assertIn("forge", cli.COMMANDS)
        self.assertIn("forge", components.KNOWN_SCRIPTS)
        self.assertNotIn("forge", components.PLANNED_SCRIPTS)
        self.assertEqual(set(cli.COMMANDS), components.KNOWN_SCRIPTS)


# Owner-approved exceptions to the merge|push name ban ("allow restack merge",
# 2026-12-03): restack's `_merge` is a local `git merge` of the new base into a
# dependent task's branch in its own worktree, not a pull request merge, and
# its pushes go through hostcli.push. Keep this list to exact (file, name) pairs.
ALLOWED_NAMES = {("restack.py", "_merge")}


class NoMergeNoPushTest(unittest.TestCase):
    def test_no_merge_or_push_method(self):
        for path in sorted(FORGE_DIR.glob("*.py")):
            tree = ast.parse(path.read_text())
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    if (path.name, node.name) in ALLOWED_NAMES:
                        continue
                    with self.subTest(file=path.name, name=node.name):
                        self.assertNotRegex(node.name.lower(), "merge|push")
        for cls in (GitHubDriver, GitLabDriver, base.Driver, base.BaseDriver):
            for name in dir(cls):
                self.assertNotRegex(name.lower(), "merge|push", f"{cls.__name__}.{name}")

    def test_no_merge_or_push_subcommand_in_argv(self):
        for path in (FORGE_DIR / "github.py", FORGE_DIR / "gitlab.py", FORGE_DIR / "base.py",
                     FORGE_DIR / "__init__.py"):
            text = path.read_text()
            self.assertNotRegex(text, r"""["'](merge|push)["']""", path.name)

    def test_parser_has_no_merge_action(self):
        parser = cli.build_parser()
        sub = next(a for a in parser._actions if a.dest == "command")
        forge_parser = sub.choices["forge"]
        action = next(a for a in forge_parser._actions if a.dest == "action")
        self.assertEqual(list(action.choices), ["preflight", "status", "open", "restack"])
        with self.assertRaises(SystemExit), mock.patch("sys.stderr"):
            parser.parse_args(["forge", "merge", "T-001"])


# ---------------------------------------------------------------------------
# the drivers, method by method


class DriverTest(unittest.TestCase):
    def setUp(self):
        self.hosts = doubles.install(self)
        self.clock = RecordingClock()
        self.gh = GitHubDriver(cwd=None, clock=self.clock)
        self.gl = GitLabDriver(cwd=None, clock=self.clock)

    # -- declarations

    def test_native_commands_are_pinned(self):
        def pinned(cmd):
            return (cmd.argv, cmd.rewrites, cmd.pushes)

        self.assertEqual(pinned(GitHubDriver.native_submit),
                         (("gh", "stack", "submit", "--auto", "--open"), False, True))
        self.assertEqual(pinned(GitHubDriver.native_restack), (("gh", "stack", "sync"), True, True))
        self.assertEqual(pinned(GitHubDriver.native_view), (("gh", "stack", "view", "--json"), False, False))
        self.assertEqual(pinned(GitHubDriver.native_init), (("gh", "stack", "init"), False, False))
        self.assertEqual(pinned(GitHubDriver.native_add), (("gh", "stack", "add"), False, False))
        self.assertEqual(pinned(GitLabDriver.native_submit), (("glab", "stack", "sync"), True, True))
        self.assertEqual(pinned(GitLabDriver.native_restack), (("glab", "stack", "sync"), True, True))
        self.assertEqual(GitHubDriver.native_submit.command, "gh stack submit --auto --open")
        self.assertEqual(GitHubDriver.native_names, ("submit", "restack", "view", "init", "add"))
        self.assertEqual(GitLabDriver.native_names, ("submit", "restack"))
        self.assertEqual(base.BaseDriver.native_names, ("submit", "restack"))
        for name in ("view", "init", "add"):
            self.assertFalse(hasattr(GitLabDriver, f"native_{name}"), name)
            self.assertFalse(hasattr(GitLabDriver, f"stack_{name}"), name)
        self.assertEqual((GitHubDriver.name, GitHubDriver.cli), ("github", "gh"))
        self.assertEqual((GitLabDriver.name, GitLabDriver.cli), ("gitlab", "glab"))

    def test_a_native_command_says_whether_it_pushes(self):
        with self.assertRaises(TypeError):
            base.NativeCommand(("gh", "stack", "x"), rewrites=False)
        cmd = base.NativeCommand(("gh", "stack", "x"), rewrites=False, pushes=True, note="why")
        self.assertEqual(cmd.as_dict(), {"command": "gh stack x", "argv": ["gh", "stack", "x"], "rewrites": False,
                                         "pushes": True, "note": "why"})
        self.assertEqual(base.NativeCommand(("gh",), rewrites=True, pushes=False).as_dict()["note"], "")

    def test_get_driver(self):
        cfg = mock.Mock(forge="github", root=Path("/x"))
        self.assertIsInstance(forge.get_driver(cfg), GitHubDriver)
        cfg.forge = "gitlab"
        self.assertIsInstance(forge.get_driver(cfg), GitLabDriver)
        cfg.forge = "gitea"
        with self.assertRaises(YanfError) as cm:
            forge.get_driver(cfg)
        self.assertEqual((cm.exception.code, cm.exception.exit_code), ("bad-config", 2))

    # -- auth

    def test_auth(self):
        for drv, name in ((self.gh, "gh"), (self.gl, "glab")):
            with self.subTest(cli=name):
                self.assertEqual(drv.auth(), {"authenticated": True})
                self.assertEqual(self.hosts.calls(name)[-1], ["auth", "status"])
                self.hosts.script(name, ["auth", "status"], code=1, stderr="not logged in\n")
                with self.assertRaises(YanfFail) as cm:
                    drv.auth()
                self.assertEqual(cm.exception.code, "auth")
                self.hosts.script(name, ["auth", "status"], code=1, stderr="Could not resolve host: x\n")
                with self.assertRaises(YanfFail) as cm:
                    drv.auth()
                self.assertEqual(cm.exception.code, "unreachable")
                self.assertIn("Could not resolve host", cm.exception.message)

    def test_auth_server_errors_are_unreachable(self):
        for drv, name in ((self.gh, "gh"), (self.gl, "glab")):
            for stderr in ("HTTP 502: Bad Gateway (https://api.github.com/user)\n",
                           "HTTP 500\n", "503 Service Unavailable\n", "504 Gateway Time-out\n"):
                with self.subTest(cli=name, stderr=stderr):
                    self.hosts.script(name, ["auth", "status"], code=1, stderr=stderr)
                    with self.assertRaises(YanfFail) as cm:
                        drv.auth()
                    self.assertEqual(cm.exception.code, "unreachable")
            for stderr in ("HTTP 401: Bad credentials\n", "The token is invalid\n", "HTTP 403\n"):
                with self.subTest(cli=name, stderr=stderr):
                    self.hosts.script(name, ["auth", "status"], code=1, stderr=stderr)
                    with self.assertRaises(YanfFail) as cm:
                        drv.auth()
                    self.assertEqual(cm.exception.code, "auth")

    # -- stacking

    def test_stacking(self):
        self.assertEqual(self.gh.stacking()["stacking"], "chained")
        self.assertEqual(self.gl.stacking()["stacking"], "chained")
        self.hosts.script("gh", ["stack", "--help"], stdout="Usage\n")
        self.hosts.script("gh", ["extension", "list"], stdout="")
        self.hosts.script("glab", ["stack", "--help"], stdout="Usage\n")
        self.assertEqual(self.gh.stacking(), {"stacking": "native", "stacking_reason": None, "extension": None})
        self.assertEqual(self.gl.stacking(), {"stacking": "native", "stacking_reason": None, "extension": None})
        self.assertEqual(self.hosts.calls("glab")[-1], ["stack", "--help"])
        self.assertNotIn(["extension", "list"], self.hosts.calls("glab"))

    def test_first_party_stack_extension_owner(self):
        self.hosts.script("gh", ["stack", "--help"], stdout="Usage\n")
        for listing, native in (("gh stack\tgithub/gh-stack\tv1.0.0\n", True),
                                ("gh stack\tcli/gh-stack\tv1.0.0\n", True),
                                ("gh stack\tgithub.com/github/gh-stack\tv1.0.0\n", True),
                                ("gh stack  github/gh-stack  v1.0.0\n", True),
                                ("gh stack\tgithubx/gh-stack\tv1.0.0\n", False),
                                ("gh stack\tsomeone/github-stack\tv1.0.0\n", False),
                                # the repo is read by position, not as "the first column with a /"
                                ("gh stack\tsomeone/gh-stack\tgithub/gh-stack\n", False),
                                ("gh stack\t\tgithub/gh-stack\n", False),
                                ("gh stack/x\tgithub/gh-stack\tv1\ngh stack\tsomeone/gh-stack\tv1\n", False),
                                # another host's `github` owner is not GitHub's
                                ("gh stack\tghe.example.com/github/gh-stack\tv1.0.0\n", False),
                                ("gh stack\tgithub.com.evil.test/github/gh-stack\tv1.0.0\n", False),
                                ("gh stack\tgithub/gh-stack/extra\tv1.0.0\n", False),
                                ("gh stack\tgithub/other-stack\tv1.0.0\n", False)):
            with self.subTest(listing=listing):
                self.hosts.script("gh", ["extension", "list"], stdout=listing)
                self.assertEqual(self.gh.stacking()["stacking"] == "native", native)

    # -- find

    def test_find_pr_github(self):
        self.assertIsNone(self._gh_find("[]"))
        found = self._gh_find(json.dumps([
            {"url": "https://github.com/acme/app/pull/3", "number": 3, "state": "CLOSED", **gh_head()},
            {"url": GH_PR, "number": 12, "state": "OPEN", **gh_head()}]))
        self.assertEqual(found, {"url": GH_PR, "number": 12, "state": "open", "cross_repo": False,
                                 "head_repo": "acme/app"})
        found = self._gh_find(json.dumps([{"url": GH_PR, "number": 12, "state": "MERGED", **gh_head()},
                                          {"url": "https://github.com/acme/app/pull/3", "number": 3,
                                           "state": "CLOSED", **gh_head()}]))
        self.assertEqual(found["state"], "merged")
        self.assertEqual(self.hosts.calls("gh")[-1],
                         ["pr", "list", "--head", "yanf/login/T-002", "--state", "all", "--json", GH_LIST_FIELDS])

    def test_find_pr_github_ignores_forks(self):
        fork = {"url": "https://github.com/acme/app/pull/40", "number": 40, "state": "OPEN",
                **gh_head(cross=True, owner="stranger")}
        self.assertIsNone(self._gh_find(json.dumps([fork])))
        unsaid = {"url": "https://github.com/acme/app/pull/41", "number": 41, "state": "OPEN"}
        self.assertIsNone(self._gh_find(json.dumps([unsaid])), "no isCrossRepository: not known to be ours")
        ours = {"url": GH_PR, "number": 12, "state": "CLOSED", **gh_head()}
        self.assertEqual(self._gh_find(json.dumps([fork, ours]))["url"], GH_PR)

    def _gh_find(self, stdout):
        self.hosts.script("gh", ["pr", "list"], stdout=stdout)
        return self.gh.find_pr("yanf/login/T-002")

    def test_find_pr_gitlab(self):
        self.hosts.script("glab", ["mr", "list"], stdout="[]")
        self.assertIsNone(self.gl.find_pr("yanf/login/T-002"))
        self.hosts.script("glab", ["mr", "list"], stdout=json.dumps(
            [{"iid": 12, "web_url": GL_MR, "state": "opened", **gl_head()}]))
        self.assertEqual(self.gl.find_pr("yanf/login/T-002"), {"url": GL_MR, "number": 12, "state": "open",
                                                               "cross_repo": False, "head_repo": 7})
        self.assertEqual(self.hosts.calls("glab")[-1],
                         ["mr", "list", "--source-branch", "yanf/login/T-002", "--all", "-F", "json"])

    def test_find_pr_gitlab_ignores_forks(self):
        fork = {"iid": 40, "web_url": GL_MR.replace("/12", "/40"), "state": "opened", **gl_head(source=99)}
        unsaid = {"iid": 41, "web_url": GL_MR.replace("/12", "/41"), "state": "opened"}
        self.hosts.script("glab", ["mr", "list"], stdout=json.dumps([fork, unsaid]))
        self.assertIsNone(self.gl.find_pr("yanf/login/T-002"))
        ours = {"iid": 12, "web_url": GL_MR, "state": "merged", **gl_head()}
        self.hosts.script("glab", ["mr", "list"], stdout=json.dumps([fork, ours]))
        self.assertEqual(self.gl.find_pr("yanf/login/T-002")["url"], GL_MR)

    # -- view

    def test_view_pr_github(self):
        self.hosts.script("gh", ["pr", "view"], stdout=gh_view(state="MERGED", merged_at="2026-12-01T00:00:00Z",
                                                               rollup=[check_run()]))
        self.assertEqual(self.gh.view_pr(GH_PR), {
            "url": GH_PR, "state": "merged", "review_decision": "approved", "ci": "success",
            "base": "yanf/login/T-001", "head": "yanf/login/T-002", "merged_at": "2026-12-01T00:00:00Z",
            "cross_repo": False, "head_repo": "acme/app"})
        self.assertEqual(self.hosts.calls("gh")[-1], GH_VIEW_ARGS)

    def test_view_pr_reports_a_fork(self):
        view = json.loads(gh_view())
        view.update(gh_head(cross=True, owner="stranger"))
        self.hosts.script("gh", ["pr", "view"], stdout=json.dumps(view))
        got = self.gh.view_pr(GH_PR)
        self.assertEqual((got["cross_repo"], got["head_repo"]), (True, "stranger/app"))
        view.update(headRepositoryOwner=None, headRepository=None)
        del view["isCrossRepository"]
        self.hosts.script("gh", ["pr", "view"], stdout=json.dumps(view))
        got = self.gh.view_pr(GH_PR)
        self.assertEqual((got["cross_repo"], got["head_repo"]), (None, None))
        mr = json.loads(gl_view())
        mr.update(gl_head(source=99))
        self.hosts.script("glab", ["mr", "view"], stdout=json.dumps(mr))
        self.hosts.script("glab", ["api"], stdout=gl_approvals())
        got = self.gl.view_pr(GL_MR)
        self.assertEqual((got["cross_repo"], got["head_repo"]), (True, 99))

    def test_view_pr_gitlab(self):
        self.hosts.script("glab", ["mr", "view"], stdout=gl_view(state="merged", pipeline="failed"))
        self.hosts.script("glab", ["api"], stdout=gl_approvals(False, 2))
        self.assertEqual(self.gl.view_pr(GL_MR), {
            "url": GL_MR, "state": "merged", "review_decision": "review_required", "ci": "failure",
            "base": "yanf/login/T-001", "head": "yanf/login/T-002", "merged_at": None,
            "cross_repo": False, "head_repo": 7})
        self.assertEqual(self.hosts.calls("glab")[-2:], [["mr", "view", "12", "-F", "json"],
                                                         ["api", "projects/:id/merge_requests/12/approvals"]])

    def test_gitlab_mr_reference(self):
        for ref in (GL_MR, GL_MR + "/diffs", "12", 12, "https://gitlab.example.com/a/b/c/-/merge_requests/12#n"):
            with self.subTest(ref=ref):
                self.assertEqual(self.gl.iid(ref), "12")
        for bad in ("https://gitlab.com/acme/app/-/issues/12", "", "-12", "12; rm"):
            with self.subTest(bad=bad), self.assertRaises(YanfFail) as cm:
                self.gl.iid(bad)
            self.assertEqual(cm.exception.code, "bad-pr")

    def test_github_pr_reference_is_checked(self):
        with self.assertRaises(YanfFail) as cm:
            self.gh.view_pr("--repo=evil/x")
        self.assertEqual(cm.exception.code, "bad-pr")
        self.assertEqual(self.hosts.calls("gh"), [])

    def test_approvals_gitlab(self):
        self.hosts.script("glab", ["api"], stdout=gl_approvals(True, 0))
        self.assertEqual(self.gl.approvals("12"), "approved")

    def test_unexpected_host_output(self):
        self.hosts.script("gh", ["pr", "view"], stdout="not json")
        with self.assertRaises(YanfFail) as cm:
            self.gh.view_pr(GH_PR)
        self.assertEqual(cm.exception.code, "host-error")
        self.hosts.script("gh", ["pr", "view"], stdout=gh_view(state="DRAFTY"))
        with self.assertRaises(YanfFail) as cm:
            self.gh.view_pr(GH_PR)
        self.assertEqual(cm.exception.code, "host-error")
        self.hosts.script("glab", ["mr", "view"], stdout=gl_view(state="weird"))
        self.hosts.script("glab", ["api"], stdout=gl_approvals())
        with self.assertRaises(YanfFail) as cm:
            self.gl.view_pr(GL_MR)
        self.assertEqual(cm.exception.code, "host-error")

    # -- create

    def test_create_pr_github(self):
        self.hosts.script("gh", ["pr", "create"], stdout=f"Creating pull request\n{GH_PR}\n")
        self.assertEqual(self.gh.create_pr("yanf/login/T-001", "yanf/login/T-002", "T-002: B", "body text"), GH_PR)
        argv = self.hosts.calls("gh")[-1]
        self.assertEqual(argv[:7], ["pr", "create", "--base", "yanf/login/T-001", "--head", "yanf/login/T-002",
                                    "--title=T-002: B"])
        self.assertEqual(argv[7], "--body-file")
        self.assertEqual(len(argv), 9)
        self.assertFalse(Path(argv[8]).exists(), "the body file is removed afterwards")

    def test_create_pr_github_body_file_content(self):
        seen = {}
        real_run = hostcli.run

        def spy(argv, cwd=None, clock=None):
            if argv[:2] == ["gh", "pr"]:
                seen["body"] = Path(argv[argv.index("--body-file") + 1]).read_text(encoding="utf-8")
            return real_run(argv, cwd=cwd, clock=clock)

        self.hosts.script("gh", ["pr", "create"], stdout=f"{GH_PR}\n")
        with mock.patch.object(hostcli, "run", spy):
            self.gh.create_pr("b", "h", "t", "# Body\n\nwith ünïcode\n")
        self.assertEqual(seen["body"], "# Body\n\nwith ünïcode\n")

    def test_create_pr_gitlab(self):
        self.hosts.script("glab", ["mr", "create"], stdout=f"Creating merge request\n{GL_MR}\n")
        self.assertEqual(self.gl.create_pr("yanf/login/T-001", "yanf/login/T-002", "T-002: B", "body"), GL_MR)
        self.assertEqual(self.hosts.calls("glab")[-1],
                         ["mr", "create", "--target-branch", "yanf/login/T-001", "--source-branch",
                          "yanf/login/T-002", "--title=T-002: B", "--description=body", "--yes"])

    def test_gitlab_refuses_an_oversize_description(self):
        from yanf.forge import gitlab
        self.hosts.script("glab", ["mr", "create"], stdout=f"{GL_MR}\n")
        at_limit = "x" * gitlab.MAX_DESCRIPTION_BYTES
        self.assertEqual(self.gl.create_pr("b", "h", "t", at_limit), GL_MR)
        for body in ("x" * (gitlab.MAX_DESCRIPTION_BYTES + 1), "é" * (gitlab.MAX_DESCRIPTION_BYTES // 2 + 1)):
            with self.assertRaises(YanfFail) as cm:
                self.gl.create_pr("b", "h", "t", body)
            self.assertEqual(cm.exception.code, "body-too-large")
        self.assertEqual(len(self.hosts.calls("glab")), 1)
        self.assertLess(gitlab.MAX_DESCRIPTION_BYTES + len("--description="), 131072)

    def test_create_pr_failure_and_no_url(self):
        for drv, name, sub in ((self.gh, "gh", ["pr", "create"]), (self.gl, "glab", ["mr", "create"])):
            with self.subTest(cli=name):
                self.hosts.script(name, sub, code=1, stderr="a pull request already exists\n")
                with self.assertRaises(YanfFail) as cm:
                    drv.create_pr("b", "h", "t", "x")
                self.assertEqual(cm.exception.code, "host-error")
                self.assertIn("already exists", cm.exception.message)
                self.hosts.script(name, sub, stdout="done\n")
                with self.assertRaises(YanfFail):
                    drv.create_pr("b", "h", "t", "x")

    def test_branch_arguments_cannot_be_flags(self):
        with self.assertRaises(YanfFail) as cm:
            self.gh.create_pr("--web", "h", "t", "x")
        self.assertEqual(cm.exception.code, "bad-branch")
        with self.assertRaises(YanfFail):
            self.gl.retarget(GL_MR, "-x")
        with self.assertRaises(YanfFail):
            self.gh.find_pr("--state")
        self.assertEqual(self.hosts.calls("gh") + self.hosts.calls("glab"), [])

    # -- base protection

    def test_branch_protection(self):
        self.hosts.script("gh", ["api"], stdout=json.dumps([{"type": "deletion"}]))
        self.assertEqual(self.gh.branch_protection("release/1.x"),
                         protection("release/1.x", "rulesets", False, False, True))
        self.assertEqual(self.hosts.calls("gh"), [["api", RULES + "release/1.x"]])
        self.assertEqual(self.gl.branch_protection("main"), protection("main", "not-implemented"))
        self.assertEqual(self.hosts.calls("glab"), [])

    def test_a_protection_branch_that_reads_as_a_flag_is_never_sent(self):
        self.hosts.script("gh", ["api"], stdout="[]")
        for bad in ("--method=DELETE", "-X", "a b", ""):
            with self.subTest(branch=bad), self.assertRaises(YanfFail) as cm:
                self.gh.branch_protection(bad)
            self.assertEqual(cm.exception.code, "bad-branch")
        self.assertEqual(self.hosts.calls("gh"), [])

    # -- retarget

    def test_retarget(self):
        self.hosts.script("gh", ["pr", "edit"], stdout=f"{GH_PR}\n")
        self.gh.retarget(GH_PR, "main")
        self.assertEqual(self.hosts.calls("gh")[-1], ["pr", "edit", GH_PR, "--base", "main"])
        self.hosts.script("glab", ["mr", "update"], stdout="ok\n")
        self.gl.retarget(GL_MR, "main")
        self.assertEqual(self.hosts.calls("glab")[-1], ["mr", "update", "12", "--target-branch", "main"])
        self.hosts.script("gh", ["pr", "edit"], code=1, stderr="nope\n")
        with self.assertRaises(YanfFail) as cm:
            self.gh.retarget(GH_PR, "main")
        self.assertEqual(cm.exception.code, "host-error")

    # -- native commands

    def test_run_native_non_rewriting(self):
        self.hosts.script("gh", ["stack", "submit"], stdout="submitted\n")
        r = self.gh.run_native(self.gh.native_submit)
        self.assertEqual(r.stdout, "submitted\n")
        self.assertEqual(self.hosts.calls("gh"), [["stack", "submit", "--auto", "--open"]])

    def test_run_native_rewriting_needs_a_person(self):
        for drv, cmd in ((self.gh, self.gh.native_restack), (self.gl, self.gl.native_submit),
                         (self.gl, self.gl.native_restack)):
            with self.subTest(cmd=cmd.command):
                with self.assertRaises(YanfFail) as cm:
                    drv.run_native(cmd)
                self.assertEqual(cm.exception.code, "needs-person")
                self.assertIn(cmd.command, cm.exception.message)
        self.assertEqual(self.hosts.calls("gh") + self.hosts.calls("glab"), [])

    def test_run_native_only_runs_declared_commands(self):
        with self.assertRaises(YanfError) as cm:
            self.gh.run_native(base.NativeCommand(("gh", "pr", "close", "1"), rewrites=False, pushes=False))
        self.assertEqual((cm.exception.code, cm.exception.exit_code), ("usage", 2))
        with self.assertRaises(YanfError):
            self.gh.run_native(self.gl.native_submit)
        self.assertEqual(self.hosts.calls("gh"), [])

    def test_run_native_matches_a_declaration_by_identity(self):
        """An equal copy of a declared command isn't the declaration: nothing a caller builds can run."""
        self.hosts.script("gh", ["stack"], stdout="ran\n")
        for name in GitHubDriver.native_names:
            declared = getattr(self.gh, f"native_{name}")
            copy = base.NativeCommand(*declared)
            self.assertEqual(copy, declared)
            self.assertIsNot(copy, declared)
            with self.subTest(name=name), self.assertRaises(YanfError) as cm:
                self.gh.run_native(copy)
            self.assertEqual((cm.exception.code, cm.exception.exit_code), ("usage", 2))
        self.assertEqual(self.hosts.calls("gh"), [])

    def test_run_native_runs_the_declared_argv_only(self):
        """`run_native` takes no arguments for the command: a non-zero exit is a host-error, as before."""
        self.hosts.script("gh", ["stack"], stdout="ran\n")
        self.gh.run_native(self.gh.native_view)
        self.assertEqual(self.hosts.calls("gh"), [["stack", "view", "--json"]])
        with self.assertRaises(TypeError):
            self.gh.run_native(self.gh.native_add, "--force")
        self.assertEqual(self.hosts.calls("gh"), [["stack", "view", "--json"]])

    def test_run_native_failure(self):
        self.hosts.script("gh", ["stack", "submit"], code=1, stderr="stack broke\n")
        with self.assertRaises(YanfFail) as cm:
            self.gh.run_native(self.gh.native_submit)
        self.assertEqual(cm.exception.code, "host-error")
        self.assertIn("`gh stack submit` failed: stack broke", cm.exception.message)
        self.assertEqual(self.hosts.calls("gh"), [["stack", "submit", "--auto", "--open"]])

    # -- the gh stack methods (GitHub only)

    STACK_CALLS = {
        "view": (lambda d: d.stack_view(), ["stack", "view", "--json"]),
        "init": (lambda d: d.stack_init("main", ["a", "b"]), ["stack", "init", "--base", "main", "a", "b"]),
        "add": (lambda d: d.stack_add("b"), ["stack", "add", "b"]),
        "submit": (lambda d: d.stack_submit(), ["stack", "submit", "--auto", "--open"]),
    }

    def gh_in(self, name="repo"):
        """A GitHub driver whose `cwd` is a fresh directory, and that directory as the doubles record it."""
        where = tempfile.mkdtemp(prefix=f"yanf-{name}-")
        self.addCleanup(shutil.rmtree, where, True)
        return GitHubDriver(cwd=where, clock=self.clock), os.path.realpath(where)

    def test_stack_methods_run_their_argv_in_the_drivers_cwd(self):
        drv, where = self.gh_in()
        _, elsewhere = self.gh_in("elsewhere")
        self.hosts.script("gh", ["stack"], stdout="here\n", cwd=where)
        self.hosts.script("gh", ["stack"], stdout="elsewhere\n", code=1)
        for name, (call, argv) in self.STACK_CALLS.items():
            with self.subTest(name=name):
                r = call(drv)
                self.assertIsInstance(r, hostcli.Completed)
                self.assertEqual((r.code, r.stdout), (0, "here\n"))
                self.assertEqual(self.hosts.calls_with_cwd("gh")[-1], (argv, where))
        self.assertEqual(self.hosts.calls_with_cwd("gh"), [(argv, where) for _, argv in self.STACK_CALLS.values()])
        self.assertNotEqual(where, elsewhere)
        self.assertFalse([c for c in self.hosts.calls_with_cwd("gh") if c[1] != where])

    def test_stack_init_names_the_chain_bottom_first(self):
        self.hosts.script("gh", ["stack", "init"], stdout="ok\n")
        self.gh.stack_init("main", ("yanf/login/T-001", "yanf/login/T-002", "yanf/login/T-003"))
        self.gh.stack_init("release/1.x", ["only"])
        self.assertEqual(self.hosts.calls("gh"), [
            ["stack", "init", "--base", "main", "yanf/login/T-001", "yanf/login/T-002", "yanf/login/T-003"],
            ["stack", "init", "--base", "release/1.x", "only"]])

    def test_stack_methods_return_the_exit_code(self):
        for name, (call, argv) in self.STACK_CALLS.items():
            for code in (2, 5, 8, 9, 1, 4):
                with self.subTest(name=name, code=code):
                    self.hosts.script("gh", argv[:2], code=code, stdout="out\n", stderr=f"gh says {code}\n")
                    r = call(self.gh)
                    self.assertEqual(r, hostcli.Completed(code, "out\n", f"gh says {code}\n"))
        self.assertEqual(len(self.hosts.calls("gh")), 4 * 6)

    def test_stack_methods_still_raise_auth_unreachable_and_rate_limits(self):
        failures = (("HTTP 401: Bad credentials\n", "auth"), ("Could not resolve host: api.github.com\n", "unreachable"),
                    ("API rate limit exceeded\n", "rate-limited"))
        for name, (call, argv) in self.STACK_CALLS.items():
            for stderr, code in failures:
                with self.subTest(name=name, code=code):
                    self.hosts.script("gh", argv[:2], code=1, stderr=stderr)
                    with self.assertRaises(YanfFail) as cm:
                        call(self.gh)
                    self.assertEqual(cm.exception.code, code)
                    self.assertEqual(self.hosts.calls("gh")[-1], argv)

    def test_stack_branch_arguments_are_checked_before_any_call(self):
        self.hosts.script("gh", ["stack"], stdout="ran\n")
        bad = ("-x", "--force", "", " ", "a b", "a\tb", "a\nb", None, 7)
        calls = [lambda v: self.gh.stack_add(v),
                 lambda v: self.gh.stack_init(v, ["a", "b"]),
                 lambda v: self.gh.stack_init("main", [v]),
                 lambda v: self.gh.stack_init("main", ["a", v]),
                 lambda v: self.gh.stack_init("main", [v, "b"])]
        for i, call in enumerate(calls):
            for value in bad:
                with self.subTest(call=i, value=value), self.assertRaises(YanfFail) as cm:
                    call(value)
                self.assertEqual(cm.exception.code, "bad-branch")
        # No branch at all, or one string where the list goes (it would be split into letters).
        for branches in ([], (), "ab", None):
            with self.subTest(branches=branches), self.assertRaises(YanfFail) as cm:
                self.gh.stack_init("main", branches)
            self.assertEqual(cm.exception.code, "bad-branch")
        self.assertEqual(self.hosts.calls("gh"), [])
        self.gh.stack_add("a")  # the double does answer: the empty log above isn't a dead double
        self.assertEqual(self.hosts.calls("gh"), [["stack", "add", "a"]])

    def test_stack_methods_refuse_a_rewriting_declaration(self):
        self.hosts.script("gh", ["stack"], stdout="ran\n")
        for name, (call, argv) in self.STACK_CALLS.items():
            attr = f"native_{name}"
            rewriting = getattr(GitHubDriver, attr)._replace(rewrites=True)
            with self.subTest(name=name):
                with mock.patch.object(GitHubDriver, attr, rewriting):
                    with self.assertRaises(YanfFail) as cm:
                        call(self.gh)
                self.assertEqual(cm.exception.code, "needs-person")
                self.assertIn(rewriting.command, cm.exception.message)
                self.assertEqual(self.hosts.calls("gh"), [])
        for name, (call, argv) in self.STACK_CALLS.items():  # unpatched, each one does run
            call(self.gh)
        self.assertEqual(self.hosts.calls("gh"), [argv for _, argv in self.STACK_CALLS.values()])

    def test_stack_methods_refuse_an_undeclared_command(self):
        self.hosts.script("gh", ["stack"], stdout="ran\n")
        for name, (call, argv) in self.STACK_CALLS.items():
            rest = tuple(n for n in GitHubDriver.native_names if n != name)
            with self.subTest(name=name):
                with mock.patch.object(GitHubDriver, "native_names", rest):
                    self.assertNotIn(name, self.gh.native())
                    with self.assertRaises(YanfError) as cm:
                        call(self.gh)
                self.assertEqual((cm.exception.code, cm.exception.exit_code), ("usage", 2))
                self.assertEqual(self.hosts.calls("gh"), [])
        for name, (call, argv) in self.STACK_CALLS.items():
            call(self.gh)
        self.assertEqual(self.hosts.calls("gh"), [argv for _, argv in self.STACK_CALLS.values()])

    # -- edit (GitHub only)

    def test_edit_pr(self):
        seen = {}
        real_run = hostcli.run

        def spy(argv, cwd=None, clock=None):
            path = Path(argv[argv.index("--body-file") + 1])
            seen["path"], seen["cwd"] = path, cwd
            seen["body"] = path.read_text(encoding="utf-8")
            return real_run(argv, cwd=cwd, clock=clock)

        drv, where = self.gh_in()
        self.hosts.script("gh", ["pr", "edit"], stdout=f"{GH_PR}\n")
        with mock.patch.object(hostcli, "run", spy):
            self.assertIsNone(drv.edit_pr(GH_PR, "-T-002: B", "# Body\n\nwith ünïcode\n"))
        self.assertEqual(seen["body"], "# Body\n\nwith ünïcode\n")
        self.assertFalse(seen["path"].exists(), "the body file is removed afterwards")
        self.assertEqual(self.hosts.calls_with_cwd("gh"), [
            (["pr", "edit", GH_PR, "--title=-T-002: B", "--body-file", str(seen["path"])], where)])
        self.assertFalse(hasattr(self.gl, "edit_pr"))

    def test_edit_pr_failure_removes_the_body_file(self):
        self.hosts.script("gh", ["pr", "edit"], code=1, stderr="could not edit\n")
        with self.assertRaises(YanfFail) as cm:
            self.gh.edit_pr(GH_PR, "t", "body")
        self.assertEqual(cm.exception.code, "host-error")
        self.assertIn("could not edit", cm.exception.message)
        argv = self.hosts.calls("gh")[-1]
        self.assertEqual(argv[:5], ["pr", "edit", GH_PR, "--title=t", "--body-file"])
        self.assertEqual(len(argv), 6)
        self.assertFalse(Path(argv[5]).exists(), "the body file is removed when gh fails too")

    def test_edit_pr_reference_is_checked(self):
        self.hosts.script("gh", ["pr", "edit"], stdout=f"{GH_PR}\n")
        before = set(Path(tempfile.gettempdir()).glob("yanf-pr-body-*"))
        for bad in ("--repo=evil/x", "", "-12", "12; rm", "https://gitlab.com/acme/app/-/merge_requests/12"):
            with self.subTest(bad=bad), self.assertRaises(YanfFail) as cm:
                self.gh.edit_pr(bad, "t", "body")
            self.assertEqual(cm.exception.code, "bad-pr")
        self.assertEqual(self.hosts.calls("gh"), [])
        self.assertEqual(set(Path(tempfile.gettempdir()).glob("yanf-pr-body-*")), before)

    def test_rate_limit_through_a_driver(self):
        self.hosts.script("glab", ["mr", "list"], code=1, stderr="429 Too Many Requests\n")
        with self.assertRaises(YanfFail) as cm:
            self.gl.find_pr("b")
        self.assertEqual(cm.exception.code, "rate-limited")
        self.assertEqual(self.clock.sleeps, [2, 4, 8])


if __name__ == "__main__":
    unittest.main()
