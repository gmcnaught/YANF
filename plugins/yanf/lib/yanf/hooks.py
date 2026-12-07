"""Hook handlers: the rules that must always hold, whatever a prompt says.

Claude Code runs these through the plugin's hooks/hooks.json as
`yanf hook <event>`, passing the hook input as JSON on stdin. Each handler
returns the JSON Claude Code expects, or None to allow.

  pre-tool-use   Bash:  agents can't approve, skip checks or merge. The one
                        push allowed is `git [-C <path>]… push [opts] <remote>
                        <src>:<dst>…` with no protected or HEAD destination,
                        no force and no other option; every git invocation is
                        found (after wrappers, in subshells and substitutions),
                        and a `push` word after `git` that isn't such a push
                        or the -m message of a command that is only `git
                        commit|tag|merge` denies the command. git behind
                        xargs, parallel or find -exec is denied, and git
                        output may be piped only into a few filters. The base
                        branch is resolved like config.base_branch, from
                        git's files (the hook runs no git); if they can't be
                        read, every push is denied. Config that could turn
                        a command into a push (alias.*, include*, push
                        options, push refspecs, mirror, help.autocorrect)
                        can't be set with -c, --config-env, GIT_CONFIG*,
                        `git config` or a shell write to a config file.
                        With chat
                        approvals on, the main conversation may record a
                        person's chat approval (--via chat --as --quote);
                        subagents never can. Nobody writes verify evidence
                        (check.json, a verify report's commit:) through the
                        shell.
                 Edits: agents can't set approval fields or edit the audit log;
                        nobody edits verify evidence (check.json, a verify
                        report's commit:) or git's config files;
                        task worktrees can't edit their stale .yanf/ copy;
                        edits outside a task's scope and to yanf.toml ask
                        first; planning roles
                        only write lifecycle artifacts; implementers only
                        change code inside task worktrees.
  subagent-stop  The implementer can't stop while a task it was working on is
                 still in-progress (done means checked, or blocked with a reason).

Hooks only see Claude's tool calls; a person's own terminal is never affected.
If a handler hits an internal error it allows the call and records the error in
.yanf/cache/hook-errors.log, so a bug can't lock everyone out. The one exception
is the push check: it runs on every Bash command containing `git`, and an
internal error there denies the call (and is logged), because a false allow
lands unreviewed commits on a protected branch.
"""

import fnmatch
import json
import os
import re
import traceback
from pathlib import Path
from types import SimpleNamespace
from typing import NamedTuple

from .artifacts import Repo
from .config import Config, find_root
from . import frontmatter, hostcli
from .errors import YanfError, YanfFail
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
        return _bash(config, tin.get("command", ""), payload.get("agent_type"), payload.get("cwd"), payload)
    if tool in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        path = tin.get("file_path") or tin.get("notebook_path")
        if not path:
            return None
        p = Path(path)
        if not p.is_absolute():
            p = Path(payload.get("cwd") or config.root) / p
        return _edit(config, p.resolve(), _new_text(tool, tin), payload.get("agent_type"), tool, tin)
    return None


def _bash(config, command, agent_type=None, cwd=None, payload=None):
    if "git" in _unquoted(command):
        # The push check fails closed: an error in it denies, where every other rule fails open.
        try:
            reason = _git_push_violation(config, command)
        except Exception:  # noqa: BLE001
            _record_error(payload or {"cwd": cwd}, traceback.format_exc())
            return deny(PUSH_CHECK_FAILED)
        if reason:
            return deny(reason)
    elif _shell_writes_git_config(command, _parse_or_plain(command)):
        return deny(CONFIG_FILE_REASON.format(what="this command writes what looks like a git config file"))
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


# ---------------------------------------------------------------------------
# The push check (PRD guardrails-push-verify R1-R4, R8, R9): one allowed push form.
# It reads the command text only and runs no git. _bash denies on any error in it.

PUSH_FORM = ("The only push agents may run is `git push origin refs/heads/<task-branch>:refs/heads/<task-branch>` "
             "(`-C <path>` before `push` and -u, -n, -v, -q, --porcelain, --no-follow-tags and "
             "--no-recurse-submodules after it are fine); better, ship with `yanf forge open <task>`.")
PUSH_FALLBACK = ("This command has `{snippet}`, which looks like a `git push` the hook can't check (in a string, "
                 "`sh -c`, `eval`, a variable, another command's arguments, or text the shell re-reads as code). "
                 "To search text, use the Grep tool; for a commit message, use `git commit -F <file>`; otherwise "
                 "rephrase the text or put it in a file. ")
PUSH_PLUMBING = {"send-pack", "http-push"}  # git commands that push without the word `push`
# Commands that run their arguments (git behind them is still a command); xargs, parallel and find's
# -exec also add arguments the hook can't see.
_RUNNERS = frozenset({"env", "command", "exec", "nice", "nohup", "time", "sudo", "doas", "timeout", "stdbuf",
                      "ionice", "chrt", "taskset", "flock", "watch", "strace", "ltrace", "setsid", "unbuffer",
                      "chronic", "su", "runuser", "chroot", "nsenter", "unshare", "systemd-run", "firejail",
                      "xargs", "parallel"})
_ARG_FEEDERS = frozenset({"xargs", "parallel", "-exec", "-execdir", "-ok", "-okdir"})
# Commands that read text as shell code: anywhere for the interpreters, as a command for the builtins.
_SHELLS = frozenset({"sh", "bash", "zsh", "dash", "ksh", "mksh", "fish", "busybox"})
_SHELL_BUILTINS = frozenset({"eval", "source", ".", "exec"})
_ASSIGNMENT = re.compile(r"^[A-Za-z_]\w*\+?=")
_DATA_FLOW = re.compile(r"(?<!\|)\|(?!\|)|\$\(|`|<\(|<<")
PUSH_CHECK_FAILED = (
    "The push check hit an internal error, so this git command is denied: push checks fail closed. The "
    "traceback is in .yanf/cache/hook-errors.log; commands without `git` still run. Tell the user. A person "
    "can undo the change from their own terminal: `git revert -m 1 <merge>` on main, then reinstall the "
    "previous yanf release (or disable the yanf plugin in /plugin until then).")
PUSH_OPTS = frozenset({"-u", "--set-upstream", "-n", "--dry-run", "-v", "--verbose", "-q", "--quiet",
                       "--porcelain", "--no-follow-tags", "--no-recurse-submodules"})
# git's global options that take the next word as their value.
GIT_VALUE_GLOBALS = frozenset({"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env",
                               "--exec-path", "--super-prefix", "--attr-source"})
# Reserved words that may start a command without changing the command after them.
_RESERVED = frozenset({"!", "if", "then", "else", "elif", "do", "while", "until", "time"})
# Commands that change what a later `git` runs: functions, aliases, the command hash, sourced files.
_SHELL_DEFS = frozenset({"alias", "function", "hash", "enable", "source", ".", "shopt", "eval"})
_FUNC_DEF = re.compile(r"\(\s*\)")  # `name ()`, with or without a space, anywhere (also inside eval's string)
_PATH_SET = re.compile(r"^(PATH|GIT_EXEC_PATH)\+?=")
_UNQUOTED_SPECIAL = "${}*?[~"
_PLAIN_LITERAL = re.compile(r"[\w@%+,./:=^-]+")
_RAW_SPLIT = set("`;&|()<>{}$=")


class _Word(NamedTuple):
    text: str      # the word after quote removal
    start: int     # its span in the command
    end: int
    literal: bool  # the shell passes `text` as is: no expansion, glob, brace, tilde or escape


class _Parsed(NamedTuple):
    commands: list  # simple commands, each a list of _Word
    defines: bool   # the command defines a function or alias, or changes PATH or the command hash
    piped: list     # for each simple command, whether it reads a pipe (`|` or `|&` before it)
    plain: bool     # parsed by plain splitting (quoting the scanner doesn't follow)


class GitCall(NamedTuple):
    """One git invocation: `globals`, `subcommand` and `args` as text, plus where they came from."""
    globals: list
    subcommand: object  # str, or None when git has no subcommand
    args: list
    words: list         # the simple command's _Words
    at: int             # index of the `git` word in `words`
    sub_at: object      # index of the subcommand word, or None


class _Complex(ValueError):
    """Quoting the scanner doesn't follow exactly: fall back to plain splitting."""


class _Scanner:
    """Splits a command into simple commands the way the shell does, for the parts the push rule needs:
    quotes, escapes, separators (`;`, `&`, `|`, newline, `(`, `)`, `{`, `}`, `$(`, `<(`, `>(`),
    redirections, comments and here-document bodies. It raises _Complex for unbalanced quotes,
    backticks, ANSI-C quoting and command substitution inside double quotes."""

    def __init__(self, s):
        self.s, self.n, self.i = s, len(s), 0
        self.commands, self.cur = [], []
        self.buf, self.start, self.lit = None, 0, True
        self.skip = None  # "redir", or ("heredoc", strip_tabs): what the next word is
        self.heredocs = []
        self.defines = False
        self.piped, self.next_piped = [], False

    def run(self):
        s = self.s
        if "`" in s or "$'" in s or '$"' in s:
            raise _Complex("backtick or ANSI-C quoting")
        while self.i < self.n:
            ch = s[self.i]
            if ch == "\\":
                if s.startswith("\\\n", self.i):  # line continuation
                    self.i += 2
                    continue
                self._begin()
                self.lit = False
                self.buf.append(s[self.i + 1:self.i + 2])
                self.i += 2
            elif ch == "'":
                end = s.find("'", self.i + 1)
                if end < 0:
                    raise _Complex("unbalanced quote")
                self._begin()
                self.buf.append(s[self.i + 1:end])
                self.i = end + 1
            elif ch == '"':
                self._begin()
                self._double()
            elif ch == "#" and self.buf is None:
                nl = s.find("\n", self.i)
                self.i = self.n if nl < 0 else nl
            elif ch in "<>" or (ch == "&" and s.startswith(">", self.i + 1)):
                self._redirect()
            elif ch == "$" and s.startswith("(", self.i + 1):
                self._end_command()
                self.i += 2
            elif ch == "|" and not s.startswith("||", self.i):  # a pipe: `|` or `|&`
                self._end_command()
                self.next_piped = True
                self.i += 2 if s.startswith("|&", self.i) else 1
            elif ch in ";&|()\n":
                if ch == "|":  # `||`
                    self.i += 1
                if ch == "(" and self.buf is not None:  # name() { … }, arr=( … ), extglob @( … )
                    self.defines, self.lit = True, False
                self._end_command()
                self.i += 1
                if ch == "\n":
                    self._heredoc_bodies()
            elif ch.isspace():
                self._end_word()
                self.i += 1
            elif ch in "{}" and self.buf is None and self._alone():
                self._end_command()
                self.i += 1
            else:
                self._begin()
                if ch in _UNQUOTED_SPECIAL:
                    self.lit = False
                self.buf.append(ch)
                self.i += 1
        self._end_command()
        return _Parsed(self.commands, self.defines or _defines(self.commands) or bool(_FUNC_DEF.search(s)),
                       self.piped, False)

    def _begin(self):
        if self.buf is None:
            self.buf, self.start, self.lit = [], self.i, True

    def _alone(self):
        nxt = self.s[self.i + 1:self.i + 2]
        return nxt == "" or nxt.isspace() or nxt in ";&|()<>"

    def _double(self):
        s, j = self.s, self.i + 1
        while j < self.n:
            c = s[j]
            if c == '"':
                self.i = j + 1
                return
            if c == "\\" and j + 1 < self.n and s[j + 1] in '$`"\\\n':
                if s[j + 1] != "\n":
                    self.buf.append(s[j + 1])
                    self.lit = False
                j += 2
                continue
            if c == "$":
                if s.startswith("(", j + 1):
                    raise _Complex("command substitution in double quotes")
                self.lit = False
            self.buf.append(c)
            j += 1
        raise _Complex("unbalanced quote")

    def _redirect(self):
        s = self.s
        if self.buf is not None and self.lit and "".join(self.buf).isdigit():
            self.buf = None  # a file descriptor number: part of the operator
        self._end_word()
        i = self.i + (1 if s[self.i] == "&" else 0)
        op = s[i]
        i += 1
        if s.startswith("(", i):  # <( … ) or >( … ): a process substitution, which is also an argument
            if self.skip is None:
                self.cur.append(_Word(s[self.i:i + 1], self.i, i + 1, False))
            self._end_command()
            self.i = i + 1
            return
        self.skip = "redir"
        if op == "<" and s.startswith("<<", i - 1):
            if s.startswith("<<<", i - 1):
                i += 2
            else:
                i += 1
                strip = s.startswith("-", i)
                i += 1 if strip else 0
                self.skip = ("heredoc", strip)
        elif i < self.n and s[i] in (">|&" if op == ">" else "&>"):
            i += 1
        self.i = i

    def _end_word(self):
        if self.buf is None:
            return
        w = _Word("".join(self.buf), self.start, self.i, self.lit)
        self.buf = None
        skip, self.skip = self.skip, None
        if skip is None:
            self.cur.append(w)
        elif skip != "redir":
            self.heredocs.append((w.text, skip[1]))

    def _end_command(self):
        self._end_word()
        if self.cur:
            self.commands.append(self.cur)
            self.piped.append(self.next_piped)
            self.next_piped = False
        self.cur = []
        self.skip = None

    def _heredoc_bodies(self):
        for delim, strip in self.heredocs:
            while self.i < self.n:
                nl = self.s.find("\n", self.i)
                end = self.n if nl < 0 else nl
                line = self.s[self.i:end]
                self.i = end + 1
                if (line.lstrip("\t") if strip else line) == delim:
                    break
        self.heredocs = []


def _scan_plain(s):
    """Whitespace splitting at the separators, ignoring quotes: for input the scanner doesn't follow.
    Only words of plain characters count as literal."""
    commands, piped, cur, nxt = [], [], [], False
    for m in re.finditer(r"\$\(|[;&|()\n`]|[^\s;&|()`]+", s):
        t = m.group(0)
        if t in ("$(", "{", "}") or t in ";&|()\n`":
            if cur:
                commands.append(cur)
                piped.append(nxt)
                nxt = False
            cur = []
            nxt = nxt or t == "|"  # `||` counts as a pipe here too: plain splitting errs toward checking
        else:
            cur.append(_Word(t, m.start(), m.end(), bool(_PLAIN_LITERAL.fullmatch(t))))
    if cur:
        commands.append(cur)
        piped.append(nxt)
    return _Parsed(commands, bool(re.search(r"[^\s;&|()`$<>]\(", s) or _FUNC_DEF.search(s)) or _defines(commands),
                   piped, True)


def _defines(commands):
    for words in commands:
        lead = _lead(words)
        if lead < len(words) and words[lead].text in _SHELL_DEFS:
            return True
        if any(_PATH_SET.match(w.text) for w in words):
            return True
    return False


def _lead(words):
    """Index of the first word after leading reserved words."""
    k = 0
    while k < len(words) and words[k].text in _RESERVED:
        k += 1
    return k


def _parse(command):
    if "\x00" in command:
        raise ValueError("NUL byte in a Bash command")
    try:
        return _Scanner(command).run()
    except _Complex:
        return _scan_plain(command)


def _is_git(text):
    return Path(text).name.casefold() in ("git", "git.exe")


def _calls(parsed):
    out = []
    for words in parsed.commands:
        for k, w in enumerate(words):
            if not _is_git(w.text):
                continue
            j, globs = k + 1, []
            while j < len(words) and words[j].text.startswith("-"):
                globs.append(words[j].text)
                j += 1
                if globs[-1] in GIT_VALUE_GLOBALS and j < len(words):
                    globs.append(words[j].text)
                    j += 1
            sub = words[j].text if j < len(words) else None
            out.append(GitCall(globs, sub, [x.text for x in words[j + 1:]], words, k,
                               j if sub is not None else None))
    return out


def _git_invocations(command):
    """Every git invocation in a command: any word whose basename is `git`, wherever it is in a simple
    command. Each is a GitCall with its global options, subcommand and arguments."""
    return _calls(_parse(command))


def _cmdname(text):
    """A command word's name: its last path component (`.` stays `.`)."""
    return text.rstrip("/").rsplit("/", 1)[-1] or text


def _position(call):
    """'command' when git is the command word (after reserved words and assignments), 'runner' when a
    command that runs its arguments comes before it (env, nice, xargs, find -exec, …), else 'argument'."""
    before = call.words[_lead(call.words):call.at]
    if all(_ASSIGNMENT.match(w.text) for w in before):
        return "command"
    if any(_cmdname(w.text) in _RUNNERS or w.text in _ARG_FEEDERS for w in before):
        return "runner"
    return "argument"


def _runs(words, k):
    """Whether words[k] runs as a command: first after reserved words and assignments, or behind a
    command that runs its arguments (env, command, nice, …)."""
    before = words[_lead(words):k]
    return all(_ASSIGNMENT.match(w.text) for w in before) or any(_cmdname(w.text) in _RUNNERS for w in before)


def _reentry(parsed):
    """Whether the command can re-read text as shell code: a shell, eval, source, `.`, exec, xargs,
    parallel, find -exec or env -S anywhere in it."""
    for words in parsed.commands:
        for k, w in enumerate(words):
            name = _cmdname(w.text)
            if name in _SHELLS or name in ("xargs", "parallel") or w.text in _ARG_FEEDERS:
                return True
            if name in _SHELL_BUILTINS and _runs(words, k):
                return True
            if name == "env" and any(x.text.startswith(("-S", "--split-string")) for x in words[k + 1:]):
                return True
    return False


def _git_push_violation(config, command):
    """Why a command's pushes fall outside the one allowed form, or None. Runs no git."""
    parsed = _parse(command)
    every = _calls(parsed)
    why = _config_violation(command, parsed, every)
    if why:
        return why
    calls = [c for c in every if _position(c) != "argument"]
    for call in calls:
        feeders = [w.text for w in call.words[:call.at] if _cmdname(w.text) in _ARG_FEEDERS]
        if feeders:
            return (f"Push denied: `{feeders[0]}` runs git with arguments the hook can't see (they come from "
                    f"input or file names), so it can't tell whether that's a push. {PUSH_FORM}")
        why = _subcommand_violation(command, call)
        if not why and call.subcommand in PUSH_PLUMBING:
            why = f"`git {call.subcommand}` is plumbing that pushes"
        if why:
            return f"Push denied: {why}. {PUSH_FORM}"
    pushes = [c for c in calls if c.subcommand is not None and c.subcommand.casefold() == "push"]
    if pushes:
        # config.base_branch, read from files: it would run git when `[git] base` isn't set.
        try:
            base, unknown = (config.raw.get("git") or {}).get("base") or _base_branch(config.root), None
        except _NoBase as e:
            base, unknown = "main", str(e)
        protected = {b.casefold() for b in hostcli.protected_branches(SimpleNamespace(base_branch=base))}
    for call in pushes:
        why = _push_form_violation(call, parsed.defines, protected)
        if not why and unknown:
            why = (f"the hook can't read the base branch ({unknown}) and runs no git to find it, so it can't "
                   "tell whether this push reaches it; ask a person to set `[git] base` in yanf.toml")
        if why:
            return f"Push denied: {why}. {PUSH_FORM}"
    reentry = _reentry(parsed)
    snippet = _unaccounted_push(command, parsed, calls, reentry)
    if snippet:
        return PUSH_FALLBACK.format(snippet=snippet) + PUSH_FORM
    if calls:
        for words, piped in zip(parsed.commands, parsed.piped):
            why = _filter_violation(words, parsed.plain) if piped else None
            if why:
                return (f"Push denied: git's output may be piped only into {', '.join(_FILTERS)}, or sed "
                        f"without an `e` command or `w` flag; this pipes into {why}, which could run text "
                        f"from it, like a commit message, as a push. {PUSH_FORM}")
    why = _substitution_violation(command)
    if why:
        return (f"Push denied: the output of `{why[0]}` is substituted into {why[1]}, which could run it as "
                f"code, like a commit message holding a push. Run the git command on its own first, then use "
                f"its output. {PUSH_FORM}")
    if reentry and _DATA_FLOW.search(command) and _shell_fed(parsed):
        return ("Push denied: output from git can reach a shell or `eval` here (a pipe, `$(…)`, `<(…)` or a "
                "here-document), so text in it, like a commit message, could run as a push. Run git and the "
                f"shell separately, or read the output with the Read tool. {PUSH_FORM}")
    for call in calls:
        unknown = _unknown_global(call.globals)
        if unknown:
            return (f"Git command denied: `{unknown}` isn't a global option the hook knows, so it can't tell "
                    f"where git's subcommand starts; put options after the subcommand. {PUSH_FORM}")
        if call.subcommand is not None and call.subcommand not in GIT_BUILTINS:
            return (f"Git command denied: `git {call.subcommand}` isn't one of git's builtin commands: aliases "
                    "and external git commands (`git-<name>` programs, git's own scripts) aren't allowed for "
                    "agents: an alias can come from config the hook can't see (another repository, HOME, "
                    f"GIT_DIR, --git-dir) and run a push. Run the builtin it stands for. {PUSH_FORM}")
    return None


_FILTERS = ("grep", "egrep", "fgrep", "head", "tail", "wc", "sort", "uniq", "cut", "tr", "cat", "less",
            "column", "jq", "nl", "tac", "tee")
_SED_OPTS = frozenset({"-n", "--quiet", "--silent", "-E", "-r", "--regexp-extended", "-u", "--unbuffered",
                       "-z", "--null-data", "-s", "--separate", "--posix"})
_SED_ADDR = r"(?:\d+|\$|/(?:[^/\\]|\\.)*/I?)"
_SED_RANGE = rf"(?:{_SED_ADDR}(?:,(?:{_SED_ADDR}|[+~]?\d+))?\s*!?)?"
_SED_SAFE = re.compile(rf"\s*{_SED_RANGE}\s*(?:[pdqQPDNnhHgGxl=]?|s(.)(?:(?!\1)[^\\\n]|\\.)*\1"
                       rf"(?:(?!\1)[^\\\n]|\\.)*\1[gpiImM0-9]*|y(.)(?:(?!\2).)*\2(?:(?!\2).)*\2)\s*")


def _filter_violation(words, plain):
    """Why a pipe stage isn't one of the filters git output may go to, or None."""
    lead = _lead(words)
    if lead >= len(words):
        return None
    name = _cmdname(words[lead].text)
    args = words[lead + 1:]
    if any(w.text in ("<(", ">(") and not w.literal for w in args) or (plain and not all(w.literal for w in words)):
        return f"`{name}` with a process substitution or quoting the hook can't follow"
    if name == "sed":
        return _sed_violation(args)
    if name not in _FILTERS:
        return f"`{words[lead].text}`"
    for w in args:
        key = w.text.split("=", 1)[0]
        if (name == "sort" and key.startswith("--co") and "--compress-program".startswith(key)) or \
                (name == "less" and (w.text.startswith(("+", "-+", "-k")) or key.startswith("--lesskey"))):
            return f"`{name} {w.text}`, which can run a program"
    return None


def _sed_violation(args):
    scripts, k, explicit = [], 0, False
    while k < len(args):
        w = args[k]
        t = w.text
        if t in _SED_OPTS:
            k += 1
            continue
        if t in ("-e", "--expression") and k + 1 < len(args):
            scripts.append(args[k + 1])
            explicit = True
            k += 2
            continue
        if t.startswith(("--expression=", "-e")):
            scripts.append(w._replace(text=t.split("=", 1)[1] if t.startswith("--") else t[2:]))
            explicit = True
        elif t.startswith("-"):
            return f"`sed {t}`"
        elif not explicit and not scripts:
            scripts.append(w)
        k += 1
    for w in scripts:
        if not w.literal or not all(_SED_SAFE.fullmatch(c) for c in re.split(r"[;\n]", w.text)):
            return f"`sed {w.text}`, whose script the hook allows only as s, y, p, d, q and similar"
    return None


# Commands git output may be substituted into: they don't run it. Process substitutions also allow diff.
_SUBST_TARGETS = frozenset({"git", "echo", "printf", "test", "[", "[[", "cd", *_FILTERS})
_PROCSUB_TARGETS = _SUBST_TARGETS | {"diff", "cmp", "comm"}


def _substitutions(command):
    """Each `$(…)`, `<(…)`, `>(…)` and backtick substitution outside single quotes: (start, opener,
    text). A missing close runs to the end of the command."""
    out, stack, ticks = [], [], None
    single = double = False
    i, n = 0, len(command)
    while i < n:
        ch = command[i]
        if single:
            single = ch != "'"
        elif ch == "\\":
            i += 1
        elif ch == "'" and not double:
            single = True
        elif ch == '"':
            double = not double
        elif ch == "`":
            if ticks is None:
                ticks = i
            else:
                out.append((ticks, "`", command[ticks + 1:i]))
                ticks = None
        elif ch in "$<>" and command.startswith("(", i + 1):
            stack.append([i, ch + "(", 0])
            i += 1
        elif ch == "(" and stack:
            stack[-1][2] += 1
        elif ch == ")" and stack:
            if stack[-1][2]:
                stack[-1][2] -= 1
            else:
                start, opener, _ = stack.pop()
                out.append((start, opener, command[start + 2:i]))
        i += 1
    out.extend((start, opener, command[start + 2:]) for start, opener, _ in stack)
    if ticks is not None:
        out.append((ticks, "`", command[ticks + 1:]))
    return out


def _substitution_violation(command):
    """(git text, target) for a substitution holding git whose outer command could run its output:
    anything but git, echo, printf, test, [, cd and the pipe filters (and diff, cmp, comm for <(…)).
    The outer command is the first word after the last separator before the substitution."""
    for start, opener, text in _substitutions(command):
        if not any(_cmdname(w[0]).casefold().endswith(("git", "git.exe")) for w in _raw_words(text)):
            continue
        prefix = re.split(r"[;&|\n(`]", command[:start])[-1]
        words = [w.strip("'\"") for w in prefix.split()]
        k = 0
        while k < len(words) and words[k] in _RESERVED:
            k += 1
        target = words[k] if k < len(words) and words[k] else None
        allowed = _PROCSUB_TARGETS if opener in ("<(", ">(") else _SUBST_TARGETS
        if target is None or _cmdname(target) not in allowed:  # an assignment `x=` never matches
            what = (f"`{target}`" if target and not _ASSIGNMENT.match(target)
                    else "a variable" if target else "the command itself")
            return " ".join(text.split())[:60], what
    return None


def _shell_fed(parsed):
    """Whether a shell interpreter or eval/source/`.` is in the command (as reported by _reentry, minus
    xargs, parallel, find -exec and exec, which don't read code by themselves)."""
    for words in parsed.commands:
        for k, w in enumerate(words):
            name = _cmdname(w.text)
            if name in _SHELLS:
                return True
            if name in ("eval", "source", ".") and _runs(words, k):
                return True
    return False


def _subcommand_violation(command, call):
    """Whether git's subcommand is one the hook can read: written out, not quoted, escaped or built
    by the shell (`git $(echo pu)sh`, `git "$p"`, `git {pu,}sh`). Options before it may use them."""
    if call.sub_at is None:
        rest = command[call.words[-1].end:].lstrip(" \t")
        if rest.startswith(("$(", "`", "<(", ">(")):
            return "git's subcommand comes from a command substitution, so the hook can't tell whether it's a push"
        return None
    w = call.words[call.sub_at]
    raw = command[w.start:w.end]
    if not w.literal or any(c in raw for c in "$`'\"\\"):
        return (f"git's subcommand `{raw}` is quoted, escaped or built by the shell, so the hook can't tell "
                "whether it's a push; write the subcommand out plainly")
    return None


class _NoBase(Exception):
    """The base branch can't be read from git's files."""


def _read_git_file(path):
    try:
        return path.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError) as e:
        raise _NoBase(f"can't read {path}: {e.__class__.__name__}") from e


def _symref(text, path):
    """The target of a symbolic ref file, or None for a sha; anything else is malformed."""
    if text.startswith("ref: ") and text[5:].strip():
        return text[5:].strip()
    if re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", text):
        return None
    raise _NoBase(f"{path} is malformed")


def _git_dirs(root):
    """(git dir, common dir) for the repository containing root, found the way git does: walk up to
    a `.git` directory, or a `.git` file holding `gitdir: <path>`; a `commondir` file names the
    shared directory of a linked worktree."""
    for d in [root, *root.parents]:
        dot = d / ".git"
        if dot.is_dir():
            gitdir = dot
        elif dot.exists():
            text = _read_git_file(dot)
            if not text.startswith("gitdir: ") or not text[8:].strip():
                raise _NoBase(f"{dot} is malformed")
            gitdir = d / text[8:].strip()
        else:
            continue
        common = gitdir
        if (gitdir / "commondir").exists():
            common = gitdir / _read_git_file(gitdir / "commondir")
        return gitdir.resolve(), common.resolve()
    raise _NoBase(f"no git repository at {root}")


def _branch_exists(common, name):
    if (common / "refs" / "heads" / name).is_file():
        return True
    packed = common / "packed-refs"
    if not packed.exists():
        return False
    return any(line.split(" ", 1)[-1] == f"refs/heads/{name}"
               for line in _read_git_file(packed).splitlines() if line and line[0] not in "#^")


def _base_branch(root):
    """config.base_branch without `[git] base`, from git's files: origin/HEAD's branch, else main or
    master if it exists, else the current branch (main when detached). Raises _NoBase when a file
    it needs is missing, unreadable or malformed."""
    gitdir, common = _git_dirs(Path(root))
    head = _symref(_read_git_file(gitdir / "HEAD"), gitdir / "HEAD")
    if head == "refs/heads/.invalid":
        raise _NoBase(f"{gitdir} uses the reftable format, whose refs aren't files")
    origin_head = common / "refs" / "remotes" / "origin" / "HEAD"
    if origin_head.exists():
        target = _symref(_read_git_file(origin_head), origin_head)
        if target:
            short = target
            for prefix in ("refs/remotes/", "refs/heads/"):
                if short.startswith(prefix):
                    short = short[len(prefix):]
                    break
            if "/" in short:
                return short.split("/", 1)[1]
    for name in ("main", "master"):
        if _branch_exists(common, name):
            return name
    if head and head.startswith("refs/heads/") and head != "refs/heads/":
        return head[len("refs/heads/"):]
    return "main"


def _push_form_violation(call, defines, protected):
    """R2: `git [-C <path>]… push [opts] <remote> <src>:<dst> [<src>:<dst>…]`, run directly."""
    words = call.words
    if defines:
        return ("the command also defines a function or alias, or changes PATH, the command hash or shell "
                "options, so the hook can't tell what `git` runs; push in a command of its own")
    lead = _lead(words)
    if lead != call.at:
        return (f"`{words[lead].text}` comes before `git`; run the push as a command of its own, with nothing "
                "before `git` (no wrappers, assignments or xargs, which can change what runs)")
    if not all(w.literal for w in words[call.at:]):
        return ("it uses shell expansion or escapes (`$`, globs, braces, `~`, backslashes), so the hook can't "
                "tell what git receives; write every word out")
    g = call.globals
    k = 0
    while k < len(g):
        if g[k] == "-C" and k + 1 < len(g):
            k += 2
            continue
        if g[k] == "-c":
            key, _, value = (g[k + 1] if k + 1 < len(g) else "<key>=<value>").partition("=")
            return (f"`-c` changes git's config for this push, and `-C <path>` is the only global option "
                    f"allowed; if you need the setting, set it once with `git config {key} {value or 'true'}` "
                    "(settings that redirect pushes are refused), then push with the explicit "
                    "`refs/heads/B:refs/heads/B` form below")
        return f"the global option `{g[k]}` isn't allowed on a push (only `-C <path>` is)"
    if call.subcommand != "push":
        return f"`{call.subcommand}` isn't spelled `push`"
    positional = []
    for a in call.args:
        if a.startswith("-"):
            if a not in PUSH_OPTS:
                return f"the option `{a}` isn't allowed (no other options, clusters or abbreviations)"
        else:
            positional.append(a)
    if len(positional) < 2:
        return "it names no `<remote> <src>:<dst>`, so git picks the destination from config"
    for ref in positional[1:]:
        why = _refspec_violation(ref, protected)
        if why:
            return why
    return None


def _refspec_violation(ref, protected):
    if ref.startswith("+"):
        return f"`{ref}` forces the push (leading `+`)"
    if "*" in ref:
        return f"`{ref}` is a wildcard refspec"
    if ref.startswith("^"):
        return f"`{ref}` is a negative refspec"
    if ":" not in ref:
        return f"`{ref}` has no explicit `:<dst>`, so git picks the destination from config"
    src, _, dst = ref.rpartition(":")
    if not src:
        return f"`{ref}` has no source: it deletes a branch, or pushes every matching branch"
    if not dst:
        return f"`{ref}` has no destination"
    for name in {hostcli._branch_name(dst), hostcli._branch_name(dst.casefold())}:
        if name.casefold() in ("head", "@"):
            return f"`{ref}` pushes to `{name}`; name the task branch"
        if name.casefold() in protected:
            return f"`{ref}` pushes to `{name}`, a protected branch; that's for people, through a pull request"
    return None


# ---------------------------------------------------------------------------
# Config rules (PRD guardrails-push-verify R5-R8): an alias or include can turn another command into a
# push, and push options or refspecs in config change what a push does. The Bash side runs inside the
# push check, so it fails closed too.

# Keys that can turn a command into a push or change one, folded (git folds section and key names).
_PUSH_CONFIG_KEY = re.compile(r"(?:alias|include|includeif)\..+|push\.pushoption|remote\..+\.(?:push|mirror)"
                              r"|help\.autocorrect", re.S)
_PUSH_CONFIG_SECTION = re.compile(r"(?:alias|include|includeif|push|remote|help)(?:\..*)?", re.S)
CONFIG_ROUTE = ("Ordinary settings are fine, set once with `git config <key> <value>` (e.g. `git config "
                "push.negotiate true`); keys that can turn a command into a push or change one (alias.*, "
                "include.*, includeIf.*, push.pushOption, remote.<r>.push, remote.<r>.mirror, help.autocorrect) "
                "are refused.")
CONFIG_FILE_REASON = ("Git config file write denied: {what}. An alias, include or push option in git's config "
                      "files (.git/config, config.worktree, ~/.gitconfig, $XDG_CONFIG_HOME/git/config) would get "
                      "around the push rules; reading them is fine. " + CONFIG_ROUTE + " " + PUSH_FORM)
# Writers whose arguments are checked (beside output redirects): copiers write their last argument (or
# into it, or into a -t directory), the others any argument; sed and perl only with -i, dd its of=.
_COPIERS = frozenset({"cp", "mv", "ln", "install", "rsync"})
_ARG_WRITERS = frozenset({"tee", "truncate", "patch", "ed", "dd", "sed", "perl"})
# Code that writes files (a write-mode open(), write_text, os.O_* flags): every path it mentions counts.
_CODE_WRITER = re.compile(r"""\bopen\(.*['"][rwxabt+<>]*[wax+>][rwxabt+<>]*['"]|\bwrite_(text|bytes)\b"""
                          r"|\bO_(WRONLY|RDWR|CREAT|TRUNC|APPEND)\b", re.S)
_PATH_MENTION = re.compile(r"[^\s'\"`;&|()<>=,]+")
_CD_GIT = re.compile(r"\b(?:cd|pushd)\s+[^;&|\n]*\.git\b")
# Where git's config files are, for a target the shell builds (a glob or `$`): it's denied when it could
# name one of these, matched as a whole path or as the end of one.
_CONFIG_PATHS = ("/r/.git/config", "/r/.git/config.worktree", "/r/.git/worktrees/w/config.worktree",
                 "/r/w.git/config", "/r/.git", "/h/.gitconfig", "/etc/gitconfig", "/h/.config/git/config")
_GLOB = set("*?[")
_DECLARERS = frozenset({"export", "declare", "typeset", "local", "readonly", "read"})
# `git --list-cmds=builtins` from git 2.43. The hook runs no git, so this is a snapshot.
GIT_BUILTINS = frozenset("""
add am annotate apply archive bisect blame branch bugreport bundle cat-file check-attr check-ignore
check-mailmap check-ref-format checkout checkout--worker checkout-index cherry cherry-pick clean clone
column commit commit-graph commit-tree config count-objects credential credential-cache
credential-cache--daemon credential-store describe diagnose diff diff-files diff-index diff-tree difftool
fast-export fast-import fetch fetch-pack fmt-merge-msg for-each-ref for-each-repo format-patch fsck
fsck-objects fsmonitor--daemon gc get-tar-commit-id grep hash-object help hook index-pack init init-db
interpret-trailers log ls-files ls-remote ls-tree mailinfo mailsplit maintenance merge merge-base
merge-file merge-index merge-ours merge-recursive merge-recursive-ours merge-recursive-theirs
merge-subtree merge-tree mktag mktree multi-pack-index mv name-rev notes pack-objects pack-redundant
pack-refs patch-id pickaxe prune prune-packed pull push range-diff read-tree rebase receive-pack reflog
remote remote-ext remote-fd repack replace rerere reset restore rev-list rev-parse revert rm send-pack
shortlog show show-branch show-index show-ref sparse-checkout stage stash status stripspace
submodule--helper switch symbolic-ref tag unpack-file unpack-objects update-index update-ref
update-server-info upload-archive upload-archive--writer upload-pack var verify-commit verify-pack
verify-tag version whatchanged worktree write-tree
""".split())
_SHELL_BUILT = set("$`*?[{")
# `git config`'s options: verbs, flags, and options that take the next word (or `=<value>`) as a value.
_CONFIG_READS = frozenset({"--get", "--get-all", "--get-regexp", "--get-urlmatch", "--get-color", "--get-colorbool",
                           "-l", "--list", "--unset", "--unset-all", "--remove-section"})
_CONFIG_WRITES = frozenset({"--add", "--replace-all", "--rename-section"})
_CONFIG_EDITS = frozenset({"-e", "--edit"})
_CONFIG_SUBCOMMANDS = {"get": "read", "list": "read", "unset": "read", "remove-section": "read",
                       "set": "write", "rename-section": "write", "edit": "edit"}
_CONFIG_FLAGS = frozenset({"--global", "--system", "--local", "--worktree", "--bool", "--int", "--bool-or-int",
                           "--bool-or-str", "--path", "--expiry-date", "--no-type", "-z", "--null", "--name-only",
                           "--show-origin", "--show-scope", "--includes", "--no-includes", "--fixed-value",
                           "--all", "--append", "--regexp", "--show-names"})
_CONFIG_VALUED = frozenset({"-f", "--file", "--blob", "--type", "--default", "--comment", "--value", "--url"})


def _bare(text):
    """A word without quotes and backslashes: plain splitting leaves them in."""
    return re.sub(r"['\"\\]", "", text)


# git 2.43's global options without a value (GIT_VALUE_GLOBALS take one, also as `--opt=<value>`).
GIT_FLAG_GLOBALS = frozenset({"-v", "--version", "-h", "--help", "-p", "--paginate", "-P", "--no-pager",
                              "--bare", "--no-replace-objects", "--no-lazy-fetch", "--no-optional-locks",
                              "--literal-pathspecs", "--glob-pathspecs", "--noglob-pathspecs",
                              "--icase-pathspecs", "--html-path", "--man-path", "--info-path"})
_GLOBAL_EQ = tuple(f"{o}=" for o in GIT_VALUE_GLOBALS if o.startswith("--")) + ("--list-cmds=",)


def _unknown_global(globals_):
    """The first global option before git's subcommand the hook doesn't know, or None."""
    k = 0
    while k < len(globals_):
        g = globals_[k]
        if g in GIT_VALUE_GLOBALS:
            k += 2
            continue
        if g not in GIT_FLAG_GLOBALS and not g.startswith(_GLOBAL_EQ):
            return g
        k += 1
    return None


def _parse_or_plain(command):
    try:
        return _parse(command)
    except ValueError:
        return _scan_plain(command)


def _shell_writes_git_config(command, parsed):
    """R7 for Bash: whether an output redirect, a writer's target or a path in file-writing code could
    be a git config file."""
    targets = list(_redirect_targets(command)) + _writer_targets(parsed)
    if _CODE_WRITER.search(command):
        targets += _PATH_MENTION.findall(command)
    assigns = _assignments(command)
    return any(_names_git_config(t, command, assigns) for t in targets)


# Variables whose inherited value can name git's config (env vars don't persist between Bash calls, so
# any other variable is either assigned in the command or inherited).
_CONFIG_VARS = frozenset({"HOME", "XDG_CONFIG_HOME", "GIT_DIR", "GIT_COMMON_DIR"})
_INHERITED = "/v"  # stands for another inherited variable's value: taken not to name git's config itself
_VAR_REF = re.compile(r"\$\{([^}]*)\}?|\$\(|`|\$([A-Za-z_]\w*|[0-9@*#?$!-])")


def _assignments(command):
    """{name: [value, …]} for the variables a command assigns (`x=…`, export, declare, for … in …), with
    None for a value the hook can't know (a substitution, read, printf -v, mapfile)."""
    out = {}
    for m in re.finditer(r"(?<![\w$])([A-Za-z_]\w*)\+?=", command):
        rest = command[m.end():]
        value = None if re.match(r"""["']?(\$\(|`|\()""", rest) else _shell_word(command, m.end())
        if value is not None and ("$(" in value or "`" in value):
            value = None
        out.setdefault(m.group(1), []).append(value)
    for m in re.finditer(r"\bfor\s+([A-Za-z_]\w*)\s+in\s+([^;\n]*)", command):
        words = [_bare(w) for w in m.group(2).split()]
        out.setdefault(m.group(1), []).extend(None if "$(" in w or "`" in w else w for w in words)
    for m in re.finditer(r"\b(?:read|mapfile|readarray|printf\s+-v)\b([^;&|\n]*)", command):
        for name in re.findall(r"(?<![\w$-])[A-Za-z_]\w*", m.group(1)):
            out.setdefault(name, []).append(None)
    return out


def _expansions(target, assigns, depth=0):
    """The values a written path can take: `*` for what the hook can't know (a substitution, HOME-like
    variables, a value it can't read, an operator like ${x:-…}), an assigned variable's values, and
    _INHERITED for any other variable."""
    results, pos = [""], 0
    for m in _VAR_REF.finditer(target):
        if m.start() < pos:
            continue
        end = m.end()
        name = m.group(2) or (m.group(1) if m.group(1) is not None and re.fullmatch(r"\w+", m.group(1)) else None)
        if m.group(0) in ("$(", "`"):
            close = target.find(")" if m.group(0) == "$(" else "`", end)
            end = len(target) if close < 0 else close + 1
            alts = ["*"]
        elif name is None:
            alts = ["*"]
        elif name in _CONFIG_VARS:
            alts = ["*"]
        elif name in assigns:
            values = assigns[name]
            alts = (["*"] if depth >= 3 or None in values
                    else [x for v in values for x in _expansions(v, assigns, depth + 1)])
        else:
            alts = [_INHERITED]
        results = [r + target[pos:m.start()] + a for r in results for a in alts][:64]
        pos = end
    return [r + target[pos:] for r in results]


def _writer_targets(parsed):
    out = []
    for words in parsed.commands:
        texts = [_bare(w.text) for w in words]
        for k, t in enumerate(texts):
            name = _cmdname(t)
            args = texts[k + 1:]
            positional = [a for a in args if a and not a.startswith("-")]
            if name in _COPIERS and positional:
                into = any(a.startswith("--target") or re.fullmatch(r"-[A-Za-z]*t\w*", a) for a in args)
                dests = positional if into else positional[-1:]
                out += dests + [f"{d}/{Path(s).name}" for d in dests for s in positional if s != d]
            elif name == "dd":
                out += [a[3:] for a in args if a.startswith("of=")]
            elif name in ("sed", "perl"):
                if any(re.fullmatch(r"-\w*i.*|--in-place.*", a) for a in args):
                    out += positional
            elif name in _ARG_WRITERS:
                out += positional
    return out


def _names_git_config(target, command, assigns):
    """Whether a written path is (or, when the shell builds it, could be) a git config file."""
    if not target:
        return False
    candidates = _expansions(target, assigns) if ("$" in target or "`" in target) else [target]
    return any(_could_be_config(c, command) for c in candidates)


def _could_be_config(target, command):
    braced = None
    while braced != target:  # {a,b}: any of them, so a wildcard
        braced, target = target, re.sub(r"\{[^{}]*\}", "*", target)
    if _GLOB & set(target):
        pattern = re.sub(r"^~", "*", target).casefold()
        return any(fnmatch.fnmatchcase(p, pattern) or fnmatch.fnmatchcase(p, "*/" + pattern.lstrip("/"))
                   for p in _CONFIG_PATHS)
    if _git_config_file(Path(os.path.expanduser(target))):
        return True
    # `cd .git && … > config`: a bare name in a command that changes into a git directory.
    return "/" not in target and target.casefold() in ("config", "config.worktree") and bool(
        _CD_GIT.search(_unquoted(command)))


def _sets_git_config_env(command, parsed):
    """Whether a command assigns or exports a GIT_CONFIG* variable: inline, after env, with export or
    declare, or with ${GIT_CONFIG…:=…}. Naming one in text (a grep, a message) doesn't count."""
    if re.search(r"\$\{GIT_CONFIG\w*:?=", command):
        return True
    for words in parsed.commands:
        texts = [_bare(w.text) for w in words]
        declares = any(_cmdname(t) in _DECLARERS for t in texts) or ("printf" in texts and "-v" in texts)
        for t in texts:
            if re.match(r"GIT_CONFIG\w*\+?=", t) or (declares and re.fullmatch(r"GIT_CONFIG\w*", t)):
                return True
    return False


def _config_violation(command, parsed, calls):
    """R5-R7 for a Bash command, with every git invocation in it (in any position): why it writes a git
    config file, sets a push-changing key through -c, --config-env or `git config`, or sets GIT_CONFIG*,
    or None. A git word in argument position (after an unknown command) denies only a protected key."""
    if _shell_writes_git_config(command, parsed):
        return CONFIG_FILE_REASON.format(what="this command writes what looks like a git config file")
    for call in calls:
        strict = _position(call) != "argument"
        why = _override_violation(call, strict)
        if why:
            return f"Config override denied: {why}. {CONFIG_ROUTE} {PUSH_FORM}"
        if (call.subcommand or "").casefold() == "config":
            why = _config_write_violation(call, strict)
            if why:
                return (f"Config write denied: {why}. Reads (`--get`, `--get-all`, `--list`) and removals "
                        f"(`--unset`, `--unset-all`) are fine. {CONFIG_ROUTE} {PUSH_FORM}")
    if calls and _sets_git_config_env(command, parsed):
        return ("Config override denied: this command assigns or exports a `GIT_CONFIG*` variable "
                "with git in it; git reads those as config, which can add an alias, include or push option. "
                f"Run git without them. {CONFIG_ROUTE} {PUSH_FORM}")
    return None


def _override_violation(call, strict):
    """R5: a `-c <key>=<value>` or `--config-env[=]<key>=<envvar>` before git's subcommand that sets a
    protected key, or (strict) whose key the shell builds."""
    words = call.words
    end = call.sub_at if call.sub_at is not None else len(words)
    k = call.at + 1
    while k < end:
        t = _bare(words[k].text)
        if t in ("-c", "--config-env") and k + 1 < end:
            opt, value = t, _bare(words[k + 1].text)
            k += 2
        elif t.startswith("--config-env="):
            opt, value = "--config-env", t[len("--config-env="):]
            k += 1
        else:
            k += 1
            continue
        key = value.partition("=")[0]
        if _PUSH_CONFIG_KEY.fullmatch(key.casefold()):
            return (f"`{opt} {key.casefold()}` sets `{key.casefold()}` for this git command, which can turn it "
                    "into a push (an alias or include) or change one")
        if strict and _SHELL_BUILT & set(key):
            return (f"the key in `{opt} {value}` is built by the shell, so the hook can't tell whether it sets an "
                    "alias, include or push option; write the key out")
    return None


def _config_write_violation(call, strict):
    """R6: why a `git config` invocation writes a protected key, or None. Reads and removals are allowed.
    Strict (git runs as a command) also denies an edit, an option the hook doesn't know, a key the
    shell builds and a write whose key can't be found."""
    words = call.words[call.sub_at + 1:]
    kinds, positional, unknown, k = set(), [], None, 0
    while k < len(words):
        w = words[k]
        t = _bare(w.text)
        k += 1
        if t == "--":
            positional.extend(words[k:])
            break
        if t.startswith("-") and len(t) > 1:
            name = t.split("=", 1)[0] if t.startswith("--") else t
            if name in _CONFIG_VALUED:
                k += 0 if "=" in t else 1
            elif t.startswith("-f") and not t.startswith("--"):
                pass  # -f<path>
            elif name in _CONFIG_READS:
                kinds.add("read")
            elif name in _CONFIG_WRITES:
                kinds.add("rename" if name == "--rename-section" else "write")
            elif name in _CONFIG_EDITS:
                kinds.add("edit")
            elif name not in _CONFIG_FLAGS:
                unknown = unknown or t
            continue
        if not positional and not kinds and t in _CONFIG_SUBCOMMANDS:
            kinds.add("rename" if t == "rename-section" else _CONFIG_SUBCOMMANDS[t])
            continue
        positional.append(w)
    if kinds == {"read"} or (not kinds and len(positional) <= 1 and not unknown):
        return None  # a read (`git config <key>` too), a removal, or nothing (`git config` prints usage)
    keys = [_bare(w.text) for w in positional]
    for key in keys:
        folded = key.casefold()
        if _PUSH_CONFIG_KEY.fullmatch(folded) or ("rename" in kinds and _PUSH_CONFIG_SECTION.fullmatch(folded)):
            return f"this `git config` write sets `{folded}`, which can turn a command into a push or change one"
    if not strict:
        return None
    if "edit" in kinds:
        return "`git config` edit opens git's config in an editor, where any key can be set"
    if unknown:
        return (f"this `git config` write uses `{unknown}`, an option the hook doesn't know (it takes no "
                "abbreviations), so it can't tell which key is set")
    if not keys:
        return "the hook can't find the key this `git config` write sets"
    if any(_SHELL_BUILT & set(key) for key in keys[:2 if "rename" in kinds else 1]):
        return (f"this `git config` write's key `{keys[0]}` is built by the shell, so the hook can't tell "
                "which key is set; write it out")
    return None


def _git_config_file(path):
    """R7: whether an edited path is a git config file: .gitconfig or gitconfig anywhere, config.worktree,
    a `config` under a `.git` directory, in a `*.git` directory or in a `git` directory (the XDG file,
    wherever XDG_CONFIG_HOME points), or a `.git` file (it names the git directory)."""
    name = path.name.casefold()
    if name in (".gitconfig", "gitconfig", "config.worktree", ".git"):
        return True
    if name != "config":
        return False
    parent = path.parent.name.casefold()
    return parent in ("git", ".git") or parent.endswith(".git") or any(
        p.name.casefold() == ".git" for p in path.parents)


def _unquoted(command):
    """The command without line continuations, quotes and backslashes, folded: where to look for `git`."""
    return re.sub(r"['\"\\]", "", command.replace("\\\n", "")).casefold()


def _raw_words(command):
    """R4's words: drop line continuations, delete quotes and backslashes, split on whitespace and
    `;&|()<>{}$=` and the backtick. Each is (text, start, end), with its span in the original command."""
    out, cur = [], []
    skip = {j for i in range(len(command)) if command.startswith("\\\n", i) for j in (i, i + 1)}
    for i, ch in enumerate(command):
        if i in skip or ch in "'\"\\":
            continue
        if ch.isspace() or ch in _RAW_SPLIT:
            if cur:
                out.append(("".join(c for _, c in cur), cur[0][0], cur[-1][0] + 1))
            cur = []
        else:
            cur.append((i, ch))
    if cur:
        out.append(("".join(c for _, c in cur), cur[0][0], cur[-1][0] + 1))
    return out


def _message_words(call):
    """The -m/--message values of a `git commit` or `git tag` (also -m<msg>, --message=<msg>, -am <msg>)."""
    words, k, out = call.words, call.sub_at + 1, []
    while k < len(words):
        t = words[k].text
        if t == "--":
            break
        if t in ("-m", "--message") or re.fullmatch(r"-[A-Za-z]*m", t):
            if k + 1 < len(words):
                out.append(words[k + 1])
            k += 2
            continue
        if t.startswith("--message=") or re.match(r"-[A-Za-z]*m.", t):
            out.append(words[k])
        k += 1
    return out


def _lone_message_command(command, parsed, call):
    """Whether the whole command is one `git [-C <path>]… commit|tag|merge …`: one simple command, git
    first, no pipe, substitution or here-document. Only then is a -m message exempt."""
    g = call.globals
    return (not parsed.plain and len(parsed.commands) == 1 and call.at == 0
            and not any(t in command for t in ("$(", "`", "<(", ">(", "<<"))
            and len(g) % 2 == 0 and all(g[k] == "-C" for k in range(0, len(g), 2)))


def _unaccounted_push(command, parsed, calls, reentry):
    """R4: the text around the first suspect `push` word that is neither a checked push's subcommand nor
    inside a literal -m/--message value of a lone `git commit`, `git tag` or `git merge`; None if there's
    none. A push word is suspect after the first `git` word, in the same simple command as a `git` word
    (in either order), or anywhere once the command can re-read text as code. `calls` are the
    invocations where git is a command."""
    words = _raw_words(command)
    # A word ending in `git` counts, so `env -S"git …"` and `-Sgit` aren't missed.
    gits = [k for k, w in enumerate(words) if _cmdname(w[0]).casefold().endswith(("git", "git.exe"))]
    if not gits:
        return None
    segments = [(ws[0].start, ws[-1].end) for ws in parsed.commands]
    git_segments = {seg for seg in segments for k in gits if seg[0] <= words[k][1] and words[k][2] <= seg[1]}

    def suspect(k):
        _, a, b = words[k]
        return reentry or k > gits[0] or any(x <= a and b <= y for x, y in git_segments)

    pushes = [w for k, w in enumerate(words) if w[0].casefold() == "push" and suspect(k)]
    spans = []
    for c in calls:
        if c.sub_at is None:
            continue
        if c.subcommand.casefold() == "push":
            spans.append(c.words[c.sub_at])
        elif c.subcommand in ("commit", "tag", "merge") and _lone_message_command(command, parsed, c):
            spans.extend(w for w in _message_words(c) if w.literal)
    for _, a, b in pushes:
        if not any(s.start <= a and b <= s.end for s in spans):
            text = " ".join(command[max(0, a - 30):b + 30].split()).replace("`", "'")
            return text if len(text) <= 80 else text[:77] + "..."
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

    # git's config files (R7): an alias or push option there gets around the push rules.
    if _git_config_file(path):
        return deny(CONFIG_FILE_REASON.format(what=f"`{path}` is a git config file"))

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
