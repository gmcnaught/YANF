"""What is left around verify evidence now the hook has no evidence rule (T-175): CI runs the
whole suite on each pull request, so a hand-written check.json can't merge a failing change.
The approval rule beside it is unchanged, and `yanf check --task` still writes the evidence."""

import test_hooks
from helpers import ProjectTest, module_template

IMPL = test_hooks.IMPL
UPD = ".yanf/epics/login/updates/T-001"
CHECK = f"{UPD}/check.json"


class EvidenceHookTest(ProjectTest):
    # The same project HookTest builds; its helpers are borrowed, not inherited,
    # so test_hooks.py's own tests don't run twice.
    pre = test_hooks.HookTest.pre
    bash = test_hooks.HookTest.bash

    init = False  # the template is an initialized project

    def setUp(self):
        super().setUp()
        self.use_template(module_template(test_hooks.LOGIN))
        (self.tmp / UPD).mkdir(parents=True, exist_ok=True)

    def assertBash(self, expected, command):
        for agent in (None, IMPL):
            with self.subTest(command=command, agent=agent):
                self.assertEqual(self.bash(command, agent), expected)

    def test_existing_approval_rule_unchanged(self):
        self.assertBash("deny", "sed -i 's/approved_by: null/approved_by: me/' .yanf/prds/x.md")
        self.assertBash("allow", "grep -n approved_by .yanf/prds/login.md")

    def test_yanf_check_still_writes_evidence(self):
        self.ok("advance", "T-001", "in-progress")
        self.ok("check", "--task", "T-001")
        self.assertTrue((self.tmp / CHECK).is_file())
