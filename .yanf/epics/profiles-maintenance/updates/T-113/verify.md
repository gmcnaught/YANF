---
task: T-113
result: PASS
created: 2026-12-09T18:16:09Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/profiles-maintenance/updates/T-113/check.json
checks_passed: true
unchecked: false
commit: 859ca73cb5e0d3f96f6cecdba23c85043c83d6332be763deaeadffefc74efe3b
---

# Verify T-113: PASS

## Summary
QA+review at 859ca73 (check PASS, 105s, clean). All 21 acceptance criteria are proven by tests/test_plan_hold.py (53 tests): maintenance holds at build and ship, tier overrides, the 7 malformed tables exit 2 bad-config from next/inbox/validate, the impact-rule floor, risk-raised then gated, other epic not held, --profile p (tested, not skipped), no plan action for the maintenance epic or its PRD, the ship hold for a high-risk task raised in verify, gated from blocked with the open-first wording, depends_on checked from blocked, stored risk low with no rating held, approver field without a log event held, FAIL still recorded, no [maintenance] table works as before, hooks still deny with no hook-errors.log. No contract test, hooks.py, schemas.py or subprocess allowance touched. Without [maintenance] the diff only holds more. The maintenance hold relies on fields an agent can write (rating an unrated task, the epic field). That is a recorded residual, not a criteria failure: an agent can create the task rated low or in another epic just as easily, and impact-rule floors still apply in set_rating.

## Findings
- [low] plugins/yanf/lib/yanf/risk.py:98-114 — the maintenance hold rests on agent-writable fields: rating an unrated task low/low via risk set is not a lowering (risk.py:264-265 only counts a prior level), and the epic field is not hook-protected. Impact floors still bind (risk.py:269-274). No criterion promises agent-proof ratings; state it in the plan packet and T-118 docs, and consider protecting the epic field in a follow-up.
- [low] plugins/yanf/lib/yanf/risk.py:117-128 — approval counts if any gate-approve event exists for the ref, including one given before a later raise (unchanged from before; builder flagged it).
- [low] .yanf/log.jsonl / hooks.py:150-152 — a shell append can write a gate-approve event; approval still also needs the hook-protected approver field. Filed as I-057, out of scope.
- [low] plugins/yanf/lib/yanf/log.py:28-49 — last_approval re-reads the whole log on each call, and inbox calls it up to 3 times per approved task (awaits_approval, approval_subject, unlogged_approval). 261 KB today; cache per command if it grows.
- [low] docs/cli.md, docs/design.md — [maintenance], the tiers and the log-event requirement are not documented (carried by T-118).

## Review Guide

- plugins/yanf/lib/yanf/risk.py plan_approval/awaits_approval: the one rule T-142 extends; check that requiring the log event (not just the field) is the boundary you want, since every approval in this repo now depends on log.jsonl being intact
- plugins/yanf/lib/yanf/lifecycle.py _preconditions: the build hold now also applies from blocked (closes an old gap) but not from in-verify/in-pr, so a FAIL can still send a task back; the ship hold covers in-pr
- plugins/yanf/lib/yanf/risk.py check_maintenance: a bad [maintenance] or [risk.tier] makes every hold answer bad-config (exit 2) for all tasks, failing closed; Config.load and hooks never read it
- maintenance hold vs agent-writable rating/epic fields: decide whether the epic field should join the hook-protected fields before maintenance runs unattended
