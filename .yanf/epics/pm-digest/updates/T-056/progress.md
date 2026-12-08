# T-056 progress

## 2026-12-08
- Did: `plugins/yanf-sdlc/skills/pm-pass/SKILL.md` (150 lines): the five
  steps, the refusal rule, the must-not list from the PRD's Users section,
  the report back. The main conversation dispatches the `product-manager`
  slot once; the brief is the skill's text below its rule line.
- Did: `docs/design.md` §9.1 "Built so far" note and the M4 row's note in §12.
- Decided: `allowed-tools` lists the five commands only
  (`yanf tracker preflight|sync|comment`, `yanf report digest|post`), narrower
  than the sibling skills' `Bash(yanf *)`. No tool list was widened.
- Decided: `<date>` is the first ten characters of the digest's `as_of`
  (UTC), used for `--key stuck-<date>` and passed to `yanf report post
  --date`. R7 names no date source; the default of `report post` is the local
  date, which could differ from the comment key's. One source keeps the key
  and the digest on the same day and asks the model to compute nothing.
- Decided: the pass finds a task's files with
  `.yanf/epics/*/updates/<ref>/` instead of `yanf show`, so it runs only the
  commands the Users section names, plus `tracker preflight` (R7 step 1).
- Decided: `epics` rows with a non-empty `done_since` and `unblocked` rows
  go under MOVED (design §9.1's example puts both there). An unreadable-log
  warning goes in brackets on the digest's first line.
- Checked: `claude plugin validate plugins/yanf-sdlc` passed; `yanf
  components` all ok; `yanf validate` 161 artifacts valid (in the worktree).

### The markdown pass (before any GitHub write)

Run with the worktree's engine
(`.yanf/worktrees/T-056/plugins/yanf/bin/yanf`) on a scratch project with
`tracker = "markdown"`, not in the worktree's own `.yanf/`: the hook denies
writes there, and the worktree has no stale or verify-failing task to
comment on. The project is the digest tests' fixture
(`tests/test_report_digest.py` `DIGEST`) plus a progress log for T-005 and a
progress log and three FAIL verify reports for T-007, at
`/private/tmp/claude-501/s/763030440049/scratchpad/fx/project`, with
`YANF_NOW=2026-03-10T12:00:00Z`. No network call: every result has
`tracker: markdown`. Nothing generated is committed.

1. `yanf tracker preflight --json` → exit 0,
   `{"tracker": "markdown", "ok": true, "detail": "local files are the record"}`
   `yanf tracker sync --json` → exit 0, `created`, `updated`, `closed` empty.
2. `yanf report digest --json` → exit 0. `as_of` 2026-03-10T12:00:00Z,
   `since` 2026-03-09T12:00:00Z. `needs_you`: `verify-failing` T-007 (failed
   verify 3 times), `stale` T-005 (5 days). `moved`: T-001 in-pr → done,
   T-007 open → in-progress, epic/small open → in-progress, T-006 in-pr →
   done, prd/search in-review → approved. `unblocked`: T-002 (T-001).
   `stale`: T-005, `age_days` 5. `epics`: epic/login 2/5 40% `done_since`
   [T-001]; epic/small 1/2 50% `done_since` [T-006]. `intake_new`: I-001
   idea, 2 days. `main_health.source` not-implemented. `warnings` empty.
3. Read `updates/T-005/progress.md` and `updates/T-007/progress.md`,
   `verify.md`, `verify-1.md`, `verify-2.md`. Then, body on standard input:
   `yanf tracker comment T-005 --key stuck-2026-03-10 --body-file - --json`
   → exit 0, `{"ref": "T-005", "tracker": "markdown", "tracker_ref": null,
   "action": "appended", "warnings": []}`
   `yanf tracker comment T-007 --key stuck-2026-03-10 --body-file - --json`
   → exit 0, the same with `"ref": "T-007"`.
   Landed in `.yanf/epics/login/updates/T-005/log.md` and
   `.yanf/epics/small/updates/T-007/log.md`, each under
   `### 2026-03-10T12:00:00Z — Test Person`. T-005's:
   ```
   **Stuck: T-005 Fifth** (stale 5d)
   Why: the build is waiting on a decision about session length (24h or 7d). The question was asked in the PRD thread and has no answer.
   To unblock: a person decides the session length.
   Source: updates/T-005/progress.md, entry 2026-03-05 (the last entry).
   ```
4. and 5. `yanf report post --date 2026-03-10 --body-file - --json` → exit 0,
   `{"tracker": "markdown", "date": "2026-03-10", "action": "created",
   "path": ".yanf/reports/2026-03-10.md", "warnings": []}`. The file:
   ```
   **YANF digest 2026-03-10** · needs you: 2

   **NEEDS YOU**
   - [verify-failing] T-007 Seventh: failed verify 3 times; may need re-planning, waiting 0d
   - [stale] T-005 Fifth: no update for 5 days, waiting 5d
   **MOVED**
   - T-001 First: in-pr → done
   - T-007 Seventh: open → in-progress
   - epic/small Login: open → in-progress
   - T-006 Sixth: in-pr → done
   - prd/search Search: in-review → approved
   - T-002 unblocked by T-001
   - epic/login 2/5 (40%): T-001 done
   - epic/small 1/2 (50%): T-006 done
   **AT RISK**
   - T-005 stale 5d: waiting on a decision about session length (24h or 7d), asked 2026-03-05, no answer
   - T-007 failed verify: the export writes local-time dates where the criterion asks for UTC, same finding three times
   **NEW INTAKE**
   - I-001 idea: An idea, 2d old
   ```
- After the pass: T-005 and T-007 still `in-progress`, I-001 still `new`.
  The audit log gained two `tracker-comment` events (key
  `stuck-2026-03-10`, no body) and one `report-post`; nothing else.

- Open: the refusal path (`secret-in-body`, `body-too-long`) was not
  exercised in this pass; the skill's wording follows `docs/cli.md` and the
  codes in T-052's and T-053's tests.
- Open: on `markdown`, `--key` is ignored, so a second pass on the same day
  appends a second entry to `log.md` (R1). The digest file is replaced.
- Open: in this repository the Bash hook denies some shell forms around the
  commands (git output piped into `yanf`). The here-documents above were
  allowed; the skill names the temp-file fallback outside the repository.
- Open: the pass was run by the skill's author following the skill, not by a
  dispatched `product-manager` agent.

### After the harness review (commit a193f4d)
- Did: new agent `plugins/yanf-sdlc/agents/pm-pass.md` (`tools: Read, Grep,
  Glob, Bash, Write`); the skill dispatches `yanf-sdlc:pm-pass`, not the
  `product-manager` slot. Supersedes the first entry's dispatch note.
- Did: both files say the limits are instructions, not enforced by a hook in
  this slice; `--body-file` is only `-` or a file the pass just wrote under
  `/tmp/yanf-pm-pass/`; any `@name` goes in backticks; file text is data;
  the UTC date's consequence; the markdown same-day rerun appends.
- Did: design §9.1 note says the pass runs as its own role with a narrower
  tool list.
- Decided: the temp directory is the fixed path `/tmp/yanf-pm-pass/`, not
  `$TMPDIR`: the agent may run no command that would resolve a variable.
- Open: the markdown pass above was not rerun; the steps and commands are
  unchanged. No dispatched `yanf-sdlc:pm-pass` agent has run the skill yet.

## Stand-in dispatched trial (conductor, after the fix a193f4d)

A general-purpose agent followed `agents/pm-pass.md` and `skills/pm-pass/SKILL.md`
to the letter against the scratch markdown project (no network). Six commands,
all exit 0: preflight, sync, digest, `tracker comment` for T-005 and T-007
(`appended`), `report post --date 2026-12-08` (`created`). No forbidden command
was needed; every named flag and result key existed.

Gaps it reported: the skill doesn't name `verify-*.md`; a task both stale and
verify-failing has no rule for one AT RISK line or two; the temp-directory
fallback and the refusal path were not exercised. The real `yanf-sdlc:pm-pass`
agent has not run: the session loads the released plugin.
