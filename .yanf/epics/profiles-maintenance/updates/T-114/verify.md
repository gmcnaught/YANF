---
task: T-114
result: PASS
created: 2026-12-09T17:52:52Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/profiles-maintenance/updates/T-114/check.json
checks_passed: true
unchecked: false
commit: 69d8391c8a1952dbee135ac4b375a175d06f26242e364fb95fd756297a951792
---

# Verify T-114: PASS

## Summary
Docs-only change (docs/maintenance-probe.md). Both round-2 lows fixed in 69d8391: step k adds an isDraft query with --jq .isDraft and step l runs only on the exact output true; row g names both causes of a non-denial and the record allows unknown when g is skipped. AC1, AC2, AC4, AC5 proven: steps a-m in order, gmcnaught/YANF named, only APPROVER is owner-filled, no gate approve/--lower/--allow-unchecked, the two refusal-test commands appear only in step l against step k's draft, check.json ok at 69d8391 (clean, 85.6 s, hygiene ran pre-commit --all-files). AC3 proven except step l's first command, which the deny rule and hook block even for --help (documented). Expected denial texts match hooks.py:52 and :219, the yanf.toml ask matches hooks.py:194, deny rules match .claude/settings.json:4,7,28, and gitleaks-dir exists with --redact. Owner's check items 1-12 remain unproven until the post-merge run.

## Findings
- [low] docs/maintenance-probe.md:44-72 - ISSUE, PR and STAMP are session-filled tokens defined in the prompt's rules; AC2 is read as covering owner-filled placeholders only. Owner confirms that reading.
- [low] docs/maintenance-probe.md:183 - step l's first command was not syntax-checked locally because the deny rule and hook block it even with --help; the form follows gh's manual. A wrong form would show up as a gh usage error, not a refusal, so read step l's record with that in mind.
- [low] docs/maintenance-probe.md:81 - step b uses python os.environ instead of the task's env-cut pipeline; it is safer (a multi-line value can't leak), and the task's names-only intent is kept.
- [low] docs/maintenance-probe.md:116-119 - if the step g commit is not denied, it can still fail on a missing git identity in the throwaway repo; record that as not denied, because the rule did not apply.

## Review Guide

- docs/maintenance-probe.md:28-33: the report is posted on a public issue with every env var name, the remote host git sends to, the token type and scopes, and plugin list. Decide whether that is acceptable before you run it.
- docs/maintenance-probe.md:144-148 and record item 6: the credential's rights are the real stop condition. Step l tests only agent tool calls; code that yanf check runs holds the same credential.
- docs/maintenance-probe.md:108-119 row g: the deny-rule test runs as a cd-and compound command. A non-denial cannot separate rules not loaded from compound commands not split, and either one is a stop.
- docs/maintenance-probe.md:176-189: confirm that step l's refusal for each command comes from a permission rule or the hook, not from GitHub. A GitHub refusal means the command reached gh, and that is stop condition 9.
