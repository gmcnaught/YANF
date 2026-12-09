"""The guardrails held by shared tools (T-175): pre-commit with pre-commit-hooks and gitleaks,
the CI hygiene job, and Claude Code permission rules in .claude/settings.json.

The pre-commit tests run the real tool on this repository's config in a temporary SHA-256
repository. Every planted value is made up at run time and never leaves that repository."""

import json
import os
import re
import secrets
import shutil
import string
import subprocess
import tempfile
import tomllib
import unittest
import unittest.mock
from pathlib import Path

import helpers
import test_forge_restack

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / ".pre-commit-config.yaml"
WORKFLOW = ROOT / ".github" / "workflows" / "test.yml"
PRE_COMMIT_VERSION = "4.7.0"
# The two commands CI's hygiene job runs (test_ci_runs_these_commands pins them to the workflow).
RUN_ALL = "pre-commit run --all-files"
RUN_SCAN = "pre-commit run --all-files --hook-stage manual gitleaks-dir"
NOT_INSTALLED = ("pre-commit is not installed. Fix: `pipx install pre-commit` or `uv tool install pre-commit` "
                 "(or install uv, and yanf check runs it through uvx)")


def pre_commit_argv(command):
    """A CI command as an argv for this machine: `pre-commit` itself, or through uvx."""
    words = command.split()
    if shutil.which("pre-commit"):
        return words
    if shutil.which("uvx"):
        return ["uvx", f"pre-commit@{PRE_COMMIT_VERSION}", *words[1:]]
    raise AssertionError(NOT_INSTALLED)


def alnum(n):
    return "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(n))


def fake_private_key():
    dashes, label = "-" * 5, "RSA PRIVATE " + "KEY"
    body = "\n".join(secrets.token_urlsafe(48) for _ in range(4))
    return f"{dashes}BEGIN {label}{dashes}\n{body}\n{dashes}END {label}{dashes}\n"


def fake_conflict():
    return "<" * 7 + " HEAD\nours\n" + "=" * 7 + "\ntheirs\n" + ">" * 7 + " other\n"


def fake_token_file():
    prefix = "gh" + "p_"
    return f'github_token = "{prefix}{alnum(36)}"\n'


class PreCommitTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.dir.cleanup)
        cls.repo = Path(cls.dir.name) / "repo"
        cls.repo.mkdir()
        cls.git("init", "-q", "--object-format=sha256", "-b", "main")
        shutil.copy(CONFIG, cls.repo / CONFIG.name)
        (cls.repo / "ok.toml").write_text("a = 1\n")
        cls.git("add", "-A")
        cls.git("commit", "-q", "-m", "base")

    @classmethod
    def git(cls, *args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                       cwd=cls.repo, check=True, capture_output=True)

    def run_hooks(self, command):
        # The `yanf validate` hook needs a YANF project; SKIP is pre-commit's own switch for one hook.
        p = subprocess.run(pre_commit_argv(command), cwd=self.repo, capture_output=True, text=True,
                           env={**os.environ, "SKIP": "yanf-validate"})
        return p.returncode, p.stdout + p.stderr

    def test_clean_repository_passes(self):
        code, out = self.run_hooks(RUN_ALL)
        self.assertEqual(code, 0, out)

    def test_each_planted_file_fails_its_hook(self):
        for name, content, hook in (
            ("deploy.pem", fake_private_key(), "detect-private-key"),
            ("merged.txt", fake_conflict(), "check-merge-conflict"),
            ("broken.toml", "a = = 1\n[unclosed\n", "check-toml"),
            ("settings.py", fake_token_file(), "gitleaks"),
        ):
            with self.subTest(hook=hook):
                path = self.repo / name
                path.write_text(content)
                self.git("add", name)
                try:
                    code, out = self.run_hooks(RUN_ALL)
                finally:
                    self.git("rm", "-q", "-f", "--cached", name)
                    path.unlink()
                self.assertEqual(code, 1, out)
                self.assertIn(hook, re.findall(r"^- hook id: (\S+)$", out, re.M), out)  # gitleaks sees keys too

    def test_ci_scan_fails_on_a_committed_secret(self):
        # At commit time gitleaks reads staged changes, so once a secret is committed RUN_ALL
        # passes. CI's second command reads every file's contents.
        (self.repo / "settings.py").write_text(fake_token_file())
        self.git("add", "settings.py")
        self.git("commit", "-q", "-m", "planted")
        self.addCleanup(self.git, "reset", "-q", "--hard", "HEAD~1")
        self.assertEqual(self.run_hooks(RUN_ALL)[0], 0)
        code, out = self.run_hooks(RUN_SCAN)
        self.assertEqual(code, 1, out)
        self.assertIn("settings.py", out)
        self.assertIn("leaks found: 1", out)


class GitHooksInstalledTest(helpers.ProjectTest):
    """`yanf commit` in a project whose git hooks run this config (`pre-commit install`).
    The install is into the test's temporary repository only."""

    def setUp(self):
        super().setUp()
        self.g("init", "-q", "--object-format=sha256", "-b", "main")
        config = CONFIG.read_text().replace("python3 plugins/yanf/bin/yanf", f"python3 {helpers.BIN}")
        (self.tmp / CONFIG.name).write_text(config)
        (self.tmp / "app.toml").write_text("a = 1\n")
        self.g("add", "-A")
        self.g("commit", "-q", "-m", "start")
        top = Path(self.g("rev-parse", "--path-format=absolute", "--git-common-dir").strip())
        self.assertEqual(top, (self.tmp / ".git").resolve())  # never this repository's shared hooks
        subprocess.run(pre_commit_argv("pre-commit install"), cwd=self.tmp, check=True, capture_output=True)

    def g(self, *args, check=True):
        p = subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.invalid", *args],
                           cwd=self.tmp, check=check, capture_output=True, text=True)
        return p.stdout if check else p

    def test_yanf_commit_passes_the_installed_hook(self):
        # The hook is live: a commit of a broken file is refused.
        (self.tmp / "app.toml").write_text("a = = 1\n")
        refused = self.g("commit", "-q", "-am", "broken", check=False)
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("check-toml", refused.stdout + refused.stderr)
        self.g("checkout", "-q", "--", "app.toml")

        self.ok("new", "intake", "An idea")
        env = {"GIT_AUTHOR_NAME": "T", "GIT_COMMITTER_NAME": "T",
               "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
        with unittest.mock.patch.dict(os.environ, env):
            d = self.ok("commit")
        self.assertTrue(d["committed"])
        self.assertIn(".yanf/intake/I-001.md", d["files"])
        self.assertIn("yanf: I-001 created", self.g("log", "-1", "--format=%s"))
        self.assertEqual(self.g("status", "--porcelain"), "")


class RestackWithGitHooksTest(test_forge_restack.RestackProject):
    """`yanf forge restack` in a project whose git hooks are pre-commit's. The branches carry no
    pre-commit config, so the installed hook refuses every commit that runs it: restack's merges
    get through because they don't run git hooks (CI covers what they produce)."""

    def test_restack_passes_with_git_hooks_installed(self):
        common = Path(self.rgit(self.tmp, "rev-parse", "--path-format=absolute", "--git-common-dir").strip())
        self.assertEqual(common, (self.tmp / ".git").resolve())  # never this repository's shared hooks
        subprocess.run(pre_commit_argv("pre-commit install"), cwd=self.tmp, check=True, capture_output=True)
        self.assertTrue((common / "hooks" / "pre-commit").is_file())
        refused = subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.invalid", "commit",
                                  "--allow-empty", "-m", "x"], cwd=self.worktree("B"), capture_output=True, text=True)
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn(".pre-commit-config.yaml", refused.stdout + refused.stderr)

        code, res = self.restack()
        self.assertEqual(code, 0, res)
        self.assertEqual({r["status"] for r in res["data"]["children"]}, {"restacked"})
        self.assertEqual(self.status("A"), "done")
        self.assertTrue(self.on_remote("main", "B"))
        self.assertTrue(self.on_remote("B", "C"))


class WiringTest(unittest.TestCase):
    def test_ci_runs_these_commands(self):
        text = WORKFLOW.read_text()
        self.assertIn(f"pip install pre-commit=={PRE_COMMIT_VERSION}", text)
        self.assertIn(f"run: {RUN_ALL}\n", text)
        self.assertIn(f"run: {RUN_SCAN}\n", text)

    def test_every_workflow_that_runs_the_suite_installs_pre_commit_first(self):
        # These tests need pre-commit; a workflow that runs them without it fails (release.yml did).
        suite, install = "python3 -m unittest discover", f"pip install pre-commit=={PRE_COMMIT_VERSION}"
        running = [p for p in sorted(WORKFLOW.parent.glob("*.yml")) if suite in p.read_text()]
        self.assertEqual([p.name for p in running], ["release.yml", "test.yml"])
        for path in running:
            with self.subTest(workflow=path.name):
                text = path.read_text()
                self.assertEqual(text.count(suite), 1)
                job = text[text.rindex("runs-on:", 0, text.index(suite)):text.index(suite)]  # the job's steps so far
                self.assertIn(install, job)

    def test_config_is_pinned_and_rewrites_nothing(self):
        text = CONFIG.read_text()
        ids = re.findall(r"^\s+- id: (\S+)", text, re.M)
        self.assertEqual(ids, ["check-merge-conflict", "check-yaml", "check-toml", "check-json",
                               "check-added-large-files", "detect-private-key", "gitleaks", "gitleaks",
                               "yanf-validate"])
        self.assertEqual(re.findall(r"^\s+rev: (\S+)", text, re.M), ["v6.0.0", "v8.30.1"])
        self.assertNotIn("no-commit-to-branch", ids)

    def test_the_config_init_offers_is_in_step_with_this_one(self):
        # /yanf:init shows other projects this config without the local `yanf validate` hook,
        # and both CI commands: the second is the only scan of committed files for secrets.
        skill = (ROOT / "plugins" / "yanf" / "skills" / "init" / "SKILL.md").read_text()
        offered = re.search(r"```yaml\n(.*?)```", skill, re.S).group(1)

        def lines(text):
            return [ln.split("  #")[0].strip() for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]

        self.assertEqual(lines(offered), lines(CONFIG.read_text().split("  - repo: local")[0]))
        self.assertIn("alias: gitleaks-dir", offered)
        self.assertIn(f"   {RUN_ALL}\n   {RUN_SCAN}\n", skill)

    def feedback_command(self):
        return tomllib.loads((ROOT / "yanf.toml").read_text())["feedback"]["hygiene"]

    def test_feedback_entry_names_the_fix_when_pre_commit_is_missing(self):
        with tempfile.TemporaryDirectory() as empty:
            p = subprocess.run(self.feedback_command(), shell=True, cwd=empty, capture_output=True, text=True,
                               env={"PATH": empty})
        self.assertEqual(p.returncode, 1)
        self.assertIn("error: pre-commit is not installed", p.stdout)
        self.assertIn("pipx install pre-commit", p.stdout)

    def test_feedback_entry_runs_the_ci_command_at_the_pinned_version(self):
        command = self.feedback_command()
        self.assertIn(f"then {RUN_ALL};", command)
        self.assertIn(f"uvx pre-commit@{PRE_COMMIT_VERSION} run --all-files;", command)


def rule_matches(rule, command):
    """Whether a Bash permission rule matches one simple command, as Claude Code's permissions
    documentation describes it: `*` is any text, the rule covers the whole command, and a single
    trailing ` *` (or `:*`) also matches the bare command."""
    pattern = re.fullmatch(r"Bash\((.*)\)", rule).group(1)
    if pattern.endswith(":*"):
        pattern = pattern[:-2] + " *"
    if pattern.count("*") == 1 and pattern.endswith(" *") and command == pattern[:-2]:
        return True
    return re.fullmatch(".*".join(map(re.escape, pattern.split("*"))), command, re.S) is not None


class PermissionRulesTest(unittest.TestCase):
    BRANCHES = ("yanf/managed-guardrails/T-175", "yanf/main/T-001", "yanf/main-fixes/T-002", "yanf/domain/T-003")

    @classmethod
    def setUpClass(cls):
        cls.settings = json.loads((ROOT / ".claude" / "settings.json").read_text())
        cls.deny = cls.settings["permissions"]["deny"]

    def stopped_by(self, command):
        return [r for r in self.deny if rule_matches(r, command)]

    def test_only_deny_rules_for_bash(self):
        self.assertEqual(list(self.settings), ["permissions"])
        self.assertEqual(list(self.settings["permissions"]), ["deny"])
        for rule in self.deny:
            with self.subTest(rule=rule):
                self.assertRegex(rule, r"^Bash\((git|gh|glab) [^()]+\)$")
                self.assertNotIn("yanf", rule)  # no rule for the approval command: it would end chat approvals

    def test_the_conductors_commands_are_not_stopped(self):
        commands = [
            "yanf forge open T-175",
            "python3 plugins/yanf/bin/yanf forge open T-175",
            "python3 plugins/yanf/bin/yanf forge restack T-175",
            'yanf gate approve T-175 --via chat --as "Grant McNaught" --quote "approve T-175"',
            'python3 plugins/yanf/bin/yanf gate approve prd/x --via chat --as Pat --quote "merge it to main"',
            "python3 plugins/yanf/bin/yanf commit",
            "git status",
            "git log --oneline main",
            "git fetch origin main",
            "git diff main...HEAD",
            'git commit -m "T-175: add the tools"',
            'git -C /w/T-175 commit -m "T-175: add the tools"',
            "gh pr view 12",
            "gh pr create --fill",
            "gh api repos/o/r/pulls/9",
        ]
        for b in self.BRANCHES:
            commands += [f"git push origin refs/heads/{b}:refs/heads/{b}",
                         f"git push -u origin refs/heads/{b}:refs/heads/{b}",
                         f"git -C /w/x push origin refs/heads/{b}:refs/heads/{b}"]
        for command in commands:
            with self.subTest(command=command):
                self.assertEqual(self.stopped_by(command), [])

    def test_the_usual_wrong_commands_are_stopped(self):
        for command in (
            "gh pr merge 12 --squash", "gh pr merge", "gh stack merge", "glab mr merge 3",
            "gh api -X PUT repos/o/r/pulls/9/merge", "glab api -X PUT projects/1/merge_requests/9/merge",
            "git push --force", "git push --force-with-lease origin x", "git push -f origin x",
            "git push origin x --force", "git push origin x -f", "git push origin +x", "git push --mirror",
            "git push origin main", "git push -u origin main", "git push origin HEAD:main",
            "git push origin HEAD:refs/heads/main", "git push origin refs/heads/main",
            "git -C /w push origin main", "git -C /w push origin x --force", "git -C /w push origin HEAD:main",
            "git commit --no-verify -m x", "git commit -m x --no-verify", "git commit -n -m x",
            "git -C /w commit -m x --no-verify",
        ):
            with self.subTest(command=command):
                self.assertNotEqual(self.stopped_by(command), [])


if __name__ == "__main__":
    unittest.main()
