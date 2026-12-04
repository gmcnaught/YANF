"""The end-to-end fixture (tests/e2e/make_fixture.sh), built and driven without a model.

The model run (`/yanf:run` from an idea to pull requests) isn't part of CI;
this checks that the fixture it runs on is sound: with `--tracker github`,
the tracker and `yanf forge` reach the fixture's `gh` double and its local
origin, and without `--tracker` it is the markdown fixture it always was.
"""

import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path

from helpers import REPO, ProjectTest

MAKE = REPO / "tests" / "e2e" / "make_fixture.sh"
SENTINEL = "ghp_TESTSENTINEL"
WEB = "https://github.invalid/example/textkit"

HAVE_TOOLS = all(shutil.which(t) for t in ("bash", "git"))


@unittest.skipUnless(HAVE_TOOLS, "the fixture needs bash and git")
class FixtureTest(ProjectTest):
    init = False  # make_fixture.sh runs `yanf init` itself

    def build(self, *extra):
        origin = Path(f"{self.tmp}.origin.git")
        self.addCleanup(shutil.rmtree, origin, True)
        r = subprocess.run(["bash", str(MAKE), str(self.tmp), *extra], capture_output=True, text=True,
                           timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), str(self.tmp.resolve()))
        saved = os.environ.get("PATH", "")
        os.environ["PATH"] = str(self.tmp / "bin") + os.pathsep + saved
        self.addCleanup(os.environ.__setitem__, "PATH", saved)
        return origin

    def gh_calls(self):
        p = self.tmp / ".gh-calls.log"
        return p.read_text().splitlines() if p.exists() else []

    def gh_state(self):
        return json.loads((self.tmp / ".gh-state.json").read_text())

    def run_git(self, *args, cwd=None):
        r = subprocess.run(["git", *args], cwd=cwd or self.tmp, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip()

    def epic(self, *titles):
        self.approved_prd("slugify")
        self.ok("new", "epic", "slugify")
        for i, title in enumerate(titles):
            deps = ["--depends", f"T-{i:03d}"] if i else []
            self.ok("new", "task", "slugify", title, *deps)
            self.fill_task(f"T-{i + 1:03d}", "slugify")

    def assert_no_sentinel(self):
        for p in [self.tmp / "yanf.toml", *(self.tmp / ".yanf").rglob("*")]:
            if p.is_file() and "worktrees" not in p.parts:
                self.assertNotIn(SENTINEL, p.read_text(errors="replace"), p)


class GitHubFixtureTest(FixtureTest):
    def setUp(self):
        super().setUp()
        self.origin = self.build("--tracker", "github")

    def test_ready_for_the_github_tracker_and_forge(self):
        self.assertIn('tracker = "github"', (self.tmp / "yanf.toml").read_text())
        self.assertEqual(self.run_git("remote", "get-url", "origin"), "github.invalid:example/textkit.git")
        self.assertEqual(self.run_git("ls-remote", "origin", "refs/heads/main").split()[0],
                         self.run_git("rev-parse", "main"))
        self.assertEqual(self.ok("validate")["issues"], [])
        pre = self.ok("tracker", "preflight")
        self.assertEqual((pre["tracker"], pre["repository"], pre["visibility"]),
                         ("github", "example/textkit", "private"))
        forge = self.ok("forge", "preflight")
        self.assertEqual((forge["forge"], forge["authenticated"], forge["stacking"]), ("github", True, "chained"))
        ignored = (self.tmp / ".gitignore").read_text().split()
        self.assertIn(".gh-calls.log", ignored)
        self.assertIn(".gh-state.json", ignored)
        self.assertEqual(self.run_git("status", "--porcelain"), "")

    def test_tracker_sync_records_refs_from_the_double(self):
        self.epic("Slug helper", "Slug edge cases")
        data = self.ok("tracker", "sync")
        made = {c["ref"]: c for c in data["created"]}
        self.assertEqual(sorted(made), ["T-001", "T-002", "epic/slugify"])
        issues = self.gh_state()["issues"]
        for ref, entry in made.items():
            self.assertEqual(self.ok("show", ref)["meta"]["tracker_ref"], entry["tracker_ref"])
            self.assertIn(f"yanf-ref:{ref}", issues[entry["tracker_ref"]]["labels"])
        self.assertEqual(made["T-001"].get("linked"), "sub-issue")
        epic_issue = issues[made["epic/slugify"]["tracker_ref"]]
        self.assertEqual(sorted(epic_issue["sub_issues"]),
                         sorted(int(made[t]["tracker_ref"]) for t in ("T-001", "T-002")))

        before = len(self.gh_calls())
        again = self.ok("tracker", "sync")
        self.assertEqual((again["created"], again["updated"], again["closed"]), ([], [], []))
        new = self.gh_calls()[before:]
        self.assertEqual(len(new), 1, new)
        self.assertTrue(new[0].startswith("issue list "), new)
        self.assert_no_sentinel()

    def test_forge_open_reaches_a_pull_request(self):
        self.epic("Slug helper")
        self.ok("start", "T-001")
        wt = self.tmp / ".yanf" / "worktrees" / "T-001"
        (wt / "textkit" / "slug.py").write_text('def slugify(text):\n    return "-".join(text.lower().split())\n')
        self.run_git("add", "textkit/slug.py", cwd=wt)
        self.run_git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                     "commit", "-q", "-m", "T-001: slugify", cwd=wt)
        self.ok("check", "--task", "T-001")
        self.ok("advance", "T-001", "in-verify")
        self.ok("review", "record", "T-001", "--verdict", "PASS", "--summary", "fine")

        data = self.ok("forge", "open", "T-001")
        self.assertTrue(data["created"])
        self.assertEqual(data["base"], "main")
        self.assertRegex(data["pr"], rf"^{WEB}/pull/\d+$")
        task = self.ok("show", "T-001")["meta"]
        self.assertEqual((task["pr"], task["status"]), (data["pr"], "in-pr"))

        branch = "yanf/slugify/T-001"
        creates = [c for c in self.gh_calls() if c.startswith("pr create ")]
        self.assertEqual(len(creates), 1, self.gh_calls())
        self.assertIn(f"--base main --head {branch}", creates[0])
        self.assertIn("--body-file", creates[0])  # yanf forge open's form; the body is the packet
        pr = self.gh_state()["prs"][data["pr"].rsplit("/", 1)[1]]
        self.assertIn("T-001", pr["body"])
        self.assertEqual(self.run_git("ls-remote", "origin", f"refs/heads/{branch}").split()[0],
                         self.run_git("rev-parse", branch))

        status = self.ok("forge", "status", "T-001")
        self.assertEqual((status["state"], status["ci"], status["base"]), ("open", "none", "main"))
        self.assert_no_sentinel()


class DefaultFixtureTest(FixtureTest):
    def test_without_a_tracker_it_is_the_markdown_fixture(self):
        origin = self.build()  # one argument, as existing users call it
        self.assertIn('tracker = "markdown"', (self.tmp / "yanf.toml").read_text())
        self.assertEqual(self.run_git("remote", "get-url", "origin"), str(origin.resolve()))
        self.assertEqual(self.ok("show", "I-001")["status"], "new")
        self.assertEqual(self.ok("validate")["issues"], [])
        self.assertEqual(self.ok("tracker", "sync")["created"], [])
        r = subprocess.run(["gh", "pr", "create", "--base", "main", "--head", "x", "--title", "t", "--body", "b"],
                           cwd=self.tmp, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertRegex(r.stdout.strip(), rf"^{WEB}/pull/\d+$")
        self.assertTrue(self.gh_calls()[-1].startswith("pr create "))
        self.assertEqual(self.run_git("status", "--porcelain"), "")

    def test_rejects_an_unknown_tracker(self):
        r = subprocess.run(["bash", str(MAKE), str(self.tmp), "--tracker", "jira"], capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("jira", r.stderr)
        self.assertFalse((self.tmp / "yanf.toml").exists())


if __name__ == "__main__":
    unittest.main()
