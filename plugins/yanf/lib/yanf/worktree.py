"""Task worktrees: one git worktree per task, at .yanf/worktrees/<T-NNN>.

The control checkout (where yanf.toml lives) keeps the lifecycle state;
implementers change code only inside their task's worktree, on the task's
branch. Running `yanf` inside a worktree reads and writes the control
checkout's state (see config.find_root).
"""

import os
import re
import shlex
import subprocess
from pathlib import Path

from .errors import YanfFail


def _git(cwd, *args, check=True, text=True):
    p = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=text, timeout=120)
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


def branch_files(config, task, base):
    """The files the task's branch changed since it left `base`, read from the control checkout.

    A list of paths, empty when nothing changed; a rename lists both paths. None only
    when the task has no branch or the branch doesn't exist (branch_tip's `no-branch`).
    Raises YanfFail `git` for anything else: a base that isn't a plain branch name or
    doesn't exist, or git failing, missing or timing out.
    """
    try:
        sha = branch_tip(config.root, task.meta.get("branch"))
    except YanfFail as e:
        if e.code == "no-branch":
            return None
        raise
    if not valid_branch_name(base):
        raise YanfFail(f"{base!r} is not a valid base branch name", code="git")
    # The full ref, as create() checks it: a tag named like the base branch must not win.
    spec = f"refs/heads/{base}...{sha}"
    try:
        # Bytes, not text: a file name need not be valid UTF-8.
        p = _git(config.root, "diff", "--name-only", "-z", "--no-renames", spec, "--", check=False, text=False)
    except _GIT_UNAVAILABLE as e:
        raise YanfFail(f"git diff {spec} failed: {e}", code="git") from e
    if p.returncode != 0:
        err = (p.stderr or p.stdout or b"").decode("utf-8", "replace").strip()
        raise YanfFail(f"git diff {spec} failed: {err}", code="git")
    return [name.decode("utf-8", "surrogateescape") for name in (p.stdout or b"").split(b"\0") if name]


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


def _same(a, b):
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def _registered(root):
    """This repository's linked worktrees, as [(path, branch)], or None if git can't say.

    `branch` is the full ref (`refs/heads/x`), `""` when HEAD is detached. The first
    entry `git worktree list` prints is the main checkout and is left out.
    """
    try:
        p = _git(root, "worktree", "list", "--porcelain", check=False)
    except _GIT_UNAVAILABLE:
        return None
    if p.returncode != 0:
        return None
    found = []
    for line in p.stdout.splitlines():
        if line.startswith("worktree "):
            found.append([line[len("worktree "):], ""])
        elif line.startswith("branch ") and found:
            found[-1][1] = line[len("branch "):]
    return [tuple(entry) for entry in found[1:]]


def _repository_inside(path):
    """The first directory under `path` that is a worktree or a repository, relative to it, or None.

    A `.git` file or directory anywhere but at the top, or a bare repository (`HEAD`,
    `objects` and `refs` together). Symlinks aren't followed. Ignored directories are
    walked too: git's status says nothing about them. Raises OSError when a directory
    can't be read.
    """
    def unreadable(e):
        raise e

    top = str(path)
    for dirpath, dirnames, filenames in os.walk(top, onerror=unreadable):
        if dirpath == top:
            continue
        names = {*dirnames, *filenames}
        if ".git" in names or {"HEAD", "objects", "refs"} <= names:
            return os.path.relpath(dirpath, top)
    return None


def _caller_inside(path):
    """True when the directory the command was run from is `path` or under it."""
    try:
        here = Path(os.getcwd())
    except OSError:  # the caller's directory no longer exists
        return False
    return any(_same(d, path) for d in (here, *here.parents))


def _uncommitted(path):
    """True when `path` has uncommitted changes or untracked files, None if git can't say.

    Unlike is_clean, the answer doesn't depend on `status.showUntrackedFiles` or on a
    submodule's `ignore` setting.
    """
    try:
        p = _git(path, "status", "--porcelain", "--untracked-files=all", "--ignore-submodules=none", check=False)
    except _GIT_UNAVAILABLE:
        return None
    return p.stdout.strip() != "" if p.returncode == 0 else None


def remove(config, task):
    """Remove a task's worktree, unless that could delete work that is nowhere else. The branch is kept.

    Returns a note, or None when there is nothing at the task's path. The directory is
    kept, with a note saying why, when:

    1. it, or `.yanf/worktrees`, is a symlink;
    2. it isn't registered with this repository at that path, on the task's branch;
    3. another worktree or repository is inside it, ignored directories included;
    4. it has uncommitted changes or untracked files, or git can't say whether it has;
    5. the command was run from inside it.

    Never forced: when git itself refuses the removal, that is a YanfFail `git`.
    """
    path = config.worktree_for(task.ref)
    name = path.name
    if config.worktrees_dir.is_symlink():
        return f"kept {name}: {config.worktrees_dir} is a symlink"
    if path.is_symlink():
        return f"kept {name}: {path} is a symlink"
    if not path.exists():
        return None

    registered = _registered(config.root)
    if registered is None:
        return f"kept {name}: git couldn't say whether it is a worktree of this repository"
    mine = [branch for other, branch in registered if _same(other, path)]
    link = path / ".git"  # a linked worktree's is a file; without it git here answers for another checkout
    if not mine or link.is_symlink() or not link.is_file():
        return f"kept {name}: {path} is not a worktree of this repository"
    branch = task.meta.get("branch")
    if not branch or mine[0] != f"refs/heads/{branch}":
        on = mine[0].removeprefix("refs/heads/") if mine[0] else "a detached HEAD"
        return f"kept {name}: it is on {on}, not on the task's branch {branch}"

    real = Path(os.path.realpath(path))
    for other, _ in registered:
        inside = Path(os.path.realpath(other))
        # A registration whose directory is gone has nothing in it to lose.
        if inside != real and inside.is_relative_to(real) and os.path.lexists(inside):
            return f"kept {name}: another worktree is inside it ({inside.relative_to(real)})"
    try:
        nested = _repository_inside(path)
    except OSError as e:
        return f"kept {name}: couldn't read all of it ({e})"
    if nested:
        return f"kept {name}: another worktree or repository is inside it ({nested})"

    # Before the caller check: its note gives a command to run, which must not be offered for a dirty worktree.
    dirty = _uncommitted(path)
    if dirty is None:
        return f"kept {name}: git couldn't say whether it has uncommitted changes"
    if dirty:
        return f"kept {name}: it has uncommitted changes"
    # git checks again before it deletes; the setting makes that check count untracked files too.
    plain_remove = ["-c", "status.showUntrackedFiles=all", "worktree", "remove", str(path)]
    if _caller_inside(path):
        return (f"kept {name}: the command was run from inside it; "
                f"from the project root, run `{shlex.join(['git', *plain_remove])}`")
    _git(config.root, *plain_remove)
    return f"removed worktree {name} (branch {branch} kept)"
