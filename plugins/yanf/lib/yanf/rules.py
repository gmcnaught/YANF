"""Project rules (`.claude/rules/**/*.md`) and `yanf tune`, the report that flags stale ones.
`yanf tune --task` lists the rules that match a task's files, for a reviewer's brief.

A rule is a Markdown file Claude Code loads by itself; an optional `paths:` frontmatter field
scopes it to matching files. This module only reads: the rule files, the verify reports under
`.yanf/epics/*/updates/T-*/`, the task files beside them, and git.

Git matches every pattern. A rule's patterns and a task's `scope` are written as git `:(glob)`
pathspecs and handed to `git ls-files`; the two lists of tracked files are then compared as
plain strings. Nothing here matches a pattern against a path, or one pattern against another.

Text from a rule file or a report is data: it is printed, never acted on.
"""

import itertools
import os
import re
import shlex
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from . import frontmatter, risk, worktree
from .errors import YanfFail
from .output import Result, table
from .util import REFUSED_CHARS, age_days, as_list, now_iso, parse_iso

RULES_DIR = ".claude/rules"
DAYS = 30  # --days: a rule changed more recently than this is never `quiet`
MIN_REPORTS = 5  # --min-reports: fewer verify reports in the rule's area than this is never `quiet`
PATHSPEC_BUDGET = 1000  # pathspecs per rule, as Claude Code caps brace expansion

_MARK = "@@yanf-commit@@"
_TASK_ID = re.compile(r"T-[0-9]+")
_REPORT_NAME = re.compile(r"verify(-[0-9]+)?\.md")
_LINE_SUFFIX = re.compile(r":[0-9]+(-[0-9]+)?$")
_WRAPPERS = "`'\"()[]{}<>"
_TRAILING = _WRAPPERS + ".,;:!?"


@dataclass
class Rule:
    file: str  # relative to the project root, with forward slashes
    paths: list | None  # the patterns as written; None when the rule has none
    problem: str | None = None  # why its frontmatter couldn't be read; `paths` is then None


@dataclass
class _Report:
    task: str
    scope: list
    created: datetime
    created_text: str
    findings: list
    key: tuple = ()


# -- rule files -----------------------------------------------------------------


def load(config):
    """([Rule], warnings): every `.md` file under `<root>/.claude/rules/`, sorted by path.

    Symlinks (a file, a directory, or the rules directory itself) are skipped with a warning.
    A rule whose frontmatter can't be read, or whose `paths` is neither a list of strings nor a
    string, has `paths` None and a `problem`.
    """
    root = Path(config.root)
    base = root / ".claude" / "rules"
    if (root / ".claude").is_symlink() or base.is_symlink():
        return [], [f"{RULES_DIR} is reached through a symlink: skipped"]
    if not base.is_dir():
        return [], []
    found, warnings = [], []
    for dirpath, dirnames, filenames in os.walk(base):
        here = Path(dirpath)
        for name in sorted(dirnames):
            if (here / name).is_symlink():
                warnings.append(f"{(here / name).relative_to(root).as_posix()} is a symlink: skipped")
                dirnames.remove(name)
        for name in sorted(filenames):
            if not name.endswith(".md"):
                continue
            path = here / name
            rel = path.relative_to(root).as_posix()
            if path.is_symlink():
                warnings.append(f"{rel} is a symlink: skipped")
            elif path.is_file():
                found.append(_read_rule(path, rel))
    found.sort(key=lambda r: r.file)
    return found, sorted(warnings)


def _read_rule(path, rel):
    try:
        meta, _ = frontmatter.parse(path.read_text(encoding="utf-8"), where=rel)
    except YanfFail as e:
        return Rule(rel, None, f"its frontmatter doesn't parse ({e.message})")
    except (OSError, UnicodeError) as e:
        return Rule(rel, None, f"it can't be read ({type(e).__name__})")
    value = meta.get("paths")
    if value is None:
        return Rule(rel, None)
    if isinstance(value, str):
        patterns = _split_patterns(value)
    elif isinstance(value, list) and all(isinstance(v, str) for v in value):
        patterns = [v.strip() for v in value if v.strip()]
    else:
        return Rule(rel, None, "its `paths` is neither a list of strings nor a string")
    return Rule(rel, patterns or None)


def _split_patterns(text):
    """A comma-separated `paths` string as patterns; a comma inside a brace group doesn't split."""
    parts, buf, depth = [], [], 0
    for ch in text:
        if ch == "{":
            depth += 1
        elif ch == "}" and depth:
            depth -= 1
        if ch == "," and depth == 0:
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    parts.append("".join(buf))
    return [p.strip() for p in parts if p.strip()]


# -- patterns to pathspecs ----------------------------------------------------------


def pathspecs(pattern, limit=PATHSPEC_BUDGET):
    """(git pathspecs, warnings) for one of a rule's `paths` patterns.

    A leading `/` anchors to the root and is removed; otherwise a pattern with no `/`, not
    counting a trailing `/**`, gets `**/` in front: `*.md` and `src/**` match at any depth, as
    Claude Code matches them (docs/rules-loading.md), and `src/*.py` only at the root.
    One level of brace groups is expanded, at most `limit`
    pathspecs. A nested brace group, or an empty pattern, gives a warning `unsupported-pattern`
    and no pathspec. Everything else is left for git to read.
    """
    expanded, warning = _expand(pattern)
    if warning:
        return [], [warning]
    specs = list(itertools.islice(expanded, limit + 1))
    if len(specs) > limit:
        return specs[:limit], [f"too-many-pathspecs: {pattern!r} expands to more than {limit} pathspecs; "
                               "those past the budget are dropped"]
    return specs, []


def _expand(pattern):
    """(an iterator of the pattern's pathspecs, None), or (None, a warning)."""
    text = pattern.strip()
    if text.startswith("/"):
        text = text[1:]
    else:
        head = text
        while head.endswith("/**"):  # `src/**` is read as `src`: that directory at any depth
            head = head[:-3]
        if head and "/" not in head:
            text = "**/" + text
    if not text:
        return None, f"unsupported-pattern: empty pattern {pattern!r}"
    parts = _brace_parts(text)
    if parts is None:
        return None, f"unsupported-pattern: nested brace group in {pattern!r}"
    return (":(glob)" + "".join(choice) for choice in itertools.product(*parts)), None


def _brace_parts(text):
    """`text` as a list of alternatives lists (plain text is a list of one); None for a nested group.

    `{a,b}` is a group. A `{` that is never closed, and a group with no comma, stay as written.
    A backslash keeps the next character from being read as a brace or a comma.
    """
    parts, plain, i = [], "", 0
    while i < len(text):
        ch = text[i]
        if ch == "\\" and i + 1 < len(text):
            plain += text[i:i + 2]
            i += 2
            continue
        if ch != "{":
            plain += ch
            i += 1
            continue
        alternatives, current, j = [], "", i + 1
        while j < len(text) and text[j] != "}":
            if text[j] == "{":
                return None
            if text[j] == "\\" and j + 1 < len(text):
                current += text[j:j + 2]
                j += 2
                continue
            if text[j] == ",":
                alternatives.append(current)
                current = ""
            else:
                current += text[j]
            j += 1
        alternatives.append(current)
        if j == len(text) or len(alternatives) < 2:  # not closed, or no comma: not a group
            plain += text[i:j + 1]
        else:
            parts += [[plain], alternatives]
            plain = ""
        i = j + 1
    return parts + [[plain]]


def rule_pathspecs(rule):
    """(pathspecs, warnings) for all of a rule's patterns, at most PATHSPEC_BUDGET in total.

    Any warning means the pathspecs don't cover everything the rule's `paths` say.
    """
    specs, warnings, over = [], [], False
    for pattern in rule.paths or []:
        expanded, warning = _expand(pattern)
        if warning:
            warnings.append(warning)
            continue
        room = PATHSPEC_BUDGET - len(specs)
        got = list(itertools.islice(expanded, room + 1))
        over = over or len(got) > room
        specs += got[:room]
    if over:
        warnings.append(f"too-many-pathspecs: its patterns expand to more than {PATHSPEC_BUDGET} pathspecs; "
                        "those past the budget are dropped")
    return specs, warnings


# -- git ------------------------------------------------------------------------------


def _git(cwd, *args):
    """stdout of one git command, through the engine's git helper; YanfFail `git` if it fails."""
    try:
        p = worktree._git(cwd, *args, check=False)
    except (*worktree._GIT_UNAVAILABLE, UnicodeError) as e:
        raise YanfFail(f"git {args[0]} didn't run ({type(e).__name__})", code="git") from None
    if p.returncode != 0:
        reason = ((p.stderr or "").strip().splitlines() or [f"exit {p.returncode}"])[0]
        raise YanfFail(f"git {args[0]} failed: {reason[:200]}", code="git")
    return p.stdout


def tracked(config, pathspecs, cwd=None):
    """The set of tracked files git lists for `pathspecs`: one `git ls-files` in `cwd` (default
    the root), paths relative to it. No pathspecs: the empty set, and no call."""
    pathspecs = list(pathspecs)
    if not pathspecs:
        return set()
    out = _git(cwd or config.root, "ls-files", "-z", "--", *pathspecs)
    return {f for f in out.split("\0") if f}


def changed_dates(config):
    """{rule file: ISO time, UTC} of the last commit that touched each file under .claude/rules/.

    One `git log`, newest first: the first date seen for a file is kept.
    """
    out = _git(config.root, "log", "-z", "--no-show-signature", f"--format={_MARK}%cI", "--name-only",
               "--", RULES_DIR)
    dates, current = {}, None
    for token in out.split("\0"):
        token = token.strip("\n")
        at = token.find(_MARK)
        if at >= 0:
            current = _utc(token[at + len(_MARK):])
        elif token and current:
            dates.setdefault(token, current)
    return dates


def _utc(text):
    try:
        when = datetime.fromisoformat(text.strip())
    except ValueError:
        return None
    if when.tzinfo is None:
        return None
    return when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# -- verify reports -------------------------------------------------------------------


def _reports(config):
    """([_Report], how many were skipped): verify.md and verify-<n>.md of every task.

    Skipped: a report that can't be parsed, has no usable `task` or `created`, or whose task
    file is missing or unreadable.
    """
    reports, skipped, scopes = [], 0, {}
    epics = Path(config.state_dir) / "epics"
    for path in sorted(epics.glob("*/updates/T-*/verify*.md")):
        if not _REPORT_NAME.fullmatch(path.name):
            continue
        epic = path.parent.parent.parent
        try:
            meta, body = frontmatter.parse(path.read_text(encoding="utf-8"))
        except (YanfFail, OSError, UnicodeError):
            skipped += 1
            continue
        task, created = meta.get("task"), parse_iso(meta.get("created"))
        if not isinstance(task, str) or not _TASK_ID.fullmatch(task) or created is None:
            skipped += 1
            continue
        key = (epic.name, task)
        if key not in scopes:
            scopes[key] = _task_scope(epic / f"{task}.md")
        if scopes[key] is None:
            skipped += 1
            continue
        reports.append(_Report(task, scopes[key], created, str(meta.get("created")), _finding_lines(body), key))
    return reports, skipped


def _task_scope(path):
    """The task's `scope` globs, or None when its file is missing or can't be parsed."""
    try:
        meta, _ = frontmatter.parse(path.read_text(encoding="utf-8"))
    except (YanfFail, OSError, UnicodeError):
        return None
    return [str(g) for g in as_list(meta.get("scope")) if str(g).strip()]


def _finding_lines(body):
    """The lines starting `- ` under `## Findings`, up to the next `## ` heading."""
    lines, inside = [], False
    for line in body.splitlines():
        if line.startswith("## "):
            inside = line.strip() == "## Findings"
        elif inside and line.startswith("- "):
            lines.append(line)
    return lines


def _names_one_of(line, files):
    """Whether a token of `line` is one of `files` (exact strings from `git ls-files`).

    A token loses surrounding backticks, quotes and brackets, trailing punctuation, and a
    trailing `:<line>` or `:<line>-<line>`; it must hold a `/` or a `.`.
    """
    for raw in line.split():
        token = raw.lstrip(_WRAPPERS).rstrip(_TRAILING)
        token = _LINE_SUFFIX.sub("", token).rstrip(_TRAILING)
        if ("/" in token or "." in token) and token in files:
            return True
    return False


# -- yanf tune ------------------------------------------------------------------------


def tune(config, days=DAYS, min_reports=MIN_REPORTS, candidates=False):
    """The `yanf tune` Result: one row per rule, with `paths-gone` and `quiet` flags. Writes nothing."""
    found, warnings = load(config)
    now = now_iso()
    git = worktree.is_git_project(config)
    dates = {}
    if found and not git:
        warnings.append("not a git project: no dates and no flags")
    elif found:
        try:
            dates = changed_dates(config)
        except YanfFail as e:
            warnings.append(f"rule dates can't be read ({e.message}): no flags")
    reports, skipped = _reports(config) if found and git else ([], 0)
    if skipped:
        warnings.append(f"skipped {skipped} verify report(s) that can't be read or whose task no longer exists")
    task_files = {}  # (epic, task) -> the tracked files its scope lists; None when git refused the scope

    def in_area(report, files):
        if not report.scope:
            return True
        if not files:
            return False
        if report.key not in task_files:
            try:
                task_files[report.key] = tracked(config, [":(glob)" + g for g in report.scope])
            except YanfFail as e:
                task_files[report.key] = None
                warnings.append(f"{report.task}: its scope can't be listed ({e.message}); counted in no area")
        return bool((task_files[report.key] or set()) & files)

    rows = []
    for rule in found:
        if rule.problem:
            warnings.append(f"{rule.file}: {rule.problem}; listed as a rule without paths")
        changed = dates.get(rule.file)
        row = {"file": rule.file, "paths": rule.paths, "changed_at": changed,
               "age_days": age_days(changed, now) if changed else None,
               "reports_in_area": None, "findings_in_area": None, "last_finding": None, "flags": [], "remove": None}
        rows.append(row)
        if not git or not rule.paths:
            continue
        specs, problems = rule_pathspecs(rule)
        try:
            files = tracked(config, specs)
        except YanfFail as e:
            files = None
            problems = problems + [e.message]
        warnings += [f"{rule.file}: {p}; not flagged" for p in problems]
        if files is None or changed is None:
            continue
        after = [r for r in reports if r.created > parse_iso(changed)]
        naming = [(r, sum(_names_one_of(line, files) for line in r.findings)) for r in after]
        row["reports_in_area"] = sum(1 for r in after if in_area(r, files))
        row["findings_in_area"] = sum(n for _, n in naming)
        row["last_finding"] = max(((r.created, r.created_text) for r, n in naming if n), default=(None, None))[1]
        if problems:
            continue  # the pathspecs don't cover the rule's paths: nothing to judge it by
        if not files:
            row["flags"].append("paths-gone")
        age = row["age_days"]
        if age is not None and age >= days and row["reports_in_area"] >= min_reports and row["findings_in_area"] == 0:
            row["flags"].append("quiet")
        if row["flags"]:
            row["remove"] = "git rm " + shlex.quote(rule.file)
    if candidates:
        rows = [r for r in rows if r["flags"]]
    empty = "No rules in .claude/rules/." if not found else "No flagged rules."
    return Result(data={"rows": rows, "warnings": warnings, "days": days, "min_reports": min_reports},
                  render=lambda r: _render(r, empty))


# -- yanf tune --task -----------------------------------------------------------------


def _task_dir(config, task):
    """Where a task's files are listed: its worktree when it exists, else the root."""
    wt = config.worktree_for(task.ref)
    return wt if wt.is_dir() else Path(config.root)


def _scope(task):
    return [str(g) for g in as_list(task.meta.get("scope")) if str(g).strip()]


def task_files(config, task):
    """The files a task touches, from git: the tracked files its `scope` globs list as pathspecs,
    plus the files its branch changed when its worktree exists. Both come from the worktree when
    it exists (so files the branch added count), else from the root. YanfFail `git` when git
    can't list either.
    """
    cwd = _task_dir(config, task)
    files = tracked(config, [":(glob)" + g for g in _scope(task)], cwd=cwd)
    if cwd != Path(config.root):
        changed = risk.changed_files(config, task, config.base_branch)
        if changed is None:
            raise YanfFail("git couldn't list the files its branch changed", code="git")
        files |= set(changed)
    return files


def task_rules(config, task):
    """The `yanf tune --task` Result: the rules with `paths` that match one of the task's files.

    Git matches: a rule applies when the tracked files its pathspecs list, in the directory the
    task's files were listed in, share a file with them. Every rule with `paths` is listed when
    that can't be decided (an empty scope, no file at all, not a git project, a git failure, a
    pattern git wasn't given in full): leaving a rule out is the costly mistake. Rules without
    `paths` are left out; Claude Code loads those in every session. Writes nothing.
    """
    found, warnings = load(config)
    candidates = [r for r in found if r.paths]
    files, why_all = None, None
    if not candidates:
        pass
    elif not worktree.is_git_project(config):
        why_all = "not a git project"
    elif _scope(task):
        try:
            files = task_files(config, task)
        except YanfFail as e:
            why_all = f"the task's files can't be listed ({e.message})"
    if why_all:
        warnings.append(f"{why_all}: every rule with paths is listed")
    cwd = _task_dir(config, task)
    listed = []
    for rule in candidates:
        if files:
            specs, problems = rule_pathspecs(rule)
            try:
                applies = bool(problems) or bool(tracked(config, specs, cwd=cwd) & files)
            except YanfFail as e:
                applies, problems = True, [e.message]
            warnings += [f"{rule.file}: {p}; listed without matching" for p in problems]
            if not applies:
                continue
        listed.append({"file": rule.file, "paths": rule.paths})
    return Result(data={"task": task.ref, "rules": listed, "warnings": warnings}, render=_render_task)


def _render_task(result):
    data = result.data
    out = []
    if data["rules"]:
        out.append(f"Project rules for {data['task']} (read each one before you start):")
        out += [f"- {_shown(r['file'])} (paths: {_shown(', '.join(r['paths']))})" for r in data["rules"]]
    return "\n".join(out + [f"  ! {_shown(w)}" for w in data["warnings"]])


def _shown(value):
    """A value for the text output: control characters replaced, so text from a file can't drive a terminal."""
    return REFUSED_CHARS.sub("?", str(value))


def _render(result, empty):
    data = result.data
    rows = sorted(data["rows"], key=lambda r: not r["flags"])  # flagged first; by file within each
    if rows:
        cells = [[_shown(r["file"]), _shown(", ".join(r["paths"])) if r["paths"] else "(every file)",
                  (r["changed_at"] or "uncommitted")[:10], r["age_days"], r["reports_in_area"],
                  r["findings_in_area"], (r["last_finding"] or "")[:10], ", ".join(r["flags"])] for r in rows]
        lines = table(cells, ["rule", "paths", "changed", "age (days)", "reports in area", "findings in area",
                              "last finding", "flags"]).split("\n")
        out = lines[:2]
        for row, line in zip(rows, lines[2:]):
            out.append(line)
            if row["remove"]:
                out.append(f"  remove: {_shown(row['remove'])}")
        out.append("")
        out.append(f"quiet: unchanged for {data['days']}+ days, {data['min_reports']}+ verify reports in its area "
                   "since, no finding naming one of its files. paths-gone: its paths match no tracked file.")
    else:
        out = [empty]
    return "\n".join(out + [f"  ! {_shown(w)}" for w in data["warnings"]])
