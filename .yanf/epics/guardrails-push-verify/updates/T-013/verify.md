---
task: T-013
result: PASS
created: 2026-12-03T06:04:40Z
reviewer: Claude
check_evidence: .yanf/epics/guardrails-push-verify/updates/T-013/check.json
checks_passed: true
unchecked: false
commit: 405d0ccafb35894011ba33ed028741138e1ea028bf0b92fb50350de9d8a4702a
---

# Verify T-013: PASS

## Summary
PASS: both round-2 findings are closed. watch plus commit -m and a message piped into python, perl or awk are now denied, and the real-run oracle leaves main unchanged. The lone-command -m exemption, the same-command word rule, the pipe-filter allowlist and the substitution-target rule hold under probes. 36 mutants were run against the new rules; the ones that survive are redundant or only gaps in the tests. Across 486 cases nothing is looser than the old hook. Ordinary git, yanf commit, yanf forge open and git config push.negotiate stay allowed. No skill or charter uses the newly denied idioms. Check evidence passes at 405d0cc, and the worktree is clean.

## Findings
- [low] I-016: two-step stored text. A lone commit whose message holds a main-branch update command, followed by 'git log -1 --format=%B > >(sh)', 'exec 3> >(sh); ... >&3', 'coproc sh; ... >&${COPROC[1]}' or 'script -qc "git log ... | sh"', moved main in the real run. Rules 2 and 3 also miss bash 5.3 ${ cmd; } and zsh =(cmd). The PRD puts this class out of scope (script files, the same as '> m; sh m'), but rules 2 and 3 don't close it.
- [low] I-016: false denies of common read-only idioms. These are denied: sha=$(git rev-parse HEAD), for f in $(git ls-files), rg x $(git diff --name-only), python3 x.py "$(git rev-parse --show-toplevel)", git ls-files | xargs wc, | awk, | while read, and commit -m with the word inside a heredoc substitution. No skill uses these, and the reasons give a route. Weigh the cost of rules 2 and 3 against the file route that bypasses them.
- [low] tests/test_hooks_push.py: these mutants survive: sed --expression=/-e<script> not collected, a non-literal sed script allowed, an unknown sed option allowed, and |& not marked as a pipe. Behavior is correct today, so add one case each. The lone-rule backtick and >( mutants are redundant with the one-command check.
- [low] hooks.py:_filter_violation matches filters by basename, so '| ./grep' (a script the agent wrote) is allowed. This is the script-file class; note it only.
- [low] carried residuals, unchanged and also allowed by the old hook: the ext:: transport via -c protocol.ext.allow (T-017), a variable-built subcommand inside sh -c, and unknown wrappers (eatmydata git send-pack).

## Review Guide

- hooks.py:_lone_message_command: the -m exemption now needs the whole command to be one git [-C p] commit|tag|merge; confirm this is the intended UX (commit -m with a heredoc and the word is denied, with a -F route)
- hooks.py:_filter_violation/_sed_violation: the pipe allowlist and the sed script grammar (no e command, no w/W)
- hooks.py:_substitutions/_substitution_violation: the target is the first word after the last separator; assignments, for and xargs-style consumers are denied
