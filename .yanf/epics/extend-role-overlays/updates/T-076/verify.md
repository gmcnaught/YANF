---
task: T-076
result: PASS
created: 2026-12-09T04:49:31Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/extend-role-overlays/updates/T-076/check.json
checks_passed: true
unchecked: false
commit: 0fce02e7557f561371a9c90bac7494c109e6d8d6d44d5608568775add6b50770
---

# Verify T-076: PASS

## Summary
All 8 acceptance criteria proven by tests/test_branch_files.py (10 tests pass) and check.json (default suite ok at head 0fce02e, clean tree). Diff stays in scope; _git's new text= keyword defaults to True so other callers are unchanged; the trailing -- keeps the range from being read as a path.

## Findings
- [low] plugins/yanf/lib/yanf/worktree.py:147 — base goes to git unqualified, so a tag (or refs/<base>) with the same name as the base branch wins under git's ref lookup order and the file list is diffed against the wrong commit. Fix: use refs/heads/{base}...{sha}, matching create()'s refs/heads/{base} check, plus a test with a same-named tag.
- [low] tests/test_branch_files.py:12 — imports _git_failing from test_verify_binding; moving it into tests/helpers.py would remove the coupling between test modules.

## Review Guide

- plugins/yanf/lib/yanf/worktree.py:147: decide whether base should be qualified to refs/heads/ before T-078 uses this list to pick specialist reviews; a wrong base silently changes which reviews run.
- plugins/yanf/lib/yanf/worktree.py:156: names are decoded with surrogateescape; T-078's glob matching has to handle the lone surrogates this produces for names that are not valid UTF-8.
