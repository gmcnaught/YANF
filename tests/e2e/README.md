# End-to-end runs with Claude Code

The unit tests cover the engine and the hook rules. This checks that the
plugins work in Claude Code: the conductor, roles, skills and hooks, from an
idea to a pull request. It costs model usage, so it isn't part of CI.
(`tests/test_e2e_fixture.py` is: it builds the fixture and drives the tracker
and `yanf forge` through it without a model.)

```sh
tests/e2e/make_fixture.sh /tmp/fx       # textkit: a tiny package, yanf, an idea, a local origin
cd /tmp/fx
export PATH="$PWD/bin:$PATH"            # the gh double: records every call in .gh-calls.log
P=/path/to/yanf/plugins
run() { claude -p "$1" --plugin-dir $P/yanf --plugin-dir $P/yanf-sdlc --permission-mode acceptEdits \
  --allowedTools "Bash(yanf *)" "Bash(git *)" "Bash(python3 *)" \
  "Skill" "Agent" "Read" "Glob" "Grep" "Edit" "Write" "MultiEdit"; }

run "/yanf:run"                                          # triages I-001, stops: promotion is yours
yanf new prd slugify --intake I-001 && yanf advance I-001 promoted
run "Run /yanf:run for prd/slugify. My answers: …"       # drafts, critiques, sends for review, prints the packet
yanf gate approve prd/slugify                            # you, the person
run "/yanf:run"                                          # plan → build → verify → pull request
grep '^pr create' .gh-calls.log                          # the PRs it opened
```

The `open-pr` skill opens pull requests with `yanf forge open`, which pushes
the task branch to `origin` (a local bare repository, `/tmp/fx.origin.git`)
and calls `gh pr create`. Agents don't call `gh` themselves, so the run needs
no `gh` permission.

textkit itself (the package, its test, its `CLAUDE.md`, the test check and the
intake idea) is kept once, in the `define-textkit` eval case:
`evals/define/textkit/` (`repo/` and `scaffold.sh`). `make_fixture.sh` reads
it from there and adds the origin and the `gh` double. The fixture's
`CLAUDE.md` is stored there as `repo/CLAUDE.fixture.md`, so Claude Code
doesn't load it as instructions for this repository. The case also runs on
its own, as an eval of the define stage, from the checkout root:
`claude plugin eval . --case define-textkit --scaffold …` (see
`evals/README.md`).

What to look for:
- each stop is at a person's decision, with the exact command to run
- the roles run as `yanf-sdlc:*` subagents (in `--output-format stream-json`)
- tasks are built in `.yanf/worktrees/T-NNN`, and only reach verify with a
  passing `yanf check`
- the PR body is `yanf packet T-NNN`, with the review guide first

## With the GitHub tracker

```sh
tests/e2e/make_fixture.sh /tmp/fx --tracker github
```

The same fixture, with `tracker = "github"` in `yanf.toml`. `origin` is
`github.invalid:example/textkit.git`: a GitHub-shaped remote, so the tracker
can read an owner and repository from it, served by an ssh double
(`bin/ssh-origin`, set as `core.sshCommand`) from the same local bare
repository. The `gh` double keeps the issues, labels and pull requests it is
given in `.gh-state.json`. Nothing reaches the network. Run it as above.

What to look for, besides the list above:
- the conductor runs `yanf tracker sync` after planning and at the end of each
  run that moved something. `.gh-calls.log` shows one `issue list --label
  yanf-ref` read per sync, then only the writes needed: `label create` the
  first time, `issue create` once per epic and task, `api …/sub_issues` to
  link each task to its epic, and `issue edit` as statuses change. A sync with
  nothing new is that one read alone.
- each epic and task has `tracker_ref` set to its issue number
  (`yanf show T-001 --json`)
- `.gh-calls.log` has one `pr create --base … --head yanf/… --title=…
  --body-file …` line per task. That form is `yanf forge open`'s, and its
  body (in `.gh-state.json`) is the packet.
- each shipped task has `pr` set to `https://github.invalid/example/textkit/pull/N`
  and is `in-pr`; its branch is on origin (`git ls-remote origin`)
- a task stacked on another task still in review gets `--base` set to that
  task's branch
- the token the double prints, `ghp_TESTSENTINEL`, is nowhere under `.yanf/`
  (`grep -r ghp_TESTSENTINEL .yanf yanf.toml` finds nothing)
- nothing pushes to `main` and nothing is merged: the double has no `pr merge`

The double doesn't merge pull requests, so restack (`yanf forge restack`,
after a merge) isn't part of this run.

## Before a release

The owner also runs one check by hand against a scratch GitHub repository
(the M3 PRD's verification plan); no test does this:
- `yanf tracker sync` creates issues for the epic and its tasks
- a two-task stack opens through `yanf forge open`
- after the bottom pull request merges, `yanf forge restack` leaves the second
  targeting `main` and showing only its own commits
