# T-044 progress

## 2026-12-07
- Did: `plugins/yanf/lib/yanf/forge/restack.py`: `run` records the remote-tracking sha of
  every dependent's branch right after `_check_worktrees` (`_remote_tracking`); `_Restack`
  carries the map; `_one` calls `_sync` after the fetch and the `onto_ref` check, before
  `_catch_up`. `_sync` is GitHub only (`driver.name == "github"`) and resets the worktree
  to origin's sha only when: local and origin diverged, local tip equals the recorded sha
  or `lifecycle.verified_commit`, and `worktree.is_clean_strict` is true. Afterwards HEAD
  must be origin's sha and the worktree clean (`_level`); otherwise it is reset back to the
  old tip, checked again, and `needs-person` names the worktree (and says so when it
  couldn't be put back). Synced rows gain `synced`, `synced_from`, `synced_to`; status
  `synced` when nothing was sent or retargeted; `log.record` gets `synced=True` for them.
  The diverged message in `_catch_up` names the local, recorded and origin shas (12
  characters). Module docstring step 5 updated. Commit e143e50.
- Did: tests in `tests/test_forge_restack.py`: helpers `host_rewrites` (rebase in a scratch
  clone, forced to the bare origin, fake reports the base), `only_b`, `verified_at`,
  `assert_synced`, `assert_not_moved`; `RestackNativeGitHubTest
  .test_rewritten_remote_branch_needs_a_person` replaced by
  `test_rewritten_and_retargeted_by_the_host_is_synced`; new class `RestackSyncTest` with
  one test per remaining criterion. All were seen failing before the change. The forge
  open criterion is `NativeGitHubTest.test_an_ancestor_synced_by_restack_is_accepted` in
  `tests/test_forge_open.py` (second commit).
- Decided: the pre-fetch shas are read with one `git for-each-ref refs/remotes/origin` in
  the control checkout instead of one `rev-parse` per dependent, and `_one` reads the local
  and remote tips once and passes them to `_sync` and `_catch_up` (`_catch_up` gained
  `local`, `remote`, `recorded` parameters). Reason: with per-dependent reads three existing
  tests went over the frozen per-test subprocess limit (105 to 108 against 100). A run with
  no sync now starts one more git process than before, in total.
- Decided: the cheap checks run first in `_sync` (driver, shas equal, sha match from
  files), then the two ancestor checks, then `is_clean_strict`. The conditions are the
  task's; only the order is mine.
- Decided: a worktree that is dirty when `_sync` looks (dirtied after `_check_worktrees`)
  is not synced and falls through to `_catch_up`'s `needs-person` (diverged). The task
  lists a clean worktree as a condition of the sync and names no other outcome.
- Decided: the reset is its own function, `_reset(path, sha)`, so the "doesn't land" test
  can patch the git call: the patched first call resets to origin/main, the second (the
  put-back) is the real one.
- Decided: the two-task criteria set C to `done` in the fixture (`only_b`) so C isn't a
  dependent; the three-task criteria rewrite both B and C.
- Decided: `test_local_tip_at_the_verified_commit_syncs_after_an_earlier_fetch` first runs
  restack with the ref already fetched and no verify report (`needs-person`, nothing
  moves), then writes the PASS report and reruns (synced). The first half is an extra
  refusal check of condition (b).
- Observed: `yanf check --task T-044` PASS, test 93.9s of the 120s budget, at affd26a, run
  with the symlink-free TMPDIR (I-028). The unmodified control checkout's
  `tests/parallel.py` took 92.6s in the same session, so the machine is slower than the
  47s recorded earlier; this task adds about 1s. No allowance entry was added or raised.
- Open: the path where the put-back itself fails has no test (Technical Notes: covered by
  review). Reviewer: `_sync` in restack.py is the only place a local branch moves; the
  harness-engineer review is requested by the task.

## 2026-12-07 (after verify FAIL)
- Did: `RestackSyncTest.test_a_worktree_dirtied_after_the_up_front_check_is_not_synced`: host-rewritten B, worktree dirtied with `_check_worktrees` patched out (uncommitted and untracked): `needs-person` (diverged), file kept, local sha unchanged, no reset, nothing sent, no retarget.
- Observed: with the `is_clean_strict` guard in `_sync` removed the test fails (B is synced, exit 0); guard restored, test passes. No production code changed.
