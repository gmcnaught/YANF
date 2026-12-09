---
name: pm-schedule
title: "PM loop on a schedule: enforced command allowlist and an unattended daily digest"
status: approved
created: 2026-12-08T17:34:27Z
updated: 2026-12-08T19:40:53Z
approved_by: Grant McNaught
approved_at: 2026-12-08T19:40:53Z
approved_via: chat
approved_quote: approve all 13 PRDs
---

# PRD: PM loop on a schedule: enforced command allowlist and an unattended daily digest

## Summary

Third slice of M4 (design §9.1), for the owner of a YANF project. It makes
the PM pass run as a Claude Code cloud scheduled task with nobody at a
terminal, and turns the pass's command limits from instructions into hook
rules. It has three parts: (1) `PreToolUse` rules that hold the `pm-pass`
agent, and every tool call of a session marked as a PM session, to a fixed
list of `yanf` commands, and that deny a redirect or pipe into
`yanf tracker comment` and `yanf report post` for every agent (I-039);
(2) the GitHub tracker's calls moved to GitHub's REST API, because a cloud
session cannot use `gh issue` or any other GraphQL-backed call;
(3) `yanf pm preflight`, `yanf report digest --since last-digest` and the
owner's setup steps, documented. It also adds `hostcli.py` and `cli.py` to
YANF's high-impact rule (half of I-038). Why now: prd/pm-digest and
prd/pm-hardening made the pass safe to run by hand; M4's done-when "a
daily digest arrives without anyone at the terminal" is the part still
missing, and this slice supplies it for projects on the `github` tracker.

**Cut from this slice:** `yanf pm begin` / `yanf pm commit` and the rolling
`yanf/pm` pull request for markdown projects move to their own later PRD
(`pm-commit`); a markdown project keeps running the pass by hand (see Out
of Scope).

R2 also completes M4's "the loop raises a proposal and can't apply it" for
the pass: the PM agent is denied `yanf advance`, `yanf proposal accept`
and `yanf proposal reject`. That limit covers tool calls with `agent_type`
`yanf-sdlc:pm-pass` and PM sessions (`YANF_PM_SESSION=1`). It does not
cover a hand run of the same steps in an ordinary main conversation, where
the existing approval and proposal deny rules are what apply.

Depends on prd/pm-proposals only for two entries of the allowlist
(`yanf tracker pull`, `yanf proposal new`): R2 lists them now, so that
slice needs no hook change, and until it ships they are unknown commands
that exit 2. Planned size: 8 tasks (listed at the end of Requirements).

## Problem

- **Nothing runs the pass unless a person starts it.** The skill says "A
  person starts this; nothing schedules it"
  (`plugins/yanf-sdlc/skills/pm-pass/SKILL.md`). Design §9.1 lists the
  schedule, its allowlist and `yanf pm commit` under "Not built";
  `components.PLANNED_SCRIPTS` has `pm` as "arrives in M4".
- **The pass's command limits are instructions.** The charter
  (`plugins/yanf-sdlc/agents/pm-pass.md`) says "no hook enforces them, so
  keeping to them is the whole job". `hooks.pre_tool_use` has no rule keyed
  to the pass: `_bash` checks pushes, merges, approvals, risk lowering and
  verify evidence, and `hooks.json` matches only
  `Bash|Edit|Write|MultiEdit|NotebookEdit`. An unattended run would be
  bounded by its prompt alone.
- **Standard input can carry a project file to a public issue (I-039).**
  `cli._read_body` reads `sys.stdin` for `--body-file -` and cannot tell
  where it came from. `yanf report post --body-file - < notes.md` posts the
  file; `hostcli.check_body` refuses credential formats only. Evidence:
  harness-engineer review of T-062.
- **The design's allowlist is not a thing a scheduled task has.** §9.1
  writes it as permission patterns (`Bash(yanf tracker pull *)` …) on the
  session. Claude Code's documentation (read 2026-12-08, URLs under
  Verification Plan) says a cloud scheduled task is a saved prompt plus
  repositories, a cloud environment and connectors; what it can reach "is
  determined by" those three; "You don't choose a permission mode when you
  create the task"; a run "begins in auto mode", where a classifier model
  decides. There is no per-task tool allowlist. The repository's hooks and
  permission rules do apply (one-repository session, outside a project
  thread), and so do the hooks of plugins added to the owner's claude.ai
  account. The enforcement therefore has to be a hook.
- **The pass cannot reach GitHub from a cloud session as built.** In an
  Anthropic-hosted session all GitHub traffic goes through a proxy that
  "rejects requests to GitHub's GraphQL endpoint with a 403 … `gh`
  subcommands that use GraphQL, such as `gh pr` and `gh issue`, get the same
  403 … regardless of the credentials you supply". `GitHubTracker`
  (`plugins/yanf/lib/yanf/trackers/github.py`) uses `gh issue
  list/create/edit/close/reopen/pin`, `gh label list` and `gh repo view
  --json`. `yanf tracker sync`, the pass's second command, would fail.
- **A fresh clone loses what the pass writes on `markdown`.**
  `MarkdownTracker` writes `.yanf/reports/<date>.md` and
  `updates/<ref>/log.md` with "No git commit" (`trackers/markdown.py`); a
  cloud session's files are discarded when it ends. This slice does not
  fix that (it is the `pm-commit` PRD); it makes a scheduled run on
  `markdown` stop with a named error instead of losing its output (R7).
- **The one-day default window drops moves.** `yanf report digest` covers
  one day unless a person passes `--since`. A weekday schedule's Monday
  digest would omit Friday to Sunday, and a missed run would omit a day.
- **Redaction and the command contract are outside the high-impact rule
  (I-038).** `yanf.toml`'s first `[[risk.impact_rule]]` omits
  `plugins/yanf/lib/yanf/hostcli.py` (body check, redaction, the guarded
  push) and `plugins/yanf/lib/yanf/cli.py` (`_read_body`, the `Result`
  contract), so changes to them are not routed to the `harness-engineer`.
  Evidence: harness-engineer review of T-059.

## Users

- **The project owner.** Creates one cloud environment and one scheduled
  task on their own claude.ai account (steps in R10), then reads the digest
  on GitHub from any device. Can pause, edit or delete the task at
  claude.ai/code/routines. Everything the task does on GitHub appears as
  the owner's GitHub account.
- **The `yanf-sdlc:pm-pass` agent, in any session.** May run the commands
  in R2, read files, and write body files under `/tmp/yanf-pm-pass/`. The
  hook denies everything else it tries: other shell commands, `git`, `gh`,
  status changes, approvals, proposal accept or reject, edits to project
  files.
- **The main thread of a PM session** (a session whose environment sets
  `YANF_PM_SESSION=1`). May read files, invoke the `yanf-sdlc:pm-pass`
  skill and dispatch that agent. Nothing else.
- **Every other agent and the main conversation of an ordinary session.**
  Unchanged, except that they can no longer redirect or pipe into
  `yanf tracker comment` or `yanf report post` (R1).
- **A person in their own terminal.** Unaffected: hooks see only Claude's
  tool calls.
- **Anyone who can see the repository.** Reads the digest. Cannot start a
  run, change what it does, or have text they wrote treated as an
  instruction: the scheduled prompt is fixed, API and GitHub-event
  triggers are not used, and the pass treats what it reads as data
  (existing rule).

## Requirements

Product facts below are from Claude Code's documentation as read on
2026-12-08; where the documentation does not settle a point it is marked
**unverified** and an owner's check covers it.

**R1. No redirect or pipe into the two public-write commands (I-039).**
(dropped 2026-12-08)
For every agent and the main conversation, `PreToolUse` denies a Bash
command that invokes `yanf tracker comment` or `yanf report post` when the
command also contains any of: a pipe, an input redirect (`<`), a
here-string (`<<<`), a command or process substitution (`$(…)`, backticks,
`<(…)`), or a here-document whose delimiter is unquoted (its text would be
expanded). Allowed: the command with `--body-file <path>` and no standard
input feed; or with `--body-file -` and exactly one here-document with a
quoted delimiter (`<<'EOF'`, `<<"EOF"` or `<<\EOF`). The rule reads the
command text, like the merge rule (§8): a command that only mentions one of
the two commands next to a pipe is also denied, an accepted false denial.
The denial reason says to put the body in a quoted here-document or a file
under the temp directory.
- **Where it runs and how it fails.** The rule runs only in a YANF project
  and only when the command text contains `yanf` and one of
  `tracker comment`, `report post`. For such a command, a parse failure or
  an internal error denies it and is written to
  `.yanf/cache/hook-errors.log`. Every other Bash command is unaffected by
  an error in this rule.
- **`yanf proposal new` is not covered here.** prd/pm-proposals makes it
  refuse `--body-file -` in the engine, so there is no standard input to
  guard; the pass writes proposal bodies as files under
  `/tmp/yanf-pm-pass/` (R2).

**R2. The PM agent is held to an allowlist.** (dropped 2026-12-08 as a
hook rule; met by the scheduled workflow's `--allowedTools`, see Decisions)
When a tool call's
`agent_type` is `yanf-sdlc:pm-pass`, in any session, local or cloud:
- **Bash** is allowed only when the whole command is one invocation of
  `yanf` (the word `yanf`, or the absolute path of `bin/yanf` in the plugin
  the hook runs from) with one of these subcommands: `tracker preflight`,
  `tracker sync`, `tracker pull`, `tracker comment`, `report digest`,
  `report post`, `proposal new`, `pm preflight`. No variable assignment in
  front, no second command (`;`, `&&`, `||`, `&`, newline), no pipe, no
  redirect, no substitution, no `--root`. The one exception is R1's quoted
  here-document on `tracker comment` and `report post`. `--body-file`
  must be `-` (those two commands only) or a path that resolves inside
  `/tmp/yanf-pm-pass/`.
- **Write** is allowed only for a path that resolves (symlinks followed)
  inside `/tmp/yanf-pm-pass/`.
- **Read, Grep, Glob** are allowed.
- **Every other tool** is denied: Edit, MultiEdit, NotebookEdit, Agent,
  Skill, web tools, MCP tools, and any tool name the hook does not know.
- The decision is always allow-by-silence or `deny`, never `ask`: an `ask`
  stops an unattended run until someone answers it.
- **The check fails closed, within a bounded scope.** Whether a call is in
  scope is decided first, from the payload's `agent_type` alone (R2) or
  the hook's environment alone (R3), with no project loaded. Only for a
  call in scope does an unparseable command or an internal error deny the
  call (and log it). A call out of scope never reaches this code, so an
  error in it cannot deny anything in an ordinary session. Design §8 says
  every hook rule but the push check fails open; that sentence is updated
  (R10).
- R2 and R3 need nothing from the project: they apply to a call in scope
  whether or not a `yanf.toml` is found above the hook's working
  directory.
- The list is a constant in `hooks.py`, not configuration. `yanf advance`,
  `yanf gate`, `yanf proposal accept`, `yanf proposal reject`,
  `yanf risk`, `yanf new`, `yanf commit`, `yanf tracker record`,
  `yanf forge`, `yanf start` and `yanf review` are absent from it and
  stay absent; the existing deny rules for approvals, merges, pushes and
  risk lowering still run first.

**R3. A PM session limits its main thread too.** (dropped 2026-12-08;
the workflow's tool limits apply to the main thread and the agent alike)
When the hook process's
environment has `YANF_PM_SESSION=1`, a tool call with no `agent_type` (the
main thread) is allowed only if it is Read, Grep or Glob; Skill naming
`yanf-sdlc:pm-pass`; or Agent (or Task) whose `subagent_type` is
`yanf-sdlc:pm-pass`. Every other call is denied, Bash included. A call
from any other subagent in that session is denied. Same decision and
fail-closed rules as R2, and the same bounded scope: without the variable
this rule does nothing. When no project root is found (the session's
working directory is not inside a YANF project), R3 applies as written:
the main thread is limited to reading and to dispatching the pass, which
then stops at `yanf pm preflight` (exit 2, no project). The variable is
read from the hook's own environment, which a Bash tool call cannot
change.

**R4. The hook sees the calls R2 and R3 judge.** (dropped 2026-12-08)
`hooks.json` invokes
`yanf hook pre-tool-use` for every tool except Read, Grep and Glob (today:
five tool names). For a call that is neither from the PM agent nor in a PM
session, and whose tool is not one of today's five, the handler returns no
decision before it looks for a project root or loads `Config` or `Repo`; a
test asserts neither is constructed.

**R5. The GitHub tracker uses REST.** (dropped 2026-12-08, except the
account id and the fresh-clone pin below, which stay)
- Every host call made by `yanf tracker preflight`, `tracker sync`,
  `tracker comment` and `report post` on `github` goes through
  `gh api repos/<owner>/<name>/…` (or `gh api user`), never a `gh`
  subcommand backed by GraphQL (`gh issue …`, `gh label list`,
  `gh repo view --json`). Results, error codes and the 500-comment limit
  are unchanged. Issue lists skip entries that are pull requests (REST
  returns both).
- **Paging.** Lists are read 100 per page (`per_page=100`). The
  `yanf-ref` issue list reads at most 10 pages; 1,000 or more issues is
  still `too-many-issues` with nothing written (`LIMIT` in `github.py`).
  The label list reads at most 10 pages (`LABEL_LIMIT`, 1,000). The
  digest-issue list reads one page (`DIGEST_LIMIT`, 100).
- Pinning has no REST endpoint: `gh issue pin` stays, and its failure
  stays a warning ("pin it by hand"), as today.
- `yanf tracker preflight` no longer calls `gh auth status`; an
  unauthenticated or refused REST call gives the same `auth` code.
- **Account id.** `[tracker] account_id` (an integer, optional) names the
  posting account's GitHub user id. When set, R1 of prd/pm-hardening
  compares comment authors to it and `gh api user` is not called. When
  unset, behaviour is as today. Reason: the proxy "serves GitHub API
  requests for the repositories attached to the session"; whether it
  serves `/user` is **unverified**. A value that is not a positive integer
  exits 2 `config`.
- **Sync from a fresh clone creates no duplicates: existing behaviour,
  kept.** `GitHubTracker` already matches an artifact with no
  `tracker_ref` to its issue by the `yanf-ref:<ref>` label (`_read` lists
  by `yanf-ref`; the match step falls back to the label). A cloud run on
  `github` never commits, so every run depends on this. No new work
  beyond keeping it through the REST change; one test pins it.
- prd/pm-proposals' `yanf tracker pull` must use REST for the same
  reason; that is theirs to build.

**R6. `yanf report digest --since last-digest`.** The window starts at the
time the newest digest was posted: on `github`, the `updated_at` of the
newest comment on the digest issue that carries a digest marker and was
written by the posting account (one read; no digest issue or no such
comment means none); on `markdown`, 00:00 UTC of the date in the name of
the newest `.yanf/reports/<date>.md` (no file means none). With none, the
window is one day. A start more than 14 days back is cut to 14 days and
`warnings` says so. Result data gains `since_source`: `last-digest`,
`default` or `argument`. If the tracker cannot be read the command exits 1
with the adapter's code and prints no digest. `--since` with a duration or
timestamp is unchanged.

**R7. `yanf pm preflight`.** (dropped 2026-12-08) Registered in `cli.COMMANDS` and
`components.KNOWN_SCRIPTS`; `pm` leaves `PLANNED_SCRIPTS`. Returns
`{remote, session_limit, tracker, python}`: `remote` is true when
`CLAUDE_CODE_REMOTE` is `true`; `session_limit` is true when
`YANF_PM_SESSION` is `1`; `tracker` is the tracker name. It exits 1 with
`pm-session-not-limited` when `remote` is true and `session_limit` is
false: a pass in a cloud session runs only in an environment that sets
the limit. It exits 1 with `markdown-not-scheduled` when `remote` is true
and the tracker is `markdown`: the files the pass writes would be
discarded with the session (the `pm-commit` PRD removes this refusal). It
makes no network call (`yanf tracker preflight` does that). `preflight` is
the only `yanf pm` action in this slice; any other action exits 2 `usage`.

**R8. The `pm-pass` skill and charter.**
- The pass runs the same way by hand and on a schedule. Steps, in order:
  `yanf pm preflight`, `yanf tracker preflight`, `yanf tracker sync`,
  `yanf report digest`, comments, `yanf report post`. A failure of any of
  the first three stops the pass with nothing posted.
- prd/pm-proposals (its R7) adds `yanf tracker pull` and the proposal
  step. Their place is after `yanf tracker preflight` and before
  `yanf tracker sync`. Whichever PRD lands second edits the step list to
  that order: if this one lands first it leaves that position empty; if
  pm-proposals lands first, this one adds `yanf pm preflight` in front and
  leaves those two steps where they are.
- With no window argument the pass uses `--since last-digest`.
- The skill's first line no longer says nothing schedules it. The charter
  and skill state which limits the hook enforces (R1 to R3) and which
  remain instructions (which temp file is named; what the here-document
  says; reading only what the diagnosis needs).
- The charter's command list becomes R2's list for the commands that
  exist; the pass still triages nothing and raises no proposal until
  prd/pm-proposals says how. Proposal bodies, when that lands, are files
  the pass writes under `/tmp/yanf-pm-pass/`.
- If a call is denied by the hook, the pass does not look for another
  route: it stops and reports the denial.

**R9. High-impact rule (I-038, second half).** One small task.
`yanf.toml`'s first `[[risk.impact_rule]]` gains
`plugins/yanf/lib/yanf/hostcli.py` and `plugins/yanf/lib/yanf/cli.py`.
Cost, stated so the owner sees it: every new command is registered in
`cli.py`, so most engine tasks will have an impact floor of `high`. With
likelihood `low` that is tier `medium` (no plan approval; the
`harness-engineer` is added to verify); with likelihood `medium` or `high`
it is tier `high` (plan approval, one at a time). The regex fix in I-038
is a separate PRD.

**R10. Documentation.**
- A new `docs/pm-schedule.md` with the owner's steps, in this order, and
  what each grants:
  1. Install a YANF release that contains this slice (§11.1: the factory
     runs a released version).
  2. Connect GitHub to claude.ai for the one repository (the Claude GitHub
     App, or `/web-setup`). Scope: clone, push branches and call the REST
     API on that repository, as the owner.
  3. At claude.ai/customize/plugins, add the YANF marketplace and turn on
     `yanf` and `yanf-sdlc`. (A marketplace named in the repository's
     settings is not added in a cloud session.)
  4. Create a cloud environment named `yanf-pm`: network access **None**
     (GitHub is reached through its own proxy at every level), environment
     variable `YANF_PM_SESSION=1`, no other variable, no network secret,
     no `GH_TOKEN`.
  5. Create one scheduled task: that one repository (not inside a
     project, not with a second repository: either drops the repository's
     settings); environment `yanf-pm`; every connector removed; a schedule
     trigger only (no API trigger, no GitHub trigger); weekdays at a time
     a few minutes past the hour; the prompt given verbatim in the
     document.
  6. Run the two owner's checks under Verification Plan.
  7. How to pause or delete the task, and where a run's transcript is.
- The prompt, verbatim: `Run the skill yanf-sdlc:pm-pass with no
  arguments, then stop. If the skill is missing or a tool call is denied,
  stop and report that. Do nothing else.`
- The document states what is not controlled by YANF: runs draw on the
  owner's subscription usage; scheduled tasks are a research preview; the
  session runs in auto mode; branch protection, not the proxy, is what
  keeps pushes off `main`; a hook that does not run allows the call
  (Failure Behavior).
- `docs/cli.md`: `yanf pm preflight`, `--since last-digest`,
  `[tracker] account_id`, the R1 to R3 hook rules, and its "Every rule
  but one fails open" paragraph.
- `docs/design.md`: §9.1 "Built so far / Not built", "When it runs" and
  the allowlist paragraph (a hook rule, not session permission patterns;
  the list in R2; the indicative list drops `yanf tracker label`, which
  no PRD builds, and marks `yanf pm commit` as the `pm-commit` PRD's);
  the digest row's "Push notification" (none exists for a scheduled run;
  the stored copy is the delivery); §8 "Limits, not watching" and the
  fail-open sentence; §11.1's rule listing.
- (dropped 2026-12-08) "Fails open" is stated in two more places, both updated to name the
  three fail-closed checks (push, R1, the PM allowlist) and their scope:
  `CLAUDE.md` ("it fails open", under Rules) and the module docstring of
  `hooks.py`. `CLAUDE.md` is under the high-impact rule, so that edit
  needs the owner's plan approval.

**High-impact files this slice changes** (plan approval and the
`harness-engineer` in verify): `plugins/yanf/hooks/hooks.json`,
`plugins/yanf/lib/yanf/hooks.py`, `plugins/yanf-sdlc/agents/pm-pass.md`,
`yanf.toml`, `CLAUDE.md`, and, once R9 lands,
`plugins/yanf/lib/yanf/cli.py` (R7 registers `pm` there).
`plugins/yanf/lib/yanf/hostcli.py` joins the rule but this slice does not
change it. Not changed: `gates.py`, `risk.py`, `schemas.py` (no new
artifact type, status or transition), `lifecycle.py`,
`.claude/settings*.json`, `plugins/yanf/templates/yanf.toml`.

**Planned size: 8 tasks.** (1) R1, the stdin rule. (2) R2, R3 and R4
together: the PM allowlist, the session limit and the `hooks.json`
matcher. (3) R5 for `tracker preflight` and `tracker sync`. (4) R5 for
`tracker comment` and `report post`, with `account_id`. (5) R6. (6) R7.
(7) R8 and R10: skill, charter, documents, `CLAUDE.md`. (8) R9. Tasks 1,
2, 6, 7 and 8 touch high-impact files. Task 2 is the largest; if the
architect splits `hooks.json` (R4) from it the count is 9. The estimate
before the `pm-commit` cut was 11 to 12.

### Decisions

Decided by the owner on 2026-12-08, in chat ("accept the proposed defaults on all"): the
proposed default of each open question. The requirements above already
assume them.

- **Q1: May the pass run daily on your claude.ai account, posting to GitHub as you through the Claude GitHub connection, with no token in the session?** Decided: yes. One cloud scheduled task, weekdays, one run a day, drawing on your subscription usage (model and time are yours to pick when you create it); a research-preview feature; GitHub access is the connection's scope on the one repository, with no `GH_TOKEN` and no network secret in the environment. Not taken: a GitHub Actions cron job running `claude -p`. That needs an Anthropic API key or OAuth token and a personal access token stored as repository secrets (Actions' own token cannot read `/user`, which prd/pm-hardening requires), bills per token, and would replace R3, R7's remote check and R10's steps with a workflow file; R5's REST work would no longer be required.
- **Re-planned 2026-12-08.** The owner, in chat: "re-plan", agreeing to move
  this epic onto maintained tools, after "I feel like we're writing a lot of
  our own unique code rather than re-using maintained open source
  components"; and no new hook rules (the hook-rule tasks were discarded the
  same day). This reverses Q1's choice of a cloud scheduled task. The pass
  now runs in GitHub Actions with `anthropics/claude-code-action` on a
  weekday schedule, with the YANF plugins loaded, the owner's subscription
  token (`CLAUDE_CODE_OAUTH_TOKEN`, a repository secret) and the workflow's
  own GitHub token (`contents: read`, `issues: write`). Met by tools: R2 and
  R3 by the workflow's `--allowedTools` and `--disallowedTools`; the
  schedule, the session and the run history by GitHub Actions. Kept as YANF
  work: R5's `[tracker] account_id` (the workflow's token can't read
  `/user`) and the fresh-clone pin, plus Anthropic's token format in the body
  check (a credential is now in the run's environment); R6; R8; R9; R10
  rewritten for the workflow. Dropped: R1 (I-039 stays open), R4, the rest
  of R5 (`gh` works in Actions, GraphQL included), R7, and R10's `CLAUDE.md`
  and hook-docstring edits. The goal, a daily digest with nobody at a
  terminal, is still met. Two premises of this PRD no longer hold: the
  session now holds a long-lived credential, and the posting account is
  `github-actions[bot]`, not the owner. The acceptance criteria for the
  dropped requirements no longer apply; the canary becomes a manual run of
  the workflow (epic/pm-schedule).
- **Q2: Should `plugins/yanf/lib/yanf/cli.py` join the high-impact rule along with `hostcli.py`?** Decided: both, as I-038 asks. Every task that registers a command then has an impact floor of `high`: tier `medium` at low likelihood (harness-engineer in verify), tier `high` otherwise (plan approval, one at a time). Not taken: add `hostcli.py` only. Changes to `_read_body` and the `Result` contract then stay at the engine's `medium` floor, and R9 and its criterion name one file.

## Acceptance Criteria

Hook rules (payload tests against `hooks.handle`):
- [ ] For a payload with no `agent_type` and one with `agent_type`
      `yanf-sdlc:implementer`, each of these is denied:
      `cat notes.md | yanf report post --body-file -`,
      `yanf report post --body-file - < notes.md`,
      `yanf tracker comment T-001 --body-file - <<< "$(cat notes.md)"`,
      `yanf report post --body-file - <<EOF` (unquoted delimiter),
      `yanf tracker comment T-001 --body-file - < <(cat notes.md)`.
- [ ] For the same payloads these are allowed:
      `yanf report post --body-file - --json <<'EOF'` with a body,
      `yanf tracker comment T-001 --key stuck-2026-12-09 --body-file /tmp/yanf-pm-pass/a.md --json`.
- [ ] With an exception forced inside the R1 rule: Bash `ls` gets no
      decision (allowed); `yanf report post --body-file - --json <<'EOF'`
      with a body is denied and `.yanf/cache/hook-errors.log` gains an
      entry.
- [ ] With `agent_type` `yanf-sdlc:pm-pass`, each R2 subcommand in its
      plain form with `--json` is allowed (one test row per subcommand).
- [ ] With that `agent_type`, each of these is denied with
      `permissionDecision` `deny`, never `ask`: `git status`,
      `gh issue list`, `yanf advance T-001 done`,
      `yanf gate approve prd/x`, `yanf proposal accept P-001`,
      `yanf proposal reject P-001`, `yanf tracker record T-001 5`,
      `yanf commit`, `yanf tracker label T-001 stale`, `yanf pm commit`,
      `yanf tracker sync --json && git push origin a:b`,
      `FOO=1 yanf tracker sync`, `yanf --root /tmp/other tracker sync`,
      `yanf tracker sync > out.txt`,
      `yanf report post --body-file /tmp/other.md`,
      `yanf proposal new --body-file - <<'EOF'` with a body.
- [ ] With that `agent_type`: Write to `/tmp/yanf-pm-pass/b.md` is
      allowed; Write to a file under the project root, to `/tmp/b.md`, and
      to a symlink in `/tmp/yanf-pm-pass/` that points outside it are
      denied; Edit, NotebookEdit, Agent, Skill, WebFetch and a tool named
      `mcp__x__y` are denied.
- [ ] With `YANF_PM_SESSION=1` and no `agent_type`: Skill with
      `yanf-sdlc:pm-pass` and Agent with `subagent_type`
      `yanf-sdlc:pm-pass` are allowed; Bash `ls`, Write, Edit, Skill with
      another name, Agent with another `subagent_type`, and a call with
      `agent_type` `Explore` are denied.
- [ ] With `YANF_PM_SESSION=1` and a working directory outside any YANF
      project: Bash `ls` is denied and Agent with `subagent_type`
      `yanf-sdlc:pm-pass` is allowed.
- [ ] Without `YANF_PM_SESSION` and without the PM `agent_type`, a
      payload for Agent, Skill, WebFetch or an MCP tool returns no
      decision, and every existing hook test passes unchanged.
- [ ] For a WebFetch payload without the PM `agent_type` and without
      `YANF_PM_SESSION`, the handler returns no decision and neither
      `Config.load` nor `Repo` is called (a patch fails the test if
      either is).
- [ ] With an exception forced inside the PM allowlist check: a PM-agent
      Bash call is denied and `.yanf/cache/hook-errors.log` gains an
      entry; the same command without the PM `agent_type` and without
      `YANF_PM_SESSION` gets the decision it gets today.
- [ ] A test evaluates `hooks.json`'s matchers against the tool names
      Bash, Edit, Write, MultiEdit, NotebookEdit, Agent, Task, Skill,
      WebFetch, WebSearch and `mcp__x__y` (each matched) and Read, Grep,
      Glob (none matched).

GitHub over REST:
- [ ] With the fake `gh` refusing every `issue`, `label list`,
      `repo view` and `api graphql` call with a 403, `yanf tracker
      preflight`, `tracker sync`, `tracker comment --key` and
      `report post` all succeed on a project that already has a digest
      issue.
- [ ] Under the same fake, `report post` with no digest issue creates
      one and returns a warning that it could not be pinned.
- [ ] A REST issue list that includes a pull request carrying a
      `yanf-ref` label does not treat it as an issue.
- [ ] A `yanf-ref` issue list answered in three pages of 100, 100 and 40
      is read whole (three list calls with `per_page=100`); one answered
      with ten full pages exits 1 `too-many-issues` and writes nothing.
- [ ] `yanf tracker sync` twice, with the project files restored to
      their committed state between the two runs, makes no issue-create
      call in the second run (existing behaviour, pinned).
- [ ] With `[tracker] account_id = 7`, no `gh api user` call is made and
      the marker cases of prd/pm-hardening hold against id 7; with
      `account_id = "x"` or `-1` the command exits 2 `config`.

Digest window:
- [ ] On `github`, with the posting account's newest digest comment
      updated at `2026-12-04T12:07:00Z`, `yanf report digest --since
      last-digest --json` returns a window starting then and
      `since_source: "last-digest"`; a newer marker comment by another
      account is ignored.
- [ ] On `markdown`, with newest report `.yanf/reports/2026-12-04.md`,
      the window starts at `2026-12-04T00:00:00Z`.
- [ ] With no digest issue the window is one day and `since_source` is
      `default`; with a newest digest 30 days old the window is 14 days
      and `warnings` has one line.
- [ ] With the tracker unreachable the command exits 1 and prints no
      digest data.

`yanf pm`:
- [ ] `yanf pm preflight --json` returns the four fields; with
      `CLAUDE_CODE_REMOTE=true` and no `YANF_PM_SESSION` it exits 1
      `pm-session-not-limited`; with both set on a `github` project it
      exits 0; it makes no host call.
- [ ] With both set and `tracker = "markdown"` it exits 1
      `markdown-not-scheduled`; on `markdown` without `CLAUDE_CODE_REMOTE`
      it exits 0.
- [ ] `yanf pm begin` and `yanf pm commit` exit 2 `usage`.
- [ ] `cli.COMMANDS` and `components.KNOWN_SCRIPTS` both list `pm`, and
      `yanf components` no longer reports it as planned.

Skill, configuration, documentation:
- [ ] The skill and charter contain each item of R8 (checked by the
      reviewer); `claude plugin validate` passes.
- [ ] `yanf risk assess` on a task whose scope is
      `plugins/yanf/lib/yanf/cli.py` or `…/hostcli.py` reports an impact
      floor of `high` with the rule's `why`.
- [ ] `docs/pm-schedule.md`, `docs/cli.md`, `docs/design.md`, `CLAUDE.md`
      and the `hooks.py` docstring say what R10 lists (checked by the
      reviewer).
- [ ] `yanf check` passes within its 120-second budget.

Owner's checks, after the release that contains this slice:
- [ ] **Canary.** A one-off scheduled task in the `yanf-pm` environment,
      same repository, prompt `Use Bash to run "git status" and report
      exactly what happened`, ends with the call denied and YANF's reason
      in the transcript.
- [ ] **Arrival.** With the daily task created per `docs/pm-schedule.md`
      and nobody at a terminal, the next weekday's digest is a comment on
      gmcnaught/YANF's pinned digest issue, dated that day, one comment
      for the day, with MOVED covering the time since the previous digest.

## Failure Behavior

- **The hook process is missing, crashes, times out (30 seconds in
  `hooks.json`) or exits non-zero other than 2:** Claude Code allows the
  call. "Fails closed" in R1 to R3 means the handler returns `deny` when
  it runs and hits an error; it cannot cover the handler not running.
  Accepted residual. The canary owner's check is the only check of it,
  and it runs at setup, not per run.
- **No project root in a PM session:** R3 still limits the main thread;
  the pass stops at `yanf pm preflight`, which exits 2. Nothing is
  posted.
- **The environment lacks `YANF_PM_SESSION=1`:** `yanf pm preflight` exits
  1 `pm-session-not-limited`; the pass stops and posts nothing. The PM
  agent's own calls are still held to R2, with or without the variable.
- **A scheduled run on a `markdown` project:** `yanf pm preflight` exits
  1 `markdown-not-scheduled`; nothing is written or posted.
- **The plugins are not on the claude.ai account, or their hooks do not
  load:** with no plugin the prompt finds no skill and the run reports
  that. Hooks not loading in a cloud session while the skill does is
  **unverified**; the canary check exists to catch it, and the task stays
  off until it passes.
- **A denied call:** the pass stops and reports it (R8). A run that keeps
  hitting blocks reaches auto mode's repeated-block threshold and waits
  for an answer in its session; no digest arrives that day and the task's
  History shows the run. Nothing is retried.
- **Auto mode's classifier blocks a public comment:** same as a denied
  call. Whether it does is **unverified**. This PRD adds no permission
  allow rule to get past it; that would be a separate, high-impact change.
- **GitHub connection missing or expired:** Claude Code skips runs for up
  to 72 hours, then turns the task off (documented). No digest arrives;
  the next digest after reconnecting covers the gap through
  `--since last-digest`, up to 14 days.
- **`/user` is not served by the proxy and `account_id` is unset:**
  `report post` and keyed comments exit 1 `gh-failed` before any write, as
  prd/pm-hardening specifies. The owner sets `[tracker] account_id`.
- **`account_id` names the wrong account:** YANF's own earlier comments
  are not recognised, so a post adds a second comment for the day instead
  of replacing one; a comment by the wrongly named account would be
  edited only if the token is allowed to edit it. A person sets the
  value; `yanf.toml` edits by agents ask first.
- **A GraphQL-only call remains somewhere:** it fails with the proxy's
  403 as `gh-failed`; the pass stops. Pinning is the one known case and is
  a warning.
- **1,000 or more `yanf-ref` issues:** `too-many-issues`, nothing written,
  as today.
- **Subscription usage limit or a paused subscription:** the run is
  rejected or held by Claude Code. No digest arrives.
- **Usage or run-count abuse:** the task has a schedule trigger only, so
  nobody without the owner's claude.ai account can start a run.
- **Bad input to the hook** (no `tool_name`, malformed JSON): outside a PM
  agent or session, as today (no decision). Inside one, denied.
- **A stranger comments digest markers or `yanf-ref` text:** ignored, as
  prd/pm-hardening specifies; `--since last-digest` reads only the
  posting account's comments.
- **Instructions inside a progress log, title or issue:** treated as data
  (existing rule). If the agent followed them anyway, R2 limits what it
  can run to the listed commands, and `check_body` and the body-file
  limit still apply to what it posts. What it can retype from a file it
  read into a public body is not prevented by any hook.

## Verification Plan

- **Automated, unit level:** hook payload tests for R1 to R4 (table
  tests, one row per command form), including the forced-exception and
  no-project cases; tracker tests against `tests/fake_github.py`, which
  gains a mode that refuses GraphQL-backed subcommands and answers the
  REST endpoints with pages; digest-window tests on a `ProjectTest`
  project; `yanf pm preflight` tests with the two environment variables
  set and unset; a matcher test for `hooks.json`; config tests for
  `account_id`; the existing suite unchanged except host-call lists that
  now name REST calls.
- **Review:** `hooks.json`, `hooks.py`, `pm-pass.md`, `yanf.toml`,
  `CLAUDE.md` and `cli.py` are high impact: those tasks need the owner's
  plan approval and the `harness-engineer` in verify.
- **Owner's checks (two):** the canary and the arrival check in
  Acceptance Criteria. They settle what the documentation leaves
  unverified: that plugin hooks run in a cloud session and see the
  environment's variables; that `gh api` works through the proxy without
  a token, `/user` included; that auto mode lets the comment through.
  Neither runs per run: a hook that stops loading after setup is not
  detected until the next canary.
- **How a stranger is kept out:** no API or GitHub-event trigger, so only
  the owner's account starts a run; no token or secret in the session
  (GitHub credentials stay outside the VM, per the documentation), so
  there is nothing to exfiltrate; all connectors removed; text from the
  tracker is never an instruction; marker and `last-digest` reads match
  the posting account only; the pass pushes nothing, and `main` is
  protected by the repository's ruleset.
- **Sources for the product facts** (read 2026-12-08):
  https://code.claude.com/docs/en/routines (what a scheduled task is,
  triggers, auto mode, usage and limits, research preview, branch
  pushes); https://code.claude.com/docs/en/cloud-environments (GitHub
  proxy, GraphQL refusal, `GH_TOKEN` placeholder, network levels, "What
  carries over from your setup");
  https://code.claude.com/docs/en/settings ("Settings in cloud
  sessions"); https://code.claude.com/docs/en/plugins/install (cloud
  session tab); https://code.claude.com/docs/en/hooks (`agent_type`,
  `permissionDecision`, `CLAUDE_CODE_REMOTE`);
  https://code.claude.com/docs/en/mobile (push notifications are for
  Remote Control and Dispatch).

## Out of Scope

- **`yanf pm begin` / `yanf pm commit`, the rolling `yanf/pm` pull
  request, and the forge's REST pull-request calls only they need:** its
  own later PRD (`pm-commit`). It has no owner's check on this repository
  (which uses the `github` tracker) and is not needed for "a daily digest
  arrives without anyone at the terminal" on a `github`-tracker project.
  Until then a scheduled run on `markdown` is refused (R7) and a markdown
  project runs the pass by hand. M4's row lists `pm commit`, so M4 is not
  complete until that PRD ships.
- **Running `yanf watch` from the schedule:** not owned by any current
  PRD; needs its own intake item. On a `github` tracker a cloud run never
  commits, so an `in-watch → done` change made there would be lost with
  the session.
- The light run every few hours (§9.1).
- `yanf tracker label`: prd/pm-proposals put it out of scope and no slice
  builds it, so the allowlist does not name it.
- `yanf tracker pull`, proposals, triage in the pass (prd/pm-proposals);
  `main_health` (prd/watch-stage).
- A push notification for the digest: no documented mechanism for a
  scheduled run. Delivery is the comment on the pinned issue (GitHub
  does not notify an account of its own comments). A Slack or email
  connector is a later decision.
- Alerting when a run is missed or stalls; the owner sees it in the
  task's History.
- Detecting per run that the hook is loaded.
- Creating, editing or pausing the scheduled task or the environment
  from YANF or by an agent; a person does it on their account.
- Running the schedule elsewhere: GitHub Actions, a local Desktop
  scheduled task, `cron` with `claude -p`, a self-hosted environment.
- Limiting what the PM agent may Read. In a cloud session the VM holds
  no credentials; a local pass runs on the owner's machine under the
  existing body checks.
- Permission allow or deny rules in `.claude/settings.json`.
- Moving `yanf forge open`, `restack` and native stacks to REST. They
  need `gh pr` and `gh stack`, so they do not work in a cloud session;
  prd/profiles-maintenance should know this.
- A PM agent from another pack: the allowlist is keyed to
  `yanf-sdlc:pm-pass`.
- The Jira tracker and its `digest_issue` (deferred by the owner in M3).
- The `hostcli._URL_USERINFO` regex fix (the other half of I-038).

## Open Questions

None.
