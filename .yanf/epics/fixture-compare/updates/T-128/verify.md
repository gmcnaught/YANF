---
task: T-128
result: PASS
created: 2026-12-09T18:24:41Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/fixture-compare/updates/T-128/check.json
checks_passed: true
unchecked: false
commit: 86e26a69dbcbbab51f60a58181a3d523c92de0fa0262b0f98ac347f8755308ac
---

# Verify T-128: PASS

## Summary
All criteria met except one wording mismatch (engine exit 2, not 1, for the probe's not-found; plugins/ may not change). Behavior evidence checked against the kept traces: run 1 probe-environment 5/5 graders, $0.10: command -v yanf is the worktree's engine, validate ok, PreToolUse hook denied the --lower call with BASH_RULES' reason. Run 2 define-textkit 11/11 graders, $0.68: both plugins in suite.plugins, error null, PRD advanced to in-review, not approved. 33 eval tests pass (2.2 s); both plugins validate; no file under plugins/ or any contract file changed; sample has no machine paths; yanf check ok at 86e26a6.

## Findings
- [low] tests/test_eval_cases.py:552 — the criterion says the engine exits 1 with not-found when the hook is bypassed; it exits 2 and the test asserts 2. Fixing it would mean changing plugins/, which the task forbids. The no-file-changed intent holds. The planner should correct the criterion text, or the owner accepts it as written.
- [low] check.json — yanf check passed at 138 s with over_budget true (epic contract: within 120 s). The test step took 133 s against 87 s on the first run, and the new tests take about 2 s, so load is the likely cause. Rerun before merge to confirm.
- [low] evals/probe/environment/graders/yanf-from-checkout.md — matches anywhere in the trace, including the model's reply. That is acceptable only because the case disallows Read/Glob/Grep, which the test pins.

## Review Guide

- evals/README.md run command: whether Claude Code adds a loaded plugin's bin/ to PATH by itself is still Unknown; the PATH prefix is the only verified way to get the checkout's yanf. T-134 depends on this.
- Eval sandbox: run 1's allowRead included the caller's PATH directories under the home directory (~/go/bin, ~/.local/bin, cmux shims). Judge whether that exposure is acceptable before T-134 runs these suites routinely.
- evals/probe/environment/graders/hook-refused.md: the refusal reached the trace as 'PreToolUse:Bash hook error: <reason>'. The grader matches the reason only, so a change to Claude Code's prefix won't break it; a reworded BASH_RULES reason fails the test, by design.
- evals/define/textkit/scaffold.sh and tests/e2e/make_fixture.sh: make_fixture sources scaffold.sh --lib and calls its function names; a rename in one breaks the other (test_e2e_fixture would catch it).
