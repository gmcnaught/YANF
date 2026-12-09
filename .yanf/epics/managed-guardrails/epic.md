---
name: managed-guardrails
title: "Guardrails on shared, managed tools"
prd: guardrail-hardening
status: in-progress
created: 2026-12-09T02:25:35Z
updated: 2026-12-09T02:34:49Z
tracker_ref: "165"
---

# Epic: Guardrails on shared, managed tools

## Overview
Replaces hand-written guardrail code with maintained tools and platform features. One task,
T-175.

The owner asked for it in chat on 2026-12-08, when they closed epic/guardrail-hardening:
"close the hardening epic - and create a task to rewrite what hardening there is to leverage
the shared, managed tools we began researching."

It is filed under prd/guardrail-hardening because an epic needs a PRD. That PRD's approval
doesn't cover this change of direction; the plan approval of T-175 does.

## Approach
What the owner said on 2026-12-08, which decides the trade-offs:
- A person reviews every pull request to `main`. A gap that can't put code on `main` without
  that review is accepted.
- The risk to cover is agent error, not a deliberate bypass.
- Reuse maintained components; there is no standard-library-only rule.

| Concern | Held by |
|---|---|
| The base branch: pull request required, no force push | the code host's ruleset |
| Tests and file hygiene on every pull request | CI, as required status checks |
| Secrets and broken files at commit time | pre-commit, pre-commit-hooks, gitleaks |
| Early refusal of the usual wrong commands | Claude Code permission rules |
| YANF's own rules (approvals, roles, task scope) | a small hook |

Looked at and not used: cc-safety-net, longline, hook-rs, claude-code-guardian,
destructive_command_guard and claude-safety-guard (fit, maintenance or license); bashlex and
tree-sitter-bash (no shell parser is needed once the rules above hold).

## Contracts
- `yanf hook` keeps its protocol: hook JSON on standard output, exit 0, open on an internal
  error.
- Approvals in chat keep working in the main conversation, and stay denied to subagents.
