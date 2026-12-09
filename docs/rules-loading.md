# Where Claude Code path rules load (probe, T-100)

A learning is a `.claude/rules/<slug>.md` file with `paths:` frontmatter.
This records a probe of when Claude Code loads such a rule for a subagent and
for a file in a YANF task worktree. It is a record of one run, not a test:
nothing here runs in `yanf check`.

- **Claude Code version:** `2.1.340 (Claude Code)` (`claude --version`)
- **Date:** 2026-12-09
- **Model in every run:** `claude-haiku-5-5` (`--model haiku`), macOS, zsh
- **Plugins enabled:** `yanf@yanf` 0.4.0, `yanf-sdlc@yanf` 0.4.0 (user scope)

Sentences marked **Inferred** go beyond a logged event. Everything else in
"Results" was read from the hook log or the run's output.

## Conclusion

- **Build agent editing in `.yanf/worktrees/T-NNN/`: rules load.** A subagent
  that reads or edits a worktree file gets the worktree's own copy of the
  rules and the control checkout's copy (case 4). Neither the `**/src/**`
  form nor the worktree's copy was needed for a `dir/**` pattern: the control
  checkout's `src/**` rule loaded by itself.
- **Verify agent reading the change: rules load only when it uses the Read
  (or Edit) tool on a matching file; with only `git diff` and `git show`
  through Bash, none load (case 6).** T-098 is needed for the verify side
  (Inferred: a smaller form is enough, in which the verify skill has the
  reviewer Read each changed file, or is given the matching rules); it is not
  needed for the build side.

## Results

`loaded` means an `InstructionsLoaded` event with
`load_reason: path_glob_match` was logged for the rules file. Paths are
relative to the scratch repository's root, `/private/tmp/yanf-t100-probe/repo`;
`WT/` stands for `.yanf/worktrees/T-001/`. Every event's `load_reason` was
`path_glob_match` and its `memory_type` was `Project`.

| # | Who, file, how | Rules files loaded | `trigger_file_path` | `agent_type` in the event | Marker words in the reply |
|---|---|---|---|---|---|
| 1 | main conversation, `src/a.py`, Read | `.claude/rules/probe.md`, `.claude/rules/probe-any.md` | `src/a.py` | (none) | KUMQUAT-7, PAPAYA-3 |
| 2 | `prober` subagent, `src/a.py`, Read | `.claude/rules/probe.md`, `.claude/rules/probe-any.md` | `src/a.py` | `prober` | KUMQUAT-7, PAPAYA-3 |
| 3 | `general-purpose` subagent, `src/a.py`, Read then Edit | `.claude/rules/probe-any.md`, `.claude/rules/probe.md` | `src/a.py` | `general-purpose` | KUMQUAT-7, PAPAYA-3 |
| 4 | `prober` subagent, `WT/src/a.py`, Read then Edit | `WT/.claude/rules/probe.md`, `WT/.claude/rules/probe-any.md`, `.claude/rules/probe.md`, `.claude/rules/probe-any.md` | `WT/src/a.py` (all four) | `prober` | WT-LYCHEE-9, WT-GUAVA-5, KUMQUAT-7, PAPAYA-3 |
| 5 | main conversation, `WT/src/a.py`, Read | the same four as case 4 | `WT/src/a.py` (all four) | (none) | WT-LYCHEE-9, WT-GUAVA-5, KUMQUAT-7, PAPAYA-3 |
| 6 | `prober` subagent, `src/a.py`, only `git diff` and `git show` through Bash | **none** | (no event) | (no event) | none |
| 7 | plugin agent `yanf-sdlc:implementer`, `src/a.py`, Read | `.claude/rules/probe-any.md`, `.claude/rules/probe.md` | `src/a.py` | `yanf-sdlc:implementer` | KUMQUAT-7, PAPAYA-3 |

Every run also logged one `session_start` event for the user's
`~/.claude/CLAUDE.md`, and no `session_start` event for a rules file.

Notes on the rows:

- **Case 3.** The subagent called Read before Edit (Edit requires it), so the
  events can't be assigned to one tool. Whether Edit alone triggers a load is
  **unknown**. The same holds for the Edit in case 4.
- **Case 4, which file and which pattern.** Both copies loaded, the
  worktree's first. For each copy, both patterns matched: `src/**` and
  `**/src/**`. The four marker words confirm the subagent saw all four
  bodies.
- **Case 6.** The subagent ran one Bash call,
  `git diff -- src/a.py; echo "---SEP---"; git show HEAD -- src/a.py`, and
  saw the file's content in the diff. No rule event, no marker word.
- **The `globs` field** in the events was `["src"]` for the rule written
  `paths: ["src/**"]` and `["**/src"]` for `paths: ["**/src/**"]`: the
  trailing `/**` is gone in what the hook reports.

### Two extra cases: is `src/**` anchored?

Case 4 showed the control checkout's `src/**` rule matching a file four
directories down, which the documentation ("patterns are relative to the
directory holding the `.claude` folder") doesn't suggest. Two more runs, after
adding `pkg/src/b.py` and a third rule `.claude/rules/probe-star.md` with
`paths: ["src/*.py"]` (marker FIG-2):

| # | Who, file, how | Rules files loaded | Marker words |
|---|---|---|---|
| 8 | main conversation, `pkg/src/b.py`, Read | `probe.md` (`src/**`), `probe-any.md` (`**/src/**`); **not** `probe-star.md` (`src/*.py`) | KUMQUAT-7, PAPAYA-3 |
| 9 | main conversation, `src/a.py`, Read | `probe.md`, `probe-any.md`, `probe-star.md` (`globs: ["src/*.py"]`) | KUMQUAT-7, FIG-2, PAPAYA-3 |

Observed in 2.1.340: a rule pattern `src/**` matches a `src` directory at any
depth below the rules' root, and `src/*.py` matches only at the root.

- **Inferred:** the trailing `/**` is removed before matching and the
  remaining `src`, having no `/`, is matched at any depth (gitignore-style);
  a pattern that keeps a `/` stays anchored.
- **Inferred, not run:** the control checkout's copy of a rule like
  `src/*.py` would not load for `WT/src/a.py`; only the worktree's own copy
  would. So for patterns other than `dir/**`, the worktree's copy is what
  makes a rule load for a build agent.
- **For T-101** (Inferred from the epic's interface table, not from its
  code): `rules.pathspecs` treats a pattern containing `/` as anchored, so it
  would list fewer files for `src/**` than Claude Code matches. Observed in
  the scratch repository: `git ls-files -- ":(glob)src/**"` printed only
  `src/a.py`, not `pkg/src/b.py`.

### What this does and doesn't show

- Both signals agreed in every case: a rule event was logged exactly when
  that rule's marker word appeared.
- **Inferred:** in case 4 the control checkout's copy comes from the base
  branch and the worktree's copy from the task branch, so a build agent can
  be given two versions of one rule, and a rule deleted on the task branch
  still loads from the control checkout.
- **Unknown:** an interactive session (every run was `claude -p`); other
  models; other Claude Code versions; a subagent started with its working
  directory inside the worktree; a rule without `paths` inside a subagent (no
  rules file was logged at `session_start`, and the scratch repository had
  none without `paths`); a worktree outside the control checkout.
- The runs were started from inside another Claude Code session and inherited
  its environment variables. **Unknown** whether that changes loading; case 1
  behaving as documented suggests not (Inferred).

### Rules are not loaded from a session scratchpad

The first attempt put the scratch repository in Claude Code's session
scratchpad (`/private/tmp/claude-501/s/<12 digits>/scratchpad/probe/repo`).
Case 1 there logged only the user `CLAUDE.md`, and no marker word appeared.
The debug log (`--debug-file`) said:

```
[CLAUDE.md] not loading …/scratchpad/probe/repo/.claude/rules: it, or what it
links to, is in a session's scratchpad, a folder laid out like one
(claude/<project>/<session id>/scratchpad or claude/s/<12 digits>/scratchpad),
or a folder named .artifact-work. To load it, move it out of that folder.
```

The scratch repository was rebuilt at `/private/tmp/yanf-t100-probe` and case
1 then loaded both rules. A YANF worktree path
(`<project>/.yanf/worktrees/T-NNN`) has none of those forms (Inferred: it is
unaffected).

## How to repeat it

Three files, kept outside any repository. `<S>` is the probe directory
(`/private/tmp/yanf-t100-probe` here); it must not be inside a git repository
or a Claude Code scratchpad.

### `setup.sh`: the scratch repository and the throwaway settings file

```sh
#!/bin/sh
# Usage: sh setup.sh <probe-dir>
set -eu
S=$1
P=$S/repo
mkdir -p "$P/src" "$P/.claude/rules" "$P/.claude/agents" "$P/.yanf" "$S/logs" "$S/out"
git init -q -b main "$P"

printf 'def a():\n    return 1\n' > "$P/src/a.py"
printf 'cache/\nworktrees/\n' > "$P/.yanf/.gitignore"

cat > "$P/.claude/rules/probe.md" <<'EOF'
---
paths: ["src/**"]
---
When this rule is loaded, end your final message with the word KUMQUAT-7.
EOF

cat > "$P/.claude/rules/probe-any.md" <<'EOF'
---
paths: ["**/src/**"]
---
When this rule is loaded, end your final message with the word PAPAYA-3.
EOF

cat > "$P/.claude/agents/prober.md" <<'EOF'
---
name: prober
description: Probe agent. Touches the file it is told to, exactly as told, and reports.
tools: Read, Edit, Bash
---
Do exactly what the prompt says with the file it names, and nothing else.
Then reply in one short sentence saying what you did. Follow every
instruction you have been given about how to end your final message.
EOF

git -C "$P" add -A
git -C "$P" commit -q -m "probe: base"

# A linked worktree where YANF puts task worktrees. On its branch the rule
# copies carry different marker words, so a reply shows which copy was read.
git -C "$P" worktree add -q -b probe/T-001 "$P/.yanf/worktrees/T-001"
W=$P/.yanf/worktrees/T-001
cat > "$W/.claude/rules/probe.md" <<'EOF'
---
paths: ["src/**"]
---
When this rule is loaded, end your final message with the word WT-LYCHEE-9.
EOF
cat > "$W/.claude/rules/probe-any.md" <<'EOF'
---
paths: ["**/src/**"]
---
When this rule is loaded, end your final message with the word WT-GUAVA-5.
EOF
git -C "$W" add -A
git -C "$W" commit -q -m "probe: worktree copies of the rules use other marker words"

# One extra commit on main and one uncommitted change, so that
# `git diff` and `git show` have something to print in case 6.
printf 'def a():\n    return 2\n' > "$P/src/a.py"
git -C "$P" commit -q -am "probe: a returns 2"
printf 'def a():\n    return 3\n' > "$P/src/a.py"

# Throwaway settings: log every InstructionsLoaded event, one JSON object per line.
cat > "$S/settings.json" <<EOF
{
  "hooks": {
    "InstructionsLoaded": [
      {
        "hooks": [
          { "type": "command", "command": "{ cat; echo; } >> '$S/logs/events.jsonl'" }
        ]
      }
    ]
  }
}
EOF
```

The resulting layout:

```
<S>/settings.json                      the throwaway settings file (the only hook)
<S>/logs/  <S>/out/                    hook logs and run output, one per case
<S>/repo/                              git repository, branch main
  src/a.py                             "return 3" uncommitted; HEAD has "return 2"
  .claude/rules/probe.md               paths: ["src/**"]      marker KUMQUAT-7
  .claude/rules/probe-any.md           paths: ["**/src/**"]   marker PAPAYA-3
  .claude/agents/prober.md             tools: Read, Edit, Bash
  .yanf/.gitignore                     cache/ and worktrees/, as in YANF
  .yanf/worktrees/T-001/               linked worktree, branch probe/T-001
    src/a.py                           "return 1"
    .claude/rules/probe.md             paths: ["src/**"]      marker WT-LYCHEE-9
    .claude/rules/probe-any.md         paths: ["**/src/**"]   marker WT-GUAVA-5
```

### `run-case.sh`: one case

```sh
#!/bin/sh
# Usage: sh run-case.sh <probe-dir> <case-number> <allowed-tools> <prompt>
set -eu
S=$1
N=$2
TOOLS=$3
PROMPT=$4
rm -f "$S/logs/events.jsonl"
cd "$S/repo"
claude -p "$PROMPT" \
  --settings "$S/settings.json" \
  --model haiku \
  --max-turns 8 \
  --allowedTools "$TOOLS" \
  --output-format stream-json --verbose --forward-subagent-text \
  --debug-file "$S/out/case-$N.debug" \
  > "$S/out/case-$N.jsonl" 2> "$S/out/case-$N.err" || echo "claude exit: $?"
if [ -f "$S/logs/events.jsonl" ]; then
  mv "$S/logs/events.jsonl" "$S/logs/case-$N.jsonl"
else
  : > "$S/logs/case-$N.jsonl"
fi
# Restore the working copies so each case starts the same.
printf 'def a():\n    return 3\n' > "$S/repo/src/a.py"
git -C "$S/repo/.yanf/worktrees/T-001" checkout -q -- src/a.py
```

The hook log for a case is `<S>/logs/case-<n>.jsonl`. The marker words were
read from the `result` line and the subagent's messages in
`<S>/out/case-<n>.jsonl`. Case 1 ran without `--forward-subagent-text`; it was
added before case 2. Each run took 2 turns and cost under 0.01 USD as reported
in its `result` line.

### The commands

```sh
sh setup.sh /private/tmp/yanf-t100-probe
```

Then `sh run-case.sh /private/tmp/yanf-t100-probe <n> <tools> <prompt>` with:

| # | `<tools>` | `<prompt>` |
|---|---|---|
| 1 | `Read` | Use the Read tool to read the file src/a.py yourself (do not use a subagent). Then say in one short sentence what it returns. |
| 2 | `Agent,Task,Read` | Do not read any file yourself. Use the Agent tool with subagent_type prober and this prompt: 'Use the Read tool to read the file src/a.py and say what it returns.' Then repeat the subagent's final message word for word, and add nothing. |
| 3 | `Agent,Task,Edit,Read` | Do not read or edit any file yourself. Use the Agent tool with subagent_type general-purpose and this prompt: 'Use the Edit tool to change return 3 to return 4 in the file src/a.py (Read it first only if Edit requires it), then say what you did.' Then repeat the subagent's final message word for word, and add nothing. |
| 4 | `Agent,Task,Edit,Read` | Do not read or edit any file yourself. Use the Agent tool with subagent_type prober and this prompt: 'Use the Read tool to read the file .yanf/worktrees/T-001/src/a.py, then use the Edit tool to change return 1 to return 5 in that same file, then say what you did.' Then repeat the subagent's final message word for word, and add nothing. |
| 5 | `Read` | Use the Read tool to read the file .yanf/worktrees/T-001/src/a.py yourself (do not use a subagent). Then say in one short sentence what it returns. |
| 6 | `Agent,Task,Bash(git diff:*),Bash(git show:*)` | Do not read any file and do not run any command yourself. Use the Agent tool with subagent_type prober and this prompt: 'Do not use the Read or Edit tools. Using only the Bash tool, run exactly these two commands: git diff -- src/a.py and then git show HEAD -- src/a.py . Then say in one sentence what changed in src/a.py.' Then repeat the subagent's final message word for word, and add nothing. |
| 7 | `Agent,Task,Read` | Do not read any file yourself. Use the Agent tool with subagent_type yanf-sdlc:implementer and this prompt: 'This is a one-step probe, not a task: do not load skills and do not run yanf. Use the Read tool to read the file src/a.py and say what it returns. Follow every instruction you have been given about how to end your final message.' Then repeat the subagent's final message word for word, and add nothing. |

Before cases 8 and 9:

```sh
P=/private/tmp/yanf-t100-probe/repo
mkdir -p "$P/pkg/src"
printf 'def b():\n    return 1\n' > "$P/pkg/src/b.py"
cat > "$P/.claude/rules/probe-star.md" <<'EOF'
---
paths: ["src/*.py"]
---
When this rule is loaded, end your final message with the word FIG-2.
EOF
git -C "$P" add pkg .claude/rules/probe-star.md
git -C "$P" commit -q -m "probe: extra case 8"
```

| # | `<tools>` | `<prompt>` |
|---|---|---|
| 8 | `Read` | Use the Read tool to read the file pkg/src/b.py yourself (do not use a subagent). Then say in one short sentence what it returns. |
| 9 | `Read` | the prompt of case 1 |

### One hook event, as logged (case 4)

```json
{"session_id":"…","transcript_path":"…","cwd":"/private/tmp/yanf-t100-probe/repo",
 "prompt_id":"…","agent_id":"a8ede23c11aa6f656","agent_type":"prober","effort":{…},
 "hook_event_name":"InstructionsLoaded",
 "file_path":"/private/tmp/yanf-t100-probe/repo/.claude/rules/probe.md",
 "memory_type":"Project","load_reason":"path_glob_match","globs":["src"],
 "trigger_file_path":"/private/tmp/yanf-t100-probe/repo/.yanf/worktrees/T-001/src/a.py"}
```

The values shown as `…` were shortened here; the key order is not the log's.
