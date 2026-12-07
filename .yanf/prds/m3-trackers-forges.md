---
name: m3-trackers-forges
title: Trackers and code hosts
status: approved
created: 2026-12-02T21:29:40Z
updated: 2026-12-02T21:55:25Z
approved_by: gmcnaught
approved_at: 2026-12-02T21:55:25Z
intake: I-001
approved_via: chat
approved_quote: approve prd/m3-trackers-forges
---

# PRD: Trackers and code hosts

## Summary
Connect YANF to where teams already track work and review code: GitHub Issues or
Jira for issues, and GitHub or GitLab for pull requests. A task's dependents
ship as a stack of pull requests. Today YANF tracks work only in its own markdown
files, and opening a pull request is prose in a skill that calls `gh` directly.
This makes YANF usable by teams on Jira (the ccpm-jira pattern) and lets a
person follow and review work from the GitHub or Jira apps, including on a
phone.

## Problem
- `tracker = "github"` and `tracker = "jira"` are refused today ("planned for
  M3"). Teams that live in Jira or GitHub Issues can't use YANF without
  watching a terminal.
- Pull requests are opened by the `open-pr` skill calling `gh`/`glab` itself.
  Nothing records the pull request on the task, and nothing checks its CI.
  When a stacked parent merges, nothing rebases or retargets the children.
- Evidence: the M2 end-to-end run opened two pull requests through skill prose
  alone. The owner works from a phone, where a tracker app is the natural
  place to follow progress.

## Users
- **Owners and product people:** follow epics and tasks in GitHub Issues or
  Jira, including on a phone; they don't run `yanf`.
- **Reviewers:** review one pull request per task, stacked when tasks depend on
  each other.
- **Agents:** call `yanf tracker …` and `yanf forge …` and act on the JSON.
  They can open and update pull requests, but never merge or force-push.
- **Who must not see what:** issue trackers are often wider-shared (or public)
  than the repository's `.yanf/` files. By default only titles, status, risk
  and links leave the repository.

## Requirements
1. **GitHub tracker** (`tracker = "github"`), through the `gh` CLI:
   - `yanf tracker sync` creates one issue per epic and per task. Task issues
     are linked to their epic as sub-issues, or listed in the epic issue as a
     task list when sub-issues aren't available.
   - Each issue carries a `yanf-ref:<ref>` label. Sync first reads current
     state with one `gh issue list --label yanf-ref…` call, then writes only
     the differences. A run that finds nothing different writes nothing.
     Missing `yanf:*`, `risk:*` and `yanf-ref:*` labels are created once.
   - It writes `tracker_ref` (the issue number) to each artifact right after
     that artifact's create succeeds.
   - Status and risk are mirrored as labels (`yanf:<status>`, `risk:<tier>`).
     Done and discarded tasks close their issues.
   - Issue bodies hold the title, status, risk and a link to the artifact
     only. `[tracker] sync_bodies = true` adds the artifact text.
     `yanf tracker preflight` warns when the repository is public.
2. **Jira tracker** (`tracker = "jira"`), following ccpm-jira's approach:
   - `yanf tracker sync --json` makes no network calls. It prints the
     operations for the agent to perform through the Atlassian MCP connector:
     - first, a search for existing issues with the `yanf-ref` label/property
     - then create, comment and transition operations, with ADF bodies and the
       issue types and transition names from `[tracker.jira]`
   - `yanf tracker record <ref> <key>` saves a key. Recorded artifacts get no
     create operation.
3. **Status mapping** in `[tracker.status_map]`, with defaults for both
   trackers. A project overrides only what it needs. The local `.yanf/`
   files stay the source of truth: tracker edits don't flow back in M3.
4. **Code-host commands** (`forge = "github" | "gitlab"`), via `gh` / `glab`:
   - `yanf forge preflight`: is the CLI authenticated, and is native stacking
     available (`gh stack`, `glab stack`)? Every `forge` command re-runs this
     check rather than caching it.
   - `yanf forge open <task>`:
     - refuses (`not-verified`) without a PASS verify report
     - pushes the task branch and opens its pull request against its stack
       base, with the `yanf packet` body (bodies over GitHub's 65,536-character
       limit are cut, with a note to see the packet)
     - first looks for an existing pull request for the branch, and records it
       instead of opening a second one
     - with native stacking, submits through `gh stack submit` / `glab stack`
       after putting the branch into a stack
     - writes the URL to a new task field, `pr` (added to `schemas.py`), and
       moves the task to `in-pr`
   - `yanf forge status <task>`: the pull request's state, review decision and
     CI (`pending` / `success` / `failure`): check runs and statuses on
     GitHub, pipelines on GitLab.
   - `yanf forge restack <task>` (the task whose pull request merged):
     - reads the merge state from the host, and exits 1 with `not-merged`,
       pushing nothing, unless it merged
     - moves the merged task to `done`
     - for each child pull request: retargets it to the new base, merges the
       new base into its branch (`git merge`, never a rebase), and pushes
       normally
   - **YANF's own pushes are never forced.** `gh stack submit` pushes with
     `--force-with-lease`; YANF sends the same commits first and checks every
     remote ref afterwards, so it changes nothing. YANF never rewrites a
     pushed branch, so the hook rule against force pushes stays exactly as
     it is. If the native stack tool would rewrite branches (such as
     `glab stack sync` squashing a diff), YANF doesn't run it. On GitHub,
     restack merges and pushes without the native tool; on GitLab it reports
     `needs-person` with the exact command for a person.
5. The `open-pr` skill uses `yanf forge open`, and the conductor runs
   `yanf forge restack` when `yanf forge status` shows a merged parent.
6. Merging stays with people. The existing hook and permission denials for
   merge commands don't change, and `yanf forge` has no merge command.
7. Credentials come from `gh`/`glab` auth or the MCP connector. None are read
   from or written to `.yanf/`, `yanf.toml` or the log.
8. `tracker_ref` and `pr` writes are lifecycle state, committed by
   `yanf commit` like any other state change.

## Acceptance Criteria
Tests use recording doubles for `gh` and `glab`, and local bare repositories as remotes.

**GitHub tracker**
- [ ] `yanf tracker preflight` exits 0 when `gh auth status` succeeds, and 1 with the reason when it fails. It warns when the repository is public.
- [ ] Syncing an epic with three tasks makes four `gh issue create` calls, links the three task issues to the epic's issue, and records `tracker_ref` on all four.
- [ ] When the sub-issue call fails, the epic's issue body lists the three tasks as a task list.
- [ ] A second sync with no local changes makes exactly one read call and no write calls.
- [ ] A run stopped after two of the four creates, then run again, makes exactly two more creates (found by their `yanf-ref` labels).
- [ ] After `yanf advance T-001 in-progress`, sync replaces T-001's `yanf:open` label with `yanf:in-progress`. After `done`, it closes the issue.
- [ ] A high-risk task gets `risk:high`.
- [ ] Issue bodies contain no section text unless `sync_bodies = true`.
- [ ] A `[tracker.status_map]` override changes the label used for that status.

**Jira tracker**
- [ ] `yanf tracker sync --json` makes no network calls and lists a `yanf-ref` search, then one create per unsynced artifact. Each create has an ADF body and the configured issue type.
- [ ] Transitions use the configured transition names.
- [ ] `yanf tracker record T-001 PROJ-12` stores `tracker_ref: PROJ-12`. The next sync has no create for T-001.

**Forge (GitHub and GitLab doubles)**
- [ ] `yanf forge open T-002`, for a task depending on an `in-pr` T-001:
  - [ ] opens a pull request based on T-001's branch, with the `yanf packet T-002` body
  - [ ] records `pr` and moves T-002 to `in-pr`
- [ ] `yanf forge open` makes no calls and exits 1 with `not-verified` without a PASS report. Run again after a pull request already exists, it records that one and doesn't create another.
- [ ] A packet body over 65,536 characters is cut, with a note to see the packet.
- [ ] `yanf forge status T-002` returns `state`, `review_decision` and `ci` from the doubles, on both hosts.
- [ ] `yanf forge preflight` reports `stacking: native` when `gh stack --help` succeeds, and `stacking: chained` otherwise. With native stacking, `forge open` submits through `gh stack submit` after putting the branch into a stack.

**Restack, for a chain T-001 ← T-002 ← T-003**
- [ ] With T-001 squash-merged, `yanf forge restack T-001`:
  - [ ] moves T-001 to `done`
  - [ ] retargets T-002's pull request to the base branch, and merges the base into T-002's branch, then T-002's into T-003's
  - [ ] pushes both branches without `--force`
  - [ ] leaves T-003's pull request showing only T-003's changes
- [ ] With T-001 not merged, restack exits 1 with `not-merged` and pushes nothing.
- [ ] On a merge conflict in T-002:
  - [ ] it aborts the merge, pushes nothing for T-002 or T-003, and leaves both at their old SHAs
  - [ ] it exits 1 with `restack-conflict` and the files, and `yanf inbox` shows a `restack-conflict` item for T-002
- [ ] On GitHub with native stacking, restack merges and pushes without the native tool. On GitLab, where the native tool would rewrite branches, restack exits 1 with `needs-person` and the command, and runs nothing.

**Guardrails**
- [ ] The hook tests are unchanged and pass: merges and force pushes are denied.
- [ ] No `git push` call made by `yanf forge` includes `--force` or a `+` refspec.
- [ ] The doubles emit the sentinel `ghp_TESTSENTINEL`, and it appears nowhere under `.yanf/`, in `yanf.toml` or in the log.
- [ ] On a rate-limit response, the command waits 2, 4 and 8 seconds (a test clock), then exits 1 with `rate-limited`.

**End to end**
- [ ] The `tests/e2e` fixture run with `tracker = "github"` reaches pull requests through `yanf forge open`.

## Failure Behavior
- **Tracker or code host unreachable, or auth fails:** exit 1 with the reason.
  Artifacts created before the failure keep the `tracker_ref` written right
  after each create, and later ones get none. A rerun finds the created
  issues by their `yanf-ref` label, so it never duplicates.
- **Rate limited:** wait 2, 4 and 8 seconds, then exit 1 with `rate-limited`.
- **`forge open` fails after pushing:** the task stays `in-verify`. A rerun
  reuses the branch, and finds any pull request already opened.
- **Restack merge conflict:** `git merge --abort`. Nothing is pushed for that
  branch or anything stacked on it. Exit 1 with `restack-conflict` and the
  files. The task stays `in-pr` with a `restack_conflict` note, which
  `yanf inbox` shows until a person resolves it and reruns restack.
- **Parent not merged:** `not-merged`, nothing pushed.
- **The native stack tool would rewrite branches:** on GitHub, restack
  merges and pushes without the native tool. On GitLab, `needs-person` with
  the command. YANF's own pushes are never forced.
- **Native stacking disappears between runs:** every `forge` command checks
  again, and uses chained branches.
- **Jira operations performed but not recorded:** the next sync's
  `yanf-ref` search finds them, and the agent records their keys instead of
  creating them again.

## Verification Plan
- Unit tests for every acceptance criterion, using the standard library only.
  Recording doubles stand in for `gh` and `glab`, local bare repositories for
  remotes, and an injectable clock for backoff.
- Contract tests pin the Jira operation JSON (shape and ADF bodies), so the
  MCP-driven agent step can rely on it.
- The `tests/e2e` fixture run, with `tracker = "github"` against the `gh`
  double, through `/yanf:run` to pull requests.
- Before release, the owner checks a real run against a scratch GitHub
  repository:
  - issues appear for the epic and its tasks
  - a two-task stack opens
  - after the bottom pull request merges, `yanf forge restack` leaves the
    second targeting `main` and showing only its own commits

## Out of Scope
- `jira-rest` (Jira without an agent, for CI or cron). A separate PRD if needed.
- Other trackers (Linear etc.) and loading adapters from a project path.
- Two-way sync: tracker edits (status, comments) don't change `.yanf/`.
- Approvals given in the tracker (a label added by a person). That's a
  verifiable alternative to chat approvals, for a later PRD.
- Merging, auto-merge, and the watch stage (CI on main, deploys), which is M4.
- Rebasing any branch, or force-pushing one with YANF's own push, including
  through native stack tools that rewrite branches (`gh stack sync`,
  `glab stack sync`). Those steps are handed to a person. The
  `--force-with-lease` push inside `gh stack submit` is the one exception,
  described in requirement 4.

## Corrections
Corrected 2026-12-07 (prd/forge-open-fixes, R12): the force-push wording,
"after putting the branch into a stack", and restack on GitHub with native
stacking.

## Open Questions
None.
