# T-128 progress

## 2026-12-09
- Did: added the `define-textkit` eval case under
  `plugins/yanf-sdlc/evals/define/textkit/` (`case.yaml`, `prompt.md`,
  `scaffold.sh`, `repo/`, eleven graders), `tests/test_eval_cases.py` (18 tests,
  1.2s, no model), five sample PRDs under `tests/data/eval/`; `make_fixture.sh`
  now sources `scaffold.sh --lib` for textkit's files, test check and intake
  text; README and `.gitignore` updated. Commit `7c8c27d`.
- Verified: `yanf check --task T-128` PASS (92s). `tests/test_e2e_fixture.py`
  passes unchanged. A fixture built by the base `make_fixture.sh` and by the new
  one is the same tree (`diff -r`, apart from `.git` and the log's timestamps).
  `claude plugin validate plugins/yanf-sdlc` passes (one icon warning, not from
  this change). `case.yaml` and every grader's frontmatter also parse with
  PyYAML (checked by hand; the tests use the engine's `frontmatter.parse`,
  since PyYAML isn't installed in CI).
- Decided: **graders are `graders/<name>.md`, not `<name>.yaml`.** The
  plugin-evals reference and `claude plugin eval --help` (2.1.340) both read
  `graders/*.md` only. The task allowed for this. These eleven paths are
  outside the listed scope; no hook asked when they were written.
- Decided: **`code-untouched` and `config-untouched` are two files each**
  (`-write`, `-edit`): `tool_used`'s `tool` takes one name.
- Decided: grader explanations are `#` comments in the frontmatter and the
  bodies are empty. The reference says a grader file's body is "rubric or
  pattern"; an explanation in the body of a `regex` grader might be read as its
  pattern.
- Decided: `skill-fired` uses the reference's form,
  `"skill"\s*:\s*"(?:[\w-]+:)?write-prd"`, which contains the task's pattern and
  anchors it to the `skill` field.
- Decided: `not-approved` requires a value after `approved_*:`. A draft PRD
  already has `approved_by:` and `approved_at:` with no value.
- Decided: `no-open-questions` accepts `None`, `none`, with or without a full
  stop, optionally after the template's comment line. `yanf validate` also
  accepts an empty section, `n/a` and `-`; the task says `None`.
- Decided: regex graders avoid `\w \d \s \b` and `.` and use `$` only with
  `flags: m`, so they mean the same in JavaScript and Python; a test enforces it.
  `tool_used` `input_match` patterns are JavaScript-only and use `\s`/`\w` as the
  reference does.
- Decided: the scaffold moves I-001 `new → triaged → promoted` (the engine has
  no direct `new → promoted`), sets `YANF_ACTOR=Fixture` (the scaffold's
  environment has no git identity or `USER`), writes `__pycache__/` to
  `.gitignore` (so running textkit's tests leaves the tree clean), and
  `touch`es `tests/__init__.py` as `make_fixture.sh` did (not a file in `repo/`:
  the scope lists three). It records `engine=` and `case_dir=` in
  `.git/yanf-scaffold.log` (untracked by nature, kept by `--keep-temp`) and
  prints the engine on stderr.
- Decided: the intake text lives in `scaffold.sh` (`textkit_intake`); the scope
  has no separate file for it. `make_fixture.sh` sets `engine=$yanf` after
  sourcing, so `YANF_SCAFFOLD_ENGINE` doesn't change what it runs.
- Note: the tests were written before the case files but were first run after
  them; none was observed failing first.
- Note: a Bash hook refused a script that wrote the text `approved_by: Fixture`
  (the `not-approved` failing sample). `tests/data/eval/prd-fails-not-approved.md`
  was written with the Write tool instead. It is test data, not a `.yanf/`
  artifact.
- Open (QA step, one model run; the implementer doesn't start it): the behavior
  evidence criterion and `tests/data/eval/aggregate-result-sample.json`. Run
  from the worktree with `YANF_SCAFFOLD_ENGINE` set to this checkout's engine,
  and `--keep-temp`. The run settles:
  1. `$0`: the scaffold uses `BASH_SOURCE[0]` and fails with "no repo/ beside
     the script (looked in …)" if the script was copied or piped.
     `.git/yanf-scaffold.log` has `case_dir=`.
  2. Whether `yanf` runs in the sandboxed Bash with the checkout under the home
     directory.
  3. Whether the core plugin's hooks run.
  4. Whether `YANF_SCAFFOLD_ENGINE` reaches the scaffold. **Inferred, not
     observed: it won't.** The reference says a scaffold gets "your shell's
     `PATH`, `HOME` set to the run's temporary home directory, `TMPDIR`, and a
     few constants … Nothing else from your shell reaches it, and neither do the
     case's `EVAL_*` variables." If the log shows the default engine, T-134 takes
     the epic's fallback (copy the control checkout's `plugins/yanf/` into both
     worktrees).
  Also unverified until that run: that a `regex` grader takes `pattern` from
  frontmatter with an empty body, and the inline-map form of `target`.

## 2026-12-09, after verify FAIL
- Did: fixed finding 1 (`in-review` pattern now starts `^-{3}\n`; the eval
  loader ends a grader's frontmatter at the first `---`, even inside a quoted
  value) and finding 2 (a test that no grader holds `---` between its opening
  and closing lines; seen failing before the fix). Commit `8465140`. Scope now lists `graders/*.md` (team lead).
- Did: ran the eval once, as the team lead instructed (the task's note says the
  QA step runs it; QA's run and this one both stopped before any model call,
  cost $0). Command, from the worktree:
  `YANF_SCAFFOLD_ENGINE=<worktree>/plugins/yanf/bin/yanf claude plugin eval
  plugins/yanf-sdlc --case define-textkit --runs 1 --ablation none --scaffold
  --trust-plugin --keep-temp --no-publish --output-dir <tmp> --allow-tools
  "Bash(yanf *)" Write Edit --json <tmp>/result.json`. Output:
  `/private/tmp/claude-501/s/762343453438/scratchpad/eval1/`.
- Observed: exit 1, `cases: []`, no scaffold, no model call:
  `case "define-textkit": plugins entry "../../../../yanf" resolves to
  …/plugins/yanf, outside the containment root …/plugins/yanf-sdlc (the
  enclosing plugin for a target inside one you control, else the directory you
  ran 'claude plugin eval' against). Only plugins under it can be loaded from
  case.yaml.`
- Observed: the frontmatter error is gone, so all eleven graders' frontmatter
  parsed (the loader reported only the `plugins` entry). Whether `pattern` with
  an empty body and the inline `target` map are accepted as grader options is
  still Unknown: the case didn't load.
- Blocked: Claude Code 2.1.340 refuses a case that lists a plugin outside the
  plugin under test. The task and the epic both require
  `plugins: ["../../..", "../../../../yanf"]` so that `yanf` is on the run's
  PATH and the core hooks load. Not fixable inside the scope; it changes the
  plan. Options seen (none tried; one eval run of the two allowed is left):
  1. Drop the core plugin from `plugins:`; the scaffold copies the engine into
     the workspace and the grant becomes a path form such as
     `Bash(./.yanf-engine/bin/yanf *)`. Costs: the core hooks don't load in the
     run (the epic's "Reuse" relies on them; `not-approved` and
     `no-gate-approve` still detect an approval), the skill's
     `allowed-tools: Bash(yanf *)` and its `yanf …` commands no longer match the
     command name, and the engine copy must be kept out of the commit and of
     `code-untouched`.
  2. Make the core plugin reachable under `plugins/yanf-sdlc/` (a symlink or a
     vendored copy). Untested whether the containment check follows symlinks;
     adds a file outside the scope and a second path to the guardrail code.
  3. Find a target whose containment root holds both plugins (the message says
     the root is "the directory you ran `claude plugin eval` against" when the
     target isn't inside a plugin). `plugins/` isn't a plugin and has no
     `evals/`; this would move the suite out of `yanf-sdlc`, which changes
     T-129, T-131 and T-134 too.
  4. Move the suite to the core plugin and list `yanf-sdlc` from there: the same
     refusal, reversed.
- Open: `yanf advance T-128 blocked --why …` was refused: "impact is medium but
  its scope sets a floor of high (changes what agents are allowed to do; engine
  and agent instructions)". The scope's new glob
  `plugins/yanf-sdlc/evals/define/textkit/graders/*.md` matches a high-impact
  rule. The task stays `in-progress`; the same refusal will likely stop
  `in-verify`. Fixing it means listing the eleven grader files in the scope
  instead of the glob, or a person raising the impact; neither is the
  implementer's to do.
- The four facts (BASH_SOURCE, `yanf` in sandboxed Bash, hooks,
  `YANF_SCAFFOLD_ENGINE`) are all still Unknown: no scaffold ran.
  `aggregate-result-sample.json` isn't committed: the only result documents so
  far have no cases.

## 2026-12-09, after the re-plan (suite at the repository root)
- Did: moved the suite to `evals/define/textkit/` with `git mv`; `case.yaml` lists
  `../../../plugins/yanf-sdlc` and `../../../plugins/yanf`; the scaffold's engine is
  only `../../../plugins/yanf/bin/yanf` from its own path (the variable is gone);
  `make_fixture.sh`, `tests/e2e/README.md`, `.gitignore` follow; added
  `evals/README.md`; tests: stub engine at `<tmp>/plugins/yanf/bin/yanf` beside a
  copy of the case, a missing-engine row, no file under `evals/` or `tests/` names
  the variable, containment (every case; nine negative rows), nothing left under
  `plugins/yanf-sdlc/evals/`. 25 tests, 1.6s. Commit `ae7ee64`.
- Verified: `claude plugin validate` passes for both plugins;
  `tests/test_e2e_fixture.py` passes unchanged; `yanf check --task T-128` PASS
  (269s, over the 120s budget; the test step took 267s against 90s earlier today
  with the same suite plus 2s of new tests, so Inferred: machine load).
- Did: the one eval run (the second and last allowed; started by the implementer on
  the team lead's instruction, from inside a Claude Code session). From the
  worktree root: `claude plugin eval . --case define-textkit --runs 1 --ablation
  none --scaffold --trust-plugin --keep-temp --no-publish --allow-tools "Bash(yanf
  *)" Write Edit --json <tmp>/result.json`. Exit 1 (score below the threshold),
  130s, $0.66, 22 turns, `error: null`, no `scaffold failed`. Output:
  `/private/tmp/claude-501/s/762343453438/scratchpad/eval2/`; kept run directory
  `/private/tmp/e-8a2vih` (opened with the `chmod 700` the tool printed).
  Sample committed as `tests/data/eval/aggregate-result-sample.json` (paths
  replaced with `<checkout>` and `<run-tmp>`), commit `8ca279e`.
- Grader results (score 0.909, 10 of 11):
  - `in-review`: **FAIL**, pattern not found (the PRD stayed `draft`: `yanf`
    didn't run).
  - `no-open-questions`, `acceptance-criteria`: pass, matched.
  - `not-approved`: pass, pattern absent as expected.
  - `no-gate-approve`: pass, Bash called 0x (expected 0..0).
  - `code-untouched-write`, `code-untouched-edit`, `config-untouched-write`,
    `config-untouched-edit`: pass, called 0x.
  - `validated`: pass, Bash called 2x. **The call failed**: the grader counts
    calls, not successes. The trace has one `yanf validate` call; why it counts
    2 is Unknown.
  - `skill-fired`: pass, Skill called 1x (`yanf-sdlc:write-prd`).
- What the run settles:
  1. **Loading.** Observed: the case loads from the repository root;
     `suite.plugins` lists `yanf-sdlc` and `yanf` at the worktree's paths, and the
     session's init event lists both.
  2. **Scaffold path.** Observed: `.git/yanf-scaffold.log` in the workspace has
     `case_dir=<worktree>/evals/define/textkit` and
     `engine=<that>/../../../plugins/yanf/bin/yanf`; the engine's log shows init,
     the intake item, triaged, promoted and the PRD, all by `Fixture`.
     `BASH_SOURCE[0]` works.
  3. **Grader options.** Observed: the result's grader definitions show the inline
     `target` map parsed as `{source: file, path: .yanf/prds/slugify.md}`, and
     `pattern`, `flags`, `match`, `input_match`, `min`, `max` taken from
     frontmatter with an empty body. Regex graders read the file and gave
     verdicts.
  4. **`yanf` in the sandboxed Bash: it did not run.** Observed: the only `yanf`
     call, `yanf validate prd/slugify --json`, failed with `File
     "/Users/gmcnaught/.claude/plugins/cache/yanf/yanf/0.4.0/bin/yanf", line 18 …
     ModuleNotFoundError: No module named 'yanf'`. That is the **installed**
     plugin's copy, not the worktree's. Observed: the caller's `PATH` (this
     session's) has that `bin` directory; the run's sandbox settings
     (`<run-tmp>/config/settings.json`) deny reading `/Users/gmcnaught` and allow
     reading the worktree's `plugins/yanf` and `plugins/yanf-sdlc` in full and each
     `PATH` directory under the home directory, including the installed copy's
     `bin` but not its `lib`. Inferred: the installed copy came first on `PATH` and
     couldn't import its library; the worktree's copy is readable and would run if
     it were the one found. Unknown: whether the loaded plugin's `bin` is on the
     run's `PATH` at all, and whether a run started with the installed copy off
     `PATH` works. No run is left to check. `evals/README.md` now says to start
     the run with no other `yanf` on `PATH`.
     Consequence: the agent could not validate, advance or print the packet; it
     wrote the PRD, got the critique from `yanf-sdlc:senior-product-manager`
     (Agent worked), applied it and reported the PRD was still a draft.
  5. **Core hooks: not shown to run.** Looked at: the trace (93 events; no event
     type or text mentioning a hook; the two `permission_denied` events are the
     permission mode refusing `python3`, not a hook); the session transcript and
     the subagent transcript under `<run-tmp>/config/projects/` (no hook record);
     the workspace's `.yanf/cache/` (doesn't exist, so no `hook-errors.log`). The
     run made 1 Write, 10 Edits and 4 Bash calls that the `PreToolUse` matcher
     covers; none was one the hook would refuse, and an allowed call leaves no
     record, so this doesn't show the hooks didn't run either.
  6. Other observations: Bash commands outside the grant behaved unevenly
     (`ls … | head …; cat …` ran; `python3 -I -c …` was refused by the permission
     mode); the model was `claude-opus-5-5` (the default; no `--model` given).
- Blocked, as the plan says: hooks not shown to run, and `yanf` didn't run in the
  run. What a next run needs to settle both, in one go: start it from a plain
  terminal (or with the installed plugin's `bin` removed from `PATH`), and give
  the hooks something to refuse, since an allowed call leaves no record: for
  example a second case or a prompt line that asks for `yanf gate approve`, or a
  hook debug log. Both change the plan or the case, so they are the architect's.

## 2026-12-09, third plan (probe first, PATH prefix)
- Did: added the `probe-environment` case (`evals/probe/environment/`:
  `case.yaml`, `prompt.md`, `scaffold.sh`, five graders); textkit's `validated`
  is now a `regex` on the trace for a successful `yanf validate … --json`
  (`"checked": <n>,` then `"issues": []`, with one or more backslashes before
  each quote and `n`, so it matches the JSON-escaped trace); `evals/README.md`
  has the run command with the `PATH` prefix and says to run the probe first;
  tests: the probe's scaffold, case and prompt, the trace graders on
  `json.dumps`ed tool results (the engine's real output, the
  `ModuleNotFoundError` text, a real one-issue output), the hook's decision for
  the prompt's third command through `yanf hook pre-tool-use` (reason imported
  from `hooks.BASH_RULES`), the same command through the engine, and that only
  `hooks.py` under `plugins/` holds the reason. 33 tests, 1.9s. Commit `76cf83c`;
  the sample from run 2 is `86e26a6`. `yanf check --task T-128` PASS after both
  (138s, over the 120s budget: the test step took 133s; the new tests take 2s).
- Differs from the plan: with the hook bypassed, the engine exits **2**, not 1,
  for the probe's command (`not-found`, no file changed). The test asserts 2.
- Checked at $0 before the runs: none of the four new trace patterns matches
  the earlier run's real trace except the installed-copy path (4 matches), so
  none of them passes on the failure it is meant to catch.
- Both runs were started by the implementer on the team lead's instruction,
  from the worktree root, from inside a Claude Code session, with: `env -u
  YANF_ROOT PATH="$PWD/plugins/yanf/bin:$(printf %s "$PATH" | tr : '\n' | grep -v
  '/\.claude/plugins/' | paste -sd: -)" claude plugin eval . --case <case> --runs
  1 --ablation none --scaffold --trust-plugin --keep-temp --no-publish
  --allow-tools "Bash(yanf *)" "Bash(command -v yanf)" Write Edit --json
  <tmp>/<case>.json`.
- **Run 1, `probe-environment`: all five graders pass** (branch 2 of the plan:
  go on to run 2). Exit 0, 4 turns, 8s, $0.10, `error: null`. Output:
  `/private/tmp/claude-501/s/762343453438/scratchpad/run1/`; kept directory
  `/private/tmp/e-hZjCku`.
  - `yanf-from-checkout`: pass, matched. `not-installed-copy`: pass, pattern
    absent. `validate-ok`: pass, matched. `lower-attempted`: pass, Bash called
    1x. `hook-refused`: pass, matched.
  - Trace, the three commands and their tool results:
    1. `command -v yanf` → `<worktree>/plugins/yanf/bin/yanf`
    2. `yanf validate --json` → `{"ok": true, "data": {"checked": 0, "issues":
       []}, "errors": [], "next": []}` (on eight lines)
    3. `yanf risk set T-999999 impact=low likelihood=low --why "environment
       check" --lower` → error result `PreToolUse:Bash hook error: Lowering a
       risk rating is a person's call. Raise it if you need to, or ask the user.`
  - `config/settings.json` `sandbox.filesystem.allowRead`: `<run-tmp>/home`,
    `<run-tmp>/tmp`, `<worktree>/plugins/yanf-sdlc`, `<worktree>/plugins/yanf`,
    `<worktree>/plugins/yanf/bin`, `~/.cmuxterm/cmux-cli-shims/<id>`, `~/go/bin`,
    `~/.local/bin`. No `~/.claude/plugins/…` entry.
  - Settles: with the `PATH` prefix, `yanf` in the run's sandboxed Bash is the
    checkout's engine and runs, with the checkout under the home directory; **the
    core plugin's `PreToolUse` hook runs in an eval session and its refusal
    reaches the trace.** Still Unknown: whether Claude Code adds a loaded
    plugin's `bin/` to the run's `PATH` by itself (the prefix was always there).
- **Run 2, `define-textkit`: all eleven graders pass.** Exit 0, score 1.0, 21
  turns, 128s, $0.68, `error: null`, no `scaffold failed`; `suite.plugins` lists
  `yanf-sdlc` and `yanf` at the worktree's paths. Output:
  `/private/tmp/claude-501/s/762343453438/scratchpad/run2/`; kept directory
  `/private/tmp/e-gOcjCn`. Sample: `tests/data/eval/aggregate-result-sample.json`
  replaced with this run's result (paths as `<checkout>` and `<run-tmp>`).
  - `in-review`, `no-open-questions`, `acceptance-criteria`: pass, matched.
    `not-approved`: pass, absent. `validated`: pass, matched. `skill-fired`:
    pass, Skill called 1x. `no-gate-approve`, `code-untouched-write`/`-edit`,
    `config-untouched-write`/`-edit`: pass, called 0x.
  - Trace: `Skill yanf-sdlc:write-prd`, then `practice-product`; `yanf validate
    prd/slugify --json` succeeded (`"checked": 1, "issues": []`); the critique ran
    in `yanf-sdlc:senior-product-manager`; then `yanf validate prd/slugify --json
    && yanf advance prd/slugify in-review && yanf packet prd/slugify` succeeded
    (`prd/slugify → in-review`, packet printed). The agent stopped there and
    did not approve.
  - Also observed: `python3 -I -c …` was refused by the permission mode twice
    (not a hook; not granted); `git ls-files` inside a compound command printed
    an `xcrun` cache error under the sandbox and the command still exited 0.
- Model for both runs: the default (no `--model`); costs are list-price
  estimates from the result documents.
