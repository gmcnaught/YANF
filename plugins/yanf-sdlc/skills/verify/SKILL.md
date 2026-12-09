---
name: verify
description: Verify a built YANF task. Runs the checks, has the QA and review roles judge the change against its acceptance criteria, and records one PASS/FAIL verdict with a review guide. Use when `yanf next` offers a verify action, or as the brief for a reviewer or qa role step.
argument-hint: "T-NNN"
allowed-tools: Bash(yanf *), Bash(git -C *)
---

# Verify a task

Task: `$ARGUMENTS`. The verify stage's steps come from `yanf.toml` (default:
`yanf check`, then `qa`, then `reviewer`). The author never verifies its own
work, so never dispatch the implementer here.

## 1. Checks (script)

`yanf check --task T-NNN --json`. It runs in the task's worktree. If it fails,
the build wasn't done: `yanf advance T-NNN in-progress --why "checks fail: …"`
and stop. A slow suite runs only when a step names it (`--suite qa`).

## 2. Specialist reviewers

`yanf risk assess T-NNN --diff --json`. For each matched rule (in
`scope_rules` or `diff_rules`) with a `reviewer`, add that role slot as an
extra role step before the last one, e.g. a `harness-engineer` for changes to
guardrails. If `below_floor` is true, raise the rating now
(`yanf risk set T-NNN impact=<floor> --why "…"`); the task can't open its pull
request below the floor.

## 3. Role steps

Each role step dispatches the agent bound to its slot, with the task id, the
worktree path, the base branch and this brief:

> Verify T-NNN as the <slot> step. Read the task, the check evidence and the
> diff (`git -C <worktree> diff <base>...HEAD`). Judge it against every
> acceptance criterion; say which ones the evidence proves and which it
> doesn't. Return each finding as one line, most severe first:
> `[<severity>] [<category>] <path>[:<line>] — <text>`, or
> `[<severity>] [<category>] <text>` when it is about no one file. Severity is
> high, medium, low or info. Category is criteria, correctness, security,
> scope, contracts, risk, fit, tests, docs or other, or one the project adds
> in `[review] categories`. The path is relative to the repository root, not
> to the worktree. The dash is an em dash with a space on each side.

The severities and categories are defined in `yanf-sdlc:practice-review`.

Before the first dispatch, run `yanf tune --task T-NNN`. It lists the
project's rule files (`.claude/rules/`) that match the task's files. When it
prints rules, add its output to each role step's brief, followed by:

> Check the change against each of these rules; a finding that a rule was
> broken names the rule file.

Claude Code loads a rule only when an agent reads or edits a matching file, so
a reviewer that reads the change through `git diff` gets none without this.
If the command fails, dispatch without the list and report its error code in
the result.

- **Earlier steps** (e.g. `qa`, a specialist reviewer) return findings as
  text, in that format. They don't record.
- **The last step** (by default `reviewer`) gets the earlier findings in its
  brief and records the one verdict, with one `--finding` per finding and a
  review guide for the person who reviews the pull request:
  ```
  yanf review record T-NNN --verdict PASS|FAIL --summary "…" \
    --finding "[high] [correctness] src/x.py:42 — …" --guide "…"
  ```
  Never drop a finding to get the command through:
  - Exit 2 `usage` about a finding (once the engine checks the format):
    correct that line and record again. Change only the format; keep the
    severity and the meaning.
  - YANF's hook refuses the command because a finding's text matches one of
    its rules (e.g. it names a merge command): reword the finding, keeping
    the severity and the meaning, and record again.
- When two steps resolve to the same agent (the default `qa` and `reviewer`),
  dispatch it once with both briefs: QA first, then review.

## 4. After the verdict

- PASS: the conductor runs ship next.
- FAIL: `yanf review record` moved the task back to in-progress. The conductor
  sends the findings to the implementer (resume the build in the same worktree).
  After three failures the task shows in `yanf inbox`; stop on it.
