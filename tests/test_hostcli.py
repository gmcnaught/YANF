"""hostcli: running gh, glab and git with backoff, redaction and a push guard."""

import ast
import contextlib
import json
import os
import subprocess
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

import doubles
import test_outgoing_body as rows  # T-059's credential rows: values built at run time (module, not its tests)
from helpers import ProjectTest, init_project, template_project, template_steps

from yanf import hooks, hostcli
from yanf.config import Config
from yanf.errors import YanfError, YanfFail


class RecordingClock:
    def __init__(self):
        self.sleeps = []

    def sleep(self, seconds):
        self.sleeps.append(seconds)


def push_repo(path):
    """The push fixture: base `develop`, a bare `remote.git` inside the project as origin, and the task branch
    checked out on one empty commit."""
    root = template_project(path)
    with open(root / "yanf.toml", "a", encoding="utf-8") as f:
        f.write('\n[git]\nbase = "develop"\n')
    git = lambda *a: subprocess.run(["git", *a], cwd=root, check=True, capture_output=True)  # noqa: E731
    git("init", "-q", "--bare", str(root / "remote.git"))
    git("init", "-q", "-b", "develop")
    with open(root / ".git" / "config", "a", encoding="utf-8") as f:
        f.write(f'[remote "origin"]\n\turl = {root / "remote.git"}\n\tfetch = +refs/heads/*:refs/remotes/origin/*\n')
    git("-c", "user.email=t@example.com", "-c", "user.name=T", "commit", "-q", "--allow-empty", "-m", "base")
    git("checkout", "-q", "-b", PushTest.BRANCH)


PUSH_TEMPLATE = template_steps(init_project, push_repo)


class FailingClock:
    def sleep(self, seconds):
        raise AssertionError(f"slept {seconds}s when no retry was expected")


class RunTest(unittest.TestCase):
    def setUp(self):
        self.hosts = doubles.install(self)
        self.clock = RecordingClock()

    def run_gh(self, *args):
        return hostcli.run(["gh", *args], clock=self.clock)

    def test_returns_code_stdout_stderr(self):
        self.hosts.script("gh", ["issue", "view"], stdout="out\n", stderr="err\n", code=3)
        r = self.run_gh("issue", "view", "7")
        self.assertEqual((r.code, r.stdout, r.stderr), (3, "out\n", "err\n"))
        code, out, err = r
        self.assertEqual(code, 3)
        self.assertEqual(self.hosts.calls("gh"), [["issue", "view", "7"]])
        self.assertEqual(self.clock.sleeps, [])

    def test_runs_in_cwd(self):
        r = hostcli.run(["git", "rev-parse", "--show-prefix"], cwd=Path(__file__).parent, clock=self.clock)
        self.assertEqual(r.code, 0)
        self.assertEqual(r.stdout.strip(), "tests/")

    def test_missing_cli_is_an_environment_error(self):
        with self.assertRaises(YanfError) as cm:
            hostcli.run(["yanf-no-such-cli", "issue", "list"], clock=self.clock)
        self.assertNotIsInstance(cm.exception, YanfFail)
        self.assertEqual(cm.exception.code, "no-cli")
        self.assertEqual(cm.exception.exit_code, 2)
        self.assertIn("yanf-no-such-cli", cm.exception.message)

    def test_empty_argv_is_a_usage_error(self):
        with self.assertRaises(YanfError) as cm:
            hostcli.run([], clock=self.clock)
        self.assertEqual(cm.exception.exit_code, 2)

    # -- rate limits ----------------------------------------------------------

    def test_rate_limit_backs_off_then_fails(self):
        self.hosts.script("gh", ["api"], stderr="gh: API rate limit exceeded for user\n", code=1)
        with self.assertRaises(YanfFail) as cm:
            self.run_gh("api", "repos/o/r")
        self.assertEqual(cm.exception.code, "rate-limited")
        self.assertEqual(cm.exception.exit_code, 1)
        self.assertEqual(self.clock.sleeps, [2, 4, 8])
        self.assertEqual(len(self.hosts.calls("gh")), 4)

    def test_each_rate_limit_wording(self):
        for text in hostcli.RATE_LIMIT_PATTERNS:
            with self.subTest(text=text):
                clock = RecordingClock()
                self.hosts.script("glab", ["api"], stderr=f"error: {text.upper()}\n", code=1)
                with self.assertRaises(YanfFail) as cm:
                    hostcli.run(["glab", "api", "x"], clock=clock)
                self.assertEqual(cm.exception.code, "rate-limited")
                self.assertEqual(clock.sleeps, [2, 4, 8])

    def test_success_on_a_retry_returns(self):
        limited = {"stderr": "HTTP 429: secondary rate limit", "code": 1}
        self.hosts.script("gh", ["api"], [limited, limited, {"stdout": "{\"ok\": true}"}])
        r = self.run_gh("api", "repos/o/r")
        self.assertEqual((r.code, r.stdout), (0, "{\"ok\": true}"))
        self.assertEqual(self.clock.sleeps, [2, 4])

    def test_rate_limit_text_on_success_is_not_retried(self):
        self.hosts.script("gh", ["issue", "view"], stdout="body mentions HTTP 429 Too Many Requests\n")
        r = hostcli.run(["gh", "issue", "view", "1"], clock=FailingClock())
        self.assertEqual(r.code, 0)

    def test_default_clock_is_replaceable_at_module_level(self):
        self.hosts.script("gh", ["api"], stderr="HTTP 429", code=1)
        saved = hostcli.CLOCK
        hostcli.CLOCK = self.clock
        try:
            with self.assertRaises(YanfFail):
                hostcli.run(["gh", "api", "x"])
        finally:
            hostcli.CLOCK = saved
        self.assertEqual(self.clock.sleeps, [2, 4, 8])

    # -- auth and reachability ----------------------------------------------

    def test_auth_failures(self):
        # (old test, cli, scripted prefix, stderr, argv, text the message keeps)
        cases = (
            ("auth_status_failure", "gh", ["auth", "status"], "You are not logged into any GitHub hosts.\n",
             ["gh", "auth", "status"], "not logged into any GitHub hosts"),
            ("http_401", "gh", ["api"], "gh: Bad credentials (HTTP 401)\n", ["gh", "api", "user"], "Bad credentials"),
            ("not_logged_in", "glab", ["mr"], "glab: not logged in to gitlab.com\n", ["glab", "mr", "list"], None),
        )
        for case, cli, prefix, stderr, argv, kept in cases:
            with self.subTest(case=case):
                self.hosts.script(cli, prefix, stderr=stderr, code=1)
                with self.assertRaises(YanfFail) as cm:
                    hostcli.run(argv, clock=FailingClock())
                self.assertEqual(cm.exception.code, "auth")
                if kept is not None:
                    self.assertIn(kept, cm.exception.message)

    def test_auth_status_success_returns(self):
        r = hostcli.run(["gh", "auth", "status"], clock=FailingClock())
        self.assertEqual(r.code, 0)

    def test_unreachable(self):
        for text in ("fatal: unable to access 'https://h/': Could not resolve host: h",
                     "Connection refused",
                     "error connecting to api.github.com: dial tcp: lookup api.github.com: no such host"):
            with self.subTest(text=text):
                self.hosts.script("gh", ["pr"], stderr=text + "\n", code=1)
                with self.assertRaises(YanfFail) as cm:
                    hostcli.run(["gh", "pr", "list"], clock=FailingClock())
                self.assertEqual(cm.exception.code, "unreachable")
                self.assertIn(text.split(":")[-1].strip(), cm.exception.message)

    def test_other_failures_are_returned(self):
        self.hosts.script("gh", ["pr", "view"], stderr="no pull requests found\n", code=1)
        r = hostcli.run(["gh", "pr", "view"], clock=FailingClock())
        self.assertEqual((r.code, r.stderr), (1, "no pull requests found\n"))

    def test_unscripted_call(self):
        r = hostcli.run(["glab", "issue", "list"], clock=FailingClock())
        self.assertEqual(r.code, 1)
        self.assertEqual(r.stderr, "unscripted: glab issue list\n")


class RedactionTest(unittest.TestCase):
    def setUp(self):
        self.hosts = doubles.install(self)

    def test_each_token_prefix(self):
        for prefix in ("ghp_", "gho_", "ghs_", "ghu_", "ghr_", "github_pat_", "glpat-",
                       "glrt-", "gldt-", "glptt-", "gloas-", "glft-"):
            with self.subTest(prefix=prefix):
                token = prefix + "AbC123_xyz-SENTINEL"
                self.assertEqual(hostcli.redact(f"token: {token} end"), "token: [redacted] end")

    def test_url_userinfo(self):
        url = "https://x-access-token:ghs_TESTSENTINEL@github.com/o/r.git"
        self.assertEqual(hostcli.redact(f"remote {url}"), "remote https://[redacted]@github.com/o/r.git")
        self.assertEqual(hostcli.redact("https://user:p@ss@host/x"), "https://[redacted]@host/x")
        self.assertEqual(hostcli.redact("https://oauth2:s3cret@gitlab.example.com/g/p"),
                         "https://[redacted]@gitlab.example.com/g/p")
        self.assertEqual(hostcli.redact("https://github.com/o/r and a@b.c"), "https://github.com/o/r and a@b.c")

    def test_userinfo_without_a_scheme(self):
        self.assertEqual(hostcli.redact("x-access-token:S3NT1NEL@github.com/o/r"), "[redacted]@github.com/o/r")
        self.assertEqual(hostcli.redact("remote: oauth2:S3NT1NEL@gitlab.com"), "remote: [redacted]@gitlab.com")
        self.assertEqual(hostcli.redact("git@github.com:o/r.git"), "git@github.com:o/r.git")
        self.assertEqual(hostcli.redact("mail a@b.c at 10:30"), "mail a@b.c at 10:30")
        self.assertEqual(hostcli.redact("x-access-token:S@github.com"), "[redacted]@github.com")
        self.assertEqual(hostcli.redact("user:p@ss@host/o/r"), "[redacted]@host/o/r")
        self.assertEqual(hostcli.redact("Note:bob@example.com"), "Note:bob@example.com")

    def test_token_query_parameters(self):
        self.assertEqual(hostcli.redact("GET https://api.github.com/user?access_token=S3NT1NEL&x=1"),
                         "GET https://api.github.com/user?access_token=[redacted]&x=1")
        self.assertEqual(hostcli.redact("/api/v4/projects?private_token=S3NT1NEL"),
                         "/api/v4/projects?private_token=[redacted]")
        self.assertEqual(hostcli.redact("?page=2&token=S3NT1NEL"), "?page=2&token=[redacted]")

    def test_authorization_headers(self):
        self.assertEqual(hostcli.redact("> Authorization: token S3NT1NEL"), "> Authorization: token [redacted]")
        self.assertEqual(hostcli.redact("authorization: Bearer S3NT1NEL\n"), "authorization: Bearer [redacted]\n")
        self.assertEqual(hostcli.redact("Authorization: S3NT1NEL"), "Authorization: [redacted]")
        self.assertEqual(hostcli.redact("PRIVATE-TOKEN: S3NT1NEL"), "PRIVATE-TOKEN: [redacted]")
        self.assertEqual(hostcli.redact('Authorization: Digest username="bob", nonce="n1", response="S3NT1NEL"\nnext'),
                         "Authorization: Digest [redacted]\nnext")
        self.assertEqual(hostcli.redact("Authorization: Bearer\nkeep this line"),
                         "Authorization: [redacted]\nkeep this line")

    def test_glpat_with_dotted_parts(self):
        self.assertEqual(hostcli.redact("glpat-abc123.01.xyz789 used."), "[redacted] used.")
        self.assertEqual(hostcli.redact("token ghp_abc123XYZ."), "token [redacted].")

    def test_more_gitlab_prefixes(self):
        for prefix in ("glcbt-", "glrtr-", "glimt-", "glagent-", "glsoat-"):
            with self.subTest(prefix=prefix):
                self.assertEqual(hostcli.redact(f"t={prefix}AbC123_xyz-SENTINEL;"), "t=[redacted];")

    def test_scheme_less_password_without_digits(self):
        self.assertEqual(hostcli.redact("deploy:correcthorsebattery@host"), "[redacted]@host")
        self.assertEqual(hostcli.redact("deploy:correcthorsebattery@git.example.com:2222/o/r"),
                         "[redacted]@git.example.com:2222/o/r")
        self.assertEqual(hostcli.redact("Note:bob@example.com"), "Note:bob@example.com")

    def test_scheme_less_userinfo_before_a_quote_or_paren(self):
        self.assertEqual(hostcli.redact('url "oauth2:S3CRET@gitlab.com"'), 'url "[redacted]@gitlab.com"')
        self.assertEqual(hostcli.redact("(oauth2:S3CRET@gitlab.com)"), "([redacted]@gitlab.com)")
        self.assertEqual(hostcli.redact("'oauth2:S3CRET@host'"), "'[redacted]@host'")

    def test_token_prefixes_inside_words_are_left_alone(self):
        for text in ("branch fix-glpat-check", "myglpat-checkout-flow", "see ghp_ docs", "glpat-short"):
            with self.subTest(text=text):
                self.assertEqual(hostcli.redact(text), text)
        self.assertEqual(hostcli.redact(doubles.SENTINEL), "[redacted]")

    def test_returned_output_is_redacted(self):
        r = hostcli.run(["gh", "auth", "status"], clock=FailingClock())
        self.assertIn("[redacted]", r.stdout)
        self.assertNotIn(doubles.SENTINEL, r.stdout + r.stderr)

    def test_raised_messages_are_redacted(self):
        url = "https://x-access-token:secret-word@github.com/o/r.git"
        self.hosts.script("gh", ["auth", "status"], stderr=f"token {doubles.SENTINEL} for {url} is invalid\n", code=1)
        with self.assertRaises(YanfFail) as cm:
            hostcli.run(["gh", "auth", "status"], clock=FailingClock())
        self.assertNotIn(doubles.SENTINEL, cm.exception.message)
        self.assertNotIn("secret-word", cm.exception.message)
        self.assertNotIn("x-access-token", cm.exception.message)

    def test_rate_limit_and_unreachable_messages_are_redacted(self):
        self.hosts.script("gh", ["api"], stderr=f"HTTP 429 for {doubles.SENTINEL}\n", code=1)
        with self.assertRaises(YanfFail) as cm:
            hostcli.run(["gh", "api", "x"], clock=RecordingClock())
        self.assertNotIn(doubles.SENTINEL, cm.exception.message)
        self.hosts.script("gh", ["pr"], stderr="dial tcp https://u:glpat-SENTINEL@h/\n", code=1)
        with self.assertRaises(YanfFail) as cm:
            hostcli.run(["gh", "pr", "list"], clock=FailingClock())
        self.assertNotIn("glpat-SENTINEL", cm.exception.message)

    def test_missing_cli_message_is_redacted(self):
        with self.assertRaises(YanfError) as cm:
            hostcli.run([f"no-such-{doubles.SENTINEL}"], clock=FailingClock())
        self.assertNotIn(doubles.SENTINEL, cm.exception.message)


class StripUrlCredentialsTest(unittest.TestCase):
    def test_https(self):
        self.assertEqual(hostcli.strip_url_credentials("https://x-access-token:ghs_TESTSENTINEL@github.com/o/r.git"),
                         "https://github.com/o/r.git")
        self.assertEqual(hostcli.strip_url_credentials("https://user@gitlab.com:8443/g/p.git"),
                         "https://gitlab.com:8443/g/p.git")
        self.assertEqual(hostcli.strip_url_credentials("https://github.com/o/r.git"), "https://github.com/o/r.git")

    def test_ssh(self):
        self.assertEqual(hostcli.strip_url_credentials("ssh://git:tok@github.com:22/o/r.git"),
                         "ssh://github.com:22/o/r.git")
        self.assertEqual(hostcli.strip_url_credentials("git@github.com:o/r.git"), "github.com:o/r.git")
        self.assertEqual(hostcli.strip_url_credentials("github.com:o/r.git"), "github.com:o/r.git")


class PushTest(ProjectTest):
    BRANCH = "yanf/login/A"

    init = False  # the project and its bare remote come from PUSH_TEMPLATE, built once per class

    def setUp(self):
        super().setUp()
        self.fresh_project()

    def fresh_project(self):
        """This test's own copy of the template (origin repointed at its copy of remote.git), and fresh doubles."""
        self.use_template(PUSH_TEMPLATE)
        self.bare = self.tmp / "remote.git"
        self.config = Config.load(self.tmp)
        if getattr(self, "hosts", None) is not None:
            self.hosts.cleanup()  # a new git double would otherwise run the old one, which logs too
        self.hosts = doubles.install(self)

    def task(self, branch):
        meta = {"id": "A"}
        if branch is not ...:
            meta["branch"] = branch
        return SimpleNamespace(ref="A", meta=meta)

    def pushes(self):
        return [a for a in self.hosts.calls("git") if "push" in a and "remote" not in a]

    def refuse(self, branch):
        with self.assertRaises(YanfFail) as cm:
            hostcli.push(self.config, self.task(branch), self.tmp)
        self.assertEqual(cm.exception.code, "unsafe-push")
        self.assertEqual(self.hosts.calls("git"), [], f"git ran for {branch!r}")
        return cm.exception

    def remote_refs(self):
        out = subprocess.run(["git", "for-each-ref", "--format=%(refname) %(objectname)"], cwd=self.bare,
                             capture_output=True, text=True, check=True).stdout
        return dict(line.split() for line in out.splitlines())

    def local_sha(self, ref):
        return subprocess.run(["git", "rev-parse", ref], cwd=self.tmp, capture_output=True, text=True,
                              check=True).stdout.strip()

    def test_pushes_the_task_branch_and_nothing_else(self):
        r = hostcli.push(self.config, self.task(self.BRANCH), self.tmp)
        self.assertEqual(r.code, 0, r.stderr)
        spec = f"refs/heads/{self.BRANCH}:refs/heads/{self.BRANCH}"
        self.assertEqual(self.pushes(), [["-c", "push.pushOption=", "push", "--no-follow-tags",
                                          "--no-recurse-submodules", "-u", "origin", spec]])
        self.assertEqual(self.remote_refs(), {f"refs/heads/{self.BRANCH}": self.local_sha(self.BRANCH)})

    def test_refs_heads_prefix_pushes_the_same_branch(self):
        r = hostcli.push(self.config, self.task(f"refs/heads/{self.BRANCH}"), self.tmp)
        self.assertEqual(r.code, 0, r.stderr)
        self.assertEqual(list(self.remote_refs()), [f"refs/heads/{self.BRANCH}"])

    def env_config(self, *pairs):
        """Set git config through GIT_CONFIG_COUNT/KEY/VALUE for this test."""
        env = {"GIT_CONFIG_COUNT": str(len(pairs))}
        for i, (k, v) in enumerate(pairs):
            env[f"GIT_CONFIG_KEY_{i}"], env[f"GIT_CONFIG_VALUE_{i}"] = k, v
        saved = {k: os.environ.get(k) for k in env}
        self.addCleanup(lambda: [os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
                                 for k, v in saved.items()])
        os.environ.update(env)

    def file_config(self, *pairs):
        for k, v in pairs:
            self.git("config", "--add", k, v)

    def seed_main(self):
        """Give the remote a main branch, then move the task branch past it."""
        subprocess.run(["git", "push", "-q", "origin", "develop:refs/heads/main"], cwd=self.tmp, check=True,
                       capture_output=True)
        self.git("-c", "user.email=t@example.com", "-c", "user.name=T", "commit", "-q", "--allow-empty", "-m", "work")
        return self.remote_refs()["refs/heads/main"]

    def assert_only_the_branch_moved(self, main_sha):
        refs = self.remote_refs()
        self.assertEqual(refs.get("refs/heads/main"), main_sha, "main moved")
        self.assertEqual(refs.get(f"refs/heads/{self.BRANCH}"), self.local_sha(self.BRANCH))
        self.assertEqual(set(refs), {"refs/heads/main", f"refs/heads/{self.BRANCH}"})

    REDIRECT = f"+refs/heads/{BRANCH}:refs/heads/main"

    def each_config(self, check):
        """Run `check(configure)` with the config in .git/config, then, on a fresh copy, in the environment."""
        for where, configure in (("git config", self.file_config), ("environment", self.env_config)):
            with self.subTest(where=where):
                if where == "environment":
                    self.fresh_project()
                check(configure)

    def check_refmap(self, configure):
        main_sha = self.seed_main()
        configure(("remote.origin.push", self.REDIRECT))
        r = hostcli.push(self.config, self.task(self.BRANCH), self.tmp)
        self.assertEqual(r.code, 0, r.stderr)
        self.assert_only_the_branch_moved(main_sha)

    def test_a_push_refmap_cannot_redirect_the_push(self):
        self.each_config(self.check_refmap)

    def test_a_mirror_remote_cannot_turn_the_push_into_a_mirror(self):
        main_sha = self.seed_main()
        self.git("config", "remote.origin.mirror", "true")
        r = hostcli.push(self.config, self.task(self.BRANCH), self.tmp)
        self.assertNotEqual(r.code, 0, "a mirror remote with an explicit refspec should fail")
        refs = self.remote_refs()
        self.assertEqual(refs.get("refs/heads/main"), main_sha)
        self.assertLessEqual(set(refs), {"refs/heads/main", f"refs/heads/{self.BRANCH}"})

    # -- config that would widen the push ------------------------------------

    def tag_the_branch(self):
        self.git("-c", "user.email=t@example.com", "-c", "user.name=T", "tag", "-a", "v9", "-m", "release")

    def check_follow_tags(self, configure):
        main_sha = self.seed_main()
        self.tag_the_branch()
        configure(("push.followTags", "true"))
        r = hostcli.push(self.config, self.task(self.BRANCH), self.tmp)
        self.assertEqual(r.code, 0, r.stderr)
        self.assert_only_the_branch_moved(main_sha)

    def test_follow_tags_pushes_no_tags(self):
        self.each_config(self.check_follow_tags)

    def record_push_options(self):
        """A pre-receive hook on the remote that records the push options it gets."""
        subprocess.run(["git", "config", "receive.advertisePushOptions", "true"], cwd=self.bare, check=True)
        log = self.tmp / "push-options.log"
        hook = self.bare / "hooks" / "pre-receive"
        hook.write_text('#!/bin/sh\nn=${GIT_PUSH_OPTION_COUNT:-0}\necho "count=$n" >> "%s"\n'
                        'i=0\nwhile [ "$i" -lt "$n" ]; do eval "echo \\$GIT_PUSH_OPTION_$i" >> "%s"; i=$((i+1)); done\n'
                        'cat >/dev/null\n' % (log, log))
        hook.chmod(0o755)
        return log

    def test_the_push_option_recorder_works(self):
        log = self.record_push_options()
        subprocess.run(["git", "push", "-q", "-o", "ci.skip", "origin", "develop:refs/heads/probe"], cwd=self.tmp,
                       check=True, capture_output=True)
        self.assertEqual(log.read_text().split(), ["count=1", "ci.skip"])

    def check_push_options(self, configure):
        main_sha = self.seed_main()
        log = self.record_push_options()
        configure(("push.pushOption", "merge_request.merge_when_pipeline_succeeds"), ("push.pushOption", "ci.skip"))
        r = hostcli.push(self.config, self.task(self.BRANCH), self.tmp)
        self.assertEqual(r.code, 0, r.stderr)
        self.assertEqual(log.read_text().split(), ["count=0"])
        self.assert_only_the_branch_moved(main_sha)

    def test_push_options_never_reach_the_remote(self):
        self.each_config(self.check_push_options)

    def refuse_url(self):
        with self.assertRaises(YanfFail) as cm:
            hostcli.push(self.config, self.task(self.BRANCH), self.tmp)
        self.assertEqual(cm.exception.code, "unsafe-push")
        self.assertEqual(self.pushes(), [])
        self.assertEqual(self.remote_refs(), {})
        return cm.exception

    def test_push_refuses_a_separate_push_url(self):
        other = self.tmp / "other.git"
        subprocess.run(["git", "init", "-q", "--bare", str(other)], check=True)
        self.git("remote", "set-url", "--push", "origin", str(other))
        self.assertIn("push URL", self.refuse_url().message)

    def test_push_refuses_push_instead_of(self):
        self.git("config", f"url.{self.tmp}/elsewhere/.pushInsteadOf", str(self.tmp) + "/")
        self.refuse_url()

    def test_push_url_refusal_is_redacted(self):
        self.git("remote", "set-url", "--push", "origin", "https://x-access-token:ghs_TESTSENTINEL1@example.invalid/o/r")
        message = self.refuse_url().message
        self.assertNotIn("ghs_TESTSENTINEL1", message)
        self.assertNotIn("x-access-token", message)

    def bare_refs(self, bare):
        out = subprocess.run(["git", "for-each-ref", "--format=%(refname)"], cwd=bare, capture_output=True,
                             text=True, check=True).stdout
        return out.split()

    def test_push_refuses_two_fetch_urls(self):
        other = self.tmp / "other.git"
        subprocess.run(["git", "init", "-q", "--bare", str(other)], check=True)
        self.git("config", "--add", "remote.origin.url", str(other))
        self.assertIn("exactly one", self.refuse_url().message)
        self.assertEqual(self.bare_refs(other), [])

    def test_push_refuses_two_push_urls(self):
        self.git("config", "--add", "remote.origin.pushurl", str(self.bare))
        self.git("config", "--add", "remote.origin.pushurl", str(self.bare))
        self.refuse_url()

    def test_push_url_comparison_uses_raw_urls(self):
        fetch = self.tmp / "h" / "glpat-aaaaaaaaaaaa" / "r"
        push = self.tmp / "h" / "glpat-bbbbbbbbbbbb" / "r"
        for d in (fetch, push):
            subprocess.run(["git", "init", "-q", "--bare", str(d)], check=True)
        self.git("remote", "set-url", "origin", str(fetch))
        self.git("remote", "set-url", "--push", "origin", str(push))
        message = self.refuse_url().message
        self.assertNotIn("glpat-aaaaaaaaaaaa", message)
        self.assertNotIn("glpat-bbbbbbbbbbbb", message)
        self.assertEqual(self.bare_refs(fetch), [])
        self.assertEqual(self.bare_refs(push), [])

    def test_push_refuses_without_an_origin(self):
        self.git("remote", "remove", "origin")
        self.refuse_url()

    def test_push_refuses_unsafe_branches(self):
        # Each case is an old test; its names are refused before git runs.
        cases = (
            ("a_task_with_no_branch", (..., None, "", "   ")),
            ("head", ("HEAD", "refs/heads/HEAD", "@")),
            ("main", ("main", "refs/heads/main", "heads/main")),
            ("master", ("master", "refs/heads/master")),
            ("the_configured_base", ("develop", "refs/heads/develop")),
            ("force", ("-f", "--force", "--force-with-lease", "--force-if-includes")),
            ("mirror", ("--mirror",)),
            ("all", ("--all",)),
            ("delete", ("--delete", "-d")),
            ("a_plus_refspec", ("+" + self.BRANCH,)),
            ("a_colon_refspec", (f"{self.BRANCH}:main", f":{self.BRANCH}")),
            ("other_unsafe_names", ("a b", "x\nmain", "a..b", "a@{1}", "a~1", "a^", "a*", "a?", "a[1]", "a\\b", "/x",
                                    42)),
        )
        for case, names in cases:
            for name in names:
                with self.subTest(case=case, name=name):
                    self.refuse(name)

    # -- T-021: pushing a named commit -------------------------------------------

    def test_a_named_sha_is_pushed_without_u(self):
        verified = self.local_sha(self.BRANCH)
        self.git("-c", "user.email=t@example.com", "-c", "user.name=T", "commit", "-q", "--allow-empty", "-m", "later")
        self.assertNotEqual(self.local_sha(self.BRANCH), verified)
        r = hostcli.push(self.config, self.task(self.BRANCH), self.tmp, sha=verified)
        self.assertEqual(r.code, 0, r.stderr)
        self.assertEqual(self.pushes(), [["-c", "push.pushOption=", "push", "--no-follow-tags",
                                          "--no-recurse-submodules", "origin",
                                          f"{verified}:refs/heads/{self.BRANCH}"]])
        self.assertEqual(self.remote_refs(), {f"refs/heads/{self.BRANCH}": verified})

    def test_a_named_sha_with_a_refs_heads_branch_pushes_the_same_branch(self):
        sha = self.local_sha(self.BRANCH)
        r = hostcli.push(self.config, self.task(f"refs/heads/{self.BRANCH}"), self.tmp, sha=sha)
        self.assertEqual(r.code, 0, r.stderr)
        self.assertEqual(self.pushes()[0][-1], f"{sha}:refs/heads/{self.BRANCH}")
        self.assertEqual(self.remote_refs(), {f"refs/heads/{self.BRANCH}": sha})

    def test_a_sha_that_isnt_a_full_hex_sha_is_refused_without_git(self):
        sha = self.local_sha(self.BRANCH)
        bad = ("", " ", sha[:39], sha + "0", sha[:12], "z" * 40, sha.upper(), f" {sha}", f"{sha}\n",
               "HEAD", "refs/heads/main", f"+{sha}", f"{sha}:refs/heads/main", "-" + sha[1:], "a" * 63, "a" * 65,
               40, ["a" * 40])
        before = len(self.hosts.calls("git"))
        for value in bad:
            with self.subTest(sha=value), self.assertRaises(YanfFail) as cm:
                hostcli.push(self.config, self.task(self.BRANCH), self.tmp, sha=value)
            self.assertEqual(cm.exception.code, "unsafe-push")
            self.assertEqual(self.hosts.calls("git")[before:], [], f"git ran for {value!r}")
        self.assertEqual(self.remote_refs(), {})

    def test_a_64_character_sha_passes_the_shape_check(self):
        # A sha-256 repository's commit id: the shape is accepted, so git runs (and this sha-1 repo rejects it).
        r = hostcli.push(self.config, self.task(self.BRANCH), self.tmp, sha="a" * 64)
        self.assertNotEqual(r.code, 0)
        self.assertEqual(self.pushes()[0][-1], f"{'a' * 64}:refs/heads/{self.BRANCH}")
        self.assertEqual(self.remote_refs(), {})

    def test_a_named_sha_keeps_every_branch_guard(self):
        sha = self.local_sha(self.BRANCH)
        before = len(self.hosts.calls("git"))
        for name in ("main", "refs/heads/develop", "master", "HEAD", "-f", "+x", f"{self.BRANCH}:main", None, ""):
            with self.subTest(name=name), self.assertRaises(YanfFail) as cm:
                hostcli.push(self.config, self.task(name), self.tmp, sha=sha)
            self.assertEqual(cm.exception.code, "unsafe-push")
            self.assertEqual(self.hosts.calls("git")[before:], [], f"git ran for {name!r}")

    def test_a_named_sha_keeps_the_push_url_pin(self):
        other = self.tmp / "elsewhere.git"
        subprocess.run(["git", "init", "-q", "--bare", str(other)], check=True)
        self.git("remote", "set-url", "--push", "origin", str(other))
        with self.assertRaises(YanfFail) as cm:
            hostcli.push(self.config, self.task(self.BRANCH), self.tmp, sha=self.local_sha(self.BRANCH))
        self.assertEqual(cm.exception.code, "unsafe-push")
        self.assertIn("push URL", cm.exception.message)
        self.assertEqual(self.pushes(), [])
        self.assertEqual(self.remote_refs(), {})

    def test_a_named_sha_keeps_tags_and_push_options_off(self):
        main_sha = self.seed_main()
        self.tag_the_branch()
        log = self.record_push_options()
        self.file_config(("push.followTags", "true"), ("push.pushOption", "ci.skip"),
                         ("remote.origin.push", self.REDIRECT))
        r = hostcli.push(self.config, self.task(self.BRANCH), self.tmp, sha=self.local_sha(self.BRANCH))
        self.assertEqual(r.code, 0, r.stderr)
        self.assertEqual(log.read_text().split(), ["count=0"])
        self.assert_only_the_branch_moved(main_sha)

    def test_protected_set_agrees_with_the_hook(self):
        self.assertEqual(hostcli.protected_branches(self.config), {"main", "master", "develop"})
        for name in sorted(hostcli.protected_branches(self.config)):
            with self.subTest(name=name):
                self.assertIsNotNone(hooks._git_push_violation(self.config, f"git push -u origin {name}"))
                self.refuse(name)
        self.assertIsNone(hooks._git_push_violation(
            self.config, f"git push origin refs/heads/{self.BRANCH}:refs/heads/{self.BRANCH}"))

    def test_hostcli_does_not_import_hooks(self):
        src = Path(hostcli.__file__).read_text(encoding="utf-8")
        self.assertNotIn("hooks", [w.strip(",") for line in src.splitlines()
                                   if line.startswith(("import", "from")) for w in line.split()])

    def test_sentinel_never_reaches_state(self):
        hostcli.run(["gh", "auth", "status"], clock=FailingClock())
        hostcli.push(self.config, self.task(self.BRANCH), self.tmp)
        for p in [*(self.tmp / ".yanf").rglob("*"), self.tmp / "yanf.toml"]:
            if p.is_file():
                self.assertNotIn(doubles.SENTINEL, p.read_text(encoding="utf-8", errors="replace"), str(p))


class RunForParseTest(unittest.TestCase):
    """T-058: `run_for_parse` returns stdout as the host printed it, for parsing only."""

    TOKEN = "ghp_" + "AbC123_xyz-PARSE"
    # one compact JSON line, as `gh api` prints a comment list: redacting it would break the JSON
    LISTED = ('[{"id": 1, "body": "Authorization: Digest x"}, {"id": 2, "body": "see ?token=x\\"y and '
              + TOKEN + '"}]')

    def setUp(self):
        self.hosts = doubles.install(self)
        self.clock = RecordingClock()

    def parse(self, *args, clock=None):
        return hostcli.run_for_parse(["gh", *args], clock=clock or self.clock)

    def test_stdout_is_returned_as_printed_and_stderr_is_redacted(self):
        self.hosts.script("gh", ["api"], stdout=self.LISTED, stderr=f"warning: {self.TOKEN} is old\n", code=3)
        r = self.parse("api", "x")
        self.assertEqual((r.code, r.ok, r.stdout), (3, False, self.LISTED))
        self.assertEqual(r.stderr, "warning: [redacted] is old\n")
        self.assertNotEqual(hostcli.run(["gh", "api", "x"], clock=self.clock).stdout, self.LISTED)  # `run` redacts
        code, out, err = r
        self.assertEqual((code, out), (3, self.LISTED))
        self.assertEqual(self.clock.sleeps, [])

    def test_a_successful_call_is_ok_and_runs_in_cwd(self):
        self.hosts.script("gh", ["api"], stdout=self.LISTED)
        r = hostcli.run_for_parse(["gh", "api", "x"], cwd=Path(__file__).parent, clock=FailingClock())
        self.assertEqual((r.code, r.ok, r.stdout, r.stderr), (0, True, self.LISTED, ""))
        self.assertEqual(self.hosts.calls_with_cwd("gh"), [(["api", "x"], os.path.realpath(Path(__file__).parent))])

    def test_rate_limits_are_retried_then_fail_as_run_does(self):
        self.hosts.script("gh", ["api"], stderr=f"HTTP 429 for {self.TOKEN}\n", code=1)
        with self.assertRaises(YanfFail) as cm:
            self.parse("api", "user")
        self.assertEqual((cm.exception.code, cm.exception.exit_code), ("rate-limited", 1))
        self.assertEqual(self.clock.sleeps, [2, 4, 8])
        self.assertEqual(len(self.hosts.calls("gh")), 4)
        self.assertNotIn(self.TOKEN, cm.exception.message)
        self.assertIn("[redacted]", cm.exception.message)

    def test_success_on_a_retry_returns_the_raw_reply(self):
        limited = {"stderr": "HTTP 429: secondary rate limit", "code": 1}
        self.hosts.script("gh", ["api"], [limited, {"stdout": self.LISTED}])
        self.assertEqual(self.parse("api", "x").stdout, self.LISTED)
        self.assertEqual(self.clock.sleeps, [2])

    def test_auth_and_unreachable_are_raised_as_run_raises_them_with_redacted_messages(self):
        url = "https://x-access-token:secret-word@github.com/o/r.git"
        for code, stderr in (("auth", f"gh: Bad credentials (HTTP 401) {self.TOKEN} {url}\n"),
                             ("unreachable", f"dial tcp: no such host {self.TOKEN} {url}\n")):
            with self.subTest(code):
                self.hosts.script("gh", ["api"], stderr=stderr, code=1)
                with self.assertRaises(YanfFail) as cm:
                    self.parse("api", "user", clock=FailingClock())
                with self.assertRaises(YanfFail) as same:
                    hostcli.run(["gh", "api", "user"], clock=FailingClock())
                self.assertEqual((cm.exception.code, cm.exception.exit_code), (code, 1))
                self.assertEqual(cm.exception.message, same.exception.message)
                for hidden in (self.TOKEN, "secret-word", "x-access-token"):
                    self.assertNotIn(hidden, cm.exception.message)

    def test_a_raised_message_never_carries_stdout(self):
        # `run` falls back to (redacted) stdout for its reason when stderr is empty; the parse
        # helper doesn't, so text a host printed on stdout can't reach an error message
        for code, stdout in (("auth", "HTTP 401 someone's words"), ("unreachable", "dial tcp someone's words"),
                             ("rate-limited", "HTTP 429 someone's words")):
            with self.subTest(code):
                self.hosts.script("gh", ["api"], stdout=stdout, code=1)
                with self.assertRaises(YanfFail) as cm:
                    self.parse("api", "x", clock=RecordingClock())
                self.assertEqual(cm.exception.code, code)
                self.assertNotIn("someone", cm.exception.message)
                self.assertIn("exit 1", cm.exception.message)

    def test_other_failures_are_returned(self):
        self.hosts.script("gh", ["api"], stderr="gh: Resource not accessible by integration (HTTP 403)\n", code=1)
        r = self.parse("api", "user", clock=FailingClock())
        self.assertEqual((r.code, r.stderr), (1, "gh: Resource not accessible by integration (HTTP 403)\n"))

    def test_missing_cli_and_empty_argv_are_environment_errors(self):
        with self.assertRaises(YanfError) as cm:
            hostcli.run_for_parse([f"no-such-{doubles.SENTINEL}", "api"], clock=FailingClock())
        self.assertEqual((cm.exception.code, cm.exception.exit_code), ("no-cli", 2))
        self.assertNotIn(doubles.SENTINEL, cm.exception.message)
        with self.assertRaises(YanfError) as cm:
            hostcli.run_for_parse([], clock=FailingClock())
        self.assertEqual(cm.exception.exit_code, 2)

    def test_it_returns_its_own_type_not_completed(self):
        self.hosts.script("gh", ["api"], stdout=self.LISTED)
        r = self.parse("api", "x")
        self.assertIsInstance(r, hostcli.Unredacted)
        self.assertNotIsInstance(r, hostcli.Completed)
        self.assertIsInstance(hostcli.run(["gh", "api", "x"], clock=self.clock), hostcli.Completed)


RAW_NAMES = ("run_for_parse", "_gh_raw", "_run_raw")  # every way to host output that isn't redacted
LIB = Path(hostcli.__file__).parent.parent  # plugins/yanf/lib
# (file, the function it is in, name) -> uses. Each is a direct call: `name(…)` or `x.name(…)`.
RAW_CALLS = {
    ("yanf/hostcli.py", "run", "_run_raw"): 1,
    ("yanf/hostcli.py", "run_for_parse", "_run_raw"): 1,
    ("yanf/hostcli.py", "_remote_urls", "_run_raw"): 1,  # the push guard's URL comparison
    ("yanf/trackers/github.py", "GitHubTracker._gh_raw", "run_for_parse"): 1,
    ("yanf/trackers/github.py", "GitHubTracker._account_id", "_gh_raw"): 1,
    ("yanf/trackers/github.py", "GitHubTracker._comments", "_gh_raw"): 1,
}
RAW_DEFS = {("yanf/hostcli.py", "run_for_parse"), ("yanf/hostcli.py", "_run_raw"),
            ("yanf/trackers/github.py", "GitHubTracker._gh_raw")}


def raw_uses(sources):
    """Where `{path: source}` reaches unredacted host output: `(calls, defs, problems)`.

    `calls` counts direct calls of a RAW_NAMES name by `(path, enclosing function, name)` and
    `defs` is where one is defined. `problems` is every other mention, each a way around the
    count: an import of the name (aliased or not), the name read without being called (`raw =
    self._gh_raw`), assigned or deleted, or the bare name as a string (`getattr(x, "_gh_raw")`).
    """
    calls, defs, problems = {}, set(), []

    def visit(path, node, scope, called):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            inner = (*scope, node.name)
            if node.name in RAW_NAMES:
                defs.add((path, ".".join(inner)))
            for child in ast.iter_child_nodes(node):
                visit(path, child, inner, False)
            return
        where = ".".join(scope) or "<module>"
        name = None
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                if alias.name.split(".")[-1] in RAW_NAMES or alias.asname in RAW_NAMES:
                    problems.append(f"{path}: {where} imports {alias.name}")
        elif isinstance(node, ast.Name):
            name = node.id
        elif isinstance(node, ast.Attribute):
            name = node.attr
        elif isinstance(node, ast.arg):
            name = node.arg
        elif isinstance(node, ast.keyword):
            name = node.arg
        elif isinstance(node, ast.Constant) and node.value in RAW_NAMES:
            problems.append(f"{path}: {where} names {node.value} in a string")
        if name in RAW_NAMES:
            if called and isinstance(node.ctx, ast.Load):
                calls[(path, where, name)] = calls.get((path, where, name), 0) + 1
            else:
                problems.append(f"{path}: {where} uses {name} without calling it directly")
        for child in ast.iter_child_nodes(node):
            visit(path, child, scope, isinstance(node, ast.Call) and child is node.func)

    for path, source in sorted(sources.items()):
        visit(path, ast.parse(source, filename=path), (), False)
    return calls, defs, problems


class RawCallersTest(unittest.TestCase):
    """T-058: unredacted host output is read in a fixed set of places. A new one is a new
    place another person's text, or a credential in it, could leak from: change RAW_CALLS
    with the harness engineer's review, not around it."""

    def test_the_engine_reaches_unredacted_output_only_where_listed(self):
        sources = {p.relative_to(LIB).as_posix(): p.read_text(encoding="utf-8") for p in LIB.rglob("*.py")}
        self.assertIn("yanf/trackers/github.py", sources)
        calls, defs, problems = raw_uses(sources)
        self.assertEqual(problems, [])
        self.assertEqual(defs, RAW_DEFS)
        self.assertEqual(calls, RAW_CALLS)

    def test_the_two_tracker_reads_are_the_account_and_the_comment_list(self):
        tree = ast.parse((LIB / "yanf/trackers/github.py").read_text(encoding="utf-8"))
        args = {}
        for fn in ast.walk(tree):
            if isinstance(fn, ast.FunctionDef) and fn.name in ("_account_id", "_comments"):
                for node in ast.walk(fn):
                    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                            and node.func.attr == "_gh_raw":
                        args.setdefault(fn.name, []).append(ast.unparse(ast.Tuple(node.args[:2])))
        self.assertEqual(args["_account_id"], ["('api', 'user')"])
        self.assertEqual(len(args["_comments"]), 1)
        self.assertRegex(args["_comments"][0], r"^\('api', f'\{api\}/issues/\{number\}/comments\?per_page=")

    def found(self, path, source):
        """What the scan reports for the real engine with `source` added to `path`'s text."""
        sources = {p.relative_to(LIB).as_posix(): p.read_text(encoding="utf-8") for p in LIB.rglob("*.py")}
        sources[path] = sources[path] + "\n" + source
        calls, defs, problems = raw_uses(sources)
        return problems, calls != RAW_CALLS or defs != RAW_DEFS

    def test_every_way_around_the_list_is_caught(self):
        tracker, cli = "yanf/trackers/github.py", "yanf/cli.py"
        for name, path, source, problem in (
            ("an aliased import", tracker, "from .hostcli import run_for_parse as _rp\n", True),
            ("an import under its own name", cli, "from .hostcli import run_for_parse\n", True),
            ("an alias of the bound method", tracker, "def f(self):\n    raw = self._gh_raw\n    return raw('api')\n",
             True),
            ("a call from another module", cli, "def f(tr):\n    return tr._gh_raw('api', 'x')\n", False),
            ("a new _run_raw caller", tracker, "def f():\n    return hostcli._run_raw(['gh'], None, None)\n", False),
            ("a second call in an allowed function", tracker,
             "class GitHubTracker(GitHubTracker):\n    def _comments(self):\n        return self._gh_raw('api')\n",
             False),
            ("getattr by name", cli, "def f(tr):\n    return getattr(tr, '_gh_raw')('api')\n", True),
            ("passed as an argument", cli, "def f(tr, g):\n    return g(tr._gh_raw)\n", True),
            ("a second definition", cli, "def run_for_parse(argv):\n    return argv\n", False),
            ("rebinding the name", cli, "def f(tr, g):\n    tr._gh_raw = g\n", True),
        ):
            with self.subTest(name):
                problems, differs = self.found(path, source)
                self.assertEqual(bool(problems), problem, problems)
                self.assertTrue(problems or differs)


class DoublesTest(unittest.TestCase):
    def test_path_is_restored_on_cleanup(self):
        before = os.environ["PATH"]
        d = doubles.Doubles()
        self.assertTrue(os.environ["PATH"].startswith(str(d.bin)))
        d.cleanup()
        self.assertEqual(os.environ["PATH"], before)
        self.assertNotIn(doubles.ENV, os.environ)
        self.assertFalse(d.dir.exists())

    def test_longest_prefix_wins_and_lists_run_out(self):
        d = doubles.install(self)
        d.script("gh", ["pr"], stdout="pr\n")
        d.script("gh", ["pr", "view"], [{"stdout": "one\n"}, {"stdout": "two\n"}])
        run = lambda *a: subprocess.run(["gh", *a], capture_output=True, text=True)  # noqa: E731
        self.assertEqual(run("pr", "list").stdout, "pr\n")
        self.assertEqual(run("pr", "view", "1").stdout, "one\n")
        self.assertEqual(run("pr", "view", "1").stdout, "two\n")
        last = run("pr", "view", "1")
        self.assertEqual((last.returncode, last.stderr), (1, "unscripted: gh pr view 1\n"))
        self.assertEqual(d.calls("gh"), [["pr", "list"], ["pr", "view", "1"], ["pr", "view", "1"], ["pr", "view", "1"]])
        self.assertEqual(d.calls("glab"), [])

    def test_auth_status_prints_the_sentinel_by_default(self):
        doubles.install(self)
        for cli in ("gh", "glab"):
            p = subprocess.run([cli, "auth", "status"], capture_output=True, text=True)
            self.assertEqual(p.returncode, 0)
            self.assertIn(doubles.SENTINEL, p.stdout)


class NewFormatRedactionTest(unittest.TestCase):
    """T-059 (PRD pm-hardening R2): `redact` covers more credential formats, a query value
    stops at a quote, and a PEM block is redacted only as far as it is one."""

    def test_each_new_token_format(self):
        for name, value in rows.new_tokens().items():
            with self.subTest(name):
                self.assertEqual(hostcli.redact(f"key {value} end"), "key [redacted] end")
                self.assertEqual(hostcli.redact(f'{{"body":"{value}"}}'), '{"body":"[redacted]"}')
                self.assertEqual(hostcli.redact(value), "[redacted]")

    def test_each_new_query_parameter(self):
        for name, (param, value) in rows.new_query_parameters().items():
            with self.subTest(name):
                self.assertEqual(hostcli.redact(f"GET https://example.com/x?{param}{value}&b=2"),
                                 f"GET https://example.com/x?{param}[redacted]&b=2")
                self.assertEqual(hostcli.redact(f"/x?a=1&{param.upper()}{value}#top"),
                                 f"/x?a=1&{param.upper()}[redacted]#top")
                short = f"/x?{param}{value[:7]}"
                self.assertEqual(hostcli.redact(short), short)

    def test_each_pem_header_alone(self):
        for label in rows.PEM_LABELS:
            with self.subTest(label):
                self.assertEqual(hostcli.redact(f"got {rows.pem_header(label)} here"), "got [redacted] here")

    def test_a_pem_block_is_redacted_through_its_end_line(self):
        for label in rows.PEM_LABELS:
            for name, sep in (("lines", "\n"), ("crlf", "\r\n"), ("json escapes", "\\n"), ("one line", " ")):
                with self.subTest(label, sep=name):
                    out = hostcli.redact(f"key:{sep}{rows.pem_block(label, sep)}{sep}after")
                    self.assertEqual(out, f"key:{sep}[redacted]{sep}after")
        listed = json.dumps([{"id": 1, "body": rows.pem_block("RSA ") + "\n"}, {"id": 2, "body": "y"}],
                            separators=(",", ":"))
        self.assertEqual(json.loads(hostcli.redact(listed)),
                         [{"id": 1, "body": "[redacted]\n"}, {"id": 2, "body": "y"}])

    def test_a_pem_block_holding_anything_else_loses_its_header_only(self):
        begin, end = rows.pem_header("RSA "), rows.pem_header("RSA ", end=True)
        for name, between in (("a header line", "\nProc-Type: 4,ENCRYPTED\n" + rows.B64 + "\n"),
                              ("prose", "\nnot a key at all.\n"),
                              ("a brace", " {" + rows.B64 + "} ")):
            with self.subTest(name):
                self.assertEqual(hostcli.redact(begin + between + end), "[redacted]" + between + end)

    def test_a_pem_key_with_no_matching_end_loses_the_base64_lines_after_its_header(self):
        begin, end = rows.pem_header("RSA "), rows.pem_header("RSA ", end=True)
        b64 = rows.B64
        other = rows.pem_header("EC ", end=True)  # the END of another label doesn't close it
        for name, text, want in (
            ("another label's end", f"{begin}\n{b64}\n{other}", f"[redacted]\n{other}"),
            ("no end", f"{begin}\n{b64}\n{b64[:40]}\n", "[redacted]\n"),
            ("no end, crlf", f"{begin}\r\n{b64}\r\n{b64[:16]}", "[redacted]"),
            ("no end, json escapes", f'{{"body":"{begin}\\n{b64}\\r\\n{b64}"}}', '{"body":"[redacted]"}'),
            ("a dash after the base64", f"{begin}\n{b64}-\n{end}", f"[redacted]-\n{end}"),
            ("prose after the base64", f"{begin}\n{b64}\nand that was the key", "[redacted]\nand that was the key"),
            ("a short run is not base64 lines", f"{begin}\n{b64[:15]}\n{b64}", f"[redacted]\n{b64[:15]}\n{b64}"),
            ("base64 on the header's own line", f"{begin}{b64}", f"[redacted]{b64}"),
        ):
            with self.subTest(name):
                self.assertEqual(hostcli.redact(text), want)
        listed = json.dumps([{"id": 1, "body": f"{begin}\n{b64}\n{b64}"}, {"id": 2, "body": b64}], separators=(",", ":"))
        self.assertEqual(json.loads(hostcli.redact(listed)), [{"id": 1, "body": "[redacted]"}, {"id": 2, "body": b64}])

    def test_a_pgp_private_key_block(self):
        self.assertEqual(hostcli.redact(f"got {rows.pgp_header()} here"), "got [redacted] here")
        for name, sep in (("lines", "\n"), ("json escapes", "\\n")):
            with self.subTest(name):
                self.assertEqual(hostcli.redact(f"key:{sep}{rows.pgp_block(sep)}{sep}after"),
                                 f"key:{sep}[redacted]{sep}after")
        public = "-----BEGIN PGP PUBLIC KEY BLOCK-----"
        self.assertEqual(hostcli.redact(public), public)

    def test_a_key_right_after_a_json_escape(self):
        values = {name: rows.new_tokens()[name] for name in ("aws access key id", "aws temporary access key id",
                                                             "anthropic key", "openai key", "openai project key")}
        values["github token"] = "ghp_" + rows.TAIL
        values["gitlab token"] = "glpat-" + rows.TAIL
        for name, value in values.items():
            for before in ("line one\n", "a\r\n", "col\t", "café", "café \n", "日本"):
                for ascii_only in (True, False):
                    with self.subTest(name, before=before, ascii=ascii_only):
                        listed = json.dumps([{"id": 1, "body": before + value}, {"id": 2, "body": "y"}],
                                            ensure_ascii=ascii_only, separators=(",", ":"))
                        out = hostcli.redact(listed)
                        self.assertNotIn(value, out)
                        self.assertEqual(json.loads(out), [{"id": 1, "body": before + "[redacted]"},
                                                           {"id": 2, "body": "y"}])
        # in text that isn't JSON, a key after a letter is still the middle of a word
        for text in ("task" + values["openai key"], "x" + values["aws access key id"], "my" + values["github token"]):
            with self.subTest(text[:6]):
                self.assertEqual(hostcli.redact(text), text)

    def test_a_quoted_query_value_is_redacted_with_its_quotes(self):
        eight = rows.TAIL[:8]
        for text, want in (
            ('?token="abc"', "?token=[redacted]"),
            ("?token='abc'", "?token=[redacted]"),
            ('see x?password="hunter2" now', "see x?password=[redacted] now"),
            (f'?secret="{eight}"&b=1', "?secret=[redacted]&b=1"),
            (f"?api_key='{eight}'", "?api_key=[redacted]"),
            ('?secret="short12"', '?secret="short12"'),  # the new names need 8
        ):
            with self.subTest(text):
                self.assertEqual(hostcli.redact(text), want)

    def test_known_limits_of_a_query_value(self):
        # What stays visible, by design (design §7): `redact` runs over a host's JSON, where a
        # quote ends the string the value is in. `check_body` refuses all of these.
        for text, want in (
            ('?password=a"b', '?password=[redacted]"b'),  # the tail after a quote inside the value
            ("?token=<abc>", "?token=<abc>"),  # a value that starts with an angle bracket
            ("?token=\\abc", "?token=\\abc"),  # or with a backslash
            ('?token="a,b"', '?token="a,b"'),  # a quoted value holding JSON structure
            ('?token="abc', '?token="abc'),  # an opening quote with no closing one
        ):
            with self.subTest(text):
                self.assertEqual(hostcli.redact(text), want)
                with self.assertRaises(YanfFail):
                    hostcli.check_body(text)

    def test_a_json_string_ending_in_a_header_name_still_parses(self):
        for name, dump in (("compact", {"separators": (",", ":")}), ("spaced", {})):
            for end in ("Authorization:", "authorization: ", "see PRIVATE-TOKEN:", "'Authorization':",
                        "'authorization': '", "x-gitlab-token :"):
                with self.subTest(name, end=end):
                    items = [{"number": 1, "title": "about " + end, "body": end}, {"number": 2, "end": end},
                             {"number": 3, "body": [end, {end: end}]}]
                    listed = json.dumps(items, **dump)
                    self.assertEqual(hostcli.redact(listed), listed)

    def test_json_keys_named_like_a_header(self):
        for value in ({"scheme": 1}, None, 12345, True, ["a"], "", "}x", ":x"):
            with self.subTest(repr(value)):
                for dump in ({"separators": (",", ":")}, {}):
                    listed = json.dumps([{"authorization": value, "id": 1}, {"id": 2}], **dump)
                    self.assertEqual(hostcli.redact(listed), listed)
        listed = json.dumps([{"authorization": "Bearer abc", "private-token": "xyz", "id": 1}, {"id": 2}])
        self.assertEqual(json.loads(hostcli.redact(listed)),
                         [{"authorization": "Bearer [redacted]", "private-token": "[redacted]", "id": 1}, {"id": 2}])

    def test_an_unquoted_header_value_takes_an_escape_pair_whole(self):
        # the value used to end just past a backslash: in JSON that kept the `\` of a `\"` and
        # left the quote to end the string early
        begin = rows.pem_header("RSA ")
        for name, body, want in (
            ("an escaped quote in the value", 'Authorization: Bearer a"b', "Authorization: Bearer [redacted]"),
            ("after a replaced pem header, which held the space that ended the value",
             f'&authorization:>{begin}\t#>"', "&authorization:[redacted]"),
            ("after a replaced query value, which held the comma that ended it",
             'Bearer authorization:?secret=,private-token;"', "Bearer authorization:[redacted]"),
            ("an escaped backslash, then the string ends", "Authorization: abc\\", "Authorization: [redacted]"),
            ("a value ending the string", "see authorization:abc", "see authorization:[redacted]"),
        ):
            for dump in ({"separators": (",", ":")}, {}):
                with self.subTest(name, **dump):
                    listed = json.dumps([{"id": 1, "body": body}, {"id": 2, "body": "ours"}], **dump)
                    self.assertEqual(json.loads(hostcli.redact(listed)),
                                     [{"id": 1, "body": want}, {"id": 2, "body": "ours"}])
        for text, want in (
            ("Authorization: Bearer abc\\\nnext line", "Authorization: Bearer [redacted]\nnext line"),
            ("Authorization: abc\\,def rest", "Authorization: [redacted] rest"),  # was `[redacted],def rest`
            ("Authorization: abc\\ def", "Authorization: [redacted] def"),
            ("Authorization: abc,def", "Authorization: [redacted],def"),  # no backslash: as before
        ):
            with self.subTest(text):
                self.assertEqual(hostcli.redact(text), want)

    def test_a_quoted_digest_value_inside_json_still_parses(self):
        for body, want in (
            ("'Authorization': 'Digest abc'", "'Authorization': 'Digest [redacted]'"),
            ("Authorization: 'Digest abc' and more", "Authorization: 'Digest [redacted]' and more"),
            ("'Authorization': 'Digest abc", "'Authorization': 'Digest [redacted]"),  # never closed
            ('\'Authorization\': \'Digest username="bob"\'', "'Authorization': 'Digest [redacted]\"bob\"'"),
        ):
            for dump in ({"separators": (",", ":")}, {}):
                with self.subTest(body, **dump):
                    listed = json.dumps([{"number": 1, "body": body}, {"number": 2, "body": "ours"}], **dump)
                    self.assertEqual(json.loads(hostcli.redact(listed)),
                                     [{"number": 1, "body": want}, {"number": 2, "body": "ours"}])

    def test_a_begin_and_an_end_in_two_comments_are_never_joined(self):
        begin, end = rows.pem_header("RSA "), rows.pem_header("RSA ", end=True)
        comments = [{"id": 1, "body": begin}, {"id": 2, "body": "QUJD\n" + end}, {"id": 3, "body": "last"}]
        for name, dump in (("compact", {"separators": (",", ":")}), ("spaced", {})):
            with self.subTest(name):
                got = json.loads(hostcli.redact(json.dumps(comments, **dump)))
                self.assertEqual(got, [{"id": 1, "body": "[redacted]"}, comments[1], comments[2]])
        with self.subTest("other text between them"):
            comments = [{"id": 1, "body": "see " + begin + " then"}, {"id": 2, "body": "and " + end}]
            got = json.loads(hostcli.redact(json.dumps(comments, separators=(",", ":"))))
            self.assertEqual(got, [{"id": 1, "body": "see [redacted] then"}, comments[1]])

    def test_a_query_value_is_redacted_whole(self):
        self.assertEqual(hostcli.redact("?token=AbC/dEf+gH=="), "?token=[redacted]")
        self.assertEqual(hostcli.redact("?password=p@ss!w0rd"), "?password=[redacted]")
        self.assertEqual(hostcli.redact("/x?secret=AbC/dEf+gH==&y=%20z"), "/x?secret=[redacted]&y=%20z")
        self.assertEqual(hostcli.redact("?secretary=1"), "?secretary=1")

    def test_a_query_value_stops_at_the_quote_that_closes_a_json_string(self):
        for param in ("secret=abcdefgh", "token=x", "api_key=abcdefgh", "password=hunter2pw"):
            with self.subTest(param):
                listed = '[{"id":5,"body":"x?' + param + '"},{"id":6,"body":"y"}]'
                name = param.split("=")[0]
                self.assertEqual(json.loads(hostcli.redact(listed)),
                                 [{"id": 5, "body": f"x?{name}=[redacted]"}, {"id": 6, "body": "y"}])
        # the same inside an escaped quote, a single quote and an HTML attribute
        self.assertEqual(hostcli.redact('{"body":"see \\"https://h/?token=abc\\" there"}'),
                         '{"body":"see \\"https://h/?token=[redacted]\\" there"}')
        self.assertEqual(hostcli.redact("<a href='https://h/?secret=abcdefgh'>x</a>"),
                         "<a href='https://h/?secret=[redacted]'>x</a>")
        self.assertEqual(hostcli.redact("<https://h/?token=abc> next"), "<https://h/?token=[redacted]> next")

    def test_near_misses_are_left_alone(self):
        for text in rows.ORDINARY:
            with self.subTest(text):
                self.assertEqual(hostcli.redact(text), text)

    def test_long_adversarial_text_is_redacted_quickly(self):
        # no pattern backtracks more than once over a run: each of these takes a fraction of a
        # second (most of it `check_body` counting lines), and a pattern that went quadratic
        # takes several seconds at this length
        n = 100_000
        begin, end = rows.pem_header("RSA "), rows.pem_header("RSA ", end=True)
        texts = {
            "a pem header and no end": begin + "A" * n,
            "a pem header, a long run and a broken end": begin + "A\\n" * (n // 3) + end[:-1],
            "pem headers with no end": (begin + "A" * 40 + "\n") * (n // 80),
            "pem headers before one end": begin * (n // 40) + "A" * 40 + end,
            "nested begins of another label": (rows.pem_header() + "QUJD ") * (n // 40) + end,
            "dashes": "-" * n,
            "begin with a long label": ("-----BEGIN " + "A " * 30) * (n // 80),
            "sk- with no digit": "sk-" + "a" * n,
            # `_` between the repeats keeps the older URL pattern out of it: on `a-a-a-…` that one
            # is slow on its own (see the task's progress log), which is not what this row is for
            "sk- repeated": "sk-_" * (n // 4),
            "sk-proj- repeated": " sk-proj-" * (n // 9),
            "sk-ant- repeated": "sk-ant-_" * (n // 8) + "!",
            "xox just short, repeated": ("xoxb-" + "1" * 9 + " ") * (n // 15),
            "AKIA repeated": "AKIA" * (n // 4),
            "AIza repeated": "AIza" * (n // 4),
            "query names": "?secret=" * (n // 8),
            "ampersands": "&token=" * (n // 7) + "&" * n,
            "a quoted header name and spaces": '"authorization"' + " " * n,
            "quoted header names": '"authorization" ' * (n // 16),
            "quotes": "authorization" + "'\"" * (n // 2),
            # the base64 lines after a header with no END
            "pem header and base64 lines": begin + ("\n" + "A" * 64) * (n // 65),
            "pem header and lines just short": begin + ("\n" + "A" * 15) * (n // 16),
            "pem header and spaces": begin + " " * n,
            "pem header and json newlines": begin + "\\n" * (n // 2),
            "pem header, newlines, one short run": begin + "\n" * n + "A" * 15,
            "pem headers each with a line": (begin + "\n" + "A" * 16 + "\n") * (n // 50),
            "pgp headers": rows.pgp_header() * (n // 40),
            # the quoted header forms
            "a quoted digest value never closed": "'authorization': 'digest " + "a" * n,
            "quoted digest values": "authorization: 'digest a' " * (n // 26),
            "a quoted name, a colon and spaces": "'authorization' : " * (n // 18) + " " * n,
            "quoted names with no quoted value": '"authorization":1,' * (n // 18),
            "a quoted value of backslashes": 'authorization: "' + "\\" * n,
            "a quoted bearer value": '"authorization": "bearer ' + "a" * n,
            # the unquoted header value, which takes escape pairs whole
            "an unquoted value of backslashes": "authorization: " + "\\" * n,
            "an unquoted value of escaped quotes": "authorization: " + '\\"' * (n // 2),
            "an unquoted value of letters and backslashes": "authorization: bearer " + "a\\" * (n // 2),
            "unquoted values ending in a backslash": "authorization: a\\ " * (n // 18),
            # quoted query values
            "a quoted query value never closed": '?token="' + "a" * n,
            "quoted query values": "?token='a" * (n // 9),
            "a quoted secret never closed": "?secret='" + "a" * n,
            "query quotes": "?token=" + "\"'" * (n // 2),
            # tokens and keys after a JSON escape
            "escapes before sk-": "\\nsk-" * (n // 5),
            "unicode escapes before AKIA": "\\u00e9AKIA" * (n // 10),
            "escapes before a token prefix": "\\tghp_" * (n // 6),
        }
        for name, text in texts.items():
            with self.subTest(name):
                start = time.perf_counter()
                hostcli.redact(text)
                with contextlib.suppress(YanfFail):
                    hostcli.check_body(text)
                self.assertLess(time.perf_counter() - start, 2, name)


if __name__ == "__main__":
    unittest.main()
