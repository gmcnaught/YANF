"""hostcli: running gh, glab and git with backoff, redaction and a push guard."""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import doubles
from helpers import ProjectTest

from yanf import hooks, hostcli
from yanf.config import Config
from yanf.errors import YanfError, YanfFail


class RecordingClock:
    def __init__(self):
        self.sleeps = []

    def sleep(self, seconds):
        self.sleeps.append(seconds)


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

    def test_auth_status_failure(self):
        self.hosts.script("gh", ["auth", "status"], stderr="You are not logged into any GitHub hosts.\n", code=1)
        with self.assertRaises(YanfFail) as cm:
            hostcli.run(["gh", "auth", "status"], clock=FailingClock())
        self.assertEqual(cm.exception.code, "auth")
        self.assertIn("not logged into any GitHub hosts", cm.exception.message)

    def test_http_401(self):
        self.hosts.script("gh", ["api"], stderr="gh: Bad credentials (HTTP 401)\n", code=1)
        with self.assertRaises(YanfFail) as cm:
            hostcli.run(["gh", "api", "user"], clock=FailingClock())
        self.assertEqual(cm.exception.code, "auth")
        self.assertIn("Bad credentials", cm.exception.message)

    def test_not_logged_in(self):
        self.hosts.script("glab", ["mr"], stderr="glab: not logged in to gitlab.com\n", code=1)
        with self.assertRaises(YanfFail) as cm:
            hostcli.run(["glab", "mr", "list"], clock=FailingClock())
        self.assertEqual(cm.exception.code, "auth")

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

    init = False  # the project and its bare remote come from a fixture built once per class (see _build)
    _fixture = None

    @classmethod
    def tearDownClass(cls):
        if PushTest._fixture is not None:
            shutil.rmtree(PushTest._fixture, ignore_errors=True)
            PushTest._fixture = None
        super().tearDownClass()

    def setUp(self):
        super().setUp()
        self.bare = self.tmp / "remote.git"
        if PushTest._fixture is None:
            self._build()
            keep = Path(tempfile.mkdtemp(prefix="yanf-push-fixture-"))
            shutil.copytree(self.tmp, keep / "project", symlinks=True)
            PushTest._fixture = keep
        else:
            shutil.copytree(PushTest._fixture / "project", self.tmp, symlinks=True, dirs_exist_ok=True)
            self.git("remote", "set-url", "origin", str(self.bare))
        self.config = Config.load(self.tmp)
        self.hosts = doubles.install(self)

    def _build(self):
        self.ok("init")
        with open(self.tmp / "yanf.toml", "a", encoding="utf-8") as f:
            f.write('\n[git]\nbase = "develop"\n')
        subprocess.run(["git", "init", "-q", "--bare", str(self.bare)], check=True)
        self.git("init", "-q", "-b", "develop")
        self.git("-c", "user.email=t@example.com", "-c", "user.name=T", "commit", "-q", "--allow-empty", "-m", "base")
        self.git("remote", "add", "origin", str(self.bare))
        self.git("checkout", "-q", "-b", self.BRANCH)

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

    def test_a_push_refmap_in_git_config_cannot_redirect_the_push(self):
        main_sha = self.seed_main()
        self.git("config", "remote.origin.push", self.REDIRECT)
        r = hostcli.push(self.config, self.task(self.BRANCH), self.tmp)
        self.assertEqual(r.code, 0, r.stderr)
        self.assert_only_the_branch_moved(main_sha)

    def test_a_push_refmap_in_the_environment_cannot_redirect_the_push(self):
        main_sha = self.seed_main()
        self.env_config(("remote.origin.push", self.REDIRECT))
        r = hostcli.push(self.config, self.task(self.BRANCH), self.tmp)
        self.assertEqual(r.code, 0, r.stderr)
        self.assert_only_the_branch_moved(main_sha)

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

    def test_follow_tags_in_git_config_pushes_no_tags(self):
        self.check_follow_tags(self.file_config)

    def test_follow_tags_in_the_environment_pushes_no_tags(self):
        self.check_follow_tags(self.env_config)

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

    def test_push_options_in_git_config_never_reach_the_remote(self):
        self.check_push_options(self.file_config)

    def test_push_options_in_the_environment_never_reach_the_remote(self):
        self.check_push_options(self.env_config)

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

    def test_push_refuses_a_task_with_no_branch(self):
        self.refuse(...)
        self.refuse(None)
        self.refuse("")
        self.refuse("   ")

    def test_push_refuses_head(self):
        self.refuse("HEAD")
        self.refuse("refs/heads/HEAD")
        self.refuse("@")

    def test_push_refuses_main(self):
        self.refuse("main")
        self.refuse("refs/heads/main")
        self.refuse("heads/main")

    def test_push_refuses_master(self):
        self.refuse("master")
        self.refuse("refs/heads/master")

    def test_push_refuses_the_configured_base(self):
        self.refuse("develop")
        self.refuse("refs/heads/develop")

    def test_push_refuses_force(self):
        self.refuse("-f")
        self.refuse("--force")
        self.refuse("--force-with-lease")
        self.refuse("--force-if-includes")

    def test_push_refuses_mirror(self):
        self.refuse("--mirror")

    def test_push_refuses_all(self):
        self.refuse("--all")

    def test_push_refuses_delete(self):
        self.refuse("--delete")
        self.refuse("-d")

    def test_push_refuses_a_plus_refspec(self):
        self.refuse("+" + self.BRANCH)

    def test_push_refuses_a_colon_refspec(self):
        self.refuse(f"{self.BRANCH}:main")
        self.refuse(f":{self.BRANCH}")

    def test_push_refuses_other_unsafe_names(self):
        for name in ("a b", "x\nmain", "a..b", "a@{1}", "a~1", "a^", "a*", "a?", "a[1]", "a\\b", "/x", 42):
            with self.subTest(name=name):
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


if __name__ == "__main__":
    unittest.main()
