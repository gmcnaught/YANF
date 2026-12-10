"""The proposal artifact (prd/pm-proposals R1): schema, loading, validate and the advance gate.

Nothing creates a proposal file yet, so each test writes its own with frontmatter.dump.
"""

import unittest

from helpers import ProjectTest

from yanf import frontmatter, schemas
from yanf.artifacts import Repo
from yanf.config import Config

BODY = "\n# Close T-001\n\n## Rationale\n\nNobody has touched it in a month.\n\n## Evidence\n\n- yanf status\n"


def _meta(id_="P-001", **over):
    meta = {
        "id": id_,
        "title": "Close T-001",
        "kind": "close",
        "status": "open",
        "targets": ["T-001"],
        "key": "close-t-001",
        "close_to": "discarded",
        "created": "2026-01-31T12:00:00Z",
        "updated": "2026-01-31T12:00:00Z",
    }
    meta.update(over)
    return {k: v for k, v in meta.items() if v is not _DROP}


_DROP = object()


class ProposalTest(ProjectTest):
    def setUp(self):
        super().setUp()
        self.approved_prd()
        self.ok("new", "epic", "login")
        self.ok("new", "task", "login", "Build the form")  # T-001

    def write(self, name="P-001", body=BODY, **over):
        """Write .yanf/proposals/<name>.md; its id is the file's name unless `id` is given."""
        over.setdefault("id", name)
        id_ = over.pop("id")
        path = self.tmp / ".yanf" / "proposals" / f"{name}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(frontmatter.dump(_meta(id_, **over), body), encoding="utf-8")
        return path

    def issues(self, ref=None, expect=0):
        code, res = self.y("validate", *([ref] if ref else []))
        self.assertEqual(code, expect, res)
        return res["data"]["issues"]

    def codes(self, ref=None, expect=0, severity="error"):
        return [i["code"] for i in self.issues(ref, expect) if i["severity"] == severity]


class SchemaTest(unittest.TestCase):
    def test_the_contract(self):
        s = schemas.SCHEMAS["proposal"]
        self.assertEqual(s["prefix"], "P")
        self.assertEqual(s["required"], ["id", "title", "kind", "status", "targets", "key", "created", "updated"])
        self.assertEqual(s["enums"], {
            "kind": ["reprioritize", "split", "close", "scope", "revert"],
            "status": ["open", "accepted", "rejected"],
            "close_to": ["discarded", "rejected", "duplicate"],
        })
        self.assertEqual(s["lists"], ["targets", "applied"])
        self.assertEqual(s["transitions"], {"open": ["accepted", "rejected"], "accepted": [], "rejected": []})
        self.assertEqual(s["sections"], ["Rationale", "Evidence"])

    def test_both_decisions_are_gated(self):
        self.assertEqual(schemas.GATED, {"prd": {"approved"}, "proposal": {"accepted", "rejected"}})
        # Every status a proposal can move to is gated: `yanf advance` can never change one.
        s = schemas.SCHEMAS["proposal"]
        reachable = {to for tos in s["transitions"].values() for to in tos}
        self.assertEqual(reachable, schemas.GATED["proposal"])

    def test_the_template(self):
        body = schemas.TEMPLATES["proposal"].format(title="Close T-001", rationale="Stale.", evidence="")
        self.assertIn("# Close T-001\n", body)
        self.assertLess(body.index("## Rationale"), body.index("## Evidence"))


class ValidateTest(ProposalTest):
    def test_a_proposal_with_r1s_fields_is_valid(self):
        self.write()
        self.assertEqual(self.issues(), [])
        self.assertEqual(self.issues("P-001"), [])

    def test_every_kind_status_and_close_to_is_accepted(self):
        for n, kind in enumerate(schemas.SCHEMAS["proposal"]["enums"]["kind"], 1):
            self.write(f"P-{n:03d}", kind=kind, close_to=_DROP)
        for n, close_to in enumerate(schemas.SCHEMAS["proposal"]["enums"]["close_to"], 11):
            self.write(f"P-{n:03d}", close_to=close_to)
        self.write("P-021", status="accepted", decided_by="Test Person", decided_at="2026-02-01T12:00:00Z",
                   applied=["T-001"])
        self.write("P-022", status="rejected", decided_by="Test Person")
        self.assertEqual(self.issues(), [])

    def test_unknown_enum_values_are_errors(self):
        for field in ("kind", "status", "close_to"):
            with self.subTest(field=field):
                self.write(**{field: "learning"})
                found = [i for i in self.issues(expect=1) if i["code"] == "bad-value"]
                self.assertEqual(len(found), 1, found)
                self.assertIn(f"'{field}'", found[0]["message"])

    def test_empty_targets_is_an_error(self):
        self.write(targets=[])
        found = self.issues(expect=1)
        self.assertEqual([i["severity"] for i in found], ["error"])
        self.assertIn("'targets'", found[0]["message"])

    def test_targets_that_arent_a_list_or_are_missing_are_errors(self):
        self.write(targets="T-001")
        self.assertEqual(self.codes(expect=1), ["bad-value"])
        self.write(targets=_DROP)
        self.assertEqual(self.codes(expect=1), ["missing-field"])

    def test_applied_must_be_a_list(self):
        self.write(applied="T-001")
        self.assertEqual(self.codes(expect=1), ["bad-value"])

    def test_a_missing_rationale_is_an_error(self):
        self.write(body="\n# Close T-001\n\n## Evidence\n\n- yanf status\n")
        self.assertEqual(self.codes(expect=1), ["missing-section"])

    def test_an_empty_rationale_is_an_error_in_every_status(self):
        empty = "\n# Close T-001\n\n## Rationale\n<!-- why -->\n\n## Evidence\n\n- yanf status\n"
        for status in ("open", "accepted", "rejected"):
            with self.subTest(status=status):
                self.write(body=empty, status=status, decided_by="Test Person")
                self.assertEqual(self.codes(expect=1), ["empty-section"])

    def test_evidence_may_be_empty(self):
        self.write(body="\n# Close T-001\n\n## Rationale\n\nStale.\n\n## Evidence\n")
        self.assertEqual(self.issues(), [])

    def test_placeholder_words_in_a_rationale_are_allowed(self):
        for status in ("open", "accepted"):
            for marker in schemas.PLACEHOLDER_MARKERS:
                with self.subTest(status=status, marker=marker):
                    body = f"\n# Close T-001\n\n## Rationale\n\nIts description still says {marker}.\n\n## Evidence\n"
                    self.write(body=body, status=status, decided_by="Test Person")
                    self.assertEqual(self.issues(), [])

    def test_decided_at_must_be_a_date(self):
        self.write(status="accepted", decided_by="Test Person", decided_at="yesterday")
        self.assertEqual(self.codes(expect=1), ["bad-date"])
        self.write(decided_at="2026-02-01T12:00:00Z")  # set on an open proposal: only its form is checked
        self.assertEqual(self.issues(), [])

    def test_a_decided_proposal_needs_decided_by(self):
        for status in ("accepted", "rejected"):
            for decided_by in (_DROP, "", None):
                with self.subTest(status=status, decided_by=decided_by):
                    self.write(status=status, decided_by=decided_by)
                    self.assertEqual(self.codes(expect=1), ["undecided"])
        self.write(status="open")
        self.assertEqual(self.issues(), [])

    def test_a_target_that_doesnt_exist_is_only_a_warning(self):
        self.write(targets=["T-001", "T-404", "I-9"])
        found = self.issues(expect=0)
        self.assertEqual([(i["code"], i["severity"]) for i in found], [("dangling-ref", "warning")] * 2)
        self.assertIn("T-404", found[0]["message"])

    def test_id_must_match_the_file_name(self):
        self.write("P-001", id="P-002")
        self.assertEqual(self.codes(expect=1), ["id-mismatch"])

    def test_a_long_id_is_valid(self):
        self.write("P-2567890123")
        self.assertEqual(self.issues(), [])
        self.assertEqual(self.issues("P-2567890123"), [])
        for ref in ("P-2567890123", "p-2567890123"):
            data = self.ok("show", ref)
            self.assertEqual((data["ref"], data["type"], data["kind"]), ("P-2567890123", "proposal", "close"))
            self.assertEqual(data["sections"]["Rationale"], "Nobody has touched it in a month.")

    def test_an_id_under_three_digits_is_an_error(self):
        self.write("P-12")
        found = [i for i in self.issues(expect=1) if i["severity"] == "error"]
        self.assertEqual([(i["ref"], i["code"]) for i in found], [("P-12", "bad-id")])

    def test_ids_that_arent_digits_are_errors(self):
        for name in ("P-abc", "P-001a", "P-"):
            with self.subTest(name=name):
                path = self.write(name)
                self.assertEqual(self.codes(expect=1), ["bad-id"])
                path.unlink()


class LoadingTest(ProposalTest):
    def repo(self):
        return Repo(Config.load(self.tmp))

    def test_scan_loads_proposals_by_file_stem(self):
        self.write("P-001")
        self.write("P-2567890123")
        (self.tmp / ".yanf" / "proposals" / "notes.md").write_text("not a proposal\n")
        self.assertEqual([a.ref for a in self.repo().all("proposal")], ["P-001", "P-2567890123"])

    def test_path_for_and_next_id(self):
        repo = self.repo()
        self.assertEqual(repo.next_id("proposal"), "P-001")
        self.assertEqual(repo.path_for("proposal", id_="P-001"), self.tmp / ".yanf" / "proposals" / "P-001.md")
        self.write("P-007")
        self.assertEqual(self.repo().next_id("proposal"), "P-008")
        self.assertEqual(self.repo().next_id("task"), "T-002")  # each type counts its own

    def test_other_commands_still_run_with_a_proposal_present(self):
        before = {c: self.ok(c) for c in ("status", "next", "inbox")}
        self.write()
        for c, data in before.items():
            self.assertEqual(self.ok(c), data, c)


class NoProposalsDirTest(ProposalTest):
    def test_a_project_without_the_directory_works_as_before(self):
        proposals = self.tmp / ".yanf" / "proposals"
        self.assertFalse(proposals.exists())
        before = {c: self.ok(c) for c in ("status", "next", "inbox", "validate")}
        self.assertFalse(proposals.exists())
        self.assertEqual(before["validate"]["issues"], [])
        self.assertNotIn("proposal", before["status"]["counts"])
        # An empty directory changes nothing either.
        proposals.mkdir()
        for c, data in before.items():
            self.assertEqual(self.ok(c), data, c)


class AdvanceGateTest(ProposalTest):
    def test_advance_cant_accept_or_reject(self):
        path = self.write()
        raw = path.read_bytes()
        for to in ("accepted", "rejected"):
            with self.subTest(to=to):
                self.fails("advance", "P-001", to, code=1, error="gated")
                self.assertEqual(path.read_bytes(), raw)

    def test_a_decided_proposal_cant_be_advanced(self):
        for status in ("accepted", "rejected"):
            path = self.write(status=status, decided_by="Test Person")
            raw = path.read_bytes()
            for to, error in (("open", "bad-transition"), ("accepted", "gated"), ("rejected", "gated"),
                              ("done", "bad-status")):
                with self.subTest(status=status, to=to):
                    self.fails("advance", "P-001", to, code=1, error=error)
                    self.assertEqual(path.read_bytes(), raw)

    def test_gate_approve_doesnt_decide_a_proposal(self):
        path = self.write()
        raw = path.read_bytes()
        self.fails("gate", "approve", "P-001", code=1, error="no-gate")
        self.assertEqual(path.read_bytes(), raw)


if __name__ == "__main__":
    unittest.main()
