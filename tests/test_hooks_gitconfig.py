"""The push hook's config rules (PRD guardrails-push-verify R5-R8).

An alias, an include or a push option set through git's config would get
around the one allowed push form (`git p`, `-o merge_when_pipeline_succeeds`
from config). The hook denies config overrides (`-c`, `--config-env`,
`GIT_CONFIG*`), `git config` writes of those keys, and edits of git's config
files. Every case runs through `hooks.handle` in T-013's test project, as the
main conversation and as the implementer, with the same decision for both.
The config rules don't read the caller, so the command tables run as the main
conversation only, except for the AGREE cases; the `test_hook_runs_no_subprocess`
pass without subprocesses still runs every case as both. File edits go through
`_edit`, which reads the caller, so they always run as both.
"""

import os
import tempfile
import shutil
from pathlib import Path
from unittest import mock

import helpers  # noqa: F401  (installs the subprocess guard when run alone)
from test_hooks_push import FORM, IMPL, PushHookCase

from yanf import hooks

ALLOWED = [
    "git config --get-all remote.origin.push",
    "git config --unset remote.origin.push",
    "git config user.name X",
    "git -c core.pager=cat log",
    "git config push.negotiate true",
    # Beyond the acceptance criteria: reads, removals and ordinary settings.
    "git config --get alias.p",
    "git config alias.p",
    "git config get alias.p",
    "git config list",
    "git config --list --show-origin",
    "git config -l",
    "git config --get-regexp '^alias\\.'",
    "git config --file .git/config --get-all remote.origin.push",
    "git config --global --unset-all alias.p",
    "git config unset alias.p",
    "git config --remove-section alias",
    "git config --global user.email a@example.com",
    "git config --type=bool core.bare false",
    'git config core.hooksPath "$HOME/hooks"',
    'git -c user.name="$NAME" commit -m x',
    "git config set user.name X",
    "git config --add safe.directory /x",
    "git config push.default simple",
    "cat .git/config",
    "grep -n alias ~/.gitconfig",
    "git -C .yanf/worktrees/T-001 config --get user.name",
    # Harness review: `-f` takes the file name, which isn't a key.
    "git config -f include.cfg user.name",
    "git config -f alias.cfg user.name X",
    # Harness review: only a write to a config file, or an assignment or export of GIT_CONFIG*, denies.
    "ls .git/ 2>/dev/null; git config --get user.name",
    "echo x > docs/git/config.md",
    "git grep GIT_CONFIG",
    'git commit -m "document GIT_CONFIG_COUNT"',
    "cp .git/config /tmp/backup",
    "git log > /tmp/out-$(date +%s).txt",
    # Harness review: git's builtin commands, as yanf's skills and charters run them.
    *[f'git -C "$wt" {sub}' for sub in (
        "diff", "log", "status", "add", "commit", "merge", "merge-tree", "rev-parse", "ls-files", "show",
        "fetch", "worktree", "config", "remote", "stash", "switch", "checkout", "branch", "tag", "cherry-pick",
        "restore", "clean", "grep", "blame", "describe", "shortlog", "notes", "apply", "am", "format-patch",
        "bisect", "reset", "rm", "mv", "merge-base", "for-each-ref", "symbolic-ref", "show-ref", "init",
        "clone", "pull", "rebase", "revert", "reflog", "gc", "help", "version", "var", "cat-file")],
    "git --version",
    "git",
    # Principal review: git's global options before a builtin.
    "git --no-pager log",
    "git -P diff",
    "git -p log",
    "git --literal-pathspecs status",
    "git --no-optional-locks status",
    "git --attr-source HEAD log",
    "git --attr-source=HEAD log",
    "git --bare log",
    # Principal review: a variable from the inherited environment, or assigned a plain value here.
    'out=/tmp/x.txt; echo hi > "$out"',
    'echo hi > "$TMPDIR/x"',
    'git log > "$out"',
    "echo x > $HOME/notes.txt",
    'for f in a b; do git show HEAD:$f > "$f"; done',
]

DENIED_CONFIG = [
    # Acceptance criteria: config.
    "git -c alias.p='push origin x:main' p",
    "git config alias.p 'push origin x:main'",
    "git config remote.origin.push refs/heads/x:refs/heads/main",
    "git config --add remote.origin.push x:main",
    "git config set remote.up.mirror true",
    "git config --global push.pushOption x",
    "git config include.path /tmp/x",
    "git config --file .git/config Remote.origin.Push x:main",
    "GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=push.pushOption GIT_CONFIG_VALUE_0=x git push origin a:a",
    "export GIT_CONFIG_PARAMETERS=\"'alias.p=push'\"; git p",
    # Acceptance criteria: more forms and targets.
    "git config --replace-all remote.origin.push x:main",
    "git config --worktree alias.p push",
    "git config --system push.pushOption x",
    "git config includeIf.gitdir:/x/.path /tmp/x",
    "git config IncludeIf.onbranch:x.path /tmp/x",
    "git --config-env alias.p=P status",
    "git --config-env=Alias.P=P status",
    "env GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=alias.p GIT_CONFIG_VALUE_0=push git p",
    # Beyond the acceptance criteria.
    "git -c include.path=/tmp/x p",
    "git -c includeIf.gitdir:/.path=/tmp/x p",
    "git -c PUSH.PUSHOPTION=x status",
    "git -c alias.p p",
    "git -c 'alias.p=!sh x.sh' p",
    "git -c al\\ias.p=x p",
    'git -c "$kv" p',
    "git -c help.autocorrect=immediate psuh origin a:main",
    "git config help.autocorrect immediate",
    "git config --local alias.p '!sh x.sh'",
    "git config -f .git/config alias.p x",
    "git config -f.git/config alias.p x",
    "git config --file=.git/config --add alias.p x",
    "git config --file --get alias.p x",
    "git config --comment c alias.p x",
    "git config --type bool alias.p true",
    "git config --repl remote.origin.push x:main",
    "git config --ad remote.origin.push x:main",
    "git config -e",
    "git config --global --edit",
    "git config edit",
    "git config --rename-section foo alias",
    "git config rename-section foo include",
    'git config "$k" x',
    "git config --add",
    "git -C .. config alias.p x",
    "sudo git config alias.p x",
    "git config set --append alias.p x",
    "git config -- alias.p x",
    "GIT_CONFIG_GLOBAL=/tmp/x git p",
    "GIT_CONFIG=/tmp/x git config --list; git p",
    "export GIT_CONFIG_COUNT; git status",
    "git_config_count=1 git status; GIT_CONFIG_NOSYSTEM=1 git status",
    "declare -x GIT_CONFIG_COUNT=1; git status",
    ": ${GIT_CONFIG_COUNT:=1}; git status",
]

# Harness review: an alias, or an external `git-<name>`, can come from config or a PATH the hook can't
# see (another repository, HOME, GIT_DIR, --git-dir), so only git's builtin commands may run.
DENIED_NOT_BUILTIN = [
    "git p",
    "git -C /tmp/evil p",
    "HOME=/tmp/h git p",
    "GIT_DIR=/tmp/evil git p",
    "git --git-dir=/tmp/evil p",
    "git --git-dir /tmp/evil p",
    "git psuh origin a:main",
    "sudo git p",
    "git status && git st",
    "git lfs ls-files",
    # Principal review: a global option's value read as the subcommand, and options the hook doesn't know.
    "git --attr-source status p",
    "git --frobnicate status p",
    "(cd /tmp/evil && git p)",
    "echo $(git p)",
]

DENIED_FILES = [
    "echo '[alias] p = push' >> .git/config",
    # Beyond the acceptance criteria.
    "printf '[alias]\\n\\tp = push\\n' >> ~/.gitconfig",
    "tee -a .git/config.worktree < x",
    "sed -i 's/x/y/' .git/worktrees/T-001/config.worktree",
    "cat x >> \"$XDG_CONFIG_HOME/git/config\"",
    "echo x >> ~/.config/git/config",
    "cd .git && echo '[alias] p = push' >> config",
    "cp /tmp/x .git/config",
    "mv /tmp/x .git/config",
    "ln -sf /tmp/x .git/config",
    "python3 -c \"open('.git/config', 'a').write('x')\"",
    "echo x >> .gi''t/config",
    "echo x > /etc/gitconfig",
    # Harness review: targets the shell builds.
    "cat x >> .git/conf*",
    "tee .git/config.work* < x",
    "echo x > $HOME/.gitconf?g",
    "cp /tmp/config .git/",
    "cp -t .git /tmp/config",
    "dd if=/tmp/x of=.git/config",
    # Principal review: brace expansion, HOME-like variables, and variables assigned here.
    "tee .git/{config,x} < x",
    "echo x > ${XDG_CONFIG_HOME}/git/config",
    'echo x > "$GIT_DIR/config"',
    'echo x > "$GIT_COMMON_DIR/config.worktree"',
    "d=.git; echo x >> $d/config",
    'f=$(git rev-parse --git-path config); echo x >> "$f"',
    'for f in .git/config; do echo x > "$f"; done',
    "echo x > ${out:-.git/config}",
    'echo x > "$TMPDIR/.git/config"',
]

# Without `git` in the text: decided outside the push check.
DENIED_FILES_NO_GIT = [
    "cp /tmp/x .g?t/config",
    "echo x >> .g[i]t/config",
    "echo x > ~/.config/g*/config",
    'f=$(mktemp); cat x > "$f"',
    'd=.g?t; echo x > "$d/config"',
    "tee ~/.{gitconfig,x} < x",
    "sed -i s/a/b/ .g*/config",
]

DENIED = DENIED_CONFIG + DENIED_FILES + DENIED_NOT_BUILTIN

# Cases that run as both callers inside main_caller_only() (PRD test-suite-speed R11): the first case of
# each table, and a read of a config file that isn't git. Every case of the tables runs as both callers in
# test_hook_runs_no_subprocess's pass without subprocesses, so each rule path keeps both callers there.
AGREE = {ALLOWED[0], "cat .git/config", DENIED_CONFIG[0], DENIED_FILES[0], DENIED_NOT_BUILTIN[0],
         DENIED_FILES_NO_GIT[0]}


class GitConfigCase(PushHookCase):
    agree = AGREE

    def setUp(self):
        super().setUp()
        self.home = Path(tempfile.mkdtemp(prefix="yanf-home-"))
        self.xdg = Path(tempfile.mkdtemp(prefix="yanf-xdg-"))
        self.addCleanup(shutil.rmtree, self.home, True)
        self.addCleanup(shutil.rmtree, self.xdg, True)
        env = mock.patch.dict(os.environ, {"HOME": str(self.home)})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("XDG_CONFIG_HOME", None)

    def run_tool(self, tool, agent=None, **tool_input):
        payload = {"hook_event_name": "PreToolUse", "cwd": str(self.tmp), "tool_name": tool,
                   "tool_input": tool_input}
        if agent:
            payload["agent_type"] = agent
        out, code = hooks.handle("pre-tool-use", payload)
        self.assertEqual(code, 0)
        if not out:
            return "allow", ""
        spec = out["hookSpecificOutput"]
        return spec["permissionDecision"], spec["permissionDecisionReason"]

    def decide_tool(self, tool, **tool_input):
        main = self.run_tool(tool, **tool_input)
        sub = self.run_tool(tool, IMPL, **tool_input)
        self.assertEqual(main, sub, (tool, tool_input))
        return main

    def file_cases(self):
        """(tool, tool_input) pairs that edit a git config file."""
        root = self.tmp.resolve()
        return [
            ("Write", {"file_path": str(root / ".git/config"), "content": "[alias]\n\tp = push\n"}),
            ("Write", {"file_path": str(root / ".git/config.worktree"), "content": "x"}),
            ("Edit", {"file_path": str(root / ".git/worktrees/T-001/config.worktree"),
                      "old_string": "a", "new_string": "b"}),
            ("Write", {"file_path": str(self.home / ".gitconfig"), "content": "x"}),
            ("Write", {"file_path": str(self.home / ".config/git/config"), "content": "x"}),
            ("MultiEdit", {"file_path": str(root / ".git/config"),
                           "edits": [{"old_string": "a", "new_string": "b"}]}),
            ("NotebookEdit", {"notebook_path": str(root / ".git/config"), "new_source": "x"}),
            # A relative path, resolved against the hook's cwd.
            ("Edit", {"file_path": ".git/config", "old_string": "a", "new_string": "b"}),
            # Beyond the acceptance criteria: config files git reads with HOME, XDG_CONFIG_HOME or
            # --git-dir pointed elsewhere, and the system file.
            ("Write", {"file_path": "/tmp/elsewhere/.gitconfig", "content": "x"}),
            ("Write", {"file_path": "/tmp/elsewhere/git/config", "content": "x"}),
            ("Write", {"file_path": "/tmp/elsewhere/.git/config", "content": "x"}),
            ("Write", {"file_path": "/tmp/elsewhere/r.git/config", "content": "x"}),
            ("Write", {"file_path": "/etc/gitconfig", "content": "x"}),
        ]


class ConfigBashTest(GitConfigCase):
    def test_allowed(self):
        with self.main_caller_only():
            for command in ALLOWED:
                with self.subTest(command=command):
                    self.assertEqual(self.decide(command), ("allow", ""))

    def test_denied_with_the_rule_and_the_allowed_form(self):
        with self.main_caller_only():
            for command in DENIED + DENIED_FILES_NO_GIT:
                with self.subTest(command=command):
                    decision, reason = self.decide(command)
                    self.assertEqual(decision, "deny")
                    self.assertIn(FORM, reason)
                    self.assertIn("yanf forge open", reason)

    def test_each_rule_is_named(self):
        cases = {
            "git -c alias.p='push origin x:main' p": "`-c alias.p`",
            "git --config-env=Alias.P=P status": "`--config-env alias.p`",
            "git config IncludeIf.onbranch:x.path /tmp/x": "`includeif.onbranch:x.path`",
            "git config --file .git/config Remote.origin.Push x:main": "`remote.origin.push`",
            "git config --replace-all remote.origin.push x:main": "`git config` write",
            "GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=push.pushOption GIT_CONFIG_VALUE_0=x git push origin a:a":
                "`GIT_CONFIG",
            "export GIT_CONFIG_PARAMETERS=\"'alias.p=push'\"; git p": "`GIT_CONFIG",
            "git config -e": "editor",
            "git config --comment c alias.p x": "`alias.p`",
            "git config --ad core.x y": "`--ad`",
            'git config "$k" x': "the shell",
            "echo '[alias] p = push' >> .git/config": "git config file",
            "cp /tmp/x .g?t/config": "git config file",
            "git -C /tmp/evil p": "aliases and external git commands",
            "git psuh origin a:main": "`git psuh`",
            "git --frobnicate status p": "`--frobnicate`",
        }
        for command, needle in cases.items():
            with self.subTest(command=command):
                self.assertIn(needle, self.decide(command)[1])

    def test_reads_and_removals_are_named_in_the_write_reason(self):
        _, reason = self.decide("git config alias.p 'push origin x:main'")
        self.assertIn("--get", reason)
        self.assertIn("--unset", reason)

    def test_git_as_an_argument_denies_only_a_protected_key(self):
        self.assertEqual(self.decide("grep -rn git config")[0], "allow")
        self.assertEqual(self.decide("echo git config user.name x")[0], "allow")
        self.assertEqual(self.decide("faketime 0 git config alias.p x")[0], "deny")

    def test_t013_reasons_unchanged_for_other_keys(self):
        _, reason = self.decide("git -c push.negotiate=true push origin a:a")
        self.assertIn("git config push.negotiate true", reason)


class ConfigFileTest(GitConfigCase):
    def test_config_file_edits_denied(self):
        for tool, tin in self.file_cases():
            with self.subTest(tool=tool, path=tin.get("file_path") or tin.get("notebook_path")):
                decision, reason = self.decide_tool(tool, **tin)
                self.assertEqual(decision, "deny")
                self.assertIn("git config file", reason)
                self.assertIn(FORM, reason)
                self.assertIn("yanf forge open", reason)

    def test_xdg_config_home(self):
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.xdg)}):
            for path in (self.xdg / "git/config", self.home / ".config/git/config"):
                with self.subTest(path=path):
                    self.assertEqual(self.decide_tool("Write", file_path=str(path), content="x")[0], "deny")

    def test_other_files_keep_their_rules(self):
        root = self.tmp.resolve()
        for rel in ("src/config.py", "config", "docs/git-config.md", ".github/config.yml", ".gitignore"):
            with self.subTest(rel=rel):
                self.assertEqual(self.run_tool("Write", file_path=str(root / rel), content="x"), ("allow", ""))
        # The implementer is still kept to its worktree, with the same reason as before.
        decision, reason = self.run_tool("Write", IMPL, file_path=str(root / "src/config.py"), content="x")
        self.assertEqual(decision, "deny")
        self.assertIn("worktree", reason)


class FailClosedConfigTest(GitConfigCase):
    def test_push_check_error_denies_config_commands(self):
        with mock.patch.object(hooks, "_git_push_violation", side_effect=RuntimeError("boom")):
            for command in DENIED + ["git config user.name X", "cat .git/config"]:
                with self.subTest(command=command):
                    decision, reason = self.decide(command)
                    self.assertEqual(decision, "deny")
                    self.assertIn(".yanf/cache/hook-errors.log", reason)
        self.assertIn("RuntimeError: boom", self.errors_log.read_text())

    def test_edit_check_error_fails_open(self):
        path = str(self.tmp.resolve() / ".git/config")
        with mock.patch.object(hooks, "_edit", side_effect=RuntimeError("edit boom")):
            self.assertEqual(self.decide_tool("Edit", file_path=path, old_string="a", new_string="b"),
                             ("allow", ""))
        self.assertIn("RuntimeError: edit boom", self.errors_log.read_text())

    def test_hook_runs_no_subprocess(self):
        expected = {c: "allow" for c in ALLOWED}
        expected.update({c: "deny" for c in DENIED + DENIED_FILES_NO_GIT})
        # Subprocesses run in this pass, so only the AGREE cases run as both callers; the pass without
        # subprocesses below runs every case as both.
        with self.main_caller_only():
            self.assertEqual({c: self.decide(c)[0] for c in expected}, expected)

        def boom(*a, **k):
            raise FileNotFoundError("no subprocess in the hook")

        with mock.patch("subprocess.run", side_effect=boom), mock.patch("subprocess.Popen", side_effect=boom):
            for command, decision in expected.items():
                with self.subTest(command=command):
                    self.assertEqual(self.decide(command)[0], decision)
            for tool, tin in self.file_cases():
                with self.subTest(tool=tool, tin=tin):
                    self.assertEqual(self.decide_tool(tool, **tin)[0], "deny")
        self.assertFalse(self.errors_log.exists())
