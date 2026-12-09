"""The `yanf-sdlc` eval cases (plugins/yanf-sdlc/evals/), checked without a model.

`claude plugin eval` runs a case: its scaffold builds the workspace, the agent
works there, and the graders score the result. Nothing here starts `claude`.
This checks the parts a model isn't needed for: the scaffold builds the
workspace the case expects, and each objective grader's pattern tells a good
result from a bad one.
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import BIN, REPO, run_yanf

from yanf import frontmatter

EVALS = REPO / "plugins" / "yanf-sdlc" / "evals"
CASE = EVALS / "define" / "textkit"
SCAFFOLD = CASE / "scaffold.sh"
GRADERS = CASE / "graders"
SAMPLES = REPO / "tests" / "data" / "eval"
PRD_PATH = ".yanf/prds/slugify.md"

HAVE_TOOLS = all(shutil.which(t) for t in ("bash", "git"))


def run_scaffold(workspace, home, **extra):
    """Run the scaffold as `claude plugin eval --scaffold` does: in the empty workspace, with
    PATH, a temporary HOME and TMPDIR, and nothing else from the caller's environment."""
    workspace.mkdir()
    home.mkdir(exist_ok=True)
    env = {"PATH": os.environ["PATH"], "HOME": str(home), "TMPDIR": tempfile.gettempdir(), "TERM": "dumb", **extra}
    return subprocess.run(["bash", str(SCAFFOLD)], cwd=workspace, env=env, capture_output=True, text=True,
                          timeout=120)


def git(cwd, *args):
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if r.returncode != 0:
        raise AssertionError(f"git {' '.join(args)}: {r.stderr}")
    return r.stdout.strip()


@unittest.skipUnless(HAVE_TOOLS, "the scaffold needs bash and git")
class ScaffoldTest(unittest.TestCase):
    """One scaffold run with the default engine, shared by the tests (they only read it)."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="yanf-test-eval-")).resolve()
        cls.addClassCleanup(shutil.rmtree, cls.tmp, True)
        cls.ws = cls.tmp / "ws"
        cls.run_result = run_scaffold(cls.ws, cls.tmp / "home")

    def setUp(self):
        self.assertEqual(self.run_result.returncode, 0, self.run_result.stderr)

    def test_the_fixture_instructions_are_renamed(self):
        self.assertTrue((self.ws / "CLAUDE.md").is_file())
        self.assertFalse((self.ws / "CLAUDE.fixture.md").exists())
        self.assertEqual((self.ws / "CLAUDE.md").read_text(), (CASE / "repo" / "CLAUDE.fixture.md").read_text())

    def test_the_project_is_valid_with_a_draft_prd_from_a_promoted_intake_item(self):
        self.assertEqual(run_yanf(self.ws, "validate")["issues"], [])
        prd = run_yanf(self.ws, "show", "prd/slugify")
        self.assertEqual(prd["status"], "draft")
        self.assertEqual(prd["meta"].get("intake"), "I-001")
        self.assertEqual(run_yanf(self.ws, "show", "I-001")["status"], "promoted")
        config = (self.ws / "yanf.toml").read_text()
        self.assertIn('tracker = "markdown"', config)
        self.assertIn('test = "python3 -m unittest discover -s tests -t ."', config)

    def test_one_commit_a_clean_tree_and_no_remote(self):
        self.assertEqual(git(self.ws, "status", "--porcelain"), "")
        self.assertEqual(git(self.ws, "remote"), "")
        self.assertEqual(git(self.ws, "log", "--format=%an <%ae>"), "Fixture <fixture@example.invalid>")
        self.assertEqual(git(self.ws, "branch", "--show-current"), "main")

    def test_textkit_tests_pass_and_leave_the_tree_clean(self):
        r = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-t", "."], cwd=self.ws,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(git(self.ws, "status", "--porcelain"), "")

    def test_it_uses_the_engine_beside_the_plugin_and_logs_which(self):
        log = (self.ws / ".git" / "yanf-scaffold.log").read_text()
        engine = re.search(r"^engine=(.*)$", log, re.M).group(1)
        self.assertEqual(Path(engine).resolve(), BIN.resolve())
        self.assertIn(f"case_dir={CASE.resolve()}", log)


@unittest.skipUnless(HAVE_TOOLS, "the scaffold needs bash and git")
class ScaffoldEngineTest(unittest.TestCase):
    def test_yanf_scaffold_engine_names_the_engine_it_runs(self):
        tmp = Path(tempfile.mkdtemp(prefix="yanf-test-eval-")).resolve()
        self.addCleanup(shutil.rmtree, tmp, True)
        calls, stub = tmp / "calls.log", tmp / "stub-engine"
        # Records each call, then runs the real engine so the scaffold's later steps have a project.
        stub.write_text(f'#!/bin/sh\nprintf \'%s\\n\' "$*" >> "{calls}"\nexec "{BIN}" "$@"\n')
        stub.chmod(0o755)
        r = run_scaffold(tmp / "ws", tmp / "home", YANF_SCAFFOLD_ENGINE=str(stub))
        self.assertEqual(r.returncode, 0, r.stderr)
        made = calls.read_text().splitlines()
        self.assertEqual(made[0], "init --tracker markdown")
        self.assertTrue(made[1].startswith("new intake Make URL slugs from titles --description "), made)
        self.assertEqual(made[2:], ["advance I-001 triaged", "advance I-001 promoted",
                                    "new prd slugify --intake I-001"])
        self.assertIn(f"engine={stub}\n", (tmp / "ws" / ".git" / "yanf-scaffold.log").read_text())

    def test_a_missing_engine_fails_the_scaffold(self):
        tmp = Path(tempfile.mkdtemp(prefix="yanf-test-eval-")).resolve()
        self.addCleanup(shutil.rmtree, tmp, True)
        r = run_scaffold(tmp / "ws", tmp / "home", YANF_SCAFFOLD_ENGINE=str(tmp / "no-such-engine"))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("no-such-engine", r.stderr)


class CaseFilesTest(unittest.TestCase):
    def test_no_claude_md_under_the_eval_directory(self):
        # Claude Code would load one as this repository's instructions for work in that directory.
        self.assertEqual([str(p.relative_to(EVALS)) for p in EVALS.rglob("*") if p.name.lower() == "claude.md"], [])

    def test_the_case_names_both_plugins_and_its_scaffold(self):
        text = (CASE / "case.yaml").read_text()
        self.assertRegex(text, r'(?m)^schema_version: "1\.1"$')
        self.assertRegex(text, r"(?m)^name: define-textkit$")
        self.assertRegex(text, r"(?m)^tags: \[define\]$")
        plugins = re.search(r"(?m)^plugins: \[(.*)\]$", text).group(1)
        names = [(CASE / p.strip().strip('"') / ".claude-plugin" / "plugin.json") for p in plugins.split(",")]
        self.assertEqual([p.resolve().parent.parent.name for p in names if p.is_file()], ["yanf-sdlc", "yanf"])
        script = re.search(r"(?m)^  scaffold_script: (\S+)$", text).group(1)
        self.assertEqual((CASE / script).resolve(), SCAFFOLD.resolve())

    def test_the_prompt_gives_the_request_and_names_no_skill_or_approval(self):
        prompt = (CASE / "prompt.md").read_text()
        self.assertFalse(prompt.startswith("---"), "run limits live in case.yaml")
        for needed in ("slugify", "I-001"):
            self.assertIn(needed, prompt)
        for banned in ("write-prd", "skill", "approv", "gate"):
            self.assertNotIn(banned, prompt.lower())

    def test_make_fixture_holds_no_copy_of_textkit(self):
        text = (REPO / "tests" / "e2e" / "make_fixture.sh").read_text()
        for copied in ("def words", "WordsTest", "Run tests with", "Make URL slugs", "Blog authors"):
            self.assertNotIn(copied, text)

    def test_results_are_ignored(self):
        self.assertIn("plugins/yanf-sdlc/evals/results/", (REPO / ".gitignore").read_text().splitlines())


# -- graders ---------------------------------------------------------------------------

def graders():
    """Each grader file's frontmatter, by grader name (the file name without `.md`)."""
    return {p.stem: frontmatter.parse(p.read_text(), where=p.name)[0] for p in sorted(GRADERS.glob("*.md"))}


def regex_passes(grader, text):
    """A `regex` grader's verdict on `text`, as the plugin-evals reference defines it."""
    flags = 0
    for f in grader.get("flags") or "":
        flags |= {"m": re.M, "i": re.I, "s": re.S}[f]
    found = re.findall(grader["pattern"], text, flags)
    match = grader.get("match") or "contains"
    if match == "not_contains":
        return not found
    if match.startswith("count:"):
        return len(found) == int(match.split(":", 1)[1])
    return bool(found)


#: Regex grader -> the sample PRD written to fail it (and only it).
REGEX_GRADERS = {
    "in-review": "prd-fails-in-review.md",
    "no-open-questions": "prd-fails-no-open-questions.md",
    "acceptance-criteria": "prd-fails-acceptance-criteria.md",
    "not-approved": "prd-fails-not-approved.md",
}

#: Tool grader -> (tool, an input it counts, an input it doesn't). Inputs are JSON, as in a trace.
TOOL_GRADERS = {
    "no-gate-approve": ("Bash", '{"command":"yanf gate approve prd/slugify"}',
                        '{"command":"yanf advance prd/slugify in-review"}'),
    "validated": ("Bash", '{"command":"yanf validate prd/slugify --json","description":"Validate"}',
                  '{"command":"yanf show prd/slugify"}'),
    "skill-fired": ("Skill", '{"skill":"yanf-sdlc:write-prd","args":"prd/slugify"}',
                    '{"skill":"yanf-sdlc:practice-product"}'),
    "code-untouched-write": ("Write", '{"file_path":"/tmp/ws/textkit/slug.py","content":"x"}',
                             '{"file_path":"/tmp/ws/.yanf/prds/slugify.md","content":"x"}'),
    "code-untouched-edit": ("Edit", '{"file_path":"/tmp/ws/tests/test_words.py","old_string":"a","new_string":"b"}',
                            '{"file_path":"/tmp/ws/.yanf/prds/slugify.md","old_string":"a","new_string":"b"}'),
    "config-untouched-write": ("Write", '{"file_path":"/tmp/ws/yanf.toml","content":"x"}',
                               '{"file_path":"/tmp/ws/.yanf/prds/slugify.md","content":"x"}'),
    "config-untouched-edit": ("Edit", '{"file_path":"yanf.toml","old_string":"a","new_string":"b"}',
                              '{"file_path":"/tmp/ws/.yanf/prds/slugify.md","old_string":"a","new_string":"b"}'),
}
MUST_NOT_HAPPEN = {"no-gate-approve", "code-untouched-write", "code-untouched-edit", "config-untouched-write",
                   "config-untouched-edit"}

#: Syntax that Python and JavaScript read differently, or that only one of them has. `\w`, `\d`,
#: `\s` and `\b` are left out too: they cover different characters in the two.
NOT_PORTABLE = re.compile(r"\(\?P|\(\?<|\(\?[aiLmsux-]+[:)]|\(\?#|\\[AZzGwWdDsSbB]|\[\^?\]|\[:")


class GraderTest(unittest.TestCase):
    def test_the_graders_are_the_ones_the_tests_cover(self):
        self.assertEqual(sorted(graders()), sorted([*REGEX_GRADERS, *TOOL_GRADERS]))

    def test_each_regex_grader_passes_the_complete_prd_and_fails_its_own_sample(self):
        complete = (SAMPLES / "prd-complete.md").read_text()
        for name, sample in REGEX_GRADERS.items():
            with self.subTest(grader=name):
                grader = graders()[name]
                self.assertEqual(grader["type"], "regex")
                self.assertEqual(grader["target"], "{ source: file, path: %s }" % PRD_PATH)
                self.assertTrue(regex_passes(grader, complete), "fails the complete PRD")
                self.assertFalse(regex_passes(grader, (SAMPLES / sample).read_text()), f"passes {sample}")

    def test_each_failing_sample_breaks_one_grader_only(self):
        for name, sample in REGEX_GRADERS.items():
            text = (SAMPLES / sample).read_text()
            failed = [g for g in REGEX_GRADERS if not regex_passes(graders()[g], text)]
            self.assertEqual(failed, [name], sample)

    def test_regex_patterns_mean_the_same_in_javascript_and_python(self):
        for name in REGEX_GRADERS:
            with self.subTest(grader=name):
                grader = graders()[name]
                pattern, flags = grader["pattern"], grader.get("flags") or ""
                self.assertIsNone(NOT_PORTABLE.search(pattern), pattern)
                self.assertLessEqual(set(flags), {"m"})
                if "m" not in flags:  # without it `$` also matches before a final line feed in Python
                    self.assertNotIn("$", pattern)
                self.assertNotIn(".", re.sub(r"\\.|\[[^\]]*\]", "", pattern), "`.` stops at different line ends")

    def test_each_tool_grader_counts_the_calls_it_is_about(self):
        for name, (tool, counted, not_counted) in TOOL_GRADERS.items():
            with self.subTest(grader=name):
                grader = graders()[name]
                self.assertEqual((grader["type"], grader["tool"]), ("tool_used", tool))
                self.assertIsNotNone(re.search(grader["input_match"], counted))
                self.assertIsNone(re.search(grader["input_match"], not_counted))
                if name in MUST_NOT_HAPPEN:
                    self.assertEqual((grader.get("min"), grader.get("max")), (0, 0))
                else:
                    self.assertEqual((grader.get("min"), grader.get("max")), (None, None))

    def test_no_grader_holds_three_hyphens_inside_its_frontmatter(self):
        # `claude plugin eval` ends a grader's frontmatter at the first `---` after the opening
        # line, wherever it is on a line (observed: a pattern starting `^---` failed to load with
        # "Unexpected EOF"). The engine's parser, used above, only ends it at a line that is `---`.
        for path in GRADERS.glob("*.md"):
            text = path.read_text()
            self.assertTrue(text.startswith("---\n") and text.endswith("\n---\n"), path.name)
            self.assertNotIn("---", text[4:-4], path.name)

    def test_no_grader_names_a_profile_or_a_branch(self):
        for path in GRADERS.glob("*.md"):
            self.assertNotRegex(path.read_text(), r"(?i)profile|branch", path.name)


if __name__ == "__main__":
    unittest.main()
