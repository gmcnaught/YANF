---
task: T-100
result: PASS
created: 2026-12-09T13:15:17Z
reviewer: Grant McNaught
check_evidence: .yanf/epics/learnings-tune/updates/T-100/check.json
checks_passed: true
unchecked: false
commit: c1d639b92be4960012412d88d6993dcaabd22191f5ba027ef3d6e6e10cd5e5be
---

# Verify T-100: PASS

## Summary
All six acceptance criteria met. I re-read the raw hook logs (/private/tmp/yanf-t100-probe/logs/case-1..9.jsonl) and they match every row of the doc's tables. Case 6: the subagent's Bash call (git diff, git show) succeeded and printed the diff, no rule event was logged, and no marker word was in the reply. That supports 'T-098 for verify only'. src/** at any depth is observed (case 8: probe.md globs [src], trigger pkg/src/b.py), and the gitignore-style explanation is labelled Inferred. git ls-files ':(glob)src/**' re-run: lists only src/a.py. The doc labels its inferences. One gap: it does not disclose that a user-scope hook added earlier results to later runs. Diff touches only docs/rules-loading.md; yanf check passes at c1d639b.

## Findings
- [medium] docs/rules-loading.md:224,109-111 — the doc calls the throwaway settings file 'the only hook'. That is wrong: --settings adds to user settings, so user-scope hooks ran too. A SessionStart memory hook (hook_response in out/case-5..9.jsonl) added summaries of earlier cases, including all four marker words, to the context of cases 5-9. So in case 5 the marker words are not an independent second signal. The hook-log results are unaffected. Fix: say the InstructionsLoaded log is the primary evidence, disclose the injection, and tell anyone repeating the probe to disable user hooks and plugins.
- [low] docs/rules-loading.md:18-20 — the conclusion says rules load when a subagent 'reads or edits'. The case 3 note says Edit without a prior Read is unknown. The conclusion should say 'reads (or reads then edits)'.
- [low] docs/rules-loading.md:23-28 — the T-098 decision rests on one run of case 6 (haiku, claude -p). Hook firing depends on which tool runs, not on the model's wording, so the risk is low. The 'Unknown' list already covers interactive sessions and other models.

## Review Guide

- docs/rules-loading.md Conclusion (lines 16-28): this decides T-098's scope (verify side only). Check that you accept one case-6 run as enough evidence.
- docs/rules-loading.md 'Two extra cases' (67-94): src/** matched at any depth. T-101's rules.pathspecs anchors patterns that contain '/', so it will list fewer files than Claude Code loads rules for. Decide this in T-101, not here.
- docs/rules-loading.md 'What this does and doesn't show' (96-111): Inferred: the build agent gets both the base-branch and task-branch copies of a rule, and a rule deleted on the branch still loads. This affects how learnings are edited on task branches.
