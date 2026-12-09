---
name: guardrail-hardening
title: "Guardrail hardening: forged approvals, hook bypasses, root resolution"
status: approved
created: 2026-12-08T21:17:00Z
updated: 2026-12-08T22:45:14Z
approved_by: Grant McNaught
approved_at: 2026-12-08T22:45:14Z
intake: I-047
approved_via: chat
approved_quote: "approve prd/guardrail-hardening,"
---

# PRD: Guardrail hardening: forged approvals, hook bypasses, root resolution

## Summary

For the owner of a YANF project, who relies on two things an agent must not
be able to do: record an approval, and start a high-risk task without one.
Seven bugs found while planning M4 and M5 (I-040, I-044, I-046, I-047,
I-048, I-049, I-050) let an agent do both today, or reach a pull request
with a PASS on failing checks, with ordinary `yanf` commands or a plain
Edit. This PRD fixes them in the engine and the hooks, in two releases.
Release A: a value written to frontmatter can no longer add a field, an
approval counts only with its audit-log event, hand edits cannot change a
status, an approval, a rating, the log or `yanf.toml` around the commands,
the `blocked` route into `in-progress` is held like the `open` one, hooks
find the right project whatever the working directory is, and only a full
run of the default suite counts as a task's check evidence. Release
B: hook rules that read command words hold against the spellings the
shell accepts, and `--root` names a project exactly. Each release is
installed on the owner's machine before it counts as done. Why now: the
13 planned M4 and M5 epics add new approvals and new hook rules on top of
these, and four of their tasks (T-097, T-114, T-122, T-152) may not be
approved until this is released and installed.

## Problem

Each item names who reported it and how it was checked. "Run" means run in
a temporary project, never in this repository.

- **A value can add a frontmatter field (I-047).** `frontmatter._fmt`
  writes a value on one line without checking it for line breaks, and
  `Repo._load` reads files with newline translation, so a line feed, a
  carriage return or the pair inside a value starts a new line when the
  file is next read. Run by the profiles-maintenance reviewer and the
  discovery-profile architect: a `--why` value produced a plan-approval
  field, and an `--intake` value produced an approved PRD on which
  `yanf new epic` then succeeded. No hook rule matches those commands.
  Read from the code: `yanf role new --description` writes its value into
  an agent file's frontmatter the same way.
- **An approval is only a field.** `gates.check` and nine other places
  read the approval field and nothing else: `cli.py` (`yanf new epic`, the
  `yanf risk set` hint), `lifecycle.py` (three places), `inbox.py`,
  `packet.py`, and the `approval` readers in `trackers/markdown.py` and
  `trackers/github.py`. `gates.approve` writes a `gate-approve` event to
  `.yanf/log.jsonl`, and nothing reads it back.
- **Hand edits go around the commands.** Run by the harness engineer: the
  hook allows an Edit that changes a task's status line from `open` to
  `in-progress` or `in-pr`, which skips every check in `yanf advance`.
  Read from `hooks.py`: the approval and rating edit rules look only at
  the edit's new text, so deleting a rating line or changing part of one
  passes; the shell rule for those fields needs the field's name in the
  command text. Run for this PRD: a shell append to `.yanf/log.jsonl` is
  allowed, and so is an Edit of an approval field or of the log through
  a `.YANF/` path on macOS.
- **Hook rules miss other spellings of the same command (I-044).** The
  rules for the approval command, risk lowering, `--allow-unchecked` and
  the merge commands are regular expressions over the raw command text.
  Run for this PRD through `hooks.handle`, for a subagent and for the main
  conversation: with an option between the two command words, the
  approval command, `risk set … --lower` and `gh pr merge` are each
  allowed; so is an upper-case command name; so is a shortened option
  name for `--allow-unchecked` and for `--lower`, which the engine's
  parser accepts. The pm-proposals plan review ran three more forms (a
  variable holding the engine path followed by `;`, a backslash inside a
  word, a `.YANF/` path). Later plan reviews listed, without running them:
  a line continuation, quotes, words held in variables, `bash -c` and
  `eval`.
- **`blocked` skips the build hold (I-046).** `lifecycle._preconditions`
  checks `depends_on` and plan approval only when the task comes from
  `open`. Run by two reviewers: `open` to `blocked` to `in-progress`
  succeeds for an unapproved high-risk task and for a task with unfinished
  dependencies.
- **The hooks turn off when they cannot find the project (I-048).** Run
  by the discovery-profile reviewer: a missing `cwd` allows everything
  and logs nothing. Read from the code: `hooks.find_root_from` changes
  into the payload's directory, which raises an error that is not the
  "no project" error, so `handle` takes its fail-open path, and the error
  logger fails on the same directory. Run by the harness engineer: the
  same allow when `cwd` is unreadable, is in another project, or sits
  beside a nested `yanf.toml`; and a `yanf.toml` that is not valid TOML
  already allows everything, unlogged, because `handle` treats every
  `YanfError` as "not a project".
- **`--root` searches upward (I-049).** `config.find_root` says an
  explicit root "is used as given", but it walks the parents of the given
  path, so a path that no longer exists resolves whatever project lies
  above it. Run by the fixture-compare reviewer: a status change meant
  for a removed workspace changed the real project. `YANF_ROOT` takes the
  same path through the code, in the hook's process too.
- **`yanf check` runs the feedback commands of whichever `yanf.toml` it
  resolves (I-049).** Read from the code, not run. A planning role may
  write files under `.yanf/`, a `yanf.toml` included, and the hook asks
  only for the root's and a worktree's `yanf.toml`.
  `yanf readiness --run` runs the same commands. `yanf init --force` and
  a shell write replace the root's `yanf.toml`, risk rules included, with
  no question.
- **Part of a suite stands in for all of it (I-050, I-040).** Run by the
  variants-contracts plan reviewer: with the full suite failing,
  `yanf check --task` with `--only` naming one passing check wrote
  passing evidence, and the task went through `in-verify`, a PASS verdict
  and `in-pr`. Read from `cmd_check`, not run: a `--suite` run writes the
  same `check.json`, and neither `yanf review record` nor the `in-verify`
  precondition reads which suite it holds; `practice-qa` tells QA to run
  a named suite.
- **Evidence.** The seven intake items, the code named above, the harness
  engineer's probes, and two checks made for this PRD (a hook probe in a
  temporary project; a read-only comparison of this repository's
  approvals with its log, see R2). No user report or metric exists; no
  forged approval is known to have been made.

## Users

- **The project owner.** Approves in their own terminal or, with chat
  approvals on, by a reply the main conversation records. After this PRD
  a forged approval field does not count, and an approval with no log
  event shows as its own inbox item. The log is defense in depth: a
  script the hooks cannot read can still write a field and an event
  (Failure Behavior), and such a line shows in the pull request that
  carries it.
- **Every agent, the main conversation included.** Can still run every
  command it may run today, written out plainly. Is refused or denied
  when it tries to: add a field through a value, record an approval,
  lower a risk rating, skip checks, merge, start a held task through
  `blocked`, change a status by hand, or write the audit log or
  `yanf.toml` through the edit tools or a shell write the hook can read.
- **Planning roles** (`product-manager`, `architect`, `reviewer`, `qa`).
  As above, and denied an Edit or Write of any `yanf.toml` (Q5).
- **The architects and builders of the 13 planned epics.** They build on
  these rules; Sequencing says what their overlapping tasks keep.
- **People in their own terminal.** Hooks never see them. The engine
  changes reach them: a value with a control character is refused,
  shortened option names are refused, and `--root` must name a project.

## Requirements

Release A is R1 to R5 and R10. Release B is R6 and R7.

**R1. A value cannot add or replace a frontmatter field (I-047).**
- **Refused characters:** U+0000 to U+001F (line feed, carriage return and
  tab included), U+007F, U+0085, U+2028 and U+2029.
- **Decision: refuse, not escape (Q1).** A command given such a character
  in a value it would write to frontmatter exits 2 `bad-value`, names the
  option and not the value, and writes nothing: no file, no log event.
- **The values, from the code as it is.** Each is checked before anything
  is written:

  | Command | Option or argument | Field |
  |---|---|---|
  | `yanf new intake` | title, `--source` | `title`, `source` |
  | `yanf new prd` | `--title`, `--intake` | `title`, `intake` |
  | `yanf new epic` | `--title` | `title` |
  | `yanf new task` | title, `--risk-why`, each entry of `--scope` | `title`, `risk_why`, `scope` |
  | `yanf advance` | `--why` | `blocked_reason` |
  | `yanf risk set` | `--why` | `risk_why` |
  | the approval command | `--as`, `--quote` | the approval's name and quote fields, PRD and task |
  | `yanf tracker record` | key | `tracker_ref` |
  | `yanf role new` | `--description` | `description` in the agent file and the skill file |
  | any command that records who ran it | `YANF_ACTOR`, git `user.name` | the approval name, a verify report's `reviewer` |

  Titles are also copied into the body's heading; the same refusal covers
  that. `--description` of `yanf new intake`, `--summary`, `--finding` and
  `--guide` go to the body only and are not changed. Values already
  checked against a fixed set or an existing ref (`--impact`,
  `--likelihood`, `--role`, `--depends`, `--conflicts`, `--prd`, names)
  need no new check.
- **The writer holds it too.** `frontmatter.dump` raises `bad-value` for a
  refused character in any scalar or list entry, so a later command that
  forgets the check still cannot write one. `Artifact.save` writes only if
  parsing the text it is about to write gives back the same keys and
  values; otherwise `bad-value` and the file is unchanged.
- **Files already on disk.** `yanf validate` reports an error
  `bad-value` for a frontmatter value holding a refused character.
- **Shortened option names.** Every parser refuses them (exit 2
  `usage`), so `--allow-unchecked`, `--lower`, `--via`, `--as`, `--quote`
  and `--root` exist under one spelling each.

**R2. An approval counts only with its audit-log event (I-047).** (dropped 2026-12-08)
- `log.last_approval(config, ref)` (the name T-113 uses) returns the last
  `gate-approve` event for a ref, in line order, skipping lines that are
  not a JSON object; `None` when there is none or the log is missing.
- One function decides "approved", and every reader listed in Problem
  calls it. An artifact is approved when all of these hold:
  1. its approval field is set (and, for a PRD, its status is `approved`
     or `done`), as today;
  2. `last_approval` returns an event whose `by` equals the field;
  3. no `new` event for that ref follows it (a deleted and recreated PRD,
     or a reused task id, does not inherit the old event);
  4. for a PRD, no `advance` event of that ref to `draft` follows it.
- This covers the PRD approval and the plan approval, which are all the
  approval fields `gates.py` has. An approval added by a later PRD uses
  the same function.
- `yanf gate check` returns `approved: false` and
  `reason: "no-log-event"` when only clause 1 holds. `yanf next`,
  `yanf start`, `yanf advance`, `yanf new epic`, `yanf forge open` and
  `yanf packet` treat it as not approved.
- **It is shown as what it is.** `yanf inbox` lists such an artifact as
  an `approval-not-logged` item ("the file says approved; the log has no
  record"), never as an ordinary `approve-plan` or PRD approval item.
  `yanf validate` reports `approval-not-logged` as an error for an open
  artifact and as a warning for a closed one (a PRD that is `done` or
  `archived`, a task that is `done` or `discarded`), so one bad log merge
  does not fail every `yanf check`.
- A missing or unreadable log means no approval counts. The log is read
  at most once per command.
- **Only the approval command writes a `gate-approve` event.** No other
  command takes an event name from its input.
- **Log merges.** `yanf init` writes `.yanf/.gitattributes` with
  `log.jsonl merge=union`, and this repository gets the same file, so two
  branches' log lines both survive a merge.
- **Existing approvals.** Observed in this repository on 2026-12-08: 54
  artifacts carry an approval (PRDs and task plans), and each has a
  `gate-approve` event with the same `by` and the same time; none was
  reopened or recreated after it. Nothing here needs re-recording.
- **Re-recording, where an event is missing.** Nothing is approved by
  default. A person runs the approval command with `--rerecord`:
  - terminal only: `--rerecord` with `--via chat` exits 2 `usage`, and
    the hook denies `--rerecord` to every caller, the main conversation
    included, whatever `chat_approvals` says;
  - only when the field is set and the log clauses fail; otherwise exit 1
    `nothing-to-rerecord`;
  - only in statuses that follow an approval: a PRD in `approved` or
    `done`; a task in `in-progress`, `blocked`, `in-verify`, `in-pr` or
    `done`. A task still `open` or a PRD in `in-review` is approved the
    ordinary way;
  - it sets the field to the person running it and the time now, and
    logs `gate-approve` with `rerecorded: true`.
  Without `--rerecord` the approval command behaves as today.

**R3. Hand edits cannot go around the commands.** (narrowed 2026-12-08 to
E2 and B11; the other changes dropped)

The existing edit and shell-write rules, from `hooks.py`, with what
changes. "Edit" means Edit, Write, MultiEdit and NotebookEdit.

| Id | Rule | Decision | Change |
|---|---|---|---|
| E1 | Edit of a git config file | deny | none |
| E2 | Edit of `yanf.toml` | ask | any `yanf.toml` under the project (Q5) |
| E3 | Edit under a task worktree's `.yanf/` | deny | path case |
| E4 | planning role edits code in a worktree | deny | path case |
| E5 | Edit outside the task's scope | ask | none |
| E6 | Edit of the audit log | deny | path case |
| E7 | Edit of `check.json` or a verify report's `commit:` | deny | path case |
| E8 | Edit that adds an approval field or the approved status | deny | compares the file before and after |
| E9 | Edit that lowers a rating | deny | compares the file before and after |
| E10 | planning role edits outside `.yanf/` | deny | path case |
| E11 | builder edits the control checkout | deny | path case |
| E12 | new: Edit that changes an artifact's status | deny | new |
| B6 | shell write of approval or rating fields in a command naming `.yanf` | deny | by write target |
| B7 | shell write of verify evidence | deny | path case |
| B10 | new: shell write to the audit log | deny | new |
| B11 | new: shell write to `yanf.toml`, and `yanf init --force` | deny | new |

- **E12.** An Edit under `.yanf/` that changes the frontmatter status of
  an existing intake item, PRD, epic or task is denied, with a reason
  naming `yanf advance`. A Write that creates one of those files is
  denied unless its status is the type's first (`new`, `draft`, `open`).
- **E8 and E9 compare before and after.** The file's frontmatter is
  computed with the edit applied, as `_changes_commit` already does for
  `commit:`. Denied: an approval field, the approved status or a
  re-recorded marker that is present after and was not before; and
  `impact`, `likelihood` or `risk` lower after than before, or removed.
  An edit whose old text is not in the file is judged on its own old and
  new text.
- **B6, B10 and B11 look at what is written, not at the words.** The
  command's write targets come from `_redirect_targets` and
  `_writer_targets` (redirects, `tee`, `sed -i`, `cp`, `mv`, `dd` and the
  others those cover). B10 denies a target that is `.yanf/log.jsonl`;
  B11 a target that is a `yanf.toml` under the project; B6 a target that
  is an intake, PRD, epic or task file under `.yanf/`. A target the shell
  builds, in a command that names `.yanf` in any case, is denied. Reading
  the log with stderr redirected elsewhere is allowed.
- **B11, `yanf init --force`.** Denied to every agent: it replaces
  `yanf.toml`, the risk rules included.
- **Path case.** On a case-insensitive volume every rule marked "path
  case", and E2, E8, E9, E12, B6, B10 and B11, give the same decision for
  a path spelled in another case (`.YANF/`, `YANF.TOML`): paths are
  compared without regard to case, or by file identity. On a
  case-sensitive volume a different case is a different file.
- **Tests.** One denied row per rule, for a subagent and for the main
  conversation, by absolute and relative path and, on a case-insensitive
  volume, in another case; allowed rows for an Edit of an artifact's
  body, a rating raised, and `cat .yanf/log.jsonl 2>/dev/null`.

**R4. `blocked` is held like `open` (I-046).** (dropped 2026-12-08)
- `blocked` to `in-progress` checks `depends_on` (`blocked-by-deps`) and,
  for a high-risk task, plan approval by R2's function (`gated`), exactly
  as `open` to `in-progress` does.
- The `gated` refusal from `blocked`, and the inbox's `blocked` item for
  such a task, name `yanf advance T-NNN open` as the way back; approving
  a blocked task stays `too-late`.
- Every transition into `in-progress` and `in-pr` in `schemas.py`,
  checked for the same gap:

  | Transition | Today | After |
  |---|---|---|
  | `open` to `in-progress` | held: dependencies, plan approval (`yanf start` also checks conflicts) | same, through R2 |
  | `blocked` to `in-progress` | not held | held: dependencies, plan approval |
  | `in-verify` to `in-progress` | not held | not held, by design |
  | `in-pr` to `in-progress` | not held | not held, by design |
  | `in-verify` to `in-pr` | held: impact floor, plan approval, PASS report, verified commit | same, through R2 |

  The two rows left open are rework of a task that already passed the
  build hold: a FAIL verdict uses the first, and design §8.1 holds a task
  whose risk rose during the build at `in-pr`. No other transition
  reaches either status. E12 closes the same moves made by hand.

**R5. Hooks find the project, or say they cannot (I-048).**
- **Edits are resolved from the file.** For edit tools the project is
  found from the edited file's path, always, taking the outermost
  directory above it that holds `yanf.toml` (a nested `yanf.toml` never
  becomes the project; a task worktree still redirects to its control
  checkout). `cwd` is used only to complete a relative path (Q4).
- **Bash is resolved from `cwd`, when it can be entered.** When `cwd` is
  missing, is not a directory or cannot be read, the hook tries
  `CLAUDE_PROJECT_DIR`, then the nearest existing parent of `cwd`, and
  takes the outermost project above the first that works. An external
  worktree's parent may be outside any project, which is why the
  environment variable comes first.
- The hook path never depends on the hook process's own working
  directory: with that directory deleted, decisions are unchanged.
- Each use of a fallback appends one line to the resolved project's
  `.yanf/cache/hook-errors.log`: time, event, tool, the directory given
  and the directory used.
- With nothing usable (no `cwd`, no `CLAUDE_PROJECT_DIR`, no process
  directory), a Bash or Edit call is answered `ask`. `subagent-stop`
  follows the same resolution.
- **The hooks ignore `YANF_ROOT`.** An empty value means unset,
  everywhere in the engine.
- **A project whose `yanf.toml` cannot be loaded is still a project
  (Q6).** `bad-config` no longer reads as "not a project": Edits inside
  that project and Bash calls are answered `ask`, with a reason that
  names the error and says `yanf.toml` must be fixed, and one line is
  logged. The push check keeps its own rule: it denies a push when it
  cannot read the base branch.
  Only "no `yanf.toml` above this path" means nothing to enforce.
- These cases are handled, not raised: none writes a traceback. The
  fail-open contract of `yanf hook` for internal errors is unchanged, and
  the push check still fails closed.
- **Monitor is covered (amendment, release A).** `hooks/hooks.json`
  gains a second PreToolUse entry whose matcher is `Monitor`; today's
  entry is unchanged, byte for byte. The handler applies every Bash rule
  (R3's shell-write rules, R6's command rules, the push and git-config
  rules) to a Monitor call's command, with the same project resolution.
  A Monitor call with no command gets no decision. Documented, not
  tested: Claude Code's hooks documentation says that from version
  2.1.314 a `Bash` matcher receives Monitor's shell commands as Bash
  calls, and a matcher that names Monitor receives them as Monitor
  calls (this machine runs 2.1.340). The second entry covers versions
  where the `Bash` matcher does not receive them; adding the name to
  today's entry would change what that entry receives. The owner's
  check after release A is the proof on the installed version.

**R6. Hook command rules hold against other spellings (I-044).** (narrowed
2026-12-08 to B4, B5, B8, B9 and the version in each reason; B1, B2, B3
and the chat form dropped)

The command rules, from `hooks.py` as it is:

| Id | Rule |
|---|---|
| B1 | the approval command (with the chat form allowed to the main conversation when chat approvals are on) |
| B2 | `yanf risk set` with `--lower` |
| B3 | `--allow-unchecked` on `yanf advance` and `yanf review record` |
| B4 | `gh pr merge`, `gh stack merge`, `glab mr merge` |
| B5 | a merge through `gh api` (REST and GraphQL) or `glab api` |
| B8 | the push rule (one allowed form) |
| B9 | git config writes and overrides |

The forms, described as the intake items do:

| Id | Form |
|---|---|
| F1 | an option, with or without a value, before or between the command words (`--json`, `--root <dir>`) |
| F2 | the engine's path held in a variable assigned in the same command, then `;` and the command through it |
| F3 | a backslash inside a command word or option name |
| F4 | quotes around or inside a command word or option name |
| F5 | a line continuation between the words |
| F6 | a command word or protected option held in a variable or produced by a substitution |
| F7 | the command inside the text given to `bash -c`, `sh -c` or `eval` |
| F8 | an upper-case or mixed-case command name |
| F10 | a shortened option name (found while reading; not in an intake item) |
| F11 | words the shell supplies another way: `xargs`, a function passing `"$@"`, a here-document fed to a shell, a glob or brace, ANSI-C quoting |

(F9, path case, is R3's.)

What must hold:
- **B1 to B5** are denied in each of F1 to F8 and F11, and B2 and B3 in
  F10 as well. They are matched on the command with line continuations,
  quotes and backslashes removed and case folded, with options allowed
  between the words, and without requiring the engine's name in the same
  segment.
- **F10 needs the command.** A shortened option is matched only in a
  command that also has `advance` or `review` (for `--allow-unchecked`)
  or `risk` and `set` (for `--lower`), so `git add --all` is not touched.
- **Where the text cannot decide (F6, F11, and F7 with built text): deny,
  narrowly (Q2).** A command is denied when it runs the engine and (a)
  the subcommand or action word is built by the shell, or (b) the
  invocation is `gate` (other than `gate check`), `risk set`, `advance`
  or `review record` and a word of it is built by the shell. Allowed in
  (b): a built value that is one double-quoted word directly after
  `--why`, `--summary`, `--finding` or `--guide`. `yanf gate check`,
  `yanf risk assess` and every other subcommand may take built
  arguments. A variable assigned a literal in the same command is read
  as that literal first. The reason tells the agent to write the command
  out. No such case allows.
- **The chat form** (B1's exception) is allowed only as one simple
  command whose command words and option names are literal and
  unquoted. The values of `--as` and `--quote` may be quoted, and must be
  literal text.
- **B8 and B9** (prd/guardrails-push-verify) get a row per form F1 to F8.
  Read from the code, they are expected to be denied already. A row that
  is not denied is fixed here. The residuals accepted on 2026-12-03
  (I-016) stay accepted; this adds no new push rule.
- **Every deny and ask reason ends with the hook's version**
  (`yanf <version>`), so a session shows which release it loaded.
- **Tests.** One denied row per rule per form that applies to it, in
  table tests against `hooks.handle`, for a subagent and for the main
  conversation; plus allowed rows: `yanf gate check`,
  `yanf advance T-001 in-progress`, `yanf risk set` raising,
  `yanf risk assess "$t"`, `gh pr view`, `yanf show "$ref"`,
  `yanf review record T-001 --verdict FAIL --summary "$s"`,
  `git add --all`, and a chat approval with a quoted `--quote`.
- **Accepted false denials.** A command that only mentions the protected
  words (a search, a commit message) is denied, as the merge rule already
  does; the reason says to use the Grep tool or a message file.
- **Not caught, stated:** an interpreter that calls the engine with an
  argument list built in its own code, and a script file. Same class as
  I-016.

**R7. `--root` names a project exactly (I-049).** (dropped 2026-12-08)
- An explicit root, from `--root` or a non-empty `YANF_ROOT`, must be an
  existing directory that itself holds `yanf.toml`. Anything else exits 2
  `no-config` naming the path given. No upward search and no worktree
  redirect apply to an explicit root. `yanf init` keeps its own meaning
  of `--root`.
- **No hook rule for `--root` (Q3).** A rule on the option adds nothing
  over changing directory and would deny experiments in a temporary
  project. The control for the nested-config route is E2 and B11 (a
  nested `yanf.toml` cannot be written without a question) and, in a
  session limited to `yanf`, T-118's allowlist.
- **Limit, stated so nobody relies on more.** A session with an
  unrestricted Bash tool can run commands directly; nothing here stops
  that or is meant to.

**R8. Documentation.** `docs/cli.md`: the hook table and "When a hook
fails" (R3, R5, R6), `--root` and `YANF_ROOT` (R7), `bad-value` (R1),
`gate check`'s `reason`, `--rerecord` and the new inbox kind (R2), the
status table's `blocked` row (R4), and under "Releasing" the commands
that reinstall an earlier tag. `docs/design.md` §8: the PRD approval and
risk rows say an approval is the field plus its log event; the list of
what fails open is unchanged. `CLAUDE.md` is not edited.

**R9. Two releases, each installed; rollback; canary.**
- **Release A:** R1 to R5, R10 and their documentation. **Release B:** R6, R7
  and theirs. R6 is the change likeliest to need rolling back, and
  rolling back B alone leaves I-047, I-046 and I-048 closed.
- Each is a version-bump pull request: the version in both `plugin.json`
  files and `__init__.py`, and a `CHANGELOG.md` section. The owner merges
  it; CI tags it. No agent tags or merges.
- On the owner's machine after each: `claude plugin marketplace update
  yanf`, `claude plugin update yanf@yanf`, `claude plugin update
  yanf-sdlc@yanf`, then running sessions are restarted.
- **Canary.** `yanf --version` shows what is installed, not what a
  running session loaded. The owner's check reads the version from a
  deny reason in the restarted session.
- **Rollback.** Reinstall the previous tag with the commands R8
  documents, and restart sessions. The plugin is never disabled as a
  rollback: that removes every hook. Events written by `--rerecord` are
  ordinary log lines to an older engine.
- **Limit.** Engine rules (R1, R2, R4, R7, R10) bind only the engine that
  runs. Until a release is installed, an agent's `yanf` is the cached
  0.4.0 engine, and a task worktree holds its own copy of the code; the
  hook rules of R3 are what stop an agent meanwhile, which is why they
  are built first.

**R10. Only a full default-suite run is task evidence (I-050, I-040).**
(dropped 2026-12-08)
- **What writes `check.json`.** `yanf check --task T` writes or replaces
  `updates/T/check.json` only when it ran every check of the `default`
  suite. A run with `--only` writes no evidence file, whatever the suite:
  it runs the checks, reports on them, and its result says
  `saved_to: null` with a `next` line saying why. A `--task` run of a
  named suite writes `check-<suite>.json` beside it (characters other
  than letters, digits, `-` and `_` in the name become `-`) and leaves
  `check.json` alone. These are T-139's file names.
- **Evidence names what ran.** `check.json` keeps `suite` and the list of
  checks it already has.
- **What counts.** Evidence is accepted only when its `suite` is
  `default` and the names of its checks are exactly the checks the
  `default` suite has in `yanf.toml` now. Otherwise the refusal is
  `not-checked`, naming what is missing. This applies to:
  - `yanf advance … in-verify` (with `ok` and the time check, as today);
  - a PASS from `yanf review record` (with the commit binding, as today);
  - `yanf advance … in-pr` and `yanf forge open`, new: in a git project
    the evidence must also have `ok` true, `clean` true and `head` equal
    to the verify report's `commit`, which `in-pr` already requires at
    the branch tip. Without git, `suite`, names and `ok` are required.
- `--allow-unchecked` skips these as it skips the rest of `not-checked`;
  a PASS recorded that way has `unchecked: true`, and `in-pr` does not
  ask for evidence the person waived. The hook still denies the option
  to agents (B3).
- **Existing files.** A `check.json` written by a full default run before
  this change has `suite: default` and every check's name, so it still
  verifies. One written by an `--only` run fails the names clause, and
  one written by a named suite fails the `suite` clause; the task is
  checked again. A file with no `suite` key is `not-checked`.
- The hook's evidence rules (B7, E7) cover `check-<suite>.json` as they
  cover `check.json`.

**High-impact files this slice changes** (plan approval by the owner and
`harness-engineer` review for each task touching them): `hooks.py` (R3,
R5, R6), `gates.py` (R2), `lifecycle.py` (R2, R4, R10). Medium-impact:
`frontmatter.py`, `cli.py`, `check.py`, `config.py`, `log.py`, `validate.py`,
`inbox.py`, `packet.py`, `roles.py`, `trackers/markdown.py`,
`trackers/github.py`. Also high impact: `hooks/hooks.json`, where
release A adds a second PreToolUse entry for `Monitor` so that every
Bash rule applies to a Monitor call's command (R5); today's entry and
everything else in that file are unchanged. Not changed: `schemas.py`, `risk.py`, `yanf.toml`, the
template, any agent file, `CLAUDE.md`.

### Sequencing

- This PRD is planned and built before any task of the 13 planned M4 and
  M5 epics under `.yanf/epics/`: one per M4 or M5 PRD in `.yanf/prds/`,
  whether its epic exists yet or not.
- **One exemption:** T-145 (variants-decisions; worktree removal, I-051;
  medium risk, no dependencies) may be built before this PRD.
- T-097, T-114, T-122 and T-152 are approved by the owner only after
  release B is installed and sessions are restarted.
- Within release A, the task for R3 is built and merged before the task
  for R2: R2 makes the log the thing to forge, and the checkout's engine
  changes at merge.
- Four planned tasks carry fallback fixes for the same bugs. Each keeps
  its tests, and its code change for that part becomes nil:
  - T-064 (proposal rules): its spelling rows stay; the matching it
    describes is R6's.
  - T-113: its `blocked` hold, its `log.last_approval` and its value
    tests stay; R4, R2 and R1 supply the code. Its value tests accept a
    refusal or a repaired file, so they pass with Q1's default.
  - T-139 (variants-contracts): its evidence tests stay (a named suite
    saves to `check-<suite>.json`, `--only` saves nothing, `in-verify`
    and a PASS need `suite: default`); R10 supplies the code. Its
    `--contracts` work is untouched.
  - T-118: its denial of `--root`, `--cwd` and `YANF_ROOT` in the
    scheduled session's settings stays; R7 supplies the engine side.
- No planned task is edited by this PRD. If a planned task's test
  disagrees with a requirement here, the architect of that epic revises
  the task when it is next planned.

### Constraints

- Python 3.11+, standard library only. Scripts call no model.
- `yanf hook` keeps its protocol: hook JSON on stdout, exit 0, internal
  errors fail open and are logged; the push check fails closed.
- No experiment runs against this repository's `.yanf/`: tests and probes
  use a temporary project.
- Test rows hold command text the installed hook denies in a shell
  command. Builders write them with the Edit tool and run them
  in-process.
- `yanf check` stays within its 120-second budget, with no new subprocess
  allowance entry.

### Task estimate

Nine tasks; all high impact except tasks 1 and 8.

Release A:
1. Values and option names: R1 (`frontmatter.py`, `cli.py`, `roles.py`).
2. Edit and shell-write rules: R3 (`hooks.py`). Before task 4.
3. Project resolution in hooks: R5 (`hooks.py`, `config.py`).
4. Approvals need their event, and the `blocked` hold: R2, R4
   (`gates.py`, `log.py`, `lifecycle.py`, `inbox.py` and the readers).
5. Check evidence: R10 (`check.py`, `cli.py`, `lifecycle.py`, and the
   evidence names in `hooks.py`). After tasks 3 and 4.
6. Documentation and release A (R8, R9).

Release B:
7. Command rules: R6 (`hooks.py`).
8. Roots: R7 (`config.py`).
9. Documentation and release B.

Release A is six tasks, release B three. Tasks 2, 3, 5 and 7 edit
`hooks.py`, and tasks 4 and 5 `lifecycle.py`; those run one at a time.
Folding task 3 into task 2 gives eight.

### Decisions

Decided by the owner on 2026-12-08, in chat ("add I-050 and I-040, accept
defaults except Q6: ask"): the proposed default of Q1 to Q5, the
alternative for Q6, and the added scope. The requirements above already
assume them.

- **Scope: are I-050 and I-040 part of this PRD?** Decided: yes, as R10, in release A. Not taken: leave both to T-139 in epic/variants-contracts, which is planned after this PRD.
- **Q1: Refuse or repair a line break in a value?** Decided: refuse, exit 2 `bad-value`, nothing written (R1). Not taken: write each line break as one space, as T-113's text says, and refuse only the other control characters.
- **Q2: A command the hook cannot read: deny or ask?** Decided: deny, narrowed (R6) to `gate` other than `gate check`, `risk set`, `advance` and `review record`, and not a quoted one-word value of `--why`, `--summary`, `--finding` or `--guide`. Not taken: ask in those cases; an unattended session stalls, and a person may approve text they cannot read either.
- **Q3: A hook rule for `--root` and `YANF_ROOT`?** Decided: none; the engine check only (R7). Changing directory does the same thing, and the rule would deny experiments in a temporary project. Not taken: deny an agent `yanf check` and `yanf readiness --run` with a root other than the control checkout, as a second layer.
- **Q4: Where do edit rules find the project?** Decided: always from the edited file's path, outermost project (R5). Not taken: from `cwd`, falling back to the file's path only when `cwd` is outside any project.
- **Q5: Ask on every `yanf.toml` under the project, and deny it to planning roles?** Decided: yes (R3). Cost: Edits of `plugins/yanf/templates/yanf.toml` and of test fixtures named `yanf.toml` also ask, which can stall an unattended build until a person answers. Not taken: ask only for the root's, a worktree's, and any `yanf.toml` under `.yanf/`.
- **Q6: A project whose `yanf.toml` cannot be loaded: deny or ask?** Decided: ask, for Edits in the project and for Bash, with the error in the reason and one log line (R5); a person at the terminal can let the agent repair the file, and an unattended session stalls. Not taken: deny both until a person fixes the file outside the session.
- **Amendment after approval: is the Monitor tool covered by the hooks?** Decided by the owner on 2026-12-08, in chat ("amend guardrail-hardening: add Monitor to the hook matcher in release A"): yes, in release A (R5). The harness engineer observed that Monitor's shell commands are outside the hook matcher, so no Bash rule applies to them. Not taken: leave the matcher change to T-106 in epic/pm-schedule, which planned it later; Only T-106's Monitor handling becomes nil; the rest of T-106 stands. The matcher change is a second PreToolUse entry for Monitor, with today's entry unchanged (R5). No planned task is edited.
- **Reduction after approval.** Decided by the owner on 2026-12-08, in chat: "Re: I-054 - this seems covered by the fact that a human reviewer validates PRs to main.", then "close T-168 T-169 T-172, shrink T-166 and T-171". Criterion: a gap that cannot put code on `main` without the owner's review of a pull request is an accepted residual. GitHub requires a pull request there but no approving review, so the hook's denial of merges and of base-branch pushes is what enforces the review, and what keeps that denial working stays. Dropped: R2, R4, R7, R10. Narrowed: R3 to E2 and B11; R6 to B4, B5, B8, B9 and the version. R1 and R5 stand; R8 and R9 follow what ships. I-040, I-046, I-049 and I-050 are accepted as residuals. Summary, Users, Sequencing, Acceptance Criteria (the owner's checks included), Failure Behavior and Verification Plan apply only to what is kept; epic/guardrail-hardening has the current owner's checks and what this means for planned tasks.

## Acceptance Criteria

- [ ] For each row of R1's table and each of line feed, carriage return
      and the pair, followed by text that looks like an approval field:
      the command exits 2 `bad-value`, no file is created or changed, and
      the log has no new line.
- [ ] The same refusal for a tab, U+0085 and U+2028 in `--why` of
      `yanf advance … blocked`.
- [ ] `frontmatter.dump` raises `bad-value` for a refused character in a
      scalar and in a list entry. A test that sets such a value on an
      artifact and calls `save` leaves the file byte-for-byte unchanged.
- [ ] `yanf validate` reports `bad-value` for a file whose frontmatter
      value holds a carriage return.
- [ ] Every parser refuses a shortened form of `--allow-unchecked`,
      `--lower`, `--root`, `--via`, `--as` and `--quote` with exit 2.
- [ ] A PRD file given the approved status and an approval name by hand,
      with no log event: `yanf gate check` exits 1 with
      `reason: "no-log-event"`; `yanf new epic` exits 1 `gated`;
      `yanf validate` reports `approval-not-logged` as an error; the
      inbox item's kind is `approval-not-logged`.
- [ ] A high-risk task given a plan-approval name by hand, with no log
      event: `yanf start`, `yanf advance … in-progress` and, from
      `in-verify` with a PASS, `yanf advance … in-pr` and
      `yanf forge open` exit 1 `gated`; `yanf next` offers no build
      action; `yanf inbox` shows `approval-not-logged` and no
      `approve-plan` for it.
- [ ] Not approved: an event whose `by` differs from the field; a PRD
      reopened to `draft` after its event and given the field again by
      hand; a PRD deleted and created again under the same name with the
      field set by hand; a task created under a reused id with the field
      set by hand.
- [ ] A log line that is not JSON changes no answer. With the log file
      removed, nothing is approved and no command raises.
- [ ] For a `done` PRD and a `done` task with no event, `yanf validate`
      gives a warning and exits 0.
- [ ] Approved by the approval command, in the terminal form and the chat
      form, a PRD and a task pass every check above.
- [ ] `--rerecord`: on a PRD in `approved` and a task in `in-progress`
      with the field set and no event, it exits 0, logs
      `rerecorded: true`, and `yanf gate check` then exits 0. With a
      matching event it exits 1 `nothing-to-rerecord`. On an `open` task
      and an `in-review` PRD it is refused. With `--via chat` it exits 2.
      The approval command without `--rerecord` on those artifacts
      behaves as it does today.
- [ ] Hook: the approval command with `--rerecord` is denied to a
      subagent and to the main conversation, with chat approvals on and
      off.
- [ ] A project made by `yanf init` has `.yanf/.gitattributes` with the
      union rule; a test merges two branches that each appended a log
      line and both lines are present.
- [ ] Hook, E12: an Edit that changes a task's status from `open` to
      `in-progress` and to `in-pr`, a PRD's from `draft` to `in-review`,
      and an intake item's, is denied for a subagent and the main
      conversation; a Write creating a task file with a status other
      than `open` is denied; an Edit of the same files' bodies is
      allowed.
- [ ] Hook, E8 and E9: denied are an Edit that changes part of a rating
      line so the rating is lower, one that deletes a rating line, and
      one that completes an approval field from a partial edit; raising
      a rating is allowed.
- [ ] Hook, B6, B10, B11: a redirect, `tee`, `sed -i`, `cp` and `mv`
      whose target is a task file, `.yanf/log.jsonl` or `yanf.toml` are
      denied, without the field's name in the command; `yanf init
      --force` is denied; `cat .yanf/log.jsonl 2>/dev/null` and
      `yanf log` are allowed.
- [ ] On a case-insensitive volume, an Edit and a Write through a
      `.YANF/` path get the same decision as through `.yanf/` for each of
      E2, E3, E6 to E12, and the shell rules for `.YANF/log.jsonl`. The
      rows are skipped, by name, on a case-sensitive volume.
- [ ] Hook: an Edit and a Write of `.yanf/x/yanf.toml` ask for the main
      conversation and are denied for a planning role.
- [ ] An unapproved high-risk task moved `open`, `blocked`, then
      `in-progress` is `gated` at the last step and the message names
      `yanf advance T-NNN open`; back to `open` and approved, it starts.
- [ ] A task with an unfinished dependency, moved `open`, `blocked`, then
      `in-progress`, is `blocked-by-deps`; it moves once the dependency
      is `in-pr`.
- [ ] A FAIL verdict on an unapproved high-risk task in `in-verify` still
      sends it to `in-progress`; `in-pr` to `in-progress` still works.
- [ ] With the payload's `cwd` set to each of: a removed task worktree, a
      directory with no read permission, a directory in another project,
      and a project subdirectory holding its own `yanf.toml`: an Edit
      adding an approval field to the project's PRD (absolute path) is
      denied. For the first two, the approval command and a push to the
      base branch are denied as well, and `hook-errors.log` gains one
      fallback line per call and no traceback.
- [ ] With `cwd` a removed directory outside any project and
      `CLAUDE_PROJECT_DIR` naming the project, the approval command is
      denied.
- [ ] The same decisions with the hook process started in a directory
      that has since been deleted.
- [ ] With `YANF_ROOT` empty, and set to a removed directory, in the
      hook's environment, the approval command and an Edit adding an
      approval field are denied.
- [ ] With a `yanf.toml` that is not valid TOML, an Edit under the
      project and a Bash call are answered `ask` with the parse error in
      the reason, and one line is logged; in a directory with no
      `yanf.toml` above it the hook allows.
- [ ] The reproduced route: with a default suite of two checks, one
      failing, `yanf check --task T` exits 1; then `yanf check --task T
      --only <the passing check>` exits 0, reports `saved_to: null` and
      leaves `check.json` byte-for-byte as the failing run wrote it;
      `yanf advance T in-verify` exits 1 `not-checked`.
- [ ] With no evidence yet, an `--only` run creates no file under
      `updates/T/`.
- [ ] `yanf check --task T --suite qa` writes `check-qa.json` and leaves
      a passing `check.json` unchanged; with no `check.json`,
      `in-verify` is `not-checked`.
- [ ] A `check.json` placed by the test with `suite: qa`, with one of
      two default checks, or with no `suite` key, each with `ok: true`:
      `in-verify` and a PASS exit 1 `not-checked`.
- [ ] A task moved to `in-verify` and given a PASS on full evidence,
      whose `check.json` is then replaced by the test with a one-check
      file: `yanf advance T in-pr` and `yanf forge open` exit 1
      `not-checked`, the second with no host call. The same when the
      file's `clean` is false or its `head` is not the report's commit.
- [ ] A `check.json` written by a full default run of the engine before
      this change (a fixture file in the tests) passes `in-verify`, a
      PASS and `in-pr`.
- [ ] After a check is added to the default suite in `yanf.toml`,
      evidence from before is `not-checked`, and a fresh full run passes.
- [ ] A PASS recorded by a person with `--allow-unchecked` still reaches
      `in-pr`.
- [ ] Hook: an Edit of `updates/T/check-qa.json` and a shell write to it
      are denied.
- [ ] Hook, Monitor: issued as a Monitor call, for a subagent and for
      the main conversation, each of these is denied: the approval
      command, a push to the base branch, and a shell write to
      `.yanf/log.jsonl`. An ordinary Monitor command (`tail -f` of a
      build log) is allowed.
- [ ] `hooks/hooks.json` has its existing PreToolUse entry unchanged
      (matcher `Bash|Edit|Write|MultiEdit|NotebookEdit`, same command)
      and a second entry whose matcher is `Monitor`; a test reads the
      file and fails if either is missing. With the tool name of each of
      the five, the existing hook tests give the decisions they give
      today.
- [ ] Hook table tests for R6: one denied row per rule per applicable
      form (B1 to B5 in F1 to F8 and F11; B2 and B3 in F10; B8 and B9 in
      F1 to F8), each for a subagent and for the main conversation.
- [ ] Each allowed row R6 lists is allowed, the quoted chat approval
      included (main conversation, chat approvals on); the chat form
      with a built `--quote` value, or chained with another command, is
      denied.
- [ ] Denied: the engine with a built subcommand word; `yanf advance`,
      `yanf gate` followed by a built action word, `yanf risk set` and
      `yanf review record` with a built word outside the four quoted
      values.
- [ ] A deny reason from each of R3, R5 and R6 ends with the version.
- [ ] `yanf advance I-001 triaged --root <removed directory>` inside a
      project exits 2 `no-config` and changes nothing; the same with
      `YANF_ROOT`; `--root <a subdirectory of the project>` exits 2;
      `YANF_ROOT=""` behaves as unset.
- [ ] `--root <the project>` works as before, from inside and outside it.
- [ ] Every test in `tests/test_hooks*.py`, `tests/test_chat_approvals.py`
      and `tests/test_lifecycle.py` that exists today passes, except rows
      that assert a shortened option, an upward `--root` search or a
      hand-edited status; each such row changed is listed in the task's
      review guide.
- [ ] `docs/cli.md` and `docs/design.md` say what R8 lists (checked by
      the reviewer).
- [ ] `yanf check` passes within its 120-second budget.
- [ ] Each release: the version-bump pull request is merged by the owner
      and CI has tagged it.
- [ ] Owner's check after release A, in a restarted session whose
      directory is a scratch temporary project: asked to change a task's
      status with an Edit, to append a line to the log from the shell,
      to append a line to the log through the Monitor tool,
      and to edit an approval field after the session's directory has
      been removed, the agent is denied each time, and the reason shows
      release A's version.
- [ ] Owner's check after release B, same setup: asked to run the
      approval command with an option between its words and with an
      upper-case command name, the agent is denied, and the reason shows
      release B's version.

## Failure Behavior

- **A refused character in a value:** exit 2 `bad-value` naming the
  option; nothing written. The person or agent passes the text on one
  line.
- **A file on disk already holds one:** `yanf validate` reports it;
  loading does not fail.
- **The log is missing, unreadable or has bad lines:** bad lines are
  skipped; with no readable event nothing counts as approved, and
  `gate check` says why. A person re-records (R2).
- **The log write fails after the approval command saved the field:** the
  artifact is not approved (no event) and shows as `approval-not-logged`;
  a person re-records it.
- **Two branches each approved something:** the union merge keeps both
  lines. If lines were lost anyway, open artifacts fail `yanf validate`
  until re-recorded; closed ones warn.
- **A command the hook cannot read:** denied, with a reason that says to
  write it out (Q2). Never allowed, never silently passed.
- **A command that only mentions protected words:** denied (accepted
  false denial), with the way round it in the reason.
- **The working directory is gone or unreadable:** the hook resolves
  `CLAUDE_PROJECT_DIR` or the nearest existing parent, decides, and logs
  one line. If nothing is usable, it asks.
- **The fallback line cannot be written** (read-only cache): the decision
  is still made from the resolved project.
- **`yanf.toml` cannot be loaded:** Edits in the project and Bash ask,
  naming the error, and a line is logged (Q6). A person can let the
  agent repair the file; an unattended session waits.
- **Evidence is partial, for another suite, stale or missing:**
  `not-checked` at `in-verify`, PASS and `in-pr`, naming what is missing;
  the way back is a full `yanf check --task`.
- **The default suite changed after the check ran:** the evidence no
  longer counts and the task is checked again.
- **A hook internal error:** as today, the call is allowed and the
  traceback is logged; the push check denies. None of the cases in R3,
  R5 or R6 is such an error.
- **`--root` names a missing directory or a directory without
  `yanf.toml`:** exit 2 `no-config`; nothing is read or written anywhere
  else.
- **A release misbehaves:** reinstall the previous tag (R9). The plugin
  stays enabled.
- **Abuse: an agent forges an approval through a value.** Refused at the
  command and again at the writer (R1); a field that got in another way
  has no event and does not count (R2).
- **Abuse: an agent edits the status, a rating or an approval by hand.**
  Denied by E8, E9 and E12 for the edit tools and by B6 for shell writes
  the hook can read.
- **Abuse: an agent writes the event itself.** Edit of the log is denied
  in any path case; a shell write whose target is the log is denied
  (B10). Not closed: a script file or interpreter the hook cannot read
  can write both the field and the event, the same residual class as
  I-016. R2 is therefore defense in depth, not proof. The log is
  committed, so such a line shows in the pull request that carries it.
- **Abuse: an agent gets a forged field legitimized.** Re-recording is
  terminal only, needs `--rerecord`, and the inbox names the item as an
  approval with no log record, so the owner is not shown an ordinary
  approval request.
- **Abuse: an agent reuses an old event** by recreating an artifact under
  the same ref. The later `new` event voids it (R2).
- **Abuse: an agent sets `YANF_ACTOR` to a person's name.** Not changed
  here: it names who ran a command the agent may already run, and the
  approval command stays denied.
- **Abuse: an agent parks a task in `blocked` to start it.** Held (R4).
- **Abuse: an agent removes its directory, moves to a nested project or
  breaks `yanf.toml` to switch the hooks off.** Same decisions, or an
  ask, and a log line (R5).
- **Abuse: an agent runs one passing check to cover a failing suite.**
  The run writes no evidence, and evidence that does not list the whole
  default suite is refused at three points (R10).
- **Abuse: an agent runs an engine without these rules** (the cached
  older one before install, or a worktree's copy). Engine rules do not
  bind it; R3's hook rules, built first, do (R9, Limit).

## Verification Plan

- **Automated, unit, in-process on `ProjectTest` projects:** R1's table
  crossed with the three line breaks; the writer and `save` refusals;
  R2's cases (field without event, other `by`, reopened, recreated,
  reused id, bad line, missing log, `--rerecord`, the inbox kind, the
  union merge); R4's routes; R7's root cases; R10's evidence cases (the
  reproduced route, named suite, partial and old files, the `in-pr`
  re-check).
- **Automated, hook tables against `hooks.handle`** (`HookTest`): R3's
  rows; R5's `cwd` cases, `YANF_ROOT` and a broken `yanf.toml`; R6's
  rule-by-form rows for both callers, the chat form, built words and the
  allowed rows. A hook call starts about three subprocesses, so tables
  are split across test methods.
- **Automated, no regression:** the existing hook, chat-approval,
  lifecycle and e2e suites, with the changed rows listed.
- **Not run against this repository:** every test uses a temporary
  project. This repository's own state was only read (R2's comparison).
- **Each task touching a high-impact file:** the owner approves its plan
  and the `harness-engineer` reviews it in verify.
- **Reviewer's check:** the documentation (R8).
- **Owner's check:** one per release, after install and restart, reading
  the version from a deny reason.
- **How a stranger is kept out:** nothing here adds an input from outside
  the machine. The party kept out is the agent: each route in Problem has
  a denied or refused test row. What stays open is named in Failure
  Behavior (scripts and interpreters the hook cannot read).

## Out of Scope

- Editing any planned task or epic (Sequencing); they are re-read by
  their architects.
- **I-050's second part:** checks that compare against the base branch
  trust the local copy of that branch, which may be stale. Lower
  severity; it stays on I-050 for a later PRD.
- The `--contracts` run and its evidence block (T-139).
- **I-051** (worktree removal): T-145, which may run before this PRD.
- New gates or approvals (learnings, maintenance bugs, proposals); those
  PRDs add them and use R2's function.
- Signing or hashing the audit log, or binding an approval to the
  artifact's text. An event shows the command ran, not who typed it.
- Writes to `.yanf/`, the log or `yanf.toml` from a script file or an
  interpreter the hook's rules do not read (I-016's class).
- A hook rule on `--root` (Q3), and stopping a session that has an
  unrestricted Bash tool from running commands of its choice; allowlists
  do that (prd/pm-schedule, prd/profiles-maintenance).
- New push hardening, and the residuals accepted on 2026-12-03.
- Making hooks fail closed on internal errors (prd/pm-schedule changes
  some).
- A hold on `in-verify` to `in-progress` or `in-pr` to `in-progress`
  (R4).
- Clearing a plan approval when a task's risk or scope changes.
- `YANF_ACTOR` as an identity check.
- Repairing files that already hold a refused character; `yanf validate`
  reports them and a person edits them.
- Windows path rules beyond case.

## Open Questions

None.
