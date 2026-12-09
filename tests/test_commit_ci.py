"""T-090: `driver.commit_ci(branch)`, CI at the tip of a branch, read from GitHub.

Every host call goes to the recording `gh` / `glab` doubles (tests/doubles.py).
"""

import json
import unittest

import doubles
from helpers import LIB  # noqa: F401  (puts the engine on sys.path)
from yanf.errors import YanfFail
from yanf.forge import base
from yanf.forge.github import GitHubDriver
from yanf.forge.gitlab import GitLabDriver

SHA = "0123456789abcdef0123456789abcdef01234567"
COMMITS = "repos/{owner}/{repo}/commits/"  # gh fills in {owner} and {repo}
STATUS_JQ = "{sha, total_count, statuses: [.statuses[] | {context, state, target_url}]}"
RUNS_JQ = "{total_count, check_runs: [.check_runs[] | {name, status, conclusion, html_url}]}"
RUN_URL = "https://github.com/acme/app/actions/runs/1/job/2"
STATUS_URL = "https://ci.example.com/build/7"


def status_path(branch="main"):
    return f"{COMMITS}{branch}/status?per_page=100"


def runs_path(sha=SHA):
    return f"{COMMITS}{sha}/check-runs?per_page=100"


def run(conclusion="success", status="completed", name="test (3.11)", url=RUN_URL):
    return {"name": name, "status": status, "conclusion": conclusion, "html_url": url}


def status(state="success", context="ci/legacy", url=STATUS_URL):
    return {"context": context, "state": state, "target_url": url}


def status_reply(statuses=(), total=None, sha=SHA):
    statuses = list(statuses)
    return json.dumps({"sha": sha, "total_count": len(statuses) if total is None else total, "statuses": statuses})


def runs_reply(runs=(), total=None):
    runs = list(runs)
    return json.dumps({"total_count": len(runs) if total is None else total, "check_runs": runs})


class CommitCiTest(unittest.TestCase):
    def setUp(self):
        self.hosts = doubles.install(self, git=False)
        self.gh = GitHubDriver(cwd=None)
        self.gl = GitLabDriver(cwd=None)

    def script(self, statuses=(), runs=(), branch="main", status_total=None, runs_total=None):
        self.hosts.script("gh", ["api", status_path(branch)], stdout=status_reply(statuses, status_total))
        self.hosts.script("gh", ["api", runs_path()], stdout=runs_reply(runs, runs_total))

    def read(self, statuses=(), runs=(), **kw):
        self.script(statuses, runs, **kw)
        return self.gh.commit_ci("main")

    def host_error(self):
        with self.assertRaises(YanfFail) as cm:
            self.gh.commit_ci("main")
        self.assertEqual(cm.exception.code, "host-error")

    # -- the calls

    def test_two_rest_reads_with_jq_and_the_second_names_the_sha(self):
        got = self.read([status()], [run()])
        self.assertEqual(got, {"sha": SHA, "ci": "success", "checks": [], "truncated": False})
        self.assertEqual(self.hosts.calls("gh"), [["api", status_path(), "--jq", STATUS_JQ],
                                                  ["api", runs_path(), "--jq", RUNS_JQ]])
        self.assertEqual(self.hosts.calls("glab"), [])

    def test_no_method_or_field_flag_and_no_graphql(self):
        self.read([status()], [run()])
        for argv in self.hosts.calls("gh"):
            self.assertEqual(argv[0], "api")
            self.assertEqual([a for a in argv if a.startswith("-")], ["--jq"])
            self.assertTrue(argv[1].startswith("repos/"), argv)
            self.assertNotIn("graphql", " ".join(argv))

    def test_a_slash_in_the_branch_is_kept_in_the_path(self):
        self.script([status()], [run()], branch="release/1.x")
        self.assertEqual(self.gh.commit_ci("release/1.x")["ci"], "success")
        self.assertEqual(self.hosts.calls("gh")[0][1], status_path("release/1.x"))

    def test_a_branch_cannot_change_the_query_or_name_a_placeholder(self):
        for branch, quoted in (("main?x=1", "main%3Fx%3D1"), ("a#b", "a%23b"), ("{branch}", "%7Bbranch%7D"),
                               ("a%2Fb", "a%252Fb")):
            with self.subTest(branch=branch):
                self.script([status()], [run()], branch=quoted)
                self.assertEqual(self.gh.commit_ci(branch)["ci"], "success")
                self.assertEqual(self.hosts.calls("gh")[-2][1], status_path(quoted))

    def test_a_branch_that_reads_as_a_flag_is_never_sent(self):
        self.script([status()], [run()])
        for bad in ("-x", "--method=DELETE", "a b", "", None):
            with self.subTest(branch=bad), self.assertRaises(YanfFail) as cm:
                self.gh.commit_ci(bad)
            self.assertEqual(cm.exception.code, "bad-branch")
        self.assertEqual(self.hosts.calls("gh"), [])

    def test_gitlab_is_not_implemented_and_makes_no_host_call(self):
        with self.assertRaises(YanfFail) as cm:
            self.gl.commit_ci("main")
        self.assertEqual(cm.exception.code, "not-implemented")
        self.assertEqual(self.hosts.calls("glab") + self.hosts.calls("gh"), [])

    # -- ci

    def test_ci(self):
        cases = (
            ("all passing", [status()], [run(), run(name="hygiene")], "success"),
            ("a skipped and a neutral run", [], [run("skipped"), run("neutral")], "success"),
            ("one failed run", [], [run(), run("failure")], "failure"),
            ("a cancelled run", [], [run("cancelled")], "failure"),
            ("a run in progress", [], [run(None, "in_progress"), run()], "pending"),
            ("a queued run", [], [run(None, "queued")], "pending"),
            ("a failing status", [status("failure")], [run()], "failure"),
            ("an error status", [status("error")], [run()], "failure"),
            ("a pending status", [status("pending")], [run()], "pending"),
            ("a failure next to a pending run", [], [run("failure"), run(None, "in_progress")], "failure"),
            ("a failing status next to a pending run", [status("failure")], [run(None, "queued")], "failure"),
            ("statuses only", [status()], [], "success"),
            ("runs only", [], [run()], "success"),
            ("no runs and no statuses", [], [], "none"),
        )
        for name, statuses, runs, want in cases:
            with self.subTest(case=name):
                got = self.read(statuses, runs)
                self.assertEqual(got["ci"], want)
                self.assertIn(got["ci"], base.CI_STATES)
                self.assertIs(got["truncated"], False)

    def test_none_although_the_status_reply_says_pending(self):
        self.hosts.script("gh", ["api", status_path()], stdout=json.dumps(
            {"sha": SHA, "total_count": 0, "statuses": [], "state": "pending"}))
        self.hosts.script("gh", ["api", runs_path()], stdout=runs_reply())
        self.assertEqual(self.gh.commit_ci("main"), {"sha": SHA, "ci": "none", "checks": [], "truncated": False})

    # -- more entries than one page

    def test_more_runs_than_returned(self):
        got = self.read([], [run()] * 100, runs_total=101)
        self.assertEqual((got["ci"], got["truncated"]), ("pending", True))
        got = self.read([], [run()] * 99 + [run("failure")], runs_total=101)
        self.assertEqual((got["ci"], got["truncated"]), ("failure", True))

    def test_more_statuses_than_returned(self):
        got = self.read([status()] * 100, [run()], status_total=101)
        self.assertEqual((got["ci"], got["truncated"]), ("pending", True))
        got = self.read([status()] * 99 + [status("failure")], [run()], status_total=101)
        self.assertEqual((got["ci"], got["truncated"]), ("failure", True))

    def test_truncated_with_nothing_returned_is_pending_not_none(self):
        got = self.read([], [], runs_total=3)
        self.assertEqual((got["ci"], got["truncated"]), ("pending", True))

    # -- the failing checks

    def test_checks_are_the_failing_ones_with_name_and_url(self):
        got = self.read([status(), status("failure", "ci/old")],
                        [run(), run("failure", name="hygiene"), run(None, "queued", name="slow")])
        self.assertEqual(got["checks"], [{"name": "ci/old", "url": STATUS_URL}, {"name": "hygiene", "url": RUN_URL}])

    def test_at_most_20_checks(self):
        got = self.read([], [run("failure", name=f"job {n}") for n in range(25)])
        self.assertEqual(got["ci"], "failure")
        self.assertEqual([c["name"] for c in got["checks"]], [f"job {n}" for n in range(20)])

    def test_a_long_name_is_cut_at_200(self):
        got = self.read([], [run("failure", name="n" * 500)])
        self.assertEqual(got["checks"][0]["name"], "n" * 200)

    def test_control_characters_and_line_breaks_in_a_name_become_spaces(self):
        got = self.read([status("failure", "one\ntwo\r\x1b[31mred\x00 x‮y")], [])
        self.assertEqual(got["checks"][0]["name"], "one two  [31mred  x y")

    def test_a_url_that_is_not_http_is_none(self):
        urls = ("javascript:alert(1)", "data:text/html,x", "ftp://example.com/x", "//example.com/x", "", None, 7,
                "https://exa mple.com/x", "https://example.com/\x1b[0m", "https:///nohost")
        got = self.read([], [run("failure", name=f"job {n}", url=u) for n, u in enumerate(urls)])
        self.assertEqual([c["url"] for c in got["checks"]], [None] * len(urls))
        got = self.read([status("failure", url="http://ci.example.com/1")], [run("failure", url=RUN_URL)])
        self.assertEqual([c["url"] for c in got["checks"]], ["http://ci.example.com/1", RUN_URL])

    def test_a_token_in_a_name_or_url_comes_back_redacted(self):
        token = "ghp_" + "A1b2C3d4" * 4
        got = self.read([], [run("failure", name=f"deploy {token}", url=f"https://x:{token}@example.com/run")])
        self.assertNotIn(token, json.dumps(got))
        self.assertEqual(got["checks"][0]["name"], "deploy [redacted]")
        self.assertNotIn(doubles.SENTINEL, json.dumps(got))

    # -- replies that aren't what was asked for

    def test_a_failed_call_is_host_error(self):
        self.hosts.script("gh", ["api"], code=1, stderr="HTTP 404: Not Found\n")
        self.host_error()
        self.assertEqual(len(self.hosts.calls("gh")), 1)
        self.hosts.script("gh", ["api", status_path()], stdout=status_reply())
        self.host_error()  # the second read fails

    def test_a_bad_status_reply_is_host_error_and_stops_there(self):
        good = json.loads(status_reply([status()]))
        for name, reply in (
                ("not JSON", "<html>oops</html>"), ("empty", ""), ("a list", "[]"), ("a string", '"ok"'),
                ("null", "null"), ("no sha", json.dumps({**good, "sha": None})),
                ("a sha that isn't one", json.dumps({**good, "sha": "main/../../user"})),
                ("a short sha", json.dumps({**good, "sha": "0123abc"})),
                ("statuses not a list", json.dumps({**good, "statuses": {"a": 1}})),
                ("no statuses", json.dumps({"sha": SHA, "total_count": 0})),
                ("an entry that isn't an object", json.dumps({**good, "statuses": ["x"]})),
                ("a state that isn't text", json.dumps({**good, "statuses": [status(state=5)]})),
                ("a name that isn't text", json.dumps({**good, "statuses": [status(context=["x"])]})),
                ("a count that isn't a number", json.dumps({**good, "total_count": "1"})),
                ("a count that is a flag", json.dumps({**good, "total_count": True})),
                ("no count", json.dumps({"sha": SHA, "statuses": []}))):
            with self.subTest(reply=name):
                before = len(self.hosts.calls("gh"))
                self.hosts.script("gh", ["api", status_path()], stdout=reply)
                self.hosts.script("gh", ["api", runs_path()], stdout=runs_reply([run()]))
                self.host_error()
                self.assertEqual(len(self.hosts.calls("gh")) - before, 1)

    def test_a_bad_check_runs_reply_is_host_error(self):
        good = json.loads(runs_reply([run()]))
        for name, reply in (
                ("not JSON", "oops"), ("a list", "[]"), ("a string", '"ok"'),
                ("runs not a list", json.dumps({**good, "check_runs": "x"})),
                ("no runs", json.dumps({"total_count": 0})),
                ("an entry that isn't an object", json.dumps({**good, "check_runs": [[1]]})),
                ("a status that isn't text", json.dumps({**good, "check_runs": [run(status=1)]})),
                ("a conclusion that isn't text", json.dumps({**good, "check_runs": [run(conclusion={"a": 1})]})),
                ("a name that isn't text", json.dumps({**good, "check_runs": [run(name=None)]})),
                ("a count that isn't a number", json.dumps({**good, "total_count": None}))):
            with self.subTest(reply=name):
                self.hosts.script("gh", ["api", status_path()], stdout=status_reply([status()]))
                self.hosts.script("gh", ["api", runs_path()], stdout=reply)
                self.host_error()

    def test_a_sha_256_commit_is_read(self):
        sha = "ab" * 32
        self.hosts.script("gh", ["api", status_path()], stdout=status_reply(sha=sha))
        self.hosts.script("gh", ["api", runs_path(sha)], stdout=runs_reply([run()]))
        self.assertEqual(self.gh.commit_ci("main")["sha"], sha)


if __name__ == "__main__":
    unittest.main()
