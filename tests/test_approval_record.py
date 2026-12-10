"""T-154: a plan approval records the tier and the contracts it covers (prd/variants-contracts R7).

Recording only: `plan_approved_tier` and `plan_approved_contracts` on the task, `tier` and
`contracts` on its `gate-approve` log event. Nothing reads them yet, so every answer the
engine gives is the same with and without them.
"""

import re
from unittest import mock

from helpers import (
    FILLED_PRD,
    ProjectTest,
    approve_prd,
    fill_sections_in,
    init_project,
    module_template,
    run_yanf,
    template_project,
    template_steps,
)

from yanf import frontmatter

TASK = ".yanf/epics/login/T-001.md"
FIELDS = ("plan_approved_tier", "plan_approved_contracts")
CHAT = ("--via", "chat", "--as", "Pat", "--quote", "approve T-001")


def tasks_and_prd_in_review(path):
    """High-risk T-001 and unrated T-002, both `open`; the PRD `second` in review; chat approvals on."""
    root = template_project(path)
    run_yanf(root, "new", "epic", "login")
    run_yanf(root, "new", "task", "login", "Auth", "--impact", "high", "--likelihood", "high")
    run_yanf(root, "new", "task", "login", "Docs")
    for task in ("T-001", "T-002"):
        fill_sections_in(root / f".yanf/epics/login/{task}.md",
                         {"Description": "Build it.", "Acceptance Criteria": "- [ ] It works"})
    run_yanf(root, "new", "prd", "second")
    fill_sections_in(root / ".yanf/prds/second.md", FILLED_PRD)
    run_yanf(root, "advance", "prd/second", "in-review")
    cfg = root / "yanf.toml"
    cfg.write_text(cfg.read_text() + "\n[gates]\nchat_approvals = true\n")


TEMPLATE = template_steps(init_project, approve_prd, tasks_and_prd_in_review)


class ApprovalRecordTest(ProjectTest):
    init = False  # the template is an initialized project

    def setUp(self):
        template = module_template(TEMPLATE)
        super().setUp()
        self.use_template(template)

    # -- helpers --------------------------------------------------------------

    def meta(self, ref="T-001"):
        return self.ok("show", ref)["meta"]

    def last_event(self):
        return self.ok("log", "--limit", "1")[0]

    def set_line(self, key, value, rel=TASK):
        """Set one front-matter line of a task's file, adding it after `status` if it isn't there."""
        p = self.tmp / rel
        s = p.read_text()
        line = f"{key}: {value}\n"
        if re.search(rf"^{key}:", s, flags=re.M):
            s = re.sub(rf"^{key}:.*\n", line, s, count=1, flags=re.M)
        else:
            s = re.sub(r"^(status:.*\n)", lambda m: m.group(1) + line, s, count=1, flags=re.M)
        p.write_text(s)

    def drop_lines(self, *keys, rel=TASK):
        p = self.tmp / rel
        s = p.read_text()
        for key in keys:
            s = re.sub(rf"^{key}:.*\n", "", s, flags=re.M)
        p.write_text(s)

    def snapshot(self):
        """Every file in the project, as bytes."""
        return {str(p.relative_to(self.tmp)): p.read_bytes() for p in sorted(self.tmp.rglob("*")) if p.is_file()}

    def answers(self):
        """What `gate check` (exit code and envelope), `next` and `inbox` say, for both tasks."""
        return {
            "gate T-001": self.y("gate", "check", "T-001"),
            "gate T-002": self.y("gate", "check", "T-002"),
            "next": self.ok("next"),
            "inbox": self.ok("inbox"),
        }

    # -- what is recorded -----------------------------------------------------

    def test_a_high_risk_approval_records_tier_and_no_contracts(self):
        self.ok("gate", "approve", "T-001")
        meta = self.meta()
        self.assertEqual(meta["plan_approved_tier"], "high")
        self.assertEqual(meta["plan_approved_contracts"], [])
        self.assertEqual((meta["plan_approved_by"], bool(meta["plan_approved_at"])), ("Test Person", True))
        event = self.last_event()
        self.assertEqual((event["event"], event["ref"], event["by"]), ("gate-approve", "T-001", "Test Person"))
        self.assertEqual((event["tier"], event["contracts"]), ("high", []))
        self.assertNotIn("via", event)

    def test_a_chat_approval_records_them_with_its_own_fields(self):
        g = self.ok("gate", "approve", "T-001", *CHAT)
        self.assertEqual((g["approved"], g["approved_by"], g["approved_via"]), (True, "Pat", "chat"))
        meta = self.meta()
        self.assertEqual((meta["plan_approved_tier"], meta["plan_approved_contracts"]), ("high", []))
        self.assertEqual((meta["plan_approved_by"], meta["plan_approved_via"], meta["plan_approved_quote"]),
                         ("Pat", "chat", "approve T-001"))
        event = self.last_event()
        self.assertEqual((event["by"], event["via"], event["quote"]), ("Pat", "chat", "approve T-001"))
        self.assertEqual((event["tier"], event["contracts"]), ("high", []))

    def test_an_approval_in_verify_records_them(self):
        self.set_line("status", "in-verify")
        self.ok("gate", "approve", "T-001")
        meta = self.meta()
        self.assertEqual(meta["status"], "in-verify")
        self.assertEqual((meta["plan_approved_tier"], meta["plan_approved_contracts"]), ("high", []))
        event = self.last_event()
        self.assertEqual((event["tier"], event["contracts"]), ("high", []))

    def test_declared_contracts_are_recorded_and_a_new_approval_records_the_new_list(self):
        self.set_line("changes_contracts", "[a, b]")
        self.ok("gate", "approve", "T-001")
        self.assertEqual(self.meta()["plan_approved_contracts"], ["a", "b"])
        self.assertEqual(self.last_event()["contracts"], ["a", "b"])
        first = self.ok("log")
        self.set_line("changes_contracts", "[a]")
        self.ok("gate", "approve", "T-001")
        meta = self.meta()
        self.assertEqual((meta["plan_approved_tier"], meta["plan_approved_contracts"]), ("high", ["a"]))
        self.assertEqual(meta["changes_contracts"], ["a"])
        event = self.last_event()
        self.assertEqual((event["tier"], event["contracts"]), ("high", ["a"]))
        log = self.ok("log")
        self.assertEqual(log[:len(first)], first)  # the earlier event is untouched
        self.assertEqual(len(log), len(first) + 1)

    def test_one_string_of_contracts_is_recorded_as_a_list(self):
        self.set_line("changes_contracts", "a")
        self.ok("gate", "approve", "T-001")
        self.assertEqual(self.meta()["plan_approved_contracts"], ["a"])
        self.assertEqual(self.last_event()["contracts"], ["a"])

    def test_values_already_there_are_replaced_not_merged(self):
        self.set_line("plan_approved_tier", "medium")
        self.set_line("plan_approved_contracts", "[x, y]")
        self.set_line("changes_contracts", "[a]")
        self.ok("gate", "approve", "T-001")
        meta = self.meta()
        self.assertEqual((meta["plan_approved_tier"], meta["plan_approved_contracts"]), ("high", ["a"]))
        text = (self.tmp / TASK).read_text()
        for key in FIELDS:
            self.assertEqual(len(re.findall(rf"^{key}:", text, flags=re.M)), 1, key)
        self.set_line("changes_contracts", "[]")
        self.ok("gate", "approve", "T-001")
        self.assertEqual(self.meta()["plan_approved_contracts"], [])
        self.assertEqual(self.last_event()["contracts"], [])

    def test_the_recorded_list_is_a_copy(self):
        # The task's own declaration isn't changed by recording it.
        self.set_line("changes_contracts", "[a, b]")
        self.ok("gate", "approve", "T-001")
        self.assertEqual(self.meta()["changes_contracts"], ["a", "b"])

    # -- the file -------------------------------------------------------------

    def test_the_file_validates_and_reads_back_the_same(self):
        self.set_line("changes_contracts", "[a, b]")
        self.ok("gate", "approve", "T-001")
        self.assertEqual([i for i in self.ok("validate")["issues"] if i["severity"] == "error"], [])
        p = self.tmp / TASK
        text = p.read_text()
        meta, body = frontmatter.parse(text)
        self.assertEqual((meta["plan_approved_tier"], meta["plan_approved_contracts"]), ("high", ["a", "b"]))
        self.assertEqual(frontmatter.dump(meta, body), text)
        self.ok("validate")
        self.assertEqual(p.read_text(), text)

    def test_an_empty_list_reads_back_the_same(self):
        self.ok("gate", "approve", "T-001")
        text = (self.tmp / TASK).read_text()
        meta, body = frontmatter.parse(text)
        self.assertEqual(meta["plan_approved_contracts"], [])
        self.assertEqual(frontmatter.dump(meta, body), text)

    # -- a PRD ----------------------------------------------------------------

    def test_a_prd_approval_writes_neither_field_and_its_event_is_as_before(self):
        self.ok("gate", "approve", "prd/second")
        meta = self.meta("prd/second")
        text = (self.tmp / ".yanf/prds/second.md").read_text()
        for key in FIELDS + ("approved_tier", "approved_contracts", "tier", "contracts"):
            self.assertNotIn(key, meta)
            self.assertNotIn(f"{key}:", text)
        event = self.last_event()
        self.assertEqual((event["event"], event["ref"], event["by"]), ("gate-approve", "prd/second", "Test Person"))
        self.assertEqual(sorted(set(event) - {"ts", "at", "time", "actor"}), ["by", "event", "ref"])

    def test_a_prd_chat_approval_event_is_as_before(self):
        self.ok("gate", "approve", "prd/second", "--via", "chat", "--as", "Pat", "--quote", "approve prd/second")
        event = self.last_event()
        self.assertNotIn("tier", event)
        self.assertNotIn("contracts", event)
        self.assertEqual((event["via"], event["quote"]), ("chat", "approve prd/second"))

    # -- refusals -------------------------------------------------------------

    def test_a_refused_approval_changes_neither_the_file_nor_the_log(self):
        self.set_line("changes_contracts", "[a]")
        before = self.snapshot()
        self.fails("gate", "approve", "T-002", error="not-required")
        self.assertEqual(self.snapshot(), before)

        self.set_line("status", "in-progress")
        before = self.snapshot()
        self.fails("gate", "approve", "T-001", error="too-late")
        self.assertEqual(self.snapshot(), before)

        self.set_line("status", "open")
        before = self.snapshot()
        problem = [{"severity": "error", "message": "broken", "ref": "T-001"}]
        with mock.patch("yanf.gates.validate_artifact", return_value=problem):
            self.fails("gate", "approve", "T-001", error="invalid")
        self.assertEqual(self.snapshot(), before)
        for key in FIELDS:
            self.assertNotIn(key, self.meta())

    # -- nothing reads them ---------------------------------------------------

    def test_gate_check_next_and_inbox_answer_the_same_without_the_fields(self):
        unapproved = self.answers()
        code, before = unapproved["gate T-001"]
        self.assertEqual((code, before["data"]["approved"]), (1, False))
        self.assertEqual([i["kind"] for i in unapproved["inbox"] if i["ref"] == "T-001"], ["approve-plan"])
        self.set_line("changes_contracts", "[a, b]")
        g = self.ok("gate", "approve", "T-001")
        with_fields = self.answers()
        code, after = with_fields["gate T-001"]
        self.assertEqual((code, after["data"]), (0, g))
        self.assertEqual(sorted(g), sorted(before["data"]))  # no new key in the answer
        self.assertEqual((g["approved"], g["required"], g["risk"]), (True, True, "high"))
        self.assertIn("T-001", [a["ref"] for a in with_fields["next"]])
        self.assertNotIn("T-001", [i["ref"] for i in with_fields["inbox"]])
        # The same task as an engine before T-154 would have left it.
        self.drop_lines(*FIELDS)
        for key in FIELDS:
            self.assertNotIn(key, self.meta())
        self.assertEqual(self.answers(), with_fields)
        self.ok("advance", "T-001", "in-progress")

    def test_a_task_approved_with_the_fields_can_be_built(self):
        self.fails("advance", "T-001", "in-progress", error="gated")
        self.ok("gate", "approve", "T-001")
        self.ok("advance", "T-001", "in-progress")
        meta = self.meta()
        self.assertEqual((meta["status"], meta["plan_approved_tier"], meta["plan_approved_contracts"]),
                         ("in-progress", "high", []))
