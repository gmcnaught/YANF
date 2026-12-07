"""`yanf forge restack <task>`: after a task's pull request merged, bring its
dependents' branches up to date (design §7).

Run it for the task whose pull request merged (the parent). It:

1. refuses on local state first: no `pr`, a status other than `in-pr` or
   `done`, or a dependent's worktree that is dirty or on another branch;
2. runs preflight. The driver's native restack command (`gh stack sync`,
   `glab stack sync`: both rewrite branches) is never run. With native
   stacking, a driver that declares `restack_native_chained` (GitHub) gets
   the chained restack below, exactly as without native stacking; any other
   (GitLab) runs nothing and returns `needs-person` with that command. The
   result's `stacking` says which was detected (`native` or `chained`);
3. reads the parent's pull request from the host. Not merged: `not-merged`.
   The new base is the branch it merged into (`baseRefName` / target
   branch), which must be the base branch or the branch of a task the parent
   depends on; anything else is `needs-person` and nothing changes;
4. moves the parent to `done` (once: a rerun doesn't advance it again);
5. for each dependent pull request (`in-pr`, with `pr`), depth first. One the
   host says has merged too (the whole stack merged in one step) gets the
   parent's test from step 3: its own pull request, merged into the base
   branch or the branch of a task it depends on. It is then moved to `done`
   (row `status: "done"`; nothing is fetched, merged, pushed or retargeted
   for it) and its own dependents are restacked onto the same new base as it
   was, their pull requests based on that new base, on its branch or on the
   parent's branch. Merged anywhere else, or closed without merging:
   `needs-person`, and anything stacked on it is `skipped`. Otherwise: checks
   the host still has it open, on its own branch, based where expected; in
   the task's worktree (recreated on the existing branch if missing) fetches
   origin. A branch the host already rewrote is synced first (GitHub only,
   whatever stacking was detected: on merge GitHub rewrites each remaining
   branch of a native stack onto the new base): when the local branch and
   `origin/<branch>` have diverged, the local tip is a commit origin had (the
   sha of `refs/remotes/origin/<branch>` recorded before restack's first
   fetch, or the `commit` of the task's PASS verify report) and the worktree
   is clean (untracked files count), the branch and worktree are set to
   `origin/<branch>` (`git reset --hard`; checked, and put back if it didn't
   land), and the row gains `synced`, `synced_from` and `synced_to`. The
   steps below then run from that commit; when the host also retargeted,
   they do nothing and the row is `synced`. Then it
   fast-forwards a branch that is behind its remote (diverged without that
   match, or ahead by anything but plain merges of the base, or a person's
   resolution of a recorded conflict: `needs-person`; the diverged message
   names the local, recorded and origin shas), merges `origin/<new base>` with
   `git merge` (never a rebase; branch.<b>.mergeOptions cleared, and the
   result checked against `git merge-tree`), pushes through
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
    # What origin had for each dependent's branch as far as this checkout knows, read before anything
    # here fetches: worktrees share refs/remotes, so the first fetch moves every dependent's ref.
    recorded = _remote_tracking(repo, task)

    stacking = preflight(driver)["stacking"]
    if stacking == "native" and not driver.restack_native_chained:
        native = driver.native_restack.as_dict()
        why = "rewrites branches" if native["rewrites"] else "manages the stack itself"
        err = YanfFail(f"this project stacks natively: `{native['command']}` {why}, so YANF runs nothing; "
                       f"a person runs `{native['command']}`", code="needs-person", ref=task.ref)
        return _refused(task, pr, stacking, err, native=native)
    # From here on native and chained stacking run the same chained restack. The
    # driver's native restack command is never run.

    view = driver.view_pr(pr)
    if view["state"] != "merged":
        return _refused(task, pr, stacking, YanfFail(
            f"{task.ref}'s pull request is {view['state']}, not merged; nothing to restack",
            code="not-merged", ref=task.ref))
    _check_own_pr(view, task, branch)
    new_base = view.get("base")
    expected = _expected_bases(repo, task)
    if new_base not in expected:
        return _refused(task, pr, stacking, YanfFail(
            f"{task.ref} merged into {new_base!r}, which is neither the base branch nor the branch "
            f"of a task it depends on ({', '.join(sorted(expected))}); a person decides how to "
            "restack", code="needs-person", ref=task.ref))
    check_branch(new_base)

    advanced = False
    if task.status != "done":
        lifecycle.advance(repo, task.ref, "done")
        advanced = True

    run_ = _Restack(repo, driver, task, recorded)
    for child in _children(repo, task):
        run_.restack(child, onto=new_base, bases={branch, new_base})

    data = {"task": task.ref, "pr": pr, "stacking": stacking, "base": new_base, "advanced": advanced,
            "children": run_.rows}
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


def _refused(task, pr, stacking, err, **extra):
    """A refusal after preflight: a failed Result (exit 1) whose data says the stacking that was detected."""
    return Result(data={"task": task.ref, "pr": pr, "stacking": stacking, **extra}, errors=[err.as_dict()],
                  failed=True)


# -- the walk -------------------------------------------------------------------

class _Restack:
    def __init__(self, repo, driver, parent, recorded):
        self.repo = repo
        self.config = repo.config
        self.driver = driver
        self.parent = parent
        self.recorded = recorded  # {task ref: sha of refs/remotes/origin/<branch> before any fetch, or None}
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
            done = self._one(child, onto, bases, row)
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
            if done:  # child's pull request had merged too: what is stacked on it goes onto the same new base
                self.restack(grandchild, onto=onto, bases={onto, branch, self.parent.meta["branch"]})
            else:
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
        """Restack one dependent; True when its pull request had already merged and it was moved to `done`
        instead (nothing is fetched, merged, sent or retargeted for it)."""
        branch = child.meta["branch"]
        pr = child.meta["pr"]
        view = self.driver.view_pr(pr)
        if view["state"] == "merged":
            # The test `run` applies to the parent: its own pull request, merged where expected.
            _check_own_pr(view, child, branch)
            expected = _expected_bases(self.repo, child)
            if view.get("base") not in expected:
                raise YanfFail(f"{child.ref}'s pull request has already merged, into {view.get('base')!r}, which "
                               f"is neither the base branch nor the branch of a task it depends on "
                               f"({', '.join(sorted(expected))}); a person decides what happens to its branch and "
                               "anything stacked on it", code="needs-person", ref=child.ref)
            lifecycle.advance(self.repo, child.ref, "done")
            row["status"] = "done"
            return True
        if view["state"] != "open":
            raise YanfFail(f"{child.ref}'s pull request was closed without merging; a person decides what happens "
                           f"to its branch and anything stacked on it", code="needs-person", ref=child.ref)
        _check_own_pr(view, child, branch)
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
        recorded = self.recorded.get(child.ref)
        local, remote = _rev(path, "HEAD"), _rev(path, remote_ref)
        if self._sync(child, path, local, remote, recorded, row):
            local = remote
        _catch_up(path, child, remote_ref, onto_ref, local, remote, resolving=_note_path(child).is_file(),
                  recorded=recorded)

        if not _is_ancestor(path, onto_ref, "HEAD"):
            message = f"Merge origin/{onto} into {branch} (yanf forge restack {self.parent.ref})"
            files = _merge(path, child, onto_ref, message)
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
        synced = {"synced": True} if row.get("synced") else {}
        row["status"] = "restacked" if row["pushed"] or row["retargeted"] else "synced" if synced else "up-to-date"
        log.record(self.config, "restack", ref=child.ref, parent=self.parent.ref, onto=onto, result=row["status"],
                   merged=row["merged"], pushed=row["pushed"], retargeted=row["retargeted"], **synced)
        return False

    def _sync(self, child, path, local, remote, recorded, row):
        """Set the branch and its worktree to origin/<branch> (`remote`) when the host rewrote it under a
        local tip (`local`, the worktree's HEAD) origin already had; True when it did. GitHub only. All of
        these must hold, else nothing happens here and `_catch_up` decides: local and origin have
        diverged (neither is an ancestor of the other); the local tip is `recorded` (the remote-tracking
        ref before this run's first fetch) or the task's verified commit (what `forge open` sent), so
        every local commit was on origin; and the worktree is clean, untracked files included, so the
        reset can discard nothing.

        Afterwards HEAD must be exactly origin's sha and the worktree clean. If not, it is put back to
        the old tip and checked again; either way that is `needs-person` naming the worktree, and the
        message says so when it couldn't be put back."""
        if self.driver.name != "github":
            return False
        if local is None or remote is None or local == remote:
            return False
        if local not in (recorded, lifecycle.verified_commit(self.repo, child)):
            return False
        if _is_ancestor(path, local, remote) or _is_ancestor(path, remote, local):
            return False
        if not worktree.is_clean_strict(path):
            return False
        branch = child.meta["branch"]
        r = _reset(path, remote)
        if r.code == 0 and _level(path, remote):
            row.update(synced=True, synced_from=local, synced_to=remote)
            return True
        what = (f"setting {branch} to origin/{branch} ({remote[:12]}) in {path} "
                + ("didn't land on it" if r.code == 0 else f"failed: {(r.stderr or r.stdout).strip()[:300]}"))
        if not _level(path, local):
            _reset(path, local)
        if _level(path, local):
            raise YanfFail(f"{what}; the branch was put back to {local[:12]} and nothing was sent. A person checks "
                           f"the worktree {path}", code="needs-person", ref=child.ref)
        raise YanfFail(f"{what}, and the branch couldn't be put back to {local[:12]}, where it was; a person "
                       f"checks the worktree {path}", code="needs-person", ref=child.ref)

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


def _descendants(repo, task, seen=None):
    seen = set() if seen is None else seen
    for c in _children(repo, task):
        if c.ref not in seen:
            seen.add(c.ref)
            yield c
            yield from _descendants(repo, c, seen)


def _check_worktrees(repo, task):
    """Refuse before any host call when a dependent's worktree is dirty or on another branch."""
    for t in _descendants(repo, task):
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


def _remote_tracking(repo, task):
    """{task ref: sha of refs/remotes/origin/<branch>, or None when there is no such ref} for every
    dependent restack may touch, read in the control checkout (linked worktrees share refs/remotes)
    with one git call."""
    tasks = list(_descendants(repo, task))
    if not tasks:
        return {}
    out = _git(repo.config.root, "for-each-ref", "--format=%(refname)%00%(objectname)", "refs/remotes/origin").stdout
    shas = dict(line.split("\0", 1) for line in out.splitlines() if "\0" in line)
    return {t.ref: shas.get(f"refs/remotes/origin/{t.meta['branch']}") or None for t in tasks}


def _check_own_pr(view, task, branch):
    """The pull request is the task's own: its head is the task's branch, in
    this repository. A fork, or a host that doesn't say (`cross_repo` None or
    missing), is for a person: a fork's same-named branch isn't ours."""
    if view.get("head") != branch:
        raise YanfFail(f"{task.ref}'s pull request is for {view.get('head')!r}, not its branch {branch!r}; "
                       "a person checks `pr`", code="needs-person", ref=task.ref)
    cross = view.get("cross_repo")
    if cross is not False:
        where = f"from the fork {view.get('head_repo') or '(unknown)'}" if cross is True else \
            "from a repository the host didn't report"
        raise YanfFail(f"{task.ref}'s pull request comes {where}, not this repository; a person checks `pr`",
                       code="needs-person", ref=task.ref)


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


def _pin(branch):
    """`git -c` arguments that clear branch.<b>.mergeOptions, which would
    otherwise add options such as --no-commit, --squash or -s ours to our merges."""
    return ("-c", f"branch.{branch}.mergeOptions=")


def _parents(cwd, commit):
    return _git(cwd, "rev-list", "--parents", "-n", "1", commit).stdout.split()[1:]


def _tree_of(cwd, commit):
    return _git(cwd, "rev-parse", f"{commit}^{{tree}}").stdout.strip()


def _expected_tree(cwd, a, b):
    """(tree, clean): what a plain merge of a and b gives, computed without
    touching the worktree."""
    tree, conflicted = _plain_result(cwd, a, b)
    return tree, not conflicted


def _plain_result(cwd, a, b):
    """(tree, conflicted paths) of a plain merge of a and b, from git itself
    (`git merge-tree`); the tree holds conflict markers where it conflicts."""
    r = hostcli.run(["git", "merge-tree", "--write-tree", "--no-messages", "--name-only", "-z", a, b],
                    cwd=str(cwd))
    out = [f for f in (r.stdout or "").split("\0") if f]
    if r.code not in (0, 1) or not out or (r.code == 1) != (len(out) > 1):
        raise YanfFail(f"git merge-tree failed: {(r.stderr or r.stdout).strip()[:500]}", code="git")
    return out[0], set(out[1:])


def _changed_paths(cwd, tree_a, tree_b):
    r = _git(cwd, "diff-tree", "-r", "--no-renames", "--name-only", "-z", tree_a, tree_b)
    return {f for f in r.stdout.split("\0") if f}


def _undo(path, before):
    """Put the worktree back at `before` after a merge of ours that failed or
    came out wrong. The worktree was clean before the merge, so this discards
    only what the merge did."""
    if _rev(path, "MERGE_HEAD") is not None:
        hostcli.run(["git", "merge", "--abort"], cwd=str(path))
    if _rev(path, "HEAD") != before or not worktree.is_clean(path):
        hostcli.run(["git", "reset", "-q", "--hard", before], cwd=str(path))
    if _rev(path, "HEAD") != before or _rev(path, "MERGE_HEAD") is not None or not worktree.is_clean(path):
        raise YanfFail(f"the merge in {path} couldn't be undone; a person checks the worktree", code="needs-person")


def _reset(path, sha):
    """`git reset --hard <sha>` in a worktree: its branch and files go to that commit."""
    return hostcli.run(["git", "reset", "-q", "--hard", sha], cwd=str(path))


def _level(path, sha):
    """True when the worktree's HEAD is exactly `sha` and it is clean (untracked files count). False
    when git can't say."""
    try:
        return _rev(path, "HEAD") == sha and worktree.is_clean_strict(path)
    except YanfFail:
        return False


def _catch_up(path, task, remote_ref, onto_ref, local, remote, resolving=False, recorded=None):
    """Bring the local branch (at `local`) level with its remote (at `remote`,
    None when origin has no such branch). Behind: fast-forward.
    Ahead: only by merges of origin/<onto> that a plain merge would give (an
    earlier restack's), or, while a restack conflict is open (`resolving`), by
    a person's resolution of a conflicted one. Anything else, or diverged, is
    for a person. `recorded` (the remote-tracking ref before this run's first
    fetch) is only named in the diverged message."""
    branch = task.meta["branch"]
    if remote is None:
        raise YanfFail(f"{branch} isn't on origin", code="needs-person", ref=task.ref)
    if local == remote:
        return
    if _is_ancestor(path, local, remote):
        if not worktree.is_clean(path):  # so _undo's reset can only discard the fast-forward
            raise YanfFail(f"{task.ref}'s worktree {path} has uncommitted changes; commit or stash them first",
                           code="dirty", ref=task.ref)
        _git(path, *_pin(branch), "merge", "--ff-only", remote_ref)
        if _rev(path, "HEAD") != remote:
            _undo(path, local)
            raise YanfFail(f"fast-forwarding {branch} to origin/{branch} didn't land on it; a person checks the "
                           "branch", code="needs-person", ref=task.ref)
        return
    if not _is_ancestor(path, remote, local):
        raise YanfFail(f"{branch} has diverged from origin/{branch}: local is at {local[:12]}, origin/{branch} "
                       f"was at {recorded[:12] if recorded else 'no commit'} before this fetch and is at "
                       f"{remote[:12]} now; a person reconciles them, then reruns",
                       code="needs-person", ref=task.ref)
    for commit in _git(path, "rev-list", "HEAD", f"^{remote_ref}", f"^{onto_ref}").stdout.split():
        why = _local_commit_problem(path, commit, onto_ref, resolving)
        if why:
            raise YanfFail(f"{branch} has a local commit {commit[:12]} that isn't on origin: {why}; push or drop "
                           "it, then rerun", code="needs-person", ref=task.ref)


def _local_commit_problem(path, commit, onto_ref, resolving):
    parents = _parents(path, commit)
    if len(parents) != 2:
        return "it isn't a merge"
    if not _is_ancestor(path, parents[1], onto_ref):
        return "it merges something that isn't on the base it is stacked on"
    tree, conflicted = _plain_result(path, *parents)
    if not conflicted:
        return None if tree == _tree_of(path, commit) else "it changes more than the merge itself"
    if not resolving:
        return "it resolves a conflict that no restack recorded (no restack.json)"
    # A person's resolution may differ from git's merge only in the paths git
    # says conflict (from merge-tree, not from restack.json, which anyone can write).
    extra = sorted(_changed_paths(path, tree, _tree_of(path, commit)) - conflicted)
    if extra:
        return "its conflict resolution also changes " + ", ".join(extra[:10]) + (" …" if len(extra) > 10 else "")
    return None


def _merge(path, task, onto_ref, message):
    """Merge onto_ref into the task's branch (a local git merge in its worktree,
    not a pull request merge). None when it merged; the conflicted files when
    it didn't (the merge is aborted and HEAD is where it was).

    The result must be exactly a plain merge: HEAD's parents are [before,
    onto], nothing is left in progress, the worktree is clean, and HEAD's tree
    is the one `git merge-tree` computes. Otherwise the merge is undone and a
    person is asked."""
    branch = task.meta["branch"]
    before = _rev(path, "HEAD")
    onto = _rev(path, onto_ref)
    if not worktree.is_clean(path):
        raise YanfFail(f"{task.ref}'s worktree has uncommitted changes", code="dirty", ref=task.ref)
    expected, clean = _expected_tree(path, before, onto)
    r = hostcli.run(["git", *_pin(branch), "merge", "--no-ff", "--no-edit", "--no-verify", "-m", message, onto_ref],
                    cwd=str(path))
    if r.code == 0:
        why = None
        if _parents(path, "HEAD") != [before, onto]:
            why = "it didn't make a merge commit of the branch and the base"
        elif _rev(path, "MERGE_HEAD") is not None or not worktree.is_clean(path):
            why = "it left the worktree mid-merge or changed"
        elif not clean:
            why = "git resolved conflicts on its own (rerere or a merge driver)"
        elif _tree_of(path, "HEAD") != expected:
            why = "its result isn't a plain merge of the two"
        if why is None:
            return None
        _undo(path, before)
        raise YanfFail(f"merging origin/{onto_ref.removeprefix('refs/remotes/origin/')} into {branch} came out "
                       f"wrong: {why}; it was undone and nothing was pushed. Check git config (merge options, "
                       "hooks, merge drivers)", code="needs-person", ref=task.ref)
    files = hostcli.run(["git", "diff", "--name-only", "--diff-filter=U"], cwd=str(path)).stdout.split("\n")
    files = [f for f in files if f.strip()]
    _undo(path, before)
    if not files:
        raise YanfFail(f"git merge failed: {(r.stderr or r.stdout).strip()[:500]}", code="git")
    return files
