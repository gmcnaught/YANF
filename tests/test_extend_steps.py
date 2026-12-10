"""lifecycle.steps_for and `yanf next`: the verify steps each task needs (T-078, PRD R2 and R3)."""

import re
import shutil
import tomllib
import unittest
from unittest import mock

from helpers import (ProjectTest, _run_git, approve_prd, commit_all, fill_sections_in, init_project, run_yanf,
                     template_project, template_steps)

from yanf import frontmatter, lifecycle, schemas
from yanf.artifacts import Repo
from yanf.config import Config, template_path
from yanf.validate import validate_artifact

AUTH, DOCS = "T-001", "T-002"  # AUTH's branch changed src/auth/login.py; DOCS's only docs/x.md
BRANCH = "yanf/login/{}"
GLOB = "src/auth/**"
IMPLEMENTER = 'implementer     = "yanf-sdlc:implementer"\n'
OWN_STEPS = 'steps    = [\n  { script = "yanf check" },\n  { role = "qa" },\n  { role = "reviewer" },\n]\n'
CHECK = {"script": "yanf check", "source": "stage"}
QA = {"role": "qa", "agent": "yanf-sdlc:principal-reviewer", "source": "stage"}
REVIEWER = {"role": "reviewer", "agent": "yanf-sdlc:principal-reviewer", "source": "stage"}
SECURITY = {"role": "security", "agent": "local:security", "source": "extend", "why": GLOB}
AUDITOR = {"role": "auditor", "agent": "general-purpose", "source": "impact-rule", "why": "auth code"}


def entry(after='"verify"', role='"security"', when=f'"paths:{GLOB}"', extra=""):
    lines = ["[[extend]]"]
    for key, value in (("after", after), ("role", role), ("when", when)):
        if value is not None:
            lines.append(f"{key} = {value}")
    return "\n".join(lines) + "\n" + extra


def rule(reviewer='"auditor"', paths=f'["{GLOB}"]', why='"auth code"'):
    lines = ["[[risk.impact_rule]]", f"paths = {paths}", 'min = "high"']
    if why is not None:
        lines.append(f"why = {why}")
    if reviewer is not None:
        lines.append(f"reviewer = {reviewer}")
    return "\n".join(lines) + "\n"


def set_meta(root, ref, **values):
    """Set (or, with None, remove) frontmatter keys of a task in the project at `root`."""
    path = root / f".yanf/epics/login/{ref}.md"
    meta, body = frontmatter.parse(path.read_text())
    for key, value in values.items():
        if value is None:
            meta.pop(key, None)
        else:
            meta[key] = value
    path.write_text(frontmatter.dump(meta, body))


def tasks_in_verify(path):
    """Two tasks in verify, with the slots `security` and `auditor` bound. Not yet a git project."""
    root = template_project(path)
    toml = root / "yanf.toml"
    s = toml.read_text()
    s = s.replace("[feedback]\nbudget_seconds = 120\n", '[feedback]\nbudget_seconds = 120\ntest = "true"\n', 1)
    s = s.replace(IMPLEMENTER, IMPLEMENTER + 'security = "local:security"\nauditor = "general-purpose"\n', 1)
    toml.write_text(s)
    run_yanf(root, "new", "epic", "login")
    for ref in (AUTH, DOCS):
        run_yanf(root, "new", "task", "login", f"Task {ref}")
        fill_sections_in(root / f".yanf/epics/login/{ref}.md",
                         {"Description": "Build it.", "Acceptance Criteria": "- [ ] It works"})
        run_yanf(root, "advance", ref, "in-progress")
        run_yanf(root, "check", "--task", ref)
        run_yanf(root, "advance", ref, "in-verify")
    set_meta(root, AUTH, branch=BRANCH.format(AUTH), scope=["lib/**"])
    set_meta(root, DOCS, branch=BRANCH.format(DOCS), scope=["docs/**"])


def branches(path):
    """Each task's branch, one commit ahead of `main`."""
    root = template_project(path)
    for ref, name in ((AUTH, "src/auth/login.py"), (DOCS, "docs/x.md")):
        _run_git(root, "checkout", "-q", "-b", BRANCH.format(ref), "main")
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text("x\n")
        _run_git(root, "add", "-A")
        _run_git(root, "commit", "-q", "-m", ref)
    _run_git(root, "checkout", "-q", "main")


BUILD = template_steps(init_project, approve_prd, tasks_in_verify, commit_all, branches)


def slots(steps):
    """A short name per step: its slot, its script, or `error:<source>`."""
    return [s.get("role") or s.get("script") or f"error:{s.get('source')}" for s in steps]


def errors(steps, source=None):
    return [s for s in steps if s.get("status") == "error" and source in (None, s.get("source"))]


class StepsTest(ProjectTest):
    init = False

    def setUp(self):
        super().setUp()
        self.use_template(BUILD)
        self.toml = self.tmp / "yanf.toml"

    def add(self, text):
        self.toml.write_text(self.toml.read_text() + "\n" + text)

    def replace(self, old, new):
        s = self.toml.read_text()
        self.assertIn(old, s)
        self.toml.write_text(s.replace(old, new, 1))

    def bind_twin(self):
        """A slot `twin` bound to the same agent as the builder slot `implementer`."""
        self.replace(IMPLEMENTER, IMPLEMENTER + 'twin = "yanf-sdlc:implementer"\n')

    def steps(self, ref=AUTH, stage="verify"):
        repo = Repo(Config.load(self.tmp))
        return lifecycle.steps_for(repo, repo.get(ref), stage)

    def action(self, ref=AUTH):
        """The action `yanf next --json` offers for the task; the command exits 0."""
        acts = [a for a in self.ok("next") if a["ref"] == ref]
        self.assertEqual(len(acts), 1, acts)
        return acts[0]

    def next_steps(self, ref=AUTH):
        return self.action(ref)["component"]["steps"]


class ExtendStepsTest(StepsTest):
    def test_a_task_that_changed_a_matching_file_gets_the_step(self):
        self.add(entry())
        self.assertEqual(self.next_steps(AUTH), [CHECK, QA, SECURITY, REVIEWER])
        self.assertEqual(self.next_steps(DOCS), [CHECK, QA, REVIEWER])
        self.assertEqual(self.steps(AUTH), self.next_steps(AUTH))

    def test_without_when_every_task_gets_it(self):
        self.add(entry(when=None))
        always = {**SECURITY, "why": "always"}
        self.assertEqual(self.next_steps(AUTH), [CHECK, QA, always, REVIEWER])
        self.assertEqual(self.next_steps(DOCS), [CHECK, QA, always, REVIEWER])

    def test_a_list_of_two_globs_matches_when_a_file_matches_either(self):
        self.add(entry(when='["paths:docs/*.md", "paths:src/auth/**"]'))
        self.assertEqual(self.steps(AUTH)[2], SECURITY)
        self.assertEqual(self.steps(DOCS)[2], {**SECURITY, "why": "docs/*.md"})
        set_meta(self.tmp, AUTH, scope=["src/other/**"])
        self.assertEqual(self.steps(AUTH)[2], SECURITY)

    def test_entries_come_in_file_order_and_a_slot_appears_once(self):
        self.add(entry(role='"auditor"') + entry() + entry(when=None))
        self.assertEqual(slots(self.steps()), ["yanf check", "qa", "auditor", "security", "reviewer"])
        self.assertEqual(self.steps()[3], SECURITY)

    def test_an_entry_for_another_stage_is_not_added(self):
        self.replace("[stage.ship]\n", '[stage.ship]\nsteps = [{ script = "yanf status" }]\n')
        self.add(entry(after='"ship"', when=None))
        self.assertEqual(self.steps(), [CHECK, QA, REVIEWER])
        self.assertEqual(slots(self.steps(stage="ship")), ["yanf status", "security"])

    def test_same_after_the_worktree_is_removed_and_the_branch_kept(self):
        self.add(entry())
        wt = self.tmp.with_name(self.tmp.name + "-wt")
        self.addCleanup(shutil.rmtree, wt, True)
        self.git("worktree", "add", str(wt), BRANCH.format(AUTH))
        with_worktree = self.steps()
        self.git("worktree", "remove", str(wt))
        self.assertFalse(wt.exists())
        self.assertEqual(self.steps(), with_worktree)
        self.assertEqual(with_worktree, [CHECK, QA, SECURITY, REVIEWER])  # scope lib/** doesn't overlap the glob

    def test_with_the_branch_deleted_the_scope_decides(self):
        self.add(entry())
        self.git("branch", "-D", BRANCH.format(AUTH))
        for scope, present in ((["src/**"], True), (["src/auth/login.py"], True), (None, True), ([], True),
                               (["docs/**"], False), (["lib/**"], False)):
            with self.subTest(scope=scope):
                set_meta(self.tmp, AUTH, scope=scope)
                self.assertEqual("security" in slots(self.steps()), present)

    def test_a_task_without_a_branch_uses_its_scope(self):
        self.add(entry())
        set_meta(self.tmp, AUTH, branch=None)
        self.assertNotIn("security", slots(self.steps()))  # scope lib/**
        set_meta(self.tmp, AUTH, scope=None)
        self.assertIn("security", slots(self.steps()))

    def test_a_base_that_does_not_exist_includes_every_step(self):
        self.add(entry() + rule(paths='["nowhere/**"]') + rule(reviewer='"qa"', paths='["other/**"]')
                 + '[git]\nbase = "never-made"\n')
        for ref in (AUTH, DOCS):
            with self.subTest(ref=ref):
                steps = self.next_steps(ref)
                self.assertEqual(slots(steps), ["yanf check", "qa", "auditor", "security", "reviewer"])
                self.assertEqual(errors(steps), [])


class ImpactRuleStepsTest(StepsTest):
    def test_a_matched_rule_comes_before_extend_steps_and_the_last_role_step(self):
        self.add(entry() + rule())
        self.assertEqual(self.next_steps(AUTH), [CHECK, QA, AUDITOR, SECURITY, REVIEWER])
        self.assertEqual(self.next_steps(DOCS), [CHECK, QA, REVIEWER])

    def test_a_rule_matches_by_diff_alone_and_by_scope_alone(self):
        self.add(rule())
        self.assertEqual(self.steps(AUTH), [CHECK, QA, AUDITOR, REVIEWER])  # scope lib/**, changed src/auth
        set_meta(self.tmp, DOCS, scope=["src/**"])
        self.assertEqual(self.steps(DOCS), [CHECK, QA, AUDITOR, REVIEWER])  # changed docs/x.md only
        set_meta(self.tmp, DOCS, scope=None)
        self.assertEqual(self.steps(DOCS), [CHECK, QA, AUDITOR, REVIEWER])  # no scope could touch anything

    def test_rules_come_in_rule_order(self):
        self.add(rule(reviewer='"security"', why='"first"') + rule(paths='["docs/**"]') + rule(why='"third"'))
        self.assertEqual(self.steps(AUTH), [CHECK, QA, {**SECURITY, "source": "impact-rule", "why": "first"},
                                            {**AUDITOR, "why": "third"}, REVIEWER])

    def test_a_rule_without_why_names_its_paths(self):
        self.add(rule(paths='["src/auth/**", "lib/x/**"]', why=None))
        self.assertEqual(self.steps(AUTH)[2]["why"], "src/auth/**, lib/x/**")

    def test_a_slot_named_by_a_rule_and_an_entry_appears_once(self):
        self.add(entry(role='"auditor"') + rule())
        self.assertEqual(self.steps(AUTH), [CHECK, QA, AUDITOR, REVIEWER])

    def test_a_reviewer_that_is_one_of_the_stages_own_steps_is_not_added(self):
        self.add(rule(reviewer='"qa"') + rule(reviewer='"reviewer"'))
        self.assertEqual(self.steps(AUTH), [CHECK, QA, REVIEWER])

    def test_a_rule_without_a_reviewer_adds_nothing(self):
        self.add(rule(reviewer=None) + rule(reviewer='""'))
        self.assertEqual(self.steps(AUTH), [CHECK, QA, REVIEWER])

    def test_rules_apply_to_verify_only(self):
        self.replace("[stage.ship]\n", '[stage.ship]\nsteps = [{ script = "yanf status" }]\n')
        self.add(rule())
        self.assertEqual(self.steps(AUTH, stage="ship"), [{"script": "yanf status", "source": "stage"}])


class OrderTest(StepsTest):
    def test_own_steps_after_the_last_role_step_stay_last(self):
        self.replace(OWN_STEPS, 'steps = [{ script = "yanf check" }, { role = "reviewer" }, '
                                '{ script = "yanf status" }]\n')
        self.add(entry() + rule())
        self.assertEqual(self.next_steps(), [CHECK, AUDITOR, SECURITY, REVIEWER,
                                             {"script": "yanf status", "source": "stage"}])

    def test_steps_with_no_role_get_the_added_ones_last(self):
        self.replace(OWN_STEPS, 'steps = [{ script = "yanf check" }, { script = "yanf status" }]\n')
        self.add(entry() + rule())
        self.assertEqual(self.next_steps(), [CHECK, {"script": "yanf status", "source": "stage"}, AUDITOR, SECURITY])

    def test_a_verify_stage_with_no_steps_returns_just_the_added_ones(self):
        self.replace(OWN_STEPS, 'skill = "yanf-sdlc:verify"\n')
        self.add(rule())
        self.assertEqual(self.steps(), [AUDITOR])
        self.assertEqual(self.steps(DOCS), [])
        self.assertNotIn("steps", self.action()["component"])
        self.assertEqual(self.action()["component"]["skill"], "yanf-sdlc:verify")


class InvalidEntryTest(StepsTest):
    def test_each_invalid_entry_is_an_error_step_for_every_task(self):
        self.bind_twin()
        cases = {
            "an unknown key": entry(extra='before = "verify"\n'),
            "no role": entry(role=None),
            "no after": entry(after=None),
            "an unbound slot": entry(role='"nobody"'),
            "an unknown stage": entry(after='"verfy"'),
            "a stage without steps": entry(after='"build"'),
            "when names no paths": entry(when='"prd.contested"'),
            "when is a number": entry(when="3"),
            "a builder slot": entry(role='"implementer"'),
            "a slot sharing a builder's agent": entry(role='"twin"'),
            "not a table": "extend = 3\n",
        }
        base = self.toml.read_text()
        for name, text in cases.items():
            with self.subTest(name):
                self.toml.write_text(text + base if name == "not a table" else base + "\n" + text)
                problem = Config.load(self.tmp).extensions[0]["problem"]
                for ref in (AUTH, DOCS):
                    steps = self.next_steps(ref)
                    self.assertEqual(steps, [CHECK, QA, {"source": "extend", "status": "error",
                                                         "message": f"extend 1: {problem}"}, REVIEWER])

    def test_twenty_one_entries_are_twenty_one_error_steps(self):
        self.add(entry() * 21)
        found = errors(self.next_steps(DOCS), "extend")
        self.assertEqual(len(found), 21)
        self.assertNotIn("security", slots(self.next_steps(DOCS)))

    def test_an_invalid_entry_for_another_stage_is_not_an_error_here(self):
        self.replace("[stage.ship]\n", '[stage.ship]\nsteps = [{ script = "yanf status" }]\n')
        self.add(entry(after='"ship"', role='"nobody"'))
        self.assertEqual(self.steps(), [CHECK, QA, REVIEWER])
        self.assertEqual(len(errors(self.steps(stage="ship"), "extend")), 1)

    def test_a_valid_entry_beside_an_invalid_one_still_adds_its_step(self):
        self.add(entry(role='"nobody"') + entry())
        self.assertEqual(slots(self.steps()), ["yanf check", "qa", "error:extend", "security", "reviewer"])


class BadReviewerTest(StepsTest):
    def test_a_matched_rule_with_a_bad_reviewer_is_an_error_step_in_its_place(self):
        self.bind_twin()
        base = self.toml.read_text()
        for reviewer in ('"nobody"', '"implementer"', '"twin"', '["a"]'):
            with self.subTest(reviewer=reviewer):
                self.toml.write_text(base + "\n" + entry() + rule(reviewer=reviewer))
                steps = self.next_steps(AUTH)
                self.assertEqual(slots(steps), ["yanf check", "qa", "error:impact-rule", "security", "reviewer"])
                self.assertEqual(set(steps[2]), {"source", "status", "message"})
                self.assertIn("auth code", steps[2]["message"])
                self.assertEqual(self.next_steps(DOCS), [CHECK, QA, REVIEWER])  # the rule doesn't match it

    def test_rules_that_cannot_be_read_are_an_error_step_for_every_task(self):
        base = self.toml.read_text()
        cases = {
            "a number": "[risk]\nimpact_rule = [1]\n",
            "a number, then a rule": '[risk]\nimpact_rule = [1, { paths = ["nowhere/**"], min = "high", '
                                     'reviewer = "auditor" }]\n',
            "not an array": '[risk.impact_rule]\npaths = ["nowhere/**"]\nmin = "high"\nreviewer = "auditor"\n',
            "paths that are not globs": '[[risk.impact_rule]]\npaths = [1]\nmin = "high"\nreviewer = "auditor"\n',
        }
        for name, text in cases.items():
            with self.subTest(name):
                self.toml.write_text(base + "\n" + text)
                for ref in (AUTH, DOCS):
                    steps = self.next_steps(ref)
                    found = errors(steps, "impact-rule")
                    self.assertEqual(len(found), 1, steps)
                    self.assertEqual(set(found[0]), {"source", "status", "message"})
                    self.assertEqual(slots(steps)[-1], "reviewer")

    def test_when_the_rules_cannot_be_read_every_reviewer_is_included(self):
        self.add('[risk]\nimpact_rule = [1, { paths = ["nowhere/**"], min = "high", reviewer = "auditor" }]\n')
        self.assertEqual(slots(self.steps(DOCS)), ["yanf check", "qa", "error:impact-rule", "auditor", "reviewer"])

    def test_unreadable_rules_do_not_make_an_entry_match(self):
        self.add(entry() + "[risk]\nimpact_rule = [1]\n")
        self.assertNotIn("security", slots(self.steps(DOCS)))
        self.assertIn("security", slots(self.steps(AUTH)))


class UnchangedTest(StepsTest):
    def test_no_extend_and_no_reviewer_rule_is_the_stages_own_steps_and_runs_no_git(self):
        self.add(rule(reviewer=None))
        repo = Repo(Config.load(self.tmp))
        task = repo.get(AUTH)
        with mock.patch("yanf.worktree.subprocess.run", side_effect=AssertionError("git ran")), \
                mock.patch("yanf.worktree.branch_files", side_effect=AssertionError("read the diff")):
            self.assertEqual(lifecycle.steps_for(repo, task, "verify"), [CHECK, QA, REVIEWER])
        self.assertEqual(self.next_steps(), [CHECK, QA, REVIEWER])

    def test_an_entry_without_when_does_not_read_the_diff(self):
        self.add(entry(when=None))
        repo = Repo(Config.load(self.tmp))
        with mock.patch("yanf.worktree.branch_files", side_effect=AssertionError("read the diff")):
            self.assertIn("security", slots(lifecycle.steps_for(repo, repo.get(AUTH), "verify")))

    def test_the_loaded_config_is_not_changed(self):
        self.add(entry() + rule())
        repo = Repo(Config.load(self.tmp))
        before = repr(repo.config.raw)
        lifecycle.steps_for(repo, repo.get(AUTH), "verify")
        lifecycle.next_actions(repo)
        self.assertEqual(repr(repo.config.raw), before)

    def test_other_actions_are_unchanged(self):
        self.add(entry(when=None))
        self.ok("new", "intake", "An idea")
        act = [a for a in self.ok("next") if a["stage"] == "intake"][0]
        self.assertEqual(act["component"], lifecycle.binding(Config.load(self.tmp), "intake"))
        self.assertNotIn("steps", act["component"])


class ReportStepsTest(StepsTest):
    """The verify report's optional list `steps` (written by T-079)."""

    def issues(self, **meta):
        path = self.tmp / f".yanf/epics/login/updates/{AUTH}/verify.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(frontmatter.dump({"task": AUTH, "result": "FAIL", "created": "2026-01-01T00:00:00Z", **meta},
                                         "# Verify\n\n## Summary\n\nNo.\n\n## Findings\n\nNone.\n"))
        repo = Repo(Config.load(self.tmp))
        return [i for i in validate_artifact(repo.get(f"verify/{AUTH}"), repo) if i["severity"] == "error"]

    def test_a_list_validates_a_string_does_not_and_none_is_fine(self):
        self.assertEqual(self.issues(steps=["security"]), [])
        self.assertEqual(self.issues(), [])
        got = self.issues(steps="security")
        self.assertEqual([i["code"] for i in got], ["bad-value"])
        self.assertIn("steps", got[0]["message"])

    def test_the_schema_declares_it(self):
        verify = schemas.SCHEMAS["verify"]
        self.assertEqual(verify["lists"], ["steps"])
        self.assertNotIn("steps", verify["required"])
        self.assertEqual(verify["fields"], {"commit": "sha"})
        self.assertIn("`steps`", schemas.__doc__)


class TemplateTest(StepsTest):
    def test_the_template_parses_with_no_extend_key(self):
        self.assertNotIn("extend", tomllib.loads(template_path().read_text(encoding="utf-8")))

    def test_the_example_uncommented_with_its_slot_bound_has_no_problem(self):
        text = template_path().read_text(encoding="utf-8")
        text, n = re.subn(r"(?m)^# (\[\[extend\]\]|(?:after|role|when)\s*=.*)$", r"\1", text)
        self.assertEqual(n, 4)
        self.toml.write_text(text.replace(IMPLEMENTER, IMPLEMENTER + 'security = "local:security"\n', 1))
        config = Config.load(self.tmp)
        self.assertEqual(config.extensions, [
            {"n": 1, "after": "verify", "role": "security", "when": [GLOB], "problem": None}])
        self.assertEqual(config.stage("verify")["steps"], [{"script": "yanf check"}, {"role": "qa"},
                                                           {"role": "reviewer"}])
        self.assertEqual(config.risk_matrix["high"], ["medium", "high", "high"])


if __name__ == "__main__":
    unittest.main()
