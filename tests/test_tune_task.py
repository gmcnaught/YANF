"""T-098: `yanf tune --task T-NNN` lists the rules whose `paths` match a task's files."""

import hashlib
import os
import subprocess
from unittest import mock

from helpers import LIB, REPO
from test_tune import TuneCase

from yanf import risk, rules

AUTH, PY, DOCS, LIB_RULE, PLAIN = (f".claude/rules/{n}.md" for n in ("auth", "py", "docs", "lib", "plain"))


class TaskCase(TuneCase):
    def project(self, scope=("src/auth/**",)):
        """Tracked `src/auth/login.py` and `docs/a.md`, five rules, and T-001 with `scope`."""
        self.repo()
        self.write("src/auth/login.py")
        self.write("docs/a.md")
        self.rule("auth.md", '["src/**"]')
        self.rule("py.md", '"*.py"')
        self.rule("docs.md", '["docs/**"]')
        self.rule("lib.md", '["lib/**"]')
        self.rule("plain.md")
        self.task("T-001", list(scope))
        self.commit()

    def worktree(self, files):
        """T-001's worktree on a new branch, with `files` written and committed there."""
        wt = self.tmp / ".yanf" / "worktrees" / "T-001"
        self.git("worktree", "add", "-q", "-b", "yanf/e/T-001", str(wt))
        for rel in files:
            (wt / rel).parent.mkdir(parents=True, exist_ok=True)
            (wt / rel).write_text("x = 1\n", encoding="utf-8")
        subprocess.run(["git", "add", "-A"], cwd=wt, check=True, capture_output=True)
        subprocess.run(["git", "commit", "-q", "--allow-empty", "-m", "c"], cwd=wt, check=True, capture_output=True)
        return wt

    def listed(self, *argv):
        data = self.ok("tune", "--task", "T-001", *argv)
        self.assertEqual(set(data), {"task", "rules", "warnings"})
        self.assertEqual(data["task"], "T-001")
        for row in data["rules"]:
            self.assertEqual(set(row), {"file", "paths"})
        files = [r["file"] for r in data["rules"]]
        self.assertEqual(files, sorted(files))
        return files, data

    def snapshot(self):
        seen = {}
        for top in (".yanf", ".claude"):
            for dirpath, dirnames, filenames in os.walk(self.tmp / top):
                dirnames[:] = [d for d in dirnames if d != "worktrees"]
                for name in filenames:
                    p = os.path.join(dirpath, name)
                    with open(p, "rb") as f:
                        seen[p] = hashlib.sha256(f.read()).hexdigest()
        return seen


class ScopeTest(TaskCase):
    def test_rules_matching_the_scope_are_listed_and_the_others_omitted(self):
        self.project()
        files, data = self.listed()
        self.assertEqual(files, [AUTH, PY])
        self.assertEqual(data["rules"], [{"file": AUTH, "paths": ["src/**"]}, {"file": PY, "paths": ["*.py"]}])
        self.assertEqual(data["warnings"], [])

    def test_text_output(self):
        self.project()
        self.assertEqual(self.text("--task", "T-001"),
                         "Project rules for T-001 (read each one before you start):\n"
                         f"- {AUTH} (paths: src/**)\n- {PY} (paths: *.py)\n")

    def test_no_rule_applies_prints_nothing(self):
        self.project(scope=("docs/**",))
        (self.tmp / DOCS).unlink()
        self.commit()
        self.assertEqual(self.listed()[0], [])
        self.assertEqual(self.text("--task", "T-001"), "")

    def test_empty_scope_lists_every_rule_with_paths(self):
        self.project(scope=())
        self.assertEqual(self.listed()[0], [AUTH, DOCS, LIB_RULE, PY])

    def test_scope_listing_no_tracked_file_and_no_changed_file_lists_every_rule_with_paths(self):
        self.project(scope=("new/**",))
        self.assertEqual(self.listed()[0], [AUTH, DOCS, LIB_RULE, PY])
        self.worktree([])  # a worktree whose branch changed nothing
        self.assertEqual(self.listed()[0], [AUTH, DOCS, LIB_RULE, PY])

    def test_no_rules_directory_prints_nothing(self):
        self.repo()
        self.write("src/auth/login.py")
        self.task("T-001", ["src/auth/**"])
        self.commit()
        self.assertEqual(self.ok("tune", "--task", "T-001"), {"task": "T-001", "rules": [], "warnings": []})
        self.assertEqual(self.text("--task", "T-001"), "")

    def test_outside_a_git_repository_every_rule_with_paths_is_listed(self):
        self.write("src/auth/login.py")
        self.rule("auth.md", '["src/**"]')
        self.rule("docs.md", '["docs/**"]')
        self.rule("plain.md")
        self.task("T-001", ["src/auth/**"])
        files, data = self.listed()
        self.assertEqual(files, [AUTH, DOCS])
        self.assertEqual(len(data["warnings"]), 1)
        self.assertIn("not a git", data["warnings"][0])

    def test_a_rule_whose_pattern_git_cant_be_given_is_listed_with_a_warning(self):
        self.project()
        self.rule("nested.md", '"docs/{a,{b,c}}/**"')
        self.commit()
        files, data = self.listed()
        self.assertEqual(files, [AUTH, ".claude/rules/nested.md", PY])
        self.assertEqual(len(data["warnings"]), 1)
        self.assertIn("nested.md", data["warnings"][0])


class ChangedFilesTest(TaskCase):
    def test_a_changed_file_outside_the_scope_counts(self):
        self.project()
        self.write("lib/x.py")
        self.commit()
        self.assertEqual(self.listed()[0], [AUTH, PY])
        wt = self.worktree(["lib/x.py"])
        self.assertEqual(sorted(rules.task_files(self.config(), self.the_task())),
                         ["lib/x.py", "src/auth/login.py"])
        self.assertEqual(self.listed()[0], [AUTH, LIB_RULE, PY])
        self.assertTrue(wt.is_dir())

    def test_a_file_the_branch_added_and_committed_counts(self):
        self.project(scope=("docs/**",))
        self.assertEqual(self.listed()[0], [DOCS])
        self.worktree(["lib/new.py"])
        self.assertEqual(self.listed()[0], [DOCS, LIB_RULE, PY])

    def test_a_file_the_branch_added_inside_the_scope_counts(self):
        self.project(scope=("lib/**",))
        self.worktree(["lib/new.py"])
        with mock.patch.object(risk, "changed_files", return_value=[]):
            self.assertEqual(self.listed()[0], [LIB_RULE, PY])

    def test_changed_files_that_cant_be_read_list_every_rule_with_paths(self):
        self.project()
        self.worktree(["lib/x.py"])
        with mock.patch.object(risk, "changed_files", return_value=None):
            files, data = self.listed()
        self.assertEqual(files, [AUTH, DOCS, LIB_RULE, PY])
        self.assertEqual(len(data["warnings"]), 1)

    def config(self):
        from yanf.config import Config
        return Config.load(self.tmp)

    def the_task(self):
        from yanf.artifacts import Repo
        return Repo(self.config()).get("T-001")


class UsageTest(TaskCase):
    def test_a_ref_that_is_not_a_task(self):
        self.project()
        self.fails("tune", "--task", "prd/x", code=1, error="bad-type")
        self.fails("tune", "--task", "epic/e", code=1, error="bad-type")

    def test_a_task_that_does_not_exist(self):
        self.project()
        self.fails("tune", "--task", "T-999", code=2, error="not-found")

    def test_task_with_a_report_option_is_a_usage_error(self):
        self.project()
        for argv in (("--days", "3"), ("--min-reports", "2"), ("--candidates",)):
            with self.subTest(argv=argv):
                self.fails("tune", "--task", "T-001", *argv, code=2, error="usage")

    def test_writes_nothing(self):
        self.project()
        self.worktree(["lib/x.py"])
        before = self.snapshot()
        self.listed()
        self.text("--task", "T-001")
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(subprocess.run(["git", "status", "--porcelain"], cwd=self.tmp, capture_output=True,
                                        text=True, check=True).stdout, "")


class SourceTest(TaskCase):
    init = False

    def test_rules_module_still_has_no_glob_matcher_of_its_own(self):
        source = (LIB / "yanf" / "rules.py").read_text(encoding="utf-8")
        for name in ("fnmatch", "glob_match", "globs_overlap", "import glob", "subprocess", "from .cli", "import cli"):
            self.assertNotIn(name, source)

    def test_verify_skill_hands_the_rules_to_each_role_step(self):
        text = (REPO / "plugins/yanf-sdlc/skills/verify/SKILL.md").read_text(encoding="utf-8")
        self.assertIn("yanf tune --task T-NNN", text)
        self.assertIn("Check the change against each of", text)
        self.assertIn("allowed-tools: Bash(yanf *), Bash(git -C *)\n", text)

    def test_cli_docs_describe_the_option(self):
        text = (REPO / "docs/cli.md").read_text(encoding="utf-8")
        self.assertIn("yanf tune --task T-NNN", text)
        section = text.split("## A task's rules (`yanf tune --task`)")[1].split("\n## ")[0]
        self.assertIn("rules-loading.md", section)
