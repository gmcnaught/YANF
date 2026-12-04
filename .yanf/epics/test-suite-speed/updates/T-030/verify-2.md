---
task: T-030
result: FAIL
created: 2026-12-03T21:47:37Z
reviewer: Claude
check_evidence: .yanf/epics/test-suite-speed/updates/T-030/check.json
checks_passed: true
unchecked: false
commit: e9d2a103dbc895b107a125b4075aa5b0d6c7cc83e900775c26c65c88509e627a
---

# Verify T-030: FAIL

## Summary
Re-review of e9d2a10. Fixes 1-4 hold: forge, hooks, verify_binding and inpr_binding modules pass in reverse method order; 18/18 sampled formerly failing ids pass alone; raising a limit or adding an id fails the freeze while lowering passes; a file run as __main__ uses its module id; a removed wrapper raises. Ledger 0 findings (609 tests); check evidence is for e9d2a10. Fails because the template exemption is a loophole: any build with a fresh key, and any direct shared_fixture() call, takes its subprocesses off the test's count with no limit.

## Findings
- [high] tests/helpers.py:320 (_template wraps build in shared_fixture) and helpers.py:551 (public shared_fixture): the exemption covers any memo miss, not one shared build. A test calling class_template(type(self), template_steps(heavy)) in setUp, module_template(lambda p: ...) in its body, or 'with helpers.shared_fixture():' directly started 300 subprocesses per test and passed; a scratch module exempted 900 across 4 tests, while the same work in a plain test failed at 300 > 100. guard.shared is counted but never checked. This breaks R9 ('above the limit only if listed in the allowance table'). Fix: exempt only the first build of each (owner, build name) in a run and charge any rebuild to the running test, or cap each exempt build at SUBPROCESS_LIMIT. Make shared_fixture private, and add guard tests for a fresh-key rebuild and for direct use.

## Review Guide

- tests/helpers.py _template / shared_fixture: what qualifies as an uncharged build, and whether a rebuild or direct use can escape the count
- tests/test_subprocess_guard.py: add loophole tests (fresh build key per test, lambda build, direct shared_fixture)
