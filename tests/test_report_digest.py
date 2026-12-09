"""`yanf report digest` (prd/pm-digest R3): project facts since a time, from files and the audit log.

Everything runs in-process. The fixture's events come from the real commands, each run at a
fixed YANF_NOW; a status no command reaches without a build (`done`) is written by hand, with
its log line.
"""

import contextlib
import io
import json
import os
import unittest

import helpers
from helpers import ProjectTest, fill_sections_in, module_template, run_yanf, template_project, template_steps
from yanf import cli, components, frontmatter, log, report
from yanf.artifacts import Repo
from yanf.config import Config

NOW = "2026-03-10T12:00:00Z"
SINCE = "2026-03-09T12:00:00Z"  # the default window, 1d before NOW
KEYS = {"as_of", "since", "since_source", "log_last_event_at", "needs_you", "moved", "moved_summary", "unblocked", "stale", "epics",
        "intake_new", "main_health", "warnings"}
SUMMARY_KEYS = {"ref", "title", "from", "to", "moves", "last_at"}
HEADINGS = ["NEEDS YOU", "MOVED", "AT RISK (stale)", "NEW INTAKE", "EPICS"]
TASK = {"Description": "Build it.", "Acceptance Criteria": "- [ ] It works"}


def at(ts):
    os.environ["YANF_NOW"] = ts


def set_status(root, rel, status, updated):
    """Write a status by hand, for the ones no command reaches without a build."""
    p = root / rel
    meta, body = frontmatter.parse(p.read_text(encoding="utf-8"))
    meta["status"], meta["updated"] = status, updated
    p.write_text(frontmatter.dump(meta, body), encoding="utf-8")


def log_line(root, ts, event, **fields):
    with open(root / ".yanf" / "log.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": ts, "actor": "Test Person", "event": event, **fields}) + "\n")


def done(root, epic, task, ts):
    set_status(root, f".yanf/epics/{epic}/{task}.md", "done", ts)
    log_line(root, ts, "advance", ref=task, frm="in-pr", to="done", why=None)


def prd(root, name):
    run_yanf(root, "new", "prd", name)
    fill_sections_in(root / f".yanf/prds/{name}.md", helpers.FILLED_PRD)
    run_yanf(root, "advance", f"prd/{name}", "in-review")


def task(root, epic, title, *extra):
    ref = run_yanf(root, "new", "task", epic, title, "--impact", "low", "--likelihood", "low", *extra)["ref"]
    fill_sections_in(root / f".yanf/epics/{epic}/{ref}.md", TASK)
    return ref


def digest_project(path):
    """Three epics, an old and a new PRD approval, two intake items; see the comments for the times."""
    root = template_project(path)
    at("2026-03-01T00:00:00Z")
    prd(root, "login")
    run_yanf(root, "gate", "approve", "prd/login")  # before the window
    prd(root, "search")
    for epic in ("login", "small", "old"):
        run_yanf(root, "new", "epic", epic, "--prd", "login")
    assert task(root, "login", "First") == "T-001"  # done at the window's first second
    assert task(root, "login", "Second", "--depends", "T-001") == "T-002"  # unblocked in the window
    assert task(root, "login", "Third") == "T-003"  # done one second before the window
    assert task(root, "login", "Fourth", "--depends", "T-003") == "T-004"  # unblocked before it
    assert task(root, "login", "Fifth") == "T-005"  # in-progress since 03-05: stale
    assert task(root, "small", "Sixth") == "T-006"  # done in the window
    assert task(root, "small", "Seventh") == "T-007"  # in-progress in the window
    assert task(root, "small", "Eighth") == "T-008"  # discarded: not in the epic's total
    assert task(root, "old", "Ninth") == "T-009"  # done long ago, and its epic with it
    run_yanf(root, "advance", "T-008", "discarded")
    at("2026-03-02T00:00:00Z")
    done(root, "old", "T-009", "2026-03-02T00:00:00Z")
    set_status(root, ".yanf/epics/old/epic.md", "done", "2026-03-02T00:00:00Z")
    log_line(root, "2026-03-02T00:00:00Z", "advance", ref="epic/old", frm="in-progress", to="done", why="rollup")
    at("2026-03-05T00:00:00Z")
    run_yanf(root, "advance", "T-005", "in-progress")
    at("2026-03-08T12:00:00Z")
    run_yanf(root, "new", "intake", "An idea", "--type", "idea")  # I-001, stays new
    run_yanf(root, "new", "intake", "A bug", "--type", "bug")  # I-002, triaged
    run_yanf(root, "advance", "I-002", "triaged")
    done(root, "login", "T-003", "2026-03-09T11:59:59Z")
    done(root, "login", "T-001", SINCE)
    at("2026-03-10T08:00:00Z")
    run_yanf(root, "advance", "T-007", "in-progress")
    done(root, "small", "T-006", "2026-03-10T08:30:00Z")
    at("2026-03-10T09:00:00Z")
    run_yanf(root, "gate", "approve", "prd/search")  # in the window


DIGEST = template_steps(helpers.init_project, digest_project)


def listing(root):
    return sorted((str(p.relative_to(root)), p.stat().st_mtime_ns) for p in (root / ".yanf").rglob("*"))


class DigestTest(ProjectTest):
    init = False

    def setUp(self):
        template = module_template(DIGEST)
        super().setUp()
        self.use_template(template)
        at(NOW)

    def digest(self, *argv):
        return self.ok("report", "digest", *argv)

    def text(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(["report", "digest", *argv, "--root", str(self.tmp)])
        self.assertEqual(code, 0)
        return out.getvalue()

    def test_keys_and_times(self):
        d = self.digest()
        self.assertEqual(set(d), KEYS)
        self.assertEqual((d["as_of"], d["since"]), (NOW, SINCE))
        self.assertEqual(d["log_last_event_at"], "2026-03-10T09:00:00Z")
        self.assertEqual(d["main_health"], {"source": "not-implemented"})
        self.assertEqual(d["warnings"], [])

    def test_moved_holds_the_window_oldest_first(self):
        moved = self.digest()["moved"]
        self.assertEqual([(m["ref"], m["from"], m["to"], m["at"]) for m in moved], [
            ("T-001", "in-pr", "done", SINCE),  # ts == since is in
            ("T-007", "open", "in-progress", "2026-03-10T08:00:00Z"),
            ("epic/small", "open", "in-progress", "2026-03-10T08:00:00Z"),  # the rollup the command logged
            ("T-006", "in-pr", "done", "2026-03-10T08:30:00Z"),
            ("prd/search", "in-review", "approved", "2026-03-10T09:00:00Z"),
        ])
        self.assertEqual(set(moved[0]), {"ref", "title", "from", "to", "at"})
        self.assertEqual(moved[0]["title"], "First")
        refs = [m["ref"] for m in moved]
        for before in ("T-003", "T-005", "prd/login", "T-009"):
            self.assertNotIn(before, refs)

    def test_a_ref_that_moved_twice_has_two_rows_and_a_missing_file_no_title(self):
        log_line(self.tmp, "2026-03-10T10:00:00Z", "advance", ref="T-007", frm="in-progress", to="blocked", why="x")
        log_line(self.tmp, "2026-03-10T10:30:00Z", "advance", ref="T-099", frm="open", to="in-progress", why=None)
        moved = self.digest()["moved"]
        self.assertEqual([m["to"] for m in moved if m["ref"] == "T-007"], ["in-progress", "blocked"])
        self.assertIsNone(next(m for m in moved if m["ref"] == "T-099")["title"])

    def advance(self, ts, ref, frm, to):
        log_line(self.tmp, ts, "advance", ref=ref, frm=frm, to=to, why=None)

    def summary(self, *argv):
        return {s["ref"]: s for s in self.digest(*argv)["moved_summary"]}

    def test_summary_has_one_entry_per_moved_ref_ordered_by_last_move(self):
        d = self.digest()
        self.assertEqual([(s["ref"], s["from"], s["to"], s["moves"], s["last_at"]) for s in d["moved_summary"]], [
            ("T-001", "in-pr", "done", 1, SINCE),
            ("T-007", "open", "in-progress", 1, "2026-03-10T08:00:00Z"),
            ("epic/small", "open", "in-progress", 1, "2026-03-10T08:00:00Z"),
            ("T-006", "in-pr", "done", 1, "2026-03-10T08:30:00Z"),
            ("prd/search", "in-review", "approved", 1, "2026-03-10T09:00:00Z"),
        ])
        for s in d["moved_summary"]:
            self.assertEqual(set(s), SUMMARY_KEYS)
        self.assertEqual(d["moved_summary"][0]["title"], "First")

    def test_summary_of_a_ref_moved_three_times_is_one_entry_and_moved_keeps_its_rows(self):
        before = self.digest()["moved"]
        self.advance("2026-03-10T10:00:00Z", "T-007", "in-progress", "in-verify")
        self.advance("2026-03-10T11:00:00Z", "T-007", "in-verify", "in-progress")
        d = self.digest()
        entries = [s for s in d["moved_summary"] if s["ref"] == "T-007"]
        self.assertEqual(entries, [{"ref": "T-007", "title": "Seventh", "from": "open", "to": "in-progress",
                                    "moves": 3, "last_at": "2026-03-10T11:00:00Z"}])
        # Its last move is the newest, so it is now last; the others keep their order.
        self.assertEqual([s["ref"] for s in d["moved_summary"]], ["T-001", "epic/small", "T-006", "prd/search", "T-007"])
        self.assertEqual([(m["from"], m["to"]) for m in d["moved"] if m["ref"] == "T-007"],
                         [("open", "in-progress"), ("in-progress", "in-verify"), ("in-verify", "in-progress")])
        self.assertEqual(d["moved"][:len(before)], before)
        self.assertEqual(set(d["moved"][-1]), {"ref", "title", "from", "to", "at"})

    def test_summary_order_compares_times_not_strings_and_ties_keep_the_last_rows_order(self):
        # T-005's last move is 10:00Z written with an offset: as a string it sorts after "2026-03-10T11...".
        self.advance("2026-03-10T10:00:00Z", "T-002", "open", "in-progress")
        self.advance("2026-03-10T10:30:00Z", "T-004", "open", "in-progress")
        self.advance("2026-03-10T12:00:00+02:00", "T-005", "in-progress", "blocked")
        self.advance("2026-03-10T10:30:00Z", "T-002", "in-progress", "blocked")
        d = self.digest()
        self.assertEqual([s["ref"] for s in d["moved_summary"]][-3:], ["T-005", "T-004", "T-002"])
        self.assertEqual(self.summary()["T-005"]["last_at"], "2026-03-10T12:00:00+02:00")

    def test_summary_of_a_ref_that_went_away_and_came_back(self):
        self.advance("2026-03-10T10:00:00Z", "T-005", "in-progress", "blocked")
        self.advance("2026-03-10T10:30:00Z", "T-005", "blocked", "in-progress")
        self.advance("2026-03-10T10:40:00Z", "T-004", "open", "open")
        s = self.summary()
        self.assertEqual((s["T-005"]["from"], s["T-005"]["to"], s["T-005"]["moves"]), ("in-progress", "in-progress", 2))
        lines = self.text().splitlines()
        self.assertIn("  T-005 Fifth: back to in-progress (2 moves)", lines)
        self.assertIn("  T-004 Fourth: back to open (1 move)", lines)
        self.assertNotIn("(1 moves)", "\n".join(lines))

    def test_text_moved_prints_one_line_per_artifact_then_the_unblocked_lines(self):
        self.advance("2026-03-10T10:00:00Z", "T-007", "in-progress", "in-verify")
        self.advance("2026-03-10T11:00:00Z", "T-007", "in-verify", "in-pr")
        self.advance("2026-03-10T11:10:00Z", "T-099", None, "in-progress")
        self.advance("2026-03-10T11:20:00Z", "T-098", None, "open")
        self.advance("2026-03-10T11:30:00Z", "T-098", "open", "blocked")
        lines = self.text().splitlines()
        start = lines.index("MOVED")
        s = self.summary()
        self.assertEqual(lines[start + 1:lines.index("", start)], [
            "  T-001 First: in-pr → done",
            f"  {report._name(s['epic/small'])}: open → in-progress",
            "  T-006 Sixth: in-pr → done",
            f"  {report._name(s['prd/search'])}: in-review → approved",
            "  T-007 Seventh: open → in-pr (3 moves)",
            "  T-099: in-progress",
            "  T-098: blocked (2 moves)",
            "  T-002 Second: unblocked (T-001 done)",
        ])

    def test_summary_is_built_from_the_rows_moved_has(self):
        with open(self.tmp / ".yanf" / "log.jsonl", "a", encoding="utf-8") as f:
            f.write('{"ts": "2026-03-10T11:00:00Z", "event": "advance", "ref": "T-007", "frm": "in-progr\n')
        d = self.digest()
        self.assertEqual(d["warnings"], ["skipped 1 unreadable line(s) in .yanf/log.jsonl"])
        self.assertEqual(len(d["moved"]), 5)
        self.assertEqual([(s["ref"], s["moves"]) for s in d["moved_summary"]],
                         [(m["ref"], 1) for m in d["moved"]])

    def test_a_task_plan_approval_is_not_a_move(self):
        self.ok("risk", "set", "T-002", "impact=high", "likelihood=high", "--why", "test")
        at("2026-03-10T11:00:00Z")
        self.ok("gate", "approve", "T-002")  # the real command's event
        at(NOW)
        events = [e for e in log.read(Config.load(self.tmp)) if e["event"] == "gate-approve"]
        self.assertEqual([e["ref"] for e in events], ["prd/login", "prd/search", "T-002"])
        d = self.digest()
        self.assertEqual(d["log_last_event_at"], "2026-03-10T11:00:00Z")
        self.assertNotIn("T-002", [m["ref"] for m in d["moved"]])
        self.assertEqual([m["ref"] for m in d["moved"] if m["to"] == "approved"], ["prd/search"])

    def test_since_forms(self):
        for when in ("1d", "24h", "2026-03-09T12:00:00Z", "2026-03-09T12:00:00", "2026-03-09T14:00:00+02:00"):
            with self.subTest(when=when):
                d = self.digest("--since", when)
                self.assertEqual(d["since"], SINCE)
                self.assertEqual(d["moved"][0]["ref"], "T-001")
        wide = self.digest("--since", "30d")
        self.assertEqual(wide["since"], "2026-02-08T12:00:00Z")
        self.assertIn("prd/login", [m["ref"] for m in wide["moved"]])
        self.assertEqual(self.digest("--since", "2026-03-09T12:00:01Z")["moved"][0]["ref"], "T-007")

    def test_bad_since_exits_2(self):
        for when in ("yesterday", "1w", "d", "-1d", "1.5h", "2026-13-40", " "):
            with self.subTest(when=when):
                self.fails("report", "digest", f"--since={when}", code=2, error="usage")

    def test_unblocked(self):
        self.assertEqual(self.digest()["unblocked"], [{"ref": "T-002", "title": "Second", "depends_on": ["T-001"]}])
        self.assertEqual([u["ref"] for u in self.digest("--since", "2d")["unblocked"]], ["T-002", "T-004"])

    def test_stale_epics_and_intake(self):
        d = self.digest()
        self.assertEqual(d["stale"], [{"ref": "T-005", "title": "Fifth", "age_days": 5}])
        epics = {e["ref"]: e for e in d["epics"]}
        self.assertEqual(sorted(epics), ["epic/login", "epic/small"])  # epic/old was done before the window
        self.assertEqual(epics["epic/small"], {"ref": "epic/small", "status": "in-progress", "done": 1, "total": 2,
                                               "percent": 50, "done_since": ["T-006"]})
        self.assertEqual({k: epics["epic/login"][k] for k in ("done", "total", "percent", "done_since")},
                         {"done": 2, "total": 5, "percent": 40, "done_since": ["T-001"]})
        self.assertEqual(d["intake_new"], [{"ref": "I-001", "title": "An idea", "kind": "idea", "age_days": 2}])

    def test_an_epic_done_inside_the_window_is_listed(self):
        self.assertIn("epic/old", [e["ref"] for e in self.digest("--since", "10d")["epics"]])

    def test_needs_you_is_the_inbox(self):
        inbox = self.ok("inbox")
        self.assertTrue(inbox)
        self.assertEqual(self.digest()["needs_you"], inbox)

    def test_text_has_the_five_headings(self):
        text = self.text()
        lines = text.splitlines()
        self.assertEqual([ln for ln in lines if ln in HEADINGS], HEADINGS)
        self.assertNotIn("none", lines)
        for part in ("T-005", "T-001 First: in-pr → done", "prd/search", "I-001", "epic/small in-progress 1/2 (50%)"):
            self.assertIn(part, text)

    def test_unreadable_log_line_is_a_warning(self):
        with open(self.tmp / ".yanf" / "log.jsonl", "a", encoding="utf-8") as f:
            f.write('{"ts": "2026-03-10T11:00:00Z", "event": "adv\n')
        d = self.digest()
        self.assertEqual(d["warnings"], ["skipped 1 unreadable line(s) in .yanf/log.jsonl"])
        self.assertEqual(len(d["moved"]), 5)
        self.assertEqual(d["log_last_event_at"], "2026-03-10T09:00:00Z")
        self.assertIn("skipped 1 unreadable line(s) in .yanf/log.jsonl", self.text())

    def test_no_log_file(self):
        (self.tmp / ".yanf" / "log.jsonl").unlink()
        d = self.digest()
        self.assertEqual((d["moved"], d["unblocked"], d["log_last_event_at"], d["warnings"]), ([], [], None, []))
        self.assertEqual(d["moved_summary"], [])
        self.assertEqual([e["done_since"] for e in d["epics"]], [[], []])

    def test_adds_no_subprocess_and_writes_nothing(self):
        # Loading the config starts git to find the checkout a command was run from (config.py:
        # `git rev-parse`, for every command). The digest adds nothing to that, and
        # report.digest itself starts no subprocess at all.
        before, count = listing(self.tmp), helpers.subprocesses_started
        n = count()
        repo = Repo(Config.load(self.tmp))
        loading = count() - n
        n = count()
        self.assertEqual(report.digest(repo).data["since"], SINCE)
        self.assertEqual(count(), n)
        n = count()
        self.digest()
        self.assertEqual(count() - n, loading)
        n = count()
        self.text("--since", "3h")
        self.assertEqual(count() - n, loading)
        self.assertEqual(listing(self.tmp), before)


class EmptyProjectTest(ProjectTest):
    def test_every_empty_section_prints_none(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(["report", "digest", "--root", str(self.tmp)]), 0)
        lines = [ln for ln in out.getvalue().splitlines() if ln.strip()]
        self.assertEqual(lines, [x for h in HEADINGS for x in (h, "  none")])

    def test_post_needs_a_body_file(self):  # built by T-053; see tests/test_report_post.py
        self.fails("report", "post", code=2, error="usage")

    def test_digest_takes_no_post_flags(self):
        self.fails("report", "digest", "--date", "2026-03-10", code=2, error="usage")
        self.fails("report", "digest", "--body-file", "x.md", code=2, error="usage")

    def test_a_stage_bound_to_report_digest_is_ok(self):
        cfg = self.tmp / "yanf.toml"
        cfg.write_text(cfg.read_text().replace('script = "yanf tracker sync"', 'script = "yanf report digest"'))
        sync = next(s for s in self.ok("components")["stages"] if s["stage"] == "sync")
        self.assertEqual(sync["components"][0]["status"], "ok")
        self.assertIn("report", cli.COMMANDS)
        self.assertNotIn("report", components.PLANNED_SCRIPTS)
        self.assertEqual(set(cli.COMMANDS), components.KNOWN_SCRIPTS)


class ReadTolerantTest(ProjectTest):
    def test_skips_and_counts_lines_that_are_not_objects(self):
        cfg = Config.load(self.tmp)
        path = self.tmp / ".yanf" / "log.jsonl"
        good = log.read(cfg)
        with open(path, "a", encoding="utf-8") as f:
            f.write('not json\n\n[1, 2]\n"text"\n{"ts": "2026-03-10T11:00:00Z", "event": "x"}\n')
        entries, skipped = log.read_tolerant(cfg)
        self.assertEqual(entries, good + [{"ts": "2026-03-10T11:00:00Z", "event": "x"}])
        self.assertEqual(skipped, 3)
        with self.assertRaises(ValueError):
            log.read(cfg)  # unchanged: the strict reader still refuses the file
        path.unlink()
        self.assertEqual(log.read_tolerant(cfg), ([], 0))


if __name__ == "__main__":
    unittest.main()
