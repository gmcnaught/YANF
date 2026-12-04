---
task: T-010
result: PASS
created: 2026-12-03T01:19:41Z
reviewer: Claude
check_evidence: .yanf/epics/m3-trackers-forges/updates/T-010/check.json
checks_passed: true
unchecked: false
---

# Verify T-010: PASS

## Summary
QA: AC1 proven by test_e2e_fixture GitHubFixtureTest (validate clean, tracker preflight ok, forge preflight stacking chained, sync records tracker_ref and sub-issues, second sync is one read). AC2 proven by DefaultFixtureTest (one argument, markdown, gh shim). AC3 not proven by a model run (it needs a person's gate approve); the same path is proven without a model by test_forge_open_reaches_a_pull_request, and a reviewer probe opened a stacked T-002 based on T-001's branch. AC4: cli.md, design.md and the e2e README match forge/, trackers/, hostcli.py and the skills; 'What yanf forge pushes' states all five points; Jira documented as not-implemented; M2.5 untouched; M3 row has no checkmark. AC5: check.json is a fresh PASS after the last commit. The ssh stand-in only execs git upload/receive-pack on DIR.origin.git and gh targets github.invalid, so nothing reaches the network. No guardrail files touched; risk low fits.

## Findings
- [low] AC3 — the model run through /yanf:run with tracker = github has not been run; the owner runs it (tests/e2e/README.md) and records .gh-calls.log showing pr create and pr set before M3 closes.
- [low] docs/design.md:950 — the M3 row starts 'Built:' and rewrites the Done-when column (GitHub only, two-task stack). There is no checkmark, but 'Built' reads as done while T-010 and the owner's scratch check are open; 'Scope:' would be safer, and the owner should confirm the narrowed exit criteria.
- [low] docs/cli.md forge code table — omits no-git (restack.py:61), bad-branch (base.py:105) and body-too-large (gitlab.py:88).
- [low] tests/e2e/make_fixture.sh:66-80 — GIT_SSH_COMMAND or GIT_SSH in the caller's environment overrides core.sshCommand, so git would try real ssh to github.invalid (it never resolves, so it fails rather than leaks); DIR containing spaces, quotes or $ breaks bin/ssh-origin and core.sshCommand. Unset those variables in the README run, or reject such a DIR.
- [low] tests/e2e/gh_double.py — ignores --repo and --hostname on issue/label/pr calls, so a wrong target repository would go unnoticed; checking it equals github.invalid/example/textkit would make the double stricter.

## Review Guide

- docs/design.md §12 M3 row: confirm the rewritten Done-when (GitHub only, two-task scratch stack) and that 'Built:' is the wording you want before M3 closes.
- docs/cli.md 'What yanf forge pushes' and design.md §7 'Push reach': these are the statements you rely on for the conductor's unprompted restack; check they say what you approved.
- tests/e2e/make_fixture.sh ssh-origin: the fixture's network isolation rests on core.sshCommand and the .invalid host; check you're happy with that in CI.
- AC3: run the README's GitHub-tracker model run once and keep the .gh-calls.log; no test or agent can do the gate approve step.
