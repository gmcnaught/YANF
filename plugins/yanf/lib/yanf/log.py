"""Append-only audit log: .yanf/log.jsonl records who did what."""

import json

from .util import actor, now_iso


def record(config, event, **fields):
    config.state_dir.mkdir(parents=True, exist_ok=True)
    entry = {"ts": now_iso(), "actor": actor(), "event": event, **fields}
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
