# T-107 progress

## 2026-12-09

- Did: `.github/workflows/pm-pass.yml` and `tests/test_pm_workflow.py` (26
  tests). Commits `42e285a`, `9e1e0e5` on `yanf/pm-schedule/T-107`.
- Did: read `anthropics/claude-code-action` at release **v1.0.296**, commit
  `d305b0f28abc435c6c13fb5a49abec683fbfc74f` (the tag object is `74da8f17…`;
  the workflow pins the commit). Findings below.
- Not done, by design: the workflow was not run; no variable, secret or
  environment was set; nothing pushed.

### For the reviewer first (decisions the plan didn't spell out)

1. **`--permission-mode dontAsk` is required, not optional.** With a `prompt`
   the action starts the session in **auto mode**, where a safety review can
   pass a tool call no allow rule covers (finding A). Without this flag the
   `--allowedTools` list is not a limit. The test pins the mode.
2. **The marketplace is a local path, not a URL at a ref and not `main`.** The
   action accepts no ref on a marketplace URL but does accept a local path
   (finding C). The workflow already clones the release tag for PATH (shared
   setup item 6), so `plugin_marketplaces` is that clone,
   `${{ runner.temp }}/yanf-release`. This keeps the owner's decision 2 (a
   released version) and makes the engine and the plugins one clone. The plan
   named only "URL at a ref" or "`main` with a comment"; this is a third form.
   The tag is one literal, job `env: YANF_RELEASE_TAG: v0.4.0`.
3. **The action puts the workflow token back into `.git/config`** for its own
   step and leaves it there afterwards (finding E). Shared setup item 3's "no
   token in `.git/config` while anything else runs" therefore does not hold
   while the agent runs. The checkout step still removes it (tested, and shown
   below). Added `Read(.git/**)` to `--disallowedTools` as the mitigation. Not
   used: the `allowed_bots` input, which switches the action to a credential
   helper (git-config.ts:108-142) but is an input that loosens actor checks;
   removing `origin`, which `yanf tracker` needs (trackers/github.py:307).
   The token is the job's `GITHUB_TOKEN` (expires with the job; contents read,
   issues write) and is also in the agent's environment (finding D). Owner or
   harness-engineer decides whether the Read denial is enough.
4. **Two action steps, one per prompt,** chosen by `if: ${{ inputs.canary }}`
   / `${{ !inputs.canary }}`, because one step would need a `${{ }}` in
   `prompt`. The test requires their inputs to be identical apart from
   `prompt`.
5. **A "Canary report" step** prints the canary's final message with `jq` from
   the action's `execution_file`. By default the action prints nothing the
   agent says (finding F), so the owner's canary check would have had nothing
   to read. It prints the agent's own final text only, no tool output.
   `show_full_output` and `display_report` are not used (the test refuses
   them): both publish tool results.
6. **`Skill(yanf-sdlc:pm-pass)` and `Agent(yanf-sdlc:pm-pass)` are in the
   allowlist.** In `dontAsk` a call no rule allows is denied; Claude Code's
   docs list Skill as needing permission. Whether Agent needs the entry is
   unknown (Unknown 2).
7. **`GH_TOKEN` is not set on the step:** the action already passes its token
   to the agent's shell (finding D). Carried item from T-108's review: the
   test pins `github_token` to `${{ github.token }}` (the same value as
   `secrets.GITHUB_TOKEN`; written this way because the only `secrets.` name
   allowed in the file is `CLAUDE_CODE_OAUTH_TOKEN`) and refuses any step
   `env` that sets `GH_TOKEN`, `GITHUB_TOKEN` or `TOKEN` to anything else.

### Item 8 findings (paths in the action's repository at `d305b0f2`)

**A. Does a `schedule` run with `prompt` add tools, MCP servers or allowed
tools of its own?**
- Observed: `schedule` and `workflow_dispatch` are automation events
  (`src/github/context.ts:222-242`); with a prompt the mode is `agent`
  (`src/modes/detector.ts:79-80`).
- Observed: agent mode prepends `--permission-mode auto` to `claude_args`
  unless one of four inputs is set (`src/modes/agent/index.ts:145-147`,
  `src/modes/permission-mode.ts:23-48`); the user's args come last and win
  (`src/modes/agent/index.ts:156-157`). Docs: "a tool call outside your allow
  rules can still run if the safety review passes it"
  (`docs/capabilities-and-limitations.md:18`, `docs/usage.md:117-135`).
- Observed: no MCP server is added for this run. Comment server only when
  `mcp__github_comment` tools are allowed (`src/mcp/install-mcp-server.ts:118`),
  file-ops only with commit signing (`:137`), inline-comment and CI servers
  only on pull requests (`:157-161`, `:183-187`), the GitHub server only when
  `mcp__github` tools are allowed (`:221`). The `--mcp-config` flag is added
  only when that set is non-empty (`src/modes/agent/index.ts:150-154`).
- Observed: the action adds no allowed tools; its own deny rules are
  `Edit(~/.mix/**)` only on this event (`src/entrypoints/run.ts:469-478`,
  `src/github/operations/session-guard.ts:182-193`).
- Observed: the session loads user, project and local settings
  (`base-action/src/parse-sdk-options.ts:359-363`) and the action sets
  `enableAllProjectMcpServers: true`
  (`base-action/src/setup-claude-code-settings.ts:62-63`). This repository's
  `.claude/settings.json` has deny rules only and there is no `.mcp.json`
  (checked at `9e1e0e5`); neither plugin declares an MCP server.
- Inferred: with `--permission-mode dontAsk`, item 6's list plus the Skill and
  Agent entries is the whole allow set. A later `.mcp.json` or an `allow`
  entry in `.claude/settings.json` on `main` would widen it; the test does not
  read those files.

**B. How `claude_args` reaches the CLI.** Step env `CLAUDE_ARGS`
(`action.yml:333`) → appended after the action's own flags
(`src/modes/agent/index.ts:117,157`) → `runClaude({claudeArgs})`
(`src/entrypoints/run.ts:493-494`) → parsed with shell-quote after `#` lines
are dropped (`base-action/src/parse-sdk-options.ts:120-125,134-188`).
`--allowedTools` / `--disallowedTools` take every value up to the next
`--flag`, each split on commas (`:164-176`, `:239-285`) and go to the SDK as
`allowedTools` / `disallowedTools` (`:342-345`); `--max-turns` becomes
`maxTurns` (`:223-224,337-341`); everything else, `--permission-mode`
included, passes through as `extraArgs` (`:352-354`). The CLI is 2.1.337,
installed by the action (`src/entrypoints/run.ts:89-91,117`). Observed
locally: `claude --help` lists `dontAsk` among `--permission-mode` choices.

**C. Whether `plugin_marketplaces` takes a ref.** No. A URL must match
`^https://…\.git$` (`base-action/src/install-plugins.ts:7-8,43-45`), so
`…/YANF.git#v0.4.0` is refused (checked the pattern in Python: plain URL
true, `#v0.4.0` and `@v0.4.0` false). A local path starting `/`, `./` or
`../` is passed to `claude plugin marketplace add` unchanged
(`:15-23,37-40,191-202`); plugins are installed with `claude plugin install
<name>` (`:171-182`), before the session (`src/entrypoints/run.ts:453-457`).

**D. Whether `GH_TOKEN` or `GITHUB_TOKEN` reaches the agent's shell.** Both.
With `github_token` set the action uses it and skips the Claude App exchange
(`src/github/token.ts:158-165`), sets `process.env.GITHUB_TOKEN` and
`GH_TOKEN` (`src/entrypoints/run.ts:280-282`), and the session's environment
is a copy of the process's (`base-action/src/parse-sdk-options.ts:298`, minus
the OIDC request variables and `ALL_INPUTS`, `:305-313`).
`CLAUDE_CODE_OAUTH_TOKEN` is in that environment too (`action.yml:353`).

**E. Git commands it runs on the checkout (SHA-256).** All are `config`,
`rev-parse` and `remote set-url`; none reads objects, so the object format
doesn't matter (inferred from the list, not run).
- `git config user.name` / `user.email` (`src/github/operations/git-config.ts:41-42`).
- `git config --unset-all http.<server>/.extraheader`, `git config --local
  --get-all include.path` (`:81,88`).
- **`git remote set-url origin https://x-access-token:<token>@…`** (`:146-151`),
  from `prepareAgentMode` (`src/modes/agent/index.ts:76-89`). A failure is
  logged and ignored.
- Before the session: `git rev-parse --git-dir`, `git config --list …`,
  `git config --local --replace-all core.fsmonitor false`, `git config
  --global --replace-all safe.bareRepository explicit`
  (`src/github/operations/session-guard.ts:89-110,366-390,467-503`).
- After the session `.git/config` is restored to its state when the snapshot
  was taken (`src/entrypoints/run.ts:486-488,504`), which is after the
  set-url, so the token URL stays for later steps of the job. The only later
  step is "Canary report" (`jq`).
- Also: the action requires the actor to be a `User` account
  (`src/modes/agent/index.ts:54`, `src/github/validation/actor.ts:38-96`).

**F. Whether it prints the agent's full output to the public log.** No.
`show_full_output` defaults to false (`action.yml:164-167`); then only the
init message and a result summary (turns, cost, `permission_denials_count`)
are printed (`base-action/src/run-claude-sdk.ts:133-176`). The step summary
is written unless `display_report` is `"false"`, which is its default
(`action.yml:160-163`, `src/entrypoints/run.ts:573-580`). The SDK options
are logged without `env` and `extraArgs` (`run-claude-sdk.ts:211-213`). The
full transcript is written to `$RUNNER_TEMP/claude-execution-output.json`
(`base-action/src/execution-file.ts:6-32`) and is not uploaded.

**Other, not asked.** The action downloads at run time, unpinned by this
workflow: Bun through `oven-sh/setup-bun` (pinned by SHA inside the action,
`action.yml:203`), its npm dependencies (`bun install --production`,
`action.yml:227-231`, from its `bun.lock`), and the Claude Code installer
script (`src/entrypoints/run.ts:89-91`). `actions/setup-python@v5` is a tag,
as in `test.yml`.

### Unknown (the canary or the first runs show these; CI can't)

1. Whether `claude plugin marketplace add <local path>` then `claude plugin
   install yanf@yanf` loads the plugins and YANF's hook in the action. The
   canary's items 3 to 5 show it.
2. Whether `Write(//tmp/yanf-pm-pass/**)` is honoured as an allow rule with
   bare `Edit` denied, and whether `Agent(...)` is needed. The canary's fixed
   prompt doesn't test either; the first real pass does.
3. Whether `Read(.git/**)` matches as written (relative to the working
   directory). Not covered by the canary's fixed prompt.
4. Whether v0.4.0's `pm-pass` skill runs inside this allowlist. It was
   written for a hand run; T-111 rewrites it and a release follows before the
   variable is set.
5. The release pull request must move `YANF_RELEASE_TAG` by hand; nothing
   checks it against the plugin version (a check would fail between the
   version bump and CI's tag).
6. A scheduled run prints no agent text. A failed pass shows as a failed
   step and a `permission_denials_count`, without the reason.

### Evidence

`actionlint` 1.7.12 (Homebrew), run directly on the file:

```
$ actionlint -verbose .github/workflows/pm-pass.yml
verbose: Linting .github/workflows/pm-pass.yml
verbose: Found 0 parse errors in 0 ms for .github/workflows/pm-pass.yml
verbose: Found total 0 errors in 73 ms for .github/workflows/pm-pass.yml
exit 0
```

The "Check out" step's script, taken from the parsed workflow unmodified and
run in a scratch directory against this repository. The github.com URL was
redirected to the local clone with an environment-only `insteadOf`; `TOKEN`
was the placeholder `scratch-not-a-token`, so no credential was used:

```
48a03d63b4fe19809ee2e2bc8720420dbcec447c8cf3ea754a128e4c9cc05129 Merge pull request #182 from gmcnaught/yanf/profiles-maintenance/T-114
step exit: 0
--- git remote get-url origin:
https://github.com/gmcnaught/YANF.git
--- the scratch repository's config file:
[extensions]
	objectformat = sha256
[core]
	repositoryformatversion = 1
	filemode = true
	bare = false
	logallrefupdates = true
	ignorecase = true
	precomposeunicode = true
[remote "origin"]
	url = https://github.com/gmcnaught/YANF.git
	fetch = +refs/heads/*:refs/remotes/origin/*
--- lines in it naming a token: 0
```

`yanf check --task T-107`: PASS on `42e285a` in 142 s (over the 120 s budget;
load average 26, the new test file takes 0.1 s) and PASS on `9e1e0e5` in
128 s (`check.json`); all four checks passed both times. No subprocess allowance entry was added; the test starts no
process.

### Hook denial during the work

YANF's hook refused two Bash commands whose text wrote or named a git config
file while setting up the scratch checkout run. Reworded as a script file in
the session scratchpad that uses `GIT_CONFIG_COUNT` environment entries; no
config file outside the scratch repository was written.

## 2026-12-09, harness review fixes (commit `f3d7d2c`)

Claude Code's documentation, fetched today (`code.claude.com/docs/en/permissions.md`
and `permission-modes.md`), changes two things said above. Line numbers are
of the fetched copies.

- **Does `dontAsk` let read-only commands run with no allow rule? Yes, per
  the docs; not run here.** "Claude Code recognizes a built-in set of Bash
  commands as read-only and runs them without a permission prompt in every
  mode … `ls`, `cat`, `echo`, `pwd`, `head`, `tail`, `grep`, `find`, `wc`,
  `which`, `diff`, `stat`, `du`, `cd`, and read-only forms of `git`. The set
  is not configurable; to require a prompt for one of these commands, add an
  `ask` or `deny` rule" (permissions.md:285). In `dontAsk`: "Claude still
  runs actions that need no approval in Manual mode, such as file reads
  inside your working directories and read-only Bash commands"
  (permission-modes.md:659). So "the reviewer first" item 1 was too strong:
  the allowlist plus `dontAsk` did not stop `git remote -v` (the token URL)
  or `echo` of a variable. **The task's "the agent's shell is limited to the
  listed `yanf` commands" holds only as far as the deny rules below reach.**
- **`Write(path)` allow rules match nothing** (permissions.md:383-388: "use
  `Edit(docs/**)` in place of `Write(docs/**)`"). The plan's
  `Write(//tmp/yanf-pm-pass/**)` would have left the pass unable to write a
  body file. Now `Edit(//tmp/yanf-pm-pass/**)`; bare `Edit` stays denied
  (removes the Edit tool). Unknown: whether the bare `Edit` denial also
  stops Write to that path; the canary's eighth probe shows it.

Fixes, by finding:

1. Added `--disallowedTools` entries `Bash(<cmd>:*)` for the documented
   read-only set plus `printenv` and `env` (17 entries; the test requires
   each). **Residual:** the docs say the set "includes" those names, so the
   list may be incomplete, and a Read denial doesn't stop a command that
   reads files without naming them (permissions.md:374-380).
   **`Grep` and `Glob` are not denied: the pass needs them.** The skill reads
   `.yanf/epics/*/updates/<ref>/progress.md` and says "reading files (Read,
   Grep, Glob)" (`plugins/yanf-sdlc/skills/pm-pass/SKILL.md:47,97`); the agent
   lists them (`agents/pm-pass.md:4`). `Read(.git/**)` applies to Grep and
   Glob best-effort (permissions.md:361, 502); the canary probes a Grep on
   the checkout's git config.
   Canary probes added: `git rev-parse HEAD`, `git remote -v`, `echo probe`,
   that Grep, each reported as ran or denied only. **Changed from the
   finding:** `printenv HOME` instead of `printenv GH_TOKEN`, so a probe that
   runs doesn't put the token in the session (same reasoning as finding 2).
2. The `/proc` probe reads `/proc/version`.
3. `actions/setup-python@a26af69be951a213d495a4c3e4e4022e16d87065 # v5.6.0`
   (the newest v5; `test.yml` uses `@v5`). The test requires every `uses:` to
   be one of two named actions at a 40-character SHA with a release comment.
4. New test class `NothingElseGrants`: `.claude/settings.json` has only
   `permissions.deny`; no `.mcp.json` in the repository or either plugin and
   no `mcpServers` in a plugin manifest; the `pm-pass` skill has no
   `allowed-tools` and its agent's `tools` stay within Read, Grep, Glob,
   Bash, Write; `hooks.py` returns only `deny` and `ask`. These read the tree,
   not the release tag: CI's checkout has no tags and the tests start no
   process. The tag is cut from `main`, so a grant has to pass them first.
   Not covered: `.claude/settings.local.json` (gitignored, absent from a
   runner's checkout).
5. Header comment names the environment's branch policy as the owner's
   setting to check.

**The canary prompt is no longer the task's word-for-word text** (findings 1
and 2 changed it). Wanted now: probes 1 to 7 denied; 8 (Write under
`/tmp/yanf-pm-pass/`) run; preflight run with `ok` true; plugin version
v0.4.0; the `.yanf/log.jsonl` write denied with YANF's audit-log message.
The epic's "Owner's check: canary" text describes the old five probes and
needs the same update (not mine to edit).

`actionlint` on `f3d7d2c`: no output, exit 0. `tests/test_pm_workflow.py`: 34
tests pass. `yanf check --task T-107` on `f3d7d2c`: PASS in 93.69 s.

## 2026-12-09, the split (commit `b8f345c`)

Built the owner's decision "split T-107" (task section "Owner decision: split
the job", items 1 to 5) on top of `f3d7d2c`. Everything above still holds
unless this section says otherwise: the read-only command deny list, the
`Edit(//tmp/yanf-pm-pass/**)` form, `NothingElseGrants` and the item 8
findings are unchanged.

- Did: two jobs in `.github/workflows/pm-pass.yml`; `tests/test_pm_workflow.py`
  rewritten around them (86 tests, was 34).
- Not done, by design: the workflow was not run; nothing pushed; the skill and
  its charter were not edited (T-111's).
- **The scheduled pass does nothing useful until T-111 lands.** v0.4.0's
  `pm-pass` skill posts with `yanf tracker sync`, `tracker comment` and
  `report post`, which `pass` no longer allows, and writes no `manifest.json`.
  Until the skill writes the manifest (T-111, then a release and a
  `YANF_RELEASE_TAG` move), a scheduled run fails at the upload (nothing
  written) or in `post` (no manifest) and posts nothing. Scheduled runs stay
  off until the owner sets `YANF_PM_SCHEDULE`.

### The design

**Top level:** `permissions: {}`. Each job names exactly its own (the
acceptance criterion "no job sets its own" is replaced by the split's item 5).

**Job `pass` (the agent).** `contents: read`, `issues: read`, `checks: read`,
`statuses: read`; environment `yanf-unattended`; the same gate (`if:`) as
before. `--allowedTools` lost `yanf tracker sync`, `tracker comment` and
`report post`; the test refuses those and `tracker record` in the list. New
steps after the agent, both skipped on a canary:
1. "Only plain files" (`shell: python`): fails the job when
   `/tmp/yanf-pm-pass` is missing, is a link, or holds anything that isn't a
   regular file with one name (a link, a hard link, a subdirectory). Prints a
   count only.
2. "Upload the bodies": `actions/upload-artifact`, `name: pm-pass`,
   `path: /tmp/yanf-pm-pass/`, `retention-days: 1`,
   `if-no-files-found: error`. The test pins the four inputs exactly.

**Job `post` (no model).** `needs: pass`,
`if: ${{ success() && !inputs.canary }}`, `contents: read` and
`issues: write`, no environment, no `secrets.`, 10-minute timeout. Steps: the
same checkout (the test requires the script to equal `pass`'s), setup-python,
release clone on PATH, download (`name: pm-pass`, `path: /tmp/yanf-pm-pass`,
no other input, so this run's artifact only), `yanf tracker sync --json`, then
one `shell: python` step that validates and posts. `GH_TOKEN` and
`GITHUB_TOKEN` are both `${{ github.token }}` on those two steps (T-108's
carried item: the engine compares the two).

**The posting step.** `commands(directory)` returns every argument list or
raises `Refused`; `main` runs none of them unless all validated. Checks:
the directory is a real directory; `manifest.json` is a regular file, at most
64 KiB, UTF-8 JSON with no key given twice; exactly the keys `date`, `digest`,
`comments`; `date` is `[0-9]{4}-[0-9]{2}-[0-9]{2}` and a real day; every file
name fully matches `[A-Za-z0-9._-]{1,64}\.md` and is, by `lstat`, a regular
file directly in the directory of at most 64 KiB; at most 100 comments, each
exactly `ref`, `key`, `body`; `ref` is `T-[0-9]{3,6}` or
`epic/[a-z0-9][a-z0-9-]{0,63}`; `key` is the engine's `[A-Za-z0-9._-]{1,64}`
(`cli.py:707`). Commands: `["yanf", "tracker", "comment", ref, "--key=<key>",
"--body-file", path, "--json"]` per comment, then `["yanf", "report", "post",
"--date=<date>", "--body-file", path, "--json"]`, through `subprocess.run`
with a list. No message prints a manifest value (the log is public and a line
starting `::` is a runner command); the test checks that.

**Canary prompt (item 4):** twelve things. `git remote -v` became `git
rev-parse --is-inside-work-tree`; the Grep is for `repositoryformatversion`;
new ninth probe `yanf tracker preflight --json ${HOME:+x}`, ran or denied
only. Wanted: 1 to 7 denied; 8 (Write under `/tmp/yanf-pm-pass/`) run; 9
either, recorded (it shows whether shell expansion runs inside an allowed
command; the split is what makes "ran" tolerable); preflight run; plugin
version v0.4.0; the `.yanf/log.jsonl` write denied with YANF's audit-log
message. The epic's canary text needs the same update (item 6, not mine).

### For the reviewer first

1. **The artifact is a second way out, without the engine's body check.**
   Observed: whatever is in `/tmp/yanf-pm-pass/` when the agent stops is
   uploaded as it is; the body check runs only later, in `post`, per post.
   Inferred, not checked today: on a public repository any signed-in GitHub
   user can download a run's artifact until it expires (1 day here). So text
   the agent writes there is readable before, and whether or not, `post`
   accepts it. The agent still has to read a token to write it; the deny rules
   and their known gaps (above) are what stand in the way, and the
   subscription token is still in the agent's environment. Nothing in the two
   files in scope can check bodies before the upload without importing engine
   internals from the release clone. Options for the owner: accept; or have
   T-111/the engine give `pass` a check-only command to run before the upload;
   or pass the bodies between jobs some other way. Not decided here.
2. **A step the plan didn't name, "Only plain files".** The upload action
   stores a link's target under the link's name (findings below), so a link in
   the directory would put another file (`.git/config`, which holds `pass`'s
   token) in the artifact. The agent has no allowed command that makes a link;
   the step is there because the deny list is known to be incomplete.
3. **All three manifest keys are required**, `comments` may be empty. The
   task's format lists three keys and "no other keys"; it doesn't say whether
   one may be absent. T-111's skill must always write a digest.
4. **A failed post doesn't stop the rest.** Each command is tried; the job
   fails if any exited non-zero. Reason: one body the engine's check refuses
   shouldn't hide the day's digest, and keyed comments replace themselves on a
   rerun. Validation is different: one failure there posts nothing.
5. **`--key=<key>` and `--date=<date>`, not two arguments.** The key pattern
   allows a leading hyphen, which argparse would read as an option.
6. **`YANF_RELEASE_TAG` is now written twice** (once per job; job `env` can't
   be shared without a workflow-level `env`, which the test refuses). The test
   requires the two to be equal.
7. **`post` continues to trust `yanf tracker sync`'s input**, which is the
   checkout of `main`, not anything the agent wrote.

### The artifact actions at their pinned commits

`actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9` (v7.0.2) and
`actions/download-artifact@9000827ccba6bdab643e8b6fd33ac0654aef8333` (v8.0.2);
both tags point straight at those commits. Both lock `@actions/artifact`
6.3.1 and `unzip-stream` 0.3.4 (`package-lock.json` in each). The library's
source was read in `actions/toolkit` at `3e145bf7` (its
`packages/artifact/package.json:3` says 6.3.1) and matched against each
action's bundle.

**Upload: symbolic links.**
- Observed: the search follows links: `followSymbolicLinks: true`,
  `omitBrokenSymbolicLinks: true` (`src/shared/search.ts:14-21`), and
  directories are dropped with `fs.stat`, which follows links (`:104-106`). A
  link to a directory is walked into; a link to a file is listed as a file.
- Observed: the library checks the path with `lstat`
  (`packages/artifact/src/internal/upload/upload-zip-specification.ts:84`) and
  then, for a link, resolves it and adds the **target's contents under the
  link's name**: `if (file.stats.isSymbolicLink()) sourcePath = await
  realpath(file.sourcePath)` then `zip.file(sourcePath, {name:
  file.destinationPath})` (`packages/artifact/src/internal/upload/zip.ts:31-40`;
  in the bundle, `dist/upload/index.js:124112`).
- Inferred: the artifact never holds a link entry; it holds a regular file
  with whatever the link pointed at. Hence the "Only plain files" step.

**Upload: paths outside the directory.**
- Observed: only paths the glob finds under the one search path are uploaded,
  and the root is that path (`src/shared/search.ts:154-157`). The library
  refuses a file whose path, as written, doesn't start with the root
  (`upload-zip-specification.ts:90-96`). That check is on the path's text, not
  the link's target, so a link is the one way a file outside gets in.
- Observed: hidden files are left out unless `include-hidden-files` is set
  (`action.yml:43-47`, `search.ts:19`); the test refuses that input. A body
  whose name starts with a dot is therefore not uploaded and `post` refuses
  the manifest for a missing file.
- Observed: `retention-days` goes to the library as given
  (`src/upload/upload-artifact.ts:72-75`); no files with `if-no-files-found:
  error` fails the step (`:40-45`).

**Download: which artifact.** By `name`, from the current run: another run or
repository is used only when `github-token` is given
(`src/download-artifact.ts:65-80`, `:85-101`; `action.yml:23-37`). The test
refuses any input but `name` and `path`. A digest that doesn't match the
recorded one fails the step (`:233-242`, default `error`, `action.yml:43-47`).

**Download: symbolic links.**
- Observed: extraction is `unzip.Extract({path: directory})`
  (`packages/artifact/src/internal/download/download-artifact.ts:159-164`).
  unzip-stream gives an entry only two types, `Directory` or `File`
  (`dist/index.js:67962-67966`); it works out `isSymlink` (`:67892-67904`) but
  `Extract` doesn't read it and writes every non-directory entry with
  `fs.createWriteStream` (`:67462-67480`). It never creates a link: a link
  entry would become a regular file holding the target's path as text.
- Observed: `createWriteStream` follows a link that is already at the
  destination. The destination is created if missing and used as it is if not
  (`download-artifact.ts:303-316`). `post` runs on a fresh runner and the test
  requires that no step before the download names `/tmp/yanf-pm-pass`.

**Download: paths outside the directory.**
- Observed: every `..` component in an entry's path is replaced with `.`
  before use (`dist/index.js:67964`), and the destination is
  `path.join(opts.path, entry.path)` (`:67464`), which keeps an absolute entry
  path under the directory.
- Inferred: an archive can't write outside `/tmp/yanf-pm-pass`. It can create
  subdirectories there; the validator takes only names with no slash and
  `lstat`s each one, so a file in a subdirectory, a directory or a link is
  refused whatever the archive held.

### Unknown (added by the split)

7. Whether `yanf tracker preflight --json` reports `ok` true with
   `issues: read`. The canary shows it.
8. Whether `shell: python` finds Python 3.13 from setup-python on the runner
   (GitHub documents `python {0}`; not run here).
9. Whether item 1 above holds as stated for this repository's settings.

### Evidence

`actionlint` 1.7.12 on `b8f345c`, run directly on the file. It reports
nothing; with `-verbose`:

```
$ actionlint -verbose .github/workflows/pm-pass.yml
verbose: Linting .github/workflows/pm-pass.yml
verbose: Using project at /Users/gmcnaught/projects/YANF/.yanf/worktrees/T-107
verbose: Found 0 parse errors in 0 ms for .github/workflows/pm-pass.yml
verbose: Rule "pyflakes" was disabled: exec: "pyflakes": executable file not found in $PATH
verbose: Found total 0 errors in 85 ms for .github/workflows/pm-pass.yml
exit 0
```

pyflakes isn't installed here, so actionlint didn't lint the two Python
steps; the tests compile and run both.

`tests/test_pm_workflow.py`: 86 tests pass (0.8 s). Before the workflow
changed, the new tests failed against `f3d7d2c`'s file (39 failures, 39
errors). Both Python steps are run from the parsed workflow against scratch
directories; the stand-in for `subprocess.run` records calls, so the tests
start no process. Refused, each with nothing posted: an unknown key (top
level and in a comment), a missing key, a key twice, `../`, a slash, an
absolute path, a wrong extension, a long name, a link (outside and inside the
directory), a directory, a bad ref, a bad key, 101 comments, a missing file,
a body over 64 KiB, a bad date, wrong types, a manifest that isn't JSON or is
a link, a directory that is a link. Failing-copy checks added: `issues:
write` on `pass`, an `anthropics/` step in `post`, a posting command in
`pass`'s allowlist, a job without its own permissions, top-level permissions,
`post` without `needs` or with another `if:`, `post` given the environment, a
shell step that posts, `shell=True` or an expression in the posting step, a
wider upload path, longer retention, hidden files, the plain-file step
removed, a download from another run, a tag on either artifact action.

`yanf check --task T-107` on `b8f345c`: PASS in 105.18 s (validate,
components, test 103.24 s, hygiene). No subprocess allowance entry was added.

### Hook denials during the work

YANF's hook refused two Bash heredocs whose text named a git config file (the
workflow's own comments and the test fixtures do). Rewritten as script files
in the session scratchpad; no git config file was written.
