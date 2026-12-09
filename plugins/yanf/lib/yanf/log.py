"""Append-only audit log: .yanf/log.jsonl records who did what."""

import json

from .util import actor, now_iso


def record(config, event, **fields):
    config.state_dir.mkdir(parents=True, exist_ok=True)
    entry = {"ts": now_iso(), "actor": actor(), "event": event, **fields}
    profile = getattr(config, "profile", None)
    if profile:  # the profile selected for this command; no key without one
        entry["profile"] = profile
    with open(config.state_dir / "log.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, sort_keys=False) + "\n")
    return entry


def read(config, limit=None):
    path = config.state_dir / "log.jsonl"
    if not path.is_file():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    entries = [json.loads(ln) for ln in lines if ln.strip()]
    return entries[-limit:] if limit else entries


def read_tolerant(config):
    """Like read, but skips lines that aren't a JSON object. Returns (entries, lines skipped)."""
    path = config.state_dir / "log.jsonl"
    if not path.is_file():
        return [], 0
    entries, skipped = [], 0
    for ln in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not ln.strip():
            continue
        try:
            entry = json.loads(ln)
        except ValueError:
            entry = None
        if isinstance(entry, dict):
            entries.append(entry)
        else:
            skipped += 1
    return entries, skipped
