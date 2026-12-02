"""Task worktrees: one git worktree per task, at .yanf/worktrees/<T-NNN>.

The control checkout (where yanf.toml lives) keeps the lifecycle state;
implementers change code only inside their task's worktree, on the task's
branch. Running `yanf` inside a worktree reads and writes the control
checkout's state (see config.find_root).
"""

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


def remove(config, task):
    """Remove a task's worktree if it has no uncommitted changes. The branch is kept."""
    path = config.worktree_for(task.ref)
    if not path.exists():
        return None
    if not is_clean(path):
        return f"kept {path.name}: it has uncommitted changes"
    _git(config.root, "worktree", "remove", str(path))
    return f"removed worktree {path.name} (branch {task.meta.get('branch')} kept)"
