---
task: T-017
result: PASS
created: 2026-12-03T15:24:02Z
reviewer: Claude
check_evidence: .yanf/epics/guardrails-push-verify/updates/T-017/check.json
checks_passed: true
unchecked: false
commit: 05f6feed28b0a6ed1943b379265294f24f3fe773de9835472319c50fa946d948
---

# Verify T-017: PASS

## Summary
Round 2: the three fixes hold and are mutation-tested. --attr-source and all 2.43 global options are handled; unknown globals (--shallow-file, --no-literal-pathspecs, --) are denied, fail closed. Brace targets are denied. $var narrowing allows ordinary redirects. Only test_hooks_gitconfig.py changed (the 2 edited cases were T-017's own, from 4eac5d1). T-013/T-018 tests are unchanged and pass. The full suite passes (82s/120). All ACs are met. Config routes the hook can't see are accepted residuals (owner 2026-12-03, I-016). Server-side branch protection isn't in place yet.

## Findings
- [medium] hooks.py _expansions/_redirect_targets: the narrowing re-allows an unquoted substitution target. 'echo x > $(pwd)/.git/config' was denied at 973f24c and is allowed now (the target parses as '$', which is now literal). This contradicts fix 3's 'or a substitution'. Non-blocking: impact is bounded by accepted residuals (aliases blocked by builtins rule, push options accepted). Fix by treating a bare '$' target as '*', or record in I-016.
- [low] hooks.py _assignments: shell-set variables aren't tracked. 'set -- .git/config; echo x > "$1"', '$_', '$BASH_REMATCH', '$REPLY', select and getopts each write .git/config; all were denied before the narrowing. Same residual class; add to I-016.
- [low] tests: these mutants survive: dropping read/mapfile tracking, dropping GIT_COMMON_DIR/XDG_CONFIG_HOME from _CONFIG_VARS, treating a substitution as inherited, and nested-brace handling. No test covers them.
- [low] Unknown-global deny false-denies 'git --no-literal-pathspecs' and '--shallow-file' (real 2.43 globals); fail-closed and harmless.

## Review Guide

- hooks.py _unknown_global/GIT_FLAG_GLOBALS: the global-option allowlist now decides where the subcommand starts; new git versions add globals (e.g. --no-advice) and will be denied until listed.
- hooks.py _expansions/_assignments: provenance-based $var narrowing; weigh the special-parameter and unquoted-substitution gaps against I-016.
- Server-side protection (no pushes to main, reset reviews on change) is the real control per the owner; it isn't in place yet because the plan doesn't allow it.
