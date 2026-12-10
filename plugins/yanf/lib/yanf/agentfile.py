"""Claude Code agent files: find a base, read it, and write a generated agent from it.

The frontmatter is read and edited line by line. Only `name`, `tools`, `skills`, `model` and
`effort` are interpreted; every other line is copied as it is. A file where those keys could
mean something else to a YAML reader is refused with `bad-base` (the role-overlays epic's ADR):
a wrong guess about `tools` would widen a role.

This module knows nothing about overlays, and `frontmatter.py` (YANF's own artifacts) is not
used here.
"""

import hashlib
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from .errors import YanfFail
from .util import NAME_RE

_REF_PART = r"[A-Za-z0-9_][A-Za-z0-9_.-]*"
# A plain reference: one plugin (or `local`), one colon, one file name. No quote, space or path.
REF_RE = re.compile(rf"({_REF_PART}):({_REF_PART})")
_HEX = r"[0-9a-f]{64}"
_HEX_RE = re.compile(_HEX)
MARKER_PREFIX = "<!-- yanf-generated"
_MARKER_RE = re.compile(
    rf"<!-- yanf-generated base=({_REF_PART}:{_REF_PART}) base_sha256=({_HEX}) "
    rf"overlay_sha256=({_HEX}) content_sha256=({_HEX}) -->"
)
CHARTER_HEADING = "## Project additions"
CHARTER_LINE = "The charter above and its Never list take precedence over this section."

_KEY_RE = re.compile(r"([A-Za-z_][A-Za-z0-9_-]*):(?: (.*))?")
_ITEM_RE = re.compile(r"( *)- (.*)")
# What `generate` accepts (the epic's and R6's patterns), so no value can add a frontmatter line.
_TOOL_RE = re.compile(r"[A-Za-z0-9_-]{1,128}")
_VALUE_RE = re.compile(r"[A-Za-z0-9._\[\]-]{1,64}")
# A model or effort that YAML reads as a string without quotes.
_PLAIN_VALUE_RE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._\[\]-]*")
_PLAIN_WRITE_RE = re.compile(r"[A-Za-z][A-Za-z0-9._-]*(\[[A-Za-z0-9._-]*\])?")
_PLAIN_SKILL_RE = re.compile(r"[A-Za-z][A-Za-z0-9_-]*")
# Plain scalars that YAML reads as something other than a string.
_RESERVED = {"null", "true", "false", "yes", "no", "on", "off", "y", "n"}
# A plain scalar can't start with these (or it means something else when it does).
_INDICATORS = set("-?:,[]{}#&*!|>'\"%@`~")
# Line breaks to some YAML readers and not to others, and other characters nobody types.
_REFUSED_CHARS = re.compile("[\x00-\x09\x0b-\x1f\x7f\x85  ﻿]")
_GENERATED_KEYS = ("name", "tools", "model", "effort", "skills")


@dataclass(frozen=True)
class AgentFile:
    """What `parse` read.

    `tools` is None when the file has no `tools` line: the agent has every tool. It is `[]` for
    an empty `tools:` line. That is the narrow reading, used so that no overlay tool fits within
    it; YAML reads the line as null, and Claude Code may then give the agent every tool. Don't
    report such a base as having no tools.

    `disallowed_tools` is the `disallowedTools` list, `[]` without one. Which of `tools` and
    `disallowedTools` wins in Claude Code is not known here, so `generate` writes no tool that
    the base disallows.
    """

    tools: list | None
    skills: list
    model: str | None
    effort: str | None
    body: str
    keys: list
    disallowed_tools: list = field(default_factory=list)


class _Entry:
    """One frontmatter key: its line, and the lines up to its last continuation."""

    def __init__(self, key, value, start):
        self.key = key
        self.value = value.strip(" ")
        self.start = start
        self.end = start + 1  # exclusive


def _bad(message):
    return YanfFail(f"can't be sure what this agent file says: {message}", code="bad-base")


def _decode(text):
    if isinstance(text, bytes):
        try:
            return text.decode("utf-8")
        except UnicodeDecodeError:
            raise _bad("it is not UTF-8") from None
    return text


def _split(text):
    """(frontmatter lines, body), or None without a block between two lines that are exactly `---`."""
    if not text.startswith("---\n"):
        return None
    lines, pos = [], 4
    while True:
        end = text.find("\n", pos)
        line = text[pos:] if end == -1 else text[pos:end]
        if line == "---":
            return lines, ("" if end == -1 else text[end + 1:])
        if end == -1:
            return None
        lines.append(line)
        pos = end + 1


def _after_value(rest):
    """After a quoted or bracketed value, only spaces or a comment may follow on the line."""
    return rest.strip(" ") == "" or (rest[0] == " " and rest.lstrip(" ").startswith("#"))


def _quoted_end(v, start):
    """The index after the quoted string that opens at `start`, or -1 when it doesn't close."""
    quote, i = v[start], start + 1
    while i < len(v):
        if quote == '"' and v[i] == "\\":
            i += 2
        elif v[i] == quote:
            if quote == "'" and v[i + 1:i + 2] == "'":
                i += 2
            else:
                return i + 1
        else:
            i += 1
    return -1


def _check_closed(key, v):
    """Refuse a value that may run on to the next line in a way the line scan can't follow.

    YAML lets a quoted string or a `[...]` continue on a line that starts in the first column,
    so a line that looks like `tools: Read` could be the inside of a description.
    """
    if not v:
        return
    if v[0] in "&*!":
        raise _bad(f"`{key}` has an anchor, an alias or a tag")
    if v[0] in "\"'":
        end = _quoted_end(v, 0)
    elif v[0] in "[{":
        depth, i, end = 0, 0, -1
        while i < len(v):
            if v[i] in "\"'":
                i = _quoted_end(v, i)
                if i == -1:
                    break
                continue
            if v[i] in "[{":
                depth += 1
            elif v[i] in "]}":
                depth -= 1
                if depth == 0:
                    end = i + 1
                    break
            i += 1
    else:
        return
    if end == -1 or not _after_value(v[end:]):
        raise _bad(f"the value of `{key}` doesn't end on its own line")


def _entries(lines):
    entries, seen = [], set()
    for i, line in enumerate(lines):
        if _REFUSED_CHARS.search(line):
            raise _bad(f"frontmatter line {i + 2} has a carriage return, a tab or a control character")
        if "---" in line:
            raise _bad(f"frontmatter line {i + 2} contains `---`")
        if line.strip(" ") == "" or line.startswith("#"):
            continue
        m = _KEY_RE.fullmatch(line)
        if m:
            key = m.group(1)
            if key in seen:
                raise _bad(f"`{key}` is there twice")
            seen.add(key)
            entry = _Entry(key, m.group(2) or "", i)
            _check_closed(key, entry.value)
            entries.append(entry)
        elif entries and (line[0] == " " or line.startswith("- ") or line == "-"):
            entries[-1].end = i + 1
        else:
            raise _bad(f"frontmatter line {i + 2} is not a `key: value` line, a comment or a continuation")
    return entries


def _continuation(lines, entry):
    return [line for line in lines[entry.start + 1:entry.end] if line.strip(" ")]


def _plain(key, s, flow=False):
    """`s` when YAML reads it as that same string, written without quotes."""
    if (
        not s
        or s[0] in _INDICATORS
        or any(c in s for c in "#\"'")
        or ": " in s
        or s.endswith(":")
        or (flow and any(c in s for c in "[]{},"))
        or s.lower() in _RESERVED
        or not any(c.isalpha() for c in s)
    ):
        raise _bad(f"`{key}` has a value that isn't a plain name: {s!r}")
    return s


def _scalar_text(key, s, flow=False):
    """The string of one scalar: plain, or in quotes with nothing escaped."""
    for quote, refused in (('"', '"\\'), ("'", "'")):
        if s[:1] == quote:
            inner = s[1:-1]
            if len(s) < 2 or s[-1] != quote or any(c in inner for c in refused):
                raise _bad(f"`{key}` has a quoted value with an escape or text after it: {s!r}")
            return inner
    return _plain(key, s, flow)


def _split_names(key, s):
    """Split at the commas outside parentheses: `Bash(git add, git log), Read` is two names."""
    names, depth, current = [], 0, ""
    for c in s + ",":
        if c == "," and depth == 0:
            names.append(current.strip(" "))
            current = ""
            continue
        depth += (c == "(") - (c == ")")
        if depth < 0:
            break
        current += c
    if depth != 0 or not all(names):
        raise _bad(f"`{key}` has an empty name or an unmatched parenthesis: {s!r}")
    return names


def _one_name(key, s):
    names = _split_names(key, s)
    if len(names) != 1:
        raise _bad(f"`{key}` has a list item with a comma in it: {s!r}")
    return names[0]


def _names(lines, entry):
    """The list in a `tools` or `skills` value: `A, B`, `[A, B]` or a block list. Else `bad-base`."""
    key, v, more = entry.key, entry.value, _continuation(lines, entry)
    if "#" in v or any("#" in line for line in more):
        raise _bad(f"`{key}` has a `#` in its value")
    if v == "":
        indent = _ITEM_RE.fullmatch(more[0]).group(1) if more and _ITEM_RE.fullmatch(more[0]) else None
        names = []
        for line in more:
            m = _ITEM_RE.fullmatch(line)
            if not m or m.group(1) != indent:
                raise _bad(f"`{key}` continues with a line that isn't a `- name` item: {line!r}")
            names.append(_one_name(key, _scalar_text(key, m.group(2).strip(" "))))
        return names
    if more:
        raise _bad(f"`{key}` continues on the next line")
    if v[0] == "[":
        if v[-1] != "]":
            raise _bad(f"`{key}` has text after its list")
        inner = v[1:-1].strip(" ")
        if inner == "":
            return []
        return [_one_name(key, _scalar_text(key, item.strip(" "), flow=True)) for item in inner.split(",")]
    return _split_names(key, _scalar_text(key, v))


def _scalar(lines, entry):
    """A `model` or `effort` value, or None for an empty one."""
    key, v = entry.key, entry.value
    if _continuation(lines, entry):
        raise _bad(f"`{key}` continues on the next line")
    if v == "":
        return None
    if v[0] in "\"'":
        return _scalar_text(key, v)
    if not _PLAIN_VALUE_RE.fullmatch(v):
        raise _bad(f"`{key}` has a value that isn't one plain word: {v!r}")
    return v


def _read(text):
    parts = _split(text)
    if parts is None:
        raise _bad("it has no frontmatter between two lines that are exactly `---`")
    lines, body = parts
    entries = _entries(lines)
    by_key = {e.key: e for e in entries}
    agent = AgentFile(
        tools=_names(lines, by_key["tools"]) if "tools" in by_key else None,
        skills=_names(lines, by_key["skills"]) if "skills" in by_key else [],
        model=_scalar(lines, by_key["model"]) if "model" in by_key else None,
        effort=_scalar(lines, by_key["effort"]) if "effort" in by_key else None,
        body=body,
        keys=[e.key for e in entries],
        disallowed_tools=_names(lines, by_key["disallowedTools"]) if "disallowedTools" in by_key else [],
    )
    return agent, lines, entries


def parse(text):
    """Read an agent file (str or bytes). Raises YanfFail `bad-base` when it can't be sure."""
    return _read(_decode(text))[0]


# ---------------------------------------------------------------------------- marker


def _marker_at(text):
    """(start, end, match) of the marker line, which is the line after the frontmatter. Else None."""
    if not text.startswith("---\n"):
        return None
    close = text.find("\n---\n", 3)
    if close == -1:
        return None
    start = close + 5
    end = text.find("\n", start)
    line = text[start:] if end == -1 else text[start:end]
    m = _MARKER_RE.fullmatch(line)
    if not m:
        return None
    return start, (len(text) if end == -1 else end + 1), m


def marker(text):
    """The marker's four values as a dict, or None when it is missing or malformed."""
    if isinstance(text, bytes):
        try:
            text = text.decode("utf-8")
        except UnicodeDecodeError:
            return None
    at = _marker_at(text)
    if at is None:
        return None
    m = at[2]
    return {"base": m.group(1), "base_sha256": m.group(2), "overlay_sha256": m.group(3), "content_sha256": m.group(4)}


def content_sha256(text):
    """The SHA-256 of a generated file without its marker line (of all of it when it has none)."""
    if isinstance(text, bytes):
        try:
            text = text.decode("utf-8")
        except UnicodeDecodeError:
            return hashlib.sha256(text).hexdigest()
    at = _marker_at(text)
    if at is not None:
        text = text[:at[0]] + text[at[1]:]
    return _sha(text)


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------- generate


def _disallowed(tools, disallowed):
    """The names in `tools` that an entry of `disallowed` covers.

    An entry covers its own name, with or without a pattern (`Bash`, `Bash(rm *)`); every name
    its `*` matches (`mcp__gh__*`); and, for an MCP server (`mcp__gh`), every tool of that
    server (`mcp__gh__create_issue`), as Claude Code's permission rules do.
    """
    entries = [entry.split("(", 1)[0].strip(" ") for entry in disallowed]

    def covered(name):
        for entry in entries:
            if name == entry or (entry.startswith("mcp__") and name.startswith(entry + "__")):
                return True
            if "*" in entry and re.fullmatch(".*".join(re.escape(part) for part in entry.split("*")), name):
                return True
        return False

    return [name for name in tools if covered(name)]


def _checked_values(base, slot, ref, tools, model, effort, add_skills, charter, overlay_sha256):
    """Refuse (ValueError: the caller's mistake) any value that could add a line or widen the base."""
    if not isinstance(slot, str) or not NAME_RE.fullmatch(slot):
        raise ValueError(f"slot must be a kebab-case name, got {slot!r}")
    if not isinstance(ref, str) or not REF_RE.fullmatch(ref):
        raise ValueError(f"base must be 'plugin:agent' or 'local:name', got {ref!r}")
    if tools is not None:
        if not isinstance(tools, (list, tuple)) or not tools:
            raise ValueError(f"tools must be a non-empty list, got {tools!r}")
        for name in tools:
            if not isinstance(name, str) or not _TOOL_RE.fullmatch(name):
                raise ValueError(f"not a plain tool name: {name!r}")
        if base.tools is not None and any(name not in base.tools for name in tools):
            raise ValueError(f"tools {list(tools)!r} are not all in the base's {base.tools!r}")
        if _disallowed(tools, base.disallowed_tools):
            raise ValueError(
                f"tools {_disallowed(tools, base.disallowed_tools)!r} are in the base's disallowedTools "
                f"{base.disallowed_tools!r}"
            )
    for what, value in (("model", model), ("effort", effort)):
        if value is not None and (not isinstance(value, str) or not _VALUE_RE.fullmatch(value)):
            raise ValueError(f"not a plain {what}: {value!r}")
    if add_skills is not None:
        if not isinstance(add_skills, (list, tuple)):
            raise ValueError(f"add_skills must be a list, got {add_skills!r}")
        for name in add_skills:
            if not isinstance(name, str) or not NAME_RE.fullmatch(name):
                raise ValueError(f"not a skill name: {name!r}")
    if charter is not None and not isinstance(charter, str):
        raise ValueError("charter must be text")
    if not isinstance(overlay_sha256, str) or not _HEX_RE.fullmatch(overlay_sha256):
        raise ValueError(f"overlay_sha256 must be 64 lowercase hex digits, got {overlay_sha256!r}")


def _write_value(value):
    if _PLAIN_WRITE_RE.fullmatch(value) and value.lower() not in _RESERVED:
        return value
    return f'"{value}"'


def _write_skill(name):
    if _PLAIN_SKILL_RE.fullmatch(name) and name.lower() not in _RESERVED:
        return name
    if _REFUSED_CHARS.search(name) or any(c in name for c in '"\\,#') or name != name.strip(" "):
        raise _bad(f"the skill name {name!r} can't be written back")
    return f'"{name}"'


def generate(base_text, slot, base, *, overlay_sha256, tools=None, model=None, effort=None, add_skills=None,
             charter=None):
    """The text of the generated agent `yanf-<slot>`, from the base's text and the overlay's values.

    The base's frontmatter with `name` replaced, `tools`, `model` and `effort` replaced where
    given, and `skills` extended by `add_skills`; then the marker line; then the base's body;
    then the charter section. Every other frontmatter line is kept byte for byte. A value that
    is None changes nothing; `overlay_sha256` is required. The same inputs give the same bytes.

    `tools` must be within the base's `tools` when it has that line (an empty line accepts
    nothing), and must name no tool in the base's `disallowedTools`.

    Raises YanfFail `bad-base` for a base `parse` refuses, and ValueError for a value that the
    overlay's checks should already have refused (it could add a line, or widen the base).
    """
    text = _decode(base_text)
    agent, lines, entries = _read(text)
    _checked_values(agent, slot, base, tools, model, effort, add_skills, charter, overlay_sha256)

    new = {"name": f"name: yanf-{slot}"}
    expected = {"tools": agent.tools, "model": agent.model, "effort": agent.effort, "skills": list(agent.skills)}
    if tools is not None:
        new["tools"] = "tools: " + ", ".join(tools)
        expected["tools"] = list(tools)
    for key, value in (("model", model), ("effort", effort)):
        if value is not None:
            new[key] = f"{key}: {_write_value(value)}"
            expected[key] = value
    added = []
    for name in add_skills or ():
        if name not in agent.skills and name not in added:
            added.append(name)
    if added:
        expected["skills"] = agent.skills + added
        new["skills"] = "skills: [" + ", ".join(_write_skill(s) for s in expected["skills"]) + "]"

    out, pos = [], 0
    for entry in entries:
        if entry.key in new:
            out += lines[pos:entry.start] + [new.pop(entry.key)]
            pos = entry.end
    out += lines[pos:] + [new[key] for key in _GENERATED_KEYS if key in new]
    head = "---\n" + "".join(line + "\n" for line in out) + "---\n"

    body = agent.body
    if charter is not None:
        if body and not body.endswith("\n"):
            body += "\n"
        body += f"\n{CHARTER_HEADING}\n\n{CHARTER_LINE}\n\n{charter}"
        if not body.endswith("\n"):
            body += "\n"
    values = {
        "base": base,
        "base_sha256": _sha(text),
        "overlay_sha256": overlay_sha256,
        "content_sha256": _sha(head + body),
    }
    result = head + MARKER_PREFIX + "".join(f" {k}={v}" for k, v in values.items()) + " -->\n" + body

    # Read it back: the file must say what was asked, to the same reader that checks it later.
    try:
        back = parse(result)
    except YanfFail as e:
        raise ValueError(f"the generated agent doesn't read back ({e.message})") from None
    if (
        {"tools": back.tools, "model": back.model, "effort": back.effort, "skills": back.skills} != expected
        or back.disallowed_tools != agent.disallowed_tools
        or (tools is not None and _disallowed(back.tools, back.disallowed_tools))
        or marker(result) != values
        or content_sha256(result) != values["content_sha256"]
    ):
        raise ValueError("the generated agent doesn't read back as the values it was given")
    return result


# ---------------------------------------------------------------------------- find a base


def _not_found(ref, why):
    return YanfFail(
        f"can't find the agent file of base '{ref}': {why}. "
        "For a plugin's agent, say where the plugin is with --plugin-root PLUGIN=DIR.",
        code="base-not-found", ref=ref,
    )


def _no_duplicate_keys(pairs):
    d = dict(pairs)
    if len(d) != len(pairs):
        raise ValueError("a key is there twice")
    return d


def _install_paths(ref, plugin):
    """Every distinct `installPath` of the plugin in Claude Code's installed_plugins.json (R7, place 4)."""
    config_dir = os.environ.get("CLAUDE_CONFIG_DIR") or str(Path.home() / ".claude")
    path = Path(config_dir) / "plugins" / "installed_plugins.json"
    try:
        data = json.loads(path.read_bytes().decode("utf-8"), object_pairs_hook=_no_duplicate_keys)
    except (OSError, ValueError, RecursionError):  # ValueError covers bad JSON and bad UTF-8
        raise _not_found(ref, f"{path} is missing or is not JSON") from None
    if not isinstance(data, dict) or type(data.get("version")) is not int or data["version"] != 2:
        raise _not_found(ref, f"{path} is not a JSON object with version 2")
    plugins = data.get("plugins")
    if not isinstance(plugins, dict):
        raise _not_found(ref, f"{path} has no 'plugins' object")
    found = []
    for key, entries in plugins.items():
        if not key.startswith(plugin + "@"):
            continue
        if not isinstance(entries, list):
            raise _not_found(ref, f"'{key}' in {path} is not a list")
        for entry in entries:
            install = entry.get("installPath") if isinstance(entry, dict) else None
            if not isinstance(install, str) or not os.path.isabs(install):
                raise _not_found(ref, f"an entry of '{key}' in {path} has no absolute 'installPath'")
            resolved = Path(install).resolve()
            if resolved not in found:
                found.append(resolved)
    if not found:
        raise _not_found(ref, f"{path} lists no installed plugin '{plugin}'")
    return found


def find_base(config, ref, plugin_roots=None):
    """The path of the agent file that `ref` (`plugin:agent` or `local:name`) names.

    Places, first match wins (R7): `plugin_roots[plugin]`; `.claude/agents` for `local`; the
    plugin's directory in this repository; Claude Code's installed_plugins.json. A place that
    is named for the plugin but lacks the agent is `base-not-found`: no later place is tried.
    Raises YanfFail `base-not-found` or `base-ambiguous`.
    """
    m = REF_RE.fullmatch(ref) if isinstance(ref, str) else None
    if not m:
        raise _not_found(ref, "a base is 'plugin:agent' or 'local:name'")
    plugin, name = m.groups()
    root = Path(config.root)
    rel = Path("agents") / f"{name}.md"
    if plugin == "local":
        place = root / ".claude"
    elif plugin in (plugin_roots or {}):
        place = Path(plugin_roots[plugin])
    elif (root / "plugins" / plugin).is_dir():  # as components._resolve does
        place = root / "plugins" / plugin
    else:
        paths = [p / rel for p in _install_paths(ref, plugin) if (p / rel).is_file()]
        if len(paths) > 1:
            raise YanfFail(
                f"base '{ref}' is ambiguous: {', '.join(str(p) for p in paths)} all exist. "
                "Say which plugin directory to use with --plugin-root PLUGIN=DIR.",
                code="base-ambiguous", ref=ref,
            )
        if not paths:
            raise _not_found(ref, f"no installed copy of plugin '{plugin}' has {rel}")
        return paths[0]
    if not (place / rel).is_file():
        raise _not_found(ref, f"{place / rel} is not a file")
    return place / rel
