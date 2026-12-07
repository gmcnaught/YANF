---
task: T-042
result: PASS
created: 2026-12-07T04:19:49Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/forge-open-fixes/updates/T-042/check.json
checks_passed: true
unchecked: false
commit: e808b7d6691098b1325cf98d9958b91aa01c26898504336f578422b58d7c48a5
---

# Verify T-042: PASS

## Summary
Rework at e808b7d meets all 12 acceptance criteria. Criterion 7 is now met: an in-pr ancestor with no recorded pr has its pull request looked up by branch (_ours(find_pr)) and its base read; none found after exit 0 or on a native rerun is needs-person with open.json; after exit 9 an ancestor that has no pull request is left alone (there is none to read), one that has is still read. The looked-up URL is never written to the ancestor. 163 forge open tests pass (7 new); check PASS at e808b7d in 97.56s of 120s. The origin-at-V check now reuses the listing taken right after submit; nothing runs between the two points, so the guard is unchanged.

## Findings
- [low] plugins/yanf/lib/yanf/forge/open.py:_check_bases (lookup) - an ancestor's pull request is never checked for state open; find_pr returns a closed one when no open one exists (github.py:196), and a closed ancestor pull request with the right base passes. A needs-person on a non-open ancestor pull request would close this.
- [low] plugins/yanf/lib/yanf/forge/open.py:267 and the _check_bases docstring - say submit exit 9 'opened none', but test_submit_exit_9_with_the_pull_request_already_open_edits_and_records_it covers submit opening the task's pull request before exiting 9. Behaviour is right (a found ancestor pull request is still read); reword the comments.
- [low] native rerun after an exit-9 run whose edit or base check failed, with an ancestor that has no pull request: chained is false on the rerun, so it stays needs-person until a person opens or records the ancestor's pull request. The message says so; document it in T-043.
- [low] check now takes 97.56s of the 120s budget (about 80s before T-042).
- [low] plugins/yanf/lib/yanf/forge/open.py:315 - data.note is a new key on every forge open result; confirm T-043 documents it in docs/cli.md.

## Review Guide

- plugins/yanf/lib/yanf/forge/open.py:205-209 and 290-296: a native open now overwrites the title and body of any open pull request on the task's own branch, including one a person opened by hand (the task asks for it).
- plugins/yanf/lib/yanf/forge/open.py:254-280: submit exit 9 now runs gh pr create on lifecycle.stack_base(task) and moves the task to in-pr; a new host write on the native path, after the remote-ref comparison.
- plugins/yanf/lib/yanf/forge/open.py:_check_bases: the only guard against gh stack submit retargeting a pull request from a stale stack record; check the exit-9 exception (ancestor with no pull request left alone) is the policy you want.
- plugins/yanf/lib/yanf/forge/open.py:244-258: the origin-at-V check now reads the remote listing taken right after submit instead of listing again; confirm no host call can sit between them in future edits.
- gh stack submit exit 9 and its pull request behaviour come from gh-stack v0.3.0 docs; the owner's scratch-repo run in the PRD verification plan is the first real evidence.
