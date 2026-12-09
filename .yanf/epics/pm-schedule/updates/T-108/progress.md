# T-108 progress

## 2026-12-09

### Blocked: one decision for the owner

The description's item 2 says "`hostcli.TOKEN_PREFIXES` gains `sk-ant-`". That change
can't be made with the epic's contract tests unchanged, and the task's acceptance
criterion for it is already met without it. `hostcli.py` is not changed on this branch.

- Observed: `main` already has `hostcli._ANTHROPIC_KEY`
  (`sk-ant-` then 20 or more of `[A-Za-z0-9_-]`, not mid-word or mid-path), added by
  T-059. It is in `_KEYS`, so `check_body` refuses it and `redact` replaces it.
- Observed: with `"sk-ant-"` added to `TOKEN_PREFIXES` (tried, then reverted; nothing
  committed), these contract tests fail, all on the row
  `"x_sk-" + "ant-" + "a1B2c3D4" * 4` of `test_outgoing_body.ORDINARY`:
  - `test_outgoing_body.NewFormatsTest.test_near_misses_pass_unchanged_with_no_warning`
  - `test_hostcli.NewFormatRedactionTest.test_near_misses_are_left_alone`
  - `test_secret_formats.CommentSentTest` and `PostSentTest`
    `.test_text_near_a_format_is_sent_unchanged_with_no_warning`
- Why they differ: `_TOKEN` starts a token after anything that isn't a letter or digit;
  `_SK_START` also refuses to start after `_`, `/` or `-`. The prefix in
  `TOKEN_PREFIXES` would add: a value after `_`, `/` or `-` (`x_sk-ant-…`,
  `path/sk-ant-…`), and a value of 8 to 19 characters past the prefix.
- Observed: every acceptance criterion passes with `hostcli.py` as it is on `main`
  (`tests/test_anthropic_token.py`, 12 tests; `yanf check --task T-108` PASS).

Options:
1. Leave `hostcli.py` unchanged (this branch as it stands). The criterion is met;
   a token directly after `_`, `/` or `-` is still not refused or redacted, as today.
   Then: `yanf advance T-108 in-verify`, nothing more to build.
2. Add the prefix as the description says. That refuses and redacts more, and needs
   the `x_sk-ant-…` row removed from `ORDINARY` in `tests/test_outgoing_body.py`
   (a contract file, outside this task's scope). The owner's call.

### Did
- `[tracker] account_id` (`trackers/github.py`, commit `e31ec20`).
  `GitHubTracker._account_id` returns it when set and makes no `gh` call. A value
  that isn't a positive integer (`type(v) is int and v >= 1`, so `true` fails) raises
  `YanfError` code `config`, exit 2, before any `gh` call. The message names the
  setting and the value's TOML type, never the value. Unset: unchanged, except the
  403 message now points at the setting instead of "isn't supported". The docstring
  no longer says Actions' token isn't supported.
- `tests/test_account_id.py`, 21 tests, for `tracker comment --key` and
  `report post` (the only two callers of `_account_id` on this branch): the marker
  cases against the configured id with `gh api user` scripted to fail with a 403;
  the eight bad values; unset (string and table form); `ghe.example.com`;
  `Config.load` and the hook's denial of `yanf gate approve` with each bad value.
- `tests/test_sync_fresh_clone.py` (commits `4cf983e`, `8739219`), 2 tests: commit
  the project, sync, `git reset --hard` and `git clean -fdx`, sync again: no
  `issue create`, the same `tracker_ref` values recorded again, and no write at all
  on later runs. It passed as written (it pins today's behaviour); it asserts the
  refs are gone after the restore, so it isn't passing on leftover state.
- `tests/test_anthropic_token.py` (commit `11394d1`), 12 tests: `check_body`,
  `redact`, and both commands, for four shapes built from parts at run time.

### Decided
- Token shapes come from gitleaks v8.30.1 `config/gitleaks.toml` (the version
  `.pre-commit-config.yaml` pins), rules `anthropic-api-key` and
  `anthropic-admin-api-key`: `sk-ant-api03-` or `sk-ant-admin01-`, 93 of
  `[a-zA-Z0-9_\-]`, then `AA`. gitleaks has no rule for the OAuth token; the test
  uses `sk-ant-oat01-` plus a run of the same characters. No new pattern was written:
  the existing `_ANTHROPIC_KEY` matches every string either gitleaks rule matches.
- The check for `account_id` is in `_account_id` only (technical note). Both callers
  run `self.remote()` first, which is a local `git remote get-url origin` through
  `hostcli`. So "no `gh` call" holds, as the criterion says; "before any host call"
  in the description holds for `gh` and not for that local `git` read.
- A comment without `--key` never reads `account_id`, so a bad value doesn't stop
  it (pinned by a test). It is refused by the next keyed comment or post.
- `tests/fake_github.py` is in scope and was not changed (T-090 edits it too). The
  one extra script the GHE post case needs is in the test file.

### Open
- The decision above.
- `docs/cli.md` lines 420 and 569 and `docs/design.md` still say an installation
  token "isn't supported". Docs are outside this task's scope (T-111 has them).
- `yanf check --task T-108`: PASS in 117.71 s against a 120 s budget, on commit
  `8739219`. A run before it took 130.59 s (over budget) with one failure, fixed in
  that commit. The budget is close.
- For verify: ask for `harness-engineer` before `reviewer` (the task's note).

## 2026-12-09, after the harness review

The decision above was made by the conductor: `hostcli.py` stays unchanged (option 1).

### Did
- Fixed the [high] finding (commit `1f4bcd8`, `trackers/github.py` and
  `tests/test_account_id.py`). Before `e31ec20` a comment was ours only if its author
  was the account `gh api user` returned; `e31ec20` trusted any positive integer in
  `[tracker] account_id`. Now `_account_id` always makes the one `gh api user` call:
  - It answers (a person's token): `account_id`, when set, must equal that id.
    A mismatch is exit 2 `config`, the message naming both ids. The configured value
    is never used in its place.
  - It fails with HTTP 403 and "Resource not accessible by integration" (an
    installation token): `account_id` is accepted only when it is `41898282` and the
    host is github.com. Any other value or host is exit 2 `config`.
  - It fails any other way: `gh-failed`, set or unset.
  - A value that isn't a positive integer: exit 2 `config` before any `gh` call, as before.
- After a create or an edit with a key, the reply's `user.id` is compared with the id
  in use; a difference adds one line to `warnings`. A reply without a `user.id` (the
  fake's default reply) adds none.
- `tests/test_account_id.py`: 43 tests (was 21). Owner's id with an installation token
  (refused), another id and the bot's id with a person's token (refused, both ids in the
  message), the bot's id with an installation token (accepted; marker cases against it),
  unset (as before), three other failures of the account read, GHE, the warning on
  create and on edit. Fake host only; ids are the double's.

### Decided
- `GITHUB_ACTIONS_BOT_ID = 41898282`. Source: `gh api users/github-actions%5Bbot%5D`
  (GET, read 2026-12-09), which returned
  `{"id":41898282,"login":"github-actions[bot]","type":"Bot"}`. Cited in the comment
  on the constant.
- An installation token is recognised by both the status and GitHub's message. A 403
  with other text, or a 500, is `gh-failed`: a person's token that fails for another
  reason must not be taken for the workflow's.
- github.com only. A GitHub Enterprise Server host numbers its own accounts, so the
  constant isn't its bot's id; there an installation token with any `account_id` is
  refused. Not asked for by the PRD; a later task if it is wanted.
- The mismatch error shows the token's account id, read from unredacted output. It is
  an int (type-checked), so it can carry no text; `_gh_raw`'s docstring lists it.
- `test_hostcli.RawCallersTest` (contract) still holds: `_account_id` has one
  `_gh_raw("api", "user", …)` call.

### Open, for the reviewer and the owner
- **The task's first acceptance criterion and the epic's interface row no longer
  match the code.** Both say that with `account_id` set no `gh api user` call is made.
  The fix needs that call to tell a person's token from an installation token, so it
  is always made. The marker cases hold "against id 7" only when 7 is the token's own
  account. The task and epic files are not the implementer's to edit.
- **A hand run with `account_id` set to the bot's id is refused** (`report post` and
  a keyed `tracker comment`, exit 2 `config`), because the person's id doesn't match.
  The epic's owner decision 1 expected a hand run to add a second comment that day
  instead. Following the conductor's rule ("a mismatch refuses, no fallback").
  `docs/pm-schedule.md` (T-111) should say so.
- The technical note "its id is for the owner to set, not a default in code" still
  holds as a default (unset means unset), but the id is now a constant in code.
- `yanf check --task T-108`: PASS in 80.43 s on the tree committed as `1f4bcd8`.

## 2026-12-09, after the harness re-review

The re-review closed the finding above and raised two more. Both are fixed in commit
`d03d4ed` (`trackers/github.py`, `tests/test_account_id.py`).

### Did
- [high] Any GitHub App's installation token gets the same 403 from `/user`, so any
  App's token with `account_id = 41898282` was accepted as `github-actions[bot]`.
  Now the bot's id is accepted only when all of these hold
  (`github._gh_uses_the_workflow_token`): `GITHUB_ACTIONS` is `true`; `GITHUB_TOKEN` is
  set; the token `gh` uses, `GH_TOKEN` then `GITHUB_TOKEN` (an empty one counts as
  unset, as in `gh`), equals `GITHUB_TOKEN`. Otherwise exit 2 `config`, after the one
  `gh api user` call and before any write. A token from gh's stored credentials
  (neither variable set) is refused. The values are compared with
  `hmac.compare_digest` and appear in no result, error or log.
- [medium] GitHub's reply to an edit names the comment's first author, so the
  edit-path warning couldn't fire. `_upsert_marked` returns no author for an edit; the
  author check runs on create only. The test that scripted a different author on an
  edit is replaced by one whose edit reply names the original author and expects no
  warning.
- `tests/test_account_id.py`: 49 tests (was 43). Eight environments that are not the
  workflow's token, each for `tracker comment --key` and `report post` (another App's
  token in `GH_TOKEN`, with and without `GITHUB_TOKEN`; no token; empty tokens; outside
  Actions, twice; `GITHUB_ACTIONS` set to `false` and to `1`): exit 2 `config`, only
  the account call made, no token text in the output. The workflow's token is accepted
  (the existing cases, plus `GH_TOKEN` equal to `GITHUB_TOKEN`). A person's token in
  Actions is still checked as a person's. Observed failing before the code change
  (18 failures, all the new cases), passing after.

### Decided
- Test tokens are `"workflow-"` and `"other-app-"` plus `secrets.token_hex(8)`, made at
  import: nothing token-shaped is in the file. Each case sets or unsets
  `GITHUB_ACTIONS`, `GITHUB_TOKEN` and `GH_TOKEN` with `mock.patch.dict`, so a CI
  runner's own values don't reach a case.
- The check is in `trackers/github.py`, not `hostcli.py` (the task: nothing else in
  `hostcli.py` changes).

### Open, for the reviewer and the owner
- **Not covered: a workflow step that sets `GITHUB_TOKEN` itself to another App's
  token** (`env: GITHUB_TOKEN: ${{ steps.app.outputs.token }}`). Inside the process
  that value is the only `GITHUB_TOKEN` there is, so it compares equal and is accepted.
  The check rests on the workflow file (T-107) passing `secrets.GITHUB_TOKEN`.
- `GH_ENTERPRISE_TOKEN` and `GITHUB_ENTERPRISE_TOKEN` are not read: the bot's id is
  refused on any host but github.com before the token is looked at.
- The earlier open items (first acceptance criterion and the epic's interface row
  against the code; a hand run with the bot's id is refused; docs) are unchanged.
- `yanf check --task T-108`: PASS in 80.75 s on the tree committed as `d03d4ed`.
