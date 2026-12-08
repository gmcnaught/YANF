## 2026-12-08
- Did: `hostcli.py`: new patterns `_ANTHROPIC_KEY`, `_OPENAI_KEY`, `_AWS_KEY_ID`, `_SLACK_TOKEN`,
  `_GOOGLE_KEY` (grouped as `_KEYS`) and `_PEM_KEY`, all in `_STRICT` and in `redact`.
  `_QUERY_TOKEN` gains `api_key`, `apikey`, `secret`, `client_secret` (value of 8 or more) and
  every value is the task's approved character set (stops at a quote, backslash, angle bracket).
  `_AUTH_HEADER` takes an optional quote after the name and before the value. `check_body`'s
  message names the four kinds in words.
- Did: `trackers/common.py`: `outgoing_body` checks both limits again on the redacted text
  (`body-too-long`, message gives sizes only).
- Did: tests. Pure rows in `tests/test_outgoing_body.py` (`NewFormatsTest`,
  `SizeAfterRedactionTest`) and `tests/test_hostcli.py` (`NewFormatRedactionTest`);
  command rows in the new `tests/test_secret_formats.py` (both commands, bodies on standard
  input). Design §7 `github` row updated. Confirmed the new pure tests fail against the
  pre-task `hostcli.py`/`common.py` and existing tests in both files pass unchanged.
- Did: `yanf check --task T-059` passes (test 103.3s of the 120s budget; T-060 may have been
  running its own tests at the time).
- Decided: `redact` runs `_PEM_KEY` first. A later replacement inside the base64 would put
  `[` `]` in it and leave the block's tail visible.
- Decided: one `_PEM_KEY` pattern serves both uses: the header, then optionally the body and the
  END line of the same label. The body class has no `-`, so the run ends at the first dash and
  is walked back once. `test_long_adversarial_text_is_redacted_quickly` covers the new patterns
  with 100,000-character inputs.
- Decided: no lookbehind on the Slack and Google patterns (the task gives none; adding one
  would match less than the plan the owner approved).
- Decided: in `test_secret_formats.py` each format is one JSON-output run per command (17 rows);
  the text output is checked by one run per command with every format in the body, a line
  each. The text output prints the same error message, which holds line numbers only. Per-row
  text runs would add about 34 in-process runs (68 git subprocesses) to a check already at
  103s. The largest new test method starts 48 subprocesses.
- Decided: `test_hostcli.py` and `test_secret_formats.py` import the module
  `test_outgoing_body` for its row builders (functions and tuples, no test class), so the
  values are built in one place.
- Open (not this task, found while testing): the existing `_URL_USERINFO` pattern is quadratic
  on text like `a-a-a-…` (`\b` starts it at every word and its scheme class runs to the end):
  1.4s for 60,000 characters, 5.5s for 120,000, measured on the pre-task pattern. `check_body`
  input is capped at 60,000 characters; `redact` on host output is not capped. Left unchanged:
  fixing it changes an existing pattern outside the approved plan. The new timing test's rows
  avoid that shape and say so in a comment.
- Open: `docs/cli.md` (lines ~389-390, the guard under `yanf tracker comment`) still lists only
  the old refused formats. It is outside this task's scope (`docs/design.md` only).
- Open: consequences of the approved query-value set, for the reviewer: a value that starts
  with a quote (`?token="abc"`) no longer matches at all (it did before, quote included), and
  the text after a quote inside a value stays visible (`?password=a"b` keeps `"b`).
- Open: the quoted-header change also makes `Authorization: "x"` (unquoted name, quoted value)
  redact, which it did not before; and a quoted `Digest` value is replaced to the end of its
  line, as the unquoted one is.
- Open: the task asks for the `harness-engineer` in verify; `yanf.toml`'s high-impact rule
  doesn't list `hostcli.py`, so that reviewer has to be asked for explicitly.
