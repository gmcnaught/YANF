"""Everything waiting on a person, in one place (habit 2).

If something isn't in the inbox, it doesn't need you yet. CLI only for now;
`yanf inbox --json` is the stable interface a future web view will read.
"""

import json

from . import gates, hostcli, lifecycle
from . import risk as risk_mod
from .util import age_days

# Lower sorts first.
PRIORITY = {
    "approve-prd": 0,
    "approve-plan": 1,
    "restack-conflict": 2,
    "open-failed": 2,
    "review-pr": 3,
    "blocked": 4,
    "verify-failing": 5,
    "stale": 6,
}


def _item(kind, art, why, action, since=None, **extra):
    since = since or art.meta.get("updated") or art.meta.get("created")
    d = {
        "kind": kind,
        "ref": art.ref,
        "title": art.meta.get("title"),
        "why": why,
        "action": action,
        "since": since,
        "age_days": age_days(since),
    }
    d.update(extra)
    return d


def _approval_why(cfg, task):
    """Why an `approve-plan` item is there: the reason (high risk, or above what maintenance takes
    without asking) and the moment (not built yet, or built and waiting to be opened)."""
    subject = risk_mod.approval_subject(cfg, task)
    note = risk_mod.unlogged_approval(cfg, task)
    if task.status == "in-verify":
        return f"now {subject}: needs your approval before the pull request is opened{note}"
    lead = "high-risk task" if subject == "high risk" else subject
    return f"{lead}: plan needs your approval before build{note}"


def items(repo):
    cfg = repo.config
    risk_mod.check_maintenance(cfg)  # up front: a bad value shows even with no task
    out = []
    for p in repo.all("prd"):
        if p.status == "in-review":
            out.append(_item("approve-prd", p, "PRD waiting for approval",
                             gates.approve_hint(cfg, p.ref) + f"   · send back: yanf advance {p.ref} draft --why \"...\""))
    for t in repo.all("task"):
        st = t.status
        # The one rule (risk.awaits_approval), asked only in the statuses where it holds a task.
        awaits = st in ("open", "in-verify", "blocked") and risk_mod.awaits_approval(cfg, t)
        if awaits and st != "blocked":
            out.append(_item("approve-plan", t, _approval_why(cfg, t), gates.approve_hint(cfg, t.ref)))
        elif st == "in-pr" and _restack_note_path(t).is_file():
            out.append(_restack_item(t))
        elif st == "in-pr":
            out.append(_item("review-pr", t, "pull request waiting for your review",
                             "review and merge on the code host; then yanf advance " + t.ref + " done",
                             branch=t.meta.get("branch")))
        elif st == "blocked" and awaits:
            # Approval is given in `open`, so that is where a blocked task goes first.
            out.append(_item("blocked", t, t.meta.get("blocked_reason") or "blocked",
                             f"resolve, then yanf advance {t.ref} open; its plan then needs your approval "
                             f"({risk_mod.approval_subject(cfg, t)}): {gates.approve_hint(cfg, t.ref)}"))
        elif st == "blocked":
            out.append(_item("blocked", t, t.meta.get("blocked_reason") or "blocked",
                             f"resolve, then yanf advance {t.ref} in-progress"))
        failure = lifecycle.open_failure(repo, t)
        if failure is not None:
            out.append(_open_failed_item(t, failure["note"]))
        if st in ("in-progress", "in-verify"):
            fails = _verify_failures(t)
            report = repo.verify_for(t.ref)
            if report is not None and report.meta.get("result") == "FAIL":
                fails += 1
            if fails >= 3:
                out.append(_item("verify-failing", t, f"failed verify {fails} times; may need re-planning",
                                 f"read {t.path.parent / 'updates' / t.ref}; consider splitting or re-scoping"))
        if st == "in-progress":
            age = age_days(t.meta.get("updated"))
            if age is not None and age >= cfg.stale_days:
                out.append(_item("stale", t, f"no update for {age} days",
                                 f"check the progress log in {t.path.parent / 'updates' / t.ref}"))
    out.sort(key=lambda i: (PRIORITY.get(i["kind"], 9), -(i["age_days"] or 0), i["ref"]))
    return out


def _restack_note_path(task):
    """Written by `yanf forge restack` when merging the new base into the task's branch conflicted."""
    return task.path.parent / "updates" / task.ref / "restack.json"


def _restack_item(task):
    try:
        note = json.loads(_restack_note_path(task).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        note = None
    if not isinstance(note, dict):
        note = {}
    text = lambda key: note.get(key) if isinstance(note.get(key), str) else None  # noqa: E731
    files = note.get("files")
    files = [f for f in files if isinstance(f, str)] if isinstance(files, list) else []
    parent, base, at = text("parent"), text("base"), text("at")
    branch = task.meta.get("branch")
    why = "restack hit a merge conflict"
    if files:
        why += " in " + ", ".join(files)
    if base:
        why += f" merging origin/{base}"
    if not note:
        why += " (restack.json is unreadable)"
    rerun = f"yanf forge restack {parent}" if parent else "yanf forge restack <the merged task>"
    action = f"resolve the merge on {branch or 'the task branch'} and commit it, then rerun {rerun}"
    return _item("restack-conflict", task, why, action, since=at, branch=branch, files=files, parent=parent,
                 base=base)


def _open_failed_item(task, note):
    """`note` is the task's open.json (`lifecycle.open_failure`), or None when it can't be read."""
    text = lambda key: note.get(key) if note and isinstance(note.get(key), str) else None  # noqa: E731
    code, message, at = text("code"), text("message"), text("at")
    branch = text("branch") or task.meta.get("branch")
    if note is None:
        why = "`yanf forge open` failed (open.json can't be read)"
        action = f"rerun `yanf forge open {task.ref}` and fix what it reports"
    else:
        why = f"`yanf forge open` failed ({code or 'no code recorded'})"
        if message:
            why += f": {hostcli.redact(message)}"
        action = f"fix what the message names, then rerun `yanf forge open {task.ref}`"
    return _item("open-failed", task, why, action, since=at, code=code, branch=branch)


def _verify_failures(task):
    d = task.path.parent / "updates" / task.ref
    n = 0
    for p in d.glob("verify-*.md"):
        try:
            if "result: FAIL" in p.read_text(encoding="utf-8"):
                n += 1
        except OSError:
            pass
    return n
