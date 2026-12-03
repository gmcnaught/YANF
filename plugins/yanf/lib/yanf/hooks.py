"""Hook handlers: the rules that must always hold, whatever a prompt says.

Claude Code runs these through the plugin's hooks/hooks.json as
`yanf hook <event>`, passing the hook input as JSON on stdin. Each handler
returns the JSON Claude Code expects, or None to allow.

  pre-tool-use   Bash:  agents can't approve, skip checks, merge, push to the
                        base branch or force-push. With chat approvals on, the
                        main conversation may record a person's chat approval
                        (--via chat --as --quote); subagents never can.
                        Nobody writes verify evidence (check.json, a verify
                        report's commit:) through the shell.
                 Edits: agents can't set approval fields or edit the audit log;
                        nobody edits verify evidence (check.json, a verify
                        report's commit:);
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

import fnmatch
import json
import os
import re
import shlex
import traceback
from pathlib import Path

from .artifacts import Repo
from .config import Config, find_root
from . import frontmatter
from .errors import YanfError, YanfFail
from .util import glob_match, now_iso

PLANNING_SLOTS = {"product-manager", "architect", "reviewer", "qa"}
APPROVAL_LINE = re.compile(
    r"^[ \t]*((?:plan_)?approved_(?:by|at|via|quote)|status)[ \t]*:(.*)$", re.M)
TASK_ID = re.compile(r"\bT-\d{3,}\b")

GATE_APPROVE = re.compile(r"\byanf\b[^;&|\n]*\bgate\s+approve\b")
BASH_RULES = [
    (re.compile(r"\byanf\b[^;&|\n]*\brisk\s+set\b[^;&|\n]*--lower\b"),
     "Lowering a risk rating is a person's call. Raise it if you need to, or ask the user."),
    (re.compile(r"\byanf\b[^;&|\n]*--allow-unchecked\b"),
     "Skipping checks is a person's decision. Get `yanf check` passing, or ask the user."),
    (re.compile(r"\bgh\s+(pr|stack)\s+merge\b|\bglab\s+mr\s+merge\b"),
     "Merging is for people. Leave the pull request for the user to review and merge."),
]
SHELL_WRITE = re.compile(r"\bsed\s+(-\w*\s+)*-\w*i|\bperl\s+-\w*i|\btee\b|>|\bwrite_text\b|\bopen\(")

# Verify evidence: what binds a verify to the commit it checked. Only yanf writes it.
EVIDENCE_REASON = ("check.json and a verify report's `commit:` are written only by `yanf check --task` and "
                   "`yanf review record`. Run those instead of writing the evidence by hand.")
SHELL_EVIDENCE_REASON = ("This looks like a write to the check evidence (check.json, a verify report's `commit:`), "
                         "which only `yanf check --task` and `yanf review record` write. To read it, use the "
                         "Read or Grep tool, or `jq`/`cat`.")
COMMIT_LINE = re.compile(r"^[ \t]*commit[ \t]*:(.*)$", re.M)
COMMIT_MENTION = re.compile(r"\bcommit\s*:")
# In-place writers: SHELL_WRITE without its bare `>` (redirects are found by _redirect_targets).
# Instead of open(), any write-mode string literal ('w', "ab", 'r+', perl's "+<") or os.O_* write
# flag counts, wherever it is, so wrapping the path in a call doesn't hide the mode; a plain
# open() read of the evidence stays allowed.
SHELL_EDITOR = re.compile(r"\bsed\b[^;&|\n]*\s(-\w*i|--in-place)|\bperl\b[^;&|\n]*\s-\w*i|\btee\b"
                          r"|\bwrite_(text|bytes)\b"
                          r"""|['"][rwxabt+<>]*[wax+>][rwxabt+<>]*['"]"""
                          r"|\bO_(WRONLY|RDWR|CREAT|TRUNC|APPEND)\b")
_WORD_STOP = "\\s'\"`;&|()<>"
EVIDENCE_MENTION = re.compile(r"[^\s'\"`;&|()<>=,]*?(?:check\.json|verify[^\s'\"`;&|()<>=,/]*\.md)", re.I)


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
        return _bash(config, tin.get("command", ""), payload.get("agent_type"), payload.get("cwd"))
    if tool in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        path = tin.get("file_path") or tin.get("notebook_path")
        if not path:
            return None
        p = Path(path)
        if not p.is_absolute():
            p = Path(payload.get("cwd") or config.root) / p
        return _edit(config, p.resolve(), _new_text(tool, tin), payload.get("agent_type"), tool, tin)
    return None


def _bash(config, command, agent_type=None, cwd=None):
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
    reason = _git_push_violation(config, command)
    if reason:
        return deny(reason)
    if _shell_writes_evidence(config, command, cwd or config.root):
        return deny(SHELL_EVIDENCE_REASON)
    return None


def _shell_writes_evidence(config, command, cwd):
    """Whether a command writes check.json, or a verify report and mentions `commit:`: through a
    real output redirect to it, or with an in-place writer in a command that names it."""
    if any(_names_evidence(config, t, command, cwd) for t in _redirect_targets(command)):
        return True
    return bool(SHELL_EDITOR.search(command)) and any(
        _names_evidence(config, m.group(0), command, cwd) for m in EVIDENCE_MENTION.finditer(command))


def _redirect_targets(command):
    """The words output redirects (`>`, `>>`, `>|`, `&>`, `&>>`, `N>`, `<>`) write to.

    Quotes don't hide a redirect, so one inside `bash -c '...'` counts too; a `>` in quoted text
    names a protected file only if a protected path follows it. `N>&M` and `>&-` duplicate or
    close a descriptor and aren't file writes; `>(...)` is a process substitution."""
    out = []
    n = len(command)
    for i, ch in enumerate(command):
        if ch != ">" or (i and command[i - 1] == ">"):
            continue
        j = i + 1
        if j < n and command[j] in ">|":
            j += 1
        dup = j < n and command[j] == "&"
        if dup:
            j += 1
        if j < n and command[j] == "(":
            continue
        while j < n and command[j] in " \t":
            j += 1
        raw = re.match(f"[^{_WORD_STOP}]*", command[j:]).group(0)
        for word in {raw, _shell_word(command, j)}:
            if word and not (dup and re.fullmatch(r"\d+-?|-", word)):
                out.append(word)
    return out


def _shell_word(command, j):
    """The shell word starting at j, with quotes removed. An unclosed quote ends the word."""
    out = []
    n = len(command)
    while j < n:
        ch = command[j]
        if ch in "'\"":
            end = command.find(ch, j + 1)
            if end < 0:
                break
            out.append(command[j + 1:end])
            j = end + 1
        elif ch == "\\" and j + 1 < n:
            out.append(command[j + 1])
            j += 2
        elif ch.isspace() or ch in ";&|()<>`":
            break
        else:
            out.append(ch)
            j += 1
    return "".join(out)


def _names_evidence(config, target, command, cwd):
    """Whether a path in a command is verify evidence: check.json, or a verify report when the
    command mentions `commit:`."""
    kind = _evidence_name(target.rstrip("/").rsplit("/", 1)[-1])
    if kind is None or (kind == "verify" and not COMMIT_MENTION.search(command)):
        return False
    try:
        path = (Path(cwd) / os.path.expanduser(target)).resolve()
    except (OSError, ValueError, RuntimeError):
        path = None
    if path is not None and _evidence_kind(config, path) == kind:
        return True
    # Paths the hook can't resolve (after a `cd`, or through a variable), in a command about .yanf.
    return ".yanf" in command and ("/" not in target or bool(re.search(r"(^|/)updates/[^/]+/[^/]+$", target)))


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


def _edit(config, path, text, agent_type, tool="", tin=None):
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
        kind = _evidence_kind(config, path)
        if kind == "check" or (kind == "verify" and _changes_commit(path, tool, tin or {})):
            return deny(EVIDENCE_REASON)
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


def commits(text):
    """The `commit:` values a text sets, ignoring empty/null ones (compared like approvals())."""
    out = set()
    for m in COMMIT_LINE.finditer(text or ""):
        value = m.group(1).split("#", 1)[0].strip().strip("\"'")
        if value not in ("", "null", "~"):
            out.add(value)
    return out


def _evidence_name(name):
    name = name.lower()
    if name == "check.json":
        return "check"
    if fnmatch.fnmatchcase(name, "verify*.md"):
        return "verify"
    return None


def _evidence_kind(config, path):
    """'check' for .yanf/**/updates/*/check.json, 'verify' for .yanf/**/updates/*/verify*.md,
    else None. A task worktree's code isn't evidence; its stale .yanf/ copy is."""
    state = (config.root / ".yanf").resolve()
    wt_root = config.worktrees_dir.resolve()
    if not _under(path, state):
        return None
    if _under(path, wt_root):
        rel = path.relative_to(wt_root).parts
        if len(rel) < 2 or rel[1] != ".yanf":
            return None
    parts = path.relative_to(state).parts
    if len(parts) < 3 or parts[-3].lower() != "updates":
        return None
    return _evidence_name(parts[-1])


def _frontmatter_commits(text):
    """The `commit:` values in a document's frontmatter. An unclosed block counts as all frontmatter."""
    try:
        fm, _ = frontmatter.split(text or "")
    except YanfFail:
        fm = text
    return commits(fm)


def _changes_commit(path, tool, tin):
    """Whether an edit adds, removes or changes the frontmatter's `commit:` value. The file is compared
    before and after the edit, so changing only the value counts. An edit whose old text isn't in
    the file can't be replayed; its own old and new text are compared instead, anywhere."""
    before = _read(path)
    if tool == "Write":
        return _frontmatter_commits(before) != _frontmatter_commits(tin.get("content", ""))
    if tool == "NotebookEdit":
        return bool(commits(tin.get("new_source", "")))
    edits = tin.get("edits", []) if tool == "MultiEdit" else [tin]
    after = before
    for e in edits:
        old, new = e.get("old_string", ""), e.get("new_string", "")
        if old and old in after:
            after = after.replace(old, new) if e.get("replace_all") else after.replace(old, new, 1)
        elif not old and not after:
            after = new
        elif commits(old) != commits(new):
            return True
    return _frontmatter_commits(before) != _frontmatter_commits(after)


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
