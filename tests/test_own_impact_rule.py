"""This repository's own impact rules (design §11.1, prd/pm-schedule R9, I-038).

The tests load the `yanf.toml` at the root of the checkout they run in, not a
temporary project: the rule under test is YANF's own configuration.
"""

import re
import tomllib
import unittest

from helpers import REPO

from yanf import risk
from yanf.config import Config

HIGH_WHY = "changes what agents are allowed to do"
MEDIUM_WHY = "engine and agent instructions"


class OwnImpactRule(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = Config.load(REPO)

    def floor(self, path):
        """The floor of a task whose scope is `path`, and the rules that set it."""
        return risk.floor(self.config, [path], exact=False)

    def assert_high(self, path):
        level, matched = self.floor(path)
        self.assertEqual(level, "high", path)
        top = [r for r in matched if r["min"] == "high"]
        self.assertEqual(len(top), 1, path)
        self.assertEqual(top[0]["why"], HIGH_WHY)
        self.assertEqual(top[0]["reviewer"], "harness-engineer")
        self.assertEqual(top[0]["matched"], [path])

    def assert_medium(self, path):
        level, matched = self.floor(path)
        self.assertEqual(level, "medium", path)
        self.assertEqual([r["min"] for r in matched], ["medium"], path)
        self.assertEqual(matched[0]["why"], MEDIUM_WHY)
        self.assertIsNone(matched[0]["reviewer"])

    def test_cli_is_high_and_reaches_the_harness_engineer(self):
        self.assert_high("plugins/yanf/lib/yanf/cli.py")

    def test_hostcli_is_high_and_reaches_the_harness_engineer(self):
        self.assert_high("plugins/yanf/lib/yanf/hostcli.py")

    def test_a_workflow_is_high_and_reaches_the_harness_engineer(self):
        self.assert_high(".github/workflows/test.yml")
        self.assert_high(".github/workflows/**")

    def test_another_engine_module_is_still_medium(self):
        self.assert_medium("plugins/yanf/lib/yanf/report.py")

    def test_a_rule_file_is_medium(self):
        self.assert_medium(".claude/rules/testing.md")

    def test_a_changed_file_gets_the_same_floor_as_a_scope(self):
        # `in-pr` rates the diff (exact paths), not the scope.
        for path, want in (
            ("plugins/yanf/lib/yanf/cli.py", "high"),
            ("plugins/yanf/lib/yanf/hostcli.py", "high"),
            (".github/workflows/test.yml", "high"),
            (".claude/rules/testing.md", "medium"),
            ("plugins/yanf/lib/yanf/report.py", "medium"),
            ("docs/design.md", None),
        ):
            with self.subTest(path=path):
                self.assertEqual(risk.floor(self.config, [path], exact=True)[0], want)

    def test_design_lists_the_high_rule_as_yanf_toml_has_it(self):
        design = (REPO / "docs" / "design.md").read_text(encoding="utf-8")
        section = design.split("**Changes to the factory's safety rules are always high risk.**", 1)[1]
        block = re.search(r"```toml\n(.*?)```", section, re.S).group(1)
        documented = tomllib.loads(block)["risk"]["impact_rule"]
        own = self.config.raw["risk"]["impact_rule"]
        self.assertEqual(documented, [own[0]])


if __name__ == "__main__":
    unittest.main()
