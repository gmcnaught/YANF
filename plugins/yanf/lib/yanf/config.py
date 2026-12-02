"""Locate the project and load yanf.toml."""

import os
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


def template_path():
    return Path(__file__).resolve().parent.parent.parent / "templates" / CONFIG_NAME


def find_root(start=None):
    """Walk up from start (or cwd, or YANF_ROOT) to the directory holding yanf.toml."""
    env = os.environ.get("YANF_ROOT")
    here = Path(start or env or os.getcwd()).resolve()
    for d in [here, *here.parents]:
        if (d / CONFIG_NAME).is_file():
            return d
    raise YanfError(
        f"no {CONFIG_NAME} found in {here} or any parent directory; run `yanf init` first",
        code="no-config",
    )


class Config:
    def __init__(self, root, raw):
        self.root = Path(root)
        self.raw = raw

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
        return self.raw.get("tracker", "markdown")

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
    def feedback(self):
        return dict(self.raw.get("feedback", {}))

    @property
    def risk_matrix(self):
        m = self.raw.get("risk", {}).get("matrix")
        return m if m else DEFAULT_MATRIX

    @property
    def stale_days(self):
        return int(self.raw.get("pm", {}).get("stale_days", 3))
