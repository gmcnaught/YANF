import json
import os
import re

import helpers
from helpers import (
    ProjectTest,
    approve_prd,
    fill_sections_in,
    init_project,
    module_template,
    run_yanf,
    template_project,
    template_steps,
)


# -- cached projects (helpers.module_template): built once, copied into each test ---


def feedback_true(path):
    """`[feedback] test = "true"`, as ProjectTest.set_feedback writes it."""
    cfg = template_project(path) / "yanf.toml"
    cfg.write_text(cfg.read_text().replace("[feedback]\nbudget_seconds = 120\n",
                                           '[feedback]\nbudget_seconds = 120\ntest = "true"\n', 1))


def epic_login(path):
    run_yanf(template_project(path), "new", "epic", "login")


def model(path):
    """Task Model (T-001), filled."""
    root = template_project(path)
    run_yanf(root, "new", "task", "login", "Model")
    fill_sections_in(root / ".yanf/epics/login/T-001.md",
                     {"Description": "Build it.", "Acceptance Criteria": "- [ ] It works"})


PLANNING_TEMPLATE = template_steps(init_project, approve_prd, epic_login)
BUILD_TEMPLATE = template_steps(init_project, feedback_true, approve_prd, epic_login, model)


class TemplateTest(ProjectTest):
    """Each test's project is a copy of the module template `build` makes."""

    init = False  # the template is an initialized project
    build = None

    def setUp(self):
        template = module_template(self.build)  # before super().setUp(): a failed build leaves no dirs
        super().setUp()
        self.use_template(template)


class PrdGateTest(ProjectTest):
    def test_empty_prd_cannot_go_to_review(self):
        self.ok("new", "prd", "login")
        res = self.fails("advance", "prd/login", "in-review", error="invalid")
        self.assertIn("Acceptance Criteria", res["errors"][0]["message"])

    def test_open_questions_and_placeholders_block_review(self):
        self.ok("new", "prd", "login")
        self.fill_sections(".yanf/prds/login.md", {**helpers.FILLED_PRD, "Open Questions": "Which provider?"})
        self.fails("advance", "prd/login", "in-review", error="invalid")
        self.fill_sections(".yanf/prds/login.md", {"Open Questions": "None"})
        self.fill_sections(".yanf/prds/login.md", {"Problem": "TBD"})
        self.fails("advance", "prd/login", "in-review")

    def test_approval_only_through_gate(self):
        self.ok("new", "prd", "login")
        self.fill_sections(".yanf/prds/login.md", helpers.FILLED_PRD)
        self.ok("advance", "prd/login", "in-review")
        self.fails("advance", "prd/login", "approved", error="gated")
        self.fails("new", "epic", "login", error="gated")
        g = self.ok("gate", "approve", "prd/login")
        self.assertEqual(g["approved_by"], "Test Person")
        self.ok("gate", "check", "prd/login")
        self.ok("new", "epic", "login")

    def test_draft_cannot_be_approved(self):
        self.ok("new", "prd", "login")
        self.fails("gate", "approve", "prd/login", error="not-in-review")

    def test_reopening_clears_approval(self):
        self.approved_prd()
        self.ok("advance", "prd/login", "draft", "--why", "scope changed")
        g = self.fails("gate", "check", "prd/login")
        self.assertFalse(g["data"]["approved"])

    def test_bad_name(self):
        self.fails("new", "prd", "Bad Name", code=2, error="bad-name")


class PlanningTest(TemplateTest):
    build = staticmethod(PLANNING_TEMPLATE)  # the approved PRD and the epic `login`

    def test_waves_and_conflicts(self):
        self.ok("new", "task", "login", "Model")
        self.ok("new", "task", "login", "API", "--depends", "T-001")
        self.ok("new", "task", "login", "UI", "--depends", "T-001", "--conflicts", "T-002")
        self.ok("new", "task", "login", "Docs")
        d = self.ok("deps", "login")
        self.assertEqual(d["waves"], [["T-001", "T-004"], ["T-002"], ["T-003"]])

    def test_cycle_detected(self):
        self.ok("new", "task", "login", "A")
        self.ok("new", "task", "login", "B", "--depends", "T-001")
        p = self.tmp / ".yanf/epics/login/T-001.md"
        p.write_text(p.read_text().replace("depends_on: []", "depends_on: [T-002]"))
        self.fails("deps", "login", error="dependency-cycle")
        res = self.fails("validate")
        self.assertIn("dependency-cycle", [i["code"] for i in res["data"]["issues"]])

    def test_unknown_dependency_rejected(self):
        self.fails("new", "task", "login", "A", "--depends", "T-009", error="dangling-ref")

    def test_risk_tier_from_matrix(self):
        d = self.ok("new", "task", "login", "Payments", "--impact", "high", "--likelihood", "low")
        self.assertEqual(d["risk"], "medium")
        d = self.ok("new", "task", "login", "Auth", "--impact", "high", "--likelihood", "medium")
        self.assertEqual(d["risk"], "high")

    def test_validate_flags_risk_mismatch(self):
        self.ok("new", "task", "login", "A", "--impact", "low", "--likelihood", "low")
        p = self.tmp / ".yanf/epics/login/T-001.md"
        p.write_text(p.read_text().replace("risk: low", "risk: high"))
        res = self.fails("validate", "T-001")
        self.assertIn("risk-mismatch", [i["code"] for i in res["data"]["issues"]])


class BuildToShipTest(TemplateTest):
    build = staticmethod(BUILD_TEMPLATE)  # test = "true"; task Model (T-001), filled

    def setUp(self):
        super().setUp()
        # Made here, not in the template, so this setup check stays in a fixture the ledger sees.
        self.ok("new", "task", "login", "API", "--depends", "T-001")
        self.fill_task("T-002", "login")

    def stages(self):
        return [(a["stage"], a["ref"]) for a in self.ok("next")]

    def test_full_path_and_stacking(self):
        self.assertEqual(self.stages(), [("build", "T-001")])
        self.fails("advance", "T-002", "in-progress", error="blocked-by-deps")
        self.ok("advance", "T-001", "in-progress")
        self.assertEqual(self.ok("show", "epic/login")["status"], "in-progress")
        # Done means checked: no hand-over to verify without a passing check.
        self.fails("advance", "T-001", "in-verify", error="not-checked")
        self.ok("check", "--task", "T-001")
        self.ok("advance", "T-001", "in-verify")
        self.assertEqual(self.stages(), [("verify", "T-001")])
        self.fails("advance", "T-001", "in-pr", error="not-verified")
        self.ok("review", "record", "T-001", "--verdict", "pass")
        self.assertEqual(self.stages(), [("ship", "T-001")])
        self.assertEqual(self.ok("next")[0]["base"], "main")
        self.ok("advance", "T-001", "in-pr")
        # The dependent task can now build, stacked on T-001's branch.
        acts = self.ok("next")
        self.assertEqual([(a["stage"], a["ref"], a["base"]) for a in acts], [("build", "T-002", "yanf/login/T-001")])
        self.ok("advance", "T-001", "done")
        self.assertEqual(self.ok("next")[0]["base"], "main")

    def test_failed_verify_goes_back_and_archives(self):
        os.environ["YANF_NOW"] = "2026-01-01T00:00:00Z"
        self.ok("advance", "T-001", "in-progress")
        self.ok("check", "--task", "T-001")
        self.ok("advance", "T-001", "in-verify")
        os.environ["YANF_NOW"] = "2026-01-01T01:00:00Z"
        d = self.ok("review", "record", "T-001", "--verdict", "FAIL", "--finding", "missing test")
        self.assertTrue(any("in-progress" in s for s in d["side_effects"]))
        self.assertEqual(self.ok("show", "T-001")["status"], "in-progress")
        # The old check predates the fixes, so it doesn't count.
        self.fails("advance", "T-001", "in-verify", error="not-checked")
        os.environ["YANF_NOW"] = "2026-01-01T02:00:00Z"
        self.ok("check", "--task", "T-001")
        self.ok("advance", "T-001", "in-verify")
        upd = self.tmp / ".yanf/epics/login/updates/T-001"
        self.assertTrue((upd / "verify-1.md").is_file())
        self.assertFalse((upd / "verify.md").exists())

    def test_epic_rolls_up_to_done(self):
        for t in ("T-001", "T-002"):
            self.ok("advance", t, "discarded" if t == "T-002" else "in-progress")
        self.ok("check", "--task", "T-001")
        self.ok("advance", "T-001", "in-verify")
        self.ok("review", "record", "T-001", "--verdict", "PASS")
        self.ok("advance", "T-001", "in-pr")
        d = self.ok("advance", "T-001", "done")
        self.assertIn("epic/login: in-progress → done", d["side_effects"])

    def test_failing_check_blocks_verify_unless_a_person_allows(self):
        self.set_feedback('lint = "false"')
        self.ok("advance", "T-001", "in-progress")
        self.fails("check", "--task", "T-001")
        self.fails("advance", "T-001", "in-verify", error="not-checked")
        self.ok("advance", "T-001", "in-verify", "--allow-unchecked")
        self.assertTrue(self.ok("log", "--limit", "1")[-1].get("unchecked"))

    def test_bad_transition_and_blocked_reason(self):
        self.fails("advance", "T-001", "done", error="bad-transition")
        self.fails("advance", "T-001", "blocked", error="needs-reason")
        self.ok("advance", "T-001", "blocked", "--why", "waiting on API keys")
        items = self.ok("inbox")
        self.assertEqual([(i["kind"], i["ref"]) for i in items], [("blocked", "T-001")])
        self.assertEqual(items[0]["why"], "waiting on API keys")

    def test_log_records_actor(self):
        self.ok("advance", "T-001", "in-progress")
        task_entry, rollup = self.ok("log", "--limit", "2")
        self.assertEqual((task_entry["actor"], task_entry["ref"], task_entry["to"]),
                         ("Test Person", "T-001", "in-progress"))
        self.assertEqual((rollup["ref"], rollup["why"]), ("epic/login", "rollup from T-001"))


class HighRiskTest(ProjectTest):
    def setUp(self):
        super().setUp()
        self.approved_prd()
        self.ok("new", "epic", "login")
        self.ok("new", "task", "login", "Auth", "--impact", "high", "--likelihood", "high")
        self.ok("new", "task", "login", "Docs", "--conflicts", "T-001")
        self.fill_task("T-001", "login")

    def test_plan_approval_required(self):
        self.assertEqual([a["ref"] for a in self.ok("next")], ["T-002"])
        self.assertEqual([i["kind"] for i in self.ok("inbox")], ["approve-plan"])
        self.fails("advance", "T-001", "in-progress", error="gated")
        self.fails("gate", "approve", "T-002", error="not-required")
        self.ok("gate", "approve", "T-001")
        # T-001 and T-002 conflict: only one is offered at a time.
        self.assertEqual([a["ref"] for a in self.ok("next")], ["T-001"])
        self.ok("advance", "T-001", "in-progress")


class IntakeAndStatusTest(ProjectTest):
    def test_intake_flow_and_status(self):
        d = self.ok("new", "intake", "Users want SSO", "--type", "idea", "--source", "support call")
        self.assertEqual(d["ref"], "I-001")
        self.assertEqual([(a["stage"], a["ref"]) for a in self.ok("next")], [("intake", "I-001")])
        self.ok("advance", "I-001", "triaged")
        self.ok("new", "prd", "sso", "--intake", "I-001")
        s = self.ok("status")
        self.assertEqual(s["counts"]["intake"], {"triaged": 1})
        self.assertEqual(s["counts"]["prd"], {"draft": 1})
        self.assertEqual([(a["stage"], a["ref"]) for a in self.ok("next")], [("define", "prd/sso")])

    def test_markdown_tracker_sync_is_noop(self):
        self.ok("tracker", "preflight")
        self.assertEqual(self.ok("tracker", "sync")["created"], [])

    def test_next_offers_no_sync_for_done_work(self):
        # prd/pm-digest R6: sync makes no issue for done work, so the offer would never clear.
        self.approved_prd("login")
        self.ok("new", "epic", "login")
        self.ok("new", "task", "login", "A")
        self.ok("new", "task", "login", "B")
        cfg = self.tmp / "yanf.toml"
        cfg.write_text(cfg.read_text().replace('tracker = "markdown"', 'tracker = "github"'))

        def set_status(name, status):
            p = self.tmp / ".yanf/epics/login" / name
            p.write_text(re.sub(r"^status: .*$", f"status: {status}", p.read_text(), count=1, flags=re.M))

        def synced():
            return [a["ref"] for a in self.ok("next") if a["stage"] == "sync"]

        self.assertEqual(synced(), ["epic/login", "T-001", "T-002"])
        set_status("T-001.md", "done")
        self.assertEqual(synced(), ["epic/login", "T-002"])
        set_status("T-002.md", "done")
        set_status("epic.md", "done")
        self.assertEqual(synced(), [])

    def test_unimplemented_tracker(self):
        cfg = self.tmp / "yanf.toml"
        cfg.write_text(cfg.read_text().replace('tracker = "markdown"', 'tracker = "jira-rest"'))
        self.fails("tracker", "sync", code=2, error="not-implemented")


class ContractTest(ProjectTest):
    init = False

    def test_no_config_is_environment_error(self):
        self.fails("status", code=2, error="no-config")

    def test_bin_entry_point(self):
        import subprocess, sys
        p = subprocess.run([sys.executable, str(helpers.BIN), "--version"], capture_output=True, text=True)
        self.assertEqual(p.returncode, 0)
        self.assertIn("yanf", p.stdout)
        p = subprocess.run([sys.executable, str(helpers.BIN), "status", "--json", "--root", str(self.tmp)],
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 2)
        self.assertEqual(set(json.loads(p.stdout)), {"ok", "data", "errors", "next"})


if __name__ == "__main__":
    import unittest

    unittest.main()
