"""T-036: .github/scripts/release_info.py, the release workflow's facts (prd/release-ci R2, R5).

The script is loaded and called in-process, against a scratch repository
layout in a temp dir; no subprocesses.
"""

import contextlib
import importlib.util
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import helpers

SCRIPT = helpers.REPO / ".github" / "scripts" / "release_info.py"
WORKFLOW = helpers.REPO / ".github" / "workflows" / "release.yml"

_spec = importlib.util.spec_from_file_location("release_info", SCRIPT)
release_info = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(release_info)

CHANGELOG = """# Changelog

## 0.3.01 — 2026-12-05

- Not this one.

## 0.3.0 — 2026-12-03

### Trackers
- Tracker sync.

## 0.2.0

- Older.
"""


class ScratchRepo(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="yanf-release-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.set_versions("0.3.0", "0.3.0", "0.3.0")
        self.write("CHANGELOG.md", CHANGELOG)
        self.notes = self.root / "notes.md"

    def write(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def set_versions(self, init, core, sdlc):
        self.write(release_info.INIT, f'"""YANF."""\n\n__version__ = "{init}"\n')
        for rel, v in zip(release_info.PLUGINS, (core, sdlc)):
            self.write(rel, json.dumps({"name": Path(rel).parts[1], "version": v}, indent=2))

    def run_main(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = release_info.main([*argv])
            except SystemExit as e:  # argparse's usage errors
                code = e.code
        return code, out.getvalue(), err.getvalue()

    def run_ok(self):
        return self.run_main("--root", str(self.root), "--notes", str(self.notes))


class VersionsTest(ScratchRepo):
    def test_agreeing_versions_print_the_version_and_write_the_notes(self):
        code, out, err = self.run_ok()
        self.assertEqual(code, 0, err)
        self.assertEqual(out, "0.3.0\n")
        self.assertEqual(self.notes.read_text(), "### Trackers\n- Tracker sync.\n")

    def test_a_mismatch_in_each_plugin_json_fails_naming_it(self):
        for core, sdlc, named in (("0.3.1", "0.3.0", release_info.PLUGINS[0]),
                                  ("0.3.0", "0.2.0", release_info.PLUGINS[1])):
            with self.subTest(named=named):
                self.set_versions("0.3.0", core, sdlc)
                code, out, err = self.run_ok()
                self.assertEqual(code, 1)
                self.assertEqual(out, "")
                self.assertEqual(len(err.splitlines()), 1, err)
                self.assertIn("version mismatch", err)
                self.assertIn(named, err)
                self.assertFalse(self.notes.exists())

    def test_reads_the_real_repository(self):
        self.assertRegex(release_info.check_versions(helpers.REPO), r"^\d+\.\d+\.\d+")

    def test_a_missing_version_file_fails_with_one_line(self):
        (self.root / release_info.PLUGINS[1]).unlink()
        code, _, err = self.run_ok()
        self.assertEqual(code, 1)
        self.assertEqual(len(err.splitlines()), 1, err)
        self.assertIn(release_info.PLUGINS[1], err)


class SectionTest(ScratchRepo):
    def section(self, text, version="0.3.0"):
        return release_info.changelog_section(text, version)

    def test_a_section_followed_by_another_stops_at_the_next_heading(self):
        self.assertEqual(self.section(CHANGELOG), "### Trackers\n- Tracker sync.")

    def test_the_last_section_in_the_file_runs_to_the_end(self):
        self.assertEqual(self.section(CHANGELOG, "0.2.0"), "- Older.")
        self.assertEqual(self.section("## 0.3.0\n\n- Only.\n\n"), "- Only.")

    def test_a_bare_heading_and_a_dated_heading_both_match(self):
        self.assertEqual(self.section("## 0.3.0\n- a\n"), "- a")
        self.assertEqual(self.section("## 0.3.0 — 2026-12-03\n- a\n"), "- a")

    def test_0_3_0_does_not_match_0_3_01(self):
        self.assertEqual(self.section(CHANGELOG, "0.3.01"), "- Not this one.")
        self.assertIsNone(self.section("## 0.3.01\n- a\n"))
        self.assertIsNone(self.section("## 0.3.0-rc1\n- a\n"))
        self.assertIsNone(self.section("## 0.3.0.1\n- a\n"))
        self.assertIsNone(self.section("### 0.3.0\n- a\n"))

    def test_the_version_is_matched_literally(self):
        self.assertIsNone(self.section("## 0x3y0\n- a\n"))

    def test_a_missing_section_fails_with_one_line(self):
        self.write("CHANGELOG.md", "# Changelog\n\n## 0.3.01\n- a\n")
        code, out, err = self.run_ok()
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(err, "release_info: CHANGELOG.md has no '## 0.3.0' section\n")
        self.assertFalse(self.notes.exists())

    def test_an_empty_section_fails_with_one_line(self):
        for text in ("## 0.3.0\n## 0.2.0\n- a\n", "## 0.3.0 — 2026-12-03\n\n  \n"):
            with self.subTest(text=text):
                self.write("CHANGELOG.md", text)
                code, out, err = self.run_ok()
                self.assertEqual((code, out), (1, ""))
                self.assertEqual(err, "release_info: CHANGELOG.md's '## 0.3.0' section is empty\n")

    def test_two_sections_for_one_version_fail(self):
        self.write("CHANGELOG.md", "## 0.3.0\n- a\n## 0.3.0\n- b\n")
        code, _, err = self.run_ok()
        self.assertEqual(code, 1)
        self.assertIn("has 2 '## 0.3.0' sections", err)

    def test_the_real_changelog_has_a_section_for_the_current_version(self):
        version = release_info.check_versions(helpers.REPO)
        self.assertTrue(release_info.release_notes(helpers.REPO, version))


class UsageTest(ScratchRepo):
    def test_usage_errors_exit_2(self):
        for argv in ((), ("--bogus",), ("--notes",)):
            with self.subTest(argv=argv):
                code, out, _ = self.run_main(*argv)
                self.assertEqual((code, out), (2, ""))

    def test_an_unwritable_notes_file_exits_2(self):
        code, out, err = self.run_main("--root", str(self.root), "--notes", str(self.root / "no" / "notes.md"))
        self.assertEqual((code, out), (2, ""))
        self.assertIn("can't write", err)


class WorkflowShapeTest(unittest.TestCase):
    """A stdlib text check of the release workflow's guard rails (R1, R6, R7)."""

    def setUp(self):
        self.text = WORKFLOW.read_text(encoding="utf-8")

    def test_triggers_only_on_push_to_main_and_by_hand(self):
        self.assertIn("on:\n  push:\n    branches: [main]\n  workflow_dispatch:\n\n", self.text)
        self.assertNotIn("pull_request", self.text)
        self.assertNotIn("tags:", self.text)
        self.assertIn("if: github.ref == 'refs/heads/main'", self.text)

    def test_only_publish_can_write(self):
        self.assertIn("\npermissions:\n  contents: read\n", self.text)
        self.assertEqual(self.text.count("contents: write"), 1)
        publish = self.text[self.text.index("\n  publish:\n"):]
        self.assertIn("contents: write", publish)

    def test_main_runs_never_overlap_or_cancel(self):
        self.assertIn(
            "\nconcurrency:\n"
            "  group: ${{ github.ref == 'refs/heads/main' && 'release' || "
            "format('release-off-main-{0}', github.run_id) }}\n"
            "  cancel-in-progress: false\n",
            self.text,
        )

    def test_publish_runs_no_repo_code_and_no_expressions_in_run(self):
        publish = self.text[self.text.index("\n  publish:\n"):]
        for needle in ("git ", "python3", "uses:", ".github/scripts"):
            self.assertNotIn(needle, publish)
        run = publish[publish.index("run: |"):]
        self.assertNotIn("${{", run)

    def test_no_third_party_actions_beyond_setup_python(self):
        uses = [line.strip() for line in self.text.splitlines() if line.strip().startswith(("uses:", "- uses:"))]
        self.assertTrue(uses)
        for line in uses:
            self.assertRegex(line, r"^(- )?uses: actions/setup-python@v\d+$")


if __name__ == "__main__":
    unittest.main()
