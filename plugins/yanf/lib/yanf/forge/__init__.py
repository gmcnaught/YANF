"""`yanf forge`: the code host (design §7).

    yanf forge preflight         is the CLI authenticated; is native stacking available?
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
        return _preflight(driver)
    if task_ref is None:
        raise YanfError(f"usage: yanf forge {action} <task>", code="usage")
    task = repo.get(task_ref)
    if task.type != "task":
        raise YanfError(f"{task.ref} is not a task", code="usage", ref=task.ref)
    if action == "status":
        return _status(driver, preflight(driver), task)
    # The action refuses on local state before any host call, then runs preflight itself.
    return load_action(action).run(repo, driver, task)


def _preflight(driver):
    try:
        data = preflight(driver)
    except YanfFail as e:
        data = {"forge": driver.name, "cli": driver.cli, "authenticated": False, "stacking": None}
        return Result(data=data, errors=[e.as_dict()], failed=True)

    def render(r):
        why = f" ({data['stacking_reason']})" if data["stacking_reason"] else ""
        return f"{data['forge']}: authenticated · stacking: {data['stacking']}{why}"

    return Result(data=data, render=render)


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
