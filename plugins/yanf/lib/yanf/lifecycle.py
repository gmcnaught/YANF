"""Status transitions and next-step scheduling.

`advance` is the only way an artifact's status changes (apart from gates). It
refuses transitions the schema doesn't allow, refuses to enter gated statuses,
and validates the artifact as it would look in the new status.

`next_actions` reads state plus yanf.toml and says which stage should run on
what, and which component (skill / role / script) is bound to that stage. It
never does the work itself.
"""

import json
import shutil

from . import hostcli, log, worktree
from . import risk as risk_mod
from .deps import blockers, conflicting_active
from .errors import YanfFail
from .schemas import GATED, SCHEMAS, TASK_CLOSED
from .util import glob_match, now_iso
from .validate import validate_artifact

# --------------------------------------------------------------------------
# Transitions
# --------------------------------------------------------------------------


def advance(repo, ref, to, why=None, allow_unchecked=False):
    art = repo.get(ref)
    schema = SCHEMAS[art.type]
    frm = art.status
    if not schema["transitions"]:
        raise YanfFail(f"{art.type} artifacts have no status to advance", code="no-status", ref=art.ref)
    if to not in schema["enums"]["status"]:
        raise YanfFail(
            f"unknown status {to!r}; expected one of {', '.join(schema['enums']['status'])}",
            code="bad-status",
            ref=art.ref,
        )
    if to in GATED.get(art.type, set()):
        raise YanfFail(
            f"'{to}' can only be set by a person with `yanf gate approve {art.ref}`",
            code="gated",
            ref=art.ref,
        )
    if to == frm:
        return art, []
    allowed = schema["transitions"].get(frm, [])
    if to not in allowed:
        raise YanfFail(
            f"can't move {art.ref} from '{frm}' to '{to}'; allowed: {', '.join(allowed) or 'none'}",
            code="bad-transition",
            ref=art.ref,
        )

    _preconditions(repo, art, frm, to, why, allow_unchecked)

    side = []
    art.meta["status"] = to
    art.meta["updated"] = now_iso()
    if art.type == "task":
        side += _task_side_effects(repo, art, frm, to, why)
    if art.type == "prd" and frm == "approved" and to == "draft":
        # Reopening a PRD invalidates its approval.
        art.meta["approved_by"] = None
        art.meta["approved_at"] = None
        side.append(f"{art.ref}: approval cleared")

    problems = [i for i in validate_artifact(art, repo) if i["severity"] == "error"]
    if problems:
        raise YanfFail(
            f"{art.ref} doesn't meet the contract for '{to}': "
            + "; ".join(p["message"] for p in problems),
            code="invalid",
            ref=art.ref,
        )
    if art.type == "task" and to == "in-verify":
        side += _archive_verify(repo, art)
    art.save()
    repo.invalidate()
    log.record(repo.config, "advance", ref=art.ref, frm=frm, to=to, why=why,
               **({"unchecked": True} if allow_unchecked and to == "in-verify" else {}))
    if art.type == "task" and to in ("done", "discarded"):
        note = worktree.remove(repo.config, art)
        if note:
            side.append(f"{art.ref}: {note}")
    side += _epic_rollup(repo, art)
    return repo.get(art.ref), side


def _preconditions(repo, art, frm, to, why, allow_unchecked=False):
    if art.type != "task":
        return
    if to == "blocked" and not why:
        raise YanfFail("say why the task is blocked: --why \"...\"", code="needs-reason", ref=art.ref)
    # The build hold. Not applied from in-verify or in-pr: a FAIL verdict must still send a task
    # back to in-progress; the ship hold below covers those.
    if to == "in-progress" and frm in ("open", "blocked"):
        pending = blockers(art, repo)
        if pending:
            raise YanfFail(f"waiting on {', '.join(pending)}", code="blocked-by-deps", ref=art.ref)
        if risk_mod.awaits_approval(repo.config, art):
            raise YanfFail(_hold_message(repo.config, art, frm), code="gated", ref=art.ref)
    if to == "in-verify" and not allow_unchecked:
        # Done means checked: the build must have passed `yanf check` since it started.
        ev = check_evidence(art)
        if ev is None or not ev.get("ok") or str(ev.get("ran_at", "")) < str(art.meta.get("updated", "")):
            raise YanfFail(
                "run `yanf check --task " + art.ref + "` and get it passing before handing over to verify",
                code="not-checked",
                ref=art.ref,
            )
    if to == "in-pr":
        # The diff may touch more than the plan said: re-check the floors.
        a = risk_mod.assess(repo, art, base=stack_base(art, repo), diff=True)
        if a["below_floor"]:
            rules = a.get("diff_rules") or a.get("scope_rules") or []
            names = "; ".join(r["why"] or ", ".join(r["paths"]) for r in rules)
            raise YanfFail(
                f"the change touches paths with an impact floor of {a['floor']} ({names}), above the task's "
                f"{art.meta.get('impact') or 'unrated'}: `yanf risk set {art.ref} impact={a['floor']} --why \"...\"`",
                code="risk-raised",
                ref=art.ref,
            )
        if risk_mod.awaits_approval(repo.config, art):  # the ship hold
            raise YanfFail(_hold_message(repo.config, art, frm, built=True), code="gated", ref=art.ref)
        report = repo.verify_for(art.ref)
        if report is None or report.meta.get("result") != "PASS":
            raise YanfFail(
                "needs a passing verify report first (`yanf review record " + art.ref + " --verdict PASS`)",
                code="not-verified",
                ref=art.ref,
            )
        if worktree.is_git_project(repo.config):
            _check_verified_commit(repo, art)


def _hold_message(config, task, frm, built=False):
    """The refusal for a task that awaits plan approval: why, and the approval a person gives.

    `built`: it is built and waiting to be opened, not waiting to be built. From `blocked` the
    task goes back to `open` first: approval is given in `open` (or `in-verify`) only.
    """
    ref = task.ref
    approve = f"`yanf gate approve {ref}`"
    subject = risk_mod.approval_subject(config, task)
    note = risk_mod.unlogged_approval(config, task)
    if built:
        return f"{ref} is now {subject}: a person approves it before the pull request ({approve}){note}"
    lead = "high-risk task" if subject == "high risk" else f"{ref} is {subject}"
    if frm == "blocked":
        return (f"{lead}: move it to open first (`yanf advance {ref} open`), then a person must approve "
                f"the plan ({approve}){note}")
    return f"{lead}: a person must approve the plan first ({approve}){note}"


def verified_commit(repo, task):
    """The `commit` the task's PASS verify report recorded, or None (no PASS, or none recorded)."""
    report = repo.verify_for(task.ref)
    if report is None or report.meta.get("result") != "PASS":
        return None
    commit = report.meta.get("commit")
    return commit if isinstance(commit, str) and commit else None


def open_note_path(task):
    """Written by `yanf forge open` when it failed in a way a person has to look at; deleted by
    the next successful open. `{"code", "message", "at", "branch", "commit"}`."""
    return task.path.parent / "updates" / task.ref / "open.json"


def open_failure(repo, task):
    """The task's open note while it still holds the task back, else None.

    Returns `{"note": <the note>}`, or `{"note": None}` for a note that can't be read (not JSON,
    or not an object): that one can't be compared with anything, so it counts as current.
    None when there is no note, when the task is done or discarded or its epic is archived,
    or when the note is stale: its `commit` isn't the commit on the task's PASS verify report
    now (or there is no PASS report), so it describes an open of an older verification.
    `yanf inbox` shows an `open-failed` item, and `yanf next` holds the ship action, exactly
    when this returns a value.
    """
    path = open_note_path(task)
    if not path.is_file() or task.status in ("done", "discarded"):
        return None
    epic = repo.find(f"epic/{task.meta.get('epic')}")
    if epic is not None and epic.status == "archived":
        return None
    try:
        note = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        note = None
    if not isinstance(note, dict):
        return {"note": None}
    report = repo.verify_for(task.ref)
    if report is None or report.meta.get("result") != "PASS":
        return None
    if note.get("commit") != verified_commit(repo, task):
        return None
    return {"note": note}


def origin_tip(config, branch, cwd=None):
    """The sha of `refs/heads/<branch>` on `origin`, or None when origin has no such branch
    or there is no `origin` remote (checked locally first: no host call then).

    `cwd` is where git runs (default: the project root); pass the directory a push of
    the branch would run in, so origin means the same remote for both.

    Reads origin with `git ls-remote` through hostcli, which raises YanfFail `auth`,
    `unreachable` or `rate-limited`. Any other failure, or output that isn't a sha,
    raises YanfFail `git`.
    """
    if not worktree.valid_branch_name(branch):
        raise YanfFail(f"{branch!r} is not a valid branch name", code="no-branch")
    cwd = cwd or config.root
    try:
        remote = worktree._git(cwd, "remote", "get-url", "origin", check=False)
    except worktree._GIT_UNAVAILABLE as e:
        raise YanfFail(f"git remote get-url origin failed: {e}", code="git") from e
    if remote.returncode == 2:  # git's exit code for "No such remote"
        return None
    if remote.returncode != 0:
        raise YanfFail(f"git remote get-url origin failed: {hostcli.redact((remote.stderr or '').strip())}",
                       code="git")
    ref = f"refs/heads/{branch}"
    p = hostcli.run(["git", "ls-remote", "origin", ref], cwd=cwd)
    if not p.ok:
        raise YanfFail(f"git ls-remote origin {ref} failed: {(p.stderr or p.stdout).strip() or f'exit {p.code}'}",
                       code="git")
    # ls-remote matches its pattern against the tail of each ref: keep the exact ref only.
    shas = [line.split("\t", 1)[0] for line in p.stdout.splitlines()
            if line.partition("\t")[2].strip() == ref]
    if not shas:
        return None
    if len(shas) != 1 or not worktree._SHA.fullmatch(shas[0]):
        raise YanfFail(f"git ls-remote origin {ref} gave {p.stdout.strip()!r}, not one commit sha", code="git")
    return shas[0]


def _is_ancestor(cwd, older, newer):
    """True when `older` is an ancestor of `newer`, False when it isn't or this checkout
    doesn't have it (ancestry can't be proved). Raises YanfFail `git` when git fails otherwise."""
    try:
        p = worktree._git(cwd, "merge-base", "--is-ancestor", older, newer, check=False)
        if p.returncode == 0:
            return True
        if p.returncode == 1:
            return False
        if p.returncode == 128 and worktree._git(cwd, "cat-file", "-e", f"{older}^{{commit}}",
                                                 check=False).returncode != 0:
            return None
    except worktree._GIT_UNAVAILABLE as e:
        raise YanfFail(f"git merge-base --is-ancestor failed: {e}", code="git") from e
    raise YanfFail(f"git merge-base --is-ancestor {older} {newer} failed: "
                   f"{(p.stderr or p.stdout).strip() or f'exit {p.returncode}'}", code="git")


def _check_verified_commit(repo, task):
    """In a git project, `in-pr` needs the verified commit (V) at the local tip of the task's
    branch, then origin's branch absent, at V, or at an ancestor of V (an earlier verified
    push, before review fixes). The local check runs first, with no host call."""
    ref = task.ref
    branch = task.meta.get("branch")
    tip = worktree.branch_tip(repo.config.root, branch)
    v = verified_commit(repo, task)
    way_back = (f"to verify the tip: `yanf advance {ref} in-progress`, `yanf check --task {ref}`, "
                f"`yanf advance {ref} in-verify`, then verify again")
    if v != tip:
        what = f"is for {v}" if v else "has no verified commit (none recorded)"
        raise YanfFail(
            f"{ref}'s verify report {what}, but {branch} is at {tip}; {way_back}",
            code="not-verified",
            ref=ref,
        )
    # Read origin where `forge open` pushes from: the task's worktree, or the root without one.
    wt = repo.config.worktree_for(ref)
    cwd = wt if wt.is_dir() else repo.config.root
    theirs = origin_tip(repo.config, branch, cwd=cwd)
    if theirs is None or theirs == v:
        return
    ancestor = _is_ancestor(cwd, theirs, v)
    if ancestor:
        return
    why = "isn't present locally, so it can't be shown to be an ancestor of" if ancestor is None \
        else "is not an ancestor of"
    raise YanfFail(
        f"origin's {branch} is at {theirs}, which {why} the verified commit {v}; a person must look at "
        f"what was pushed there, then bring the local branch to it and verify again ({way_back})",
        code="not-verified",
        ref=ref,
    )


def check_start(repo, task):
    """Raise YanfFail if task can't move from open to in-progress now."""
    _preconditions(repo, task, "open", "in-progress", None)
    busy = conflicting_active(task, repo)
    if busy:
        raise YanfFail(f"conflicts with {', '.join(busy)}, which is still active", code="conflict", ref=task.ref)


def check_evidence(task):
    """The latest `yanf check --task` result saved for a task, or None."""
    p = task.path.parent / "updates" / task.ref / "check.json"
    try:
        return json.loads(p.read_text()) if p.is_file() else None
    except (OSError, ValueError):
        return None


def _task_side_effects(repo, art, frm, to, why):
    out = []
    if to == "blocked":
        art.meta["blocked_reason"] = why
    elif frm == "blocked":
        art.meta["blocked_reason"] = None
    return out


def _archive_verify(repo, art):
    """A fresh build gets a fresh verify: archive any earlier report."""
    report = repo.verify_for(art.ref)
    if report is None:
        return []
    n = 1
    while (report.path.parent / f"verify-{n}.md").exists():
        n += 1
    shutil.move(str(report.path), str(report.path.parent / f"verify-{n}.md"))
    return [f"{art.ref}: previous verify report archived as verify-{n}.md"]


def _epic_rollup(repo, art):
    """Keep epic status in step with its tasks (deterministic, logged)."""
    if art.type != "task":
        return []
    epic = repo.find(f"epic/{art.meta.get('epic')}")
    if epic is None or epic.status == "archived":
        return []
    tasks = repo.tasks_for(epic.meta["name"])
    live = [t for t in tasks if t.status != "discarded"]
    if live and all(t.status == "done" for t in live):
        target = "done"
    elif any(t.status not in ("open",) for t in live):
        target = "in-progress"
    else:
        target = "open"
    if target == epic.status:
        return []
    frm = epic.status
    epic.meta["status"] = target
    epic.meta["updated"] = now_iso()
    epic.save()
    repo.invalidate()
    log.record(repo.config, "advance", ref=epic.ref, frm=frm, to=target, why=f"rollup from {art.ref}")
    return [f"{epic.ref}: {frm} → {target}"]


def progress(repo, epic_name):
    tasks = [t for t in repo.tasks_for(epic_name) if t.status != "discarded"]
    done = sum(1 for t in tasks if t.status == "done")
    return {"done": done, "total": len(tasks), "percent": (done * 100 // len(tasks)) if tasks else 0}


# --------------------------------------------------------------------------
# Next actions
# --------------------------------------------------------------------------


def binding(config, stage):
    """The component bound to a stage, with role slots resolved to agents."""
    s = config.stage(stage)
    b = {}
    for kind in ("script", "skill"):
        if s.get(kind):
            b[kind] = s[kind]
    if s.get("role"):
        b["role"] = s["role"]
        b["agent"] = config.resolve_role(s["role"])
    if s.get("fallback"):
        b["fallback"] = s["fallback"]
    if s.get("steps"):
        steps = []
        for st in s["steps"]:
            st = dict(st)
            if st.get("role"):
                st["agent"] = config.resolve_role(st["role"])
            steps.append(st)
        b["steps"] = steps
    if s.get("gate"):
        b["gate"] = s["gate"]
    return b


def steps_for(repo, task, stage):
    """The steps `stage` runs for one task (prd/extend-role-overlays R2), in order:

    1. the stage's own steps before its last role step;
    2. for `verify` only, one step per matched impact rule with a `reviewer`, in rule order;
    3. one step per `[[extend]]` entry for the stage that matches, in file order;
    4. the stage's last role step, then any own steps after it.

    With no role step, 2 and 3 go at the end. A slot already in the list is not added
    again. Every step has `source`: `stage`, `impact-rule` or `extend`. Role steps have
    `role` and `agent`; the last two sources have `why`. A rule or entry that can't be
    used is `{"source", "status": "error", "message"}` instead of its step. Whenever it
    is unclear whether a step applies (no branch, git failing), it is included.
    """
    cfg = repo.config
    own = []
    for st in cfg.stage(stage).get("steps") or []:
        st = dict(st)  # a copy: the step belongs to the loaded config
        if st.get("role"):
            st["agent"] = cfg.resolve_role(st["role"])
        st["source"] = "stage"
        own.append(st)
    taken = {st["role"] for st in own if st.get("role")}
    added = []
    for st in _added_steps(repo, task, stage):
        if st.get("status") != "error":
            if st["role"] in taken:
                continue
            taken.add(st["role"])
        added.append(st)
    role_steps = [i for i, st in enumerate(own) if st.get("role")]
    if not role_steps:
        return own + added
    return own[:role_steps[-1]] + added + own[role_steps[-1]:]


def _added_steps(repo, task, stage):
    """The impact-rule and [[extend]] steps `steps_for` adds for the task, before duplicates are dropped."""
    cfg = repo.config
    rules, unreadable = _reviewer_rules(cfg) if stage == "verify" else ([], [])
    entries = [e for e in cfg.extensions if e["after"] == stage or (e["problem"] and e["after"] is None)]
    scope = list(task.meta.get("scope") or [])

    # The diff is read only when something needs it: `yanf next` runs often.
    files, doubt = None, False
    if (rules and not unreadable) or any(e["when"] and not e["problem"] for e in entries):
        try:
            files = worktree.branch_files(cfg, task, stack_base(task, repo))
        except YanfFail:  # git can't say what changed, so every rule and entry matches
            doubt = True

    out = [{"source": "impact-rule", "status": "error", "message": m} for m in unreadable]
    matched = rules if doubt or unreadable else _matched_rules(cfg, rules, scope, files)
    for r in matched:
        slot, why = r["reviewer"], r["why"] or ", ".join(r["paths"])
        problem = None
        if not isinstance(slot, str):
            problem = "must be the name of a slot in [roles]"
        elif slot not in cfg.roles:
            problem = f"role slot '{slot}' isn't bound in [roles]"
        elif cfg.builds(slot):
            problem = (f"role slot '{slot}' builds tasks, or is bound to the same agent as a slot that does; "
                       "the author never verifies its own work")
        if problem:
            out.append({"source": "impact-rule", "status": "error",
                        "message": f"impact rule ({why}) reviewer: {problem}"})
        else:
            out.append({"role": slot, "agent": cfg.resolve_role(slot), "source": "impact-rule", "why": why})

    for e in entries:
        if e["problem"]:
            out.append({"source": "extend", "status": "error", "message": f"extend {e['n']}: {e['problem']}"})
            continue
        why = _entry_match(e["when"], scope, files, doubt)
        if why:
            out.append({"role": e["role"], "agent": cfg.resolve_role(e["role"]), "source": "extend", "why": why})
    return out


def _reviewer_rules(cfg):
    """The impact rules that name a reviewer, in rule order, and what makes the rules unreadable.

    `risk.impact_rules` and `risk.floor` raise on a rule that isn't a table, so the raw
    rules are checked first. When any message comes back, the rules returned are every
    table with a `reviewer`: the caller can't match them, so it includes them all.
    """
    risk = cfg.raw.get("risk")
    raw = risk.get("impact_rule") if isinstance(risk, dict) else None
    if raw is None:
        return [], []
    if not isinstance(raw, list):
        return [], ["impact_rule must be an array of tables ([[risk.impact_rule]])"]
    problems = []
    for i, r in enumerate(raw, 1):
        if not isinstance(r, dict):
            problems.append(f"impact rule {i} must be a table ([[risk.impact_rule]])")
        elif isinstance(r.get("paths"), list) and not all(isinstance(p, str) for p in r["paths"]):
            problems.append(f"impact rule {i}: `paths` must be a list of globs")
    if problems:
        return [{"paths": [p for p in _as_list(r.get("paths")) if isinstance(p, str)], "why": r.get("why", ""),
                 "reviewer": r["reviewer"]} for r in raw if isinstance(r, dict) and r.get("reviewer")], problems
    return [r for r in risk_mod.impact_rules(cfg) if r["reviewer"]], []


def _as_list(value):
    return value if isinstance(value, list) else []


def _matched_rules(cfg, rules, scope, files):
    """Those of `rules` the task matches by its scope or by its changed files; either is enough."""
    if not rules:
        return []
    hits = risk_mod.floor(cfg, scope, exact=False)[1]
    if files is not None:
        hits = hits + risk_mod.floor(cfg, files, exact=True)[1]
    # floor returns copies with `matched` added; the rules themselves keep rule order.
    hits = [{k: v for k, v in h.items() if k != "matched"} for h in hits]
    return [r for r in rules if r in hits]


def _entry_match(globs, scope, files, doubt):
    """Why an [[extend]] entry applies to the task (`always`, or a glob), or None when it doesn't."""
    if not globs:
        return "always"
    if doubt or (files is None and not scope):
        return ", ".join(globs)  # nothing to test against: the step is included
    for g in globs:
        if files is not None:
            if any(glob_match(g, f) for f in files):
                return g
        elif any(risk_mod.globs_overlap(g, s) for s in scope):
            return g
    return None


def _action(config, stage, ref, why, **extra):
    a = {"stage": stage, "ref": ref, "why": why, "component": binding(config, stage)}
    a.update(extra)
    return a


def _task_action(repo, stage, task, why, **extra):
    """An action on one task: where the stage has `steps`, they are the task's own list (`steps_for`)."""
    a = _action(repo.config, stage, task.ref, why, **extra)
    if a["component"].get("steps"):
        a["component"]["steps"] = steps_for(repo, task, stage)
    return a


def held_ships(repo):
    """Refs of the verified tasks whose ship action `next_actions` holds back: `yanf forge open`
    failed for them and left a note (`open_failure`), so they wait in the inbox for a person."""
    if "ship" not in repo.config.stages:
        return []
    return [t.ref for t in repo.all("task") if t.status == "in-verify" and _verified(repo, t)
            and open_failure(repo, t) is not None]


def _verified(repo, task):
    report = repo.verify_for(task.ref)
    return report is not None and report.meta.get("result") == "PASS"


def next_actions(repo):
    """Everything a component could do now, in lifecycle order."""
    cfg = repo.config
    maintenance = risk_mod.check_maintenance(cfg)  # up front: a bad value shows even with no task
    stages = cfg.stages
    acts = []

    def on(stage):
        return stage in stages

    if on("intake"):
        for i in repo.all("intake"):
            if i.status == "new":
                acts.append(_action(cfg, "intake", i.ref, "untriaged intake item"))

    if on("define"):
        for p in repo.all("prd"):
            if p.status == "draft":
                acts.append(_action(cfg, "define", p.ref, "PRD is a draft"))

    if on("plan"):
        for p in repo.all("prd"):
            if p.status != "approved":
                continue
            epic = repo.epic_for_prd(p.meta["name"])
            if maintenance and epic is not None and epic.meta["name"] == maintenance["epic"]:
                # Its tasks are made one per bug (`yanf new task --intake`), never by a plan
                # pass, so having none is its usual state: no plan action for it or its PRD.
                continue
            if epic is None:
                acts.append(_action(cfg, "plan", p.ref, "approved PRD has no epic"))
            elif epic.status != "archived" and not repo.tasks_for(epic.meta["name"]):
                acts.append(_action(cfg, "plan", epic.ref, "epic has no tasks yet"))

    if on("sync") and cfg.tracker != "markdown":
        for a in repo.all("epic") + repo.all("task"):
            # done too: sync makes no issue for finished work, so the offer would never clear
            if a.status not in ("done", "archived", "discarded") and not a.meta.get("tracker_ref"):
                acts.append(_action(cfg, "sync", a.ref, f"not yet in {cfg.tracker}"))

    offered = []  # open tasks already offered for build in this pass
    for t in repo.all("task"):
        st = t.status
        if st == "open" and on("build"):
            pending = blockers(t, repo)
            busy = conflicting_active(t, repo)
            if pending or busy:
                continue
            if risk_mod.awaits_approval(cfg, t):
                continue  # the build hold: waiting on a person; shows in the inbox
            if _clashes(t, offered):
                continue  # offered next time, once the conflicting task is done
            offered.append(t)
            base = stack_base(t, repo)
            act = _task_action(repo, "build", t, "ready to build", base=base)
            slot = t.meta.get("role")
            if slot and slot in cfg.builder_slots:
                act["component"] = {**act["component"], "role": slot, "agent": cfg.resolve_role(slot)}
            acts.append(act)
        elif st == "in-verify":
            if _verified(repo, t):
                # A failed open waits in the inbox (`open-failed`); offering it again would only repeat it.
                # The ship hold: a task whose rating was raised in verify waits for its approval
                # (`approve-plan` in the inbox).
                if on("ship") and open_failure(repo, t) is None and not risk_mod.awaits_approval(cfg, t):
                    acts.append(_task_action(repo, "ship", t, "verified; open the pull request",
                                             base=stack_base(t, repo)))
            elif on("verify"):
                acts.append(_task_action(repo, "verify", t, "built; needs verify"))

    return acts


def _clashes(task, others):
    """True if task can't run alongside any of others (conflicts or serial)."""
    if not others:
        return False
    if task.meta.get("parallel") is False or any(o.meta.get("parallel") is False for o in others):
        return True
    mine = set(task.meta.get("conflicts_with") or [])
    return any(o.ref in mine or task.ref in set(o.meta.get("conflicts_with") or []) for o in others)


def stack_base(task, repo):
    """Branch to build on: a prerequisite still in review (stacked PR), else main."""
    for d in task.meta.get("depends_on") or []:
        dep = repo.find(str(d))
        if dep is not None and dep.status == "in-pr" and dep.meta.get("branch"):
            return dep.meta["branch"]
    return repo.config.base_branch


def open_tasks(repo):
    return [t for t in repo.all("task") if t.status not in TASK_CLOSED]
