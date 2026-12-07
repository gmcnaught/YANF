"""T-008: `yanf forge restack <task>` after the task's pull request merged.

The test project's stacked tasks are A <- B <- C, each `in-pr` with a pull
request. Host calls go to the `gh` / `glab` doubles; `git` goes through the
pass-through double to a local bare repository, so pushes are real and can be
asserted on. A was squash-merged into `main` on the remote unless a test says
otherwise.
"""

import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from unittest import mock

import doubles
from helpers import ProjectTest, module_template, template_project
from yanf import hostcli, inbox
from yanf.errors import YanfFail
from yanf.forge import restack as restack_mod
from yanf.forge.base import BaseDriver
from yanf.forge.github import VIEW_FIELDS, GitHubDriver
from yanf.forge.gitlab import GitLabDriver
from yanf.artifacts import Repo
from yanf.config import Config

SENTINEL = doubles.SENTINEL
GH = "https://github.com/acme/app/pull/{}"
GL = "https://gitlab.com/acme/app/-/merge_requests/{}"
NUMBERS = {"A": 1, "B": 2, "C": 3, "Z": 9}
GH_STATES = {"open": "OPEN", "merged": "MERGED", "closed": "CLOSED"}
GL_STATES = {"open": "opened", "merged": "merged", "closed": "closed"}


FORGES = ("github", "gitlab")
REMOTE = "remote.git"  # the template's bare remote, beside its project/


class AsTest:
    """A template build that runs `method(test)` as the test that first needs the template, with the
    template's project in place of the test's own, so the build's checks are that test's setup checks.
    `data` keeps what the build returned."""

    def __init__(self, method):
        self.method, self.test, self.data = method, None, None
        self.__name__ = method.__name__

    def __call__(self, path):
        test, root = self.test, template_project(path)
        root.mkdir()
        saved, test.tmp = test.tmp, root
        try:
            self.data = self.method(test, Path(path) / REMOTE)
        finally:
            test.tmp = saved


class RecordingClock:
    def __init__(self):
        self.sleeps = []

    def sleep(self, seconds):
        self.sleeps.append(seconds)


class RestackProject(ProjectTest):
    """Tasks A <- B <- C in review; A squash-merged into main on the remote."""

    host = "github"

    init = False  # the project comes from a template built once per host (see build_project)

    def setUp(self):
        super().setUp()
        self.real_git = shutil.which("git")
        self.use_forge(self.host)

    def use_forge(self, host):
        """Make this test's project and remote fresh copies of `host`'s template, with fresh doubles and clock."""
        self.host = host
        build = BUILDS[host]
        build.test = self
        template = module_template(build)
        for child in list(self.tmp.iterdir()):
            if child.is_dir() and not child.is_symlink():
                shutil.rmtree(child)
            else:
                child.unlink()
        self.remote = Path(tempfile.mkdtemp(prefix="yanf-remote-")) / "remote.git"
        self.addCleanup(shutil.rmtree, self.remote.parent, ignore_errors=True)
        shutil.copytree(template_project(template), self.tmp, symlinks=True, dirs_exist_ok=True)
        shutil.copytree(template / REMOTE, self.remote, symlinks=True)
        self.rgit(self.tmp, "remote", "set-url", "origin", str(self.remote))
        self.ref = dict(build.data["ref"])
        self.branch = {k: f"yanf/login/{v}" for k, v in self.ref.items()}
        # B has its worktree; C's was removed (restack recreates it).
        self.rgit(self.tmp, "worktree", "add", "-q", str(self.worktree("B")), self.branch["B"])
        self.old = dict(build.data["old"])  # the remote's B and C, read once when the template was built

        if getattr(self, "hosts", None) is not None:
            self.hosts.cleanup()  # a new git double would otherwise run the old one, which logs too
        self.hosts = doubles.install(self)
        self.clock = RecordingClock()
        patcher = mock.patch.object(hostcli, "CLOCK", self.clock)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.view("A", "merged", base="main")
        self.view("B", "open", base=self.branch["A"])
        self.view("C", "open", base=self.branch["B"])
        if self.host == "github":
            self.hosts.script("gh", ["pr", "edit"], stdout="https://github.com/acme/app/pull/2\n")
        else:
            self.hosts.script("glab", ["mr", "update"], stdout="https://gitlab.com/acme/app/-/merge_requests/2\n")

    def build_project(self, remote):
        """Build the host's project and remote once, as a template; returns the task refs and B's and C's
        remote shas."""
        self.remote = remote
        self.ok("init")
        with open(self.tmp / "yanf.toml", "a", encoding="utf-8") as f:
            f.write('\n[git]\nbase = "main"\n')
        if self.host != "github":
            cfg = self.tmp / "yanf.toml"
            cfg.write_text(cfg.read_text().replace('forge = "github"', f'forge = "{self.host}"', 1))
        self.approved_prd()
        self.ok("new", "epic", "login")
        self.ref = {"A": self.ok("new", "task", "login", "A")["ref"]}
        self.ref["B"] = self.ok("new", "task", "login", "B", "--depends", self.ref["A"])["ref"]
        self.ref["C"] = self.ok("new", "task", "login", "C", "--depends", self.ref["B"])["ref"]
        self.branch = {k: f"yanf/login/{v}" for k, v in self.ref.items()}
        for k in "ABC":
            self.fill_task(self.ref[k], "login")
            self.set_meta(k, status="in-pr", pr=self.pr(k))

        # The code: main <- A (a.txt) <- B (b.txt) <- C (c.txt), all pushed.
        self.rgit(None, "init", "-q", "--bare", str(self.remote))
        top = sorted(p.name for p in self.tmp.iterdir())
        self.rgit(self.tmp, "init", "-q", "-b", "main")
        (self.tmp / ".git" / "info" / "exclude").write_text("".join(f"/{n}\n" for n in top))
        for k, v in (("user.email", "t@example.com"), ("user.name", "T"), ("commit.gpgsign", "false")):
            self.rgit(self.tmp, "config", k, v)
        self.rgit(self.tmp, "remote", "add", "origin", str(self.remote))
        self.commit_file(self.tmp, "base.txt", "base\n", "base")
        self.rgit(self.tmp, "checkout", "-q", "-b", self.branch["A"])
        self.commit_file(self.tmp, "a.txt", "a\n", "A")
        self.rgit(self.tmp, "checkout", "-q", "-b", self.branch["B"])
        self.commit_file(self.tmp, "b.txt", "b\n", "B")
        self.rgit(self.tmp, "checkout", "-q", "-b", self.branch["C"])
        self.commit_file(self.tmp, "c.txt", "c\n", "C")
        self.rgit(self.tmp, "checkout", "-q", "main")
        self.rgit(self.tmp, "push", "-q", "origin", "main", *[self.branch[k] for k in "ABC"])
        # main moves on, then A is squash-merged into it.
        self.commit_file(self.tmp, "m.txt", "m\n", "main moves on")
        self.commit_file(self.tmp, "a.txt", "a\n", "A (squashed)")
        self.rgit(self.tmp, "push", "-q", "origin", "main")
        return {"ref": dict(self.ref), "old": {k: self.remote_sha(k) for k in "BC"}}

    # -- project helpers ------------------------------------------------------

    def pr(self, k):
        return (GH if self.host == "github" else GL).format(NUMBERS[k])

    def repo(self):
        """A Repo on this test's project. The Config is loaded once per yanf.toml text (loading it runs git)."""
        text = (self.tmp / "yanf.toml").read_bytes()
        key = (str(self.tmp), text)
        cached = getattr(self, "_config", None)
        if cached is None or cached[0] != key:
            self._config = cached = (key, Config.load(self.tmp))
        return Repo(cached[1])

    def set_meta(self, k, **fields):
        task = self.repo().get(self.ref[k])
        task.meta.update(fields)
        task.save()

    def task(self, k):
        return self.repo().get(self.ref[k])

    def status(self, k):
        return self.task(k).status

    def worktree(self, k):
        return self.tmp / ".yanf" / "worktrees" / self.ref[k]

    def restack_note(self, k):
        return self.tmp / ".yanf" / "epics" / "login" / "updates" / self.ref[k] / "restack.json"

    def restack(self, k="A"):
        return self.y("forge", "restack", self.ref[k])

    # -- host helpers -----------------------------------------------------------

    def view(self, k, state, base, head=None, responses=None, cross=False):
        """Script the host's answer for k's pull request (a list scripts successive calls)."""
        head = self.branch[k] if head is None else head  # "" reports no head
        if responses is None:
            responses = [(state, base)]
        out = [self._view_response(k, s, b, head, cross) for s, b in responses]
        resp = out[0] if len(out) == 1 else [{"stdout": o} for o in out]
        if self.host == "github":
            argv = ["pr", "view", self.pr(k), "--json", VIEW_FIELDS]
            self.hosts.script("gh", argv, resp if isinstance(resp, list) else None, stdout=resp if isinstance(
                resp, str) else "")
        else:
            iid = str(NUMBERS[k])
            self.hosts.script("glab", ["mr", "view", iid, "-F", "json"], resp if isinstance(resp, list) else None,
                              stdout=resp if isinstance(resp, str) else "")
            self.hosts.script("glab", ["api", f"projects/:id/merge_requests/{iid}/approvals"],
                              stdout=json.dumps({"approved": True, "approvals_left": 0}))

    def _view_response(self, k, state, base, head, cross="absent"):
        """cross: False (this repository), True (a fork), or "absent" (the host doesn't say)."""
        if self.host == "github":
            fork = {}
            if cross != "absent":
                fork = {"isCrossRepository": cross, "headRepositoryOwner": {"login": "someone" if cross else "acme"},
                        "headRepository": {"name": "app"}}
            return json.dumps({**fork, "state": GH_STATES[state], "reviewDecision": "APPROVED", "statusCheckRollup": [],
                               "baseRefName": base, "headRefName": head or None,
                               "mergedAt": "2026-12-01T00:00:00Z" if state == "merged" else None,
                               "url": self.pr(k)})
        ids = {} if cross == "absent" else {"source_project_id": 7 if cross else 1, "target_project_id": 1}
        return json.dumps({**ids, "iid": NUMBERS[k], "state": GL_STATES[state], "target_branch": base,
                           "source_branch": head or None, "web_url": self.pr(k), "merged_at": None,
                           "head_pipeline": None})

    def retargets(self):
        if self.host == "github":
            return [a for a in self.hosts.calls("gh") if a[:2] == ["pr", "edit"]]
        return [a for a in self.hosts.calls("glab") if a[:2] == ["mr", "update"]]

    def native_stacking(self):
        cli = "gh" if self.host == "github" else "glab"
        self.hosts.script(cli, ["stack", "--help"], stdout="Usage: stack\n")
        if cli == "gh":
            self.hosts.script("gh", ["extension", "list"], stdout="")

    # -- git helpers ------------------------------------------------------------

    def rgit(self, cwd, *args):
        """The real git, not the double: test setup isn't YANF's doing."""
        p = subprocess.run([self.real_git, *args], cwd=cwd, capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, f"git {args}: {p.stderr}")
        return p.stdout.strip()

    def commit_file(self, cwd, name, text, msg):
        (Path(cwd) / name).write_text(text)
        self.rgit(cwd, "add", name)
        self.rgit(cwd, "commit", "-q", "-m", msg)
        return self.rgit(cwd, "rev-parse", "HEAD")

    def remote_sha(self, k_or_branch):
        b = self.branch.get(k_or_branch, k_or_branch)
        return self.rgit(self.remote, "rev-parse", f"refs/heads/{b}")

    def local_sha(self, k):
        return self.rgit(self.tmp, "rev-parse", f"refs/heads/{self.branch[k]}")

    def remote_diff(self, a, b):
        a, b = self.branch.get(a, a), self.branch.get(b, b)
        return self.rgit(self.remote, "diff", "--name-only", a, b).split()

    def on_remote(self, ancestor, branch):
        a, b = self.branch.get(ancestor, ancestor), self.branch.get(branch, branch)
        p = subprocess.run([self.real_git, "merge-base", "--is-ancestor", a, b], cwd=self.remote)
        return p.returncode == 0

    def other_clone(self):
        d = Path(tempfile.mkdtemp(prefix="yanf-clone-"))
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        self.rgit(None, "clone", "-q", "-b", "main", str(self.remote), str(d / "c"))
        for k, v in (("user.email", "o@example.com"), ("user.name", "O"), ("commit.gpgsign", "false")):
            self.rgit(d / "c", "config", k, v)
        return d / "c"

    def host_rewrites(self, k, onto="main", base=None, clone=None):
        """Stand in for GitHub after a stacked merge: rebase k's own commit onto origin's `onto` in a scratch
        clone, force it to the bare origin (test setup, through the real git), and make the fake report the
        pull request on `base` (default: `onto`). Returns the clone, for the next branch up."""
        clone = clone or self.other_clone()
        onto = self.branch.get(onto, onto)
        self.rgit(clone, "checkout", "-q", "--detach", f"origin/{self.branch[k]}")
        self.rgit(clone, "rebase", "-q", "--onto", f"origin/{onto}", "HEAD~1")
        self.rgit(clone, "push", "-q", "--force", "origin", f"HEAD:refs/heads/{self.branch[k]}")
        self.assertNotEqual(self.remote_sha(k), self.old[k])
        self.view(k, "open", base=onto if base is None else self.branch.get(base, base))
        return clone

    def only_b(self):
        """A two-task stack: C isn't in review any more, so restack leaves it out."""
        self.set_meta("C", status="done")

    def verified_at(self, k, sha):
        """A PASS verify report for k whose `commit` is sha (the commit `forge open` sent)."""
        p = self.restack_note(k).with_name("verify.md")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f"---\ntask: {self.ref[k]}\nresult: PASS\ncreated: 2026-12-01T00:00:00Z\ncommit: {sha}\n---\n\n"
                     f"# Verify {self.ref[k]}: PASS\n\n## Summary\nok\n\n## Findings\nNone\n")

    def head(self, k):
        return self.rgit(self.worktree(k), "rev-parse", "HEAD")

    def assert_synced(self, k, row, old=None):
        """k's branch and worktree are at origin's rewritten commit, clean, and the row says so."""
        old, new = old or self.old[k], self.remote_sha(k)
        self.assertNotEqual(new, old)
        self.assertEqual((self.local_sha(k), self.head(k)), (new, new))
        self.assertEqual(self.rgit(self.worktree(k), "status", "--porcelain"), "")
        self.assertEqual((row["synced"], row["synced_from"], row["synced_to"]), (True, old, new))

    def assert_not_moved(self, k, local, remote):
        """A refusal: k's branch and worktree where they were, origin too, nothing sent, no retarget."""
        self.assertEqual((self.local_sha(k), self.head(k)), (local, local))
        self.assertEqual(self.rgit(self.worktree(k), "status", "--porcelain"), "")
        self.assertEqual(self.remote_sha(k), remote)
        self.assertEqual(self.pushes(), [])
        self.assertEqual(self.retargets(), [])
        self.assertEqual(self.git_calls("reset"), [])

    def pushes(self):
        return [a for a in self.hosts.calls("git") if "push" in a]

    def pushed_branches(self):
        return [a[-1].split(":")[0].removeprefix("refs/heads/") for a in self.pushes()]

    def git_writes(self):
        """git calls that fetch, merge, push or make branches or worktrees."""
        verbs = {"fetch", "merge", "push", "worktree", "branch", "reset", "checkout", "commit"}
        out = []
        for a in self.hosts.calls("git"):
            i = 0
            while i < len(a) and a[i] == "-c":
                i += 2
            sub = a[i] if i < len(a) else None
            if sub in verbs and a[i:] != ["branch", "--show-current"]:
                out.append(a)
        return out

    def git_calls(self, *words):
        return [a for a in self.hosts.calls("git") if all(w in a for w in words)]

    def reject_pushes_to(self, k):
        hook = self.remote / "hooks" / "pre-receive"
        hook.write_text("#!/bin/sh\nwhile read old new ref; do\n"
                        f'  if [ "$ref" = "refs/heads/{self.branch[k]}" ]; then echo "rejected by test" >&2; '
                        "exit 1; fi\ndone\nexit 0\n")
        hook.chmod(0o755)
        self.addCleanup(lambda: hook.unlink(missing_ok=True))
        return hook

    # -- assertions -------------------------------------------------------------

    def assert_no_sentinel(self):
        for p in (self.tmp / ".yanf").rglob("*"):
            if p.is_file() and "worktrees" not in p.parts:
                self.assertNotIn(SENTINEL, p.read_text(encoding="utf-8", errors="replace"), str(p))
        self.assertNotIn(SENTINEL, (self.tmp / "yanf.toml").read_text())
        log = self.tmp / ".yanf" / "log.jsonl"
        if log.exists():
            self.assertNotIn(SENTINEL, log.read_text())

    def assert_untouched(self):
        """Nothing pushed, merged or retargeted; B and C where they were."""
        self.assertEqual(self.pushes(), [])
        self.assertEqual(self.git_calls("merge", "--no-edit"), [])
        self.assertEqual(self.retargets(), [])
        for k in "BC":
            self.assertEqual(self.remote_sha(k), self.old[k], k)
            self.assertEqual(self.local_sha(k), self.old[k], k)

    def chain_rows(self):
        """The result rows of a full restack of the chain after A merged into main: B onto main (merged,
        pushed, retargeted), C onto B's branch (merged, pushed, base kept)."""
        return [{"task": self.ref["B"], "branch": self.branch["B"], "pr": self.pr("B"), "onto": "main",
                 "status": "restacked", "merged": True, "pushed": True, "retargeted": True},
                {"task": self.ref["C"], "branch": self.branch["C"], "pr": self.pr("C"), "onto": self.branch["B"],
                 "status": "restacked", "merged": True, "pushed": True, "retargeted": False}]

    def codes(self, res):
        return [e["code"] for e in res["errors"]]

    def errors(self, res):
        return [(e["code"], e.get("ref")) for e in res["errors"]]

    def merge_options(self, k, value):
        self.rgit(self.tmp, "config", f"branch.{self.branch[k]}.mergeOptions", value)

    def assert_mid_merge_free(self, k):
        wt = self.worktree(k)
        gitdir = Path(self.rgit(wt, "rev-parse", "--absolute-git-dir"))
        self.assertFalse((gitdir / "MERGE_HEAD").exists())
        self.assertEqual(self.rgit(wt, "status", "--porcelain"), "")

    def local_merge(self, k, onto="origin/main", extra=None):
        """A person merges `onto` into k's branch locally, without pushing."""
        wt = self.worktree(k)
        self.rgit(wt, "fetch", "-q", "origin")
        p = subprocess.run([self.real_git, "merge", "--no-ff", "--no-commit", onto], cwd=wt, capture_output=True,
                           text=True)
        if extra:
            for name, text in extra.items():
                (wt / name).write_text(text)
                self.rgit(wt, "add", name)
        self.rgit(wt, "commit", "-q", "--no-edit")
        return p.returncode == 0


BUILDS = {host: AsTest(RestackProject.build_project) for host in FORGES}


class RestackChainTest(RestackProject):
    def test_restacks_the_chain(self):
        """One restack of the chain on each host. On GitHub it was four tests that each ran the same restack and
        checked one side of it; the GitLab one was their twin through glab."""
        with self.subTest(forge="github"):
            self.assertFalse(self.worktree("C").exists())
            code, res = self.restack()
            self.assertEqual(code, 0, res)
            self.assertEqual(self.status("A"), "done")
            self.assertEqual((self.status("B"), self.status("C")), ("in-pr", "in-pr"))
            self.assertEqual(res["data"]["base"], "main")
            self.assertIs(res["data"]["advanced"], True)
            rows = {r["task"]: r for r in res["data"]["children"]}
            self.assertEqual(rows[self.ref["B"]]["status"], "restacked")
            self.assertEqual(rows[self.ref["C"]]["status"], "restacked")
            self.assertEqual(res["data"]["children"], self.chain_rows())
            self.assertEqual(res["data"]["stacking"], "chained")
            # B retargeted to the base branch; C keeps B as its base.
            self.assertEqual(self.retargets(), [["pr", "edit", self.pr("B"), "--base", "main"]])
            # origin/main merged into B, then origin/B (after B's push) into C.
            self.assertTrue(self.on_remote("main", "B"))
            self.assertTrue(self.on_remote("B", "C"))
            calls = self.hosts.calls("git")
            merge_b = calls.index(next(a for a in calls if "merge" in a and "refs/remotes/origin/main" in a))
            spec_b = f"refs/heads/{self.branch['B']}:"
            push_b = calls.index(next(a for a in calls if "push" in a and a[-1].startswith(spec_b)))
            merge_c = calls.index(next(a for a in calls if "merge" in a
                                       and f"refs/remotes/origin/{self.branch['B']}" in a and "--no-edit" in a))
            self.assertLess(merge_b, push_b)
            self.assertLess(push_b, merge_c)
            # Only merges: the old tips are still on the branches.
            self.assertTrue(self.on_remote(self.old["B"], "B"))
            self.assertTrue(self.on_remote(self.old["C"], "C"))
            self.assertEqual(self.local_sha("B"), self.remote_sha("B"))
            self.assertEqual(self.local_sha("C"), self.remote_sha("C"))
            # Both branches go through hostcli.push, without force.
            expect = []
            for k in "BC":
                spec = f"refs/heads/{self.branch[k]}:refs/heads/{self.branch[k]}"
                expect.append(["-c", "push.pushOption=", "push", "--no-follow-tags", "--no-recurse-submodules",
                               "-u", "origin", spec])
            self.assertEqual(self.pushes(), expect)
            for argv in self.pushes():
                self.assertFalse(any(a.startswith("--force") or a.startswith("+") for a in argv), argv)
                self.assertNotIn("refs/heads/main", argv[-1])
            self.assertEqual(self.git_calls("rebase"), [])
            self.assert_no_sentinel()
            # The remote diffs touch only each task's files.
            self.assertEqual(self.remote_diff("main", "B"), ["b.txt"])
            self.assertEqual(self.remote_diff("B", "C"), ["c.txt"])
            # C's missing worktree was created on its existing branch.
            self.assertTrue(self.worktree("C").exists())
            self.assertEqual(self.rgit(self.worktree("C"), "branch", "--show-current"), self.branch["C"])
        with self.subTest(forge="gitlab"):
            self.use_forge("gitlab")
            code, res = self.restack()
            self.assertEqual(code, 0, res)
            self.assertEqual(self.status("A"), "done")
            self.assertEqual(self.retargets(), [["mr", "update", "2", "--target-branch", "main"]])
            self.assertEqual(self.remote_diff("main", "B"), ["b.txt"])
            self.assertEqual(self.remote_diff("B", "C"), ["c.txt"])
            self.assert_no_sentinel()

    def test_missing_local_branch_starts_from_the_remote(self):
        self.rgit(self.tmp, "branch", "-D", self.branch["C"])
        code, res = self.restack()
        self.assertEqual(code, 0, res)
        self.assertTrue(self.on_remote(self.old["C"], "C"))
        self.assertEqual(self.remote_diff("B", "C"), ["c.txt"])

    def test_already_retargeted_makes_no_retarget_call(self):
        self.view("B", "open", base="main")
        code, res = self.restack()
        self.assertEqual(code, 0, res)
        self.assertEqual(self.retargets(), [])
        self.assertTrue(self.on_remote("main", "B"))

    def test_rerun_after_success_changes_nothing(self):
        self.assertEqual(self.restack()[0], 0)
        self.view("B", "open", base="main")
        before = {k: self.remote_sha(k) for k in "BC"}
        n_push, n_edit = len(self.pushes()), len(self.retargets())
        code, res = self.restack()
        self.assertEqual(code, 0, res)
        self.assertIs(res["data"]["advanced"], False)
        self.assertEqual(len(self.pushes()), n_push)
        self.assertEqual(len(self.retargets()), n_edit)
        self.assertEqual({k: self.remote_sha(k) for k in "BC"}, before)

    def test_grandchild_that_also_depends_on_the_parent_is_restacked_through_its_own_parent(self):
        self.set_meta("C", depends_on=[self.ref["A"], self.ref["B"]])
        code, res = self.restack()
        self.assertEqual(code, 0, res)
        self.assertEqual([(r["task"], r["onto"]) for r in res["data"]["children"]],
                         [(self.ref["B"], "main"), (self.ref["C"], self.branch["B"])])
        self.assertEqual(self.retargets(), [["pr", "edit", self.pr("B"), "--base", "main"]])
        self.assertEqual(self.remote_diff("B", "C"), ["c.txt"])

    def test_merged_into_a_dependencys_branch(self):
        z = self.ok("new", "task", "login", "Z")["ref"]
        self.fill_task(z, "login")
        self.ref["Z"], self.branch["Z"] = z, f"yanf/login/{z}"
        self.set_meta("Z", status="in-pr", pr=self.pr("Z"), branch=self.branch["Z"])
        self.set_meta("A", depends_on=[z])
        clone = self.other_clone()
        self.rgit(clone, "checkout", "-q", "-b", self.branch["Z"], "origin/main")
        self.commit_file(clone, "z.txt", "z\n", "Z")
        self.rgit(clone, "push", "-q", "origin", self.branch["Z"])
        self.view("A", "merged", base=self.branch["Z"])
        code, res = self.restack()
        self.assertEqual(code, 0, res)
        self.assertEqual(res["data"]["base"], self.branch["Z"])
        self.assertEqual(self.retargets(), [["pr", "edit", self.pr("B"), "--base", self.branch["Z"]]])
        self.assertTrue(self.on_remote(self.branch["Z"], "B"))


class RestackRefusalTest(RestackProject):
    def test_not_merged_changes_nothing(self):
        for state in ("open", "closed"):
            with self.subTest(state=state):
                self.view("A", state, base="main")
                code, res = self.restack()
                self.assertEqual(code, 1, res)
                self.assertIn("not-merged", self.codes(res))
                self.assertEqual(res["data"], {"task": self.ref["A"], "pr": self.pr("A"), "stacking": "chained"})
                self.assertEqual(self.status("A"), "in-pr")
                self.assert_untouched()

    def test_unexpected_new_base_needs_a_person(self):
        self.view("A", "merged", base="release")
        code, res = self.restack()
        self.assertEqual(code, 1, res)
        self.assertIn("needs-person", self.codes(res))
        self.assertIn("release", res["errors"][0]["message"])
        self.assertEqual(res["data"], {"task": self.ref["A"], "pr": self.pr("A"), "stacking": "chained"})
        self.assertEqual(self.status("A"), "in-pr")
        self.assert_untouched()

    def test_merged_pr_for_another_branch_needs_a_person(self):
        self.view("A", "merged", base="main", head="someone/else")
        code, res = self.restack()
        self.assertEqual(code, 1, res)
        self.assertIn("needs-person", self.codes(res))
        self.assertEqual(self.status("A"), "in-pr")
        self.assert_untouched()

    def test_merged_pr_without_a_head_needs_a_person(self):
        self.view("A", "merged", base="main", head="")
        code, res = self.restack()
        self.assertEqual(code, 1, res)
        self.assertEqual(self.errors(res), [("needs-person", self.ref["A"])])
        self.assertEqual(self.status("A"), "in-pr")
        self.assert_untouched()

    def test_child_pr_without_a_head_needs_a_person(self):
        self.view("B", "open", base=self.branch["A"], head="")
        code, res = self.restack()
        self.assertEqual(code, 1, res)
        self.assertEqual(self.errors(res), [("needs-person", self.ref["B"])])
        self.assert_untouched()

    def test_prs_from_forks_need_a_person(self):
        """A merged pull request (A's) or a child's (B's) from a fork, or whose host doesn't say, needs a person.
        On GitHub these were two tests; GitLab's twin checked a fork's merged request and a child's that doesn't say."""
        cases = {"github": (("merged", True), ("merged", "absent"), ("child", True), ("child", "absent")),
                 "gitlab": (("merged", True), ("child", "absent"))}
        for host in FORGES:
            if host != self.host:
                self.use_forge(host)
            for pr, cross in cases[host]:
                with self.subTest(forge=host, pr=pr, cross=cross):
                    self.view("A", "merged", base="main")
                    self.view("B", "open", base=self.branch["A"])
                    k = "A" if pr == "merged" else "B"
                    if pr == "merged":
                        self.view("A", "merged", base="main", cross=cross)
                    else:
                        self.view("B", "open", base=self.branch["A"], cross=cross)
                    code, res = self.restack()
                    self.assertEqual(code, 1, res)
                    self.assertEqual(self.errors(res), [("needs-person", self.ref[k])])
                    if pr == "merged":
                        self.assertIn("fork" if cross is True else "didn't report", res["errors"][0]["message"])
                        self.assertEqual(self.status("A"), "in-pr")
                    self.assert_untouched()

    def test_closed_child_needs_a_person_and_nothing_is_pushed(self):
        self.view("B", "closed", base=self.branch["A"])
        code, res = self.restack()
        self.assertEqual(code, 1, res)
        self.assertEqual([(e["code"], e.get("ref")) for e in res["errors"]], [("needs-person", self.ref["B"])])
        self.assert_untouched()
        rows = {r["task"]: r["status"] for r in res["data"]["children"]}
        self.assertEqual(rows, {self.ref["B"]: "needs-person", self.ref["C"]: "skipped"})
        self.assertEqual(self.status("A"), "done")

    def test_child_with_an_unexpected_base_needs_a_person(self):
        self.view("B", "open", base="release")
        code, res = self.restack()
        self.assertEqual(code, 1, res)
        self.assertIn("needs-person", self.codes(res))
        self.assert_untouched()

    def test_native_stacking_needs_a_person(self):
        """GitLab: native stacking rewrites the stack, so restack stops and runs nothing. (GitHub with native
        stacking runs the chained restack: RestackNativeGitHubTest.)"""
        reads = {"gitlab": (["stack", "sync"], ["mr", "view"])}
        for host in ("gitlab",):
            with self.subTest(forge=host):
                if host != self.host:
                    self.use_forge(host)
                cli = "gh" if host == "github" else "glab"
                self.native_stacking()
                code, res = self.restack()
                self.assertEqual(code, 1, res)
                self.assertIn("needs-person", self.codes(res))
                self.assertIn(f"{cli} stack sync", res["errors"][0]["message"])
                self.assertEqual(res["data"]["native"]["command"], f"{cli} stack sync")
                self.assertTrue(res["data"]["native"]["rewrites"])
                self.assertEqual([a for a in self.hosts.calls(cli) if a[:2] in reads[host]], [])
                self.assertEqual(self.git_writes(), [])
                self.assertEqual(self.status("A"), "in-pr")
                self.assert_untouched()
                self.assertEqual(res["data"]["stacking"], "native")

    def test_dirty_worktree_refuses_before_any_host_call(self):
        (self.worktree("B") / "b.txt").write_text("edited\n")
        code, res = self.restack()
        self.assertEqual(code, 1, res)
        self.assertIn("dirty", self.codes(res))
        self.assertEqual(self.hosts.calls("gh"), [])
        self.assertEqual(self.status("A"), "in-pr")
        self.assert_untouched()

    def test_task_without_a_pr_is_refused(self):
        self.set_meta("A", pr=None)
        code, res = self.restack()
        self.assertEqual(code, 1, res)
        self.assertIn("no-pr", self.codes(res))
        self.assertEqual(self.hosts.calls("gh"), [])

    def test_diverged_branch_needs_a_person(self):
        clone = self.other_clone()
        self.rgit(clone, "checkout", "-q", self.branch["B"])
        self.commit_file(clone, "b2.txt", "remote\n", "remote work")
        self.rgit(clone, "push", "-q", "origin", self.branch["B"])
        self.commit_file(self.worktree("B"), "b3.txt", "local\n", "local work")
        remote_b, local_b = self.remote_sha("B"), self.local_sha("B")
        code, res = self.restack()
        self.assertEqual(code, 1, res)
        self.assertEqual([(e["code"], e.get("ref")) for e in res["errors"]], [("needs-person", self.ref["B"])])
        self.assertIn("diverged", res["errors"][0]["message"])
        self.assertEqual(self.pushes(), [])
        self.assertEqual((self.remote_sha("B"), self.local_sha("B")), (remote_b, local_b))
        self.assertEqual(self.remote_sha("C"), self.old["C"])

    def test_unpushed_local_commit_needs_a_person(self):
        self.commit_file(self.worktree("B"), "b3.txt", "local\n", "local work")
        code, res = self.restack()
        self.assertEqual(code, 1, res)
        self.assertEqual([(e["code"], e.get("ref")) for e in res["errors"]], [("needs-person", self.ref["B"])])
        self.assertEqual(self.pushes(), [])
        self.assertEqual(self.remote_sha("B"), self.old["B"])

    def test_local_clean_merge_of_the_base_is_pushed(self):
        self.assertTrue(self.local_merge("B"))
        local = self.local_sha("B")
        code, res = self.restack()
        self.assertEqual(code, 0, res)
        self.assertEqual(self.remote_sha("B"), local)
        self.assertEqual(self.git_calls("merge", "--no-edit", "refs/remotes/origin/main"), [])
        self.assertEqual(self.remote_diff("main", "B"), ["b.txt"])

    def test_local_merge_with_extra_edits_needs_a_person(self):
        self.assertTrue(self.local_merge("B", extra={"sneaky.txt": "extra\n"}))
        local = self.local_sha("B")
        code, res = self.restack()
        self.assertEqual(code, 1, res)
        self.assertEqual(self.errors(res), [("needs-person", self.ref["B"])])
        self.assertIn("more than the merge", res["errors"][0]["message"])
        self.assertEqual(self.pushes(), [])
        self.assertEqual((self.remote_sha("B"), self.local_sha("B")), (self.old["B"], local))

    def test_local_merge_of_another_branch_needs_a_person(self):
        self.local_merge("B", onto=f"origin/{self.branch['C']}")
        code, res = self.restack()
        self.assertEqual(code, 1, res)
        self.assertEqual(self.errors(res), [("needs-person", self.ref["B"])])
        self.assertEqual(self.pushes(), [])

    def test_worktree_dirtied_before_the_fast_forward_is_left_alone(self):
        clone = self.other_clone()
        self.rgit(clone, "checkout", "-q", self.branch["B"])
        self.commit_file(clone, "b2.txt", "more\n", "more B")
        self.rgit(clone, "push", "-q", "origin", self.branch["B"])
        (self.worktree("B") / "b.txt").write_text("work in progress\n")
        with mock.patch.object(restack_mod, "_check_worktrees"):  # dirtied after the up-front check
            code, res = self.restack()
        self.assertEqual(code, 1, res)
        self.assertEqual(self.errors(res), [("dirty", self.ref["B"])])
        self.assertEqual((self.worktree("B") / "b.txt").read_text(), "work in progress\n")
        self.assertEqual(self.local_sha("B"), self.old["B"])
        self.assertEqual(self.git_calls("merge", "--ff-only"), [])
        self.assertEqual(self.pushes(), [])

    def test_branch_behind_its_remote_is_fast_forwarded_first(self):
        clone = self.other_clone()
        self.rgit(clone, "checkout", "-q", self.branch["B"])
        extra = self.commit_file(clone, "b2.txt", "more\n", "more B")
        self.rgit(clone, "push", "-q", "origin", self.branch["B"])
        code, res = self.restack()
        self.assertEqual(code, 0, res)
        self.assertTrue(self.git_calls("merge", "--ff-only", f"refs/remotes/origin/{self.branch['B']}"))
        self.assertTrue(self.on_remote(extra, "B"))
        self.assertTrue(self.on_remote("main", "B"))
        self.assertEqual(sorted(self.remote_diff("main", "B")), ["b.txt", "b2.txt"])


class RestackNativeGitHubTest(RestackProject):
    """T-040: on GitHub with native stacking (`gh stack` from GitHub's own extension), restack runs the chained
    restack. It never runs a `gh stack` command other than the `--help` preflight probes with."""

    GH_STACK_NEVER = ("sync", "rebase", "modify", "push", "unstack", "link", "merge", "submit", "init", "add", "view")

    def merge_commit_on_main(self):
        """Replace the template's squash of A on the remote's main with a merge commit of A's branch."""
        clone = self.other_clone()
        self.rgit(clone, "reset", "-q", "--hard", "origin/main~1")  # main before the squash
        self.rgit(clone, "merge", "-q", "--no-ff", "-m", "Merge A", f"origin/{self.branch['A']}")
        self.rgit(clone, "push", "-q", "--force", "origin", "main")  # test setup, through the real git
        self.assertEqual(len(self.rgit(self.remote, "rev-list", "--parents", "-n", "1", "main").split()), 3)
        self.assertTrue(self.on_remote("A", "main"))

    def assert_no_native_commands(self):
        """Native stacking was detected, and nothing of `gh stack` ran but the probe; no `gh pr merge`."""
        gh = self.hosts.calls("gh")
        stack = [a for a in gh if a[:1] == ["stack"]]
        self.assertTrue(stack, "preflight didn't probe `gh stack --help`")
        self.assertEqual([a for a in stack if a != ["stack", "--help"]], [])
        for verb in self.GH_STACK_NEVER:
            self.assertEqual([a for a in gh if a[:2] == ["stack", verb]], [], verb)
        self.assertEqual([a for a in gh if a[:2] == ["pr", "merge"]], [])
        self.assertEqual(self.git_calls("rebase"), [])

    def assert_restacked(self, res):
        self.assertEqual(res["data"]["stacking"], "native")
        self.assertNotIn("native", res["data"])
        self.assertEqual(self.status("A"), "done")
        self.assertEqual((self.status("B"), self.status("C")), ("in-pr", "in-pr"))
        self.assertIs(res["data"]["advanced"], True)
        self.assertEqual(res["data"]["base"], "main")
        # origin/main merged into B, then origin/B (after B's push) into C.
        calls = self.hosts.calls("git")
        merge_b = calls.index(next(a for a in calls if "merge" in a and "refs/remotes/origin/main" in a))
        push_b = calls.index(next(a for a in calls if "push" in a
                                  and a[-1].startswith(f"refs/heads/{self.branch['B']}:")))
        merge_c = calls.index(next(a for a in calls if "merge" in a and "--no-edit" in a
                                   and f"refs/remotes/origin/{self.branch['B']}" in a))
        self.assertLess(merge_b, push_b)
        self.assertLess(push_b, merge_c)
        self.assertTrue(self.on_remote("main", "B"))
        self.assertTrue(self.on_remote("B", "C"))
        # Only merges: the old tips are still on the branches.
        self.assertTrue(self.on_remote(self.old["B"], "B"))
        self.assertTrue(self.on_remote(self.old["C"], "C"))
        # Both branches go through hostcli.push, without force, and never to the base branch.
        expect = []
        for k in "BC":
            spec = f"refs/heads/{self.branch[k]}:refs/heads/{self.branch[k]}"
            expect.append(["-c", "push.pushOption=", "push", "--no-follow-tags", "--no-recurse-submodules",
                           "-u", "origin", spec])
        self.assertEqual(self.pushes(), expect)
        for argv in self.pushes():
            self.assertFalse(any(a.startswith("--force") or a.startswith("+") for a in argv), argv)
            self.assertNotIn("refs/heads/main", argv[-1])
        self.assertEqual(self.retargets(), [["pr", "edit", self.pr("B"), "--base", "main"]])
        self.assertEqual(self.remote_diff("main", "B"), ["b.txt"])
        self.assertEqual(self.remote_diff("B", "C"), ["c.txt"])
        self.assert_no_native_commands()
        self.assert_no_sentinel()

    def test_squash_merged_parent_runs_the_chained_restack(self):
        self.native_stacking()
        code, res = self.restack()
        self.assertEqual(code, 0, res)
        self.assert_restacked(res)
        # The rows the chained run gives (RestackChainTest.test_restacks_the_chain asserts the same rows).
        self.assertEqual(res["data"]["children"], self.chain_rows())

    def test_merge_commit_parent_runs_the_chained_restack(self):
        self.merge_commit_on_main()
        self.native_stacking()
        code, res = self.restack()
        self.assertEqual(code, 0, res)
        self.assert_restacked(res)
        self.assertEqual(res["data"]["children"], self.chain_rows())
        # B's merge is of its old tip and the merge commit on main.
        self.assertEqual(self.rgit(self.remote, "rev-list", "--parents", "-n", "1", self.branch["B"]).split()[1:],
                         [self.old["B"], self.remote_sha("main")])

    def test_already_retargeted_by_the_host_makes_no_retarget_call(self):
        self.native_stacking()
        self.view("B", "open", base="main")
        code, res = self.restack()
        self.assertEqual(code, 0, res)
        self.assertEqual(self.retargets(), [])
        self.assertTrue(self.on_remote("main", "B"))
        self.assertEqual(self.pushed_branches(), [self.branch["B"], self.branch["C"]])
        self.assert_no_native_commands()

    def test_rewritten_and_retargeted_by_the_host_is_synced(self):
        """T-044: GitHub rewrote origin's B onto main and retargeted its pull request when A merged. The local
        branch, still at the commit origin had, is set to origin's; nothing is sent and nothing retargeted."""
        self.native_stacking()
        self.only_b()
        self.host_rewrites("B")
        new = self.remote_sha("B")
        code, res = self.restack()
        self.assertEqual(code, 0, res)
        self.assertEqual(res["errors"], [])
        self.assertEqual(self.status("A"), "done")
        self.assertEqual(res["data"]["children"], [
            {"task": self.ref["B"], "branch": self.branch["B"], "pr": self.pr("B"), "onto": "main",
             "status": "synced", "merged": False, "pushed": False, "retargeted": False,
             "synced": True, "synced_from": self.old["B"], "synced_to": new}])
        self.assert_synced("B", res["data"]["children"][0])
        self.assertEqual(self.remote_sha("B"), new)
        self.assertEqual(self.pushes(), [])
        self.assertEqual(self.retargets(), [])
        self.assertEqual(self.git_calls("merge", "--no-edit"), [])
        self.assertEqual(res["data"]["stacking"], "native")
        self.assert_no_native_commands()
        entry = [e for e in map(json.loads, (self.tmp / ".yanf" / "log.jsonl").read_text().splitlines())
                 if e.get("event") == "restack" and e.get("ref") == self.ref["B"]][-1]
        self.assertEqual((entry["result"], entry["synced"]), ("synced", True))
        self.assert_no_sentinel()

    def test_conflict_writes_the_note_as_chained(self):
        self.native_stacking()
        clone = self.other_clone()
        self.commit_file(clone, "b.txt", "main's b\n", "main also writes b.txt")
        self.rgit(clone, "push", "-q", "origin", "main")
        code, res = self.restack()
        self.assertEqual(code, 1, res)
        self.assertEqual(self.errors(res), [("restack-conflict", self.ref["B"])])
        rows = {r["task"]: r for r in res["data"]["children"]}
        self.assertEqual(rows[self.ref["B"]]["status"], "conflict")
        self.assertEqual(rows[self.ref["B"]]["files"], ["b.txt"])
        self.assertEqual(rows[self.ref["C"]]["status"], "skipped")
        note = json.loads(self.restack_note("B").read_text())
        self.assertEqual(set(note), {"parent", "base", "files", "at"})
        self.assertEqual((note["parent"], note["base"], note["files"]), (self.ref["A"], "main", ["b.txt"]))
        self.assertFalse(self.restack_note("C").exists())
        self.assertEqual(self.pushes(), [])
        self.assertEqual(self.retargets(), [])
        for k in "BC":
            self.assertEqual(self.remote_sha(k), self.old[k], k)
            self.assertEqual(self.local_sha(k), self.old[k], k)
        self.assert_mid_merge_free("B")
        self.assertIn(("restack-conflict", self.ref["B"]), [(i["kind"], i["ref"]) for i in self.ok("inbox")])
        self.assertEqual(res["data"]["stacking"], "native")
        self.assert_no_native_commands()
        self.assert_no_sentinel()

    def test_refusals_after_preflight_say_the_stacking(self):
        """`not-merged` and an unexpected new base: exit 1, the same code, and `data` with the stacking detected."""
        self.native_stacking()
        cases = (("open", "main", "not-merged"), ("closed", "main", "not-merged"),
                 ("merged", "release", "needs-person"))
        for state, base, code_ in cases:
            with self.subTest(state=state, base=base):
                self.view("A", state, base=base)
                code, res = self.restack()
                self.assertEqual(code, 1, res)
                self.assertIs(res["ok"], False)
                self.assertEqual(self.errors(res), [(code_, self.ref["A"])])
                self.assertEqual(res["data"], {"task": self.ref["A"], "pr": self.pr("A"), "stacking": "native"})
                self.assertEqual(self.status("A"), "in-pr")
                self.assert_untouched()
        self.assertIn("release", res["errors"][0]["message"])
        self.assert_no_native_commands()

    def test_the_choice_is_the_drivers_declaration(self):
        """restack reads `restack_native_chained`, not the host's name: GitHub: yes, GitLab and the default: no."""
        self.assertIs(GitHubDriver.restack_native_chained, True)
        self.assertIs(GitLabDriver.restack_native_chained, False)
        self.assertIs(BaseDriver.restack_native_chained, False)
        self.assertEqual(GitHubDriver.native_restack.as_dict(),
                         {"command": "gh stack sync", "argv": ["gh", "stack", "sync"], "rewrites": True,
                          "pushes": True,
                          "note": "Never run by YANF: it rebases the stack and force-pushes. `yanf forge restack` "
                                  "merges and pushes unforced instead."})
        self.assertNotIn("restack_native_chained", str(GitHubDriver().native()))
        # A driver that declares no: the refusal, with nothing run.
        self.native_stacking()
        with mock.patch.object(GitHubDriver, "restack_native_chained", False):
            code, res = self.restack()
        self.assertEqual(code, 1, res)
        self.assertEqual(self.codes(res), ["needs-person"])
        self.assertIn("gh stack sync", res["errors"][0]["message"])
        self.assertEqual(res["data"]["native"]["command"], "gh stack sync")
        self.assertEqual(res["data"]["stacking"], "native")
        self.assertEqual([a for a in self.hosts.calls("gh") if a[:2] == ["pr", "view"]], [])
        self.assertEqual(self.git_writes(), [])
        self.assertEqual(self.status("A"), "in-pr")
        self.assert_untouched()


class RestackSyncTest(RestackProject):
    """T-044 (prd/restack-native-merge R1, R2): a dependent whose origin branch the host rewrote is set to
    origin's commit when its local tip is a commit origin had (the remote-tracking ref before restack's
    first fetch, or the PASS verify report's commit) and its worktree is clean. GitHub only. Every refusal
    leaves the local branch, the worktree and origin where they were."""

    def rows(self, res):
        return {k: r for k in "BC" for r in res["data"]["children"] if r["task"] == self.ref[k]}

    def test_local_tip_at_the_verified_commit_syncs_after_an_earlier_fetch(self):
        self.only_b()
        self.host_rewrites("B")
        new = self.remote_sha("B")
        self.rgit(self.tmp, "fetch", "-q", "origin")  # anything's fetch: the remote-tracking ref is the new sha
        self.assertEqual(self.rgit(self.tmp, "rev-parse", f"refs/remotes/origin/{self.branch['B']}"), new)
        # No verified commit: the local tip matches nothing origin is known to have had.
        code, res = self.restack()
        self.assertEqual(code, 1, res)
        self.assertEqual(self.errors(res), [("needs-person", self.ref["B"])])
        self.assertIn("diverged", res["errors"][0]["message"])
        self.assert_not_moved("B", self.old["B"], new)
        # The PASS verify report's commit is the local tip: synced.
        self.verified_at("B", self.old["B"])
        code, res = self.restack()
        self.assertEqual(code, 0, res)
        row = self.rows(res)["B"]
        self.assertEqual(row["status"], "synced")
        self.assert_synced("B", row)
        self.assertEqual(self.remote_sha("B"), new)
        self.assertEqual(self.pushes(), [])
        self.assertEqual(self.retargets(), [])

    def test_a_local_commit_origin_never_had_needs_a_person(self):
        self.host_rewrites("B")
        new = self.remote_sha("B")
        local = self.commit_file(self.worktree("B"), "b3.txt", "local\n", "local work")
        code, res = self.restack()
        self.assertEqual(code, 1, res)
        self.assertEqual(self.errors(res), [("needs-person", self.ref["B"])])
        message = res["errors"][0]["message"]
        self.assertIn("diverged", message)
        for sha in (local, self.old["B"], new):  # local, the ref before the fetch, origin
            self.assertIn(sha[:12], message)
        self.assertEqual({k: r["status"] for k, r in self.rows(res).items()}, {"B": "needs-person", "C": "skipped"})
        self.assertNotIn("synced", self.rows(res)["B"])
        self.assert_not_moved("B", local, new)
        self.assertEqual((self.local_sha("C"), self.remote_sha("C")), (self.old["C"], self.old["C"]))

    def test_a_dirty_worktree_is_refused_before_anything_changes(self):
        self.host_rewrites("B")
        new = self.remote_sha("B")
        wt = self.worktree("B")
        for kind, name, text in (("uncommitted", "b.txt", "edited\n"), ("untracked", "new.txt", "new\n")):
            with self.subTest(kind=kind):
                (wt / name).write_text(text)
                code, res = self.restack()
                self.assertEqual(code, 1, res)
                self.assertEqual(self.errors(res), [("dirty", self.ref["B"])])
                self.assertEqual(self.status("A"), "in-pr")
                self.assertEqual(self.hosts.calls("gh"), [])
                self.assertEqual((wt / name).read_text(), text)
                self.assertEqual((self.local_sha("B"), self.head("B"), self.remote_sha("B")),
                                 (self.old["B"], self.old["B"], new))
                self.assertEqual(self.git_writes(), [])
                self.assertEqual(self.pushes(), [])
                self.assertEqual(self.retargets(), [])
                if kind == "uncommitted":
                    self.rgit(wt, "checkout", "-q", "--", name)

    def test_a_worktree_dirtied_after_the_up_front_check_is_not_synced(self):
        """The sync's own clean check, just before the reset: nothing local is discarded."""
        self.host_rewrites("B")
        new = self.remote_sha("B")
        wt = self.worktree("B")
        for kind, name, text in (("uncommitted", "b.txt", "work in progress\n"), ("untracked", "new.txt", "new\n")):
            with self.subTest(kind=kind):
                (wt / name).write_text(text)
                with mock.patch.object(restack_mod, "_check_worktrees"):  # dirtied after the up-front check
                    code, res = self.restack()
                self.assertEqual(code, 1, res)
                self.assertEqual(self.errors(res), [("needs-person", self.ref["B"])])
                self.assertIn("diverged", res["errors"][0]["message"])
                self.assertNotIn("synced", self.rows(res)["B"])
                self.assertEqual((wt / name).read_text(), text)
                self.assertEqual((self.local_sha("B"), self.head("B"), self.remote_sha("B")),
                                 (self.old["B"], self.old["B"], new))
                self.assertEqual(self.git_calls("reset"), [])
                self.assertEqual(self.pushes(), [])
                self.assertEqual(self.retargets(), [])
                if kind == "uncommitted":
                    self.rgit(wt, "checkout", "-q", "--", name)

    def test_a_pull_request_still_on_the_parents_branch_is_synced_then_retargeted(self):
        self.only_b()
        self.host_rewrites("B", base="A")
        new = self.remote_sha("B")
        code, res = self.restack()
        self.assertEqual(code, 0, res)
        row = self.rows(res)["B"]
        self.assertEqual((row["status"], row["merged"], row["pushed"], row["retargeted"]),
                         ("restacked", False, False, True))
        self.assert_synced("B", row)
        self.assertEqual(self.retargets(), [["pr", "edit", self.pr("B"), "--base", "main"]])
        self.assertEqual(self.pushes(), [])
        self.assertEqual(self.remote_sha("B"), new)

    def test_a_base_that_moved_after_the_rewrite_is_merged_in_and_sent_unforced(self):
        self.only_b()
        clone = self.host_rewrites("B")
        rewritten = self.remote_sha("B")
        self.rgit(clone, "checkout", "-q", "main")
        self.commit_file(clone, "m2.txt", "m2\n", "main moves on again")
        self.rgit(clone, "push", "-q", "origin", "main")
        code, res = self.restack()
        self.assertEqual(code, 0, res)
        row = self.rows(res)["B"]
        self.assertEqual((row["status"], row["merged"], row["pushed"], row["retargeted"]),
                         ("restacked", True, True, False))
        self.assertEqual((row["synced"], row["synced_from"], row["synced_to"]), (True, self.old["B"], rewritten))
        # A merge of the rewritten commit and origin/main, sent without force.
        self.assertEqual(self.rgit(self.remote, "rev-list", "--parents", "-n", "1", self.branch["B"]).split()[1:],
                         [rewritten, self.remote_sha("main")])
        self.assertEqual((self.local_sha("B"), self.head("B")), (self.remote_sha("B"), self.remote_sha("B")))
        spec = f"refs/heads/{self.branch['B']}:refs/heads/{self.branch['B']}"
        self.assertEqual(self.pushes(), [["-c", "push.pushOption=", "push", "--no-follow-tags",
                                          "--no-recurse-submodules", "-u", "origin", spec]])
        self.assertEqual(self.retargets(), [])
        self.assertEqual(sorted(self.remote_diff("main", "B")), ["b.txt"])

    def test_both_rewritten_branches_of_a_three_task_stack_sync_in_one_call(self):
        clone = self.host_rewrites("B")
        self.host_rewrites("C", onto="B", clone=clone)
        new = {k: self.remote_sha(k) for k in "BC"}
        code, res = self.restack()
        self.assertEqual(code, 0, res)
        rows = self.rows(res)
        self.assertEqual({k: (r["status"], r["onto"]) for k, r in rows.items()},
                         {"B": ("synced", "main"), "C": ("synced", self.branch["B"])})
        for k in "BC":
            self.assert_synced(k, rows[k])
        self.assertEqual({k: self.remote_sha(k) for k in "BC"}, new)
        self.assertEqual(self.pushes(), [])
        self.assertEqual(self.retargets(), [])
        self.assertEqual(self.git_calls("merge", "--no-edit"), [])

    def test_a_refusal_above_a_synced_branch_leaves_the_sync_and_a_rerun_is_up_to_date(self):
        clone = self.host_rewrites("B")
        self.host_rewrites("C", onto="B", clone=clone)
        new = {k: self.remote_sha(k) for k in "BC"}
        self.rgit(self.tmp, "worktree", "add", "-q", str(self.worktree("C")), self.branch["C"])
        local_c = self.commit_file(self.worktree("C"), "c3.txt", "local\n", "local work")
        code, res = self.restack()
        self.assertEqual(code, 1, res)
        self.assertEqual(self.errors(res), [("needs-person", self.ref["C"])])
        rows = self.rows(res)
        self.assertEqual((rows["B"]["status"], rows["C"]["status"]), ("synced", "needs-person"))
        self.assert_synced("B", rows["B"])
        for sha in (local_c, self.old["C"], new["C"]):
            self.assertIn(sha[:12], res["errors"][0]["message"])
        self.assertEqual((self.local_sha("C"), self.head("C"), self.remote_sha("C")), (local_c, local_c, new["C"]))
        self.assertEqual(self.pushes(), [])
        self.assertEqual(self.retargets(), [])
        resets = len(self.git_calls("reset"))
        self.assertEqual(resets, 1)  # B's sync

        code, res = self.restack()
        self.assertEqual(code, 1, res)
        rows = self.rows(res)
        self.assertEqual(rows["B"], {"task": self.ref["B"], "branch": self.branch["B"], "pr": self.pr("B"),
                                     "onto": "main", "status": "up-to-date", "merged": False, "pushed": False,
                                     "retargeted": False})
        self.assertEqual(rows["C"]["status"], "needs-person")
        self.assertEqual((self.local_sha("B"), self.local_sha("C")), (new["B"], local_c))
        self.assertEqual(len(self.git_calls("reset")), resets)
        self.assertEqual(self.pushes(), [])
        self.assertEqual(self.retargets(), [])

    def test_a_sync_that_lands_elsewhere_is_put_back(self):
        self.only_b()
        self.host_rewrites("B")
        new = self.remote_sha("B")
        real, calls = restack_mod._reset, []

        def reset(path, sha):
            calls.append(sha)
            return real(path, self.remote_sha("main") if len(calls) == 1 else sha)  # the sync lands elsewhere

        with mock.patch.object(restack_mod, "_reset", reset):
            code, res = self.restack()
        self.assertEqual(code, 1, res)
        self.assertEqual(self.errors(res), [("needs-person", self.ref["B"])])
        message = res["errors"][0]["message"]
        self.assertIn(str(self.worktree("B")), message)
        self.assertIn("put back", message)
        self.assertNotIn("couldn't", message)
        self.assertEqual(calls, [new, self.old["B"]])  # the sync, then the way back
        row = self.rows(res)["B"]
        self.assertEqual(row["status"], "needs-person")
        self.assertNotIn("synced", row)
        self.assertEqual((self.local_sha("B"), self.head("B"), self.remote_sha("B")),
                         (self.old["B"], self.old["B"], new))
        self.assertEqual(self.rgit(self.worktree("B"), "status", "--porcelain"), "")
        self.assertEqual(self.pushes(), [])
        self.assertEqual(self.retargets(), [])

    def test_gitlab_never_syncs(self):
        self.use_forge("gitlab")
        self.host_rewrites("B")
        new = self.remote_sha("B")
        code, res = self.restack()
        self.assertEqual(code, 1, res)
        self.assertEqual(self.errors(res), [("needs-person", self.ref["B"])])
        message = res["errors"][0]["message"]
        self.assertIn("diverged", message)
        for sha in (self.old["B"], new):
            self.assertIn(sha[:12], message)
        self.assertEqual({k: r["status"] for k, r in self.rows(res).items()}, {"B": "needs-person", "C": "skipped"})
        self.assertNotIn("synced", self.rows(res)["B"])
        self.assert_not_moved("B", self.old["B"], new)
        self.assertEqual((self.local_sha("C"), self.remote_sha("C")), (self.old["C"], self.old["C"]))


class RestackMergedDependentTest(RestackProject):
    """T-045: a dependent whose pull request merged in the same step as the parent's (B, with A) is moved to
    `done` by `restack A`, and what is stacked on it (C) is restacked onto the new base."""

    def stack_merged(self):
        """A and B merged in one step: one merge commit on the remote's main holds B's branch (and so A's)."""
        clone = self.other_clone()
        self.rgit(clone, "merge", "-q", "--no-ff", "-m", "Merge the stack", f"origin/{self.branch['B']}")
        self.rgit(clone, "push", "-q", "origin", "main")
        self.assertTrue(self.on_remote("B", "main"))

    def row(self, k, **fields):
        return {"task": self.ref[k], "branch": self.branch[k], "pr": self.pr(k), "onto": "main", "status": "done",
                "merged": False, "pushed": False, "retargeted": False, **fields}

    def statuses(self):
        return tuple(self.status(k) for k in "ABC")

    def test_parent_and_dependent_merged_in_one_step_are_both_done(self):
        self.only_b()
        self.stack_merged()
        for base in ("main", "A"):  # B's pull request merged into the base branch, or into its parent's branch
            with self.subTest(base=base):
                self.set_meta("B", status="in-pr")  # the second round starts where the first did
                self.view("B", "merged", base=self.branch.get(base, base))
                code, res = self.restack()
                self.assertEqual(code, 0, res)
                self.assertEqual(res["errors"], [])
                self.assertEqual((self.status("A"), self.status("B")), ("done", "done"))
                self.assertEqual(res["data"]["children"], [self.row("B")])
                # Nothing was fetched, merged, sent or retargeted for it.
                self.assertEqual(self.git_calls("fetch"), [])
                self.assertEqual(self.git_calls("merge", "--no-edit"), [])
                self.assertEqual(self.pushes(), [])
                self.assertEqual(self.retargets(), [])
                self.assertEqual(self.remote_sha("B"), self.old["B"])
        self.assert_no_sentinel()

    def test_a_task_stacked_on_the_merged_dependent_is_restacked_onto_the_new_base(self):
        self.stack_merged()
        self.view("B", "merged", base="main")
        retarget = ["pr", "edit", self.pr("C"), "--base", "main"]
        with self.subTest(base="B"):  # C's pull request still on the merged dependent's branch
            code, res = self.restack()
            self.assertEqual(code, 0, res)
            self.assertEqual(res["errors"], [])
            self.assertEqual(self.statuses(), ("done", "done", "in-pr"))
            self.assertEqual(res["data"]["children"], [
                self.row("B"), self.row("C", status="restacked", merged=True, pushed=True, retargeted=True)])
            # origin/main (not B's branch) was merged into C, C sent unforced, and its pull request moved to main.
            self.assertTrue(self.git_calls("merge", "--no-edit", "refs/remotes/origin/main"))
            self.assertEqual(self.git_calls("merge", "--no-edit", f"refs/remotes/origin/{self.branch['B']}"), [])
            spec = f"refs/heads/{self.branch['C']}:refs/heads/{self.branch['C']}"
            self.assertEqual(self.pushes(), [["-c", "push.pushOption=", "push", "--no-follow-tags",
                                              "--no-recurse-submodules", "-u", "origin", spec]])
            self.assertEqual(self.retargets(), [retarget])
            self.assertTrue(self.on_remote("main", "C"))
            self.assertTrue(self.on_remote(self.old["C"], "C"))
            self.assertEqual(self.remote_diff("main", "C"), ["c.txt"])
            self.assertEqual(self.remote_sha("B"), self.old["B"])
            self.assertEqual(self.git_calls("rebase"), [])
        sent = self.remote_sha("C")
        # The other two bases C's pull request may have, as a call finds them while B is still in review.
        for base, retargeted in (("main", False), ("A", True)):
            with self.subTest(base=base):
                self.set_meta("B", status="in-pr")
                self.view("C", "open", base=self.branch.get(base, base))
                n = len(self.retargets())
                code, res = self.restack()
                self.assertEqual(code, 0, res)
                self.assertEqual(self.statuses(), ("done", "done", "in-pr"))
                self.assertEqual(res["data"]["children"], [
                    self.row("B"), self.row("C", status="restacked" if retargeted else "up-to-date",
                                            retargeted=retargeted)])
                self.assertEqual(self.retargets()[n:], [retarget] if retargeted else [])
                self.assertEqual(len(self.pushes()), 1)
                self.assertEqual(self.remote_sha("C"), sent)

    def test_a_dependent_merged_anywhere_else_needs_a_person(self):
        cases = {"into another branch": {"base": "release"},
                 "for another branch": {"base": "main", "head": "someone/else"},
                 "from a fork": {"base": "main", "cross": True}}
        for how, view in cases.items():
            with self.subTest(merged=how):
                self.view("B", "merged", **view)
                code, res = self.restack()
                self.assertEqual(code, 1, res)
                self.assertEqual(self.errors(res), [("needs-person", self.ref["B"])])
                self.assertEqual({r["task"]: r["status"] for r in res["data"]["children"]},
                                 {self.ref["B"]: "needs-person", self.ref["C"]: "skipped"})
                self.assertEqual(self.statuses(), ("done", "in-pr", "in-pr"))
                self.assertEqual(self.git_calls("fetch"), [])
                self.assert_untouched()
                if how == "into another branch":
                    self.assertIn("'release'", res["errors"][0]["message"])

    def test_each_merged_dependent_gets_its_own_base_test(self):
        """C merged as well. A's branch is a base C's pull request may have while open, but C doesn't depend on
        A, so having merged into it is for a person; merged into B's branch (which C depends on) it is done."""
        self.view("B", "merged", base="main")
        self.view("C", "merged", base=self.branch["A"])
        code, res = self.restack()
        self.assertEqual(code, 1, res)
        self.assertEqual(self.errors(res), [("needs-person", self.ref["C"])])
        self.assertEqual([r["status"] for r in res["data"]["children"]], ["done", "needs-person"])
        self.assertEqual(self.statuses(), ("done", "done", "in-pr"))

        self.set_meta("B", status="in-pr")
        self.view("C", "merged", base=self.branch["B"])
        code, res = self.restack()
        self.assertEqual(code, 0, res)
        self.assertEqual(res["data"]["children"], [self.row("B"), self.row("C")])
        self.assertEqual(self.statuses(), ("done", "done", "done"))
        self.assertEqual(self.git_calls("fetch"), [])
        self.assertEqual(self.pushes(), [])
        self.assertEqual(self.retargets(), [])

    def test_a_failed_move_to_done_is_reported_and_a_rerun_finishes(self):
        self.stack_merged()
        self.view("B", "merged", base="main")
        real = restack_mod.lifecycle.advance

        def advance(repo, ref, to, *args, **kwargs):
            if ref == self.ref["B"]:
                raise YanfFail("the task file couldn't be written", code="invalid", ref=ref)
            return real(repo, ref, to, *args, **kwargs)

        with mock.patch.object(restack_mod.lifecycle, "advance", advance):
            code, res = self.restack()
        self.assertEqual(code, 1, res)
        self.assertEqual(self.errors(res), [("invalid", self.ref["B"])])
        rows = {r["task"]: r for r in res["data"]["children"]}
        self.assertEqual((rows[self.ref["B"]]["status"], rows[self.ref["B"]]["why"]),
                         ("failed", "the task file couldn't be written"))
        self.assertEqual(rows[self.ref["C"]]["status"], "skipped")
        self.assertEqual(self.statuses(), ("done", "in-pr", "in-pr"))
        self.assert_untouched()

        code, res = self.restack()
        self.assertEqual(code, 0, res)
        self.assertEqual(self.statuses(), ("done", "done", "in-pr"))
        self.assertEqual([(r["task"], r["status"]) for r in res["data"]["children"]],
                         [(self.ref["B"], "done"), (self.ref["C"], "restacked")])
        self.assertEqual(self.remote_diff("main", "C"), ["c.txt"])


class RestackMergeOptionsTest(RestackProject):
    """branch.<b>.mergeOptions in git config doesn't change restack's merges."""

    def restacks_cleanly(self, value):
        self.merge_options("B", value)
        self.merge_options("C", value)
        code, res = self.restack()
        self.assertEqual(code, 0, res)
        main = self.remote_sha("main")
        self.assertEqual(self.rgit(self.remote, "rev-list", "--parents", "-n", "1", self.branch["B"]).split()[1:],
                         [self.old["B"], main])
        self.assertEqual(self.remote_diff("main", "B"), ["b.txt"])
        self.assertEqual(self.remote_diff("B", "C"), ["c.txt"])
        self.assert_mid_merge_free("B")
        self.assert_mid_merge_free("C")
        self.assertEqual(self.local_sha("B"), self.remote_sha("B"))

    def test_merge_options_dont_change_the_merges(self):
        for value in ("--no-commit", "--squash", "-s ours", "--ff-only"):
            with self.subTest(value=value):
                if value != "--no-commit":
                    self.use_forge(self.host)  # a fresh copy: each value restacks from the start
                self.restacks_cleanly(value)

    def test_fast_forward_catch_up_ignores_merge_options(self):
        clone = self.other_clone()
        self.rgit(clone, "checkout", "-q", self.branch["B"])
        extra = self.commit_file(clone, "b2.txt", "more\n", "more B")
        self.rgit(clone, "push", "-q", "origin", self.branch["B"])
        self.merge_options("B", "--no-ff")
        code, res = self.restack()
        self.assertEqual(code, 0, res)
        self.assertTrue(self.on_remote(extra, "B"))
        self.assertEqual(self.rgit(self.remote, "rev-list", "--parents", "-n", "1", self.branch["B"]).split()[1:],
                         [extra, self.remote_sha("main")])

    def test_a_merge_that_comes_out_wrong_is_undone(self):
        with mock.patch.object(restack_mod, "_expected_tree", return_value=("0" * 40, True)):
            code, res = self.restack()
        self.assertEqual(code, 1, res)
        self.assertEqual(self.errors(res), [("needs-person", self.ref["B"])])
        self.assertIn("undone", res["errors"][0]["message"])
        self.assertEqual(self.pushes(), [])
        self.assertEqual(self.retargets(), [])
        self.assertEqual((self.local_sha("B"), self.remote_sha("B")), (self.old["B"], self.old["B"]))
        self.assert_mid_merge_free("B")


class RestackConflictTest(RestackProject):
    def setUp(self):
        super().setUp()
        clone = self.other_clone()
        self.commit_file(clone, "b.txt", "main's b\n", "main also writes b.txt")
        self.rgit(clone, "push", "-q", "origin", "main")

    def conflict(self):
        code, res = self.restack()
        self.assertEqual(code, 1, res)
        return res

    def test_conflict_aborts_and_pushes_nothing(self):
        res = self.conflict()
        self.assertEqual([(e["code"], e.get("ref")) for e in res["errors"]], [("restack-conflict", self.ref["B"])])
        self.assertIn("b.txt", res["errors"][0]["message"])
        rows = {r["task"]: r for r in res["data"]["children"]}
        self.assertEqual(rows[self.ref["B"]]["files"], ["b.txt"])
        self.assertEqual(rows[self.ref["C"]]["status"], "skipped")
        self.assertEqual(self.pushes(), [])
        self.assertEqual(self.retargets(), [])
        for k in "BC":
            self.assertEqual(self.remote_sha(k), self.old[k], k)
            self.assertEqual(self.local_sha(k), self.old[k], k)
        gitdir = Path(self.rgit(self.worktree("B"), "rev-parse", "--absolute-git-dir"))
        self.assertFalse((gitdir / "MERGE_HEAD").exists())
        self.assertEqual(self.rgit(self.worktree("B"), "status", "--porcelain"), "")
        self.assert_no_sentinel()

    def test_strategy_option_ours_still_stops_on_the_conflict(self):
        self.merge_options("B", "-X ours")
        res = self.conflict()
        self.assertEqual(self.errors(res), [("restack-conflict", self.ref["B"])])
        self.assertEqual(self.pushes(), [])
        self.assertEqual(self.local_sha("B"), self.old["B"])
        self.assert_mid_merge_free("B")

    def test_resolution_without_a_recorded_conflict_needs_a_person(self):
        self.assertFalse(self.local_merge("B", extra={"b.txt": "b\nmain's b\n"}))
        code, res = self.restack()
        self.assertEqual(code, 1, res)
        self.assertEqual(self.errors(res), [("needs-person", self.ref["B"])])
        self.assertIn("restack.json", res["errors"][0]["message"])
        self.assertEqual(self.pushes(), [])

    def test_conflict_note_and_inbox_item(self):
        self.conflict()
        self.assertEqual(self.status("A"), "done")
        self.assertEqual(self.status("B"), "in-pr")
        note = json.loads(self.restack_note("B").read_text())
        self.assertEqual(set(note), {"parent", "base", "files", "at"})
        self.assertEqual((note["parent"], note["base"], note["files"]), (self.ref["A"], "main", ["b.txt"]))
        self.assertFalse(self.restack_note("C").exists())
        items = self.ok("inbox")
        kinds = [(i["kind"], i["ref"]) for i in items]
        self.assertIn(("restack-conflict", self.ref["B"]), kinds)
        self.assertNotIn(("review-pr", self.ref["B"]), kinds)
        self.assertIn(("review-pr", self.ref["C"]), kinds)
        self.assertLess(kinds.index(("restack-conflict", self.ref["B"])), kinds.index(("review-pr", self.ref["C"])))
        item = items[kinds.index(("restack-conflict", self.ref["B"]))]
        self.assertIn("b.txt", item["why"])
        self.assertIn(f"yanf forge restack {self.ref['A']}", item["action"])
        self.assertIn(self.branch["B"], item["action"])

    def test_resolve_and_rerun_finishes_without_advancing_again(self):
        self.conflict()
        wt = self.worktree("B")
        self.rgit(wt, "fetch", "-q", "origin")
        subprocess.run([self.real_git, "merge", "--no-edit", "origin/main"], cwd=wt, capture_output=True)
        (wt / "b.txt").write_text("b\nmain's b\n")
        self.rgit(wt, "add", "b.txt")
        self.rgit(wt, "commit", "-q", "--no-edit")
        n_advances = len(self.advances("A"))
        code, res = self.restack()
        self.assertEqual(code, 0, res)
        self.assertIs(res["data"]["advanced"], False)
        self.assertEqual(len(self.advances("A")), n_advances)
        self.assertFalse(self.restack_note("B").exists())
        self.assertTrue(self.on_remote("main", "B"))
        self.assertTrue(self.on_remote("B", "C"))
        self.assertEqual(self.remote_diff("B", "C"), ["c.txt"])
        kinds = [(i["kind"], i["ref"]) for i in self.ok("inbox")]
        self.assertIn(("review-pr", self.ref["B"]), kinds)
        self.assertNotIn("restack-conflict", [k for k, _ in kinds])

    def test_resolution_of_only_the_conflicted_file_is_pushed(self):
        self.conflict()
        self.assertFalse(self.local_merge("B", extra={"b.txt": "b\nmain's b\n"}))
        local = self.local_sha("B")
        code, res = self.restack()
        self.assertEqual(code, 0, res)
        self.assertEqual(self.remote_sha("B"), local)
        self.assertFalse(self.restack_note("B").exists())

    def resolution_is_refused(self, extra, path):
        self.conflict()
        self.assertFalse(self.local_merge("B", extra={"b.txt": "b\nmain's b\n", **extra}))
        local = self.local_sha("B")
        code, res = self.restack()
        self.assertEqual(code, 1, res)
        self.assertEqual(self.errors(res), [("needs-person", self.ref["B"])])
        self.assertIn(path, res["errors"][0]["message"])
        self.assertEqual(self.pushes(), [])
        self.assertEqual((self.remote_sha("B"), self.local_sha("B")), (self.old["B"], local))
        self.assertEqual(self.remote_sha("C"), self.old["C"])

    def test_resolution_that_adds_an_unrelated_file_is_refused(self):
        self.resolution_is_refused({"sneaky.txt": "extra\n"}, "sneaky.txt")

    def test_resolution_that_edits_a_file_without_a_conflict_is_refused(self):
        self.resolution_is_refused({"base.txt": "changed\n"}, "base.txt")

    def advances(self, k):
        log = (self.tmp / ".yanf" / "log.jsonl").read_text().splitlines()
        return [e for e in map(json.loads, log) if e.get("event") == "advance" and e.get("ref") == self.ref[k]
                and e.get("to") == "done"]


class RestackPartialTest(RestackProject):
    def test_rerun_after_a_rejected_push_finishes_without_duplicates(self):
        self.reject_pushes_to("C")
        code, res = self.restack()
        self.assertEqual(code, 1, res)
        self.assertEqual([e.get("ref") for e in res["errors"]], [self.ref["C"]])
        self.assertEqual(self.pushed_branches(), [self.branch["B"], self.branch["C"]])
        self.assertEqual(len(self.retargets()), 1)
        self.assertEqual(self.remote_sha("C"), self.old["C"])
        b_after = self.remote_sha("B")

        (self.remote / "hooks" / "pre-receive").unlink()
        self.view("B", "open", base="main")  # the host now shows the retarget
        n_calls = len(self.hosts.calls("git"))
        code, res = self.restack()
        self.assertEqual(code, 0, res)
        second = self.hosts.calls("git")[n_calls:]
        self.assertEqual([a[-1] for a in second if "push" in a],
                         [f"refs/heads/{self.branch['C']}:refs/heads/{self.branch['C']}"])
        self.assertEqual([a for a in second if "merge" in a and "--no-edit" in a], [])
        self.assertEqual(len(self.retargets()), 1)
        self.assertEqual(self.remote_sha("B"), b_after)
        merges_c = self.rgit(self.remote, "rev-list", "--merges", f"{self.branch['B']}..{self.branch['C']}").split()
        self.assertEqual(len(merges_c), 1)
        self.assertTrue(self.on_remote("B", "C"))


class InboxRestackItemTest(ProjectTest):
    def setUp(self):
        super().setUp()
        self.approved_prd()
        self.ok("new", "epic", "login")
        self.A = self.ok("new", "task", "login", "A")["ref"]
        self.B = self.ok("new", "task", "login", "B", "--depends", self.A)["ref"]
        repo = Repo(Config.load(self.tmp))
        for ref in (self.A, self.B):
            t = repo.get(ref)
            t.meta["status"] = "in-pr"
            t.save()
        self.note = self.tmp / ".yanf" / "epics" / "login" / "updates" / self.B / "restack.json"

    def test_without_the_file_inbox_is_unchanged(self):
        self.assertEqual([(i["kind"], i["ref"]) for i in self.ok("inbox")],
                         [("review-pr", self.A), ("review-pr", self.B)])

    def test_note_replaces_review_pr_and_sorts_first(self):
        self.note.parent.mkdir(parents=True, exist_ok=True)
        self.note.write_text(json.dumps({"parent": self.A, "base": "main", "files": ["x.py", "y.py"],
                                         "at": "2026-12-01T00:00:00Z"}))
        items = self.ok("inbox")
        self.assertEqual([(i["kind"], i["ref"]) for i in items],
                         [("restack-conflict", self.B), ("review-pr", self.A)])
        self.assertIn("x.py", items[0]["why"])
        self.assertIn("y.py", items[0]["why"])
        self.assertEqual(items[0]["since"], "2026-12-01T00:00:00Z")
        self.assertEqual(items[0]["files"], ["x.py", "y.py"])

    def test_priority_sits_between_approve_plan_and_review_pr(self):
        p = inbox.PRIORITY
        self.assertLess(p["approve-plan"], p["restack-conflict"])
        self.assertLess(p["restack-conflict"], p["review-pr"])

    def test_unreadable_note_still_shows(self):
        self.note.parent.mkdir(parents=True, exist_ok=True)
        self.note.write_text("{not json")
        kinds = [(i["kind"], i["ref"]) for i in self.ok("inbox")]
        self.assertIn(("restack-conflict", self.B), kinds)
        self.assertNotIn(("review-pr", self.B), kinds)
