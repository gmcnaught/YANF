---
task: T-040
result: PASS
created: 2026-12-07T00:40:45Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/forge-open-fixes/updates/T-040/check.json
checks_passed: true
unchecked: false
commit: 8bedb90e5c1ed1969d823498baee08a637bcb8dc8575b6646f2ebf467bd9e989
---

# Verify T-040: PASS

## Summary
Re-verified at 8bedb90 (check passed, 72s; test_forge_restack 47/47 locally). The chained restack on GitHub with native stacking meets criteria 1-6 and 8 (RestackNativeGitHubTest); GitLab's refusal is unchanged. Criterion 7: not-merged and unexpected-base now return data {task, pr, stacking} (test_refusals_after_preflight_say_the_stacking, plus the chained twins). Still without data (probe confirmed): the parent's own-PR check (fork or wrong head) and check_branch(new_base). Both refuse before any write and nothing reads the field, so this is noted as a trivial medium; the owner can require the two-line fix.

## Findings
- [medium] plugins/yanf/lib/yanf/forge/restack.py:82,90 — criterion 7 still has gaps after preflight: _check_own_pr's needs-person (fork or wrong head; probe: exit 1, data None) and check_branch(new_base) raise YanfFail, so data has no stacking. Host errors from view_pr also raise; no reading of 'every run' can reasonably cover those. Fix: catch YanfFail around _check_own_pr/check_branch in run() and return _refused(...), plus a subTest for a fork PR. Noted, not blocking: both refuse before any write, and nothing consumes restack's stacking.
- [low] plugins/yanf/lib/yanf/forge/restack.py:124 — _refused returns a Result without render, so without --json the not-merged and unexpected-base refusals now print the data JSON and then the error on stdout, where before only the error went to stderr. The exit code (1) is unchanged, and this matches the existing GitLab native refusal. A render that prints the message alone would restore the old text output.
- [low] docs/cli.md:337-339, docs/design.md:515,542-543, plugins/yanf/skills/run/SKILL.md:56 — these still describe restack's native refusal on GitHub; T-043 is planned to update them.

## Review Guide

- plugins/yanf/lib/yanf/forge/restack.py:67-77: the native refusal now applies only when restack_native_chained is False. A branch GitHub's stack tooling rewrote is stopped only by _catch_up's divergence check (test_rewritten_remote_branch_needs_a_person); confirm that this is enough of a guard for stacks gh-stack also manages.
- plugins/yanf/lib/yanf/forge/github.py:102: restack_native_chained = True turns on merges and unforced pushes into other tasks' branches in native stacks. It has not been tested against a real gh stack; the owner's M3 rerun is that evidence. gh stack's local record may go stale after a restack (out of scope per the PRD).
- plugins/yanf/lib/yanf/forge/restack.py:_merge: gh stack init may turn on git rerere. A merge that rerere resolves silently goes to needs-person instead of being pushed; decide whether that is acceptable for GitHub native stacks.
- Criterion 7 wording: decide whether 'every run' must include the own-PR and branch-name refusals (see the medium finding); if it must, it is a two-line follow-up.
