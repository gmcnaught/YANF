---
task: T-030
result: PASS
created: 2026-12-03T22:12:16Z
reviewer: Claude
check_evidence: .yanf/epics/test-suite-speed/updates/T-030/check.json
checks_passed: true
unchecked: false
commit: 5ae5f7aa17a38f473ee01ae41914d6a204dd30a8b51c2fb6d9711de0b29bfaea
---

# Verify T-030: PASS

## Summary
Third review, 5ae5f7a. All earlier findings fixed. The three old evasions are caught: a fresh template_steps key (300 > 100), a lambda build (300 > 100), and shared_fixture, which is gone. A declared template is exempt only on its first build in a scope. A forced rebuild is charged to the test (99). A first build over 100 fails, named template:<name>. Forge and verify_binding modules pass in reverse order; 9 of 9 sampled formerly failing ids pass alone. Merged onto 14941fe (with T-031, T-034, 0.3.0) cleanly: 643 OK. Ledger shows only the known version-string finding. No plugins/ or yanf.toml diff. Check evidence is for 5ae5f7a.

## Findings
- [medium] tests/helpers.py _SubprocessGuard.build_template: exempt work has no total. guard.shared is counted but never bounded or reported. A scratch module with MANY = [template_steps(heavy(95)) for _ in range(20)] ran 1,900 subprocesses from one test with 0 charged. Judgement: not a blocker. Each exempt build is capped at 100 and is a named module-level binding a reviewer sees in the diff. It is no wider than setUpClass/setUpModule, which the task exempts without any bound. Owner follow-up: cap or report shared starts per module (deterministic in any order), e.g. in tests/timings.py.
- [low] tests/helpers.py template_scope: class_template(cls, ...) accepts any class in the running test's MRO, so a declared template gets one extra exempt build per base class (ProjectTest scope: 2 x 95 exempt in one test). It is bounded by the class hierarchy. Consider allowing only type(case).

## Review Guide

- tests/helpers.py _SubprocessGuard.scan/build_template: what counts as a declared template (module-level binding in tests/, incl. dict/list items) and the first-build-per-scope exemption
- Owner decision: whether shared fixture and template work needs a per-module cap or a report (R9 exempts fixtures, and their total is unbounded)
