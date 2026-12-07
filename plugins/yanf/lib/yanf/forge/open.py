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
   their codes, naming A. No `gh stack` command has run yet: the stack is
   read and written at step 7, after the pushes.
6. `hostcli.push(..., sha=V)`: the verified commit to the task's own branch
   (`<V>:refs/heads/<branch>`), never forced, whatever the branch points to
   by now. The only push of the task's branch.
7. Create the pull request; or, with native stacking, put the branch into a
   gh stack and run the driver's non-rewriting submit (`gh stack submit
   --auto --open`). Submit may push the whole stack from inside `gh`, outside
   `hostcli.push`, so first the ancestors checked at step 5 are sent through
   `hostcli.push` (`_send_ancestors`; any refusal, such as a diverged branch:
   `needs-person`, and submit doesn't run). Then, in this order:
   a. The heads and tags of every remote are listed (`_remote_refs`). They
      are listed again after submit, and after any failure from here on; if
      any ref moved, `needs-person` names them, whatever else failed.
   b. The task's worktree must exist, checked out on the task's branch
      (`_in_worktree`: a missing one is recreated on its existing branch).
      Every `gh stack` command runs in a task's worktree, never in the
      control checkout; if the worktree can't be had, `needs-person`.
   c. Membership: `gh stack view --json` there (`_view`). Exit 0: go to e.
      Exit 2 (in no stack): d. Any other exit, or output that isn't a stack:
      `host-error`.
   d. Create or extend (`_join`). The chain is the task's `in-pr` ancestors'
      branches, bottom first, then the task's; the stack base is the
      project's base branch. No ancestor, or `view` exits 2 in every
      ancestor's worktree: `gh stack init --base <base> <chain>` in the
      task's worktree. The nearest ancestor is the top of a stack that
      passes check e for it: `gh stack add <branch>` in that ancestor's
      worktree. Anything else: `needs-person`. Each `init` or `add` runs
      inside the local ref guard (`_record`): every local branch's sha and
      every worktree's branch are read before and after, and any difference
      is `needs-person` naming it. Exit 8 (stack file locked) is
      `host-error`; any other non-zero exit is `needs-person`.
   e. Verify (`_stack_problem`): the view's trunk is the base branch, the
      task's branch is the top, and the unmerged branches under it are
      exactly the chain's ancestors, in order. An entry is merged only when
      `isMerged` is `true`. Otherwise `needs-person` naming the stack and
      the chain, and any `done` task's branch the record still lists as
      unmerged (a stale record). Exit 0 at c never leads to `init` or `add`.
   f. Submit, in the task's worktree (`stack_submit`, which returns the exit
      code); the comparison from a, whatever that code; then the code. 0:
      origin's branch must still be at V, and the pull request is looked up
      (none: `host-error`). 9 (stacked pull requests aren't enabled on the
      repository): the same check of origin, and if the branch has no pull
      request of its own, `gh pr create` on the stack base with the title and
      packet body, as chained stacking does; the result's `note` says why.
      Any other code: `host-error` with the code and gh's message; nothing
      is created or edited.
   g. Bases (`_check_bases`): `gh pr view` for the pull request of each
      `in-pr` ancestor (its `pr` field; with none recorded, the one found
      for its branch, and none found is `needs-person` unless submit
      exited 9 and so opened none) and for the task's own. Each must
      target `lifecycle.stack_base` for its task; any other base is
      `needs-person` naming the pull request, the base found and the base
      expected. Submit sets bases from the local stack record, which can be
      stale, and a retarget moves no ref, so a cannot see it.
   h. Title and body: `gh pr edit` sets the task's own pull request to
      `<T-NNN>: <title>` and the packet body (cut with `fit`), unless
      `gh pr create` at f just did. No other pull request is edited. A
      failed edit keeps its code, and `pr` isn't saved.
   Nothing in b to e pushes: a failure there leaves only V (and the
   ancestors' commits) on origin, and a rerun starts again at c.
   A native rerun: when stacking is native (and the native submit doesn't
   rewrite), the task is `in-verify` and step 4 found the branch's own open
   pull request, a to f are skipped: no `gh stack` command runs. g and h
   run, then step 8. That is how an edit or a base check that failed is
   retried. Chained stacking and GitLab record an existing pull request
   without g or h.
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
    # A native rerun: the branch's own pull request is open already (an earlier run's submit opened it,
    # and the base check or the edit then failed). No submit; the bases are read and the title and body
    # set before it is recorded. A host whose native submit rewrites (GitLab) keeps the plain record.
    rerun = (existing is not None and check["stacking"] == "native" and not drv.native_submit.rewrites
             and task.status == "in-verify")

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
    truncated, note, edit, chained = False, None, rerun, False
    if existing:
        url, created = existing["url"], False
    elif native:
        command = drv.native_submit.command
        _send_ancestors(repo, task, cwd, command, plan)
        before = _remote_refs(cwd, ref)
        try:
            stacked = _stack(repo, drv, task)  # the driver in the task's worktree, its branch in the stack
            submit = stacked.stack_submit()  # the exit code is read below, after the remote refs
        finally:
            # Runs on failure too: a submit that fails halfway may have pushed already, and `gh stack
            # init`/`add` are declared not to push. A moved ref wins over the failure that got here.
            after = _remote_refs(cwd, ref)
            moved = _moved(before, after)
            if moved:
                raise YanfFail(f"refs changed on a remote while YANF ran `gh stack` for {ref}, and YANF didn't "
                               f"push them: {', '.join(moved)}. "
                               f"YANF pushes only through its own guarded push, so a person checks these refs "
                               f"before {ref} goes further", code="needs-person", ref=ref)
        if submit.code not in (0, _NOT_ENABLED):
            raise YanfFail(f"`{command}` exited {submit.code}: {_said(submit)}. YANF created and edited no pull "
                           f"request and recorded nothing. {_rerun(ref)}", code="host-error", ref=ref)
        if after.get(("origin", f"refs/heads/{branch}")) != sha:  # the listing made after submit, just above
            raise YanfFail(f"{branch} on origin is no longer at {sha[:12]}, the verified commit just pushed; a "
                           "person checks it", code="needs-person", ref=ref)
        found = _ours(drv.find_pr(branch))
        if found and found["state"] != "open":
            raise YanfFail(f"after `{command}` (exit {submit.code}), {branch}'s pull request {found['url']} is "
                           f"{found['state']}, not open; YANF records only an open one. Nothing was edited or "
                           "recorded. A person decides: reopen it, or record or open another",
                           code="needs-person", ref=ref)
        created, edit = True, True
        chained = submit.code == _NOT_ENABLED  # gh stack opened no pull request for the ancestors either
        if submit.code == _NOT_ENABLED:
            note = (f"stacked pull requests aren't enabled on the repository (`{command}` exited "
                    f"{_NOT_ENABLED}), so ")
            if found:
                note += "the pull request it had opened is kept as a chained pull request"
            else:
                title, body, truncated = _title_body(repo, task, drv)
                url, edit = drv.create_pr(base, branch, title, body), False  # created with its title and body
                note += f"a chained pull request was opened with `gh pr create` on {base}"
        elif not found:
            raise YanfFail(f"`{command}` ran but no pull request exists for {branch}", code="host-error", ref=ref)
        if found:
            url = found["url"]
    else:
        title, body, truncated = _title_body(repo, task, drv)
        url = drv.create_pr(base, branch, title, body)
        created = True

    url = hostcli.strip_url_credentials(str(url or ""))
    if not _is_url(url):
        raise YanfFail(f"the host gave {hostcli.redact(url)!r} as the pull request URL, which isn't one; "
                       "nothing was recorded", code="host-error", ref=ref)
    if native or rerun:
        # Before anything is recorded: every stack pull request is where YANF expects it, and then
        # the task's own (no other) gets its title and body, unless `gh pr create` just set them.
        _check_bases(repo, drv, task, url, chained=chained)
        if edit:
            title, body, truncated = _title_body(repo, task, drv)
            drv.edit_pr(url, title, body)

    # 8. Record, then advance.
    task = repo.get(ref)
    task.meta["pr"] = url
    task.save()
    repo.invalidate()
    log.record(repo.config, "forge-open", ref=ref, pr=url, created=created)
    side = []
    if task.status != "in-pr":
        task, side = lifecycle.advance(repo, ref, "in-pr")
    if note is None and existing and existing.get("base") and existing["base"] != base:
        note = f"the existing pull request targets {existing['base']}, not {base}"
    return _result(task, url, created=created, base=base, stacking=check["stacking"], truncated=truncated,
                   note=note, side=side)


def _result(task, url, created, base, stacking, truncated, note=None, side=()):
    data = {"task": task.ref, "pr": url, "created": created, "reused": not created, "base": base,
            "stacking": stacking, "status": task.status, "truncated": truncated, "note": note,
            "side_effects": list(side)}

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


def _title_body(repo, task, drv):
    """`(title, body, cut)` for the task's pull request, for create and for edit: `<T-NNN>: <title>` and
    the packet body, cut with `fit` to the host's limit."""
    body, cut = fit(packet.pr_body(repo, task), task.ref, BODY_LIMIT,
                    max_bytes=MAX_DESCRIPTION_BYTES if drv.name == "gitlab" else None)
    return f"{task.ref}: {task.meta.get('title')}", body, cut


def _ours(pr):
    """A found pull request, if its head is known to be in this repository; else None."""
    return pr if pr and pr.get("cross_repo") is False else None


# `gh stack submit` exit code (gh-stack v0.3.0): stacked pull requests aren't enabled on the repository.
_NOT_ENABLED = 9


def _check_bases(repo, drv, task, url, chained=False):
    """After submit, and on a native rerun: the pull request of each `in-pr` ancestor (bottom first) and
    the task's own (`url`) must target `lifecycle.stack_base` for its task. `gh stack submit` sets the
    bases of existing pull requests from the local stack record, which can be stale after a restack; a
    retarget moves no ref, so the remote-ref comparison can't see it. Any other base is `needs-person`,
    raised before anything is edited or recorded.

    An ancestor's pull request is its `pr` field, or, with none recorded, the one found for its branch
    (`_ours(find_pr)`; the URL found is read, never written to the ancestor's task). None found is
    `needs-person`: submit opens a pull request for every branch of the stack, so one is missing.
    Except with `chained` (submit exited 9 and opened none): then an ancestor with no pull request is
    left alone, as the chained path leaves it when it opens a pull request on that ancestor's branch."""
    ref = task.ref
    for owner, pr in [*((a, a.meta.get("pr")) for a in reversed(_stack_ancestors(repo, task))), (task, url)]:
        if not pr:
            looked_up = _ours(drv.find_pr(owner.meta.get("branch")))
            if looked_up is None:
                if chained:
                    continue
                raise YanfFail(f"{owner.ref} is in-pr with no pull request recorded, and none exists for its "
                               f"branch {owner.meta.get('branch')}, so its base can't be checked; YANF edited no "
                               f"pull request and recorded nothing for {ref}, which stays in-verify. A person "
                               f"opens or records {owner.ref}'s pull request, then reruns `yanf forge open {ref}`",
                               code="needs-person", ref=ref)
            pr = looked_up["url"]
        expected = lifecycle.stack_base(owner, repo)
        whose = "its pull request" if owner.ref == ref else f"{owner.ref}'s pull request"
        try:
            found = drv.view_pr(pr).get("base")
        except YanfFail as e:
            if e.code != "bad-pr":
                raise
            raise YanfFail(f"{whose}, recorded as {hostcli.redact(str(pr))!r}, isn't a pull request URL, so its "
                           f"base can't be read; nothing was edited or recorded for {ref}. A person corrects "
                           f"{owner.ref}'s `pr`", code="needs-person", ref=ref) from e
        if found != expected:
            raise YanfFail(f"{whose}, {hostcli.redact(str(pr))}, targets {found or 'no branch YANF could read'}, and "
                           f"YANF expected {expected} ({owner.ref}'s stack base). `gh stack submit` sets pull "
                           "request bases from the local stack record, which may be stale. YANF edited no pull "
                           f"request and recorded nothing; {ref} stays in-verify. A person retargets the pull "
                           f"request to {expected} (or corrects the tasks), then reruns `yanf forge open {ref}`: "
                           "with the task's pull request open, the rerun doesn't submit again",
                           code="needs-person", ref=ref)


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


# -- the native stack (GitHub's `gh stack`): membership, create or extend, verify ----------------
#
# Every `gh stack` call goes through the driver's checked methods (`stack_view`, `stack_init`,
# `stack_add`), in a task's worktree checked out on that task's branch: never in the control checkout,
# where `init` and `add` would switch the branch (github.py). What `gh stack` does here is known from
# gh-stack v0.3.0 only, so nothing it reports is trusted further than the checks below.

def _stack(repo, driver, task):
    """Put the task's branch into the gh stack its chain describes, unless it is in one, and check the
    stack. Returns the driver for the task's worktree (where submit runs). Raises `needs-person` or
    `host-error`; either way nothing was pushed here, and a rerun starts again at the first view."""
    ref, branch, base = task.ref, task.meta.get("branch"), repo.config.base_branch
    here = _in_worktree(repo, driver, task, task)
    ancestors = _stack_ancestors(repo, task)  # nearest first
    below = [a.meta.get("branch") for a in reversed(ancestors)]  # the chain under the task, bottom first
    view = _view(here, ref, f"{ref}'s worktree")
    if view is None:
        _join(repo, driver, task, here, ancestors, below, base)
        view = _view(here, ref, f"{ref}'s worktree")
        if view is None:
            raise YanfFail(f"`gh stack` recorded {branch} without an error, and `{here.native_view.command}` still "
                           f"says it is in no stack; `{here.native_submit.command}` did not run. "
                           f"{_rerun(ref)}", code="needs-person", ref=ref)
    problem = _stack_problem(view, base, below, branch)
    if problem:
        raise _wrong_stack(repo, task, f"{branch} is in the gh stack {_shown(view)}, and {problem}", view, below,
                           _chain(base, [*below, branch]))
    return here


def _join(repo, driver, task, here, ancestors, below, base):
    """R2: `init` the chain in the task's worktree when no ancestor is in a stack; `add` the branch in the
    nearest ancestor's worktree when that ancestor is the top of the stack its own chain describes;
    anything else is a person's."""
    ref, branch = task.ref, task.meta.get("branch")
    chain = [*below, branch]
    if not ancestors:
        return _record(repo, task, f"{here.native_init.command} --base {base} {branch}",
                       lambda: here.stack_init(base, [branch]))
    near = ancestors[0]
    there = _in_worktree(repo, driver, task, near)
    view = _view(there, ref, f"{near.ref}'s worktree")
    if view is not None:
        problem = _stack_problem(view, base, below[:-1], below[-1])
        if problem:
            raise _wrong_stack(repo, task, f"{near.ref}'s branch {below[-1]}, which {ref} builds on, is in the gh "
                               f"stack {_shown(view)}, and {problem}", view, below[:-1], _chain(base, below),
                               then=f"{ref}'s own is {_chain(base, chain)}")
        return _record(repo, task, f"{there.native_add.command} {branch}", lambda: there.stack_add(branch))
    for anc in ancestors[1:]:
        found = _view(_in_worktree(repo, driver, task, anc), ref, f"{anc.ref}'s worktree")
        if found is not None:
            raise YanfFail(f"{anc.ref}'s branch {anc.meta.get('branch')} is in the gh stack {_shown(found)}, and "
                           f"{near.ref}'s branch {below[-1]} above it is in none, so YANF can neither create the "
                           f"stack for {ref}'s chain, {_chain(base, chain)}, nor add to one; no `gh stack init`, "
                           f"`add` or `submit` ran. A person puts the chain's branches into one stack, or takes "
                           f"them all out. {_rerun(ref)}", code="needs-person", ref=ref)
    return _record(repo, task, f"{here.native_init.command} --base {base} {' '.join(chain)}",
                   lambda: here.stack_init(base, chain))


def _in_worktree(repo, driver, task, owner):
    """A driver whose directory is `owner`'s worktree, checked out on `owner`'s branch. A missing
    worktree is recreated on the existing branch. `needs-person` when that can't be had: the path is
    the control checkout, the branch doesn't exist locally, git doesn't list a worktree there, its
    directory is gone, it is on another branch or detached, or git run inside it finds another
    repository's top level (a worktree whose `.git` file is gone resolves to the control checkout)."""
    config, branch = repo.config, owner.meta.get("branch")
    path = config.worktree_for(owner.ref)
    whose = "its" if owner.ref == task.ref else f"{owner.ref}'s"

    def refuse(why):
        return YanfFail(f"YANF runs `gh stack` for {task.ref} only in a task's worktree checked out on that "
                        f"task's branch, never in the control checkout, and {whose} ({path}, branch {branch}) can't "
                        f"be had: {why}. No `gh stack init`, `add` or `submit` ran. A person frees the branch or "
                        f"repairs the worktree. {_rerun(task.ref)}", code="needs-person", ref=task.ref)

    key = os.path.realpath(path)
    if key == os.path.realpath(config.root):  # e.g. a symlink: git would list it, on whatever the root is on
        raise refuse("that path is the control checkout")

    def listed():
        """What `git worktree list` says is checked out at `path`: (is it listed, its branch or None)."""
        found = {os.path.realpath(p): b for p, (b, _) in _worktrees(config.root, task.ref).items()}
        return key in found, found.get(key)

    there, current = listed()
    if not there and not path.exists():
        try:
            if not worktree.branch_exists(config.root, branch):
                raise refuse("the branch doesn't exist locally")
            worktree.create(config, owner, config.base_branch)
        except YanfFail as e:
            if e.code == "needs-person":
                raise
            raise refuse(e.message) from e
        there, current = listed()
    if not there:
        raise refuse("git doesn't list a worktree there")
    if not path.is_dir():
        raise refuse("git lists a worktree there and the directory is gone (`git worktree prune` forgets it)")
    if current != branch:
        raise refuse(f"that worktree is on {current or 'a detached HEAD'}")
    # Being listed isn't enough: a worktree whose `.git` file is gone is still listed (prunable) on its
    # branch, and git run in that directory finds the repository above it, the control checkout.
    top = hostcli.run(["git", "rev-parse", "--show-toplevel"], cwd=str(path))
    resolved = os.path.realpath(top.stdout.strip()) if top.code == 0 and top.stdout.strip() else None
    if resolved != key:
        where = "the control checkout" if resolved == os.path.realpath(config.root) else (resolved or "no repository")
        raise refuse(f"git lists a worktree there, and git run in that directory finds {where} instead (the "
                     "worktree's `.git` file is missing or broken)")
    return type(driver)(cwd=str(path), clock=driver.clock)


def _view(drv, ref, where):
    """The stack the branch checked out in the driver's directory is in (`_parse_view`), or None when it
    is in no stack (exit 2). Any other exit is `host-error`."""
    command = drv.native_view.command
    r = drv.stack_view()
    if r.code == 2:
        return None
    if r.code != 0:
        raise YanfFail(f"`{command}` in {where} exited {r.code}: {_said(r)}. The stack wasn't read, so "
                       f"`{drv.native_submit.command}` did not run. {_rerun(ref)}", code="host-error", ref=ref)
    return _parse_view(r.stdout, ref, command)


def _parse_view(text, ref, command):
    """`{"trunk", "branches": [(name, merged)]}` from `gh stack view --json`, bottom first. `merged` is
    True only for `"isMerged": true`: missing, null or anything else counts as unmerged, so a branch is
    never left out of the check by a field this reader doesn't understand. Output that isn't a stack
    (not JSON, not an object, `branches` not a list, an entry without a name) is `host-error`."""
    def bad(why):
        return YanfFail(f"`{command}` printed something YANF can't read as a stack ({why}), so the stack "
                        f"wasn't checked and nothing more ran for {ref}", code="host-error", ref=ref)

    try:
        data = json.loads(text or "")
    except ValueError:
        raise bad("not JSON") from None
    if not isinstance(data, dict):
        raise bad("the JSON isn't an object")
    entries = data.get("branches")
    if not isinstance(entries, list):
        raise bad("`branches` isn't a list")
    branches = []
    for entry in entries:
        name = entry.get("name") if isinstance(entry, dict) else None
        if not isinstance(name, str) or not name:
            raise bad("a branch entry has no name")
        branches.append((name, entry.get("isMerged") is True))
    return {"trunk": data.get("trunk"), "branches": branches}


def _stack_problem(view, base, below, top):
    """R3. Why `view` isn't the stack for `top` on the chain `below` (bottom first), or None: the trunk
    is `base`, `top` is the last branch, and the unmerged branches under it are exactly `below`."""
    trunk, names = view["trunk"], [name for name, _ in view["branches"]]
    if trunk != base:
        return f"its trunk is {trunk if isinstance(trunk, str) else 'not a branch name'}, not the base branch {base}"
    if not names or names[-1] != top:
        return f"{top} is not its top branch"
    unmerged = [name for name, merged in view["branches"][:-1] if not merged]
    if unmerged != list(below):
        return (f"the unmerged branches under {top} are {', '.join(unmerged) or 'none'}, not "
                f"{', '.join(below) or 'none'}")
    return None


def _wrong_stack(repo, task, found, view, below, expected, then=None):
    """The `needs-person` for a stack that isn't the chain: the stack found, the chain expected, and any
    unmerged entry that is a `done` task's branch (a stale record: after a restack gh-stack still lists
    the merged branch, and submit would set pull request bases from it)."""
    ref = task.ref
    done = {t.meta.get("branch"): t.ref for t in repo.all("task") if t.status == "done" and t.meta.get("branch")}
    stale = [f"{name} is {done[name]}'s branch and {done[name]} is done" for name, merged in view["branches"]
             if not merged and name in done and name not in below and name != task.meta.get("branch")]
    msg = f"{found}; YANF expected {expected}"
    if then:
        msg += f" ({then})"
    if stale:
        msg += (f". The local stack record is stale: {'; '.join(stale)}, and the record still lists it as "
                "unmerged")
    return YanfFail(f"{msg}. `gh stack submit` did not run, so no pull request was created or retargeted. "
                    f"A person corrects the local stack record (`gh stack` is theirs to run). "
                    f"{_rerun(ref)}", code="needs-person", ref=ref)


def _chain(base, branches):
    return " <- ".join([str(base), *branches])


def _shown(view):
    trunk = view["trunk"] if isinstance(view["trunk"], str) else "?"
    return _chain(trunk, [f"{name} (merged)" if merged else name for name, merged in view["branches"]]) \
        if view["branches"] else f"{trunk} (no branches)"


def _said(r):
    return (r.stderr or "").strip() or (r.stdout or "").strip() or "no output"


def _rerun(ref):
    return (f"Rerunning `yanf forge open {ref}` is safe: the verified commit is already on origin, nothing new "
            "is pushed, and the run starts again at the stack check")


def _record(repo, task, command, call):
    """Run one `gh stack init` or `add` (`call`) inside the local ref guard: every local branch's sha and
    every worktree's branch, read before and after, must be the same. They are compared when the call
    raises, too. Then the exit code: 8 (stack file locked) is `host-error`, any other failure is a
    person's."""
    ref, root = task.ref, repo.config.root
    before = _local_state(root, ref)
    try:
        r = call()
    finally:
        changes = _local_changes(before, _local_state(root, ref))
        if changes:
            raise YanfFail(f"the local repository changed while `{command}` ran for {ref}: {'; '.join(changes)}. "
                           "YANF runs that command only to record existing branches, so `gh stack submit` did not "
                           "run. A commit made meanwhile by another task's build, in its own worktree, trips this "
                           "check too. A person puts each branch and worktree back where it should be. "
                           f"{_rerun(ref)}", code="needs-person", ref=ref)
    if r.code == 8:
        raise YanfFail(f"`{command}` exited 8 (the stack file is locked: {_said(r)}); nothing was recorded. Rerun "
                       f"`yanf forge open {ref}`", code="host-error", ref=ref)
    if r.code != 0:
        raise YanfFail(f"`{command}` exited {r.code}: {_said(r)}. `gh stack submit` did not run. A person reads "
                       f"the local stack record (`gh stack view`) and corrects it. {_rerun(ref)}",
                       code="needs-person", ref=ref)
    return r


def _git_read(root, ref, *args):
    r = hostcli.run(["git", *args], cwd=str(root))
    if r.code != 0:
        raise YanfFail(f"`git {' '.join(args[:2])}` failed: {_said(r)}", code="host-error", ref=ref)
    return r.stdout


def _worktrees(root, ref):
    """{path: (branch, head sha)} for every worktree of the repository (the control checkout included);
    the branch is None for a detached HEAD or a bare entry, the sha None when git prints none."""
    out = {}
    for block in _git_read(root, ref, "worktree", "list", "--porcelain").split("\n\n"):
        path = branch = head = None
        for line in block.splitlines():
            if line.startswith("worktree "):
                path = line[len("worktree "):]
            elif line.startswith("branch "):
                branch = line[len("branch "):].removeprefix("refs/heads/")
            elif line.startswith("HEAD "):
                head = line[len("HEAD "):]
        if path:
            out[path] = (branch, head)
    return out


def _local_state(root, ref):
    """({branch: sha} for every local branch, {worktree path: what is checked out}), read from the
    control checkout. A worktree's entry is its branch, or `a detached HEAD at <sha>` so that a
    detached HEAD that moves differs (a branch's own sha is in the first map)."""
    branches = {}
    for line in _git_read(root, ref, "for-each-ref", "--format=%(refname)%00%(objectname)", "refs/heads").splitlines():
        name, _, sha = line.partition("\0")
        if sha:
            branches[name.removeprefix("refs/heads/")] = sha
    worktrees = {path: branch or (f"a detached HEAD at {head}" if head else None)
                 for path, (branch, head) in _worktrees(root, ref).items()}
    return branches, worktrees


def _local_changes(before, after):
    """What differs between two `_local_state`s, one phrase each: branches moved, created or deleted, and
    worktrees switched, added or removed."""
    (b0, w0), (b1, w1) = before, after
    out = []
    for name in sorted(set(b0) | set(b1)):
        old, new = b0.get(name), b1.get(name)
        if old == new:
            continue
        if old is None:
            out.append(f"branch {name} was created at {new}")
        elif new is None:
            out.append(f"branch {name} (at {old}) was deleted")
        else:
            out.append(f"branch {name} moved from {old} to {new}")
    for path in sorted(set(w0) | set(w1)):
        if path not in w1:
            out.append(f"the worktree at {path} (on {w0[path] or 'a detached HEAD'}) was removed")
        elif path not in w0:
            out.append(f"a worktree was added at {path} (on {w1[path] or 'a detached HEAD'})")
        elif w0[path] != w1[path]:
            out.append(f"the worktree at {path} switched from {w0[path] or 'a detached HEAD'} to "
                       f"{w1[path] or 'a detached HEAD'}")
    return out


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
