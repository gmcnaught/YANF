---
task: T-004
result: FAIL
created: 2026-12-02T23:19:10Z
reviewer: Claude
check_evidence: .yanf/epics/m3-trackers-forges/updates/T-004/check.json
checks_passed: true
unchecked: false
---

# Verify T-004: FAIL

## Summary
QA: every acceptance criterion is proven by a unit test against the gh doubles, and none is contradicted. No qa suite exists, so nothing runs end to end against real gh; that is a readiness finding. Review found no leaks: parse_remote strips credentials from https userinfo, user:pass with @, ssh://user@host:port, scp, token-only and GHE remotes, and a bad remote is never echoed. Bodies stay minimal unless sync_bodies is exactly true. The single read uses --state all and refuses when the count is at or above the limit. A rerun with no changes makes zero writes. Labels outside YANF's own (bug, risk:critical, Yanf:open) are never removed. FAIL on one medium: the task-list fallback is lost when a run stops after a failed sub-issue link. Process note: the adapter was written before its tests.

## Findings
- [medium] plugins/yanf/lib/yanf/trackers/github.py:214-235 — The task-list fallback lives only in memory (fallback, line 197). The epic body is written in the final loop, after every create. If a link fails and a later create or the network then fails, the epic body is never updated. The rerun doesn't recreate that task and links only new issues, so the task is never linked or listed, and nothing warns. Reproduced: with links failing and the 3rd create failing, the epic lists only #3 and #4, not #2. On GHE without sub-issues, every link fails, so any interrupted run hits this. Fix: write the epic's task list right after each failed link, or before raising; add a test.
- [low] plugins/yanf/lib/yanf/trackers/github.py:295-298 — The skip warning says to add back only yanf-ref:<ref>. The read filters on the plain yanf-ref label, so both labels are needed. Name both.
- [low] tests/test_tracker_github.py:107 — No real sleeps: hostcli.CLOCK is patched and records [2,4,8]. The module still takes about 39s, almost all of it 1,655 subprocess spawns of Python doubles (988 through the git wrapper). doubles.install(self, git=False) cuts this to about 23s, since no test asserts on git calls.
- [low] plugins/yanf/lib/yanf/trackers/github.py:52,380-395 — The https host keeps its port, so ghe:8443 is passed to --hostname, and github.com:443 isn't treated as github.com in _link. Label names aren't checked against GitHub's 50-character limit: a long epic name or status_map value fails the whole sync at label create.

## Review Guide

- github.py:199-205 + common.issue_body: the publication boundary. Titles (and epic task-list titles) always leave, even with sync_bodies off. Confirm that is acceptable for public repos.
- github.py:363-376 _diff: as a mirror, sync overwrites a person's edits to issue bodies and reopens issues closed by hand. Confirm this is the intended design.
- github.py:408-417 _link: the sub-issue REST calls and gh's flags have only been seen through doubles. Try one sync against a throwaway private repo, and against GHE if you support it.
- github.py:273-315 _resolve: an issue adopted with yanf tracker record but lacking the yanf-ref label is skipped forever. Check this fits the intended adopt flow.
