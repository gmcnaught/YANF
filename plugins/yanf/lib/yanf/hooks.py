"""Hook handlers: the rules that must always hold, whatever a prompt says.

Claude Code runs these through the plugin's hooks/hooks.json as
`yanf hook <event>`, passing the hook input as JSON on stdin. Each handler
returns the JSON Claude Code expects, or None to allow.

  pre-tool-use   Bash:  agents can't approve, skip checks, merge, push to the
                        base branch or force-push.
                 Edits: agents can't set approval fields or edit the audit log;
                        task worktrees can't edit their stale .yanf/ copy;
                        edits outside a task's scope and to yanf.toml ask
                        first; planning roles
                        only write lifecycle artifacts; implementers only
                        change code inside task worktrees.
  subagent-stop  The implementer can't stop while a task it was working on is
                 still in-progress (done means checked, or blocked with a reason).

Hooks only see Claude's tool calls; a person's own terminal is never affected.
If a handler hits an internal error it allows the call and records the error in
.yanf/cache/hook-errors.log, so a bug can't lock everyone out.
"""

import json
import re
import shlex
import traceback
from pathlib import Path

from .artifacts import Repo
from .config import Config, find_root
from .errors import YanfError
from .util import now_iso

PLANNING_SLOTS = {"product-manager", "architect", "reviewer", "qa"}
APPROVAL_LINE = re.compile(r"^[ \t]*(approved_by|approved_at|plan_approved_by|plan_approved_at|status)[ \t]*:(.*)$",
                           re.M)
TASK_ID = re.compile(r"\bT-\d{3,}\b")

BASH_RULES = [
    (re.compile(r"\byanf\b[^;&|\n]*\bgate\s+approve\b"),
     "Approvals are for people. Ask the user to run `yanf gate approve {ref}` in their own terminal."),
    (re.compile(r"\byanf\b[^;&|\n]*--allow-unchecked\b"),
     "Skipping checks is a person's decision. Get `yanf check` passing, or ask the user."),
    (re.compile(r"\bgh\s+(pr|stack)\s+merge\b|\bglab\s+mr\s+merge\b"),
     "Merging is for people. Leave the pull request for the user to review and merge."),
]
SHELL_WRITE = re.compile(r"\bsed\s+(-\w*\s+)*-\w*i|\bperl\s+-\w*i|\btee\b|>|\bwrite_text\b|\bopen\(")


def deny(reason):
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                   "permissionDecisionReason": reason}}


def ask(reason):
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask",
                                   "permissionDecisionReason": reason}}


def handle(event, payload):
    """Entry point. Returns (output_dict_or_None, exit_code)."""
    try:
        cwd = payload.get("cwd") or "."
        try:
            config = Config.load(find_root_from(cwd))
        except YanfError:
            return None, 0  # not a YANF project: nothing to enforce
        if event == "pre-tool-use":
            return pre_tool_use(config, payload), 0
        if event == "subagent-stop":
            return subagent_stop(config, payload), 0
        return None, 0
    except Exception:  # noqa: BLE001 - fail open, but leave a trace
        _record_error(payload, traceback.format_exc())
        return None, 0


def find_root_from(cwd):
    # Walk up from the hook's cwd; redirect from task worktrees to the control checkout.
    import os

    saved = os.getcwd()
    try:
        os.chdir(cwd)
        return find_root()
    finally:
        os.chdir(saved)


def _record_error(payload, tb):
    try:
        root = find_root_from(payload.get("cwd") or ".")
        d = Path(root) / ".yanf" / "cache"
        d.mkdir(parents=True, exist_ok=True)
        with open(d / "hook-errors.log", "a", encoding="utf-8") as f:
            f.write(f"--- {now_iso()} {payload.get('hook_event_name')} {payload.get('tool_name')}\n{tb}\n")
    except Exception:  # noqa: BLE001
        pass


# ---------------------------------------------------------------------------
# PreToolUse


def pre_tool_use(config, payload):
    tool = payload.get("tool_name", "")
    tin = payload.get("tool_input") or {}
    if tool == "Bash":
        return _bash(config, tin.get("command", ""))
    if tool in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        path = tin.get("file_path") or tin.get("notebook_path")
        if not path:
            return None
        p = Path(path)
        if not p.is_absolute():
            p = Path(payload.get("cwd") or config.root) / p
        return _edit(config, p.resolve(), _new_text(tool, tin), payload.get("agent_type"))
    return None


def _bash(config, command):
    for rx, reason in BASH_RULES:
        m = rx.search(command)
        if m:
            ref = re.search(r"gate\s+approve\s+(\S+)", command)
            return deny(reason.format(ref=ref.group(1) if ref else "<ref>"))
    if SHELL_WRITE.search(command) and ".yanf" in command and re.search(
            r"approved_by|plan_approved_by|approved_at|status:\s*approved", command):
        return deny("Approval fields are set only by `yanf gate approve`, run by a person.")
    reason = _git_push_violation(config, command)
    if reason:
        return deny(reason)
    return None


def _segments(command):
    for seg in re.split(r"&&|\|\||;|\||\n", command):
        try:
            toks = shlex.split(seg)
        except ValueError:
            toks = seg.split()
        if toks:
            yield toks


def _git_push_violation(config, command):
    protected = {"main", "master", config.base_branch}
    for toks in _segments(command):
        # Skip leading env assignments and `git -C dir` style options.
        i = 0
        while i < len(toks) and re.match(r"^\w+=", toks[i]):
            i += 1
        if i >= len(toks) or Path(toks[i]).name != "git":
            continue
        rest = toks[i + 1:]
        while rest and rest[0].startswith("-") and rest[0] != "--":
            rest = rest[2:] if rest[0] in ("-C", "-c") else rest[1:]
        if not rest or rest[0] != "push":
            continue
        args = rest[1:]
        if any(a in ("-f", "--force", "--force-with-lease", "--force-if-includes", "--mirror", "--all")
               or a.startswith("--force") for a in args):
            return "Force pushes and pushing every branch are for people. Push only the task branch."
        positional = [a for a in args if not a.startswith("-")]
        for ref in positional[1:]:
            if ref.startswith("+"):
                return "Force pushes are for people. Push only the task branch."
            dest = ref.split(":", 1)[-1].removeprefix("refs/heads/")
            if dest in protected:
                return f"Pushing to {dest} is for people. Push the task branch and open a pull request."
    return None


def _new_text(tool, tin):
    if tool == "Write":
        return tin.get("content", "")
    if tool == "Edit":
        return tin.get("new_string", "")
    if tool == "MultiEdit":
        return "\n".join(e.get("new_string", "") for e in tin.get("edits", []))
    if tool == "NotebookEdit":
        return tin.get("new_source", "")
    return ""


def _edit(config, path, text, agent_type):
    root = config.root.resolve()
    state = (root / ".yanf").resolve()
    wt_root = config.worktrees_dir.resolve()

    # yanf.toml defines the lifecycle and its checks, in the control checkout
    # or in a task branch that would change them on merge.
    if path.name == "yanf.toml" and (path.parent == root or path.parent.parent == wt_root):
        return ask("yanf.toml defines the lifecycle, its gates and its checks. Approve only if you "
                   "want this change; a task can't verify a check it adds (checks come from the "
                   "control checkout).")

    # Inside a task worktree.
    if _under(path, wt_root):
        rel_parts = path.relative_to(wt_root).parts
        task_id = rel_parts[0]
        rel = Path(*rel_parts[1:]) if len(rel_parts) > 1 else Path(".")
        if rel.parts and rel.parts[0] == ".yanf":
            return deny("This worktree's .yanf/ is a stale copy. Lifecycle state lives in the control "
                        "checkout; change it with yanf commands (they find it automatically).")
        slots = _slots_for(config, agent_type)
        if slots & PLANNING_SLOTS:
            return deny(f"The {'/'.join(sorted(slots))} role doesn't change code; it writes lifecycle artifacts only.")
        scope = _task_scope(config, task_id)
        if scope and not any(glob_match(g, rel.as_posix()) for g in scope):
            return ask(f"{rel.as_posix()} is outside {task_id}'s scope ({', '.join(scope)}). "
                       "Approve only if the task really needs it; otherwise note it in the progress log.")
        return None

    # The control checkout's lifecycle state.
    if _under(path, state):
        if path.name == "log.jsonl":
            return deny("The audit log is append-only and written by yanf.")
        if text and approvals(text) - approvals(_read(path)):
            return deny("Approval fields and 'status: approved' are set only by `yanf gate approve`, run by a person.")
        return None

    # Anywhere else in the project.
    slots = _slots_for(config, agent_type)
    if slots & PLANNING_SLOTS and _under(path, root):
        return deny(f"The {'/'.join(sorted(slots))} role writes lifecycle artifacts under .yanf/ only, not code or docs.")
    if "implementer" in slots and _under(path, root):
        return deny("Implementers change code only in their task's worktree (.yanf/worktrees/<T-NNN>, from "
                    "`yanf start`), so the control checkout stays clean.")
    return None


def approvals(text):
    """Approval values a text sets: {(field, value)}, ignoring empty/null ones."""
    out = set()
    for m in APPROVAL_LINE.finditer(text or ""):
        key, value = m.group(1), m.group(2).split("#", 1)[0].strip().strip("\"'")
        if key == "status":
            if value == "approved":
                out.add((key, value))
        elif value not in ("", "null", "~"):
            out.add((key, value))
    return out


def _read(path):
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""


def _under(path, base):
    try:
        path.relative_to(base)
        return True
    except ValueError:
        return False


def _task_scope(config, task_id):
    try:
        t = Repo(config).find(task_id)
    except YanfError:
        return []
    return list(t.meta.get("scope") or []) if t else []


def glob_match(pattern, path):
    """Path glob with ** (any depth), * (within a segment) and ?."""
    rx = ""
    i = 0
    while i < len(pattern):
        c = pattern[i]
        if pattern.startswith("**/", i):
            rx += "(?:.*/)?"
            i += 3
        elif pattern.startswith("**", i):
            rx += ".*"
            i += 2
        elif c == "*":
            rx += "[^/]*"
            i += 1
        elif c == "?":
            rx += "[^/]"
            i += 1
        else:
            rx += re.escape(c)
            i += 1
    return re.fullmatch(rx, path) is not None


def _slots_for(config, agent_type):
    """Role slots bound to the agent making the call (empty for the main conversation)."""
    if not agent_type:
        return set()
    out = set()
    for slot, agent in config.roles.items():
        name = agent.split(":", 1)[1] if agent.startswith("local:") else agent
        if name == agent_type:
            out.add(slot)
    return out


# ---------------------------------------------------------------------------
# SubagentStop


def subagent_stop(config, payload):
    if payload.get("stop_hook_active"):
        return None  # already asked once; don't loop
    if "implementer" not in _slots_for(config, payload.get("agent_type")):
        return None
    message = payload.get("last_assistant_message") or ""
    repo = Repo(config)
    unfinished = []
    for tid in sorted(set(TASK_ID.findall(message))):
        t = repo.find(tid)
        if t is not None and t.status == "in-progress":
            unfinished.append(tid)
    if not unfinished:
        return None
    ids = ", ".join(unfinished)
    first = unfinished[0]
    return {
        "decision": "block",
        "reason": (
            f"{ids} still in-progress. Done means checked: run `yanf check --task {first}`, fix until it "
            f"passes, then `yanf advance {first} in-verify`. If you can't finish, record why with "
            f"`yanf advance {first} blocked --why \"...\"`."
        ),
    }


def read_payload(stream):
    text = stream.read()
    try:
        return json.loads(text) if text.strip() else {}
    except ValueError:
        return {}
