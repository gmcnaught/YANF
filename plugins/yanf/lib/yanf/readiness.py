"""Score how ready a codebase is for agents to work in (habit 3), and list fixes.

Each check earns points; skipped checks don't count toward the total. The
score is a guide to what to fix first, not a grade.
"""

import os
import subprocess
from pathlib import Path

from . import check as check_mod

SOURCE_EXT = {
    ".py", ".js", ".mjs", ".ts", ".tsx", ".jsx", ".go", ".rs", ".java", ".kt", ".rb", ".php", ".cs",
    ".c", ".cc", ".cpp", ".h", ".hpp", ".swift", ".scala", ".sh", ".v", ".sv", ".vhd", ".vhdl", ".lua",
}
SKIP_DIRS = {".git", "node_modules", "vendor", "dist", "build", ".venv", "venv", "__pycache__", ".yanf", "target",
             ".tox", ".mypy_cache", ".pytest_cache", "third_party"}
KEEP_HIDDEN = {".github", ".gitlab", ".claude"}
LARGE_FILE_LINES = 1000
# gitleaks under `pre-commit run --all-files` reads staged changes only; the second command scans
# committed files (the manual-stage `gitleaks-dir` hook /yanf:init offers).
_HYGIENE_IN_CI = ("run `pre-commit run --all-files` in CI on every pull request, and scan committed files for "
                  "secrets there too (`pre-commit run --all-files --hook-stage manual gitleaks-dir`)")


def _files(root):
    root = Path(root)
    try:
        p = subprocess.run(["git", "ls-files"], cwd=root, capture_output=True, text=True, timeout=30)
        if p.returncode == 0 and p.stdout.strip():
            return [Path(ln) for ln in p.stdout.splitlines() if ln and not (set(Path(ln).parts) & SKIP_DIRS)]
    except (OSError, subprocess.SubprocessError):
        pass
    out = []
    for d, dirs, files in os.walk(root):
        dirs[:] = [x for x in dirs if x not in SKIP_DIRS and (not x.startswith(".") or x in KEEP_HIDDEN)]
        for f in files:
            out.append((Path(d) / f).relative_to(root))
    return out


def _is_test(p):
    parts = {x.lower() for x in p.parts[:-1]}
    name = p.name.lower()
    return bool(parts & {"test", "tests", "spec", "specs", "__tests__", "testbench", "tb"}) or (
        name.startswith("test_") or "_test." in name or ".test." in name or ".spec." in name or name.endswith("_tb.v")
    )


def _text(path):
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _check(id_, label, max_, status, detail, fix=None):
    pts = {"pass": max_, "warn": max_ // 2, "fail": 0, "skip": 0}[status]
    return {"id": id_, "label": label, "status": status, "points": pts, "max": max_, "detail": detail, "fix": fix}


def assess(config):
    root = config.root
    files = _files(root)
    names = {str(f) for f in files}
    lower = {n.lower() for n in names}
    source = [f for f in files if f.suffix in SOURCE_EXT]
    tests = [f for f in source if _is_test(f)]
    code = [f for f in source if not _is_test(f)]
    checks = []

    # 1. README
    readme = next((root / n for n in ("README.md", "README.rst", "README") if (root / n).is_file()), None)
    if readme is None:
        checks.append(_check("readme", "README", 10, "fail", "no README at the root",
                             "write a README: what it is, how to build, how to test"))
    else:
        n = sum(1 for ln in readme.read_text(errors="replace").splitlines() if ln.strip())
        checks.append(_check("readme", "README", 10, "pass" if n >= 20 else "warn", f"{readme.name}: {n} non-empty lines",
                             None if n >= 20 else "expand the README with build, test and layout sections"))

    # 2. Agent instructions
    agent_doc = [n for n in ("CLAUDE.md", "AGENTS.md", ".claude/CLAUDE.md") if (root / n).is_file()]
    checks.append(_check("agent-instructions", "Agent instructions", 10, "pass" if agent_doc else "fail",
                         ", ".join(agent_doc) if agent_doc else "no CLAUDE.md or AGENTS.md",
                         None if agent_doc else "add a CLAUDE.md: conventions, commands, what not to touch"))

    # 3. Architecture notes
    arch = [n for n in names if n.lower() in ("architecture.md", "docs/architecture.md")
            or n.lower().startswith(("docs/adr/", "docs/architecture", "docs/design"))]
    checks.append(_check("architecture", "Architecture notes", 10, "pass" if arch else "fail",
                         f"{len(arch)} file(s): {', '.join(sorted(arch)[:3])}" if arch else "none found",
                         None if arch else "add ARCHITECTURE.md (or docs/adr/) describing modules and boundaries"))

    # 4. Tests present
    if not code:
        checks.append(_check("tests", "Tests", 15, "skip", "no source files found"))
    else:
        ratio = len(tests) / len(code)
        st = "pass" if ratio >= 0.2 else "warn" if tests else "fail"
        checks.append(_check("tests", "Tests", 15, st, f"{len(tests)} test file(s) for {len(code)} source file(s)",
                             None if st == "pass" else "add tests that describe what the code should do"))

    # 5. Feedback loop configured
    default = check_mod.suites(config).get("default", {})
    if not default:
        checks.append(_check("feedback", "Feedback loop configured", 15, "fail", "no checks under [feedback]",
                             "add the commands you'd run yourself (lint, test) under [feedback] in yanf.toml"))
    else:
        has_test = any("test" in k.lower() or "test" in v.lower() for k, v in default.items())
        checks.append(_check("feedback", "Feedback loop configured", 15, "pass" if has_test else "warn",
                             "checks: " + ", ".join(default),
                             None if has_test else "add a test command to [feedback]"))

    # 6. Feedback loop speed
    budget = config.feedback.get("budget_seconds") or 120
    last = check_mod.last_times(config).get("default")
    if not last:
        checks.append(_check("feedback-speed", "Feedback loop speed", 10, "skip",
                             "no recorded run; run `yanf check` or `yanf readiness --run`"))
    else:
        t = last["total_seconds"]
        st = "pass" if t <= budget else "warn" if t <= 3 * budget else "fail"
        checks.append(_check("feedback-speed", "Feedback loop speed", 10, st, f"{t}s (budget {budget}s)",
                             None if st == "pass" else "speed up the checks or split slow ones into a separate suite"))

    # 7. CI
    ci = [n for n in names if n.startswith(".github/workflows/") or n == ".gitlab-ci.yml"]
    checks.append(_check("ci", "Continuous integration", 10, "pass" if ci else "fail",
                         f"{len(ci)} config file(s)" if ci else "no CI configuration found",
                         None if ci else "run the [feedback] checks in CI on every pull request"))

    # 8. File hygiene and secrets: a pre-commit config, run by CI. The hook has no rule for
    # these, and CI is where they hold for every pull request.
    in_ci = [n for n in ci if "pre-commit" in _text(root / n)]
    st = "fail" if ".pre-commit-config.yaml" not in names else "pass" if in_ci else "warn"
    checks.append(_check("hygiene", "Pre-commit checks in CI", 5, st,
                         {"fail": "no .pre-commit-config.yaml", "warn": "a pre-commit config that CI doesn't run",
                          "pass": f"run by {', '.join(sorted(in_ci))}"}[st],
                         {"fail": "add a .pre-commit-config.yaml (file checks and a secret scanner; /yanf:init "
                                  f"offers one) and {_HYGIENE_IN_CI}",
                          "warn": _HYGIENE_IN_CI,
                          "pass": None}[st]))

    # 9. Large files
    big = []
    for f in code:
        try:
            with open(root / f, "rb") as fh:
                n = sum(1 for _ in fh)
        except OSError:
            continue
        if n > LARGE_FILE_LINES:
            big.append((n, str(f)))
    big.sort(reverse=True)
    st = "pass" if not big else "warn" if len(big) <= 3 else "fail"
    checks.append(_check("large-files", f"Files under {LARGE_FILE_LINES} lines", 10, st,
                         "none over the limit" if not big else ", ".join(f"{p} ({n})" for n, p in big[:5]),
                         None if not big else "split large files so agents can read and change them in pieces"))

    # 10. Module documentation
    mods = sorted({f.parts[0] if f.parts[0] != "src" or len(f.parts) < 3 else "/".join(f.parts[:2])
                   for f in code if len(f.parts) > 1})
    if not mods:
        checks.append(_check("module-docs", "Module READMEs", 10, "skip", "no module directories"))
    else:
        documented = [m for m in mods if f"{m}/readme.md" in lower]
        ratio = len(documented) / len(mods)
        st = "pass" if ratio >= 0.5 else "warn" if documented else "fail"
        checks.append(_check("module-docs", "Module READMEs", 10, st, f"{len(documented)}/{len(mods)} modules documented",
                             None if st == "pass" else "add a short README to each module: purpose, interface, boundaries"))

    # Not measured yet.
    checks.append(_check("error-messages", "Error message quality", 0, "skip", "not measured yet"))

    counted = [c for c in checks if c["status"] != "skip"]
    total = sum(c["max"] for c in counted)
    score = round(100 * sum(c["points"] for c in counted) / total) if total else 0
    fixes = [c["fix"] for c in sorted(checks, key=lambda c: c["points"] - c["max"]) if c["fix"]]
    return {"score": score, "checks": checks, "fixes": fixes,
            "files": {"source": len(code), "tests": len(tests)}}
