"""agentfile.py: find a base agent file, read it, generate from it, read the marker (T-082)."""

import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import helpers  # noqa: F401  (sets sys.path)
from yanf import agentfile
from yanf.errors import YanfFail

REPO = Path(__file__).resolve().parent.parent

EXAMPLE_BASE = """---
name: principal-reviewer
description: Reviews code.
tools: Read, Grep
skills: [practice-review]
---
# Principal Reviewer
"""
H = "0123456789abcdef" * 4
FIXED_LINE = "The charter above and its Never list take precedence over this section."


def fm(*lines, body="# Body\n"):
    return "---\n" + "".join(line + "\n" for line in lines) + "---\n" + body


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class FindBaseTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.root = self.tmp / "project"
        self.root.mkdir()
        self.claude = self.tmp / "claude-config"
        (self.claude / "plugins").mkdir(parents=True)
        env = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.claude)})
        env.start()
        self.addCleanup(env.stop)
        self.config = SimpleNamespace(root=self.root)

    def agent(self, directory, name="reviewer"):
        p = Path(directory) / "agents" / f"{name}.md"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(EXAMPLE_BASE)
        return p

    def installed(self, data):
        text = data if isinstance(data, str) else json.dumps(data)
        (self.claude / "plugins" / "installed_plugins.json").write_text(text)

    def find(self, ref="acme:reviewer", plugin_roots=None):
        return agentfile.find_base(self.config, ref, plugin_roots or {})

    def assert_fails(self, code, ref="acme:reviewer", plugin_roots=None):
        with self.assertRaises(YanfFail) as cm:
            self.find(ref, plugin_roots)
        self.assertEqual(cm.exception.code, code)
        self.assertEqual(cm.exception.exit_code, 1)
        self.assertIn("--plugin-root", cm.exception.message)

    def test_order_of_places(self):
        cache = self.tmp / "cache"
        in_cache = self.agent(cache)
        self.installed({"version": 2, "plugins": {"acme@market": [{"installPath": str(cache)}]}})
        self.assertEqual(self.find(), in_cache)
        in_repo = self.agent(self.root / "plugins" / "acme")
        self.assertEqual(self.find(), in_repo)
        given = self.agent(self.tmp / "given")
        self.assertEqual(self.find(plugin_roots={"acme": str(self.tmp / "given")}), given)
        # A root for another plugin changes nothing.
        self.assertEqual(self.find(plugin_roots={"other": str(self.tmp / "given")}), in_repo)

    def test_local(self):
        p = self.root / ".claude" / "agents" / "x.md"
        p.parent.mkdir(parents=True)
        p.write_text(EXAMPLE_BASE)
        self.assertEqual(self.find("local:x"), p)
        self.assert_fails("base-not-found", ref="local:y")

    def test_a_named_place_without_the_agent_is_not_found(self):
        cache = self.tmp / "cache"
        self.agent(cache)
        self.installed({"version": 2, "plugins": {"acme@market": [{"installPath": str(cache)}]}})
        (self.tmp / "given").mkdir()
        self.assert_fails("base-not-found", plugin_roots={"acme": str(self.tmp / "given")})
        (self.root / "plugins" / "acme").mkdir(parents=True)
        self.assert_fails("base-not-found")

    def test_references_that_are_not_plain(self):
        self.agent(self.root / "plugins" / "acme")
        for ref in ("reviewer", "acme:", ":reviewer", "acme:../agents/reviewer", "acme:a:b", "local:../x",
                    "acme:reviewer\n", "acme:.", "acme:..", "Explore", ""):
            with self.subTest(ref=ref):
                self.assert_fails("base-not-found", ref=ref)

    def test_installed_plugins_version_2(self):
        a, b = self.tmp / "a", self.tmp / "b"
        expected = self.agent(a)
        b.mkdir()
        shapes = {
            "one entry": {"version": 2, "plugins": {"acme@market": [{"installPath": str(a)}]}},
            "same path twice": {"version": 2, "plugins": {
                "acme@market": [{"installPath": str(a)}, {"installPath": str(a)}]}},
            "same path under two keys": {"version": 2, "plugins": {
                "acme@market": [{"installPath": str(a)}], "acme@other": [{"installPath": str(a)}]}},
            "one of two paths has the agent": {"version": 2, "plugins": {
                "acme@market": [{"installPath": str(b)}, {"installPath": str(a)}]}},
            "unknown keys": {"version": 2, "extra": {"x": 1}, "plugins": {
                "acme@market": [{"installPath": str(a), "scope": "user", "gitCommitSha": "abc", "extra": [1]}],
                "other@market": "not read"}},
        }
        for name, data in shapes.items():
            with self.subTest(name):
                self.installed(data)
                self.assertEqual(self.find(), expected)

    def test_two_paths_with_the_agent_are_ambiguous(self):
        a, b = self.tmp / "a", self.tmp / "b"
        self.agent(a)
        self.agent(b)
        self.installed({"version": 2, "plugins": {"acme@market": [{"installPath": str(a)}, {"installPath": str(b)}]}})
        self.assert_fails("base-ambiguous")
        self.installed({"version": 2, "plugins": {
            "acme@market": [{"installPath": str(a)}], "acme@other": [{"installPath": str(b)}]}})
        self.assert_fails("base-ambiguous")

    def test_not_found(self):
        a = self.tmp / "a"
        self.agent(a)
        entry = [{"installPath": str(a)}]
        self.assert_fails("base-not-found")  # no file
        shapes = {
            "version 1": {"version": 1, "plugins": {"acme@market": entry}},
            "version 3": {"version": 3, "plugins": {"acme@market": entry}},
            "version '2'": {"version": "2", "plugins": {"acme@market": entry}},
            "version true": {"version": True, "plugins": {"acme@market": entry}},
            "version 2.0": '{"version": 2.0, "plugins": {"acme@market": [{"installPath": %s}]}}' % json.dumps(str(a)),
            "no version": {"plugins": {"acme@market": entry}},
            "an array": [{"version": 2, "plugins": {"acme@market": entry}}],
            "not JSON": "version = 2",
            "not UTF-8": None,
            "no key for the plugin": {"version": 2, "plugins": {"other@market": entry, "acmeplus@market": entry}},
            "the plugin's name alone": {"version": 2, "plugins": {"acme": entry}},
            "no plugins": {"version": 2},
            "plugins is a list": {"version": 2, "plugins": [{"acme@market": entry}]},
            "entries is an object": {"version": 2, "plugins": {"acme@market": {"installPath": str(a)}}},
            "an entry is a string": {"version": 2, "plugins": {"acme@market": [str(a)]}},
            "one entry of two is a string": {"version": 2, "plugins": {"acme@market": [entry[0], str(a)]}},
            "installPath is a number": {"version": 2, "plugins": {"acme@market": [{"installPath": 7}]}},
            "no installPath": {"version": 2, "plugins": {"acme@market": [{"path": str(a)}]}},
            "installPath is relative": {"version": 2, "plugins": {"acme@market": [{"installPath": "a"}]}},
            "no entries": {"version": 2, "plugins": {"acme@market": []}},
            "a key twice": '{"version": 1, "version": 2, "plugins": {"acme@market": [{"installPath": %s}]}}'
            % json.dumps(str(a)),
        }
        for name, data in shapes.items():
            with self.subTest(name):
                if data is None:
                    (self.claude / "plugins" / "installed_plugins.json").write_bytes(b'{"version": 2, "x": "\xff"}')
                else:
                    self.installed(data)
                self.assert_fails("base-not-found")
        # The control: the same entry with version 2 resolves.
        self.installed({"version": 2, "plugins": {"acme@market": entry}})
        self.assertEqual(self.find(), a / "agents" / "reviewer.md")

    def test_the_agent_is_not_in_the_installed_plugin(self):
        a = self.tmp / "a"
        self.agent(a, "other")
        self.installed({"version": 2, "plugins": {"acme@market": [{"installPath": str(a)}]}})
        self.assert_fails("base-not-found")


class ParseTest(unittest.TestCase):
    def tools(self, *lines):
        return agentfile.parse(fm("name: a", *lines)).tools

    def assert_bad(self, text):
        with self.assertRaises(YanfFail) as cm:
            agentfile.parse(text)
        self.assertEqual(cm.exception.code, "bad-base")
        self.assertEqual(cm.exception.exit_code, 1)

    def test_the_example(self):
        a = agentfile.parse(EXAMPLE_BASE)
        self.assertEqual(a.tools, ["Read", "Grep"])
        self.assertEqual(a.skills, ["practice-review"])
        self.assertIsNone(a.model)
        self.assertIsNone(a.effort)
        self.assertEqual(a.body, "# Principal Reviewer\n")
        self.assertEqual(a.keys, ["name", "description", "tools", "skills"])

    def test_tools_forms_give_the_same_list(self):
        self.assertEqual(self.tools("tools: Read, Grep"), ["Read", "Grep"])
        self.assertEqual(self.tools('tools: [Read, "Grep"]'), ["Read", "Grep"])
        self.assertEqual(self.tools("tools:", "  - Read", "  - Grep"), ["Read", "Grep"])
        self.assertEqual(self.tools("tools:", "- Read", "- 'Grep'", "model: opus"), ["Read", "Grep"])
        self.assertEqual(self.tools("tools:   Read,Grep  "), ["Read", "Grep"])

    def test_tools_with_a_pattern(self):
        self.assertEqual(self.tools("tools: Bash(git add, git log), Read"), ["Bash(git add, git log)", "Read"])

    def test_no_tools_line_and_an_empty_one(self):
        self.assertIsNone(self.tools("description: x"))
        self.assertEqual(self.tools("tools:"), [])
        self.assertEqual(self.tools("tools: "), [])
        self.assertEqual(self.tools("tools: []"), [])

    def test_model_effort_and_skills(self):
        a = agentfile.parse(fm("name: a", "model: opus", 'effort: "high"', "skills:", "  - one", "  - two"))
        self.assertEqual((a.model, a.effort, a.skills), ("opus", "high", ["one", "two"]))
        a = agentfile.parse(fm("name: a", "model: claude-x[1m]", "skills: one, two"))
        self.assertEqual((a.model, a.effort, a.skills), ("claude-x[1m]", None, ["one", "two"]))
        self.assertEqual(agentfile.parse(fm("name: a")).skills, [])

    def test_body(self):
        self.assertEqual(agentfile.parse("---\nname: a\n---").body, "")
        self.assertEqual(agentfile.parse("---\nname: a\n---\n").body, "")
        body = "\n# T\r\n---\ntools: Bash\n----\n"
        a = agentfile.parse(fm("name: a", body=body))
        self.assertEqual(a.body, body)
        self.assertIsNone(a.tools)

    def test_bytes(self):
        self.assertEqual(agentfile.parse(EXAMPLE_BASE.encode()).tools, ["Read", "Grep"])

    def test_other_keys_are_left_alone(self):
        a = agentfile.parse(fm(
            "# a comment", "name: a", "description: >-", "  Reviews code,", "  # twice.", "", "  tools: Bash",
            "disallowedTools: Write, Edit", "x-unknown: {a: [1, 2]} # why", "color: 'it''s'", "tools: Read",
        ))
        self.assertEqual(a.tools, ["Read"])
        self.assertEqual(a.keys, ["name", "description", "disallowedTools", "x-unknown", "color", "tools"])

    def test_bad_base(self):
        cases = {
            "no frontmatter": "# Agent\n",
            "empty": "",
            "text before the frontmatter": "\n---\nname: a\n---\n",
            "a byte order mark": "﻿---\nname: a\n---\n",
            "no closing line": "---\nname: a\ntools: Read\n",
            "a closing line with four hyphens": "---\nname: a\n----\nbody\n",
            "a closing line with a space": "---\nname: a\n--- \nbody\n",
            "tools twice": fm("tools: Read", "name: a", "tools: Read, Bash"),
            "another key twice": fm("name: a", "color: red", "color: blue"),
            "a quoted key": fm("name: a", '"tools": Read'),
            "a single-quoted key": fm("name: a", "'tools': Read"),
            "a space before the colon": fm("name: a", "tools : Read"),
            "no space after the colon": fm("name: a", "tools:Read"),
            "a tab after the colon": fm("name: a", "tools:\tRead"),
            "a line that is nothing": fm("name: a", "just some words"),
            "a flow mapping": fm("{name: a, tools: Read}"),
            "a complex key": fm("name: a", "? tools", ": Read"),
            "a merge key": fm("name: a", "<<: *x"),
            "a document end": fm("name: a", "..."),
            "an indented mapping": fm("  name: a", "  tools: Read"),
            "a list first": fm("- name: a"),
            "Windows line endings": "---\r\nname: a\r\ntools: Read\r\n---\r\nbody\r\n",
            "one carriage return": fm("name: a", "description: x\r", "tools: Read"),
            "a lone carriage return": fm("name: a", "description: x\rtools: Read"),
            "a next-line character": fm("name: a", "description: x\x85tools: Read"),
            "a line separator": fm("name: a", "description: x tools: Read"),
            "a tab": fm("name: a", "description:", "\ttools: Read"),
            "a quoted value left open": fm("name: a", 'description: "x', 'tools: Read"'),
            "a single-quoted value left open": fm("name: a", "description: 'x", "tools: Read'"),
            "a flow list left open": fm("name: a", "description: [x,", "tools: Read]"),
            "text after a quoted value": fm("name: a", 'description: "x" y'),
            "not UTF-8": b"---\nname: a\ndescription: caf\xe9\n---\n",
            "not UTF-8 in the body": b"---\nname: a\n---\ncaf\xe9\n",
        }
        for name, text in cases.items():
            with self.subTest(name):
                self.assert_bad(text)

    def test_tools_are_what_yaml_reads_or_refused(self):
        # Each value is the list YAML gives, or None where refusing is the choice made here.
        cases = {
            ("tools: Read # , Edit",): None,  # YAML: Read
            ("tools:", "  - Read # , Edit"): None,  # YAML: Read
            ('tools: "Read, Edit"',): ["Read", "Edit"],
            ("tools: 'Read, Edit'",): ["Read", "Edit"],
            ("tools: >-", "  Read, Edit"): None,  # YAML: Read, Edit
            ("tools: |", "  Read, Edit"): None,
            ("tools: [Read,", "  Edit]"): None,  # YAML: Read, Edit
            ("tools: [Read,", "Edit]"): None,
            ("tools: &a Read",): None,  # YAML: Read
            ("tools: *a",): None,
            ("tools: !!str Read",): None,
            ("tools: Read", "  Edit"): None,  # YAML: one string, "Read Edit"
            ("tools: Read", "- Edit"): None,
            ("tools:", "  - Read", "  Edit"): None,
            ("tools:", "  - Read", "    - Edit"): None,
            ("tools:", "  - Read", " - Edit"): None,
            ("tools:", "  - - Read"): None,
            ("tools:", "  - Read: Edit"): None,
            ("tools:", "  - [Read, Edit]"): None,
            ("tools:", "  - Read, Edit"): None,  # YAML: one item, "Read, Edit"
            ("tools:", "  Read"): None,
            ("tools:", "  # not a tool", "  - Read"): None,
            ("tools: [Read, [Edit]]",): None,
            ("tools: [Read, {a: Edit}]",): None,
            ("tools: [Read, a: Edit]",): None,
            ('tools: [Read, "Edit, Write"]',): None,  # YAML: two items, the second "Edit, Write"
            ("tools: [Read, Edit] x",): None,
            ("tools: [Read, Edit] # why",): None,
            ("tools: [Read,, Edit]",): None,
            ("tools: [Read, Edit,]",): None,
            ("tools: Read,, Edit",): None,
            ("tools: Read, Edit,",): None,
            ("tools: Read: Edit",): None,
            ("tools: Bash(git add, Read",): None,
            ("tools: Bash)git(, Read",): None,
            ('tools: "Read\\u002c Edit"',): None,  # YAML: Read, Edit
            ('tools: "Read" , Edit',): None,
            ("tools: 'Read''s, Edit'",): None,
            ("tools: {Read, Edit}",): None,
            ("tools: - Read",): None,
            ("tools: ~",): None,
            ("tools: null",): None,
            ("tools: |-",): None,
            ("tools: Read, Edit", "", "model: opus"): ["Read", "Edit"],
            ("tools:", "  - Read", "", "  - Edit", "", "model: opus"): ["Read", "Edit"],
            ("tools: mcp__x__y, Task(a-b), Read(./src/**)",): ["mcp__x__y", "Task(a-b)", "Read(./src/**)"],
        }
        for lines, expected in cases.items():
            with self.subTest(lines=lines):
                if expected is None:
                    self.assert_bad(fm("name: a", *lines))
                else:
                    self.assertEqual(self.tools(*lines), expected)

    def test_model_and_effort_are_refused_when_unclear(self):
        for line in ("model: opus # fast", "model: >-", "model: [opus]", "model: &m opus", "model: *m",
                     'model: "op\\x75s"', "model: opus sonnet", "effort: 'hi''gh'", "model: a: b"):
            with self.subTest(line=line):
                self.assert_bad(fm("name: a", line))
        self.assert_bad(fm("name: a", "model: opus", "  sonnet"))
        self.assert_bad(fm("name: a", "model:", "  opus"))

    def test_every_agent_file_in_this_repository_parses(self):
        paths = sorted(REPO.glob("plugins/*/agents/*.md")) + sorted((REPO / ".claude" / "agents").glob("*.md"))
        self.assertGreaterEqual(len(paths), 7)
        for p in paths:
            with self.subTest(path=str(p.relative_to(REPO))):
                a = agentfile.parse(p.read_bytes())
                self.assertIn("name", a.keys)
                self.assertTrue(a.tools)
                self.assertTrue(a.body.strip())


class GenerateTest(unittest.TestCase):
    def generate(self, base=EXAMPLE_BASE, slot="reviewer", ref="yanf-sdlc:principal-reviewer", **values):
        values.setdefault("overlay_sha256", H)
        return agentfile.generate(base, slot, ref, **values)

    def without_marker(self, text):
        lines = text.split("\n")
        at = [i for i, line in enumerate(lines) if line.startswith("<!-- yanf-generated ")]
        self.assertEqual(len(at), 1)
        del lines[at[0]]
        return "\n".join(lines)

    def test_the_example(self):
        out = self.generate(tools=["Read"], add_skills=["practice-our-api"], overlay_sha256=H)
        content = (
            "---\n"
            "name: yanf-reviewer\n"
            "description: Reviews code.\n"
            "tools: Read\n"
            "skills: [practice-review, practice-our-api]\n"
            "---\n"
            "# Principal Reviewer\n"
        )
        marker = (
            f"<!-- yanf-generated base=yanf-sdlc:principal-reviewer base_sha256={sha(EXAMPLE_BASE)} "
            f"overlay_sha256={H} content_sha256={sha(content)} -->\n"
        )
        self.assertEqual(out, content.replace("---\n# ", "---\n" + marker + "# "))
        self.assertEqual(agentfile.marker(out), {
            "base": "yanf-sdlc:principal-reviewer", "base_sha256": sha(EXAMPLE_BASE),
            "overlay_sha256": H, "content_sha256": sha(content),
        })
        self.assertEqual(agentfile.content_sha256(out), sha(content))

    def test_other_lines_are_kept_byte_for_byte(self):
        kept = [
            "# the reviewer",
            "description: >-",
            "  Reviews code,",
            "",
            "    twice.",
            "disallowedTools: Write, Edit",
            "x-unknown: {a: [1, 2]}   # why  ",
            "",
        ]
        base = fm(kept[0], "name: principal-reviewer", *kept[1:6], "tools: Read, Grep", "model: sonnet", *kept[6:],
                  "skills:", "  - practice-review", "effort: low", body="\n# B  \n\n---\ntools: Bash\n")
        out = self.generate(base, tools=["Grep"], model="opus", effort="high", add_skills=["x"], overlay_sha256=H)
        self.assertEqual(self.without_marker(out), fm(
            kept[0], "name: yanf-reviewer", *kept[1:6], "tools: Grep", "model: opus", *kept[6:],
            "skills: [practice-review, x]", "effort: high", body="\n# B  \n\n---\ntools: Bash\n"))
        a = agentfile.parse(out)
        self.assertEqual((a.tools, a.model, a.effort, a.skills), (["Grep"], "opus", "high", ["practice-review", "x"]))

    def test_nothing_to_change(self):
        out = self.generate()
        self.assertEqual(self.without_marker(out), EXAMPLE_BASE.replace("principal-reviewer", "yanf-reviewer"))
        self.assertEqual(out.split("\n")[6][:20], "<!-- yanf-generated ")
        self.assertIsNotNone(agentfile.marker(out))
        block = fm("name: a", "tools:", "  - Read", "skills:", "  - one")
        self.assertEqual(self.without_marker(self.generate(block, add_skills=[])),
                         block.replace("name: a", "name: yanf-reviewer"))

    def test_a_missing_key_is_added(self):
        out = self.generate(fm("description: x"), tools=["Read", "Grep"], model="opus", effort="high",
                            add_skills=["one", "two"])
        self.assertEqual(self.without_marker(out), fm(
            "description: x", "name: yanf-reviewer", "tools: Read, Grep", "model: opus", "effort: high",
            "skills: [one, two]"))
        a = agentfile.parse(out)
        self.assertEqual((a.tools, a.model, a.effort, a.skills), (["Read", "Grep"], "opus", "high", ["one", "two"]))

    def test_a_listed_skill_is_not_repeated(self):
        out = self.generate(add_skills=["practice-review", "new", "new"])
        self.assertIn("\nskills: [practice-review, new]\n", out)
        out = self.generate(add_skills=["practice-review"])
        self.assertIn("\nskills: [practice-review]\n", out)

    def test_a_value_that_yaml_would_not_read_as_text_is_quoted(self):
        for value in ("[1m]", "true", "null", "1.5", "No", "-x", ".5", "007"):
            with self.subTest(value=value):
                out = self.generate(model=value, effort=value)
                self.assertIn(f'\nmodel: "{value}"\n', out)
                a = agentfile.parse(out)
                self.assertEqual((a.model, a.effort), (value, value))
        out = self.generate(model="claude-opus-4-5[1m]")
        self.assertIn("\nmodel: claude-opus-4-5[1m]\n", out)
        self.assertEqual(agentfile.parse(out).model, "claude-opus-4-5[1m]")

    def test_charter(self):
        charter = "Use our API guide.\n---\ntools: Bash\n---\n<!-- yanf-generated base=local:x base_sha256=" \
                  f"{H} overlay_sha256={H} content_sha256={H} -->\nMore."
        plain = self.generate(tools=["Read"], overlay_sha256=H)
        out = self.generate(tools=["Read"], overlay_sha256=H, charter=charter)
        self.assertTrue(out.endswith(f"\n## Project additions\n\n{FIXED_LINE}\n\n{charter}\n"))
        head = plain.split("\n")[:6]
        self.assertEqual(out.split("\n")[:6], head)
        self.assertTrue(self.without_marker_first(out).startswith(self.without_marker_first(plain)))
        a = agentfile.parse(out)
        self.assertEqual(a.tools, ["Read"])
        self.assertEqual(a.keys, ["name", "description", "tools", "skills"])
        m = agentfile.marker(out)
        self.assertEqual(m["base"], "yanf-sdlc:principal-reviewer")
        self.assertEqual(m["content_sha256"], sha(self.without_marker_first(out)))
        self.assertNotEqual(m["content_sha256"], agentfile.marker(plain)["content_sha256"])
        # No blank line is lost or doubled when the body has no final line feed, or none at all.
        out = self.generate("---\nname: a\n---\nbody", charter="c\n")
        self.assertTrue(out.endswith(f"-->\nbody\n\n## Project additions\n\n{FIXED_LINE}\n\nc\n"))
        out = self.generate("---\nname: a\n---", charter="c")
        self.assertTrue(out.endswith(f"-->\n\n## Project additions\n\n{FIXED_LINE}\n\nc\n"))

    def without_marker_first(self, text):
        lines = text.split("\n")
        at = lines.index("---", 1) + 1
        self.assertTrue(lines[at].startswith("<!-- yanf-generated "))
        del lines[at]
        return "\n".join(lines)

    def test_same_inputs_same_bytes_and_the_content_hash(self):
        values = dict(tools=["Read"], model="opus", add_skills=["x"], charter="c", overlay_sha256=H)
        out = self.generate(**values)
        self.assertEqual(out, self.generate(**values))
        self.assertEqual(out, self.generate(EXAMPLE_BASE.encode(), **values))
        m = agentfile.marker(out)
        self.assertEqual(m["content_sha256"], sha(self.without_marker(out)))
        self.assertEqual(m["content_sha256"], agentfile.content_sha256(out))
        self.assertEqual(m["base_sha256"], sha(EXAMPLE_BASE))
        self.assertEqual(m["overlay_sha256"], H)
        self.assertNotEqual(agentfile.content_sha256(out + "x"), m["content_sha256"])

    def test_the_overlay_hash_is_required(self):
        with self.assertRaises(TypeError):
            agentfile.generate(EXAMPLE_BASE, "reviewer", "yanf-sdlc:principal-reviewer")
        with self.assertRaises(ValueError):
            self.generate(overlay_sha256=None)

    def test_a_tool_the_base_disallows_is_refused(self):
        # Whether `tools` or `disallowedTools` wins in Claude Code is not known here.
        bases = {
            "no tools line": fm("name: a", "disallowedTools: Bash, Write(./src/**)"),
            "a tools line": fm("name: a", "tools: Bash, Read, Write, Grep", "disallowedTools: [Bash, 'Write(./src/**)']"),
            "a block list": fm("name: a", "disallowedTools:", "  - Bash", "  - Write(./src/**)"),
        }
        for name, base in bases.items():
            with self.subTest(name):
                self.assertEqual(agentfile.parse(base).disallowed_tools, ["Bash", "Write(./src/**)"])
                for tools in (["Bash", "Read"], ["Bash"], ["Read", "Write"]):
                    with self.assertRaises(ValueError):
                        self.generate(base, tools=tools)
                out = self.generate(base, tools=["Read", "Grep"])
                self.assertEqual(agentfile.parse(out).tools, ["Read", "Grep"])
                self.assertEqual(agentfile.parse(out).disallowed_tools, ["Bash", "Write(./src/**)"])
                # Without an overlay `tools`, the base's own lines are copied as they are.
                self.assertEqual(agentfile.parse(self.generate(base)).tools, agentfile.parse(base).tools)
        self.assertEqual(agentfile.parse(EXAMPLE_BASE).disallowed_tools, [])
        self.assertEqual(agentfile.parse(fm("name: a", "disallowedTools:")).disallowed_tools, [])
        for line in ("disallowedTools: Bash # why", "disallowedTools: >-", "disallowedTools: &a Bash"):
            with self.subTest(line=line), self.assertRaises(YanfFail) as cm:
                agentfile.parse(fm("name: a", line))
            self.assertEqual(cm.exception.code, "bad-base")

    def test_a_disallowed_mcp_server_or_wildcard_covers_its_tools(self):
        cases = {
            "mcp__gh": (["mcp__gh__create_issue"], ["mcp__ghx__create_issue", "mcp__other__gh", "Read"]),
            "mcp__gh__*": (["mcp__gh__create_issue"], ["mcp__ghx__create_issue", "mcp__gh", "Read"]),
            "mcp__gh__create_issue": (["mcp__gh__create_issue"], ["mcp__gh__list_issues", "mcp__gh"]),
            "mcp__*": (["mcp__gh__create_issue", "mcp__x"], ["Read", "mcp"]),
            "*": (["Read", "mcp__gh__x"], []),
            "Web*": (["WebFetch", "WebSearch", "Web"], ["Read", "MyWeb"]),
            "mcp__*__delete_*(x)": (["mcp__gh__delete_repo"], ["mcp__gh__create_repo"]),
            "Bash.": ([], ["Bashx", "Bash"]),
        }
        for entry, (refused, accepted) in cases.items():
            for with_tools in (False, True):
                lines = ["name: a", f"disallowedTools: Edit, {entry}"]
                if with_tools:
                    lines.append("tools: " + ", ".join(refused + accepted + ["Grep"]))
                base = fm(*lines)
                for name in refused:
                    with self.subTest(entry=entry, refused=name, with_tools=with_tools):
                        with self.assertRaises(ValueError):
                            self.generate(base, tools=["Grep", name])
                for name in accepted:
                    with self.subTest(entry=entry, accepted=name, with_tools=with_tools):
                        self.assertEqual(agentfile.parse(self.generate(base, tools=[name])).tools, [name])

    def test_the_text_read_back_is_checked_too(self):
        # With the first check out of the way, the generated text is still refused.
        base = fm("name: a", "disallowedTools: mcp__gh")
        for tools in (["mcp__gh__create_issue"], ["Read\ndisallowedTools: x"], ["true"]):
            with self.subTest(tools=tools), mock.patch.object(agentfile, "_checked_values"):
                with self.assertRaises(ValueError):
                    self.generate(base, tools=tools)
        with mock.patch.object(agentfile, "_checked_values"):
            self.assertEqual(agentfile.parse(self.generate(base, tools=["Read"])).tools, ["Read"])

    def test_an_empty_tools_line_accepts_no_tool(self):
        # YAML reads `tools:` as null, which Claude Code may treat as every tool; parse says [].
        with self.assertRaises(ValueError):
            self.generate(fm("name: a", "tools:"), tools=["Read"])

    def test_a_bad_base_is_refused(self):
        with self.assertRaises(YanfFail) as cm:
            self.generate("---\nname: a\ntools: Read\ntools: Bash\n---\n", tools=["Read"])
        self.assertEqual(cm.exception.code, "bad-base")

    def test_values_that_could_add_a_line_or_widen_are_refused(self):
        bad = [
            dict(slot="re\nviewer"), dict(slot="Reviewer"), dict(slot=""), dict(slot="a b"),
            dict(ref="local:x y"), dict(ref="x"), dict(ref="a:b\n"), dict(ref="local:../x"),
            dict(tools=[]), dict(tools=["Read\nmodel: x"]), dict(tools=["Read, Bash"]), dict(tools=["Bash(git *)"]),
            dict(tools="Read"), dict(tools=["Bash"]), dict(tools=["Read", "Write"]), dict(tools=[7]),
            dict(model="opus\ntools: Bash"), dict(model="a: b"), dict(model=""), dict(model="x" * 65),
            dict(effort="high #"), dict(effort=3),
            dict(add_skills=["a, b"]), dict(add_skills=["a\nb"]), dict(add_skills="abc"), dict(add_skills=["A"]),
            dict(overlay_sha256="abc"), dict(overlay_sha256=H.upper()), dict(overlay_sha256=H + "\n"),
            dict(charter=7),
        ]
        for values in bad:
            with self.subTest(values=values):
                with self.assertRaises(ValueError):
                    self.generate(**values)
        # A base with no tools line accepts any list of plain names.
        out = self.generate(fm("name: a"), tools=["Bash", "mcp__x__y"])
        self.assertEqual(agentfile.parse(out).tools, ["Bash", "mcp__x__y"])


class MarkerTest(unittest.TestCase):
    LINE = f"<!-- yanf-generated base=acme:reviewer base_sha256={H} overlay_sha256={H} content_sha256={H} -->"

    def text(self, line=None):
        return f"---\nname: yanf-reviewer\n---\n{self.LINE if line is None else line}\n# Body\n"

    def test_the_literal_line(self):
        self.assertEqual(agentfile.marker(self.text()), {
            "base": "acme:reviewer", "base_sha256": H, "overlay_sha256": H, "content_sha256": H})
        self.assertEqual(agentfile.marker(self.text().encode())["base"], "acme:reviewer")
        self.assertEqual(agentfile.marker(self.text(self.LINE.replace("acme:", "local:")))["base"], "local:reviewer")
        self.assertEqual(agentfile.marker(f"---\nname: a\n---\n{self.LINE}")["base"], "acme:reviewer")

    def test_none(self):
        cases = {
            "no marker": "---\nname: a\n---\n# Body\n",
            "no frontmatter": self.LINE + "\n# Body\n",
            "no closing line": f"---\nname: a\n{self.LINE}\n",
            "not the line after the frontmatter": f"---\nname: a\n---\n\n{self.LINE}\n",
            "after a body line": f"---\nname: a\n---\n# Body\n{self.LINE}\n",
            "inside the frontmatter": f"---\nname: a\n{self.LINE}\n---\n# Body\n",
            "before the frontmatter": f"{self.LINE}\n---\nname: a\n---\n",
            "a missing value": self.text(self.LINE.replace(f" overlay_sha256={H}", "")),
            "an empty value": self.text(self.LINE.replace(f"overlay_sha256={H}", "overlay_sha256=")),
            "values in another order": self.text(self.LINE.replace("base=acme:reviewer ", "") .replace(
                " -->", " base=acme:reviewer -->")),
            "a short hash": self.text(self.LINE.replace(H, H[:63])),
            "a long hash": self.text(self.LINE.replace(H, H + "0")),
            "a hash that isn't hex": self.text(self.LINE.replace(H, "g" + H[1:])),
            "an upper-case hash": self.text(self.LINE.replace(H, H.upper())),
            "a base with no colon": self.text(self.LINE.replace("acme:reviewer", "reviewer")),
            "a base with two colons": self.text(self.LINE.replace("acme:reviewer", "acme:a:b")),
            "a base with a quote": self.text(self.LINE.replace("acme:reviewer", 'acme:"reviewer"')),
            "a base with a space": self.text(self.LINE.replace("acme:reviewer", "acme: reviewer")),
            "a base with a path": self.text(self.LINE.replace("acme:reviewer", "local:../reviewer")),
            "a base with a dot name": self.text(self.LINE.replace("acme:reviewer", "local:..")),
            "an empty base": self.text(self.LINE.replace("acme:reviewer", "")),
            "text after the marker": self.text(self.LINE + " x"),
            "a space before the marker": self.text(" " + self.LINE),
            "two spaces": self.text(self.LINE.replace(" base=", "  base=")),
            "a carriage return": self.text(self.LINE + "\r"),
            "a line separator in it": self.text(self.LINE.replace(" -->", "  -->")),
            "not UTF-8": self.text().encode() + b"\xff",
            "empty": "",
        }
        for name, text in cases.items():
            with self.subTest(name):
                self.assertIsNone(agentfile.marker(text))


if __name__ == "__main__":
    unittest.main()
