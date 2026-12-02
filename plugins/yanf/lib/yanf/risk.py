"""Risk = impact × likelihood (design §8.1).

The matrix turns the pair into a tier. Impact rules set a floor:

    [[risk.impact_rule]]
    paths = ["src/auth/**"]
    min   = "high"
    why   = "security"

At plan time the floor comes from the task's `scope` (what it may touch); at
ship time from its actual diff (what it did touch). Anyone may raise a rating;
only a person may lower one (`yanf risk set --lower`, denied to agents by the
hook), and never below the floor; to lower that, a person changes the rule.
"""

import subprocess

from .errors import YanfFail
from .schemas import RISK_LEVELS
from .util import glob_match


def tier(matrix, impact, likelihood):
    """Return the tier for an impact/likelihood pair, or None if either is unset."""
    if impact not in RISK_LEVELS or likelihood not in RISK_LEVELS:
        return None
    row = matrix.get(impact)
    if not row or len(row) != 3:
        return None
    return row[RISK_LEVELS.index(likelihood)]


def task_tier(config, task):
    """The task's effective tier: computed from the matrix when rated, else its stored risk."""
    computed = tier(config.risk_matrix, task.meta.get("impact"), task.meta.get("likelihood"))
    return computed or task.meta.get("risk")


def rank(level):
    return RISK_LEVELS.index(level) if level in RISK_LEVELS else -1


def higher(a, b):
    return a if rank(a) >= rank(b) else b


# ---------------------------------------------------------------------------
# impact rules


def impact_rules(config):
    rules = config.raw.get("risk", {}).get("impact_rule", [])
    out = []
    for r in rules if isinstance(rules, list) else []:
        if r.get("min") in RISK_LEVELS and r.get("paths"):
            out.append({"paths": list(r["paths"]), "min": r["min"], "why": r.get("why", ""),
                        "reviewer": r.get("reviewer")})
    return out


def _prefix(glob):
    """The literal directory part of a glob, before any wildcard."""
    out = []
    for part in glob.split("/"):
        if any(c in part for c in "*?["):
            break
        out.append(part)
    return "/".join(out)


def globs_overlap(a, b):
    """Could some path match both globs? Errs towards yes (a floor is a safety net)."""
    if glob_match(a, b) or glob_match(b, a):
        return True
    pa, pb = _prefix(a), _prefix(b)
    if pa == a and pb == b:  # both literal paths
        return a == b
    if pa == a:
        return glob_match(b, a)
    if pb == b:
        return glob_match(a, b)
    return pa.startswith(pb) or pb.startswith(pa)


def floor(config, paths, exact):
    """Highest impact floor the paths trigger, and the rules that matched.

    exact=True: paths are real files (a diff). exact=False: paths are scope globs.
    An empty scope matches every rule: an unscoped task could touch anything.
    """
    level, matched = None, []
    for r in impact_rules(config):
        if exact:
            hit = [p for p in paths if any(glob_match(g, p) for g in r["paths"])]
        elif not paths:
            hit = ["(no scope)"]
        else:
            hit = [p for p in paths if any(globs_overlap(g, p) for g in r["paths"])]
        if hit:
            matched.append({**r, "matched": hit})
            level = higher(level, r["min"]) if level else r["min"]
    return level, matched


def changed_files(config, task, base):
    """Files the task's branch changed relative to base, or None without a worktree."""
    wt = config.worktree_for(task.ref)
    if not wt.is_dir():
        return None
    try:
        p = subprocess.run(["git", "diff", "--name-only", f"{base}...HEAD"], cwd=wt,
                           capture_output=True, text=True, timeout=60)
    except OSError:
        return None
    if p.returncode != 0:
        return None
    return [ln for ln in p.stdout.splitlines() if ln.strip()]


def assess(repo, task, base=None, diff=False):
    """Facts about a task's risk: its rating, the floors, and whether it's below them."""
    cfg = repo.config
    m = task.meta
    scope_floor, scope_rules = floor(cfg, list(m.get("scope") or []), exact=False)
    out = {
        "ref": task.ref,
        "impact": m.get("impact"),
        "likelihood": m.get("likelihood"),
        "tier": task_tier(cfg, task),
        "why": m.get("risk_why"),
        "scope_floor": scope_floor,
        "scope_rules": scope_rules,
    }
    effective = scope_floor
    if diff:
        files = changed_files(cfg, task, base) if base else None
        out["changed_files"] = files
        if files is not None:
            diff_floor, diff_rules = floor(cfg, files, exact=True)
            out["diff_floor"], out["diff_rules"] = diff_floor, diff_rules
            outside = [f for f in files if m.get("scope") and not any(glob_match(g, f) for g in m["scope"])]
            out["outside_scope"] = outside
            effective = higher(effective, diff_floor) if effective else diff_floor
    out["floor"] = effective
    out["below_floor"] = bool(effective) and rank(m.get("impact")) < rank(effective)
    return out


def set_rating(repo, task, impact=None, likelihood=None, why=None, lower=False):
    """Change a task's rating. Raising is open; lowering needs lower=True (people only)."""
    if not (impact or likelihood):
        raise YanfFail("give impact=… and/or likelihood=…", code="usage", ref=task.ref)
    if not why:
        raise YanfFail("say why: --why \"...\"", code="needs-reason", ref=task.ref)
    m = task.meta
    lowered = [ax for ax, new in (("impact", impact), ("likelihood", likelihood))
               if new and m.get(ax) in RISK_LEVELS and rank(new) < rank(m.get(ax))]
    if lowered and not lower:
        raise YanfFail(f"lowering {' and '.join(lowered)} is a person's call: add --lower (people only)",
                       code="lowering", ref=task.ref)
    fl, rules = floor(repo.config, list(m.get("scope") or []), exact=False)
    new_impact = impact or m.get("impact")
    if fl and rank(new_impact) < rank(fl):
        names = "; ".join(r["why"] or ", ".join(r["paths"]) for r in rules)
        raise YanfFail(f"impact can't go below {fl} for this scope ({names}); change the rule in yanf.toml "
                       "to lower it", code="below-risk-floor", ref=task.ref)
    before = {"impact": m.get("impact"), "likelihood": m.get("likelihood"), "risk": m.get("risk")}
    if impact:
        m["impact"] = impact
    if likelihood:
        m["likelihood"] = likelihood
    m["risk"] = tier(repo.config.risk_matrix, m.get("impact"), m.get("likelihood")) or m.get("risk")
    m["risk_why"] = why
    return before, lowered
