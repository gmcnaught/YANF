# End-to-end runs with Claude Code

The unit tests cover the engine and the hook rules. This checks that the
plugins work in Claude Code: the conductor, roles, skills and hooks, from an
idea to a pull request. It costs model usage, so it isn't part of CI.

```sh
tests/e2e/make_fixture.sh /tmp/fx       # textkit: a tiny package, yanf, an idea, a local origin
cd /tmp/fx
export PATH="$PWD/bin:$PATH"            # gh test double: records `gh pr create`
P=/path/to/yanf/plugins
run() { claude -p "$1" --plugin-dir $P/yanf --plugin-dir $P/yanf-sdlc --permission-mode acceptEdits \
  --allowedTools "Bash(yanf *)" "Bash(git *)" "Bash(python3 *)" "Bash(gh pr create *)" \
  "Skill" "Agent" "Read" "Glob" "Grep" "Edit" "Write" "MultiEdit"; }

run "/yanf:run"                                          # triages I-001, stops: promotion is yours
yanf new prd slugify --intake I-001 && yanf advance I-001 promoted
run "Run /yanf:run for prd/slugify. My answers: …"       # drafts, critiques, sends for review, prints the packet
yanf gate approve prd/slugify                            # you, the person
run "/yanf:run"                                          # plan → build → verify → pull request
cat .gh-calls.log                                        # the PR it opened
```

What to look for:
- each stop is at a person's decision, with the exact command to run
- the roles run as `yanf-sdlc:*` subagents (in `--output-format stream-json`)
- tasks are built in `.yanf/worktrees/T-NNN`, and only reach verify with a
  passing `yanf check`
- the PR body is `yanf packet T-NNN`, with the review guide first
