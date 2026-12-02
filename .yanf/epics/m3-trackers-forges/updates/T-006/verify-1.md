---
task: T-006
result: FAIL
created: 2026-12-02T23:15:11Z
reviewer: Claude
check_evidence: .yanf/epics/m3-trackers-forges/updates/T-006/check.json
checks_passed: true
unchecked: false
---

# Verify T-006: FAIL

## Summary
Drivers, preflight and status meet their criteria (68 forge tests pass, check PASS, hooks test unchanged), but the dispatcher runs the host preflight before an open/restack module can refuse. That breaks the epic's rule that forge open refuses before any host call, and T-007 can't fix it within its own scope.

## Findings
- [high] plugins/yanf/lib/yanf/forge/__init__.py:76 — run() calls preflight(driver) (gh auth status, stack --help, extension list) before mod.run, and the module contract hands it a precomputed check. T-007 requires not-verified/risk-raised/gated/dirty with no gh/glab call (epic: refuse before any host call), and its scope is open.py only. Fix: let the action module run preflight itself (pass a callable or the driver only) and add a test that a loaded action runs before any host call.
- [low] plugins/yanf/lib/yanf/forge/base.py:12 — 'the only push YANF makes goes through hostcli.push' isn't true once run_native(native_submit) runs gh stack submit, which pushes from inside gh. Nothing calls it in T-006 (preflight/status only call auth, stacking, native()), and the epic does allow a native submit method. Fix the docstring. Constraint for T-007: call it only after hostcli.push, then verify the remote SHAs of every branch gh stack submit may push, not only the task's.
- [low] plugins/yanf/lib/yanf/forge/github.py:48 — the repo column is taken as the first column containing '/', not by position, so a row with an empty repo and a '/' in a later column ('gh stack<TAB><TAB>github/x') reads as first-party. Also, gh's owner/repo omits the host, so github/gh-stack installed from another host passes. Parse cols[1] by position; consider requiring an exact allowlist of repos.
- [low] plugins/yanf/lib/yanf/forge/gitlab.py:70 — --description=<body> goes in argv. A body of 65,536 two-byte characters exceeds Linux MAX_ARG_STRLEN (128 KiB, probed: E2BIG), and hostcli then reports it as no-cli (exit 2). T-007 should cap the GitLab body by bytes, or the driver should pass it another way.

## Review Guide

- forge/__init__.py run(): the open/restack module contract (who runs preflight, and when) is the interface T-007 and T-008 build on; settle it here.
- forge/github.py _stack_extension and stacking(): the native-vs-chained call rests on gh's extension-list format and on cobra exiting non-zero for 'gh <unknown> --help'. Both are seen only through doubles. A gh alias named 'stack' would also look native.
- forge/base.py auth(): any failing 'auth status' that doesn't match the network patterns is reported as auth, including HTTP 5xx, proxy refusals, and a second configured host failing. Check that this is acceptable.
- forge/gitlab.py create_pr --yes: it skips only glab's interactive Submit/Preview/Cancel menu, which can't be answered under stdin=DEVNULL anyway. It doesn't push (no --push or --create-source-branch). People review on the MR.
