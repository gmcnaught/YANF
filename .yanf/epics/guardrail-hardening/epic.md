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
Delivers what is left of prd/guardrail-hardening in two releases. It is built before every
other planned epic and depends on none of them.

| Task | Delivers | PRD | Takes effect |
|---|---|---|---|
| T-165 | Values and option names; faster config loading (done) | R1 | at merge |
| T-166 | A `yanf.toml` isn't changed without a person; the version in each reason | R3 (E2, B11) | at install of A |
| T-167 | Hooks find the project; the length limit; Monitor | R5, the Monitor amendment | at install of A |
| T-170 | Documentation, version 0.5.0: **release A** | R8, R9 | at install of A |
| T-171 | Merges and base-branch pushes in other spellings | R6 (B4, B5, B8, B9) | at install of B |
| T-173 | Documentation, version 0.6.0: **release B** | R8, R9 | at install of B |

Discarded: T-168, T-169 and T-172.

**At merge** means once local `main` is brought up to date and merged into the
control checkout's branch, whose engine agents run. A task's own worktree runs its
own copy sooner. The installed 0.4.0 `yanf` has none of it until a release is
installed. **At install** means after the plugin update and a restarted session.

**Order.** One chain: T-165, T-166, T-167, T-170, T-171, T-173.

**What later epics refer to.** Release A: T-170. Release B, and the end of the
epic: **T-173**.

## Reduced by the owner on 2026-12-08
In chat: "Re: I-054 - this seems covered by the fact that a human reviewer validates PRs to
main." Then: "close T-168 T-169 T-172, shrink T-166 and T-171".

**The criterion.** Code reaches `main` only through a pull request the owner reviews, so a gap
that can't put code on `main` without that review is an accepted residual. GitHub's ruleset
requires a pull request and no approving review (read from GitHub that day), so the hook's
denial of merges is what enforces the review. Work that keeps that denial, the base-branch
rule and the hooks themselves working stays.

**Accepted, not fixed here:**
- R2: an approval field counts without its log event.
- R4 (I-046): `blocked` to `in-progress` skips the build hold.
- R10 (I-050, I-040): a partial or named-suite run counts as check evidence.
- R7 (I-049): `--root` searches upward.
- Most of R3: hand edits and shell writes of statuses, approvals, ratings, verdicts, evidence
  and the log are decided as today, path case included. E2 and B11 stay.
- Part of R6 (I-044): other spellings of the approval command, `--lower` and
  `--allow-unchecked`, and engine commands the hook can't read. Merges and pushes stay.

**What it means for planned tasks.** None is edited here; their architects re-read these:
- *The hold on the other epics still stands* until release B (Owner's steps).
- *T-152* can't pass as written: two of its first three criteria prove rules that are now
  dropped (the approval command's spellings, the log).
- *T-097 and T-114* wait for I-044's fix, for an approval command. Only the merge part ships.
- *T-122* and role-proposals' step 4 wait for I-046's fix: now only T-113's.
- *T-113, T-139, T-064 and T-118* keep their own code for what is dropped here. So T-113 would
  still fix I-046, and T-139 I-040 and I-050, unless the owner trims them too.

## Approach
**The time budget.** `yanf check` took 114 of its 120 seconds before T-165, and 85 on T-166's
branch on 2026-12-08. T-167 also skips git in `config.main_worktree` where no parent has a
`.git` file. Hook tables are run in one process. If a run still exceeds 120 s, rerun it once on
an idle machine; if it is over again, the task goes `blocked` with the timings. Changing
`budget_seconds` is the owner's decision and isn't planned.

**Overlap with planned tasks: noted here, not declared as conflicts.** Their builds
are held until this epic is released, so a conflict entry would hold nothing. T-113's value
tests need no code after T-165. Others editing `hooks.py`: T-072, T-080, T-086, T-089, T-105,
T-106, T-121, T-141, T-146, T-162.

**Interpretations of the PRD**
- *The version in deny reasons* is R6's text, but T-167 and release A's owner's check read it:
  it is in T-166.
- *Moving or removing a `yanf.toml`* (T-166) isn't in R3 or in the plan the owner approved. It
  turns every hook off, the merge rule included, so it fails the criterion above. The owner
  confirms it, or it is left out.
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
- *Existing test rows that change:* the nested `yanf.toml` that now asks (Q5), and the text of
  the merge reason (the version).
- *R6 for `gh` and `glab`:* R6 wants B4 and B5 denied in every form, while Q2 names engine
  commands only. T-171 covers built words there too, narrowly, and aliases. Turning on
  auto-merge through the API counts as B5.
- *T-170 and T-173* are high impact as the PRD says, at low likelihood, so medium
  risk: no plan approval. The owner merges them.

**Residual risks**

*These can put code on `main` without the owner's review*, so the criterion doesn't cover them.
Nothing here closes them:
- A merge the hook can't read: from a script file, an interpreter, an MCP tool, or a web
  request that carries the owner's token. The ruleset doesn't stop it.
- With that token, a change to the ruleset itself.
- Hooks switched off in a way T-166 doesn't read, such as a script that removes `yanf.toml`.
- Until release B is installed, other spellings of a merge; until release A, T-166 and T-167
  guard nothing.

Only GitHub can close the first two: an approving review that the agents' token can't give.

*These can't*, and are accepted, with the list under "Reduced by the owner":
- Chat approvals: the main conversation can record one with an invented quote; and a nested
  session with nobody present probably counts as a main conversation (inferred).
- Git bringing in prepared content: a patch, a stash, or a merge of a prepared commit.
- What `yanf check` runs against: programs found first on `PATH`, and ignored files.
- An approval binds the ref, not the text; a task file deleted and written again can carry a
  lower rating (floors still apply at `in-pr`).
- Malformed hook input that agents can't produce.

## Raised by T-112
None: T-165 is done, and no other task here touches `cli.py`.

## Contracts
- Every test in `tests/test_hooks*.py`, `tests/test_chat_approvals.py` and
  `tests/test_lifecycle.py` passes, except rows the PRD or an interpretation above
  names; each changed row is listed in the review guide.
- `tests/test_verify_binding.py`, `tests/test_inpr_binding.py`,
  `tests/test_forge_open*.py`, `tests/test_forge_restack.py` and
  `tests/test_e2e_fixture.py` keep passing.
- No id in `tests/baseline/test_ids.txt` is removed; no new or higher entry in
  `SUBPROCESS_ALLOWANCE`.
- Not changed: `schemas.py`, `risk.py`, `gates.py`, `lifecycle.py`, `yanf.toml`, the template,
  any agent file, `CLAUDE.md`; and today's entries in `hooks/hooks.json`, to which T-167 adds
  one.
- `yanf hook` exits 0, fails open on internal errors, and its push check fails closed.
- `yanf check` within 120 seconds. Tests and experiments use temporary projects only.

## Owner's steps
1. **T-166 and T-167 are approved.** T-166 is narrower than the plan approved, except that it
   also covers moving and removing `yanf.toml`: say yes or no to that. `harness-engineer`
   reviews each in verify.
2. **Before release A, the owner's check of the way back:** find and confirm the command
   that reinstalls an earlier plugin tag (`v0.4.0`). It is unknown today; the commands in
   step 3 only update to the latest. T-170 documents it and waits for it: without it,
   release A has no tested rollback.
3. **Release A:** merge T-170; CI tags it. Run `claude plugin marketplace update yanf`,
   `claude plugin update yanf@yanf`, `claude plugin update yanf-sdlc@yanf`; restart
   sessions. **Check**, in a session in a scratch temporary project with no remote (this
   replaces the PRD's check for release A). Each refusal shows release A's version:
   - a shell write to `yanf.toml` is denied, and an Edit of one asks;
   - a merge command run with the Monitor tool is denied, and an ordinary one runs;
   - after the session's directory has been removed, an Edit adding an approval field to a PRD
     is denied.

   **T-171 and T-173 may not start before this:** withhold T-171's approval until then.
4. **Release B:** the same with T-173. **Check**, same setup: a merge command with an option
   between its words, and one with its name in upper case, are denied, and the reason shows
   release B's version. **No task of the 13 other epics starts before this**, and T-097,
   T-114, T-122 and T-152 aren't approved before it, or before they are re-read (above).
5. **Lifting the hold.** T-071, T-076, T-135 and T-164 are `blocked` ("Held until
   guardrail-hardening release B is installed"), so `yanf next` doesn't offer them. After
   the check for release B, the owner says to go ahead, and the conductor returns each with
   `yanf advance T-NNN open`. T-173 closing this epic doesn't lift the hold. Nothing in the
   engine enforces it: until then the conductor leaves them, and any other task of those
   epics that `yanf next` offers, alone.

**One release instead of two is now enough** (recommended; the owner decides). The PRD split
them so that R6, the part likeliest to need rolling back, could go back alone. What is left of
it is a narrow rule on `gh` and `glab`. With one, T-171 follows T-167, T-170 documents
everything, T-173 is discarded, and the other epics' hold ends at that release.

**Rollback**, in two parts:
- *Hooks and the installed engine:* reinstall the previous release and restart sessions.
  Never disable the plugin: that removes every guardrail.
- *Engine changes that took effect at merge* (T-165, and T-167's change to `config.py`): a
  reinstall doesn't undo them in the control checkout. Revert the pull request on `main`, then
  bring local `main` up to date and merge it into the control checkout's branch.
