import unittest

import helpers  # noqa: F401  (sets sys.path)
from yanf import frontmatter
from yanf.errors import YanfFail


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


if __name__ == "__main__":
    unittest.main()
