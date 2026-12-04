---
task: T-030
result: FAIL
created: 2026-12-03T21:31:42Z
reviewer: Claude
check_evidence: .yanf/epics/test-suite-speed/updates/T-030/check.json
checks_passed: true
unchecked: false
commit: 68d7d91e3e02e8ea237faed4c13b583def30ee5bf8f9e6146aa17ee42ff9d73c
---

# Verify T-030: FAIL

## Summary
Guard counts correctly (Popen/run/check_output/os.popen counted, mocks not, fixtures not charged, overflow reported alongside a test's own failure, subTests charged to the parent id, every test_*.py import asserted). Full suite 603 OK, ledger 0 findings, plain-clone py3.13 coverage lost 0. But counts depend on test order: lazily built templates are charged to whichever test builds them, so 53 ids fail when run alone and test_forge_open/test_forge_restack fail in reverse method order, breaking R8 and R9's determinism.

## Findings
- [high] tests/helpers.py:487-505 (guard run wrapper) with helpers.py:311 _template: class/module templates built lazily from setUp or a test are charged to that test, so counts are order-dependent. 53 single ids fail run alone (test_forge_open 31, test_forge_restack 16, test_verify_binding 2, test_forge_drivers.StatusTest.test_ci 154>150, plus hooks_evidence, hooks_gitconfig, inpr_binding), and reverse method order fails test_forge_open (test_the_post_submit_check_compares_with_the_verified_sha) and test_forge_restack (test_restacks_the_chain 230>200). Violates R8 (single id alone, reverse order). Fix: don't charge template builds (stash/restore the count around build in _template), add a test for it, re-measure; the two 105 'first test in its class' entries should then drop.
- [medium] tests/test_subprocess_guard.py:25 FROZEN_ALLOWANCE pins ids only: any limit can be raised (to any value over 100) with no test failing, so the table can grow without a person. Pin each id's limit as a ceiling (id -> max limit) so only lowering or removing passes.
- [low] tests/helpers.py:466 limits are keyed by self.id(), so running a file directly (python3 tests/test_forge_drivers.py, test_hooks_push.py also has a __main__ block) yields __main__.* ids and allowed tests fail at 100. Map __main__ to the file stem or document the supported invocation.
- [low] tests/helpers.py:477 idempotency checks only the sentinel on TestCase: if something restores TestCase.run (suite_ledger's installed() ExitStack restores the run it captured before discovery imported helpers), a later import sees the sentinel and the guard stays off for that process. Check that TestCase.run is still the guard's wrapper.

## Review Guide

- tests/helpers.py _install_subprocess_guard: what is charged to a test vs a shared fixture (lazy class_template/module_template builds)
- tests/test_subprocess_guard.py AllowanceTableTest: whether limits, not just ids, are frozen
- Reproduce: cd tests && python3 -m unittest test_forge_open.OpenTest.test_opens_a_stacked_pull_request (165 > 100)
