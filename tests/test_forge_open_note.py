"""T-039: a failed `yanf forge open` leaves `updates/T-NNN/open.json`.

The note gives an `open-failed` inbox item and holds the task's ship action in
`yanf next` until a successful open deletes it, or a new verification makes it
stale. The project is test_forge_open's: A is `in-pr`, B is `in-verify` with a
PASS report.
"""

import contextlib
import io
import json
from unittest import mock

import helpers  # noqa: F401  (every test module imports it: it installs the subprocess guard)
from test_forge_open import GH_PR, SENTINEL, OpenProject, gh_pr
from yanf import cli, hostcli, inbox
from yanf.errors import YanfFail
from yanf.forge import open as forge_open

NOTE_KEYS = {"code", "message", "at", "branch", "commit"}
CREDENTIAL_URL = f"https://user:{SENTINEL}@github.com/acme/app.git"


class NoteProject(OpenProject):
    def note_path(self, ref=None):
        ref = ref or self.B
        return self.tmp / ".yanf" / "epics" / "login" / "updates" / ref / "open.json"

    def note(self):
        return json.loads(self.note_path().read_text(encoding="utf-8"))

    def write_note(self, **fields):
        note = {"code": "needs-person", "message": "a person looks", "at": "2026-01-01T00:00:00Z",
                "branch": self.branch, "commit": self.verified(self.B)}
        note.update(fields)
        self.note_path().parent.mkdir(parents=True, exist_ok=True)
        self.note_path().write_text(json.dumps(note), encoding="utf-8")
        return note

    def open_failed(self):
        return [i for i in self.ok("inbox") if i["kind"] == "open-failed"]

    def ships(self):
        return [a["ref"] for a in self.ok("next") if a["stage"] == "ship"]

    def raising(self, code, message="it broke"):
        """`forge open` fails with `code`, raised from inside the action."""
        return mock.patch.object(forge_open, "_run", side_effect=lambda *a, **k: (_ for _ in ()).throw(
            YanfFail(message, code=code, ref=self.B)))

    def closed_pr(self):
        self.hosts.script("gh", ["pr", "list"], stdout=json.dumps([gh_pr("CLOSED")]))


class NoteWrittenTest(NoteProject):
    def assert_note(self, code, branch=None):
        note = self.note()
        self.assertEqual(set(note), NOTE_KEYS)
        self.assertEqual(note["code"], code)
        self.assertEqual(note["branch"], branch or self.branch)
        self.assertEqual(note["commit"], self.verified(self.B))
        self.assertTrue(note["message"] and note["at"])
        items = self.open_failed()
        self.assertEqual([i["ref"] for i in items], [self.B])
        item = items[0]
        self.assertIn(code, item["why"])
        self.assertIn(note["message"], item["why"])
        self.assertIn(f"yanf forge open {self.B}", item["action"])
        self.assertEqual((item["code"], item["branch"], item["since"]), (code, note["branch"], note["at"]))
        self.assert_no_sentinel()

    def test_needs_person_closed_pull_request(self):
        self.assertEqual(self.open_failed(), [])
        self.closed_pr()
        self.fails("forge", "open", self.B, code=1, error="needs-person")
        self.assert_note("needs-person")
        self.assertIn(GH_PR, self.note()["message"])

    def test_host_error_url_that_isnt_one(self):
        self.hosts.script("gh", ["pr", "list"], stdout="[]")
        self.hosts.script("gh", ["pr", "create"], stdout="https://\n")
        self.fails("forge", "open", self.B, code=1, error="host-error")
        self.assert_note("host-error")

    def test_push_rejected(self):
        self.hosts.script("gh", ["pr", "list"], stdout="[]")
        with mock.patch.object(hostcli, "push", side_effect=lambda *a, **k: (_ for _ in ()).throw(
                YanfFail("origin rejected the push", code="push-rejected", ref=self.B))):
            self.fails("forge", "open", self.B, code=1, error="push-rejected")
        self.assert_note("push-rejected")

    def test_push_failed_pre_receive_hook(self):
        hook = self.bare / "hooks" / "pre-receive"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text("#!/bin/sh\necho 'policy says no' >&2\nexit 1\n")
        hook.chmod(0o755)
        self.hosts.script("gh", ["pr", "list"], stdout="[]")
        self.fails("forge", "open", self.B, code=1, error="push-failed")
        self.assert_note("push-failed")
        self.assertIsNone(self.remote_sha(self.branch))

    def test_unsafe_push_branch_is_the_base_branch(self):
        t = self.task(self.B)
        t.meta["branch"] = "main"
        t.save()
        self.fails("forge", "open", self.B, code=1, error="unsafe-push")
        self.assert_note("unsafe-push", branch="main")
        self.assertEqual(self.pushes(), [])

    def test_the_failure_is_reraised_unchanged(self):
        self.closed_pr()
        res = self.fails("forge", "open", self.B, code=1, error="needs-person")
        self.assertEqual(sorted(res), ["data", "errors", "next", "ok"])
        self.assertEqual(self.task(self.B).status, "in-verify")

    def test_credentials_in_the_message_are_redacted(self):
        with self.raising("needs-person", f"pushing to {CREDENTIAL_URL} was refused"):
            self.fails("forge", "open", self.B, code=1, error="needs-person")
        text = self.note_path().read_text(encoding="utf-8")
        item = json.dumps(self.open_failed())
        for shown in (text, item):
            self.assertNotIn(SENTINEL, shown)
            self.assertNotIn("user:", shown)
            self.assertIn("github.com/acme/app.git", shown)
        self.assert_no_sentinel()

    def test_a_second_failure_replaces_the_note(self):
        self.write_note(code="host-error", message="old")
        self.closed_pr()
        self.fails("forge", "open", self.B, code=1, error="needs-person")
        self.assertEqual(self.note()["code"], "needs-person")
        self.assertEqual([p.name for p in self.note_path().parent.glob("open*")], ["open.json"])


class NoNoteTest(NoteProject):
    def assert_no_note(self, error):
        self.assertFalse(self.note_path().exists())
        self.fails("forge", "open", self.B, code=1, error=error)
        self.assertFalse(self.note_path().exists(), error)
        self.assertEqual(self.open_failed(), [])

    def test_auth(self):
        self.hosts.script("gh", ["auth", "status"], code=1, stderr="You are not logged into any GitHub hosts\n")
        self.assert_no_note("auth")

    def test_unreachable(self):
        self.hosts.script("gh", ["auth", "status"], code=1, stderr="dial tcp: lookup api.github.com: no such host\n")
        self.assert_no_note("unreachable")

    def test_rate_limited(self):
        self.hosts.script("gh", ["pr", "list"], code=1, stderr="HTTP 429\n")
        self.assert_no_note("rate-limited")

    def test_not_verified(self):
        self.repo().verify_for(self.B).path.unlink()
        self.assert_no_note("not-verified")

    def test_bad_state(self):
        t = self.task(self.B)
        t.meta["status"] = "in-progress"
        t.save()
        self.assert_no_note("bad-state")

    def test_dirty(self):
        (self.wt / "scratch.txt").write_text("unsaved")
        self.assert_no_note("dirty")

    def test_risk_raised(self):
        with open(self.tmp / "yanf.toml", "a", encoding="utf-8") as f:
            f.write('\n[[risk.impact_rule]]\npaths = ["b.txt"]\nmin = "high"\nwhy = "b is precious"\n')
        self.assert_no_note("risk-raised")

    def test_gated(self):
        t = self.task(self.B)
        t.meta.update(impact="high", likelihood="high")
        t.save()
        self.assert_no_note("gated")

    def test_worktree_mismatch(self):
        with self.raising("worktree-mismatch"):
            self.assert_no_note("worktree-mismatch")

    def test_another_code_leaves_an_existing_note_as_it_is(self):
        self.write_note(message="the first failure")
        before = self.note_path().read_bytes()
        (self.wt / "scratch.txt").write_text("unsaved")
        self.fails("forge", "open", self.B, code=1, error="dirty")
        self.assertEqual(self.note_path().read_bytes(), before)


class NextTest(NoteProject):
    def test_a_note_holds_the_ship_action_and_points_to_the_inbox(self):
        code, before = self.y("next")
        self.assertEqual(self.ships(), [self.B])
        self.assertNotIn("yanf inbox", before["next"])
        self.write_note()
        code, res = self.y("next")
        self.assertEqual(code, 0)
        self.assertIsInstance(res["data"], list)
        self.assertEqual(res["data"], [a for a in before["data"] if a["ref"] != self.B])
        self.assertIn("yanf inbox", res["next"])
        self.note_path().unlink()
        code, after = self.y("next")
        self.assertEqual(after, before)

    def test_other_tasks_actions_are_unchanged(self):
        c = self.ok("new", "task", "login", "C")["ref"]
        self.fill_task(c, "login")
        before = self.ok("next")
        self.assertIn(c, [a["ref"] for a in before])
        self.write_note()
        self.assertEqual(self.ok("next"), [a for a in before if a["ref"] != self.B])

    def test_the_text_output_names_the_waiting_task(self):
        def text():
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(cli.main(["next", "--root", str(self.tmp)]), 0)
            return out.getvalue()

        plain = text()
        self.assertNotIn("inbox", plain.replace("Check `yanf inbox`", ""))
        self.write_note()
        held = text()
        self.assertIn(self.B, held)
        self.assertIn("yanf inbox", held)

    def test_an_unreadable_note_holds_the_ship_action(self):
        for raw in ("not json {", "[1, 2]", '"text"'):
            with self.subTest(raw=raw):
                self.note_path().parent.mkdir(parents=True, exist_ok=True)
                self.note_path().write_text(raw, encoding="utf-8")
                code, res = self.y("next")
                self.assertEqual(code, 0)
                self.assertNotIn(self.B, [a["ref"] for a in res["data"] if a["stage"] == "ship"])
                self.assertIn("yanf inbox", res["next"])

    def test_another_stage_filter_says_nothing_of_the_inbox(self):
        self.write_note()
        code, res = self.y("next", "--stage", "build")
        self.assertNotIn("yanf inbox", res["next"])
        code, res = self.y("next", "--stage", "ship")
        self.assertIn("yanf inbox", res["next"])


class InboxTest(NoteProject):
    def test_a_successful_rerun_deletes_the_note(self):
        self.closed_pr()
        self.fails("forge", "open", self.B, code=1, error="needs-person")
        self.assertEqual(len(self.open_failed()), 1)
        waiting = self.ok("status")["inbox"]
        self.assertEqual(self.ships(), [])

        self.gh_created()
        self.assertEqual(self.ok("forge", "open", self.B)["pr"], GH_PR)
        self.assertFalse(self.note_path().exists())
        self.assertEqual(self.open_failed(), [])
        # The open-failed item left (one fewer); the open moved B to in-pr, which adds its review-pr item.
        kinds = [(i["kind"], i["ref"]) for i in self.ok("inbox")]
        self.assertEqual(kinds.count(("review-pr", self.B)), 1)
        self.assertEqual(self.ok("status")["inbox"], waiting)
        self.assertEqual(len([k for k in kinds if k != ("review-pr", self.B)]), waiting - 1)

    def test_status_counts_the_item(self):
        before = self.ok("status")["inbox"]
        self.write_note()
        self.assertEqual(self.ok("status")["inbox"], before + 1)
        self.note_path().unlink()
        self.assertEqual(self.ok("status")["inbox"], before)

    def test_recording_an_existing_pull_request_deletes_the_note(self):
        self.write_note()
        self.hosts.script("gh", ["pr", "list"], stdout=json.dumps([gh_pr("OPEN")]))
        self.assertEqual(self.ok("forge", "open", self.B)["created"], False)
        self.assertFalse(self.note_path().exists())

    def test_already_open_deletes_the_note(self):
        self.gh_created()
        self.ok("forge", "open", self.B)
        self.write_note()
        waiting = self.ok("status")["inbox"]
        self.assertEqual(len(self.open_failed()), 1)
        self.ok("forge", "open", self.B)
        self.assertFalse(self.note_path().exists())
        self.assertEqual(self.open_failed(), [])
        self.assertEqual(self.ok("status")["inbox"], waiting - 1)  # nothing else changed: B was in-pr already

    def test_an_unreadable_note_still_gives_the_item(self):
        for raw in ("not json {", "[1, 2]", '"text"', ""):
            with self.subTest(raw=raw):
                self.note_path().parent.mkdir(parents=True, exist_ok=True)
                self.note_path().write_text(raw, encoding="utf-8")
                code, res = self.y("inbox")
                self.assertEqual(code, 0)
                items = [i for i in res["data"] if i["kind"] == "open-failed"]
                self.assertEqual([i["ref"] for i in items], [self.B])
                self.assertIn("can't be read", items[0]["why"])
                self.assertIn(f"yanf forge open {self.B}", items[0]["action"])

    def test_fields_of_the_wrong_type_dont_break_the_inbox(self):
        self.write_note(code=7, message=["x"], at=3, branch={})
        items = self.open_failed()
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["branch"], self.branch)

    def test_no_item_for_a_closed_task_or_an_archived_epic(self):
        self.write_note()
        self.assertEqual(len(self.open_failed()), 1)
        for status in ("done", "discarded"):
            with self.subTest(status=status):
                t = self.task(self.B)
                t.meta["status"] = status
                t.save()
                self.assertEqual(self.open_failed(), [])
        t = self.task(self.B)
        t.meta["status"] = "in-verify"
        t.save()
        self.assertEqual(len(self.open_failed()), 1)
        epic = self.repo().get("epic/login")
        epic.meta["status"] = "archived"
        epic.save()
        self.assertEqual(self.open_failed(), [])

    def test_a_note_about_an_older_verification_is_stale(self):
        self.closed_pr()
        self.fails("forge", "open", self.B, code=1, error="needs-person")
        self.assertEqual(len(self.open_failed()), 1)
        self.assertEqual(self.ships(), [])
        report = self.repo().verify_for(self.B)
        report.meta["commit"] = "b" * 40  # a new PASS report, for another commit
        report.save()
        self.assertEqual(self.open_failed(), [])
        self.assertEqual(self.ships(), [self.B])
        self.assertTrue(self.note_path().exists())

    def test_a_note_without_a_commit_is_stale_against_a_report_with_one(self):
        self.write_note(commit=None)
        self.assertEqual(self.open_failed(), [])
        self.assertEqual(self.ships(), [self.B])

    def test_a_note_is_stale_without_a_pass_report(self):
        self.write_note()
        self.repo().verify_for(self.B).path.unlink()
        self.assertEqual(self.open_failed(), [])

    def test_sorts_with_restack_conflict_before_review_pr(self):
        self.assertEqual(inbox.PRIORITY["open-failed"], inbox.PRIORITY["restack-conflict"])
        self.assertLess(inbox.PRIORITY["open-failed"], inbox.PRIORITY["review-pr"])
        c = self.ok("new", "task", "login", "C")["ref"]
        self.fill_task(c, "login")
        t = self.task(c)
        t.meta.update(status="in-pr", branch="yanf/login/c", pr=GH_PR)
        t.save()
        self.write_note()
        restack = self.note_path(self.A).with_name("restack.json")
        restack.parent.mkdir(parents=True, exist_ok=True)
        restack.write_text(json.dumps({"parent": "T-000", "base": "main", "files": ["a.txt"],
                                       "at": "2026-01-01T00:00:00Z"}))
        kinds = [i["kind"] for i in self.ok("inbox")]
        self.assertEqual(sorted(kinds[:2]), ["open-failed", "restack-conflict"])
        self.assertEqual(kinds[2], "review-pr")

    def test_without_a_note_nothing_changes(self):
        self.assertEqual(self.open_failed(), [])
        self.assertEqual(self.ships(), [self.B])
        code, res = self.y("next")
        self.assertEqual(res["next"], [])
