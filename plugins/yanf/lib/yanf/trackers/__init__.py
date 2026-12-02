"""Tracker adapters (design §7).

`markdown` is built in; `github` and `jira` are separate modules, loaded only
when yanf.toml names them, so adding an adapter is a new file here plus its
name in REGISTRY. Each adapter module exposes its class as `ADAPTER`; the
interface is `base.Tracker`, and `common` holds what adapters share.
"""

import importlib

from ..errors import YanfError

# tracker name in yanf.toml -> module in this package
REGISTRY = {"markdown": "markdown", "github": "github", "jira": "jira"}
# names that are reserved but not built yet -> where they are planned
PLANNED = {"jira-rest": "a later PRD"}


def _not_implemented(name, where):
    return YanfError(
        f"tracker '{name}' isn't implemented yet ({where}); use tracker = \"markdown\" for now",
        code="not-implemented",
    )


def get_tracker(repo):
    name = repo.config.tracker
    if name in PLANNED:
        raise _not_implemented(name, f"planned for {PLANNED[name]}")
    if name not in REGISTRY:
        known = ", ".join(sorted(REGISTRY))
        raise YanfError(f"unknown tracker {name!r} in yanf.toml (known: {known})", code="bad-config")
    module = f"{__package__}.{REGISTRY[name]}"
    try:
        mod = importlib.import_module(f".{REGISTRY[name]}", __package__)
    except ModuleNotFoundError as e:
        if e.name != module:
            raise  # the adapter exists but something it imports doesn't
        raise _not_implemented(name, "its adapter isn't in this version of YANF") from None
    return mod.ADAPTER(repo)
