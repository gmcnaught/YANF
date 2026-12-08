"""Run `gh`, `glab` and `git` for trackers and forges (design §7).

This is the one place yanf runs a host CLI. It:

- retries rate-limited calls after 2, 4 and 8 seconds on an injectable clock,
  then fails with code `rate-limited`;
- maps authentication failures to `auth` and connection or DNS errors to
  `unreachable`, with the CLI's reason;
- redacts tokens and URL credentials from everything it returns or raises
  (one exception: `run_for_parse` returns stdout as printed, for parsing only;
  see its rule);
- guards the only push yanf makes itself. Claude Code's hooks don't see it, so
  `push` refuses anything but the task's own branch to origin (from that
  branch, or from a named commit sha), never forced.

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


class Unredacted(NamedTuple):
    """A finished `run_for_parse` call: exit code, stdout **as the host printed it** and
    redacted stderr.

    A type of its own, so code that builds a message from a `Completed` (whose stdout is
    safe to show) can tell this one apart and leave its stdout out.
    """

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
TOKEN_PREFIXES = ("github_pat_", "ghp_", "gho_", "ghs_", "ghu_", "ghr_",
                  "glpat-", "glrt-", "glrtr-", "gldt-", "glptt-", "gloas-", "glft-",
                  "glcbt-", "glimt-", "glagent-", "glsoat-", "glffct-")
# A token is at least 8 characters past its prefix (so a branch named
# `fix-glpat-check` survives) and doesn't start mid-word. Newer GitLab tokens carry dotted parts
# (glpat-<id>.<n>.<secret>); a trailing full stop is not part of the token.
#
# In a host's JSON a token at the start of a line follows the two characters `\n`, and one after
# a non-ASCII letter follows `é`: the letter that ends the escape is not the middle of a
# word. So a token or key also starts right after a JSON escape (`\n`, `\r`, `\t`, `\uXXXX`).
_AFTER_ESCAPE = r"(?<=\\[nrt])|(?<=\\u[0-9A-Fa-f]{4})"
_TOKEN = re.compile(r"(?:(?<![A-Za-z0-9])|" + _AFTER_ESCAPE + ")(?:" + "|".join(map(re.escape, TOKEN_PREFIXES)) + r")"
                    r"(?:[A-Za-z0-9_-]|\.(?=[A-Za-z0-9_-])){8,}")
# scheme://userinfo@ — greedy up to the last @ before the host, so a password
# containing @ is covered too.
_URL_USERINFO = re.compile(r"\b([A-Za-z][A-Za-z0-9+.-]*://)[^\s/?#]+@")
# user:secret@host with no scheme (also greedy up to the last @). Needs the
# colon, so `git@host:o/r` and plain email addresses never match; `_bare`
# then decides whether the secret looks like a credential.
_BARE_USERINFO = re.compile(r"(?<![\w.%+:/@-])([\w.%+-]+):([^\s/:]+)@(?=[A-Za-z0-9])")
_TOKEN_USERS = {"x-access-token", "oauth2", "x-oauth-basic", "gitlab-ci-token", "x-token-auth", "token"}
# Credential query parameters. The first names take a value of any length; the others are also
# ordinary words (`?secret=no`), so their value is at least 8 characters.
_QUERY_NAMES = r"(?:access_token|private_token|oauth_token|token|password)"
_QUERY_NAMES_8 = r"(?:api_key|apikey|secret|client_secret)"
# What `redact` replaces. An unquoted value ends at `&`, `#` or whitespace, and at a quote, a
# backslash or an angle bracket: in a host's JSON the value is inside a string, and running
# through that string's closing quote would take the rest of the reply with it. A value in
# quotes of its own (`?token="abc"`, `?token='abc'`) is replaced with its quotes, when nothing
# in it could be JSON structure: after a JSON string's closing quote comes `,`, `:`, `}`, `]` or
# whitespace, and none of those is allowed inside. Known limits, left visible: what follows a
# quote inside a value (the `"b` of `?password=a"b`), and a value that starts with an angle
# bracket or a backslash (`?token=<abc>`, `?token=\abc`).
_QUERY_VALUE = r"""[^&\s#"'\\<>]"""
_QUOTED_VALUE = r"""[^&\s#\\<>,:{}\[\]"']"""


def _query_value(count):
    return ('(?:"' + _QUOTED_VALUE + count + '"' + "|'" + _QUOTED_VALUE + count + "'|" + _QUERY_VALUE + count + ")")


_QUERY_TOKEN = re.compile(r"([?&]" + _QUERY_NAMES + "=)" + _query_value("+")
                          + r"|([?&]" + _QUERY_NAMES_8 + "=)" + _query_value("{8,}"), re.I)
# What `check_body` refuses. Nothing is replaced there, so JSON is no concern and it must not
# refuse less than `redact` leaves alone: the first names with any value at all, whatever its
# first character (a quote, `<`, a backslash, `"$TOK`); the others with 8 value characters,
# after a quote or not.
_QUERY_REFUSED = re.compile(r"[?&]" + _QUERY_NAMES + r"=[^&\s#]"
                            r"|[?&]" + _QUERY_NAMES_8 + r"=[\"']?" + _QUERY_VALUE + "{8,}", re.I)
# Header values stay on their line: [ \t], never \s. The name and the value may each be quoted
# (`"Authorization": "Bearer x"`, as JSON or a Python dict prints a header); the quotes are kept.
# With neither quoted, the match is what it always was, and a little more: a backslash takes the
# character after it along (`\"`, `\,`), where the value used to end just past the backslash.
# In a host's JSON that kept the `\` of an escaped quote and cut the `"` loose, which ended the
# string early; an escape pair is now replaced whole. The quoted forms are written so that
# replacing the value can't break a host's JSON (`redact` runs over it before it is parsed):
# - a quoted name needs a quoted value: `{"authorization": {…}}` or `"authorization":null}` is a
#   JSON key with a value that isn't a string, and is left alone;
# - a quoted value doesn't start with `}`, `]` or `:` (nor, like any value, with `,` or
#   whitespace): a quote followed by one of those is the closing quote of a JSON string that
#   ends in `…Authorization:`;
# - a quoted value ends at a backslash as well as at a quote, and a quoted Digest value ends at
#   its own quote, a double quote or a backslash, not at the end of the line.
_AUTH_HEADER = re.compile(
    r"\b((?:authorization|private-token|job-token|x-gitlab-token)(?P<nq>[\"'])?[ \t]*:[ \t]*(?P<vq>[\"'])?)"
    r"(?(nq)(?(vq)|(?!)))"
    r"(?:(?P<digest>digest[ \t]+)(?(vq)(?:(?!(?P=vq))[^\r\n\\\"])*|[^\r\n]*)"
    r"|(?P<scheme>(?:bearer|token|basic)[ \t]+)?(?(vq)(?![}\]:])[^\s\"',;\\]+|(?:[^\s\"',;\\]|\\\S?)+))",
    re.I)

# Keys of other services. Every repeat below is over one character class and is followed by
# something outside it (or is a fixed count), and a pattern starts at most once in a run of its
# own characters, so none backtracks over a long input more than once.
#
# `sk-…` keys don't start mid-word or mid-path: `task-sk-01`, `tests/sk-proj-fixture.py` and a
# branch `yanf/sk-rotate-…` are ordinary. An OpenAI key has no fixed shape past its prefix, so
# it must be long and hold a digit (`sk-learn-pipeline-refactor-notes` has none).
# Like a token, a key also starts right after a JSON escape (`_AFTER_ESCAPE`).
_SK_START = r"(?:(?<![A-Za-z0-9_/-])|" + _AFTER_ESCAPE + ")sk-"
_ANTHROPIC_KEY = re.compile(_SK_START + r"ant-[A-Za-z0-9_-]{20,}")
_OPENAI_KEY = re.compile(_SK_START + r"(?:proj-)?(?=[A-Za-z0-9_-]*[0-9])[A-Za-z0-9_-]{32,}")
_AWS_KEY_ID = re.compile(r"(?:(?<![A-Za-z0-9])|" + _AFTER_ESCAPE + r")(?:AKIA|ASIA)[A-Z0-9]{16}(?![A-Za-z0-9])")
_SLACK_TOKEN = re.compile(r"xox[bpars]-[A-Za-z0-9-]{10,}")
_GOOGLE_KEY = re.compile(r"AIza[A-Za-z0-9_-]{35}(?![A-Za-z0-9_-])")
_KEYS = (_ANTHROPIC_KEY, _OPENAI_KEY, _AWS_KEY_ID, _SLACK_TOKEN, _GOOGLE_KEY)
# A PEM private key, any label (`RSA `, `EC `, `OPENSSH `, `ENCRYPTED `, or none), or a PGP
# private key block. `check_body` refuses on the BEGIN line.
_PEM_BEGIN = r"-----BEGIN ([A-Z0-9 ]{0,40})PRIVATE KEY(?: BLOCK)?-----"
_PEM_HEADER = re.compile(_PEM_BEGIN)
# What `redact` replaces: the BEGIN line, and
# - on through the END line of the same label, when everything between them is base64,
#   whitespace or a backslash (JSON's `\n`). `-` is outside that class, so the run stops at the
#   first dash and is walked back at most once;
# - otherwise (no END line, or the END of another label) the lines of base64 that follow it
#   directly: runs of 16 or more base64 characters, each after whitespace or a JSON `\n` / `\r`.
#   A quote, a brace or a word of prose ends it.
# Either way the match stays inside one JSON string: a BEGIN in one comment of a host's list and
# an END in a later one are never joined. A key with header lines after BEGIN (`Proc-Type: …`)
# loses its BEGIN line only.
_PEM_KEY = re.compile(_PEM_BEGIN + r"(?:[A-Za-z0-9+/=\s\\]*-----END \1PRIVATE KEY(?: BLOCK)?-----"
                      r"|(?:(?:\\[nr]|\s)+[A-Za-z0-9+/=]{16,})*)")


def _bare(m):
    """`Note:bob@example.com` is prose; `oauth2:S@host`, `u:p@ss@host` and
    `deploy:correcthorsebattery@host` are credentials: a known token user, an
    `@` in the secret, or a secret of password length (8+)."""
    user, secret = m.group(1), m.group(2)
    if user.lower() in _TOKEN_USERS or "@" in secret or len(secret) >= 8:
        return REDACTED + "@"
    return m.group(0)


def _header(m):
    return m.group(1) + (m.group("digest") or m.group("scheme") or "") + REDACTED


def _query(m):
    return (m.group(1) or m.group(2)) + REDACTED


def redact(text):
    """Replace token-shaped strings, API keys, PEM private keys, URL userinfo, credential
    query parameters and authorization header values with `[redacted]`."""
    if not text:
        return text
    # First, while the block is still only base64: a later replacement inside it would end it.
    text = _PEM_KEY.sub(REDACTED, text)
    text = _URL_USERINFO.sub(lambda m: m.group(1) + REDACTED + "@", text)
    text = _BARE_USERINFO.sub(_bare, text)
    text = _QUERY_TOKEN.sub(_query, text)
    text = _AUTH_HEADER.sub(_header, text)
    for pattern in _KEYS:
        text = pattern.sub(REDACTED, text)
    return _TOKEN.sub(REDACTED, text)


# -- outgoing text ------------------------------------------------------------
#
# `redact` is for output, where over-matching costs nothing. Text yanf sends
# (an issue comment, a digest) is argv, which `run` doesn't redact, and a
# public issue can't be unsent; so the same patterns are split in two.

# Refused: nothing ordinary looks like these.
_STRICT = (_TOKEN, *_KEYS, _PEM_HEADER, _URL_USERINFO, _QUERY_REFUSED)


def _line(text, pos):
    return text.count("\n", 0, pos) + 1


def _lines(numbers):
    shown = [str(n) for n in numbers]
    if len(shown) == 1:
        return f"line {shown[0]}"
    return f"lines {', '.join(shown[:-1])} and {shown[-1]}"


def check_body(text):
    """Check text before it is sent to a host; return `(text, warn_lines)`.

    A token (`TOKEN_PREFIXES`) or another service's API key (`_KEYS`), a PEM private key
    header, a URL with userinfo (`scheme://…@`) or a credential query parameter raises
    YanfFail `secret-in-body`, naming the 1-based line numbers (a PEM key's is its BEGIN
    line) and never the matched text. An authorization-header value, quoted or not, and a
    bare `user:secret@host` that `_bare` judges a credential, also match ordinary prose, so
    they don't refuse: each is replaced with `[redacted]`, and `warn_lines` holds the line
    numbers. Pure: runs nothing.
    """
    text = text or ""
    refused = sorted({_line(text, m.start()) for pattern in _STRICT for m in pattern.finditer(text)})
    if refused:
        raise YanfFail(f"the body has credential-shaped text on {_lines(refused)} (a token or API key, a "
                       "private key, a URL carrying a user or password, or a credential query parameter); "
                       f"nothing was sent. Rewrite {'that line' if len(refused) == 1 else 'those lines'} "
                       "and run it again", code="secret-in-body")
    warned = set()

    def loose(replace):
        def sub(m):
            new = replace(m)
            if new != m.group(0):
                warned.add(_line(m.string, m.start()))  # neither pattern spans a line, so numbers hold
            return new
        return sub

    text = _BARE_USERINFO.sub(loose(_bare), text)
    text = _AUTH_HEADER.sub(loose(_header), text)
    return text, sorted(warned)


# scp-like ssh remote: user@host:path
_SCP_USERINFO = re.compile(r"^[^\s/@:]+(?::[^\s/@]*)?@(?=[^\s/@:]+:)")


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
    p = _run_raw(argv, cwd, clock)
    return Completed(p.returncode, redact(p.stdout or ""), redact(p.stderr or ""))


def run_for_parse(argv, cwd=None, clock=None):
    """Run a host CLI whose reply the caller parses: `Unredacted(code, stdout, stderr)`
    with stdout **as the host printed it** and stderr redacted.

    `run` redacts stdout, and redacting inside JSON can break it: one comment on a
    public issue holding `Authorization: Digest x` or `?token=x"` made the whole
    comment list unreadable. This reads the same way `run` does (the same retries,
    and the same `no-cli`, `rate-limited`, `auth` and `unreachable` errors, with
    redacted text) and leaves stdout alone.

    The rule for callers: the raw stdout is for parsing and comparing only. Nothing
    from it may go into a Result, an error message, the audit log or stderr, except
    a value the caller has checked and passed through `redact` (an id, a URL). Build
    error text from the returned stderr, never from stdout. The errors raised here
    follow the same rule: their reason is the redacted stderr or the exit code,
    never stdout.

    Two calls use it, both in `trackers/github.py`: the comment-list read and the
    `gh api user` read. Every other call uses `run`.
    """
    p = _run_raw(argv, cwd, clock, reason=_stderr_reason)
    return Unredacted(p.returncode, p.stdout or "", redact(p.stderr or ""))


def _stderr_reason(p):
    """`_reason` without the fall-back to stdout, for a call whose stdout is never shown."""
    return redact((p.stderr or "").strip() or f"exit {p.returncode}")[:_MAX_REASON]


def _run_raw(argv, cwd, clock, reason=_reason):
    """`run` without redacting the output. Internal: callers compare the raw
    text and must never put it in a result or an error (raised errors are
    still redacted). `reason` builds a raised error's text from the finished
    process; the default is `run`'s."""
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
            raise YanfFail(f"{name} is rate limited; gave up after {len(BACKOFF)} retries: {reason(p)}",
                           code="rate-limited")
        clock.sleep(delay)
    if kind == "auth":
        raise YanfFail(f"{name} is not authenticated: {reason(p)}", code="auth")
    if kind == "unreachable":
        raise YanfFail(f"{name} can't reach the host: {reason(p)}", code="unreachable")
    return p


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


# Run before `push`, on the command line, so they override .git/config and
# GIT_CONFIG_* variables: an empty push.pushOption clears every configured
# push option (GitLab reads some as "merge when the pipeline succeeds" or
# "skip CI").
_PUSH_CONFIG = ("-c", "push.pushOption=")
# Never follow tags (push.followTags) or push submodules along with the branch.
_PUSH_FLAGS = ("--no-follow-tags", "--no-recurse-submodules")


def _remote_urls(cwd, clock, *flags):
    """origin's URLs, raw (unredacted): for comparing only, never for output."""
    p = _run_raw(["git", "remote", "get-url", *flags, "--all", "origin"], cwd, clock)
    return p.stdout.splitlines() if p.returncode == 0 else []


def _push_url_refusal(cwd, clock):
    """Pin the push URL: origin has exactly one fetch URL and one push URL, and
    they are the same raw string (no second url, pushurl or pushInsteadOf)."""
    fetch = _remote_urls(cwd, clock)
    if not fetch:
        return "there is no `origin` remote to push to"
    push_urls = _remote_urls(cwd, clock, "--push")
    if len(fetch) == 1 and push_urls == fetch:
        return None
    shown = lambda urls: redact(", ".join(strip_url_credentials(u) for u in urls) or "none")  # noqa: E731
    if len(fetch) != 1 or len(push_urls) != 1:
        return (f"origin must have exactly one fetch URL and one push URL; it has {len(fetch)} "
                f"({shown(fetch)}) and {len(push_urls)} ({shown(push_urls)}); a person must check where pushes go")
    return (f"origin's push URL ({shown(push_urls)}) is not its fetch URL ({shown(fetch)}); "
            "a person must check where pushes go (remote.origin.pushurl or url.*.pushInsteadOf)")


# A full commit id: sha-1 (40) or sha-256 (64), lowercase hex as git prints it.
_SHA = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")


def sha_refusal(sha):
    """Why `sha` can't be pushed by name, or None. Pure: runs nothing."""
    if isinstance(sha, str) and _SHA.fullmatch(sha):
        return None
    shown = redact(sha) if isinstance(sha, str) else type(sha).__name__
    return f"{shown!r} is not a full commit sha (40 or 64 lowercase hex characters)"


def push(config, task, cwd, clock=None, sha=None):
    """Push the task's own branch, where <b> is `task.meta["branch"]`:

    - without `sha`: `git -c push.pushOption= push --no-follow-tags --no-recurse-submodules
      -u origin refs/heads/<b>:refs/heads/<b>`;
    - with `sha`: `git -c push.pushOption= push --no-follow-tags --no-recurse-submodules
      origin <sha>:refs/heads/<b>`. It sends that commit, not whatever the branch points to
      when git runs, and sets no upstream (`-u` needs a local branch as the source).

    The refspec names both ends, so no `remote.origin.push` refmap (from
    .git/config or GIT_CONFIG_* variables) can send it anywhere else, and it has
    no `+`, so nothing is forced. Tags, submodules and configured push options
    are turned off. Refuses (YanfFail `unsafe-push`) without running git when
    the branch is missing, protected, or would reach git as a flag or a
    force/delete refspec, or when `sha` is given but isn't a full commit sha;
    and without pushing when origin's push URL differs from its fetch URL.
    """
    meta = getattr(task, "meta", None) or {}
    branch = meta.get("branch")
    ref = getattr(task, "ref", None) or meta.get("id")
    why = push_refusal(config, branch) or (sha_refusal(sha) if sha is not None else None) \
        or _push_url_refusal(cwd, clock)
    if why:
        raise YanfFail(f"refusing to push: {why}", code="unsafe-push", ref=ref)
    full = "refs/heads/" + branch.removeprefix("refs/heads/")
    if sha is not None:
        return run(["git", *_PUSH_CONFIG, "push", *_PUSH_FLAGS, "origin", f"{sha}:{full}"], cwd=cwd, clock=clock)
    return run(["git", *_PUSH_CONFIG, "push", *_PUSH_FLAGS, "-u", "origin", f"{full}:{full}"], cwd=cwd, clock=clock)
