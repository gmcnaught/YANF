"""Tracker adapters. M1 ships `markdown`; `github` and `jira` arrive in M3."""

from ..errors import YanfError
from .markdown import MarkdownTracker

ADAPTERS = {"markdown": MarkdownTracker}
PLANNED = {"github": "M3", "jira": "M3", "jira-rest": "M3"}


def get_tracker(repo):
    name = repo.config.tracker
    if name in ADAPTERS:
        return ADAPTERS[name](repo)
    if name in PLANNED:
        raise YanfError(
            f"tracker '{name}' isn't implemented yet (planned for {PLANNED[name]}); use tracker = \"markdown\" for now",
            code="not-implemented",
        )
    raise YanfError(f"unknown tracker {name!r}", code="bad-config")
