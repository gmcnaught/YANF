#!/usr/bin/env python3
"""Put two `claude plugin eval` result documents (aggregate-result.json) side by side.

    python3 side_by_side.py A.json B.json --label-a <text> --label-b <text> [--json]

Both files must come from the same suite (same cases, same grader definitions). The report
states numbers only. Exit codes: 0 report written; 1 different suites or not a result document; 2 usage.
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


class Refuse(Exception):
    """Exit 1: not a result document, or the two files aren't the same suite."""


def load(path):
    try:
        doc = json.loads(Path(path).read_text())
    except ValueError as e:
        raise Refuse(f"{path}: not JSON ({e})") from None
    cases = doc.get("cases") if isinstance(doc, dict) else None
    if isinstance(doc, dict) and doc.get("schemaVersion") != SCHEMA_VERSION:
        raise Refuse(f"{path}: schemaVersion is {doc.get('schemaVersion')!r}, this script reads {SCHEMA_VERSION}")
    if not isinstance(cases, list) or not all(isinstance(c, dict) and isinstance(c.get("name"), str) for c in cases):
        raise Refuse(f"{path}: not a result document (no `cases` list of named cases)")
    return doc


def runs(case):
    return [r for r in (case.get(RUNS[0]) or {}).get(RUNS[1]) or [] if isinstance(r, dict)]


def definitions(case):
    return {g.get("name"): g for g in case.get("graders") or [] if isinstance(g, dict)}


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
            for field in DEFINITION:
                va, vb = defs_a[grader].get(field), defs_b[grader].get(field)
                if va != vb:
                    if isinstance(va, dict) and isinstance(vb, dict):
                        field += "." + next(k for k in sorted({*va, *vb}) if va.get(k) != vb.get(k))
                    raise Refuse(f"different suites: case {name!r}: grader {grader!r}: `{field}` differs")
    return cases_b


def recorded(doc, field):
    suite = doc.get("suite")
    return doc.get(field, suite.get(field) if isinstance(suite, dict) else None)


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
                    detail = " ".join(str(run[kind]).split())[:200] if kind == "error" else None
                    out.append({"case": case["name"], "run": n, "kind": kind, "detail": detail})
    return out


def pass_rate(case, grader):
    """Passed runs over the runs that have a scored result for this grader."""
    results = [g for run in runs(case) for g in run.get(RUN_GRADERS) or []
               if isinstance(g, dict) and g.get(G_NAME) == grader and g.get(G_SCORED) is not False]
    return {"passed": sum(1 for g in results if g.get(G_PASSED) is True), "runs": len(results)}


def score(case):
    value = (case.get("aggregates") or {}).get("score")
    return value if type(value) in (int, float) else None


def compare(a, b, label_a, label_b):
    cases_b = same_suite(a, b)
    warnings, notes, cases = [], [], []
    for name, field in {"Claude Code version": "claudeVersion", **MODELS}.items():
        if recorded(a, field) != recorded(b, field):
            warnings.append(f"the sides ran with a different {name}: a {recorded(a, field)}, b {recorded(b, field)}")
    for key, doc in (("a", a), ("b", b)):
        if any((c.get("arms") or {}).get(IGNORED_ARM) for c in doc["cases"]):
            notes.append(f"side {key} has runs under `arms.{IGNORED_ARM}`; they are not read")
    for case in a["cases"]:
        other = cases_b[case["name"]]
        sa, sb = score(case), score(other)
        diff = None if sa is None or sb is None else round(sb - sa, 9)
        graders = [{"name": g, "a": pass_rate(case, g), "b": pass_rate(other, g)} for g in definitions(case)]
        cases.append({"name": case["name"], "score": {"a": sa, "b": sb, "diff": diff},
                      "runs": {"a": len(runs(case)), "b": len(runs(other))}, "graders": graders})
    diffs = [c["score"]["diff"] for c in cases]
    mean = {k: (sum(v) / len(v) if v else None)
            for k in "ab" for v in [[c["score"][k] for c in cases if c["score"][k] is not None]]}
    totals = {"meanScore": mean, "aHigher": sum(1 for d in diffs if d and d < 0),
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
    lines += ["", f"Mean case score: a {num(t['meanScore']['a'])}, b {num(t['meanScore']['b'])}. "
                  f"Cases with a higher: {t['aHigher']}, b higher: {t['bHigher']}, ties: {t['ties']}"
                  + (f", not compared: {t['notCompared']}" if t["notCompared"] else "") + "."]
    lines += ["", "## Grader pass rates (passed runs / graded runs)", "",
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
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for key in "ab":
        parser.add_argument(key, help=f"side {key}'s aggregate-result.json")
        parser.add_argument(f"--label-{key}", required=True, help=f"side {key}'s name in the report")
    parser.add_argument("--json", action="store_true", help="print the report's data as JSON")
    try:
        args = parser.parse_args(argv)
        result = {"ok": True, "data": compare(load(args.a), load(args.b), args.label_a, args.label_b), "errors": []}
    except SystemExit as e:  # argparse: 2 for bad arguments, 0 for --help
        return e.code if isinstance(e.code, int) else 2
    except OSError as e:
        print(f"side_by_side.py: {e}", file=sys.stderr)
        return 2
    except Refuse as e:
        result = {"ok": False, "data": None, "errors": [str(e)]}
    if args.json:
        print(json.dumps({**result, "next": []}, indent=2))
    elif result["ok"]:
        print(render(result["data"]), end="")
    else:
        print(f"side_by_side.py: {result['errors'][0]}", file=sys.stderr)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
