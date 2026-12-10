# T-111 progress

## 2026-12-09

- Did: the `pm-pass` skill and charter (commit `fb102b2`); `docs/pm-schedule.md`
  (new), `docs/cli.md`, `docs/design.md` (commit `4c95891`). Branch
  `yanf/pm-schedule/T-111`, on `main` at `48a03d6`. Nothing pushed.
- **Open, and why the task is blocked: T-107 has not merged.** The plan says
  not to start before it has, and two acceptance criteria compare this text
  with `.github/workflows/pm-pass.yml` on `main`, which doesn't exist yet.
  The workflow text here was taken from T-107's branch, and that branch
  moved during this build: `9e1e0e5` → `f3d7d2c` (harness review fixes: the
  Write entry became `Edit(//tmp/yanf-pm-pass/**)`, seventeen `Bash(...)`
  denials were added, the canary prompt went from five probes to eleven).
  The text now matches `f3d7d2c`. It must be compared again with the file as
  merged; the passages that depend on it are listed below.
- Checked: `claude plugin validate plugins/yanf-sdlc` passed.
  `yanf check --task T-111` PASS on `4c95891` in 145.9 s (over the 120 s
  budget; load average 24), all four checks passed.

### Each command in the skill, beside its `--allowedTools` entry (workflow at `f3d7d2c`)

| Command as the skill writes it | Entry |
|---|---|
| `yanf tracker preflight --json` | `Bash(yanf tracker preflight:*)` |
| `yanf tracker sync --json` | `Bash(yanf tracker sync:*)` |
| `yanf report digest --main --since last-digest --json` | `Bash(yanf report digest:*)` |
| `yanf report digest --main --since <window> --json` | `Bash(yanf report digest:*)` |
| `yanf tracker comment <ref> --key stuck-<date> --body-file /tmp/yanf-pm-pass/<run>-<ref>.md --json` | `Bash(yanf tracker comment:*)` |
| `yanf report post --date <date> --body-file /tmp/yanf-pm-pass/<run>-digest.md --json` | `Bash(yanf report post:*)` |
| Write to `/tmp/yanf-pm-pass/<run>-….md` | `Edit(//tmp/yanf-pm-pass/**)` (file writes are matched by Edit rules) |
| The skill itself, and its one dispatch | `Skill(yanf-sdlc:pm-pass)`, `Agent(yanf-sdlc:pm-pass)` |

Read, Grep and Glob have no entry: the pass relies on Claude Code allowing
reads in the working directory without a rule in `dontAsk` mode. Not
verified here; a scheduled run is the first evidence. `Read(.git/**)` and
`Read(//proc/**)` are denied, and the pass reads neither.

The three entries with no command in the skill (`tracker pull`,
`report clusters`, `proposal new`) don't exist on `main`; the skill names
five commands and every count says five.

Both prompts in `docs/pm-schedule.md` are in the workflow at `f3d7d2c` word
for word (compared by script against the parsed YAML). Neither the skill nor
the charter has a here-document, a standard-input body file, or text about
trying another route. The charter's `tools` line is unchanged; the skill has
no `allowed-tools`.

### To re-check against the workflow once T-107 is on `main`

- `docs/pm-schedule.md`: both prompts; the canary table (seven denied, one
  write, preflight, version, the hook's denial); `17 13 * * 1-5`;
  `YANF_RELEASE_TAG`; the environment `yanf-unattended`; `YANF_PM_SCHEDULE`;
  30 minutes, 60 turns; the "Canary report" step.
- `docs/design.md` §9.1: the allowed and denied lists; 13:17 UTC; the four
  token permissions.
- The table above.

### Where the code differs from the task or PRD (documented as the code has it)

- **The secret is an environment secret, not a repository secret.** The
  task's item 8.2 says repository secret; the epic's owner's step 5 and the
  workflow use the `yanf-unattended` environment. The doc follows the
  workflow.
- **A hand run after `account_id` is set posts nothing** (exit 2 `config`),
  not a second comment (carried from T-108's review). The doc says so and
  gives the way to run by hand: start the workflow with `canary` unticked.
  `--since last-digest` fails the same way, so a local hand run stops at the
  digest step; the skill names that stop.
- **The plugin reference** is the release tag's clone
  (`YANF_RELEASE_TAG`), not a marketplace URL at a ref.
- `docs/design.md` had no sentence saying an installation token isn't
  supported (the carried item names it); only `docs/cli.md` did, in three
  places, all corrected. §7 and §9.1 of the design now say what is
  supported.
- `yanf report digest --help` still describes `--since` without
  `last-digest` (`cli.py`, outside this task's scope).

### Decided

- Body files are named from the digest's `as_of` (`<run>`), so each pass
  writes new files and a second pass the same day doesn't meet an existing
  one (Write on an existing file needs a read first).
- The skill forbids anything in front of or joined to a `yanf` command (no
  `cd`, variable, path, `&&`, pipe, redirect, `--root`): the workflow's
  rules match the start of the command, and `cd`, `echo` and the like are
  now denied outright.
- The skill and charter say a hook denies approvals and nothing else about
  hooks; a denied call of any kind ends the pass.
- `gh api 'users/github-actions[bot]' --jq .id` was run once (a public
  read): it printed `41898282`, the engine's `GITHUB_ACTIONS_BOT_ID`.
- Stated as documented, not observed: everything a run does in Actions; that
  the setup token has Anthropic's key prefix (so the body check refuses it);
  how the action reports a missing secret.
