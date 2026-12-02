"""T-007: `yanf forge open <task>`.

The test project's stacked tasks are A <- B: A is `in-pr`, B is `in-verify`
with a PASS verify report and one commit in its worktree. Host CLIs are the
doubles; `origin` is a local bare repository reached through the `git` double.
"""

import json
import subprocess
from pathlib import Path
from unittest import mock

import doubles
from helpers import ProjectTest
from yanf import forge, hostcli
from yanf.errors import YanfFail
from yanf.artifacts import Repo
from yanf.config import Config
from yanf.forge import open as forge_open
from yanf.forge.github import GitHubDriver
from yanf.validate import _is_url

SENTINEL = doubles.SENTINEL
GH_PR = "https://github.com/acme/app/pull/12"
GL_MR = "https://gitlab.com/acme/app/-/merge_requests/12"
READ_ONLY_GIT = {"diff", "status", "rev-parse", "symbolic-ref", "merge-base", "ls-files"}


class RecordingClock:
    def __init__(self):
        self.sleeps = []

    def sleep(self, seconds):
        self.sleeps.append(seconds)


def run_git(*args, cwd):
    return subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.com", *args],
                          cwd=cwd, check=True, capture_output=True, text=True).stdout


class OpenProject(ProjectTest):
    host = "github"

    def setUp(self):
        super().setUp()
        self.set_feedback('test = "true"')
        self.approved_prd()
        self.ok("new", "epic", "login")
        self.A = self.ok("new", "task", "login", "A")["ref"]
        self.B = self.ok("new", "task", "login", "B", "--depends", self.A)["ref"]
        for t in (self.A, self.B):
            self.fill_task(t, "login")
        if self.host != "github":
            cfg = self.tmp / "yanf.toml"
            cfg.write_text(cfg.read_text().replace('forge = "github"', f'forge = "{self.host}"', 1))
        self.bare = self.tmp.parent / (self.tmp.name + "-remote.git")
        subprocess.run(["git", "init", "-q", "--bare", str(self.bare)], check=True)
        self.addCleanup(subprocess.run, ["rm", "-rf", str(self.bare)])
        run_git("init", "-q", "-b", "main", cwd=self.tmp)
        run_git("add", "-A", cwd=self.tmp)
        run_git("commit", "-q", "-m", "start", cwd=self.tmp)
        run_git("remote", "add", "origin", str(self.bare), cwd=self.tmp)
        run_git("push", "-q", "origin", "main", cwd=self.tmp)

        self.build(self.A, "a.txt")
        self.ok("advance", self.A, "in-pr")
        self.build(self.B, "b.txt")
        self.branch = self.task(self.B).meta["branch"]
        self.a_branch = self.task(self.A).meta["branch"]
        self.wt = self.tmp / ".yanf" / "worktrees" / self.B

        self.hosts = doubles.install(self)
        self.clock = RecordingClock()
        patcher = mock.patch.object(hostcli, "CLOCK", self.clock)
        patcher.start()
        self.addCleanup(patcher.stop)

    def build(self, ref, name):
        wt = Path(self.ok("start", ref)["worktree"])
        (wt / name).write_text(ref + "\n")
        run_git("add", "-A", cwd=wt)
        run_git("commit", "-q", "-m", ref, cwd=wt)
        self.ok("check", "--task", ref)
        self.ok("advance", ref, "in-verify")
        self.ok("review", "record", ref, "--verdict", "PASS")

    # -- helpers

    def task(self, ref):
        return Repo(Config.load(self.tmp)).get(ref)

    def all_calls(self):
        lines = (self.hosts.dir / "calls.jsonl").read_text().splitlines()
        return [[c["cli"], *c["argv"]] for c in map(json.loads, lines)]

    def host_calls(self):
        return [c for c in self.all_calls() if c[0] in ("gh", "glab")]

    def pushes(self):
        return [c[1:] for c in self.all_calls() if c[0] == "git" and "push" in c and "remote" not in c]

    def git_subcommands(self):
        out = []
        for c in self.all_calls():
            if c[0] != "git":
                continue
            args = c[1:]
            while args and args[0] == "-c":
                args = args[2:]
            out.append(args[0] if args else "")
        return out

    def local_sha(self, branch):
        return run_git("rev-parse", f"refs/heads/{branch}", cwd=self.tmp).strip()

    def remote_sha(self, branch):
        out = subprocess.run(["git", "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}"], cwd=self.bare,
                             capture_output=True, text=True)
        return out.stdout.strip() or None

    def gh_created(self, base=None):
        self.hosts.script("gh", ["pr", "list"], stdout="[]")
        self.hosts.script("gh", ["pr", "create"], stdout=f"Creating pull request\n{GH_PR}\n")

    def capture_body(self):
        """Read the --body-file gh gets, before the driver deletes it."""
        seen = []
        real = hostcli.run

        def spy(argv, cwd=None, clock=None):
            if list(argv[:3]) == ["gh", "pr", "create"]:
                seen.append(Path(argv[argv.index("--body-file") + 1]).read_text(encoding="utf-8"))
            return real(argv, cwd=cwd, clock=clock)

        p = mock.patch.object(hostcli, "run", spy)
        p.start()
        self.addCleanup(p.stop)
        return seen

    def assert_one_safe_push(self):
        pushes = self.pushes()
        self.assertEqual(len(pushes), 1, pushes)
        argv = pushes[0]
        ref = f"refs/heads/{self.branch}"
        self.assertEqual(argv[-1], f"{ref}:{ref}")
        for a in argv:
            self.assertFalse(a.startswith("--force") or a.startswith("+") or a in ("-f", "--mirror", "--all"), a)
            self.assertNotIn(a, ("main", "refs/heads/main", "refs/heads/main:refs/heads/main"))
        self.assertEqual(self.remote_sha(self.branch), self.local_sha(self.branch))

    def assert_no_sentinel(self):
        for p in (self.tmp / ".yanf").rglob("*"):
            if p.is_file() and "worktrees" not in p.parts:
                self.assertNotIn(SENTINEL, p.read_text(encoding="utf-8", errors="replace"), str(p))
        self.assertNotIn(SENTINEL, (self.tmp / "yanf.toml").read_text())

    def assert_refused_locally(self, error):
        res = self.fails("forge", "open", self.B, code=1, error=error)
        self.assertEqual(self.host_calls(), [])
        self.assertEqual(self.pushes(), [])
        self.assertLessEqual(set(self.git_subcommands()), READ_ONLY_GIT, self.git_subcommands())
        self.assertEqual(self.task(self.B).status, "in-verify")
        self.assertIsNone(self.task(self.B).meta.get("pr"))
        return res


# ---------------------------------------------------------------------------


class OpenGitHubTest(OpenProject):
    def test_opens_a_stacked_pull_request(self):
        self.gh_created()
        bodies = self.capture_body()
        data = self.ok("forge", "open", self.B)
        self.assertEqual(data["pr"], GH_PR)
        self.assertEqual((data["created"], data["reused"]), (True, False))
        self.assertEqual(data["base"], self.a_branch)
        self.assertEqual(data["stacking"], "chained")

        create = next(c for c in self.hosts.calls("gh") if c[:2] == ["pr", "create"])
        self.assertEqual(create[:7], ["pr", "create", "--base", self.a_branch, "--head", self.branch,
                                      f"--title={self.B}: B"])
        packet = self.ok("packet", self.B)
        self.assertEqual(packet["kind"], "pull-request")
        self.assertEqual(bodies, [packet["markdown"]])

        task = self.task(self.B)
        self.assertEqual((task.meta["pr"], task.status), (GH_PR, "in-pr"))
        self.assertTrue(_is_url(task.meta["pr"]))
        self.assert_one_safe_push()
        self.assertEqual([i for i in self.ok("validate")["issues"] if i["severity"] == "error"], [])
        dry = self.ok("commit", "--dry-run")
        self.assertIn(str(task.path.relative_to(self.tmp)), dry["files"])
        self.assert_no_sentinel()

    def test_order_preflight_lookup_push_create(self):
        self.gh_created()
        self.ok("forge", "open", self.B)
        seq = [c for c in self.all_calls() if c[0] in ("gh", "glab") or (c[0] == "git" and "push" in c)]
        kinds = [c[1:3] if c[0] != "git" else ["push"] for c in seq]
        self.assertEqual(kinds[0], ["auth", "status"])
        self.assertLess(kinds.index(["pr", "list"]), kinds.index(["push"]))
        self.assertLess(kinds.index(["push"]), kinds.index(["pr", "create"]))

    def refuse_without_subprocess(self, error):
        """The action itself runs nothing; through the command, only Config.load's own `git rev-parse`
        (finding the control checkout, as every yanf command does)."""
        repo = Repo(Config.load(self.tmp))
        driver = forge.get_driver(repo.config)
        task = repo.get(self.B)
        with mock.patch("subprocess.Popen", side_effect=AssertionError("a subprocess ran")), \
                self.assertRaises(YanfFail) as cm:
            forge_open.run(repo, driver, task)
        self.assertEqual(cm.exception.code, error)
        self.fails("forge", "open", self.B, code=1, error=error)
        for c in self.all_calls():
            self.assertEqual(c[:2], ["git", "rev-parse"], c)

    def test_not_verified_makes_no_subprocess_call(self):
        Repo(Config.load(self.tmp)).verify_for(self.B).path.unlink()
        self.refuse_without_subprocess("not-verified")

    def test_failed_verify_report_is_not_verified(self):
        report = Repo(Config.load(self.tmp)).verify_for(self.B)
        report.meta["result"] = "FAIL"
        report.save()
        self.refuse_without_subprocess("not-verified")

    def test_gated(self):
        t = self.task(self.B)
        t.meta.update(impact="high", likelihood="high")
        t.save()
        self.assert_refused_locally("gated")

    def test_risk_raised(self):
        with open(self.tmp / "yanf.toml", "a", encoding="utf-8") as f:
            f.write('\n[[risk.impact_rule]]\npaths = ["b.txt"]\nmin = "high"\nwhy = "b is precious"\n')
        res = self.assert_refused_locally("risk-raised")
        self.assertIn("b is precious", res["errors"][0]["message"])

    def test_dirty(self):
        (self.wt / "scratch.txt").write_text("unsaved")
        self.assert_refused_locally("dirty")

    def test_wrong_status(self):
        t = self.task(self.B)
        t.meta["status"] = "in-progress"
        t.save()
        self.fails("forge", "open", self.B, code=1, error="bad-state")
        self.assertEqual(self.host_calls() + self.pushes(), [])

    def test_reuses_an_existing_pull_request(self):
        self.hosts.script("gh", ["pr", "list"], stdout=json.dumps([{"url": GH_PR, "number": 12, "state": "OPEN"}]))
        data = self.ok("forge", "open", self.B)
        self.assertEqual((data["pr"], data["created"], data["reused"]), (GH_PR, False, True))
        self.assertFalse([c for c in self.hosts.calls("gh") if c[:2] == ["pr", "create"]])
        self.assertEqual(self.task(self.B).status, "in-pr")
        self.assert_one_safe_push()

    def test_closed_pull_request_needs_a_person(self):
        self.hosts.script("gh", ["pr", "list"], stdout=json.dumps([{"url": GH_PR, "number": 12, "state": "CLOSED"}]))
        res = self.fails("forge", "open", self.B, code=1, error="needs-person")
        self.assertIn(GH_PR, res["errors"][0]["message"])
        self.assertEqual(self.pushes(), [])

    def test_already_in_pr_returns_it_without_writing(self):
        self.gh_created()
        self.ok("forge", "open", self.B)
        before = self.all_calls()
        data = self.ok("forge", "open", self.B)
        self.assertEqual((data["pr"], data["created"], data["reused"]), (GH_PR, False, True))
        new = self.all_calls()[len(before):]
        self.assertFalse([c for c in new if c[0] == "git" and "push" in c])
        for c in new:
            if c[0] == "gh":
                self.assertIn(c[1:3], (["auth", "status"], ["stack", "--help"], ["extension", "list"]))

    def test_long_body_is_cut_with_a_note(self):
        long = "\n".join(f"line {i} " + "x" * 90 for i in range(800))
        t = self.task(self.B)
        t.body = t.body.replace("Build it.", long, 1)
        t.save()
        self.assertGreater(len(self.ok("packet", self.B)["markdown"]), 65_536)
        self.gh_created()
        bodies = self.capture_body()
        self.ok("forge", "open", self.B)
        body = bodies[0]
        self.assertLessEqual(len(body), 65_536)
        self.assertIn(f"`yanf packet {self.B}`", body)
        cut = body[:body.index("\n\n---\n")]
        self.assertTrue(self.ok("packet", self.B)["markdown"].startswith(cut + "\n"), "cut on a line boundary")

    def test_create_fails_after_push_then_rerun(self):
        self.hosts.script("gh", ["pr", "list"], stdout="[]")
        self.hosts.script("gh", ["pr", "create"], code=1, stderr="GraphQL: something broke\n")
        res = self.fails("forge", "open", self.B, code=1, error="host-error")
        self.assertIn("something broke", res["errors"][0]["message"])
        self.assertEqual(self.task(self.B).status, "in-verify")
        self.assertIsNone(self.task(self.B).meta.get("pr"))
        self.assertEqual(self.remote_sha(self.branch), self.local_sha(self.branch))

        self.hosts.script("gh", ["pr", "create"], stdout=f"{GH_PR}\n")
        self.assertEqual(self.ok("forge", "open", self.B)["pr"], GH_PR)
        self.assertEqual(len(self.pushes()), 2)  # the rerun pushes the same branch again: a no-op
        self.assertEqual(self.task(self.B).status, "in-pr")

    def test_unreachable_host(self):
        self.hosts.script("gh", ["auth", "status"], code=1, stderr="dial tcp: lookup api.github.com: no such host\n")
        res = self.fails("forge", "open", self.B, code=1, error="unreachable")
        self.assertIn("api.github.com", res["errors"][0]["message"])
        self.assertEqual(self.pushes(), [])
        self.assertEqual(self.task(self.B).status, "in-verify")

    def test_unreachable_after_push(self):
        self.hosts.script("gh", ["pr", "list"], stdout="[]")
        self.hosts.script("gh", ["pr", "create"], code=1, stderr="Could not resolve host: api.github.com\n")
        self.fails("forge", "open", self.B, code=1, error="unreachable")
        self.assertEqual(self.task(self.B).status, "in-verify")
        self.assertEqual(len(self.pushes()), 1)

    def test_url_that_isnt_one_is_not_recorded(self):
        self.hosts.script("gh", ["pr", "list"], stdout="[]")
        self.hosts.script("gh", ["pr", "create"], stdout="https://\n")
        self.fails("forge", "open", self.B, code=1, error="host-error")
        self.assertIsNone(self.task(self.B).meta.get("pr"))

    def test_rate_limited(self):
        self.hosts.script("gh", ["pr", "list"], code=1, stderr="HTTP 429\n")
        self.fails("forge", "open", self.B, code=1, error="rate-limited")
        self.assertEqual(self.clock.sleeps, [2, 4, 8])
        self.assertEqual(self.pushes(), [])

    def test_push_from_control_checkout_without_worktree(self):
        run_git("worktree", "remove", str(self.wt), cwd=self.tmp)
        self.gh_created()
        self.assertEqual(self.ok("forge", "open", self.B)["pr"], GH_PR)
        self.assert_one_safe_push()


class NativeGitHubTest(OpenProject):
    def setUp(self):
        super().setUp()
        self.hosts.script("gh", ["stack", "--help"], stdout="Usage: gh stack\n")
        self.hosts.script("gh", ["extension", "list"], stdout="")
        self.hosts.script("gh", ["pr", "list"], [
            {"stdout": "[]"}, {"stdout": json.dumps([{"url": GH_PR, "number": 12, "state": "OPEN"}])}])
        self.hosts.script("gh", ["stack", "submit"], stdout="submitted\n")

    def test_pushes_then_submits_and_records(self):
        data = self.ok("forge", "open", self.B)
        self.assertEqual((data["pr"], data["created"], data["stacking"]), (GH_PR, True, "native"))
        gh = self.hosts.calls("gh")
        self.assertIn(["stack", "submit"], gh)
        self.assertFalse([c for c in gh if c[:2] == ["pr", "create"]])
        seq = self.all_calls()
        push_at = next(i for i, c in enumerate(seq) if c[0] == "git" and "push" in c and "remote" not in c)
        submit_at = seq.index(["gh", "stack", "submit"])
        self.assertLess(push_at, submit_at)
        self.assertTrue(any(c[0] == "git" and "ls-remote" in c for c in seq[submit_at:]))
        self.assertEqual(self.task(self.B).status, "in-pr")
        self.assert_one_safe_push()

    def test_remote_sha_changed_by_submit_needs_a_person(self):
        real = GitHubDriver.run_native
        bare, base = self.bare, self.local_sha("main")
        branch = self.branch

        def moving(drv, command):
            r = real(drv, command)
            subprocess.run(["git", "update-ref", f"refs/heads/{branch}", base], cwd=bare, check=True)
            return r

        with mock.patch.object(GitHubDriver, "run_native", moving):
            res = self.fails("forge", "open", self.B, code=1, error="needs-person")
        self.assertIn(self.branch, res["errors"][0]["message"])
        self.assertEqual(self.task(self.B).status, "in-verify")
        self.assertIsNone(self.task(self.B).meta.get("pr"))

    def test_other_branch_moved_by_submit_needs_a_person(self):
        real = GitHubDriver.run_native
        bare, sha = self.bare, self.local_sha(self.branch)

        def moving(drv, command):
            r = real(drv, command)
            subprocess.run(["git", "update-ref", "refs/heads/main", sha], cwd=bare, check=True)
            return r

        with mock.patch.object(GitHubDriver, "run_native", moving):
            res = self.fails("forge", "open", self.B, code=1, error="needs-person")
        self.assertIn("main", res["errors"][0]["message"])

    def test_existing_pr_skips_submit(self):
        self.hosts.script("gh", ["pr", "list"], stdout=json.dumps([{"url": GH_PR, "number": 12, "state": "OPEN"}]))
        self.assertEqual(self.ok("forge", "open", self.B)["reused"], True)
        self.assertNotIn(["stack", "submit"], self.hosts.calls("gh"))


class OpenGitLabTest(OpenProject):
    host = "gitlab"

    def test_chained_flow(self):
        self.hosts.script("glab", ["mr", "list"], stdout="[]")
        self.hosts.script("glab", ["mr", "create"], stdout=f"Creating merge request\n{GL_MR}\n")
        data = self.ok("forge", "open", self.B)
        self.assertEqual((data["pr"], data["created"], data["base"]), (GL_MR, True, self.a_branch))
        create = next(c for c in self.hosts.calls("glab") if c[:2] == ["mr", "create"])
        self.assertEqual(create[:7], ["mr", "create", "--target-branch", self.a_branch, "--source-branch",
                                      self.branch, f"--title={self.B}: B"])
        self.assertEqual(self.hosts.calls("gh"), [])
        self.assertEqual((self.task(self.B).meta["pr"], self.task(self.B).status), (GL_MR, "in-pr"))
        self.assert_one_safe_push()
        self.assert_no_sentinel()

    def test_native_stacking_needs_a_person_before_any_push(self):
        self.hosts.script("glab", ["stack", "--help"], stdout="Usage: glab stack\n")
        self.hosts.script("glab", ["mr", "list"], stdout="[]")
        res = self.fails("forge", "open", self.B, code=1, error="needs-person")
        self.assertIn("glab stack sync", res["errors"][0]["message"])
        self.assertEqual(self.pushes(), [])
        self.assertNotIn(["stack", "sync"], self.hosts.calls("glab"))
        self.assertFalse([c for c in self.hosts.calls("glab") if c[:2] == ["mr", "create"]])
        self.assertEqual(self.task(self.B).status, "in-verify")


class FitTest(ProjectTest):
    init = False

    def test_short_body_unchanged(self):
        self.assertEqual(forge_open.fit("a\nb\n", "T-002", 100), ("a\nb\n", False))

    def test_cut_on_line_boundary_with_note(self):
        body = "".join(f"line {i}\n" for i in range(1000))
        out, cut = forge_open.fit(body, "T-002", 500)
        self.assertTrue(cut)
        self.assertLessEqual(len(out), 500)
        self.assertIn("`yanf packet T-002`", out)
        kept = out[:out.index("\n\n---\n")]
        self.assertTrue(body.startswith(kept + "\n"))

    def test_one_huge_line(self):
        out, cut = forge_open.fit("x" * 1000, "T-002", 300)
        self.assertTrue(cut)
        self.assertLessEqual(len(out), 300)

    def test_byte_limit(self):
        out, cut = forge_open.fit("é" * 100 + "\n" + "é" * 100 + "\n", "T-002", 10_000, max_bytes=300)
        self.assertTrue(cut)
        self.assertLessEqual(len(out.encode("utf-8")), 300)
