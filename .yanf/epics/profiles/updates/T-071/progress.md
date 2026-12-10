# T-071 progress

## 2026-12-09
- Did: `config.py`: `Config.load(root, profile=None)`, `with_profile` (a `copy.copy`, no new
  `Config`), `profile`, `epics`, `profile_names`, `profile_problems`, `stage_tables`,
  `any_roles`, `any_builder_slots`; `stages`, `stage()`, `roles` return the effective values
  (`builder_slots` follows through `stage()`).
- Did: `cli.py`: `--profile` declared on the shared parser next to `--json` and `--root`
  (`argparse.SUPPRESS`); `_config(args)` is the one reader of the flag and `YANF_PROFILE`, used by
  `_repo`, `cmd_components`, `cmd_role`, `cmd_commit`. `cmd_init` keeps its own `Config.load(root)`.
  `cmd_next` adds `profile` to each action when one is selected.
- Did: `log.py` adds `profile` to a row when the config has one; `check.py` runs each check
  without `YANF_PROFILE`; `validate.py` uses `any_builder_slots` for a task's `role`;
  `tests/helpers.py` saves and clears `YANF_PROFILE` in both places.
- Did: `tests/test_profiles_config.py` (24 tests) and `tests/test_profiles_gates.py` (7 tests),
  all passing. Commit `7aea063` on `yanf/profiles/T-071`.
- Decided: a problem's `key` is the full dotted name in `yanf.toml` (`profile.p.stage.define.gate`;
  `profile.p` for the name or the table itself), so the `bad-config` message and T-074's
  `issues` can use it as written. The message lists every problem, not only the first.
- Decided: `roles.<verifying slot>` is refused whenever the key is present, even when it repeats
  the base agent (R2.4 says "rebinds"; a repeat has no use and the stricter reading is simpler).
- Decided: R2.1 and R2.3 apply only when the stage has a base `[stage.<s>]` table. A stage that
  is listed in `[lifecycle].stages` with no table is treated as profile-only.
- Decided: `any_roles` and `any_builder_slots` keep only strings from the base tables too, not
  only from profiles, so `set(any_builder_slots)` cannot raise on a malformed base either.
- Decided: verifying slots are read as the task says (base `stage.*.steps` roles and raw
  `[[risk.impact_rule]].reviewer`). `[[extend]]` roles (T-077) are not included.

### Blocked: a contract test would have to change
- `yanf check --task T-071`: `validate`, `components`, `hygiene` pass; `test` fails with 1 of
  1424: `test_verify_binding.ParserTest.test_review_record_has_no_option_that_sets_the_commit`.
- It asserts the exact set of argparse dests on `yanf review record`:
  `{help, json, root, task, verdict, summary, finding, allow_unchecked, guide}`. Declaring
  `--profile` on the shared parser (the task: "declared next to `--json` and `--root`"; R3:
  "every command accepts `--profile`", `yanf review` named) adds `profile` to that set.
- `tests/test_verify_binding.py` is in the epic's Contracts, so I did not edit it.
- Options:
  1. A person approves adding `"profile"` to that one set. The test's purpose (no option that
     sets the verified commit) is unchanged: the loop over option names still runs. Needs no
     engine change; the branch then passes as committed.
  2. Keep the test as is and give `review record` a shared parser without `--profile`. Then
     `yanf review record T-001 --profile p` is a usage error (only `yanf --profile p review …`
     works), which is against R3 and R7 ("`--profile <name>` on every call").
  3. Strip `--profile` from argv before argparse. Hand-written option parsing, against the
     task's "declared next to `--json`" and the project's reuse rule.

- Open: `[[extend]]` roles are not verifying slots for R2.4. Today `extensions` is only reported
  by `yanf components`; if a later task makes them run as verify steps, a profile could rebind
  one. Not in this task's notes; for the architect.
- Open: `docs/cli.md` has no `--profile` yet (T-075).

- 2026-12-09: the owner approved the contract-test edit in chat ("approve T-128 T-134 T-131 T-114 T-107 prd/config-fail-closed, T-071 test edit"): add "profile" to the option set in tests/test_verify_binding.py ParserTest.test_review_record_has_no_option_that_sets_the_commit; the no-commit-option check stays.

## 2026-12-09 (after the approval)
- Did: added `"profile"` to the pinned option set in `tests/test_verify_binding.py` `ParserTest.test_review_record_has_no_option_that_sets_the_commit`; nothing else in that file changed, and the loop that refuses commit-setting option names is as it was. Commit `82d2702`.
- Did: `yanf check --task T-071` passes at `82d2702`: validate, components, test (1424), hygiene; 100.65s of the 120s budget.
