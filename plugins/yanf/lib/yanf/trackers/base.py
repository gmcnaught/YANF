"""The tracker adapter interface (design §7).

Local .yanf/ files are always the working copy; a tracker, when configured, is
the shared record. Adapters map these operations onto a backend. Statuses
passed to `transition` are YANF's canonical statuses.

`sync(repo)` brings the tracker in line with the local files and returns
`common.empty_sync(name)` filled in: `created`, `updated` and `closed` list
what it changed, `operations` what an agent should perform (for trackers
reached through a connector, not a CLI), `warnings` anything a person should
know. It may add `next`: hints that `yanf tracker sync` moves to the result's
`next`. Save each `tracker_ref` with `common.record_ref` as soon as the item
exists, so an interrupted sync keeps what it made.

`record(art, key, replace=False)` saves a key the tracker gave an epic or task;
`common.record` does the work for adapters that support it.
"""

from typing import Protocol


class Tracker(Protocol):
    name: str

    def preflight(self) -> dict: ...

    def sync(self, repo) -> dict: ...

    def record(self, art, key: str, replace: bool = False) -> dict: ...

    def create_epic(self, epic) -> str | None: ...

    def create_task(self, task, parent_ref: str | None) -> str | None: ...

    def comment(self, art, body_md: str) -> None: ...

    def transition(self, art, status: str) -> None: ...

    def get(self, art) -> dict: ...

    def is_approved(self, art) -> dict: ...
