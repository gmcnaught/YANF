"""Check artifacts against their contracts.

Structural rules apply to every artifact. Quality rules (habit 1: specify,
then verify) apply once an artifact is past draft: a PRD in review must have
real content in every required section, testable acceptance criteria and no
open questions.
"""

import re
from urllib.parse import urlsplit

from . import risk as risk_mod
from .schemas import PLACEHOLDER_MARKERS, SCHEMAS
from .util import NAME_RE, has_refused, parse_iso

_CHECKBOX = re.compile(r"^\s*[-*]\s*\[[ xX]\]\s+\S", re.M)
_BULLET = re.compile(r"^\s*([-*]|\d+\.)\s+\S", re.M)


def issue(ref, code, message, severity="error"):
    return {"ref": ref, "code": code, "message": message, "severity": severity}


def validate_artifact(art, repo):
    schema = SCHEMAS[art.type]
    m, ref = art.meta, art.ref
    out = []

    for f in schema["required"]:
        if m.get(f) in (None, ""):
            out.append(issue(ref, "missing-field", f"required field '{f}' is missing"))
    for f, allowed in schema.get("enums", {}).items():
        v = m.get(f)
        if v not in (None, "") and v not in allowed:
            out.append(issue(ref, "bad-value", f"'{f}' is {v!r}; expected one of {', '.join(allowed)}"))
    for f in schema.get("lists", []):
        v = m.get(f)
        if v is not None and not isinstance(v, list):
            out.append(issue(ref, "bad-value", f"'{f}' must be a list"))
    for f, kind in schema.get("fields", {}).items():
        v = m.get(f)
        if v is None or v == "" or v == []:
            continue  # optional: unset or empty passes
        check = _FIELD_TYPES.get(kind)
        if check is None:
            out.append(issue(ref, "unknown-type", f"'{f}' has type {kind!r}, which validate has no check for"))
        elif not check(v):
            out.append(issue(ref, "bad-value", f"'{f}' is {v!r}; expected {_FIELD_DESC[kind]}"))
    out += _refused(art)
    for f in ("created", "updated", "approved_at"):
        if m.get(f) and parse_iso(m[f]) is None:
            out.append(issue(ref, "bad-date", f"'{f}' must be ISO 8601 UTC like 2026-01-31T12:00:00Z"))

    # Identity must match the file.
    if art.type in ("intake", "task", "proposal") and m.get("id") and m["id"] != art.ref:
        out.append(issue(ref, "id-mismatch", f"id {m['id']!r} doesn't match file name {art.ref}"))
    if art.type in ("prd", "epic"):
        name = art.ref.split("/", 1)[1]
        if m.get("name") and m["name"] != name:
            out.append(issue(ref, "id-mismatch", f"name {m['name']!r} doesn't match file name {name!r}"))
        if not NAME_RE.fullmatch(name):
            out.append(issue(ref, "bad-name", "name must be kebab-case"))

    # Sections present.
    secs = art.sections()
    for s in schema["sections"]:
        if s not in secs:
            out.append(issue(ref, "missing-section", f"section '## {s}' is missing"))

    out += _references(art, repo)
    out += _quality(art, secs)
    if art.type == "task":
        out += _risk(art, repo)
    if art.type == "proposal":
        out += _proposal(art, secs, repo)
    return out


_PROPOSAL_ID = re.compile(r"P-\d{3,}")


def _proposal(art, secs, repo):
    """The proposal rules a schema table can't say (prd/pm-proposals R1).

    The placeholder-word check isn't among them: a rationale may quote the words it reports.
    A target that doesn't exist is a warning, never an error: a proposal read back from the
    tracker keeps a target this checkout doesn't have, and one such file must not fail every
    task's checks.
    """
    m, ref, out = art.meta, art.ref, []
    if not _PROPOSAL_ID.fullmatch(ref):
        out.append(issue(ref, "bad-id", f"file name {ref!r} must be P- and three or more digits, like P-001"))
    targets = m.get("targets")
    if targets == []:
        out.append(issue(ref, "no-targets", "'targets' is empty; name at least one artifact"))
    if "Rationale" in secs and not secs["Rationale"]:
        out.append(issue(ref, "empty-section", "'## Rationale' has no content"))
    if m.get("decided_at") and parse_iso(m["decided_at"]) is None:
        out.append(issue(ref, "bad-date", "'decided_at' must be ISO 8601 UTC like 2026-01-31T12:00:00Z"))
    if art.status in ("accepted", "rejected") and not m.get("decided_by"):
        out.append(issue(ref, "undecided", f"status is {art.status} but decided_by is empty; a person decides a proposal"))
    for t in targets if isinstance(targets, list) else []:
        if repo.find(str(t)) is None:
            out.append(issue(ref, "dangling-ref", f"'targets' refers to {t!r}, which doesn't exist", "warning"))
    return out


_LINE_END = re.compile(r"(\r\n|\r|\n)")
_FIELD_LINE = re.compile(r"^([A-Za-z_][A-Za-z0-9_-]*):")


def _refused(art):
    """`bad-value` for each frontmatter value on disk that holds a refused character.

    A file made by hand can hold what the commands and the writer refuse. Loading it doesn't
    fail; this reports it. Values are never shown.
    """
    out = []
    for key, val in art.meta.items():
        if any(has_refused(v) for v in (val if isinstance(val, list) else [val])):
            out.append(issue(art.ref, "bad-value",
                             f"'{key}' holds a control character; write the value on one line, without it"))
    where = _carriage_return(art.path)
    if where:
        out.append(issue(art.ref, "bad-value",
                         f"{where} ends with a carriage return, which reads as a line break; remove it "
                         "(or use the same line end for every line of the file)"))
    return out


def _carriage_return(path):
    """Where the file's frontmatter has a carriage return, or None.

    Files are read with newline translation, which turns a carriage return into a line break:
    the loaded values never show one. So this reads the bytes. A file whose every line ends
    with a carriage return and a line feed isn't reported.
    """
    try:
        raw = path.read_bytes()
    except OSError:
        return None  # not on disk (yet): nothing to look at
    if b"\r" not in raw:
        return None
    parts = _LINE_END.split(raw.decode("utf-8", errors="replace"))
    lines, ends = parts[0::2], parts[1::2]
    if all(e == "\r\n" for e in ends) or lines[0] != "---":
        return None
    for n, (line, end) in enumerate(zip(lines, ends)):
        if n > 0 and line.startswith("---"):
            break  # the frontmatter's closing line: the body follows
        if "\r" in end:
            m = _FIELD_LINE.match(line)
            return f"'{m.group(1)}'" if m else f"frontmatter line {n + 1}"
    return None


def _is_url(v):
    """An http(s) URL with a real host, and no whitespace or control characters."""
    if not isinstance(v, str) or any(c.isspace() or not c.isprintable() for c in v):
        return False
    try:
        parts = urlsplit(v)
        return parts.scheme in ("http", "https") and bool(parts.hostname)
    except ValueError:
        return False


_SHA = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")


def _is_sha(v):
    """A full git object name: 40 (SHA-1) or 64 (SHA-256) lowercase hex digits."""
    return isinstance(v, str) and _SHA.fullmatch(v) is not None


_INTAKE_ID = re.compile(r"I-[0-9]{3,}")


def _is_intake_id(v):
    """An intake item's id as the commands write it: I- and three or more digits."""
    return isinstance(v, str) and _INTAKE_ID.fullmatch(v) is not None


# Checks and descriptions for the types a schema's "fields" map may use.
_FIELD_TYPES = {"url": _is_url, "sha": _is_sha, "intake": _is_intake_id}
_FIELD_DESC = {"url": "an http:// or https:// URL", "sha": "a full commit sha (40 or 64 lowercase hex digits)",
               "intake": "an intake item's id, like I-001"}


def _references(art, repo):
    m, ref, out = art.meta, art.ref, []
    if art.type == "epic" and m.get("prd") and repo.find(f"prd/{m['prd']}") is None:
        out.append(issue(ref, "dangling-ref", f"PRD {m['prd']!r} doesn't exist"))
    if art.type == "task":
        if m.get("epic") and repo.find(f"epic/{m['epic']}") is None:
            out.append(issue(ref, "dangling-ref", f"epic {m['epic']!r} doesn't exist"))
        if m.get("epic") and art.path.parent.name != m["epic"]:
            out.append(issue(ref, "wrong-place", f"task lives under epic {art.path.parent.name!r} but says {m['epic']!r}"))
        for f in ("depends_on", "conflicts_with"):
            for dep in m.get(f) or []:
                if dep == ref:
                    out.append(issue(ref, "self-ref", f"'{f}' lists the task itself"))
                elif repo.find(str(dep)) is None:
                    out.append(issue(ref, "dangling-ref", f"'{f}' refers to {dep!r}, which doesn't exist"))
    if art.type == "verify" and m.get("task") and repo.find(m["task"]) is None:
        out.append(issue(ref, "dangling-ref", f"task {m['task']!r} doesn't exist"))
    if art.type == "task":
        out += _intake(art, repo)
    return out


def _intake(art, repo):
    """A maintenance task's link to the intake item it fixes (T-115). Only with a `[maintenance]` table.

    Errors: a task in the maintenance epic without `intake` (`needs-intake`); an `intake` naming
    an item that doesn't exist (`dangling-ref`); two tasks that aren't `discarded` naming the
    same item (`intake-shared`). A value that isn't an intake id is the schema's `bad-value`
    and gets nothing more here.

    A `done` or `discarded` task gets neither `needs-intake` nor `dangling-ref`: nothing more is
    built from it, and `lifecycle.advance` validates a task at the status it is moving to, so
    a task made without the field (before `--intake`, or by hand) can still be discarded.
    """
    maintenance = repo.config.maintenance
    if maintenance is None:
        return []
    m, ref = art.meta, art.ref
    item = m.get("intake")
    closed = art.status in ("done", "discarded")
    if item in (None, "", []):
        if m.get("epic") == maintenance["epic"] and not closed:
            return [issue(ref, "needs-intake", f"a task in the maintenance epic ({maintenance['epic']}) names the "
                                               "intake item it fixes in 'intake'; create it with "
                                               "`yanf new task … --intake I-NNN`")]
        return []
    if not _is_intake_id(item):
        return []
    out = []
    found = repo.find(item)
    if (found is None or found.type != "intake") and not closed:
        out.append(issue(ref, "dangling-ref", f"'intake' refers to {item!r}, which doesn't exist"))
    if art.status != "discarded":
        others = [t.ref for t in repo.all("task")
                  if t.ref != ref and t.status != "discarded" and t.meta.get("intake") == item]
        if others:
            out.append(issue(ref, "intake-shared", f"'intake' names {item}, which {', '.join(others)} also "
                                                   "names; one task fixes an intake item"))
    return out


def _quality(art, secs):
    schema, status, ref, out = SCHEMAS[art.type], art.status, art.ref, []
    past_draft = {
        "prd": status in ("in-review", "approved", "done"),
        "task": status not in (None, "open", "discarded"),
    }.get(art.type, False)
    if not past_draft:
        return out
    for s in schema["review_sections"]:
        text = secs.get(s, "")
        if not text:
            out.append(issue(ref, "empty-section", f"'## {s}' has no content"))
            continue
        for marker in PLACEHOLDER_MARKERS:
            if re.search(rf"\b{re.escape(marker)}\b", text, re.I):
                out.append(issue(ref, "placeholder", f"'## {s}' still contains {marker!r}"))
                break
    ac = secs.get("Acceptance Criteria", "")
    if "Acceptance Criteria" in schema["review_sections"] and ac and not (_CHECKBOX.search(ac) or _BULLET.search(ac)):
        out.append(issue(ref, "untestable", "acceptance criteria must be a list of testable statements (- [ ] ...)"))
    if art.type == "prd":
        oq = secs.get("Open Questions", "")
        if oq and oq.strip().rstrip(".").lower() not in ("none", "n/a", "-"):
            out.append(issue(ref, "open-questions", "resolve the open questions (or write 'None') before review"))
        if status in ("approved", "done") and not art.meta.get("approved_by"):
            out.append(issue(ref, "unapproved", "status is approved but approved_by is empty; use `yanf gate approve`"))
    return out


def _risk(art, repo):
    m, ref, out = art.meta, art.ref, []
    computed = risk_mod.tier(repo.config.risk_matrix, m.get("impact"), m.get("likelihood"))
    if computed and m.get("risk") and m["risk"] != computed:
        out.append(issue(ref, "risk-mismatch", f"risk is {m['risk']!r} but impact × likelihood gives {computed!r}"))
    if bool(m.get("impact")) != bool(m.get("likelihood")):
        out.append(issue(ref, "risk-partial", "rate both impact and likelihood, or neither", "warning"))
    # The base's builder slots and every profile's: the same answer whichever profile is selected.
    builders = repo.config.any_builder_slots
    if m.get("role") and m["role"] not in builders:
        out.append(issue(ref, "bad-role", f"role {m['role']!r} isn't a builder; add it to [stage.build].roles "
                                          f"(builders: {', '.join(builders) or 'none'})"))
    fl, rules = risk_mod.floor(repo.config, list(m.get("scope") or []), exact=False)
    if fl and risk_mod.rank(m.get("impact")) < risk_mod.rank(fl):
        names = "; ".join(r["why"] or ", ".join(r["paths"]) for r in rules)
        out.append(issue(ref, "below-risk-floor",
                         f"impact is {m.get('impact') or 'unrated'} but its scope sets a floor of {fl} ({names})"))
    return out


def find_cycles(tasks):
    """Return a list of dependency cycles (each a list of task ids)."""
    graph = {t.ref: [d for d in (t.meta.get("depends_on") or [])] for t in tasks}
    cycles, state, stack = [], {}, []

    def visit(n):
        state[n] = 1
        stack.append(n)
        for d in graph.get(n, []):
            if d not in graph:
                continue
            if state.get(d) == 1:
                cycles.append(stack[stack.index(d):] + [d])
            elif d not in state:
                visit(d)
        stack.pop()
        state[n] = 2

    for n in graph:
        if n not in state:
            visit(n)
    return cycles


def validate_repo(repo, refs=None):
    arts = repo.all() if not refs else [repo.get(r) for r in refs]
    issues = []
    for a in arts:
        issues += validate_artifact(a, repo)
    if not refs:
        for cyc in find_cycles(repo.all("task")):
            issues.append(issue(cyc[0], "dependency-cycle", "dependency cycle: " + " → ".join(cyc)))
    return arts, issues
