---
name: release-ci
title: Release from CI
status: approved
created: 2026-12-03T22:14:03Z
updated: 2026-12-04T03:03:05Z
approved_by: gmcnaught
approved_at: 2026-12-04T03:03:05Z
approved_via: chat
approved_quote: approve prd/release-ci
---

# PRD: Release from CI

## Summary
Publish YANF releases from GitHub Actions: when a commit that carries a new
version reaches `main`, CI creates the tag `v<version>` and a GitHub Release
whose notes are that version's section of `CHANGELOG.md`. Owner's decision in
chat, 2026-12-03: "Can we make release a ci action?" then "release on main".
From intake I-023.

## Problem
Agent sessions can push only their working branch: the git proxy refuses tag
pushes (HTTP 403) and creating a tag through the API is blocked. So 0.3.0 is
committed (8257ad4) but has no tag or release on GitHub, and every release
needs the owner to tag by hand. `main` is protected ("Protect Main": PR
required, no bypass), so a merge to `main` is already the owner's deliberate
act, which makes it the right trigger.

## Users
- **The owner** merges a PR into `main`; the release follows with no other
  step. They can also start the workflow by hand.
- **Agents** prepare a release on the working branch (version bump and
  changelog) but cannot tag or publish; only the workflow can.

## Requirements
R1. A workflow `.github/workflows/release.yml` runs on `push` to `main` and on
  `workflow_dispatch`. It never runs on other branches, tags or pull requests.
R2. It reads the version from `plugins/yanf/lib/yanf/__init__.py`
  (`__version__`) and checks that `plugins/yanf/.claude-plugin/plugin.json`
  and `plugins/yanf-sdlc/.claude-plugin/plugin.json` carry the same version.
  A mismatch fails the run and publishes nothing.
R3. If the tag `v<version>` and its release both already exist, the run exits
  successfully and does nothing else (idempotent; re-runs and ordinary merges
  without a bump are no-ops). A tag without a release gets its release; a tag
  on a different commit fails the run (see Failure Behavior).
R4. Otherwise it runs the same checks as `test.yml` (unit tests on Python 3.11
  and 3.13, `yanf validate`, `yanf components`) on the pushed commit; any
  failure publishes nothing.
R5. Then it creates the tag `v<version>` on exactly the pushed commit and a
  GitHub Release named `v<version>`, whose body is the `## <version>` section
  of `CHANGELOG.md` (up to the next `## ` heading). A missing or empty section
  fails the run before anything is created.
R6. Permissions: the workflow's default token is read-only; only the publishing
  job has `contents: write`. No other secrets, no third-party actions beyond
  `actions/setup-python` (already used), and the checkout is the plain-git
  SHA-256 checkout `test.yml` uses.
R7. Concurrency: one release run at a time (`concurrency` group, no cancel), so
  two quick merges cannot race to create the same tag.
R8. `docs/` says how to release: bump the three version strings, add the
  changelog section, merge to `main`.

## Acceptance Criteria
- [ ] The workflow triggers only on push to `main` and `workflow_dispatch` (read from the YAML)
- [ ] The version-reading, version-agreement and changelog-section steps are a stdlib script under `.github/scripts/` with unit tests: agreeing versions, a mismatch, a missing section, an empty section, and a section followed by another
- [ ] On a push to `main` with an existing tag, the run succeeds without creating anything
- [ ] With a new version, the tag points at the pushed commit and the release body equals the changelog section
- [ ] Only the publishing job has `contents: write`
- [ ] A test failure or a version mismatch publishes nothing
- [ ] docs describe the release steps

## Failure Behavior
- Version mismatch, missing changelog section or failing tests: the run fails
  with a one-line reason and creates no tag or release.
- The tag is created but the release creation fails: a re-run creates the
  missing release for the existing tag rather than skipping (R3 checks for the
  release too, not only the tag).
- A tag that exists but points at a different commit: the run fails and names
  both commits; a person decides.

## Verification Plan
- Unit tests for the script (stdlib, in the normal suite).
- The YAML reviewed for triggers, permissions and concurrency.
- The real proof is the first run: merging the working branch into `main`
  should publish `v0.3.0` at the merge commit's tree with the 0.3.0 notes;
  the owner confirms it on the Releases page. A manual re-run must be a no-op.

## Out of Scope
- Bumping versions or writing the changelog automatically.
- Publishing anywhere but GitHub Releases (no package registry).
- Signing tags.
- Releasing from branches other than `main`.

## Open Questions
None.
