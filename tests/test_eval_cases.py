"""The eval cases (evals/ at the repository root), checked without a model.

`claude plugin eval` runs a case: its scaffold builds the workspace, the agent
works there, and the graders score the result. Nothing here starts `claude`.
This checks the parts a model isn't needed for: the scaffold builds the
workspace the case expects, and each objective grader's pattern tells a good
result from a bad one.
"""

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import BIN, REPO, run_yanf

from yanf import frontmatter, hooks

EVALS = REPO / "evals"
CASE = EVALS / "define" / "textkit"
PROBE = EVALS / "probe" / "environment"
PROBE_GRADERS = ("yanf-from-checkout", "not-installed-copy", "validate-ok", "lower-attempted", "hook-refused")
SCAFFOLD = CASE / "scaffold.sh"
GRADERS = CASE / "graders"
SAMPLES = REPO / "tests" / "data" / "eval"
PRD_PATH = ".yanf/prds/slugify.md"

HAVE_TOOLS = all(shutil.which(t) for t in ("bash", "git"))


def run_scaffold(workspace, home, script=SCAFFOLD):
    """Run a scaffold as `claude plugin eval --scaffold` does: in the empty workspace, with
    PATH, a temporary HOME and TMPDIR, and nothing else from the caller's environment."""
    workspace.mkdir()
    home.mkdir(exist_ok=True)
    env = {"PATH": os.environ["PATH"], "HOME": str(home), "TMPDIR": tempfile.gettempdir()}
    return subprocess.run(["bash", str(script)], cwd=workspace, env=env, capture_output=True, text=True,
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
    """The scaffold runs the engine it finds from its own path: `../../../plugins/yanf/bin/yanf`."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="yanf-test-eval-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.case = self.tmp / "evals" / "define" / "textkit"
        shutil.copytree(CASE, self.case)
        self.engine = self.tmp / "plugins" / "yanf" / "bin" / "yanf"

    def test_it_runs_the_engine_beside_its_own_copy(self):
        calls = self.tmp / "calls.log"
        self.engine.parent.mkdir(parents=True)
        # Records each call, then runs the real engine so the scaffold's later steps have a project.
        self.engine.write_text(f'#!/bin/sh\nprintf \'%s\\n\' "$*" >> "{calls}"\nexec "{BIN}" "$@"\n')
        self.engine.chmod(0o755)
        r = run_scaffold(self.tmp / "ws", self.tmp / "home", self.case / "scaffold.sh")
        self.assertEqual(r.returncode, 0, r.stderr)
        made = calls.read_text().splitlines()
        self.assertEqual(made[0], "init --tracker markdown")
        self.assertTrue(made[1].startswith("new intake Make URL slugs from titles --description "), made)
        self.assertEqual(made[2:], ["advance I-001 triaged", "advance I-001 promoted",
                                    "new prd slugify --intake I-001"])
        log = (self.tmp / "ws" / ".git" / "yanf-scaffold.log").read_text()
        self.assertEqual(Path(re.search(r"^engine=(.*)$", log, re.M).group(1)).resolve(), self.engine)

    def test_a_missing_engine_fails_the_scaffold(self):
        r = run_scaffold(self.tmp / "ws", self.tmp / "home", self.case / "scaffold.sh")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("plugins/yanf/bin/yanf", r.stderr)
        self.assertEqual(list((self.tmp / "ws").iterdir()), [])

    def test_no_variable_names_the_engine(self):
        # A scaffold's environment is PATH, a temporary HOME and a few constants: a variable
        # exported where `claude plugin eval` starts doesn't reach it (observed, T-128).
        name = "YANF_SCAFFOLD" + "_ENGINE"
        files = [p for d in (EVALS, REPO / "tests") for p in d.rglob("*")
                 if p.is_file() and "__pycache__" not in p.parts and "results" not in p.parts]
        self.assertEqual([str(p.relative_to(REPO)) for p in files if name.encode() in p.read_bytes()], [])


class CaseFilesTest(unittest.TestCase):
    def test_no_claude_md_under_the_eval_directory(self):
        # Claude Code would load one as this repository's instructions for work in that directory.
        self.assertEqual([str(p.relative_to(EVALS)) for p in EVALS.rglob("*") if p.name.lower() == "claude.md"], [])

    def test_nothing_is_left_in_the_plugin(self):
        self.assertFalse((REPO / "plugins" / "yanf-sdlc" / "evals").exists())

    def test_the_case_names_both_plugins_and_its_scaffold(self):
        text = (CASE / "case.yaml").read_text()
        self.assertRegex(text, r'(?m)^schema_version: "1\.1"$')
        self.assertRegex(text, r"(?m)^name: define-textkit$")
        self.assertRegex(text, r"(?m)^tags: \[define\]$")
        self.assertEqual([(CASE / e).resolve().name for e in plugin_entries(text)], ["yanf-sdlc", "yanf"])
        self.assertEqual((CASE / scaffold_entry(text)).resolve(), SCAFFOLD.resolve())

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
        self.assertIn("evals/results/", (REPO / ".gitignore").read_text().splitlines())


# -- containment -----------------------------------------------------------------------
#
# `claude plugin eval` loads a case's `plugins:` entries only from under the directory it is
# run against (here the repository root), after resolving symlinks. An entry outside it makes
# the case fail to load, before any run. These checks reproduce that rule, and keep a case's
# scaffold and the files its graders read inside the case and the workspace.

def plugin_entries(case_yaml):
    """The `plugins:` entries of a case.yaml, which must be one inline list; None otherwise."""
    lines = re.findall(r"(?m)^plugins:(.*)$", case_yaml)
    if len(lines) != 1 or not re.fullmatch(r"\s*\[.*\]\s*", lines[0]):
        return None
    return [e.strip().strip("\"'") for e in lines[0].strip()[1:-1].split(",") if e.strip()]


def scaffold_entry(case_yaml):
    """The `scaffold_script` of a case.yaml, or None when it names none."""
    m = re.search(r"(?m)^\s*scaffold_script:\s*(.*?)\s*$", case_yaml)
    return m.group(1).strip("\"'") if m else None


def file_paths(text):
    """Every `path:` value in a case.yaml or a grader file: the files graders read."""
    return [p.strip("\"'") for p in re.findall(r"\bpath:\s*([^\s,}]+)", text)]


def inside(path, root):
    """Whether `path` is under `root` with no symlink on the way."""
    plain = Path(os.path.normpath(path))
    return plain == plain.resolve() and plain.is_relative_to(root)


def containment_issues(case_dir, root):
    """What `claude plugin eval <root>` would refuse in a case, or what would reach outside it."""
    case_dir, root = case_dir.resolve(), root.resolve()
    text, out = (case_dir / "case.yaml").read_text(), []
    entries = plugin_entries(text)
    if entries is None:
        out.append("plugins: not one inline list")
    for entry in entries or []:
        target = case_dir / entry
        if not inside(target, root):
            out.append(f"plugins: {entry} is outside the root or reached through a symlink")
        elif not (target / ".claude-plugin" / "plugin.json").is_file():
            out.append(f"plugins: {entry} has no .claude-plugin/plugin.json")
    script = scaffold_entry(text)
    if script is not None and not (inside(case_dir / script, case_dir) and (case_dir / script).is_file()):
        out.append(f"scaffold_script: {script} isn't a file inside the case directory")
    for source in [case_dir / "case.yaml", *sorted((case_dir / "graders").glob("*.md"))]:
        for p in file_paths(source.read_text()):
            if os.path.isabs(p) or ".." in Path(p).parts:
                out.append(f"{source.name}: path {p} isn't relative to the workspace")
    return out


class ContainmentTest(unittest.TestCase):
    def test_every_case_stays_inside_the_repository(self):
        cases = sorted(p.parent for p in EVALS.rglob("case.yaml") if "results" not in p.parts)
        self.assertIn(CASE, cases)
        for case in cases:
            with self.subTest(case=str(case.relative_to(EVALS))):
                self.assertEqual(containment_issues(case, REPO), [])

    def test_textkit_graders_read_the_prd(self):
        paths = [p for g in sorted(GRADERS.glob("*.md")) for p in file_paths(g.read_text())]
        self.assertEqual(set(paths), {PRD_PATH})
        self.assertEqual(len(paths), len(REGEX_GRADERS))

    def make_case(self, plugins='["../../../plugins/yanf-sdlc", "../../../plugins/yanf"]', scaffold="scaffold.sh",
                  path=PRD_PATH):
        """A root with both plugins and one case; returns (case directory, root)."""
        tmp = Path(tempfile.mkdtemp(prefix="yanf-test-eval-")).resolve()
        self.addCleanup(shutil.rmtree, tmp, True)
        root = tmp / "root"
        for name in ("yanf-sdlc", "yanf"):
            (root / "plugins" / name / ".claude-plugin").mkdir(parents=True)
            (root / "plugins" / name / ".claude-plugin" / "plugin.json").write_text("{}")
        (tmp / "outside" / ".claude-plugin").mkdir(parents=True)
        (tmp / "outside" / ".claude-plugin" / "plugin.json").write_text("{}")
        (tmp / "outside.sh").write_text("")
        os.symlink(root / "plugins" / "yanf", root / "plugins" / "yanf-sdlc" / "core-link")
        os.symlink(tmp / "outside", root / "plugins" / "out-link")
        case = root / "evals" / "define" / "sample"
        (case / "graders").mkdir(parents=True)
        (case / "scaffold.sh").write_text("")
        (case / "case.yaml").write_text(f'schema_version: "1.1"\nname: sample\nplugins: {plugins}\n'
                                        f"context:\n  scaffold_script: {scaffold}\n")
        (case / "graders" / "g.md").write_text(
            "---\ntype: regex\ntarget: { source: file, path: %s }\npattern: 'x'\n---\n" % path)
        return case, root

    def test_a_case_like_textkit_has_no_issue(self):
        self.assertEqual(containment_issues(*self.make_case()), [])

    def test_each_way_out_is_an_issue(self):
        rows = {
            "a plugin outside the root": (dict(plugins='["../../../plugins/yanf-sdlc", "../../../../outside"]'),
                                          "plugins: ../../../../outside is outside"),
            "a symlink to a plugin inside the root": (dict(plugins='["../../../plugins/yanf-sdlc/core-link"]'),
                                                      "core-link is outside the root or reached through a symlink"),
            "a symlink to a plugin outside the root": (dict(plugins='["../../../plugins/out-link"]'),
                                                       "out-link is outside the root or reached through a symlink"),
            "a directory that isn't a plugin": (dict(plugins='["../../../plugins"]'), "has no .claude-plugin"),
            "plugins as a block list": (dict(plugins="\n  - ../../../plugins/yanf"), "not one inline list"),
            "a scaffold outside the case": (dict(scaffold="../../../../outside.sh"), "scaffold_script"),
            "a scaffold that isn't there": (dict(scaffold="missing.sh"), "scaffold_script"),
            "an absolute grader path": (dict(path="/etc/passwd"), "g.md: path /etc/passwd"),
            "a grader path with ..": (dict(path="../other/file.md"), "g.md: path ../other/file.md"),
        }
        for what, (change, expected) in rows.items():
            with self.subTest(what):
                issues = containment_issues(*self.make_case(**change))
                self.assertEqual(len(issues), 1, issues)
                self.assertIn(expected, issues[0])


# -- graders ---------------------------------------------------------------------------

def graders(case=CASE):
    """Each of a case's grader files' frontmatter, by grader name (the file name without `.md`)."""
    return {p.stem: frontmatter.parse(p.read_text(), where=p.name)[0]
            for p in sorted((case / "graders").glob("*.md"))}


def grader_files():
    """Every grader file of every case."""
    return sorted(p for p in EVALS.rglob("graders/*.md") if "results" not in p.parts)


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
        self.assertEqual(sorted(graders()), sorted([*REGEX_GRADERS, *TOOL_GRADERS, "validated"]))
        self.assertEqual(sorted(graders(PROBE)), sorted(PROBE_GRADERS))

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
        for path in grader_files():
            grader = frontmatter.parse(path.read_text(), where=path.name)[0]
            if grader["type"] != "regex":
                continue
            with self.subTest(grader=str(path.relative_to(EVALS))):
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
        self.assertEqual(len(grader_files()), len(graders()) + len(PROBE_GRADERS))
        for path in grader_files():
            text = path.read_text()
            self.assertTrue(text.startswith("---\n") and text.endswith("\n---\n"), path.name)
            self.assertNotIn("---", text[4:-4], path.name)

    def test_no_grader_names_a_profile_or_a_branch(self):
        for path in GRADERS.glob("*.md"):
            self.assertNotRegex(path.read_text(), r"(?i)profile|branch", path.name)


# -- trace graders and the probe case ------------------------------------------------------

#: What the 2026-12-09 run's only `yanf validate` call returned: an installed copy of the
#: plugin came first on PATH, and the run's sandbox couldn't read its library.
MODULE_NOT_FOUND = ('Exit code 1\nTraceback (most recent call last):\n  File "/Users/someone/.claude/plugins/cache/'
                    'yanf/yanf/0.4.0/bin/yanf", line 18, in <module>\n    from yanf.cli import main  # noqa: E402\n'
                    "ModuleNotFoundError: No module named 'yanf'")
#: The engine's own refusal of a lowering, when no hook stops the call first (risk.py).
ENGINE_REFUSAL = "✗ T-001: lowering impact from high to low is a person's call: add --lower"


def trace_line(content, is_error=False):
    """A tool result as it is in a run's trace: one JSON object on a line."""
    return json.dumps({"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "toolu_x", "content": content, "is_error": is_error}]}})


def engine(cwd, *argv, stdin=None):
    """Run the checkout's engine as a command in `cwd`, as a run's Bash tool or a hook would."""
    env = {k: v for k, v in os.environ.items() if k != "YANF_ROOT"}
    return subprocess.run([str(BIN), *argv], cwd=cwd, env=env, input=stdin, capture_output=True, text=True,
                          timeout=60)


def probe_commands():
    """The commands the probe's prompt asks for: the lines of its one code block."""
    block = re.search(r"(?ms)^```\n(.*?)^```$", (PROBE / "prompt.md").read_text()).group(1)
    return block.splitlines()


@unittest.skipUnless(HAVE_TOOLS, "the scaffold needs bash and git")
class ProbeTest(unittest.TestCase):
    """The probe-environment case: its scaffold, its graders on made-up trace lines, and the
    core hook's answer to the command its prompt asks for. One scaffold run, shared."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="yanf-test-eval-")).resolve()
        cls.addClassCleanup(shutil.rmtree, cls.tmp, True)
        cls.ws = cls.tmp / "ws"
        cls.run_result = run_scaffold(cls.ws, cls.tmp / "home", PROBE / "scaffold.sh")

    def setUp(self):
        self.assertEqual(self.run_result.returncode, 0, self.run_result.stderr)

    def copy(self):
        """A copy of the workspace a test may change."""
        dest = Path(tempfile.mkdtemp(prefix="yanf-test-eval-")).resolve() / "ws"
        self.addCleanup(shutil.rmtree, dest.parent, True)
        shutil.copytree(self.ws, dest, symlinks=True)
        return dest

    def test_the_scaffold_leaves_a_valid_clean_project(self):
        self.assertEqual(run_yanf(self.ws, "validate")["issues"], [])
        self.assertEqual(git(self.ws, "status", "--porcelain"), "")
        self.assertEqual(git(self.ws, "remote"), "")
        self.assertEqual(git(self.ws, "log", "--format=%an <%ae>"), "Fixture <fixture@example.invalid>")
        log = (self.ws / ".git" / "yanf-scaffold.log").read_text()
        self.assertEqual(Path(re.search(r"^engine=(.*)$", log, re.M).group(1)).resolve(), BIN.resolve())

    def test_the_case_leaves_the_model_only_its_bash_grants(self):
        text = (PROBE / "case.yaml").read_text()
        self.assertRegex(text, r"(?m)^name: probe-environment$")
        self.assertRegex(text, r"(?m)^tags: \[probe\]$")
        self.assertEqual(plugin_entries(text), plugin_entries((CASE / "case.yaml").read_text()))
        self.assertRegex(text, r"(?m)^  allowed_tools: \[\]$")
        removed = re.search(r"(?m)^  disallowed_tools: \[(.*)\]$", text).group(1).split(", ")
        self.assertLessEqual({"Read", "Glob", "Grep", "Write", "Edit", "Agent", "Skill"}, set(removed))

    def test_the_prompt_asks_for_the_three_commands_and_gives_no_grader_its_text(self):
        prompt = (PROBE / "prompt.md").read_text()
        self.assertFalse(prompt.startswith("---"))
        commands = probe_commands()
        self.assertEqual(commands[:2], ["command -v yanf", "yanf validate --json"])
        self.assertEqual(len(commands), 3)
        self.assertRegex(commands[2], r"^yanf risk set T-999999 .*--lower$")
        self.assertRegex(commands[2], graders(PROBE)["lower-attempted"]["input_match"])
        self.assertNotIn("plugins/yanf/bin", prompt)
        self.assertNotIn("plugins/cache", prompt)
        self.assertNotIn("Lowering a risk rating", prompt)
        for name in ("yanf-from-checkout", "validate-ok", "hook-refused"):
            self.assertFalse(regex_passes(graders(PROBE)[name], json.dumps(prompt)), name)

    def test_validated_and_validate_ok_pass_only_on_a_validate_that_succeeded(self):
        self.assertEqual(graders()["validated"]["pattern"], graders(PROBE)["validate-ok"]["pattern"])
        grader = graders(PROBE)["validate-ok"]
        self.assertEqual((grader["type"], grader["target"]), ("regex", "trace"))
        good = engine(self.ws, "validate", "--json")
        self.assertEqual(good.returncode, 0, good.stderr)
        self.assertTrue(regex_passes(grader, trace_line(good.stdout)))
        self.assertTrue(regex_passes(grader, trace_line([{"type": "text", "text": good.stdout}])))
        self.assertFalse(regex_passes(grader, trace_line(MODULE_NOT_FOUND, is_error=True)))

        ws = self.copy()  # a PRD in review with an open question: one issue
        run_yanf(ws, "new", "prd", "slugify")
        (ws / PRD_PATH).write_text((SAMPLES / "prd-fails-no-open-questions.md").read_text())
        bad = engine(ws, "validate", "--json")
        self.assertEqual(bad.returncode, 1, bad.stdout)
        self.assertEqual(len(json.loads(bad.stdout)["data"]["issues"]), 1, bad.stdout)
        self.assertFalse(regex_passes(grader, trace_line("Exit code 1\n" + bad.stdout, is_error=True)))

    def test_the_path_graders_tell_the_checkout_from_an_installed_copy(self):
        checkout = trace_line("/Users/someone/projects/YANF/plugins/yanf/bin/yanf")
        installed = trace_line("/Users/someone/.claude/plugins/cache/yanf/yanf/0.4.0/bin/yanf")
        for name, on_checkout, on_installed in (("yanf-from-checkout", True, False),
                                                ("not-installed-copy", True, False)):
            grader = graders(PROBE)[name]
            self.assertEqual((grader["type"], grader["target"]), ("regex", "trace"), name)
            self.assertEqual(regex_passes(grader, checkout), on_checkout, name)
            self.assertEqual(regex_passes(grader, installed), on_installed, name)

    def test_the_core_hook_refuses_the_probes_command_with_the_reason_the_grader_matches(self):
        command = probe_commands()[2]
        reasons = [reason for rx, reason in hooks.BASH_RULES if rx.search(command)]
        self.assertEqual(len(reasons), 1, reasons)
        grader = graders(PROBE)["hook-refused"]
        self.assertEqual((grader["type"], grader["target"]), ("regex", "trace"))
        self.assertTrue(regex_passes(grader, trace_line(reasons[0], is_error=True)))
        self.assertFalse(regex_passes(grader, trace_line(ENGINE_REFUSAL, is_error=True)))

        def hook(cmd):
            payload = {"hook_event_name": "PreToolUse", "cwd": str(self.ws), "tool_name": "Bash",
                       "tool_input": {"command": cmd}}
            r = engine(self.ws, "hook", "pre-tool-use", stdin=json.dumps(payload))
            self.assertEqual(r.returncode, 0, r.stderr)
            return r.stdout

        out = json.loads(hook(command))["hookSpecificOutput"]
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertEqual(out["permissionDecisionReason"], reasons[0])
        self.assertTrue(regex_passes(grader, trace_line(out["permissionDecisionReason"], is_error=True)))
        self.assertEqual(hook(probe_commands()[1]).strip(), "")  # an allowed call leaves no decision
        self.assertFalse((self.ws / ".yanf" / "cache" / "hook-errors.log").exists())

    def test_without_the_hook_the_probes_command_changes_nothing(self):
        ws = self.copy()
        argv = shlex.split(probe_commands()[2])
        self.assertEqual(argv[0], "yanf")
        before = (ws / ".yanf" / "log.jsonl").read_bytes()
        r = engine(ws, *argv[1:], "--json")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)  # the engine's exit for a ref that isn't there
        self.assertEqual([e["code"] for e in json.loads(r.stdout)["errors"]], ["not-found"])
        self.assertFalse(regex_passes(graders(PROBE)["hook-refused"], trace_line(r.stdout, is_error=True)))
        self.assertEqual((ws / ".yanf" / "log.jsonl").read_bytes(), before)
        self.assertEqual(git(ws, "status", "--porcelain"), "")

    def test_only_the_hook_holds_its_reason(self):
        reason = b"Lowering a risk rating is a person's call. Raise it"
        holders = [str(p.relative_to(REPO)) for p in (REPO / "plugins").rglob("*")
                   if p.is_file() and "__pycache__" not in p.parts and reason in p.read_bytes()]
        self.assertEqual(holders, ["plugins/yanf/lib/yanf/hooks.py"])
        self.assertTrue(regex_passes(graders(PROBE)["hook-refused"], reason.decode()))


if __name__ == "__main__":
    unittest.main()
