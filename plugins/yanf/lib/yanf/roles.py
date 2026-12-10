"""Project-specific roles: `yanf role new <slot>` (design §3.2)."""

import re
import tomllib

from . import log
from .errors import YanfError, YanfFail
from .util import check_name, check_value

AGENT_TEMPLATE = """---
name: {slot}
description: {description}
tools: Read, Grep, Glob, Bash
skills: [practice-{slot}]
---

# {title}

## Charter
<!-- What this role owns, in one paragraph. -->

## Produces
<!-- Which artifacts or records it writes, and through which yanf commands. -->

## Never
<!-- What it must not do. Hooks enforce the hard limits; list the rest here. -->
"""

SKILL_TEMPLATE = """---
name: practice-{slot}
description: Working knowledge for the {slot} role in this project. Use when acting as {slot}.
---

# Practice: {title}

## Checklist
- [ ]

## Project conventions
<!-- What's specific to this codebase. -->
"""


def new(config, slot, description=None):
    check_value(description, "--description")  # it goes to the agent file's frontmatter
    check_name(slot, "role slot")
    root = config.root
    agent = root / ".claude" / "agents" / f"{slot}.md"
    skill = root / ".claude" / "skills" / f"practice-{slot}" / "SKILL.md"
    cfg_path = root / "yanf.toml"
    if slot in config.roles:
        raise YanfFail(f"role slot '{slot}' already exists (bound to {config.roles[slot]})", code="exists")
    for p in (agent, skill):
        if p.exists():
            raise YanfFail(f"{p.relative_to(root)} already exists", code="exists")
    title = slot.replace("-", " ").title()
    desc = description or f"{title} for this project. Use for work in the {slot} role."
    try:  # encoded before anything is made on disk
        agent_data = AGENT_TEMPLATE.format(slot=slot, title=title, description=desc).encode("utf-8")
        skill_data = SKILL_TEMPLATE.format(slot=slot, title=title).encode("utf-8")
    except UnicodeEncodeError:
        raise YanfError("--description isn't valid UTF-8 text", code="bad-value") from None

    text = cfg_path.read_text(encoding="utf-8")
    line = f'{slot} = "local:{slot}"'
    m = re.search(r"^\[roles\][^\n]*\n", text, re.M)
    if m:
        # Insert at the end of the [roles] table (before the next table or EOF).
        nxt = re.search(r"^\[", text[m.end():], re.M)
        at = m.end() + (nxt.start() if nxt else len(text) - m.end())
        before = text[:at].rstrip("\n") + "\n"
        text = before + line + "\n" + ("\n" if nxt else "") + text[at:].lstrip("\n")
    else:
        text = text.rstrip("\n") + f"\n\n[roles]\n{line}\n"
    # The regex above only finds a plain `[roles]` header at column 0. Parse what it built
    # before anything is made on disk: for any other form (indented, `[ roles ]`, `["roles"]`,
    # dotted or inline) the text has a second roles table, or the binding isn't in it.
    try:
        parsed = tomllib.loads(text)
        roles = parsed.get("roles")
        bound = isinstance(roles, dict) and roles.get(slot) == f"local:{slot}"
    except tomllib.TOMLDecodeError:
        bound = False
    if not bound:
        raise YanfFail(
            f"can't add the role to {cfg_path.name}: its roles table isn't a plain [roles] header "
            f"at the start of a line. Nothing was written. Add `{line}` under [roles] by hand, "
            f"or rewrite the table as a plain [roles] header and run this again",
            code="roles-header",
        )
    agent.parent.mkdir(parents=True, exist_ok=True)
    skill.parent.mkdir(parents=True, exist_ok=True)
    agent.write_bytes(agent_data)
    skill.write_bytes(skill_data)
    cfg_path.write_text(text, encoding="utf-8")
    log.record(config, "role-new", slot=slot)
    return {
        "slot": slot,
        "agent": str(agent.relative_to(root)),
        "skill": str(skill.relative_to(root)),
        "binding": line,
    }
