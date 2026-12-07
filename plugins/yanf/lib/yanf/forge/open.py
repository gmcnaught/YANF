"""`yanf forge open <task>`: push the task's branch and open its pull request.

The pull request is based on the task's stack base (`lifecycle.stack_base`),
titled `<T-NNN>: <title>`, with the `yanf packet` body. If one already exists
for the branch it is recorded instead. Then `pr` is written and the task
moves to `in-pr`.

Order, and what each step may run:

1. A PASS verify report (reads `.yanf/` only; no subprocess) -> `not-verified`.
   A task already `in-pr` with `pr` set returns it here, after a read-only
   preflight: no push, no write to the host.
2. A clean worktree (local `git status`) -> `dirty`.
3. The `in-pr` preconditions (`lifecycle._preconditions`: a local read-only
   `git diff` -> `risk-raised`, `gated`; the PASS report's `commit` (V) at the
   local tip -> `not-verified`, `no-branch`, `git`, before any host call; then
   origin's branch, read with `git ls-remote` (the first host call), absent,
   at V or at an ancestor of V -> `not-verified`, `auth`, `unreachable`,
   `rate-limited`).
4. Preflight; then look up a pull request for the branch.
   Only one whose head is in this repository counts: the drivers drop a
   fork's pull request with the same branch name, and `_ours` drops any match
   not reported as same-repository. Such a match is ignored, not refused: it
   isn't this task's, so YANF opens (and records) the task's own.
5. Native stacking whose submit rewrites branches -> `needs-person`, before
   any push. (GitLab's only native command, `glab stack sync`, does.)
   Otherwise, with native stacking, each ancestor in the stack is checked,
   nearest first, before anything is pushed (`_check_ancestors`). For
   ancestor A it reads L (A's local tip), V (the `commit` on A's PASS report)
   and O (origin's tip for A's branch, from `git ls-remote`, not the
   remote-tracking ref): L = V sends V; L = O has nothing to send; anything
   else, or a push guard refusal, is `needs-person` naming A and its shas,
   and nothing is pushed. `auth`, `unreachable` and `rate-limited` keep
   their codes, naming A.
6. `hostcli.push(..., sha=V)`: the verified commit to the task's own branch
   (`<V>:refs/heads/<branch>`), never forced, whatever the branch points to
   by now. The only push of the task's branch.
7. Create the pull request; or, with native stacking, run the driver's
   non-rewriting submit (`gh stack submit`). Submit may push the whole stack
   from inside `gh`, outside `hostcli.push`, so first the ancestors checked
   at step 5 are sent through `hostcli.push` (`_send_ancestors`; any refusal,
   such as a diverged branch: `needs-person`, and submit doesn't run). Then
   the heads and tags of every remote are listed before submit and again
   afterwards, whether submit succeeded or not; if any ref moved,
   `needs-person` names them; and origin's branch must still be at V.
8. Write `pr` and save, then `lifecycle.advance(..., "in-pr")`. `pr` is saved
   first, so a refused advance still leaves the pull request recorded. If the
   branch moved during the run, that advance refuses `not-verified`: only V
   was pushed, and the task stays `in-verify`.

A failure after the push leaves the task `in-verify`; a rerun pushes the same
verified sha again (a no-op) and finds any pull request already opened.

A failure with a code in NOTE_CODES also writes `updates/<T-NNN>/open.json`
(`run`, the entry point): `yanf inbox` shows it as `open-failed` and `yanf next`
holds the task's ship action until a successful open deletes the note.
"""

import json
import os

from .. import hostcli, lifecycle, log, packet, worktree
from ..errors import YanfFail
from ..output import Result
from ..util import now_iso
from ..validate import _is_url
from . import preflight
from .gitlab import MAX_DESCRIPTION_BYTES

BODY_LIMIT = 65_536  # GitHub's limit on a pull request body, in characters


# Failures a person has to look at: each leaves a note (`lifecycle.open_note_path`) that puts the
# task in the inbox (`open-failed`) and holds its ship action in `yanf next`. Any other code (an
# outage, or a local refusal the message already tells the caller how to clear) leaves no note.
NOTE_CODES = ("needs-person", "host-error", "push-rejected", "push-failed", "unsafe-push")


def run(repo, driver, task):
    """`_run`, plus the open note: written when it fails with one of NOTE_CODES (then the failure
    is raised unchanged), deleted when it succeeds (opened, recorded or already open)."""
    path = lifecycle.open_note_path(task)
    try:
        result = _run(repo, driver, task)
    except YanfFail as e:
        if e.code in NOTE_CODES:
            _write_note(path, e, repo, task)
        raise
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass  # the open succeeded and that is the result; the inbox keeps the item until the file goes
    return result


def _write_note(path, failure, repo, task):
    """Atomically (temp file, then `os.replace`). The message is redacted: it may quote a remote URL."""
    note = {"code": failure.code, "message": hostcli.redact(str(failure.message or "")), "at": now_iso(),
            "branch": task.meta.get("branch"), "commit": lifecycle.verified_commit(repo, task)}
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(note, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        tmp.unlink(missing_ok=True)  # the open's own failure is what the caller must see


def _run(repo, driver, task):
    ref = task.ref
    # 1. Verified: reads .yanf/ only.
    report = repo.verify_for(ref)
    if report is None or report.meta.get("result") != "PASS":
        raise YanfFail(f"{ref} needs a passing verify report first (`yanf review record {ref} --verdict PASS`)",
                       code="not-verified", ref=ref)
    if task.status == "in-pr" and task.meta.get("pr"):
        check = preflight(driver)
        return _result(task, task.meta["pr"], created=False, base=lifecycle.stack_base(task, repo),
                       stacking=check["stacking"], truncated=False, note="already open")
    if task.status not in ("in-verify", "in-pr"):
        raise YanfFail(f"{ref} is '{task.status}'; `yanf forge open` takes a task in in-verify",
                       code="bad-state", ref=ref)
    branch = task.meta.get("branch")
    why = hostcli.push_refusal(repo.config, branch)
    if why:
        raise YanfFail(f"can't open a pull request for {ref}: {why}", code="unsafe-push", ref=ref)

    # 2. Nothing uncommitted would be left out of the pull request (local `git status`).
    wt = repo.config.worktree_for(ref)
    if wt.is_dir():
        if not worktree.is_clean(wt):
            raise YanfFail(f"{ref}'s worktree has uncommitted changes; commit or discard them first",
                           code="dirty", ref=ref)
        cwd = wt
    else:
        cwd = repo.config.root  # the worktree is gone: push the branch from the control checkout

    # 3. The in-pr preconditions: risk floors and plan approval (local read-only git diff), then
    #    the verified commit at the local tip and on origin (`git ls-remote`, the first host call).
    lifecycle._preconditions(repo, task, task.status, "in-pr", None)
    base = lifecycle.stack_base(task, repo)
    drv = type(driver)(cwd=str(cwd), clock=driver.clock)

    # 4. The host: preflight, then any pull request already open for the branch.
    check = preflight(drv)
    existing = _ours(drv.find_pr(branch))
    if existing and existing["state"] != "open":
        raise YanfFail(f"{ref}'s branch already has a {existing['state']} pull request, {existing['url']}; "
                       "YANF records only an open one. A person decides: reopen it, or record or open another",
                       code="needs-person", ref=ref)
    native = existing is None and check["stacking"] == "native"

    # 5. Never run a native command that rewrites branches.
    if native and drv.native_submit.rewrites:
        cmd = drv.native_submit.command
        raise YanfFail(f"{drv.name}'s native stack submit, `{cmd}`, rewrites branches (it force-pushes), so YANF "
                       f"doesn't run it: a person runs `{cmd}` for {ref}, or turns native stacking off",
                       code="needs-person", ref=ref)

    # Native stacking: check every ancestor (read-only) before anything is pushed.
    plan = _check_ancestors(repo, task, cwd, drv.native_submit.command) if native else []

    # 6. The one push of the task's branch: the verified commit, not whatever the branch points to now.
    sha = lifecycle.verified_commit(repo, task)
    if sha is None:  # step 3 requires it in a git project; anywhere else there is no verified commit to send
        raise YanfFail(f"{ref}'s verify report records no commit to push; verify it again",
                       code="not-verified", ref=ref)
    pushed = hostcli.push(repo.config, task, cwd, sha=sha)
    if pushed.code != 0:
        raise YanfFail(f"pushing {branch} failed: {(pushed.stderr or pushed.stdout).strip()}", code="push-failed",
                       ref=ref)

    # 7. Record, submit or create.
    truncated = False
    if existing:
        url, created = existing["url"], False
    elif native:
        _send_ancestors(repo, task, cwd, drv.native_submit.command, plan)
        command = drv.native_submit.command
        before = _remote_refs(cwd, ref)
        try:
            drv.run_native(drv.native_submit)
        finally:
            # Runs on failure too: a submit that fails halfway may have pushed already.
            moved = _moved(before, _remote_refs(cwd, ref))
            if moved:
                raise YanfFail(f"`{command}` moved refs that YANF didn't push: {', '.join(moved)}. "
                               f"YANF pushes only through its own guarded push, so a person checks these refs "
                               f"before {ref} goes further", code="needs-person", ref=ref)
        if _remote_refs(cwd, ref).get(("origin", f"refs/heads/{branch}")) != sha:
            raise YanfFail(f"{branch} on origin is no longer at {sha[:12]}, the verified commit just pushed; a "
                           "person checks it", code="needs-person", ref=ref)
        found = _ours(drv.find_pr(branch))
        if not found:
            raise YanfFail(f"`{drv.native_submit.command}` ran but no pull request exists for {branch}",
                           code="host-error", ref=ref)
        url, created = found["url"], True
    else:
        body, truncated = fit(packet.pr_body(repo, task), ref, BODY_LIMIT,
                              max_bytes=MAX_DESCRIPTION_BYTES if drv.name == "gitlab" else None)
        url = drv.create_pr(base, branch, f"{ref}: {task.meta.get('title')}", body)
        created = True

    # 8. Record, then advance.
    url = hostcli.strip_url_credentials(str(url or ""))
    if not _is_url(url):
        raise YanfFail(f"the host gave {hostcli.redact(url)!r} as the pull request URL, which isn't one; "
                       "nothing was recorded", code="host-error", ref=ref)
    task = repo.get(ref)
    task.meta["pr"] = url
    task.save()
    repo.invalidate()
    log.record(repo.config, "forge-open", ref=ref, pr=url, created=created)
    side = []
    if task.status != "in-pr":
        task, side = lifecycle.advance(repo, ref, "in-pr")
    note = None
    if existing and existing.get("base") and existing["base"] != base:
        note = f"the existing pull request targets {existing['base']}, not {base}"
    return _result(task, url, created=created, base=base, stacking=check["stacking"], truncated=truncated,
                   note=note, side=side)


def _result(task, url, created, base, stacking, truncated, note=None, side=()):
    data = {"task": task.ref, "pr": url, "created": created, "reused": not created, "base": base,
            "stacking": stacking, "status": task.status, "truncated": truncated, "side_effects": list(side)}

    def render(r):
        verb = "opened" if created else "recorded"
        out = [f"{task.ref}: {verb} {url} (base {base}) · {task.status}"]
        if truncated:
            out.append(f"  ! the description was cut to fit; see `yanf packet {task.ref}`")
        if note:
            out.append(f"  ! {note}")
        return "\n".join(out)

    return Result(data=data, render=render, next=["yanf commit"] if created or side else [])


def fit(body, ref, max_chars, max_bytes=None):
    """`(body, cut)`: the body, or as many whole lines of it as fit with a note
    pointing to `yanf packet <ref>`, within max_chars (and max_bytes)."""

    def fits(text):
        return len(text) <= max_chars and (max_bytes is None or len(text.encode("utf-8")) <= max_bytes)

    if fits(body):
        return body, False
    note = (f"\n\n---\n_This description was cut to fit the host's limit. "
            f"The full text: `yanf packet {ref}`._\n")
    out = ""
    for line in body.splitlines(keepends=True):
        if not fits(out + line + note):
            break
        out += line
    if not out:  # one line longer than the limit: cut it
        first = body.splitlines()[0] if body else ""
        lo, hi = 0, len(first)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            lo, hi = (mid, hi) if fits(first[:mid] + note) else (lo, mid - 1)
        out = first[:lo]
    return out.rstrip("\n") + note, True


def _ours(pr):
    """A found pull request, if its head is known to be in this repository; else None."""
    return pr if pr and pr.get("cross_repo") is False else None


def _stack_ancestors(repo, task):
    """The tasks below `task` in its stack, nearest first: each one's parent is
    the dependency `lifecycle.stack_base` builds on (in-pr, with a branch)."""
    out, seen, cur = [], {task.ref}, task
    while True:
        parent = None
        for d in cur.meta.get("depends_on") or []:
            dep = repo.find(str(d))
            if dep is not None and dep.status == "in-pr" and dep.meta.get("branch"):
                parent = dep
                break
        if parent is None or parent.ref in seen:
            return out
        out.append(parent)
        seen.add(parent.ref)
        cur = parent


# Host outages while reading origin keep their own codes: nothing is wrong with the stack; rerun later.
_HOST_CODES = ("auth", "unreachable", "rate-limited")


def _ancestor_sha(repo, anc, cwd):
    """The commit to send for ancestor `anc`: its verified commit V when its local tip L is V, or None
    when L is origin's tip O (nothing new to send). Otherwise raises YanfFail naming A, L, V and O. An
    ancestor with no verified commit (no PASS report, or none recorded) proceeds only when L = O."""
    branch = anc.meta.get("branch")
    why = hostcli.push_refusal(repo.config, branch)
    if why:
        raise YanfFail(f"refusing to push: {why}", code="unsafe-push", ref=anc.ref)
    local = worktree.branch_tip(repo.config.root, branch)
    verified = lifecycle.verified_commit(repo, anc)
    if local == verified:
        return verified
    theirs = lifecycle.origin_tip(repo.config, branch, cwd=cwd)
    if local == theirs:
        return None
    raise YanfFail(f"{anc.ref}'s {branch} is at {local} locally, its verified commit is "
                   f"{verified or 'none recorded'} and origin's is {theirs or 'absent'}, so it is neither "
                   "verified nor already on origin", code="needs-person", ref=anc.ref)


def _host_failure(e, anc, command):
    """A host outage while checking or sending ancestor `anc`: the same code, naming the ancestor."""
    return YanfFail(f"before `{command}`, checking {anc.ref}'s branch {anc.meta.get('branch')} on origin failed: "
                    f"{e.message}", code=e.code, ref=anc.ref)


def _check_ancestors(repo, task, cwd, command):
    """[(ancestor, sha or None)] for the stack below `task`, nearest first: what `_send_ancestors` will
    send for each (`_ancestor_sha`). Reads only (local git and `git ls-remote`), and runs before any
    push, so a refused ancestor leaves every branch, the task's own included, unpushed."""
    plan = []
    for anc in _stack_ancestors(repo, task):
        try:
            plan.append((anc, _ancestor_sha(repo, anc, cwd)))
        except YanfFail as e:
            if e.code in _HOST_CODES:
                raise _host_failure(e, anc, command) from e
            raise YanfFail(f"before `{command}`, YANF checks the stack below {task.ref}, and {anc.ref}'s branch "
                           f"{anc.meta.get('branch')} can't be sent ({e.message}); nothing was pushed and "
                           f"`{command}` did not run. A person brings that branch in line with origin",
                           code="needs-person", ref=task.ref) from e
    return plan


def _send_ancestors(repo, task, cwd, command, plan):
    """Send each checked ancestor's commit through hostcli.push, nearest first, so submit has nothing of
    its own to push; one whose local tip is already on origin (sha None) needs nothing."""
    pushed = []
    for anc, sha in plan:
        if sha is None:
            continue
        branch = anc.meta.get("branch")
        try:
            r = hostcli.push(repo.config, anc, cwd, sha=sha)
        except YanfFail as e:
            if e.code in _HOST_CODES:
                raise _host_failure(e, anc, command) from e
            why = e.message
        else:
            if r.code == 0:
                pushed.append(branch)
                continue
            why = (r.stderr or r.stdout).strip() or f"git exited {r.code}"
        raise YanfFail(f"before `{command}`, YANF pushes the stack below {task.ref} itself, and pushing "
                       f"{anc.ref}'s branch {branch} was refused ({why}); `{command}` did not run. A person "
                       "brings that branch in line with origin", code="needs-person", ref=task.ref)
    return pushed


def _remote_refs(cwd, ref):
    """{(remote, refname): sha} for the heads and tags of every remote."""
    r = hostcli.run(["git", "remote"], cwd=cwd)
    if r.code != 0:
        raise YanfFail(f"couldn't list the remotes: {(r.stderr or r.stdout).strip()}", code="host-error", ref=ref)
    refs = {}
    for remote in r.stdout.split():
        ls = hostcli.run(["git", "ls-remote", "--heads", "--tags", remote], cwd=cwd)
        if ls.code != 0:
            raise YanfFail(f"couldn't list {remote}'s refs: {(ls.stderr or ls.stdout).strip()}", code="host-error",
                           ref=ref)
        for line in ls.stdout.splitlines():
            sha, _, name = line.partition("\t")
            if name:
                refs[(remote, name.strip())] = sha.strip()
    return refs


def _moved(before, after):
    """Refs created, changed or deleted between two snapshots, as `remote refname`."""
    return [f"{remote} {name}" for remote, name in sorted(set(before) | set(after))
            if before.get((remote, name)) != after.get((remote, name))]
