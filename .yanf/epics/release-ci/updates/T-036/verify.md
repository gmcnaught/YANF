---
task: T-036
result: PASS
created: 2026-12-04T03:14:05Z
reviewer: Claude
check_evidence: .yanf/epics/release-ci/updates/T-036/check.json
checks_passed: true
unchecked: false
commit: 8e196d036b3a560d2cb6855481ff52c28b2b7927e1369ad6a85555d169f79b4d
---

# Verify T-036: PASS

## Summary
Release workflow meets R1-R8: push-to-main/dispatch only with a main-ref gate on plan; read-only default token, contents:write only on publish, which uses no actions; publish needs plan+test and the implicit success() gate; tag via POST git/refs on github.sha, re-read and compared, then gh release create --verify-tag (no --target). release_info.py and its 19 in-process tests are correct; real 0.3.0 notes extract lines 4-62 exactly. Protect Main is a branch-only ruleset; no tag rulesets. yanf check passes at 8e196d0. One medium: 'Re-run failed jobs' after a failed release does not recover.

## Findings
- [medium] .github/workflows/release.yml:164-168 — after the tag is created and gh release create fails, GitHub's 'Re-run failed jobs' reruns only publish with plan's old tag_exists=false, so POST git/refs returns 422 and the release is never created (PRD Failure Behavior). Only 'Re-run all jobs' or a new dispatch recovers. Fix: make tag creation idempotent (on failure, read the ref and continue if it equals GITHUB_SHA), or say 'Re-run all jobs' in docs/cli.md Releasing.
- [low] .github/workflows/release.yml:15-17 — the group 'release' is shared with workflow_dispatch runs from other branches. Such a run (whose plan is skipped) can supersede and cancel a pending main run, and any third queued run replaces a pending one. So 'never cancel each other' holds only for running runs. Fix: group release-${{ github.ref }}, and note pending-run replacement in the docs.
- [low] .github/workflows/release.yml:43-48,118-123,150-155 — the checkout steps interpolate ${{ github.repository/sha/ref }} straight into run:. This is not injectable here (ref is gated to refs/heads/main, sha is hex), but use the GITHUB_REPOSITORY/GITHUB_SHA/GITHUB_REF env vars as the Decide step does.
- [low] .github/workflows/release.yml:140-143 — the write GH_TOKEN is job-level env, so the Release notes step (repo code) also sees it, and checkout stores the write token in .git/config. Scope GH_TOKEN to the two gh steps.
- [low] .github/workflows/release.yml:125 — actions/setup-python@v5 is pinned by tag, not by commit sha (as in test.yml). It runs only in the read-only test job.
- [low] .github/workflows/release.yml:83-84 — if dereferencing an annotated tag 404s, sha is empty and the error reads 'points at , not ...'. It fails safe, but the message is confusing.

## Review Guide

- .github/workflows/release.yml:88-102: R3 is read so that tag+release existing means a no-op wherever the tag points. This is needed so merges without a bump don't fail; confirm that's the intent.
- .github/workflows/release.yml:164-175: only the first real run can prove that POST git/refs accepts a 64-hex SHA-256 sha, that fetch-by-sha works, and that --verify-tag works. The read side is proven: the refs API returns 64-hex for main and v0.2.0. Watch the first run, then do a manual re-run, which should be a no-op.
- Repo Settings > Actions: I couldn't read the workflow token permission settings (the proxy returned 403). Confirm nothing caps GITHUB_TOKEN below contents:write. The rulesets have no tag target.
- Risk: medium fits the diff; no higher rating is justified.
