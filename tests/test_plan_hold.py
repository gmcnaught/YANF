"""T-113: one rule for which tasks need a person's approval of their plan, held at build and at ship.

`risk.plan_approval` says why a task needs one ("high-risk", "maintenance" or None) and
`risk.awaits_approval` whether it still lacks it. Every place that asks uses them: `yanf next`,
`start`, `advance … in-progress` and `… in-pr`, `forge open`, `gate`, `packet`, `inbox`, and the
hints of `new task` and `risk set`. A contract for variants-contracts T-142 once merged.
"""

import json
import subprocess
from pathlib import Path

from helpers import ProjectTest
from test_forge_open import OpenProject
from yanf import hooks, log, risk
from yanf.artifacts import Repo
from yanf.config import Config
from yanf.errors import YanfError

MAINTENANCE = "\n[maintenance]\n"
IMPL = "yanf-sdlc:implementer"

# Each malformed table of the acceptance criteria: (text before the file, text after it).
# A top-level key has to come before the first table header.
MALFORMED = {
    "risk.tier.high.maintenance = true": ("", MAINTENANCE + "[risk.tier.high]\nmaintenance = true\n"),
    'risk.tier = "x"': ("", MAINTENANCE + '[risk]\ntier = "x"\n'),
    'risk.tier.low = "x"': ("", MAINTENANCE + '[risk.tier]\nlow = "x"\n'),
    'risk.tier.low.maintenance = "yes"': ("", MAINTENANCE + '[risk.tier.low]\nmaintenance = "yes"\n'),
    'maintenance = "x"': ('maintenance = "x"\n', ""),
    "maintenance.epic = 3": ("", "\n[maintenance]\nepic = 3\n"),
    'maintenance.epic = "Bad Name"': ("", '\n[maintenance]\nepic = "Bad Name"\n'),
}


class HoldProject(ProjectTest):
    config = ""  # appended to yanf.toml

    def setUp(self):
        super().setUp()
        self.set_feedback('test = "true"')
        self.configure(after=self.config)

    def configure(self, before="", after=""):
        p = self.tmp / "yanf.toml"
        p.write_text(before + p.read_text() + after)

    def epic(self, name):
        self.approved_prd(name)
        self.ok("new", "epic", name)
        return name

    def bug(self):
        """A triaged bug, as `yanf new task --intake` needs for a task in the maintenance epic (T-115)."""
        ref = self.ok("new", "intake", "A bug", "--type", "bug")["ref"]
        self.ok("advance", ref, "triaged")
        return ref

    def is_maintenance(self, epic):
        try:
            maintenance = Config.load(self.tmp).maintenance
        except YanfError:  # a malformed table: the command under test reports it
            return False
        return maintenance is not None and maintenance["epic"] == epic

    def task(self, epic, *argv):
        """A filled task. In the maintenance epic (T-115) the command needs `--intake`, `--scope`,
        `--impact` and `--likelihood`: the ones a test leaves out are given here and then cleared
        by hand, so the task is unrated or unscoped as the test means it to be."""
        cleared = {}
        if self.is_maintenance(epic):
            argv = [*argv, "--intake", self.bug()]
            for flag, field, value, empty in (("--scope", "scope", "tests/**", []), ("--impact", "impact", "low", None),
                                              ("--likelihood", "likelihood", "low", None)):
                if flag not in argv:
                    argv += [flag, value]
                    cleared[field] = empty
            if "impact" in cleared or "likelihood" in cleared:
                cleared["risk"] = None
        ref = self.ok("new", "task", epic, "Fix it", *argv)["ref"]
        self.fill_task(ref, epic)
        if cleared:
            self.edit(ref, **cleared)
        return ref

    def rated(self, epic, impact, likelihood, *argv):
        return self.task(epic, "--impact", impact, "--likelihood", likelihood, *argv)

    def repo(self):
        return Repo(Config.load(self.tmp))

    def edit(self, ref, **meta):
        """Write frontmatter fields by hand, as an edit of the file would."""
        art = self.repo().get(ref)
        art.meta.update(meta)
        art.save()

    def verified(self, ref):
        """Build `ref` and record a PASS for it: in-verify, with a passing report."""
        self.ok("advance", ref, "in-progress")
        self.ok("check", "--task", ref)
        self.ok("advance", ref, "in-verify")
        self.ok("review", "record", ref, "--verdict", "PASS")

    def stages(self, ref, *selection):
        return [a["stage"] for a in self.ok("next", *selection) if a["ref"] == ref]

    def kinds(self, ref, *selection):
        return [i["kind"] for i in self.ok("inbox", *selection) if i["ref"] == ref]

    def item(self, ref, kind):
        return next(i for i in self.ok("inbox") if i["ref"] == ref and i["kind"] == kind)

    def message(self, *argv, error="gated"):
        return self.fails(*argv, error=error)["errors"][0]["message"]

    def assert_held_before_build(self, ref, *selection):
        self.assertEqual(self.stages(ref, *selection), [])
        self.fails("start", ref, *selection, error="gated")
        self.fails("advance", ref, "in-progress", *selection, error="gated")
        self.assertEqual(self.kinds(ref, *selection), ["approve-plan"])
        self.assertEqual(self.ok("packet", ref, *selection)["kind"], "plan-approval")
        self.assertEqual(self.repo().get(ref).status, "open")

    def assert_offered(self, ref, *selection):
        self.assertEqual(self.stages(ref, *selection), ["build"])
        self.assertEqual(self.kinds(ref, *selection), [])

    def assert_held_before_ship(self, ref, *selection):
        """In verify with a PASS: no ship action, and nothing opens the pull request."""
        self.assertEqual(self.stages(ref, *selection), [])
        self.fails("advance", ref, "in-pr", *selection, error="gated")
        self.assertEqual(self.kinds(ref, *selection), ["approve-plan"])
        self.assertEqual(self.ok("packet", ref, *selection)["kind"], "plan-approval")
        self.assertEqual(self.repo().get(ref).status, "in-verify")


# ---------------------------------------------------------------------------
# the rule and what it reads


class ConfigTest(HoldProject):
    def test_no_table_is_none(self):
        self.assertIsNone(Config.load(self.tmp).maintenance)

    def test_the_default_epic(self):
        self.configure(after=MAINTENANCE)
        self.assertEqual(Config.load(self.tmp).maintenance, {"epic": "maintenance"})

    def test_other_keys_are_ignored(self):
        self.configure(after='\n[maintenance]\nmax_open = 3\nprd = "x"\n')
        self.assertEqual(Config.load(self.tmp).maintenance, {"epic": "maintenance"})

    def test_a_named_epic(self):
        self.configure(after='\n[maintenance]\nepic = "small-fixes"\n')
        self.assertEqual(Config.load(self.tmp).maintenance, {"epic": "small-fixes"})

    def test_a_profile_reads_the_base_table(self):
        self.configure(after='\n[maintenance]\nepic = "small-fixes"\n\n[profile.p]\nstages = ["build"]\n')
        self.assertEqual(Config.load(self.tmp, profile="p").maintenance, {"epic": "small-fixes"})

    def test_bad_values_name_the_key(self):
        for name, key in (('maintenance = "x"', "maintenance"), ("maintenance.epic = 3", "maintenance.epic"),
                          ('maintenance.epic = "Bad Name"', "maintenance.epic")):
            with self.subTest(name):
                cfg = Config(self.tmp, {"maintenance": "x"} if key == "maintenance" else
                             {"maintenance": {"epic": 3 if "3" in name else "Bad Name"}})
                with self.assertRaises(YanfError) as cm:
                    cfg.maintenance
                self.assertEqual(cm.exception.code, "bad-config")
                self.assertIn(key, str(cm.exception))

    def test_default_tiers(self):
        self.assertEqual(risk.maintenance_tiers(Config(self.tmp, {})), {"low"})
        self.assertEqual(risk.maintenance_tiers(Config(self.tmp, {"risk": {"tier": {}}})), {"low"})

    def test_tiers_from_the_tables(self):
        raw = {"risk": {"tier": {"low": {"maintenance": False}, "medium": {"maintenance": True}, "high": {}}}}
        self.assertEqual(risk.maintenance_tiers(Config(self.tmp, raw)), {"medium"})
        raw = {"risk": {"tier": {"high": {"maintenance": False}, "medium": {"other": 1}}}}
        self.assertEqual(risk.maintenance_tiers(Config(self.tmp, raw)), {"low"})

    def test_bad_tiers_name_the_key(self):
        for tier, key in (("x", "risk.tier"), ({"low": "x"}, "risk.tier.low"),
                          ({"low": {"maintenance": "yes"}}, "risk.tier.low.maintenance"),
                          ({"medium": {"maintenance": 1}}, "risk.tier.medium.maintenance"),
                          ({"high": {"maintenance": True}}, "risk.tier.high.maintenance")):
            with self.subTest(key=key):
                with self.assertRaises(YanfError) as cm:
                    risk.maintenance_tiers(Config(self.tmp, {"risk": {"tier": tier}}))
                self.assertEqual(cm.exception.code, "bad-config")
                self.assertIn(key, str(cm.exception))


class LastApprovalTest(HoldProject):
    def write(self, *lines):
        (self.tmp / ".yanf/log.jsonl").write_text("".join(line + "\n" for line in lines), encoding="utf-8")

    def last(self, ref):
        return log.last_approval(Config.load(self.tmp), ref)

    def test_none_without_a_log_or_an_event(self):
        self.assertIsNone(self.last("T-001"))
        (self.tmp / ".yanf/log.jsonl").unlink()
        self.assertIsNone(self.last("T-001"))

    def test_the_last_event_for_the_ref(self):
        self.write(json.dumps({"event": "gate-approve", "ref": "T-001", "by": "A"}),
                   json.dumps({"event": "gate-approve", "ref": "T-002", "by": "B"}),
                   json.dumps({"event": "gate-approve", "ref": "T-001", "by": "C"}),
                   json.dumps({"event": "advance", "ref": "T-001", "by": "D"}))
        self.assertEqual(self.last("T-001")["by"], "C")
        self.assertEqual(self.last("T-002")["by"], "B")
        self.assertIsNone(self.last("T-003"))

    def test_bad_lines_are_skipped(self):
        self.write("not json", '["gate-approve", "T-001"]', '"gate-approve T-001"', "",
                   '{"event": "gate-approve", "ref": "T-001", "by": "A"',  # cut short
                   json.dumps({"event": "gate-approve", "ref": "T-001", "by": "A"}), "{{{ gate-approve T-001")
        self.assertEqual(self.last("T-001")["by"], "A")
        self.write("not json", '{"event": "gate-approve", "ref": "T-001"')
        self.assertIsNone(self.last("T-001"))


class RuleTest(HoldProject):
    config = MAINTENANCE

    def setUp(self):
        super().setUp()
        self.epic("maintenance")
        self.epic("login")

    def rule(self, ref):
        repo = self.repo()
        task = repo.get(ref)
        return risk.plan_approval(repo.config, task), risk.awaits_approval(repo.config, task)

    def test_reasons(self):
        self.assertEqual(self.rule(self.rated("maintenance", "low", "low")), (None, False))
        self.assertEqual(self.rule(self.rated("maintenance", "medium", "medium")), ("maintenance", True))
        self.assertEqual(self.rule(self.task("maintenance")), ("maintenance", True))
        self.assertEqual(self.rule(self.rated("maintenance", "high", "high")), ("high-risk", True))
        self.assertEqual(self.rule(self.rated("login", "medium", "medium")), (None, False))
        self.assertEqual(self.rule(self.task("login")), (None, False))
        self.assertEqual(self.rule(self.rated("login", "high", "high")), ("high-risk", True))

    def test_approved_by_the_command(self):
        for ref in (self.rated("maintenance", "medium", "medium"), self.rated("login", "high", "high")):
            self.ok("gate", "approve", ref)
            self.assertFalse(self.rule(ref)[1], ref)

    def test_the_log_is_read_only_for_a_task_that_needs_approval_and_has_the_field(self):
        low, held = self.rated("login", "low", "low"), self.rated("login", "high", "high")
        self.edit(low, plan_approved_by="Someone")
        (self.tmp / ".yanf/log.jsonl").write_bytes(b"\xff\xfe not text\n")
        self.assertEqual(self.rule(low), (None, False))
        self.assertEqual(self.rule(held), ("high-risk", True))


# ---------------------------------------------------------------------------
# maintenance


class MaintenanceProject(HoldProject):
    config = MAINTENANCE

    def setUp(self):
        super().setUp()
        self.epic("maintenance")


class MaintenanceHoldTest(MaintenanceProject):
    def test_a_medium_task_is_held_until_approved(self):
        ref = self.rated("maintenance", "medium", "medium")
        self.assert_held_before_build(ref)
        self.ok("gate", "approve", ref)
        self.assert_offered(ref)
        self.ok("advance", ref, "in-progress")

    def test_an_unrated_task_is_held_until_approved(self):
        ref = self.task("maintenance")
        self.assert_held_before_build(ref)
        self.ok("gate", "approve", ref)
        self.assert_offered(ref)
        self.ok("advance", ref, "in-progress")

    def test_a_low_task_is_offered(self):
        ref = self.rated("maintenance", "low", "low")
        self.assert_offered(ref)
        self.fails("gate", "approve", ref, error="not-required")
        self.ok("advance", ref, "in-progress")

    def test_a_stored_low_risk_without_a_rating_is_held(self):
        ref = self.rated("maintenance", "low", "low")
        self.edit(ref, impact=None, likelihood=None, risk="low")
        self.assert_held_before_build(ref)
        self.edit(ref, impact="low", likelihood="bogus")
        self.assert_held_before_build(ref)

    def test_held_at_ship_when_raised_to_medium_or_unrated_in_verify(self):
        medium, unrated = self.rated("maintenance", "low", "low"), self.rated("maintenance", "low", "low")
        self.verified(medium)
        self.verified(unrated)
        self.ok("risk", "set", medium, "impact=medium", "likelihood=medium", "--why", "it grew")
        self.edit(unrated, impact=None, likelihood=None)
        for ref in (medium, unrated):
            with self.subTest(ref=ref):
                self.assert_held_before_ship(ref)
                self.ok("gate", "approve", ref)
                self.assertEqual(self.stages(ref), ["ship"])
                self.assertEqual(self.kinds(ref), [])
                self.assertEqual(self.ok("packet", ref)["kind"], "pull-request")
                self.ok("advance", ref, "in-pr")

    def test_the_same_rating_in_another_epic_is_not_held(self):
        self.epic("login")
        for ref in (self.rated("login", "medium", "medium"), self.task("login")):
            self.assert_offered(ref)
            self.fails("gate", "approve", ref, error="not-required")
            self.ok("advance", ref, "in-progress")

    def test_the_wording_names_maintenance_and_the_approval(self):
        ref = self.rated("maintenance", "medium", "medium")
        refusal = self.message("advance", ref, "in-progress")
        self.assertIn("maintenance", refusal)
        self.assertIn(f"yanf gate approve {ref}", refusal)
        self.assertNotIn("high", refusal)
        item = self.item(ref, "approve-plan")
        self.assertIn("maintenance", item["why"])
        self.assertIn(f"yanf gate approve {ref}", item["action"])
        packet = self.ok("packet", ref)["markdown"]
        self.assertIn("maintenance", packet)
        self.assertNotIn("High-risk work", packet)

    def test_hints_follow_the_rule(self):
        res = self.y("new", "task", "maintenance", "Fix", "--impact", "medium", "--likelihood", "medium",
                     "--scope", "tests/**", "--intake", self.bug())[1]
        ref = res["data"]["ref"]
        self.assertTrue([n for n in res["next"] if f"yanf gate approve {ref}" in n and "maintenance" in n], res)
        low = self.rated("maintenance", "low", "low")
        res = self.y("new", "task", "maintenance", "Fix", "--impact", "low", "--likelihood", "low",
                     "--scope", "tests/**", "--intake", self.bug())[1]
        self.assertFalse([n for n in res["next"] if "gate approve" in n], res)
        res = self.y("risk", "set", low, "impact=medium", "likelihood=medium", "--why", "it grew")[1]
        self.assertTrue([n for n in res["next"] if f"yanf gate approve {low}" in n and "maintenance" in n], res)

    def test_gate_check_follows_the_rule(self):
        ref = self.rated("maintenance", "medium", "medium")
        res = self.fails("gate", "check", ref)
        self.assertEqual((res["data"]["required"], res["data"]["approved"]), (True, False))
        self.ok("gate", "approve", ref)
        self.assertTrue(self.ok("gate", "check", ref)["approved"])
        low = self.rated("maintenance", "low", "low")
        self.assertEqual(self.ok("gate", "check", low)["required"], False)


class MaintenanceTiersTest(MaintenanceProject):
    def test_medium_made_eligible(self):
        self.configure(after="\n[risk.tier.medium]\nmaintenance = true\n")
        medium, unrated = self.rated("maintenance", "medium", "medium"), self.task("maintenance")
        self.assert_offered(medium)
        self.assert_held_before_build(unrated)
        self.ok("advance", medium, "in-progress")

    def test_low_made_ineligible(self):
        self.configure(after="\n[risk.tier.low]\nmaintenance = false\n")
        self.assert_held_before_build(self.rated("maintenance", "low", "low"))

    def test_an_impact_rule_floor_counts(self):
        self.configure(after='\n[[risk.impact_rule]]\npaths = ["src/**"]\nmin = "medium"\nwhy = "product code"\n')
        # `--impact low` is given because the maintenance epic needs a rating (T-115); the rule raises it.
        low = self.task("maintenance", "--scope", "src/**", "--impact", "low", "--likelihood", "low")
        medium = self.task("maintenance", "--scope", "src/**", "--impact", "low", "--likelihood", "medium",
                           "--conflicts", low)
        self.assertEqual(self.repo().get(low).meta["risk"], "low")
        self.assertEqual(self.repo().get(medium).meta["risk"], "medium")
        self.assert_offered(low)
        self.assert_held_before_build(medium)


class MaintenanceProfileTest(MaintenanceProject):
    """A profile can't change the rule: the same answers under `--profile p`."""

    P = ("--profile", "p")

    def setUp(self):
        super().setUp()
        self.configure(after='\n[profile.p]\nstages = ["intake", "plan", "build", "ship"]\n')

    def test_the_same_answers_under_a_profile(self):
        medium, unrated = self.rated("maintenance", "medium", "medium"), self.task("maintenance")
        low = self.rated("maintenance", "low", "low", "--conflicts", f"{medium},{unrated}")
        self.assert_held_before_build(medium, *self.P)
        self.assert_held_before_build(unrated, *self.P)
        self.assert_offered(low, *self.P)
        self.ok("gate", "approve", medium, *self.P)
        self.ok("advance", medium, "in-progress", *self.P)

    def test_held_at_ship_under_a_profile(self):
        ref = self.rated("maintenance", "low", "low")
        self.verified(ref)
        self.ok("risk", "set", ref, "impact=medium", "likelihood=medium", "--why", "it grew", *self.P)
        self.assert_held_before_ship(ref, *self.P)

    def test_no_plan_action_under_a_profile(self):
        self.assertEqual(self.ok("next", *self.P), [])


class MalformedTableTest(HoldProject):
    def test_bad_config_from_next_inbox_and_validate_without_a_task(self):
        for name, (before, after) in MALFORMED.items():
            with self.subTest(name):
                original = (self.tmp / "yanf.toml").read_text()
                self.configure(before, after)
                for command in ("next", "inbox", "validate"):
                    res = self.fails(command, code=2, error="bad-config")
                    key = name.split(" = ")[0]
                    self.assertIn(key, res["errors"][0]["message"], command)
                (self.tmp / "yanf.toml").write_text(original)

    def test_new_task_and_risk_set_write_nothing_under_a_bad_table(self):
        self.epic("login")
        ref = self.rated("login", "low", "low")
        self.configure(after=MAINTENANCE + "[risk.tier.high]\nmaintenance = true\n")
        before = {p: p.read_bytes() for p in (self.tmp / ".yanf").rglob("*") if p.is_file()}
        self.fails("new", "task", "login", "Another", code=2, error="bad-config")
        self.fails("risk", "set", ref, "impact=medium", "--why", "it grew", code=2, error="bad-config")
        self.fails("advance", ref, "in-progress", code=2, error="bad-config")
        self.assertEqual({p: p.read_bytes() for p in (self.tmp / ".yanf").rglob("*") if p.is_file()}, before)

    def test_without_the_table_the_tiers_are_not_read(self):
        self.configure(after="\n[risk.tier.high]\nmaintenance = true\n")
        self.epic("maintenance")
        medium, low = self.rated("maintenance", "medium", "medium"), self.rated("maintenance", "low", "low")
        unrated, high = self.task("maintenance"), self.rated("maintenance", "high", "high")
        for command in ("next", "inbox", "validate"):
            self.ok(command)
        for ref in (medium, low, unrated):
            self.assertEqual(self.kinds(ref), [])
            self.fails("gate", "approve", ref, error="not-required")
            self.ok("advance", ref, "in-progress")
        self.assert_held_before_build(high)

    def test_hooks_still_deny_and_log_no_error(self):
        self.epic("login")
        ref = self.rated("login", "high", "high")
        path = self.tmp / ".yanf/epics/login" / f"{ref}.md"
        for name, (before, after) in MALFORMED.items():
            with self.subTest(name):
                original = (self.tmp / "yanf.toml").read_text()
                self.configure(before, after)
                Config.load(self.tmp)  # doesn't raise
                self.assertEqual(self.pre("Bash", IMPL, command=f"yanf gate approve {ref}"), "deny")
                self.assertEqual(self.pre("Edit", IMPL, file_path=str(path), old_string="x",
                                          new_string="plan_approved_by: 'Someone'"), "deny")
                self.assertFalse((self.tmp / ".yanf/cache/hook-errors.log").exists())
                (self.tmp / "yanf.toml").write_text(original)

    def pre(self, tool, agent, **tool_input):
        payload = {"hook_event_name": "PreToolUse", "cwd": str(self.tmp), "tool_name": tool,
                   "tool_input": tool_input, "agent_type": agent}
        out, code = hooks.handle("pre-tool-use", payload)
        self.assertEqual(code, 0)
        return out["hookSpecificOutput"]["permissionDecision"] if out else "allow"


class NoPlanActionTest(HoldProject):
    def plans(self):
        return [a["ref"] for a in self.ok("next") if a["stage"] == "plan"]

    def test_no_plan_action_for_the_maintenance_epic_or_its_prd(self):
        self.epic("maintenance")
        self.epic("login")
        self.assertEqual(self.plans(), ["epic/login", "epic/maintenance"])  # as today
        self.configure(after=MAINTENANCE)
        self.assertEqual(self.plans(), ["epic/login"])

    def test_the_named_epic(self):
        self.configure(after='\n[maintenance]\nepic = "small-fixes"\n')
        self.approved_prd("upkeep")
        self.ok("new", "epic", "small-fixes", "--prd", "upkeep")
        self.epic("maintenance")
        self.assertEqual(self.plans(), ["epic/maintenance"])


class DiffFloorTest(MaintenanceProject):
    config = MAINTENANCE + '\n[[risk.impact_rule]]\npaths = ["src/auth/**"]\nmin = "high"\nwhy = "security"\n'

    def g(self, *args, cwd=None):
        return subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.com", *args],
                              cwd=cwd or self.tmp, check=True, capture_output=True, text=True).stdout

    def test_a_diff_on_a_high_floor_path_is_raised_then_gated_until_approved(self):
        ref = self.rated("maintenance", "low", "low", "--scope", "src/ui/**")
        for args in (("init", "-q", "-b", "main"), ("add", "-A"), ("commit", "-q", "-m", "start")):
            self.g(*args)
        wt = Path(self.ok("start", ref)["worktree"])
        (wt / "src/auth").mkdir(parents=True)
        (wt / "src/auth/session.py").write_text("x = 1\n")
        self.g("add", "-A", cwd=wt)
        self.g("commit", "-q", "-m", "outside its scope", cwd=wt)
        self.ok("check", "--task", ref)
        self.ok("advance", ref, "in-verify")
        self.ok("review", "record", ref, "--verdict", "PASS")
        self.fails("advance", ref, "in-pr", error="risk-raised")
        self.ok("risk", "set", ref, "impact=high", "--why", "touches auth")
        self.assert_held_before_ship(ref)
        self.ok("gate", "approve", ref)
        self.ok("advance", ref, "in-pr")


# ---------------------------------------------------------------------------
# every task, with or without a [maintenance] table


class HighRiskProject(HoldProject):
    def setUp(self):
        super().setUp()
        self.epic("login")


class ShipHoldTest(HighRiskProject):
    def test_a_verified_task_raised_to_high_is_held_until_approved(self):
        ref = self.rated("login", "low", "low")
        self.verified(ref)
        self.assertEqual(self.stages(ref), ["ship"])
        res = self.y("risk", "set", ref, "impact=high", "likelihood=high", "--why", "it grew")[1]
        self.assertTrue([n for n in res["next"] if f"yanf gate approve {ref}" in n], res)
        self.assert_held_before_ship(ref)
        item = self.item(ref, "approve-plan")
        self.assertIn("pull request", item["why"])
        self.assertIn("pull request", self.message("advance", ref, "in-pr"))
        self.assertIn("pull request", self.ok("packet", ref)["markdown"])
        self.ok("gate", "approve", ref)
        self.assertEqual(self.stages(ref), ["ship"])
        self.assertEqual(self.kinds(ref), [])
        self.assertEqual(self.ok("packet", ref)["kind"], "pull-request")
        self.ok("advance", ref, "in-pr")

    def test_approve_plan_in_verify_before_the_verdict(self):
        ref = self.rated("login", "low", "low")
        self.ok("advance", ref, "in-progress")
        self.ok("check", "--task", ref)
        self.ok("advance", ref, "in-verify")
        self.ok("risk", "set", ref, "impact=high", "likelihood=high", "--why", "it grew")
        self.assertEqual(self.kinds(ref), ["approve-plan"])
        self.assertEqual(self.stages(ref), ["verify"])
        self.assertEqual(self.ok("packet", ref)["kind"], "plan-approval")

    def test_a_fail_verdict_on_an_unapproved_task_sends_it_back(self):
        ref = self.rated("login", "low", "low")
        self.ok("advance", ref, "in-progress")
        self.ok("check", "--task", ref)
        self.ok("advance", ref, "in-verify")
        self.ok("risk", "set", ref, "impact=high", "likelihood=high", "--why", "it grew")
        self.ok("review", "record", ref, "--verdict", "FAIL", "--finding", "broken")
        self.assertEqual(self.repo().get(ref).status, "in-progress")
        self.assertEqual(self.repo().verify_for(ref).meta["result"], "FAIL")

    def test_in_pr_back_to_in_progress_is_not_gated(self):
        ref = self.rated("login", "low", "low")
        self.verified(ref)
        self.ok("advance", ref, "in-pr")
        self.edit(ref, impact="high", likelihood="high", risk="high")
        self.assertEqual(self.kinds(ref), ["review-pr"])
        self.ok("advance", ref, "in-progress")


class BlockedTest(HighRiskProject):
    def test_an_unapproved_task_is_gated_from_blocked(self):
        ref = self.rated("login", "high", "high")
        self.ok("advance", ref, "blocked", "--why", "waiting on a decision")
        refusal = self.message("advance", ref, "in-progress")
        self.assertIn(f"yanf advance {ref} open", refusal)
        self.assertIn(f"yanf gate approve {ref}", refusal)
        self.assertEqual(self.stages(ref), [])
        item = self.item(ref, "blocked")
        self.assertEqual(item["why"], "waiting on a decision")
        self.assertIn(f"yanf advance {ref} open", item["action"])
        self.assertIn(f"yanf gate approve {ref}", item["action"])
        self.assertEqual(self.kinds(ref), ["blocked"])
        self.assertIn(f"yanf advance {ref} open", self.message("gate", "approve", ref, error="too-late"))
        self.ok("advance", ref, "open")
        self.ok("gate", "approve", ref)
        self.ok("advance", ref, "in-progress")

    def test_a_blocked_task_that_awaits_nothing_has_todays_item(self):
        low, approved = self.rated("login", "low", "low"), self.rated("login", "high", "high")
        self.ok("gate", "approve", approved)
        for ref in (low, approved):
            self.ok("advance", ref, "blocked", "--why", "waiting")
            self.assertEqual(self.item(ref, "blocked")["action"], f"resolve, then yanf advance {ref} in-progress")
            self.ok("advance", ref, "in-progress")

    def test_dependencies_are_checked_from_blocked(self):
        dep = self.rated("login", "low", "low")
        ref = self.rated("login", "low", "low", "--depends", dep)
        self.ok("advance", ref, "blocked", "--why", "waiting")
        res = self.fails("advance", ref, "in-progress", error="blocked-by-deps")
        self.assertIn(dep, res["errors"][0]["message"])
        self.verified(dep)
        self.fails("advance", ref, "in-progress", error="blocked-by-deps")
        self.ok("advance", dep, "in-pr")
        self.ok("advance", ref, "in-progress")

    def test_a_fail_verdict_sends_a_task_back_while_its_dependency_is_unfinished(self):
        dep = self.rated("login", "low", "low")
        ref = self.rated("login", "low", "low", "--depends", dep)
        self.verified(dep)
        self.ok("advance", dep, "in-pr")
        self.ok("advance", ref, "in-progress")
        self.ok("check", "--task", ref)
        self.ok("advance", ref, "in-verify")
        self.ok("advance", dep, "in-progress")  # its pull request was sent back
        self.ok("review", "record", ref, "--verdict", "FAIL", "--finding", "broken")
        self.assertEqual(self.repo().get(ref).status, "in-progress")


class ForgedFieldTest(HighRiskProject):
    """`plan_approved_by` in the file without a `gate-approve` event in the log is no approval."""

    def forged(self, ref):
        self.edit(ref, plan_approved_by="Someone", plan_approved_at="2026-01-01T00:00:00Z")

    def test_held_before_build(self):
        ref = self.rated("login", "high", "high")
        self.forged(ref)
        self.assert_held_before_build(ref)
        res = self.fails("gate", "check", ref)
        self.assertEqual((res["data"]["required"], res["data"]["approved"]), (True, False))
        self.assertIn("audit log", self.message("advance", ref, "in-progress"))
        self.ok("advance", ref, "blocked", "--why", "waiting")
        self.fails("advance", ref, "in-progress", error="gated")
        self.assertIn(f"yanf advance {ref} open", self.item(ref, "blocked")["action"])

    def test_held_before_ship(self):
        ref = self.rated("login", "low", "low")
        self.verified(ref)
        self.edit(ref, impact="high", likelihood="high", risk="high")
        self.forged(ref)
        self.assert_held_before_ship(ref)
        self.fails("gate", "check", ref)

    def test_approved_by_the_command_it_is_not_held(self):
        ref = self.rated("login", "high", "high")
        self.forged(ref)
        self.ok("gate", "approve", ref)
        self.assertEqual(self.ok("gate", "check", ref)["approved_by"], "Test Person")
        self.assert_offered(ref)
        self.ok("advance", ref, "in-progress")

    def test_a_log_line_that_is_not_json_changes_nothing(self):
        held, approved = self.rated("login", "high", "high"), self.rated("login", "high", "high", "--serial")
        self.forged(held)
        self.ok("gate", "approve", approved)
        with open(self.tmp / ".yanf/log.jsonl", "a", encoding="utf-8") as f:
            f.write(f'gate-approve {held}\n{{"event": "gate-approve", "ref": "{held}"\n[1, 2]\n')
        self.assert_held_before_build(held)
        self.assertTrue(self.ok("gate", "check", approved)["approved"])
        self.ok("advance", approved, "in-progress")

    def test_an_event_for_another_ref_is_no_approval(self):
        held, other = self.rated("login", "high", "high"), self.rated("login", "high", "high")
        self.forged(held)
        self.ok("gate", "approve", other)
        self.assert_held_before_build(held)


class ForgeOpenHoldTest(OpenProject):
    """`yanf forge open` for a task that awaits approval: `gated`, with no host call."""

    def test_raised_to_high_is_gated_until_approved(self):
        t = self.task(self.B)
        t.meta.update(impact="high", likelihood="high")
        t.save()
        self.assert_refused_locally("gated")
        self.ok("gate", "approve", self.B)
        self.gh_created()
        self.ok("forge", "open", self.B)
        self.assertEqual(self.task(self.B).status, "in-pr")

    def test_the_field_without_a_log_event_is_gated(self):
        t = self.task(self.B)
        t.meta.update(impact="high", likelihood="high", plan_approved_by="Someone")
        t.save()
        self.assert_refused_locally("gated")

    def test_a_maintenance_task_raised_to_medium_is_gated(self):
        with open(self.tmp / "yanf.toml", "a", encoding="utf-8") as f:
            f.write('\n[maintenance]\nepic = "login"\n')
        t = self.task(self.B)
        t.meta.update(impact="medium", likelihood="medium")
        t.save()
        self.assert_refused_locally("gated")
