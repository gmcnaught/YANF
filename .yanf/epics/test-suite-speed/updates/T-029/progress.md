## 2026-12-03
- Did: fixtures commit 48c90d1. Per-test projects come from module templates (helpers.module_template,
  built before ProjectTest.setUp so a failed build leaves no dirs) in GitHubTest (+BodyTest with its epic),
  TrackerTest, the check/inbox/readiness classes, PlanningTest, BuildToShipTest, CheckEvidenceGitTest
  (worktree started in the template), HeadStateFailureTest, PrFieldTest, WorktreeTest, RiskRuleTest,
  ChatApprovalTest. Test bodies unchanged.
- Did: merges commit 5c71cf2. PreflightTest visibility x3 -> test_visibility, ConfigFormsTest forms x5 ->
  test_forms, ComponentsTest bindings x3 -> test_bindings; subTest case=<old name>; 11 ids mapped in
  tests/condensed/rest.txt (net -8 tests). No gate-test id mapped; gate files changed in setUp only.
- Decided: `new task API --depends T-001` stays in BuildToShipTest/WorktreeTest setUp: no other fixture
  makes that check, so templating it lost a ledger fixture entry (10 rule-2 findings).
- Decided: no merges where cases need their own project with body steps (FailureTest mappings, StatusTest,
  check/inbox CheckTest): a merged loop would rebuild the same project per case and save nothing, and a
  shared prefix outside the subTests loses the per-case ledger entries. StatusMapTest is pure (0.000s), so
  merging it saves nothing (PRD out of scope: no condensing for its own sake). Small files untouched.
- Proofs: ledger check 0 findings (644 tests). Coverage compare vs baseline: 0 lost, 7 gained, captured
  from a plain clone; a capture from the linked worktree "loses" config.py:67 + its branch because that
  line only runs when the process cwd is a main checkout (cwd effect, not a test change).
  Mutations (suite_ledger mutate), each caught: github.py public->private, drop the "couldn't tell"
  branch (PreflightTest.test_visibility); config.py table default type markdown->github, string form
  settings {}->{"type": t}, bad-config code -> bad-tracker (ConfigFormsTest.test_forms); components.py
  known script ok->error, drop the [stage.x]-not-in-stages warning, "isn't bound" text
  (ComponentsTest.test_bindings). Dropping `if not isinstance(t, str)` is not caught, before or after
  (equivalent at the CLI: get_tracker still says bad-config).
  Isolation: each changed file passes alone and in reverse method order; no temp dirs left (private TMPDIR).
  Timing, base fafb27c vs this branch, 13 files, interleaved on a loaded machine: CPU 13.1/13.7s ->
  10.4/10.3s; wall 21.0/22.1s -> 15.9/14.4s; subprocesses 3700 -> 2927.
- Open: other tasks templating their setUps could remove the last fixture that makes a setup check this
  branch relies on (ledger rule 2 counts fixture entries suite-wide); re-run the ledger after merging.
