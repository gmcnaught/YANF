"""Small shared helpers: time, identity, names."""

import os
import re
import subprocess
from datetime import datetime, timezone

from .errors import YanfError

NAME_RE = re.compile(r"^[a-z][a-z0-9-]*$")

# Characters no frontmatter value may hold: a line break in one starts a new line, so the value
# could add a field. U+0000 to U+001F (line feed, carriage return and tab among them), U+007F,
# U+0085, U+2028 and U+2029.
REFUSED_CHARS = re.compile("[\x00-\x1f\x7f\x85\u2028\u2029]")


def has_refused(value):
    """Whether a value is text holding a refused character."""
    return isinstance(value, str) and REFUSED_CHARS.search(value) is not None


def check_value(value, what):
    """Refuse a value that goes to frontmatter and holds a refused character (exit 2).

    `what` names where it came from (an option, YANF_ACTOR, a field); the value is never shown.
    Call it on the text as given, before anything strips it.
    """
    if has_refused(value):
        raise YanfError(f"{what} holds a line break or another control character; give it on one line",
                        code="bad-value")
    return value


def now_iso():
    """Current UTC time as ISO 8601. YANF_NOW overrides it (tests, replays)."""
    fixed = os.environ.get("YANF_NOW")
    if fixed:
        return fixed
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(s):
    if not s:
        return None
    try:
        return datetime.strptime(str(s), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def age_days(iso, ref_iso=None):
    """Whole days between iso and now (or ref_iso). None if unparseable."""
    t = parse_iso(iso)
    ref = parse_iso(ref_iso or now_iso())
    if t is None or ref is None:
        return None
    return max(0, (ref - t).days)


def actor(check=False):
    """Who is running this command, for the log and for approvals.

    YANF_ACTOR wins (agents and scheduled runs set it), then git user.name,
    then the OS user. With `check`, a name that holds a refused character is
    refused (exit 2 `bad-value`): commands that write the name to frontmatter
    ask for that before they do anything else.
    """
    name, given, what = _actor()
    if check:
        check_value(given, what)
    return name


def _actor():
    """(the name, its text as given, what to call where it came from)."""
    env = os.environ.get("YANF_ACTOR")
    if env:
        return env, env, "YANF_ACTOR"
    try:
        out = subprocess.run(
            ["git", "config", "user.name"], capture_output=True, text=True, timeout=5
        )
        if out.returncode == 0 and out.stdout.strip():
            given = out.stdout
            for end in ("\r\n", "\n"):  # the one line end git prints after the name
                if given.endswith(end):
                    given = given[: -len(end)]
                    break
            return out.stdout.strip(), given, "git's user.name"
    except (OSError, subprocess.SubprocessError):
        pass
    user = os.environ.get("USER") or "unknown"
    return user, user, "USER"


def check_name(name, what="name"):
    if not NAME_RE.fullmatch(name or ""):  # fullmatch: `$` alone also matches before a final line feed
        raise YanfError(
            f"{what} must be kebab-case: lowercase letters, digits and hyphens, starting with a letter (got {name!r})",
            code="bad-name",
        )
    return name


def as_list(v):
    if v is None or v == "":
        return []
    if isinstance(v, list):
        return v
    if isinstance(v, str):
        return [p.strip() for p in v.split(",") if p.strip()]
    return [v]


def glob_match(pattern, path):
    """Path glob with ** (any depth), * (within a segment) and ?."""
    rx = ""
    i = 0
    while i < len(pattern):
        c = pattern[i]
        if pattern.startswith("**/", i):
            rx += "(?:.*/)?"
            i += 3
        elif pattern.startswith("**", i):
            rx += ".*"
            i += 2
        elif c == "*":
            rx += "[^/]*"
            i += 1
        elif c == "?":
            rx += "[^/]"
            i += 1
        else:
            rx += re.escape(c)
            i += 1
    return re.fullmatch(rx, path) is not None
