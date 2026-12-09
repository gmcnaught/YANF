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

`comment(art, body_md, key=None)` posts text on an epic's or task's item and
returns `{ref, tracker, tracker_ref, action}`, plus `url` where the tracker
has one and, when the adapter has any, `warnings` (a list; the caller treats a
missing key as empty and adds it after the body check's own). `action` is
`created`, `updated` or `appended`. With `key`, a tracker that can find its
earlier comment for that key replaces it, so a repeated call leaves one
comment; on a tracker other people can write to, only a comment the posting
account wrote counts as earlier. The caller passes `body_md` through
`common.outgoing_body` first; an adapter never sends text that hasn't been.

`post_digest(date, body_md)` stores the digest written for `date` (a checked
`YYYY-MM-DD`), one per date: posting again for the same date replaces it. It
returns `{tracker, date, action}` with `action` `created` or `updated`, plus
where it went (`issue` and `url`, or `path`) and, when there are any,
`warnings`. `body_md` has passed `common.outgoing_body`, as for `comment`.

`last_digest()` says when the newest digest `post_digest` stored was posted: an
aware UTC datetime, or `None` when there is none. It writes nothing. The
newest is the one for the newest date, so editing an older date's digest doesn't
change the answer; on a tracker other people can write to, only a digest the
posting account wrote counts. A tracker that can't be read raises, as in
`post_digest`. Nothing but the time comes back: no text of any digest.
"""

from datetime import datetime

from typing import Protocol


class Tracker(Protocol):
    name: str

    def preflight(self) -> dict: ...

    def sync(self, repo) -> dict: ...

    def record(self, art, key: str, replace: bool = False) -> dict: ...

    def create_epic(self, epic) -> str | None: ...

    def create_task(self, task, parent_ref: str | None) -> str | None: ...

    def comment(self, art, body_md: str, key: str | None = None) -> dict: ...

    def post_digest(self, date: str, body_md: str) -> dict: ...

    def last_digest(self) -> datetime | None: ...

    def transition(self, art, status: str) -> None: ...

    def get(self, art) -> dict: ...

    def is_approved(self, art) -> dict: ...
