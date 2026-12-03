"""Task worktrees: one git worktree per task, at .yanf/worktrees/<T-NNN>.

The control checkout (where yanf.toml lives) keeps the lifecycle state;
implementers change code only inside their task's worktree, on the task's
branch. Running `yanf` inside a worktree reads and writes the control
checkout's state (see config.find_root).
"""

import re
import subprocess

from .errors import YanfFail


def _git(cwd, *args, check=True):
    p = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=120)
    if check and p.returncode != 0:
        raise YanfFail(f"git {' '.join(args)} failed: {(p.stderr or p.stdout).strip()}", code="git")
    return p


def is_git_repo(path):
    try:
        return _git(path, "rev-parse", "--git-dir", check=False).returncode == 0
    except OSError:
        return False


def branch_exists(root, branch):
    return _git(root, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}", check=False).returncode == 0


def create(config, task, base):
    """Create (or reuse) the task's worktree on its branch. Returns the path."""
    root = config.root
    if not is_git_repo(root):
        raise YanfFail("task worktrees need a git repository; run `git init` first", code="no-git")
    path = config.worktree_for(task.ref)
    branch = task.meta.get("branch")
    if path.exists():
        current = _git(path, "branch", "--show-current", check=False).stdout.strip()
        if current != branch:
            raise YanfFail(f"{path} exists but is on {current!r}, not {branch!r}", code="worktree-mismatch",
                           ref=task.ref)
        return path, False
    config.worktrees_dir.mkdir(parents=True, exist_ok=True)
    if branch_exists(root, branch):
        _git(root, "worktree", "add", str(path), branch)
    else:
        if not branch_exists(root, base):
            raise YanfFail(f"base branch {base!r} doesn't exist locally", code="no-base", ref=task.ref)
        _git(root, "worktree", "add", "-b", branch, str(path), base)
    return path, True


def is_clean(path):
    return _git(path, "status", "--porcelain", check=False).stdout.strip() == ""


def is_git_project(config):
    """True when the project root is a git checkout (a worktree's `.git` is a file)."""
    return (config.root / ".git").exists()


# git can be missing (OSError) or hang past _git's timeout (SubprocessError).
_GIT_UNAVAILABLE = (OSError, subprocess.SubprocessError)


def head_sha(path):
    """The full sha of HEAD in `path`, or None (no commits yet, not a repo, git unavailable)."""
    try:
        p = _git(path, "rev-parse", "--verify", "-q", "HEAD", check=False)
    except _GIT_UNAVAILABLE:
        return None
    sha = p.stdout.strip()
    return sha if p.returncode == 0 and sha else None


_SHA = re.compile(r"[0-9a-f]{40}([0-9a-f]{24})?")
# Characters git's check-ref-format forbids anywhere in a ref name.
_REF_FORBIDDEN = re.compile(r"[\x00-\x20\x7f~^:?*\[\\]|\.\.|@\{")


def valid_branch_name(name):
    """True when `name` is a plain branch name: git check-ref-format --branch, in Python.

    Revision syntax (`x~1`, `x^`, `x@{1}`, `a..b`, `x:y`) never passes, so a name
    can only ever mean the tip of refs/heads/<name>.
    """
    if not isinstance(name, str) or not name or name in ("@", "HEAD") or name.startswith("-"):
        return False
    if _REF_FORBIDDEN.search(name) or name.endswith(".") or name.startswith("/") or name.endswith("/"):
        return False
    for part in name.split("/"):
        if not part or part.startswith(".") or part.endswith(".lock"):
            return False
    return True


def branch_tip(root, branch):
    """The full sha of `refs/heads/<branch>` in `root`.

    Raises YanfFail `no-branch` when the branch doesn't exist or its name isn't a
    plain branch name, and `git` when git itself fails (missing, timed out, an
    error message, or output that isn't a sha).
    """
    if not branch:
        raise YanfFail("the task has no branch", code="no-branch")
    if not valid_branch_name(branch):
        raise YanfFail(f"{branch!r} is not a valid branch name; the task's `branch:` must name a branch, "
                       "with no revision syntax (~ ^ : @{ ..)", code="no-branch")
    ref = f"refs/heads/{branch}"
    try:
        p = _git(root, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}", check=False)
    except _GIT_UNAVAILABLE as e:
        raise YanfFail(f"git rev-parse {ref} failed: {e}", code="git") from e
    err = (p.stderr or "").strip()
    if p.returncode != 0:
        if err:
            raise YanfFail(f"git rev-parse {ref} failed: {err}", code="git")
        raise YanfFail(f"branch {branch!r} doesn't exist locally", code="no-branch")
    sha = (p.stdout or "").strip()
    if not _SHA.fullmatch(sha):
        raise YanfFail(f"git rev-parse {ref} gave {sha!r}, not a commit sha", code="git")
    return sha


def is_clean_strict(path):
    """Like is_clean, but raises YanfFail `git` when git can't say, instead of answering clean."""
    try:
        p = _git(path, "status", "--porcelain", check=False)
    except _GIT_UNAVAILABLE as e:
        raise YanfFail(f"git status in {path} failed: {e}", code="git") from e
    if p.returncode != 0:
        raise YanfFail(f"git status in {path} failed: {(p.stderr or p.stdout).strip()}", code="git")
    return p.stdout.strip() == ""


def tracked_changes(path):
    """`git status --porcelain` for tracked files only, or None if git can't say."""
    try:
        p = _git(path, "status", "--porcelain", "--untracked-files=no", check=False)
    except _GIT_UNAVAILABLE:
        return None
    return p.stdout if p.returncode == 0 else None


def head_state(path):
    """What is checked out in `path`: {"head", "branch", "clean"}.

    `branch` is None when HEAD is detached. Any field git can't answer is None.
    """
    head = head_sha(path)
    try:
        b = _git(path, "symbolic-ref", "--short", "-q", "HEAD", check=False)
        branch = b.stdout.strip() if b.returncode == 0 else ""
        s = _git(path, "status", "--porcelain", check=False)
        clean = s.stdout.strip() == "" if s.returncode == 0 else None
    except _GIT_UNAVAILABLE:
        return {"head": None, "branch": None, "clean": None}
    return {"head": head, "branch": branch or None, "clean": clean}


def remove(config, task):
    """Remove a task's worktree if it has no uncommitted changes. The branch is kept."""
    path = config.worktree_for(task.ref)
    if not path.exists():
        return None
    if not is_clean(path):
        return f"kept {path.name}: it has uncommitted changes"
    _git(config.root, "worktree", "remove", str(path))
    return f"removed worktree {path.name} (branch {task.meta.get('branch')} kept)"
