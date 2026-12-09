"""T-108 (PRD pm-schedule R5): `yanf tracker sync` from a fresh checkout creates no duplicates.

A scheduled run never commits, so the `tracker_ref` values its sync writes are gone with the
runner. The next run starts from the committed files, which name no issue, and finds each one
by its `yanf-ref:<ref>` label. This pins that: the project is committed, synced, put back to
its committed state, and synced again.

The commits are made with an identity given on the command line, so the test doesn't depend on
the machine's git configuration.
"""

import helpers  # noqa: F401  (every test module imports it: it installs the subprocess guard)
from fake_github import GitHubTest

REFS = ("epic/login", "T-001", "T-002", "T-003")
IDENTITY = ("-c", "user.name=Test", "-c", "user.email=test@example.com", "-c", "commit.gpgsign=false")


class FreshCheckoutTest(GitHubTest):
    def setUp(self):
        super().setUp()
        self.epic_with_tasks()
        self.git("add", "-A")
        self.git(*IDENTITY, "commit", "-q", "--no-verify", "-m", "the project before any sync")

    def restore(self):
        """Put every file back as committed and remove the rest, ignored files too: what a new
        checkout on a runner holds."""
        self.git("reset", "-q", "--hard", "HEAD")
        self.git("clean", "-q", "-fdx")
        self.assertEqual(self.refs(), dict.fromkeys(REFS))

    def refs(self):
        return {ref: self.meta(ref).get("tracker_ref") for ref in REFS}

    def test_a_second_sync_from_the_committed_files_creates_no_issue(self):
        first, calls = self.synced()
        self.assertEqual(len(self.created(calls)), 4)
        numbers = self.refs()
        self.assertEqual(numbers, {"epic/login": "1", "T-001": "2", "T-002": "3", "T-003": "4"})

        self.restore()
        second, calls = self.synced()
        self.assertEqual(self.created(calls), [])
        self.assertEqual(second["created"], [])
        self.assertEqual(self.refs(), numbers)  # found again by label, and recorded
        self.assertEqual(len(self.gh.issues()), 4)

    def test_every_later_run_from_the_committed_files_writes_nothing(self):
        self.synced()
        for run in (2, 3):
            with self.subTest(run=run):
                self.restore()
                _, calls = self.synced()
                self.assertEqual(self.writes(calls), [])
                self.assertEqual([c[:2] for c in calls], [["issue", "list"]])
