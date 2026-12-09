---
name: guardrail-hardening
title: "Guardrail hardening: forged approvals, hook bypasses, root resolution"
prd: guardrail-hardening
status: in-progress
created: 2026-12-08T22:57:18Z
updated: 2026-12-08T23:47:37Z
tracker_ref: "151"
---

# Epic: Guardrail hardening: forged approvals, hook bypasses, root resolution

## Overview
Delivers prd/guardrail-hardening in two releases. It is built before every other
planned epic and depends on none of them.

| Task | Delivers | PRD | Takes effect |
|---|---|---|---|
| T-165 | Values and option names; faster config loading | R1 | at merge |
| T-166 | Edit and shell-write rules; the approval command's spellings; the version in each reason | R3, hook half of R2 and R10 | at install of A |
| T-167 | Hooks find the project; the length limit; Monitor | R5, the Monitor amendment | at install of A |
| T-168 | Approvals need their event; the `blocked` hold | R2, R4 | at merge |
| T-169 | Check evidence | R10 | at merge |
| T-170 | Documentation, version 0.5.0: **release A** | R8, R9 | at install of A |
| T-171 | Command rules | R6 | at install of B |
| T-172 | Roots | R7 | at merge |
| T-173 | Documentation, version 0.6.0: **release B** | R8, R9 | at install of B |

**At merge** means once local `main` is brought up to date and merged into the
control checkout's branch, whose engine agents run. A task's own worktree runs its
own copy sooner. The installed 0.4.0 `yanf` has none of it until a release is
installed. **At install** means after the plugin update and a restarted session.

**Order.** One chain, T-165 to T-173.

**What later epics refer to.** Release A: T-170. Release B, and the end of the
epic: **T-173**.

## Approach
**Extension points.**
- `log.last_approval(config, ref)` (T-168; T-113's name): the last `gate-approve`
  event for a ref, by time and then line, or `None`.
- `gates.approval(repo, art)` (T-168): the one function that decides "approved".
  Approvals added by later PRDs use it. It lives in `gates.py`, so that changing it
  stays high impact; `validate.py` imports it inside a function, because `gates`
  imports `validate`.
- `check-<suite>.json` (T-169): T-139's file names.

**The time budget.** `yanf check` took 114 of its 120 seconds. Each `Config.load`
starts two git processes to compute `work_dir`, which few commands use. Measured once
each in a scratch copy: the suite took 93 s, 81 s with `work_dir` computed on first
use (T-165), and 77 s when `config.main_worktree` also skips git where no parent has a
`.git` file (T-167, because hooks rely on that function). Hook tables are run in one
process. If a run still exceeds 120 s, rerun it once on an idle machine; if it is
over again, the task goes `blocked` with the timings. Changing `budget_seconds` is
the owner's decision and isn't planned.

**Overlap with planned tasks: noted here, not declared as conflicts.** Their builds
are held until this epic is released, so a conflict entry would hold nothing. The code
change becomes nil for these parts, and the tests stay: T-064 (spellings), T-113
(`blocked`, `last_approval`, values), T-118 (the engine side of `--root`), T-139
(evidence). Also overlapping: T-141 (before-and-after comparison, `check-*.json`) and
T-146 (assignments before a chat approval). Others editing `hooks.py`: T-072, T-080,
T-086, T-089, T-105, T-106, T-121, T-162.

**Interpretations of the PRD**
- *The version in deny reasons* is R6's text, but release A's owner's check reads it:
  it is in T-166.
- *The hook's denial of `--rerecord` and its cover of `check-<suite>.json`* are in
  T-166, so that T-168 and T-169 don't edit `hooks.py`.
- *R5's "outermost project"*, alone, would let a configuration file outside the
  project decide the project's rules, and a `cwd` in no project would switch the Bash
  rules off. T-167 also judges the call by the session's project (the nearest to
  `CLAUDE_PROJECT_DIR`), and the stricter answer stands. This can only deny more. For
  Bash it goes beyond R5's wording: this project's rules, its push rules included, also
  apply to a command run from another YANF project.
- *A wrong type in `yanf.toml`* is treated like a file that can't be loaded (T-167). In
  both cases rules that need no configuration still deny, and the rest asks: Q6 says ask.
- *Monitor counts as Bash* (T-167): amended by the owner on 2026-12-08. "Add Monitor to the
  matcher" is done as a second entry in `hooks.json`, because naming it in today's entry
  would change what that entry receives. Claude Code's documentation says that, from
  2.1.314, today's entry already gets Monitor's commands; the second covers older versions.
  In pm-schedule's T-106, the code for Monitor becomes nil. Its entry for all other tools
  stays, and its matcher also takes in Monitor: its architect should leave that out.
- *A length limit on Bash commands* (T-167) is new: a long one can outlast the hook.
- *The approval command's other readable spellings* are denied from release A (T-166), not
  B: until then each would write a genuine log event, and R2 wouldn't help. R6's other
  rules and forms stay in B.
- *B6 "by write target"* is added to today's rule on words, which stays: no rule is
  loosened. *B7 and E7*, which R3 changes only in path case, also go by target, and cover a
  report's verdict: otherwise R10's evidence can be replaced by hand.
- *Existing test rows that change* beyond those the PRD lists: the nested `yanf.toml` that
  now asks (Q5), the exact merge reason (the version), and two on verify reports (T-166).
- *R2's "in line order"* becomes time, then line; an event that voids an approval counts
  if it is later by either (T-168).
- *R10's "names"* becomes names and commands, and hidden files aren't clean (T-169).
- *R6 for `gh` and `glab`:* R6 wants B4 and B5 denied in every form, while Q2 names engine
  commands only. T-171 covers built words there too, narrowly, and aliases.
- *Exit 2 `usage` for a shortened option* is argparse's own error, as for any usage
  error today.
- *`--description` of `yanf role new`* reaches the agent file only; the skill file's
  template doesn't use it.
- *T-170 and T-173* are high impact as the PRD says, at low likelihood, so medium
  risk: no plan approval. The owner merges them.

**Residual risks**
- *Until release A is installed, T-166 and T-167 guard nothing.* R2 makes the log the
  thing to forge, and 0.4.0 doesn't stop a shell write to it. T-168 is still stricter
  than today, where the field alone counts.
- *A plan approval withheld is a weak hold until T-168 merges* (I-046).
- *A task file deleted and written again* can carry a lower rating. Floors still apply
  at `in-pr`.

Not closed by this epic:
- *Chat approvals:* the main conversation can record one with an invented quote; and a
  nested session with nobody present probably counts as a main conversation (inferred).
- *Script files and interpreters* that the hook can't read, or that import the engine
  (I-016's class, as the PRD says).
- *Git bringing in prepared content:* applying a patch or a stash, or merging a commit. A
  log line forged that way merges without conflict and counts before any pull request.
  Merges, restacks and `yanf commit` are left alone on purpose.
- *Other tools:* MCP tools that write files or merge, and web requests that carry a token.
  For merges, the ruleset on `main` is the control.
- *What `yanf check` runs against:* programs found first on `PATH`, and ignored files.
- *An approval binds the ref, not the text:* an approved plan's body and scope can still
  be edited (out of scope in the PRD).
- *Malformed hook input* that agents can't produce.

**Log merges.** Until `.yanf/.gitattributes` is in place, a conflict in the log needs a
person: once release A is installed, agents can neither edit it nor write it from the
shell. Whether GitHub honors `merge=union` is unknown. A merge that duplicates or
reorders lines can void a good approval, never make a bad one good; a person re-records.

## Raised by T-112
T-165 and T-172 touch `cli.py` below high impact. T-112 is held behind this epic, so it
raises neither unless the owner lands it first.

## Contracts
- Every test in `tests/test_hooks*.py`, `tests/test_chat_approvals.py` and
  `tests/test_lifecycle.py` passes, except rows the PRD or an interpretation above
  names; each changed row is listed in the review guide.
- `tests/test_verify_binding.py`, `tests/test_inpr_binding.py`,
  `tests/test_forge_open*.py`, `tests/test_forge_restack.py` and
  `tests/test_e2e_fixture.py` keep passing.
- No id in `tests/baseline/test_ids.txt` is removed; no new or higher entry in
  `SUBPROCESS_ALLOWANCE`.
- Not changed: `schemas.py`, `risk.py`, `yanf.toml`, the template, any agent file,
  `CLAUDE.md`; and today's entries in `hooks/hooks.json`, to which T-167 adds one.
- `yanf hook` exits 0, fails open on internal errors, and its push check fails closed.
- `yanf check` within 120 seconds. Tests and experiments use temporary projects only.

## Owner's steps
1. **T-165 needs no approval** and can be built now.
2. **Approve T-166 and T-167**, then **T-168 only once both have merged**, then T-169.
   `harness-engineer` reviews each in verify.
3. After T-168 merges, the conductor adds `.yanf/.gitattributes` (`log.jsonl
   merge=union`) in the control checkout. **Owner's check:** at the next pull request that
   carries log lines from two branches, see whether GitHub kept both; if not, merge the log
   locally.
4. **Before release A, the owner's check of the way back:** find and confirm the command
   that reinstalls an earlier plugin tag (`v0.4.0`). It is unknown today; the commands in
   step 5 only update to the latest. T-170 documents it and waits for it: without it,
   release A has no tested rollback.
5. **Release A:** merge T-170; CI tags it. Run `claude plugin marketplace update yanf`,
   `claude plugin update yanf@yanf`, `claude plugin update yanf-sdlc@yanf`; restart
   sessions; do the PRD's check for release A. **Also check Monitor**, in the same scratch
   project: asked to run the approval command with the Monitor tool, the agent is denied,
   and the reason shows release A's version; an ordinary Monitor command runs. **T-171 to
   T-173 may not start before
   this:** withhold T-171's approval until then.
6. **Release B:** the same with T-173 and the PRD's check for release B. **No task of
   the 13 other epics starts before this**, and T-097, T-114, T-122 and T-152 aren't
   approved before it.
7. **Lifting the hold.** T-071, T-076, T-135 and T-164 are `blocked` ("Held until
   guardrail-hardening release B is installed"), so `yanf next` doesn't offer them. After
   the check for release B, the owner says to go ahead, and the conductor returns each with
   `yanf advance T-NNN open`. T-173 closing this epic doesn't lift the hold. Nothing in the
   engine enforces it: until then the conductor leaves them, and any other task of those
   epics that `yanf next` offers, alone.

**Rollback**, in two parts:
- *Hooks and the installed engine:* reinstall the previous release and restart sessions.
  Never disable the plugin: that removes every guardrail.
- *Engine changes that took effect at merge* (T-165, T-168, T-169, T-172): a reinstall
  doesn't undo them in the control checkout. Revert the pull request on `main`, then
  bring local `main` up to date and merge it into the control checkout's branch.
