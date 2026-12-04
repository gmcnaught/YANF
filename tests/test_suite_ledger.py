"""tests/suite_ledger.py's pure parts, on small in-memory or temp-dir inputs. Nothing here runs
the real suite or `capture`/`check`/`mutate` against the repo."""

import collections
import importlib.util
import os
import shutil
import tempfile
import textwrap
import types
import unittest
from pathlib import Path

import helpers  # noqa: F401  (installs the subprocess guard when run alone)
import suite_ledger as sl

IMPL = "yanf-sdlc:implementer"
N = sl.Normaliser()


def P(**params):
    return N.params(params)


def case(entries=(), agents=(), ran=(), fixture=()):
    return sl.Case(frozenset(agents), frozenset(ran), frozenset(entries), frozenset(fixture))


def entry(method, *args, loc="", src=""):
    return (method, N.call(args, {}), loc, src)


def snap(ids, cases, asserts=None, skips=None, defs=None, run=None, kept=None):
    defs = defs if defs is not None else {}
    for tid in ids:
        mod, cls, meth = tid.split(".")
        defs.setdefault(tid, f"{mod}.py::{cls}.{meth}")
    ledger = sl.Ledger("# base x python 3.13.0", defs, dict(cases), run or {}, dict(kept or {}))
    return sl.Snapshot("# base x", sorted(ids), collections.Counter(asserts or {}),
                       collections.Counter(skips or {}), ledger)


def mapping(text):
    lines, errors = sl.parse_mapping(textwrap.dedent(text), "m.txt")
    assert not errors, errors
    return lines


def run_check(base, cur, text="", stray=False):
    return sl.compare(base, cur, mapping(text), N, stray=stray)


class NormaliserTest(unittest.TestCase):
    def test_rules(self):
        n = sl.Normaliser("/work/repo", "/tmp", ["2026-12-03"])
        self.assertEqual(n.text("/work/repo/plugins/x.py"), "<repo>/plugins/x.py")
        self.assertEqual(n.text("cd /tmp/yanf-test-ab12_x/.yanf && ls"), "cd <tmp>/.yanf && ls")
        self.assertEqual(n.text("commit " + "a" * 40 + " and " + "b" * 64), "commit <sha> and <sha>")
        self.assertEqual(n.text("A" * 40 + " 8334ec9..950e8fb at 858d9b46e96e"), "<sha> <sha>..<sha> at <sha>")
        self.assertEqual(n.text("'-" + "ab12" * 10 + "0'"), "'-<hex41>'")
        self.assertEqual(n.text('"total_seconds": 0.05, "budget_seconds": 120, | 0.04s |, 2.5 s'),
                         '"total_seconds": <secs>, "budget_seconds": 120, | <secs>s |, 2.5 s')
        self.assertEqual(n.text("[main 8659238] at 155366552150, 2025-01, 123456"), "[main <sha>] at <sha>, 2025-01, 123456")
        # Not a sha: too short, part of a word, or a long run without a digit.
        self.assertEqual(n.text("abc123 x8334ec9 8334ec9x " + "a" * 63), "abc123 x8334ec9 8334ec9x " + "a" * 63)
        self.assertEqual(n.text("at 2026-01-05T16:57:23Z, 2026-01-05T16:57:23.123+00:00"), "at <ts>, <ts>")
        self.assertEqual(n.text("created 2026-12-03, due 2027-01-01"), "created <today>, due 2027-01-01")
        self.assertEqual(n.text("Push denied: `git push origin a:main`."), "Push denied: `git push origin a:main`.")

    def test_values_are_canonical(self):
        n = sl.Normaliser()
        self.assertEqual(n.value({"b", "a"}), n.value({"a", "b"}))
        self.assertEqual(n.value({"b": 1, "a": 2}), "{'a': 2, 'b': 1}")
        self.assertEqual(n.value((1,)), "(1,)")
        self.assertEqual(n.value(ValueError("boom")), "ValueError('boom')")
        self.assertEqual(n.value(object()), "<object object>")
        self.assertEqual(n.value(len), "<fn builtins.len>")
        self.assertEqual(n.call(("X", os.environ), {}), "('X', <os.environ>)")
        loop = []
        loop.append(loop)
        self.assertEqual(n.value(loop), "[<cycle>]")
        self.assertTrue(n.call(("x" * (sl.LONG + 1),), {}).startswith("<sha256 "))
        self.assertEqual(n.call((1,), {"msg": "m"}), "(1, msg='m')")


class AssertScanTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="ledger-unit-"))
        self.addCleanup(shutil.rmtree, self.dir, True)

    def test_multiset_and_skips(self):
        (self.dir / "test_a.py").write_text(textwrap.dedent("""\
            import unittest
            class A(unittest.TestCase):
                def helper(self, x):
                    self.assertEqual(x,  1)
                @unittest.skipIf(False, "no")
                def test_one(self):
                    for i in (1, 2):
                        self.assertEqual(i, 1)
                        self.assertEqual(i, 1)
                    def inner():
                        self.fail("nope")
                    other.assertTrue(1)
        """))
        asserts, skips = sl.scan_asserts(self.dir)
        self.assertEqual(asserts, collections.Counter({
            ("test_a.py::A.helper", "self.assertEqual(x, 1)"): 1,
            ("test_a.py::A.test_one", "self.assertEqual(i, 1)"): 2,
            ("test_a.py::A.test_one.<locals>.inner", "self.fail('nope')"): 1,
        }))
        self.assertEqual(skips, collections.Counter({"skipIf": 1}))


class RecorderTest(unittest.TestCase):
    """The recorder on a tiny in-memory suite and a fake hooks module."""

    def test_records_cases_agents_and_restores(self):
        hooks = types.SimpleNamespace(
            handle=lambda event, payload: (hooks._edit(), 0) if payload.get("tool_name") == "Edit" else (None, 0),
            _edit=lambda: None, _gate_approve_violation=lambda: None, subagent_stop=lambda: None)
        originals = {n: unittest.TestCase.__dict__[n] for n in ("assertEqual", "subTest", "run")}

        class T(unittest.TestCase):
            def test_x(self):
                self.assertEqual(1, 1)
                for agent in (None, IMPL):
                    with self.subTest(agent=agent):
                        hooks.handle("pre-tool-use", {"tool_name": "Edit", "agent_type": agent})
                        self.assertIn("a", "abc")
                with self.subTest("labelled"):
                    pass

        rec = sl.Recorder(N, Path(__file__).parent)
        with rec.installed(hooks):
            result = unittest.TestResult()
            unittest.TestSuite([T("test_x")]).run(result)
        self.assertTrue(result.wasSuccessful())
        for name, orig in originals.items():
            self.assertIs(unittest.TestCase.__dict__[name], orig)
        led = rec.ledger()
        tid = T("test_x").id()
        top = led.cases[(tid, ())]
        self.assertEqual({e[:2] for e in top.entries}, {("assertEqual", "(1, 1)")})
        self.assertEqual(next(iter(top.entries))[2:],
                         ("test_suite_ledger.py::RecorderTest.test_records_cases_agents_and_restores.<locals>.T.test_x",
                          "self.assertEqual(1, 1)"))
        sub = led.cases[(tid, P(agent=IMPL))]
        self.assertEqual(sub.agents, {IMPL})
        self.assertEqual(sub.ran, {"_edit"})
        self.assertIn(("assertIn", "('a', 'abc')"), {e[:2] for e in sub.entries})
        self.assertEqual(led.cases[(tid, P(agent=None))].agents, {None})
        self.assertIn((tid, P(**{"(msg)": "labelled"})), led.cases)
        self.assertEqual(sl.Ledger.loads(led.dumps()).cases, led.cases)


class MappingParserTest(unittest.TestCase):
    def test_three_kinds(self):
        lines = mapping("""\
            # header comment
            m.C.test_a -> m.C.test_b [host=github, n=2]  # merged twin
            m.C.test_c [agent=yanf-sdlc:implementer] -> m.C.test_c [agent=None]  # caller-drop IMPL: check.json rule
            m.C.test_d [*] -> m.C.test_d [*]  # caller-drop IMPL: push allow-list
            m.C.test_e [command='git push origin a:a # main'] -> m.C.test_e [command='a->b']  # caller-drop IMPL: r
            assert t.py::C.decide self.assertEqual(main,  sub, command) -> m.C.test_b  # keeps both callers
            assert t.py::C.x self.assertIn('a->b', y) -> m.C.test_b
        """)
        idl, drop, star, quoted, helper, arrow = lines
        self.assertEqual((idl.kind, idl.src, idl.tgt, idl.tparams, idl.reason),
                         ("id", "m.C.test_a", "m.C.test_b", {"host": "github", "n": 2}, "merged twin"))
        self.assertEqual((drop.kind, drop.sparams, drop.tparams, drop.agent, drop.rule),
                         ("drop", {"agent": IMPL}, {"agent": None}, "IMPL", "check.json rule"))
        self.assertEqual((star.sparams, star.tparams), (None, None))
        self.assertEqual(quoted.sparams, {"command": "git push origin a:a # main"})
        self.assertEqual(quoted.tparams, {"command": "a->b"})
        self.assertEqual((helper.kind, helper.loc, helper.source, helper.tgt),
                         ("assert", "t.py::C.decide", "self.assertEqual(main, sub, command)", "m.C.test_b"))
        self.assertEqual((arrow.source, arrow.tgt), ("self.assertIn('a->b', y)", "m.C.test_b"))

    def test_bad_lines_are_errors(self):
        _, errors = sl.parse_mapping(textwrap.dedent("""\
            m.C.test_a m.C.test_b
            m.C.test_a [agent=x] -> m.C.test_a [agent=None]  # merged
            m.C.test_a -> m.C.test_b [*]
            m.C.test_a [k=1, k=2] -> m.C.test_a  # caller-drop IMPL: r
            assert C.decide self.assertEqual(a) -> m.C.test_b
            m.C.test_a [unclosed -> m.C.test_b
        """), "m.txt")
        self.assertEqual(len(errors), 6, errors)
        self.assertTrue(all(e.startswith("m.txt:") for e in errors))

    def test_duplicate_ids_are_findings(self):
        base = snap(["m.C.test_a", "m.C.test_b", "m.C.test_c"], {})
        cur = snap(["m.C.test_b"], {})
        found = run_check(base, cur, """\
            m.C.test_a -> m.C.test_b  # one
            m.C.test_a -> m.C.test_b  # twice
            m.C.test_c -> m.C.test_b  # fine
        """)
        self.assertEqual([f for f in found if "twice" in f],
                         ["rule 1: m.txt:2: m.C.test_a is mapped twice (also m.txt:1)"])

    def test_header_files_parse_empty(self):
        for group in sl.GROUPS:
            self.assertEqual(sl.parse_mapping(sl.MAPPING_HEADER.format(group=group)), ([], []))


class CheckRulesTest(unittest.TestCase):
    A, B = "m.C.test_a", "m.C.test_b"

    def test_unchanged_is_clean(self):
        s = snap([self.A], {(self.A, ()): case([entry("assertEqual", 1, 1)])},
                 asserts={("m.py::C.test_a", "self.assertEqual(x, 1)"): 1})
        self.assertEqual(run_check(s, s), [])

    def test_rule1_ids(self):
        base = snap([self.A, self.B], {})
        self.assertEqual(run_check(base, snap([self.B], {})),
                         ["rule 1: m.C.test_a is no longer discovered and has no mapping line"])
        self.assertEqual(run_check(base, snap([self.B], {}), f"{self.A} -> {self.B}  # dup"), [])
        found = run_check(base, snap([self.B], {}), f"{self.A} -> m.C.test_gone  # typo")
        self.assertIn("rule 1: m.txt:1: target m.C.test_gone is not a discovered test id", found)
        found = run_check(base, base, f"{self.A} -> {self.B}  # still here")
        self.assertIn("rule 1: m.txt:1: m.C.test_a is mapped as removed or merged but still exists", found)
        found = run_check(base, snap([self.B], {(self.B, P(host="gitlab")): case()}),
                          f"{self.A} -> {self.B} [host=github]  # merged")
        self.assertIn("rule 1: m.txt:1: no subTest of m.C.test_b has [host='github']", found)

    def test_rule2_cases(self):
        row = (self.A, P(command="git push origin a:main"))
        base = snap([self.A], {row: case([entry("assertEqual", "deny", "deny")]),
                               (self.A, P(command="ls")): case([entry("assertEqual", "allow", "allow")])})
        cur = snap([self.A], {(self.A, P(command="ls")): case([entry("assertEqual", "allow", "allow")])})
        self.assertEqual(run_check(base, cur),
                         ["rule 2: m.C.test_a [command='git push origin a:main']: assertEqual('deny', 'deny') "
                          "is no longer seen"])
        # Wrapped in another subTest label under its own id: still seen.
        wrapped = snap([self.A], {
            (self.A, P(command="ls")): case([entry("assertEqual", "allow", "allow")]),
            (self.A, P(command="git push origin a:main", host="x")): case([entry("assertEqual", "deny", "deny")])})
        self.assertEqual(run_check(base, wrapped), [])
        # A loosened assertion is a different entry.
        loose = snap([self.A], {row: case([entry("assertIn", "deny", "deny")]),
                                (self.A, P(command="ls")): case([entry("assertEqual", "allow", "allow")])})
        self.assertEqual(len(run_check(base, loose)), 1)

    def test_rule2_merge_with_target_params(self):
        base = snap([self.A, self.B], {(self.A, ()): case([entry("assertEqual", 1, 1)]),
                                       (self.B, ()): case([entry("assertEqual", 2, 2)])})
        cur = snap([self.B], {(self.B, P(host="github")): case([entry("assertEqual", 1, 1)]),
                              (self.B, ()): case([entry("assertEqual", 2, 2)])})
        self.assertEqual(run_check(base, cur, f"{self.A} -> {self.B} [host=github]  # twin"), [])

    def test_rule3_assert_multiset(self):
        a = ("m.py::C.test_a", "self.assertEqual(x, 1)")
        base = snap([self.A, self.B], {}, asserts={a: 2})
        self.assertEqual(run_check(base, snap([self.A, self.B], {}, asserts={("h.py::fixture", a[1]): 2})), [])
        loosened = snap([self.A, self.B], {}, asserts={a: 1, ("m.py::C.test_a", "self.assertIn(x, 1)"): 1})
        self.assertEqual(run_check(base, loosened),
                         ["rule 3: self.assertEqual(x, 1) lost 1 of 2 (in m.py::C.test_a) outside mapped tests"])
        self.assertEqual(run_check(base, snap([self.B], {}), f"{self.A} -> {self.B}  # removed"), [])

    def test_rule3_helper_assert(self):
        src = "self.assertEqual(main, sub, command)"
        loc = "test_hooks_push.py::PushHookCase.decide"
        base = snap([self.A, self.B], {}, asserts={(loc, src): 1})
        removed = snap([self.A, self.B], {(self.B, ()): case([entry("assertEqual", 1, 1)])})
        self.assertEqual(run_check(base, removed),
                         [f"rule 3: {src} lost 1 of 1 (in {loc}) outside mapped tests"])
        line = f"assert {loc} {src} -> {self.B}  # keeps both callers"
        self.assertEqual(run_check(base, removed, line), [f"rule 3: m.txt:1: {self.B} no longer calls {src}"])
        calls = snap([self.A, self.B], {(self.B, ()): case([entry("assertEqual", 1, 1, loc="t.py::X.both", src=src)])})
        self.assertEqual(run_check(base, calls, line), [])

    def test_rule4_skips(self):
        base = snap([self.A], {}, skips={"skip": 1})
        self.assertEqual(run_check(base, snap([self.A], {}, skips={"skip": 1})), [])
        self.assertEqual(run_check(base, snap([self.A], {}, skips={"skip": 1, "skipIf": 1})),
                         ["rule 4: `skipIf` appears 1 times in tests/*.py (baseline 0)"])
        self.assertEqual(run_check(base, snap([self.A], {}, run={"skipped": 1})),
                         ["rule 4: 1 tests skipped at runtime (baseline 0)"])


class CallerDropTest(unittest.TestCase):
    T = "test_hooks_evidence.EvidenceHookTest.test_shell_writes_denied"
    LINE = f"{T} [agent={IMPL}] -> {T} [agent=None]  # caller-drop IMPL: check.json rule"

    def cases(self, agents, keep_both=None, ran=()):
        out = {}
        for agent in agents:
            for cmd in ("echo x > check.json", "true &> check.json"):
                out[(self.T, P(command=cmd, agent=agent, cwd=None))] = case(
                    [entry("assertEqual", "deny", "deny")], agents=[agent], ran=ran)
        if keep_both:
            out[(self.T, P(command=keep_both))] = case([entry("assertEqual", "deny", "deny")], agents=[None, IMPL])
        return out

    def test_drop_accepted_when_target_keeps_the_decision(self):
        base = snap([self.T], self.cases([None, IMPL], keep_both="both"))
        cur = snap([self.T], self.cases([None], keep_both="both"))
        self.assertEqual(len(run_check(base, cur)), 4)  # without the line: two lost cases, each its entry and caller
        self.assertEqual(run_check(base, cur, self.LINE), [])

    def test_one_input_kept_under_both_labelled_callers(self):
        base = snap([self.T], self.cases([None, IMPL]))
        cur_cases = self.cases([None])
        kept = (self.T, P(command="echo x > check.json", agent=IMPL, cwd=None))
        cur_cases[kept] = base.ledger.cases[kept]
        self.assertEqual(run_check(base, snap([self.T], cur_cases), self.LINE), [])

    def test_drop_refused_when_target_decides_differently(self):
        base = snap([self.T], self.cases([None, IMPL], keep_both="both"))
        cur_cases = self.cases([None], keep_both="both")
        key = (self.T, P(command="echo x > check.json", agent=None, cwd=None))
        cur_cases[key] = case([entry("assertEqual", "allow", "allow")], agents=[None])
        found = run_check(base, snap([self.T], cur_cases), self.LINE)
        self.assertTrue(any(f.startswith("rule 2:") and "echo x" in f for f in found), found)

    def test_refused_for_caller_reading_rules(self):
        for ran in ("_edit", "_gate_approve_violation", "subagent_stop"):
            with self.subTest(ran=ran):
                base = snap([self.T], self.cases([None, IMPL], keep_both="both", ran=[ran]))
                cur = snap([self.T], self.cases([None], keep_both="both", ran=[ran]))
                found = run_check(base, cur, self.LINE)
                self.assertTrue(any(f.startswith("refused:") and ran in f for f in found), found)

    def test_refused_when_no_case_keeps_both_callers(self):
        base = snap([self.T], self.cases([None, IMPL]))
        cur = snap([self.T], self.cases([None]))
        self.assertEqual(run_check(base, cur, self.LINE),
                         ["refused: caller-drop lines for rule 'check.json rule' (m.txt:1) leave it no case run "
                          "under both callers"])

    def test_star_with_helper_assert(self):
        t = "test_hooks_push.AllowListTest.test_allowed"
        loc, src = "test_hooks_push.py::PushHookCase.decide", "self.assertEqual(main, sub, command)"

        def build(callers):
            out = {}
            for cmd in ("git status", "git log"):
                entries = [entry("assertEqual", ("allow", ""), ("allow", ""))]
                agents = [None]
                if len(callers) == 2 or cmd == "git log":
                    entries.append(entry("assertEqual", ("allow", ""), ("allow", ""), cmd, loc=loc, src=src))
                    agents = [None, IMPL]
                out[(t, P(command=cmd))] = case(entries, agents=agents)
            return out

        base = snap([t], build([None, IMPL]), asserts={(loc, src): 1})
        cur = snap([t], build([None]), asserts={(loc, src): 1})
        star = f"{t} [*] -> {t} [*]  # caller-drop IMPL: push allow-list"
        self.assertEqual(len(run_check(base, cur, star)), 1)  # the cross-caller assert is lost
        self.assertEqual(run_check(base, cur, star + f"\nassert {loc} {src} -> {t}  # git log keeps both"), [])

    def test_refusals(self):
        ids = ["test_hooks_push.FailClosedTest.test_hook_runs_no_git", "test_hooks_push.OracleTest.test_x",
               "test_e2e_fixture.E2E.test_x", "test_hooks_gitconfig.FailClosedConfigTest.test_y",
               "test_hooks_push.NoBaseBranchTest.test_hook_runs_no_git", "m.C.keep"]
        base = snap(ids, {})
        found = run_check(base, snap(["m.C.keep"], {}),
                          "\n".join(f"{i} -> m.C.keep  # merged" for i in ids[:-1]))
        self.assertEqual(len([f for f in found if f.startswith("refused:")]), 5, found)
        self.assertEqual(run_check(base, base, stray=True),
                         ["refused: tests/condensed.txt exists; mappings live only in tests/condensed/"])


class MutateTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="ledger-unit-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        (self.root / "plugins").mkdir()
        (self.root / "tests").mkdir()
        (self.root / "plugins" / "rule.py").write_text("def allowed(b):\n    return b != 'main'\n")
        (self.root / "tests" / "test_rule.py").write_text(textwrap.dedent("""\
            import sys, unittest
            from pathlib import Path
            sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "plugins"))
            import rule
            class R(unittest.TestCase):
                def test_main_denied(self):
                    self.assertFalse(rule.allowed("main"))
                def test_task_allowed(self):
                    self.assertTrue(rule.allowed("a"))
        """))

    def test_caught_and_not_caught(self):
        before = (self.root / "plugins" / "rule.py").read_text()
        out = []
        self.assertEqual(sl.mutate(self.root, "plugins/rule.py", "!= 'main'", "!= 'x'", ["test_rule"], out.append), 0)
        self.assertIn("FAILED test_rule.R.test_main_denied", out)
        self.assertEqual(sl.mutate(self.root, "plugins/rule.py", "def allowed(b)", "def allowed(b, c=0)", [],
                                   out.append), 1)
        self.assertEqual((self.root / "plugins" / "rule.py").read_text(), before)

    def test_refuses(self):
        (self.root / "README").write_text("x")
        with self.assertRaisesRegex(ValueError, "under plugins/"):
            sl.mutate(self.root, "README", "x", "y", [])
        with self.assertRaisesRegex(ValueError, "occurs 0 times"):
            sl.mutate(self.root, "plugins/rule.py", "nothing", "y", [])


class EvasionTest(unittest.TestCase):
    """Each test is an evasion principal review found that lost behaviour and passed `check`."""

    A, B = "m.C.test_a", "m.C.test_b"

    def test_ev1_a_dropped_caller_is_a_loss_unless_declared(self):
        t = "test_hooks_push.AllowListTest.test_allowed"
        same = [entry("assertEqual", ("allow", ""), ("allow", ""))]

        def build(agents, ran=()):
            return snap([t], {(t, P(command="git status")): case(same, agents=agents, ran=ran),
                              (t, P(command="git log")): case(same, agents=[None, IMPL])})

        found = run_check(build([None, IMPL]), build([None]))
        self.assertEqual(found, ["rule 2: test_hooks_push.AllowListTest.test_allowed [command='git status']: "
                                 "caller 'yanf-sdlc:implementer' no longer runs"])
        star = f"{t} [*] -> {t} [*]  # caller-drop IMPL: push allow-list"
        self.assertEqual(run_check(build([None, IMPL]), build([None]), star), [])
        # A case that read the caller: the loss is reported, and declaring it is refused.
        ran = ["_gate_approve_violation"]
        self.assertEqual(len(run_check(build([None, IMPL], ran), build([None], ran))), 1)
        found = run_check(build([None, IMPL], ran), build([None], ran), star)
        self.assertTrue(any(f.startswith("refused:") and "_gate_approve_violation" in f for f in found), found)
        self.assertTrue(any(f.startswith("rule 2:") and "no longer runs" in f for f in found), found)

    def test_ev2_cases_match_only_under_their_own_or_a_mapped_id(self):
        row = P(command="git push origin a:main")
        deny = [entry("assertEqual", "deny", "deny")]
        base = snap([self.A, self.B], {(self.A, row): case(deny), (self.B, ()): case()})
        elsewhere = snap([self.A, self.B], {(self.A, ()): case(), (self.B, row): case(deny)})
        self.assertEqual(run_check(base, elsewhere),
                         ["rule 2: m.C.test_a [command='git push origin a:main']: assertEqual('deny', 'deny') "
                          "is no longer seen"])
        merged = snap([self.B], {(self.B, row): case(deny)})
        self.assertEqual(run_check(base, merged, f"{self.A} -> {self.B}  # merged"), [])
        # An R11 test's row is never matched in another test, mapped or not.
        fc, nb = "test_hooks_push.FailClosedTest.test_x", "test_hooks_push.NoBaseBranchTest.test_x"
        base = snap([fc, nb], {(fc, row): case(deny), (nb, row): case(deny)})
        cur = snap([fc, nb], {(fc, ()): case(), (nb, row): case(deny)})
        self.assertEqual(len(run_check(base, cur)), 1)
        found = run_check(base, snap([nb], {(nb, row): case(deny)}), f"{fc} -> {nb}  # merged")
        self.assertTrue(any(f.startswith("refused:") for f in found), found)
        # Setup checks (setUp, setUpClass) match wherever a setup check runs.
        init = [entry("assertEqual", 0, 0, "init")]
        base = snap([self.A], {(self.A, ()): case(fixture=init)})
        self.assertEqual(run_check(base, snap([self.A], {(sl.OUTSIDE, ()): case(fixture=init),
                                                         (self.A, ()): case()})), [])
        self.assertEqual(len(run_check(base, snap([self.A], {(self.A, ()): case()}))), 1)

    def test_ev3_asserts_count_only_when_they_run(self):
        d = Path(tempfile.mkdtemp(prefix="ledger-unit-"))
        self.addCleanup(shutil.rmtree, d, True)
        (d / "test_dead.py").write_text(textwrap.dedent("""\
            import unittest
            class D(unittest.TestCase):
                def unused(self):
                    self.assertEqual(1, 1)  # the original, left in a method nothing calls
                def assert_one(self, x):
                    if x != 1:
                        self.fail("not one")
                def test_x(self):
                    self.assertIn(1,
                                  [1])
                    self.assert_one(1)
        """))
        spec = importlib.util.spec_from_file_location("test_dead", d / "test_dead.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        rec = sl.Recorder(N, d)
        suite = unittest.TestSuite([mod.D("test_x")])
        with rec.installed() as stack:
            rec.wrap_helpers(suite, stack)
            suite.run(unittest.TestResult())
        self.assertNotIn("helper", repr(mod.D.assert_one))  # restored
        live, dead = sl.live_asserts(d, rec.sites)
        self.assertEqual(live, collections.Counter({("test_dead.py::D.test_x", "self.assertIn(1, [1])"): 1,
                                                    ("test_dead.py::D.test_x", "self.assert_one(1)"): 1}))
        self.assertEqual(dead, collections.Counter({("test_dead.py::D.unused", "self.assertEqual(1, 1)"): 1,
                                                    ("test_dead.py::D.assert_one", "self.fail('not one')"): 1}))
        orig = ("test_dead.py::D.test_x", "self.assertEqual(1, 1)")
        base = snap([mod.D("test_x").id()], {}, asserts={orig: 1})
        moved = snap(base.ids, {}, asserts=live)
        moved.dead = dead
        self.assertEqual(run_check(base, moved), ["rule 3: self.assertEqual(1, 1) lost 1 of 1 (in test_dead.py::D.test_x) "
                                                  "outside mapped tests"])
        # A failure-path check that never runs still can't be deleted unseen.
        guard = ("test_dead.py::D.assert_one", "self.fail('not one')")
        base = snap(base.ids, {}, asserts=live)
        base.dead = collections.Counter({guard: 1})
        self.assertEqual(run_check(base, snap(base.ids, {}, asserts=live)),
                         ["rule 3: self.fail('not one') lost 1 of 1 from the source (in test_dead.py::D.assert_one) "
                          "outside mapped tests"])

    def test_ev4_every_r11_test_is_kept(self):
        ids = ["test_verify_binding.VerifyBindingNoGitTest.test_x", "test_inpr_binding.InPrNoGitTest.test_y",
               "test_check_evidence.CheckEvidenceNoGitTest.test_z", "test_worktrees.NoGitTest.test_w",
               "test_forge_open.T.test_not_verified_makes_no_subprocess_call",
               "test_hooks_push.T.test_reftable_fails_closed", "test_hooks_push.T.test_unreadable_files_fail_closed",
               "test_hostcli.PushTest.test_a_sha_is_refused_without_git"]
        base = snap(ids + ["m.C.keep", "m.C.table"], {}, kept={"m.C.table": "runs table DENIED"})
        lines = "\n".join(f"{i} -> m.C.keep  # merged" for i in ids + ["m.C.table"])
        found = run_check(base, snap(["m.C.keep"], {}), lines)
        self.assertEqual(len([f for f in found if f.startswith("refused:")]), len(ids) + 1, found)
        # Nothing merges into an R11 test either.
        found = run_check(snap(["m.C.a", "m.C.table"], {}, kept={"m.C.table": "x"}),
                          snap(["m.C.table"], {}, kept={"m.C.table": "x"}), "m.C.a -> m.C.table  # merged")
        self.assertTrue(any(f.startswith("refused:") for f in found), found)

    def test_ev4_table_tests_found_from_source(self):
        d = Path(tempfile.mkdtemp(prefix="ledger-unit-"))
        self.addCleanup(shutil.rmtree, d, True)
        (d / "test_hooks_x.py").write_text(textwrap.dedent("""\
            import unittest
            DENIED_PUSH = {"a": ["x"]}
            class Base(unittest.TestCase):
                def expected(self):
                    return list(DENIED_PUSH)
            class T(Base):
                def test_table(self):
                    for c in DENIED_PUSH:
                        pass
                def test_via_helper(self):
                    self.expected()
                def test_inline(self):
                    for c in ("a", "b", "c", "d", "e"):
                        pass
                def test_plain(self):
                    for c in ("a", "b"):
                        pass
                    payload = {"a": self, "b": 1, "c": 2, "d": 3, "e": 4}  # not a table: not all literal
                def cases(self):
                    return [(1, {}), (2, {}), (3, {}), (4, {}), (5, {})]
                def test_cases(self):
                    for c in self.cases():
                        pass
            class U(T):
                pass
        """))
        (d / "test_other.py").write_text("DENIED = []\nclass V:\n    def test_v(self):\n        DENIED\n")
        defs = {f"test_hooks_x.{c}.{m}": f"test_hooks_x.py::T.{m}" for c in ("T", "U")
                for m in ("test_table", "test_via_helper", "test_inline", "test_plain", "test_cases")}
        defs["test_other.V.test_v"] = "test_other.py::V.test_v"
        kept = sl.table_tests(d, defs)
        self.assertEqual(sorted(kept), [f"test_hooks_x.{c}.{m}" for c in ("T", "U")
                                        for m in ("test_cases", "test_inline", "test_table", "test_via_helper")])
        self.assertEqual(kept["test_hooks_x.U.test_via_helper"], "calls expected, which reads DENIED_PUSH")

    def test_ev5_normaliser_seconds_and_short_ids(self):
        n = sl.Normaliser()
        self.assertEqual(n.value({"total_seconds": 0.0, "budget_seconds": 120, "seconds": 1.5}),
                         "{'budget_seconds': 120, 'seconds': <secs>, 'total_seconds': <secs>}")
        self.assertEqual(n.text("{'total_seconds': 0.0, \"seconds\": 12.25}"),
                         "{'total_seconds': <secs>, \"seconds\": <secs>}")
        # Decimal numbers stay; ids in git's and yanf's commit contexts don't.
        self.assertEqual(n.text("issue 1234567, port 20261203, 155366552150 items"),
                         "issue 1234567, port 20261203, 155366552150 items")
        self.assertEqual(n.text("[main 8659238] x\n 1234567..8659238 \nlocal commit 155366552150 that"),
                         "[main <sha>] x\n <sha>..<sha> \nlocal commit <sha> that")
        self.assertEqual(n.text("no longer at 155366552150, the verified"), "no longer at <sha>, the verified")

    def test_ev5_ordering_asserts_record_the_bound_not_the_measurement(self):
        class T(unittest.TestCase):
            def test_x(self):
                self.assertGreater(len("| `test` | pass | 0.12s |"), 3)
                self.assertLessEqual(2, 3, "msg")

        rec = sl.Recorder(N, Path(__file__).parent)
        with rec.installed():
            unittest.TestSuite([T("test_x")]).run(unittest.TestResult())
        entries = {e[:2] for c in rec.ledger().cases.values() for e in c.entries}
        self.assertEqual(entries, {("assertGreater", "(<n>, 3)"), ("assertLessEqual", "(<n>, 3, 'msg')")})


class SecondReviewTest(unittest.TestCase):
    """Holes the second review found."""

    def test_ev6_ordering_asserts_keep_collections_literal(self):
        class T(unittest.TestCase):
            def test_x(self):
                refs = {"refs/heads/main": 1}
                self.assertLessEqual(set(refs), {"refs/heads/main", "refs/heads/b"})
                self.assertGreater(2.5, 1)
                self.assertGreaterEqual(True, False)

        rec = sl.Recorder(N, Path(__file__).parent)
        with rec.installed():
            unittest.TestSuite([T("test_x")]).run(unittest.TestResult())
        entries = {e[:2] for c in rec.ledger().cases.values() for e in c.entries}
        self.assertEqual(entries, {("assertLessEqual", "({'refs/heads/main'}, {'refs/heads/b', 'refs/heads/main'})"),
                                   ("assertGreater", "(<n>, 1)"), ("assertGreaterEqual", "(True, False)")})
        # So emptying the measured set is a loss.
        t = "test_hostcli.PushTest.test_a_mirror_remote_cannot_turn_the_push_into_a_mirror"
        kept = entry("assertLessEqual", {"refs/heads/main"}, {"refs/heads/main", "refs/heads/b"})
        emptied = entry("assertLessEqual", set(), {"refs/heads/main", "refs/heads/b"})
        found = run_check(snap([t], {(t, ()): case([kept])}), snap([t], {(t, ()): case([emptied])}))
        self.assertEqual(len(found), 1)
        self.assertIn("assertLessEqual({'refs/heads/main'}", found[0])

    def test_r11_follows_the_defining_class_into_subclasses(self):
        nb = "test_hooks_push.NoBaseBranchTest.test_push_check_error_denies_git_commands_only"
        defs = {nb: "test_hooks_push.py::FailClosedTest.test_push_check_error_denies_git_commands_only"}
        base = snap([nb, "m.C.keep"], {}, defs=defs)
        found = run_check(base, snap(["m.C.keep"], {}), f"{nb} -> m.C.keep  # merged")
        self.assertEqual([f for f in found if f.startswith("refused:")],
                         [f"refused: m.txt:1: source {nb} is kept explicit by R11 (defined as "
                          "test_hooks_push.FailClosedTest.test_push_check_error_denies_git_commands_only, "
                          "which matches *.FailClosedTest.*); it can't be removed or merged"])

    def test_caller_drop_comment_names_a_real_caller(self):
        t = "test_hooks_push.AllowListTest.test_allowed"
        same = [entry("assertEqual", ("allow", ""), ("allow", ""))]

        def build(agents):
            return snap([t], {(t, P(command="git status")): case(same, agents=agents),
                              (t, P(command="git log")): case(same, agents=[None, IMPL])})

        base, cur = build([None, IMPL]), build([None])
        for name in ("IMPL", IMPL):
            with self.subTest(name=name):
                self.assertEqual(run_check(base, cur, f"{t} [*] -> {t} [*]  # caller-drop {name}: allow-list"), [])
        for name in ("PM", "BOB", "None"):
            with self.subTest(name=name):
                found = run_check(base, cur, f"{t} [*] -> {t} [*]  # caller-drop {name}: allow-list")
                self.assertTrue(any(f.startswith("refused:") and f"caller-drop {name}" in f for f in found), found)
                self.assertTrue(any("no longer runs" in f for f in found), found)


class VersionTest(unittest.TestCase):
    """T-035: a release bump changes `yanf --version`'s output, and that alone isn't a finding."""

    T = "test_lifecycle.ContractTest.test_bin_entry_point"
    SRC = ("test_lifecycle.py::ContractTest.test_bin_entry_point", "self.assertIn('yanf', p.stdout)")

    def version_entry(self, args):
        return ("assertIn", args, *self.SRC)

    def stored(self, *entries):
        """A snapshot as `check` reads it from disk: through the ledger's text form."""
        s = snap([self.T], {(self.T, ()): case(entries)})
        s.ledger = sl.Ledger.loads(s.ledger.dumps())
        return s

    def test_versions_normalise_to_the_same_text(self):
        n = sl.Normaliser("/work/repo", "/tmp", ["2026-12-03"])
        self.assertEqual(n.text("yanf 0.2.0\n"), "yanf <version>\n")
        self.assertEqual(n.text("yanf 9.9.9\n"), n.text("yanf 0.2.0\n"))
        self.assertEqual(n.call(("yanf", "yanf 0.2.0\n"), {}), n.call(("yanf", "yanf 9.9.9\n"), {}))
        self.assertEqual(n.call(("yanf", "yanf 0.3.0\n"), {}), "('yanf', 'yanf <version>\\n')")
        self.assertEqual(sl.normalise_version("('yanf', 'yanf 0.2.0\\n')"), "('yanf', 'yanf <version>\\n')")

    def test_other_version_like_numbers_stay(self):
        n = sl.Normaliser("/work/repo", "/tmp", ["2026-12-03"])
        for text in ("Python 3.11.4", "python 3.11", "# base x python 3.13.0", "requires Python 3.11+",
                     "yanf 3.11", "yanf 0.2.0.1", "yanf 0.2.0rc1", "plugins/yanf 0.2.0", "my-yanf 1.2.3",
                     "yanf-sdlc 0.2.0", "version 0.2.0", "yanf v0.2.0", "yanfx 0.2.0"):
            with self.subTest(text=text):
                self.assertEqual(n.text(text), text)
                self.assertEqual(sl.normalise_version(text), text)
        self.assertEqual(n.text("yanf " + "a" * 40), "yanf <sha>")
        self.assertEqual(n.text("[main 8659238] yanf 0.2.0"), "[main <sha>] yanf <version>")

    def test_a_release_bump_is_not_a_finding(self):
        # The baseline was stored before this rule, with the version as it was then.
        base = self.stored(self.version_entry("('yanf', 'yanf 0.2.0\\n')"))
        cur = self.stored(entry("assertIn", "yanf", "yanf 0.3.0\n", loc=self.SRC[0], src=self.SRC[1]))
        self.assertEqual(run_check(base, cur), [])
        self.assertEqual(run_check(base, self.stored(self.version_entry("('yanf', 'yanf 9.9.9\\n')"))), [])

    def test_a_changed_version_assert_is_still_a_finding(self):
        base = self.stored(self.version_entry("('yanf', 'yanf 0.2.0\\n')"),
                           ("assertEqual", "(0, 0)", self.SRC[0], "self.assertEqual(p.returncode, 0)"))
        dropped = self.stored(("assertEqual", "(0, 0)", self.SRC[0], "self.assertEqual(p.returncode, 0)"))
        self.assertEqual(run_check(base, dropped),
                         [f"rule 2: {self.T} []: assertIn('yanf', 'yanf <version>\\n') is no longer seen"])
        for args in ("('', 'yanf 0.3.0\\n')", "('yanf', 'yanf\\n')", "('yanf', '')"):
            with self.subTest(args=args):
                changed = self.stored(self.version_entry(args),
                                      ("assertEqual", "(0, 0)", self.SRC[0], "self.assertEqual(p.returncode, 0)"))
                self.assertEqual(run_check(base, changed),
                                 [f"rule 2: {self.T} []: assertIn('yanf', 'yanf <version>\\n') is no longer seen"])


if __name__ == "__main__":
    unittest.main()
