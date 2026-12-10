---
name: learnings-tune
title: "Learnings: review feedback that stays with the project, and yanf tune to prune stale rules"
status: approved
created: 2026-12-08T17:34:28Z
updated: 2026-12-08T19:40:52Z
approved_by: Grant McNaught
approved_at: 2026-12-08T19:40:52Z
approved_via: chat
approved_quote: approve all 13 PRDs
---

# PRD: Learnings: review feedback that stays with the project, and yanf tune to prune stale rules

## Summary

An M5 slice for the owner of a YANF project and the agents that build and
review its tasks. It adds the `learning` artifact (design §5, §10): a short
rule drawn from repeated review findings, approved by a person, and handed to
the build and verify stages for the tasks it applies to. It adds the `learn`
stage (§6), which drafts learnings from a finished epic's verify reports, and
`yanf tune` (§4), which lists learnings and `[[risk.impact_rule]]` entries
with their age and how often they fired, and flags the ones that are stale.
A person retires a flagged learning with one command. Why now:
YANF's own repository holds 87 verify reports with 295 findings and nothing
carries a repeated finding to the next task; `docs/habits.md` already tells
the owner to run `yanf tune` weekly and the command does not exist. M5's
done-when for this area is "a stale rule is flagged and removed" (§12).
Depends on no sibling slice. It offers `yanf new learning` (any agent drafts
a `proposed` learning; prd/role-proposals and the PM pass may call it),
`yanf learn for` (the one delivery point; prd/fixture-compare may use it),
and `yanf gate approve learning/<slug> [--retire]` as the only way a
learning is activated or retired. A `proposed` learning is itself the
proposal: the `learning` proposal kind of prd/pm-proposals is not built
(Q1). It shares `yanf review record`, the `verify` schema entry, the verify
skill and `practice-review` with prd/extend-role-overlays,
prd/role-proposals and prd/variants-contracts (see Verification Plan).

## Problem

- **Repeated findings are not carried forward.** `.yanf/epics/*/updates/`
  holds 87 verify reports (25 FAIL) with 295 findings. 17 reports have a
  finding that names `docs/cli.md` and 20 have one about a missing test. Each
  implementer starts from the task text only: `plugins/yanf-sdlc/skills/build/SKILL.md`
  and `verify/SKILL.md` pass the task, worktree and base branch, and nothing
  else. Evidence: a count over the report files on 2026-12-08.
- **The design promises learnings that no code provides.** §3.1 says the
  implementer reads "the learnings that apply" and that `practice-review`
  holds "project learnings that apply to review". No file under `plugins/`
  contains the word, `schemas.SCHEMAS` has no `learning` type, and
  `artifacts.Repo.scan` reads no `.yanf/learnings/`.
- **`yanf tune` does not exist.** `python3 plugins/yanf/bin/yanf tune` exits 2
  with argparse's `invalid choice: 'tune'`. `docs/habits.md` (habit 10 and
  the weekly routine) and design §4 name it.
- **The `learn` stage is a comment.** `yanf.toml` and
  `plugins/yanf/templates/yanf.toml` list seven stages with
  `# "learn" arrives in M5`; `lifecycle.next_actions` has no branch for it.
- **Rules have no age or use data.** `[[risk.impact_rule]]` entries carry no
  date, and nothing reports which tasks a rule matched. The owner can't tell
  a rule that still matters from one that has matched no task for months.
- **No user research or metric beyond the above exists.** The cost of a
  repeated finding (a FAIL and a rebuild) is inferred from the reports, not
  measured.

## Users

- **The project owner.** Approves each learning's exact text before any
  agent receives it, runs `yanf tune`, and retires a learning. No one else
  can activate one.
- **The agent in the `learn` stage (the `product-manager` slot).** Reads a
  finished epic's verify reports and drafts learnings with status
  `proposed`. It cannot approve, retire or deliver them. Any other agent
  (the PM pass, a role from prd/role-proposals) may draft one the same way,
  with the same limits.
- **The implementer and the verify roles.** Receive the approved learnings
  that apply to their task. The last verify step names the learnings a
  finding shows were broken.
- **A stranger (a pull request author or issue commenter on a public
  repository).** Text they write can end up quoted in a verify finding. It
  reaches no agent as an instruction unless the owner approves that exact
  text as a learning, and an approved learning edited afterwards stops being
  delivered until re-approved.

## Requirements

**R1. The `learning` artifact (dropped 2026-12-08).** `.yanf/learnings/<slug>.md`, ref
`learning/<slug>`, slug kebab-case. Defined in `schemas.py`.
- Frontmatter, required: `name`, `title`, `status`, `applies_to`, `created`,
  `updated`. Optional: `evidence` (list of task refs), `approved_by`,
  `approved_at`, `approved_via`, `approved_quote`, `retired_by`,
  `retired_at`, `retired_why`.
- `status`: `proposed`, `active`, `retired`. `active` and `retired` are
  gated (`schemas.GATED`): `yanf advance` refuses them with `gated`. The one
  `yanf advance` transition is `retired` to `proposed`, which clears the
  approval and retirement fields.
- `applies_to`: a list of 1 to 10 entries. An entry starting `stage:` names
  a stage (`stage:verify`); any other entry is a path glob in
  `util.glob_match` syntax, relative, with no leading `/` and no `..` part.
- Sections: `Rule` (1 to 600 characters after comments are removed) and
  `Why` (what kept going wrong; may be empty).
- `last_fired` and `fire_count` (§5) are computed (R5), never stored. If a
  file has them, `yanf validate` warns `computed-field` and nothing reads
  them.
- `yanf validate` errors: `applies_to` empty, over 10 or malformed; `Rule`
  empty or over 600 characters; `active` without `approved_by`
  (`unapproved`); `retired` without `retired_by`; an `evidence` ref that is
  not an existing task (`dangling-ref`); file name and `name` differ. A
  `stage:` entry not in `[lifecycle] stages` is a warning (`unknown-stage`).
- `yanf validate` on the whole repository also reports `learning-missing`
  (error, one per slug): the log has a `gate-approve` event for
  `learning/<slug>`, no later `learning-retire` event for it, and
  `.yanf/learnings/<slug>.md` does not exist.
- `yanf new learning <slug> --applies-to <entry> [--applies-to …] --rule "…"
  [--why "…"] [--evidence T-001,T-002] [--title "…"]` creates it as
  `proposed`. It exits 1 `too-many-proposed` when `[tune] max_proposed`
  (default 10) learnings are already `proposed`, and 1 `invalid` when the
  result would not validate; nothing is written in either case.
- `yanf show learning/<slug> --json` adds `fire_count`, `last_fired` and
  `deliverable` (R2) to `data`.
- **A `proposed` learning is the proposal** (Q1). `yanf new learning` is the
  one way to propose adding a learning, open to any agent and any person. It
  waits in `yanf inbox` as `approve-learning` (R2) and changes nothing until
  a person activates it. No `learning` proposal kind is built.
- **Where a proposed learning survives.** It is a file under `.yanf/`, so it
  lasts only if the session's lifecycle state is committed. The learn stage
  run by the conductor commits it (`commit_state`, `yanf commit`), on any
  tracker. A scheduled PM session on a `github` or `jira` project writes to
  the tracker only and never commits (§9.1), so a learning it creates is
  lost with the container; there, `yanf new learning` from the PM pass is
  useful only in a session that commits state (a local session, or a
  markdown project through `yanf pm commit`). This slice adds no tracker
  route for learnings.

**R2. A person activates and retires; approval is bound to the text (dropped 2026-12-08).**
- `yanf gate approve learning/<slug>` moves `proposed` to `active`, sets
  `approved_by` and `approved_at`, and records `digest` in the
  `gate-approve` log event: the SHA-256 of the sorted `applies_to` entries
  joined by newlines, a blank line, and the `Rule` text as
  `Artifact.sections()` returns it. It is also allowed on an `active`
  learning whose text has changed (re-approval). On an unchanged `active`
  learning it exits 0 and changes nothing.
- `yanf gate approve learning/<slug> --retire --why "…"` moves `proposed` or
  `active` to `retired`, sets `retired_by`, `retired_at`, `retired_why`,
  clears `approved_by`, `approved_at`, `approved_via` and `approved_quote`,
  and logs `learning-retire`. Without `--why` it exits 1 `needs-reason`.
  `--retire` with any other artifact type exits 2 `usage`. The file is kept.
- Both forms go through `yanf gate approve` so the existing hook rule
  (`hooks.GATE_APPROVE`, `_gate_approve_violation`) denies them to agents and
  the existing chat-approval form (`--via chat --as … --quote …`, main
  conversation only) applies unchanged. The existing edit rule already
  denies an agent adding `approved_by` under `.yanf/`. **`hooks.py` and
  `hooks.json` do not change.**
- A learning is **deliverable** when all of these hold: its status is
  `active`; `approved_by` is set; the digest of its current text equals the
  `digest` of the latest `gate-approve` event for its ref in
  `.yanf/log.jsonl`; and no `learning-retire` event for its ref follows that
  `gate-approve` event. Only deliverable learnings are handed to stages (R3)
  or accepted by `--learning` (R4). A retired learning hand-edited back to
  `active` therefore stays undeliverable: its approval fields are gone and
  the retirement is the later event.
- `yanf gate check learning/<slug>` reports `gate: "learning-approval"` and
  `approved` equal to deliverable.
- `yanf packet learning/<slug>` returns kind `learning-approval`: the full
  `Rule` text, `applies_to`, the number of open tasks it would apply to now,
  `Why`, each evidence task with its verify report path, and the approve and
  retire commands. For a learning waiting as `reapprove-learning` it also
  says the text changed since `approved_at` (with the date) and prints the
  command that shows what changed:
  `git log -p --since=<approved_at> -- .yanf/learnings/<slug>.md`.
- `yanf inbox` gains `approve-learning` (status `proposed`) and
  `reapprove-learning` (`active` but not deliverable), sorted after
  `approve-plan` and before `review-pr`.

**R3. Selecting the learnings for a stage: `yanf learn for` (dropped 2026-12-08).**
`yanf learn for <stage> [<task>]` returns the deliverable learnings that
apply. It reads files only and writes nothing, the log included.
- A learning applies when both hold: it has no `stage:` entries or one names
  `<stage>`; and it has no path entries or one matches the task.
- For `verify`, a `stage:build` entry counts as naming the stage, so the
  reviewer sees what the builder was given.
- A path entry matches a task when it overlaps one of the task's `scope`
  globs (`risk.globs_overlap`), or matches a file the task's branch changed.
  Changed files come from the shared helper specified in
  prd/extend-role-overlays: it diffs `<base>...<branch>` in the control
  checkout (no worktree needed) and returns nothing when the branch is
  missing, in which case only the scope is used. Whichever epic is built
  first adds the helper; the other uses it. A task with an empty `scope`
  matches every path entry. With no `<task>`, learnings that have path
  entries do not apply.
- `data`: `{stage, ref, learnings: [{ref, rule, applies_to, matched,
  fire_count, last_fired}], omitted}`. At most 20 are returned, ordered by
  `last_fired` (newest first, never-fired last), then `approved_at` (newest
  first), then slug; `omitted` counts the rest and a warning names the
  count. Without `--json` it prints a block headed "Project learnings
  (approved by a person)" with one `- <slug>: <rule>` line each, or nothing
  when none apply.
- `<stage>` not in `[lifecycle] stages` exits 2 `usage`; `<task>` that is
  not a task exits 1 `bad-type`.
- `yanf learn list [--all]` lists learnings with status, `applies_to`,
  `fire_count`, `last_fired` and `deliverable`; without `--all`, `active`
  and `proposed` only.

**R4. What "fires" means, and how it is recorded (dropped 2026-12-08).** A learning fires when
the verdict-recording verify step cites it: a finding shows the change broke
its rule.
- `yanf review record T-NNN … --learning <slug>` (repeatable, at most 20,
  duplicates collapsed; allowed with PASS or FAIL). Each slug must be a
  deliverable learning, else exit 1 `bad-learning` before the report is
  written.
- The verify report's frontmatter gains `learnings: [<slug>, …]` (a list in
  the `verify` schema). The `review` log event gains the same list, for the
  audit trail only.
- Being handed to a stage is not a fire and is not recorded.
- Hand edits to a report's `learnings:` line are denied by the hook rule
  prd/extend-role-overlays owns (Edit and Write of any frontmatter line in
  `.yanf/**/updates/*/verify*.md`) once that lands. Until then they are an
  accepted residual. This PRD does not change `hooks.py`.
- Where `bad-learning` falls among `yanf review record`'s other refusals is
  defined in prd/extend-role-overlays: after usage errors.

**R5. `last_fired` and `fire_count` are computed from the verify reports (dropped 2026-12-08).**
The project rule "state comes from files; no caches that can drift"
(`CLAUDE.md`) decides this over §5's table, which R9 rewords. For a
learning: `fire_count` is the number of report files
(`.yanf/epics/*/updates/T-*/verify.md` and `verify-<n>.md`) whose
`learnings` lists its slug; `last_fired` is the latest `created` among them,
or null. No counter is stored anywhere. A report whose frontmatter can't be
parsed is skipped and counted in a warning.

**R6. `yanf tune` (dropped 2026-12-08 as written; replaced, see Decisions).** A read-only report: no network, nothing written.
- Rows: every `active` learning (with `--all`, `proposed` and `retired`
  too) and every `[[risk.impact_rule]]` in `yanf.toml`, as
  `impact-rule/<n>` (1-based, file order). Each row: `{kind, ref, summary,
  age_days, fire_count, last_fired, idle_days, chances, flags, remove}`.
- **Impact rules.** A rule fires for a task that is not `discarded`, has a
  non-empty `scope`, and has a scope glob that overlaps one of the rule's
  `paths` (`risk.globs_overlap`, as `risk.floor` uses for scopes).
  `fire_count` is the number of such tasks, computed from the task files
  against the rule as it stands now; `last_fired` is the latest `created`
  among them. Age comes from a new optional key on the rule, `added =
  "YYYY-MM-DD"`. Without it `age_days` is null and a warning names the rule.
- **Learnings.** `age_days` counts from `approved_at`.
- `idle_days`: days since `last_fired`, or since the age date if it never
  fired; null when neither exists.
- `chances`: for a learning, the number of verify reports created after
  `last_fired` (or `approved_at`) for tasks whose `scope` overlaps one of
  its path entries (every report when it has no path entries or the task has
  no scope). For an impact rule, the number of non-discarded tasks created
  after `last_fired` (or `added`; every task when neither exists).
- **Flags** (each a computed fact):
  - `stale`: `idle_days` is at least `stale_days` (or null) and `chances` is
    at least `min_chances`.
  - `changed-since-approval`: an `active` learning that is not deliverable.
    Reported, but not a removal candidate.
- A row with `stale` is a candidate. Its `remove` is the
  command or instruction: for a learning, `yanf gate approve
  learning/<slug> --retire --why "…"`; for an impact rule, "a person edits
  yanf.toml". `tune` removes nothing and exits 0 whether or not there are
  candidates.
- Options: `--stale-days N`, `--min-chances N` (override the config for one
  run), `--candidates` (flagged rows only), `--all`.
- Config: `[tune] stale_days = 30`, `min_chances = 10`, `max_proposed = 10`.
  A value that is not a non-negative integer exits 2 `bad-config`.

**R7. The `learn` stage (dropped 2026-12-08 as written; the learn skill is kept in changed form, see Decisions).**
- `plugins/yanf/templates/yanf.toml` and YANF's own `yanf.toml` add `learn`
  to `[lifecycle] stages` and bind `[stage.learn]`: `per = "epic"`, `skill =
  "yanf-sdlc:learn"`, `role = "product-manager"`, `produces = ["learning"]`,
  `optional = true`.
- `lifecycle.next_actions` offers a `learn` action for each epic with status
  `done`, no `learned_at`, and at least one verify report file. On YANF's
  own repository that is the 8 epics already done, once each.
- `yanf learn close epic/<name> --summary "…"` sets the epic's `learned_at`
  (a new optional epic field) and logs `learn-close`. The epic must be
  `done` (else exit 1 `bad-state`); closing a closed epic exits 0 and
  changes nothing.
- The skill `plugins/yanf-sdlc/skills/learn/SKILL.md`: read the epic's
  verify reports and `yanf learn list --all --json`; draft a learning only
  for a finding of the same kind in reports of at least 2 different tasks
  that no existing learning covers; at most 3 per epic; write the rule in
  its own words as one instruction (when it applies, what to do), never
  copying text that came from outside the repository; give the tasks as
  `--evidence`; then run `yanf learn close`. It never approves or retires.
- When `yanf new learning` exits `too-many-proposed`, the skill stops
  without running `yanf learn close` and reports that proposed learnings are
  waiting in the inbox; the action is offered again on the next run. On
  YANF's own repository the first run offers 8 actions (up to 24 drafts)
  against `max_proposed = 10`, so this is the expected path there until the
  owner has decided the first batch.

**R8. Stages receive their learnings (dropped 2026-12-08; Claude Code loads rules, see Decisions).**
- `build` skill: run `yanf learn for build T-NNN` and put its output in the
  implementer's dispatch brief when it is not empty.
- `verify` skill: the same with `verify`, in each role step's brief; the
  last step is told to pass `--learning <slug>` for each learning a finding
  shows was broken.
- `practice-review` and `practice-implementation` each gain the matching
  rule (check each delivered learning; follow each delivered learning).
- The conductor (`plugins/yanf/skills/run/SKILL.md`) adds one line to what
  it hands any build or verify component: run `yanf learn for <stage>
  <ref>` and follow what it lists. A swapped-in component gets the learnings
  through that line.
- No agent charter changes.

**R9. Registration and documentation (dropped 2026-12-08 as written; see Decisions).** `tune` and `learn` are registered in
`cli.COMMANDS` and `components.KNOWN_SCRIPTS`. `docs/cli.md` documents both
commands, the `learning` artifact, `--learning`, `--retire`, `[tune]` and
`added`. `docs/design.md`: §4 (the `learn` command), §5 (the learning row:
`last_fired` and `fire_count` computed from verify reports; statuses; the
proposal row loses the `learning` kind), §6 (the stage comment), §8
(learning approval in the gates table), §9.1 (adding a learning is a
`proposed` learning a person activates, not a `proposal` artifact; where it
survives, as R1 says), §10 (what fires, what stale means). If
prd/pm-proposals has landed when this is built, `learning` is removed from
the proposal kind enum in `schemas.py` and from that command's
`not-implemented` refusal; if it has not, nothing is removed here and
prd/pm-proposals omits the kind.

**R10. High-impact files this slice changes (dropped 2026-12-08)** (plan approval and the
`harness-engineer` in verify): `plugins/yanf/lib/yanf/schemas.py` (the
`learning` type, `GATED`, the verify `learnings` list, the epic
`learned_at`; the proposal kind enum if prd/pm-proposals has landed), `plugins/yanf/lib/yanf/gates.py` (R2),
`plugins/yanf/lib/yanf/lifecycle.py` (the `learn` action; clearing fields on
`retired` to `proposed`), `yanf.toml` and
`plugins/yanf/templates/yanf.toml` (R7, `[tune]`, `added` on YANF's two
impact rules, dated from the commits that added them). `cli.py` is changed;
it becomes high-impact if prd/pm-schedule lands first. Not changed:
`hooks.py`, `hooks.json`, `risk.py`, agent files, `CLAUDE.md`, settings.

### Decisions

Decided by the owner on 2026-12-08, in chat ("accept the proposed defaults on all"): the
proposed default of each open question. The requirements above already
assume them.

- **Q1: Is there one path for "add a learning", and is it the `proposed`
  learning rather than a `proposal` artifact?** Design §9.1 routes it
  through `yanf proposal accept`, and prd/pm-proposals keeps a `learning`
  proposal kind that it refuses as `not-implemented`. Decided: a `proposed`
  learning is itself the proposal. Any agent (the learn stage, the PM pass)
  runs `yanf new learning …`; it lands in `yanf inbox` as
  `approve-learning`; only a person activates it with
  `yanf gate approve learning/<slug>`. The `learning` proposal kind is never
  built: R9 rewords §5 and §9.1 and removes the kind from the proposal enum
  if prd/pm-proposals has landed (a `schemas.py` change). On a `github`
  project a learning drafted by a scheduled PM session is lost, because that
  session never commits; the learn stage run by the conductor is the path
  that works today. Not taken: build the `learning` proposal kind with an
  applier that creates and activates the learning on `yanf proposal accept`;
  that gives two ways to add a learning, costs about one or two more tasks,
  makes this epic depend on prd/pm-proposals, and lets a scheduled PM
  session propose one through the tracker.
- **Q2: Should a hook deny an agent retiring or deleting a learning by
  hand?** Decided: no hook change. An agent cannot activate a learning or
  bring a retired one back (`approved_by`, `gate approve`, and the
  retirement event in the log). What it can do is stop delivery, visibly: a
  hand-set `retired` fails validation, a deleted approved learning is
  reported as `learning-missing`, and both show in the state diff.
  Not taken: add `retired_by`, `retired_at` and a learning's `status` to
  the edit rule in `hooks.py`; that adds one high-impact file and one task
  to this epic (9 tasks), and still does not cover `rm`.
- **Re-planned 2026-12-08.** The owner, in chat: "re-plan", after "I feel
  like we're writing a lot of our own unique code rather than re-using
  maintained open source components". A learning is now a Claude Code
  project rule: a file `.claude/rules/<slug>.md` with `paths:` frontmatter,
  which Claude Code loads by itself when Claude reads or edits a matching
  file (code.claude.com/docs/en/memory.md). A person approves it by
  reviewing and merging the pull request that adds it; removing it is a
  pull request that deletes it. Met by which tool:
  - *Approval bound to the text, a stranger kept out* (R2's aim): the pull
    request review; the merged text is what loads. No artifact, gate,
    digest or hook rule.
  - *Stages receive their rules* (R8's aim): Claude Code's own loading.
    Unverified inside subagents and for files under `.yanf/worktrees/`
    (the docs say path rules load for a sibling worktree only when Claude
    is started there), so a probe runs first (T-100). Only if it finds a
    gap, `yanf tune --task T-NNN` lists the rules that apply to a task's
    scope and the build and verify skills tell the agent to read them
    (T-098).
  - *Drafting from repeated findings* (R7's aim): the `yanf-sdlc:learn`
    skill, run by a person in the main conversation (weekly, next to
    `yanf tune`), drafts at most 3 rule files from findings of the same
    kind in at least 2 tasks' verify reports, adds deletions of flagged
    rules, and opens one pull request (T-102). It is not a stage in
    `yanf next`.
  - *A stale rule is flagged and removed* (M5, R6's aim): `yanf tune`
    (T-101), read-only, over `.claude/rules/**/*.md`. Nothing records when
    a rule fired, so it flags two facts: `paths-gone` (no tracked file
    matches any of its `paths`) and `quiet` (at least 30 days since the
    rule file last changed in git, at least 5 verify reports since then
    for tasks whose scope overlaps its paths, and none of their findings
    names a file its paths match). Each flagged row carries
    `git rm <file>`; the learn skill's pull request removes it once a
    person merges.
  - *Dropped:* the `learning` artifact, its statuses and validation (R1);
    `yanf gate approve learning/…`, `--retire`, the digest, the packet
    and inbox items (R2); `yanf learn for`, `list` and `close` (R3, R7);
    `--learning` on `yanf review record` and fire counts (R4, R5);
    impact-rule rows, `added` and the `[tune]` table (R6; options
    `--days` and `--min-reports` instead); the `learn` stage in
    `[lifecycle] stages`, `learned_at` and the `learn` action (R7);
    changes to `schemas.py`, `gates.py`, `lifecycle.py`, `yanf.toml` and
    the template (R10). The acceptance criteria for those parts are
    dropped with them; the epic's tasks carry the replacements, and the
    owner's check becomes: add a rule by a merged pull request, see it
    flagged by `yanf tune --days 0 --min-reports 0`, and remove it by a
    merged pull request.

## Acceptance Criteria

- [ ] `yanf new learning docs-with-cli --applies-to "plugins/yanf/lib/yanf/cli.py" --rule "…"`
      creates `.yanf/learnings/docs-with-cli.md` with status `proposed`;
      `yanf validate` passes; `yanf show learning/docs-with-cli --json`
      returns `fire_count: 0`, `last_fired: null`, `deliverable: false`.
- [ ] `yanf new learning` exits 1 and writes nothing for: no `--applies-to`,
      11 entries, an entry `../x`, an empty rule, a 601-character rule, an
      `--evidence` ref that is not a task, and an 11th `proposed` learning
      with the default `max_proposed` (`too-many-proposed`).
- [ ] `yanf advance learning/x active` and `… retired` exit 1 `gated`.
- [ ] `yanf gate approve learning/x` sets `active`, `approved_by` and
      `approved_at`, and the `gate-approve` log event carries a 64-hex
      `digest`; `deliverable` is then true.
- [ ] After the `Rule` text or `applies_to` of an approved learning is
      edited in the file, `deliverable` is false, `yanf learn for` omits it,
      `yanf inbox` shows `reapprove-learning`, and a second
      `yanf gate approve` makes it deliverable again.
- [ ] A learning file hand-set to `status: active` with no `approved_by`
      fails `yanf validate` with `unapproved` and is not returned by
      `yanf learn for`.
- [ ] The hook denies `yanf gate approve learning/x` and
      `yanf gate approve learning/x --retire --why "y"` for a subagent, and
      for the main conversation unless it is the chat form with chat
      approvals on; it denies an Edit that adds `approved_by` to a learning
      file (tests against the unchanged `hooks.py`).
- [ ] `yanf gate approve learning/x --retire` without `--why` exits 1
      `needs-reason`; with it, status is `retired`, `retired_by`,
      `retired_at` and `retired_why` are set, the four `approved_*` fields
      are empty, the file still exists, a `learning-retire` event is logged,
      and `yanf learn for` no longer returns it.
- [ ] A retired learning whose file is hand-edited to `status: active` is
      not deliverable, is not returned by `yanf learn for`, is refused by
      `--learning` (`bad-learning`), and fails `yanf validate` with
      `unapproved`. The same file with `approved_by` also written back (as
      a test writes it, bypassing the hook) is still not deliverable,
      because the `learning-retire` event follows the `gate-approve` event.
- [ ] After an approved learning's file is deleted, `yanf validate` reports
      `learning-missing` for its slug; after a retired learning's file is
      deleted, or a `proposed` one's, it does not.
- [ ] `yanf gate approve prd/x --retire --why "y"` exits 2 `usage` and
      changes nothing.
- [ ] `yanf advance learning/x proposed` from `retired` clears the approval
      and retirement fields.
- [ ] `yanf packet learning/x` returns kind `learning-approval` with the
      full rule text, `applies_to`, the evidence tasks and both commands.
      For an approved learning whose text was then edited, the packet also
      says the text changed since `approved_at` and contains the
      `git log -p --since=… -- .yanf/learnings/x.md` command.
- [ ] `yanf inbox --json` lists a `proposed` learning as `approve-learning`.
- [ ] `yanf learn for build T-001` returns a learning whose path entry
      overlaps T-001's scope; omits one whose path entry does not; returns
      every path learning for a task with an empty scope; omits a learning
      with only `stage:verify`; and `yanf learn for verify T-001` returns
      learnings with `stage:build`, `stage:verify` or no stage entry.
- [ ] With a task branch that changed `docs/cli.md`, a learning with path
      entry `docs/**` applies to a task whose scope does not include
      `docs/`, with or without a worktree; when the branch does not exist,
      only the scope decides and the command exits 0.
- [ ] `yanf learn for plan` returns stage-only learnings and no learning
      that has a path entry.
- [ ] With 25 applicable learnings, 20 are returned in the stated order,
      `omitted` is 5 and a warning names it.
- [ ] `yanf learn for nosuchstage` exits 2 `usage`; `yanf learn for build
      prd/x` exits 1 `bad-type`.
- [ ] `yanf learn for` and `yanf tune` leave `.yanf/` byte-identical (log
      included).
- [ ] `yanf review record T-001 --verdict FAIL --learning x` writes
      `learnings: [x]` in the report and the `review` log event; `x` then
      has `fire_count: 1` and `last_fired` equal to the report's `created`.
- [ ] After that task is rebuilt and a second review cites `x`, the first
      report is archived as `verify-1.md` and `fire_count` is 2.
- [ ] `--learning` naming a missing, `proposed`, `retired` or
      changed-since-approval learning exits 1 `bad-learning` and no report
      is written.
- [ ] `yanf tune --json` on a project with one active learning and two
      impact rules returns three rows with every field in R6.
- [ ] An impact rule with `paths = ["src/auth/**"]`: two non-discarded tasks
      scoped `src/auth/login.py` and `src/**` give `fire_count: 2`; a
      discarded task and a task with an empty scope add nothing;
      `last_fired` is the later task's `created`.
- [ ] A rule with `added` 40 days ago, never fired, and 10 tasks created
      since is flagged `stale`; with 9 tasks it is not; with `added` 29
      days ago and 10 tasks it is not (defaults).
- [ ] A rule without `added` has `age_days: null`, a warning names it, and
      it is flagged `stale` once `chances` reaches `min_chances`.
- [ ] A learning approved 40 days ago with 10 later verify reports for
      overlapping tasks and no citation is flagged `stale`; one citation 5
      days ago clears the flag.
- [ ] `--stale-days 0 --min-chances 0` flags every never-fired row;
      `--candidates` returns only flagged rows; each candidate has a
      non-empty `remove`.
- [ ] `[tune] stale_days = "soon"` exits 2 `bad-config`.
- [ ] With `learn` in the stages, `yanf next --json` offers a `learn` action
      for a `done` epic with a verify report and no `learned_at`; not for an
      epic in progress, one with no reports, or one already closed.
- [ ] `yanf learn close epic/x --summary "…"` sets `learned_at`, logs
      `learn-close`, and the action is no longer offered; on an epic that is
      not `done` it exits 1 `bad-state`; run twice it exits 0 with one log
      event.
- [ ] `yanf components` reports `[stage.learn]` with no error, and the test
      that compares `cli.COMMANDS` with `components.KNOWN_SCRIPTS` passes.
- [ ] A report file with unparseable frontmatter does not fail `yanf tune`
      or `yanf show learning/x`; a warning gives the count skipped.
- [ ] The build, verify, learn, run, practice-review and
      practice-implementation skills contain what R7 and R8 list, including
      the learn skill's stop on `too-many-proposed` without
      `yanf learn close` (checked by the reviewer); `claude plugin validate`
      passes.
- [ ] After `yanf new learning` exits `too-many-proposed` for an epic's
      learn action and no `yanf learn close` is run, `yanf next --json`
      still offers that action.
- [ ] `docs/cli.md` and `docs/design.md` say what R9 lists (checked by the
      reviewer).
- [ ] `yanf check` passes within its 120-second budget.
- [ ] Owner's check on YANF's own repository, after the release that
      carries this slice: approve one learning (from the learn stage or
      written by hand); `yanf learn for build <an open task it matches>`
      lists it; `yanf tune --stale-days 0 --min-chances 0` flags it `stale`;
      retire it with the `remove` command; `yanf learn for` no longer lists
      it and `yanf tune` no longer shows it as active.

## Failure Behavior

- **A learning file with bad frontmatter or a missing section:**
  `yanf validate` reports it; it is not deliverable; `yanf learn for` and
  `yanf tune` skip it with a warning and exit 0.
- **An approved learning's text is edited (by anyone):** not delivered, not
  citable, `reapprove-learning` in the inbox, `changed-since-approval` in
  `tune`.
- **The log has no `gate-approve` event for an active learning (log lost,
  or a merge dropped the line):** treated as changed since approval.
  Unreadable log lines are skipped (`log.read_tolerant`) with a warning.
- **An agent hand-edits `status: active`:** no `approved_by` (the hook
  denies adding it), so validation fails and it is not delivered.
- **A retired learning is hand-edited back to `active`:** not deliverable
  (R2); validation reports `unapproved`.
- **An agent hand-edits `status: retired`, or deletes a learning file:** not
  denied by a hook. Delivery of that learning stops. Validation reports
  `retired` without `retired_by`, or `learning-missing` for a deleted
  approved learning, so `yanf check` fails where it runs `yanf validate`;
  the change also shows in the `.yanf/` diff that `yanf commit` lists. The
  residual is that an agent can stop delivery, visibly (Q2).
- **A `learnings:` line is added to a verify report by hand:** denied by
  the verify-frontmatter hook rule of prd/extend-role-overlays once it
  lands; until then an accepted residual. The effect is a higher count, so
  the learning leaves the stale list later than it should.
- **A reviewer cites a learning no finding supports:** same effect, not
  preventable by a script. `tune` advises a person; nothing is gated on it.
- **A proposed learning is created in a session that never commits state
  (a scheduled PM session on a `github` or `jira` project):** it is lost
  when the session ends, with no error. R1 and the docs say so.
- **A shell append to `.yanf/log.jsonl`:** the hook denies Edit and Write to
  the log, not a shell append. A forged `gate-approve` line could make
  edited text deliverable. This is the same residual every log-derived fact
  has today (the digest's MOVED section); not widened here.
- **The learn stage floods proposals:** `yanf new learning` stops at
  `max_proposed` waiting learnings with `too-many-proposed`; the skill stops
  without closing the epic and the action is offered again (R7).
- **`yanf learn for` fails inside a skill (exit 1 or 2):** the skill
  continues the build or verify without learnings and reports the error
  code in its result; a missing learning never blocks a task.
- **`--learning` names a learning that is not deliverable:** exit 1
  `bad-learning`, no report written; the reviewer records again without it.
- **A rule's `added` is not a date:** `age_days: null` and a warning, as if
  absent.
- **The task's branch is missing, or the project is not a git project:**
  `yanf learn for` matches path entries against the scope only.
- **`[tune]` holds a bad value:** `tune`, `learn` and `new learning` exit 2
  `bad-config`; other commands are unaffected.

## Verification Plan

- Automated, in-process on `ProjectTest` projects (`tests/helpers.py`):
  schema and `yanf new learning` table tests; gate tests for approve,
  re-approve, retire and the digest; selection tests for `yanf learn for`
  (scope overlap, empty scope, stage entries, the 20 cap, ordering); fire
  tests through `yanf review record` including an archived report; `tune`
  tests with dates written into the fixture files for age, idle, chances and
  each flag; `learn` action and `learn close` tests; a byte-comparison test
  that the read commands write nothing.
- Hook tests (`tests/test_hooks.py`, `tests/test_chat_approvals.py`) gain
  rows for the two `gate approve learning/…` forms and for an Edit adding
  `approved_by` to a learning file, run against `hooks.py` as it is.
- One test with a real git branch for the changed-file match, within the
  existing subprocess allowance.
- **Shared files.** `yanf review record` (`cli.py`), the `verify` entry in
  `schemas.py`, the `yanf-sdlc:verify` skill and `practice-review` are also
  changed by prd/extend-role-overlays, prd/role-proposals and
  prd/variants-contracts. A task of this epic that touches one of them is
  not built in parallel with another epic's task that touches the same
  file; the later one rebases on the earlier. The order of
  `yanf review record`'s refusals is the one prd/extend-role-overlays
  defines (`bad-learning` after usage errors).
- Skills and docs are checked by the reviewer; `claude plugin validate`
  runs in `yanf check`.
- `schemas.py`, `gates.py`, `lifecycle.py`, `yanf.toml` and the template are
  under the high-impact rule: those tasks need the owner's plan approval and
  the `harness-engineer` in verify.
- One owner's check (the last criterion), after release, since the factory
  runs the released engine (§11.1).
- A stranger is kept out by R2: only text a person approved, unchanged since
  that approval, is handed to an agent; agents cannot run the approval
  command or write the approval fields.

## Out of Scope

- Hook rules in `yanf tune` (deny and ask counts): counting them means the
  hook writes to the log on every denial, a `hooks.py` change on its hot
  path, for rules no project can remove without a release.
- A `no-match` flag (a rule or learning whose path globs match no file in
  the project): it needs a file walk with its own limits; cut to keep the
  epic at 8 tasks. `stale` meets the milestone.
- Skills, charters and `CLAUDE.md` text as `tune` rows: prose has no fire
  signal; prd/fixture-compare is the tool for it.
- Running fixtures with and without a rule (§10): prd/fixture-compare.
- The `learning` proposal kind and an applier for it (Q1); a proposal to
  retire a stale learning (the person runs the `remove` command instead).
- A tracker route for proposed learnings (a labelled issue or comment that
  `yanf inbox` reads), so a scheduled PM session that never commits could
  propose one.
- Detecting clusters for new roles: prd/role-proposals.
- `[[risk.likelihood_rule]]`: `risk.py` does not read it today.
- Impact-rule fires from the actual diff at verify: not recorded anywhere
  today; scope overlap is used.
- Fires for learnings that apply only to `intake`, `define` or `plan`:
  nothing reviews those stages against a learning, so they have `chances: 0`
  and are never flagged.
- Delivering learnings to the `intake`, `define`, `plan` and `ship` skills:
  `yanf learn for` accepts those stages; wiring those skills is a follow-up.
- A candidate count in `yanf report digest` or `yanf inbox`.
- Project-defined artifact schemas in `.yanf/schemas/` (§5).
- Editing or deleting an impact rule from the command line: a person edits
  `yanf.toml`.

## Open Questions

None.
