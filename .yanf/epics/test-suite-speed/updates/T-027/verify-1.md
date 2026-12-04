---
task: T-027
result: FAIL
created: 2026-12-03T20:03:45Z
reviewer: Claude
check_evidence: .yanf/epics/test-suite-speed/updates/T-027/check.json
checks_passed: true
unchecked: false
commit: 1657277105ef4d31ccd47c55839ffac563afa270ce8a11500103a71cb44a737d
---

# Verify T-027: FAIL

## Summary
Proofs reproduce: suite_ledger check 0 findings (611 tests); coverage from a plain clone on python3.13 loses 0 items (8682->8689), full suite green, no temp leftovers; the four files pass reversed, per class and per sampled id; no plugins/ or yanf.toml change, stdlib only. Driver twins keep their URLs, API paths, error codes and sentinel checks (most GitLab arms gained asserts). Fails on isolation: in test_forge_open the GitLab subTest reuses the GitHub subTest's origin, so the twin no longer runs against a fresh remote (R6).

## Findings
- [medium] tests/test_forge_open.py:115 use_forge - a second call in one test copies origin.git over the existing <tmp>-origin.git (helpers._copy_template uses dirs_exist_ok and does not empty it), so the GitLab arms of OpenTest.test_opens_a_stacked_pull_request and test_a_forks_pull_request_is_never_reused start with B's branch already pushed by the GitHub arm (probe: remote B sha before=None, after GitHub open=d9ee696, GitLab copy=d9ee696). assert_one_safe_push's remote_sha==local_sha check is then vacuous for GitLab, and R6 (no test sees another's writes) is broken. Fix: remove the old <tmp>-origin.git before re-copying in use_forge (restack and hostcli already start fresh).
- [low] plugins/yanf/lib/yanf/hostcli.py:232 - the ':' refspec refusal is an equivalent mutant: _BAD_REF also refuses ':', so dropping the check changes only the reason text, which no test asserts; not caught on base or branch (0/210 base, 0/182 branch). File a follow-up to assert the ':' reason text in PushTest.refuse. The other miss (dropping 'dial tcp') is caught by RunTest.test_unreachable and RedactionTest on base and branch.
- [info] tests/test_helpers_templates.py PrdCopyTest.test_copy_answers_like_a_fresh_build flaked once in a full run (approved_at 41Z vs 42Z, a second boundary); outside T-027's scope, worth an intake item.

## Review Guide

- tests/test_forge_open.py use_forge: the origin copy on the second call in a test
- tests/test_forge_drivers.py PreflightTest/StatusTest: each GitLab arm keeps the old twin's asserts plus the GitHub ones
- tests/test_forge_restack.py test_prs_from_forks_need_a_person: GitHub cases share one project; refusals assert_untouched
- tests/condensed/forge.txt: 67 mappings, ledger-checked
