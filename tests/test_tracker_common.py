"""T-003: tracker sync plumbing.

`yanf.toml` may name the tracker as a string or a `[tracker]` table;
`get_tracker` loads adapters lazily; `yanf tracker sync` delegates to the
adapter; `yanf tracker record` saves a key; `trackers/common.py` holds the
status map and the helpers the GitHub and Jira adapters share.

Adapters for these tests are fakes registered under made-up names, so the
tests keep passing once the real `github` and `jira` modules exist.
"""

import json
import sys
import types
import unittest
from unittest import mock

from helpers import PROJECT_TEMPLATE, ProjectTest, module_template
from yanf import trackers
from yanf.artifacts import Repo
from yanf.config import Config
from yanf.trackers import common
from yanf.trackers.markdown import MarkdownTracker

SENTINEL = "ghp_TESTSENTINEL"
SYNC_KEYS = {"tracker", "created", "updated", "closed", "operations", "warnings"}


class FakeTracker:
    """A stand-in adapter: records with the shared helper, syncs canned results."""

    name = "fake"
    result = None

    def __init__(self, repo):
        self.repo = repo

    def preflight(self):
        return {"tracker": self.name, "ok": True, "detail": "fake"}

    def sync(self, repo):
        self.__class__.seen_repo = repo
        res = common.empty_sync(self.name)
        res.update(self.result or {})
        return res

    def record(self, art, key, replace=False):
        return common.record(self.repo, art, key, replace=replace)


def fake_module(cls=FakeTracker):
    mod = types.ModuleType("yanf.trackers.fake_adapter")
    mod.ADAPTER = cls
    return mod


class TrackerTest(ProjectTest):
    init = False  # the template is an initialized project

    def setUp(self):
        template = module_template(PROJECT_TEMPLATE)  # before super().setUp(): a failed build leaves no dirs
        super().setUp()
        self.use_template(template)

    def set_tracker(self, toml):
        """Replace the tracker setting: a top-level line in place, a table at the end."""
        cfg = self.tmp / "yanf.toml"
        if not hasattr(self, "_template"):
            self._template = cfg.read_text()
        top, _, rest = self._template.partition('tracker = "markdown"\n')
        if toml.startswith("tracker ="):
            cfg.write_text(top + toml + "\n" + rest)
        else:
            cfg.write_text(top + rest + "\n" + toml + "\n")

    def config(self):
        return Config.load(self.tmp)

    def repo(self):
        return Repo(self.config())

    def use_fake(self, result=None):
        FakeTracker.result = result
        self.addCleanup(setattr, FakeTracker, "result", None)
        for p in (mock.patch.dict(trackers.REGISTRY, {"fake": "fake_adapter"}),
                  mock.patch.dict(sys.modules, {"yanf.trackers.fake_adapter": fake_module()})):
            p.start()
            self.addCleanup(p.stop)
        self.set_tracker('tracker = "fake"')

    def epic_and_task(self):
        self.approved_prd("login")
        self.ok("new", "epic", "login")
        self.ok("new", "task", "login", "A")

    def log_events(self, event):
        path = self.tmp / ".yanf" / "log.jsonl"
        return [e for e in map(json.loads, path.read_text().splitlines()) if e["event"] == event]


# ---------------------------------------------------------------------------
# Config.tracker and Config.tracker_settings


class ConfigFormsTest(TrackerTest):
    def test_forms(self):
        # Merged from five tests (tests/condensed/rest.txt). set_tracker writes the whole file from
        # the copy it first read, so each case starts from the template's yanf.toml.
        with self.subTest(case="string_form"):
            self.set_tracker('tracker = "github"')
            cfg = self.config()
            self.assertEqual(cfg.tracker, "github")
            self.assertEqual(cfg.tracker_settings, {})
        with self.subTest(case="table_form"):
            self.set_tracker('[tracker]\ntype = "jira"\nsync_bodies = true\n\n'
                             '[tracker.status_map]\nin-verify = "QA"\n\n'
                             '[tracker.jira]\nproject = "PROJ"\n')
            cfg = self.config()
            self.assertEqual(cfg.tracker, "jira")
            self.assertEqual(cfg.tracker_settings, {
                "type": "jira", "sync_bodies": True, "status_map": {"in-verify": "QA"}, "jira": {"project": "PROJ"}})
        with self.subTest(case="table_without_type_is_markdown"):
            self.set_tracker("[tracker]\nsync_bodies = true")
            self.assertEqual(self.config().tracker, "markdown")
        with self.subTest(case="missing_key_is_markdown"):
            self.set_tracker("")
            self.assertEqual(self.config().tracker, "markdown")
            self.assertEqual(self.config().tracker_settings, {})
        with self.subTest(case="not_a_string_or_table_is_bad_config"):
            self.set_tracker("tracker = 3")
            self.fails("tracker", "sync", code=2, error="bad-config")

    def test_init_with_tracker_github(self):
        cfg = self.tmp / "yanf.toml"
        cfg.unlink()
        self.ok("init", "--tracker", "github", "--force")
        self.assertEqual(self.config().tracker, "github")
        self.assertEqual(self.ok("status")["tracker"], "github")


# ---------------------------------------------------------------------------
# get_tracker


class RegistryTest(TrackerTest):
    def test_registered_names(self):
        self.assertEqual(trackers.REGISTRY, {"markdown": "markdown", "github": "github", "jira": "jira"})
        self.assertEqual(trackers.PLANNED, {"jira-rest": "a later PRD"})

    def test_markdown_loads(self):
        self.assertIsInstance(trackers.get_tracker(self.repo()), MarkdownTracker)

    def test_planned_is_not_implemented(self):
        self.set_tracker('[tracker]\ntype = "jira-rest"')
        res = self.fails("tracker", "sync", code=2, error="not-implemented")
        self.assertIn("a later PRD", res["errors"][0]["message"])

    def test_registered_but_absent_module_is_not_implemented(self):
        with mock.patch.dict(trackers.REGISTRY, {"future": "future_adapter_absent"}):
            self.set_tracker('tracker = "future"')
            self.fails("tracker", "sync", code=2, error="not-implemented")
            self.fails("tracker", "preflight", code=2, error="not-implemented")

    def test_missing_dependency_of_an_adapter_is_not_hidden(self):
        def boom(name, package=None):
            raise ModuleNotFoundError("No module named 'somedep'", name="somedep")

        with mock.patch.dict(trackers.REGISTRY, {"future": "future_adapter"}), \
                mock.patch.object(trackers.importlib, "import_module", boom):
            self.set_tracker('tracker = "future"')
            with self.assertRaises(ModuleNotFoundError):
                trackers.get_tracker(self.repo())

    def test_unknown_is_bad_config(self):
        self.set_tracker('tracker = "trello"')
        self.fails("tracker", "sync", code=2, error="bad-config")

    def test_adapter_is_loaded_lazily(self):
        self.use_fake()
        self.assertIsInstance(trackers.get_tracker(self.repo()), FakeTracker)


# ---------------------------------------------------------------------------
# yanf tracker sync


class SyncTest(TrackerTest):
    def test_markdown_returns_empty_lists(self):
        d = self.ok("tracker", "sync")
        self.assertEqual(set(d), SYNC_KEYS)
        self.assertEqual(d["tracker"], "markdown")
        for k in SYNC_KEYS - {"tracker"}:
            self.assertEqual(d[k], [], k)
        self.assertEqual(self.log_events("tracker-sync"), [])

    def test_delegates_to_adapter_and_logs_changes(self):
        self.use_fake({"created": [{"ref": "T-001", "tracker_ref": "7"}], "closed": [{"ref": "T-002"}]})
        d = self.ok("tracker", "sync")
        self.assertEqual(d["tracker"], "fake")
        self.assertEqual(d["created"], [{"ref": "T-001", "tracker_ref": "7"}])
        self.assertEqual(d["closed"], [{"ref": "T-002"}])
        self.assertEqual(set(d), SYNC_KEYS)
        self.assertIsInstance(FakeTracker.seen_repo, Repo)
        entries = self.log_events("tracker-sync")
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["created"], [{"ref": "T-001", "tracker_ref": "7"}])
        self.assertEqual(entries[0]["closed"], [{"ref": "T-002"}])

    def test_operations_only_is_not_logged(self):
        self.use_fake({"operations": [{"op": "search", "jql": "labels = yanf-ref"}]})
        d = self.ok("tracker", "sync")
        self.assertEqual(d["operations"], [{"op": "search", "jql": "labels = yanf-ref"}])
        self.assertEqual(self.log_events("tracker-sync"), [])

    def test_adapter_next_becomes_result_next(self):
        self.use_fake({"next": ["do the operations"]})
        code, res = self.y("tracker", "sync")
        self.assertEqual(code, 0)
        self.assertEqual(res["next"], ["do the operations"])
        self.assertNotIn("next", res["data"])


# ---------------------------------------------------------------------------
# credentials


class CredentialsTest(TrackerTest):
    TOML = ('[tracker]\ntype = "markdown"\ntoken = "' + SENTINEL + '"\napi_key = "' + SENTINEL + '"\n\n'
            '[tracker.jira]\nproject = "PROJ"\npassword = "' + SENTINEL + '"\nclient_secret = "' + SENTINEL + '"\n')

    def test_credential_keys_are_dropped_from_settings(self):
        self.set_tracker(self.TOML)
        cfg = self.config()
        self.assertEqual(cfg.tracker_settings, {"type": "markdown", "jira": {"project": "PROJ"}})
        self.assertEqual(cfg.tracker_ignored_keys,
                         ["tracker.api_key", "tracker.jira.client_secret", "tracker.jira.password", "tracker.token"])
        self.assertNotIn(SENTINEL, repr(cfg.tracker_ignored_keys))

    def test_sync_warns_and_never_echoes_the_value(self):
        self.set_tracker(self.TOML)
        code, res = self.y("tracker", "sync")
        self.assertEqual(code, 0)
        warnings = res["data"]["warnings"]
        self.assertTrue(any("tracker.token" in w for w in warnings), warnings)
        self.assertNotIn(SENTINEL, json.dumps(res))
        log = self.tmp / ".yanf" / "log.jsonl"
        self.assertNotIn(SENTINEL, log.read_text() if log.exists() else "")

    def test_adapter_warnings_are_kept(self):
        self.use_fake({"warnings": ["repository is public"]})
        self.set_tracker('[tracker]\ntype = "fake"\ntoken = "' + SENTINEL + '"')
        d = self.ok("tracker", "sync")
        self.assertIn("repository is public", d["warnings"])
        self.assertTrue(any("tracker.token" in w for w in d["warnings"]))

    def test_common_helpers_never_see_credentials(self):
        self.set_tracker('[tracker]\ntype = "jira"\nsync_bodies = true\ntoken = "x"\n\n'
                         '[tracker.status_map]\ndone = "Closed"\n')
        settings = self.config().tracker_settings
        self.assertNotIn("token", settings)
        self.assertTrue(common.sync_bodies(settings))


# ---------------------------------------------------------------------------
# status mapping and small helpers


class StatusMapTest(unittest.TestCase):
    STATUSES = ["open", "in-progress", "blocked", "in-verify", "in-pr", "done", "discarded", "archived"]

    def test_github_defaults_are_yanf_labels(self):
        for s in self.STATUSES:
            self.assertEqual(common.status_name("github", {}, s), s)
            self.assertEqual(common.status_label({}, s), f"yanf:{s}")

    def test_jira_defaults(self):
        m = common.status_map("jira", {})
        self.assertEqual(m["open"], "To Do")
        self.assertEqual(m["in-progress"], "In Progress")
        self.assertEqual(m["in-verify"], "In Review")
        self.assertEqual(m["in-pr"], "In Review")
        self.assertEqual(m["done"], "Done")
        self.assertEqual(set(m), set(self.STATUSES))

    def test_override_changes_only_what_it_names(self):
        settings = {"status_map": {"in-verify": "QA"}}
        jira = common.status_map("jira", settings)
        self.assertEqual(jira["in-verify"], "QA")
        self.assertEqual({k: v for k, v in jira.items() if k != "in-verify"},
                         {k: v for k, v in common.status_map("jira", {}).items() if k != "in-verify"})
        self.assertEqual(common.status_label(settings, "in-verify"), "yanf:QA")
        self.assertEqual(common.status_label(settings, "in-pr"), "yanf:in-pr")

    def test_unknown_status_maps_to_itself(self):
        self.assertEqual(common.status_name("jira", {}, "weird"), "weird")

    def test_unknown_tracker_is_bad_config(self):
        with self.assertRaises(trackers.YanfError) as cm:
            common.status_map("trello", {})
        self.assertEqual(cm.exception.code, "bad-config")

    def test_jira_transition_defaults_to_status_name(self):
        self.assertEqual(common.transition_name({}, "done"), "Done")
        settings = {"status_map": {"done": "Closed"}, "jira": {"transitions": {"in-progress": "Start work"}}}
        self.assertEqual(common.transition_name(settings, "done"), "Closed")
        self.assertEqual(common.transition_name(settings, "in-progress"), "Start work")

    def test_sync_bodies_is_false_unless_true(self):
        self.assertFalse(common.sync_bodies({}))
        self.assertFalse(common.sync_bodies({"sync_bodies": False}))
        self.assertFalse(common.sync_bodies({"sync_bodies": "true"}))
        self.assertFalse(common.sync_bodies({"sync_bodies": 1}))
        self.assertTrue(common.sync_bodies({"sync_bodies": True}))

    def test_labels(self):
        self.assertEqual(common.REF_LABEL, "yanf-ref")
        self.assertEqual(common.ref_label("T-001"), "yanf-ref:T-001")
        self.assertEqual(common.risk_label("high"), "risk:high")
        self.assertIsNone(common.risk_label(None))

    def test_empty_sync(self):
        self.assertEqual(common.empty_sync("x"), {"tracker": "x", "created": [], "updated": [], "closed": [],
                                                  "operations": [], "warnings": []})


class IssueBodyTest(TrackerTest):
    def test_minimal_body_unless_sync_bodies(self):
        self.epic_and_task()
        self.fill_sections(".yanf/epics/login/T-001.md", {"Description": "UNIQUE-DESCRIPTION-TEXT"})
        task = self.repo().get("T-001")
        body = common.issue_body(task, {}, link="https://example.test/T-001.md")
        self.assertIn("A", body)
        self.assertIn("open", body)
        self.assertIn("https://example.test/T-001.md", body)
        self.assertNotIn("UNIQUE-DESCRIPTION-TEXT", body)
        full = common.issue_body(task, {"sync_bodies": True}, link=None)
        self.assertIn("UNIQUE-DESCRIPTION-TEXT", full)


# ---------------------------------------------------------------------------
# record_ref and yanf tracker record


class RecordRefTest(TrackerTest):
    def test_saves_immediately_and_logs(self):
        self.epic_and_task()
        repo = self.repo()
        task = repo.get("T-001")
        common.record_ref(repo, task, "42")
        self.assertEqual(Repo(self.config()).get("T-001").meta["tracker_ref"], "42")
        entries = self.log_events("tracker-record")
        self.assertEqual([(e["ref"], e["tracker_ref"]) for e in entries], [("T-001", "42")])

    def test_records_survive_a_failure_later_in_the_run(self):
        self.epic_and_task()
        repo = self.repo()

        def interrupted():
            common.record_ref(repo, repo.get("epic/login"), "10")
            raise RuntimeError("network went away")

        with self.assertRaises(RuntimeError):
            interrupted()
        self.assertEqual(Repo(self.config()).get("epic/login").meta["tracker_ref"], "10")


class RecordCommandTest(TrackerTest):
    def test_records_a_key(self):
        self.epic_and_task()
        self.use_fake()
        d = self.ok("tracker", "record", "T-001", "PROJ-12")
        self.assertEqual(d["ref"], "T-001")
        self.assertEqual(d["tracker_ref"], "PROJ-12")
        self.assertTrue(d["changed"])
        self.assertEqual(self.repo().get("T-001").meta["tracker_ref"], "PROJ-12")
        self.assertIn("tracker_ref: PROJ-12", (self.tmp / ".yanf/epics/login/T-001.md").read_text())

    def test_records_on_an_epic(self):
        self.epic_and_task()
        self.use_fake()
        self.ok("tracker", "record", "epic/login", "PROJ-1")
        self.assertEqual(self.repo().get("epic/login").meta["tracker_ref"], "PROJ-1")

    def test_same_key_again_is_a_noop(self):
        self.epic_and_task()
        self.use_fake()
        self.ok("tracker", "record", "T-001", "PROJ-12")
        before = (self.tmp / ".yanf/epics/login/T-001.md").read_text()
        d = self.ok("tracker", "record", "T-001", "PROJ-12")
        self.assertFalse(d["changed"])
        self.assertEqual((self.tmp / ".yanf/epics/login/T-001.md").read_text(), before)
        self.assertEqual(len(self.log_events("tracker-record")), 1)

    def test_different_key_needs_replace(self):
        self.epic_and_task()
        self.use_fake()
        self.ok("tracker", "record", "T-001", "PROJ-12")
        self.fails("tracker", "record", "T-001", "PROJ-13", code=1, error="already-recorded")
        self.assertEqual(self.repo().get("T-001").meta["tracker_ref"], "PROJ-12")
        d = self.ok("tracker", "record", "T-001", "PROJ-13", "--replace")
        self.assertEqual(d["previous"], "PROJ-12")
        self.assertEqual(self.repo().get("T-001").meta["tracker_ref"], "PROJ-13")

    def test_markdown_has_no_tracker(self):
        self.epic_and_task()
        self.fails("tracker", "record", "T-001", "PROJ-12", code=1, error="no-tracker")
        self.assertIsNone(self.repo().get("T-001").meta.get("tracker_ref"))

    def test_unknown_ref_is_exit_2(self):
        self.use_fake()
        self.fails("tracker", "record", "T-099", "PROJ-12", code=2)

    def test_only_epics_and_tasks(self):
        self.approved_prd("login")
        self.use_fake()
        self.fails("tracker", "record", "prd/login", "PROJ-12", code=1, error="bad-type")

    def test_sync_takes_no_ref(self):
        self.fails("tracker", "sync", "T-001", code=2, error="usage")

    def test_record_needs_ref_and_key(self):
        self.use_fake()
        self.fails("tracker", "record", "T-001", code=2, error="usage")

    def test_blank_key_is_usage_error(self):
        self.epic_and_task()
        self.use_fake()
        self.fails("tracker", "record", "T-001", "  ", code=2, error="usage")


if __name__ == "__main__":
    unittest.main()
