# T-035 progress

- Added `YANF_VERSION` / `normalise_version` in tests/suite_ledger.py: `yanf X.Y.Z` -> `yanf <version>`,
  only when `yanf` is its own word and the version is exactly three numbers ending there.
- Applied on both sides: as the last Normaliser rule (capture), and in `Ledger.loads` on each
  stored entry's argument text (`_read_entry`), so the existing baseline isn't recaptured.
- Tests (tests/test_suite_ledger.py `VersionTest`): 0.2.0 and 9.9.9 normalise alike; Python
  versions, shas, `yanf 3.11`, `yanf 0.2.0rc1`, `plugins/yanf 0.2.0` stay literal; a 0.2.0
  baseline against 0.3.0 is clean; dropping or changing the version assertIn is a rule 2 finding.
- `python3 tests/suite_ledger.py check`: 0 findings (647 tests now, 576 in baseline), ~104s.
- `yanf check --task T-035`: PASS. Commit cc70034.
- Left open: an argument text over LONG (2000 chars) is stored as a sha256, so a version inside
  one would still differ; none does today.
