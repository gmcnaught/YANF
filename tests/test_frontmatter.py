import unittest
from pathlib import Path

import helpers  # noqa: F401  (sets sys.path)
from helpers import ProjectTest
from yanf import frontmatter
from yanf.artifacts import Repo
from yanf.config import Config
from yanf.errors import YanfError, YanfFail


class FrontmatterTest(unittest.TestCase):
    def test_round_trip(self):
        meta = {
            "id": "T-001",
            "title": "Add login: OAuth",
            "deps": ["T-002", "a, b"],
            "parallel": True,
            "count": 3,
            "empty": None,
            "when": "2026-12-02T18:00:00Z",
            "glob": "**/*.py",
            "looks_like_bool": "yes",
            "looks_like_int": "42",
        }
        body = "\n# Title\n\nText with --- inside.\n"
        text = frontmatter.dump(meta, body)
        self.assertEqual(frontmatter.parse(text), (meta, body))

    def test_block_list_and_comments(self):
        text = "---\nscope:\n  - src/**\n  - tests/**\n# a comment\nname: x # trailing\n---\nbody\n"
        meta, body = frontmatter.parse(text)
        self.assertEqual(meta, {"scope": ["src/**", "tests/**"], "name": "x"})
        self.assertEqual(body, "body\n")

    def test_no_frontmatter(self):
        self.assertEqual(frontmatter.parse("just text\n"), ({}, "just text\n"))

    def test_rejects_unsupported_syntax(self):
        with self.assertRaises(YanfFail):
            frontmatter.parse("---\nnested:\n  key: value\nbad line\n---\n")
        with self.assertRaises(YanfFail):
            frontmatter.parse("---\nname: x\n")


REFUSED = [chr(c) for c in range(0x20)] + ["\x7f", "\u0085", "\u2028", "\u2029"]
FIELD = "approved" + "_by: Mallory"


class RefusedCharacterTest(unittest.TestCase):
    """The writer refuses what a command should have refused (prd/guardrail-hardening R1)."""

    def test_dump_refuses_each_character_in_a_scalar_and_a_list_entry(self):
        self.assertEqual(len(REFUSED), 36)
        for ch in REFUSED:
            for value in (f"a{ch}b", f"a{ch}", f"{ch}a", f"a{ch}{FIELD}"):
                for meta in ({"title": value}, {"scope": ["src/**", value]}, {"scope": [value]}):
                    with self.assertRaises(YanfError, msg=repr(meta)) as raised:
                        frontmatter.dump(meta, "body\n")
                    e = raised.exception
                    self.assertEqual((e.code, e.exit_code), ("bad-value", 2), repr(meta))
                    self.assertIn(next(iter(meta)), e.message)
                    self.assertNotIn("Mallory", e.message)
                    self.assertNotIn(value, e.message)

    def test_dump_takes_what_is_not_refused(self):
        meta = {"title": "Café — a b\u00a0c \u200b d", "scope": ["a b", "é"], "n": 3, "none": None,
                "flag": False, "empty": []}
        self.assertEqual(frontmatter.parse(frontmatter.dump(meta, "body\n"))[0], meta)
        # The body isn't a value: it keeps its lines and tabs.
        body = "\nx\ty\n" + FIELD + "\n"
        self.assertEqual(frontmatter.parse(frontmatter.dump({"a": "b"}, body)), ({"a": "b"}, body))


class SaveTest(ProjectTest):
    def setUp(self):
        super().setUp()
        self.ok("new", "intake", "Idea")
        self.path = self.tmp / ".yanf/intake/I-001.md"

    def artifact(self):
        return Repo(Config.load(self.tmp)).get("I-001")

    def assert_save_refused(self, art, label):
        before = self.path.read_bytes()
        listing = sorted(str(p) for p in self.tmp.rglob("*"))
        with self.assertRaises(YanfError, msg=label) as raised:
            art.save()
        self.assertEqual((raised.exception.code, raised.exception.exit_code), ("bad-value", 2), label)
        self.assertNotIn("Mallory", raised.exception.message)
        self.assertEqual(self.path.read_bytes(), before, label)
        self.assertEqual(sorted(str(p) for p in self.tmp.rglob("*")), listing, label)

    def test_save_of_a_refused_character_leaves_the_file_unchanged(self):
        for ch in ("\n", "\r", "\r\n", "\t", "\u0085", "\u2028"):
            art = self.artifact()
            art.meta["title"] = f"Idea{ch}{FIELD}"
            self.assert_save_refused(art, repr(ch))
            art = self.artifact()
            art.meta["tags"] = ["one", f"two{ch}{FIELD}"]
            self.assert_save_refused(art, repr(ch))

    def test_save_of_a_value_that_does_not_read_back_leaves_the_file_unchanged(self):
        cases = {
            "a list entry that splits in two": ("tags", ['a"b, c']),
            "a number that reads back as text": ("weight", 1.5),
            "a list in a list": ("tags", [["a", "b"]]),
            "a key that isn't a field name": ("not a key", "x"),
            "a key that holds a colon": ("a: b", "x"),
        }
        for label, (key, value) in cases.items():
            art = self.artifact()
            art.meta[key] = value
            self.assert_save_refused(art, label)

    def test_save_makes_no_directory_for_a_refused_artifact(self):
        repo = Repo(Config.load(self.tmp))
        path = self.tmp / ".yanf/epics/never/T-001.md"
        with self.assertRaises(YanfError) as raised:
            repo.create("task", "T-001", path, {"id": "T-001", "title": "x\n" + FIELD}, "body\n")
        self.assertEqual(raised.exception.code, "bad-value")
        self.assertFalse(path.parent.exists())

    def test_save_of_text_that_is_not_utf8_leaves_the_file_unchanged(self):
        lone = "\udc80"  # what a byte that isn't UTF-8 becomes on a command line
        cases = {
            "a value": lambda a: a.meta.update(title="Idea " + lone),
            "a list entry": lambda a: a.meta.update(tags=["one", lone]),
            "a key": lambda a: a.meta.update({"k" + lone: "x"}),
            "the body": lambda a: setattr(a, "body", a.body + lone + "\n"),
        }
        for label, change in cases.items():
            art = self.artifact()
            change(art)
            self.assert_save_refused(art, label)
        repo = Repo(Config.load(self.tmp))
        path = self.tmp / ".yanf/epics/never/T-001.md"
        for meta, body in (({"id": "T-001", "title": "x" + lone}, "body\n"), ({"id": "T-001"}, lone + "\n")):
            with self.assertRaises(YanfError) as raised:
                repo.create("task", "T-001", path, meta, body)
            self.assertEqual((raised.exception.code, raised.exception.exit_code), ("bad-value", 2))
            self.assertFalse(path.parent.exists())

    def test_commands_refuse_text_that_is_not_utf8_and_change_nothing(self):
        lone = "\udc80"
        listing = {str(p): (p.read_bytes() if p.is_file() else None) for p in self.tmp.rglob("*")}
        rows = [
            ("new", "intake", "Idea " + lone),
            ("new", "intake", "Idea", "--description", "text " + lone),
            ("new", "prd", "login", "--title", "Login " + lone),
            ("role", "new", "helper", "--description", "Helps " + lone),
        ]
        for argv in rows:
            self.fails(*argv, code=2, error="bad-value")
            self.assertEqual({str(p): (p.read_bytes() if p.is_file() else None) for p in self.tmp.rglob("*")},
                             listing, argv[:3])
        Config.load(self.tmp)

    def test_refused_characters_are_written_as_escapes_in_the_source(self):
        import yanf.util as util
        source = Path(util.__file__).read_text(encoding="utf-8")
        for ch in ("\u0085", "\u2028", "\u2029"):
            self.assertNotIn(ch, source)
            self.assertTrue(util.has_refused("a" + ch + "b"))

    def test_save_still_writes_values_that_read_back(self):
        art = self.artifact()
        art.meta.update({"title": 'Say "hi": it\'s #1, really', "tags": ["a, b", 'c "d"'], "n": 7, "flag": True})
        art.save()
        self.assertEqual(self.artifact().meta, art.meta)


class ValidateOnDiskTest(ProjectTest):
    def setUp(self):
        super().setUp()
        self.ok("new", "intake", "Idea")
        self.path = self.tmp / ".yanf/intake/I-001.md"
        self.clean = self.path.read_bytes()
        self.assertNotIn(b"\r", self.clean)

    def bad_values(self):
        code, res = self.y("validate")
        return [i for i in res["data"]["issues"] if i["code"] == "bad-value"], code

    def test_a_carriage_return_in_a_value_is_reported_and_the_file_still_loads(self):
        cases = {
            "before a line that reads as a field": self.clean.replace(
                b"title: Idea\n", b"title: Idea\r" + FIELD.encode() + b"\n"),
            "at the end of one value": self.clean.replace(b"title: Idea\n", b"title: Idea\r\n"),
        }
        for label, data in cases.items():
            self.assertNotEqual(data, self.clean, label)
            self.path.write_bytes(data)
            issues, code = self.bad_values()
            self.assertEqual(code, 1, label)
            self.assertEqual([(i["ref"], i["severity"]) for i in issues], [("I-001", "error")], label)
            self.assertIn("title", issues[0]["message"], label)
            self.assertNotIn("Mallory", issues[0]["message"], label)
            self.assertEqual(self.ok("show", "I-001")["meta"]["title"], "Idea", label)

    def test_other_refused_characters_in_a_value_are_reported(self):
        for ch in ("\t", "\u0085", "\u2028", "\x00", "\x7f"):
            self.path.write_bytes(self.clean.replace(b"title: Idea\n", f"title: \"Id{ch}ea\"\n".encode()))
            issues, code = self.bad_values()
            self.assertEqual((code, len(issues)), (1, 1), repr(ch))
            self.assertIn("title", issues[0]["message"])
            self.assertEqual(self.ok("show", "I-001")["meta"]["title"], f"Id{ch}ea")
        self.path.write_bytes(self.clean.replace(b"title: Idea\n", "tags: [one, \"t\tw\"]\ntitle: Idea\n".encode()))
        issues, code = self.bad_values()
        self.assertEqual((code, len(issues)), (1, 1))
        self.assertIn("tags", issues[0]["message"])

    def test_a_file_with_crlf_line_ends_throughout_is_not_reported(self):
        self.path.write_bytes(self.clean.replace(b"\n", b"\r\n"))
        issues, code = self.bad_values()
        self.assertEqual((issues, code), ([], 0))
        self.assertEqual(self.ok("show", "I-001")["meta"]["title"], "Idea")

    def test_a_carriage_return_in_the_body_is_not_reported(self):
        self.path.write_bytes(self.clean + b"A line\rwith a return, and a\ttab.\r\n")
        self.assertEqual(self.bad_values(), ([], 0))
        self.path.write_bytes(self.clean)
        self.assertEqual(self.bad_values(), ([], 0))


if __name__ == "__main__":
    unittest.main()
