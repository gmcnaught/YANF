# T-100 progress

## 2026-12-09
- Did: ran the probe with Claude Code 2.1.340 (`claude -p`, `--model haiku`,
  `--max-turns 8`, a throwaway `--settings` file with one `InstructionsLoaded`
  hook). Cases 1 to 7 as specified, plus two extra cases (8, 9) on pattern
  anchoring. 11 runs in all (case 1 three times), each under 0.01 USD.
  Findings in `docs/rules-loading.md` on branch `yanf/learnings-tune/T-100`.
- Result: rules load (hook event and marker word) in cases 1, 2, 3, 4, 5, 7.
  None load in case 6 (subagent using only `git diff` / `git show`). In the
  worktree cases both the worktree's copy and the control checkout's copy
  load.
- Decided: the scratch repository is at `/private/tmp/yanf-t100-probe`, not
  in the session scratchpad. Claude Code refuses to load instruction files
  under a scratchpad path (debug log line quoted in the document), so the
  first two case 1 runs there showed no rule load. The scripts stayed in the
  scratchpad and are reproduced in full in the document.
- Decided: the worktree branch's rule copies use different marker words, so
  the reply shows which copy was read, as well as the hook's `file_path`.
- Decided: added cases 8 and 9 because case 4 showed the control checkout's
  `src/**` matching a file under `.yanf/worktrees/T-001/`. Observed:
  `src/**` matches `pkg/src/b.py`; `src/*.py` does not.
- Open, for the owner: T-098 is not needed for build agents; verify agents
  that read a change only through git get no rules. The document says T-098
  is needed for the verify side.
- Open, for T-101: `rules.pathspecs` as specified in the epic anchors a
  pattern containing `/`. Claude Code 2.1.340 matched `src/**` at any depth;
  `git ls-files -- ":(glob)src/**"` did not list `pkg/src/b.py`. Not changed
  here (outside scope).
- Open: Edit without a prior Read, interactive sessions, other models and a
  rule without `paths` inside a subagent were not observed; marked unknown in
  the document.
- Left behind: `/private/tmp/yanf-t100-probe` (scratch repository, logs and
  run output). Nothing was added to this repository's `.claude/`.
