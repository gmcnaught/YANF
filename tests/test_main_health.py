"""T-090: `main_health` in `yanf report digest --main`, CI at the tip of the base branch.

Every host call goes to the recording `gh` / `glab` doubles (tests/doubles.py); the base branch
is named in yanf.toml, so nothing depends on the machine's git.
"""

import contextlib
import io
import json
import os
import unittest
from unittest import mock

import doubles
from helpers import ProjectTest, cli
from test_commit_ci import RUN_URL, RUNS_JQ, SHA, STATUS_JQ, run, runs_path, runs_reply, status, status_path, status_reply
from yanf import components, hostcli
from yanf.config import Config

HEADINGS = ["NEEDS YOU", "MOVED", "AT RISK (stale)", "NEW INTAKE", "EPICS"]
EMPTY = "\n\n".join(f"{h}\n  none" for h in HEADINGS) + "\n"  # an empty project's digest, without --main
NOT_REQUESTED = {"source": "not-requested"}


class RecordingClock:
    def __init__(self):
        self.sleeps = []

    def sleep(self, seconds):
        self.sleeps.append(seconds)


class MainHealthTest(ProjectTest):
    def setUp(self):
        super().setUp()
        self.set_base("main")
        self.hosts = doubles.install(self)
        self.clock = RecordingClock()
        patcher = mock.patch.object(hostcli, "CLOCK", self.clock)
        patcher.start()
        self.addCleanup(patcher.stop)

    def set_base(self, branch):
        cfg = self.tmp / "yanf.toml"
        text = cfg.read_text().split("\n[git]\n")[0]
        cfg.write_text(text + f"\n[git]\nbase = {json.dumps(branch)}\n")

    def set_forge(self, name):
        cfg = self.tmp / "yanf.toml"
        text = cfg.read_text()
        self.assertIn('forge = "github"', text)
        cfg.write_text(text.replace('forge = "github"', f'forge = "{name}"', 1))

    def script(self, statuses=(), runs=(), branch="main"):
        self.hosts.script("gh", ["api", status_path(branch)], stdout=status_reply(statuses))
        self.hosts.script("gh", ["api", runs_path()], stdout=runs_reply(runs))

    def digest(self, *argv):
        return self.ok("report", "digest", *argv)

    def text(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(["report", "digest", *argv, "--root", str(self.tmp)])
        self.assertEqual(code, 0)
        return out.getvalue()

    def host_calls(self):
        return [c for c in self.hosts.all_calls() if c[0] in doubles.HOST_CLIS]

    def unavailable(self, code):
        d = self.digest("--main")
        self.assertEqual(d["main_health"], {"source": "unavailable", "error": code})
        self.assertEqual(d["warnings"], [f"main_health unavailable: {code}"])
        return d

    # -- without --main

    def test_without_main_it_is_not_requested_and_no_host_call_is_made(self):
        self.script([status()], [run()])
        d = self.digest()
        self.assertEqual(d["main_health"], NOT_REQUESTED)
        self.assertEqual(d["warnings"], [])
        self.assertEqual(self.host_calls(), [])
        self.set_forge("gitlab")
        self.assertEqual(self.digest()["main_health"], NOT_REQUESTED)
        self.assertEqual(self.host_calls(), [])

    def test_text_without_main_is_unchanged(self):
        self.assertEqual(self.text(), EMPTY)
        self.assertEqual(self.host_calls(), [])

    # -- with --main, on GitHub

    def test_main_reads_ci_with_two_rest_calls(self):
        self.script([status()], [run(), run(name="hygiene")])
        d = self.digest("--main")
        self.assertEqual(d["main_health"], {"source": "github", "branch": "main", "sha": SHA, "ci": "success",
                                            "checks": [], "truncated": False})
        self.assertEqual(d["warnings"], [])
        self.assertEqual(self.host_calls(), [["gh", "api", status_path(), "--jq", STATUS_JQ],
                                             ["gh", "api", runs_path(), "--jq", RUNS_JQ]])
        for call in self.host_calls():
            self.assertNotIn(call[1], ("auth", "pr"))
            self.assertNotIn("graphql", call)
            self.assertEqual([a for a in call if a.startswith("-")], ["--jq"])

    def test_a_failing_main_lists_its_failing_checks(self):
        self.script([], [run(), run("failure", name="hygiene")])
        health = self.digest("--main", "--since", "2d")["main_health"]
        self.assertEqual((health["ci"], health["checks"]), ("failure", [{"name": "hygiene", "url": RUN_URL}]))

    def test_the_base_branch_from_yanf_toml_is_the_one_read_and_a_slash_is_kept(self):
        self.set_base("release/1.x")
        self.script([], [run()], branch="release/1.x")
        health = self.digest("--main")["main_health"]
        self.assertEqual((health["source"], health["branch"], health["ci"]), ("github", "release/1.x", "success"))
        self.assertEqual(self.host_calls()[0][2], status_path("release/1.x"))

    def test_text_with_main_has_a_main_heading(self):
        self.script([status("failure", "ci/old", None)], [run("failure", name="hygiene")])
        text = self.text("--main")
        self.assertEqual(text, EMPTY + f"\nMAIN\n  main failure at {SHA[:12]}\n  ci/old\n  hygiene {RUN_URL}\n")
        self.script([], [run()])
        self.assertEqual(self.text("--main"), EMPTY + f"\nMAIN\n  main success at {SHA[:12]}\n")

    # -- failures of the read: the digest still exits 0

    def test_bad_replies_are_unavailable_host_error(self):
        for name, reply in (("not JSON", "<html>"), ("a list", "[]"), ("a string", '"ok"'),
                            ("an entry of the wrong type", json.dumps({"sha": SHA, "total_count": 1, "statuses": [1]}))):
            with self.subTest(reply=name):
                self.hosts.script("gh", ["api", status_path()], stdout=reply)
                self.unavailable("host-error")
        self.hosts.script("gh", ["api", status_path()], stdout=status_reply())
        self.hosts.script("gh", ["api", runs_path()], stdout=json.dumps({"total_count": 1, "check_runs": ["x"]}))
        self.unavailable("host-error")
        self.hosts.script("gh", ["api"], code=1, stderr="HTTP 404: Not Found\n")
        self.unavailable("host-error")

    def test_rate_limited_and_unreachable_and_not_authenticated(self):
        for code, stderr in (("rate-limited", "HTTP 429\n"), ("unreachable", "dial tcp: lookup api.github.com\n"),
                             ("auth", "HTTP 401: Bad credentials\n")):
            with self.subTest(code=code):
                self.hosts.script("gh", ["api"], code=1, stderr=stderr)
                self.unavailable(code)
        self.assertEqual(self.clock.sleeps, [2, 4, 8])

    def test_gh_not_installed(self):
        (self.hosts.bin / "gh").unlink()
        with mock.patch.dict(os.environ, {"PATH": str(self.hosts.bin)}):
            self.unavailable("no-cli")
            text = self.text("--main")
        self.assertEqual(text, EMPTY + "\nMAIN\n  unavailable (no-cli)\n\n! main_health unavailable: no-cli\n")

    def test_a_base_branch_that_is_not_a_branch_name_is_never_sent(self):
        self.script([status()], [run()])
        for bad in ("-x", "a b"):
            with self.subTest(branch=bad):
                self.set_base(bad)
                self.unavailable("bad-branch")
        with mock.patch.object(Config, "base_branch", new_callable=mock.PropertyMock, return_value=""):
            self.unavailable("bad-branch")
        self.assertEqual(self.host_calls(), [])

    def test_an_unknown_forge_is_unavailable(self):
        self.set_forge("bitbucket")
        self.unavailable("bad-config")
        self.assertEqual(self.host_calls(), [])

    def test_the_error_text_of_the_host_is_not_in_the_digest(self):
        self.hosts.script("gh", ["api"], code=1, stderr="HTTP 500: secret-looking text from the host\n")
        code, res = self.y("report", "digest", "--main")
        self.assertEqual(code, 0)
        self.assertNotIn("secret-looking", json.dumps(res))
        self.assertEqual(res["errors"], [])

    # -- GitLab

    def test_gitlab_is_not_implemented_and_makes_no_host_call(self):
        self.set_forge("gitlab")
        d = self.digest("--main")
        self.assertEqual(d["main_health"], {"source": "not-implemented"})
        self.assertEqual(d["warnings"], [])
        self.assertEqual(self.text("--main"), EMPTY + "\nMAIN\n  not implemented for GitLab\n")
        self.assertEqual(self.host_calls(), [])

    # -- the command line

    def test_post_takes_no_main(self):
        self.fails("report", "post", "--main", code=2, error="usage")
        self.fails("report", "post", "--main", "--body-file", "x.md", code=2, error="usage")
        self.assertEqual(self.host_calls(), [])

    def test_watch_is_no_longer_a_planned_script(self):
        self.assertNotIn("watch", components.PLANNED_SCRIPTS)
        self.assertEqual(set(cli.COMMANDS), components.KNOWN_SCRIPTS)
        cfg = self.tmp / "yanf.toml"
        cfg.write_text(cfg.read_text().replace('script = "yanf tracker sync"', 'script = "yanf watch"'))
        code, res = self.y("components")
        sync = next(s for s in res["data"]["stages"] if s["stage"] == "sync")
        self.assertEqual(sync["components"][0]["status"], "error")


if __name__ == "__main__":
    unittest.main()
