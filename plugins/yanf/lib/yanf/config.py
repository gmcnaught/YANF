"""Locate the project and load yanf.toml."""

import codecs
import copy
import datetime
import os
import re
import subprocess
import tomllib
from pathlib import Path

from .errors import YanfError
from .util import NAME_RE

CONFIG_NAME = "yanf.toml"
# Top-level keys Config.load checks, when present, and the type each must have
# (prd/config-fail-closed R1). A wrong type is `bad-config` at load, which the PreToolUse
# hook turns into a denial: list a key here only if every valid yanf.toml has this type
# for it. Keys inside the tables aren't checked. `forge` is a name, not a table.
TOP_LEVEL_TYPES = {
    "lifecycle": dict,
    "roles": dict,
    "stage": dict,
    "feedback": dict,
    "risk": dict,
    "gates": dict,
    "git": dict,
    "pm": dict,
    "tracker": (str, dict),
    "forge": str,
}
# What a parsed TOML value is called in a message. bool is before int: True is an int.
TOML_TYPE_NAMES = (
    (dict, "a table"), (list, "an array"), (str, "a string"), (bool, "a boolean"),
    (int, "an integer"), (float, "a float"), (datetime.datetime, "a date-time"),
    (datetime.date, "a date"), (datetime.time, "a time"),
)
STATE_DIR = ".yanf"
BUILTIN_AGENTS = {"Explore", "Plan", "general-purpose"}
DEFAULT_MATRIX = {
    "high": ["medium", "high", "high"],
    "medium": ["low", "medium", "high"],
    "low": ["low", "low", "medium"],
}

# [[extend]]: the keys an entry may have, the most entries, and the prefix of the one
# kind of `when` condition.
EXTEND_KEYS = ("after", "role", "when")
EXTEND_MAX = 20
WHEN_PATHS = "paths:"

# [profile.<name>] (prd/profiles R1, R2): the name, the keys a profile table may have, and
# the stage keys the engine reads, by type. A slice that needs another profile key adds it
# to PROFILE_KEYS, with tests.
PROFILE_NAME = re.compile(r"[a-z][a-z0-9-]{0,31}")
PROFILE_KEYS = ("description", "stages", "epics", "stage", "roles")
STAGE_STRING_KEYS = ("skill", "script", "role", "gate", "per")
STAGE_LIST_KEYS = ("roles", "consumes", "produces")
# A profile may not set these on a stage that has a base [stage.<s>] table.
STAGE_LOCKED_KEYS = ("gate", "consumes", "produces", "per")

# Credentials never come from yanf.toml (gh/glab auth or the MCP connector hold
# them). Keys named like one are dropped from the tracker settings unread.
CREDENTIAL_KEY = re.compile(r"token|passw(or)?d|secret|api[-_]?key|credential|private[-_]?key", re.I)


def template_path():
    return Path(__file__).resolve().parent.parent.parent / "templates" / CONFIG_NAME


def find_root(start=None):
    """Find the project's control checkout: the directory holding yanf.toml.

    An explicit start (--root) or YANF_ROOT is used as given. Otherwise yanf
    walks up from the current directory, and if that lands in a linked git
    worktree (such as a task worktree under .yanf/worktrees/), it redirects to
    the main checkout, so every worktree shares one copy of the lifecycle state.
    """
    explicit = start or os.environ.get("YANF_ROOT")
    here = Path(explicit or os.getcwd()).resolve()
    for d in [here, *here.parents]:
        if (d / CONFIG_NAME).is_file():
            if not explicit:
                main = main_worktree(d)
                if main is not None and main != d and (main / CONFIG_NAME).is_file():
                    return main
            return d
    raise YanfError(
        f"no {CONFIG_NAME} found in {here} or any parent directory; run `yanf init` first",
        code="no-config",
    )


def _git(cwd, *args):
    try:
        p = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return None
    return p.stdout.strip() if p.returncode == 0 else None


def main_worktree(d):
    """If d is inside a linked git worktree, return the main worktree's path."""
    out = _git(d, "rev-parse", "--path-format=absolute", "--git-common-dir", "--git-dir")
    if not out:
        return None
    lines = out.splitlines()
    if len(lines) != 2 or lines[0] == lines[1]:
        return None
    return Path(lines[0]).parent.resolve()


def toplevel(d):
    out = _git(d, "rev-parse", "--show-toplevel")
    return Path(out).resolve() if out else None


def _drop_credentials(table, prefix):
    clean, ignored = {}, []
    for k, v in table.items():
        name = f"{prefix}.{k}"
        if CREDENTIAL_KEY.search(str(k)):
            ignored.append(name)
        elif isinstance(v, dict):
            clean[k], sub = _drop_credentials(v, name)
            ignored += sub
        else:
            clean[k] = v
    return clean, ignored


def _check_top_level(raw):
    """Raise `bad-config` for the first TOP_LEVEL_TYPES key in `raw` whose value has the wrong type."""
    for key, expected in TOP_LEVEL_TYPES.items():
        if key not in raw or isinstance(raw[key], expected):
            continue
        kinds = expected if isinstance(expected, tuple) else (expected,)
        want = " or ".join(f"a table ([{key}])" if k is dict else "a string" for k in kinds)
        found = next((name for kind, name in TOML_TYPE_NAMES if isinstance(raw[key], kind)), type(raw[key]).__name__)
        raise YanfError(f"{CONFIG_NAME}: {key} must be {want}, not {found}", code="bad-config")


def _table(value):
    return value if isinstance(value, dict) else {}


def _strings(value):
    """The strings in a list; [] for anything that isn't a list (a string is never split)."""
    return [v for v in value if isinstance(v, str)] if isinstance(value, list) else []


def _is_strings(value):
    return isinstance(value, list) and all(isinstance(v, str) for v in value)


def _is_tables(value):
    return isinstance(value, list) and all(isinstance(v, dict) for v in value)


def _contains_in_order(steps, base):
    """True when every step of `base` is in `steps`, as an equal table, in the same relative order."""
    rest = iter(steps)
    return all(any(step == b for step in rest) for b in base)


def _builders(stage):
    """The builder slots a `stage.build` table names, strings only, whatever the table holds."""
    stage = _table(stage)
    role = stage.get("role")
    out = [role] if isinstance(role, str) and role else []
    return out + [r for r in _strings(stage.get("roles")) if r and r not in out]


class Config:
    def __init__(self, root, raw):
        self.root = Path(root)
        self.raw = raw
        self.profile = None  # the selected [profile.<name>]; set only by with_profile

    @property
    def work_dir(self):
        """Where the command was invoked from: a task worktree, or the root itself.

        Checks run here; state is always read and written under root. Computed when asked
        for, not when the configuration is loaded: it starts two git processes, and few
        commands use it.
        """
        cwd_top = toplevel(os.getcwd())
        return cwd_top if cwd_top and main_worktree(cwd_top) == self.root else self.root

    @classmethod
    def load(cls, root, profile=None):
        """Read yanf.toml. `profile` selects a [profile.<name>]; None or "" is the base composition.

        The selection is an argument only: nothing here reads YANF_PROFILE, and with no
        `profile` no profile table is checked, so a malformed one can't make this raise.
        """
        path = Path(root) / CONFIG_NAME
        try:
            with open(path, "rb") as f:
                data = f.read()
            # A leading UTF-8 byte order mark is accepted: some editors write one, and
            # tomllib rejects it.
            bom = len(codecs.BOM_UTF8) if data.startswith(codecs.BOM_UTF8) else 0
            raw = tomllib.loads(data[bom:].decode("utf-8"))
        except tomllib.TOMLDecodeError as e:
            raise YanfError(f"{CONFIG_NAME} is not valid TOML: {e}", code="bad-config") from e
        except UnicodeDecodeError as e:
            raise YanfError(
                f"{CONFIG_NAME} is not UTF-8 text: the byte at offset {bom + e.start} can't be decoded ({e.reason})",
                code="bad-config",
            ) from e
        _check_top_level(raw)
        cfg = cls(root, raw)
        return cfg.with_profile(profile) if profile else cfg

    # -- profiles (prd/profiles R1-R4) ---------------------------------------------------
    #
    # Everything about a [profile.<name>] table is here; other modules never read
    # raw["profile"]. A profile is checked only when it is selected (with_profile) or when
    # profile_problems is asked.

    def with_profile(self, name):
        """A copy with profile `name` selected. Raises `unknown-profile` or `bad-config`."""
        names = self.profile_names
        if not isinstance(name, str) or name not in names:
            raise YanfError(
                f"{CONFIG_NAME} defines no profile {name!r}; defined: {', '.join(names) or 'none'}",
                code="unknown-profile",
            )
        problems = self.profile_problems(name)
        if problems:
            raise YanfError(
                f"{CONFIG_NAME}: profile '{name}' is invalid: "
                + "; ".join(f"{p['key']}: {p['message']}" for p in problems),
                code="bad-config",
            )
        selected = copy.copy(self)
        selected.profile = name
        return selected

    @property
    def profile_names(self):
        """Names defined under [profile] in file order, valid or not."""
        return [k for k in _table(self.raw.get("profile")) if isinstance(k, str)]

    def _selected(self):
        """The selected profile's table; {} for the base composition. Checked by with_profile."""
        if self.profile is None:
            return {}
        return _table(_table(self.raw.get("profile")).get(self.profile))

    @property
    def epics(self):
        """The selected profile's `epics` list; None when there is none (no filter)."""
        epics = self._selected().get("epics")
        return list(epics) if isinstance(epics, list) else None

    def _verifying_slots(self):
        """Slots a profile may not rebind: a `role` step of any base stage, an impact rule's reviewer.

        Read from the raw base tables: risk.impact_rules() drops incomplete rules, and a
        reviewer named by one still counts here.
        """
        slots = set()
        for stage in _table(self.raw.get("stage")).values():
            steps = _table(stage).get("steps")
            for step in steps if isinstance(steps, list) else []:
                role = _table(step).get("role")
                if isinstance(role, str):
                    slots.add(role)
        rules = _table(self.raw.get("risk")).get("impact_rule")
        for rule in rules if isinstance(rules, list) else []:
            reviewer = _table(rule).get("reviewer")
            if isinstance(reviewer, str):
                slots.add(reviewer)
        return slots

    def profile_problems(self, name):
        """What makes profile `name` invalid (R1, R2): a list of {key, message}. Never raises.

        `key` is the dotted name in yanf.toml: `profile.<name>` for the table itself, else
        `profile.<name>.<key>`.
        """
        out = []

        def bad(key, message):
            out.append({"key": f"profile.{name}" + (f".{key}" if key else ""), "message": message})

        profiles = _table(self.raw.get("profile"))
        if not isinstance(name, str) or name not in profiles:
            bad("", f"isn't defined in {CONFIG_NAME}")
            return out
        if not PROFILE_NAME.fullmatch(name):
            bad("", "a profile's name is a lowercase letter, then up to 31 lowercase letters, digits or hyphens")
        table = profiles[name]
        if not isinstance(table, dict):
            bad("", "a profile must be a table ([profile.<name>])")
            return out

        for key in table:
            if key not in PROFILE_KEYS:
                bad(key, f"unknown key; a profile has {', '.join(PROFILE_KEYS)}")
        if "description" in table and not isinstance(table["description"], str):
            bad("description", "must be a string")
        if "stages" in table:
            stages = table["stages"]
            if not _is_strings(stages) or not stages or not all(stages):
                bad("stages", "must be a non-empty list of stage names")
            elif len(set(stages)) != len(stages):
                bad("stages", "names a stage more than once")
        if "epics" in table and not _is_strings(table["epics"]):
            bad("epics", "must be a list of epic names")

        if "stage" in table:
            stages = table["stage"]
            if not isinstance(stages, dict):
                bad("stage", "must hold stage tables ([profile.<name>.stage.<stage>])")
            else:
                base = _table(self.raw.get("stage"))
                for stage, override in stages.items():
                    self._stage_problems(stage, override, base.get(stage), bad)

        if "roles" in table:
            roles = table["roles"]
            if not isinstance(roles, dict):
                bad("roles", "must be a table of slot = \"agent\"")
            else:
                verifying = self._verifying_slots()
                for slot, agent in roles.items():
                    if not isinstance(agent, str) or not agent:
                        bad(f"roles.{slot}", "must be an agent's name")
                    if slot in verifying:
                        bad(f"roles.{slot}", "is a verifying slot (a role step of a base stage, or an impact "
                                             "rule's reviewer); a profile can't rebind it. Add a step with a "
                                             "new slot instead")
        return out

    @staticmethod
    def _stage_problems(stage, override, base, bad):
        """The problems of one [profile.<name>.stage.<stage>] table, given the base [stage.<stage>]."""
        key = f"stage.{stage}"
        if not isinstance(override, dict):
            bad(key, "must be a table")
            return
        # The keys the engine reads; others are allowed, as in a base [stage.*] table.
        for k in STAGE_STRING_KEYS:
            if k in override and not isinstance(override[k], str):
                bad(f"{key}.{k}", "must be a string")
        for k in STAGE_LIST_KEYS:
            if k in override and not _is_strings(override[k]):
                bad(f"{key}.{k}", "must be a list of strings")
        if "steps" in override and not _is_tables(override["steps"]):
            bad(f"{key}.steps", "must be a list of tables")
        if "fallback" in override and not isinstance(override["fallback"], dict):
            bad(f"{key}.fallback", "must be a table")
        if not isinstance(base, dict):
            return  # a stage with no base table: this is its table, and it may set any key
        for k in STAGE_LOCKED_KEYS:
            if k in override:
                bad(f"{key}.{k}", f"a profile can't set `{k}` on a stage that has a base [stage.{stage}] table")
        base_steps = base.get("steps")
        if base_steps:
            for k in ("skill", "script", "role"):
                if k in override:
                    bad(f"{key}.{k}", f"[stage.{stage}] runs `steps`; a profile can't also bind `{k}` to it")
            if _is_tables(override.get("steps")) and isinstance(base_steps, list) \
                    and not _contains_in_order(override["steps"], base_steps):
                bad(f"{key}.steps", f"must keep every step of [stage.{stage}], unchanged and in the same order; "
                                    "a profile may insert steps, never remove or reorder them")
        elif "steps" in override:
            bad(f"{key}.steps", f"[stage.{stage}] has no `steps`; a profile can't add them to it")

    @property
    def stage_tables(self):
        """Every stage table by name, effective: the base's, and the selected profile's own stages."""
        names = list(_table(self.raw.get("stage")))
        names += [s for s in _table(self._selected().get("stage")) if s not in names]
        return {name: self.stage(name) for name in names}

    @property
    def any_roles(self):
        """{slot: [agent, …]} over the base [roles] and every profile's `roles` (R4).

        The same whichever profile is selected. Only strings are kept, and a malformed table
        is read for what is well-formed: this never raises.
        """
        out = {}
        tables = [self.raw.get("roles")]
        tables += [_table(p).get("roles") for p in _table(self.raw.get("profile")).values()]
        for roles in tables:
            for slot, agent in _table(roles).items():
                if isinstance(slot, str) and isinstance(agent, str) and agent not in out.setdefault(slot, []):
                    out[slot].append(agent)
        return out

    @property
    def any_builder_slots(self):
        """Builder slots over the base [stage.build] and every profile's `stage.build` (R4).

        The same whichever profile is selected; strings only; never raises.
        """
        out = _builders(_table(self.raw.get("stage")).get("build"))
        for profile in _table(self.raw.get("profile")).values():
            out += [s for s in _builders(_table(_table(profile).get("stage")).get("build")) if s not in out]
        return out

    @property
    def state_dir(self):
        return self.root / STATE_DIR

    @property
    def tracker(self):
        """The tracker's name: `tracker = "github"`, or `type` in a [tracker] table."""
        t = self.raw.get("tracker", "markdown")
        if isinstance(t, dict):
            t = t.get("type", "markdown")
        if not isinstance(t, str):
            raise YanfError(
                f"{CONFIG_NAME}: tracker must be a name like \"github\" or a [tracker] table with type = \"github\"",
                code="bad-config",
            )
        return t

    @property
    def tracker_settings(self):
        """The [tracker] table without credential-like keys; {} for the string form."""
        return _drop_credentials(self._tracker_table(), "tracker")[0]

    @property
    def tracker_ignored_keys(self):
        """Dotted names (never values) of credential-like keys under [tracker]."""
        return sorted(_drop_credentials(self._tracker_table(), "tracker")[1])

    def _tracker_table(self):
        t = self.raw.get("tracker")
        return t if isinstance(t, dict) else {}

    @property
    def forge(self):
        return self.raw.get("forge", "github")

    @property
    def stages(self):
        """The stage list: the selected profile's `stages` if it sets one, else [lifecycle].stages."""
        stages = self._selected().get("stages")
        if stages is not None:
            return list(stages)
        return list(self.raw.get("lifecycle", {}).get("stages", []))

    def stage(self, name):
        """A stage's table: the base [stage.<name>], with the selected profile's keys replacing its own."""
        override = _table(self._selected().get("stage")).get(name, {})
        return {**self.raw.get("stage", {}).get(name, {}), **override}

    @property
    def roles(self):
        """slot -> agent: the base [roles], with the selected profile's `roles` over it."""
        return {**self.raw.get("roles", {}), **_table(self._selected().get("roles"))}

    def resolve_role(self, slot):
        """Map a role slot to the agent bound to it (None if unbound)."""
        if slot is None:
            return None
        return self.roles.get(slot)

    @property
    def builder_slots(self):
        """Role slots that build tasks: the build stage's role plus [stage.build].roles."""
        b = self.stage("build")
        out = [b["role"]] if b.get("role") else []
        return out + [r for r in b.get("roles", []) if r not in out]

    def builds(self, slot):
        """True when `slot` is a builder slot, or is bound to the same agent as one.

        Such a slot can't review: the author never verifies its own work. False for a
        value that isn't a string.
        """
        if not isinstance(slot, str):
            return False
        builders = [b for b in self.builder_slots if isinstance(b, str)]
        if slot in builders:
            return True
        roles = self.roles
        agent = roles.get(slot)
        return agent is not None and any(roles.get(b) == agent for b in builders)

    @property
    def extensions(self):
        """The top-level [[extend]] entries in file order: {n, after, role, when, problem}.

        `n` counts from 1. `when` is a list of globs, empty for "always". `problem` is None
        for a valid entry, else what is wrong with it. `after` is the stage name, or None
        when it names no usable stage. Never raises, whatever `extend` holds: a value that
        isn't an array of tables is one entry with a problem.
        """
        raw = self.raw.get("extend")
        if raw is None:
            return []
        if not isinstance(raw, list):
            return [{"n": 1, "after": None, "role": None, "when": [],
                     "problem": "`extend` must be an array of tables: write each entry under [[extend]]"}]
        over = (f"{len(raw)} [[extend]] entries; at most {EXTEND_MAX} are allowed"
                if len(raw) > EXTEND_MAX else None)
        out = []
        for n, item in enumerate(raw, 1):
            entry = self._extension(item)
            problems = ([over] if over else []) + entry.pop("problems")
            out.append({"n": n, **entry, "problem": "; ".join(problems) or None})
        return out

    def _extension(self, item):
        """One [[extend]] entry: {after, role, when, problems}. Types are checked before lookups."""
        if not isinstance(item, dict):
            return {"after": None, "role": None, "when": [], "problems": ["an entry must be a table ([[extend]])"]}
        problems = []
        unknown = sorted(str(k) for k in item if k not in EXTEND_KEYS)
        if unknown:
            problems.append(f"unknown key {', '.join(unknown)} (an entry has `after`, `role` and `when`)")

        role = item.get("role")
        if "role" not in item:
            problems.append("`role` is missing")
        elif not isinstance(role, str) or not role:
            problems.append("`role` must be the name of a slot in [roles]")
            role = None
        elif role not in self.roles:
            problems.append(f"role slot '{role}' isn't bound in [roles]")
        elif self.builds(role):
            problems.append(f"role slot '{role}' builds tasks, or is bound to the same agent as a slot that does; "
                            "the author never verifies its own work")

        after = item.get("after")
        if "after" not in item:
            problems.append("`after` is missing")
        elif not isinstance(after, str) or not after:
            problems.append("`after` must be the name of a stage")
            after = None
        else:
            # The base tables, not self.stages: an entry applies under every profile.
            lifecycle, stage = self.raw.get("lifecycle"), self.raw.get("stage")
            stages = lifecycle.get("stages") if isinstance(lifecycle, dict) else None
            table = stage.get(after) if isinstance(stage, dict) else None
            steps = table.get("steps") if isinstance(table, dict) else None
            if not isinstance(stages, list) or after not in stages:
                problems.append(f"`after` names '{after}', which isn't a stage in [lifecycle].stages")
                after = None
            elif not isinstance(steps, list) or not steps:
                problems.append(f"`after` names '{after}', but [stage.{after}] has no `steps` to add to")
                after = None

        when = []
        if "when" in item:
            given = item["when"]
            conditions = [given] if isinstance(given, str) else given
            if not isinstance(conditions, list) or not conditions:
                problems.append("`when` must be \"paths:<glob>\" or a list of such strings")
            else:
                for c in conditions:
                    glob = c.removeprefix(WHEN_PATHS).strip() if isinstance(c, str) else ""
                    if not isinstance(c, str) or not c.startswith(WHEN_PATHS) or not glob:
                        problems.append(f"`when` has {c!r}; each condition is \"paths:<glob>\"")
                        when = []
                        break
                    when.append(glob)
        return {"after": after, "role": role, "when": when, "problems": problems}

    @property
    def feedback(self):
        return dict(self.raw.get("feedback", {}))

    @property
    def risk_matrix(self):
        m = self.raw.get("risk", {}).get("matrix")
        return m if m else DEFAULT_MATRIX

    @property
    def maintenance(self):
        """The [maintenance] table: None without one, else `{"epic": <name>}` (default "maintenance").

        Read from the base table whatever profile is selected. Other keys are ignored. Raises
        `bad-config`, naming the key, for a value that isn't a table or an `epic` that isn't a
        valid artifact name. Config.load never reads it, so a bad value can't stop a load.
        """
        table = self.raw.get("maintenance")
        if table is None:
            return None
        if not isinstance(table, dict):
            raise YanfError(f"{CONFIG_NAME}: maintenance must be a table ([maintenance])", code="bad-config")
        epic = table.get("epic", "maintenance")
        if not isinstance(epic, str) or not NAME_RE.fullmatch(epic):
            raise YanfError(
                f"{CONFIG_NAME}: maintenance.epic must be an epic's name: lowercase letters, digits and "
                "hyphens, starting with a letter",
                code="bad-config",
            )
        return {"epic": epic}

    @property
    def worktrees_dir(self):
        return self.state_dir / "worktrees"

    def worktree_for(self, task_id):
        return self.worktrees_dir / task_id

    @property
    def base_branch(self):
        """Default branch to build on: [git].base, else origin/HEAD, else main/master."""
        configured = self.raw.get("git", {}).get("base")
        if configured:
            return configured
        head = _git(self.root, "symbolic-ref", "--short", "refs/remotes/origin/HEAD")
        if head and "/" in head:
            return head.split("/", 1)[1]
        for name in ("main", "master"):
            if _git(self.root, "rev-parse", "--verify", "--quiet", f"refs/heads/{name}") is not None:
                return name
        return _git(self.root, "branch", "--show-current") or "main"

    @property
    def stale_days(self):
        return int(self.raw.get("pm", {}).get("stale_days", 3))
