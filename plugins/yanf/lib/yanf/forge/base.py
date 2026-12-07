"""The code-host driver protocol (design §7).

A driver is thin: one method per host call, every call through
`hostcli.run`. It maps the host's words onto YANF's, so callers never see
`OPEN`, `opened` or `CHANGES_REQUESTED`:

    state            open | merged | closed
    review_decision  approved | changes_requested | review_required | None
    ci               pending | success | failure | none (no checks)

A driver has no merge method and no push method: merging is for people,
and YANF's own pushes go through `hostcli.push`.

Each driver declares its native stack commands exactly, with whether each
rewrites branches. `run_native` runs only a declared command that doesn't
rewrite; one that does is handed to a person (`needs-person`), because
running it would force-push.

One exception to "pushes go through hostcli.push": `gh stack submit` (the
only native command `run_native` will run) may push from inside `gh`, where
neither `hostcli.push` nor Claude Code's hooks see it. A caller that runs it
(T-007) must first push every branch submit may touch through
`hostcli.push`, so submit has nothing left to push, and afterwards check
that each of those branches' remote SHA is unchanged. If one moved, the
declaration in github.py is wrong and becomes `rewrites: True`.
"""

import json
import re
from typing import NamedTuple, Protocol

from .. import hostcli
from ..errors import YanfError, YanfFail

STATES = ("open", "merged", "closed")
REVIEW_DECISIONS = ("approved", "changes_requested", "review_required", None)
CI_STATES = ("pending", "success", "failure", "none")

# `auth status` failures that are really the network. hostcli calls any
# failing `auth status` an auth failure; these say the host wasn't reached.
UNREACHABLE_AUTH = (*hostcli.UNREACHABLE_PATTERNS, "error connecting to", "no such host",
                    "network is unreachable", "i/o timeout", "connection timed out")

# A server error on `auth status` means the host is down, not that we're logged out.
_SERVER_ERROR = re.compile(r"\bHTTP 5\d\d\b|\b5\d\d (?:Internal Server Error|Bad Gateway|Service Unavailable"
                           r"|Gateway Time-?out)\b", re.I)

_URL = re.compile(r"https?://\S+")


class NativeCommand(NamedTuple):
    """A host CLI's own stack command, and whether running it rewrites branches."""

    argv: tuple
    rewrites: bool

    @property
    def command(self):
        return " ".join(self.argv)

    def as_dict(self):
        return {"command": self.command, "argv": list(self.argv), "rewrites": self.rewrites}


class Driver(Protocol):
    name: str  # the `forge` value in yanf.toml
    cli: str  # the program it runs
    native_submit: NativeCommand
    native_restack: NativeCommand
    restack_native_chained: bool  # with native stacking, `forge restack` runs the chained restack

    def auth(self) -> dict: ...

    def stacking(self) -> dict: ...

    def find_pr(self, branch: str) -> dict | None: ...

    def view_pr(self, pr: str) -> dict: ...

    def create_pr(self, base: str, head: str, title: str, body: str) -> str: ...

    def retarget(self, pr: str, base: str) -> None: ...

    def run_native(self, command: NativeCommand) -> hostcli.Completed: ...


def combine_ci(states):
    """One CI state for several checks: any failure fails, then any pending is pending."""
    states = list(states)
    if not states:
        return "none"
    for s in ("failure", "pending"):
        if s in states:
            return s
    return "success"


def host_error(message, ref=None):
    return YanfFail(message, code="host-error", ref=ref)


def check_branch(branch):
    """A branch name passed as an argument must not read as a flag."""
    if not isinstance(branch, str) or not branch.strip() or branch.startswith("-") or any(
            c.isspace() for c in branch):
        raise YanfFail(f"{hostcli.redact(str(branch))!r} is not a branch name", code="bad-branch")
    return branch


def stacking_result(native, reason=None, extension=None):
    return {"stacking": "native" if native else "chained", "stacking_reason": reason, "extension": extension}


class BaseDriver:
    """Shared plumbing for the drivers: running, JSON, and the native-command guard."""

    name = ""
    cli = ""
    native_submit: NativeCommand
    native_restack: NativeCommand
    # With native stacking available, does `forge restack` run the chained
    # restack (merges, unforced pushes through hostcli.push)? No: it runs
    # nothing and hands `native_restack` to a person. Either way
    # `native_restack` itself is never run.
    restack_native_chained = False

    def __init__(self, cwd=None, clock=None):
        self.cwd = cwd
        self.clock = clock  # None: hostcli.CLOCK, read at call time

    def _run(self, *args):
        return hostcli.run([self.cli, *args], cwd=self.cwd, clock=self.clock)

    def _ok(self, *args):
        """Run, and fail with the host's reason on a non-zero exit."""
        r = self._run(*args)
        if r.code != 0:
            raise host_error(f"`{self.cli} {' '.join(args[:2])}` failed: {_reason(r)}")
        return r

    def _json(self, *args):
        r = self._ok(*args)
        try:
            return json.loads(r.stdout or "null")
        except ValueError:
            raise host_error(f"`{self.cli} {' '.join(args[:2])}` returned output that isn't JSON") from None

    def _url(self, r, what):
        urls = _URL.findall(r.stdout or "")
        if not urls:
            raise host_error(f"`{self.cli}` created the {what} but printed no URL: {_reason(r)}")
        return urls[-1]

    def auth(self):
        try:
            self._run("auth", "status")
        except YanfFail as e:
            network = any(p.casefold() in e.message.casefold() for p in UNREACHABLE_AUTH)
            if e.code == "auth" and (network or _SERVER_ERROR.search(e.message)):
                reason = e.message.split(": ", 1)[-1]
                raise YanfFail(f"{self.cli} can't reach the host: {reason}", code="unreachable") from None
            raise
        return {"authenticated": True}

    def native(self):
        return {"submit": self.native_submit.as_dict(), "restack": self.native_restack.as_dict()}

    def run_native(self, command):
        if command not in (self.native_submit, self.native_restack):
            raise YanfError(f"`{command.command}` is not one of {self.name}'s native stack commands", code="usage")
        if command.rewrites:
            raise YanfFail(f"`{command.command}` rewrites branches, so YANF doesn't run it; "
                           f"a person runs `{command.command}`", code="needs-person")
        return self._ok(*command.argv[1:])


def _reason(r):
    return (r.stderr or "").strip() or (r.stdout or "").strip() or f"exit {r.code}"
