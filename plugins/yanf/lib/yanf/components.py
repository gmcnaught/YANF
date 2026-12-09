"""Report what each stage would run, and check every binding resolves.

Component references:
  "plugin:name"    a skill or agent from an installed plugin
  "local:name"     a project skill (.claude/skills/<name>/SKILL.md) or agent (.claude/agents/<name>.md)
  "Explore" etc.   a built-in Claude Code agent (roles only)
  "yanf <cmd>"     a yanf script
"""

from pathlib import Path

from .config import BUILTIN_AGENTS

# Commands a stage may bind as a script. Kept in sync with cli.COMMANDS by a test.
KNOWN_SCRIPTS = {
    "init", "new", "show", "validate", "status", "next", "advance", "gate", "deps", "components",
    "check", "inbox", "readiness", "review", "tracker", "log", "start", "packet", "role", "hook", "commit", "risk",
    "forge", "report",
}
# Planned commands: bindings to them are reported, not rejected.
PLANNED_SCRIPTS = {"watch": "M4", "proposal": "M4", "pm": "M4"}
# The stages run once per task. An [[extend]] entry on any other stage is never run.
PER_TASK_STAGES = ("build", "verify", "ship")


def _resolve(root, ref, kind):
    """Return (status, detail) for a skill or agent reference."""
    if kind == "agent" and ref in BUILTIN_AGENTS:
        return "ok", "built-in agent"
    if ":" not in ref:
        return "error", f"expected 'plugin:name' or 'local:name', got {ref!r}"
    plugin, name = ref.split(":", 1)
    root = Path(root)
    if plugin == "local":
        p = root / ".claude" / ("agents" if kind == "agent" else "skills") / (
            f"{name}.md" if kind == "agent" else f"{name}/SKILL.md"
        )
        return ("ok", str(p.relative_to(root))) if p.is_file() else ("error", f"{p.relative_to(root)} not found")
    # A plugin developed in this repo (e.g. YANF itself) can be checked directly.
    local_plugin = root / "plugins" / plugin
    if local_plugin.is_dir():
        p = local_plugin / ("agents" if kind == "agent" else "skills") / (
            f"{name}.md" if kind == "agent" else f"{name}/SKILL.md"
        )
        if p.is_file():
            return "ok", str(p.relative_to(root))
        return "missing", f"{p.relative_to(root)} not found (plugin in this repo)"
    return "unverified", f"from plugin '{plugin}' (not checked: installed plugins aren't visible to the engine)"


def _script(cmd):
    parts = cmd.split()
    if not parts or parts[0] != "yanf":
        return "unverified", "external command"
    sub = parts[1] if len(parts) > 1 else ""
    if sub in KNOWN_SCRIPTS:
        return "ok", "yanf command"
    if sub in PLANNED_SCRIPTS:
        return "planned", f"yanf {sub} arrives in {PLANNED_SCRIPTS[sub]}"
    return "error", f"unknown yanf command {sub!r}"


def report(config):
    root = config.root
    stages = config.stages
    roles = config.roles
    issues, rows, used_slots = [], [], set()
    stage_cfg = config.raw.get("stage", {})

    def check_role(stage, slot, where):
        used_slots.add(slot)
        agent = roles.get(slot)
        if agent is None:
            issues.append({"stage": stage, "severity": "error",
                           "message": f"{where}: role slot '{slot}' isn't bound in [roles]"})
            return {"role": slot, "agent": None, "status": "error"}
        st, detail = _resolve(root, agent, "agent")
        if st in ("error", "missing"):
            issues.append({"stage": stage, "severity": "error" if st == "error" else "warning",
                           "message": f"{where}: role '{slot}' → {agent}: {detail}"})
        return {"role": slot, "agent": agent, "status": st, "detail": detail}

    for name in stages:
        s = stage_cfg.get(name)
        row = {"stage": name, "components": []}
        if s is None:
            note = "skipped: the markdown tracker needs no sync" if name == "sync" and config.tracker == "markdown" else "no binding"
            row["note"] = note
            if note == "no binding":
                issues.append({"stage": name, "severity": "warning", "message": "stage has no [stage.%s] binding" % name})
            rows.append(row)
            continue
        if s.get("script"):
            st, detail = _script(s["script"])
            row["components"].append({"script": s["script"], "status": st, "detail": detail})
            if st == "error":
                issues.append({"stage": name, "severity": "error", "message": detail})
        if s.get("skill"):
            st, detail = _resolve(root, s["skill"], "skill")
            row["components"].append({"skill": s["skill"], "status": st, "detail": detail})
            if st in ("error", "missing"):
                issues.append({"stage": name, "severity": "error" if st == "error" else "warning",
                               "message": f"skill {s['skill']}: {detail}"})
        if s.get("fallback", {}).get("skill"):
            fb = s["fallback"]["skill"]
            st, detail = _resolve(root, fb, "skill")
            row["components"].append({"fallback": fb, "status": st, "detail": detail})
        if s.get("role"):
            row["components"].append(check_role(name, s["role"], "role"))
        for slot in s.get("roles", []):
            row["components"].append({"builder": True, **check_role(name, slot, "builder")})
        for i, step in enumerate(s.get("steps", []), 1):
            if step.get("role"):
                row["components"].append({"step": i, **check_role(name, step["role"], f"step {i}")})
            elif step.get("script"):
                st, detail = _script(step["script"])
                row["components"].append({"step": i, "script": step["script"], "status": st, "detail": detail})
                if st == "error":
                    issues.append({"stage": name, "severity": "error", "message": f"step {i}: {detail}"})
            elif step.get("skill"):
                st, detail = _resolve(root, step["skill"], "skill")
                row["components"].append({"step": i, "skill": step["skill"], "status": st, "detail": detail})
        if not row["components"]:
            issues.append({"stage": name, "severity": "warning", "message": "stage binds no script, skill, role or steps"})
        if s.get("gate"):
            row["gate"] = s["gate"]
        rows.append(row)

    for name in stage_cfg:
        if name not in stages:
            issues.append({"stage": name, "severity": "warning",
                           "message": f"[stage.{name}] is configured but not in [lifecycle].stages"})
    def invalid(stage, row, slot, message):
        """A row for a reviewer that can't be used, and the error that says why."""
        issues.append({"stage": stage, "severity": "error", "message": message})
        rows.append({"stage": row, "components": [
            {"role": slot, "agent": roles.get(slot) if isinstance(slot, str) else None,
             "status": "error", "detail": message}]})

    rules = config.raw.get("risk", {}).get("impact_rule", []) or []
    if not isinstance(rules, list):  # risk.impact_rules ignores it, so no floor applies
        invalid("risk", "risk rule 1", None, "impact_rule must be an array of tables ([[risk.impact_rule]])")
        rules = []
    for i, rule in enumerate(rules, 1):
        where = f"impact rule {i} reviewer"
        if not isinstance(rule, dict):
            invalid("risk", f"risk rule {i}", None, f"impact rule {i} must be a table ([[risk.impact_rule]])")
        elif not rule.get("reviewer"):
            continue
        elif not isinstance(rule["reviewer"], str):
            invalid("risk", f"risk rule {i}", None, f"{where}: must be the name of a slot in [roles]")
        elif config.builds(rule["reviewer"]):
            used_slots.add(rule["reviewer"])
            invalid("risk", f"risk rule {i}", rule["reviewer"],
                    f"{where}: role slot '{rule['reviewer']}' builds tasks, or is bound to the same agent as "
                    "a slot that does; the author never verifies its own work")
        else:
            rows.append({"stage": f"risk rule {i}", "components": [check_role("risk", rule["reviewer"], where)]})

    for e in config.extensions:
        name = f"extend {e['n']}"
        if isinstance(e["role"], str):
            used_slots.add(e["role"])
        if e["problem"]:
            invalid(name, name, e["role"], e["problem"])
            continue
        rows.append({"stage": name, "components": [check_role(name, e["role"], "role")]})
        if e["after"] not in PER_TASK_STAGES:
            issues.append({"stage": name, "severity": "warning",
                           "message": f"after = \"{e['after']}\" has no effect: only "
                                      f"{', '.join(PER_TASK_STAGES)} run per task"})
    unused = sorted(set(roles) - used_slots)
    return {"tracker": config.tracker, "forge": config.forge, "stages": rows, "roles": roles,
            "unused_roles": unused, "issues": issues}
