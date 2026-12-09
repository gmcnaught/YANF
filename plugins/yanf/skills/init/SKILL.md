---
name: init
description: Set up YANF in the current repository. Creates yanf.toml and .yanf/, finds the commands a person runs to check their work and wires them into the feedback loop, then scores agent readiness. Use when the user wants to start using YANF in a project, or when yanf reports there is no yanf.toml.
argument-hint: "[markdown | github | jira]"
allowed-tools: Bash(yanf *), Bash(git status *), Bash(git rev-parse *), Read, Glob, Grep
---

# Set up YANF

Tracker from the arguments: `$ARGUMENTS` (default `markdown`).

## 1. Create the files

Run `yanf init --tracker <tracker> --json` at the repository root. If
`yanf.toml` already exists, stop and ask before using `--force`: it
overwrites the user's composition.

## 2. Wire the feedback loop

"Done means checked" depends on this step. Agents can't hand work to verify
until `yanf check` passes, so the checks must be the ones a person trusts.

Find the commands this project already uses to lint, type-check and test.
Look in this order, and prefer what CI runs:
1. CI config (`.github/workflows/*.yml`, `.gitlab-ci.yml`)
2. `Makefile`, `justfile`, `package.json` scripts, `pyproject.toml`,
   `Cargo.toml`, `go.mod`
3. `CLAUDE.md`, `README.md`, `CONTRIBUTING.md`

Add each one under `[feedback]` in `yanf.toml`, one per line, fastest first:

```toml
[feedback]
budget_seconds = 120
lint = "ruff check ."
test = "pytest -q"
```

Put slow suites (end-to-end, integration) under `[feedback.suites.qa]`.
Don't invent commands. If you can't find a check, leave it out and say so.
Edits to `yanf.toml` ask the user first (a hook). That's expected: it
defines the checks every agent is held to.

Then run `yanf check --json`. If a check fails on a clean checkout, tell the
user. That's the repo's state, not something to fix now. If the run is over
`budget_seconds`, suggest which checks to move to a slower suite.

## 3. Score readiness

Run `yanf readiness --json` and show the score and the top fixes. Offer to make
the cheap ones (a CLAUDE.md with the commands you found, for example). Make
none without a yes.

## 4. Offer the shared guardrails

YANF's hooks hold only YANF's own rules (approvals, merges, roles, task
scope). They don't check pushes, secrets or file hygiene; maintained tools do.
Offer each of these, and make none without a yes:

1. **A pre-commit config**, if readiness shows `hygiene` failing. Write
   `.pre-commit-config.yaml` with pinned, check-only hooks (none that rewrites
   files):

   ```yaml
   repos:
     - repo: https://github.com/pre-commit/pre-commit-hooks
       rev: v6.0.0
       hooks:
         - id: check-merge-conflict
           args: [--assume-in-merge]
         - id: check-yaml
         - id: check-toml
         - id: check-json
         - id: check-added-large-files
         - id: detect-private-key
     - repo: https://github.com/gitleaks/gitleaks
       rev: v8.30.1
       hooks:
         - id: gitleaks
         - id: gitleaks
           alias: gitleaks-dir
           name: Detect hardcoded secrets (every file)
           entry: gitleaks dir --redact --no-banner --verbose .
           stages: [manual]
   ```

   Leave out `no-commit-to-branch`: `yanf commit` commits lifecycle state on
   the base branch. Add `hygiene = "pre-commit run --all-files"` under
   `[feedback]`, and say that CI should run two steps on every pull request
   (`yanf readiness` reports whether it runs pre-commit):

   ```
   pre-commit run --all-files
   pre-commit run --all-files --hook-stage manual gitleaks-dir
   ```

   The second is the secret scan of committed files: the first runs gitleaks
   on staged changes only, so on a fresh checkout it scans nothing. It reads
   every file in the directory, files git ignores included, so it belongs in
   CI, not in `[feedback]`. If the person makes
   CI checks required on their host, they should pick the check names shown
   on a pull request (a matrix job reports as `test (3.11)`, not `test`): a
   required name that never reports blocks every merge. Don't run
   `pre-commit install` yourself: git hooks are the person's choice.
2. **Permission rules** in `.claude/settings.json`: `permissions.deny` entries
   for the usual wrong commands, such as `Bash(gh pr merge *)`,
   `Bash(git push --force*)`, `Bash(git push * <base>)` and
   `Bash(git commit * --no-verify*)`. They catch mistakes; they aren't a
   security boundary. Add none for `yanf gate approve`: it would end
   approvals in chat.

## 5. Check the composition

Run `yanf components`. Bindings to `yanf-sdlc:*` show as unverified unless that
plugin is installed. If it isn't, suggest installing it from the same
marketplace.

## 6. Hand over

Tell the user:
- what was created; `.yanf/` and `yanf.toml` belong in version control
- the checks you wired, and their timings
- how to start: `yanf new intake "…"` or `yanf new prd <name>`, then `/yanf:run`
- that approvals (`yanf gate approve …`) and merges are theirs, run in their
  own terminal
- **to protect the base branch on their code host** (a pull request required,
  no force push, no deletion): YANF's hooks don't check pushes, so that
  setting is what keeps unreviewed commits off it. `yanf forge preflight`
  reports whether GitHub has it
