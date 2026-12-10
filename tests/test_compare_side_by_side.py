"""T-130: side_by_side.py puts two `claude plugin eval` result documents side by side.

The script is loaded from its file and run in-process: no subprocess, no model.
"""

import ast
import contextlib
import copy
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path

import helpers  # noqa: F401  (installs the subprocess guard)
from helpers import subprocesses_started

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "plugins" / "yanf-sdlc" / "skills" / "compare" / "side_by_side.py"
SAMPLE = ROOT / "tests" / "data" / "eval" / "aggregate-result-sample.json"
BANNED = ("winner", "better", "recommend")


def load_script():
    spec = importlib.util.spec_from_file_location("side_by_side", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def sample():
    return json.loads(SAMPLE.read_text())


def strict_json(text):
    """Parse as JSON proper: a NaN or Infinity token (which Python's json accepts) fails."""
    def refuse(token):
        raise AssertionError(f"not strict JSON: {token}")
    return json.loads(text, parse_constant=refuse)


def set_grader(doc, case, run, grader, passed, explanation=None):
    for g in doc["cases"][case]["arms"]["with"][run]["graders"]:
        if g["name"] == grader:
            g["passed"] = passed
            if explanation is not None:
                g["explanation"] = explanation
            return
    raise KeyError(grader)


def three_cases(doc):
    """The sample widened to three cases of three runs each (the suite's defaults)."""
    case = doc["cases"][0]
    case["arms"]["with"] = [copy.deepcopy(case["arms"]["with"][0]) for _ in range(3)]
    names = ("define-textkit", "define-ledger", "define-third")
    doc["cases"] = [dict(copy.deepcopy(case), name=name) for name in names]
    return doc


class SideBySideTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sbs = load_script()

    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def run_script(self, a, b, *extra, labels=("main", "branch")):
        """Write both documents, run main() in-process; return (exit code, stdout, stderr)."""
        paths = []
        for name, doc in (("a.json", a), ("b.json", b)):
            path = self.tmp / name
            path.write_text(doc if isinstance(doc, str) else json.dumps(doc))
            paths.append(str(path))
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = self.sbs.main([*paths, "--label-a", labels[0], "--label-b", labels[1], *extra])
        self.assertEqual(subprocesses_started(), 0)
        return code, out.getvalue(), err.getvalue()

    def data(self, a, b):
        code, out, err = self.run_script(a, b, "--json")
        self.assertEqual(code, 0, err)
        doc = strict_json(out)
        self.assertEqual(sorted(doc), ["data", "errors", "next", "ok"])
        self.assertTrue(doc["ok"])
        return doc["data"]

    # -- the numbers ---------------------------------------------------------------------------

    def test_sample_against_a_changed_copy(self):
        a, b = sample(), sample()
        set_grader(b, 0, 0, "in-review", False)
        set_grader(b, 0, 0, "validated", False)
        b["cases"][0]["aggregates"]["score"] = 9 / 11
        data = self.data(a, b)
        (case,) = data["cases"]
        self.assertEqual(case["name"], "define-textkit")
        self.assertEqual(case["score"]["a"], 1)
        self.assertAlmostEqual(case["score"]["b"], 9 / 11)
        self.assertAlmostEqual(case["score"]["diff"], 9 / 11 - 1)  # b - a
        rates = {g["name"]: (g["a"], g["b"]) for g in case["graders"]}
        self.assertEqual(len(rates), 11)
        one, none = {"passed": 1, "runs": 1}, {"passed": 0, "runs": 1}
        for name, pair in rates.items():
            expected = (one, none) if name in ("in-review", "validated") else (one, one)
            self.assertEqual(pair, expected, name)
        totals = data["totals"]
        self.assertEqual(totals["meanScore"]["a"], 1)
        self.assertAlmostEqual(totals["meanScore"]["b"], 9 / 11)
        self.assertEqual((totals["aHigher"], totals["bHigher"], totals["ties"]), (1, 0, 0))
        self.assertEqual(data["warnings"], [])
        # The sample's case is configured for 3 runs and was run once: the header counts the runs present.
        self.assertEqual(data["sides"]["a"]["runsPerCase"], [1])

        code, md, _ = self.run_script(a, b)
        self.assertEqual(code, 0)
        self.assertIn("| define-textkit | 1.000 | 0.818 | -0.182 |", md)
        self.assertIn("| define-textkit | in-review | 1/1 | 0/1 |", md)
        self.assertIn("| define-textkit | skill-fired | 1/1 | 1/1 |", md)
        self.assertIn("main", md)
        self.assertIn("branch", md)
        self.assertIn("2.1.340", md)
        self.assertIn("0.68", md)  # costUsd 0.6788126
        self.assertIn("128", md)  # durationSeconds

    def test_three_cases_three_runs(self):
        a, b = three_cases(sample()), three_cases(sample())
        # textkit: a loses in-review in 1 of 3 runs; ledger: b loses validated in 2 of 3; third: equal.
        set_grader(a, 0, 1, "in-review", False)
        a["cases"][0]["aggregates"]["score"] = (1 + 10 / 11 + 1) / 3
        set_grader(b, 1, 0, "validated", False)
        set_grader(b, 1, 2, "validated", False)
        b["cases"][1]["aggregates"]["score"] = (10 / 11 + 1 + 10 / 11) / 3
        data = self.data(a, b)
        self.assertEqual([c["name"] for c in data["cases"]], ["define-textkit", "define-ledger", "define-third"])
        diffs = [c["score"]["diff"] for c in data["cases"]]
        self.assertAlmostEqual(diffs[0], 1 - (32 / 11) / 3)
        self.assertAlmostEqual(diffs[1], (31 / 11) / 3 - 1)
        self.assertEqual(diffs[2], 0)
        totals = data["totals"]
        self.assertEqual((totals["aHigher"], totals["bHigher"], totals["ties"]), (1, 1, 1))
        self.assertAlmostEqual(totals["meanScore"]["a"], ((32 / 11) / 3 + 2) / 3)
        self.assertAlmostEqual(totals["meanScore"]["b"], ((31 / 11) / 3 + 2) / 3)
        graders = {(c["name"], g["name"]): (g["a"], g["b"]) for c in data["cases"] for g in c["graders"]}
        self.assertEqual(graders["define-textkit", "in-review"], ({"passed": 2, "runs": 3}, {"passed": 3, "runs": 3}))
        self.assertEqual(graders["define-ledger", "validated"], ({"passed": 3, "runs": 3}, {"passed": 1, "runs": 3}))
        self.assertEqual(graders["define-third", "validated"], ({"passed": 3, "runs": 3}, {"passed": 3, "runs": 3}))
        self.assertEqual(data["sides"]["a"]["runsPerCase"], [3])
        _, md, _ = self.run_script(a, b)
        self.assertIn("| define-ledger | validated | 3/3 | 1/3 |", md)
        self.assertIn("a higher: 1", md)
        self.assertIn("b higher: 1", md)
        self.assertIn("ties: 1", md)

    def test_means_cover_only_the_cases_both_sides_scored(self):
        a, b = three_cases(sample()), three_cases(sample())
        a["cases"][0]["aggregates"]["score"] = 0.5
        a["cases"][1]["aggregates"]["score"] = 0.25
        b["cases"][1]["aggregates"]["score"] = None  # b has no score for define-ledger
        del b["cases"][2]["aggregates"]  # nor for define-third
        a["cases"][2]["aggregates"]["score"] = 0.75
        data = self.data(a, b)
        totals = data["totals"]
        # Only define-textkit is scored on both sides: a's 0.25 and 0.75 are in neither mean.
        self.assertEqual(totals["meanScore"], {"a": 0.5, "b": 1})
        self.assertEqual((totals["comparedCases"], totals["notCompared"]), (1, 2))
        self.assertEqual((totals["aHigher"], totals["bHigher"], totals["ties"]), (0, 1, 0))
        self.assertEqual(data["cases"][1]["score"], {"a": 0.25, "b": None, "diff": None})
        _, md, _ = self.run_script(a, b)
        self.assertIn("| define-ledger | 0.250 | n/a | n/a |", md)
        self.assertIn("Mean case score over the 1 case(s) scored on both sides: a 0.500, b 1.000.", md)
        self.assertIn("not compared: 2 (left out of both means)", md)
        # With every case scored on both sides, nothing is said to be left out.
        _, md, _ = self.run_script(three_cases(sample()), three_cases(sample()))
        self.assertIn("Mean case score over the 3 case(s) scored on both sides: a 1.000, b 1.000.", md)
        self.assertNotIn("left out", md)

    # -- same suite or refuse ------------------------------------------------------------------

    def test_a_different_suite_is_refused_naming_the_difference(self):
        def extra_case(b):
            b["cases"].append(dict(copy.deepcopy(b["cases"][0]), name="define-extra"))

        def missing_case(b):
            b["cases"] = []

        def renamed_grader(b):
            b["cases"][0]["graders"][5]["name"] = "in-review-2"
            b["cases"][0]["arms"]["with"][0]["graders"][5]["name"] = "in-review-2"

        def changed_pattern(b):
            b["cases"][0]["graders"][5]["config"]["pattern"] = "status: approved"

        def schema(b):
            b["schemaVersion"] = 2

        def null_config_key(b):  # null in b, missing in a: a different definition
            b["cases"][0]["graders"][5]["config"]["multiline"] = None

        def schema_true(b):
            b["schemaVersion"] = True

        def schema_float(b):
            b["schemaVersion"] = 1.0

        rows = (
            (extra_case, ("define-extra", "only in b")),
            (missing_case, ("define-textkit", "only in a")),
            (renamed_grader, ("define-textkit", "in-review", "only in a")),
            (changed_pattern, ("define-textkit", "in-review", "pattern")),
            (null_config_key, ("define-textkit", "in-review", "`config.multiline` differs")),
            (schema, ("schemaVersion",)),
            (schema_true, ("schemaVersion", "True")),
            (schema_float, ("schemaVersion", "1.0")),
        )
        for change, words in rows:
            for flag in ((), ("--json",)):
                with self.subTest(change=change.__name__, json=bool(flag)):
                    b = sample()
                    change(b)
                    code, out, err = self.run_script(sample(), b, *flag)
                    self.assertEqual(code, 1)
                    message = json.loads(out)["errors"][0] if flag else err
                    if flag:
                        self.assertFalse(json.loads(out)["ok"])
                    else:
                        self.assertEqual(out, "")
                    for word in words:
                        self.assertIn(word, message)
                    self.assertNotIn("status: approved", message)
                    self.assertNotIn("Traceback", err)

    def test_a_definition_field_null_on_one_side_and_missing_on_the_other_is_a_difference(self):
        for field in ("weight", "config"):
            with self.subTest(field=field):
                a, b = sample(), sample()
                del a["cases"][0]["graders"][5][field]
                b["cases"][0]["graders"][5][field] = None
                code, out, err = self.run_script(a, b)
                self.assertEqual((code, out), (1, ""))
                self.assertIn(f"grader 'in-review': `{field}` differs", err)

    def test_a_duplicate_grader_name_in_a_case_is_refused(self):
        for flag in ((), ("--json",)):
            with self.subTest(json=bool(flag)):
                a, b = sample(), sample()
                for doc in (a, b):
                    doc["cases"][0]["graders"].append(copy.deepcopy(doc["cases"][0]["graders"][5]))
                code, out, err = self.run_script(a, b, *flag)
                self.assertEqual(code, 1)
                message = strict_json(out)["errors"][0] if flag else err
                for word in ("a.json", "define-textkit", "'in-review'", "more than once"):
                    self.assertIn(word, message)

    def test_a_non_finite_weight_is_refused_as_invalid_not_as_a_difference(self):
        doc = sample()
        doc["cases"][0]["graders"][5]["weight"] = "@weight@"
        for token in ("NaN", "Infinity", "1e999"):
            for flag in ((), ("--json",)):
                with self.subTest(token=token, json=bool(flag)):
                    bad = json.dumps(doc).replace('"@weight@"', token)  # the same on both sides
                    code, out, err = self.run_script(bad, bad, *flag)
                    self.assertEqual(code, 1)
                    message = strict_json(out)["errors"][0] if flag else err
                    self.assertIn("a.json", message)
                    self.assertIn("cases[0].graders[5].weight` is not a finite number", message)
                    self.assertNotIn("differs", message)

    def refused(self, a, b, *words, code=1):
        """Both modes exit `code`, print no report and no traceback, and name every word."""
        for flag in ((), ("--json",)):
            with self.subTest(words=words, json=bool(flag)):
                got, out, err = self.run_script(a, b, *flag)
                self.assertEqual(got, code)
                if flag:
                    doc = strict_json(out)
                    self.assertEqual((doc["ok"], doc["data"], doc["next"]), (False, None, []))
                    message = doc["errors"][0]
                else:
                    self.assertEqual(out, "")
                    message = err
                for word in words:
                    self.assertIn(word, message)
                self.assertNotIn("Traceback", err)

    def test_a_lone_surrogate_in_a_printed_string_is_refused_naming_the_field(self):
        # JSON.stringify writes a surrogate pair split by truncation as one of these escapes; it can't be printed.
        def case_name(b):
            b["cases"][0]["name"] = "define-@@"

        def run_error(b):
            b["cases"][0]["arms"]["with"][0]["error"] = "timed out @@"

        def claude_version(b):
            b["claudeVersion"] = "2.1.@@"

        def grader_name(b):
            b["cases"][0]["graders"][5]["name"] = "in-@@"

        def run_grader_name(b):
            b["cases"][0]["arms"]["with"][0]["graders"][5]["name"] = "in-@@"

        def partial_reason(b):
            b["partialReason"] = "@@"

        def model(b):
            b["suite"]["judgeModel"] = "@@"

        rows = ((case_name, "cases[0].name"), (run_error, "cases[0].arms.with[0].error"),
                (claude_version, "claudeVersion"), (grader_name, "cases[0].graders[5].name"),
                (run_grader_name, "cases[0].arms.with[0].graders[5].name"), (partial_reason, "partialReason"),
                (model, "suite.judgeModel"))
        for change, field in rows:
            for escape in ("\\ud800", "\\udfff"):
                with self.subTest(change=change.__name__, escape=escape):
                    bad = sample()
                    change(bad)
                    text = json.dumps(bad).replace("@@", escape)
                    self.assertIn(escape, text)
                    self.refused(text, text, "a.json", f"`{field}`", "lone surrogate")
        # A whole pair is a character and prints; a lone surrogate in a field the script never prints is ignored.
        good = sample()
        good["cases"][0]["name"] = "define-\U0001f600"
        good["cases"][0]["arms"]["with"][0]["graders"][0]["explanation"] = "cut @@"
        text = json.dumps(good).replace("@@", "\\ud83d")
        code, md, _ = self.run_script(text, text)
        self.assertEqual(code, 0)
        self.assertIn("define-\U0001f600", md)
        md.encode("utf-8")

    def test_a_label_that_is_not_text_is_a_usage_error(self):
        # An argument with bytes that aren't UTF-8 reaches Python as lone surrogates.
        for flag in ((), ("--json",)):
            with self.subTest(json=bool(flag)):
                code, out, err = self.run_script(sample(), sample(), *flag, labels=("main", "br\udcff"))
                self.assertEqual(code, 2)
                message = strict_json(out)["errors"][0] if flag else err
                self.assertIn("--label-b", message)

    def test_a_stdout_that_cannot_encode_the_report_is_exit_2_not_a_traceback(self):
        doc = sample()
        doc["cases"][0]["name"] = "define-é"
        path = self.tmp / "a.json"
        path.write_text(json.dumps(doc))
        raw, err = io.BytesIO(), io.StringIO()
        ascii_out = io.TextIOWrapper(raw, encoding="ascii")
        with contextlib.redirect_stdout(ascii_out), contextlib.redirect_stderr(err):
            code = self.sbs.main([str(path), str(path), "--label-a", "x", "--label-b", "y"])
            ascii_out.flush()
        self.assertEqual((code, raw.getvalue()), (2, b""))
        self.assertIn("ascii", err.getvalue())
        self.assertIn("--json", err.getvalue())

    def test_a_duplicate_grader_name_in_one_run_is_refused(self):
        a = sample()
        results = a["cases"][0]["arms"]["with"][0]["graders"]
        results.append(dict(copy.deepcopy(results[5]), passed=False))  # contradicts the first `in-review`
        self.refused(a, sample(), "a.json", "define-textkit", "run 1", "'in-review'", "more than once")

    def test_a_grader_with_no_name_is_refused(self):
        def missing(grader):
            del grader["name"]

        def null(grader):
            grader["name"] = None

        for change in (missing, null):
            with self.subTest(change=change.__name__):
                b = sample()
                change(b["cases"][0]["graders"][5])
                self.refused(sample(), b, "b.json", "`cases[0].graders[5].name` is missing or null")
                b = sample()
                change(b["cases"][0]["arms"]["with"][0]["graders"][5])
                self.refused(sample(), b, "b.json", "`cases[0].arms.with[0].graders[5].name` is missing or null")

    def test_partial_and_the_run_flags_are_true_or_false(self):
        def partial(b, value):
            b["partial"] = value

        def skipped(b, value):
            b["cases"][0]["arms"]["with"][0]["skippedPaidGraders"] = value

        def aborted(b, value):
            b["cases"][0]["arms"]["with"][0]["aborted"] = value

        rows = ((partial, "partial"), (skipped, "cases[0].arms.with[0].skippedPaidGraders"),
                (aborted, "cases[0].arms.with[0].aborted"))
        for change, field in rows:
            for value in ("false", 1, 0, []):
                with self.subTest(change=change.__name__, value=value):
                    b = sample()
                    change(b, value)
                    self.refused(sample(), b, "b.json", f"`{field}` is not true or false")
            for value in (False, None):  # null reads as absent: not partial, not flagged
                b = sample()
                change(b, value)
                data = self.data(sample(), b)
                self.assertEqual((data["sides"]["b"]["partial"], data["flags"]["b"]), (False, []))

    def test_a_run_error_that_is_not_a_string_is_marked_without_its_text(self):
        b = sample()
        b["cases"][0]["arms"]["with"][0]["error"] = "@error@"
        for token in ('{"code": 3}', "[[1]]", "1" + "0" * 4000, "true", "NaN"):
            with self.subTest(token=token[:12]):
                text = json.dumps(b).replace('"@error@"', token)
                for flag in ((), ("--json",)):
                    code, out, err = self.run_script(sample(), text, *flag)
                    self.assertEqual((code, err), (0, ""))
                (flag,) = self.data(sample(), text)["flags"]["b"]
                self.assertEqual(flag, {"case": "define-textkit", "run": 1, "kind": "error", "detail": None})

    def test_the_same_nan_in_a_config_on_both_sides_is_not_a_difference(self):
        # json.loads returns one shared NaN object, so the two configs are equal; the value is never printed.
        doc = sample()
        doc["cases"][0]["graders"][5]["config"]["threshold"] = "@nan@"
        text = json.dumps(doc).replace('"@nan@"', "NaN")
        code, out, _ = self.run_script(text, text, "--json")
        self.assertEqual(code, 0)
        self.assertTrue(strict_json(out)["ok"])
        self.refused(text, sample(), "`config.threshold` differs")

    def test_help_with_json_prints_the_result_shape(self):
        for argv in (["--help", "--json"], ["--json", "-h"], ["a.json", "b.json", "--json", "--help"]):
            with self.subTest(argv=argv):
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = self.sbs.main(argv)
                self.assertEqual((code, err.getvalue()), (0, ""))
                doc = strict_json(out.getvalue())
                self.assertEqual(sorted(doc), ["data", "errors", "next", "ok"])
                self.assertEqual((doc["ok"], doc["errors"], doc["next"]), (True, [], []))
                self.assertEqual(sorted(doc["data"]), ["help"])
                self.assertIn("--label-a", doc["data"]["help"])

    def test_json_given_a_value_is_a_usage_error_in_the_result_shape(self):
        a = self.tmp / "a.json"
        a.write_text(json.dumps(sample()))
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = self.sbs.main([str(a), str(a), "--label-a", "x", "--label-b", "y", "--json=1"])
        self.assertEqual(code, 2)
        doc = strict_json(out.getvalue())
        self.assertEqual(sorted(doc), ["data", "errors", "next", "ok"])
        self.assertEqual((doc["ok"], doc["data"], doc["next"]), (False, None, []))
        self.assertIn("--json", doc["errors"][0])

    def test_not_a_result_document_exits_1(self):
        for text in ("not json", "[]", '{"schemaVersion": 1}', '{"schemaVersion": 1, "cases": [3]}'):
            with self.subTest(text=text):
                code, out, err = self.run_script(sample(), text)
                self.assertEqual((code, out), (1, ""))
                self.assertIn("b.json", err)

    def test_a_field_of_the_wrong_type_is_refused_naming_it(self):
        def arms_list(b):
            b["cases"][0]["arms"] = [1]

        def runs_object(b):
            b["cases"][0]["arms"]["with"] = {"0": {}}

        def run_number(b):
            b["cases"][0]["arms"]["with"] = [1]

        def aggregates_list(b):
            b["cases"][0]["aggregates"] = [1]

        def score_string(b):
            b["cases"][0]["aggregates"]["score"] = "0.5"

        def score_true(b):
            b["cases"][0]["aggregates"]["score"] = True

        def case_graders_number(b):
            b["cases"][0]["graders"] = 5

        def run_graders_number(b):
            b["cases"][0]["arms"]["with"][0]["graders"] = 5

        def grader_name_list(b):
            b["cases"][0]["graders"][0]["name"] = ["skill-fired"]

        def run_grader_name_list(b):
            b["cases"][0]["arms"]["with"][0]["graders"][0]["name"] = ["skill-fired"]

        def cost_string(b):
            b["costUsd"] = "abc"

        def duration_string(b):
            b["durationSeconds"] = "abc"

        def version_number(b):
            b["claudeVersion"] = 2.1

        def reason_list(b):
            b["partialReason"] = ["cost"]

        rows = (
            (arms_list, "arms"), (runs_object, "arms.with"), (run_number, "arms.with[0]"),
            (aggregates_list, "aggregates"), (score_string, "aggregates.score"), (score_true, "aggregates.score"),
            (case_graders_number, "graders"), (run_graders_number, "arms.with[0].graders"),
            (grader_name_list, "graders[0].name"), (run_grader_name_list, "arms.with[0].graders[0].name"),
            (cost_string, "costUsd"), (duration_string, "durationSeconds"), (version_number, "claudeVersion"),
            (reason_list, "partialReason"),
        )
        for change, field in rows:
            for flag in ((), ("--json",)):
                for bad_side in "ab":
                    with self.subTest(change=change.__name__, json=bool(flag), side=bad_side):
                        bad = sample()
                        change(bad)
                        pair = (bad, sample()) if bad_side == "a" else (sample(), bad)
                        code, out, err = self.run_script(*pair, *flag)
                        self.assertEqual(code, 1)
                        if flag:
                            doc = json.loads(out)
                            self.assertEqual((doc["ok"], doc["data"], doc["next"]), (False, None, []))
                            message = doc["errors"][0]
                        else:
                            self.assertEqual(out, "")
                            message = err
                        self.assertIn(f"{bad_side}.json", message)
                        self.assertIn(f"{field}`", message)
                        self.assertNotIn("Traceback", err)

    def test_a_non_finite_number_is_refused(self):
        doc = sample()
        doc["cases"][0]["aggregates"]["score"] = "@score@"
        text = json.dumps(sample())
        for token in ("NaN", "Infinity", "-Infinity", "1e999", "1e200", "1" + "0" * 400):
            for flag in ((), ("--json",)):
                with self.subTest(token=token, json=bool(flag)):
                    bad = json.dumps(doc).replace('"@score@"', token)
                    code, out, err = self.run_script(sample(), bad, *flag)
                    self.assertEqual(code, 1)
                    message = strict_json(out)["errors"][0] if flag else err
                    self.assertIn("b.json", message)
                    self.assertIn("aggregates.score`", message)
        # In a field the script doesn't read, a non-finite number is ignored like any unknown field, and isn't printed.
        unread = text.replace('"schemaVersion": 1', '"schemaVersion": 1, "futureField": NaN')
        self.assertNotEqual(unread, text)
        code, out, _ = self.run_script(sample(), unread, "--json")
        self.assertEqual(code, 0)
        self.assertTrue(strict_json(out)["ok"])

    def test_a_duplicate_case_name_is_refused(self):
        for flag in ((), ("--json",)):
            with self.subTest(json=bool(flag)):
                a, b = sample(), sample()
                for doc in (a, b):
                    doc["cases"].append(copy.deepcopy(doc["cases"][0]))
                code, out, err = self.run_script(a, b, *flag)
                self.assertEqual(code, 1)
                message = json.loads(out)["errors"][0] if flag else err
                self.assertIn("a.json", message)
                self.assertIn("define-textkit", message)
                self.assertIn("more than once", message)

    def test_usage_errors_with_json_print_the_result_shape(self):
        a = self.tmp / "a.json"
        a.write_text(json.dumps(sample()))
        rows = (
            ([str(a), str(self.tmp / "missing.json"), "--label-a", "x", "--label-b", "y"], "missing.json"),
            ([str(a), str(a), "--label-a", "x"], "--label-b"),
            ([str(a)], "b"),
            ([str(a), str(a), "--label-a", "x", "--label-b", "y", "--verbose"], "--verbose"),
        )
        for argv, word in rows:
            for position in (0, len(argv)):
                with self.subTest(argv=argv[1:], position=position):
                    out, err = io.StringIO(), io.StringIO()
                    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                        code = self.sbs.main([*argv[:position], "--json", *argv[position:]])
                    self.assertEqual(code, 2)
                    doc = strict_json(out.getvalue())
                    self.assertEqual(sorted(doc), ["data", "errors", "next", "ok"])
                    self.assertEqual((doc["ok"], doc["data"], doc["next"]), (False, None, []))
                    self.assertIn(word, doc["errors"][0])

    def test_help_exits_0(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as raised:
            self.sbs.main(["--help"])
        self.assertEqual(raised.exception.code, 0)
        self.assertIn("--label-a", out.getvalue())

    def test_usage_errors_exit_2(self):
        a = self.tmp / "a.json"
        a.write_text(json.dumps(sample()))
        rows = (
            [str(a), str(self.tmp / "missing.json"), "--label-a", "x", "--label-b", "y"],
            [str(a), str(a), "--label-a", "x"],
            [str(a)],
            [str(a), str(a), "--label-a", "x", "--label-b", "y", "--verbose"],
        )
        for argv in rows:
            with self.subTest(argv=argv[1:]):
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = self.sbs.main(argv)
                self.assertEqual((code, out.getvalue()), (2, ""))
                self.assertTrue(err.getvalue().strip())

    def test_a_different_claude_version_or_model_warns_and_exits_0(self):
        b = sample()
        b["claudeVersion"] = "2.1.999"
        b["model"] = "model-y"
        a = dict(sample(), model="model-x")
        code, md, _ = self.run_script(a, b)
        self.assertEqual(code, 0)
        lines = md.splitlines()
        warned = [line for line in lines[:6] if line.startswith("> Warning:")]
        self.assertEqual(len(warned), 2, md)
        self.assertIn("2.1.340", warned[0])
        self.assertIn("2.1.999", warned[0])
        self.assertIn("model-x", warned[1])
        self.assertIn("model-y", warned[1])
        self.assertEqual(len(self.data(a, b)["warnings"]), 2)

    # -- marked, not hidden --------------------------------------------------------------------

    def test_a_partial_side_with_an_error_and_skipped_graders_is_reported_marked(self):
        a, b = three_cases(sample()), three_cases(sample())
        b["partial"] = True
        b["partialReason"] = "cost ceiling reached"
        runs = b["cases"][0]["arms"]["with"]
        runs[0]["error"] = "agent timed out"
        runs[0]["graders"] = []
        runs[1]["skippedPaidGraders"] = True
        runs[2]["aborted"] = True
        data = self.data(a, b)
        self.assertEqual(data["flags"]["a"], [])
        self.assertEqual(
            [(f["case"], f["run"], f["kind"]) for f in data["flags"]["b"]],
            [(None, None, "partial"), ("define-textkit", 1, "error"),
             ("define-textkit", 2, "skippedPaidGraders"), ("define-textkit", 3, "aborted")],
        )
        self.assertEqual(data["flags"]["b"][0]["detail"], "cost ceiling reached")
        self.assertEqual(data["flags"]["b"][1]["detail"], "agent timed out")
        # The errored run has no grader results: it counts as a run each grader did not pass, and is listed too.
        for grader in data["cases"][0]["graders"]:
            self.assertEqual((grader["a"], grader["b"]), ({"passed": 3, "runs": 3}, {"passed": 2, "runs": 3}))
        code, md, _ = self.run_script(a, b)
        self.assertEqual(code, 0)
        for text in ("partial: cost ceiling reached", "run 1: error: agent timed out",
                     "run 2: skippedPaidGraders", "run 3: aborted"):
            self.assertIn(text, md)
        self.assertIn("branch (partial)", md)

    def test_a_run_with_no_result_for_a_grader_counts_as_not_passed(self):
        a, b = three_cases(sample()), three_cases(sample())
        runs = b["cases"][0]["arms"]["with"]
        # Run 1: the judge erred, so `in-review` has no result. Run 2: no grader results at all. Run 3: unscored.
        runs[0]["graders"] = [g for g in runs[0]["graders"] if g["name"] != "in-review"]
        del runs[1]["graders"]
        for g in runs[2]["graders"]:
            if g["name"] == "in-review":
                g["scored"] = False
        data = self.data(a, b)
        rates = {g["name"]: (g["a"], g["b"]) for g in data["cases"][0]["graders"]}
        all_three = {"passed": 3, "runs": 3}
        self.assertEqual(rates["in-review"], (all_three, {"passed": 0, "runs": 3}))
        self.assertEqual(rates["validated"], (all_three, {"passed": 2, "runs": 3}))
        _, md, _ = self.run_script(a, b)
        self.assertIn("| define-textkit | in-review | 3/3 | 0/3 |", md)
        self.assertIn("| define-textkit | validated | 3/3 | 2/3 |", md)
        self.assertIn("## Grader pass rates (passed runs / runs)", md)

    def test_arms_without_is_ignored_and_said(self):
        a, b = sample(), sample()
        b["cases"][0]["arms"]["without"] = copy.deepcopy(b["cases"][0]["arms"]["with"])
        set_grader({"cases": [{"arms": {"with": b["cases"][0]["arms"]["without"]}}]}, 0, 0, "in-review", False)
        data = self.data(a, b)
        self.assertEqual(data["cases"][0]["graders"][5]["b"], {"passed": 1, "runs": 1})
        self.assertEqual(len(data["notes"]), 1)
        _, md, _ = self.run_script(a, b)
        self.assertIn("arms.without", md)

    # -- no recommendation ---------------------------------------------------------------------

    def test_no_recommendation_and_no_grader_explanation(self):
        a, b = sample(), sample()
        set_grader(b, 0, 0, "in-review", False, "The judge thinks side b is the better writer and the winner.")
        explanations = {g["explanation"] for doc in (a, b) for g in doc["cases"][0]["arms"]["with"][0]["graders"]}
        self.assertEqual(len(explanations), 10)  # the sample's nine distinct ones and the one above
        for flag in ((), ("--json",)):
            code, out, _ = self.run_script(a, b, *flag)
            self.assertEqual(code, 0)
            text = json.dumps(json.loads(out), ensure_ascii=False) if flag else out
            for word in BANNED:
                self.assertNotIn(word, out.lower())
            for explanation in explanations:
                self.assertNotIn(explanation, out)
                self.assertNotIn(explanation, text)
            self.assertNotIn("matched", out)
            self.assertNotIn("expected", out)

    def test_the_script_has_no_banned_word_in_a_string(self):
        tree = ast.parse(SCRIPT.read_text())
        strings = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)]
        docstrings = {ast.get_docstring(n, clean=False) for n in ast.walk(tree)
                      if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef))}
        for text in strings:
            if text in docstrings:
                continue
            for word in BANNED:
                self.assertNotIn(word, text.lower())

    # -- robustness ----------------------------------------------------------------------------

    def test_unknown_fields_are_ignored(self):
        a, b = sample(), sample()
        set_grader(b, 0, 0, "in-review", False)
        plain = self.data(a, b)
        for doc, tag in ((a, "x"), (b, "y")):
            doc["futureTopLevel"] = {"tag": tag}
            doc["suite"]["futureSuite"] = tag
            doc["cases"][0]["futureCase"] = [tag]
            doc["cases"][0]["graders"][0]["futureDefinition"] = tag
            doc["cases"][0]["arms"]["with"][0]["futureRun"] = tag
            doc["cases"][0]["arms"]["with"][0]["graders"][0]["futureResult"] = tag
            doc["cases"][0]["aggregates"]["futureAggregate"] = tag
        self.assertEqual(self.data(a, b), plain)

    def test_shipped_shape(self):
        source = SCRIPT.read_text()
        self.assertLess(len(source.splitlines()), 260)
        tree = ast.parse(source)
        imported = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        imported |= {(n.module or "").split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        self.assertLessEqual(imported, {"argparse", "json", "sys", "pathlib"})


if __name__ == "__main__":
    unittest.main()
