"""The code-host driver protocol (design §7).

A driver is thin: one method per host call, every call through
`hostcli.run`. It maps the host's words onto YANF's, so callers never see
`OPEN`, `opened` or `CHANGES_REQUESTED`:

    state            open | merged | closed
    review_decision  approved | changes_requested | review_required | None
    ci               pending | success | failure | none (no checks)

A driver has no merge method and no push method: merging is for people,
and YANF's own pushes go through `hostcli.push`.

`branch_protection(branch)` reads whether the host protects a branch and
returns `protection(...)`: the branch, three flags and a `source`. It only
reads, and only the `yanf forge preflight` command calls it; nothing gates
on the answer.

`commit_ci(branch)` reads CI at the tip of a branch and returns `{"sha", "ci",
"checks", "truncated"}`: the commit, one of CI_STATES, the failing checks (at
most 20, each `{"name", "url"}`), and whether the host had more checks than
were read (`ci` is then never `success`). It only reads, and only
`yanf report digest --main` calls it; nothing gates on the answer. A driver
that can't read it raises `not-implemented` without a host call.

Each driver declares its native stack commands exactly: the argv, whether
the command rewrites branches, whether it pushes, and a note saying what it
does. `native_names` lists them; `native_<name>` holds each one, and
`forge preflight` reports them all. One guard (`BaseDriver._native`) stands
in front of every native command: it runs only a command that is one of the
driver's own declarations (the same object, not an equal one) and doesn't
rewrite; one that rewrites is handed to a person (`needs-person`), because
running it would force-push. `run_native` goes through the guard and raises
`host-error` on a non-zero exit. A driver method that needs arguments or the
exit code (GitHub's `stack_*`) goes through the same guard and returns the
`hostcli.Completed`.

One exception to "pushes go through hostcli.push": `gh stack submit
--auto --open`, the only declared command that both pushes and is run
(`pushes: True`, `rewrites: False`). It pushes every branch of the stack with
`--force-with-lease` from inside `gh`, where neither `hostcli.push` nor
Claude Code's hooks see it. A caller that runs it must first send every
branch of the stack through `hostcli.push`, so submit's own push changes
nothing, and afterwards compare every remote ref with what it was before. If
one moved, the declaration in github.py is wrong and becomes
`rewrites: True`. The other commands the guard will run (`gh stack view`,
`init` and `add`) don't push.
"""

import json
import re
from typing import NamedTuple, Protocol

from .. import hostcli
from ..errors import YanfError, YanfFail

STATES = ("open", "merged", "closed")
REVIEW_DECISIONS = ("approved", "changes_requested", "review_required", None)
CI_STATES = ("pending", "success", "failure", "none")
# What `branch_protection` reports about a branch: each True, False, or None when it isn't known.
PROTECTION_FLAGS = ("pull_request_required", "force_push_blocked", "deletion_blocked")

# `auth status` failures that are really the network. hostcli calls any
# failing `auth status` an auth failure; these say the host wasn't reached.
UNREACHABLE_AUTH = (*hostcli.UNREACHABLE_PATTERNS, "error connecting to", "no such host",
                    "network is unreachable", "i/o timeout", "connection timed out")

# A server error on `auth status` means the host is down, not that we're logged out.
_SERVER_ERROR = re.compile(r"\bHTTP 5\d\d\b|\b5\d\d (?:Internal Server Error|Bad Gateway|Service Unavailable"
                           r"|Gateway Time-?out)\b", re.I)

_URL = re.compile(r"https?://\S+")


class NativeCommand(NamedTuple):
    """A host CLI's own stack command: whether running it rewrites branches, whether it
    pushes, and a note for the person reading `forge preflight`.

    `pushes` has no default: a declaration has to say."""

    argv: tuple
    rewrites: bool
    pushes: bool
    note: str = ""

    @property
    def command(self):
        return " ".join(self.argv)

    def as_dict(self):
        return {"command": self.command, "argv": list(self.argv), "rewrites": self.rewrites,
                "pushes": self.pushes, "note": self.note}


class Driver(Protocol):
    name: str  # the `forge` value in yanf.toml
    cli: str  # the program it runs
    native_names: tuple  # the native commands it declares; `native_<name>` holds each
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

    def branch_protection(self, branch: str) -> dict: ...

    def commit_ci(self, branch: str) -> dict: ...


def protection(branch, source, flags=None):
    """What `branch_protection` returns: the branch, the three PROTECTION_FLAGS (True, False, or
    None for unknown) and where the answer came from."""
    flags = flags or {}
    return {"branch": branch, **{name: flags.get(name) for name in PROTECTION_FLAGS}, "source": source}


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
    # The native commands this driver declares: `native_<name>` for each name here.
    native_names = ("submit", "restack")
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

    def _declared(self):
        """Every native command this driver declares, by name, in `native_names` order."""
        return {name: getattr(self, f"native_{name}") for name in self.native_names}

    def native(self):
        return {name: command.as_dict() for name, command in self._declared().items()}

    def _native(self, command, *extra):
        """The guard in front of every native command: run `command` (with `extra` arguments
        after its declared argv) only if it is one of this driver's declarations and doesn't
        rewrite. Returns the `Completed` whatever the exit code.

        Declared means the same object, not an equal one: a `NativeCommand` a caller builds
        never runs, whatever it says."""
        if not any(command is declared for declared in self._declared().values()):
            raise YanfError(f"`{command.command}` is not one of {self.name}'s native stack commands", code="usage")
        if command.rewrites:
            raise YanfFail(f"`{command.command}` rewrites branches, so YANF doesn't run it; "
                           f"a person runs `{command.command}`", code="needs-person")
        return self._run(*command.argv[1:], *extra)

    def run_native(self, command):
        r = self._native(command)
        if r.code != 0:
            raise host_error(f"`{self.cli} {' '.join(command.argv[1:3])}` failed: {_reason(r)}")
        return r


def _reason(r):
    return (r.stderr or "").strip() or (r.stdout or "").strip() or f"exit {r.code}"
