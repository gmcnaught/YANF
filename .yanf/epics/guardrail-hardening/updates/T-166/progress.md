# T-166 progress

## 2026-12-09

### Did
All seven items of the task, in `plugins/yanf/lib/yanf/hooks.py`, with tests in
`tests/test_hooks_state.py` (50 tests, every row through `hooks.handle` in one process).

1. Lifecycle-state test: `_project_parts` (under the project by file identity),
   `_state_kind`, `_state_dir`. Used by the edit rules and the shell rules.
2. Before and after: `_replay`, `_meta`, `_artifact_violation` (E8, E9, E12),
   `_report_violation` (E7). `_changes_commit` and `_frontmatter_commits` are replaced by these.
3. Shell writes by target: `_shell_state_violation`, `_state_write_targets`, `_work_dirs`,
   `_written_state`, `_names_state`. The scanner records the words real output redirects write to.
4. `yanf.toml`: any one under the project asks; planning roles are denied.
5. Three commands read strictly: `_strict_command_violation`.
6. `check-<suite>.json` is evidence (`_evidence_name`, `EVIDENCE_MENTION`).
7. `deny` and `ask` append ` -- yanf <version>`, read from the package at call time.
   `PUSH_CHECK_FAILED` no longer names switching the plugin off.

### Existing assertions changed (the four the task names, no others)
- `tests/test_hooks.py:72-74` (asserted at line 127): the exact merge reason gains the version.
- `tests/test_hooks.py:202`: a nested `yanf.toml` in a task worktree, by the builder: allow -> ask.
- `tests/test_hooks_evidence.py:137`: creating a verify report with no `commit`: allow -> deny.
- `tests/test_hooks_evidence.py:179`: `sed -i` on a verify report without the commit field:
  moved from the allowed list to the denied list.

No existing rule was removed. Today's line checks (approval lines, lowered ratings, the B6 and
B7 rules on words) still run, before the new ones.

### Decided
- Version suffix is ` -- yanf <version>`, so the reason ends with `yanf <version>` exactly.
- Planning roles are now denied the control checkout's and a worktree root's `yanf.toml` too
  (they asked before). Item 4 says deny planning roles; this is stricter than before.
- For a nested `yanf.toml`, a denial by another rule stands (a builder in the control checkout
  is still denied); otherwise it asks. A worktree's `.yanf/yanf.toml` stays denied.
- Approval fields are any key matching `[<prefix>_]approved_(by|at|via|quote)`, and
  `rerecorded`. `rerecorded: false` counts as there.
- A file whose frontmatter doesn't parse before the edit must parse afterwards: a conflict in the
  frontmatter is resolved in one edit. An edit that leaves it unparsed is denied (E12 says so).
- Creating an intake, PRD, epic or task file needs the type's first status; a file with no
  frontmatter at those paths (any `*.md` directly in `.yanf/prds/`) is denied too.
- An existing artifact with no status can't be given one by an edit.
- `--rerecord` is matched from `--rer` up, `--force` from `--f` up; both, and `init`, are looked
  for in the whole command, because a quoted `;` in an option value isn't a separator. So
  `yanf log; othertool init --force` is a false denial.
- The approval command: denied as another spelling when the command has more `gate ... approve`
  occurrences (normalized text) than today's pattern reads as written-out `gate approve`.
  A quote that holds the words stays one approval.
- `mv` and `rsync` destinations count as a directory written as a whole, like `cp -r`. Moving a
  file into `updates/T-NNN/` by naming only the directory is denied; naming the file is allowed.
- A redirect inside quotes or a here-document body is not a target unless the command can re-read
  text as code or the scanner can't follow the quoting (then every `>` counts, as before).
- Writes to `updates/T-NNN/progress.md` and other non-state files under `.yanf/` stay allowed
  from the shell.

### Open: not covered, for the reviewer
These are outside the target list in the task, so they are not built. None loosens a rule.
- Removing or moving state away (`rm`, the source of `mv`).
- A recursive copy or an unpacked archive into the project root (only `.yanf` and below count),
  and `git checkout -- .` or `git restore .` from the project root.
- `patch`: only its arguments are read, not the files a patch names.
- An interpreter that runs a shell string (`python3 -c "os.system('... >> ...')"`): the redirect
  is quoted and no file-writing call is in the text. Same class as I-016.
- A built target in a command that doesn't name `.yanf` (the PRD's rule needs the name).
- Rows are run by relative and absolute path for the writer table and the edit tables; the other
  shell rows are mostly relative.

### Check
- `yanf check --task T-166`: ok, 87.8 s of 120 s, `over_budget` false (before this task: about 82 s).
- No `SUBPROCESS_ALLOWANCE` entry added or raised. `test_hooks_evidence...test_shell_writes_denied`
  gained one row (2 calls), inside its existing limit.
- Fail on old code: 18 edit tests and 12 shell tests fail against the commit before their rule
  group (run against a scratch copy of the engine).
- Skips, by name: two tests for a case-sensitive volume skip on this Mac; on a case-sensitive
  volume the `.YANF` tests skip instead, and off macOS the mount-path tests skip.

### Environment
- The installed hook denied one of my shell commands on its wording (a `git stash` subcommand
  whose text reads like a push). Nothing was stashed; I used a scratch copy of the engine instead.
