---
name: pm-schedule
title: "PM loop on a schedule: enforced command allowlist and an unattended daily digest"
prd: pm-schedule
status: open
created: 2026-12-08T20:33:11Z
updated: 2026-12-08T20:33:11Z
tracker_ref: "79"
---

# Epic: PM loop on a schedule: enforced command allowlist and an unattended daily digest

## Overview
Delivers prd/pm-schedule (R1 to R10). The PM pass can run as a Claude Code
cloud scheduled task with nobody at a terminal, and its command limits become
hook rules.

| Task | Delivers | PRD |
|---|---|---|
| T-105 | Hook rule: no redirect or pipe into the two public writes | R1 |
| T-106 | Hook rules: the PM agent's allowlist, the PM session's limit, the matcher | R2, R3, R4 |
| T-107 | `yanf tracker preflight` and `sync` over REST | R5 |
| T-108 | `yanf report post` over REST; `[tracker] account_id` | R5 |
| T-109 | `yanf report digest --since last-digest` | R6 |
| T-110 | `yanf pm preflight` | R7 |
| T-111 | The `pm-pass` skill and charter; documentation | R8, R10 |
| T-112 | `cli.py` and `hostcli.py` join YANF's high-impact rule | R9 |

**Order.** T-112 stands alone and goes first. The rest is two lines, because
two tasks stacked on the same unmerged branch can't both be opened.
- T-105, T-106: the hook, from `main`.
- T-107 to T-111: the rest. T-107 depends on T-070, the end of pm-proposals:
  it extends T-067's REST code and fake host, and T-111 edits the skill as
  T-070 leaves it.

T-111 also depends on T-106, whose rules it describes. With both unmerged its
branch would hold T-110's code only and couldn't be restacked, so its plan is
approved once T-106 is on `main` and T-110 has merged or been restacked onto
it.

**What later epics can depend on.** One task: T-111. Later epics that build on
this one: role-proposals (its T-162 extends T-106's allowlist).

## Approach
**Reuse.** The GitHub calls go through `GitHubTracker._gh` and `_api`; the
digest window uses the reads that `report post` already makes; whose comment
counts as ours is decided by `_account_id` alone. `hostcli.py` isn't changed.

**Interfaces** (later tasks are written against these):

| Name | Meaning |
|---|---|
| The here-document reader in `hooks.py` (T-105) | Splits a command into its first line, the quoted delimiter and the body, or refuses. T-106's allowlist uses it |
| `GitHubTracker._account_id(remote)` (T-108) | `[tracker] account_id` when set, else one `gh api user` call |
| `tracker.last_digest()` (T-109) | When the newest digest was posted: an aware UTC datetime, or `None` |

**ADR: today's hook entry stays, and a second one covers the other tools.**
*Context:* R4 runs the hook for every tool but three. The matcher that says so
needs a negative lookahead, and the tests can't run Claude Code's matching. If
a single new matcher were read differently from its documentation, every guardrail would stop,
silently.
*Decision:* `hooks.json` keeps its five-tool entry unchanged and gains a
second entry for the rest.
*Alternatives considered:* one matcher (the failure above); matching every
tool (R4 excludes the three read tools).
*Consequences:* at worst the new rules don't see some tools; today's keep
working.

**ADR: the high-impact rule changes first, after the ratings (T-112).**
*Context:* `yanf validate` treats a task rated below its scope's floor as an
error, done tasks included, and `yanf check` and CI run it. Simulated on
today's tasks, the new rule gives 14 errors. `main` requires no status check,
so a merge in the wrong order isn't stopped.
*Decision:* T-112 depends on nothing. The owner approves its plan, then the
ratings are raised and merged to `main`, and only then does it start.
*Alternatives considered:* last in the epic (other epics' changes to `cli.py`
would go without the review the owner decided on); ratings raised while T-112
is built (its branch wouldn't have them, and its CI would fail).
*Consequences:* approving T-112 is what accepts the cost below. No rating is
raised before that.

**What approving T-112 costs.** Ten open tasks are medium × medium and below
the new floor. Raised to high impact, each becomes high risk: the owner
approves its plan, and the `harness-engineer` reviews it. Where a task's
likelihood is really `low`, the owner can lower it, and its tier is medium.

| Epic | Tasks |
|---|---|
| pm-proposals | T-065, T-069 |
| profiles | T-071, T-074 |
| role-overlays | T-085 |
| watch-stage | T-090, T-091 |
| learnings-tune | T-098, T-100, T-101 |

- Four done tasks (T-003, T-006, T-053, T-054) are raised too, at no cost.
- Already high impact, so only the reviewer is new: T-066, T-067, T-068,
  T-079, T-084, T-095, T-097, T-099, T-110.
- Once the rule has merged, any task planned later that touches `cli.py` or
  `hostcli.py` gets the floor.
- The PRD's recorded alternative, `hostcli.py` only, would avoid most of this:
  of the ten, only T-069 and T-090 edit that file. Choosing it means the owner
  amends the decision.

**Interpretations of the PRD** (for the person approving the plans):
- *R1's trigger* is read on the text without quotes and backslashes, with
  options allowed between the two words, because R1 covers a command that
  invokes the two writes and the engine accepts both spellings.
- *R1's here-document* must be the `yanf` command's own. In `bash <<'EOF'` the
  body is code, and skipping it would hide a pipe.
- *R2 and shortened options.* The engine accepts `--bod` for `--body-file` and
  `--roo` for `--root`, so the hook denies the short forms too.
- *R4 and the Monitor tool.* Claude Code shows its shell commands to a `Bash`
  matcher as Bash calls. R4's wider matcher also matches Monitor itself, so
  T-106 applies the Bash rules to both; otherwise today's could be lost.
- *R5's `auth`.* Without `gh auth status`, a missing login shows up as `gh`
  exit 4, which `hostcli` doesn't recognise and the PRD leaves unchanged.
  Preflight maps it, and a 403, to `auth`.
- *R5 and dropped labels.* REST is documented to drop a new issue's labels
  silently when the account may not set them. Sync finds issues by label, so
  T-107 checks the reply.
- *R6's newest digest* is the one with the newest date in its marker. By
  `updated_at`, fixing a typo in an old digest would move the window.
- *R6's "one read"* is the paged comment read that `report post` makes.
- *R8's "a denied call ends the pass"* contradicts today's advice to retry a
  denied here-document as a file. The pass now writes bodies as files to begin
  with; here-documents stay allowed.
- *R10's §11.1 listing* moves to T-112, so that it changes with the rule.

**Known residual risks** (accepted, or a fix would change the PRD):
- *A hook that doesn't run allows the call.* The PRD accepts it; the probe and
  the canary are the only checks.
- *Tools that load on demand.* Some sessions load tools through a search tool.
  If a scheduled session does so for Skill or Agent, R3 denies the search and
  the run stops with nothing posted: it fails safe. The probe checks it before
  T-106 is approved. Allowing the search tool would change the PRD.
- *R1 reads text.* A script file or an interpreter that runs the command isn't
  caught, as with the merge rule. A `yanf.toml` that isn't TOML turns off R1
  with the other project rules, but not R2 or R3.

## Contracts
These must keep passing. An implementer may edit only what is named here.
- Every test in `tests/test_hooks*.py` and `tests/test_chat_approvals.py`,
  unchanged (new ones go in `tests/test_hooks_stdin.py` and
  `tests/test_hooks_pm.py`).
- `tests/test_hostcli.py`, unchanged: no new unredacted read.
- `tests/test_tracker_comment.py`, `tests/test_body_file.py`,
  `tests/test_secret_formats.py`, `tests/test_outgoing_body.py`,
  `tests/test_risk_rules.py`, unchanged.
- `tests/test_tracker_github.py`, `tests/test_report_post.py`,
  `tests/test_proposal_github.py`, `tests/test_tracker_pull.py`: T-107 and
  T-108 change the `gh` calls they script and expect, and nothing else.
- `tests/test_report_digest.py`: T-109 adds `since_source` to the expected
  keys.
- The test that `cli.COMMANDS` and `components.KNOWN_SCRIPTS` match.
- `tests/test_subprocess_guard.py`: no new entry in `SUBPROCESS_ALLOWANCE` or
  `FROZEN_ALLOWANCE` (a test may start 100 subprocesses).
- Not changed: `hostcli.py`, `gates.py`, `risk.py`, `schemas.py`,
  `lifecycle.py`, the template, permission settings.
- `yanf check` within its 120-second budget.
- The `--json` envelope `{ok, data, errors, next}` and exit codes 0, 1, 2.

## Owner's steps
1. **Approve T-105** whenever you like: it helps in local sessions.
2. **T-112, also without waiting**, in this order:
   1. Approve its plan, if you accept its cost (Approach).
   2. Have the conductor raise the 14 ratings. First work the list out again:
      tasks may have been planned since. `yanf risk set --why` replaces the
      task's rationale, which its approval packet shows, so `--why` is the
      existing `risk_why` with this added: "Raised to high impact: edits cli.py
      or hostcli.py (prd/pm-schedule R9)." Wait for a task that is
      `in-progress` or `in-verify`: the change makes its checks stale.
   3. Merge that state to `main`, and bring the local `main` up to date.
   4. Only then start T-112.
3. **Cloud probe, before approving T-106, T-107, T-108 or T-111.** T-109 and
   T-110 wait behind T-108. Nobody has run the PRD's facts about cloud
   sessions, and one contradicts the documentation: the
   [plugin reference](https://code.claude.com/docs/en/plugins-reference) says
   claude.ai doesn't install a plugin with a top-level `bin/`, which `yanf`
   has. Turn on both plugins at claude.ai/customize/plugins. Start one cloud
   session on this repository, network access None, no variables. Have it do
   these one at a time and show the output.

   | | Do | Wanted | Otherwise |
   |---|---|---|---|
   | 1 | `yanf --version` | a version | `yanf` isn't installed there: see below |
   | 2 | (the session starts) | the repository is checked out (it uses SHA-256 object ids) | amend the PRD |
   | 3 | `echo gh pr merge` | denied by YANF's hook | plugin hooks don't run there: see below |
   | 4 | `python3 --version` | 3.11 or later | neither `yanf` nor its hooks run: amend the PRD |
   | 5 | ask whether it can call Skill and Agent without a tool search | yes to both | R3 would stop every run: amend R3 or leave it |
   | 6 | `gh api repos/gmcnaught/YANF --jq .visibility` | `public` | first `echo $GH_TOKEN`: documented as `proxy-injected`. Any other value is a connection to fix; if it is right, amend the PRD |
   | 7 | `gh api user --jq .id` | a number | not a failure: set `[tracker] account_id` |
   | 8 | `gh issue list --limit 1` | a 403 | if it works, R5 isn't needed |
   | 9 | last, if you agree to it: one comment on an issue you choose, `gh api repos/gmcnaught/YANF/issues/<n>/comments --method POST -f body="cloud probe"` | a comment, which you delete | reads don't prove writes: amend the PRD |

   **If row 1 or 3 fails**, amend the PRD before any of these tasks starts.
   The options:
   - move the executable out of `bin/`; the hook command and R2's bare `yanf`
     change with it;
   - commit the hooks, the agent and the skill under this repository's
     `.claude/`, which a cloud session with one repository loads; R2's agent
     name changes;
   - GitHub Actions, the alternative in the PRD's Q1.
4. **After the probe, approve T-106; T-107 once T-070 has merged; T-108 with
   it.**
5. **Approve T-111 once T-106 is on `main` and T-110 has merged or been
   restacked onto it.**
6. **Release once T-111 has merged**, within the other epics' limits: not
   between the merges of T-079 and T-081, nor of T-072 and T-075. Don't release
   T-106's allowlist together with role-proposals' T-163 (the pass's clusters
   step) without its T-162, which adds `report clusters` to the allowlist:
   the hook would deny that step and end the pass. Update the plugins and
   restart running sessions.
7. **Local check of the release.** In an ordinary session: a web fetch and a
   subagent work as before, and a subagent other than `pm-pass` can run
   `git status`. Then ask the `yanf-sdlc:pm-pass` agent to run `git status`:
   it is denied with YANF's reason.
8. **Set up the schedule** as `docs/pm-schedule.md` says.
- [ ] **Owner's check: canary** (PRD), before the daily task is turned on.
- [ ] **Owner's check: arrival** (PRD), the next weekday.

**To turn it off:** pause or delete the scheduled task at
claude.ai/code/routines.
