"""T-115: `yanf new task --intake` links a maintenance task to the bug it fixes.

The command's refusals (each writes nothing), the task schema's `intake` field and its three
`yanf validate` errors, the pull request body's line naming the item (`Fixes #N` for an issue of
the `origin` repository, so merging closes it), and the plan packet's section on the bug.
"""

import json
import unittest

from helpers import ProjectTest
from test_e2e_fixture import HAVE_TOOLS, FixtureTest
from yanf import packet
from yanf.artifacts import Repo
from yanf.config import Config
from yanf.schemas import SCHEMAS

MAINTENANCE = "\n[maintenance]\n"
TASK_STATUSES = SCHEMAS["task"]["enums"]["status"]
ISSUE = "https://github.com/o/r/issues/7"
RATED = ("--scope", "tests/**", "--impact", "low", "--likelihood", "low", "--risk-why", "w")


class MaintenanceProject(ProjectTest):
    config = MAINTENANCE  # appended to yanf.toml

    def setUp(self):
        super().setUp()
        self.set_feedback('test = "true"')
        with open(self.tmp / "yanf.toml", "a", encoding="utf-8") as f:
            f.write(self.config)
        for name in ("maintenance", "login"):
            self.approved_prd(name)
            self.ok("new", "epic", name)

    def repo(self):
        return Repo(Config.load(self.tmp))

    def edit(self, ref, **meta):
        """Write frontmatter fields by hand, as an edit of the file would."""
        art = self.repo().get(ref)
        art.meta.update(meta)
        art.save()

    def bug(self, source=ISSUE, kind="bug", status="triaged"):
        ref = self.ok("new", "intake", "Tabs are lost", "--type", kind, "--source", source,
                      "--description", "Pasting a tab drops it.")["ref"]
        if status == "triaged":
            self.ok("advance", ref, "triaged")
        return ref

    def fix(self, item, *argv):
        """A filled task in the maintenance epic for `item`; rated low unless `argv` says otherwise."""
        rating = () if "--impact" in argv else ("--impact", "low", "--likelihood", "low")
        ref = self.ok("new", "task", "maintenance", "Keep tabs", "--intake", item, "--scope", "tests/**",
                      *rating, *argv)["ref"]
        self.fill_task(ref, "maintenance")
        return ref

    def snapshot(self):
        return {p: p.read_bytes() for p in (self.tmp / ".yanf").rglob("*") if p.is_file()}

    def refused(self, *argv, code=1, error):
        """The command fails with `error` and `code`, and writes nothing: no task file, the item unchanged."""
        before = self.snapshot()
        res = self.fails("new", "task", *argv, code=code, error=error)
        self.assertEqual(self.snapshot(), before)
        return res

    def events(self, ref):
        lines = (self.tmp / ".yanf/log.jsonl").read_text(encoding="utf-8").splitlines()
        return [e for e in map(json.loads, lines) if e.get("ref") == ref]

    def codes(self, *refs):
        return sorted((i["ref"], i["code"]) for i in self.y("validate", *refs)[1]["data"]["issues"])


class NewTaskTest(MaintenanceProject):
    def test_creates_the_task_and_promotes_the_item(self):
        item = self.bug()
        self.assertEqual(item, "I-001")
        data = self.ok("new", "task", "maintenance", "t", "--intake", "I-001", *RATED)
        task = self.repo().get(data["ref"])
        self.assertEqual(task.meta["intake"], "I-001")
        self.assertEqual((task.meta["epic"], task.meta["risk"], task.meta["scope"]), ("maintenance", "low", ["tests/**"]))
        self.assertEqual(data["issues"], [])
        self.assertEqual(self.repo().get("I-001").status, "promoted")
        advances = [e for e in self.events("I-001") if e["event"] == "advance"]
        self.assertEqual([(e["frm"], e["to"]) for e in advances], [("new", "triaged"), ("triaged", "promoted")])
        self.assertEqual(self.ok("validate")["issues"], [])

    def test_the_ref_is_normalized(self):
        self.bug()
        ref = self.ok("new", "task", "maintenance", "t", "--intake", "i-1", *RATED)["ref"]
        self.assertEqual(self.repo().get(ref).meta["intake"], "I-001")

    def test_another_epic_without_intake_works_as_today(self):
        self.bug()
        data = self.ok("new", "task", "login", "t")
        task = self.repo().get(data["ref"])
        self.assertNotIn("intake", task.meta)
        self.assertNotIn("intake", data)
        self.assertEqual(self.repo().get("I-001").status, "triaged")
        self.ok("new", "task", "login", "t", "--impact", "low", "--likelihood", "low")
        self.assertEqual(self.ok("validate")["issues"], [])

    def test_a_discarded_task_frees_the_item(self):
        item = self.bug()
        first = self.fix(item)
        self.ok("advance", first, "discarded")
        self.edit(item, status="triaged")
        second = self.fix(item)
        self.assertEqual(self.repo().get(second).meta["intake"], item)
        self.assertEqual(self.ok("validate")["issues"], [])


class RefusalTest(MaintenanceProject):
    def test_not_maintenance(self):
        item = self.bug()
        res = self.refused("login", "t", "--intake", item, *RATED, error="not-maintenance")
        self.assertIn("maintenance", res["errors"][0]["message"])

    def test_needs_intake(self):
        self.bug()
        res = self.refused("maintenance", "t", *RATED, error="needs-intake")
        self.assertIn("--intake", res["errors"][0]["message"])

    def test_usage_names_what_is_missing(self):
        item = self.bug()
        for flag in ("--scope", "--impact", "--likelihood"):
            with self.subTest(missing=flag):
                at = RATED.index(flag)
                res = self.refused("maintenance", "t", "--intake", item, *RATED[:at], *RATED[at + 2:], error="usage")
                self.assertIn(flag, res["errors"][0]["message"])
        for empty in ("", " , "):
            with self.subTest(scope=empty):
                res = self.refused("maintenance", "t", "--intake", item, "--scope", empty, *RATED[2:], error="usage")
                self.assertIn("--scope", res["errors"][0]["message"])

    def test_not_found(self):
        self.bug()
        task = self.ok("new", "task", "login", "t")["ref"]
        for ref in ("I-999", task, "prd/login", "bogus"):
            with self.subTest(ref=ref):
                self.refused("maintenance", "t", "--intake", ref, *RATED, code=2, error="not-found")

    def test_exists(self):
        item = self.bug()
        first = self.fix(item)
        self.edit(item, status="triaged")  # so the only thing in the way is the first task
        res = self.refused("maintenance", "t", "--intake", item, *RATED, error="exists")
        self.assertIn(first, res["errors"][0]["message"])

    def test_gated_for_an_item_that_is_not_a_triaged_bug(self):
        idea, new = self.bug(kind="idea"), self.bug(status="new")
        promoted, rejected = self.bug(), self.bug()
        self.edit(promoted, status="promoted")
        self.ok("advance", rejected, "rejected")
        for item, word in ((idea, "idea"), (new, "new"), (promoted, "promoted"), (rejected, "rejected")):
            with self.subTest(item=item):
                res = self.refused("maintenance", "t", "--intake", item, *RATED, error="gated")
                self.assertIn(word, res["errors"][0]["message"])

    def test_an_item_that_fails_its_contract_is_refused(self):
        item = self.bug()
        self.edit(item, created="yesterday")
        self.refused("maintenance", "t", "--intake", item, *RATED, error="invalid")

    def test_a_line_break_is_bad_value(self):
        item = self.bug()
        for value in (f"{item}\nstatus: done", f"{item}\r", " "):
            with self.subTest(value=value):
                self.refused("maintenance", "t", "--intake", value, *RATED, code=2, error="bad-value")

    def test_the_order_of_the_table(self):
        item = self.bug(kind="idea")
        self.fix(self.bug())
        # not-maintenance before usage, not-found and gated
        self.refused("login", "t", "--intake", "I-999", error="not-maintenance")
        # needs-intake before usage
        self.refused("maintenance", "t", error="needs-intake")
        # usage before not-found
        self.refused("maintenance", "t", "--intake", "I-999", error="usage")
        # not-found before the epic lookup; exists before gated
        self.refused("maintenance", "t", "--intake", "I-999", *RATED, code=2, error="not-found")
        self.refused("maintenance", "t", "--intake", "I-002", *RATED, error="exists")
        self.refused("maintenance", "t", "--intake", item, *RATED, error="gated")

    def test_a_later_refusal_leaves_the_item_triaged(self):
        item = self.bug()
        self.refused("maintenance", "t", "--intake", item, *RATED, "--depends", "T-999", error="dangling-ref")
        self.refused("maintenance", "t", "--intake", item, *RATED, "--role", "nobody", error="bad-role")
        self.assertEqual(self.repo().get(item).status, "triaged")


class NoTableTest(MaintenanceProject):
    config = ""

    def test_no_maintenance(self):
        item = self.bug()
        for epic in ("maintenance", "login"):
            with self.subTest(epic=epic):
                res = self.refused(epic, "t", "--intake", item, *RATED, error="no-maintenance")
                self.assertIn("[maintenance]", res["errors"][0]["message"])

    def test_without_the_table_an_epic_named_maintenance_is_like_any_other(self):
        ref = self.ok("new", "task", "maintenance", "t")["ref"]
        self.assertNotIn("intake", self.repo().get(ref).meta)
        self.assertEqual(self.ok("validate")["issues"], [])

    def test_validate_reports_nothing_for_hand_written_files(self):
        item = self.bug()
        a, b, c = (self.ok("new", "task", "maintenance", "t")["ref"] for _ in range(3))
        self.assertEqual(self.codes(), [])  # no intake
        self.edit(a, intake=item)
        self.edit(b, intake=item)  # shared
        self.edit(c, intake="I-999")  # names no item
        self.assertEqual(self.codes(), [])
        self.edit(c, intake="the tab bug")  # the field's type is checked everywhere
        self.assertEqual(self.codes(), [(c, "bad-value")])


class NamedEpicTest(MaintenanceProject):
    config = '\n[maintenance]\nepic = "login"\n'

    def test_the_named_epic_is_the_maintenance_epic(self):
        item = self.bug()
        self.refused("maintenance", "t", "--intake", item, *RATED, error="not-maintenance")
        self.refused("login", "t", *RATED, error="needs-intake")
        ref = self.ok("new", "task", "login", "t", "--intake", item, *RATED)["ref"]
        self.assertEqual(self.repo().get(ref).meta["intake"], item)
        self.ok("new", "task", "maintenance", "t")


class ValidateTest(MaintenanceProject):
    def test_a_maintenance_task_without_intake(self):
        ref = self.fix(self.bug())
        self.assertEqual(self.codes(), [])
        for empty in (None, ""):
            self.edit(ref, intake=empty)
            self.assertEqual(self.codes(), [(ref, "needs-intake")])
            self.assertEqual(self.codes(ref), [(ref, "needs-intake")])
            self.fails("validate")
        other = self.ok("new", "task", "login", "t")["ref"]
        self.assertEqual(self.codes(other), [])

    def test_an_intake_naming_no_item(self):
        ref = self.fix(self.bug())
        other = self.ok("new", "task", "login", "t")["ref"]
        self.edit(ref, intake="I-999")
        self.assertEqual(self.codes(), [(ref, "dangling-ref")])
        for target in (other, "the tab bug", "i-1", ["I-001"]):  # not an intake id: the field's type
            with self.subTest(target=target):
                self.edit(ref, intake=target)
                self.assertEqual(self.codes(), [(ref, "bad-value")])

    def test_two_tasks_naming_the_same_item(self):
        item = self.bug()
        a, b = self.fix(item), self.fix(self.bug())
        self.edit(b, intake=item)
        self.assertEqual(self.codes(), [(a, "intake-shared"), (b, "intake-shared")])
        messages = [i["message"] for i in self.y("validate")[1]["data"]["issues"]]
        self.assertIn(b, messages[0])
        self.assertIn(a, messages[1])
        self.edit(b, status="discarded")
        self.assertEqual(self.codes(), [])

    def test_an_error_stops_the_task_from_moving(self):
        ref = self.fix(self.bug())
        self.edit(ref, intake=None)
        self.fails("advance", ref, "in-progress", error="invalid")

    def test_a_task_without_intake_can_be_discarded(self):
        # Made before `--intake` existed, or by hand: the way out is to discard it.
        for intake in (None, "I-999"):
            with self.subTest(intake=intake):
                ref = self.fix(self.bug())
                self.edit(ref, intake=intake)
                self.assertEqual(len(self.codes(ref)), 1)
                self.ok("advance", ref, "discarded")
                self.assertEqual(self.repo().get(ref).status, "discarded")
                self.assertEqual(self.codes(), [])

    def test_done_and_discarded_tasks_are_not_asked_for_an_item(self):
        ref = self.fix(self.bug())
        clean = {status: self.edit(ref, status=status) or self.codes(ref) for status in TASK_STATUSES}
        for intake, code in ((None, "needs-intake"), ("I-999", "dangling-ref")):
            for status in TASK_STATUSES:
                with self.subTest(intake=intake, status=status):
                    self.edit(ref, intake=intake, status=status)
                    added = [] if status in ("done", "discarded") else [(ref, code)]
                    self.assertEqual(self.codes(ref), sorted(clean[status] + added))


class PlanPacketTest(MaintenanceProject):
    def test_a_held_task_shows_the_bug(self):
        item = self.bug(source="https://github.com/o/r/issues/7")
        ref = self.fix(item, "--impact", "medium", "--likelihood", "medium")
        data = self.ok("packet", ref)
        self.assertEqual(data["kind"], "plan-approval")
        for text in ("Tabs are lost", "https://github.com/o/r/issues/7", "Pasting a tab drops it.", item):
            self.assertIn(text, data["markdown"])

    def test_other_tasks_are_as_before(self):
        ref = self.ok("new", "task", "login", "t", "--impact", "high", "--likelihood", "high")["ref"]
        self.assertNotIn("I-0", self.ok("packet", ref)["markdown"])

    def test_a_missing_item_is_named(self):
        ref = self.fix(self.bug(), "--impact", "medium", "--likelihood", "medium")
        self.edit(ref, intake="I-999")
        self.assertIn("I-999", self.ok("packet", ref)["markdown"])


class PullRequestLineTest(MaintenanceProject):
    """The line `packet.pr_body` adds for a task with `intake`, from the item's `source` and `origin`."""

    def setUp(self):
        super().setUp()
        self.item = self.bug()
        self.ref = self.fix(self.item)
        self.git("init", "-q", "-b", "main")

    def origin(self, url):
        self.git("remote", "remove", "origin") if self.has_origin else None
        if url:
            self.git("remote", "add", "origin", url)
        self.has_origin = bool(url)

    has_origin = False

    def lines(self, source=ISSUE):
        self.edit(self.item, source=source)
        repo = self.repo()
        body = packet.pr_body(repo, repo.get(self.ref)).splitlines()
        return [ln for ln in body if ln.startswith(("Fixes", "Intake:"))], body

    def test_an_issue_of_origin_is_fixed(self):
        for url in ("https://github.com/o/r.git", "https://github.com/o/r", "git@github.com:o/r.git",
                    "ssh://git@github.com/o/r.git", "https://user:ghp_abcdefgh12345678@github.com/o/r.git",
                    "https://github.com/O/R.git"):
            with self.subTest(origin=url):
                self.origin(url)
                found, body = self.lines()
                self.assertEqual(found, ["Fixes #7"])
                self.assertNotIn("ghp_", "\n".join(body))

    def test_the_line_comes_before_the_description(self):
        self.origin("https://github.com/o/r.git")
        body = self.lines()[1]
        self.assertLess(body.index("Fixes #7"), body.index("Build it."))

    def test_other_sources_are_named_and_fix_nothing(self):
        self.origin("https://github.com/o/r.git")
        for source in ("T-029 mutation check", "https://github.com/other/r/issues/7",
                       "https://github.com/o/other/issues/7", "https://gitlab.com/o/r/issues/7",
                       "http://github.com/o/r/issues/7", "https://github.com/o/r/pull/7",
                       "https://github.com/o/r/issues/7#issuecomment-1", "https://github.com/o/r/issues/7/",
                       "https://github.com/o/r/issues/x", "see https://github.com/o/r/issues/7",
                       "https://github.com/o/r/issues/٧"):
            with self.subTest(source=source):
                found, body = self.lines(source)
                self.assertEqual(found, [f"Intake: {self.item} (`{source}`)"])
                self.assertNotIn("Fixes", "\n".join(body))

    def test_no_origin_or_one_that_does_not_parse(self):
        for url in (None, "/srv/git/r.git", "https://example.com/r.git"):
            with self.subTest(origin=url):
                self.origin(url)
                self.assertEqual(self.lines()[0], [f"Intake: {self.item} (`{ISSUE}`)"])

    def test_outside_a_git_repository(self):
        import shutil
        shutil.rmtree(self.tmp / ".git")
        self.assertEqual(self.lines()[0], [f"Intake: {self.item} (`{ISSUE}`)"])

    def test_no_source_or_no_item(self):
        self.origin("https://github.com/o/r.git")
        for source in (None, ""):
            self.assertEqual(self.lines(source)[0], [f"Intake: {self.item}"])
        self.edit(self.ref, intake="I-999")
        self.assertEqual(self.lines()[0], ["Intake: I-999 (no such intake item)"])

    def test_a_source_is_a_code_span_so_its_text_closes_nothing(self):
        # No list of closing words: every source that isn't an issue of origin is shown as code.
        self.origin("https://github.com/o/r.git")
        for source in ("Fixes #99", "closes https://github.com/o/r/issues/99", "_fixes_ #3", "prefixes#3",
                       "résolves #3", "o/r#3", "GH-3"):
            with self.subTest(source=source):
                self.assertEqual(self.lines(source)[0], [f"Intake: {self.item} (`{source}`)"])

    def test_backticks_in_a_source_do_not_end_the_code_span(self):
        self.origin("https://github.com/o/r.git")
        for source, shown in (("found while it RESOLVED #3 `x`", "`` found while it RESOLVED #3 `x` ``"),
                              ("` fixes #3", "`` ` fixes #3 ``"),
                              ("a `` b ` fixes #3", "``` a `` b ` fixes #3 ```"),
                              ("```", "```` ``` ````")):
            with self.subTest(source=source):
                self.assertEqual(self.lines(source)[0], [f"Intake: {self.item} ({shown})"])

    def test_line_breaks_in_a_source_do_not_end_the_code_span(self):
        # `frontmatter.dump` refuses a line break, so a file written by yanf holds none; a blank
        # line from anywhere else would end the span, so the span is built without one.
        for source in ("seen in\n\nFixes #3", "seen in\r\nFixes #3", "seen in \t Fixes #3", "seen in Fixes #3"):
            with self.subTest(source=source):
                self.assertEqual(packet._code_span(source), "`seen in Fixes #3`")

    def test_a_task_without_intake_has_no_line_and_runs_no_git(self):
        from unittest import mock

        from yanf import hostcli
        self.origin("https://github.com/o/r.git")
        other = self.ok("new", "task", "login", "t")["ref"]
        repo = self.repo()
        with mock.patch.object(hostcli, "run", side_effect=AssertionError("git was run")):
            body = packet.pr_body(repo, repo.get(other))
            self.edit(self.item, source="T-029 mutation check")
            packet.pr_body(self.repo(), self.repo().get(self.ref))  # no issue URL: origin isn't read
        self.assertFalse([ln for ln in body.splitlines() if ln.startswith(("Fixes", "Intake:"))])


@unittest.skipUnless(HAVE_TOOLS, "the fixture needs bash and git")
class ForgeOpenTest(FixtureTest):
    """Built, verified PASS and opened with `yanf forge open` on the `gh` double: the pull request's body."""

    # The fixture's origin is github.invalid:example/textkit.git.
    ISSUE = "https://github.invalid/example/textkit/issues/7"

    def opened_body(self, source):
        self.build("--tracker", "github")
        with open(self.tmp / "yanf.toml", "a", encoding="utf-8") as f:
            f.write(MAINTENANCE)
        self.approved_prd("maintenance")
        self.ok("new", "epic", "maintenance")
        item = self.ok("new", "intake", "Slugs keep tabs", "--type", "bug", "--source", source)["ref"]
        self.ok("advance", item, "triaged")
        ref = self.ok("new", "task", "maintenance", "Slug helper", "--intake", item, "--scope", "textkit/**",
                      "--impact", "low", "--likelihood", "low", "--risk-why", "w")["ref"]
        self.fill_task(ref, "maintenance")
        self.assertEqual(self.ok("show", item)["status"], "promoted")
        wt = self.ok("start", ref)["worktree"]
        with open(f"{wt}/textkit/slug.py", "w", encoding="utf-8") as f:
            f.write('def slugify(text):\n    return "-".join(text.lower().split())\n')
        self.run_git("add", "textkit/slug.py", cwd=wt)
        self.run_git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                     "commit", "-q", "-m", f"{ref}: slugify", cwd=wt)
        self.ok("check", "--task", ref)
        self.ok("advance", ref, "in-verify")
        self.ok("review", "record", ref, "--verdict", "PASS", "--summary", "fine")
        data = self.ok("forge", "open", ref)
        self.assertTrue(data["created"])
        return item, self.gh_state()["prs"][data["pr"].rsplit("/", 1)[1]]["body"]

    def test_an_issue_of_origin_gets_fixes(self):
        _, body = self.opened_body(self.ISSUE)
        self.assertIn("Fixes #7", body.splitlines())

    def test_a_source_that_is_not_an_issue_is_named(self):
        item, body = self.opened_body("T-029 mutation check")
        self.assertIn(f"Intake: {item} (`T-029 mutation check`)", body.splitlines())
        self.assertNotIn("Fixes", body)

    def test_an_issue_of_another_repository_fixes_nothing(self):
        item, body = self.opened_body("https://github.invalid/example/other/issues/7")
        self.assertIn(f"Intake: {item} (`https://github.invalid/example/other/issues/7`)", body.splitlines())
        self.assertNotIn("Fixes", body)


if __name__ == "__main__":
    unittest.main()
