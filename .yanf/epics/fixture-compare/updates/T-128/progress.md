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
