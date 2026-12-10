#!/usr/bin/env python3
"""Put two `claude plugin eval` result documents (aggregate-result.json) side by side.

    python3 side_by_side.py A.json B.json --label-a <text> --label-b <text> [--json]

Both files must come from the same suite (same cases, same grader definitions). The report
states numbers only. Exit codes: 0 report written; 1 different suites or not a result document; 2 usage.
With --json, stdout is always one {"ok", "data", "errors", "next"} object, for exit 1 and 2 as well.
"""

import argparse
import json
import sys
from pathlib import Path

# Field names of a result document, in one place. The per-run grader fields aren't
# documented; they come from tests/data/eval/aggregate-result-sample.json (Claude Code 2.1.340).
SCHEMA_VERSION, RUN_FLAGS = 1, ("error", "aborted", "skippedPaidGraders")
RUNS, IGNORED_ARM = ("arms", "with"), "without"  # cases[].arms.with[] holds the runs (--ablation none)
RUN_GRADERS, G_NAME, G_PASSED, G_SCORED = "graders", "name", "passed", "scored"
DEFINITION = ("type", "weight", "config")  # cases[].graders[]: what makes two graders the same
MODELS = {"model": "model", "judge model": "judgeModel"}  # top level or under `suite`, if recorded
# The type of every field the script reads: {…} an object, […] a list of, `object` any type. A `name` is required.
# Other fields are never looked at.
NUM, MODEL, MISSING = (int, float), dict.fromkeys(MODELS.values(), str), object()
GRADERS = [{G_NAME: str, "weight": NUM}]
NAMES = {dict: "an object", list: "a list", str: "a string", bool: "true or false",
         NUM: "a finite number below 1e100 in size"}
RUN = {RUN_GRADERS: GRADERS, "error": object, "aborted": bool, "skippedPaidGraders": bool}
SHAPE = {"costUsd": NUM, "durationSeconds": NUM, "claudeVersion": str, "partial": bool, "partialReason": str, **MODEL,
         "suite": MODEL, "cases": [{"name": str, "graders": GRADERS, "aggregates": {"score": NUM},
                                    RUNS[0]: {RUNS[1]: [RUN]}}]}


class Refuse(Exception):
    """Exit 1: not a result document, or the two files aren't the same suite."""


def usage(message):
    raise OSError(message)  # exit 2, as for a file that can't be read


def lone(text):
    """A string json.loads accepts and no encoder prints: half of a surrogate pair (the escape \\ud800)."""
    return isinstance(text, str) and any("\ud800" <= ch <= "\udfff" for ch in text)


def check(path, where, value, shape, absent_ok=True):
    """Refuse (naming it) a field of SHAPE that is present with the wrong type. NaN and Infinity aren't numbers."""
    kind = shape if shape in (str, bool, NUM, object) else type(shape)
    if value is None and absent_ok:
        return
    if value is None:
        raise Refuse(f"{path}: `{where}` is missing or null")
    if not isinstance(value, kind) or (isinstance(value, bool) and kind in (str, NUM)) or (
            kind is NUM and not abs(value) < 1e100):
        raise Refuse(f"{path}: `{where}` is not {NAMES[kind]}")
    if lone(value):
        raise Refuse(f"{path}: `{where}` has a lone surrogate (half a character), which can't be printed")
    for key, inner in shape.items() if kind is dict else ():
        check(path, f"{where}.{key}".lstrip("."), value.get(key), inner, absent_ok=key != G_NAME)
    for n, item in enumerate(value if kind is list else ()):
        check(path, f"{where}[{n}]", item, shape[0], absent_ok=False)


def unique(path, what, names):
    if len(set(names)) < len(names):
        raise Refuse(f"{path}: {what} {max(names, key=names.count)!r} appears more than once")


def load(path):
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except ValueError as e:
        raise Refuse(f"{path}: not JSON ({e})") from None
    cases, version = (doc.get("cases"), doc.get("schemaVersion")) if isinstance(doc, dict) else (None, None)
    if isinstance(doc, dict) and (type(version) is not int or version != SCHEMA_VERSION):  # not True, not 1.0
        raise Refuse(f"{path}: schemaVersion is {version!r}, this script reads {SCHEMA_VERSION}")
    if not isinstance(cases, list) or not all(isinstance(c, dict) and isinstance(c.get("name"), str) for c in cases):
        raise Refuse(f"{path}: not a result document (no `cases` list of named cases)")
    unique(path, "case", [c["name"] for c in cases])
    check(path, "", doc, SHAPE)
    for case in cases:
        unique(path, f"case {case['name']!r}: grader", [g[G_NAME] for g in case.get("graders") or []])
        for n, run in enumerate(runs(case), 1):  # two results for one grader in a run could contradict each other
            unique(path, f"case {case['name']!r} run {n}: grader", [g[G_NAME] for g in run.get(RUN_GRADERS) or []])
    return doc


def runs(case):
    return (case.get(RUNS[0]) or {}).get(RUNS[1]) or []


def definitions(case):
    return {g.get(G_NAME): g for g in case.get("graders") or []}


def same_suite(a, b):
    """Raise Refuse naming the first difference in cases or grader definitions."""
    cases_a, cases_b = ({c["name"]: c for c in doc["cases"]} for doc in (a, b))
    for name in list(cases_a) + list(cases_b):
        if name not in cases_a or name not in cases_b:
            raise Refuse(f"different suites: case {name!r} is only in {'a' if name in cases_a else 'b'}")
    for name, case in cases_a.items():
        defs_a, defs_b = definitions(case), definitions(cases_b[name])
        for grader in list(defs_a) + list(defs_b):
            if grader not in defs_a or grader not in defs_b:
                raise Refuse(f"different suites: case {name!r}: grader {grader!r} is only in "
                             + ("a" if grader in defs_a else "b"))
            for field in DEFINITION:  # a key that is null on one side and missing on the other is a difference
                va, vb = defs_a[grader].get(field, MISSING), defs_b[grader].get(field, MISSING)
                if va != vb:
                    if isinstance(va, dict) and isinstance(vb, dict):
                        keys = sorted(k for k in {*va, *vb} if va.get(k, MISSING) != vb.get(k, MISSING))
                        field += "." + keys[0] if keys else ""
                    raise Refuse(f"different suites: case {name!r}: grader {grader!r}: `{field}` differs")
    return cases_b


def recorded(doc, field):
    return doc.get(field, (doc.get("suite") or {}).get(field))


def side(doc, label):
    per_case = sorted({len(runs(c)) for c in doc["cases"]})  # the runs in the file, not the case's configured count
    return {"label": label, "claudeVersion": doc.get("claudeVersion"),
            **{field: recorded(doc, field) for field in MODELS.values()}, "runsPerCase": per_case,
            "costUsd": doc.get("costUsd"), "durationSeconds": doc.get("durationSeconds"),
            "partial": bool(doc.get("partial")), "partialReason": doc.get("partialReason")}


def flags(doc):
    """Everything that makes a side's numbers incomplete: partial, and runs that erred or were cut."""
    out = []
    if doc.get("partial"):
        out.append({"case": None, "run": None, "kind": "partial", "detail": doc.get("partialReason")})
    for case in doc["cases"]:
        for n, run in enumerate(runs(case), 1):
            for kind in RUN_FLAGS:
                if run.get(kind):
                    text = kind == "error" and isinstance(run[kind], str)  # another type is marked, not printed
                    detail = " ".join(run[kind].split())[:200] if text else None
                    out.append({"case": case["name"], "run": n, "kind": kind, "detail": detail})
    return out


def pass_rate(case, grader):
    """Runs this grader passed, over all the case's runs: a run with no scored result for it counts as not passed."""
    passed = [any(g.get(G_NAME) == grader and g.get(G_PASSED) is True and g.get(G_SCORED) is not False
                  for g in run.get(RUN_GRADERS) or []) for run in runs(case)]
    return {"passed": sum(passed), "runs": len(passed)}


def compare(a, b, label_a, label_b):
    cases_b = same_suite(a, b)
    warnings = [f"the sides ran with a different {name}: a {recorded(a, field)}, b {recorded(b, field)}"
                for name, field in {"Claude Code version": "claudeVersion", **MODELS}.items()
                if recorded(a, field) != recorded(b, field)]
    notes = [f"side {key} has runs under `arms.{IGNORED_ARM}`; they are not read" for key, doc in (("a", a), ("b", b))
             if any((c.get(RUNS[0]) or {}).get(IGNORED_ARM) for c in doc["cases"])]
    cases = []
    for case in a["cases"]:
        other = cases_b[case["name"]]
        sa, sb = ((c.get("aggregates") or {}).get("score") for c in (case, other))  # None: the case has no score
        diff = None if sa is None or sb is None else round(sb - sa, 9)
        graders = [{"name": g, "a": pass_rate(case, g), "b": pass_rate(other, g)} for g in definitions(case)]
        cases.append({"name": case["name"], "score": {"a": sa, "b": sb, "diff": diff},
                      "runs": {"a": len(runs(case)), "b": len(runs(other))}, "graders": graders})
    diffs = [c["score"]["diff"] for c in cases]
    both = [c["score"] for c in cases if c["score"]["diff"] is not None]  # so both means cover the same cases
    mean = {k: (sum(s[k] for s in both) / len(both) if both else None) for k in "ab"}
    totals = {"meanScore": mean, "comparedCases": len(both), "aHigher": sum(1 for d in diffs if d and d < 0),
              "bHigher": sum(1 for d in diffs if d and d > 0), "ties": diffs.count(0), "notCompared": diffs.count(None)}
    return {"sides": {"a": side(a, label_a), "b": side(b, label_b)}, "warnings": warnings, "notes": notes,
            "cases": cases, "totals": totals, "flags": {"a": flags(a), "b": flags(b)}}


def num(value, form="{:.3f}"):
    return "n/a" if value is None else form.format(value)


def row(*cells):
    return "| " + " | ".join(str(c).replace("|", "\\|").replace("\n", " ") for c in cells) + " |"


def render(data):
    a, b = data["sides"]["a"], data["sides"]["b"]
    title = [s["label"] + (" (partial)" if s["partial"] else "") for s in (a, b)]
    lines = [f"# Side by side: {title[0]} (a) and {title[1]} (b)", "", *(f"> Warning: {w}\n" for w in data["warnings"]),
             row("", "a", "b"), row("---", "---", "---"), row("label", *title)]
    lines += [row(name, *(s[field] or "not recorded" for s in (a, b)))
              for name, field in {"Claude Code": "claudeVersion", **MODELS}.items()]
    lines.append(row("runs per case", *(", ".join(map(str, s["runsPerCase"])) or "n/a" for s in (a, b))))
    for field, form in (("costUsd", "{:.2f}"), ("durationSeconds", "{:g}")):
        lines.append(row(field, num(a[field], form), num(b[field], form)))
    lines += ["", "## Case scores", "", row("case", "a", "b", "b - a"), row("---", "---", "---", "---")]
    lines += [row(c["name"], *(num(c["score"][k]) for k in "ab"), num(c["score"]["diff"], "{:+.3f}"))
              for c in data["cases"]]
    t = data["totals"]
    lines += ["", f"Mean case score over the {t['comparedCases']} case(s) scored on both sides: "
                  f"a {num(t['meanScore']['a'])}, b {num(t['meanScore']['b'])}. "
                  f"Cases with a higher: {t['aHigher']}, b higher: {t['bHigher']}, ties: {t['ties']}"
                  + (f", not compared: {t['notCompared']} (left out of both means)" if t["notCompared"] else "") + "."]
    lines += ["", "## Grader pass rates (passed runs / runs)", "",
              row("case", "grader", "a", "b"), row("---", "---", "---", "---")]
    lines += [row(c["name"], g["name"], *(f"{g[k]['passed']}/{g[k]['runs']}" for k in "ab"))
              for c in data["cases"] for g in c["graders"]]
    lines += ["", "## Incomplete or failed runs", ""]
    for key, s in (("a", a), ("b", b)):
        lines.append(f"- {key} ({s['label']}):" + ("" if data["flags"][key] else " none"))
        for f in data["flags"][key]:
            where = f"{f['case']} run {f['run']}: " if f["case"] else ""
            lines.append(f"  - {where}{f['kind']}" + (f": {f['detail']}" if f["detail"] else ""))
    lines += [""] + [f"Note: {n}." for n in data["notes"]]
    return "\n".join(lines).rstrip() + "\n"


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    as_json, code, data, errors = any(arg.split("=")[0] == "--json" for arg in argv), 0, None, []
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    parser.error = usage
    for key in "ab":
        parser.add_argument(key, help=f"side {key}'s aggregate-result.json")
        parser.add_argument(f"--label-{key}", required=True, help=f"side {key}'s name in the report")
    parser.add_argument("--json", action="store_true", help="print the report's data as JSON")
    try:
        if as_json and {"-h", "--help"} & set(argv):
            data = {"help": parser.format_help()}  # argparse would print it as text and exit
        else:
            args = parser.parse_args(argv)
            for key in "ab":
                if lone(getattr(args, f"label_{key}")):
                    usage(f"argument --label-{key}: not text (bytes that aren't UTF-8)")
            data = compare(load(args.a), load(args.b), args.label_a, args.label_b)
    except OSError as e:
        code, errors = 2, [str(e)]
    except Refuse as e:
        code, errors = 1, [str(e)]
    if as_json:
        print(json.dumps({"ok": not code, "data": data, "errors": errors, "next": []}, indent=2, allow_nan=False))
    elif code:
        print(f"side_by_side.py: {errors[0]}", file=sys.stderr)
    else:
        try:
            print(render(data), end="")
        except UnicodeEncodeError as e:  # e.g. an ASCII stdout and a case name with an accent; nothing was written
            print(f"side_by_side.py: stdout ({e.encoding}) can't print the report; use --json", file=sys.stderr)
            return 2
    return code


if __name__ == "__main__":
    sys.exit(main())
