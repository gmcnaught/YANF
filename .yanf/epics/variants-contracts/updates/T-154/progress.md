# T-154 progress

## 2026-12-09
- Did: `gates.approve` now records what a task's plan approval covers. On the task:
  `plan_approved_tier` (`risk.task_tier` at that moment) and `plan_approved_contracts`
  (`as_list` of the task's `changes_contracts`, else `[]`). On its `gate-approve` log event:
  `tier` and `contracts`, the same values. Commit `ece4e25`; files: `plugins/yanf/lib/yanf/gates.py`,
  `tests/test_approval_record.py` (14 tests, in-process, no subprocess).
- Did: tests cover each acceptance criterion: terminal, chat and `in-verify` approvals;
  `changes_contracts: [a, b]` then `[a]`; one-string `changes_contracts`; replace-not-merge of
  values already in the two fields; the file validates and `frontmatter.dump(parse(text)) == text`;
  a PRD approval writes neither field and its event has only its earlier keys; `not-required`,
  `too-late` and `invalid` leave every file byte-identical; `gate check`, `next` and `inbox`
  answer the same with the two fields and with them removed.
- Decided: both fields are assigned, never merged, so a second approval replaces the first.
  The recorded list is a copy of `changes_contracts`, so the declaration itself isn't touched.
- Decided: a PRD approval's event gets no new key (`covers` stays empty for a PRD).
- Decided: the `invalid` refusal is tested by patching `gates.validate_artifact`, since the
  point under test is that nothing is saved or logged when it reports an error.
- Decided: the `in-verify` and `in-progress` cases set `status` in the task's file directly,
  as the fixture has no git repo to build in.
- Not changed: `check`, `risk.py`, `schemas.py`, hooks, `yanf.toml`, `tests/helpers.py`
  (no `SUBPROCESS_ALLOWANCE` entry), any existing test.
- Open: the first `yanf check --task T-154` passed all four checks but took 127.9s against the
  120s budget (test step 126s) with the machine's load average at about 30. Other sessions
  were running; not measured on an idle machine.
- Did: reran `yanf check --task T-154` on commit `ece4e25`: PASS in 119.18s (test step 115.85s),
  inside the budget. Advanced to `in-verify`.
