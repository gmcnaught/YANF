---
task: T-007
result: PASS
created: 2026-12-03T00:18:25Z
reviewer: Claude
check_evidence: .yanf/epics/m3-trackers-forges/updates/T-007/check.json
checks_passed: true
unchecked: false
---

# Verify T-007: PASS

## Summary
Round 2: the round-1 high and both mediums are fixed and tested. Every stack ancestor is pushed through hostcli.push before gh stack submit; a refused or diverged ancestor gives needs-person without submitting. Heads and tags on every remote are compared in a finally, so a failed submit that pushed partway is still caught. Merged and closed PRs are refused, and fork PRs are never adopted (GitHub isCrossRepository, GitLab project ids; unknown means not ours). Check PASS is fresh (after c1f10cd); 114 forge tests pass; changes stay in the owner-extended scope. What remains is detection after submit pushes, which is the approved spec's design for submit (step 7), and the unverified-ancestor-commits issue, which belongs to I-010. Both are recorded as follow-ups.

## Findings
- [medium, follow-up] plugins/yanf/lib/yanf/forge/open.py:107-118 — a push that submit makes on its own is detected after it lands, not prevented. _stack_ancestors (open.py:212) follows only yanf depends_on, so branches in gh's own stack beyond those (descendants, non-yanf branches) can be pushed by submit and are then reported as needs-person. This is within the approved step 7. Follow-up once the owner's real gh stack run confirms its CLI: read gh's stack before submit and refuse unless it is exactly the yanf ancestors plus this task.
- [medium, follow-up to I-010] plugins/yanf/lib/yanf/forge/open.py:229 — _send_ancestors pushes another in-pr task's local commits (possibly made after its verify) to that task's open PR. Submit would push them anyway, and doing it through hostcli is the safer path, but the commits are unverified. Extend I-010 so an ancestor's pushed HEAD must equal its verified sha, else needs-person.
- [low] plugins/yanf/lib/yanf/forge/open.py:_remote_refs — the snapshot doesn't see refs outside heads and tags, or a GH_REPO override sending gh elsewhere. A pushurl different from the fetch URL is already refused by hostcli.push before submit. If ls-remote fails inside the finally, its host-error replaces submit's own error.
- [low] plugins/yanf/lib/yanf/forge/open.py:_ours — a same-branch PR whose repository gh/glab doesn't report is ignored. The create that follows then fails with a host 'already exists' error rather than a clear needs-person.
- [low] tests/test_forge_open.py — the suite is at 94s of the 120s budget. Share fixtures before T-008 adds its tests.

## Review Guide

- forge/open.py native path (_send_ancestors, the try/finally snapshot): the push boundary. Confirm with the owner's real gh stack run that submit pushes nothing beyond what YANF just pushed; if it ever moves a ref, flip github.py native_submit to rewrites: True.
- forge/github.py and gitlab.py find_pr: which existing PRs are adopted (open, same repository). This is the trust boundary for recording pr.
- I-010: the verify report is not tied to a commit. forge open now pushes both the task's and its ancestors' HEADs on that basis.
