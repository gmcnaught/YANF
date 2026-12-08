---
name: learnings-tune
title: "Learnings: review feedback that stays with the project, and yanf tune to prune stale rules"
prd: learnings-tune
status: open
created: 2026-12-08T20:22:49Z
updated: 2026-12-08T20:22:49Z
tracker_ref: "61"
---

# Epic: Learnings: review feedback that stays with the project, and yanf tune to prune stale rules

## Overview
Delivers prd/learnings-tune (R1 to R10). A person approves a short rule drawn
from review findings, and the build and verify stages of the tasks it applies
to receive it. `yanf tune` shows which rules are no longer used.

| Task | Delivers | PRD |
|---|---|---|
| T-096 | The `learning` artifact: schema, loading, `yanf validate` | R1 |
| T-097 | Approving and retiring a learning; which ones are deliverable | R2 |
| T-098 | `yanf new learning`; `yanf learn list` and `close`; fire counts | R1, R5, R7 |
| T-099 | `yanf learn for`; the approval packet; the inbox items | R2, R3 |
| T-100 | `yanf review record --learning` | R4 |
| T-101 | `yanf tune` | R6 |
| T-102 | The skills and the documentation | R7, R8, R9 |
| T-103 | The `learn` stage in `yanf next`, the template and YANF's `yanf.toml` | R7, R10 |

**Order.** One chain, T-096 to T-103, because two tasks stacked on the same
unmerged branch can't both be opened. T-096 depends on the last task of two
epics, and starts only once both have merged (two unmerged parents would break
restack; its plan approval is the hold):
- T-081 (extend-role-overlays): the changed-file helper, the refusal order of
  `yanf review record`, and the `verify` skill as T-081 leaves it.
- T-075 (profiles): the stage registry, and the selected profile that T-099 and
  T-103 read.

**What later epics can depend on.** One task: T-103, the end of the chain.
T-103 waits for a release, so once T-102 has merged, T-102 alone is enough for
everything except the `learn` action in `yanf next`.

## Approach
**Reuse.** Approval goes through `gates.approve` and the hook rule that already
guards it; status changes through `lifecycle.advance`; glob matching through
`risk.globs_overlap` and `util.glob_match`; changed files through
`worktree.branch_files` (T-076); the stage through `lifecycle.READINESS`
(T-073).

**Modules.** Two new ones:
- `learnings.py` (T-097, extended by T-098 and T-099): everything about
  learnings except the schema.
- `tune.py` (T-101): the report. Nothing imports it but `cli.py`.

`lifecycle.py` must not import `learnings.py`, which imports it from T-099 on.

**Interfaces** (later tasks are written against these):

| Name | Meaning |
|---|---|
| `Artifact.problem` (T-096) | `None`, or why the file couldn't be read. Only a learning or a verify report can have one; its `meta` and `body` are then empty |
| `learnings.digest(art)` (T-097) | R2's SHA-256 of a learning's text, as hex |
| `learnings.deliverable(repo)` (T-097) | `({slug: Artifact}, warnings)`: the deliverable learnings. Doesn't raise for a bad learning file or log line |
| `learnings.settings(config)` (T-098) | The `[tune]` values with defaults. Raises `YanfError` `bad-config` |
| `learnings.reports(repo)` (T-098) | `([report, …], skipped)`: every verify report, archived ones too, each with its `task`, `created` and `learnings`; and how many couldn't be read |
| `learnings.fires(reports, slug)` (T-098) | `(fire_count, last_fired)` from that list |

**ADR: one function decides what agents may be given.**
*Context:* a learning can quote a stranger's text, so handing over an
unapproved one is the failure that matters here.
*Decision:* `learnings.deliverable` is the only source. `yanf learn for` and
`--learning` start from its result and can only narrow it.
*Alternatives considered:* each command checking status and approval (one
missed check is a hole).
*Consequences:* the trust decision is in T-097 alone, which a person approves
and `harness-engineer` reviews.

**ADR: an unreadable learning or verify report doesn't stop the engine.**
*Context:* today one file with bad frontmatter makes `Repo.scan` raise, which
stops every command and some hook rules. The PRD wants a bad learning skipped,
and a bad report not to stop `yanf tune`.
*Decision:* the loader returns such a file as an artifact with a `problem` and
no fields, and `yanf validate` reports it as an error. A report without
`result: PASS` is never a pass, so each gate that reads one still refuses.
*Alternatives considered:* leaving reports strict (`yanf tune` would fail on a
bad `verify.md`, against the PRD).
*Consequences:* other artifact types stay strict.

**Interpretations of the PRD** (for the person approving the plans):
- *Order of log events* is the order of lines in the file. Two events can have
  the same second.
- *Retiring works on a learning that fails validation*, as long as its file
  can be read. Otherwise a broken one could never be retired.
- *A retirement given in chat:* R1 has no field for its channel and quote, so
  they are in the log event only.
- *`yanf new learning` is also `invalid`* when its text wouldn't read back as
  given, for example a rule with a `## ` line or a title with a line break.
- *Invisible characters are a validation error* in a learning's `Rule` and
  `applies_to` (T-096). **This goes beyond the PRD's wording:** R1 limits only
  the length. Without it, text the owner can't see but an agent reads could
  pass the approval, against "only text a person approved".
- *The `learning` proposal kind* is left out of pm-proposals' own tasks, and
  T-070 drops it from `docs/design.md` §5. So R9's removal of it, in code and
  in §5, has nothing to do here.
- *The packet's count of open tasks* uses scopes only, not branches' diffs. A
  learning that fails validation gets a packet with no approve command.
- *The run skill gets two additions, not one.* Within one run the conductor
  repeats what `yanf next` offers, so a `learn` action that ends without
  `yanf learn close` would repeat without end. It runs at most once per epic in
  a run, and `too-many-proposed` ends learning for that run.
- *Stage names* in `yanf learn for` may come from the base
  `[lifecycle] stages` or the selected profile's.
- *A profile's `epics`* limits `learn` actions too.
- *`yanf tune --candidates`* lists rows with any flag. `remove` is filled in
  for `stale` rows only.
- *`proposed` and `retired` rows* under `--all` never get a flag.
- *Hook tests* go in a new file: other epics hold `tests/test_hooks.py` and
  `tests/test_chat_approvals.py` unchanged.

**For the owner to decide:**
- *Tie the approval to the text that was shown.* A learning's text can change
  between the packet and the approval, which covers what the file says at that
  moment. The plan's reviewer recommends an optional `--digest`: the packet's
  approve command would carry it, a mismatch would be refused, and the command
  without it would work as before. It adds an option the PRD doesn't have, so it
  isn't planned; it would go in T-097 and T-099. As planned, the command only
  prints the rule it approved.

**Known residual risk**, accepted: an epic reopened after its learn stage isn't
offered again.

## Contracts
These must keep passing. An implementer may edit only what is named here.
- Every test in `tests/test_hooks*.py` and `tests/test_chat_approvals.py`,
  unchanged (new ones go in `tests/test_hooks_learnings.py`).
- `tests/test_task_contract_m3.py`: T-096 updates the expected `GATED`, for
  `learning` only.
- `tests/test_verify_binding.py`: T-100 adds `learning` to the option list in
  `ParserTest`.
- `tests/test_lifecycle.py`, `tests/test_inpr_binding.py`,
  `tests/test_check_evidence.py`, `tests/test_risk_rules.py`,
  `tests/test_check_inbox_readiness.py`, `tests/test_packet_role.py`,
  `tests/test_report_digest.py`, `tests/test_e2e_fixture.py`, unchanged.
- The test that `cli.COMMANDS` and `components.KNOWN_SCRIPTS` match.
- `tests/test_subprocess_guard.py`: no new entry in `SUBPROCESS_ALLOWANCE` or
  `FROZEN_ALLOWANCE` (a test may start 100 subprocesses).
- Not changed: `hooks.py`, `hooks/hooks.json`, `risk.py`, `config.py`, every
  agent file, `CLAUDE.md`, permission settings.
- In a project with no `.yanf/learnings/` and no `learn` stage, every existing
  command's output is as before.
- `yanf check` within its 120-second budget.
- The `--json` envelope `{ok, data, errors, next}` and exit codes 0, 1, 2.
  Warnings go in `data.warnings`.

## Owner's steps
1. **Approve T-096's plan only once T-075 and T-081 have both merged.** Other
   epics may also build on either, and two tasks on one unmerged parent can't
   both open a pull request.
2. **Approve T-097's plan only after I-044 is merged, released and installed,
   and T-096 has merged.** The learning gate rests on the hook rule that I-044
   says can be got round. T-097 tests that rule as it is on its own branch, so
   the branch has to start from a `main` with the fix. Approve T-099's plan any
   time.
3. **Release once T-102 has merged.** Update the plugins and restart running
   sessions.
4. **Only then approve T-103's plan.** It turns the stage on. The `learn` skill
   and the conductor's stop rule must be installed first.
5. **Release again after T-103 merges.** That release's `yanf next` offers the
   `learn` action for the epics already done. Expect up to 10 proposed
   learnings in the inbox before the stage pauses.
- [ ] **Owner's check (the PRD's last criterion), any time after step 3.** No
      agent runs this.
