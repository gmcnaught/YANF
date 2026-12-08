"""Locate the project and load yanf.toml."""

import os
import re
import subprocess
import tomllib
from pathlib import Path

from .errors import YanfError

CONFIG_NAME = "yanf.toml"
STATE_DIR = ".yanf"
BUILTIN_AGENTS = {"Explore", "Plan", "general-purpose"}
DEFAULT_MATRIX = {
    "high": ["medium", "high", "high"],
    "medium": ["low", "medium", "high"],
    "low": ["low", "low", "medium"],
}

# Credentials never come from yanf.toml (gh/glab auth or the MCP connector hold
# them). Keys named like one are dropped from the tracker settings unread.
CREDENTIAL_KEY = re.compile(r"token|passw(or)?d|secret|api[-_]?key|credential|private[-_]?key", re.I)


def template_path():
    return Path(__file__).resolve().parent.parent.parent / "templates" / CONFIG_NAME


def find_root(start=None):
    """Find the project's control checkout: the directory holding yanf.toml.

    An explicit start (--root) or YANF_ROOT is used as given. Otherwise yanf
    walks up from the current directory, and if that lands in a linked git
    worktree (such as a task worktree under .yanf/worktrees/), it redirects to
    the main checkout, so every worktree shares one copy of the lifecycle state.
    """
    explicit = start or os.environ.get("YANF_ROOT")
    here = Path(explicit or os.getcwd()).resolve()
    for d in [here, *here.parents]:
        if (d / CONFIG_NAME).is_file():
            if not explicit:
                main = main_worktree(d)
                if main is not None and main != d and (main / CONFIG_NAME).is_file():
                    return main
            return d
    raise YanfError(
        f"no {CONFIG_NAME} found in {here} or any parent directory; run `yanf init` first",
        code="no-config",
    )


def _git(cwd, *args):
    try:
        p = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return None
    return p.stdout.strip() if p.returncode == 0 else None


def main_worktree(d):
    """If d is inside a linked git worktree, return the main worktree's path."""
    out = _git(d, "rev-parse", "--path-format=absolute", "--git-common-dir", "--git-dir")
    if not out:
        return None
    lines = out.splitlines()
    if len(lines) != 2 or lines[0] == lines[1]:
        return None
    return Path(lines[0]).parent.resolve()


def toplevel(d):
    out = _git(d, "rev-parse", "--show-toplevel")
    return Path(out).resolve() if out else None


def _drop_credentials(table, prefix):
    clean, ignored = {}, []
    for k, v in table.items():
        name = f"{prefix}.{k}"
        if CREDENTIAL_KEY.search(str(k)):
            ignored.append(name)
        elif isinstance(v, dict):
            clean[k], sub = _drop_credentials(v, name)
            ignored += sub
        else:
            clean[k] = v
    return clean, ignored


class Config:
    def __init__(self, root, raw):
        self.root = Path(root)
        self.raw = raw

    @property
    def work_dir(self):
        """Where the command was invoked from: a task worktree, or the root itself.

        Checks run here; state is always read and written under root. Computed when asked
        for, not when the configuration is loaded: it starts two git processes, and few
        commands use it.
        """
        cwd_top = toplevel(os.getcwd())
        return cwd_top if cwd_top and main_worktree(cwd_top) == self.root else self.root

    @classmethod
    def load(cls, root):
        path = Path(root) / CONFIG_NAME
        try:
            with open(path, "rb") as f:
                raw = tomllib.load(f)
        except tomllib.TOMLDecodeError as e:
            raise YanfError(f"{CONFIG_NAME} is not valid TOML: {e}", code="bad-config") from e
        return cls(root, raw)

    @property
    def state_dir(self):
        return self.root / STATE_DIR

    @property
    def tracker(self):
        """The tracker's name: `tracker = "github"`, or `type` in a [tracker] table."""
        t = self.raw.get("tracker", "markdown")
        if isinstance(t, dict):
            t = t.get("type", "markdown")
        if not isinstance(t, str):
            raise YanfError(
                f"{CONFIG_NAME}: tracker must be a name like \"github\" or a [tracker] table with type = \"github\"",
                code="bad-config",
            )
        return t

    @property
    def tracker_settings(self):
        """The [tracker] table without credential-like keys; {} for the string form."""
        return _drop_credentials(self._tracker_table(), "tracker")[0]

    @property
    def tracker_ignored_keys(self):
        """Dotted names (never values) of credential-like keys under [tracker]."""
        return sorted(_drop_credentials(self._tracker_table(), "tracker")[1])

    def _tracker_table(self):
        t = self.raw.get("tracker")
        return t if isinstance(t, dict) else {}

    @property
    def forge(self):
        return self.raw.get("forge", "github")

    @property
    def stages(self):
        return list(self.raw.get("lifecycle", {}).get("stages", []))

    def stage(self, name):
        return dict(self.raw.get("stage", {}).get(name, {}))

    @property
    def roles(self):
        return dict(self.raw.get("roles", {}))

    def resolve_role(self, slot):
        """Map a role slot to the agent bound to it (None if unbound)."""
        if slot is None:
            return None
        return self.roles.get(slot)

    @property
    def builder_slots(self):
        """Role slots that build tasks: the build stage's role plus [stage.build].roles."""
        b = self.stage("build")
        out = [b["role"]] if b.get("role") else []
        return out + [r for r in b.get("roles", []) if r not in out]

    @property
    def feedback(self):
        return dict(self.raw.get("feedback", {}))

    @property
    def risk_matrix(self):
        m = self.raw.get("risk", {}).get("matrix")
        return m if m else DEFAULT_MATRIX

    @property
    def worktrees_dir(self):
        return self.state_dir / "worktrees"

    def worktree_for(self, task_id):
        return self.worktrees_dir / task_id

    @property
    def base_branch(self):
        """Default branch to build on: [git].base, else origin/HEAD, else main/master."""
        configured = self.raw.get("git", {}).get("base")
        if configured:
            return configured
        head = _git(self.root, "symbolic-ref", "--short", "refs/remotes/origin/HEAD")
        if head and "/" in head:
            return head.split("/", 1)[1]
        for name in ("main", "master"):
            if _git(self.root, "rev-parse", "--verify", "--quiet", f"refs/heads/{name}") is not None:
                return name
        return _git(self.root, "branch", "--show-current") or "main"

    @property
    def stale_days(self):
        return int(self.raw.get("pm", {}).get("stale_days", 3))
