---
name: variants-contracts
title: "Contracts: edge tests that outlive rewrites, required at medium risk and above"
status: approved
created: 2026-12-08T17:34:28Z
updated: 2026-12-08T19:40:57Z
approved_by: Grant McNaught
approved_at: 2026-12-08T19:40:57Z
approved_via: chat
approved_quote: approve all 13 PRDs
---

# PRD: Contracts: edge tests that outlive rewrites, required at medium risk and above

## Summary

Contracts, from M5 (design §12), for the owner of a YANF project and the
agents that plan, build and verify in it. This PRD ships a `contract`
artifact (`.yanf/contracts/<name>.md`, §5) that names the edge tests a
project must keep and the checks that run them; `yanf check --task T
--contracts`; contract checks required for a PASS at medium risk and above
(§8.1); and an engine check that a task's diff does not touch a contract's
test files unless the task declared the change and a person approved it. An
agent may create and activate a contract; only a person retires one.
Variants and the `decision` artifact are not here: they are
prd/variants-decisions. Why now: nine epics have each written their contract
as prose by hand, the implementer and reviewer charters already promise
"contract tests are never changed" with nothing behind it, and the engine
treats medium and low risk identically. Depends on prd/extend-role-overlays
for two interfaces: the shared changed-files helper (R5; whichever epic
lands first adds it) and the refusal precedence of `yanf review record`
(R8). Offered to siblings as an interface: `yanf new contract`, the
`contract` artifact and the `[feedback.suites.contracts]` table
(prd/fixture-compare can register the fixtures as YANF's own contracts,
§11.1); prd/pm-schedule's allowlist should omit `yanf contract retire`.
Planned size: 8 tasks (see Verification Plan).

## Problem

- **There is no contract artifact.** `schemas.SCHEMAS` has `intake`, `prd`,
  `epic`, `task` and `verify`; `Repo.scan` and `Repo.path_for`
  (`artifacts.py`) load only those; `.yanf/contracts/` does not exist. §5
  and `docs/habits.md` (habit 6) describe one.
- **Contracts are prose, retyped per epic.** The epic template has a
  `## Contracts` section of free text (`schemas.TEMPLATES["epic"]`; the epic
  schema has no `review_sections`, so it may be empty). Five of this
  repository's nine epics restate that `tests/test_hooks.py` is unchanged
  and passes (forge-open-fixes, guardrails-push-verify, m3-followups,
  m3-trackers-forges, restack-native-merge). Nothing carries a contract from
  one epic to the next: the architect must remember it.
- **"Never change a contract test" is words only.** The implementer charter
  (`plugins/yanf-sdlc/agents/implementer.md`, "Never: change or delete
  contract tests") and `practice-review` item 5 ("the epic's contract tests
  are untouched and passing") have no machine-readable list of which files
  those are. `hooks._edit` checks a worktree edit against the task's `scope`
  only; `lifecycle._preconditions` checks impact floors on the diff, not
  contract files. A builder whose scope includes a contract test file can
  edit it and reach a pull request if the reviewer misses it.
- **Medium risk changes nothing.** §8.1 gives the medium tier "+ contract
  tests". In the engine the only consumer of a tier is `tier == "high"`
  (plan approval: `lifecycle._preconditions`, `gates.check`, `inbox.items`,
  `lifecycle.next_actions`). `[risk.tier.*]` is not read by `risk.py`.
- **The verify report has no contract results.** §5 lists them; the `verify`
  schema has `task`, `result`, `created`, `commit`.
- **Check evidence does not say which suite it is for.** `cmd_check` saves
  every `--task` run to `check.json` whatever `--suite` was given, and
  `yanf review record` and the `in-verify` precondition read only `ok` and
  `head`. `practice-qa` tells the QA step to run
  `yanf check --task T-NNN --suite qa`, which replaces the default suite's
  evidence; a passing named suite then stands in for the default one. Filed
  as intake I-040. Adding a contracts suite makes it more likely, and R6
  closes it.

Apart from I-040 there is no ticket; the evidence is the code and artifacts
named above and the M5 row of §12 (intake I-003).

## Users

- **The project owner.** Sees which contracts exist (`yanf contract list`),
  approves a task that is planned to change one (the existing plan-approval
  gate), and is the only one who can retire a contract. Adds or removes the
  command lines in `yanf.toml` (agents' edits to it already ask).
- **The architect role.** Creates contracts (`yanf new contract`), activates
  them, and declares on a task which contracts it may change. Cannot retire
  a contract or remove a path or check from an active one.
- **Builder roles (implementer, skill-author).** Get the active contracts in
  `yanf start`'s output. A change to a file an active contract covers cannot
  get a PASS or a pull request unless their task declares that contract and
  a person approved it.
- **The reviewer and qa roles.** Run `yanf check --task T --contracts` and
  cannot record a PASS for a medium- or high-risk task without it passing.
- **Any agent, including the main conversation.** Can add to a contract;
  can never run `yanf contract retire`, approve a plan, or hand-edit the
  approval fields.
- **Someone without write access to the repository.** Reaches none of this:
  contracts are files in the control checkout and nothing here reads from or
  writes to a host.

## Requirements

**R1. The `contract` artifact.** Path `.yanf/contracts/<name>.md`, ref
`contract/<name>` (`contract:<name>` and `contracts/<name>` normalise to it),
name kebab-case. Frontmatter: `name`, `title`, `status`, `created`,
`updated` (required); `paths` (list of repo-relative globs: the test files
that make up the contract, matched with `util.glob_match` as `scope` is);
`checks` (list of check names in `[feedback.suites.contracts]`, R4);
`retired_by`, `retired_at`, `retired_why` (set by R9 only). Sections:
`Promise` (what behaviour at the system's edge must keep holding) and
`Tests` (what each test file proves). Statuses and transitions: `draft` →
`active`; `active` → `retired`; `retired` → `active`. A contract is created
`draft`. The schema lives in `schemas.py`; `Repo.scan`, `path_for` and
`normalize_ref` learn the type.

**R2. Creating, activating, listing.**
- `yanf new contract <name> --title "…" [--path <glob>]… [--check <name>]…`
  creates a draft. An existing name exits 2 `exists`.
- An agent may activate a contract; only a person retires one (R9). This
  follows §3.1 (the architect produces contract artifacts) and §8 (anyone
  may raise a requirement, only a person lowers one).
  `yanf advance contract/<name> active` is open to anyone. It is refused
  (`invalid`) unless the contract has at least
  one path, at least one check, non-empty `Promise` and `Tests` sections,
  and passes R3. `retired` → `active` clears the three `retired_*` fields.
- `yanf advance contract/<name> retired` always exits 1 `gated`, with a
  message naming `yanf contract retire <name>` (R9). `schemas.GATED` gains
  `"contract": {"retired"}`.
- `yanf contract list [--json]` returns every contract: `ref`, `title`,
  `status`, `paths`, `checks`, `missing_checks` (names not in the suite).
  `contract` is registered in `cli.COMMANDS` and `components.KNOWN_SCRIPTS`.
- `yanf show contract/<name>` works as for any artifact.

**R3. Validation (`yanf validate`).**
- `bad-path` (error): a `paths` entry that is empty, absolute, contains a
  `..` segment, or lies under `.yanf/`.
- `contract-empty` (error): an active contract with no paths or no checks.
- `contract-check-missing` (error): an active contract names a check that
  `[feedback.suites.contracts]` does not define. The message prints the
  line a person adds to `yanf.toml`.
- `contract-no-files` (warning): an active contract's glob matches no file
  in the control checkout.
- `contract-broad` (warning): an active contract's `paths` together match
  more than half of the files git tracks in the control checkout. Skipped
  outside a git project.
- `contract-retired-unlogged` (error): a contract is `retired` and the audit
  log has no `contract-retire` entry for it after its last activation.
- `contract-deactivated-unlogged` (error): the audit log has an activation
  (`advance` to `active`) for the contract, no later `contract-retire`
  entry, and the file says `draft`.
- `contract-missing` (error, reported on the repository): the audit log has
  a `new` entry for `contract/<name>`, no later `contract-retire` entry, and
  the file is gone. A person who wants a contract's file deleted retires it
  first.
- `dangling-ref` (error): a task's `changes_contracts` (R7) names a contract
  that does not exist; an epic's `## Contracts` section contains a
  `contract/<name>` token that does not exist.

**R4. The commands live in `yanf.toml`.** A contract's `checks` name keys
of `[feedback.suites.contracts]`; the command text is only there. This keeps
two existing properties: `yanf check` runs the control checkout's
`[feedback]`, so a task branch can't change the checks it is judged by, and
an agent's edit to `yanf.toml` asks a person (`hooks._edit`). The engine
never runs a command read from a contract file. (Q1.)

**R5. `yanf check --task T-NNN --contracts`.**
- Runs the default suite, then each check named by an active contract, once
  each, in `yanf.toml` order, in the same directory (the task's worktree).
  `--contracts` without `--task`, or with `--suite` or `--only`, exits 2
  `usage`. `[feedback] timeout_seconds` applies per check as today.
- Gets the task's changed files from the shared helper specified in
  prd/extend-role-overlays (`git diff --name-only <base>...<branch>` in the
  control checkout, `base` from `lifecycle.stack_base`, so it needs no
  worktree; it falls back to the task's `scope` only when the branch is
  missing) and matches them against each active contract's `paths`. There
  is one implementation: whichever epic lands first adds the helper, the
  other uses it. On the scope fallback, a scope glob that overlaps a
  contract's `paths` (`risk.globs_overlap`) counts as a change to it.
- `check.json` gains `contracts`: `{ok, ran: [contract names], checks:
  [rows as today], total_seconds, changed: [{contract, files}], undeclared:
  [contract names]}`. `undeclared` is each contract with a changed file that
  the task does not both list in `changes_contracts` and hold approval for
  (R7). `contracts.ok` is true when every contract check passed and
  `undeclared` is empty. The report's top-level `ok` is the default suite's
  result and `contracts.ok`; exit 1 when it is false. `over_budget` is
  computed from the default suite only.
- With no active contract: `contracts` is `{ok: true, ran: [], checks: [],
  changed: [], undeclared: []}`. Outside a git project: `changed` is null
  and never a failure.

**R6. Evidence names its suite.** `check.json` is written only by a
default-suite `--task` run (with or without `--contracts`). A `--task` run
of a named suite saves to `check-<suite>.json` beside it. The `in-verify`
precondition and `yanf review record --verdict PASS` require the evidence's
`suite` to be `default` (`not-checked` otherwise).

**R7. A task changes a contract only when planned and approved.**
- The task schema gains the list `changes_contracts` (contract names), set
  with `yanf new task … --changes-contract <name>` (repeatable) or by
  editing the task, and two fields written only by `yanf gate approve`:
  `plan_approved_contracts` (list) and `plan_approved_tier` (`low`,
  `medium`, `high`, or empty for an unrated task).
- A task with a non-empty `changes_contracts` needs plan approval whatever
  its tier. `yanf gate approve T-NNN` is accepted for it (no
  `not-required`), in status `open` or `in-verify` as today. Every plan
  approval records `plan_approved_contracts` as the task's
  `changes_contracts`, and `plan_approved_tier` as its tier
  (`risk.task_tier`), at that moment.
- The plan gate is satisfied when both hold: (a) if the task's tier is
  `high`, `plan_approved_by` is set and `plan_approved_tier` is `high`;
  (b) if `changes_contracts` is non-empty, `plan_approved_by` is set and
  every name in it is in `plan_approved_contracts`. So a task approved at
  low tier for a contract change and later raised to high is `gated` again
  and listed as `approve-plan`: an approval given below high never counts
  as the high-tier plan approval. One function answers this for
  `lifecycle._preconditions` (`open` → `in-progress`, `in-pr`),
  `gates.check`, `inbox.items` and `lifecycle.next_actions`. Chat approvals
  work for it as for any plan approval.
- A high-tier task approved before this release has no
  `plan_approved_tier` and is `gated` until a person approves it again.
  There is no exemption for a missing field (an agent could remove it).
- At `yanf review record --verdict PASS` and at `in-pr`, for every task of
  any tier in a git project with at least one active contract, the engine
  computes the changed files itself (as in R5) and exits 1
  `contract-changed` when one matches an active contract that the task has
  not declared and had approved. The message names the files, the contract,
  and the two ways out: revert the change, or add the contract to
  `changes_contracts` and have a person run `yanf gate approve T-NNN`.
  `--allow-unchecked` never skips this.

**R8. Contract checks are required at medium risk and above.**
- Contracts are *required* for a task when at least one contract is active
  and either the task's tier (`risk.task_tier`) is not `low` (an unrated
  task counts as required) or its `changes_contracts` is non-empty.
- When required, `yanf review record --verdict PASS` needs the bound
  evidence (same `check.json`, same `head`) to carry `contracts.ok: true`:
  exit 1 `contracts-not-run` when the block is absent, `contracts-failing`
  when it is false. `--allow-unchecked` does not skip this. The order of
  refusals is the one defined in prd/extend-role-overlays: `not-checked`,
  then `contracts-not-run` / `contracts-failing`, then `contract-changed`.
- The verify schema gains `contracts`: `passed` or `not-required`, written
  by `yanf review record`. It is for display (the pull request body); no
  gate reads it, because an agent can edit a verify report's frontmatter
  today. (prd/extend-role-overlays adds a hook rule denying edits to any
  frontmatter line of `.yanf/**/updates/*/verify*.md`, which also protects
  this field once it lands.)
- `in-pr`, when contracts are required now, reads `check.json` itself and
  exits 1 `contracts-not-run` unless its `suite` is `default`, its `head`
  is the report's `commit` (in a git project) and it carries
  `contracts.ok: true`. Edits to `check.json` are already denied by the
  hook. This also covers a rating raised, or a contract declared, after the
  PASS. The way back is the existing one: `in-progress`,
  `yanf check --task T --contracts`, `in-verify`, verify again.
- The requirement is fixed at these tiers in this slice; `[risk.tier.*]`
  configuration (§8.1) is not read.

**R9. Retiring is human-only.** `yanf contract retire <name> --why "…"`
moves an active contract to `retired`, writes `retired_by` (`util.actor`),
`retired_at`, `retired_why`, and logs `contract-retire`. Without `--why`:
exit 1 `needs-reason`. Not active: exit 1 `bad-state`. There is no chat
form.

**R10. Hook rules (`hooks.py`), all denials.**
- Bash: any command matching `yanf … contract retire` is denied for every
  agent and the main conversation, in the style of the `risk set --lower`
  rule.
- Edit/Write under `.yanf/contracts/` in the control checkout: denied when
  the file is `active` and the result moves it to `retired` or `draft`,
  or drops an entry from `paths` or `checks`; denied for any file when the
  result sets a `retired_*` field. Adding entries, editing sections, and
  any edit to a draft are allowed.
- The approval-field rule (`APPROVAL_LINE`, and the shell-write rule beside
  it) also covers `plan_approved_contracts` and `plan_approved_tier`.
- The evidence rule (`hooks._evidence_name`, which matches `check.json`
  only today) also denies edits to `check-*.json` (R6), by Edit/Write and
  by the shell-write rule.
- These rules fail open like every rule but the push check.
- There is no hook rule for edits to covered files in a task worktree. The
  control is R7's diff check.

**R11. Where it shows.**
- `yanf start T-NNN --json` gains `contracts`: the active contracts as
  `{ref, title, paths, checks}`, and `changes_contracts`.
- `yanf inbox`: an open task with unapproved `changes_contracts` is an
  `approve-plan` item whose `why` names the contracts; `yanf next` offers no
  build action for it.
- `yanf packet T-NNN` builds the plan-approval packet for such a task and
  adds "Contracts this task may change": each contract's title, `Promise`
  and `paths`.
- The pull request body (`packet.pr_body`) gains a Contracts line: the
  report's `contracts` value, the contracts run, and any contract the task
  changed with who approved it.

**R12. Skills and charters.**
- `practice-architecture`, `plan-epic`, architect charter: contracts are
  artifacts; the epic's `## Contracts` section lists `contract/<name>` refs
  plus any epic-only prose; a contract change is its own task with
  `--changes-contract`; a new check needs a person's `yanf.toml` line;
  `paths` lists the helpers the tests load (a `conftest.py`, fixtures,
  test doubles) as well as the test files, and stays narrow enough not to
  trip `contract-broad`.
- `build` and the implementer charter: read the contracts from
  `yanf start`'s output; a needed change to a covered file means stop and
  set the task `blocked`, because the change cannot pass verify.
- `verify`, `practice-review`, `practice-qa`, reviewer charter: step 1 is
  `yanf check --task T-NNN --contracts` when the task is not low risk or
  declares a contract change; the three new error codes and what to do.

**R13. Documentation.** `docs/cli.md`: the commands, flags, evidence
fields, validate codes and error codes above, and an example
`[feedback.suites.contracts]` table. `docs/design.md`: §5 (contract row:
`paths`, `checks`, statuses; verify row), §3.1 (contract tests are the
`contracts` suite, not `--suite qa`), §8 (plan approval also covers a
declared contract change; retiring is human-only), §8.1 (medium tier is
enforced; `[risk.tier.*]` is not yet read).

**R14. High-impact files this slice changes** (plan approval and the
`harness-engineer` in verify for each task that touches one):
`plugins/yanf/lib/yanf/schemas.py` (R1, R2, R7, R8),
`plugins/yanf/lib/yanf/lifecycle.py` (R6, R7, R8, R11),
`plugins/yanf/lib/yanf/gates.py` (R7),
`plugins/yanf/lib/yanf/hooks.py` (R10), and three agent files under
`plugins/yanf-sdlc/agents/` (R12). Not changed: `risk.py`,
`hooks/hooks.json`, `yanf.toml`, `plugins/yanf/templates/yanf.toml`,
`CLAUDE.md`. Every rule added tightens; the one widening is that
`yanf gate approve` accepts a non-high task that declares a contract
change, and `plan_approved_tier` keeps that from standing in for a
high-tier approval. `cli.py` is changed too; it becomes high-impact if
prd/pm-schedule lands first.

### Decisions

Decided by the owner on 2026-12-08, in chat ("accept the proposed defaults on all"): the
proposed default of each open question. The requirements above already
assume them.

- **Q1: Where does a contract's command text live?** Decided: in `yanf.toml` under `[feedback.suites.contracts]`; the contract artifact names the checks (R4). An agent can draft a contract, but a person adds each command line, as for every other check. Not taken: the command text in the contract file, as §5's "the commands that run them" reads literally; contracts are then self-contained, but the engine would run agent-written shell commands, so activation would need a person's approval gate and a hook rule denying agent edits to an active contract's commands.

## Acceptance Criteria

- [ ] `yanf new contract api-shape --title "…" --path "tests/e2e/**"
      --check e2e` creates `.yanf/contracts/api-shape.md` as a draft;
      `yanf show contract/api-shape --json` returns it; a second
      `new` with the same name exits 2 `exists`.
- [ ] `yanf advance contract/api-shape active` exits 1 `invalid` while the
      contract has no path, no check, an empty `Promise` or `Tests`
      section, or a check missing from `[feedback.suites.contracts]`; it
      succeeds once all are present.
- [ ] `yanf validate` reports each R3 code on a project built to trigger it
      (one test per code), and reports none of them on a project with no
      contracts.
- [ ] `yanf advance contract/api-shape retired` exits 1 `gated` and the
      message contains `yanf contract retire api-shape`.
- [ ] `yanf contract retire api-shape --why "replaced"` moves it to
      `retired`, sets the three `retired_*` fields and logs
      `contract-retire`; without `--why` it exits 1 `needs-reason`; on a
      draft it exits 1 `bad-state`.
- [ ] A contract file moved to `retired` by hand, with no log entry, makes
      `yanf validate` exit 1 with `contract-retired-unlogged`; an active
      contract's file deleted by hand gives `contract-missing`; neither
      appears after `yanf contract retire`.
- [ ] `yanf contract list --json` returns each contract with its status,
      `paths`, `checks` and `missing_checks`; the `--json` output has
      exactly `ok`, `data`, `errors`, `next`.
- [ ] `yanf check --task T --contracts` with one active contract whose
      check passes writes `check.json` with `suite: default`,
      `contracts.ok: true` and `contracts.ran: ["api-shape"]`, and exits 0.
      With the contract check failing it exits 1, top-level `ok` is false,
      and `yanf advance T in-verify` exits 1 `not-checked`.
- [ ] Two active contracts naming the same check run it once.
- [ ] A retired or draft contract's checks are not run and its paths are
      not matched.
- [ ] `--contracts` with `--suite qa`, with `--only x`, or without `--task`
      exits 2 `usage`.
- [ ] `yanf check --task T --suite qa` writes `check-qa.json` and leaves
      `check.json` unchanged; with a `check.json` whose `suite` is not
      `default`, `yanf advance T in-verify` and
      `yanf review record T --verdict PASS` exit 1 `not-checked`.
- [ ] For a task rated medium, high, or unrated, with an active contract:
      PASS exits 1 `contracts-not-run` when `check.json` has no `contracts`
      block, 1 `contracts-failing` when `contracts.ok` is false, and
      succeeds with `contracts: passed` on the report when it is true and
      bound to the branch tip.
- [ ] For a low-tier task with no `changes_contracts`, PASS succeeds
      without a `contracts` block and the report says
      `contracts: not-required`. With no active contract in the project the
      same holds at every tier.
- [ ] A low-tier task verified `not-required`, then raised to medium with
      `yanf risk set`, exits 1 `contracts-not-run` at `in-pr`.
- [ ] A medium-tier task whose `check.json` has no `contracts` block and
      whose verify report frontmatter is hand-set to `contracts: passed`
      exits 1 `contracts-not-run` at `in-pr`; so does one whose
      `check.json` has `contracts.ok: true` but a `head` other than the
      report's `commit`.
- [ ] `yanf review record T --verdict PASS --allow-unchecked` on a
      required task without `contracts.ok: true` still exits 1
      `contracts-not-run`.
- [ ] A low-tier task with `changes_contracts: [api-shape]`, approved
      (`plan_approved_tier: low`), then raised to high with
      `yanf risk set`: `in-pr` exits 1 `gated`, `yanf inbox --json` lists
      it as `approve-plan`, and after a second `yanf gate approve T`
      (`plan_approved_tier: high`) `in-pr` passes the gate.
- [ ] A high-tier task with `plan_approved_by` set and no
      `plan_approved_tier` is `gated` at `open` → `in-progress` and at
      `in-pr`.
- [ ] In a git project, a task whose branch changes `tests/e2e/a.py`
      (covered by active `api-shape`) without declaring it: `yanf check
      --task T --contracts` lists it under `contracts.changed` and
      `contracts.undeclared` and exits 1; PASS and `in-pr` exit 1
      `contract-changed` naming the file and the contract, at low tier
      too, and with `--allow-unchecked`.
- [ ] The same task with `changes_contracts: [api-shape]` and no plan
      approval: `yanf start` exits 1 `gated`; `yanf inbox --json` has an
      `approve-plan` item naming `api-shape`; `yanf next` offers no build
      for it; `yanf packet T` returns a `plan-approval` packet containing
      the contract's `Promise`.
- [ ] After `yanf gate approve T`, the task has
      `plan_approved_contracts: [api-shape]`, starts, and its change to
      `tests/e2e/a.py` passes R7 at PASS and `in-pr`. Adding a second
      contract name to `changes_contracts` afterwards makes `in-pr` exit 1
      `gated` until it is approved again.
- [ ] `yanf gate approve T` on a low-tier task with empty
      `changes_contracts` still exits 1 `not-required`.
- [ ] Hook table tests (`tests/test_hooks.py` style, through
      `hooks.handle`): `yanf contract retire x --why y` is denied for a
      subagent and for the main conversation, also behind `python3
      plugins/yanf/bin/yanf` and after `cd … &&`; `yanf contract list` is
      allowed.
- [ ] Hook: an Edit to an active contract that removes a `paths` entry,
      removes a `checks` entry, or moves it to `retired` or `draft` is
      denied; an Edit that adds a path, edits `Promise`, or changes
      anything in a draft is allowed; an Edit that sets
      `plan_approved_contracts` or `plan_approved_tier` on a task is
      denied.
- [ ] Hook: an Edit or Write to `.yanf/epics/<epic>/updates/T-001/check-qa.json`
      is denied, as one to `check.json` is today.
- [ ] With the branch missing, the changed-files helper's scope fallback
      makes a task whose `scope` overlaps `api-shape`'s `paths`, and that
      has not declared it, exit 1 `contract-changed` at PASS.
- [ ] `yanf start T --json` returns `contracts` with each active contract's
      `ref`, `paths` and `checks`.
- [ ] `yanf packet T` for a verified task includes the Contracts line with
      the report's value.
- [ ] Every existing test passes unchanged except those that assert
      `check.json` is written by a named-suite run or that PASS accepts
      non-default evidence, which R6 reverses; no id in
      `tests/baseline/test_ids.txt` is removed.
- [ ] `cli.COMMANDS` and `components.KNOWN_SCRIPTS` both contain `contract`
      (the existing sync test passes).
- [ ] The skills and charters contain each item of R12 (checked by the
      reviewer); `claude plugin validate` passes.
- [ ] `docs/cli.md` and `docs/design.md` say what R13 lists (checked by the
      reviewer).
- [ ] `yanf check` on this repository passes within its 120-second budget;
      `yanf validate` reports no new issue here (the repository has no
      contract after this epic).

## Failure Behavior

- **A contract check is missing from `yanf.toml`:** `yanf validate` errors
  (`contract-check-missing`) and `yanf check --task T --contracts` exits 1
  `no-check`, running nothing from the contracts suite; activation is
  refused. A person adds the line.
- **A contract check fails or times out:** evidence records it, `ok` is
  false, the task cannot enter `in-verify` or get a PASS. No retry.
- **Git can't produce the diff in a git project** (missing branch, git
  error, timeout): `yanf check --contracts`, PASS and `in-pr` exit 1 `git`
  or `no-branch`; they do not treat the diff as empty.
- **Not a git project:** the diff check is skipped, as the verified-commit
  binding is; contract checks still run and are still required.
- **A builder needs to change a covered file:** its charter says stop and
  set the task `blocked` with the reason (inbox). The architect adds the
  contract to `changes_contracts`, the task goes back to `open`, a person
  approves. A builder that edits the file anyway, by any route, is refused
  at PASS and `in-pr` by R7's diff check.
- **A task weakens a contract without touching its `paths`**, by changing
  a helper the tests load (a `conftest.py`, a fixture, a test double): not
  detected. Accepted residual; R12 tells the architect to list those
  helpers in `paths`, and the reviewer reads the diff.
- **A high-tier task approved before this release:** it has no
  `plan_approved_tier` and waits in the inbox as `approve-plan` until a
  person approves it again.
- **An agent retires, empties or deletes a contract by a route the hook
  can't see:** a hand-set `retired` and a deleted file fail `yanf validate`
  (R3), and so does an active contract set back to `draft`
  (`contract-deactivated-unlogged`). Removing one path or check from an
  active contract with a shell editor is not detected by the engine; it
  shows in the `.yanf/` diff of the state commit's pull request. Accepted
  residual.
- **A contract with a glob that covers too much** (`src/**`, `**`) makes
  every task that changes a file there fail R7 until it is declared and
  approved. `yanf validate` warns (`contract-broad`) past half the tracked
  files; below that nothing warns. Only a person can undo it (retire, or
  edit `paths` in their own editor).
- **A contract is activated while tasks are in flight:** it applies to any
  task not yet PASSed. A required task that PASSed when no contract was
  active has no `contracts` block in `check.json`, so `in-pr` refuses it
  (`contracts-not-run`) and it is verified again. A task whose evidence
  already has `contracts.ok: true` is not re-run against the newer
  contract's checks; R7's diff check still runs for it at `in-pr`.
- **Approval given, then `changes_contracts` grows:** the plan gate is
  unsatisfied again (R7); nothing ships until a person re-approves.
- **`check.json` unreadable or from a named suite:** `not-checked`, as an
  unreadable file is today.
- **Abuse: an agent creates and activates many contracts, or widens one.**
  The first contract cannot activate until a person has put a check in
  `[feedback.suites.contracts]`. After that, any number of contracts can
  name that check, and adding a glob (even `**`) to an active contract's
  `paths` is allowed by R10. The effect is only to add requirements: more
  tasks need a declared, approved contract change. It cannot remove a
  check or let a change through. The cost is the owner's time to retire or
  narrow them; `contract-broad` and `yanf contract list` are how it is
  seen.
- **The hook errors:** it fails open and logs to
  `.yanf/cache/hook-errors.log`; R7 and R8 are engine checks and still
  hold.

## Verification Plan

- **Automated, in-process** (`tests/helpers.py` `ProjectTest` projects, no
  network): schema and validate tests for R1–R3, one per code; command
  tests for `yanf new contract`, `yanf contract list|retire`, and the
  `--json` contract; check tests for R5 and R6 using `[feedback]` commands
  that are `true`/`false` shell one-liners; lifecycle tests for R7 and R8
  on a temp git repository with a task branch that edits a covered file;
  gate, inbox, packet and start tests for R7 and R11.
- **Automated, hook tables** through `hooks.handle` for every row of R10,
  including the existing rows unchanged.
- **Reviewer's reading** for R12 and R13, and `claude plugin validate`.
- **Guardrail review.** Tasks touching the files in R14 are high impact:
  the owner approves each plan and the `harness-engineer` reviews in
  verify. The epic's own contract (prose, since the feature isn't released
  while it is built): every existing row in `tests/test_hooks.py`,
  `tests/test_hooks_push.py`, `tests/test_hooks_gitconfig.py` and
  `tests/test_hooks_evidence.py` passes unchanged.
- **Size: 8 tasks.** (1) schema, loading, `yanf new contract`, activation
  and `GATED`; (2) validate rules of R3, `yanf contract list|retire`;
  (3) `yanf check --contracts` and R6; (4) the plan gate of R7 with inbox,
  next and packet; (5) the diff check, R8 at PASS and `in-pr`, the verify
  field, the pull request body, `yanf start` output; (6) hook rules of
  R10; (7) skills and charters; (8) docs.
- **Files shared with other epics.** `yanf review record` (`cli.py`), the
  `verify` entry in `schemas.py`, the `yanf-sdlc:verify` skill,
  `practice-review` and `principal-reviewer.md` are also changed by
  prd/extend-role-overlays, prd/role-proposals and prd/learnings-tune. A
  task here that touches one of them is not built in parallel with another
  epic's task on the same file; the later one rebases. The refusal
  precedence of `yanf review record` is defined once, in
  prd/extend-role-overlays (R8).
- **Owner's check:** none. Nothing here writes to GitHub, and the factory
  runs the released engine, so the new rules reach this repository only
  after the owner's next release.
- **Keeping a stranger out.** Nothing is read from a host. Inside the
  project, the person-only actions are `yanf contract retire` and
  `yanf gate approve`, both denied to agents by the hook, with the validate
  rules of R3 behind retirement and the stored `plan_approved_contracts`
  behind approval.

## Out of Scope

- **Variants and the `decision` artifact** (`[stage.plan.variants]`,
  variant briefs, `.yanf/epics/<name>/decisions/D-NNN.md`, the `chosen_by`
  gate; §5, §6): prd/variants-decisions.
- **A hook rule that stops a builder's edit to a covered file in its
  worktree.** R7's diff check is the control; the early stop was cut to
  keep the epic at 8 tasks.
- `[risk.tier.<tier>]` configuration, release approval, the specialist
  reviewer at medium beyond today's impact-rule `reviewer`, rollback notes
  (§8.1): not read by the engine today; separate work.
- Defining this repository's own contracts (the hook tests, the CLI output
  contract, the fixtures of §11.1). The mechanism ships; choosing them is a
  planning decision, and the fixtures belong to prd/fixture-compare.
- Scoping contracts to paths (`applies_to`): every active contract's checks
  run for every required task.
- Load tests as a separate kind; a contract's checks are any command.
- A chat form of `yanf contract retire`; a command to remove one path or
  check (a person edits the file).
- Mirroring contracts to the tracker, and contracts in
  `yanf report digest`.
- Project-defined artifact types from `.yanf/schemas/` (§5); `yanf discard`
  (§4).
- Migrating the prose `## Contracts` sections of existing epics.
- Protecting contract files from edits made in the control checkout outside
  a task (the pull request review is the control).

## Open Questions

None.
