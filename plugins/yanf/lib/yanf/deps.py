"""Dependency order and parallel groups for an epic's tasks."""

from .errors import YanfFail
from .schemas import TASK_CLOSED
from .validate import find_cycles


def waves(tasks):
    """Group tasks into waves: each wave can run in parallel once earlier waves
    are done. Tasks that conflict (conflicts_with, or parallel: false) are split
    into separate waves. Dependencies outside the given tasks are ignored here.
    """
    cycles = find_cycles(tasks)
    if cycles:
        raise YanfFail("dependency cycle: " + " → ".join(cycles[0]), code="dependency-cycle", ref=cycles[0][0])
    by_id = {t.ref: t for t in tasks}
    remaining = {t.ref for t in tasks}
    done = set()
    out = []
    while remaining:
        ready = sorted(
            r for r in remaining if all(d in done or d not in by_id for d in by_id[r].meta.get("depends_on") or [])
        )
        # Split ready tasks so no two conflicting tasks share a wave.
        level = []
        for r in ready:
            t = by_id[r]
            conflicts = set(t.meta.get("conflicts_with") or [])
            serial = t.meta.get("parallel") is False
            clash = any(
                r in set(by_id[o].meta.get("conflicts_with") or []) or o in conflicts for o in level
            )
            if serial and level:
                continue
            if clash:
                continue
            level.append(r)
            if serial:
                break
        if not level:  # unreachable without a cycle, but never loop forever
            raise YanfFail("can't order tasks: " + ", ".join(sorted(remaining)), code="dependency-order")
        out.append(level)
        remaining -= set(level)
        done |= set(level)
    return out


def blockers(task, repo):
    """Dependencies of a task that aren't satisfied yet (status not in-pr/done)."""
    from .schemas import DEP_SATISFIED

    out = []
    for d in task.meta.get("depends_on") or []:
        dep = repo.find(str(d))
        if dep is None or dep.status not in DEP_SATISFIED:
            out.append(str(d))
    return out


def conflicting_active(task, repo):
    """Tasks that conflict with this one and are currently being worked on."""
    mine = set(task.meta.get("conflicts_with") or [])
    out = []
    for t in repo.all("task"):
        if t.ref == task.ref or t.status in TASK_CLOSED or t.status == "open":
            continue
        if t.ref in mine or task.ref in set(t.meta.get("conflicts_with") or []):
            if t.status in ("in-progress", "in-verify"):
                out.append(t.ref)
    return out
