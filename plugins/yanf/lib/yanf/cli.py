"""yanf command-line interface.

Every command returns a Result: one JSON object with --json, short markdown
otherwise. Exit codes: 0 ok, 1 expected failure, 2 usage/environment error.
"""

import argparse
import json
import os
import re
import stat
import sys
import tempfile
from pathlib import Path

from . import __version__
from . import check as check_mod
from . import components as components_mod
from . import gates, hooks as hooks_mod, inbox as inbox_mod, lifecycle, log, readiness as readiness_mod
from . import packet as packet_mod, roles as roles_mod, statecommit, worktree as worktree_mod
from . import forge as forge_mod, report as report_mod, risk as risk_mod, rules as rules_mod
from .artifacts import Repo, normalize_ref
from .config import CONFIG_NAME, STATE_DIR, Config, find_root, template_path
from .deps import waves
from .errors import YanfError, YanfFail
from .output import Result, error_result, table
from .schemas import TEMPLATES
from .trackers import common as tracker_common, get_tracker
from .util import actor, as_list, check_name, check_value, now_iso
from .validate import validate_artifact, validate_repo

# ---------------------------------------------------------------------------
# helpers


def _config(args):
    """The project's configuration, with the profile this command selects.

    The one place the selection is read: `--profile`, else YANF_PROFILE; the flag wins, and
    an empty value is the base composition. Config.load raises `unknown-profile` or
    `bad-config` here, before any state is read or written. `yanf init` and `yanf hook`
    don't come through here, so neither follows a selection.
    """
    root = find_root(getattr(args, "root", None))
    profile = getattr(args, "profile", None)
    if profile is None:
        profile = os.environ.get("YANF_PROFILE")
    return Config.load(root, profile=profile or None)


def _repo(args):
    return Repo(_config(args))


def _rel(repo, p):
    try:
        return str(Path(p).relative_to(repo.root))
    except ValueError:
        return str(p)


# ---------------------------------------------------------------------------
# init


def cmd_init(args):
    import tomllib  # here, not at the top: T-178 keeps its edit inside this function

    root =Path(getattr(args, "root", None) or ".").resolve()
    cfg_path = root / CONFIG_NAME
    created = []
    if cfg_path.exists() and not args.force:
        raise YanfFail(f"{CONFIG_NAME} already exists (use --force to overwrite)", code="exists")
    template = template_path()
    text = template.read_text(encoding="utf-8")
    if args.tracker:
        text = text.replace('tracker = "markdown"', f'tracker = "{args.tracker}"', 1)
    try:  # parsed before anything is written: a broken template or replacement writes nothing
        tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise YanfError(f"the {CONFIG_NAME} built from the template {template} isn't valid TOML: {e}",
                        code="bad-config") from None
    cfg_path.write_text(text, encoding="utf-8")
    created.append(CONFIG_NAME)
    state = root / STATE_DIR
    for d in ("intake", "prds", "epics"):
        (state / d).mkdir(parents=True, exist_ok=True)
        keep = state / d / ".gitkeep"
        if not keep.exists():
            keep.write_text("")
        created.append(f"{STATE_DIR}/{d}/")
    gi = state / ".gitignore"
    if not gi.exists():
        gi.write_text("cache/\nworktrees/\n")
        created.append(f"{STATE_DIR}/.gitignore")
    cfg = Config.load(root)
    log.record(cfg, "init", tracker=cfg.tracker)
    return Result(
        data={"root": str(root), "created": created, "tracker": cfg.tracker},
        next=["add your checks under [feedback] in yanf.toml", "yanf readiness", 'yanf new prd <name> --title "..."'],
        render=lambda r: "Initialized YANF in " + r.data["root"] + "\n" + "\n".join(f"  + {c}" for c in created),
    )


# ---------------------------------------------------------------------------
# new


# Values `yanf new` writes to frontmatter, by kind: (attribute, the name a refusal gives it).
# Checked on the text as given, before as_list or normalize_ref strips it.
_NEW_VALUES = {
    "intake": (("title", "the title"), ("source", "--source")),
    "prd": (("title", "--title"), ("intake", "--intake")),
    "epic": (("title", "--title"),),
    "task": (("title", "the title"), ("risk_why", "--risk-why"), ("scope", "--scope"), ("intake", "--intake")),
}


def _task_intake(repo, args):
    """The intake item `yanf new task --intake` links the task to, or None without `--intake`.

    A maintenance task is the one place an approved bug turns into work, so every refusal comes
    here, in this order, before the epic is looked up and before anything is written:

        no-maintenance   1  --intake, and no [maintenance] table
        not-maintenance  1  --intake, and another epic than the maintenance epic
        needs-intake     1  the maintenance epic, and no --intake
        usage            1  --scope, --impact or --likelihood missing or empty
        not-found        2  no such intake item
        exists           1  a task that isn't discarded already names the item
        gated            1  the item isn't a bug, or isn't triaged
        invalid          1  the item doesn't meet its contract, so it couldn't be promoted

    Without `--intake`, a task in any other epic is created as before. `exists` sees only this
    checkout's tasks.
    """
    maintenance = repo.config.maintenance
    given = args.intake is not None
    if not given:
        if maintenance is not None and args.epic == maintenance["epic"]:
            raise YanfFail(f"epic/{args.epic} is the maintenance epic: a task there fixes one approved bug; "
                           "name it with --intake I-NNN", code="needs-intake")
        return None
    if maintenance is None:
        raise YanfFail(f"--intake links a maintenance task to its bug, and {CONFIG_NAME} has no [maintenance] "
                       "table", code="no-maintenance")
    if args.epic != maintenance["epic"]:
        raise YanfFail(f"--intake is for tasks in the maintenance epic ({maintenance['epic']}), not "
                       f"epic/{args.epic}", code="not-maintenance")
    missing = [flag for flag, value in (("--scope", as_list(args.scope)), ("--impact", args.impact),
                                        ("--likelihood", args.likelihood)) if not value]
    if missing:
        raise YanfFail(f"a maintenance task is created scoped and rated: give {', '.join(missing)}", code="usage")
    ref = normalize_ref(args.intake)
    item = repo.find(ref)
    if item is None or item.type != "intake":
        raise YanfError(f"no intake item {ref!r}", code="not-found", ref=ref)
    taken = [t.ref for t in repo.all("task") if t.status != "discarded" and t.meta.get("intake") == item.ref]
    if taken:
        raise YanfFail(f"{', '.join(taken)} already fixes {item.ref}; one task fixes an intake item (discard "
                       "that task first to plan it again)", code="exists", ref=item.ref)
    if item.meta.get("kind") != "bug" or item.status != "triaged":
        raise YanfFail(f"{item.ref} is a {item.meta.get('kind')} with status '{item.status}'; a maintenance "
                       "task fixes a triaged bug", code="gated", ref=item.ref)
    # Room for a later refusal on the item (discovery-profile's `in-discovery`) goes here.
    problems = [i["message"] for i in validate_artifact(item, repo) if i["severity"] == "error"]
    if problems:
        raise YanfFail(f"{item.ref} doesn't meet its contract, so it can't be promoted: {'; '.join(problems)}",
                       code="invalid", ref=item.ref)
    return item


def cmd_new(args):
    for attr, what in _NEW_VALUES.get(args.kind, ()):
        check_value(getattr(args, attr, None), what)
    repo = _repo(args)
    now = now_iso()
    kind = args.kind
    item = None  # the intake item a maintenance task fixes
    if kind == "intake":
        id_ = repo.next_id("intake")
        meta = {"id": id_, "title": args.title, "kind": args.type, "status": "new", "source": args.source,
                "created": now, "updated": now}
        body = TEMPLATES["intake"].format(title=args.title, description=args.description or "")
        art = repo.create("intake", id_, repo.path_for("intake", id_=id_), meta, body)
        nxt = [f"triage: yanf advance {id_} triaged"]
    elif kind == "prd":
        name = check_name(args.name, "PRD name")
        meta = {"name": name, "title": args.title or name.replace("-", " ").capitalize(), "status": "draft",
                "created": now, "updated": now, "approved_by": None, "approved_at": None}
        if args.intake:
            meta["intake"] = normalize_ref(args.intake)
        body = TEMPLATES["prd"].format(title=meta["title"])
        art = repo.create("prd", f"prd/{name}", repo.path_for("prd", name=name), meta, body)
        nxt = [f"fill in {_rel(repo, art.path)}", f"yanf validate {art.ref}", f"yanf advance {art.ref} in-review"]
    elif kind == "epic":
        name = check_name(args.name, "epic name")
        prd_name = args.prd or name
        prd = repo.get(f"prd/{prd_name}")
        if prd.status not in ("approved", "done") or not prd.meta.get("approved_by"):
            raise YanfFail(
                f"{prd.ref} isn't approved (it is '{prd.status}'); planning starts after a person runs "
                f"`yanf gate approve {prd.ref}`",
                code="gated",
                ref=prd.ref,
            )
        meta = {"name": name, "title": args.title or prd.meta.get("title"), "prd": prd_name, "status": "open",
                "created": now, "updated": now, "tracker_ref": None}
        body = TEMPLATES["epic"].format(title=meta["title"], prd=prd.ref)
        art = repo.create("epic", f"epic/{name}", repo.path_for("epic", name=name), meta, body)
        nxt = [f"fill in {_rel(repo, art.path)}", f'yanf new task {name} "<title>"']
    elif kind == "task":
        risk_mod.check_maintenance(repo.config)  # the hint below reads it: refuse before anything is written
        item = _task_intake(repo, args)
        epic = repo.get(f"epic/{args.epic}")
        if epic.status in ("done", "archived"):
            raise YanfFail(f"{epic.ref} is {epic.status}", code="closed", ref=epic.ref)
        id_ = repo.next_id("task")
        deps = [normalize_ref(d) for d in as_list(args.depends)]
        conflicts = [normalize_ref(d) for d in as_list(args.conflicts)]
        for d in deps + conflicts:
            if repo.find(d) is None:
                raise YanfFail(f"no task {d}", code="dangling-ref", ref=d)
        impact = args.impact
        fl, fl_rules = risk_mod.floor(repo.config, as_list(args.scope), exact=False)
        raised = None
        if fl and risk_mod.rank(impact) < risk_mod.rank(fl):
            raised = (impact, fl, "; ".join(r["why"] or ", ".join(r["paths"]) for r in fl_rules))
            impact = fl
        tier = risk_mod.tier(repo.config.risk_matrix, impact, args.likelihood)
        meta = {
            "id": id_, "title": args.title, "epic": epic.meta["name"], "status": "open",
            "created": now, "updated": now,
            "depends_on": deps, "conflicts_with": conflicts, "parallel": not args.serial,
            "scope": as_list(args.scope),
            "impact": impact, "likelihood": args.likelihood, "risk": tier, "risk_why": args.risk_why,
            "branch": f"yanf/{epic.meta['name']}/{id_}", "tracker_ref": None,
        }
        if args.role:
            if args.role not in repo.config.builder_slots:
                raise YanfFail(f"role {args.role!r} isn't a builder; builders: "
                               f"{', '.join(repo.config.builder_slots)} (add it to [stage.build].roles)",
                               code="bad-role")
            meta["role"] = args.role
        if item is not None:
            meta["intake"] = item.ref
        body = TEMPLATES["task"].format(id=id_, title=args.title)
        art = repo.create("task", id_, repo.path_for("task", id_=id_, epic=epic.meta["name"]), meta, body)
        nxt = [f"fill in {_rel(repo, art.path)}", f"yanf deps {epic.meta['name']}"]
        if raised:
            nxt.insert(0, f"impact raised from {raised[0] or 'unrated'} to {raised[1]} by the scope's impact rules "
                          f"({raised[2]})")
        subject = risk_mod.approval_subject(repo.config, art)  # None: no plan approval needed
        if subject:
            nxt.append(f"{subject}: a person approves the plan with `yanf gate approve {id_}`")
    else:  # pragma: no cover - argparse restricts choices
        raise YanfError(f"unknown artifact type {kind}")
    log.record(repo.config, "new", ref=art.ref, type=art.type)
    linked = {}
    if item is not None:  # after the task file and its event: the item's normal transition, logged
        lifecycle.advance(repo, item.ref, "promoted")
        linked = {"intake": item.ref}
    warnings = validate_artifact(repo.get(art.ref), repo)
    return Result(
        data={**art.summary(), **linked, "issues": warnings},
        next=nxt,
        render=lambda r: f"Created {art.ref} → {_rel(repo, art.path)}",
    )


# ---------------------------------------------------------------------------
# show / validate / status


def cmd_show(args):
    repo = _repo(args)
    art = repo.get(args.ref)
    data = {**art.summary(), "meta": art.meta, "sections": art.sections()}
    return Result(data=data, render=lambda r: art.path.read_text(encoding="utf-8"))


def cmd_validate(args):
    repo = _repo(args)
    risk_mod.check_maintenance(repo.config)  # up front: a bad value shows even with no task
    arts, issues = validate_repo(repo, [normalize_ref(r) for r in args.refs] if args.refs else None)
    errors = [i for i in issues if i["severity"] == "error"]
    warnings = [i for i in issues if i["severity"] != "error"]

    def render(r):
        if not issues:
            return f"✓ {len(arts)} artifact(s) valid"
        lines = [f"{len(errors)} error(s), {len(warnings)} warning(s) in {len(arts)} artifact(s)"]
        for i in issues:
            mark = "✗" if i["severity"] == "error" else "!"
            lines.append(f"  {mark} {i['ref']}: {i['message']}")
        return "\n".join(lines)

    return Result(data={"checked": len(arts), "issues": issues}, failed=bool(errors), render=render)


def cmd_status(args):
    repo = _repo(args)
    by = {}
    for t in ("intake", "prd", "epic", "task"):
        counts = {}
        for a in repo.all(t):
            counts[a.status] = counts.get(a.status, 0) + 1
        by[t] = counts
    epics = []
    for e in repo.all("epic"):
        epics.append({"ref": e.ref, "title": e.meta.get("title"), "status": e.status,
                      **lifecycle.progress(repo, e.meta["name"])})
    blocked = [{"ref": t.ref, "why": t.meta.get("blocked_reason")} for t in repo.all("task") if t.status == "blocked"]
    waiting = len(inbox_mod.items(repo))
    data = {"counts": by, "epics": epics, "blocked": blocked, "inbox": waiting,
            "tracker": repo.config.tracker, "next_actions": len(lifecycle.next_actions(repo))}

    def render(r):
        out = ["## Status"]
        for t, c in by.items():
            if c:
                out.append(f"- {t}: " + ", ".join(f"{k} {v}" for k, v in sorted(c.items(), key=lambda x: str(x[0]))))
        if epics:
            out.append("")
            out.append(table([(e["ref"], e["status"], f"{e['done']}/{e['total']} ({e['percent']}%)") for e in epics],
                             ["Epic", "Status", "Done"]))
        if blocked:
            out.append("\nBlocked: " + ", ".join(f"{b['ref']} ({b['why']})" for b in blocked))
        out.append(f"\nInbox: {waiting} item(s) need a person · next: {data['next_actions']} action(s) ready")
        return "\n".join(out)

    return Result(data=data, render=render, next=["yanf inbox", "yanf next"])


# ---------------------------------------------------------------------------
# next / advance / gate / deps


def cmd_next(args):
    repo = _repo(args)
    acts = lifecycle.next_actions(repo)
    if repo.config.profile:  # without a selection the key is absent and the output unchanged
        acts = [{**a, "profile": repo.config.profile} for a in acts]
    if args.stage:
        acts = [a for a in acts if a["stage"] == args.stage]
    if args.limit:
        acts = acts[: args.limit]
    # Verified tasks whose `yanf forge open` failed: no ship action until a person has looked.
    held = lifecycle.held_ships(repo) if args.stage in (None, "ship") else []
    waiting = f"Waiting in `yanf inbox` after a failed `yanf forge open`: {', '.join(held)}"

    def render(r):
        if not acts:
            out = "Nothing ready to run. Check `yanf inbox` for what's waiting on a person."
            return f"{out}\n{waiting}" if held else out
        rows = []
        for a in acts:
            c = a["component"]
            comp = c.get("skill") or c.get("script") or ("steps" if c.get("steps") else "")
            role = f"{c['role']} → {c.get('agent')}" if c.get("role") else ""
            rows.append((a["stage"], a["ref"], a["why"], comp, role))
        out = table(rows, ["Stage", "Ref", "Why", "Component", "Role"])
        return f"{out}\n\n{waiting}" if held else out

    return Result(data=acts, render=render, next=["yanf inbox"] if held else [])


def cmd_advance(args):
    if args.status == "blocked":  # the one move that writes the reason to the file (blocked_reason)
        check_value(args.why, "--why")
    repo = _repo(args)
    art, side = lifecycle.advance(repo, normalize_ref(args.ref), args.status, args.why,
                                  allow_unchecked=args.allow_unchecked)
    return Result(
        data={**art.summary(), "side_effects": side},
        render=lambda r: f"{art.ref} → {art.status}" + "".join(f"\n  · {s}" for s in side),
    )


def cmd_gate(args):
    if args.action == "approve":
        check_value(args.as_, "--as")
        check_value(args.quote, "--quote")
        if not args.as_:
            actor(check=True)  # the approval's name, when --as doesn't give one
    repo = _repo(args)
    ref = normalize_ref(args.ref)
    if args.action == "check":
        g = gates.check(repo, ref)
        return Result(data=g, failed=not g["approved"],
                      render=lambda r: f"{ref}: {'approved by ' + str(g['approved_by']) if g['approved'] else 'not approved'}"
                      if g.get("required", True) else f"{ref}: no approval needed ({g.get('risk') or 'unrated'} risk)")
    g = gates.approve(repo, ref, args.as_, via=args.via, quote=args.quote)
    return Result(data=g, render=lambda r: f"✓ {ref} approved by {g['approved_by']}"
                  + (" (in chat)" if g.get("approved_via") == "chat" else ""),
                  next=["yanf next"])


def cmd_deps(args):
    repo = _repo(args)
    epic = repo.get(f"epic/{args.epic}")
    tasks = [t for t in repo.tasks_for(epic.meta["name"]) if t.status != "discarded"]
    w = waves(tasks)
    order = [r for wave in w for r in wave]
    status = {t.ref: t.status for t in tasks}

    def render(r):
        if not w:
            return f"{epic.ref} has no tasks"
        return "\n".join(f"Wave {i}: " + ", ".join(f"{t} ({status[t]})" for t in wave) for i, wave in enumerate(w, 1))

    return Result(data={"epic": epic.ref, "waves": w, "order": order}, render=render)


def cmd_start(args):
    """Start building a task: its own worktree and branch, then in-progress."""
    repo = _repo(args)
    task = repo.get(normalize_ref(args.task))
    if task.type != "task":
        raise YanfFail(f"{task.ref} is not a task", code="bad-type", ref=task.ref)
    if task.status not in ("open", "in-progress"):
        raise YanfFail(f"{task.ref} is '{task.status}'; only open tasks can be started", code="bad-state",
                       ref=task.ref)
    if task.status == "open":
        lifecycle.check_start(repo, task)
    base = args.base or lifecycle.stack_base(task, repo)
    path, created = worktree_mod.create(repo.config, task, base)
    side = []
    if task.status == "open":
        task, side = lifecycle.advance(repo, task.ref, "in-progress")
    data = {**task.summary(), "worktree": str(path), "branch": task.meta.get("branch"), "base": base,
            "created": created, "side_effects": side}
    return Result(
        data=data,
        next=[f"cd {path}", f"build, then: yanf check --task {task.ref}", f"yanf advance {task.ref} in-verify"],
        render=lambda r: (f"{task.ref} in-progress on {data['branch']} (from {base})\n"
                          f"  worktree: {path}{'' if created else ' (reused)'}"),
    )


# ---------------------------------------------------------------------------
# components / check / inbox / readiness


def cmd_components(args):
    cfg = _config(args)
    rep = components_mod.report(cfg)
    errors = [i for i in rep["issues"] if i["severity"] == "error"]

    def render(r):
        out = [f"tracker: {rep['tracker']} · forge: {rep['forge']}", ""]
        rows = []
        for s in rep["stages"]:
            if not s["components"]:
                rows.append((s["stage"], s.get("note", ""), "", ""))
            for c in s["components"]:
                what = c.get("skill") or c.get("script") or c.get("fallback") or (
                    f"{c['role']} → {c.get('agent')}" if c.get("role") else "")
                label = f"step {c['step']}: " if c.get("step") else ("fallback: " if c.get("fallback") else "")
                rows.append((s["stage"], label + what, c["status"], c.get("detail", "")))
        out.append(table(rows, ["Stage", "Component", "Status", "Detail"]))
        if rep["unused_roles"]:
            out.append("\nUnused role slots: " + ", ".join(rep["unused_roles"]))
        for i in rep["issues"]:
            out.append(f"{'✗' if i['severity'] == 'error' else '!'} {i['stage']}: {i['message']}")
        return "\n".join(out)

    return Result(data=rep, failed=bool(errors), render=render)


def cmd_check(args):
    repo = _repo(args)
    task = repo.get(normalize_ref(args.task)) if args.task else None
    cwd = args.cwd
    if cwd is None and task is not None and repo.config.worktree_for(task.ref).is_dir():
        cwd = str(repo.config.worktree_for(task.ref))  # check the task's code, wherever yanf is run from
    if cwd is None:
        cwd = str(repo.config.work_dir)
    # Task evidence (R11): what was checked, read before the run in the directory it runs in.
    state = tracked = None
    if task is not None:
        state = {"head": None, "branch": None, "clean": None}
        if worktree_mod.is_git_project(repo.config):
            state = worktree_mod.head_state(cwd)
            tracked = worktree_mod.tracked_changes(cwd)
    rep = check_mod.run(repo.config, suite=args.suite, only=as_list(args.only) or None, cwd=cwd)
    rep["cwd"] = cwd
    saved = None
    if task is not None:
        if state["head"] is not None and (worktree_mod.head_sha(cwd) != state["head"] or tracked is None
                                          or worktree_mod.tracked_changes(cwd) != tracked):
            state["head"] = None  # HEAD or tracked files changed during the run: no single commit was checked
        rep.update(state)
        saved = _rel(repo, check_mod.save_for_task(repo, task, rep))
        rep["saved_to"] = saved

    def render(r):
        lines = []
        for c in rep["checks"]:
            lines.append(f"{'✓' if c['ok'] else '✗'} {c['name']} ({c['seconds']}s): {c['command']}")
            for s in (c.get("summary") or [])[:5]:
                lines.append(f"    {s}")
        lines.append(f"{'PASS' if rep['ok'] else 'FAIL'} in {rep['total_seconds']}s"
                     + (f" (over the {rep['budget_seconds']}s budget)" if rep["over_budget"] else ""))
        if saved:
            lines.append(f"saved to {saved}")
        return "\n".join(lines)

    return Result(data=rep, failed=not rep["ok"], render=render)


def cmd_inbox(args):
    repo = _repo(args)
    items = inbox_mod.items(repo)

    def render(r):
        if not items:
            return "Inbox empty: nothing needs you right now."
        out = [f"{len(items)} item(s) need you"]
        for i in items:
            age = f"{i['age_days']}d" if i["age_days"] is not None else "?"
            out.append(f"  [{i['kind']}] {i['ref']} {i.get('title') or ''} — {i['why']} ({age})")
            out.append(f"      → {i['action']}")
        return "\n".join(out)

    return Result(data=items, render=render)


def cmd_readiness(args):
    repo = _repo(args)
    if args.run:
        try:
            check_mod.run(repo.config)
        except YanfFail:
            pass  # reported by the feedback check itself
    rep = readiness_mod.assess(repo.config)

    def render(r):
        icon = {"pass": "✓", "warn": "!", "fail": "✗", "skip": "–"}
        out = [f"Readiness: {rep['score']}/100", ""]
        for c in rep["checks"]:
            out.append(f"{icon[c['status']]} {c['label']}: {c['detail']}")
        if rep["fixes"]:
            out.append("\nFix first:")
            out += [f"  {n}. {f}" for n, f in enumerate(rep["fixes"][:5], 1)]
        return "\n".join(out)

    return Result(data=rep, render=render)


# ---------------------------------------------------------------------------
# review / tracker / log


def cmd_review(args):
    reviewer = actor(check=True)  # first of all: it is the report's `reviewer`
    repo = _repo(args)
    task = repo.get(normalize_ref(args.task))
    if task.type != "task":
        raise YanfFail(f"{task.ref} is not a task", code="bad-type", ref=task.ref)
    if task.status != "in-verify":
        raise YanfFail(f"{task.ref} is '{task.status}'; reviews are recorded while it is in-verify",
                       code="bad-state", ref=task.ref)
    verdict = args.verdict.upper()
    evidence = task.path.parent / "updates" / task.ref / "check.json"
    check_ok, saved = None, {}
    if evidence.is_file():
        try:
            saved = json.loads(evidence.read_text())
        except ValueError:
            saved = None
        if isinstance(saved, dict):
            check_ok = bool(saved.get("ok"))
        else:
            saved = {}
    # In a git project the report binds the commit it reviewed: the tip of the
    # task's branch in the control checkout, always read from git (PRD R12).
    git = worktree_mod.is_git_project(repo.config)
    commit, bound = None, check_ok is True
    if git and verdict == "PASS":
        commit = worktree_mod.branch_tip(repo.config.root, task.meta.get("branch"))  # no-branch / git
        wt = repo.config.worktree_for(task.ref)
        if wt.exists() and not worktree_mod.is_clean_strict(wt):
            raise YanfFail(f"{task.ref}'s worktree {wt} has uncommitted changes; commit or remove them, "
                           f"then run `yanf check --task {task.ref}` again", code="dirty", ref=task.ref)
        head, branch, checked_branch = saved.get("head"), task.meta.get("branch"), saved.get("branch")
        same_branch = checked_branch is None or checked_branch == branch  # None: a detached HEAD
        bound = (check_ok is True and saved.get("clean") is True and isinstance(head, str) and head == commit
                 and same_branch)
        if check_ok is True and not bound and not args.allow_unchecked:
            if head != commit:
                why = f"is for {head or 'no commit'}"
            elif not same_branch:
                why = f"ran on branch {checked_branch!r}, not {branch!r}"
            else:
                why = "was run with uncommitted changes"
            raise YanfFail(
                f"PASS needs check evidence for the branch tip: the check {why}, and "
                f"{branch} is at {commit}. Run `yanf check --task {task.ref}` again",
                code="not-checked", ref=task.ref,
            )
    elif git:
        try:
            commit = worktree_mod.branch_tip(repo.config.root, task.meta.get("branch"))
        except YanfFail:
            commit = None  # a FAIL is never refused for a missing commit
    if verdict == "PASS" and check_ok is not True and not args.allow_unchecked:
        raise YanfFail(
            f"PASS needs passing check evidence: run `yanf check --task {task.ref}` first "
            "(or --allow-unchecked, which is recorded in the report)",
            code="not-checked", ref=task.ref,
        )
    path = repo.path_for("verify", epic=task.meta["epic"], id_=task.ref)
    if path.exists():
        raise YanfFail(f"{task.ref} already has a verify report for this build", code="exists", ref=task.ref)
    findings = "\n".join(f"- {f}" for f in (args.finding or [])) or "None."
    meta = {"task": task.ref, "result": verdict, "created": now_iso(), "reviewer": reviewer,
            "check_evidence": _rel(repo, evidence) if evidence.is_file() else None,
            "checks_passed": check_ok, "unchecked": bool(args.allow_unchecked and not bound),
            "commit": commit}
    body = TEMPLATES["verify"].format(task=task.ref, result=verdict, summary=args.summary or "", findings=findings)
    if args.guide:
        body = body.rstrip("\n") + "\n\n## Review Guide\n\n" + "\n".join(f"- {g}" for g in args.guide) + "\n"
    art = repo.create("verify", f"verify/{task.ref}", path, meta, body)
    log.record(repo.config, "review", ref=task.ref, result=verdict)
    side = []
    if verdict == "FAIL":
        _, side = lifecycle.advance(repo, task.ref, "in-progress", why="verify failed")
        side.insert(0, f"{task.ref}: back to in-progress for fixes")
    nxt = [f"yanf advance {task.ref} in-pr"] if verdict == "PASS" else [f"fix, then yanf advance {task.ref} in-verify"]
    return Result(data={**art.summary(), "side_effects": side}, next=nxt,
                  render=lambda r: f"Recorded {verdict} for {task.ref}" + "".join(f"\n  · {s}" for s in side))


def cmd_packet(args):
    repo = _repo(args)
    kind, text = packet_mod.build(repo, normalize_ref(args.ref))
    return Result(data={"ref": normalize_ref(args.ref), "kind": kind, "markdown": text}, render=lambda r: text)


def cmd_role(args):
    cfg = _config(args)
    out = roles_mod.new(cfg, args.slot, args.description)
    return Result(
        data=out,
        next=[f"write the charter in {out['agent']}", f"fill in {out['skill']}",
              f"bind it to a stage in yanf.toml (role = \"{out['slot']}\")", "yanf components"],
        render=lambda r: f"Role {out['slot']}: {out['agent']}, {out['skill']}\n  yanf.toml [roles]: {out['binding']}",
    )


def cmd_commit(args):
    cfg = _config(args)
    res = statecommit.commit(cfg, if_auto=args.if_auto, dry_run=args.dry_run, trailers=args.trailer)

    def render(r):
        if res["committed"]:
            return f"Committed {len(res['files'])} file(s) as {res['commit']} on {res['branch']}: {res['subject']}"
        if not res["files"]:
            return "Lifecycle state is committed; nothing to do."
        lines = [f"Not committed ({res['reason']}). Changed:"] + [f"  {f}" for f in res["files"]]
        lines.append(f"Message would be: {res['subject']}")
        return "\n".join(lines)

    nxt = ["yanf commit"] if res["files"] and not res["committed"] and not args.dry_run else []
    return Result(data=res, render=render, next=nxt)


def cmd_risk(args):
    if args.action == "set":
        check_value(args.why, "--why")
    repo = _repo(args)
    task = repo.get(normalize_ref(args.task))
    if task.type != "task":
        raise YanfFail(f"{task.ref} is not a task", code="bad-type", ref=task.ref)
    if args.action == "assess":
        base = args.base or lifecycle.stack_base(task, repo)
        a = risk_mod.assess(repo, task, base=base, diff=args.diff)

        def render(r):
            out = [f"{task.ref}: impact {a['impact'] or '?'} × likelihood {a['likelihood'] or '?'} → {a['tier'] or 'unrated'}"]
            for key, label in (("scope_rules", "scope"), ("diff_rules", "diff")):
                for rule in a.get(key) or []:
                    out.append(f"  {label} floor {rule['min']}: {rule['why'] or ', '.join(rule['paths'])}"
                               f" ← {', '.join(rule['matched'][:5])}")
            if a.get("outside_scope"):
                out.append("  outside scope: " + ", ".join(a["outside_scope"][:10]))
            if a["below_floor"]:
                out.append(f"  ✗ below the floor ({a['floor']}): raise it with "
                           f"`yanf risk set {task.ref} impact={a['floor']} --why \"...\"`")
            return "\n".join(out)

        return Result(data=a, failed=a["below_floor"], render=render)
    # set
    pairs = dict(kv.split("=", 1) for kv in args.ratings if "=" in kv)
    bad = [k for k in pairs if k not in ("impact", "likelihood")] + [
        v for v in pairs.values() if v not in risk_mod.RISK_LEVELS]
    if bad or not pairs:
        raise YanfError("usage: yanf risk set T-NNN impact=low|medium|high likelihood=low|medium|high --why \"...\"",
                        code="usage")
    risk_mod.check_maintenance(repo.config)  # the hint below reads it: refuse before anything is written
    before, lowered = risk_mod.set_rating(repo, task, pairs.get("impact"), pairs.get("likelihood"), args.why,
                                          lower=args.lower)
    task.meta["updated"] = now_iso()
    task.save()
    repo.invalidate()
    log.record(repo.config, "risk-set", ref=task.ref, before=before,
               after={k: task.meta.get(k) for k in ("impact", "likelihood", "risk")}, why=args.why,
               **({"lowered": lowered} if lowered else {}))
    after = repo.get(task.ref)
    nxt = []
    if risk_mod.awaits_approval(repo.config, after):
        nxt.append(f"{risk_mod.approval_subject(repo.config, after)} now: a person approves with "
                   f"`yanf gate approve {task.ref}`")
    return Result(data={**after.summary(), "before": before, "lowered": lowered}, next=nxt,
                  render=lambda r: f"{task.ref}: risk {before['risk'] or 'unrated'} → {after.meta.get('risk')}")


def cmd_hook(args):
    """Claude Code hook entry point. Prints raw hook JSON, not a Result (see CLAUDE.md)."""
    payload = hooks_mod.read_payload(sys.stdin)
    out, code = hooks_mod.handle(args.event, payload)
    if out is not None:
        sys.stdout.write(json.dumps(out) + "\n")
    return code


def cmd_tracker(args):
    if args.action == "record":
        check_value(args.key, "the key")  # before record strips it
    repo = _repo(args)
    tr = get_tracker(repo)
    if args.action == "comment":
        return _tracker_comment(repo, tr, args)
    if args.body_file is not None or args.note_key is not None:
        raise YanfError(f"yanf tracker {args.action} takes no --body-file or --key", code="usage")
    if args.action != "record" and (args.ref is not None or args.key is not None):
        raise YanfError(f"yanf tracker {args.action} takes no ref or key", code="usage")
    if args.action == "preflight":
        res = tr.preflight()
        return Result(data=res, failed=not res["ok"], render=lambda r: f"{res['tracker']}: {res['detail']}")
    if args.action == "record":
        if args.ref is None or args.key is None:
            raise YanfError("usage: yanf tracker record <ref> <key> [--replace]", code="usage")
        res = tr.record(repo.get(normalize_ref(args.ref)), args.key, replace=args.replace)
        return Result(data=res, render=lambda r: f"{res['ref']}: tracker_ref {res['tracker_ref']}"
                      + ("" if res["changed"] else " (already recorded)"))
    # sync
    res = {**tracker_common.empty_sync(tr.name), **tr.sync(repo)}
    nxt = list(res.pop("next", None) or [])
    res["warnings"] = [f"{k} in yanf.toml is ignored: credentials come from gh/glab auth or the MCP connector"
                       for k in repo.config.tracker_ignored_keys] + list(res["warnings"])
    changed = {k: res[k] for k in ("created", "updated", "closed") if res[k]}
    if changed:
        log.record(repo.config, "tracker-sync", tracker=tr.name, **changed)

    def render(r):
        if tr.name == "markdown" and not changed:
            out = ["markdown: nothing to sync (local files are the record)"]
        else:
            out = [f"{tr.name}: " + ", ".join(f"{len(res[k])} {k}" for k in ("created", "updated", "closed"))
                   + (f", {len(res['operations'])} operation(s) to perform" if res["operations"] else "")]
        return "\n".join(out + [f"  ! {w}" for w in res["warnings"]])

    return Result(data=res, next=nxt, render=render)


COMMENT_USAGE = "usage: yanf tracker comment <ref> --body-file <path|-> [--key <key>]"
NOTE_KEY = re.compile(r"[A-Za-z0-9._-]{1,64}")


BODY_FILE_PLACE = "--body-file must be - (standard input) or a file in the temp directory outside the project"
BODY_FILE_KIND = "the body file isn't a readable regular file"
BODY_TOO_LARGE = "the body is larger than 1 MiB"
BODY_READ_LIMIT = 1024 * 1024  # bytes; far above what the body check allows, which runs on the text later
_SLASH_TMP = "/tmp"


def _bounded(text):
    """`text`, read with a bound of BODY_READ_LIMIT + 1 characters, if it is within the limit in bytes."""
    if len(text) > BODY_READ_LIMIT or len(text.encode("utf-8", "surrogatepass")) > BODY_READ_LIMIT:
        raise YanfError(BODY_TOO_LARGE, code="usage")
    return text


def _same_dir(a, b):
    """Whether two paths are one directory, however they are spelled (a case-insensitive volume)."""
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def _body_file_path(path, config):
    """The resolved path of `--body-file`, if the rule allows its location; else exit 2.

    Allowed: inside the temp directory or `/tmp`, and not inside the project root or the
    directory the command runs from (a task worktree). Symlinks are followed on both sides
    before comparing. Nothing is opened here, and no message shows the path.
    """
    refuse = YanfError(BODY_FILE_PLACE, code="usage")
    try:
        if not path:
            raise refuse
        resolved = Path(path).resolve()
        allowed = [Path(d).resolve() for d in (tempfile.gettempdir(), _SLASH_TMP)]  # read at each call
        closed = [Path(d).resolve() for d in (config.root, config.work_dir)]
    except (OSError, ValueError, RuntimeError):  # a NUL in the path, a symlink loop
        raise refuse from None
    if not any(resolved.is_relative_to(d) for d in allowed):
        raise refuse
    if any(resolved.is_relative_to(d) for d in closed):
        raise refuse
    # The same check by identity: a project in the temp directory, reached by another spelling.
    if any(_same_dir(parent, d) for parent in resolved.parents for d in closed):
        raise refuse
    return resolved


def _read_body(path, config):
    """The text of `--body-file`: standard input for `-`, or a regular file where the rule allows one.

    The location is checked on the resolved path before anything is opened. That resolved path
    is then opened without following a link (one put there after the check fails the open) and
    without blocking (a FIFO), the open descriptor is checked to be a regular file, and the text
    is read from that descriptor: the file checked is the file read. Every refusal is exit 2.
    """
    shown = "standard input" if path == "-" else "the body file"  # never the path or its contents
    try:
        if path == "-":
            return _bounded(sys.stdin.read(BODY_READ_LIMIT + 1))
        resolved = _body_file_path(path, config)
        try:
            fd = os.open(resolved, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except OSError:  # missing, a link (ELOOP), no permission
            raise YanfError(BODY_FILE_KIND, code="usage") from None
        try:
            st = os.fstat(fd)
        except OSError:
            st = None
        if st is None or not stat.S_ISREG(st.st_mode):  # a directory, FIFO or device
            os.close(fd)
            raise YanfError(BODY_FILE_KIND, code="usage")
        if st.st_size > BODY_READ_LIMIT:  # refused unread
            os.close(fd)
            raise YanfError(BODY_TOO_LARGE, code="usage")
        with os.fdopen(fd, "r", encoding="utf-8") as f:
            return _bounded(f.read(BODY_READ_LIMIT + 1))  # bounded too: the file may have grown since the fstat
    except (OSError, UnicodeError) as e:
        why = e.strerror if isinstance(e, OSError) and e.strerror else "it isn't UTF-8 text"
        raise YanfError(f"can't read {shown}: {why}", code="usage") from None


def _tracker_comment(repo, tr, args):
    """`yanf tracker comment`: everything is checked, the body last, before the tracker does anything."""
    if args.ref is None or args.body_file is None or args.key is not None or args.replace:
        raise YanfError(COMMENT_USAGE, code="usage")
    key = args.note_key
    if key is not None and not NOTE_KEY.fullmatch(key):
        raise YanfError("--key must match [A-Za-z0-9._-]{1,64}: letters, digits, dot, underscore and hyphen",
                        code="usage")
    art = repo.get(normalize_ref(args.ref))
    if art.type not in ("epic", "task"):
        raise YanfFail(f"{art.ref} is a {art.type}; only epics and tasks take tracker comments",
                       code="bad-type", ref=art.ref)
    body, warnings = tracker_common.outgoing_body(_read_body(args.body_file, repo.config))
    res = tr.comment(art, body, key=key)
    warnings = warnings + list(res.get("warnings") or [])  # the body check's, then the adapter's
    res = {**res, "warnings": warnings}
    log.record(repo.config, "tracker-comment", ref=art.ref, tracker=tr.name, action=res["action"], key=key)

    def render(r):
        out = [f"{res['ref']}: comment {res['action']}" + (f" ({res['url']})" if res.get("url") else "")]
        return "\n".join(out + [f"  ! {w}" for w in warnings])

    return Result(data=res, render=render)


def cmd_forge(args):
    return forge_mod.run(_repo(args), args.action, args.task)


def cmd_report(args):
    repo = _repo(args)
    if args.action == "digest":
        if args.body_file is not None or args.date is not None:
            raise YanfError("yanf report digest takes --since and --main only", code="usage")
        return report_mod.digest(repo, args.since, main=args.main)
    if args.since is not None or args.main:
        raise YanfError("yanf report post takes no --since or --main", code="usage")
    if args.body_file is None:
        raise YanfError("usage: yanf report post --body-file <path|-> [--date YYYY-MM-DD]", code="usage")
    report_mod.digest_date(args.date)  # a bad date is refused before standard input is read
    return report_mod.post(repo, _read_body(args.body_file, repo.config), args.date)


def _count(value, option, default):
    """A non-negative integer option given as text; anything else is a usage error (exit 2)."""
    if value is None:
        return default
    if not re.fullmatch(r"[0-9]+", value):
        raise YanfError(f"{option} takes a non-negative whole number", code="usage")
    return int(value)


def cmd_tune(args):
    if args.task is not None:
        if args.days is not None or args.min_reports is not None or args.candidates:
            raise YanfError("yanf tune --task takes no --days, --min-reports or --candidates", code="usage")
        ref = normalize_ref(args.task)
        if not re.fullmatch(r"T-[0-9]+", ref):
            raise YanfFail(f"{ref} is not a task", code="bad-type", ref=ref)
        repo = _repo(args)
        task = repo.get(ref)
        if task.type != "task":
            raise YanfFail(f"{task.ref} is not a task", code="bad-type", ref=task.ref)
        return rules_mod.task_rules(repo.config, task)
    days = _count(args.days, "--days", rules_mod.DAYS)
    min_reports = _count(args.min_reports, "--min-reports", rules_mod.MIN_REPORTS)
    return rules_mod.tune(_repo(args).config, days, min_reports, args.candidates)


def cmd_log(args):
    repo = _repo(args)
    entries = log.read(repo.config, args.limit)
    return Result(data=entries, render=lambda r: "\n".join(
        f"{e['ts']} {e['actor']}: {e['event']} {e.get('ref', '')} "
        + (f"{e.get('frm')} → {e.get('to')}" if e.get("to") else "") for e in entries) or "log is empty")


# ---------------------------------------------------------------------------
# parser


COMMANDS = {
    "init": cmd_init, "new": cmd_new, "show": cmd_show, "validate": cmd_validate, "status": cmd_status,
    "next": cmd_next, "advance": cmd_advance, "gate": cmd_gate, "deps": cmd_deps,
    "components": cmd_components, "check": cmd_check, "inbox": cmd_inbox, "readiness": cmd_readiness,
    "review": cmd_review, "tracker": cmd_tracker, "log": cmd_log,
    "start": cmd_start, "packet": cmd_packet, "role": cmd_role, "hook": cmd_hook, "commit": cmd_commit,
    "risk": cmd_risk, "forge": cmd_forge, "report": cmd_report, "tune": cmd_tune,
}


class Parser(argparse.ArgumentParser):
    """A parser that takes each option under its full name only.

    argparse would accept any unambiguous prefix (`--allow` for `--allow-unchecked`), so one
    option would have many spellings. Subparsers are made with their parent's class, so every
    parser in the tree refuses a shortened name: exit 2, argparse's own usage error.
    """

    def __init__(self, *args, **kwargs):
        kwargs["allow_abbrev"] = False
        super().__init__(*args, **kwargs)


def build_parser():
    common = Parser(add_help=False)
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="print one JSON object")
    common.add_argument("--root", default=argparse.SUPPRESS, help="project directory (default: search upward)")
    common.add_argument("--profile", default=argparse.SUPPRESS, metavar="NAME",
                        help="run under [profile.NAME] from yanf.toml (default: YANF_PROFILE; empty: none)")

    p = Parser(prog="yanf", parents=[common], description="YANF engine")
    p.add_argument("--version", action="version", version=f"yanf {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("init", parents=[common], help="create yanf.toml and .yanf/")
    s.add_argument("--tracker", choices=["markdown", "github", "jira"])
    s.add_argument("--force", action="store_true")

    s = sub.add_parser("new", parents=[common], help="create an artifact from its template")
    nsub = s.add_subparsers(dest="kind", required=True)
    n = nsub.add_parser("intake", parents=[common])
    n.add_argument("title")
    n.add_argument("--type", choices=["idea", "bug"], default="idea", dest="type")
    n.add_argument("--source")
    n.add_argument("--description")
    n = nsub.add_parser("prd", parents=[common])
    n.add_argument("name")
    n.add_argument("--title")
    n.add_argument("--intake", help="intake item this PRD comes from")
    n = nsub.add_parser("epic", parents=[common])
    n.add_argument("name")
    n.add_argument("--prd", help="PRD name (default: same as the epic)")
    n.add_argument("--title")
    n = nsub.add_parser("task", parents=[common])
    n.add_argument("epic")
    n.add_argument("title")
    n.add_argument("--depends", help="comma-separated task ids")
    n.add_argument("--conflicts", help="comma-separated task ids touching the same files")
    n.add_argument("--scope", help="comma-separated path globs the task may edit")
    n.add_argument("--impact", choices=["low", "medium", "high"])
    n.add_argument("--likelihood", choices=["low", "medium", "high"])
    n.add_argument("--risk-why", dest="risk_why")
    n.add_argument("--serial", action="store_true", help="must not run in parallel with other tasks")
    n.add_argument("--role", help="builder role slot for this task (default: the build stage's role)")
    n.add_argument("--intake", metavar="I-NNN",
                   help="the triaged bug this maintenance task fixes; needs --scope, --impact and --likelihood")

    s = sub.add_parser("show", parents=[common], help="print an artifact")
    s.add_argument("ref")

    s = sub.add_parser("validate", parents=[common], help="check artifacts against their contracts")
    s.add_argument("refs", nargs="*")

    sub.add_parser("status", parents=[common], help="project state, computed from artifacts")

    s = sub.add_parser("next", parents=[common], help="what can run now, and which component runs it")
    s.add_argument("--stage")
    s.add_argument("--limit", type=int)

    s = sub.add_parser("advance", parents=[common], help="change an artifact's status")
    s.add_argument("ref")
    s.add_argument("status")
    s.add_argument("--why")
    s.add_argument("--allow-unchecked", action="store_true",
                   help="enter in-verify without passing check evidence (people only; logged)")

    s = sub.add_parser("gate", parents=[common], help="check or grant a human approval")
    s.add_argument("action", choices=["check", "approve"])
    s.add_argument("ref")
    s.add_argument("--as", dest="as_", help="approver name (default: git user.name)")
    s.add_argument("--via", choices=list(gates.VIAS), default="terminal",
                   help="where the person approved: terminal (default) or chat (opt-in; needs --as and --quote)")
    s.add_argument("--quote", help="the person's words, for a chat approval")

    s = sub.add_parser("deps", parents=[common], help="dependency waves for an epic")
    s.add_argument("epic")

    s = sub.add_parser("start", parents=[common], help="create a task's worktree and branch; mark it in-progress")
    s.add_argument("task")
    s.add_argument("--base", help="branch to start from (default: a stacked prerequisite, else the base branch)")

    sub.add_parser("components", parents=[common], help="what each stage runs; check bindings")

    s = sub.add_parser("check", parents=[common], help="run the [feedback] checks")
    s.add_argument("--suite", default="default")
    s.add_argument("--only", help="comma-separated check names")
    s.add_argument("--task", help="save results with this task as verify evidence")
    s.add_argument("--cwd", help="run in this directory (default: the task's worktree, else where yanf runs)")

    sub.add_parser("inbox", parents=[common], help="everything waiting on a person")

    s = sub.add_parser("readiness", parents=[common], help="score the repo for agent work")
    s.add_argument("--run", action="store_true", help="run `yanf check` first to measure the feedback loop")

    s = sub.add_parser("review", parents=[common], help="record a verify review")
    rsub = s.add_subparsers(dest="action", required=True)
    r = rsub.add_parser("record", parents=[common])
    r.add_argument("task")
    r.add_argument("--verdict", required=True, type=str.upper, choices=["PASS", "FAIL"])
    r.add_argument("--summary")
    r.add_argument("--finding", action="append")
    r.add_argument("--allow-unchecked", action="store_true")
    r.add_argument("--guide", action="append", help="where a human reviewer should look first (repeatable)")

    s = sub.add_parser("packet", parents=[common], help="approval packet or pull request body for an artifact")
    s.add_argument("ref")

    s = sub.add_parser("role", parents=[common], help="project-specific roles")
    rsub = s.add_subparsers(dest="action", required=True)
    r = rsub.add_parser("new", parents=[common], help="scaffold an agent and practice skill; bind the slot")
    r.add_argument("slot")
    r.add_argument("--description")

    s = sub.add_parser("risk", parents=[common], help="assess or set a task's impact × likelihood rating")
    rsub = s.add_subparsers(dest="action", required=True)
    r = rsub.add_parser("assess", parents=[common], help="rating, impact-rule floors, and (--diff) what changed")
    r.add_argument("task")
    r.add_argument("--diff", action="store_true", help="check the task branch's actual changes too")
    r.add_argument("--base", help="branch to diff against (default: the task's stack base)")
    r = rsub.add_parser("set", parents=[common], help="change the rating (raising is open; lowering is human-only)")
    r.add_argument("task")
    r.add_argument("ratings", nargs="+", metavar="impact=LEVEL|likelihood=LEVEL")
    r.add_argument("--why", required=True)
    r.add_argument("--lower", action="store_true", help="allow lowering (people only; logged)")

    s = sub.add_parser("commit", parents=[common], help="commit lifecycle state (.yanf/, yanf.toml) only")
    s.add_argument("--if-auto", action="store_true",
                   help="commit only when [lifecycle] commit_state = \"auto\"; otherwise report what's pending")
    s.add_argument("--dry-run", action="store_true", help="show the files and message without committing")
    s.add_argument("--trailer", action="append", help="git trailer to add, e.g. \"Co-Authored-By: …\" (repeatable)")

    s = sub.add_parser("hook", help="Claude Code hook handler (reads hook JSON on stdin)")
    s.add_argument("event", choices=["pre-tool-use", "subagent-stop"])

    s = sub.add_parser("tracker", parents=[common], help="tracker adapter operations")
    s.add_argument("action", choices=["preflight", "sync", "record", "comment"])
    s.add_argument("ref", nargs="?", help="record, comment: the epic or task (T-001, epic/name)")
    s.add_argument("key", nargs="?", help="record: the tracker's key for it (PROJ-12, an issue number)")
    s.add_argument("--replace", action="store_true", help="record: change a key that is already recorded")
    s.add_argument("--body-file", dest="body_file",
                   help="comment: the file holding the text, in the temp directory; - reads standard input")
    s.add_argument("--key", dest="note_key", metavar="KEY",
                   help="comment: keep one comment per key, replacing the last one posted with it ([A-Za-z0-9._-]{1,64})")

    s = sub.add_parser("forge", parents=[common], help="code host: preflight, pull request status, open, restack")
    s.add_argument("action", choices=["preflight", "status", "open", "restack"])
    s.add_argument("task", nargs="?", help="status, open, restack: the task (T-001)")

    s = sub.add_parser("report", parents=[common], help="PM loop material: the digest's facts; post a written digest")
    s.add_argument("action", choices=["digest", "post"])
    s.add_argument("--since", help="digest: an ISO time (no zone means UTC) or <N>d / <N>h (default 1d)")
    s.add_argument("--main", action="store_true",
                   help="digest: also read CI at the tip of the base branch from the code host (main_health)")
    s.add_argument("--body-file", dest="body_file",
                   help="post: the file holding the digest text, in the temp directory; - reads standard input")
    s.add_argument("--date", help="post: the digest's date, YYYY-MM-DD (default: today)")

    s = sub.add_parser("tune", parents=[common], help="list .claude/rules/ and flag stale rules; writes nothing")
    s.add_argument("--days", help="quiet: the rule's last change is at least this many days old (default 30)")
    s.add_argument("--min-reports", dest="min_reports",
                   help="quiet: at least this many verify reports in the rule's area since (default 5)")
    s.add_argument("--candidates", action="store_true", help="only the flagged rules")
    s.add_argument("--task", help="instead: list the rules whose paths match this task's files (T-NNN)")

    s = sub.add_parser("log", parents=[common], help="recent audit log entries")
    s.add_argument("--limit", type=int, default=20)
    return p


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "hook":
        return cmd_hook(args)
    as_json = getattr(args, "json", False)
    try:
        result = COMMANDS[args.command](args)
    except YanfError as e:
        result = error_result(e)
        code = e.exit_code
        _emit(result, as_json, stream=sys.stdout if as_json else sys.stderr)
        return code
    _emit(result, as_json)
    return result.exit_code()


def _emit(result, as_json, stream=None):
    stream = stream or sys.stdout
    stream.write(result.to_json() + "\n" if as_json else result.to_text())


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
