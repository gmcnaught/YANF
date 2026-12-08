---
task: T-060
result: PASS
created: 2026-12-08T14:53:27Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/pm-hardening/updates/T-060/check.json
checks_passed: true
unchecked: false
commit: a3c8eae424e0a01ed4fd37a0a8ceae6df8af8bac56c9605013316c86d483d22b
---

# Verify T-060: PASS

## Summary
QA and review. Every acceptance criterion is met with evidence: check PASS at the reviewed head (102.27 s of 120, clean tree); test_body_file, test_tracker_comment and test_report_post pass under the default macOS TMPDIR, a /private/tmp TMPDIR and one ten levels deeper; the new tests fail on the base branch (64 failures, 10 errors outside the FIFO test, which hangs there). Probes refused /dev/fd/0, /dev/stdin, an upper-case project spelling, a project reached through a symlinked parent, the project at the temp directory itself, and a work directory of /tmp; nothing echoed a path. The code opens the resolved path once with O_RDONLY|O_NOFOLLOW|O_NONBLOCK, fstats that descriptor and closes it on every refusal. Harness-engineer fixes: the dot-dot depth fix and the docs list of limits are real; the 1 MiB bound is real and tested; the FIFO no-hang guard is only partly effective (finding 1). The 1 MiB bound is stricter than the approved text and is acceptable here: any body over 120,000 bytes already fails the body check. Risk stays high; the diff does not raise it.

## Findings
- [low] tests/test_body_file.py:174 — must_not_hang arms one 5 s alarm around the whole refused() loop. The AssertionError it raises is recorded by subTest, and the loop continues into the next command's FIFO open with no alarm set. On the base branch this test still hung past a 60 s timeout. Fix: arm the alarm for each open (inside raw() or for each subTest), or stop the loop at the first FIFO failure.
- [low] docs/cli.md:359 — 'standard input is read no further than one byte past it' is true in characters, not bytes. sys.stdin.read(BODY_READ_LIMIT + 1) at cli.py:716 counts characters, so multi-byte input can read about 4 MiB before it is refused. Fix: say characters, or read sys.stdin.buffer with a byte bound.
- [low] plugins/yanf/lib/yanf/cli.py:660 — the 1 MiB bound goes beyond the approved task text. A body over 1 MiB now exits 2 'usage' where it used to exit 1 'body-too-long', and the pm-pass Refusals rule only acts on 'body-too-long'. No legitimate post is lost, because the body limit is 120,000 bytes, but T-062 could name the 'usage' size message in the skill.

## Review Guide

- plugins/yanf/lib/yanf/cli.py _body_file_path: the allow list (temp directory, /tmp) is compared as strings after resolve(); the exclusion (project root, work_dir) is compared as strings and then with os.path.samefile on every parent. Different capitalisation of the temp directory is refused rather than accepted. Check that this one-way strictness, and samefile's OSError-means-not-the-same, are what you want on case-insensitive volumes.
- docs/cli.md, 'Limits of the path rule': PRD R4 accepts only the TMPDIR residual. The docs add two more: a hard link in the temp directory to a file elsewhere on the same volume is read (a probe confirmed this), and a parent directory swapped for a link between the check and the open is followed. Decide whether the owner accepts both as residuals or wants a follow-up (for example, refusing st_nlink > 1).
- plugins/yanf/lib/yanf/cli.py BODY_READ_LIMIT and _bounded: the size bound came from the harness review, not the approved plan. Confirm keeping it in this PR, and that exit 2 'usage' rather than 'body-too-long' is the right code for an oversized body.
- tests/test_body_file.py must_not_hang: with the current code nothing hangs. If the open ever loses O_NONBLOCK, plain unittest hangs and only the check's timeout stops it (finding 1).
