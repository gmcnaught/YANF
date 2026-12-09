"""[[extend]] in yanf.toml: Config.extensions, Config.builds and `yanf components` (T-077, PRD R1 and R5)."""

import contextlib
import io
import unittest
from unittest import mock

from helpers import REPO, ProjectTest, init_project, run_yanf, template_project, template_steps

from yanf import cli, components
from yanf.config import Config

EXAMPLE = '[[extend]]\nafter = "verify"\nrole  = "security"\nwhen  = "paths:src/auth/**"\n'
IMPLEMENTER = 'implementer     = "yanf-sdlc:implementer"\n'

# Configuration that isn't the [[extend]] array of tables, or has a value of the wrong type.
# (text, where it goes): "top" is before the first table, "end" after the last.
MALFORMED = {
    "a string": ('extend = "x"\n', "top"),
    "a plain table": ('[extend]\nafter = "verify"\nrole = "security"\n', "end"),
    "a list of numbers": ("extend = [1]\n", "top"),
    "role is a number": ('[[extend]]\nafter = "verify"\nrole = 3\n', "end"),
    "role is a list": ('[[extend]]\nafter = "verify"\nrole = ["a"]\n', "end"),
    "after is a table": ('[[extend]]\nafter = {}\nrole = "security"\n', "end"),
}


def entry(after='"verify"', role='"security"', when=None, extra=""):
    lines = ["[[extend]]"]
    if after is not None:
        lines.append(f"after = {after}")
    if role is not None:
        lines.append(f"role = {role}")
    if when is not None:
        lines.append(f"when = {when}")
    return "\n".join(lines) + "\n" + extra


def security_role(path):
    """`yanf role new security`: a slot bound to local:security, with its agent file."""
    run_yanf(template_project(path), "role", "new", "security")


BUILD = template_steps(init_project, security_role)


class ExtendTest(ProjectTest):
    init = False

    def setUp(self):
        super().setUp()
        self.use_template(BUILD)
        self.toml = self.tmp / "yanf.toml"

    def add(self, text, where="end"):
        s = self.toml.read_text()
        self.toml.write_text(text + s if where == "top" else s + "\n" + text)

    def replace(self, old, new):
        s = self.toml.read_text()
        self.assertIn(old, s)
        self.toml.write_text(s.replace(old, new, 1))

    def bind_twin(self):
        """A slot `twin` bound to the same agent as the builder slot `implementer`."""
        self.replace(IMPLEMENTER, IMPLEMENTER + 'twin = "yanf-sdlc:implementer"\n')

    def extensions(self):
        return Config.load(self.tmp).extensions

    def row(self, data, name):
        rows = [r for r in data["stages"] if r["stage"] == name]
        self.assertEqual(len(rows), 1, data["stages"])
        return rows[0]

    def errors_for(self, name):
        """`yanf components` exits 1; the error issues whose stage is `name`."""
        res = self.fails("components")
        found = [i for i in res["data"]["issues"] if i["severity"] == "error" and i["stage"] == name]
        self.assertTrue(found, res["data"]["issues"])
        return found


class ExtensionsTest(ExtendTest):
    def test_the_example(self):
        self.add(EXAMPLE)
        self.assertEqual(self.extensions(), [
            {"n": 1, "after": "verify", "role": "security", "when": ["src/auth/**"], "problem": None}])

    def test_no_extend_is_no_entries(self):
        self.assertEqual(self.extensions(), [])

    def test_when_left_out_is_always(self):
        self.add(entry())
        self.assertEqual(self.extensions()[0]["when"], [])
        self.assertIsNone(self.extensions()[0]["problem"])

    def test_when_as_a_list_of_two(self):
        self.add(entry(when='["paths:src/auth/**", "paths:docs/*.md"]'))
        self.assertEqual(self.extensions()[0]["when"], ["src/auth/**", "docs/*.md"])
        self.assertIsNone(self.extensions()[0]["problem"])

    def test_entries_are_numbered_from_one_in_file_order(self):
        self.add(entry(when='"paths:a/**"') + entry(role='"nobody"') + entry(when='"paths:c/**"'))
        got = self.extensions()
        self.assertEqual([e["n"] for e in got], [1, 2, 3])
        self.assertEqual([e["when"] for e in got], [["a/**"], [], ["c/**"]])
        self.assertEqual([e["problem"] is None for e in got], [True, False, True])

    def test_twenty_entries_are_fine_and_twenty_one_are_all_invalid(self):
        self.add(entry() * 20)
        got = self.extensions()
        self.assertEqual(len(got), 20)
        self.assertEqual([e["problem"] for e in got], [None] * 20)
        self.add(entry())
        got = self.extensions()
        self.assertEqual(len(got), 21)
        for e in got:
            self.assertIn("20", e["problem"])

    def test_an_unknown_stage_has_no_after(self):
        base = self.toml.read_text()
        for after in ('"verfy"', '"build"', "3", "{}"):  # misspelled; no steps; not a name
            with self.subTest(after=after):
                self.toml.write_text(base)
                self.add(entry(after=after))
                e = self.extensions()[0]
                self.assertIsNone(e["after"])
                self.assertTrue(e["problem"])

    def test_a_usable_stage_with_another_problem_keeps_its_after(self):
        self.add(entry(role='"nobody"') + entry(when="3") + entry(extra="x = 1\n"))
        for e in self.extensions():
            self.assertEqual(e["after"], "verify")
            self.assertTrue(e["problem"])

    def test_after_is_checked_against_the_base_tables(self):
        self.add(entry())
        config = Config.load(self.tmp)
        with mock.patch.object(Config, "stages", new_callable=mock.PropertyMock, return_value=["build"]), \
                mock.patch.object(Config, "stage", return_value={}):
            self.assertEqual(config.extensions[0]["after"], "verify")
            self.assertIsNone(config.extensions[0]["problem"])

    def test_malformed_extend_never_raises(self):
        base = self.toml.read_text()
        for name, (text, where) in MALFORMED.items():
            with self.subTest(name):
                self.toml.write_text(base)
                self.add(text, where)
                got = self.extensions()
                self.assertTrue(got)
                for e in got:
                    self.assertEqual(set(e), {"n", "after", "role", "when", "problem"})
                    self.assertTrue(e["problem"])
                    self.assertIsInstance(e["when"], list)

    def test_load_does_not_look_at_extend(self):
        base = self.toml.read_text()
        for name, (text, where) in MALFORMED.items():
            with self.subTest(name):
                self.toml.write_text(base)
                self.add(text, where)
                with mock.patch.object(Config, "extensions", new_callable=mock.PropertyMock,
                                       side_effect=AssertionError("load read extend")):
                    config = Config.load(self.tmp)
                self.assertIn("extend", config.raw)
                self.assertEqual(config.builder_slots, ["implementer"])


class BuildsTest(ExtendTest):
    def test_builder_slots_and_slots_sharing_their_agent(self):
        self.bind_twin()
        config = Config.load(self.tmp)
        self.assertTrue(config.builds("implementer"))
        self.assertTrue(config.builds("twin"))
        for slot in ("security", "reviewer", "qa", "nobody", "", None, 3, ["implementer"], {}):
            with self.subTest(slot=slot):
                self.assertFalse(config.builds(slot))

    def test_extra_builders_count(self):
        self.replace('role     = "implementer"\nconsumes = ["task:open"]',
                     'role     = "implementer"\nroles    = ["security"]\nconsumes = ["task:open"]')
        self.assertTrue(Config.load(self.tmp).builds("security"))


class ComponentsTest(ExtendTest):
    def test_the_example_is_a_row_and_its_slot_is_used(self):
        self.assertIn("security", self.ok("components")["unused_roles"])
        self.add(EXAMPLE)
        data = self.ok("components")
        row = self.row(data, "extend 1")
        self.assertEqual(len(row["components"]), 1)
        c = row["components"][0]
        self.assertEqual((c["role"], c["agent"], c["status"]), ("security", "local:security", "ok"))
        self.assertNotIn("security", data["unused_roles"])
        self.assertEqual(data["issues"], [])

    def test_each_invalid_entry_is_an_error_naming_it(self):
        self.bind_twin()
        cases = {
            "an unknown key": entry(extra='before = "verify"\n'),
            "no role": entry(role=None),
            "no after": entry(after=None),
            "an unbound slot": entry(role='"nobody"'),
            "an unknown stage": entry(after='"verfy"'),
            "a stage without steps": entry(after='"build"'),
            "when names no paths": entry(when='"prd.contested"'),
            "when has an empty glob": entry(when='"paths:"'),
            "when is an empty list": entry(when="[]"),
            "when is a number": entry(when="3"),
            "a builder slot": entry(role='"implementer"'),
            "a slot sharing a builder's agent": entry(role='"twin"'),
        }
        base = self.toml.read_text()
        for name, text in cases.items():
            with self.subTest(name):
                self.toml.write_text(base)
                self.add(entry() + text)  # a valid entry first, so the bad one is `extend 2`
                issues = self.errors_for("extend 2")
                self.assertEqual(len(issues), 1)
                self.assertEqual(issues[0]["message"], self.extensions()[1]["problem"])
                self.assertEqual(self.row(self.y("components")[1]["data"], "extend 2")["components"][0]["status"],
                                 "error")
                self.assertEqual(self.row(self.y("components")[1]["data"], "extend 1")["components"][0]["status"],
                                 "ok")

    def test_twenty_one_entries_are_twenty_one_errors(self):
        self.add(entry() * 21)
        res = self.fails("components")
        named = [i["stage"] for i in res["data"]["issues"] if i["severity"] == "error"]
        self.assertEqual(named, [f"extend {n}" for n in range(1, 22)])

    def test_malformed_extend_is_an_error_with_no_traceback(self):
        base = self.toml.read_text()
        for name, (text, where) in MALFORMED.items():
            with self.subTest(name):
                self.toml.write_text(base)
                self.add(text, where)
                self.errors_for("extend 1")
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = cli.main(["components", "--root", str(self.tmp)])  # the text rendering too
                self.assertEqual(code, 1)
                self.assertIn("extend 1", out.getvalue())
                self.assertNotIn("Traceback", out.getvalue() + err.getvalue())

    def test_an_invalid_entry_still_counts_its_slot_as_used(self):
        self.add(entry(when="3"))
        self.assertNotIn("security", self.fails("components")["data"]["unused_roles"])

    def test_a_missing_agent_file_is_reported_as_for_any_role(self):
        self.add(EXAMPLE)
        (self.tmp / ".claude/agents/security.md").unlink()
        issues = self.errors_for("extend 1")
        self.assertIn("security.md not found", issues[0]["message"])

    def test_a_stage_that_is_not_run_per_task_is_a_warning(self):
        self.replace('[stage.define]\n', '[stage.define]\nsteps    = [{ role = "product-manager" }]\n')
        self.add(entry(after='"define"'))
        data = self.ok("components")
        self.assertEqual(self.extensions()[0]["problem"], None)
        warnings = [i for i in data["issues"] if i["stage"] == "extend 1"]
        self.assertEqual([i["severity"] for i in warnings], ["warning"])
        self.assertIn("define", warnings[0]["message"])
        self.assertEqual(self.row(data, "extend 1")["components"][0]["status"], "ok")


class ImpactRuleReviewerTest(ExtendTest):
    def rule(self, reviewer):
        self.add(f'[[risk.impact_rule]]\npaths = ["src/**"]\nmin = "high"\nreviewer = {reviewer}\n')

    def test_a_reviewer_that_does_not_build_is_fine(self):
        self.rule('"security"')
        data = self.ok("components")
        c = self.row(data, "risk rule 1")["components"][0]
        self.assertEqual((c["role"], c["agent"], c["status"]), ("security", "local:security", "ok"))

    def test_a_builder_slot_is_an_error(self):
        self.rule('"implementer"')
        res = self.fails("components")
        self.assertTrue([i for i in res["data"]["issues"]
                         if i["severity"] == "error" and "impact rule 1" in i["message"]], res["data"]["issues"])
        self.assertEqual(self.row(res["data"], "risk rule 1")["components"][0]["status"], "error")

    def test_a_slot_sharing_a_builders_agent_is_an_error(self):
        self.bind_twin()
        self.rule('"twin"')
        res = self.fails("components")
        self.assertTrue([i for i in res["data"]["issues"]
                         if i["severity"] == "error" and "impact rule 1" in i["message"]], res["data"]["issues"])

    def test_a_reviewer_that_is_not_a_name_is_an_error(self):
        self.rule('["a"]')
        res = self.fails("components")
        self.assertTrue([i for i in res["data"]["issues"]
                         if i["severity"] == "error" and "impact rule 1" in i["message"]], res["data"]["issues"])

    def test_a_rule_that_is_not_a_table_is_an_error(self):
        self.add('[risk]\nimpact_rule = [1, { paths = ["src/**"], min = "high", reviewer = "security" }]\n')
        res = self.fails("components")
        self.assertTrue([i for i in res["data"]["issues"]
                         if i["severity"] == "error" and "impact rule 1" in i["message"]], res["data"]["issues"])
        self.assertEqual(self.row(res["data"], "risk rule 2")["components"][0]["status"], "ok")

    def test_rules_that_are_not_an_array_are_an_error(self):
        self.add('[risk.impact_rule]\npaths = ["src/**"]\nmin = "high"\nreviewer = "security"\n')
        res = self.fails("components")
        self.assertTrue([i for i in res["data"]["issues"]
                         if i["severity"] == "error" and "impact_rule" in i["message"]], res["data"]["issues"])


class UnchangedTest(ProjectTest):
    """With no [[extend]], the report has the keys and rows it had before."""

    KEYS = {"tracker", "forge", "stages", "roles", "unused_roles", "issues"}

    def test_a_project_made_by_init(self):
        data = self.ok("components")
        config = Config.load(self.tmp)
        self.assertEqual(set(data), self.KEYS)
        self.assertEqual([r["stage"] for r in data["stages"]], config.stages)
        self.assertEqual(data["issues"], [])
        self.assertEqual(data["unused_roles"], [])
        verify = [r for r in data["stages"] if r["stage"] == "verify"][0]
        self.assertEqual(verify["components"][1:], [
            {"step": 2, "role": "qa", "agent": "yanf-sdlc:principal-reviewer", "status": "unverified",
             "detail": verify["components"][1]["detail"]},
            {"step": 3, "role": "reviewer", "agent": "yanf-sdlc:principal-reviewer", "status": "unverified",
             "detail": verify["components"][2]["detail"]}])

    def test_this_repository(self):
        config = Config.load(REPO)
        self.assertNotIn("extend", config.raw)
        self.assertEqual(config.extensions, [])
        data = components.report(config)
        self.assertEqual(set(data), self.KEYS)
        rules = config.raw.get("risk", {}).get("impact_rule", [])
        with_reviewer = [f"risk rule {i}" for i, r in enumerate(rules, 1) if r.get("reviewer")]
        self.assertEqual([r["stage"] for r in data["stages"]], config.stages + with_reviewer)
        self.assertEqual([i for i in data["issues"] if i["severity"] == "error"], [])
        for row in data["stages"][len(config.stages):]:
            self.assertEqual(set(row["components"][0]), {"role", "agent", "status", "detail"})


if __name__ == "__main__":
    unittest.main()
