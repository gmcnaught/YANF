"""Small shared helpers: time, identity, names."""

import os
import re
import subprocess
from datetime import datetime, timezone

from .errors import YanfError

NAME_RE = re.compile(r"^[a-z][a-z0-9-]*$")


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


def actor():
    """Who is running this command, for the log and for approvals.

    YANF_ACTOR wins (agents and scheduled runs set it), then git user.name,
    then the OS user.
    """
    env = os.environ.get("YANF_ACTOR")
    if env:
        return env
    try:
        out = subprocess.run(
            ["git", "config", "user.name"], capture_output=True, text=True, timeout=5
        )
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return os.environ.get("USER") or "unknown"


def check_name(name, what="name"):
    if not NAME_RE.match(name or ""):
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
