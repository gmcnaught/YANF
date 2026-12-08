# T-049 progress

## 2026-12-07
- Did: added nine deny rows to the table in
  `tests/test_hooks.py::HookTest.test_merge_through_the_host_api_is_denied`
  (`gh api -X PUT repos/o/r/pulls/<id>/merge` and `/merge-async`, and
  `glab api -X PUT projects/1/merge_requests/<id>/merge`, each for `<id>` of
  `$N`, `${N}`, `{n}`). No existing row touched.
- Did: in `hooks.BASH_RULES` the id in the two REST rules went from `\d+` to
  `[^/\s]+`; one comment line added. The GraphQL rule, the three
  merge-command rules and `MERGE_REASON` are unchanged.
- Commit: d238a84 on `yanf/m3-followups/T-049`.
- Decided: nothing beyond the task's technical notes. Docs left alone
  (PRD R5; docs/cli.md is T-050's).

### Each new row fails against the old pattern
Run with the rows added and `hooks.py` still at main (`\d+`):
`python3 -m unittest test_hooks.HookTest.test_merge_through_the_host_api_is_denied`
from `tests/`, with the I-028 `TMPDIR`.

```
FAILED (failures=9)
FAIL: ... (command='gh api -X PUT repos/o/r/pulls/$N/merge')
FAIL: ... (command='gh api -X PUT repos/o/r/pulls/${N}/merge')
FAIL: ... (command='gh api -X PUT repos/o/r/pulls/{n}/merge')
FAIL: ... (command='gh api -X PUT repos/o/r/pulls/$N/merge-async')
FAIL: ... (command='gh api -X PUT repos/o/r/pulls/${N}/merge-async')
FAIL: ... (command='gh api -X PUT repos/o/r/pulls/{n}/merge-async')
FAIL: ... (command='glab api -X PUT projects/1/merge_requests/$N/merge')
FAIL: ... (command='glab api -X PUT projects/1/merge_requests/${N}/merge')
FAIL: ... (command='glab api -X PUT projects/1/merge_requests/{n}/merge')
each: AssertionError: unexpectedly None   (the hook allowed the command)
```

Only those nine subtests failed; every existing row passed in that run.

### After the rule change
- `test_hooks`, `test_hooks_push`, `test_hooks_gitconfig`,
  `test_hooks_evidence`: 73 tests, OK.
- `yanf check --task T-049` (with the I-028 `TMPDIR`): PASS, validate,
  components and test all green. Two runs: 137.78s and 150.4s, both reported
  "over the 120s budget".

### Open
- The 120s budget was exceeded in both check runs. Observed: load average
  27.63 during the runs (other tasks of this wave building at the same
  time); the changed test alone runs in 0.9s and the nine rows are
  in-process `hooks.handle` calls with no subprocess. Inferred: the overage
  is machine load, not this change. Not verified: a run on a quiet machine.
  The verifier should rerun `yanf check --task T-049` when the wave's other
  builds are finished to confirm the budget criterion.
- No test id removed; `SUBPROCESS_ALLOWANCE` and `tests/helpers.py`
  untouched (diff is the two scoped files only).
