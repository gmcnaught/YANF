"""Artifacts on disk: load, find, create and save.

State is computed from these files; there is no separate database.

    .yanf/intake/I-001.md                       ref I-001
    .yanf/prds/<name>.md                        ref prd/<name>
    .yanf/epics/<name>/epic.md                  ref epic/<name>
    .yanf/epics/<name>/T-001.md                 ref T-001 (ids are unique per project)
    .yanf/epics/<name>/updates/T-001/verify.md  ref verify/T-001 (latest report)
    .yanf/proposals/P-001.md                    ref P-001 (the file's stem)
"""

import re
from pathlib import Path

from . import frontmatter
from .errors import YanfError, YanfFail
from .schemas import SCHEMAS

_COMMENT = re.compile(r"<!--.*?-->", re.S)
_EMPTY_ITEM = re.compile(r"^\s*[-*]\s*(\[\s?\])?\s*$")
_ID = re.compile(r"^([A-Z])-(\d+)$")


class Artifact:
    def __init__(self, type_, ref, path, meta, body):
        self.type = type_
        self.ref = ref
        self.path = Path(path)
        self.meta = meta
        self.body = body

    @property
    def status(self):
        return self.meta.get("status")

    def get(self, key, default=None):
        v = self.meta.get(key)
        return default if v is None else v

    def save(self):
        """Write the file, if the text reads back as the same keys and values.

        The text is built and checked before anything is made on disk. A refused character
        (frontmatter.dump) or a value that would read back differently is `bad-value`, exit 2,
        and the file is left as it was.
        """
        text = frontmatter.dump(self.meta, self.body)
        try:
            back = frontmatter.parse(text)[0]
        except YanfFail:
            back = None
        if back is None or not _same(back, self.meta):
            raise YanfError(f"{self.ref}: its frontmatter wouldn't read back as written, so nothing was saved"
                            + _differing(back, self.meta), code="bad-value", ref=self.ref)
        try:
            data = text.encode("utf-8")
        except UnicodeEncodeError:
            # Encoded before anything is made on disk: opening the file to write would empty it.
            raise YanfError(f"{self.ref}: its text isn't valid UTF-8, so nothing was saved",
                            code="bad-value", ref=self.ref) from None
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_bytes(data)

    def sections(self):
        """Map of '## Heading' -> content with comments and empty bullets removed."""
        out, current, buf = {}, None, []
        for line in self.body.split("\n"):
            if line.startswith("## "):
                if current is not None:
                    out[current] = _clean("\n".join(buf))
                current, buf = line[3:].strip(), []
            elif current is not None:
                buf.append(line)
        if current is not None:
            out[current] = _clean("\n".join(buf))
        return out

    def summary(self):
        d = {"ref": self.ref, "type": self.type, "path": str(self.path)}
        for k in ("title", "status", "epic", "prd", "kind", "result", "risk"):
            if self.meta.get(k) is not None:
                d[k] = self.meta[k]
        return d


def _same(a, b):
    """Equal, with equal types: True isn't 1, and 1.0 isn't 1."""
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    return a == b


def _differing(back, meta):
    """' (field: a, b)' for the fields that differ; names only, never values."""
    if back is None:
        return ""
    names = sorted(str(k) for k in set(back) | set(meta)
                   if k not in back or k not in meta or not _same(back[k], meta[k]))
    names = [frontmatter.shown(n) for n in names[:5]]
    return f" (field: {', '.join(names)})" if names else ""


def _clean(text):
    text = _COMMENT.sub("", text)
    lines = [ln for ln in text.split("\n") if ln.strip() and not _EMPTY_ITEM.match(ln)]
    return "\n".join(lines).strip()


class Repo:
    """All artifacts in a project, loaded from .yanf/."""

    def __init__(self, config):
        self.config = config
        self.root = config.root
        self.state = config.state_dir
        self._cache = None

    # ---- loading -------------------------------------------------------

    def _load(self, type_, ref, path):
        text = Path(path).read_text(encoding="utf-8")
        rel = str(Path(path).relative_to(self.root))
        meta, body = frontmatter.parse(text, where=rel)
        return Artifact(type_, ref, path, meta, body)

    def scan(self):
        if self._cache is not None:
            return self._cache
        arts = []
        s = self.state
        for p in sorted((s / "intake").glob("I-*.md")):
            arts.append(self._load("intake", p.stem, p))
        for p in sorted((s / "prds").glob("*.md")):
            arts.append(self._load("prd", f"prd/{p.stem}", p))
        for d in sorted((s / "epics").glob("*/")):
            if (d / "epic.md").is_file():
                arts.append(self._load("epic", f"epic/{d.name}", d / "epic.md"))
            for p in sorted(d.glob("T-*.md")):
                arts.append(self._load("task", p.stem, p))
            for p in sorted(d.glob("updates/T-*/verify.md")):
                arts.append(self._load("verify", f"verify/{p.parent.name}", p))
        for p in sorted((s / "proposals").glob("P-*.md")):  # no directory: no proposals
            arts.append(self._load("proposal", p.stem, p))
        self._cache = arts
        return arts

    def invalidate(self):
        self._cache = None

    def all(self, type_=None):
        arts = self.scan()
        return [a for a in arts if type_ is None or a.type == type_]

    def find(self, ref):
        for a in self.scan():
            if a.ref == ref:
                return a
        return None

    def get(self, ref):
        a = self.find(normalize_ref(ref))
        if a is None:
            raise YanfError(f"no artifact {ref!r}", code="not-found", ref=ref)
        return a

    def tasks_for(self, epic_name):
        return [t for t in self.all("task") if t.meta.get("epic") == epic_name]

    def verify_for(self, task_id):
        return self.find(f"verify/{task_id}")

    def epic_for_prd(self, prd_name):
        for e in self.all("epic"):
            if e.meta.get("prd") == prd_name:
                return e
        return None

    # ---- creating ------------------------------------------------------

    def next_id(self, type_):
        prefix = SCHEMAS[type_]["prefix"]
        nums = [0]
        for a in self.all(type_):
            m = _ID.fullmatch(a.ref)
            if m and m.group(1) == prefix:
                nums.append(int(m.group(2)))
        return f"{prefix}-{max(nums) + 1:03d}"

    def path_for(self, type_, *, name=None, id_=None, epic=None):
        s = self.state
        if type_ == "intake":
            return s / "intake" / f"{id_}.md"
        if type_ == "prd":
            return s / "prds" / f"{name}.md"
        if type_ == "epic":
            return s / "epics" / name / "epic.md"
        if type_ == "task":
            return s / "epics" / epic / f"{id_}.md"
        if type_ == "verify":
            return s / "epics" / epic / "updates" / id_ / "verify.md"
        if type_ == "proposal":
            return s / "proposals" / f"{id_}.md"
        raise YanfError(f"unknown artifact type {type_!r}", code="bad-type")

    def create(self, type_, ref, path, meta, body):
        if Path(path).exists():
            raise YanfError(f"{ref} already exists at {path}", code="exists", ref=ref)
        art = Artifact(type_, ref, path, meta, body)
        art.save()
        self.invalidate()
        return art


def normalize_ref(ref):
    """Accept a few spellings: prd:x, prds/x, t-1 → T-001."""
    ref = ref.strip()
    m = re.fullmatch(r"([a-zA-Z])-(\d+)", ref)
    if m:
        return f"{m.group(1).upper()}-{int(m.group(2)):03d}"
    for kind in ("prd", "epic", "verify"):
        for sep in (":", "s/"):
            if ref.startswith(kind + sep):
                return f"{kind}/{ref[len(kind) + len(sep):]}"
    return ref
