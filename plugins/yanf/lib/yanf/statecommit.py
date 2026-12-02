"""`yanf commit`: record lifecycle state in git.

Commits only `.yanf/` and `yanf.toml` in the control checkout, whatever else
is staged or changed, with a message summarizing the audit log entries since
the last commit. `[lifecycle] commit_state` says whether the conductor does
this on its own ("auto") or leaves it to the person ("ask", the default).
"""

import json
import subprocess

from .errors import YanfFail

PATHS = [".yanf", "yanf.toml"]
MODES = ("ask", "auto")
SUBJECT_MAX = 72


def mode(config):
    m = config.raw.get("lifecycle", {}).get("commit_state", "ask")
    return m if m in MODES else "ask"


def _git(root, *args, check=True):
    try:
        p = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, timeout=60)
    except OSError as e:
        raise YanfFail(f"git isn't available: {e}", code="no-git") from e
    if check and p.returncode != 0:
        raise YanfFail(f"git {args[0]} failed: {(p.stderr or p.stdout).strip()}", code="git")
    return p


def pending(config):
    """Changed lifecycle files, as `git status --porcelain` lines."""
    root = config.root
    if _git(root, "rev-parse", "--git-dir", check=False).returncode != 0:
        raise YanfFail("not a git repository", code="no-git")
    out = _git(root, "status", "--porcelain", "--untracked-files=all", "--", *PATHS).stdout
    return [ln for ln in out.splitlines() if ln.strip()]


def new_log_entries(config):
    """Audit log entries added since the last commit."""
    root = config.root
    tracked = _git(root, "ls-files", "--error-unmatch", ".yanf/log.jsonl", check=False).returncode == 0
    has_head = _git(root, "rev-parse", "--verify", "--quiet", "HEAD", check=False).returncode == 0
    if tracked and has_head:
        diff = _git(root, "diff", "HEAD", "--", ".yanf/log.jsonl").stdout
        lines = [ln[1:] for ln in diff.splitlines() if ln.startswith("+") and not ln.startswith("+++")]
    else:
        p = config.state_dir / "log.jsonl"
        lines = p.read_text(encoding="utf-8").splitlines() if p.is_file() else []
    out = []
    for ln in lines:
        try:
            out.append(json.loads(ln))
        except ValueError:
            continue
    return out


def describe(entry):
    ev, ref = entry.get("event"), entry.get("ref", "")
    if ev == "advance":
        return f"{ref} {entry.get('frm')} → {entry.get('to')}"
    if ev == "gate-approve":
        via = " in chat" if entry.get("via") == "chat" else ""
        return f"{ref} approved by {entry.get('by')}{via}"
    if ev == "new":
        return f"{ref} created"
    if ev == "review":
        return f"{ref} review {entry.get('result')}"
    if ev == "role-new":
        return f"role {entry.get('slot')} added"
    return f"{ev} {ref}".strip()


def message(config, files):
    events = [describe(e) for e in new_log_entries(config)]
    if events:
        subject = "yanf: " + "; ".join(events[:3])
        if len(events) > 3 or len(subject) > SUBJECT_MAX:
            subject = f"yanf: {events[0]}" + (f" (+{len(events) - 1} more)" if len(events) > 1 else "")
        if len(subject) > SUBJECT_MAX:
            subject = subject[: SUBJECT_MAX - 1] + "…"
        body = "\n".join(f"- {e}" for e in events)
    else:
        subject = "yanf: update lifecycle state"
        body = "\n".join(f"- {f[3:]}" for f in files)
    return subject, body


def commit(config, if_auto=False, dry_run=False, trailers=None):
    files = pending(config)
    m = mode(config)
    result = {"mode": m, "files": [f[3:] for f in files], "committed": False}
    if not files:
        result["reason"] = "nothing to commit"
        return result
    subject, body = message(config, files)
    result.update(subject=subject, body=body)
    if dry_run:
        result["reason"] = "dry run"
        return result
    if if_auto and m != "auto":
        result["reason"] = "commit_state is 'ask': the person decides (yanf commit)"
        return result
    root = config.root
    _git(root, "add", "-A", "--", *PATHS)
    extra = [a for t in (trailers or []) for a in ("--trailer", t)]
    _git(root, "commit", "-q", "-m", subject, "-m", body, *extra, "--", *PATHS)
    result["committed"] = True
    result["commit"] = _git(root, "rev-parse", "--short", "HEAD").stdout.strip()
    result["branch"] = _git(root, "branch", "--show-current").stdout.strip()
    return result
