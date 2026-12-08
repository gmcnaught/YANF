---
task: T-050
result: PASS
created: 2026-12-08T00:20:37Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/m3-followups/updates/T-050/check.json
checks_passed: true
unchecked: false
commit: ee7f3039acc7862d6285990411ddc74c6c588ade6a58e19a78993f1e212935c3
---

# Verify T-050: PASS

## Summary
All 11 criteria met. QA: tests_forge_drivers 85/85 OK in the worktree; check.json PASS 94.63s/120s on ee7f303, clean. Manual evidence (worktree engine against this repo): base_protection {branch: main, pull_request_required: true, force_push_blocked: true, deletion_blocked: true, source: rulesets}, ok true. Shared preflight(driver) unchanged; open/restack/status call only it; SUBPROCESS_ALLOWANCE and doubles.py untouched. write_calls exemption needs gh, exactly two argv and the rules path prefix, so any -X/-f/--method flag still counts as a write and check_branch rejects whitespace and leading '-'. Reviewer mutations on a scratch copy: rules call in shared preflight -> 11 failures; non-dict entries counted -> test_github_rule_types fails. Result returned, no printing, stdlib only. Docs match code, including classic protection not read and the false warning.

## Findings
- [low] docs/cli.md:293 — base-branch fallback lists [git] base, origin default, main/master but config.base_branch (config.py:196) then falls back to the current branch or 'main'; add 'else the current branch'.
- [low] plugins/yanf/lib/yanf/forge/github.py:234 — the branch goes into the API path unencoded; a legal ref containing '#' or '%' would read the wrong path and report null/couldn't be checked. Still a GET; PRD asks for no encoding. urllib.parse.quote(branch, safe='/') would fix it if wanted.

## Review Guide

- plugins/yanf/lib/yanf/forge/__init__.py:86-125: _preflight is the only caller of branch_protection; confirm the report-only contract (no gate or readiness reads base_protection) is what you want long term.
- docs/cli.md:316-325 and docs/design.md:681: the classic-protection false warning is accepted by the PRD; check the warning wording is acceptable for repos protected only by classic rules.
- tests/test_forge_drivers.py:194: the write_calls read exemption for the rules GET; it is narrow (gh, two argv, rules prefix), keep it from widening.
