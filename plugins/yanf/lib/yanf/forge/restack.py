"""`yanf forge restack <task>`: after a task's pull request merged, bring its
dependents' branches up to date (design §7).

Run it for the task whose pull request merged (the parent). It:

1. refuses on local state first: no `pr`, a status other than `in-pr` or
   `done`, or a dependent's worktree that is dirty or on another branch;
2. runs preflight. With native stacking it runs nothing and returns
   `needs-person` with the driver's restack command (`gh stack sync`,
   `glab stack sync`: both rewrite branches);
3. reads the parent's pull request from the host. Not merged: `not-merged`.
   The new base is the branch it merged into (`baseRefName` / target
   branch), which must be the base branch or the branch of a task the parent
   depends on; anything else is `needs-person` and nothing changes;
4. moves the parent to `done` (once: a rerun doesn't advance it again);
5. for each dependent pull request (`in-pr`, with `pr`), depth first: checks
   the host still has it open, on its own branch, based where expected; in
   the task's worktree (recreated on the existing branch if missing) fetches
   origin, fast-forwards a branch that is behind its remote (diverged, or
   ahead by anything but merge commits: `needs-person`), merges
   `origin/<new base>` with `git merge` (never a rebase), pushes through
   `hostcli.push` (never forced) if the branch moved, and retargets the pull
   request only if the host hasn't already. Grandchildren keep their base
   (their parent's branch) and merge `origin/<parent branch>` after the
   parent was pushed.

On a conflict it collects the conflicted files, aborts the merge, writes
`updates/<T-NNN>/restack.json` (`{parent, base, files, at}`, shown by
`yanf inbox` as `restack-conflict`) and pushes nothing for that branch or
anything stacked on it. A successful restack of that task deletes the note.

Everything is re-read from git and the host on every run, so a rerun after a
conflict or a rejected push picks up where the last run stopped, without new
merges or pushes for branches already done.
"""

import json

from .. import hostcli, lifecycle, log, worktree
from ..errors import YanfFail
from ..output import Result
from ..util import now_iso
from . import preflight
from .base import check_branch

NOTE = "restack.json"


def run(repo, driver, task):
    config = repo.config
    pr = task.meta.get("pr")
    if not pr:
        raise YanfFail(f"{task.ref} has no pull request (`pr`); nothing to restack from", code="no-pr", ref=task.ref)
    if task.status not in ("in-pr", "done"):
        raise YanfFail(f"{task.ref} is {task.status}, not in-pr: restack runs after its pull request merged",
                       code="not-in-pr", ref=task.ref)
    branch = check_branch(task.meta.get("branch"))
    if not worktree.is_git_repo(config.root):
        raise YanfFail("restack needs the project's git repository", code="no-git")
    _check_worktrees(repo, task)

    check = preflight(driver)
    if check["stacking"] == "native":
        native = driver.native_restack.as_dict()
        why = "rewrites branches" if native["rewrites"] else "manages the stack itself"
        err = YanfFail(f"this project stacks natively: `{native['command']}` {why}, so YANF runs nothing; "
                       f"a person runs `{native['command']}`", code="needs-person", ref=task.ref)
        return Result(data={"task": task.ref, "pr": pr, "native": native}, errors=[err.as_dict()], failed=True)

    view = driver.view_pr(pr)
    if view["state"] != "merged":
        raise YanfFail(f"{task.ref}'s pull request is {view['state']}, not merged; nothing to restack",
                       code="not-merged", ref=task.ref)
    if view.get("head") and view["head"] != branch:
        raise YanfFail(f"{task.ref}'s pull request is for {view['head']!r}, not its branch {branch!r}; "
                       "a person checks `pr`", code="needs-person", ref=task.ref)
    new_base = view.get("base")
    expected = _expected_bases(repo, task)
    if new_base not in expected:
        raise YanfFail(f"{task.ref} merged into {new_base!r}, which is neither the base branch nor the branch "
                       f"of a task it depends on ({', '.join(sorted(expected))}); a person decides how to "
                       "restack", code="needs-person", ref=task.ref)
    check_branch(new_base)

    advanced = False
    if task.status != "done":
        lifecycle.advance(repo, task.ref, "done")
        advanced = True

    run_ = _Restack(repo, driver, task)
    for child in _children(repo, task):
        run_.restack(child, onto=new_base, bases={branch, new_base})

    data = {"task": task.ref, "pr": pr, "base": new_base, "advanced": advanced, "children": run_.rows}
    nxt = []
    if any(r["status"] == "conflict" for r in run_.rows):
        nxt.append(f"resolve the merge on each conflicted branch and commit it, then: yanf forge restack {task.ref}")

    def render(r):
        head = f"{task.ref}: merged into {new_base}" + (" · moved to done" if advanced else " · already done")
        lines = [head]
        for row in run_.rows:
            extra = ""
            if row.get("files"):
                extra = " (" + ", ".join(row["files"]) + ")"
            elif row.get("why"):
                extra = f" ({row['why']})"
            lines.append(f"  {row['task']} {row['branch']} onto {row['onto']}: {row['status']}{extra}")
        if not run_.rows:
            lines.append("  no dependent pull requests to restack")
        return "\n".join(lines)

    return Result(data=data, errors=run_.errors, next=nxt, render=render, failed=bool(run_.errors))


# -- the walk -------------------------------------------------------------------

class _Restack:
    def __init__(self, repo, driver, parent):
        self.repo = repo
        self.config = repo.config
        self.driver = driver
        self.parent = parent
        self.rows = []
        self.errors = []
        self.seen = set()

    def restack(self, child, onto, bases):
        if child.ref in self.seen:
            return
        self.seen.add(child.ref)
        branch = child.meta["branch"]
        row = {"task": child.ref, "branch": branch, "pr": child.meta["pr"], "onto": onto, "status": None,
               "merged": False, "pushed": False, "retargeted": False}
        self.rows.append(row)
        try:
            self._one(child, onto, bases, row)
        except YanfFail as e:
            if e.code == "restack-conflict":
                row["status"] = "conflict"
            else:
                row["status"] = "needs-person" if e.code == "needs-person" else "failed"
                row["why"] = e.message
            self.errors.append({**e.as_dict(), "ref": child.ref})
            self._skip_below(child)
            return
        for grandchild in _children(self.repo, child):
            self.restack(grandchild, onto=branch, bases={branch})

    def _skip_below(self, task):
        for c in _children(self.repo, task):
            if c.ref in self.seen:
                continue
            self.seen.add(c.ref)
            self.rows.append({"task": c.ref, "branch": c.meta["branch"], "pr": c.meta["pr"],
                              "onto": task.meta["branch"], "status": "skipped", "merged": False, "pushed": False,
                              "retargeted": False, "why": f"stacked on {task.ref}, which wasn't restacked"})
            self._skip_below(c)

    def _one(self, child, onto, bases, row):
        branch = child.meta["branch"]
        pr = child.meta["pr"]
        view = self.driver.view_pr(pr)
        if view["state"] != "open":
            how = "was closed without merging" if view["state"] == "closed" else "has already merged"
            raise YanfFail(f"{child.ref}'s pull request {how}; a person decides what happens to its branch "
                           f"and anything stacked on it", code="needs-person", ref=child.ref)
        if view.get("head") and view["head"] != branch:
            raise YanfFail(f"{child.ref}'s pull request is for {view['head']!r}, not its branch {branch!r}",
                           code="needs-person", ref=child.ref)
        if view.get("base") not in bases:
            raise YanfFail(f"{child.ref}'s pull request is based on {view.get('base')!r}, expected "
                           f"{' or '.join(sorted(bases))}; a person checks the stack", code="needs-person",
                           ref=child.ref)

        path = self._worktree(child)
        _git(path, "fetch", "origin")
        remote_ref = f"refs/remotes/origin/{branch}"
        onto_ref = f"refs/remotes/origin/{onto}"
        if _rev(path, onto_ref) is None:
            raise YanfFail(f"origin has no branch {onto!r} to merge into {branch}", code="needs-person",
                           ref=child.ref)
        _catch_up(path, child, remote_ref, onto_ref)

        if not _is_ancestor(path, onto_ref, "HEAD"):
            message = f"Merge origin/{onto} into {branch} (yanf forge restack {self.parent.ref})"
            files = _integrate(path, onto_ref, message)
            if files is not None:
                self._write_note(child, onto, files)
                row["files"] = files
                log.record(self.config, "restack", ref=child.ref, parent=self.parent.ref, onto=onto,
                           result="conflict", files=files)
                raise YanfFail(f"merging origin/{onto} into {branch} conflicts in {', '.join(files) or '?'}; "
                               f"the merge was aborted and nothing was pushed for {child.ref} or anything stacked "
                               f"on it", code="restack-conflict", ref=child.ref)
            row["merged"] = True

        if _rev(path, "HEAD") != _rev(path, remote_ref):
            r = hostcli.push(self.config, child, cwd=str(path))
            if r.code != 0:
                raise YanfFail(f"pushing {branch} was rejected: {(r.stderr or r.stdout).strip()[:500]}",
                               code="push-rejected", ref=child.ref)
            row["pushed"] = True
        if view.get("base") != onto:
            self.driver.retarget(pr, onto)
            row["retargeted"] = True

        note = _note_path(child)
        if note.exists():
            note.unlink()
        row["status"] = "restacked" if row["pushed"] or row["retargeted"] else "up-to-date"
        log.record(self.config, "restack", ref=child.ref, parent=self.parent.ref, onto=onto, result=row["status"],
                   merged=row["merged"], pushed=row["pushed"], retargeted=row["retargeted"])

    def _worktree(self, child):
        """The task's worktree; recreated on its existing branch (from origin if need be) when missing."""
        path = self.config.worktree_for(child.ref)
        if path.exists():
            return path
        branch = child.meta["branch"]
        root = str(self.config.root)
        if not worktree.branch_exists(self.config.root, branch):
            _git(root, "fetch", "origin")
            if _rev(root, f"refs/remotes/origin/{branch}") is None:
                raise YanfFail(f"{branch} is neither a local branch nor on origin", code="needs-person",
                               ref=child.ref)
            _git(root, "branch", "--no-track", branch, f"refs/remotes/origin/{branch}")
        path, _ = worktree.create(self.config, child, self.config.base_branch)
        return path

    def _write_note(self, child, onto, files):
        p = _note_path(child)
        p.parent.mkdir(parents=True, exist_ok=True)
        note = {"parent": self.parent.ref, "base": onto, "files": files, "at": now_iso()}
        p.write_text(json.dumps(note, indent=2) + "\n", encoding="utf-8")


# -- local state ----------------------------------------------------------------

def _deps(task):
    return {str(d) for d in task.meta.get("depends_on") or []}


def _children(repo, parent):
    """Open pull requests that depend on parent. A child that also depends on a
    sibling is left out here: it is restacked through that sibling."""
    kids = sorted((t for t in repo.all("task") if parent.ref in _deps(t) and t.status == "in-pr"
                   and t.meta.get("pr") and t.meta.get("branch")), key=lambda t: t.ref)
    refs = {k.ref for k in kids}
    return [k for k in kids if not (_deps(k) & (refs - {k.ref}))]


def _tree(repo, task, seen=None):
    seen = set() if seen is None else seen
    for c in _children(repo, task):
        if c.ref not in seen:
            seen.add(c.ref)
            yield c
            yield from _tree(repo, c, seen)


def _check_worktrees(repo, task):
    """Refuse before any host call when a dependent's worktree is dirty or on another branch."""
    for t in _tree(repo, task):
        check_branch(t.meta["branch"])
        path = repo.config.worktree_for(t.ref)
        if not path.exists():
            continue
        current = hostcli.run(["git", "branch", "--show-current"], cwd=str(path)).stdout.strip()
        if current != t.meta["branch"]:
            raise YanfFail(f"{path} is on {current!r}, not {t.meta['branch']!r}", code="worktree-mismatch",
                           ref=t.ref)
        if not worktree.is_clean(path):
            raise YanfFail(f"{t.ref}'s worktree {path} has uncommitted changes; commit or stash them first",
                           code="dirty", ref=t.ref)


def _expected_bases(repo, task):
    bases = {repo.config.base_branch}
    for d in _deps(task):
        dep = repo.find(d)
        if dep is not None and dep.meta.get("branch"):
            bases.add(dep.meta["branch"])
    return bases


def _note_path(task):
    return task.path.parent / "updates" / task.ref / NOTE


# -- git ------------------------------------------------------------------------

def _git(cwd, *args):
    r = hostcli.run(["git", *args], cwd=str(cwd))
    if r.code != 0:
        raise YanfFail(f"git {' '.join(args[:2])} failed: {(r.stderr or r.stdout).strip()[:500]}", code="git")
    return r


def _rev(cwd, ref):
    r = hostcli.run(["git", "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"], cwd=str(cwd))
    return r.stdout.strip() if r.code == 0 and r.stdout.strip() else None


def _is_ancestor(cwd, a, b):
    r = hostcli.run(["git", "merge-base", "--is-ancestor", a, b], cwd=str(cwd))
    if r.code not in (0, 1):
        raise YanfFail(f"git merge-base failed: {(r.stderr or r.stdout).strip()[:500]}", code="git")
    return r.code == 0


def _catch_up(path, task, remote_ref, onto_ref):
    """Bring the local branch level with its remote: fast-forward when behind;
    when ahead, only by merge commits (an earlier restack, or a person's
    conflict resolution); diverged is for a person."""
    branch = task.meta["branch"]
    remote = _rev(path, remote_ref)
    if remote is None:
        raise YanfFail(f"{branch} isn't on origin", code="needs-person", ref=task.ref)
    local = _rev(path, "HEAD")
    if local == remote:
        return
    if _is_ancestor(path, local, remote):
        _git(path, "merge", "--ff-only", remote_ref)
        return
    if _is_ancestor(path, remote, local):
        extra = _git(path, "rev-list", "--no-merges", "HEAD", f"^{remote_ref}", f"^{onto_ref}").stdout.split()
        if extra:
            raise YanfFail(f"{branch} has {len(extra)} local commit(s) that aren't on origin; push or drop them, "
                           "then rerun", code="needs-person", ref=task.ref)
        return
    raise YanfFail(f"{branch} has diverged from origin/{branch}; a person reconciles them, then reruns",
                   code="needs-person", ref=task.ref)


def _integrate(path, onto_ref, message):
    """Merge onto_ref into HEAD. None when it merged; the conflicted files when it
    didn't (the merge is aborted and HEAD is where it was)."""
    before = _rev(path, "HEAD")
    r = hostcli.run(["git", "merge", "--no-edit", "-m", message, onto_ref], cwd=str(path))
    if r.code == 0:
        return None
    files = hostcli.run(["git", "diff", "--name-only", "--diff-filter=U"], cwd=str(path)).stdout.split("\n")
    files = [f for f in files if f.strip()]
    if _rev(path, "MERGE_HEAD") is not None:
        hostcli.run(["git", "merge", "--abort"], cwd=str(path))
    if _rev(path, "HEAD") != before or _rev(path, "MERGE_HEAD") is not None or not worktree.is_clean(path):
        raise YanfFail(f"the merge in {path} couldn't be cleanly aborted; a person checks the worktree",
                       code="needs-person")
    if not files:
        raise YanfFail(f"git merge failed: {(r.stderr or r.stdout).strip()[:500]}", code="git")
    return files
