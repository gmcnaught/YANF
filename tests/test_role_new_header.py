"""`yanf role new` and `yanf init` parse the yanf.toml text before writing anything (T-178).

prd/config-fail-closed R9: `role new` edits yanf.toml with a regex that only finds a plain
`[roles]` header at column 0. For any other form it used to append a second `[roles]` table,
which doesn't parse. Now it refuses (`roles-header`) and writes nothing.
"""

import tempfile
from pathlib import Path
from unittest import mock

from helpers import ProjectTest

from yanf import cli
from yanf.config import template_path

TEMPLATE = template_path().read_text(encoding="utf-8")
ROLES_BLOCK = (
    "[roles]\n"
    'product-manager = "yanf-sdlc:senior-product-manager"\n'
    'architect       = "yanf-sdlc:software-architect"\n'
    'reviewer        = "yanf-sdlc:principal-reviewer"\n'
    'implementer     = "yanf-sdlc:implementer"\n'
    'qa              = "yanf-sdlc:principal-reviewer"\n'
)

# What `yanf role new demo` wrote before this change, byte for byte.
AGENT_FIXTURE = b"""---
name: demo
description: Demo for this project. Use for work in the demo role.
tools: Read, Grep, Glob, Bash
skills: [practice-demo]
---

# Demo

## Charter
<!-- What this role owns, in one paragraph. -->

## Produces
<!-- Which artifacts or records it writes, and through which yanf commands. -->

## Never
<!-- What it must not do. Hooks enforce the hard limits; list the rest here. -->
"""

SKILL_FIXTURE = b"""---
name: practice-demo
description: Working knowledge for the demo role in this project. Use when acting as demo.
---

# Practice: Demo

## Checklist
- [ ]

## Project conventions
<!-- What's specific to this codebase. -->
"""


def _header(form):
    return TEMPLATE.replace("\n[roles]\n", f"\n{form}\n", 1)


def _top_level(line):
    """The template without its [roles] table, and `line` among the top-level keys instead."""
    return line + "\n" + TEMPLATE.replace(ROLES_BLOCK, "", 1)


FORMS = {
    "indented": _header("  [roles]"),
    "spaced": _header("[ roles ]"),
    "quoted": _header('["roles"]'),
    "dotted": _top_level('roles.x = "local:x"'),
    "inline": _top_level('roles = { x = "local:x" }'),
}


class FixtureTest(ProjectTest):
    init = False

    def test_the_fixtures_are_built_from_the_template(self):
        self.assertEqual(TEMPLATE.count(ROLES_BLOCK), 1)
        self.assertEqual(TEMPLATE.count("\n[roles]\n"), 1)
        for name, text in FORMS.items():
            with self.subTest(form=name):
                self.assertNotEqual(text, TEMPLATE)
                self.assertNotIn("\n[roles]\n", text)


class RoleNewHeaderTest(ProjectTest):
    def setUp(self):
        super().setUp()
        self.toml = self.tmp / "yanf.toml"
        self.agent = self.tmp / ".claude" / "agents" / "demo.md"
        self.skill = self.tmp / ".claude" / "skills" / "practice-demo" / "SKILL.md"

    def test_each_other_roles_form_is_refused_and_nothing_is_written(self):
        for name, text in FORMS.items():
            with self.subTest(form=name):
                self.toml.write_bytes(text.encode("utf-8"))
                before = self.toml.read_bytes()
                self.ok("status")  # the file loads: the refusal is role new's, not Config.load's
                code, res = self.y("role", "new", "demo")
                self.assertEqual(code, 1, res)
                self.assertFalse(res["ok"])
                self.assertEqual(res["errors"][0]["code"], "roles-header", res["errors"])
                message = res["errors"][0]["message"]
                self.assertIn("[roles]", message)
                self.assertIn('demo = "local:demo"', message)
                self.assertIn("by hand", message)
                self.assertEqual(self.toml.read_bytes(), before)
                self.assertFalse(self.agent.exists())
                self.assertFalse(self.skill.exists())
                self.assertFalse((self.tmp / ".claude").exists())  # no directories either

    def test_a_refusal_is_not_logged_as_a_new_role(self):
        self.toml.write_bytes(FORMS["indented"].encode("utf-8"))
        log = self.tmp / ".yanf" / "log.jsonl"
        before = log.read_bytes() if log.exists() else b""
        self.fails("role", "new", "demo", code=1, error="roles-header")
        self.assertNotIn(b"role-new", (log.read_bytes() if log.exists() else b"")[len(before):])

    def test_the_plain_header_writes_the_same_three_files_as_before(self):
        self.assertEqual(self.toml.read_bytes(), TEMPLATE.encode("utf-8"))
        data = self.ok("role", "new", "demo")
        self.assertEqual(data, {
            "slot": "demo",
            "agent": ".claude/agents/demo.md",
            "skill": ".claude/skills/practice-demo/SKILL.md",
            "binding": 'demo = "local:demo"',
        })
        self.assertEqual(self.agent.read_bytes(), AGENT_FIXTURE)
        self.assertEqual(self.skill.read_bytes(), SKILL_FIXTURE)
        last = 'qa              = "yanf-sdlc:principal-reviewer"\n'
        expected = TEMPLATE.replace(last + "\n[stage.intake]\n",
                                    last + 'demo = "local:demo"\n\n[stage.intake]\n', 1)
        self.assertNotEqual(expected, TEMPLATE)
        self.assertEqual(self.toml.read_bytes(), expected.encode("utf-8"))

    def test_no_roles_table_at_all_still_appends_one(self):
        text = TEMPLATE.replace(ROLES_BLOCK, "", 1)
        self.toml.write_bytes(text.encode("utf-8"))
        self.ok("role", "new", "demo")
        expected = text.rstrip("\n") + '\n\n[roles]\ndemo = "local:demo"\n'
        self.assertEqual(self.toml.read_bytes(), expected.encode("utf-8"))
        self.assertEqual(self.agent.read_bytes(), AGENT_FIXTURE)


class InitParseTest(ProjectTest):
    init = False

    def test_init_writes_the_template_as_before(self):
        self.ok("init")
        self.assertEqual((self.tmp / "yanf.toml").read_bytes(), TEMPLATE.encode("utf-8"))

    def test_init_with_a_tracker_writes_the_replacement_as_before(self):
        self.ok("init", "--tracker", "github")
        expected = TEMPLATE.replace('tracker = "markdown"', 'tracker = "github"', 1)
        self.assertNotEqual(expected, TEMPLATE)
        self.assertEqual((self.tmp / "yanf.toml").read_bytes(), expected.encode("utf-8"))

    def test_a_template_that_is_not_toml_is_refused_and_nothing_is_written(self):
        with tempfile.TemporaryDirectory() as d:
            bad = Path(d) / "yanf.toml"
            bad.write_text("[roles\nnot toml\n", encoding="utf-8")
            with mock.patch.object(cli, "template_path", return_value=bad):
                code, res = self.y("init")
            self.assertEqual(code, 2, res)
            self.assertFalse(res["ok"])
            self.assertEqual(res["errors"][0]["code"], "bad-config", res["errors"])
            self.assertIn(str(bad), res["errors"][0]["message"])
        self.assertFalse((self.tmp / "yanf.toml").exists())
        self.assertFalse((self.tmp / ".yanf").exists())
