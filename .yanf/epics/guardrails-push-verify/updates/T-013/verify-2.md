---
task: T-013
result: FAIL
created: 2026-12-03T05:30:15Z
reviewer: Claude
check_evidence: .yanf/epics/guardrails-push-verify/updates/T-013/check.json
checks_passed: true
unchecked: false
---

# Verify T-013: FAIL

## Summary
FAIL: round-1 fixes 1-6 hold (eval/sh/xargs/env -S/find -exec cases denied, defines and resolve mutants killed, grep with git as an argument allowed) and nothing is looser than the old hook over 266 cases. But the -m exemption still applies under watch, which hands its joined arguments to sh -c: a commit whose message holds a main-branch update command runs it, and the real-run oracle moved main. watch is already in _RUNNERS and was named in round-1's high finding. Ordinary git and yanf commands stay allowed; check evidence passes at 03488eb.

## Findings
- [high] plugins/yanf/lib/yanf/hooks.py:_reentry - watch is missing from the re-entry set. watch runs 'sh -c' on its joined arguments (unless -x/--exec), so 'watch -n 1 git commit --allow-empty -m "x; <update-to-main command>"' keeps the message exemption and is allowed; the real-run probe against a local bare remote moved main (also with -g and with a newline in place of ';'). Fix: treat watch without -x/--exec as re-entry, and add a test.
- [medium] hooks.py:_unaccounted_push/_shell_fed - a commit message piped into a non-shell interpreter in the same command keeps the exemption: commit -m with python os.system(...) or perl system(...) text, then 'git log -1 --format=%B | python3' (or perl, or awk system($0)) is allowed and moved main in the real-run probe. Same class as round-1's medium finding; only shells were covered. Fix: drop the message exemption whenever git output flows (pipe, $(), <(), backtick) into any non-git command, or add the common interpreters to the re-entry set.
- [low] intake: 'git -c protocol.ext.allow=always fetch ext::sh -c git% <verb>% origin% HEAD:main' moves main; the verb is written with '%' so it is not a whole word and R4 does not require catching it. Suggest T-017 deny -c/config of protocol.*.allow and core.sshCommand on any git invocation.
- [low] intake: a subcommand built from a variable inside an sh -c string (sh -c "git p${x}ush ...") moves main; this is the task's known residual, raise it as an intake item.
- [low] hooks.py:_position - wrappers not in _RUNNERS (eatmydata, fakeroot, xvfb-run, uv run) leave git in 'argument' position, so the substitution-built-subcommand and send-pack checks skip it (round 1 denied 'eatmydata git $(printf ...)h ...'). The literal-word fallback still holds and the old hook allowed these too, so not a loosening; note for intake.
- [low] tests/test_hooks_push.py - surviving mutants: removing the backtick from _DATA_FLOW, removing busybox from _SHELLS, and limiting _reentry's eval/source/exec to the lead word (missing 'command eval ...' / 'X=1 eval ...'). Behavior is correct today; add one case each. Removing '<<' also survives but looks redundant with $( .
- [low] false denies, acceptable under the PRD's failure behavior but worth a line in docs: 'git ls-files | xargs git add', 'find . -exec git add {} +', and the allowed form with a variable path ('git -C "$wt" <verb> origin a:a').

## Review Guide

- hooks.py:_reentry/_shell_fed: the list of commands that re-read text as code decides when the -m exemption is dropped; check it covers watch and interpreters
- hooks.py:_position: git after an unknown wrapper is treated as an argument; confirm the literal-word fallback is an acceptable backstop there
- hooks.py:_git_push_violation: feeders (xargs, parallel, find -exec) deny every git call behind them
