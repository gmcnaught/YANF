"""`yanf forge`: the code host (design §7).

    yanf forge preflight         is the CLI authenticated; is native stacking available;
                                 is the base branch protected (`base_protection`, a report only)?
    yanf forge status <task>     the task's pull request: state, review decision, CI, base
    yanf forge open <task>       (forge/open.py)
    yanf forge restack <task>    (forge/restack.py)

`forge = "github" | "gitlab"` in yanf.toml picks the driver (`github.py`,
`gitlab.py`; the protocol is `base.Driver`). Every call re-runs the host
check: nothing about the host is cached between calls.

`preflight` and `status` only read: they never push and never write to the
host or to `.yanf/`. `open` and `restack` live in their own modules, loaded
only when called, so each is a new file. Such a module defines

    run(repo, driver, task) -> Result

and is called before any host call, so it can refuse on local state first
(not verified, gated, a dirty worktree…). Once its local checks pass it
calls `preflight(driver)` itself, before its first host call, and uses the
result (`stacking`, `native`). A registered action whose module isn't there
returns `not-implemented`. There is no merge action.
"""

import importlib

from ..errors import YanfError, YanfFail
from ..output import Result
from .base import protection

DRIVERS = {"github": "github", "gitlab": "gitlab"}
BUILTIN = ("preflight", "status")
# action -> module in this package, loaded lazily
ACTIONS = {"open": "open", "restack": "restack"}


def get_driver(config, clock=None):
    name = config.forge
    if name not in DRIVERS:
        known = ", ".join(sorted(DRIVERS))
        raise YanfError(f"unknown forge {name!r} in yanf.toml (known: {known})", code="bad-config")
    mod = importlib.import_module(f".{DRIVERS[name]}", __package__)
    return mod.DRIVER(cwd=str(config.root), clock=clock)


def load_action(action, module=None):
    """The module behind an action, or `not-implemented` if it isn't in this version."""
    module = module or ACTIONS[action]
    full = f"{__package__}.{module}"
    try:
        return importlib.import_module(full)
    except ModuleNotFoundError as e:
        if e.name != full:
            raise  # the module exists but something it imports doesn't
        raise YanfError(f"`yanf forge {action}` isn't implemented in this version of YANF",
                        code="not-implemented") from None


def preflight(driver):
    """Check the host now. Raises YanfFail (`auth`, `unreachable`, `rate-limited`)."""
    driver.auth()
    return {"forge": driver.name, "cli": driver.cli, "authenticated": True, **driver.stacking(),
            "native": driver.native()}


def run(repo, action, task_ref=None, clock=None):
    if action not in BUILTIN and action not in ACTIONS:
        raise YanfError(f"unknown forge action {action!r}", code="usage")
    driver = get_driver(repo.config, clock=clock)
    if action == "preflight":
        if task_ref is not None:
            raise YanfError("yanf forge preflight takes no task", code="usage")
        return _preflight(driver, repo.config.base_branch)
    if task_ref is None:
        raise YanfError(f"usage: yanf forge {action} <task>", code="usage")
    task = repo.get(task_ref)
    if task.type != "task":
        raise YanfError(f"{task.ref} is not a task", code="usage", ref=task.ref)
    if action == "status":
        return _status(driver, preflight(driver), task)
    # The action refuses on local state before any host call, then runs preflight itself.
    return load_action(action).run(repo, driver, task)


def _preflight(driver, base_branch):
    """The preflight command: the shared check, then whether the host protects the base branch.

    `base_protection` is a report: nothing here or elsewhere refuses on it, and a rules call
    that fails leaves the flags unknown without failing preflight."""
    try:
        data = preflight(driver)
    except YanfFail as e:
        data = {"forge": driver.name, "cli": driver.cli, "authenticated": False, "stacking": None,
                "base_protection": protection(base_branch, "not-checked")}  # no host call: we can't ask
        return Result(data=data, errors=[e.as_dict()], failed=True)
    failed = None  # the error code of a failed rules call, for the rendering only
    try:
        data["base_protection"] = driver.branch_protection(base_branch)
    except YanfFail as e:
        failed = e.code
        data["base_protection"] = protection(base_branch, "rulesets")

    def render(r):
        why = f" ({data['stacking_reason']})" if data["stacking_reason"] else ""
        lines = [f"{data['forge']}: authenticated · stacking: {data['stacking']}{why}"]
        lines.extend(_protection_lines(data["base_protection"], failed))
        return "\n".join(lines)

    return Result(data=data, render=render)


def _protection_lines(p, failed):
    """One line for `base_protection`, and a `warning:` line when no rule requires a pull request."""
    head = f"base protection ({p['branch']}, {p['source']}): "
    if failed:
        return [head + f"couldn't be checked ({failed})"]
    labels = (("pull_request_required", "pull request required"), ("force_push_blocked", "force pushes blocked"),
              ("deletion_blocked", "deletion blocked"))
    said = {True: "yes", False: "no", None: "unknown"}
    lines = [head + " · ".join(f"{label}: {said[p[key]]}" for key, label in labels)]
    if p["pull_request_required"] is False:
        lines.append(f"warning: no ruleset requires a pull request for {p['branch']}, so direct pushes to it "
                     "aren't refused by one (classic branch protection isn't read)")
    return lines


def _status(driver, check, task):
    pr = task.meta.get("pr")
    if not pr:
        raise YanfFail(f"{task.ref} has no pull request (`pr`) yet; `yanf forge open {task.ref}` opens one",
                       code="no-pr", ref=task.ref)
    view = driver.view_pr(pr)
    data = {"task": task.ref, "pr": pr, **view, "forge": check["forge"], "stacking": check["stacking"]}

    def render(r):
        review = data["review_decision"] or "no decision"
        return (f"{task.ref}: {data['state']} · review: {review} · ci: {data['ci']} · base: {data['base']}\n"
                f"  {pr}")

    return Result(data=data, render=render)
