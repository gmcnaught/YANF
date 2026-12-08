"""What the tracker adapters share: status mapping, label names, the minimal
issue body, and saving tracker keys.

Settings are `Config.tracker_settings`: the [tracker] table with credential
keys already removed. `[tracker.status_map]` maps a YANF status to the
tracker-side name (the GitHub label suffix, the Jira status) and overrides
only the statuses it names.
"""

from .. import hostcli, log
from ..errors import YanfError, YanfFail
from ..schemas import SCHEMAS

# Statuses an epic or task can hold: the ones a tracker mirrors.
STATUSES = list(dict.fromkeys(SCHEMAS["epic"]["enums"]["status"] + SCHEMAS["task"]["enums"]["status"]))

DEFAULT_STATUS_MAPS = {
    # GitHub: a `yanf:<status>` label, named as YANF names it.
    "github": {s: s for s in STATUSES},
    # Jira: the statuses of a default software workflow.
    "jira": {
        "open": "To Do",
        "in-progress": "In Progress",
        "blocked": "In Progress",
        "in-verify": "In Review",
        "in-pr": "In Review",
        "done": "Done",
        "discarded": "Done",
        "archived": "Done",
    },
}

REF_LABEL = "yanf-ref"
STATUS_LABEL_PREFIX = "yanf:"
RISK_LABEL_PREFIX = "risk:"
SYNC_KEYS = ("created", "updated", "closed", "operations", "warnings")
# GitHub rejects bodies over 65,536 characters; Linux rejects one argument
# over 128 KiB. Both limits sit below those, with room for a marker line.
BODY_MAX_CHARS = 60_000
BODY_MAX_BYTES = 120_000


def empty_sync(name):
    """A sync result with nothing in it."""
    return {"tracker": name, **{k: [] for k in SYNC_KEYS}}


# ---------------------------------------------------------------------------
# status mapping


def status_map(tracker, settings):
    """YANF status -> tracker-side name for `tracker`, with overrides applied."""
    if tracker not in DEFAULT_STATUS_MAPS:
        raise YanfError(f"no status map for tracker {tracker!r}", code="bad-config")
    overrides = settings.get("status_map") or {}
    if not isinstance(overrides, dict):
        raise YanfError("[tracker.status_map] must be a table of status = \"name\"", code="bad-config")
    for status, name in overrides.items():
        if status not in STATUSES:
            raise YanfError(f"[tracker.status_map]: {status!r} isn't a YANF status (one of {', '.join(STATUSES)})",
                            code="bad-config")
        if not isinstance(name, str) or not name.strip():
            raise YanfError(f"[tracker.status_map]: {status} must map to a non-empty name", code="bad-config")
    return {**DEFAULT_STATUS_MAPS[tracker], **overrides}


def status_name(tracker, settings, status):
    return status_map(tracker, settings).get(status, status)


def status_label(settings, status):
    """The GitHub label for a YANF status: `yanf:<mapped name>`."""
    return STATUS_LABEL_PREFIX + status_name("github", settings, status)


def transition_name(settings, status):
    """The Jira transition that reaches `status`: `[tracker.jira] transitions`,
    else the mapped Jira status name."""
    transitions = (settings.get("jira") or {}).get("transitions") or {}
    return transitions.get(status) or status_name("jira", settings, status)


def sync_bodies(settings):
    """Whether artifact text may leave the repository (`[tracker] sync_bodies = true`)."""
    return settings.get("sync_bodies") is True


# ---------------------------------------------------------------------------
# labels and bodies


def ref_label(ref):
    return f"{REF_LABEL}:{ref}"


def risk_label(tier):
    return f"{RISK_LABEL_PREFIX}{tier}" if tier else None


def issue_body(art, settings, link=None):
    """Title, ref, status, risk and a link; the artifact text only with sync_bodies."""
    lines = [
        f"**{art.meta.get('title') or art.ref}**",
        "",
        f"- YANF ref: `{art.ref}`",
        f"- Status: {art.status}",
        f"- Risk: {art.meta.get('risk') or 'unrated'}",
    ]
    if link:
        lines.append(f"- Artifact: {link}")
    text = "\n".join(lines) + "\n"
    if sync_bodies(settings) and art.body.strip():
        text += "\n---\n\n" + art.body.strip() + "\n"
    return text


def outgoing_body(text):
    """Text a person or agent wrote, made ready to send: `(text, warnings)`.

    Every comment and digest passes through here before the tracker is asked to do
    anything. Trims; an empty body is YanfError `usage` (exit 2); over BODY_MAX_CHARS
    characters or BODY_MAX_BYTES bytes of UTF-8 is YanfFail `body-too-long`; then
    `hostcli.check_body` refuses credentials (`secret-in-body`) or redacts the looser
    matches, one warning per line. Line numbers count from the top of the text as given,
    blank lines before the first word included. `[redacted]` can be longer than what it
    replaces, so the two limits are checked again on the text that will be sent.
    """
    text = text or ""
    body = text.strip()
    if not body:
        raise YanfError("the body is empty: write what the comment should say", code="usage")
    if "\x00" in body:
        raise YanfError("the body holds a NUL character, which can't be sent", code="usage")
    chars, size = _size(body)
    if chars > BODY_MAX_CHARS or size > BODY_MAX_BYTES:
        raise YanfFail(f"the body is {chars:,} characters ({size:,} bytes); the limit is {BODY_MAX_CHARS:,} "
                       f"characters and {BODY_MAX_BYTES:,} bytes. Shorten it; nothing was sent",
                       code="body-too-long")
    # Checked with its leading blank lines, so the numbers are the file's; they hold no match.
    checked, lines = hostcli.check_body(text.rstrip())
    checked = checked.lstrip()
    chars, size = _size(checked)
    if chars > BODY_MAX_CHARS or size > BODY_MAX_BYTES:
        raise YanfFail(f"the body is {chars:,} characters ({size:,} bytes) once its credential-shaped values are "
                       f"redacted, which made it longer; the limit is {BODY_MAX_CHARS:,} characters and "
                       f"{BODY_MAX_BYTES:,} bytes. Shorten it; nothing was sent", code="body-too-long")
    return checked, [f"line {n}: redacted a credential-shaped value" for n in lines]


def _size(text):
    """`(characters, bytes of UTF-8)`."""
    return len(text), len(text.encode("utf-8", "surrogatepass"))


# ---------------------------------------------------------------------------
# tracker keys


def record_ref(repo, art, key, **fields):
    """Save `tracker_ref` on the artifact now, and log it.

    Called right after each create, so an interrupted sync keeps what it made.
    """
    art.meta["tracker_ref"] = key
    art.save()
    repo.invalidate()
    log.record(repo.config, "tracker-record", ref=art.ref, tracker_ref=key, **fields)
    return art


def record(repo, art, key, *, replace=False):
    """`yanf tracker record`: save a key on an epic or task.

    The same key again changes nothing; a different one needs `replace`.
    """
    key = str(key).strip()
    if not key:
        raise YanfError("usage: yanf tracker record <ref> <key>", code="usage")
    if art.type not in ("epic", "task"):
        raise YanfFail(f"{art.ref} is a {art.type}; only epics and tasks have tracker keys",
                       code="bad-type", ref=art.ref)
    current = art.meta.get("tracker_ref")
    current = None if current in (None, "") else str(current)
    out = {"ref": art.ref, "tracker_ref": key, "previous": current, "changed": False}
    if current == key:
        return out
    if current is not None and not replace:
        raise YanfFail(f"{art.ref} already has tracker_ref {current}; pass --replace to change it to {key}",
                       code="already-recorded", ref=art.ref)
    record_ref(repo, art, key, **({"previous": current} if current else {}))
    return {**out, "changed": True}
