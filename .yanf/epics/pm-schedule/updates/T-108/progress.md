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
