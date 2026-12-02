---
task: T-001
result: FAIL
created: 2026-12-02T22:28:23Z
reviewer: Claude
check_evidence: .yanf/epics/m3-trackers-forges/updates/T-001/check.json
checks_passed: true
unchecked: false
---

# Verify T-001: FAIL

## Summary
QA: run/no-cli, backoff [2,4,8], auth/unreachable, per-prefix redaction, strip_url_credentials, every push refusal, hook agreement, doubles and the pass-through git double are each proven by tests/test_hostcli.py (43 tests pass, check PASS, test_hooks.py unchanged). No qa suite is configured in [feedback] (readiness note, not a task failure). Review: FAIL. push() runs 'git push -u origin <branch>' with no destination, so a configured remote.origin.push refmap decides where it lands; reproduced in a scratch repo with remote.origin.push=+refs/heads/feat:refs/heads/main, where hostcli.push of 'feat' force-updated origin/main and set feat to track origin/main. This contradicts 'push the task's own branch and nothing else' and the protected-branch guarantee.

## Findings
- [high] plugins/yanf/lib/yanf/hostcli.py:207 — a remote.origin.push refmap (in .git/config, or via GIT_CONFIG_COUNT/GIT_CONFIG_KEY_n env, since hostcli passes os.environ through) redirects 'git push -u origin feat' to a forced update of main; reproduced. Fix: push an explicit refspec refs/heads/<b>:refs/heads/<b> (explicit destination overrides the refmap) and add a PushTest with that config set asserting only refs/heads/<b> changes on the bare remote.
- [low] plugins/yanf/lib/yanf/hostcli.py:61,64 — redaction misses scheme-less userinfo (x-access-token:S@github.com), ?access_token= query params, 'Authorization: token S', and the suffix of dotted glpat- tokens (glpat-abc.def123 -> [redacted].def123). Extend the patterns and add tests.
- [low] tests/doubles.py:40 — calls.jsonl stores argv unredacted; test-only, but later tasks may pass tokens in argv.
- [low] plugins/yanf/lib/yanf/hostcli.py:190 — protected match is case-sensitive, so 'Main' pushes a new branch; harmless, note only.

## Review Guide

- plugins/yanf/lib/yanf/hostcli.py push(): confirm the fixed refspec is immune to remote.*.push, push.default and GIT_CONFIG_* env overrides; consider whether env passthrough should be scrubbed of GIT_CONFIG_* for pushes.
- plugins/yanf/lib/yanf/hostcli.py redact(): the token/userinfo patterns are the only leak barrier for later tasks; check them against real gh/glab error output.
- plugins/yanf/lib/yanf/hostcli.py _classify(): auth/unreachable/rate-limit detection is substring matching on CLI wording; any non-zero 'auth status' is treated as auth even if the cause is network.
- tests/doubles.py: shared by T-004/T-006/T-007/T-008; check the list-response counter and PATH restore semantics fit those tasks.
