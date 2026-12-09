"""Read and write markdown files with a YAML-style frontmatter block.

The standard library has no YAML parser, so this supports the small subset
YANF artifacts use, and writes it back deterministically:

    ---
    key: value              # string, int, true/false, or empty (None)
    quoted: "a: b"          # single or double quotes
    tags: [a, "b c"]        # inline list
    items:                  # block list
      - a
      - b
    ---
    body

Anything outside this subset is a parse error rather than a silent guess.
"""

import re

from .errors import YanfError, YanfFail
from .util import has_refused

_KEY = re.compile(r"^([A-Za-z_][A-Za-z0-9_-]*):(?:\s+(.*)|\s*)$")
_INT = re.compile(r"^-?\d+$")
_NEEDS_QUOTES = re.compile(r"(^[\s\[\]{}>|*&!%@`'\",?-])|(:\s)|(\s#)|(\s$)|(^$)")


def split(text):
    """Return (frontmatter_text, body). Missing frontmatter gives ('', text)."""
    if not text.startswith("---\n") and text.strip() != "---":
        return "", text
    end = text.find("\n---", 3)
    if end == -1:
        raise YanfFail("frontmatter block is not closed with ---", code="frontmatter")
    fm = text[4:end]
    rest = text[end + 4 :]
    if rest.startswith("\n"):
        rest = rest[1:]
    return fm, rest


def parse(text, where=None):
    """Parse a document into (meta: dict, body: str)."""
    fm, body = split(text)
    meta = {}
    lines = fm.split("\n") if fm else []
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip() or line.lstrip().startswith("#"):
            i += 1
            continue
        m = _KEY.match(line)
        if not m:
            raise YanfFail(f"can't parse frontmatter line {i + 2}: {line!r}", code="frontmatter", ref=where)
        key, raw = m.group(1), m.group(2)
        if raw is None or raw.strip() == "":
            # Either an empty value or a block list.
            items = []
            j = i + 1
            while j < len(lines) and re.match(r"^\s+-\s", lines[j] + " "):
                items.append(_scalar(lines[j].strip()[1:].strip()))
                j += 1
            meta[key] = items if items else None
            i = j
            continue
        meta[key] = _value(raw.strip(), where)
        i += 1
    return meta, body


def _value(raw, where):
    if raw.startswith("["):
        if not raw.endswith("]"):
            raise YanfFail(f"unterminated list: {raw!r}", code="frontmatter", ref=where)
        inner = raw[1:-1].strip()
        if not inner:
            return []
        return [_scalar(p) for p in _split_list(inner)]
    return _scalar(raw)


def _split_list(inner):
    parts, buf, quote = [], [], None
    for ch in inner:
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
            buf.append(ch)
        elif ch == ",":
            parts.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
    parts.append("".join(buf).strip())
    return [p for p in parts if p != ""]


def _scalar(raw):
    raw = raw.strip()
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "\"'":
        s = raw[1:-1]
        return s.replace('\\"', '"') if raw[0] == '"' else s.replace("''", "'")
    # Strip a trailing comment on unquoted values.
    if " #" in raw:
        raw = raw.split(" #", 1)[0].rstrip()
    low = raw.lower()
    if low in ("true", "yes"):
        return True
    if low in ("false", "no"):
        return False
    if low in ("null", "~", ""):
        return None
    if _INT.fullmatch(raw):
        return int(raw)
    return raw


def dump(meta, body):
    """Serialize meta and body back to a document. Key order is preserved.

    A scalar or list entry that holds a refused character (util.REFUSED_CHARS) raises
    `bad-value` (exit 2), naming the field and not the value: a line break in a value would
    start a new frontmatter line.
    """
    out = ["---"]
    for key, val in meta.items():
        if has_refused(key) or any(has_refused(v) for v in (val if isinstance(val, list) else [val])):
            raise YanfError(f"'{shown(key)}' holds a line break or another control character; "
                            "give it on one line", code="bad-value")
        if isinstance(val, list):
            out.append(f"{key}: [{', '.join(_fmt(v) for v in val)}]")
        elif val is None:
            out.append(f"{key}:")
        else:
            out.append(f"{key}: {_fmt(val)}")
    out.append("---")
    text = "\n".join(out) + "\n"
    if body:
        text += body if body.startswith("\n") else "\n" + body
        if not text.endswith("\n"):
            text += "\n"
    return text


def shown(key):
    """A field name for a message: refused characters replaced, and cut short."""
    return "".join("?" if has_refused(c) else c for c in str(key))[:60]


def _fmt(v):
    if v is True:
        return "true"
    if v is False:
        return "false"
    if v is None:
        return '""'
    if isinstance(v, int):
        return str(v)
    s = str(v)
    if _NEEDS_QUOTES.search(s) or s.lower() in ("true", "false", "yes", "no", "null", "~") or _INT.fullmatch(s) or "," in s:
        return '"' + s.replace('"', '\\"') + '"'
    return s
