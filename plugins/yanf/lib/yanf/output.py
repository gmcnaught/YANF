"""The output contract every command follows.

With --json a command prints exactly one object:

    {"ok": bool, "data": ..., "errors": [{"code", "message", "ref"?}], "next": [str]}

`next` holds suggested follow-up commands. Without --json, commands print short
markdown meant for people.
"""

import json
from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class Result:
    data: Any = None
    errors: list = field(default_factory=list)
    next: list = field(default_factory=list)
    render: Callable[["Result"], str] | None = None
    # Set when errors represent an expected failure (exit 1) rather than success.
    failed: bool = False

    @property
    def ok(self):
        return not self.failed and not self.errors

    def exit_code(self):
        return 0 if self.ok else 1

    def to_json(self):
        return json.dumps(
            {"ok": self.ok, "data": self.data, "errors": self.errors, "next": self.next},
            indent=2,
            sort_keys=False,
            default=str,
        )

    def to_text(self):
        parts = []
        if self.render is not None:
            text = self.render(self)
            if text:
                parts.append(text.rstrip())
        elif self.data is not None:
            parts.append(json.dumps(self.data, indent=2, default=str))
        if self.errors:
            parts.append("\n".join(f"✗ {_fmt_error(e)}" for e in self.errors))
        if self.next:
            parts.append("Next:\n" + "\n".join(f"  {n}" for n in self.next))
        return "\n\n".join(parts) + "\n" if parts else ""


def _fmt_error(e):
    ref = f"{e['ref']}: " if e.get("ref") else ""
    return f"{ref}{e['message']}"


def error_result(err):
    return Result(errors=[err.as_dict()], failed=True)


def table(rows, headers):
    """Render a small markdown table."""
    if not rows:
        return ""
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    for r in rows:
        out.append("| " + " | ".join(str(c) if c is not None else "" for c in r) + " |")
    return "\n".join(out)
