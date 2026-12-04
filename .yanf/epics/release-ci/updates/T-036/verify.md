---
task: T-036
result: PASS
created: 2026-12-04T03:20:15Z
reviewer: Claude
check_evidence: .yanf/epics/release-ci/updates/T-036/check.json
checks_passed: true
unchecked: false
commit: 6300b923202cf5b932779ac286aadfa0c7bc0ef32c9892c42a88e410c3cd6564
---

# Verify T-036: PASS

## Summary
Re-review at 6300b92: all three fixes hold. Publish checks out nothing, runs no repo code and only calls gh. It reads the live tag and release state, so 'Re-run failed jobs' after a failed release now finishes it (stub dry-run: the first attempt makes the tag and the release fails; the re-run skips the tag and creates the release; another re-run does nothing). Notes go plan → GITHUB_OUTPUT heredoc with a random delimiter → job output → env NOTES → printf to a file → --notes-file, with no ${{ }} in any publish or Decide run: block. Hostile notes (backticks, $(), ${HOME}, $GH_TOKEN, quotes, backslash, ::set-output) came through byte-identical, and nothing was executed. Off-main dispatches get a per-run_id concurrency group, so they can't cancel or block main runs, and plan's main-ref if: skips every job. yanf check passes.

## Findings
- [low] .github/workflows/release.yml (plan and test checkout steps) — ${{ github.repository/sha/ref }} is still interpolated into run:. It's not injectable (ref is gated to main, sha is hex), but prefer the GITHUB_* env vars.
- [low] .github/workflows/release.yml (test job) — actions/setup-python@v5 is pinned by tag, not sha (as in test.yml). It runs only in the read-only test job.

## Review Guide

- .github/workflows/release.yml publish: only the first real run can prove that POST git/refs accepts a 64-hex SHA-256 sha and that gh release create --verify-tag works. Watch it, then re-run by hand, which should be a no-op.
- Repo Settings > Actions: I couldn't read the workflow token permissions (the proxy returned 403). Confirm GITHUB_TOKEN can be granted contents:write. No ruleset targets tags.
- Risk: medium still fits; the diff reduces publish's attack surface.
