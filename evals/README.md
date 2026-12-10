# Eval suite

Cases for [`claude plugin eval`](https://code.claude.com/docs/en/plugin-evals.md)
that run the `yanf-sdlc` stage skills on small sample projects and grade what
they produce. Each case is a directory under a stage's group (`define/textkit/`):
a prompt, a scaffold script that builds the sample project, and graders.

## Why it is here and not in a plugin

A case needs both plugins: `yanf-sdlc` for the skill under test, and the core
plugin `yanf` for the `yanf` command and the hooks. Claude Code loads a case's
`plugins:` entries only from under the directory the suite is run against (or
the enclosing plugin, when the target is inside one), and resolves symlinks
first. So the suite sits at the repository root and each case lists
`../../../plugins/yanf-sdlc` and `../../../plugins/yanf`.
`claude plugin eval plugins/yanf-sdlc` finds no cases.

## Run it

From the checkout root, with this checkout's engine first on `PATH` and every
installed plugin's directory removed from it:

```sh
env -u YANF_ROOT \
  PATH="$PWD/plugins/yanf/bin:$(printf %s "$PATH" | tr : '\n' | grep -v '/\.claude/plugins/' | paste -sd: -)" \
  claude plugin eval . --case probe-environment --runs 1 --ablation none \
  --scaffold --allow-tools "Bash(yanf *)" "Bash(command -v yanf)" Write Edit --no-publish
```

Run `probe-environment` first: it takes a few turns and checks that `yanf` in a
run is this checkout's engine and that the core plugin's hooks refuse what they
should. If any of its five graders fails, the other cases' results mean little.
Then `--case define-textkit` (or `--case 'define-*'`).

- **It calls a model and spends usage**: one agent run per case per `--runs`,
  twice that without `--ablation none`. Pass `--max-cost-usd` for a ceiling.
  No test starts it; `tests/test_eval_cases.py` checks the scaffold and the
  graders' patterns without a model.
- **`--scaffold` runs each case's `scaffold.sh` as you**, outside the agent's
  sandbox. Pass it only for a checkout whose cases you trust.
- **Why the `PATH` prefix.** The run inherits your `PATH`, and its sandbox lets
  a command read each `PATH` directory but not the rest of your home
  directory. An installed YANF plugin's `bin/` (Claude Code adds it inside a
  session) would come first, and that copy can't read its own `lib/` there:
  every `yanf` command in the run fails with `ModuleNotFoundError: No module
  named 'yanf'` (observed, T-128). A case can't set `PATH` itself.
- Put the target (`.`) before `--allow-tools` and `--json`; both read a
  following word as their own value.
- Results go to `evals/results/<timestamp>/` (gitignored).

## Writing a case

- The scaffold finds the engine and its `repo/` files from its own path; a
  scaffold's environment holds `PATH`, a temporary `HOME` and little else.
- Store a sample project's `CLAUDE.md` as `repo/CLAUDE.fixture.md` and have the
  scaffold rename it. Under its own name Claude Code would load it as
  instructions for this repository.
- A grader's frontmatter ends at the first three hyphens in a row, even inside
  a quoted value: write `-{3}` in a pattern.
- `regex` graders are also run by the tests, in Python: use only syntax that
  means the same in JavaScript and Python.
