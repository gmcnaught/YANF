# T-063 progress

## 2026-12-09
- Did: added `SCHEMAS["proposal"]`, `GATED["proposal"] = {accepted, rejected}` and
  `TEMPLATES["proposal"]` (`schemas.py`); `Repo.scan` loads `.yanf/proposals/P-*.md` with
  the stem as ref, `path_for` handles the type, `next_id` needed no change (`artifacts.py`);
  `validate._proposal` plus `proposal` in the id-must-match-file rule (`validate.py`).
  Tests: `tests/test_proposal_schema.py` (27, written first and seen failing). Updated the
  one `GATED` assertion in `tests/test_task_contract_m3.py`; nothing else in that file.
  Commit `eae0a76`.
- Decided: issue codes. `bad-id` (file name not `P-` plus 3+ digits), `no-targets`
  (`targets: []`), `empty-section` (Rationale, any status), `bad-date` (`decided_at`),
  `undecided` (accepted/rejected with no `decided_by`), `dangling-ref` as a warning.
  A `targets` that isn't a list is the existing `bad-value` from the `lists` rule; a missing
  one is the existing `missing-field`. A missing `## Evidence` heading is `missing-section`
  (it is in the schema's sections); an empty one passes.
- Decided: the placeholder-word exemption needs no code. `_quality` applies that check only
  to `review_sections` of a PRD or task past draft; the proposal schema has
  `review_sections: []`. A test covers every marker in `open` and `accepted`.
- Decided: the template takes `{title}`, `{rationale}` and `{evidence}`, as the intake and
  verify templates take their text. Nothing uses it until T-065.
- Decided: the `undecided` message names no command, since `yanf proposal accept` doesn't
  exist until T-066.
- Observed: `lifecycle.py`, `gates.py`, `risk.py` untouched. `yanf gate approve P-001`
  already exits 1 `no-gate` and leaves the file unchanged (test added).
- Open: none in scope. As for every artifact type, a proposal file whose frontmatter can't
  be parsed stops every command (`Repo.scan`); the epic's ADR covers it for T-065.
- Check: first full `yanf check --task T-063` failed under load average ~74 (158 s against
  the 120 s budget): the wall-clock test `test_long_adversarial_text_is_redacted_quickly`
  (2.6 s vs 2 s) and one error in `test_worktree_remove`, which passes alone (29 tests).
  Rerunning when load drops.
- Check: rerun at load average 11, same commit `eae0a76`: PASS in 86.23 s (validate,
  components, test 84.44 s, hygiene). Both earlier failures were load-related.
