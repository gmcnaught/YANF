"""The tracker adapter interface (design §7).

Local .yanf/ files are always the working copy; a tracker, when configured, is
the shared record. Adapters map these operations onto a backend. Statuses
passed to `transition` are YANF's canonical statuses.
"""

from typing import Protocol


class Tracker(Protocol):
    name: str

    def preflight(self) -> dict: ...

    def create_epic(self, epic) -> str | None: ...

    def create_task(self, task, parent_ref: str | None) -> str | None: ...

    def comment(self, art, body_md: str) -> None: ...

    def transition(self, art, status: str) -> None: ...

    def get(self, art) -> dict: ...

    def is_approved(self, art) -> dict: ...
