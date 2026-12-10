"""T-002: the task contract's optional `pr` field.

`pr` holds a pull request URL. It is optional, typed as a URL, and nothing
else about the task contract changes.
"""

import unittest
from unittest import mock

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
from yanf import frontmatter, schemas, validate
from yanf.artifacts import Repo
from yanf.config import Config
from yanf.validate import validate_artifact

PR = "https://github.com/acme/app/pull/7?w=1#discussion_r1"


def model_task(path):
    """PrFieldTest's project: test = "true", and task Model (T-001) under the epic `login`, filled."""
    root = template_project(path)
    cfg = root / "yanf.toml"
    cfg.write_text(cfg.read_text().replace("[feedback]\nbudget_seconds = 120\n",
                                           '[feedback]\nbudget_seconds = 120\ntest = "true"\n', 1))
    approve_prd(path)
    run_yanf(root, "new", "epic", "login")
    run_yanf(root, "new", "task", "login", "Model")
    fill_sections_in(root / ".yanf/epics/login/T-001.md",
                     {"Description": "Build it.", "Acceptance Criteria": "- [ ] It works"})


MODEL_TEMPLATE = template_steps(init_project, model_task)  # built once per module, copied per test


class SchemaTest(unittest.TestCase):
    def test_pr_declared_as_optional_url(self):
        task = schemas.SCHEMAS["task"]
        self.assertEqual(task["fields"], {"pr": "url", "intake": "intake"})
        self.assertNotIn("pr", task["required"])
        self.assertIn("`pr`", schemas.__doc__)
        for undeclared in ("tracker_ref", "branch", "plan_approved_by"):
            self.assertNotIn(undeclared, task["fields"])
        for other in ("intake", "prd", "epic"):
            self.assertNotIn("fields", schemas.SCHEMAS[other])
        # T-019: the verify report's optional `commit` is the one other declared field.
        self.assertEqual(schemas.SCHEMAS["verify"]["fields"], {"commit": "sha"})

    def test_every_declared_field_type_has_a_checker(self):
        for name, schema in schemas.SCHEMAS.items():
            for field, kind in schema.get("fields", {}).items():
                with self.subTest(schema=name, field=field):
                    self.assertIn(kind, validate._FIELD_TYPES)
                    self.assertIn(kind, validate._FIELD_DESC)

    def test_url_needs_a_host_and_no_whitespace_or_control_chars(self):
        for good in ("http://a.test", "https://a.test:8443/pull/1", "https://user@a.test/x", PR):
            with self.subTest(good=good):
                self.assertTrue(validate._is_url(good))
        for bad in ("https://:80", "https://@", "https://user@", "https://user@:80/x",
                    "https://a.test/x\x00y", "https://a.test/\x07", "https://a.test/\x7f",
                    "https://a.test/x\ty", "https://a.test/\n", "https://a.test/\u00a0",
                    "\x00https://a.test/", "https://a.test/\u2028"):
            with self.subTest(bad=bad):
                self.assertFalse(validate._is_url(bad))

    def test_rest_of_contract_unchanged(self):
        task = schemas.SCHEMAS["task"]
        self.assertEqual(schemas.GATED, {"prd": {"approved"}, "proposal": {"accepted", "rejected"}})
        self.assertEqual(schemas.DEP_SATISFIED, {"in-pr", "done"})
        self.assertEqual(task["required"], ["id", "title", "epic", "status", "created", "updated"])
        self.assertEqual(task["enums"]["status"],
                         ["open", "in-progress", "blocked", "in-verify", "in-pr", "done", "discarded"])
        self.assertEqual(task["transitions"], {
            "open": ["in-progress", "blocked", "discarded"],
            "in-progress": ["in-verify", "blocked", "open", "discarded"],
            "blocked": ["open", "in-progress", "discarded"],
            "in-verify": ["in-progress", "in-pr", "blocked", "discarded"],
            "in-pr": ["in-progress", "done", "discarded"],
            "done": [],
            "discarded": ["open"],
        })

    def test_pr_round_trips_through_frontmatter(self):
        meta = {"id": "T-001", "pr": PR}
        text = frontmatter.dump(meta, "")
        self.assertEqual(frontmatter.parse(text)[0], meta)
        # A hand-quoted value reads back the same.
        self.assertEqual(frontmatter.parse(f'---\npr: "{PR}"\n---\n')[0]["pr"], PR)
        self.assertEqual(frontmatter.parse(f"---\npr: '{PR}'\n---\n")[0]["pr"], PR)


class PrFieldTest(ProjectTest):
    init = False  # the template is an initialized project

    def setUp(self):
        template = module_template(MODEL_TEMPLATE)  # before super().setUp(): a failed build leaves no dirs
        super().setUp()
        self.use_template(template)
        self.task = self.tmp / ".yanf/epics/login/T-001.md"

    def set_pr_line(self, raw):
        """Write `pr: <raw>` into T-001's frontmatter, as a person or script might."""
        text = self.task.read_text()
        head, sep, rest = text.partition("\n---\n")
        self.task.write_text(f"{head}\npr:{' ' + raw if raw else ''}{sep}{rest}")

    def test_bad_values_are_reported(self):
        for raw in ("[https://a.test/1, https://a.test/2]", "42", "true", "ftp://a.test/pull/1",
                    "pull-7", "https://", "http://", "mailto:x@a.test", '"https://a.test/x y"',
                    "https://:80", "https://@", "https://user@", "[https://a.test/1]"):
            with self.subTest(raw=raw):
                self.set_pr_line(raw)
                res = self.fails("validate", "T-001")
                issues = [i for i in res["data"]["issues"] if i["code"] == "bad-value"]
                self.assertEqual(len(issues), 1, res["data"]["issues"])
                self.assertIn("'pr'", issues[0]["message"])
                self.task.write_text(self.task.read_text().replace(f"\npr:{' ' + raw}\n", "\n"))

    def test_good_and_empty_values_pass(self):
        self.ok("validate", "T-001")  # unset
        for raw in ("", '""', "[]", "http://forge.test/pr/1", PR, f'"{PR}"'):
            with self.subTest(raw=raw):
                self.set_pr_line(raw)
                self.assertEqual(self.ok("validate", "T-001")["issues"], [])
                self.task.write_text(self.task.read_text().replace(f"\npr:{' ' + raw if raw else ''}\n", "\n"))

    def test_existing_artifacts_validate_as_before(self):
        # Every artifact's issues are the same with or without the new field map.
        self.ok("new", "task", "login", "API", "--depends", "T-001", "--impact", "low", "--likelihood", "low")
        t2 = self.tmp / ".yanf/epics/login/T-002.md"
        t2.write_text(t2.read_text().replace("risk: low", "risk: high").replace("status: open", "status: bogus"))
        self.ok("advance", "T-001", "in-progress")
        repo = Repo(Config.load(self.tmp))
        arts = repo.all()
        with_field = [validate_artifact(a, repo) for a in arts]
        legacy = {k: v for k, v in schemas.SCHEMAS["task"].items() if k != "fields"}
        with mock.patch.dict(schemas.SCHEMAS, {"task": legacy}):
            without = [validate_artifact(a, repo) for a in arts]
        self.assertEqual(with_field, without)
        self.assertTrue(any(with_field))  # the fixture does exercise some issues

    def test_task_with_pr_ships_and_keeps_it(self):
        self.set_pr_line(PR)
        self.ok("advance", "T-001", "in-progress")
        self.ok("check", "--task", "T-001")
        for to in ("in-verify", "in-pr", "done"):
            if to == "in-pr":
                self.ok("review", "record", "T-001", "--verdict", "pass")
            self.ok("advance", "T-001", to)
            meta, _ = frontmatter.parse(self.task.read_text())
            self.assertEqual((meta["status"], meta["pr"]), (to, PR))
        self.assertEqual(self.ok("show", "T-001")["meta"]["pr"], PR)

    def test_unknown_field_type_is_reported_not_raised(self):
        self.set_pr_line(PR)
        broken = {**schemas.SCHEMAS["task"], "fields": {"pr": "no-such-type"}}
        with mock.patch.dict(schemas.SCHEMAS, {"task": broken}):
            res = self.fails("validate", "T-001")
            self.assertEqual([i["code"] for i in res["data"]["issues"]], ["unknown-type"])
            self.assertIn("no-such-type", res["data"]["issues"][0]["message"])
            self.fails("advance", "T-001", "in-progress", error="invalid")
        # A task that leaves the field unset is not affected by the broken type.
        self.set_pr_line("")
        with mock.patch.dict(schemas.SCHEMAS, {"task": broken}):
            self.ok("validate", "T-001")

    def test_bad_pr_does_not_change_other_issues(self):
        self.set_pr_line("42")
        res = self.fails("validate", "T-001")
        self.assertEqual([i["code"] for i in res["data"]["issues"]], ["bad-value"])
        self.assertEqual(res["data"]["issues"][0]["severity"], "error")


if __name__ == "__main__":
    unittest.main()
