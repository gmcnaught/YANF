---
name: release-ci
title: Release from CI
prd: release-ci
status: in-progress
created: 2026-12-04T03:03:05Z
updated: 2026-12-04T03:03:29Z
tracker_ref:
---

# Epic: Release from CI

## Overview
A `release.yml` workflow that, on push to `main` or by hand, publishes tag
`v<version>` and a GitHub Release with that version's CHANGELOG section,
once the versions agree and the checks pass (prd/release-ci R1–R8).

## Approach
- The judgement-free parts live in a stdlib script,
  `.github/scripts/release_info.py`: read `__version__`, check both
  `plugin.json` versions agree, and extract the `## <version>` section of
  `CHANGELOG.md`. It prints the version and writes the notes to a file; it
  exits 1 with one line on a mismatch or a missing or empty section. Unit
  tests in `tests/test_release_info.py` run in the normal suite.
- The workflow has three jobs:
  1. `plan`: read-only. Runs the script and decides whether to publish by
     looking up the tag and release with `gh api`. A tag on another commit
     fails the run.
  2. `test`: reuses `test.yml` through `workflow_call`, or repeats its
     matrix. Runs only when `plan` says publish.
  3. `publish`: the only job with `contents: write`. Creates the tag on
     `github.sha` and the release with `gh release create --notes-file`
     (`--verify-tag` when the tag already exists).
- The checkout repeats `test.yml`'s plain-git SHA-256 steps; there are no
  third-party actions beyond `actions/setup-python`.
- `concurrency: release` with `cancel-in-progress: false`.
- Docs: a "Releasing" section in `docs/cli.md` or the README.

## Contracts
- `test.yml` keeps running on every push and pull request, unchanged in
  behaviour (adding `workflow_call` is the only allowed change).
- The whole unit suite, including the subprocess guard and the
  helpers-import check, passes with the new test file.
