"""The feedback loop (habit 4): run every check a person would run, and return
short failure summaries an agent can act on.

    [feedback]
    budget_seconds = 120
    lint = "ruff check ."        # string values = checks in the default suite
    test = "pytest -q"

    [feedback.suites.qa]         # named suites: yanf check --suite qa
    e2e = "npx playwright test"
"""

import json
import os
import re
import subprocess
import time

from .errors import YanfFail
from .util import now_iso

_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_FAIL_LINE = re.compile(r"(error|fail|failed|failure|exception|traceback|assert)", re.I)
DEFAULT_TIMEOUT = 600
TAIL_LINES = 20
SUMMARY_LINES = 10


def suites(config):
    fb = config.feedback
    out = {"default": {k: v for k, v in fb.items() if isinstance(v, str)}}
    for name, checks in (fb.get("suites") or {}).items():
        out[name] = {k: v for k, v in checks.items() if isinstance(v, str)}
    return out


def run(config, suite="default", only=None, cwd=None, timeout=None):
    all_suites = suites(config)
    if suite not in all_suites:
        raise YanfFail(f"no suite {suite!r}; configured: {', '.join(sorted(all_suites))}", code="no-suite")
    checks = all_suites[suite]
    if only:
        missing = [o for o in only if o not in checks]
        if missing:
            raise YanfFail(f"no check named {', '.join(missing)} in suite {suite!r}", code="no-check")
        checks = {k: v for k, v in checks.items() if k in only}
    if not checks:
        raise YanfFail(
            "no feedback checks configured; add commands under [feedback] in yanf.toml "
            "(e.g. test = \"pytest -q\") so agents can check their own work",
            code="no-checks",
        )
    limit = timeout or int(config.feedback.get("timeout_seconds", DEFAULT_TIMEOUT))
    results = []
    t0 = time.monotonic()
    for name, cmd in checks.items():
        results.append(_run_one(name, cmd, cwd or config.root, limit))
    total = round(time.monotonic() - t0, 2)
    budget = config.feedback.get("budget_seconds")
    report = {
        "suite": suite,
        "ran_at": now_iso(),
        "ok": all(r["ok"] for r in results),
        "total_seconds": total,
        "budget_seconds": budget,
        "over_budget": bool(budget) and total > budget,
        "checks": results,
    }
    _remember(config, report)
    return report


def _run_one(name, cmd, cwd, limit):
    start = time.monotonic()
    # A check never depends on the caller's profile: YANF_PROFILE is not passed on.
    env = {k: v for k, v in os.environ.items() if k != "YANF_PROFILE"}
    try:
        p = subprocess.run(cmd, shell=True, cwd=cwd, capture_output=True, text=True, timeout=limit, env=env)
        rc, out, timed_out = p.returncode, (p.stdout or "") + (p.stderr or ""), False
    except subprocess.TimeoutExpired as e:
        rc, timed_out = None, True
        out = ((e.stdout or b"").decode(errors="replace") if isinstance(e.stdout, bytes) else (e.stdout or ""))
    dur = round(time.monotonic() - start, 2)
    lines = [_ANSI.sub("", ln) for ln in out.splitlines()]
    ok = rc == 0 and not timed_out
    r = {"name": name, "command": cmd, "ok": ok, "exit_code": rc, "seconds": dur}
    if timed_out:
        r["summary"] = [f"timed out after {limit}s"]
    if not ok:
        r.setdefault("summary", [ln.strip() for ln in lines if _FAIL_LINE.search(ln)][:SUMMARY_LINES])
        r["tail"] = lines[-TAIL_LINES:]
    return r


def _remember(config, report):
    """Keep the last timing per suite (for readiness) out of version control."""
    cache = config.state_dir / "cache"
    cache.mkdir(parents=True, exist_ok=True)
    path = cache / "check-times.json"
    try:
        data = json.loads(path.read_text()) if path.is_file() else {}
    except (OSError, ValueError):
        data = {}
    data[report["suite"]] = {"ran_at": report["ran_at"], "total_seconds": report["total_seconds"], "ok": report["ok"]}
    path.write_text(json.dumps(data, indent=2))


def last_times(config):
    path = config.state_dir / "cache" / "check-times.json"
    try:
        return json.loads(path.read_text()) if path.is_file() else {}
    except (OSError, ValueError):
        return {}


def save_for_task(repo, task, report):
    """Store the latest check run with the task, as verify evidence."""
    d = task.path.parent / "updates" / task.ref
    d.mkdir(parents=True, exist_ok=True)
    (d / "check.json").write_text(json.dumps(report, indent=2))
    return d / "check.json"
