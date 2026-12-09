"""Gates under a profile (prd/profiles R4): each refusal has the same code with and without one.

Profile `p` leaves out `define` and `verify`, the stages whose work the gates below protect.
"""

import subprocess
from pathlib import Path

from helpers import ProjectTest

PROFILES = '''
[profile.p]
stages = ["intake", "plan", "sync", "build", "ship"]

[profile.q]
stages = ["plan"]

[[risk.impact_rule]]
paths = ["src/auth/**"]
min   = "high"
why   = "security"
'''

SELECTIONS = ((), ("--profile", "p"))


class GateTest(ProjectTest):
    def setUp(self):
        super().setUp()
        p = self.tmp / "yanf.toml"
        p.write_text(p.read_text() + PROFILES)
        self.set_feedback('test = "true"')

    def refused(self, *argv, error):
        """The command fails with `error` under no profile and under `p`, and changes nothing."""
        log = self.tmp / ".yanf/log.jsonl"
        before = log.read_bytes()
        for selection in SELECTIONS:
            with self.subTest(selection=selection):
                self.fails(*argv, *selection, error=error)
        self.assertEqual(log.read_bytes(), before)

    def prd_in_review(self):
        self.ok("new", "prd", "login")
        self.fill_sections(".yanf/prds/login.md", {
            "Summary": "Add password login.", "Problem": "Users can't sign in.", "Users": "Registered users.",
            "Requirements": "Email and password.", "Acceptance Criteria": "- [ ] A session is created",
            "Failure Behavior": "An expired session redirects.", "Verification Plan": "Unit tests.",
            "Out of Scope": "Single sign-on.", "Open Questions": "None"})
        self.ok("advance", "prd/login", "in-review")

    def task(self, *argv):
        self.approved_prd()
        self.ok("new", "epic", "login")
        self.ok("new", "task", "login", "Model", "--scope", "src/ui/**", *argv)
        self.fill_task("T-001", "login")


class PrdGateTest(GateTest):
    def test_a_prd_is_approved_only_through_the_gate(self):
        self.prd_in_review()
        self.refused("advance", "prd/login", "approved", error="gated")

    def test_no_epic_for_an_unapproved_prd(self):
        self.prd_in_review()
        self.refused("new", "epic", "login", error="gated")

    def test_no_plan_action_for_an_unapproved_prd(self):
        self.prd_in_review()
        self.assertEqual(self.ok("next", "--profile", "q"), [])
        self.ok("gate", "approve", "prd/login", "--profile", "q")
        acts = self.ok("next", "--profile", "q")
        self.assertEqual([(a["stage"], a["ref"]) for a in acts], [("plan", "prd/login")])


class TaskGateTest(GateTest):
    def test_an_unapproved_high_risk_task_does_not_start(self):
        self.task("--impact", "high", "--likelihood", "high")
        self.refused("advance", "T-001", "in-progress", error="gated")
        self.assertEqual(self.ok("next", "--profile", "p"), [])

    def test_in_verify_needs_check_evidence(self):
        self.task("--impact", "low", "--likelihood", "low")
        self.ok("advance", "T-001", "in-progress", "--profile", "p")
        self.refused("advance", "T-001", "in-verify", error="not-checked")

    def test_in_pr_needs_a_pass_report(self):
        self.task("--impact", "low", "--likelihood", "low")
        self.ok("advance", "T-001", "in-progress", "--profile", "p")
        self.ok("check", "--task", "T-001", "--profile", "p")
        self.ok("advance", "T-001", "in-verify", "--profile", "p")
        self.refused("advance", "T-001", "in-pr", error="not-verified")
        # `verify` is not in p's stages: nothing is offered, and the task still can't ship.
        self.assertEqual(self.ok("next", "--profile", "p"), [])


class DiffFloorGateTest(GateTest):
    def g(self, *args, cwd=None):
        return subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.com", *args],
                              cwd=cwd or self.tmp, check=True, capture_output=True, text=True).stdout

    def test_in_pr_below_an_impact_floor(self):
        self.task("--impact", "low", "--likelihood", "low")
        for args in (("init", "-q", "-b", "main"), ("add", "-A"), ("commit", "-q", "-m", "start")):
            self.g(*args)
        wt = Path(self.ok("start", "T-001", "--profile", "p")["worktree"])
        (wt / "src/auth").mkdir(parents=True)
        (wt / "src/auth/session.py").write_text("x = 1\n")
        self.g("add", "-A", cwd=wt)
        self.g("commit", "-q", "-m", "T-001: outside its scope", cwd=wt)
        self.ok("check", "--task", "T-001", "--profile", "p")
        self.ok("advance", "T-001", "in-verify", "--profile", "p")
        self.ok("review", "record", "T-001", "--verdict", "PASS", "--profile", "p")
        self.refused("advance", "T-001", "in-pr", error="risk-raised")
