"""Approval packets: what a person needs to decide quickly.

As agents get faster, approvals become the bottleneck, so every gate comes
with a short packet: what's being decided, the evidence, and where to look.
Packets are built from artifacts only; no model is involved.

  PRD in review           → PRD approval packet
  task awaiting plan approval, open or in verify → plan approval packet
  task verified / in-pr   → pull request body (with the reviewer's guide)
"""

import json

from . import gates
from . import risk as risk_mod
from .errors import YanfFail
from .validate import validate_artifact


def build(repo, ref):
    art = repo.get(ref)
    if art.type == "prd":
        return "prd-approval", _prd(repo, art)
    if art.type == "task":
        # A task that awaits plan approval (risk.awaits_approval) gets the plan packet, in `open`
        # and in `in-verify`, also when a PASS report exists: that approval comes first.
        if art.status in ("open", "in-verify") and risk_mod.awaits_approval(repo.config, art):
            return "plan-approval", _plan(repo, art)
        report = repo.verify_for(art.ref)
        if art.status in ("in-verify", "in-pr", "done") and report is not None and report.meta.get("result") == "PASS":
            return "pull-request", pr_body(repo, art)
        raise YanfFail(f"{art.ref} has nothing to decide yet (status '{art.status}')", code="no-packet", ref=art.ref)
    raise YanfFail(f"no packet for {art.type} artifacts", code="no-packet", ref=art.ref)


def _section(art, name, limit=None):
    text = art.sections().get(name, "").strip()
    if limit and len(text) > limit:
        text = text[:limit].rsplit(" ", 1)[0] + " …"
    return text or "_(empty)_"


def _prd(repo, prd):
    issues = validate_artifact(prd, repo)
    lines = [
        f"# Approve PRD: {prd.meta.get('title')} (`{prd.ref}`)",
        "",
        f"Status: **{prd.status}** · file: `{_rel(repo, prd.path)}`",
        "",
        "## Decide",
        "Approving means: build this, as specified. Nothing is planned or built before you approve.",
        "",
        "## Summary",
        _section(prd, "Summary"),
        "",
        "## Acceptance criteria",
        _section(prd, "Acceptance Criteria"),
        "",
        "## Failure behavior",
        _section(prd, "Failure Behavior", 600),
        "",
        "## Out of scope",
        _section(prd, "Out of Scope", 600),
        "",
        "## Where to look",
        "- Is the **problem** the right one, and is the evidence real?",
        "- Could each **acceptance criterion** be tested by someone who didn't write it?",
        "- Does **out of scope** exclude what you'd otherwise expect to get?",
        "",
        "## Contract check",
        "✓ meets the contract for review" if not issues else "\n".join(f"- ✗ {i['message']}" for i in issues),
        "",
        "## Commands",
        f"- Approve: `yanf gate approve {prd.ref}` (in your own terminal)"
        + (f", or reply in chat: **approve {prd.ref}**" if gates.chat_approvals_enabled(repo.config) else ""),
        f"- Send back: `yanf advance {prd.ref} draft --why \"...\"`",
    ]
    return "\n".join(lines) + "\n"


def _plan_decision(repo, task):
    """What the person decides: fits the reason (high risk, or above what maintenance takes without
    asking) and the moment (not built yet, or built and waiting to be opened)."""
    subject = risk_mod.approval_subject(repo.config, task)
    note = risk_mod.unlogged_approval(repo.config, task)
    if task.status == "in-verify":
        return (f"This task is now {subject}. It is built; it needs your approval before its pull request "
                f"is opened.{note}")
    if subject == "high risk":
        return f"High-risk work needs your approval of the plan before anything is built.{note}"
    return f"This task is {subject}. It needs your approval of the plan before anything is built.{note}"


def _plan(repo, task):
    epic = repo.find(f"epic/{task.meta.get('epic')}")
    m = task.meta
    lines = [
        f"# Approve plan: {m.get('title')} (`{task.ref}`)",
        "",
        f"Risk: **{risk_mod.task_tier(repo.config, task)}** "
        f"(impact {m.get('impact') or '?'} × likelihood {m.get('likelihood') or '?'})",
        f"Why: {m.get('risk_why') or '_(no rationale recorded)_'}",
        "",
        "## Decide",
        _plan_decision(repo, task),
        "",
        "## What was built" if task.status == "in-verify" else "## What will be built",
        _section(task, "Description"),
        "",
        "## Acceptance criteria",
        _section(task, "Acceptance Criteria"),
        "",
        "## Technical notes",
        _section(task, "Technical Notes", 800),
        "",
        "## Limits",
        f"- Scope (files it may change): {', '.join(m.get('scope') or []) or '_not limited_'}",
        f"- Depends on: {', '.join(m.get('depends_on') or []) or 'nothing'}",
        f"- Epic approach: {_section(epic, 'Approach', 400) if epic else '_(epic missing)_'}",
        "",
        "## Where to look",
        "- If this goes wrong, how bad is it, and does the plan limit the damage (flag, staged rollout, rollback)?",
        "- Is the scope as narrow as it can be?",
        "",
        "## Commands",
        f"- Approve: `yanf gate approve {task.ref}` (in your own terminal)"
        + (f", or reply in chat: **approve {task.ref}**" if gates.chat_approvals_enabled(repo.config) else ""),
    ]
    return "\n".join(lines) + "\n"


def pr_body(repo, task):
    """Pull request description: the review guide first, then the evidence."""
    m = task.meta
    report = repo.verify_for(task.ref)
    epic = repo.find(f"epic/{m.get('epic')}")
    secs = report.sections() if report else {}
    guide = secs.get("Review Guide", "").strip()
    checks = _checks_table(task)
    deps = m.get("depends_on") or []
    lines = [
        f"## {task.ref}: {m.get('title')}",
        "",
        _section(task, "Description"),
        "",
        "### Review guide",
        guide or "_The reviewer left no guide; start with the acceptance criteria._",
        "",
        "### Acceptance criteria",
        _section(task, "Acceptance Criteria"),
        "",
        "### Verification",
        f"- First-pass review: **{report.meta.get('result') if report else 'none'}**"
        + (f" by {report.meta.get('reviewer')}" if report and report.meta.get("reviewer") else ""),
    ]
    if report and secs.get("Summary"):
        lines.append(f"- Summary: {secs['Summary']}")
    if report and secs.get("Findings") and secs["Findings"].strip() != "None.":
        lines += ["- Findings:", secs["Findings"]]
    if report and report.meta.get("unchecked"):
        lines.append("- ⚠ Recorded without passing check evidence (a person allowed it).")
    if checks:
        lines += ["", checks]
    lines += [
        "",
        "### Risk and limits",
        f"- Risk: {risk_mod.task_tier(repo.config, task) or 'unrated'}"
        + (f" (impact {m.get('impact')} × likelihood {m.get('likelihood')})" if m.get("impact") else ""),
        f"- Scope: {', '.join(m.get('scope') or []) or 'not limited'}",
    ]
    if deps:
        lines.append(f"- Stacked on: {', '.join(deps)} (review those first)")
    lines += [
        "",
        f"Epic `{epic.ref if epic else m.get('epic')}` · PRD `prd/{epic.meta.get('prd') if epic else '?'}`"
        " · generated by `yanf packet`",
    ]
    return "\n".join(lines) + "\n"


def _checks_table(task):
    p = task.path.parent / "updates" / task.ref / "check.json"
    try:
        rep = json.loads(p.read_text()) if p.is_file() else None
    except (OSError, ValueError):
        rep = None
    if not rep:
        return ""
    rows = ["| Check | Result | Time |", "|---|---|---|"]
    for c in rep.get("checks", []):
        rows.append(f"| `{c['name']}` | {'✓ pass' if c['ok'] else '✗ fail'} | {c['seconds']}s |")
    return "\n".join(rows)


def _rel(repo, p):
    try:
        return str(p.relative_to(repo.root))
    except ValueError:
        return str(p)
