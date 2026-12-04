#!/usr/bin/env python3
"""Release facts for .github/workflows/release.yml (prd/release-ci R2, R5).

Checks that the three version strings agree, prints the version, and writes
that version's `## <version>` section of CHANGELOG.md to a notes file.

    release_info.py --notes FILE [--root DIR]

Exit codes: 0 ok; 1 a version mismatch or a missing or empty changelog
section, with one line on stderr naming the problem; 2 a usage error.
Standard library only; it makes no network calls and decides nothing else.
"""

import argparse
import json
import re
import sys
from pathlib import Path

INIT = "plugins/yanf/lib/yanf/__init__.py"
PLUGINS = (
    "plugins/yanf/.claude-plugin/plugin.json",
    "plugins/yanf-sdlc/.claude-plugin/plugin.json",
)
CHANGELOG = "CHANGELOG.md"


class ReleaseError(Exception):
    """An expected failure: exit 1 with this one-line message."""


def read_init_version(root):
    path = Path(root) / INIT
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as e:
        raise ReleaseError(f"can't read {INIT}: {e.strerror}") from None
    m = re.search(r"""^__version__\s*=\s*["']([^"']+)["']""", text, re.M)
    if not m:
        raise ReleaseError(f"no __version__ in {INIT}")
    return m.group(1)


def read_plugin_version(root, rel):
    try:
        data = json.loads((Path(root) / rel).read_text(encoding="utf-8"))
    except OSError as e:
        raise ReleaseError(f"can't read {rel}: {e.strerror}") from None
    except ValueError as e:
        raise ReleaseError(f"{rel} isn't valid JSON: {e}") from None
    version = data.get("version") if isinstance(data, dict) else None
    if not isinstance(version, str) or not version:
        raise ReleaseError(f"no version in {rel}")
    return version


def check_versions(root):
    """Return the version when all three agree; raise ReleaseError naming the first that doesn't."""
    version = read_init_version(root)
    for rel in PLUGINS:
        other = read_plugin_version(root, rel)
        if other != version:
            raise ReleaseError(f"version mismatch: {INIT} says {version}, {rel} says {other}")
    return version


def changelog_section(text, version):
    """The body of the `## <version>` section, up to the next `## ` heading, stripped.

    The heading may carry a suffix after whitespace (`## 0.3.0 — 2026-12-03`),
    but the version must end there: `## 0.3.0` doesn't match `## 0.3.01`.
    Returns None when there's no such heading; raises ReleaseError when there
    are two.
    """
    heading = re.compile(r"## " + re.escape(version) + r"(?:\s.*)?")
    lines = text.splitlines()
    starts = [i for i, line in enumerate(lines) if heading.fullmatch(line.rstrip())]
    if not starts:
        return None
    if len(starts) > 1:
        raise ReleaseError(f"{CHANGELOG} has {len(starts)} '## {version}' sections")
    body = []
    for line in lines[starts[0] + 1:]:
        if line.startswith("## "):
            break
        body.append(line)
    return "\n".join(body).strip()


def release_notes(root, version):
    try:
        text = (Path(root) / CHANGELOG).read_text(encoding="utf-8")
    except OSError as e:
        raise ReleaseError(f"can't read {CHANGELOG}: {e.strerror}") from None
    section = changelog_section(text, version)
    if section is None:
        raise ReleaseError(f"{CHANGELOG} has no '## {version}' section")
    if not section:
        raise ReleaseError(f"{CHANGELOG}'s '## {version}' section is empty")
    return section


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--notes", required=True, help="file to write the release notes to")
    parser.add_argument("--root", default=".", help="repository root (default: .)")
    args = parser.parse_args(argv)  # exits 2 on a usage error
    try:
        version = check_versions(args.root)
        notes = release_notes(args.root, version)
        Path(args.notes).write_text(notes + "\n", encoding="utf-8")
    except ReleaseError as e:
        print(f"release_info: {e}", file=sys.stderr)
        return 1
    except OSError as e:
        print(f"release_info: can't write {args.notes}: {e.strerror}", file=sys.stderr)
        return 2
    print(version)
    return 0


if __name__ == "__main__":
    sys.exit(main())
