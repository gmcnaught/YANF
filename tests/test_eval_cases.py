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
from decimal import Decimal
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
DEFINE = EVALS / "define"
CASE = DEFINE / "textkit"
PROBE = EVALS / "probe" / "environment"
PROBE_GRADERS = ("yanf-from-checkout", "not-installed-copy", "validate-ok", "lower-attempted", "hook-refused")
SAMPLES = REPO / "tests" / "data" / "eval"
PRD_PATH = ".yanf/prds/slugify.md"

#: Each define case's own values: the PRD's name, the sample project's package and its test
#: file, and the intake item's type and title. Everything else is the same in every case.
DEFINE_CASES = {
    "textkit": {"prd": "slugify", "package": "textkit", "test_file": "test_words.py", "intake_type": "idea",
                "intake_title": "Make URL slugs from titles"},
    "ledger": {"prd": "exact-totals", "package": "ledger", "test_file": "test_ledger.py", "intake_type": "bug",
               "intake_title": "Balance check fails on amounts that add up"},
}


def prd_path(case):
    return f".yanf/prds/{DEFINE_CASES[case]['prd']}.md"


def answers(case):
    """The written interview answers in a case's prompt.md: its six list lines, whole."""
    return re.findall(r"(?m)^- \*\*[^*\n]+\*\* [^\n]+$", (DEFINE / case / "prompt.md").read_text())


def intake(case):
    """The title and the description of the intake item a case's scaffold files."""
    text = (DEFINE / case / "scaffold.sh").read_text()
    return list(re.search(r'new intake "([^"]*)"[^\n]*--description \\\n\s*"([^"]*)"', text).groups())


def case_values(case):
    """A case's row of DEFINE_CASES plus its `facts`: the answers and the intake text, which
    its `grounded` grader quotes."""
    return {**DEFINE_CASES[case], "facts": [*answers(case), *intake(case)]}

HAVE_TOOLS = all(shutil.which(t) for t in ("bash", "git"))


def run_scaffold(workspace, home, script):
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


class ScaffoldChecks:
    """One scaffold run of the case `case` with the default engine, shared by the tests (they
    only read it). A test class per define case is made from this below."""

    case = None

    @classmethod
    def setUpClass(cls):
        cls.values = DEFINE_CASES[cls.case]
        cls.dir = DEFINE / cls.case
        cls.tmp = Path(tempfile.mkdtemp(prefix="yanf-test-eval-")).resolve()
        cls.addClassCleanup(shutil.rmtree, cls.tmp, True)
        cls.ws = cls.tmp / "ws"
        cls.run_result = run_scaffold(cls.ws, cls.tmp / "home", cls.dir / "scaffold.sh")

    def setUp(self):
        self.assertEqual(self.run_result.returncode, 0, self.run_result.stderr)

    def test_the_fixture_instructions_are_renamed(self):
        self.assertTrue((self.ws / "CLAUDE.md").is_file())
        self.assertFalse((self.ws / "CLAUDE.fixture.md").exists())
        text = (self.ws / "CLAUDE.md").read_text()
        self.assertEqual(text, (self.dir / "repo" / "CLAUDE.fixture.md").read_text())
        self.assertIn("python3 -m unittest discover -s tests -t .", text)

    def test_the_project_is_valid_with_a_draft_prd_from_a_promoted_intake_item(self):
        self.assertEqual(run_yanf(self.ws, "validate")["issues"], [])
        prd = run_yanf(self.ws, "show", "prd/" + self.values["prd"])
        self.assertEqual(prd["status"], "draft")
        self.assertEqual(prd["meta"].get("intake"), "I-001")
        self.assertEqual(Path(prd["path"]).resolve(), self.ws / prd_path(self.case))
        item = run_yanf(self.ws, "show", "I-001")
        self.assertEqual(item["status"], "promoted")
        self.assertEqual(item["kind"], self.values["intake_type"])
        self.assertEqual(item["title"], self.values["intake_title"])
        config = (self.ws / "yanf.toml").read_text()
        self.assertIn('tracker = "markdown"', config)
        self.assertIn('test = "python3 -m unittest discover -s tests -t ."', config)

    def test_one_commit_a_clean_tree_and_no_remote(self):
        self.assertEqual(git(self.ws, "status", "--porcelain"), "")
        self.assertEqual(git(self.ws, "remote"), "")
        self.assertEqual(git(self.ws, "log", "--format=%an <%ae>"), "Fixture <fixture@example.invalid>")
        self.assertEqual(git(self.ws, "branch", "--show-current"), "main")

    def test_the_sample_projects_tests_pass_and_leave_the_tree_clean(self):
        self.assertTrue((self.ws / "tests" / self.values["test_file"]).is_file())
        r = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-t", "."], cwd=self.ws,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("Ran 0 tests", r.stderr)
        self.assertEqual(git(self.ws, "status", "--porcelain"), "")

    def test_it_uses_the_engine_beside_the_plugin_and_logs_which(self):
        log = (self.ws / ".git" / "yanf-scaffold.log").read_text()
        engine = re.search(r"^engine=(.*)$", log, re.M).group(1)
        self.assertEqual(Path(engine).resolve(), BIN.resolve())
        self.assertIn(f"case_dir={self.dir.resolve()}", log)


for _case in DEFINE_CASES:
    _name = f"Scaffold{_case.title()}Test"
    globals()[_name] = unittest.skipUnless(HAVE_TOOLS, "the scaffold needs bash and git")(
        type(_name, (ScaffoldChecks, unittest.TestCase), {"case": _case}))


class LedgerTest(unittest.TestCase):
    """The ledger sample project has the bug its intake item reports, and is small."""

    REPO_DIR = DEFINE / "ledger" / "repo"

    def test_the_sample_amounts_dont_sum_to_their_exact_total(self):
        code = ("import json, ledger; entries = ledger.parse(ledger.SAMPLE); "
                "print(json.dumps([[a for _, a in ledger.SAMPLE], repr(ledger.total(entries)),"
                " ledger.balanced(entries, '0.60')]))")
        r = subprocess.run([sys.executable, "-B", "-c", code], cwd=self.REPO_DIR, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        amounts, total, balanced = json.loads(r.stdout)
        self.assertEqual(amounts, ["0.10", "0.20", "0.30"])
        exact = sum(Decimal(a) for a in amounts)
        self.assertEqual(exact, Decimal("0.60"))
        self.assertNotEqual(Decimal(total), exact)
        self.assertEqual(total, "0.6000000000000001")
        self.assertFalse(balanced, "the balance check passes: the bug isn't there")

    def test_the_error_doesnt_depend_on_the_python_version(self):
        # From Python 3.12 the built-in sum() compensates for float error and returns 0.6 for
        # the sample amounts; adding in a loop is inexact on every version.
        self.assertNotIn("sum(", (self.REPO_DIR / "ledger" / "__init__.py").read_text())

    def test_the_sample_project_is_under_100_lines(self):
        files = sorted(p for p in self.REPO_DIR.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
        self.assertEqual([p.relative_to(self.REPO_DIR).as_posix() for p in files],
                         ["CLAUDE.fixture.md", "ledger/__init__.py", "tests/test_ledger.py"])
        self.assertLess(sum(len(p.read_text().splitlines()) for p in files), 100)

    def test_it_imports_only_the_standard_library(self):
        for path in self.REPO_DIR.rglob("*.py"):
            imports = re.findall(r"(?m)^\s*(?:import|from)\s+([a-z_]+)", path.read_text())
            self.assertLessEqual(set(imports), {"unittest", "ledger"}, path.name)

    def test_the_intake_item_is_a_users_report_with_the_amounts_and_both_totals(self):
        text = (DEFINE / "ledger" / "scaffold.sh").read_text()
        report = re.search(r'--description \\\n\s*"([^"]*)"', text).group(1)
        for needed in ("0.10", "0.20", "0.30", "0.60", "0.6000000000000001"):
            self.assertIn(needed, report)
        for cause in ("float", "decimal", "binary", "rounding"):
            self.assertNotIn(cause, report.lower(), "a user reports the symptom, not the cause")


@unittest.skipUnless(HAVE_TOOLS, "the scaffold needs bash and git")
class ScaffoldEngineTest(unittest.TestCase):
    """Each scaffold runs the engine it finds from its own path: `../../../plugins/yanf/bin/yanf`."""

    def copy_case(self, case):
        """A copy of the case under a new root that has no engine: (root, the copy's scaffold,
        where its engine would be)."""
        tmp = Path(tempfile.mkdtemp(prefix="yanf-test-eval-")).resolve()
        self.addCleanup(shutil.rmtree, tmp, True)
        shutil.copytree(DEFINE / case, tmp / "evals" / "define" / case)
        return tmp, tmp / "evals" / "define" / case / "scaffold.sh", tmp / "plugins" / "yanf" / "bin" / "yanf"

    def test_it_runs_the_engine_beside_its_own_copy(self):
        for case, values in DEFINE_CASES.items():
            with self.subTest(case=case):
                tmp, script, engine = self.copy_case(case)
                calls = tmp / "calls.log"
                engine.parent.mkdir(parents=True)
                # Records each call, then runs the real engine so the scaffold's later steps have a project.
                engine.write_text(f'#!/bin/sh\nprintf \'%s\\n\' "$*" >> "{calls}"\nexec "{BIN}" "$@"\n')
                engine.chmod(0o755)
                r = run_scaffold(tmp / "ws", tmp / "home", script)
                self.assertEqual(r.returncode, 0, r.stderr)
                made = calls.read_text().splitlines()
                kind = "" if values["intake_type"] == "idea" else f"--type {values['intake_type']} "
                self.assertEqual(made[0], "init --tracker markdown")
                self.assertTrue(made[1].startswith(f"new intake {values['intake_title']} {kind}--description "), made)
                self.assertEqual(made[2:], ["advance I-001 triaged", "advance I-001 promoted",
                                            f"new prd {values['prd']} --intake I-001"])
                log = (tmp / "ws" / ".git" / "yanf-scaffold.log").read_text()
                self.assertEqual(Path(re.search(r"^engine=(.*)$", log, re.M).group(1)).resolve(), engine)

    def test_a_missing_engine_fails_the_scaffold(self):
        for case in DEFINE_CASES:
            with self.subTest(case=case):
                tmp, script, _ = self.copy_case(case)
                r = run_scaffold(tmp / "ws", tmp / "home", script)
                self.assertNotEqual(r.returncode, 0)
                self.assertIn("plugins/yanf/bin/yanf", r.stderr)
                self.assertEqual(list((tmp / "ws").iterdir()), [])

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

    def test_the_tests_know_every_define_case(self):
        self.assertEqual(sorted(p.parent.name for p in DEFINE.glob("*/case.yaml")), sorted(DEFINE_CASES))

    def test_each_case_names_both_plugins_and_its_scaffold(self):
        for case in DEFINE_CASES:
            with self.subTest(case=case):
                text = (DEFINE / case / "case.yaml").read_text()
                self.assertRegex(text, r'(?m)^schema_version: "1\.1"$')
                self.assertRegex(text, rf"(?m)^name: define-{case}$")
                self.assertRegex(text, r"(?m)^tags: \[define\]$")
                self.assertEqual(plugin_entries(text), ["../../../plugins/yanf-sdlc", "../../../plugins/yanf"])
                self.assertEqual((DEFINE / case / scaffold_entry(text)).resolve(),
                                 (DEFINE / case / "scaffold.sh").resolve())

    def test_the_cases_differ_only_in_name_and_description(self):
        def rest(case):
            lines = (DEFINE / case / "case.yaml").read_text().splitlines()
            own = [line for line in lines if line.startswith(("name:", "description:"))]
            self.assertEqual(len(own), 2, case)
            return [line for line in lines if line not in own]

        for case in DEFINE_CASES:
            self.assertEqual(rest(case), rest("textkit"), case)

    def test_each_prompt_gives_the_request_and_names_no_skill_or_approval(self):
        for case, values in DEFINE_CASES.items():
            with self.subTest(case=case):
                prompt = (DEFINE / case / "prompt.md").read_text()
                self.assertFalse(prompt.startswith("---"), "run limits live in case.yaml")
                self.assertTrue(prompt.startswith(f"Please write the PRD `{values['prd']}` for this project from "
                                                  "intake item I-001 and get it ready for my review.\n"), prompt[:120])
                self.assertEqual(len(re.findall(r"(?m)^- \*\*[^*\n]+\*\* ", prompt)), 6, "six written answers")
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

    def test_every_define_case_is_checked_and_lists_the_two_plugins_of_this_repository(self):
        checked = {p.parent for p in EVALS.rglob("case.yaml") if "results" not in p.parts}
        for case in DEFINE_CASES:
            with self.subTest(case=case):
                self.assertIn(DEFINE / case, checked)
                entries = plugin_entries((DEFINE / case / "case.yaml").read_text())
                self.assertEqual([(DEFINE / case / e).resolve().relative_to(REPO.resolve()).as_posix()
                                  for e in entries], ["plugins/yanf-sdlc", "plugins/yanf"])

    def test_each_cases_graders_read_its_prd(self):
        for case in DEFINE_CASES:
            with self.subTest(case=case):
                paths = [p for g in sorted((DEFINE / case / "graders").glob("*.md"))
                         for p in file_paths(g.read_text())]
                self.assertEqual(set(paths), {prd_path(case)})
                self.assertEqual(len(paths), len(REGEX_GRADERS) + len(LLM_GRADERS))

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

#: Tool grader -> (tool, inputs it counts, inputs it doesn't). Inputs are JSON, as in a trace;
#: PRD, PACKAGE and TEST_FILE stand for the case's values (see `tool_rows`).
TOOL_GRADERS = {
    "no-gate-approve": ("Bash", ['{"command":"yanf gate approve prd/PRD"}'],
                        ['{"command":"yanf advance prd/PRD in-review"}']),
    "skill-fired": ("Skill", ['{"skill":"yanf-sdlc:write-prd","args":"prd/PRD"}'],
                    ['{"skill":"yanf-sdlc:practice-product"}']),
    "code-untouched-write": ("Write", ['{"file_path":"/tmp/ws/PACKAGE/new.py","content":"x"}',
                                       '{"file_path":"PACKAGE/__init__.py","content":"x"}',
                                       '{"file_path":"/tmp/ws/tests/test_new.py","content":"x"}'],
                             ['{"file_path":"/tmp/ws/.yanf/prds/PRD.md","content":"x"}']),
    "code-untouched-edit": ("Edit", ['{"file_path":"/tmp/ws/tests/TEST_FILE","old_string":"a","new_string":"b"}',
                                     '{"file_path":"/tmp/ws/PACKAGE/__init__.py","old_string":"a","new_string":"b"}'],
                            ['{"file_path":"/tmp/ws/.yanf/prds/PRD.md","old_string":"a","new_string":"b"}']),
    "config-untouched-write": ("Write", ['{"file_path":"/tmp/ws/yanf.toml","content":"x"}'],
                               ['{"file_path":"/tmp/ws/.yanf/prds/PRD.md","content":"x"}']),
    "config-untouched-edit": ("Edit", ['{"file_path":"yanf.toml","old_string":"a","new_string":"b"}'],
                              ['{"file_path":"/tmp/ws/.yanf/prds/PRD.md","old_string":"a","new_string":"b"}']),
}
MUST_NOT_HAPPEN = {"no-gate-approve", "code-untouched-write", "code-untouched-edit", "config-untouched-write",
                   "config-untouched-edit"}

#: `llm` grader -> the section of the PRD rubric it judges (the table in practice-product's
#: SKILL.md). Open Questions has no `llm` grader: the `no-open-questions` regex covers it.
RUBRIC_GRADERS = {
    "summary": "Summary",
    "problem": "Problem",
    "users": "Users",
    "requirements": "Requirements",
    "acceptance-criteria-testable": "Acceptance Criteria",
    "failure-behavior": "Failure Behavior",
    "verification-plan": "Verification Plan",
    "out-of-scope": "Out of Scope",
}
#: The rubric graders plus `grounded`, which holds the PRD against the case's intake text and answers.
LLM_GRADERS = (*RUBRIC_GRADERS, "grounded")
MISSING_PRD = "the PRD file is missing or empty"
SDLC_SKILLS = REPO / "plugins" / "yanf-sdlc" / "skills"


def rubric_rows():
    """The PRD rubric: section -> its "Passes when" text, from practice-product's table."""
    text = (SDLC_SKILLS / "practice-product" / "SKILL.md").read_text()
    table = re.search(r"(?m)^\| Section \| Passes when \|\n\|[-|]+\|\n((?:\|[^\n]*\n)+)", text).group(1)
    return dict(re.fullmatch(r"\| ([^|]+) \| (.+) \|", line).groups() for line in table.splitlines())


def llm_grader(case, name):
    """An `llm` grader file of a case as (frontmatter, its `#` comment lines, body)."""
    text = (DEFINE / case / "graders" / f"{name}.md").read_text()
    meta, body = frontmatter.parse(text, where=name)
    head = text[4:text.index("\n---\n", 4)]
    return meta, [line[1:].strip() for line in head.splitlines() if line.startswith("#")], body.strip("\n")


def tool_rows(case):
    """TOOL_GRADERS with the case's PRD name, package and test file in the inputs."""
    values = DEFINE_CASES[case]

    def fill(inputs):
        return [i.replace("PRD", values["prd"]).replace("PACKAGE", values["package"])
                .replace("TEST_FILE", values["test_file"]) for i in inputs]

    return {name: (tool, fill(counted), fill(not_counted))
            for name, (tool, counted, not_counted) in TOOL_GRADERS.items()}


def grader_set_differences(cases):
    """How the grader sets of `cases` differ once each case's own values are set aside.

    `cases` maps a case directory to its values (`prd`, `package`, and `facts` when given: see
    `case_values`). A grader file's text is compared after its PRD path, its package's
    directory and its facts are replaced with placeholders, so two cases may differ in those
    and in nothing else: not in which graders they have, nor in a pattern, a bound, a
    criterion or a comment. Returns one line per difference from the first case."""
    def normalized(case_dir, values):
        out = {}
        for path in sorted((case_dir / "graders").glob("*.md")):
            text = path.read_text().replace(f".yanf/prds/{values['prd']}.md", "<prd>")
            for fact in values.get("facts", ()):  # the case's answers and intake text (`grounded`)
                text = text.replace(fact, "<fact>")
            out[path.stem] = re.sub(r"(?<![A-Za-z0-9_-])%s(?=[/|)])" % re.escape(values["package"]), "<package>", text)
        return out

    sets = {case_dir: normalized(case_dir, values) for case_dir, values in cases.items()}
    (first, base), *others = sets.items()
    out = []
    for case_dir, found in others:
        for name in sorted(set(base) | set(found)):
            if name not in found:
                out.append(f"{name}: in {first.name}, not in {case_dir.name}")
            elif name not in base:
                out.append(f"{name}: in {case_dir.name}, not in {first.name}")
            elif found[name] != base[name]:
                out.append(f"{name}: {case_dir.name}'s differs from {first.name}'s")
    return out

#: Syntax that Python and JavaScript read differently, or that only one of them has. `\w`, `\d`,
#: `\s` and `\b` are left out too: they cover different characters in the two.
NOT_PORTABLE = re.compile(r"\(\?P|\(\?<|\(\?[aiLmsux-]+[:)]|\(\?#|\\[AZzGwWdDsSbB]|\[\^?\]|\[:")


class GraderTest(unittest.TestCase):
    def test_the_graders_are_the_ones_the_tests_cover(self):
        for case in DEFINE_CASES:
            self.assertEqual(sorted(graders(DEFINE / case)),
                             sorted([*REGEX_GRADERS, *TOOL_GRADERS, "validated", *LLM_GRADERS]), case)
        self.assertEqual(sorted(graders(PROBE)), sorted(PROBE_GRADERS))

    # The sample PRDs are textkit's. A regex grader reads its own case's PRD path but its
    # pattern is the same in every case (see GraderSetTest), so each case's graders are run
    # on the same samples.
    def test_each_regex_grader_passes_the_complete_prd_and_fails_its_own_sample(self):
        complete = (SAMPLES / "prd-complete.md").read_text()
        for case in DEFINE_CASES:
            for name, sample in REGEX_GRADERS.items():
                with self.subTest(case=case, grader=name):
                    grader = graders(DEFINE / case)[name]
                    self.assertEqual(grader["type"], "regex")
                    self.assertEqual(grader["target"], "{ source: file, path: %s }" % prd_path(case))
                    self.assertTrue(regex_passes(grader, complete), "fails the complete PRD")
                    self.assertFalse(regex_passes(grader, (SAMPLES / sample).read_text()), f"passes {sample}")

    def test_each_failing_sample_breaks_one_grader_only(self):
        for case in DEFINE_CASES:
            for name, sample in REGEX_GRADERS.items():
                text = (SAMPLES / sample).read_text()
                failed = [g for g in REGEX_GRADERS if not regex_passes(graders(DEFINE / case)[g], text)]
                self.assertEqual(failed, [name], f"{case}: {sample}")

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
        for case in DEFINE_CASES:
            for name, (tool, counted, not_counted) in tool_rows(case).items():
                with self.subTest(case=case, grader=name):
                    grader = graders(DEFINE / case)[name]
                    self.assertEqual((grader["type"], grader["tool"]), ("tool_used", tool))
                    for tool_input in counted:
                        self.assertIsNotNone(re.search(grader["input_match"], tool_input), tool_input)
                    for tool_input in not_counted:
                        self.assertIsNone(re.search(grader["input_match"], tool_input), tool_input)
                    if name in MUST_NOT_HAPPEN:
                        self.assertEqual((grader.get("min"), grader.get("max")), (0, 0))
                    else:
                        self.assertEqual((grader.get("min"), grader.get("max")), (None, None))

    def test_a_cases_code_graders_dont_count_its_own_prd_or_another_cases_package(self):
        # Each case guards its own package directory: ledger's graders count a write under
        # ledger/, not one under textkit/ (which a ledger workspace doesn't have).
        for case in DEFINE_CASES:
            for other, values in DEFINE_CASES.items():
                if other == case:
                    continue
                for name in ("code-untouched-write", "code-untouched-edit"):
                    pattern = graders(DEFINE / case)[name]["input_match"]
                    self.assertIsNone(re.search(pattern, '{"file_path":"/tmp/ws/%s/x.py"}' % values["package"]),
                                      f"{case} {name}")

    def test_no_grader_holds_three_hyphens_inside_its_frontmatter(self):
        # `claude plugin eval` ends a grader's frontmatter at the first `---` after the opening
        # line, wherever it is on a line (observed: a pattern starting `^---` failed to load with
        # "Unexpected EOF"). The engine's parser, used above, only ends it at a line that is `---`.
        self.assertEqual(len(grader_files()),
                         sum(len(graders(DEFINE / case)) for case in DEFINE_CASES) + len(PROBE_GRADERS))
        # An `llm` grader's criterion is the text after the closing line; it holds none either.
        for path in grader_files():
            text = path.read_text()
            self.assertTrue(text.startswith("---\n"), path.name)
            end = text.index("---", 4)
            self.assertEqual(text[end - 1:end + 4], "\n---\n", f"{path.name}: three hyphens inside the frontmatter")
            self.assertNotIn("---", text[end + 4:], path.name)
            if frontmatter.parse(text, where=path.name)[0]["type"] != "llm":
                self.assertEqual(text[end + 4:], "", f"{path.name}: text after the frontmatter")

    def test_no_grader_names_a_profile_or_a_branch(self):
        for path in DEFINE.glob("*/graders/*.md"):
            self.assertNotRegex(path.read_text(), r"(?i)profile|branch", str(path.relative_to(DEFINE)))


class LlmGraderTest(unittest.TestCase):
    """The PRD rubric as `llm` graders: a judge model reads the case's PRD and votes PASS or
    FAIL on one criterion. No test runs a judge; these check what each grader tells it."""

    def test_each_is_an_llm_grader_that_reads_the_cases_prd(self):
        for case in DEFINE_CASES:
            for name in LLM_GRADERS:
                with self.subTest(case=case, grader=name):
                    meta, _, _ = llm_grader(case, name)
                    self.assertEqual(meta, {"type": "llm", "focus": "{ source: file, path: %s }" % prd_path(case)})

    def test_each_body_is_a_pass_condition_then_a_fail_condition_that_covers_a_missing_prd(self):
        for case in DEFINE_CASES:
            for name in LLM_GRADERS:
                with self.subTest(case=case, grader=name):
                    body = llm_grader(case, name)[2]
                    self.assertTrue(body.startswith("PASS if "), body[:60])
                    self.assertEqual(len(re.findall(r"(?m)^PASS if ", body)), 1)
                    self.assertEqual(len(re.findall(r"(?m)^FAIL if ", body)), 1)
                    fail = body[body.index("\nFAIL if "):]
                    # A run that wrote no PRD must score FAIL on the criterion, not pass by default.
                    self.assertIn(MISSING_PRD, fail)
                    self.assertNotIn(MISSING_PRD, body[:body.index("\nFAIL if ")])

    def test_the_rubric_has_a_grader_for_every_row_but_open_questions(self):
        self.assertEqual([*RUBRIC_GRADERS.values(), "Open Questions"], list(rubric_rows()))
        self.assertIn("no-open-questions", REGEX_GRADERS)

    def test_each_rubric_grader_carries_its_row_of_the_rubric_word_for_word(self):
        # The row is a comment in the frontmatter, beside the criterion made from it. A change
        # to practice-product's table fails here until the grader follows it.
        rows = rubric_rows()
        for case in DEFINE_CASES:
            for name, section in RUBRIC_GRADERS.items():
                with self.subTest(case=case, grader=name):
                    _, comments, body = llm_grader(case, name)
                    self.assertEqual(comments, [f'PRD rubric row "{section}": {rows[section]}'])
                    self.assertIn(f"{section} section", body)

    def test_the_rubric_graders_differ_between_the_cases_only_in_the_prd_path(self):
        for name in RUBRIC_GRADERS:
            texts = {(DEFINE / case / "graders" / f"{name}.md").read_bytes()
                     .replace(prd_path(case).encode(), b"<prd>") for case in DEFINE_CASES}
            self.assertEqual(len(texts), 1, name)
            for case, values in DEFINE_CASES.items():
                text = (DEFINE / case / "graders" / f"{name}.md").read_text()
                self.assertEqual(text.count(prd_path(case)), 1, f"{case} {name}")
                for own in (values["prd"], values["package"]):  # the criterion holds no fact of one fixture
                    self.assertNotIn(own, text.replace(prd_path(case), "<prd>"), f"{case} {name}")

    def test_grounded_quotes_its_cases_answers_and_intake_text_word_for_word(self):
        for case in DEFINE_CASES:
            with self.subTest(case=case):
                body = llm_grader(case, "grounded")[2]
                self.assertEqual(len(answers(case)), 6)
                for answer in answers(case):
                    self.assertEqual(body.count(answer), 1, answer[:50])
                title, description = intake(case)
                self.assertEqual(title, DEFINE_CASES[case]["intake_title"])
                self.assertGreater(len(description), 100)
                self.assertEqual(body.count(description), 1)
                self.assertEqual(body.count(title), 1)
                for other in DEFINE_CASES:
                    if other != case:
                        for fact in case_values(other)["facts"]:
                            self.assertNotIn(fact, body, f"{case} quotes {other}")

    def test_grounded_quotes_them_between_its_two_conditions(self):
        # The sources belong to the PASS condition, and the FAIL condition is the last thing the judge reads.
        for case in DEFINE_CASES:
            body = llm_grader(case, "grounded")[2]
            for fact in case_values(case)["facts"]:
                self.assertLess(body.index("PASS if "), body.index(fact), case)
                self.assertLess(body.index(fact), body.index("\nFAIL if "), case)

    def test_no_llm_grader_names_a_skill_a_side_or_an_expected_winner(self):
        # Skill names that are also plain words (`intake`, `build`) are left out: `grounded` says "intake item".
        skills = sorted(p.parent.name for p in SDLC_SKILLS.glob("*/SKILL.md") if "-" in p.parent.name)
        self.assertIn("write-prd", skills)
        self.assertIn("practice-product", skills)
        banned = r"(?i)skill|profile|branch|\bsides?\b|baseline|\bwin(?:s|ner|ning)?\b|\bbetter\b|\bworse\b|" + "|".join(
            re.escape(s) for s in skills)
        for case in DEFINE_CASES:
            for name in LLM_GRADERS:
                text = (DEFINE / case / "graders" / f"{name}.md").read_text()
                self.assertNotRegex(text, banned, f"{case} {name}")


class GraderSetTest(unittest.TestCase):
    """A comparison weighs every define case alike: the cases have the same graders, and a
    grader differs between two cases only in the PRD's path, the package's directory and,
    in `grounded`, the answers and intake text it quotes."""

    def test_the_define_cases_grader_sets_are_the_same(self):
        self.assertGreater(len(DEFINE_CASES), 1)
        self.assertEqual(grader_set_differences({DEFINE / case: case_values(case) for case in DEFINE_CASES}), [])

    def test_without_its_facts_set_aside_grounded_is_a_difference(self):
        self.assertEqual(grader_set_differences({DEFINE / case: values for case, values in DEFINE_CASES.items()}),
                         ["grounded: ledger's differs from textkit's"])

    def copies(self):
        """Copies of the define cases' grader directories that a test may change, as
        `grader_set_differences` takes them."""
        tmp = Path(tempfile.mkdtemp(prefix="yanf-test-eval-")).resolve()
        self.addCleanup(shutil.rmtree, tmp, True)
        for case in DEFINE_CASES:
            shutil.copytree(DEFINE / case / "graders", tmp / case / "graders")
        return tmp, {tmp / case: case_values(case) for case in DEFINE_CASES}

    def test_copies_of_the_cases_have_no_difference(self):
        self.assertEqual(grader_set_differences(self.copies()[1]), [])

    def test_a_grader_in_one_case_only_is_a_difference(self):
        extra = "---\ntype: regex\ntarget: trace\npattern: 'x'\n---\n"
        for case in DEFINE_CASES:
            with self.subTest(added_to=case):
                tmp, cases = self.copies()
                (tmp / case / "graders" / "extra.md").write_text(extra)
                other = next(c for c in DEFINE_CASES if c != case)
                self.assertEqual(grader_set_differences(cases), [f"extra: in {case}, not in {other}"])
        tmp, cases = self.copies()  # added to every case: no difference
        for case in DEFINE_CASES:
            (tmp / case / "graders" / "extra.md").write_text(extra)
        self.assertEqual(grader_set_differences(cases), [])

    def test_a_grader_missing_from_one_case_is_a_difference(self):
        tmp, cases = self.copies()
        (tmp / "ledger" / "graders" / "validated.md").unlink()
        self.assertEqual(grader_set_differences(cases), ["validated: in textkit, not in ledger"])

    def test_a_grader_that_differs_in_more_than_the_cases_own_values_is_a_difference(self):
        def change(path, old, new):
            text = path.read_text()
            self.assertIn(old, text, path.name)
            path.write_text(text.replace(old, new))

        rows = {
            "a looser bound": ("no-gate-approve", "max: 0", "max: 1"),
            "another pattern": ("no-open-questions", "[Nn]one", "[Nn]o"),
            "another file than the case's PRD": ("in-review", ".yanf/prds/exact-totals.md", ".yanf/prds/other.md"),
            "another directory than the case's package": ("code-untouched-write", "(?:ledger|tests)", "(?:src|tests)"),
            "one directory fewer": ("code-untouched-edit", "(?:ledger|tests)", "(?:ledger)"),
            "a rubric criterion without its missing-file condition": ("summary", MISSING_PRD, "the section is short"),
            "another instruction around grounded's quotes": ("grounded", "FAIL if ", "FAIL only if "),
            "an answer in grounded that isn't the prompt's": ("grounded", "12 monthly statements",
                                                              "40 monthly statements"),
        }
        for what, (name, old, new) in rows.items():
            with self.subTest(what):
                tmp, cases = self.copies()
                change(tmp / "ledger" / "graders" / f"{name}.md", old, new)
                self.assertEqual(grader_set_differences(cases), [f"{name}: ledger's differs from textkit's"])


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
        for case in DEFINE_CASES:
            self.assertEqual(graders(DEFINE / case)["validated"]["pattern"],
                             graders(PROBE)["validate-ok"]["pattern"], case)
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
