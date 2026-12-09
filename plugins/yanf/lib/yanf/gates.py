"""Human gates: PRD approval, and plan approval for the tasks `risk.plan_approval` names
(high risk, or a maintenance task above the tier maintenance takes without asking).

`yanf gate approve` is meant to be run by a person. The engine records who
approved and when; the plugin's PreToolUse hook (M2) is what stops agents from
running it.

Chat approvals (opt-in with `[gates] chat_approvals = true`): when a person
approves in the conversation, for example from a phone, the main conversation
records it with `--via chat --as NAME --quote "<their words>"`. yanf can't
verify a chat approval, so it is always recorded as one: the channel and the
quote are stored on the artifact and in the log, and shown wherever the
approval is.

Unattended runs: when `YANF_UNATTENDED` is set to a non-empty value (the
maintenance workflow sets it for its agent), `approve` refuses every ref.
"""

import os

from . import log
from . import risk as risk_mod
from .errors import YanfFail
from .util import actor, as_list, now_iso
from .validate import validate_artifact


def check(repo, ref):
    art = repo.get(ref)
    if art.type == "prd":
        return {
            "ref": art.ref,
            "gate": "prd-approval",
            "approved": art.status in ("approved", "done") and bool(art.meta.get("approved_by")),
            "approved_by": art.meta.get("approved_by"),
            "approved_at": art.meta.get("approved_at"),
            "approved_via": art.meta.get("approved_via") or ("terminal" if art.meta.get("approved_by") else None),
            "status": art.status,
        }
    if art.type == "task":
        # The one rule (risk.plan_approval): high risk, or a maintenance task above its tier.
        # Approved means the file names an approver and the audit log has the approval.
        return {
            "ref": art.ref,
            "gate": "plan-approval",
            "required": risk_mod.plan_approval(repo.config, art) is not None,
            "approved": not risk_mod.awaits_approval(repo.config, art),
            "approved_by": art.meta.get("plan_approved_by"),
            "approved_at": art.meta.get("plan_approved_at"),
            "approved_via": art.meta.get("plan_approved_via") or (
                "terminal" if art.meta.get("plan_approved_by") else None),
            "risk": risk_mod.task_tier(repo.config, art),
        }
    raise YanfFail(f"{art.type} artifacts have no gate", code="no-gate", ref=art.ref)


VIAS = ("terminal", "chat")


def chat_approvals_enabled(config):
    return bool(config.raw.get("gates", {}).get("chat_approvals", False))


def approve_hint(config, ref):
    """How a person approves ref, for packets and the inbox."""
    hint = f"yanf gate approve {ref}"
    if chat_approvals_enabled(config):
        hint += f"   (or reply in chat: approve {ref})"
    return hint


UNATTENDED_ENV = "YANF_UNATTENDED"


def approve(repo, ref, as_=None, via="terminal", quote=None):
    # First, before the ref is read: nobody is there to approve in an unattended run, so every
    # ref and every --via is refused, with nothing written and nothing logged.
    if os.environ.get(UNATTENDED_ENV):
        raise YanfFail("approvals are refused in an unattended run; a person approves from their own session",
                       code="unattended")
    art = repo.get(ref)
    if via not in VIAS:
        raise YanfFail(f"--via must be one of {', '.join(VIAS)}", code="bad-via", ref=art.ref)
    if via == "chat":
        if not chat_approvals_enabled(repo.config):
            raise YanfFail("chat approvals are off; a person enables them with `[gates] chat_approvals = true` "
                           "in yanf.toml", code="chat-approvals-off", ref=art.ref)
        if not as_ or not (quote or "").strip():
            raise YanfFail("a chat approval needs --as <the person> and --quote \"<their words>\"",
                           code="needs-quote", ref=art.ref)
    who = as_ or actor()
    when = now_iso()
    covers = {}  # a task's plan approval fills it; a PRD's event stays as it was
    prefix = "plan_" if art.type == "task" else ""
    if art.type == "prd":
        if art.status != "in-review":
            raise YanfFail(
                f"only a PRD in review can be approved (it is '{art.status}'); "
                f"send it with `yanf advance {art.ref} in-review`",
                code="not-in-review",
                ref=art.ref,
            )
        art.meta["status"] = "approved"
        art.meta["approved_by"] = who
        art.meta["approved_at"] = when
        art.meta["updated"] = when
    elif art.type == "task":
        if risk_mod.plan_approval(repo.config, art) is None:
            tier = risk_mod.task_tier(repo.config, art)
            only = "high-risk tasks"
            if repo.config.maintenance is not None:
                only += " and maintenance tasks above the tier maintenance takes without asking"
            raise YanfFail(f"{art.ref} is {tier or 'unrated'} risk; plan approval is only for {only}",
                           code="not-required", ref=art.ref)
        if art.status not in ("open", "in-verify"):
            back = f"; move it to open first (`yanf advance {art.ref} open`)" if art.status == "blocked" else ""
            raise YanfFail(f"plan approval happens before build (or in verify, when risk was raised); "
                           f"{art.ref} is '{art.status}'{back}", code="too-late", ref=art.ref)
        art.meta["plan_approved_by"] = who
        art.meta["plan_approved_at"] = when
        # What this approval covers (prd/variants-contracts R7): the tier and the declared
        # contract changes at this moment, replacing what an earlier approval recorded. The
        # log event below carries the same two values. Nothing reads them yet.
        covers = {"tier": tier, "contracts": list(as_list(art.meta.get("changes_contracts")))}
        art.meta["plan_approved_tier"] = covers["tier"]
        art.meta["plan_approved_contracts"] = list(covers["contracts"])
        art.meta["updated"] = when
    else:
        raise YanfFail(f"{art.type} artifacts have no gate", code="no-gate", ref=art.ref)

    if via == "chat":
        art.meta[f"{prefix}approved_via"] = "chat"
        art.meta[f"{prefix}approved_quote"] = quote.strip()
    problems = [i for i in validate_artifact(art, repo) if i["severity"] == "error"]
    if problems:
        raise YanfFail("can't approve: " + "; ".join(p["message"] for p in problems), code="invalid", ref=art.ref)
    art.save()
    repo.invalidate()
    extra = {"via": "chat", "quote": quote.strip()} if via == "chat" else {}
    log.record(repo.config, "gate-approve", ref=art.ref, by=who, **extra, **covers)
    return check(repo, art.ref)
