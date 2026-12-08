# T-062 progress

## 2026-12-08
- Did: `plugins/yanf-sdlc/skills/pm-pass/SKILL.md`: no `allowed-tools` line;
  the dispatch paragraph says the main conversation runs none of the five
  commands; MOVED from `data.moved_summary` (three line forms, plus the
  null-`from` case from `docs/cli.md`), then `unblocked`, then epics with
  `done_since`; verify reports named `updates/<ref>/verify.md` and
  `updates/<ref>/verify-<n>.md`; one comment and one AT RISK line for a task
  that is stale and failing verify; the body-file rule stated as enforced
  (exit 2 `usage`); never quote a credential format or placeholder; the
  1 MiB refusal (exit 2 `usage`) handled as `body-too-long`; the
  ignored-marker warning named as not a refusal. Commit 5a77b63.
- Did: `plugins/yanf-sdlc/agents/pm-pass.md`: the same body-file wording,
  credential-format rule and limits paragraph. `tools` line unchanged.
- Did: `docs/design.md` §9.1 "Built so far" (command limits still
  instructions; body-file limit enforced, prd/pm-hardening R4; markers match
  the posting account, pointing to §7). `docs/cli.md`: the refused formats in
  the Comments and Posting-the-digest sections, in words, against
  `hostcli._STRICT`. Commit 6d32d99.
- Checked: `hostcli.check_body` (worktree `plugins/yanf/lib`) on the full
  text of each file. `SKILL.md`: not refused, no warning lines, text
  unchanged. `agents/pm-pass.md`: not refused, no warning lines, text
  unchanged. `docs/cli.md` (not required by the criterion): not refused;
  warning lines 436 and 438, the page's existing examples of the two looser
  matches (an authorization header value, a bare `user:secret@host`).
- Checked: `claude plugin validate plugins/yanf-sdlc` passed; `yanf
  components` all ok; `yanf check --task T-062` PASS in 104.65s.
- Did (harness-engineer review, commit eb2a826): the enforcement claim is
  stated as partial in the skill, charter and design §9.1 (the engine checks
  the path's location only); both files forbid redirecting or piping into a
  `yanf` command; NEEDS YOU `why` is copied whole only for `approve-prd`,
  `approve-plan`, `review-pr`, `verify-failing` and `stale`, and reworded
  for `blocked`, `open-failed` and `restack-conflict` (kinds from
  `inbox.py`); the null-`from` MOVED form carries the move count; design §7
  names the key and private-key formats in words, and its three example
  query strings (illustrating `redact`'s limits) are in words too.
- Checked after the fixes, `hostcli.check_body` on the full text: `SKILL.md`
  and `agents/pm-pass.md` not refused, no warning lines; `docs/cli.md` not
  refused, warning lines 436 and 438; `docs/design.md` not refused (before:
  refused on line 465), warning line 465 (its examples of the looser header
  match). `claude plugin validate` passed; `yanf check --task T-062` PASS in
  102.04s.
- Open: the skill is now 208 lines (161 before; 194 after the first commit); the practice aims for under
  150. Nothing was moved to a reference file: the brief is passed to the
  agent word for word, so a second file would not reach it.
- Open, outside this task's items and left unchanged: the skill gives no
  rule for choosing `--since` on a second pass the same day; and it doesn't
  say whether a `needs_you` `why` that quotes chat text is kept whole or
  shortened.
