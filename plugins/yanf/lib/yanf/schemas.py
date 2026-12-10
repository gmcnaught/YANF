"""Artifact contracts: fields, statuses, allowed transitions and templates.

These are what make components replaceable. Any component may produce an
artifact; `yanf validate` decides whether it meets the contract.

A schema's optional "fields" map types fields that may be left out. Unset or
empty always passes; a set value must match its type. Types:

    url     an http:// or https:// URL string with a host
    sha     a full git commit sha: 40 (SHA-1) or 64 (SHA-256) lowercase hex digits
    intake  an intake item's id: I- and three or more digits, like I-001

The task schema declares `pr`, the task's pull request URL, which
`yanf forge open` writes, and `intake`, the intake item a maintenance task
fixes, which `yanf new task --intake` writes. The verify schema declares `commit`, the sha of the
branch tip a review was recorded against, which `yanf review record` writes
(null outside a git project). Reports from before it have none and stay valid.
The verify schema's optional list `steps` names the review steps a PASS declares done.
"""

RISK_LEVELS = ["low", "medium", "high"]

# Status values `yanf advance` refuses: a person sets them, through `yanf gate approve` for
# a PRD. Every status a proposal can move to is here, so `yanf advance` never changes one.
GATED = {"prd": {"approved"}, "proposal": {"accepted", "rejected"}}

SCHEMAS = {
    "intake": {
        "prefix": "I",
        "required": ["id", "title", "kind", "status", "created", "updated"],
        "enums": {
            "kind": ["idea", "bug"],
            "status": ["new", "triaged", "promoted", "rejected", "duplicate"],
        },
        "transitions": {
            "new": ["triaged", "rejected", "duplicate"],
            "triaged": ["promoted", "rejected", "duplicate", "new"],
            "promoted": [],
            "rejected": ["new"],
            "duplicate": ["new"],
        },
        "sections": ["Description"],
        "review_sections": [],
    },
    "prd": {
        "required": ["name", "title", "status", "created", "updated"],
        "enums": {"status": ["draft", "in-review", "approved", "done", "archived"]},
        "transitions": {
            "draft": ["in-review", "archived"],
            "in-review": ["draft", "approved", "archived"],
            "approved": ["draft", "done", "archived"],
            "done": ["archived"],
            "archived": ["draft"],
        },
        "sections": [
            "Summary",
            "Problem",
            "Users",
            "Requirements",
            "Acceptance Criteria",
            "Failure Behavior",
            "Verification Plan",
            "Out of Scope",
            "Open Questions",
        ],
        # Sections that must have real content before the PRD goes to review.
        "review_sections": [
            "Summary",
            "Problem",
            "Users",
            "Requirements",
            "Acceptance Criteria",
            "Failure Behavior",
            "Verification Plan",
            "Out of Scope",
        ],
    },
    "epic": {
        "required": ["name", "title", "prd", "status", "created", "updated"],
        "enums": {"status": ["open", "in-progress", "done", "archived"]},
        "transitions": {
            "open": ["in-progress", "archived"],
            "in-progress": ["done", "open", "archived"],
            "done": ["in-progress", "archived"],
            "archived": ["open"],
        },
        "sections": ["Overview", "Approach", "Contracts"],
        "review_sections": [],
    },
    "task": {
        "prefix": "T",
        "required": ["id", "title", "epic", "status", "created", "updated"],
        "enums": {
            "status": ["open", "in-progress", "blocked", "in-verify", "in-pr", "done", "discarded"],
            "impact": RISK_LEVELS,
            "likelihood": RISK_LEVELS,
            "risk": RISK_LEVELS,
        },
        "lists": ["depends_on", "conflicts_with", "scope"],
        # Optional typed fields (see the module docstring).
        "fields": {"pr": "url", "intake": "intake"},
        "transitions": {
            "open": ["in-progress", "blocked", "discarded"],
            "in-progress": ["in-verify", "blocked", "open", "discarded"],
            "blocked": ["open", "in-progress", "discarded"],
            "in-verify": ["in-progress", "in-pr", "blocked", "discarded"],
            "in-pr": ["in-progress", "done", "discarded"],
            "done": [],
            "discarded": ["open"],
        },
        "sections": ["Description", "Acceptance Criteria", "Technical Notes"],
        "review_sections": ["Description", "Acceptance Criteria"],
    },
    "verify": {
        "required": ["task", "result", "created"],
        "enums": {"result": ["PASS", "FAIL"]},
        "lists": ["steps"],
        "fields": {"commit": "sha"},
        "transitions": {},
        "sections": ["Summary", "Findings"],
        "review_sections": [],
    },
    # A change an agent proposes and a person decides (prd/pm-proposals R1). Both decisions
    # are final and both are in GATED. `validate` has the rules a table can't say: the id's
    # form, at least one target, a Rationale with content, `decided_by` once decided.
    "proposal": {
        "prefix": "P",
        "required": ["id", "title", "kind", "status", "targets", "key", "created", "updated"],
        "enums": {
            # A plain list: a new kind is one entry here.
            "kind": ["reprioritize", "split", "close", "scope", "revert"],
            "status": ["open", "accepted", "rejected"],
            "close_to": ["discarded", "rejected", "duplicate"],
        },
        "lists": ["targets", "applied"],
        "transitions": {
            "open": ["accepted", "rejected"],
            "accepted": [],
            "rejected": [],
        },
        "sections": ["Rationale", "Evidence"],
        "review_sections": [],
    },
}

# Task statuses that satisfy a dependency. "in-pr" counts so dependent work can
# be built on the prerequisite's branch and shipped as a stacked pull request.
DEP_SATISFIED = {"in-pr", "done"}
TASK_CLOSED = {"done", "discarded"}

TEMPLATES = {
    "intake": """
# {title}

## Description

{description}
""",
    "prd": """
# PRD: {title}

## Summary
<!-- One paragraph: what we're building and why now. -->

## Problem
<!-- What's wrong today, for whom, and the evidence. -->

## Users
<!-- Who is affected; what they can reach and do. -->

## Requirements
<!-- What the system must do. Be specific about data, permissions and limits. -->

## Acceptance Criteria
<!-- Testable statements. One checkbox each. -->
- [ ]

## Failure Behavior
<!-- What happens when things go wrong: expired sessions, bad input, outages. -->

## Verification Plan
<!-- How we will prove it works, including how a stranger is kept out. -->

## Out of Scope
<!-- What this explicitly does not include. -->

## Open Questions
<!-- Must be empty, or say "None", before review. -->
""",
    "epic": """
# Epic: {title}

## Overview
<!-- What this epic delivers, from PRD {prd}. -->

## Approach
<!-- Architecture decisions, module boundaries, what existing code is reused. -->

## Contracts
<!-- Edge tests (end-to-end, load) this epic must keep passing. -->
""",
    "task": """
# {id}: {title}

## Description
<!-- What to build, in this task only. -->

## Acceptance Criteria
- [ ]

## Technical Notes
<!-- Files, interfaces, pitfalls. -->
""",
    "verify": """
# Verify {task}: {result}

## Summary
{summary}

## Findings
{findings}
""",
    "proposal": """
# {title}

## Rationale

{rationale}

## Evidence

{evidence}
""",
}

PLACEHOLDER_MARKERS = ["TBD", "TODO", "FIXME", "XXX", "lorem ipsum"]
