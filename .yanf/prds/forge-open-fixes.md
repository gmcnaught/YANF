---
name: forge-open-fixes
title: "Forge open: native stacking opt-in, failures reach the inbox"
status: in-review
created: 2026-12-06T21:26:13Z
updated: 2026-12-06T21:26:45Z
approved_by:
approved_at:
intake: I-026
---

# PRD: Forge open: native stacking opt-in, failures reach the inbox

## Summary
Two fixes from the owner's M3 scratch-repo check (2026-12-06), from intakes
I-026 and I-027. First, `yanf forge open` uses native stacking (`gh stack
submit`) only when the project asks for it; by default it opens chained pull
requests, which is what YANF's `depends_on` stacks are. Second, an `open`
that fails in a way only a person can fix leaves a note that `yanf inbox`
shows, and `yanf next` stops offering the action that will fail again.
Owner's decision in chat, 2026-12-06: "fix I-026 I-027".

## Problem
- **I-026.** With GitHub's `gh-stack` extension installed, preflight reports
  `stacking: native`, so `forge open T-001` pushed the verified commit and
  ran `gh stack submit`, which failed: "not part of a stack". YANF never
  creates a gh stack, so a branch YANF made is never in one, and every rerun
  fails the same way. Having a tool installed is not a decision to use it.
- **I-027.** After that failure, `yanf status` and `yanf inbox` showed 0
  items, and `yanf next` still offered the same ship action. Only
  `restack-conflict` reaches the inbox today, so a stuck `open` is visible
  only in the agent's transcript.

## Users
- **Owners** choose native stacking in `yanf.toml`, and see a stuck `open`
  in `yanf inbox`.
- **The conductor and agents** run `yanf forge open` and follow
  `yanf next`; they don't edit `yanf.toml` (a hook asks the person).

## Requirements
R1. `forge` may be a table: `[forge]` with `type` (`"github"` or
  `"gitlab"`, default `"github"`) and `stacking` (`"chained"` or `"native"`,
  default `"chained"`). The short form `forge = "github"` stays valid and
  means `stacking = "chained"`. Any other `stacking` value, an unknown key
  in `[forge]`, or both forms at once exits 2 with `bad-config`.
R2. `yanf forge open` and `yanf forge restack` use native stacking only when
  `stacking = "native"` and preflight finds it available. Otherwise they use
  chained branches, exactly as with no native tool installed.
R3. `yanf forge preflight` keeps reporting what the host offers, and adds
  `configured` (the `stacking` setting) and `using` (`native` only when both
  are native, else `chained`), with a reason when they differ. Its existing
  `stacking` field keeps its meaning (what the host offers).
R4. With `stacking = "native"`, the existing native path, ancestor checks,
  ref comparison and `needs-person` rules are unchanged.
R5. When `yanf forge open` fails with `needs-person`, `host-error`,
  `push-rejected`, `push-failed` or `unsafe-push`, it writes
  `.yanf/epics/<epic>/updates/T-NNN/open.json` with the code, the message
  (redacted as error output already is), the time and the task's branch.
  `auth`, `unreachable` and `rate-limited` (a rerun may succeed) and the
  refusals made on local state before any push (`not-verified`, `bad-state`,
  `dirty`, `risk-raised`, `gated`, `worktree-mismatch`) write no note.
R6. `yanf inbox` shows an `open-failed` item for each such note, with the
  code, the message and the action: fix what the message names, then rerun
  `yanf forge open T-NNN`. It sorts with `restack-conflict`.
R7. While a task has an `open.json` note, `yanf next` doesn't offer that
  task's ship action; it points to `yanf inbox` instead. A successful
  `yanf forge open` deletes the note.
R8. `docs/cli.md` describes the `[forge]` table, the `stacking` setting,
  the new preflight fields, `open.json` and the `open-failed` inbox item.
  The default template `yanf.toml` keeps the short form.
R9. The M3 PRD's acceptance criterion "With native stacking, `forge open`
  submits through `gh stack submit`" now reads "with `stacking = "native"`
  configured and available"; this PRD records the change.

## Acceptance Criteria
- [ ] With `gh stack --help` succeeding (first-party extension) and no
  `stacking` setting, `forge open` creates the pull request with
  `gh pr create` against the stack base and never runs `gh stack`.
- [ ] With `stacking = "native"` and native available, `forge open` runs
  `gh stack submit` as today; with native configured but unavailable, it
  opens chained pull requests and preflight says why.
- [ ] `restack` with native available but not configured restacks chained
  (merge and push), not `needs-person`.
- [ ] `[forge]` with a bad `stacking`, an unknown key, or alongside
  `forge = "..."` exits 2 with `bad-config`; `forge = "gitlab"` still works.
- [ ] Preflight JSON has `configured` and `using`; `stacking` is unchanged.
- [ ] Each R5 failure code writes `open.json` and `yanf inbox` shows one
  `open-failed` item naming the code and the rerun command; `auth`,
  `unreachable`, `rate-limited` and the local refusals write none.
- [ ] With a note present, `yanf next` offers no ship action for that task;
  after a successful rerun the note is gone and the item leaves the inbox.
- [ ] The note and the inbox item carry no credentials from a remote URL.
- [ ] `yanf check` passes; the suite ledger shows no lost test.

## Failure Behavior
- **Native configured, host lacks it:** chained, with the reason in
  preflight and in `open`'s output; not an error.
- **Native configured, branch not in a gh stack:** as today, `gh stack
  submit` fails; with R5 that now leaves an `open-failed` note naming the
  command the person runs, and next stops offering the action.
- **`open.json` unreadable:** the inbox item still appears, saying the note
  can't be read (as `restack.json` does).
- **Task discarded or archived with a note:** no inbox item.

## Verification Plan
- Unit tests with the fake `gh` used by the forge tests: default chained
  with the first-party extension present; native when configured; the
  config errors; each R5 code and each excluded code; inbox and next with
  and without a note; a rerun deleting it.
- The harness engineer reviews: `open` decides whether `gh stack submit`
  (which can push from inside `gh`) runs, and `config.py`/`schemas.py`
  change.
- The owner reruns the M3 scratch-repo check with the extension still
  installed and the default config: chained pull requests open, and the
  restack step passes.

## Out of Scope
- Creating or initialising gh stacks from YANF.
- Inbox notes for `restack` failures other than conflicts, and for
  `forge status`.
- Retrying transient host errors beyond today's backoff.
- Changing GitLab's native behaviour (it stays `needs-person`).

## Open Questions
None.
