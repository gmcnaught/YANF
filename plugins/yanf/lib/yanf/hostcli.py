"""Run `gh`, `glab` and `git` for trackers and forges (design §7).

This is the one place yanf runs a host CLI. It:

- retries rate-limited calls after 2, 4 and 8 seconds on an injectable clock,
  then fails with code `rate-limited`;
- maps authentication failures to `auth` and connection or DNS errors to
  `unreachable`, with the CLI's reason;
- redacts tokens and URL credentials from everything it returns or raises;
- guards the only push yanf makes itself. Claude Code's hooks don't see it, so
  `push` refuses anything but `git push -u origin <the task's branch>`.

Nothing here writes to `.yanf/`; callers log only redacted text.
"""

import os
import re
import shutil
import subprocess
import time
from typing import NamedTuple

from .errors import YanfError, YanfFail

TIMEOUT = 120
BACKOFF = (2, 4, 8)

RATE_LIMIT_PATTERNS = ("API rate limit exceeded", "secondary rate limit", "HTTP 429", "429 Too Many Requests")
AUTH_PATTERNS = ("HTTP 401", "not logged in")
UNREACHABLE_PATTERNS = ("Could not resolve host", "connection refused", "dial tcp")

# Never prompt for credentials: a prompt would hang until the timeout.
_NO_PROMPT = {"GIT_TERMINAL_PROMPT": "0", "GH_PROMPT_DISABLED": "1", "GLAB_NO_PROMPT": "1"}
_MAX_REASON = 1000


class Completed(NamedTuple):
    """A finished call: exit code and redacted output."""

    code: int
    stdout: str
    stderr: str

    @property
    def ok(self):
        return self.code == 0


class SystemClock:
    def sleep(self, seconds):
        time.sleep(seconds)


# Replaceable at module level, so command tests can inject a recording clock.
CLOCK = SystemClock()


# -- redaction --------------------------------------------------------------

REDACTED = "[redacted]"
# Newer GitLab tokens carry dotted parts (glpat-<id>.<n>.<secret>); a trailing
# full stop is not part of the token.
_TOKEN = re.compile(r"(?:github_pat_|ghp_|gho_|ghs_|ghu_|ghr_|glpat-)[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*")
# scheme://userinfo@ — greedy up to the last @ before the host, so a password
# containing @ is covered too.
_URL_USERINFO = re.compile(r"\b([A-Za-z][A-Za-z0-9+.-]*://)[^\s/?#]+@")
# user:secret@host with no scheme. Needs the colon, so `git@host:o/r` and
# email addresses are left alone.
_BARE_USERINFO = re.compile(r"(?<![\w.%+:/-])[\w.%+-]+:[^\s/@:]+@(?=[A-Za-z0-9-]+\.)")
_QUERY_TOKEN = re.compile(r"([?&](?:access_token|private_token|oauth_token|token|password)=)[^&\s#]+", re.I)
_AUTH_HEADER = re.compile(
    r"\b((?:authorization|private-token|job-token|x-gitlab-token)\s*:\s*)((?:bearer|token|basic)\s+)?[^\s\"',;]+",
    re.I)
# scp-like ssh remote: user@host:path
_SCP_USERINFO = re.compile(r"^[^\s/@:]+(?::[^\s/@]*)?@(?=[^\s/@:]+:)")


def redact(text):
    """Replace token-shaped strings, URL userinfo, token query parameters and
    authorization header values with `[redacted]`."""
    if not text:
        return text
    text = _URL_USERINFO.sub(lambda m: m.group(1) + REDACTED + "@", text)
    text = _BARE_USERINFO.sub(REDACTED + "@", text)
    text = _QUERY_TOKEN.sub(lambda m: m.group(1) + REDACTED, text)
    text = _AUTH_HEADER.sub(lambda m: m.group(1) + (m.group(2) or "") + REDACTED, text)
    return _TOKEN.sub(REDACTED, text)


def strip_url_credentials(url):
    """Remove userinfo from an https or ssh remote URL (for links and logs).

    `https://user:token@host/o/r.git` -> `https://host/o/r.git`;
    `ssh://git@host/o/r.git` -> `ssh://host/o/r.git`; `git@host:o/r.git` -> `host:o/r.git`.
    """
    url = url.strip()
    if "://" in url:
        return _URL_USERINFO.sub(lambda m: m.group(1), url, count=1)
    return _SCP_USERINFO.sub("", url, count=1)


# -- running ------------------------------------------------------------------

def _has(text, patterns):
    low = text.casefold()
    return any(p.casefold() in low for p in patterns)


def _reason(p):
    text = (p.stderr or "").strip() or (p.stdout or "").strip() or f"exit {p.returncode}"
    return redact(text)[:_MAX_REASON]


def _classify(argv, p):
    if p.returncode == 0:
        return None
    text = f"{p.stderr or ''}\n{p.stdout or ''}"
    if _has(text, RATE_LIMIT_PATTERNS):
        return "rate-limited"
    if list(argv[1:3]) == ["auth", "status"] or _has(text, AUTH_PATTERNS):
        return "auth"
    if _has(text, UNREACHABLE_PATTERNS):
        return "unreachable"
    return None


def _exec(argv, cwd):
    name = argv[0]
    try:
        return subprocess.run(argv, cwd=cwd, capture_output=True, text=True, timeout=TIMEOUT,
                              stdin=subprocess.DEVNULL, env={**os.environ, **_NO_PROMPT})
    except FileNotFoundError as e:
        if shutil.which(name) is None:
            raise YanfError(f"`{redact(name)}` is not installed or not on PATH", code="no-cli") from None
        raise YanfError(f"can't run {redact(name)}: {redact(str(e))}", code="no-cli") from None
    except subprocess.TimeoutExpired:
        raise YanfFail(f"{redact(name)} timed out after {TIMEOUT}s; is the host reachable?",
                       code="unreachable") from None
    except OSError as e:
        raise YanfError(f"can't run {redact(name)}: {redact(str(e))}", code="no-cli") from None


def run(argv, cwd=None, clock=None):
    """Run a host CLI and return `Completed(code, stdout, stderr)`, redacted.

    Raises YanfError `no-cli` (exit 2) if the program isn't installed, and
    YanfFail `rate-limited`, `auth` or `unreachable` (exit 1) for those
    failures. Any other non-zero exit is returned for the caller to judge.
    """
    argv = [str(a) for a in argv]
    if not argv:
        raise YanfError("hostcli.run needs a command", code="usage")
    name = redact(argv[0])
    if shutil.which(argv[0]) is None:
        raise YanfError(f"`{name}` is not installed or not on PATH", code="no-cli")
    clock = clock or CLOCK
    for delay in (*BACKOFF, None):
        p = _exec(argv, cwd)
        kind = _classify(argv, p)
        if kind != "rate-limited":
            break
        if delay is None:
            raise YanfFail(f"{name} is rate limited; gave up after {len(BACKOFF)} retries: {_reason(p)}",
                           code="rate-limited")
        clock.sleep(delay)
    if kind == "auth":
        raise YanfFail(f"{name} is not authenticated: {_reason(p)}", code="auth")
    if kind == "unreachable":
        raise YanfFail(f"{name} can't reach the host: {_reason(p)}", code="unreachable")
    return Completed(p.returncode, redact(p.stdout or ""), redact(p.stderr or ""))


# -- the push guard -------------------------------------------------------------

def protected_branches(config):
    """Branches yanf never pushes to: the same set as `hooks._git_push_violation`."""
    return {"main", "master", config.base_branch}


_BAD_REF = re.compile(r"[\s\x00-\x1f\x7f~^:?*\[\\]|\.\.|@\{|//")


def _branch_name(name):
    for prefix in ("refs/heads/", "heads/"):
        while name.startswith(prefix):
            name = name[len(prefix):]
    return name


def push_refusal(config, branch):
    """Why pushing `branch` is unsafe, or None. Pure: runs nothing."""
    if not isinstance(branch, str) or not branch.strip():
        return "the task has no branch to push"
    if branch.startswith("-"):
        return f"`{redact(branch)}` is a flag, not a branch; yanf never forces, mirrors, deletes or pushes all"
    if branch.startswith("+"):
        return "a `+` refspec forces the push; yanf never force-pushes"
    if ":" in branch:
        return "a `:` refspec pushes to another ref or deletes one; yanf pushes only the task branch"
    if _BAD_REF.search(branch) or branch.startswith("/") or branch.endswith(("/", ".", ".lock")):
        return f"`{redact(branch)}` is not a valid branch name"
    name = _branch_name(branch)
    if name in ("HEAD", "@", "") or name in protected_branches(config):
        return f"pushing to {redact(name or branch)} is for people; push the task branch and open a pull request"
    return None


def push(config, task, cwd, clock=None):
    """Push the task's own branch: `git push -u origin refs/heads/<b>:refs/heads/<b>`,
    where <b> is `task.meta["branch"]`.

    The refspec names both ends, so no `remote.origin.push` refmap (from
    .git/config or GIT_CONFIG_* variables) can send it anywhere else, and it has
    no `+`, so nothing is forced. Refuses (YanfFail `unsafe-push`) without
    running git when the branch is missing, protected, or would reach git as a
    flag or a force/delete refspec.
    """
    meta = getattr(task, "meta", None) or {}
    branch = meta.get("branch")
    why = push_refusal(config, branch)
    if why:
        ref = getattr(task, "ref", None) or meta.get("id")
        raise YanfFail(f"refusing to push: {why}", code="unsafe-push", ref=ref)
    full = "refs/heads/" + branch.removeprefix("refs/heads/")
    return run(["git", "push", "-u", "origin", f"{full}:{full}"], cwd=cwd, clock=clock)
