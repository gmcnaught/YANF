---
name: m3-trackers-forges
title: Trackers and code hosts
prd: m3-trackers-forges
status: in-progress
created: 2026-12-02T21:59:34Z
updated: 2026-12-02T22:21:25Z
tracker_ref: "21"
---

# Epic: Trackers and code hosts

## Overview
Delivers prd/m3-trackers-forges: `tracker = "github"` (issues, sub-issues,
labels, through `gh`), `tracker = "jira"` (operations as JSON for the agent's
Atlassian MCP connector, plus `yanf tracker record`), and a new `yanf forge`
command for GitHub and GitLab (`preflight`, `status`, `open`, `restack`) that
records the pull request on the task as `pr` and restacks dependents by
merging, never rebasing or force-pushing. The `open-pr` skill and the
conductor switch to these commands. `.yanf/` stays the source of truth;
nothing flows back from the tracker in M3.

## Approach
**Module layout** (all under `plugins/yanf/lib/yanf/`):

- `hostcli.py` (new, T-001): the one place that runs `gh`, `glab` and `git`
  for trackers and forges. `run(argv, cwd=None, clock=None)` returns
  `(code, stdout, stderr)`; detects rate limiting and retries after 2, 4 and
  8 seconds on an injectable clock, then raises `YanfFail(code="rate-limited")`;
  maps auth failures to `YanfFail(code="auth")`; redacts token-shaped strings
  (`ghp_`, `gho_`, `ghs_`, `ghu_`, `ghr_`, `github_pat_`, `glpat-`) and URL
  credentials (`https://user:token@host`) from every message, and offers
  `strip_url_credentials(url)`. `push(config, task, cwd)` is the only push
  path: it pushes only the task's own `branch`, never `--force*`, a `+` or
  `:` refspec, `--all`/`--mirror`, `HEAD`, or a protected branch (`main`,
  `master` and `config.base_branch`, with or without `refs/heads/`), the
  same set `hooks._git_push_violation` protects. The harness engineer
  reviews it (T-001 notes), since no impact rule routes this file.
- `tests/doubles.py` (new, T-001): recording doubles. A test puts scripted
  `gh`/`glab` executables (Python, stdlib) on `PATH`; each call is appended
  to a JSONL log and answered from a per-test response table (argv prefix
  → stdout/stderr/exit code, optionally a sequence). A pass-through `git`
  double logs argv and execs the real git, so tests can assert on pushes
  against local bare repositories. Doubles print `ghp_TESTSENTINEL` in
  auth output.
- `trackers/` (T-003): `cmd_tracker` becomes a thin shell over the adapter.
  Adapters gain `sync(repo) -> dict` (keys `tracker`, `created`, `updated`,
  `closed`, `operations`, `warnings`) and a `record(art, key)` path;
  `get_tracker` imports `trackers.<name>` lazily so the GitHub and Jira
  adapters (T-004, T-005) are new files only. Shared helpers in
  `trackers/common.py`: status mapping, label names, the minimal issue body.
- `trackers/github.py` (T-004), `trackers/jira.py` (T-005).
- `forge/` package (T-006): `forge/__init__.py` dispatches
  `yanf forge <action>` and re-runs preflight on every call; `forge/base.py`
  is the driver protocol; `forge/github.py` and `forge/gitlab.py` are thin
  drivers, one method per host call (auth, stacking, find PR for branch,
  view state/review/CI, create, retarget, native stack submit, native
  restack command). `forge/open.py` (T-007) and `forge/restack.py` (T-008)
  orchestrate on top of the drivers and are loaded lazily, so they are new
  files only.

**Config (ADR).** *Context:* the PRD keeps `tracker = "github"` and also asks
for `[tracker] sync_bodies`, `[tracker.status_map]` and `[tracker.jira]`;
TOML can't hold both a string and a table under `tracker`. *Decision:* the
string stays valid; a project that needs settings writes a `[tracker]` table
with `type = "github"` plus its options. `Config.tracker` accepts both
(T-003). *Alternatives:* a separate `[tracker_settings]` table (diverges from
the PRD's names); dropping the string form (breaks every existing
`yanf.toml`). *Consequences:* the default template is untouched (it is a
high-impact file); docs show the table form (T-010).

**Task fields (ADR).** *Context:* `pr` and the restack conflict note are new
lifecycle state; `frontmatter.py` stores only scalars and lists.
*Decision:* T-002 adds `pr` (an http(s) URL string) to the task contract in
`schemas.py`, checked by `validate.py`. The restack conflict note is a file,
`.yanf/epics/<epic>/updates/<T-NNN>/restack.json` (`{parent, base, files,
at}`), like the existing `check.json` evidence: T-008 writes it on a
conflict, deletes it on success, and adds the `restack-conflict` inbox item
that reads it (`inbox.py` is not a guardrail file). T-002 is the only task
that edits a guardrail file, and nothing depends on it. `forge open`
refuses through the existing `in-pr` preconditions
(`lifecycle._preconditions`, unchanged) before any host call or push.
*Alternatives:* flattened frontmatter fields (`restack_parent`, `restack_base`,
`restack_files`, `restack_at`: four more schema fields for a transient
note); a public `check_ship` in `lifecycle.py` (one more guardrail file).
*Consequences:* the owner's guardrail review is one small, isolated diff.

**One parent per stack.** `yanf start` stacks a task on one prerequisite
branch, so the plan gives code-dependent tasks a single parent: T-003 stacks
on T-001 so the adapters (T-004, T-005) inherit `hostcli` and the doubles;
T-006 conflicts with T-003 (both edit `cli.py`), so they build one after the
other. T-009 (prose) and T-010 (last) have two parents; their notes say how
to start them.

**Stacking and restack.** `forge open` bases the PR on `lifecycle.stack_base`
(already used by `yanf next`) and always pushes through `hostcli.push`
first. Each driver names its exact native commands and whether each
rewrites branches (T-006): GitHub `gh stack submit` (declared non-rewriting;
YANF checks the remote SHA is unchanged afterwards), `gh stack sync`
(rewrites); GitLab has no submit, and `glab stack sync` force-pushes
(rewrites). YANF runs a native command only if it doesn't rewrite;
otherwise it returns `needs-person` with the command. Native stacking
counts only for GitHub's own `gh stack`, not a third-party extension.
Restack reads the merged PR's actual base, merges (`git merge`, never
rebase) `origin/<base>` into each child branch in dependency order, pushes
through `hostcli.push`, then retargets.

**Permission change (declared).** Once T-007 and T-008 merge, any agent
allowed `Bash(yanf *)`, including the conductor, can push task branches
through `yanf forge` without a prompt: its own branch on `open`, and
dependents' branches (merge commits only) on `restack`. Today `open-pr`
pushes with `git push` directly, so `open` changes little; `restack` is new
reach. The harness engineer reviews T-001, T-007, T-008 and T-009 for this.

**What stays out.** No change to `hooks.py`, `hooks/hooks.json`, `gates.py`,
`risk.py`, any agent charter, `yanf.toml` or the template. The conductor
re-runs `yanf tracker sync` and checks `yanf forge status` from its skill
(T-009), so `lifecycle.next_actions` doesn't change. Credentials only ever
come from `gh`/`glab` auth or the MCP connector.

## Contracts
Implementers may not change these; a change needs its own task.

- `tests/test_hooks.py` is unchanged and passes: merges and force pushes stay
  denied to agents. No task may edit `hooks.py` or `hooks/hooks.json`.
- The whole existing suite passes (`python3 -m unittest discover -s tests`),
  except the one assertion T-003 updates: `test_unimplemented_tracker` in
  `tests/test_lifecycle.py` moves from `jira` to `jira-rest`, which stays
  unimplemented.
- `tests/test_check_inbox_readiness.py`: `cli.COMMANDS` equals
  `components.KNOWN_SCRIPTS` (T-006 adds `forge` to both and drops it from
  `PLANNED_SCRIPTS`).
- The output contract: every `yanf tracker …` and `yanf forge …` command
  returns a `Result`; with `--json` exactly `{ok, data, errors, next}`; exit
  1 for expected failures with codes `auth`, `rate-limited`, `not-verified`,
  `not-merged`, `restack-conflict`, `needs-person`; exit 2 for usage or a
  missing CLI.
- No `git push` made by YANF carries `--force*` or a `+` refspec, and none
  targets the base branch (asserted through the `git` double in T-001, T-007
  and T-008).
- The sentinel `ghp_TESTSENTINEL` printed by the doubles never appears under
  `.yanf/`, in `yanf.toml` or in `.yanf/log.jsonl`.
- The Jira operation JSON is pinned by contract tests (T-005); the agent step
  relies on its shape.
- Test fixtures name their stacked tasks A ← B ← C, not T-001…T-003, so
  they can't be confused with this epic's tasks.
- End to end: the `tests/e2e` fixture with `tracker = "github"` reaches pull
  requests through `yanf forge open` (T-010).
