"""Markdown-only tracker: the .yanf/ files are the record, so most operations
are no-ops, comments are appended to a per-artifact log and a day's digest is a
file under `.yanf/reports/`."""

from ..errors import YanfFail
from ..util import actor, now_iso
from . import common


class MarkdownTracker:
    name = "markdown"

    def __init__(self, repo):
        self.repo = repo

    def preflight(self):
        ok = self.repo.state.is_dir()
        return {"tracker": self.name, "ok": ok, "detail": "local files are the record" if ok else ".yanf/ missing"}

    def sync(self, repo):
        return common.empty_sync(self.name)  # local files are the record

    def record(self, art, key, replace=False):
        raise YanfFail(
            "the markdown tracker keeps no keys: set tracker = \"github\" or \"jira\" in yanf.toml to record one",
            code="no-tracker", ref=art.ref,
        )

    def create_epic(self, epic):
        return None

    def create_task(self, task, parent_ref):
        return None

    def comment(self, art, body_md, key=None):
        """Append to the artifact's `updates/<ref>/log.md`. `key` is accepted and ignored:
        the log keeps every entry."""
        if art.type == "task":
            d = art.path.parent / "updates" / art.ref
        else:
            d = art.path.parent / "updates" / art.ref.replace("/", "-")
        d.mkdir(parents=True, exist_ok=True)
        with open(d / "log.md", "a", encoding="utf-8") as f:
            f.write(f"\n### {now_iso()} — {actor()}\n\n{body_md.strip()}\n")
        return {"ref": art.ref, "tracker": self.name, "tracker_ref": None, "action": "appended"}

    def post_digest(self, date, body_md):
        """Write `.yanf/reports/<date>.md`, replacing that date's file. No git commit."""
        path = self.repo.state / "reports" / f"{date}.md"
        action = "updated" if path.exists() else "created"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body_md.strip() + "\n", encoding="utf-8")
        return {"tracker": self.name, "date": date, "action": action,
                "path": path.relative_to(self.repo.root).as_posix()}

    def transition(self, art, status):
        return None  # status in frontmatter is the record

    def get(self, art):
        return {"ref": art.ref, "status": art.status, "meta": art.meta}

    def is_approved(self, art):
        return {
            "approved": art.status in ("approved", "done") and bool(art.meta.get("approved_by")),
            "by": art.meta.get("approved_by"),
            "at": art.meta.get("approved_at"),
        }


ADAPTER = MarkdownTracker
