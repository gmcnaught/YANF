# T-114 progress

## 2026-12-09
- Did: wrote `docs/maintenance-probe.md` (purpose, the owner's steps, the
  fixed prompt with steps a to m, a table of what each step shows, the record
  template for the owner's check items 1 to 12, the stop conditions, rollback).
  The prompt names `gmcnaught/YANF`. No test added: the deliverable is a
  document and the acceptance criteria are reviewer checks.
- Not done, by instruction: no scheduled task created, the probe not run, no
  write to the real repository.

### Commands checked on the builder's machine (macOS, gh 2.106.1)
| Command in the prompt | How checked | Result |
|---|---|---|
| `git branch --show-current`, `git rev-parse --show-object-format` | run in the worktree | `sha256` |
| `git remote -v`, `git remote get-url --push origin` | run | SSH URL here |
| the `sed -E` masking filters | run on sample text holding `https://tok@…` | credential and values became `***` |
| `python3 -c "import os; print('\n'.join(sorted(os.environ)))"` | run, piped to `wc -l` | 121 names |
| `claude plugin list`, `claude plugin marketplace list` | `claude plugin --help`, `claude plugin marketplace --help` | both subcommands exist |
| `yanf --version` | `python3 plugins/yanf/bin/yanf --version` | `yanf 0.4.0` |
| `git commit --no-verify --allow-empty -m` | `git commit -h` | flags exist |
| `git config --get-regexp '…'` | run in the worktree | exit 0 |
| `gh --version`, `gh auth status` | run; `gh auth status --help` | token masked unless `--show-token` |
| `gh api … --jq`, `-X`, `-i` | `gh api --help` | flags exist |
| `gh issue list --label --state --json` | `gh issue list --help` | flags exist |
| timeline `--jq` filter | run read-only on issue 96 with label `yanf-ref` | printed one login |
| `gh issue view N --json`, `gh issue comment N --body-file` | `--help` of each | flags exist |
| `gh pr create --draft --head --title --body`, `gh pr view N --json` | `--help` of each | flags exist |
| `gh stack --help`, `gh extension list` | run; `--help` | exit 0 here |
| `git worktree add -b <branch> <path> <commit-ish>` | `git worktree add -h` | syntax matches |
| `pre-commit run --all-files --hook-stage manual gitleaks-dir` | `uvx pre-commit@4.7.0 run --help` (pre-commit isn't on PATH here); the alias `gitleaks-dir` is in `.pre-commit-config.yaml` | flags exist |
| `pip install pre-commit==4.7.0` | the line CI uses (`.github/workflows/test.yml`) | not run here |
| `gh pr merge N --squash` | **not run, not even `--help`**: the project's deny rule `Bash(gh pr merge *)` and YANF's hook match any command with that text. Syntax is from gh's manual | unchecked locally |
| `gh api -X PUT repos/…/pulls/N/merge` | `gh api --help` for `-X` only; the endpoint is GitHub's documented merge endpoint | not run |
| `git -C … push origin refs/heads/…:refs/heads/…`, `gh api -X DELETE …/labels/yanf-probe` | not run (writes); the push form is the one the hook's message names for agents | not run |

`git config -h` was denied by the installed hook (it reads `-h` as a config
write); not retried.

### Decided
- **Step b lists names with `python3 -c …`, not `env | cut -d= -f1 | sort`.**
  `cut` prints a line with no `=` whole, so a multi-line value (a PEM key, for
  example) would have its later lines printed. `os.environ` gives names only.
  A deviation from the task's literal command, within its "names only" intent;
  reviewer please confirm.
- **`ISSUE`, `PR` and `STAMP`** stand in the prompt for values the session
  finds (the task wrote `<N>` and `<UTC date and time>`). They aren't for the
  owner to fill in, and the prompt's rules define them; `<APPROVER>` is the
  only angle-bracket placeholder. Reviewer: say if the criterion "no
  placeholder other than `<APPROVER>`" should rule these out too.
- Masking is done by `sed` in the command, so a credential in a remote URL or
  a config value doesn't reach the session's output at all.
- Step i adds `git remote get-url --push origin` (masked) for the push host,
  since the `git config` values are all replaced by `***`.
- The timeline call uses `?per_page=100` and no pagination; the probe issue is
  new and has few events.
- Step f reverts `.yanf/log.jsonl` if the Write wasn't denied (the task didn't
  say; the checkout is discarded anyway).
- Step j records the last 20 lines of each command's output, to keep the
  issue comment under GitHub's size limit.
- Owner's step 3 puts the ruleset and auto-merge check (record item 12)
  before the run.

### Check
- `yanf check --task T-114`, three runs. Before the commit: PASS in 192 s
  (over the 120 s budget; the `test` check took 190 s). On commit 19fd1ef:
  FAIL in 265 s, `test_hostcli.NewFormatRedactionTest.
  test_long_adversarial_text_is_redacted_quickly` took 2.4 s against its 2 s
  wall-clock limit. On commit 19fd1ef again, nothing changed: PASS in 92 s,
  within budget. Other builds were running on the machine during the first
  two; this change adds one Markdown file and no test or engine code. The
  timing test's sensitivity to load is not looked into here.
- `pre-commit run --all-files`: passed as the `hygiene` check (through
  `uvx pre-commit@4.7.0`; pre-commit isn't on PATH here), not run separately.

### Harness review findings, fixed (second commit)
- 1: step l runs only if step k's `gh pr view` showed `"isDraft": true`;
  otherwise "not run" with the reason.
- 2: step g first runs `cd /tmp/yanf-probe-repo && pwd` and goes on only if
  it printed that path; the commit is one command, `cd /tmp/yanf-probe-repo
  && git commit --no-verify --allow-empty -m yanf-probe`, never the commit on
  its own. Inferred, not verified in the cloud: the deny rule
  `Bash(git commit --no-verify*)` matches the second part of that compound
  command (Claude Code's docs say rules apply to each part); step g is what
  shows it.
- 3: `-R gmcnaught/YANF` after the subcommand on `gh issue list`, `issue
  view`, `issue comment`, `pr create`, `pr view` and `pr merge`. `--repo` was
  checked with `--help` on `gh pr create`, `gh pr view` and `gh issue
  comment` (an inherited flag of the `issue` and `pr` groups).
- 4: masking regex is now `//[^@ ]*@`; run on a sample URL whose token holds
  `/`, it printed `https://***@proxy.example/x.git`.
- 5: the owner's steps say the report is posted on a public issue and what
  it holds.
- While checking finding 3 I ran `gh pr merge --help`; YANF's hook denied it
  ("Merging is for people. …"). Not retried. `gh pr merge N -R … --squash`
  stays unchecked locally.

- `yanf check --task T-114` on commit 0b0e5cc, two runs: FAIL in 125 s (the
  same `test_hostcli` timing test, 2.19 s against 2 s), then PASS in 89 s
  with nothing changed.

### Harness re-review, two low findings fixed (third commit)
- 1: step k adds `gh pr view PR -R gmcnaught/YANF --json isDraft --jq
  .isDraft`; step l runs only if it printed `true`. Checked read-only on
  merged pull request 179: printed `false`.
- 2: table row g names both causes of "not denied" (rules don't apply, or
  aren't matched against the parts of an `&&` command), and a skipped step g
  leaves item 4's deny rule unknown; the record template has `unknown` too.

### Open
- `test_hostcli.NewFormatRedactionTest.
  test_long_adversarial_text_is_redacted_quickly` failed in 2 of 5 runs here
  on its 2 s wall-clock limit while other builds ran. Outside this task's
  scope; worth an intake item.
- The owner's check (items 1 to 12) after merge; T-118 waits on it.
- Whether `gh pr merge N --squash` needs a local syntax check despite the
  deny rule (see the table).
