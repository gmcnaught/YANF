---
task: T-001
result: FAIL
created: 2026-12-02T22:34:01Z
reviewer: Claude
check_evidence: .yanf/epics/m3-trackers-forges/updates/T-001/check.json
checks_passed: true
unchecked: false
---

# Verify T-001: FAIL

## Summary
QA: every criterion proven by tests/test_hostcli.py (51 pass; check PASS; test_hooks.py unchanged); refmap fix d843a7e holds (config and GIT_CONFIG_* tests). No qa suite in [feedback] (readiness note). Review: FAIL. Reproduced in a scratch repo: with push.followTags=true and push.pushOption set in config, hostcli.push also pushed refs/tags/v9 and delivered merge_request.merge_when_pipeline_succeeds and ci.skip to the remote's pre-receive. That breaks 'pushes the task's own branch and nothing else': a tag can trigger a release, and on GitLab the options can auto-merge past the person's merge gate or skip CI. Verified fix: git -c push.pushOption= push --no-follow-tags --no-recurse-submodules ... pushes only the branch, with no options.

## Findings
- [high] plugins/yanf/lib/yanf/hostcli.py:225 — push.followTags (config or GIT_CONFIG_* env) adds annotated tags to the push; reproduced refs/tags/v9 landing on the remote. Fix: pass --no-follow-tags and --no-recurse-submodules; add a PushTest with followTags=true and an annotated tag asserting the remote gets only refs/heads/<b>.
- [high] plugins/yanf/lib/yanf/hostcli.py:225 — push.pushOption from config/env reaches the server (reproduced merge_request.merge_when_pipeline_succeeds and ci.skip in pre-receive); on GitLab this can auto-merge into the base or skip CI. Fix: git -c push.pushOption= push ... (empty value clears the list); add a test with a pre-receive hook (receive.advertisePushOptions=true) asserting GIT_PUSH_OPTION_COUNT is 0.
- [low] plugins/yanf/lib/yanf/hostcli.py:225 — remote.origin.pushurl / url.<x>.pushInsteadOf can redirect the push to another repo; only the task branch, never forced. Consider resolving and logging the push URL, or note it in the docstring.
- [low] plugins/yanf/lib/yanf/hostcli.py:63,69,72 — redaction misses glrt-/gldt-/glptt-/gloas-/glft- tokens, 'Authorization: Digest' parameters and scheme-less user:p@ss@host; it over-matches 'Bearer\nfatal:' (\s+ crosses the newline), Note:bob@example.com, and fix-glpat-check -> fix-[redacted]. Add the prefixes, use [ \t]+ in the header pattern, anchor token prefixes on a non-word boundary; tests for each.
- [low] tests/test_hostcli.py:329 — the mirror test doesn't assert the push failed; it does fail closed, so assert r.code != 0 to pin that.

## Review Guide

- plugins/yanf/lib/yanf/hostcli.py push(): after the fix, check the argv is immune to every push.* and remote.*.push* config key (pushOption, followTags, recurseSubmodules, pushurl, pushInsteadOf, default); decide whether to scrub GIT_CONFIG_* from the env for pushes instead of per-key flags.
- plugins/yanf/lib/yanf/hostcli.py redact(): the only leak barrier for later tasks; weigh false positives on branch names against misses on newer GitLab token prefixes.
- plugins/yanf/lib/yanf/hostcli.py _classify(): substring matching on CLI wording; any non-zero 'auth status' is treated as auth, even when the cause is the network.
- tests/doubles.py: shared by T-004/T-006/T-007/T-008; the call log is unredacted by design (test-only temp dir).
