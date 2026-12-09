"""Profiles (prd/profiles R1-R4): reading [profile.<name>], its limits, and selecting one."""

import os

from helpers import ProjectTest

from yanf.config import Config
from yanf.errors import YanfError

IMPACT_RULE = '''
[[risk.impact_rule]]
paths = ["hooks/**"]
min = "high"
reviewer = "harness-engineer"
'''

CHECK = '{ script = "yanf check" }'
QA = '{ role = "qa" }'
REVIEWER = '{ role = "reviewer" }'


class ProfileTest(ProjectTest):
    def add(self, text, top=""):
        """Append tables to yanf.toml; `top` goes first, where a top-level key must be."""
        p = self.tmp / "yanf.toml"
        p.write_text(top + p.read_text() + "\n" + text)

    def env(self, value):
        os.environ["YANF_PROFILE"] = value  # ProjectTest.tearDown restores it

    def draft_prd_and_open_task(self):
        """An open task (T-001) and a draft PRD: the base composition offers define and build."""
        self.approved_prd()
        self.ok("new", "epic", "login")
        self.ok("new", "task", "login", "Model")
        self.fill_task("T-001", "login")
        self.ok("new", "prd", "other")

    def stages(self, *argv):
        return [a["stage"] for a in self.ok("next", *argv)]


class SelectionTest(ProfileTest):
    def setUp(self):
        super().setUp()
        self.add('[profile.p]\nstages = ["build"]\n\n[profile.q]\nstages = ["define"]\n')
        self.draft_prd_and_open_task()

    def test_a_profile_replaces_the_stage_list(self):
        acts = self.ok("next", "--profile", "p")
        self.assertEqual([(a["stage"], a["ref"], a["profile"]) for a in acts], [("build", "T-001", "p")])
        base = self.ok("next")
        self.assertEqual([a["stage"] for a in base], ["define", "build"])
        self.assertFalse([a for a in base if "profile" in a])

    def test_the_flag_is_taken_before_or_after_the_command(self):
        self.assertEqual(self.ok("--profile", "p", "next"), self.ok("next", "--profile", "p"))

    def test_flag_and_variable(self):
        base, with_flag = self.ok("next"), self.ok("next", "--profile", "p")
        self.env("p")
        self.assertEqual(self.ok("next"), with_flag)
        self.assertEqual(self.stages("--profile", "q"), ["define"])  # the flag wins
        self.assertEqual(self.ok("next", "--profile", ""), base)  # an empty flag is the base composition
        self.env("")
        self.assertEqual(self.ok("next"), base)

    def test_status_counts_the_profiles_actions(self):
        self.assertEqual(self.ok("status")["next_actions"], 2)
        self.assertEqual(self.ok("status", "--profile", "p")["next_actions"], 1)

    def test_unknown_profile(self):
        task, log = self.tmp / ".yanf/epics/login/T-001.md", self.tmp / ".yanf/log.jsonl"
        before = task.read_bytes(), log.read_bytes()
        for argv in (("next",), ("components",), ("status",), ("advance", "T-001", "in-progress")):
            with self.subTest(argv=argv):
                res = self.fails(*argv, "--profile", "nope", code=2, error="unknown-profile")
                self.assertIn("p, q", res["errors"][0]["message"])
        self.assertEqual((task.read_bytes(), log.read_bytes()), before)
        self.env("nope")
        self.fails("next", code=2, error="unknown-profile")

    def test_log_rows_carry_the_profile(self):
        self.ok("advance", "T-001", "in-progress", "--profile", "p")
        rows = self.ok("log", "--limit", "2")
        self.assertEqual([r.get("profile") for r in rows], ["p", "p"])  # the task and the epic's rollup
        self.ok("advance", "T-001", "blocked", "--why", "waiting")
        self.assertNotIn("profile", self.ok("log", "--limit", "1")[-1])

    def test_check_runs_without_the_variable(self):
        self.set_feedback("""noprofile = 'test -z "${YANF_PROFILE+set}"'""")
        self.env("p")
        self.ok("check")


class OverrideTest(ProfileTest):
    def setUp(self):
        super().setUp()
        self.add('[profile.s.stage.define]\nskill = "local:other"\n\n'
                 '[profile.r.roles]\nproduct-manager = "local:pm2"\n\n'
                 '[profile.b.stage.build]\nroles = ["x"]\n\n[profile.b.roles]\nx = "local:x"\n')

    def define(self, *argv):
        return [a for a in self.ok("next", *argv) if a["stage"] == "define"][0]["component"]

    def test_stage_and_role_overrides(self):
        self.ok("new", "prd", "other")
        base = self.define()
        self.assertEqual(self.define("--profile", "s"), {**base, "skill": "local:other"})
        self.assertEqual(self.define("--profile", "r"), {**base, "agent": "local:pm2"})
        self.assertEqual((base["role"], base["gate"]), ("product-manager", "human-approval"))

    def test_a_builder_slot_from_a_profile(self):
        self.approved_prd()
        self.ok("new", "epic", "login")
        self.fails("new", "task", "login", "Skill", "--role", "x", error="bad-role")
        self.ok("new", "task", "login", "Skill", "--role", "x", "--profile", "b")
        self.fill_task("T-001", "login")
        self.ok("validate", "T-001")
        act = self.ok("next", "--profile", "b")[0]
        self.assertEqual((act["component"]["role"], act["component"]["agent"]), ("x", "local:x"))


class InitTest(ProfileTest):
    init = False

    def test_init_ignores_the_selection(self):
        self.env("p")
        self.ok("init")
        self.env("")
        self.ok("init", "--force", "--profile", "p")


# (what, tables added to the template, the profile selected, the key the message names)
INVALID = [
    ("gate set to ''", '[profile.p.stage.define]\ngate = ""', "p", "profile.p.stage.define.gate"),
    ("gate changed", '[profile.p.stage.define]\ngate = "human-merge"', "p", "profile.p.stage.define.gate"),
    ("gate added", '[profile.p.stage.build]\ngate = "human-approval"', "p", "profile.p.stage.build.gate"),
    ("consumes", '[profile.p.stage.define]\nconsumes = []', "p", "profile.p.stage.define.consumes"),
    ("produces", '[profile.p.stage.define]\nproduces = ["prd"]', "p", "profile.p.stage.define.produces"),
    ("per", '[profile.p.stage.build]\nper = "epic"', "p", "profile.p.stage.build.per"),
    ("step removed", f"[profile.p.stage.verify]\nsteps = [{CHECK}, {REVIEWER}]", "p", "profile.p.stage.verify.steps"),
    ("steps reordered", f"[profile.p.stage.verify]\nsteps = [{CHECK}, {REVIEWER}, {QA}]", "p",
     "profile.p.stage.verify.steps"),
    ("step changed", f'[profile.p.stage.verify]\nsteps = [{{ script = "true" }}, {QA}, {REVIEWER}]', "p",
     "profile.p.stage.verify.steps"),
    ("skill on verify", '[profile.p.stage.verify]\nskill = "local:v"', "p", "profile.p.stage.verify.skill"),
    ("script on verify", '[profile.p.stage.verify]\nscript = "true"', "p", "profile.p.stage.verify.script"),
    ("role on verify", '[profile.p.stage.verify]\nrole = "architect"', "p", "profile.p.stage.verify.role"),
    ("steps on build", f"[profile.p.stage.build]\nsteps = [{CHECK}]", "p", "profile.p.stage.build.steps"),
    ("roles.reviewer", '[profile.p.roles]\nreviewer = "local:r2"', "p", "profile.p.roles.reviewer"),
    ("roles.qa", '[profile.p.roles]\nqa = "local:qa2"', "p", "profile.p.roles.qa"),
    ("an impact rule's reviewer", IMPACT_RULE + '[profile.p.roles]\nharness-engineer = "local:h2"', "p",
     "profile.p.roles.harness-engineer"),
    ("unknown key feedback", '[profile.p.feedback]\ntest = "true"', "p", "profile.p.feedback"),
    ("unknown key risk", '[profile.p.risk]\nmatrix = {}', "p", "profile.p.risk"),
    ("unknown key gates", '[profile.p.gates]\nchat_approvals = true', "p", "profile.p.gates"),
    ("unknown key tracker", '[profile.p]\ntracker = "github"', "p", "profile.p.tracker"),
    ("no stages", "[profile.p]\nstages = []", "p", "profile.p.stages"),
    ("a duplicate stage", '[profile.p]\nstages = ["build", "build"]', "p", "profile.p.stages"),
    ("stages is a string", '[profile.p]\nstages = "build"', "p", "profile.p.stages"),
    ("an uppercase name", '[profile.Pp]\nstages = ["build"]', "Pp", "profile.Pp"),
    ("a name that is too long", f'[profile.{"a" * 33}]\nstages = ["build"]', "a" * 33, "profile." + "a" * 33),
    ("a profile that is a string", '[profile]\np = "x"', "p", "profile.p"),
    ("description is a number", "[profile.p]\ndescription = 3", "p", "profile.p.description"),
    ("epics is a string", '[profile.p]\nepics = "login"', "p", "profile.p.epics"),
    ("stage is a list", '[profile.p]\nstage = ["build"]', "p", "profile.p.stage"),
    ("a stage is a string", '[profile.p.stage]\nbuild = "x"', "p", "profile.p.stage.build"),
    ("skill is a number", "[profile.p.stage.define]\nskill = 3", "p", "profile.p.stage.define.skill"),
    ("roles is a string", '[profile.p.stage.build]\nroles = "x"', "p", "profile.p.stage.build.roles"),
    ("steps holds a string", '[profile.p.stage.zzz]\nsteps = ["x"]', "p", "profile.p.stage.zzz.steps"),
    ("fallback is a string", '[profile.p.stage.define]\nfallback = "x"', "p", "profile.p.stage.define.fallback"),
    ("the roles table is a string", '[profile.p]\nroles = "x"', "p", "profile.p.roles"),
    ("an agent is a number", "[profile.p.roles]\narchitect = 3", "p", "profile.p.roles.architect"),
]

# (what, tables added to the template)
VALID = [
    ("a step with a new slot between two base steps",
     f'[profile.p.stage.verify]\nsteps = [{CHECK}, {QA}, {{ role = "second" }}, {REVIEWER}]\n'
     '[profile.p.roles]\nsecond = "local:second"'),
    ("gate on a stage with no base table",
     '[profile.p]\nstages = ["build", "zzz"]\n[profile.p.stage.zzz]\ngate = "human-approval"\nper = "task"\n'
     f'steps = [{CHECK}]'),
    ("architect rebound and a slot added", '[profile.p.roles]\narchitect = "local:a2"\nextra = "local:extra"'),
    ("an epic that does not exist", '[profile.p]\nepics = ["nope"]'),
    ("an empty table", "[profile.p]"),
    ("the same verify steps restated", f"[profile.p.stage.verify]\nsteps = [{CHECK}, {QA}, {REVIEWER}]"),
    ("every key", '[profile.p]\ndescription = "d"\nstages = ["build"]\nepics = []\n'
                  '[profile.p.stage.build]\nskill = "local:b"\nrole = "b2"\nroles = ["b3"]\nfallback = { role = "b2" }\n'
                  '[profile.p.roles]\nb2 = "local:b2"'),
]


class LimitsTest(ProfileTest):
    def each(self, rows):
        cfg = self.tmp / "yanf.toml"
        template = cfg.read_text()
        for row in rows:
            cfg.write_text(template + "\n" + row[1] + "\n")
            yield row

    def test_each_violation_refuses_the_selection(self):
        for what, _toml, name, key in self.each(INVALID):
            with self.subTest(what):
                res = self.fails("next", "--profile", name, code=2, error="bad-config")
                message = res["errors"][0]["message"]
                self.assertIn(f"profile '{name}'", message)
                self.assertIn(key + ":", message)
                self.assertEqual([p["key"] for p in Config.load(self.tmp).profile_problems(name)], [key])

    def test_valid_profiles(self):
        for what, _toml in self.each(VALID):
            with self.subTest(what):
                self.ok("next", "--profile", "p")
                self.assertEqual(Config.load(self.tmp).profile_problems("p"), [])

    def test_an_invalid_profile_that_is_not_selected_changes_nothing(self):
        for what, _toml, _name, _key in self.each(INVALID):
            with self.subTest(what):
                self.assertEqual(self.ok("next"), [])
                self.ok("status")

    def test_refused_before_state_is_written(self):
        self.add("[profile.p]\nstages = []")
        self.ok("new", "intake", "An idea")
        log = self.tmp / ".yanf/log.jsonl"
        before = log.read_bytes()
        self.fails("new", "intake", "Another", "--profile", "p", code=2, error="bad-config")
        self.fails("advance", "I-001", "triaged", "--profile", "p", code=2, error="bad-config")
        self.assertEqual(log.read_bytes(), before)
        self.assertEqual(self.ok("show", "I-001")["status"], "new")

    def test_every_problem_is_named(self):
        self.add('[profile.p]\nstages = []\ntracker = "github"\n[profile.p.roles]\nqa = "local:q"')
        message = self.fails("next", "--profile", "p", code=2, error="bad-config")["errors"][0]["message"]
        for key in ("profile.p.stages", "profile.p.tracker", "profile.p.roles.qa"):
            self.assertIn(key, message)


class ConfigTest(ProfileTest):
    """The names on Config the later profile tasks are written against (the epic's Approach)."""

    def setUp(self):
        super().setUp()
        self.add('[profile.p]\nstages = ["build", "zzz"]\nepics = ["login"]\n'
                 '[profile.p.stage.build]\nrole = "b2"\nroles = ["b3"]\n'
                 '[profile.p.stage.zzz]\nskill = "local:z"\n'
                 '[profile.p.roles]\nimplementer = "local:imp2"\nb2 = "local:b2"\n'
                 '[profile.Bad]\nstages = []\n')

    def test_base(self):
        cfg = Config.load(self.tmp)
        self.assertEqual((cfg.profile, cfg.epics), (None, None))
        self.assertEqual(cfg.profile_names, ["p", "Bad"])
        self.assertEqual(cfg.stages[0], "intake")
        self.assertEqual(cfg.builder_slots, ["implementer"])
        self.assertEqual(cfg.roles["implementer"], "yanf-sdlc:implementer")
        self.assertEqual(sorted(cfg.stage_tables),
                         ["build", "define", "intake", "plan", "ship", "sync", "verify"])
        self.assertEqual(cfg.stage_tables["build"], cfg.stage("build"))

    def test_selected(self):
        for cfg in (Config.load(self.tmp, profile="p"), Config.load(self.tmp).with_profile("p")):
            self.assertEqual((cfg.profile, cfg.epics), ("p", ["login"]))
            self.assertEqual(cfg.stages, ["build", "zzz"])
            self.assertEqual(cfg.builder_slots, ["b2", "b3"])
            self.assertEqual(cfg.roles["implementer"], "local:imp2")
            self.assertEqual(cfg.roles["reviewer"], "yanf-sdlc:principal-reviewer")
            build = cfg.stage("build")
            self.assertEqual((build["role"], build["skill"], build["per"]), ("b2", "yanf-sdlc:build", "task"))
            self.assertEqual(cfg.stage("zzz"), {"skill": "local:z"})
            self.assertEqual(cfg.stage_tables["zzz"], {"skill": "local:z"})
            self.assertEqual(cfg.stage_tables["build"], build)
            self.assertEqual(cfg.stage("verify"), Config.load(self.tmp).stage("verify"))

    def test_with_profile_copies(self):
        base = Config.load(self.tmp)
        selected = base.with_profile("p")
        self.assertIsNot(selected, base)
        self.assertIsNone(base.profile)
        self.assertEqual(base.builder_slots, ["implementer"])
        self.assertEqual((selected.root, selected.raw), (base.root, base.raw))

    def test_no_selection(self):
        for name in (None, ""):
            self.assertIsNone(Config.load(self.tmp, profile=name).profile)

    def test_errors(self):
        for name, code in (("nope", "unknown-profile"), ("Bad", "bad-config")):
            for select in (lambda n: Config.load(self.tmp, profile=n), Config.load(self.tmp).with_profile):
                with self.assertRaises(YanfError) as caught:
                    select(name)
                self.assertEqual((caught.exception.code, caught.exception.exit_code), (code, 2))

    def test_problems_never_raise(self):
        cfg = Config.load(self.tmp)
        self.assertEqual(cfg.profile_problems("p"), [])
        self.assertEqual([p["key"] for p in cfg.profile_problems("Bad")], ["profile.Bad", "profile.Bad.stages"])
        for name in ("nope", None, 3, ["p"]):
            problems = cfg.profile_problems(name)
            self.assertEqual(len(problems), 1, name)
            self.assertEqual(sorted(problems[0]), ["key", "message"])

    def test_the_union(self):
        cfg = Config.load(self.tmp)
        roles = cfg.any_roles
        self.assertEqual(roles["implementer"], ["yanf-sdlc:implementer", "local:imp2"])
        self.assertEqual(roles["b2"], ["local:b2"])
        self.assertEqual(roles["reviewer"], ["yanf-sdlc:principal-reviewer"])
        self.assertEqual(cfg.any_builder_slots, ["implementer", "b2", "b3"])
        # The same union whichever profile is selected.
        selected = cfg.with_profile("p")
        self.assertEqual((selected.any_roles, selected.any_builder_slots), (roles, cfg.any_builder_slots))


# (what, top-level lines, tables added, slots any_roles must bind, slots any_builder_slots must add)
MALFORMED = [
    ("profile is a string", 'profile = "x"\n', "", {}, []),
    ("a profile is a string", "", '[profile]\np = "x"', {}, []),
    ("roles is a string", "", '[profile.p]\nroles = "abc"', {}, []),
    ("roles holds a number and a list", "", '[profile.p.roles]\na = 3\nb = ["x"]\nc = "local:c"', {"c": ["local:c"]}, []),
    ("stage is a list", "", '[profile.p]\nstage = ["build"]', {}, []),
    ("stage.build is a string", "", '[profile.p.stage]\nbuild = "abc"', {}, []),
    ("stage.build.role is a number", "", '[profile.p.stage.build]\nrole = 3\nroles = ["good"]', {}, ["good"]),
    ("stage.build.role is a list", "", '[profile.p.stage.build]\nrole = ["abc"]', {}, []),
    ("stage.build.role is a table", "", "[profile.p.stage.build.role]\nx = 1", {}, []),
    ("stage.build.roles is a string", "", '[profile.p.stage.build]\nrole = "b2"\nroles = "abc"', {}, ["b2"]),
    ("stage.build.roles holds a table", "", '[profile.p.stage.build]\nroles = [{ x = 1 }, "good"]', {}, ["good"]),
    ("a well-formed profile beside a malformed one", "",
     '[profile]\nbad = 3\n[profile.ok.roles]\nextra = "local:e"\n[profile.ok.stage.build]\nroles = ["b3"]',
     {"extra": ["local:e"]}, ["b3"]),
]


class MalformedTest(ProfileTest):
    def test_the_union_reads_what_is_well_formed(self):
        cfg = self.tmp / "yanf.toml"
        template = cfg.read_text()
        base = Config.load(self.tmp)
        base_roles = {slot: [agent] for slot, agent in base.roles.items()}
        self.env("nope")  # Config.load never reads it
        for what, top, tables, roles, builders in MALFORMED:
            cfg.write_text(top + template + "\n" + tables + "\n")
            with self.subTest(what):
                loaded = Config.load(self.tmp)
                self.assertIsNone(loaded.profile)
                self.assertEqual(loaded.any_roles, {**base_roles, **roles})
                self.assertEqual(loaded.any_builder_slots, ["implementer", *builders])
                self.assertEqual(set(loaded.any_builder_slots), {"implementer", *builders})
                self.assertEqual(loaded.stages, base.stages)
                for name in loaded.profile_names:
                    self.assertIsInstance(loaded.profile_problems(name), list)

    def test_a_malformed_base_table_is_skipped_by_the_union(self):
        for raw in ({"roles": "abc", "stage": ["build"]},
                    {"roles": {"a": 3, "b": "local:b"}, "stage": {"build": {"role": ["x"], "roles": "abc"}}},
                    {"stage": {"build": "abc"}, "profile": {"p": {"stage": {"build": {"role": "b2"}}}}}):
            cfg = Config(self.tmp, raw)
            for agents in cfg.any_roles.values():
                self.assertTrue(all(isinstance(a, str) for a in agents))
            self.assertTrue(all(isinstance(s, str) and len(s) > 1 for s in cfg.any_builder_slots))
            set(cfg.any_builder_slots)
        self.assertEqual(Config(self.tmp, {"roles": {"a": 3, "b": "local:b"}}).any_roles, {"b": ["local:b"]})
