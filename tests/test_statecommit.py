"""`yanf commit`: lifecycle state only, with a message from the log."""

import subprocess

from helpers import ProjectTest


class StateCommitTest(ProjectTest):
    def setUp(self):
        super().setUp()
        self.g("init", "-q", "-b", "main")
        (self.tmp / "app.py").write_text("print('hi')\n")
        self.g("add", "-A")
        self.g("commit", "-q", "-m", "start")

    def g(self, *args):
        return subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.com", *args],
                              cwd=self.tmp, check=True, capture_output=True, text=True).stdout

    def test_commits_only_lifecycle_state(self):
        self.ok("new", "intake", "An idea")
        self.ok("advance", "I-001", "triaged")
        (self.tmp / "app.py").write_text("print('changed')\n")  # code change: must stay out
        self.g("add", "app.py")                                 # even when staged
        d = self.ok("commit", "--dry-run")
        self.assertFalse(d["committed"])
        self.assertIn(".yanf/intake/I-001.md", d["files"])
        self.assertEqual(d["subject"], "yanf: I-001 created; I-001 new → triaged")

        import os
        os.environ["GIT_AUTHOR_NAME"] = os.environ["GIT_COMMITTER_NAME"] = "T"
        os.environ["GIT_AUTHOR_EMAIL"] = os.environ["GIT_COMMITTER_EMAIL"] = "t@example.com"
        try:
            d = self.ok("commit", "--trailer", "Reviewed-By: Someone")
        finally:
            for k in ("GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_EMAIL"):
                os.environ.pop(k, None)
        self.assertTrue(d["committed"])
        shown = self.g("show", "--stat", "--format=%s%n%b", "HEAD")
        self.assertIn("yanf: I-001 created", shown)
        self.assertNotIn("app.py", shown)
        self.assertIn("Reviewed-By: Someone", shown)
        self.assertIn("M  app.py", self.g("status", "--porcelain"))  # still staged, not committed
        self.assertEqual(self.ok("commit")["files"], [])

    def test_if_auto_respects_ask(self):
        self.ok("new", "intake", "An idea")
        d = self.ok("commit", "--if-auto")
        self.assertEqual((d["mode"], d["committed"]), ("ask", False))
        self.assertTrue(d["files"])
