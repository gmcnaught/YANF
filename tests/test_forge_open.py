"""T-007: `yanf forge open <task>`.

The test project's stacked tasks are A <- B: A is `in-pr`, B is `in-verify`
with a PASS verify report and one commit in its worktree. Host CLIs are the
doubles; `origin` is a local bare repository reached through the `git` double.

Building that project takes a dozen yanf and git commands, so it is built once
for the module (a helpers template) and copied for each test; the copy's
worktree links and origin URL are repointed at the copy without running git.
"""

import json
import shutil
import subprocess
from pathlib import Path
from unittest import mock

import doubles
from helpers import TEMPLATE_ORIGIN, ProjectTest, module_template, template_project
from yanf import forge, hostcli, lifecycle
from yanf.errors import YanfFail
from yanf.artifacts import Repo
from yanf.config import Config
from yanf.forge import open as forge_open
from yanf.forge.github import GitHubDriver
from yanf.validate import _is_url

SENTINEL = doubles.SENTINEL
GH_PR = "https://github.com/acme/app/pull/12"
GL_MR = "https://gitlab.com/acme/app/-/merge_requests/12"
FORK_PR = "https://github.com/acme/app/pull/40"
PR_A = "https://github.com/acme/app/pull/11"  # the ancestor's pull request


def gh_pr(state="OPEN", url=GH_PR, number=12, cross=False, owner="acme"):
    return {"url": url, "number": number, "state": state, "isCrossRepository": cross,
            "headRepositoryOwner": {"login": owner}, "headRepository": {"name": "app"}}


def gh_view(base, url=GH_PR, state="OPEN"):
    """What `gh pr view <url> --json …` prints for a pull request of this repository targeting `base`."""
    return json.dumps({"url": url, "state": state, "baseRefName": base, "reviewDecision": "",
                       "statusCheckRollup": [], "mergedAt": None, "isCrossRepository": False,
                       "headRepositoryOwner": {"login": "acme"}, "headRepository": {"name": "app"}})


READ_ONLY_GIT = {"diff", "status", "rev-parse", "symbolic-ref", "merge-base", "ls-files"}


class RecordingClock:
    def __init__(self):
        self.sleeps = []

    def sleep(self, seconds):
        self.sleeps.append(seconds)


def submitted(calls):
    """Did `gh stack submit` run? `calls` is `hosts.calls("gh")`.

    By prefix, never by exact argv: with an exact match, a changed flag would make every
    "submit didn't run" assertion pass whether or not it ran."""
    return any(c[:2] == ["stack", "submit"] for c in calls)


def stack_json(trunk, *branches):
    """What `gh stack view --json` prints (gh-stack v0.3.0) for a stack on `trunk`, bottom first.

    A branch is a name, or a dict with `name` and any field to set or leave out (`isMerged`)."""
    out, below = [], trunk
    for b in branches:
        entry = {"name": b, "isMerged": False} if isinstance(b, str) else dict(b)
        entry = {"base": below, "isCurrent": False, "isQueued": False, "needsRebase": False, **entry}
        out.append(entry)
        below = entry["name"]
    return json.dumps({"trunk": trunk, "currentBranch": below, "branches": out})


def run_git(*args, cwd):
    return subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.com", *args],
                          cwd=cwd, check=True, capture_output=True, text=True).stdout


# The real git, found before the doubles go on PATH: test setup that runs it isn't one of yanf's calls.
REAL_GIT = shutil.which("git")


def setup_git(*args, cwd):
    return subprocess.run([REAL_GIT, "-c", "user.name=T", "-c", "user.email=t@example.com", *args],
                          cwd=cwd, check=True, capture_output=True, text=True).stdout


FORGES = ("github", "gitlab")
CLI = {"github": "gh", "gitlab": "glab"}
OTHER_CLI = {"github": "glab", "gitlab": "gh"}
PR = {"github": GH_PR, "gitlab": GL_MR}
CREATE = {"github": ["pr", "create"], "gitlab": ["mr", "create"]}


def read_ref(git_dir, ref):
    """The sha `ref` names in a repository's files (loose, then packed), or None when the files don't have it."""
    git_dir = Path(git_dir)
    try:
        return (git_dir / ref).read_text().strip()
    except (FileNotFoundError, NotADirectoryError, IsADirectoryError):
        pass
    try:
        packed = (git_dir / "packed-refs").read_text()
    except FileNotFoundError:
        return None
    for line in packed.splitlines():
        sha, _, name = line.partition(" ")
        if name == ref and not line.startswith(("#", "^")):
            return sha
    return None


class AsTest:
    """A template build that runs `method(test)` as the test that first needs the template, with the
    template's project in place of the test's own, so the build's checks are that test's setup checks."""

    def __init__(self, method):
        self.method, self.test, self.data = method, None, None
        self.__name__ = method.__name__

    def __call__(self, path):
        test, root = self.test, template_project(path)
        root.mkdir()
        saved, test.tmp = test.tmp, root
        try:
            self.data = self.method(test, Path(path) / TEMPLATE_ORIGIN)
        finally:
            test.tmp = saved


class OpenProject(ProjectTest):
    host = "github"
    init = False  # the project and its origin come from BUILD's template, built once per module

    def setUp(self):
        super().setUp()
        self.use_forge(self.host)

    def use_forge(self, host):
        """Make this test's project a fresh copy of the template for `host`, with fresh doubles and clock.

        The copy's worktree links and origin URL point at the copy (use_template repoints them), so no git
        command runs to repair them."""
        self.host = host
        BUILD.test = self
        if getattr(self, "origin", None) is not None:
            # use_template copies into an existing origin without clearing it: a second host's origin
            # would keep what the first one pushed.
            shutil.rmtree(self.origin)
        self.use_template(module_template(BUILD))
        self.bare = self.origin
        self.A, self.B = BUILD.data
        if self.host != "github":
            cfg = self.tmp / "yanf.toml"
            cfg.write_text(cfg.read_text().replace('forge = "github"', f'forge = "{self.host}"', 1))
        repo = self.repo()
        self.branch = repo.get(self.B).meta["branch"]
        self.a_branch = repo.get(self.A).meta["branch"]
        self.wt = self.tmp / ".yanf" / "worktrees" / self.B
        self.assertEqual(run_git("rev-parse", "--show-toplevel", cwd=self.wt).strip(), str(self.wt.resolve()))
        # A fresh origin holds only main: no task branch is there before the test pushes one.
        self.assertIsNone(self.remote_sha(self.branch), "origin already has the task branch")
        self.assertIsNone(self.remote_sha(self.a_branch), "origin already has the ancestor's branch")

        if getattr(self, "hosts", None) is not None:
            self.hosts.cleanup()  # a new git double would otherwise run the old one, which logs too
        self.hosts = doubles.install(self)
        self.clock = RecordingClock()
        patcher = mock.patch.object(hostcli, "CLOCK", self.clock)
        patcher.start()
        self.addCleanup(patcher.stop)

    def build_project(self, bare):
        self.ok("init")
        self.bare = bare
        self.set_feedback('test = "true"')
        self.approved_prd()
        self.ok("new", "epic", "login")
        self.A = self.ok("new", "task", "login", "A")["ref"]
        self.B = self.ok("new", "task", "login", "B", "--depends", self.A)["ref"]
        for t in (self.A, self.B):
            self.fill_task(t, "login")
        subprocess.run(["git", "init", "-q", "--bare", str(self.bare)], check=True)
        run_git("init", "-q", "-b", "main", cwd=self.tmp)
        run_git("add", "-A", cwd=self.tmp)
        run_git("commit", "-q", "-m", "start", cwd=self.tmp)
        run_git("remote", "add", "origin", str(self.bare), cwd=self.tmp)
        run_git("push", "-q", "origin", "main", cwd=self.tmp)

        self.build(self.A, "a.txt")
        self.ok("advance", self.A, "in-pr")
        self.build(self.B, "b.txt")
        return self.A, self.B

    def build(self, ref, name):
        wt = Path(self.ok("start", ref)["worktree"])
        (wt / name).write_text(ref + "\n")
        run_git("add", "-A", cwd=wt)
        run_git("commit", "-q", "-m", ref, cwd=wt)
        self.ok("check", "--task", ref)
        self.ok("advance", ref, "in-verify")
        self.ok("review", "record", ref, "--verdict", "PASS")

    # -- helpers

    def repo(self):
        """A Repo on this test's project. Loading the config runs git through the double, and some tests check
        every git call made, so it is loaded afresh each time, as yanf does."""
        return Repo(Config.load(self.tmp))

    def task(self, ref):
        return self.repo().get(ref)

    def all_calls(self):
        return self.hosts.all_calls()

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
        """The branch's sha, read from the ref files (git only when they don't have it)."""
        return read_ref(self.tmp / ".git", f"refs/heads/{branch}") or run_git(
            "rev-parse", f"refs/heads/{branch}", cwd=self.tmp).strip()

    def remote_sha(self, branch):
        sha = read_ref(self.bare, f"refs/heads/{branch}")
        if sha:
            return sha
        out = subprocess.run(["git", "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}"], cwd=self.bare,
                             capture_output=True, text=True)
        return out.stdout.strip() or None

    def verified(self, ref):
        """The `commit` on the task's PASS verify report (T-019)."""
        repo = self.repo()
        return lifecycle.verified_commit(repo, repo.get(ref))

    def bare_fetch(self, src, branch):
        """Set origin's `branch` to the control checkout's `src` (a fetch into the bare repo, not a push)."""
        setup_git("fetch", "-q", str(self.tmp), f"{src}:refs/heads/{branch}", cwd=self.bare)

    def commit_on(self, branch):
        """A new empty commit on `branch`, made without checking it out; returns its sha."""
        tip = setup_git("rev-parse", f"refs/heads/{branch}", cwd=self.tmp).strip()
        new = setup_git("commit-tree", f"{tip}^{{tree}}", "-p", tip, "-m", "after verify", cwd=self.tmp).strip()
        setup_git("update-ref", f"refs/heads/{branch}", new, tip, cwd=self.tmp)
        return new

    def commit_in_worktree(self):
        """A new commit in the task's worktree (which stays clean); returns its sha."""
        setup_git("commit", "-q", "--allow-empty", "-m", "after verify", cwd=self.wt)
        return setup_git("rev-parse", "HEAD", cwd=self.wt).strip()

    def gh_created(self, base=None):
        self.hosts.script("gh", ["pr", "list"], stdout="[]")
        self.hosts.script("gh", ["pr", "create"], stdout=f"Creating pull request\n{GH_PR}\n")

    def pr_view(self, base, url=GH_PR):
        """`gh pr view <url>` answers with an open pull request targeting `base`."""
        self.hosts.script("gh", ["pr", "view", url], stdout=gh_view(base, url))

    def pr_lookup(self, branch, url=None, base="main"):
        """`gh pr list --head <branch>` answers with the open pull request `url`, which targets `base`
        (`url` None: with none). For an ancestor's branch: the task's own lookup keeps the shorter
        `gh pr list` prefix and its own sequence of answers."""
        found = [gh_pr("OPEN", url=url, number=int(url.rsplit("/", 1)[1]))] if url else []
        self.hosts.script("gh", ["pr", "list", "--head", branch], stdout=json.dumps(found))
        if url:
            self.pr_view(base, url)

    def lookups(self, branch):
        """The `gh pr list --head <branch>` calls."""
        return [c for c in self.hosts.calls("gh") if c[:4] == ["pr", "list", "--head", branch]]

    def pr_calls(self, verb):
        """The `gh pr <verb>` calls, in order."""
        return [c for c in self.hosts.calls("gh") if c[:2] == ["pr", verb]]

    def capture_body(self, verb="create"):
        """Read the --body-file `gh pr <verb>` gets, before the driver deletes it."""
        seen = []
        real = hostcli.run

        def spy(argv, cwd=None, clock=None):
            if list(argv[:3]) == ["gh", "pr", verb]:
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
        self.assertEqual(argv[-1], f"{self.verified(self.B)}:{ref}")
        for a in argv:
            self.assertFalse(a.startswith("--force") or a.startswith("+") or a in ("-f", "--mirror", "--all"), a)
            self.assertNotIn(a, ("main", "refs/heads/main", "refs/heads/main:refs/heads/main"))
        self.assertFalse(argv[-1].endswith((":refs/heads/main", ":refs/heads/master")), argv[-1])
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


BUILD = AsTest(OpenProject.build_project)


# ---------------------------------------------------------------------------


class OpenTest(OpenProject):
    """forge open on each host. Each test was a GitHub test and a GitLab twin; the subTest names the forge."""

    def created(self, host):
        """No pull request yet, and `create` answers with the new one's URL."""
        if host == "github":
            self.gh_created()
        else:
            self.hosts.script("glab", ["mr", "list"], stdout="[]")
            self.hosts.script("glab", ["mr", "create"], stdout=f"Creating merge request\n{GL_MR}\n")

    def test_opens_a_stacked_pull_request(self):
        flags = {"github": ("--base", "--head"), "gitlab": ("--target-branch", "--source-branch")}
        for host in FORGES:
            with self.subTest(forge=host):
                self.use_forge(host)
                self.created(host)
                bodies = self.capture_body()
                data = self.ok("forge", "open", self.B)
                self.assertEqual(data["pr"], PR[host])
                self.assertEqual((data["created"], data["reused"]), (True, False))
                self.assertEqual(data["base"], self.a_branch)
                self.assertEqual((data["pr"], data["created"], data["base"]), (PR[host], True, self.a_branch))
                self.assertEqual(data["stacking"], "chained")

                create = next(c for c in self.hosts.calls(CLI[host]) if c[:2] == CREATE[host])
                base_flag, head_flag = flags[host]
                self.assertEqual(create[:7], [*CREATE[host], base_flag, self.a_branch, head_flag, self.branch,
                                              f"--title={self.B}: B"])
                self.assertEqual(self.hosts.calls(OTHER_CLI[host]), [])
                packet = self.ok("packet", self.B)
                self.assertEqual(packet["kind"], "pull-request")
                if host == "github":
                    self.assertEqual(bodies, [packet["markdown"]])
                else:
                    self.assertIn(f"--description={packet['markdown']}", create)

                task = self.task(self.B)
                self.assertEqual((task.meta["pr"], task.status), (PR[host], "in-pr"))
                self.assertTrue(_is_url(task.meta["pr"]))
                self.assert_one_safe_push()
                self.assertEqual([i for i in self.ok("validate")["issues"] if i["severity"] == "error"], [])
                dry = self.ok("commit", "--dry-run")
                self.assertIn(str(task.path.relative_to(self.tmp)), dry["files"])
                self.assert_no_sentinel()

    def test_a_forks_pull_request_is_never_reused(self):
        forks = {"github": gh_pr("OPEN", url=FORK_PR, number=40, cross=True, owner="stranger"),
                 "gitlab": {"iid": 40, "web_url": GL_MR.replace("/12", "/40"), "state": "opened",
                            "source_project_id": 99, "target_project_id": 7}}
        lists = {"github": ["pr", "list"], "gitlab": ["mr", "list"]}
        for host in FORGES:
            with self.subTest(forge=host):
                self.use_forge(host)
                self.hosts.script(CLI[host], lists[host], stdout=json.dumps([forks[host]]))
                self.hosts.script(CLI[host], CREATE[host], stdout=f"{PR[host]}\n")
                data = self.ok("forge", "open", self.B)
                self.assertEqual((data["pr"], data["created"]), (PR[host], True))
                self.assertEqual(self.task(self.B).meta["pr"], PR[host])
                self.assertTrue([c for c in self.hosts.calls(CLI[host]) if c[:2] == CREATE[host]])


class OpenGitHubTest(OpenProject):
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
        self.hosts.script("gh", ["pr", "list"], stdout=json.dumps([gh_pr("OPEN")]))
        data = self.ok("forge", "open", self.B)
        self.assertEqual((data["pr"], data["created"], data["reused"]), (GH_PR, False, True))
        self.assertFalse([c for c in self.hosts.calls("gh") if c[:2] == ["pr", "create"]])
        self.assertEqual(self.task(self.B).status, "in-pr")
        self.assert_one_safe_push()

    def test_a_cross_repo_match_from_the_driver_is_ignored(self):
        fork = {"url": FORK_PR, "number": 40, "state": "open", "cross_repo": True, "head_repo": "stranger/app"}
        unsaid = {"url": FORK_PR, "number": 40, "state": "open"}
        for found in (fork, unsaid):
            with self.subTest(found=found), mock.patch.object(GitHubDriver, "find_pr", return_value=found):
                self.hosts.script("gh", ["pr", "create"], stdout=f"{GH_PR}\n")
                self.assertEqual(self.ok("forge", "open", self.B)["pr"], GH_PR)
                self.assertNotEqual(self.task(self.B).meta["pr"], FORK_PR)
                t = self.task(self.B)
                t.meta.update(pr=None, status="in-verify")
                t.save()

    def test_closed_pull_request_needs_a_person(self):
        self.hosts.script("gh", ["pr", "list"], stdout=json.dumps([gh_pr("CLOSED")]))
        res = self.fails("forge", "open", self.B, code=1, error="needs-person")
        self.assertIn(GH_PR, res["errors"][0]["message"])
        self.assertEqual(self.pushes(), [])

    def test_merged_pull_request_needs_a_person(self):
        self.hosts.script("gh", ["pr", "list"], stdout=json.dumps([gh_pr("MERGED")]))
        res = self.fails("forge", "open", self.B, code=1, error="needs-person")
        self.assertIn("merged", res["errors"][0]["message"])
        self.assertEqual(self.pushes(), [])
        self.assertIsNone(self.task(self.B).meta.get("pr"))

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


    # -- T-021: the verified commit is what goes out

    def test_a_commit_after_pass_is_refused_before_any_host_call(self):
        v = self.verified(self.B)
        tip = self.commit_in_worktree()
        res = self.assert_refused_locally("not-verified")
        msg = res["errors"][0]["message"]
        self.assertIn(v, msg)
        self.assertIn(tip, msg)
        self.assertNotIn("ls-remote", self.git_subcommands())  # preflight and origin's read never ran
        self.assertNotIn("remote", self.git_subcommands())
        self.assertIsNone(self.remote_sha(self.branch))

    def test_the_task_push_is_exactly_the_verified_sha(self):
        v = self.verified(self.B)
        self.assertEqual(v, self.local_sha(self.branch))
        self.gh_created()
        self.ok("forge", "open", self.B)
        self.assertEqual(self.pushes(), [["-c", "push.pushOption=", "push", "--no-follow-tags",
                                          "--no-recurse-submodules", "origin", f"{v}:refs/heads/{self.branch}"]])
        self.assertEqual(self.remote_sha(self.branch), v)

    def test_the_task_push_keeps_the_origin_url_pin(self):
        other = self.tmp.parent / (self.tmp.name + "-other.git")
        self.addCleanup(shutil.rmtree, other, True)
        subprocess.run(["git", "init", "-q", "--bare", str(other)], check=True)
        run_git("remote", "set-url", "--push", "origin", str(other), cwd=self.tmp)
        self.gh_created()
        res = self.fails("forge", "open", self.B, code=1, error="unsafe-push")
        self.assertIn("push URL", res["errors"][0]["message"])
        self.assertEqual(self.pushes(), [])
        self.assertIsNone(self.remote_sha(self.branch))
        self.assertEqual(self.task(self.B).status, "in-verify")

    def move_after_the_preconditions(self):
        """Commit on the task's branch right after forge open's in-pr precondition check (step 3)."""
        real, moved = lifecycle._preconditions, []

        def preconditions(repo, art, frm, to, why, *a, **kw):
            out = real(repo, art, frm, to, why, *a, **kw)
            if to == "in-pr" and not moved:
                moved.append(self.commit_in_worktree())
            return out

        p = mock.patch.object(lifecycle, "_preconditions", preconditions)
        p.start()
        self.addCleanup(p.stop)
        return moved

    def test_a_branch_moved_mid_run_sends_only_the_verified_sha(self):
        v = self.verified(self.B)
        moved = self.move_after_the_preconditions()
        self.gh_created()
        res = self.fails("forge", "open", self.B, code=1, error="not-verified")
        self.assertEqual(len(moved), 1)
        self.assertNotEqual(moved[0], v)
        self.assertEqual(self.local_sha(self.branch), moved[0])
        self.assertEqual(self.remote_sha(self.branch), v)  # the new commit stays local
        self.assertEqual([p[-1] for p in self.pushes()], [f"{v}:refs/heads/{self.branch}"])
        self.assertIn(moved[0], res["errors"][0]["message"])
        task = self.task(self.B)
        self.assertEqual((task.meta.get("pr"), task.status), (GH_PR, "in-verify"))  # recorded; the advance refused

    def test_a_rerun_after_a_failure_past_the_push_sends_the_same_verified_sha(self):
        v = self.verified(self.B)
        self.hosts.script("gh", ["pr", "list"], [{"stdout": "[]"}, {"stdout": json.dumps([gh_pr("OPEN")])}])
        self.hosts.script("gh", ["pr", "create"], code=1, stderr="GraphQL: something broke\n")
        self.fails("forge", "open", self.B, code=1, error="host-error")
        self.assertEqual(self.remote_sha(self.branch), v)
        self.assertEqual(self.task(self.B).status, "in-verify")

        data = self.ok("forge", "open", self.B)
        self.assertEqual((data["pr"], data["created"], data["reused"]), (GH_PR, False, True))
        self.assertEqual([p[-1] for p in self.pushes()], [f"{v}:refs/heads/{self.branch}"] * 2)
        self.assertEqual(self.remote_sha(self.branch), v)
        self.assertEqual(self.task(self.B).status, "in-pr")


class NativeGitHubTest(OpenProject):
    def setUp(self):
        super().setUp()
        self.hosts.script("gh", ["stack", "--help"], stdout="Usage: gh stack\n")
        self.hosts.script("gh", ["extension", "list"], stdout="")
        self.hosts.script("gh", ["pr", "list"], [
            {"stdout": "[]"}, {"stdout": json.dumps([gh_pr("OPEN")])}])
        self.hosts.script("gh", ["stack", "submit"], stdout="submitted\n")
        # T-041: open reads the stack before it submits. Here the branch is already in the expected
        # stack (main <- A <- B), so these tests still reach submit; test_forge_open_stack.py has the rest.
        self.hosts.script("gh", ["stack", "view"], stdout=stack_json("main", self.a_branch, self.branch))
        # T-042: after submit, open reads the pull request's base and sets its title and body.
        # The template's ancestor A is `in-pr` with no `pr` recorded: its pull request is looked up.
        self.pr_view(self.a_branch)
        self.pr_lookup(self.a_branch, PR_A)
        self.hosts.script("gh", ["pr", "edit"], stdout="")

    def bare_git(self, *args):
        return subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.com", *args],
                              cwd=self.bare, check=True, capture_output=True, text=True).stdout.strip()

    def with_submit(self, effect):
        """Run `effect(r)` inside the native submit (after the doubles answer it). Returns a list that
        gets submit's exit code each time the effect ran: a test asserts on it, so an effect that never
        fired (submit moved to another driver method) fails the test instead of passing it."""
        real, ran = GitHubDriver.stack_submit, []

        def stack_submit(drv):
            r = real(drv)
            ran.append(r.code)
            return effect(r)

        p = mock.patch.object(GitHubDriver, "stack_submit", stack_submit)
        p.start()
        self.addCleanup(p.stop)
        return ran

    def assert_submit_effect_ran(self, ran, code=0):
        self.assertEqual(ran, [code])  # the effect ran, once, inside the one submit
        self.assertEqual(len([c for c in self.hosts.calls("gh") if submitted([c])]), 1)

    def assert_nothing_written_to_the_host(self):
        self.assertEqual(self.pr_calls("create") + self.pr_calls("edit"), [])
        self.assertIsNone(self.task(self.B).meta.get("pr"))
        self.assertEqual(self.task(self.B).status, "in-verify")

    def push_index(self, branch):
        ref = f"refs/heads/{branch}"
        v = self.verified({self.branch: self.B, self.a_branch: self.A}[branch])
        return next(i for i, c in enumerate(self.all_calls())
                    if c[0] == "git" and "push" in c and c[-1] == f"{v}:{ref}")

    def test_pushes_the_stack_then_submits_and_records(self):
        self.assertIsNone(self.remote_sha(self.a_branch))  # A's branch was never pushed
        data = self.ok("forge", "open", self.B)
        self.assertEqual((data["pr"], data["created"], data["stacking"]), (GH_PR, True, "native"))
        gh = self.hosts.calls("gh")
        self.assertTrue(submitted(gh))
        # The one place the whole argv is pinned, and with it every `gh stack` command an open runs.
        self.assertEqual([c for c in gh if c[0] == "stack" and c != ["stack", "--help"]],
                         [["stack", "view", "--json"], ["stack", "submit", "--auto", "--open"]])
        self.assertFalse([c for c in gh if c[:2] == ["pr", "create"]])
        seq = self.all_calls()
        submit_at = next(i for i, c in enumerate(seq) if c[0] == "gh" and submitted([c[1:]]))
        self.assertLess(self.push_index(self.branch), submit_at)
        self.assertLess(self.push_index(self.a_branch), submit_at)  # the unpushed ancestor, through hostcli.push
        self.assertEqual(self.remote_sha(self.a_branch), self.local_sha(self.a_branch))
        self.assertTrue(any(c[:3] == ["git", "ls-remote", "--heads"] for c in seq[:submit_at]))
        self.assertTrue(any(c[:3] == ["git", "ls-remote", "--heads"] for c in seq[submit_at:]))
        self.assertEqual(self.task(self.B).status, "in-pr")
        for c in self.pushes():
            self.assertFalse(any(a.startswith(("--force", "+")) for a in c), c)

    def test_diverged_ancestor_needs_a_person_and_submit_doesnt_run(self):
        tree = self.bare_git("rev-parse", "main^{tree}")
        other = self.bare_git("commit-tree", tree, "-p", "main", "-m", "someone else's commit")
        self.bare_git("update-ref", f"refs/heads/{self.a_branch}", other)
        res = self.fails("forge", "open", self.B, code=1, error="needs-person")
        msg = res["errors"][0]["message"]
        self.assertIn(self.a_branch, msg)
        self.assertIn("did not run", msg)
        self.assertFalse(submitted(self.hosts.calls("gh")))
        self.assertEqual(self.remote_sha(self.a_branch), other)  # nothing forced
        self.assertEqual(self.task(self.B).status, "in-verify")

    def test_ancestor_refused_by_the_push_guard(self):
        t = self.task(self.A)
        t.meta["branch"] = "main"  # a protected branch: hostcli.push refuses without running git
        t.save()
        res = self.fails("forge", "open", self.B, code=1, error="needs-person")
        self.assertIn("main", res["errors"][0]["message"])
        self.assertFalse(submitted(self.hosts.calls("gh")))

    def remote_sha_changed_by_submit(self, code):
        """Submit resets the task's branch on origin, then exits `code`: the moved ref wins, whatever the
        exit code, before any `gh pr create` or `gh pr edit`."""
        base = self.local_sha("main")
        if code:
            self.hosts.script("gh", ["stack", "submit"], code=code, stderr=f"gh stack: exit {code}\n")
        self.hosts.script("gh", ["pr", "create"], stdout=f"{GH_PR}\n")  # so a create that ran would show

        def effect(r):
            subprocess.run(["git", "update-ref", f"refs/heads/{self.branch}", base], cwd=self.bare, check=True)
            return r

        ran = self.with_submit(effect)
        res = self.fails("forge", "open", self.B, code=1, error="needs-person")
        self.assertIn(f"origin refs/heads/{self.branch}", res["errors"][0]["message"])
        self.assertNotIn("declaration", res["errors"][0]["message"])
        self.assertEqual(self.task(self.B).status, "in-verify")
        self.assertIsNone(self.task(self.B).meta.get("pr"))
        self.assertEqual(self.remote_sha(self.branch), base)  # the effect did move it
        note = json.loads(lifecycle.open_note_path(self.task(self.B)).read_text(encoding="utf-8"))
        self.assertEqual(note["code"], "needs-person")  # it reaches the inbox
        self.assertIn(f"origin refs/heads/{self.branch}", note["message"])
        self.assert_submit_effect_ran(ran, code)
        self.assert_nothing_written_to_the_host()

    def test_remote_sha_changed_by_submit_needs_a_person(self):
        self.remote_sha_changed_by_submit(0)

    def test_remote_sha_changed_by_submit_exiting_9_needs_a_person(self):
        self.remote_sha_changed_by_submit(9)

    def test_remote_sha_changed_by_submit_exiting_4_needs_a_person(self):
        self.remote_sha_changed_by_submit(4)

    def test_other_ref_moved_by_submit_needs_a_person(self):
        sha = self.local_sha(self.branch)

        def effect(r):
            subprocess.run(["git", "update-ref", "refs/heads/main", sha], cwd=self.bare, check=True)
            subprocess.run(["git", "update-ref", "refs/tags/v9", sha], cwd=self.bare, check=True)
            return r

        ran = self.with_submit(effect)
        msg = self.fails("forge", "open", self.B, code=1, error="needs-person")["errors"][0]["message"]
        self.assertIn("origin refs/heads/main", msg)
        self.assertIn("origin refs/tags/v9", msg)
        self.assert_submit_effect_ran(ran)
        self.assert_nothing_written_to_the_host()

    def test_submit_that_fails_after_a_partial_push(self):
        def effect(r):
            subprocess.run(["git", "update-ref", "refs/heads/yanf/login/stray", self.local_sha("main")],
                           cwd=self.bare, check=True)
            raise YanfFail("`gh stack submit` failed: half done", code="host-error")

        ran = self.with_submit(effect)
        msg = self.fails("forge", "open", self.B, code=1, error="needs-person")["errors"][0]["message"]
        self.assertIn("origin refs/heads/yanf/login/stray", msg)
        self.assertIsNone(self.task(self.B).meta.get("pr"))
        self.assert_submit_effect_ran(ran)
        self.assert_nothing_written_to_the_host()

    def test_submit_that_fails_cleanly_reports_its_error(self):
        self.hosts.script("gh", ["stack", "submit"], code=1, stderr="stack broke\n")
        res = self.fails("forge", "open", self.B, code=1, error="host-error")
        self.assertIn("stack broke", res["errors"][0]["message"])
        self.assertIn("exited 1", res["errors"][0]["message"])
        self.assertEqual(self.task(self.B).status, "in-verify")
        self.assert_nothing_written_to_the_host()

    def test_every_remote_is_watched(self):
        other = self.tmp.parent / (self.tmp.name + "-mirror.git")
        self.addCleanup(shutil.rmtree, other, True)
        subprocess.run(["git", "init", "-q", "--bare", str(other)], check=True)
        run_git("remote", "add", "mirror", str(other), cwd=self.tmp)

        def effect(r):
            subprocess.run(["git", "--git-dir", str(other), "fetch", "-q", str(self.bare), "main:refs/heads/main"],
                           check=True)
            return r

        ran = self.with_submit(effect)
        msg = self.fails("forge", "open", self.B, code=1, error="needs-person")["errors"][0]["message"]
        self.assertIn("mirror refs/heads/main", msg)
        self.assert_submit_effect_ran(ran)
        self.assert_nothing_written_to_the_host()

    def test_existing_pr_skips_submit(self):
        self.hosts.script("gh", ["pr", "list"], stdout=json.dumps([gh_pr("OPEN")]))
        self.assertEqual(self.ok("forge", "open", self.B)["reused"], True)
        self.assertFalse(submitted(self.hosts.calls("gh")))
        # T-042: the native rerun reads its base and sets its title and body before recording it.
        self.assertEqual([c[2] for c in self.pr_calls("view")], [PR_A, GH_PR])  # the ancestor's, looked up
        self.assertEqual([c[:4] for c in self.pr_calls("edit")], [["pr", "edit", GH_PR, f"--title={self.B}: B"]])
        self.assertEqual(self.task(self.B).status, "in-pr")


    # -- T-021: the task's sha, and each ancestor verified or already on origin

    def ancestor_pushes(self):
        return [p for p in self.pushes() if p[-1].endswith(f":refs/heads/{self.a_branch}")]

    def test_the_ancestor_is_pushed_at_its_verified_sha(self):
        va, vb = self.verified(self.A), self.verified(self.B)
        self.assertIsNotNone(va)
        self.ok("forge", "open", self.B)
        self.assertEqual([p[-1] for p in self.ancestor_pushes()], [f"{va}:refs/heads/{self.a_branch}"])
        self.assertNotIn("-u", self.ancestor_pushes()[0])
        self.assertEqual(self.remote_sha(self.a_branch), va)
        self.assertEqual(self.remote_sha(self.branch), vb)

    def test_the_post_submit_check_compares_with_the_verified_sha(self):
        v = self.verified(self.B)
        moved = []

        def effect(r):  # the local branch moves while submit runs; origin stays at V
            moved.append(self.commit_in_worktree())
            return r

        ran = self.with_submit(effect)
        res = self.fails("forge", "open", self.B, code=1, error="not-verified")  # the final advance refuses
        self.assertIn(moved[0], res["errors"][0]["message"])
        self.assertEqual(self.remote_sha(self.branch), v)
        task = self.task(self.B)
        self.assertEqual((task.meta.get("pr"), task.status), (GH_PR, "in-verify"))
        self.assertEqual(len(moved), 1)
        self.assert_submit_effect_ran(ran)

    def test_origin_moved_off_the_verified_sha_outside_submit_needs_a_person(self):
        real = forge_open._send_ancestors

        def send(*args):
            out = real(*args)
            new = self.commit_in_worktree()  # the local tip moves, and origin follows it, before the snapshot
            self.bare_fetch(new, self.branch)
            return out

        with mock.patch.object(forge_open, "_send_ancestors", send):
            res = self.fails("forge", "open", self.B, code=1, error="needs-person")
        self.assertIn(self.verified(self.B)[:12], res["errors"][0]["message"])
        self.assertIsNone(self.task(self.B).meta.get("pr"))

    def assert_ancestor_refused(self, *shas):
        res = self.fails("forge", "open", self.B, code=1, error="needs-person")
        msg = res["errors"][0]["message"]
        for part in (self.A, self.a_branch, *shas):
            self.assertIn(part, msg)
        self.assertFalse(submitted(self.hosts.calls("gh")))
        self.assertEqual(self.pushes(), [])  # checked before any push: the task's own branch isn't sent either
        self.assertIsNone(self.remote_sha(self.branch))
        self.assertIsNone(self.task(self.B).meta.get("pr"))
        self.assertEqual(self.task(self.B).status, "in-verify")
        return msg

    def test_an_ancestor_with_a_commit_after_its_pass_needs_a_person(self):
        va = self.verified(self.A)
        self.bare_fetch("main", self.a_branch)  # origin has an older commit of A's branch
        o = self.remote_sha(self.a_branch)
        la = self.commit_on(self.a_branch)
        self.assertEqual(len({va, o, la}), 3)
        self.assert_ancestor_refused(la, va, o)
        self.assertEqual(self.remote_sha(self.a_branch), o)

    def test_an_ancestor_ahead_of_its_pass_and_absent_on_origin_needs_a_person(self):
        va = self.verified(self.A)
        la = self.commit_on(self.a_branch)
        msg = self.assert_ancestor_refused(la, va)
        self.assertIn("absent", msg)
        self.assertIsNone(self.remote_sha(self.a_branch))

    def test_an_ancestor_whose_local_tip_is_on_origin_proceeds_without_a_push(self):
        la = self.commit_on(self.a_branch)  # e.g. a restack merged the new base and pushed it
        self.bare_fetch(la, self.a_branch)
        data = self.ok("forge", "open", self.B)
        self.assertEqual(data["pr"], GH_PR)
        self.assertTrue(submitted(self.hosts.calls("gh")))
        self.assertEqual(self.ancestor_pushes(), [])
        self.assertEqual(self.remote_sha(self.a_branch), la)
        self.assertEqual(self.task(self.B).status, "in-pr")

    def test_an_ancestor_synced_by_restack_is_accepted(self):
        """T-044: A's parent Z merged and the host rewrote origin's A onto main. `yanf forge restack Z` sets
        A's local branch to origin's commit; A's tip is then on origin (not its verified commit), so
        opening B, stacked on A, accepts A without sending it."""
        pr_z = "https://github.com/acme/app/pull/10"
        z = self.ok("new", "task", "login", "Z")["ref"]
        self.fill_task(z, "login")
        repo = self.repo()
        task = repo.get(z)
        task.meta.update(status="in-pr", pr=pr_z, branch=f"yanf/login/{z}")
        task.save()
        task = repo.get(self.A)
        task.meta.update(depends_on=[z], pr=PR_A)
        task.save()
        va = self.verified(self.A)
        self.bare_fetch(va, self.a_branch)  # what `forge open` sent for A
        new = self.bare_git("commit-tree", f"{va}^{{tree}}", "-p", "main", "-m", "A, rewritten by the host")
        self.bare_git("update-ref", f"refs/heads/{self.a_branch}", new)
        own = {"isCrossRepository": False, "headRepositoryOwner": {"login": "acme"}, "headRepository": {"name": "app"},
               "reviewDecision": "", "statusCheckRollup": [], "baseRefName": "main"}
        self.hosts.script("gh", ["pr", "view", pr_z], stdout=json.dumps(
            {**own, "url": pr_z, "state": "MERGED", "headRefName": f"yanf/login/{z}",
             "mergedAt": "2026-12-01T00:00:00Z"}))
        self.hosts.script("gh", ["pr", "view", PR_A], stdout=json.dumps(
            {**own, "url": PR_A, "state": "OPEN", "headRefName": self.a_branch, "mergedAt": None}))

        data = self.ok("forge", "restack", z)
        self.assertEqual([(r["task"], r["status"], r.get("synced"), r.get("synced_from"), r.get("synced_to"))
                          for r in data["children"]], [(self.A, "synced", True, va, new)])
        self.assertEqual((self.local_sha(self.a_branch), self.remote_sha(self.a_branch)), (new, new))
        self.assertEqual(self.pushes(), [])

        data = self.ok("forge", "open", self.B)
        self.assertEqual((data["pr"], data["created"]), (GH_PR, True))
        self.assertTrue(submitted(self.hosts.calls("gh")))
        self.assertEqual(self.ancestor_pushes(), [])
        self.assertEqual(self.remote_sha(self.a_branch), new)
        self.assertEqual(self.remote_sha(self.branch), self.verified(self.B))
        self.assertEqual(self.task(self.B).status, "in-pr")

    def drop_ancestor_commit(self, how):
        report = Repo(Config.load(self.tmp)).verify_for(self.A)
        if how == "no report":
            report.path.unlink()
        else:
            report.meta.pop("commit")
            report.save()
        self.assertIsNone(self.verified(self.A))

    def ancestor_sha(self):
        repo = Repo(Config.load(self.tmp))
        return forge_open._ancestor_sha(repo, repo.get(self.A), self.wt)

    def fresh_pr_list(self):
        """The pull request lookup as a first run sees it: none, then the one submit made."""
        self.hosts.script("gh", ["pr", "list"], [{"stdout": "[]"}, {"stdout": json.dumps([gh_pr("OPEN")])}])

    def test_an_ancestor_without_a_verified_commit_proceeds_only_when_on_origin(self):
        # One project for every case: the refusals change nothing, so they run first.
        la = self.local_sha(self.a_branch)
        for how in ("no commit", "no report"):
            with self.subTest(how=how):
                self.fresh_pr_list()
                self.drop_ancestor_commit(how)
                msg = self.assert_ancestor_refused(la)
                self.assertIn("none recorded", msg)
                self.assertIn("absent", msg)
                self.bare_fetch(la, self.a_branch)
                self.assertIsNone(self.ancestor_sha())  # L = O: nothing to send
                setup_git("update-ref", "-d", f"refs/heads/{self.a_branch}", cwd=self.bare)

        self.fresh_pr_list()
        self.bare_fetch(la, self.a_branch)
        self.assertEqual(self.ok("forge", "open", self.B)["pr"], GH_PR)
        self.assertEqual(self.ancestor_pushes(), [])
        self.assertEqual(self.task(self.B).status, "in-pr")

    def test_a_host_failure_reading_an_ancestors_origin_keeps_its_code(self):
        self.commit_on(self.a_branch)  # L != V, so origin is read
        self.hosts.script("git", ["ls-remote", "origin", f"refs/heads/{self.a_branch}"], code=128,
                          stderr="remote: HTTP 401: not logged in\n")
        res = self.fails("forge", "open", self.B, code=1, error="auth")
        msg = res["errors"][0]["message"]
        self.assertIn(self.A, msg)
        self.assertIn(self.a_branch, msg)
        self.assertFalse(submitted(self.hosts.calls("gh")))
        self.assertEqual(self.pushes(), [])
        self.assertIsNone(self.remote_sha(self.a_branch))
        self.assertEqual(self.task(self.B).status, "in-verify")

    def test_a_host_failure_sending_an_ancestor_keeps_its_code(self):
        va = self.verified(self.A)
        self.hosts.script("git", ["-c", "push.pushOption=", "push", "--no-follow-tags", "--no-recurse-submodules",
                                  "origin", f"{va}:refs/heads/{self.a_branch}"], code=128,
                          stderr="remote: HTTP 401: not logged in\n")
        res = self.fails("forge", "open", self.B, code=1, error="auth")
        msg = res["errors"][0]["message"]
        self.assertIn(self.A, msg)
        self.assertIn(self.a_branch, msg)
        self.assertFalse(submitted(self.hosts.calls("gh")))
        self.assertIsNone(self.remote_sha(self.a_branch))
        self.assertEqual(self.task(self.B).status, "in-verify")


class StackAncestorsTest(OpenProject):
    def test_ancestors_follow_stack_base(self):
        repo = Repo(Config.load(self.tmp))
        self.assertEqual([t.ref for t in forge_open._stack_ancestors(repo, repo.get(self.B))], [self.A])
        self.assertEqual(forge_open._stack_ancestors(repo, repo.get(self.A)), [])


class OpenGitLabTest(OpenProject):
    host = "gitlab"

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
