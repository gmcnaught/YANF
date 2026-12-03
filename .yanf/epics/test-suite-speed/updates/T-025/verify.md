---
task: T-025
result: PASS
created: 2026-12-03T17:20:04Z
reviewer: Claude
check_evidence: .yanf/epics/test-suite-speed/updates/T-025/check.json
checks_passed: true
unchecked: false
commit: c087d48e9337dc1484521b597a6092d41df78fb3524e7a53b178cd86c2cbf160
---

# Verify T-025: PASS

## Summary
Additive test-only change meets all ACs. Copies carry no template path (.git/config origin, worktrees/*/gitdir, worktree .git file; commondir is relative; .yanf and yanf.toml clean). Verified by hand: yanf start of a new task in a copy, push/fetch, and a copy of a template built from a copy. Per-class/per-build memo, no shared mutable state between tests, no temp dirs left (isolated TMPDIR) including failed builds. fresh_raise yields new instances. Existing tests untouched; fill_sections refactor is behaviour-identical. Full suite 592 OK on Python 3.11 (93s). 22 mutants: 15 killed; survivors are low-risk gaps below.

## Findings
- [low] tests/helpers.py:373-381 — _repoint's symlink branch and the resolve() variant have no test (mutants skipping them survive). Works by hand: an absolute symlink is repointed; the engine creates no symlinks today.
- [low] tests/helpers.py:286 — per-class memo isolation untested: sharing _MODULE_TEMPLATES or inheriting the memo via getattr survives; a shared memo would let a class cleanup delete a module template still in use.
- [low] tests/helpers.py:313 — re-raising a memoized build failure as a fresh instance is untested (mutant 'raise got' survives).
- [low] tests/helpers.py:156 — calling use_template twice in one test merges into the existing sibling copy (dirs_exist_ok) and leaves a stale self.origin if the second template has no origin.git.
- [low] tests/helpers.py:301 — module_template has no guard against import-time calls (only the docstring); check T-026..T-029 for module-level calls.

## Review Guide

- tests/helpers.py:_repoint/_carriers: byte replace of template entry paths, longest first; check carrier scan covers every file and symlink
- tests/helpers.py:_template: memo per class (cls.__dict__) or module, failure memoized and re-raised fresh, cleanup registered before build
- tests/test_helpers_templates.py:GitCopyTest: greps the whole copy and origin for the template path
