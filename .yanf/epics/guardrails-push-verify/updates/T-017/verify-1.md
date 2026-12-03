---
task: T-017
result: FAIL
created: 2026-12-03T15:05:39Z
reviewer: Claude
check_evidence: .yanf/epics/guardrails-push-verify/updates/T-017/check.json
checks_passed: true
unchecked: false
commit: 973f24cc13f6bca62b6076a0f79cad8172677374968ae4a8b66e0f9c9bcabf74
---

# Verify T-017: FAIL

## Summary
Fixes 2-4 hold for the listed cases and the builtins list matches git 2.43 exactly (140, no yanf path uses others), but config the hook can't see still reaches pushes: --attr-source hides the subcommand and crafted-repo config isn't recognized (main moved on a local remote using only hook-allowed steps); push.pushOption still reaches the allowed push form via clone -c, crafted config, init --template, and shell-built GIT_CONFIG exports. The $var redirect deny is over-broad.

## Findings
- [high] plugins/yanf/lib/yanf/hooks.py:327 — GIT_VALUE_GLOBALS lacks --attr-source, so 'git -C /tmp/crafted --attr-source status p' reads as builtin 'status' and git runs alias p. With Write to /tmp/crafted/config (bare repo, allowed: _git_config_file only knows .git/, *.git/, git/), init --bare, fetch and 'branch status feat', all hook-allowed, I moved main on a local remote (git 2.43, scratchpad gitexp2.py). Fix: add --attr-source; deny global options outside a known set; recognize a bare repo's config (any 'config' outside the project root, or beside HEAD/objects).
- [high] hooks.py _override_violation/_sets_git_config_env — push.pushOption from config still reaches the allowed push form: 'git clone -c|--config push.pushOption=X' (only -c before the subcommand is checked; R5 says any git invocation's -c), crafted bare config + 'git -C /tmp/crafted push origin a:a', 'git init --template=<dir>' with a Write to <dir>/config, and 'n=GIT_CONFIG; export ${n}_COUNT=1 ${n}_KEY_0=push.pushOption …; git push origin a:a'. Verified the remote receives the option (gitexp.py). Fix: check clone/init -c/--config/--template; deny shell-built names in export/declare when git is present.
- [medium] hooks.py _shell_writes_git_config — shell-built targets still pass: brace expansion ('tee .git/{config,x}', 'sed -i s/a/b/ .git/{config,x}') and a quoted awk redirect ('awk ''BEGIN{print "[x]" >> ".git/config"}''), which matches SHELL_WRITE and names .git/config, so R7's Bash rule isn't met. Fix: treat { as shell-built (expand braces), and fall back to SHELL_WRITE + path mention as the PRD states.
- [medium] hooks.py:181 and _names_git_config — any $var or glob write target is denied for every command: '> "$out"', '2> "$err"', '>> "$GITHUB_OUTPUT"', 'cp a "$dest"', 'for f in *.md; do sed -i … "$f"; done', 'sed -i … *', and python -c with 'open(…,"w")' and '2 * 3'. This blocks ordinary agent work, with a reason about git config. Limiting it to commands that involve git config is unsafe (write now, push in the next call). Narrow by provenance: env doesn't persist between Bash calls, so deny a $var target only when the command sets, loops over or reads that var from $(…) or a value that could name a config path; keep denying globs that match.
- [low] Side effects: denying git submodule/lfs/mergetool/filter-branch is acceptable (no yanf skill, charter or engine path uses a non-builtin; git-lfs and submodule--helper stay allowed); the reason could name them. 'git config' with no key is harmless (prints usage). curl -o/wget -O to .git/config pass (outside SHELL_WRITE; note for I-016).

## Review Guide

- hooks.py _calls/GIT_VALUE_GLOBALS: the builtins rule depends on finding the real subcommand; any global option that takes a separate value and is missing from the set hides it.
- hooks.py _git_config_file: which files count as git config. Bare repos, templates and clone -c all create config the hook doesn't recognize; decide how far R7 should reach.
- hooks.py _bash elif and _names_git_config: the $var/glob rule runs on every command, git or not; weigh the false denials against the provenance-based narrowing.
- T-013 fail-closed scope and T-018 evidence rules still hold: existing hook tests are unchanged and pass (72 in test_hooks*); the new non-git branch is fail-open, as R9 allows.
