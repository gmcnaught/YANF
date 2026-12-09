# T-128 re-plan: load-only probes of `claude plugin eval` (2026-12-09)

Run by the architect for the containment-root re-plan. Claude Code 2.1.340
(`claudeVersion` in every result below). `<scratch>` is the session scratchpad,
`/private/tmp/claude-501/s/217301332734/scratchpad`.

## Setup

- `git archive -o <scratch>/plugins.tar HEAD plugins/yanf plugins/yanf-sdlc`
  (this checkout's `HEAD`, 2026-12-09), extracted into `<scratch>/probeA/`.
- `<scratch>/probeA/evals/define/probe/case.yaml`:

  ```yaml
  schema_version: "1.1"
  name: probe-root
  tags: [probe]
  plugins: ["../../../plugins/yanf-sdlc", "../../../plugins/yanf"]
  context:
    scaffold_script: scaffold.sh
  execution:
    prompt: "Say hi."
    max_turns: 1
    timeout_seconds: 30
    allowed_tools: [Read]
  graders:
    - name: hi
      type: regex
      pattern: "hi"
  ```

- `scaffold.sh` beside it: writes `$0`, `BASH_SOURCE[0]`, `pwd` and `env | sort` to
  `<scratch>/logs/scaffold-$$.log`, then `exit 1`, so no run reaches the agent.
- Every run had `ANTHROPIC_BASE_URL=http://127.0.0.1:9` (a closed port) and
  `--runs 1 --ablation none --scaffold --trust-plugin --no-publish
  --max-cost-usd 0.01`, plus `--output-dir`/`--json` under `<scratch>`.

## Probes and output (from each run's `--json` result)

| Probe | Command (cwd) | Result |
|---|---|---|
| A: root-level suite | `claude plugin eval . --case probe-root …` (cwd `probeA`), with `YANF_SCAFFOLD_ENGINE=/probe/yanf EVAL_SCAFFOLD_ENGINE=/probe/eval` exported | `suite.root` `probeA`; `suite.plugins` = `probeA/plugins/yanf-sdlc`, `probeA/plugins/yanf`; case error `scaffold failed (exit 1)`; turns 0; `costUsd` 0 |
| B: symlink | `ln -s ../yanf plugins/yanf-sdlc/core-link`; case in `plugins/yanf-sdlc/evals/define/probe-link/` with `plugins: ["../../..", "../../../core-link"]`; `claude plugin eval . --case probe-link …` (cwd `probeA/plugins/yanf-sdlc`) | refused at load: `plugins entry "../../../core-link" resolves to …/probeA/plugins/yanf, outside the containment root …/probeA/plugins/yanf-sdlc`; `cases: []`; cost 0 |
| C: outside entry | case in `probeA/evals/define/probe-out/` with `"../../../../outsideplug/yanf"` (a copy outside `probeA`); `claude plugin eval . --case probe-out …` (cwd `probeA`) | refused at load: `… resolves to <scratch>/outsideplug/yanf, outside the containment root <scratch>/probeA`; `cases: []`; cost 0 |
| D: like this repo | `probeA` given this repo's `.claude-plugin/marketplace.json` and `git init -b main`; `claude plugin eval <scratch>/probeA --case probe-root …` (cwd `<scratch>`) | same as A: both plugins in `suite.plugins`, `suite.root` `probeA`, `scaffold failed (exit 1)`, turns 0, cost 0 |

Exit codes weren't captured (the commands piped into `tail`); the JSON results
above are the record.

## Scaffold environment (probes A and D)

- `$0` and `BASH_SOURCE[0]`: `<scratch>/probeA/evals/define/probe/scaffold.sh`.
- Working directory: `/private/tmp/e-<random>/home/cwd` (the run's workspace).
- Variable names present, all of them: `GIT_CONFIG_NOSYSTEM HOME NODE_ENV PATH PWD
  SHLVL TEMP TERM TMP TMPDIR USERPROFILE USER_TYPE _`. `HOME`, `TMP`, `TEMP`,
  `TMPDIR` and `USERPROFILE` point under `/private/tmp/e-<random>/`. `PATH` is the
  caller's.
- Probe A exported `YANF_SCAFFOLD_ENGINE` and `EVAL_SCAFFOLD_ENGINE`; neither was in
  the scaffold's environment. Only those two names were tried.

## How the probes differ from a run in this checkout

- The copies were under `/private/tmp`, not under the home directory, so they say
  nothing about the run's sandbox reading a checkout under `$HOME`.
- They held only `plugins/yanf` and `plugins/yanf-sdlc` (plus, in D, the
  marketplace file): no `.claude/`, no `CLAUDE.md`, no `yanf.toml`, no `.yanf/`.
- No run reached the agent, so they show nothing about PATH or hooks inside a run,
  or about grader options beyond a literal `regex` pattern.
- The probe files are throwaway and not kept anywhere in this repository.
