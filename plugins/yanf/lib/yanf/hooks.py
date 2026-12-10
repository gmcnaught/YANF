"""Hook handlers: YANF's own rules, which must hold whatever a prompt says.

Claude Code runs these through the plugin's hooks/hooks.json as
`yanf hook <event>`, passing the hook input as JSON on stdin. Each handler
returns the JSON Claude Code expects, or None to allow.

  pre-tool-use   Bash:  agents can't approve, lower a risk rating, skip checks
                        or merge a pull request (`gh pr merge`, `gh stack
                        merge`, `glab mr merge`, or the same through `gh api`
                        or `glab api`). With chat approvals on, the main
                        conversation may record a person's chat approval
                        (--via chat --as --quote); subagents never can. A
                        shell write that names approval or rating fields
                        under .yanf is denied.
                 Edits: agents can't set approval fields, lower a rating or
                        edit the audit log; task worktrees can't edit their
                        stale .yanf/ copy; edits outside a task's scope and to
                        yanf.toml ask first; planning roles only write
                        lifecycle artifacts; implementers only change code
                        inside task worktrees.
  subagent-stop  The implementer can't stop while a task it was working on is
                 still in-progress (done means checked, or blocked with a reason).

These rules know YANF's files; no shared tool does. Everything else is held by
maintained tools (design §8): the code host's ruleset protects the base branch
(pull request required, no force push), CI runs the tests and file hygiene on
every pull request, pre-commit and gitleaks check files and secrets, and Claude
Code permission rules refuse the usual wrong commands early. The hook doesn't
read git commands: it has no rule about pushes, git settings or check evidence.

Hooks only see Claude's tool calls; a person's own terminal is never affected.
If a handler hits an internal error it allows the call and records the error in
.yanf/cache/hook-errors.log, so a bug can't lock everyone out. The one case that
fails closed is a yanf.toml that exists but doesn't load (`bad-config`: not valid
TOML, not UTF-8, or a top-level key of the wrong type): the rules can't be applied,
so pre-tool-use denies every Bash and edit call and names the error. The repair is
an Edit, Write or MultiEdit of the control checkout's yanf.toml, which asks the
person; a task worktree's copy is denied like any other file. Or the person fixes
the file themselves: any `yanf` command in a terminal prints the error. Other tools
(Read, Grep, Glob) and subagent-stop get no decision, and a directory with no
yanf.toml above it is not a YANF project: nothing is enforced there.
"""

import json
import re
import traceback
from pathlib import Path

from .artifacts import Repo
from .config import CONFIG_NAME, Config, find_root
from .errors import YanfError
from .util import glob_match, now_iso

PLANNING_SLOTS = {"product-manager", "architect", "reviewer", "qa"}
APPROVAL_LINE = re.compile(
    r"^[ \t]*((?:plan_)?approved_(?:by|at|via|quote)|status)[ \t]*:(.*)$", re.M)
TASK_ID = re.compile(r"\bT-\d{3,}\b")

GATE_APPROVE = re.compile(r"\byanf\b[^;&|\n]*\bgate\s+approve\b")
MERGE_REASON = "Merging is for people. Leave the pull request for the user to review and merge."
BASH_RULES = [
    (re.compile(r"\byanf\b[^;&|\n]*\brisk\s+set\b[^;&|\n]*--lower\b"),
     "Lowering a risk rating is a person's call. Raise it if you need to, or ask the user."),
    (re.compile(r"\byanf\b[^;&|\n]*--allow-unchecked\b"),
     "Skipping checks is a person's decision. Get `yanf check` passing, or ask the user."),
    (re.compile(r"\bgh\s+(pr|stack)\s+merge\b|\bglab\s+mr\s+merge\b"), MERGE_REASON),
    # The same merge through the host's API. Each rule is two conditions anywhere in the command
    # text (the rules are applied with `search`, so the lookaheads are anchored with \A). The id
    # is any run without `/` or whitespace, so a shell variable or a placeholder is caught too.
    (re.compile(r"(?s)\A(?=.*\bgh\s+api\b)(?=.*\bpulls/[^/\s]+/merge)"), MERGE_REASON),
    (re.compile(r"(?s)\A(?=.*\bgh\s+api\b)(?=.*\bgraphql\b)(?=.*(?:merge|enqueue)PullRequest)"), MERGE_REASON),
    (re.compile(r"(?s)\A(?=.*\bglab\s+api\b)(?=.*\bmerge_requests/[^/\s]+/merge)"), MERGE_REASON),
]
# A yanf.toml that exists but doesn't load (this error code) fails closed for these tools;
# an edit of that file by one of REPAIR_TOOLS asks instead.
BAD_CONFIG = "bad-config"
BAD_CONFIG_TOOLS = ("Bash", "Edit", "Write", "MultiEdit", "NotebookEdit")
REPAIR_TOOLS = ("Edit", "Write", "MultiEdit")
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
            root = find_root_from(cwd)
        except YanfError:
            return None, 0  # not a YANF project: nothing to enforce
        try:
            config = Config.load(root)
        except YanfError as e:
            # yanf.toml is there but doesn't load: the rules can't be applied, so fail closed.
            if e.code == BAD_CONFIG and event == "pre-tool-use":
                return _bad_config(root, payload, e), 0
            return None, 0
        if event == "pre-tool-use":
            try:
                return pre_tool_use(config, payload), 0
            except YanfError as e:
                if e.code != BAD_CONFIG:
                    raise  # an internal error: fail open, below
                return _bad_config(root, payload, e), 0
        if event == "subagent-stop":
            return subagent_stop(config, payload), 0
        return None, 0
    except Exception:  # noqa: BLE001 - fail open, but leave a trace
        _record_error(payload, traceback.format_exc())
        return None, 0


def _bad_config(root, payload, err):
    """The PreToolUse decision while yanf.toml doesn't load (prd/config-fail-closed R2, R3).

    An Edit, Write or MultiEdit of the control checkout's yanf.toml asks the person: it is the
    repair. Every other Bash or edit call is denied, a task worktree's copy of yanf.toml
    included. Other tools get no decision, so an agent can still read. Nothing here may raise:
    an exception would reach handle's fail-open path.
    """
    tool = payload.get("tool_name")
    if tool not in BAD_CONFIG_TOOLS:
        return None
    target = Path(root) / CONFIG_NAME
    message = getattr(err, "message", None) or str(err)
    if tool in REPAIR_TOOLS and _is_repair(target, payload):
        return ask(f"{target} doesn't load: {message}. This edit can repair it; approve it only if the "
                   "result is a yanf.toml you want (it defines the lifecycle, its gates and its checks). "
                   "Every other Bash and edit call is denied until the file loads. Run any `yanf` command "
                   "in a terminal to see the error.")
    return deny(f"{target} doesn't load: {message}. YANF's rules can't be applied without it, so Bash and "
                f"edit calls are denied until it loads. To repair it, edit {target} (the edit asks the "
                "person to confirm), or run any `yanf` command in a terminal to see the error.")


def _is_repair(target, payload):
    """True when the call's file_path resolves to `target`, the yanf.toml that failed to load.

    Both sides are resolved, so a symlink and its target compare equal. A relative path is
    joined to the payload's cwd, as pre_tool_use does. A path that can't be placed isn't one.
    """
    try:
        tin = payload.get("tool_input")
        path = tin.get("file_path") if isinstance(tin, dict) else None
        if not isinstance(path, str) or not path:
            return False
        p = Path(path)
        if not p.is_absolute():
            p = Path(payload.get("cwd") or target.parent) / p
        return p.resolve() == target.resolve()
    except Exception:  # noqa: BLE001 - not provably the repair path: deny
        return False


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
        return _bash(config, tin.get("command", ""), payload.get("agent_type"))
    if tool in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        path = tin.get("file_path") or tin.get("notebook_path")
        if not path:
            return None
        p = Path(path)
        if not p.is_absolute():
            p = Path(payload.get("cwd") or config.root) / p
        return _edit(config, p.resolve(), _new_text(tool, tin), payload.get("agent_type"))
    return None


def _bash(config, command, agent_type=None):
    if GATE_APPROVE.search(command):
        reason = _gate_approve_violation(config, command, agent_type)
        if reason:
            return deny(reason)
    for rx, reason in BASH_RULES:
        m = rx.search(command)
        if m:
            ref = re.search(r"gate\s+approve\s+(\S+)", command)
            return deny(reason.format(ref=ref.group(1) if ref else "<ref>"))
    if SHELL_WRITE.search(command) and ".yanf" in command and re.search(
            r"approved_(by|at|via|quote)|status:\s*approved|impact:|likelihood:", command):
        return deny("Approval fields are set only by `yanf gate approve`, run by a person.")
    return None


def _gate_approve_violation(config, command, agent_type):
    """Agents never approve. With chat approvals on, the main conversation may
    record an approval the person gave in chat, marked as such."""
    m = re.search(r"gate\s+approve\s+(\S+)", command)
    ref = m.group(1) if m else "<ref>"
    chat_on = bool(config.raw.get("gates", {}).get("chat_approvals", False))
    if not chat_on:
        return f"Approvals are for people. Ask the user to run `yanf gate approve {ref}` in their own terminal."
    if agent_type:
        return "Subagents never record approvals. Report back; the main conversation asks the person."
    if not re.search(r"--via(\s+|=)chat\b", command) or "--quote" not in command or "--as" not in command:
        return (f"Only record an approval the person gave in this conversation, in their words: "
                f"`yanf gate approve {ref} --via chat --as <their name> --quote \"<what they said>\"`. "
                "Otherwise ask them to approve.")
    if re.search(r"[;&|]", command.split("gate", 1)[1]):
        return "Run the chat approval on its own, not chained with other commands."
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
        lowered = _lowered_ratings(text, _read(path))
        if lowered:
            return deny(f"This lowers {', '.join(lowered)}. Lowering a risk rating is a person's call "
                        "(`yanf risk set … --lower`); raising is fine.")
        return None

    # Anywhere else in the project.
    slots = _slots_for(config, agent_type)
    if slots & PLANNING_SLOTS and _under(path, root):
        return deny(f"The {'/'.join(sorted(slots))} role writes lifecycle artifacts under .yanf/ only, not code or docs.")
    if slots & set(config.builder_slots) and _under(path, root):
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


RATING_LINE = re.compile(r"^[ \t]*(impact|likelihood|risk)[ \t]*:[ \t]*['\"]?(low|medium|high)\b", re.M)


def _lowered_ratings(new_text, old_text):
    """Rating fields the edit sets lower than the file has now."""
    from .risk import rank

    old = {k: v for k, v in RATING_LINE.findall(old_text or "")}
    return sorted({k for k, v in RATING_LINE.findall(new_text or "") if k in old and rank(v) < rank(old[k])})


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
    if not _slots_for(config, payload.get("agent_type")) & set(config.builder_slots):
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
