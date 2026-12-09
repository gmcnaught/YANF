"""T-101: rules.py and `yanf tune` (list .claude/rules/, flag `paths-gone` and `quiet`)."""

import contextlib
import hashlib
import io
import os
import subprocess
import unittest

from helpers import GIT_IDENTITY, LIB, ProjectTest

from yanf import cli, components, rules
from yanf.config import Config

NOW = "2026-06-30T12:00:00Z"
DAYS_40 = "2026-05-21T12:00:00+00:00"  # 40 days before NOW
FIELDS = {"file", "paths", "changed_at", "age_days", "reports_in_area", "findings_in_area", "last_finding",
          "flags", "remove"}


class TuneCase(ProjectTest):
    """A project where a test writes rules, tasks and verify reports by hand and commits with a set date."""

    def setUp(self):
        super().setUp()
        os.environ["YANF_NOW"] = NOW

    def repo(self):
        self.git("init", "-q", "-b", "main")
        name, email = GIT_IDENTITY
        with open(self.tmp / ".git" / "config", "a", encoding="utf-8") as f:
            f.write(f"[user]\n\tname = {name}\n\temail = {email}\n[commit]\n\tgpgsign = false\n")

    def commit(self, date=DAYS_40):
        self.git("add", "-A")
        env = {**os.environ, "GIT_COMMITTER_DATE": date, "GIT_AUTHOR_DATE": date}
        subprocess.run(["git", "commit", "-q", "--allow-empty", "-m", "c"], cwd=self.tmp, check=True,
                       capture_output=True, env=env)

    def write(self, rel, text=""):
        p = self.tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def rule(self, name, paths=None, body="Do the thing.\n"):
        head = f"---\npaths: {paths}\n---\n" if paths is not None else ""
        return self.write(f".claude/rules/{name}", head + body)

    def task(self, task_id, scope):
        self.write(f".yanf/epics/e/{task_id}.md",
                   f"---\nid: {task_id}\ntitle: t\nepic: e\nstatus: done\nscope: [{', '.join(scope)}]\n---\n\n# t\n")

    def report(self, task_id, created, findings=(), name="verify.md"):
        lines = "\n".join(findings) or "None."
        self.write(f".yanf/epics/e/updates/{task_id}/{name}",
                   f"---\ntask: {task_id}\nresult: PASS\ncreated: {created}\n---\n\n# Verify\n\n## Summary\n\n"
                   f"- src/auth/login.py:1 is fine\n\n## Findings\n\n{lines}\n\n## Review Guide\n\n- src/auth/login.py\n")

    def rows(self, *argv):
        return {r["file"]: r for r in self.ok("tune", *argv)["rows"]}

    def text(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(["tune", *argv, "--root", str(self.tmp)])
        self.assertEqual(code, 0)
        return out.getvalue()

    def auth_project(self, reports=5):
        """A rule on src/auth/** committed 40 days ago, then `reports` verify reports in its area."""
        self.repo()
        self.write("src/auth/login.py")
        self.write("docs/a.md")
        self.rule("auth.md", '["src/auth/**"]')
        self.commit()
        self.task("T-001", ["src/auth/login.py"])
        self.task("T-002", ["src/**"])
        self.task("T-003", ["docs/**"])
        slots = [("T-001", "verify.md"), ("T-001", "verify-1.md"), ("T-002", "verify.md"),
                 ("T-002", "verify-1.md"), ("T-001", "verify-2.md")]
        for i, (task_id, name) in enumerate(slots[:reports]):
            self.report(task_id, f"2026-06-0{i + 1}T00:00:00Z", name=name)
        for name in ("verify.md", "verify-1.md", "verify-2.md"):
            self.report("T-003", "2026-06-10T00:00:00Z", name=name)


class NoRulesTest(TuneCase):
    def test_no_rules_directory(self):
        data = self.ok("tune")
        self.assertEqual(data, {"rows": [], "warnings": [], "days": 30, "min_reports": 5})
        self.assertEqual(self.text(), "No rules in .claude/rules/.\n")

    def test_registered_in_both_tables(self):
        self.assertIn("tune", cli.COMMANDS)
        self.assertIn("tune", components.KNOWN_SCRIPTS)
        self.assertEqual(set(cli.COMMANDS), components.KNOWN_SCRIPTS)

    def test_options_are_non_negative_integers(self):
        for argv in (("--days", "-1"), ("--min-reports", "x"), ("--days", "1.5"), ("--min-reports", "-3")):
            with self.subTest(argv=argv):
                self.fails("tune", *argv, code=2, error="usage")
        self.assertEqual(self.ok("tune", "--days", "0", "--min-reports", "7")["days"], 0)
        self.assertEqual(self.ok("tune", "--days", "0", "--min-reports", "7")["min_reports"], 7)

    def test_module_has_no_glob_matcher_of_its_own(self):
        source = (LIB / "yanf" / "rules.py").read_text(encoding="utf-8")
        for name in ("fnmatch", "glob_match", "globs_overlap", "import glob", "subprocess", "from .cli", "import cli"):
            self.assertNotIn(name, source)


class RowsTest(TuneCase):
    def three_rules(self):
        self.write("src/a.py")
        self.write("docs/a.md")
        self.rule("b-src.md", '["src/**"]')
        self.rule("a-docs.md", '"docs/**, *.md"')
        self.rule("sub/c-plain.md")
        self.write(".claude/rules/notes.txt", "not a rule")

    def test_three_rules_give_three_sorted_rows_with_every_field(self):
        self.repo()
        self.three_rules()
        self.commit()
        data = self.ok("tune")
        self.assertEqual(data["warnings"], [])
        rows = data["rows"]
        self.assertEqual([r["file"] for r in rows],
                         [".claude/rules/a-docs.md", ".claude/rules/b-src.md", ".claude/rules/sub/c-plain.md"])
        for row in rows:
            self.assertEqual(set(row), FIELDS)
        self.assertEqual([r["paths"] for r in rows], [["docs/**", "*.md"], ["src/**"], None])
        self.assertEqual({r["changed_at"] for r in rows}, {"2026-05-21T12:00:00Z"})
        self.assertEqual({r["age_days"] for r in rows}, {40})
        self.assertEqual(rows[1], {"file": ".claude/rules/b-src.md", "paths": ["src/**"],
                                   "changed_at": "2026-05-21T12:00:00Z", "age_days": 40, "reports_in_area": 0,
                                   "findings_in_area": 0, "last_finding": None, "flags": [], "remove": None})
        self.assertEqual(rows[2], {"file": ".claude/rules/sub/c-plain.md", "paths": None,
                                   "changed_at": "2026-05-21T12:00:00Z", "age_days": 40, "reports_in_area": None,
                                   "findings_in_area": None, "last_finding": None, "flags": [], "remove": None})

    def test_changed_at_is_the_last_commit_that_touched_the_file(self):
        self.repo()
        self.three_rules()
        self.commit()
        self.rule("b-src.md", '["src/**"]', body="Changed.\n")
        self.commit("2026-06-20T14:00:00+02:00")
        rows = self.rows()
        self.assertEqual(rows[".claude/rules/b-src.md"]["changed_at"], "2026-06-20T12:00:00Z")
        self.assertEqual(rows[".claude/rules/b-src.md"]["age_days"], 10)
        self.assertEqual(rows[".claude/rules/a-docs.md"]["changed_at"], "2026-05-21T12:00:00Z")

    def test_outside_a_git_repository(self):
        self.three_rules()
        data = self.ok("tune", "--days", "0", "--min-reports", "0")
        self.assertEqual(len(data["rows"]), 3)
        self.assertEqual(len(data["warnings"]), 1, data["warnings"])
        self.assertIn("not a git", data["warnings"][0])
        for row in data["rows"]:
            self.assertEqual(set(row), FIELDS)
            self.assertEqual((row["changed_at"], row["age_days"], row["flags"], row["remove"]), (None, None, [], None))

    def test_an_uncommitted_rule_and_a_rule_without_paths_are_never_flagged(self):
        self.repo()
        self.write("src/a.py")
        self.rule("plain.md")
        self.commit()
        self.rule("new.md", '["src/**"]')
        self.rule("new-gone.md", '["nowhere/**"]')
        data = self.ok("tune", "--days", "0", "--min-reports", "0")
        self.assertEqual(data["warnings"], [])
        for row in data["rows"]:
            self.assertEqual((row["flags"], row["remove"]), ([], None), row)
        rows = {r["file"]: r for r in data["rows"]}
        self.assertIsNone(rows[".claude/rules/new.md"]["changed_at"])
        self.assertEqual(rows[".claude/rules/new.md"]["paths"], ["src/**"])
        self.assertIsNone(rows[".claude/rules/plain.md"]["paths"])
        self.assertEqual(self.ok("tune", "--days", "0", "--min-reports", "0", "--candidates")["rows"], [])

    def test_writes_nothing(self):
        self.auth_project()

        def digest():
            out = {}
            for top in (".yanf", ".claude"):
                for dirpath, _, names in os.walk(self.tmp / top):
                    for name in names:
                        p = os.path.join(dirpath, name)
                        with open(p, "rb") as f:
                            out[p] = hashlib.sha256(f.read()).hexdigest()
            return out

        before = digest()
        self.assertIn(str(self.tmp / ".yanf" / "log.jsonl"), before)
        self.ok("tune")
        self.text("--days", "0", "--min-reports", "0", "--candidates")
        self.assertEqual(digest(), before)


class PathspecTest(TuneCase):
    FILES = ("README.md", "docs/a.md", "docs/a/b.md", "src/a.tsx", "src/x/a.ts", "src/x/y.py")

    def test_git_matches_the_translated_patterns(self):
        self.repo()
        for f in self.FILES:
            self.write(f)
        self.git("add", "--", *self.FILES)
        config = Config.load(self.tmp)
        for pattern, want, warned in (
            ("*.md", {"README.md", "docs/a.md", "docs/a/b.md"}, False),
            ("/*.md", {"README.md"}, False),
            ("src/*.{ts,tsx}", {"src/a.tsx"}, False),
            ("src/**", {"src/a.tsx", "src/x/a.ts", "src/x/y.py"}, False),
            ("src/{a,{b,c}}.ts", set(), True),
            ("{docs,src}/*.{md,tsx}", {"docs/a.md", "src/a.tsx"}, False),
            ("src/**/*.ts", {"src/x/a.ts"}, False),
        ):
            with self.subTest(pattern=pattern):
                specs, warnings = rules.pathspecs(pattern)
                self.assertEqual(rules.tracked(config, specs), want)
                self.assertEqual([w for w in warnings if "unsupported-pattern" in w] != [], warned, warnings)
                self.assertEqual(warnings != [], warned)

    def test_a_directory_pattern_matches_that_directory_at_any_depth(self):
        """As Claude Code 2.1.340 does (T-100, docs/rules-loading.md, cases 8 and 9)."""
        self.repo()
        files = ("src/a.py", "pkg/src/b.py", "pkg/src/deep/c.py", "pkg/other.py")
        for f in files:
            self.write(f)
        self.git("add", "--", *files)
        config = Config.load(self.tmp)
        for pattern, want in (
            ("src/**", {"src/a.py", "pkg/src/b.py", "pkg/src/deep/c.py"}),
            ("**/src/**", {"src/a.py", "pkg/src/b.py", "pkg/src/deep/c.py"}),
            ("src/*.py", {"src/a.py"}),
            ("/src/**", {"src/a.py"}),
            ("pkg/src/**", {"pkg/src/b.py", "pkg/src/deep/c.py"}),
            ("{src,pkg}/**", set(files)),
        ):
            with self.subTest(pattern=pattern):
                specs, warnings = rules.pathspecs(pattern)
                self.assertEqual((rules.tracked(config, specs), warnings), (want, []))

    def test_a_rule_on_a_nested_directory_is_not_paths_gone(self):
        self.repo()
        self.write("pkg/src/b.py")
        self.rule("src.md", '["src/**"]')
        self.commit()
        self.task("T-001", ["pkg/**"])
        self.report("T-001", "2026-06-01T00:00:00Z", findings=["- [low] pkg/src/b.py:3 — a thing"])
        row = self.ok("tune", "--days", "0", "--min-reports", "0")["rows"][0]
        self.assertEqual((row["flags"], row["reports_in_area"], row["findings_in_area"]), ([], 1, 1))

    def test_translation(self):
        for pattern, want in (
            ("src/**", [":(glob)**/src/**"]),
            ("src/**/**", [":(glob)**/src/**/**"]),
            ("/src/**", [":(glob)src/**"]),
            ("src/auth/**", [":(glob)src/auth/**"]),
            ("**/src/**", [":(glob)**/src/**"]),
            ("src/*.py", [":(glob)src/*.py"]),
            ("**", [":(glob)**/**"]),
            ("*.md", [":(glob)**/*.md"]),
            ("/*.md", [":(glob)*.md"]),
            ("/docs/*.md", [":(glob)docs/*.md"]),
            ("src/*.{ts,tsx}", [":(glob)src/*.ts", ":(glob)src/*.tsx"]),
            ("*.{ts,tsx}", [":(glob)**/*.ts", ":(glob)**/*.tsx"]),
            ("src/[ab]*.py", [":(glob)src/[ab]*.py"]),
            ("src/{only}.py", [":(glob)src/{only}.py"]),
            ("src/{open.py", [":(glob)src/{open.py"]),
        ):
            with self.subTest(pattern=pattern):
                self.assertEqual(rules.pathspecs(pattern), (want, []))

    def test_no_pathspec_for_what_cant_be_translated(self):
        for pattern in ("src/{a,{b,c}}.ts", "", "/", "  "):
            with self.subTest(pattern=pattern):
                specs, warnings = rules.pathspecs(pattern)
                self.assertEqual(specs, [])
                self.assertEqual(len(warnings), 1)
                self.assertIn("unsupported-pattern", warnings[0])

    def test_no_pathspecs_means_no_git_call(self):
        self.assertEqual(rules.tracked(Config.load(self.tmp), []), set())  # not a git repository: would fail

    def test_a_pattern_over_the_budget_is_cut_with_a_warning(self):
        group = "{" + ",".join("abcdefghij") + "}"
        specs, warnings = rules.pathspecs("src/" + group * 12)  # 10**12 expansions: never built in full
        self.assertEqual(len(specs), 1000)
        self.assertEqual(len(warnings), 1)
        self.assertIn("1000", warnings[0])

    def test_a_rule_over_the_budget_is_named_and_not_flagged(self):
        self.repo()
        group = "{" + ",".join("abcdefghij") + "}"
        self.rule("wide.md", f'["nowhere/{group * 4}", "also/nowhere/**"]')
        self.commit()
        data = self.ok("tune", "--days", "0", "--min-reports", "0")
        self.assertEqual(data["rows"][0]["flags"], [])
        self.assertEqual(len(data["warnings"]), 1, data["warnings"])
        self.assertIn(".claude/rules/wide.md", data["warnings"][0])

    def test_a_rule_with_a_nested_brace_group_is_warned_about_and_not_flagged(self):
        self.repo()
        self.rule("nested.md", '["nowhere/{a,{b,c}}.ts"]')
        self.commit()
        data = self.ok("tune", "--days", "0", "--min-reports", "0")
        self.assertEqual(data["rows"][0]["flags"], [])
        self.assertEqual(len(data["warnings"]), 1, data["warnings"])
        self.assertIn("unsupported-pattern", data["warnings"][0])
        self.assertIn(".claude/rules/nested.md", data["warnings"][0])

    def test_a_comma_separated_string_keeps_brace_groups_whole(self):
        self.rule("a.md", '"src/*.{ts,tsx}, docs/**"')
        self.rule("b.md", "\n  - \"src/**\"\n  - lib/**")
        found, warnings = rules.load(Config.load(self.tmp))
        self.assertEqual(warnings, [])
        self.assertEqual([(r.file, r.paths, r.problem) for r in found],
                         [(".claude/rules/a.md", ["src/*.{ts,tsx}", "docs/**"], None),
                          (".claude/rules/b.md", ["src/**", "lib/**"], None)])


class QuietTest(TuneCase):
    FILE = ".claude/rules/auth.md"

    def test_five_reports_in_the_area_and_no_finding_flag_quiet(self):
        self.auth_project()
        data = self.ok("tune")
        self.assertEqual(data["warnings"], [])
        self.assertEqual(data["rows"], [{
            "file": self.FILE, "paths": ["src/auth/**"], "changed_at": "2026-05-21T12:00:00Z", "age_days": 40,
            "reports_in_area": 5, "findings_in_area": 0, "last_finding": None, "flags": ["quiet"],
            "remove": "git rm .claude/rules/auth.md"}])

    def test_four_reports_dont(self):
        self.auth_project(reports=4)
        row = self.rows()[self.FILE]
        self.assertEqual((row["reports_in_area"], row["flags"], row["remove"]), (4, [], None))
        self.assertEqual(self.rows("--min-reports", "4")[self.FILE]["flags"], ["quiet"])

    def test_committed_29_days_ago_isnt(self):
        self.auth_project()
        os.environ["YANF_NOW"] = "2026-06-19T12:00:00Z"
        row = self.rows()[self.FILE]
        self.assertEqual((row["age_days"], row["reports_in_area"], row["flags"]), (29, 5, []))
        os.environ["YANF_NOW"] = "2026-06-20T12:00:00Z"
        self.assertEqual(self.rows()[self.FILE]["flags"], ["quiet"])

    def test_reports_before_the_commit_dont_count(self):
        self.auth_project()
        self.report("T-001", "2026-05-21T12:00:00Z")  # the commit's own second: not after it
        self.report("T-002", "2026-05-01T00:00:00Z", findings=["- [low] src/auth/login.py:12 — old"])
        row = self.rows()[self.FILE]
        self.assertEqual((row["reports_in_area"], row["findings_in_area"], row["last_finding"]), (3, 0, None))

    def test_a_task_with_no_scope_is_in_every_area_and_one_listing_no_tracked_file_in_none(self):
        self.auth_project(reports=3)
        self.task("T-004", [])
        self.task("T-005", ["gone/**"])
        self.report("T-004", "2026-06-11T00:00:00Z")
        self.report("T-005", "2026-06-12T00:00:00Z")
        self.assertEqual(self.rows()[self.FILE]["reports_in_area"], 4)

    def test_one_finding_naming_a_file_in_the_area_clears_quiet(self):
        self.auth_project()
        self.report("T-003", "2026-06-15T00:00:00Z", findings=[
            "- [low] src/auth/login.py:12 — a thing", "- [low] docs/a.md:3 and src/auth/gone.py — elsewhere",
            "  src/auth/login.py on a continuation line"])
        row = self.rows()[self.FILE]
        self.assertEqual(row["reports_in_area"], 5)  # T-003 is scoped docs/**: its report isn't in the area
        self.assertEqual((row["findings_in_area"], row["last_finding"], row["flags"], row["remove"]),
                         (1, "2026-06-15T00:00:00Z", [], None))

    def test_finding_tokens(self):
        self.auth_project()
        self.report("T-003", "2026-06-15T00:00:00Z", name="verify-1.md", findings=[
            "- `src/auth/login.py:12-14`, twice src/auth/login.py.",
            "- see (src/auth/login.py): wrong",
            "- [high] \"src/auth/login.py\":3 quoted",
            "- src/auth/login.pyc isn't it, nor is src/auth or login.py",
        ])
        self.report("T-003", "2026-06-16T00:00:00Z", name="verify-2.md", findings=["- [low] docs/a.md:1 — other"])
        row = self.rows()[self.FILE]
        self.assertEqual((row["findings_in_area"], row["last_finding"]), (3, "2026-06-15T00:00:00Z"))

    def test_days_0_and_min_reports_0_flag_every_committed_rule_with_paths_and_no_finding(self):
        self.auth_project(reports=0)
        self.rule("docs.md", '"docs/**"')
        self.rule("plain.md")
        self.commit("2026-06-30T11:00:00+00:00")
        self.report("T-003", "2026-06-30T11:30:00Z", findings=["- [low] docs/a.md:1 — a thing"])
        data = self.ok("tune", "--days", "0", "--min-reports", "0")
        self.assertEqual({r["file"]: r["flags"] for r in data["rows"]},
                         {self.FILE: ["quiet"], ".claude/rules/docs.md": [], ".claude/rules/plain.md": []})
        only = self.ok("tune", "--days", "0", "--min-reports", "0", "--candidates")
        self.assertEqual([r["file"] for r in only["rows"]], [self.FILE])
        self.assertEqual((only["days"], only["min_reports"]), (0, 0))

    def test_text_lists_flagged_rows_first_with_the_remove_command_under_each(self):
        self.auth_project()
        self.rule("aaa.md", '"docs/**"')
        self.commit("2026-06-29T12:00:00+00:00")
        lines = self.text().splitlines()
        first = next(i for i, line in enumerate(lines) if ".claude/rules/auth.md" in line)
        self.assertIn("quiet", lines[first])
        self.assertIn("git rm .claude/rules/auth.md", lines[first + 1])
        self.assertGreater(next(i for i, line in enumerate(lines) if "aaa.md" in line), first + 1)
        self.assertEqual(sum("git rm" in line for line in lines), 1)


class PathsGoneTest(TuneCase):
    def test_flagged_until_a_matching_file_is_committed(self):
        self.repo()
        self.rule("old.md", '["legacy/**", "*.xyz"]')
        self.commit("2026-06-29T12:00:00+00:00")
        row = self.rows()[".claude/rules/old.md"]
        self.assertEqual((row["flags"], row["remove"]), (["paths-gone"], "git rm .claude/rules/old.md"))
        self.write("legacy/a.py")
        self.commit("2026-06-29T13:00:00+00:00")
        row = self.rows()[".claude/rules/old.md"]
        self.assertEqual((row["flags"], row["remove"]), ([], None))

    def test_remove_quotes_a_file_name_a_shell_would_split(self):
        self.repo()
        self.rule("old one;x.md", '["legacy/**"]')
        self.commit()
        row = self.ok("tune")["rows"][0]
        self.assertEqual(row["file"], ".claude/rules/old one;x.md")
        self.assertEqual(row["remove"], "git rm '.claude/rules/old one;x.md'")


class ProblemsTest(TuneCase):
    def test_each_problem_is_a_warning_and_exit_0(self):
        self.auth_project()
        self.rule("broken.md", "[src/**")
        self.rule("five.md", "5")
        self.rule("mixed.md", "[src/**, 5]")
        self.write(".claude/rules/unclosed.md", "---\npaths: [src/**]\nno end\n")
        os.symlink(self.tmp / ".claude/rules/auth.md", self.tmp / ".claude/rules/link.md")
        os.symlink(self.tmp / "docs", self.tmp / ".claude/rules/linked-dir")
        self.commit("2026-06-29T12:00:00+00:00")
        self.write(".yanf/epics/e/updates/T-001/verify-7.md", "---\ntask: [T-001\n---\n")
        self.write(".yanf/epics/e/updates/T-002/verify-7.md", "---\ntask: T-002\ncreated: yesterday\n---\n")
        self.report("T-099", "2026-06-10T00:00:00Z")
        self.write(".yanf/epics/e/updates/T-001/verify-8.md",
                   "---\ntask: ../../x\ncreated: 2026-06-10T00:00:00Z\n---\n")
        data = self.ok("tune")
        rows = {r["file"]: r for r in data["rows"]}
        self.assertEqual(sorted(rows), [".claude/rules/auth.md", ".claude/rules/broken.md", ".claude/rules/five.md",
                                        ".claude/rules/mixed.md", ".claude/rules/unclosed.md"])
        for name in ("broken.md", "five.md", "mixed.md", "unclosed.md"):
            row = rows[f".claude/rules/{name}"]
            self.assertEqual((row["paths"], row["flags"], row["reports_in_area"]), (None, [], None), name)
            self.assertEqual(len([w for w in data["warnings"] if f".claude/rules/{name}" in w]), 1, name)
        self.assertEqual(len([w for w in data["warnings"] if "link.md" in w and "symlink" in w]), 1)
        self.assertEqual(len([w for w in data["warnings"] if "linked-dir" in w and "symlink" in w]), 1)
        skipped = [w for w in data["warnings"] if "verify report" in w]
        self.assertEqual(len(skipped), 1, data["warnings"])
        self.assertIn("4 verify report", skipped[0])
        self.assertEqual(len(data["warnings"]), 7, data["warnings"])
        self.assertEqual(rows[".claude/rules/auth.md"]["reports_in_area"], 5)
        text = self.text()
        self.assertNotIn("Traceback", text)
        self.assertIn("  ! ", text)

    def test_a_task_scope_git_refuses_is_a_warning(self):
        self.auth_project(reports=2)
        self.task("T-006", ["../outside/**"])
        self.report("T-006", "2026-06-11T00:00:00Z")
        data = self.ok("tune")
        self.assertEqual(data["rows"][0]["reports_in_area"], 2)
        self.assertEqual(len(data["warnings"]), 1, data["warnings"])
        self.assertIn("T-006", data["warnings"][0])

    def test_a_rules_directory_that_is_a_symlink_is_skipped(self):
        self.write("elsewhere/a.md", "---\npaths: [src/**]\n---\n")
        (self.tmp / ".claude").mkdir()
        os.symlink(self.tmp / "elsewhere", self.tmp / ".claude/rules")
        data = self.ok("tune")
        self.assertEqual(data["rows"], [])
        self.assertEqual(len(data["warnings"]), 1)
        self.assertIn("symlink", data["warnings"][0])

    def test_text_output_shows_control_characters_as_question_marks(self):
        self.write("src/a.py")
        self.rule("esc.md", '["src/\x1b[31m**"]')
        text = self.text()
        self.assertNotIn("\x1b", text)
        self.assertIn("src/?[31m**", text)


if __name__ == "__main__":
    unittest.main()
