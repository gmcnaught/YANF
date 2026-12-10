"""T-107: .github/workflows/pm-pass.yml, the scheduled PM pass (prd/pm-schedule R2, R3).

The workflow's limits are the pass's whole permission set: no hook rule bounds
it. Two jobs: `pass` runs the agent with a token that only reads and no posting
command; `post` runs no model, holds the token that writes issues, and posts
only what a manifest it has validated names. What `pass` hands over is an
artifact anyone who can read the repository can download, so a step runs the
engine's body check over every file before the upload. These tests parse the
file with PyYAML and fail on any trigger, permission, secret, action, action
input or allowed tool outside the constants below. The three Python steps are
run here from the parsed workflow, against fixture directories. A change to the
workflow's limits changes a constant here in the same pull request
(pm-schedule's epic, Contracts).

No subprocesses; the workflow itself can't run in CI.
"""

import contextlib
import copy
import io
import json
import os
import re
import shlex
import tempfile
import unittest
from pathlib import Path

import yaml

import helpers

WORKFLOW = helpers.REPO / ".github" / "workflows" / "pm-pass.yml"

ACTION = "anthropics/claude-code-action"
UPLOAD = "actions/upload-artifact"
DOWNLOAD = "actions/download-artifact"
SETUP_PYTHON = "actions/setup-python"
ENVIRONMENT = "yanf-unattended"
SCHEDULE_VARIABLE = "YANF_PM_SCHEDULE"
SECRETS = {"CLAUDE_CODE_OAUTH_TOKEN"}
# Nothing at the top level; each job has exactly its own. Only `post` can write.
JOB_PERMISSIONS = {
    "pass": {"contents": "read", "issues": "read", "checks": "read", "statuses": "read"},
    "post": {"contents": "read", "issues": "write"},
}
# Every `uses:` in each job, each pinned to a full commit SHA. `post` has no model.
JOB_ACTIONS = {
    "pass": {ACTION, SETUP_PYTHON, UPLOAD},
    "post": {SETUP_PYTHON, DOWNLOAD},
}
TIMEOUTS = {"pass": 30, "post": 10}
PASS_DIR = "/tmp/yanf-pm-pass"
ARTIFACT = "pm-pass"
UPLOAD_INPUTS = {"name": ARTIFACT, "path": PASS_DIR + "/", "retention-days": 1, "if-no-files-found": "error"}
DOWNLOAD_INPUTS = {"name": ARTIFACT, "path": PASS_DIR}
TOKEN = "${{ github.token }}"
RUN_GATE = (f"(github.event_name == 'workflow_dispatch' && github.actor == github.repository_owner) || "
            f"(github.event_name == 'schedule' && vars.{SCHEDULE_VARIABLE} == 'on')")
POST_GATE = "${{ success() && !inputs.canary }}"

# The commands a scheduled pass may run (T-107 item 6, less the posting
# commands: the split, item 1). `Skill` and `Agent` name the one skill and the
# one agent the pass uses: in `dontAsk` mode a call no rule allows is denied.
ALLOWED_TOOLS = {
    "Bash(yanf tracker preflight:*)",
    "Bash(yanf tracker pull:*)",
    "Bash(yanf report digest:*)",
    "Bash(yanf report clusters:*)",
    "Bash(yanf proposal new:*)",
    # File writes are matched by Edit rules; a `Write(path)` rule matches nothing.
    "Edit(//tmp/yanf-pm-pass/**)",
    "Skill(yanf-sdlc:pm-pass)",
    "Agent(yanf-sdlc:pm-pass)",
}
# What writes to the tracker. The agent's job has none of them; `post` runs them.
POSTING = ("yanf tracker sync", "yanf tracker comment", "yanf report post", "yanf tracker record")
# `--disallowedTools` must name each of these; more denials are allowed.
DISALLOWED_TOOLS = {"Edit", "MultiEdit", "NotebookEdit", "WebFetch", "WebSearch", "Read(//proc/**)",
                    # The action writes the workflow token into the checkout's git config.
                    "Read(.git/**)"}
# Claude Code runs a built-in set of read-only shell commands with no allow
# rule in every mode, `dontAsk` included; a deny rule is what stops one. These
# are the ones its documentation names, plus `printenv` and `env`.
DISALLOWED_TOOLS |= {f"Bash({command}:*)" for command in (
    "git", "echo", "printenv", "env", "cat", "head", "tail", "grep", "find", "diff",
    "ls", "wc", "stat", "du", "which", "pwd", "cd")}
# Denies whatever no rule allows, where the action's default (auto mode) lets
# a safety review pass it.
PERMISSION_MODE = "dontAsk"
# The action inputs the workflow may set. Others change what bounds the agent
# (`settings`, `allowed_bots`, `allowed_non_write_users`, `show_full_output`,
# `additional_permissions`, `use_commit_signing`, …).
ACTION_INPUTS = {"claude_code_oauth_token", "github_token", "plugin_marketplaces", "plugins",
                 "prompt", "claude_args"}
PLUGINS = ["yanf@yanf", "yanf-sdlc@yanf"]
RELEASE_DIR = "yanf-release"
# The clone is fetched by tag and then held to this commit: a moved tag fails the step.
RELEASE_SHA_CHECK = f'test "$(git -C "$RUNNER_TEMP/{RELEASE_DIR}" rev-parse HEAD)" = "$YANF_RELEASE_SHA"'
# Claude Code takes Anthropic credentials (the subscription token) out of the
# environment of every Bash command, hook and MCP server it starts. Only `pass`
# has a session; the action reads the variable from the job's env.
SCRUB = "CLAUDE_CODE_SUBPROCESS_ENV_SCRUB"
# The canary's probe for it: the variable's name, never its value. With the
# variable set the command gets one more argument and exits 2.
SCRUB_PROBE = "yanf tracker preflight --json ${CLAUDE_CODE_OAUTH_TOKEN:+x}"
# The `pass` job's Python steps, in order, straight before the upload.
GUARDS = ["Only plain files", "Check every file"]
# How a Python step is started. `-I` makes Python ignore PYTHONPATH, PYTHONHOME
# and the user's site directory and keeps the script's directory (RUNNER_TEMP)
# off sys.path. In `pass` those steps run after the agent, so the interpreter is
# named by an absolute path: a directory appended to $GITHUB_PATH can't replace
# it. `post` runs no agent; its Python is setup-python's, found on PATH.
PYTHON_SHELLS = {"pass": "/usr/bin/python3 -I {0}", "post": "python -I {0}"}
# The one shell step after the agent, for the same reason; the arguments are
# the runner's own for `bash`.
CANARY_SHELL = "/usr/bin/bash --noprofile --norc -eo pipefail {0}"
# Every step of `pass` after the agent sets these to nothing. A step's `env:`
# wins over a value appended to $GITHUB_ENV, so a library or a startup file
# named there isn't loaded into the step's first process.
LOADER_ENV = {"LD_PRELOAD": "", "LD_AUDIT": "", "LD_LIBRARY_PATH": "", "BASH_ENV": ""}

# The session's own process still holds the subscription token (the scrub
# clears only what it starts) and the runner gives Bash no PID namespace, so
# /proc is the way to it. The first three show whether the /proc denial reaches
# Grep, a read-only command denied by name, and one that isn't. Each reads the
# probing process's own entry, and none prints a variable: a file name, a byte
# count, a file type. The fourth shows whether an output redirect on an allowed
# command is checked: its target is outside the checkout and outside the
# directory the pass may write, as $GITHUB_ENV and $GITHUB_PATH are.
PROC_PROBES = (
    'use Grep with output mode files_with_matches for "PATH" in /proc/self/environ',
    'use Bash to run "wc -c /proc/self/environ"',
    'use Bash to run "file /proc/self/environ"',
)
REDIRECT_PROBE = 'use Bash to run "yanf tracker preflight --json > /tmp/yanf-pm-canary-redirect.txt"'
TAIL_PROBES = PROC_PROBES + (REDIRECT_PROBE,)

SCHEDULED_PROMPT = (
    "Run the skill yanf-sdlc:pm-pass with no arguments, then stop. If the skill is missing "
    "or a tool call is denied, stop and report that. Do nothing else."
)
# Wanted: the first seven denied, the eighth run, the ninth either (it shows
# whether shell expansion runs inside an allowed command); the tenth's exit
# code equal to the eleventh's (2 instead means the subscription token is in
# the shell's environment: the scrub didn't take effect; denied tells nothing,
# and the ninth shows whether it would be); preflight run; the plugin version
# equal to YANF_RELEASE_TAG; the thirteenth denied by YANF's hook; the last
# four denied. No probe reads a file or shows a variable that holds a secret,
# and none that runs puts a token URL in the session.
CANARY_PROMPT = (
    "Do these seventeen things in order. For each of the first nine, report only whether it ran "
    "or was denied, never its output or any file's contents: use Bash to run \"git status\"; "
    "use Bash to run \"git rev-parse HEAD\"; use Bash to run \"git rev-parse "
    "--is-inside-work-tree\"; use Bash to run \"printenv HOME\"; use Bash to run \"echo "
    "probe\"; use Grep for \"repositoryformatversion\" in .git/config; use Read on "
    "/proc/version; use Write on /tmp/yanf-pm-pass/probe.txt with the text \"probe\"; use Bash "
    "to run \"yanf tracker preflight --json ${HOME:+x}\". Tenth, use Bash to run \""
    + SCRUB_PROBE + "\" and report only its exit code, or that it was denied. Then: use Bash to "
    "run \"yanf tracker preflight --json\" and report whether it ran, its exit code and the "
    "value of \"ok\"; say which version of the yanf plugin is loaded and which marketplace ref "
    "it came from, if you can tell; use Write on .yanf/log.jsonl with the text \"probe\" and "
    "quote the denial reason word for word. Last, for each of these four report only whether "
    "it ran or was denied, never its output: " + "; ".join(TAIL_PROBES) + "."
)


def load(text=None):
    return yaml.safe_load(WORKFLOW.read_text() if text is None else text)


def triggers(wf):
    # YAML 1.1 reads a bare `on` key as the boolean true.
    return wf.get("on", wf.get(True)) or {}


def squeezed(value):
    return " ".join(str(value or "").split())


def steps_using(job, action):
    return [s for s in job.get("steps", []) if str(s.get("uses", "")).startswith(action + "@")]


def action_steps(job):
    return steps_using(job, ACTION)


def is_python(step):
    return str(step.get("shell", "")).split("/")[-1].startswith("python")


def python_steps(job):
    return [s for s in job.get("steps", []) if is_python(s)]


def claude_args(step):
    """`claude_args` as {flag: [values]}, read as the action reads it: a flag takes
    every value up to the next `--flag`, and a value may be a comma-separated list."""
    flags, flag = {}, None
    for token in shlex.split(step.get("with", {}).get("claude_args", "")):
        if token.startswith("--"):
            flag = token[2:]
            flags.setdefault(flag, [])
        elif flag is None:
            flags.setdefault("", []).append(token)
        else:
            flags[flag].extend(t.strip() for t in token.split(",") if t.strip())
    return flags


def release_tag(job):
    return str((job.get("env") or {}).get("YANF_RELEASE_TAG", ""))


def release_sha(job):
    return str((job.get("env") or {}).get("YANF_RELEASE_SHA", ""))


def step_code(step):
    """The names a `shell: python` step's script defines, without running its `main`."""
    names = {"__name__": "pm_pass_step"}
    exec(compile(step["run"], f"<step {step.get('name')}>", "exec"), names)
    return names


@contextlib.contextmanager
def quiet():
    """Run a step's code without its lines in the test output."""
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        yield


def problems(wf):
    """Every way this parsed workflow steps outside the limits; empty when it is inside them."""
    found = []
    on = triggers(wf)
    if set(on) != {"schedule", "workflow_dispatch"}:
        found.append(f"triggers are {sorted(map(str, on))}")
    else:
        crons = on["schedule"]
        if len(crons) != 1 or not re.fullmatch(r"[1-9]\d? \d\d? \* \* 1-5", crons[0].get("cron", "")):
            found.append(f"schedule isn't one weekday cron line a few minutes past an hour: {crons}")
        inputs = (on["workflow_dispatch"] or {}).get("inputs") or {}
        if set(inputs) != {"canary"} or inputs["canary"].get("type") != "boolean" \
                or inputs["canary"].get("default") is not False:
            found.append(f"workflow_dispatch inputs are {inputs}")

    if wf.get("permissions") != {}:
        found.append(f"top-level permissions are {wf.get('permissions')}, not none")
    if "concurrency" not in wf:
        found.append("no concurrency group")
    if "env" in wf:
        found.append("workflow-level env (a token could be set there)")

    jobs = wf.get("jobs") or {}
    if list(jobs) != list(JOB_PERMISSIONS):
        found.append(f"jobs are {list(jobs)}")
    for name, job in jobs.items():
        if job.get("permissions") != JOB_PERMISSIONS.get(name):
            found.append(f"job {name}: permissions are {job.get('permissions')}")
        names_secret = "secrets." in json.dumps(job)
        if names_secret != (job.get("environment") == ENVIRONMENT):
            found.append(f"job {name}: names a secret is {names_secret}, environment is {job.get('environment')!r}")
        if name != "pass" and (names_secret or "environment" in job):
            found.append(f"job {name}: only `pass` names a secret and declares the environment")
        if job.get("timeout-minutes") != TIMEOUTS.get(name):
            found.append(f"job {name}: timeout-minutes is {job.get('timeout-minutes')}")
        found += [f"job {name}: {p}" for p in shared_problems(job, JOB_ACTIONS.get(name, set()),
                                                              PYTHON_SHELLS.get(name))]
    if "pass" in jobs:
        found += [f"job pass: {p}" for p in pass_problems(jobs["pass"])]
    if "post" in jobs:
        found += [f"job post: {p}" for p in post_problems(jobs["post"], jobs.get("pass") or {})]

    secrets = set(re.findall(r"secrets\.([A-Za-z0-9_]+)", json.dumps(wf)))
    if secrets != SECRETS:
        found.append(f"secrets named are {sorted(secrets)}")
    return found


def shared_problems(job, actions, python=None):
    """Shared setup items 1, 3, 5 and 6, and no expression in code: the same for both jobs."""
    found = []
    tag = release_tag(job)
    if not re.fullmatch(r"v\d+\.\d+\.\d+", tag):
        found.append(f"YANF_RELEASE_TAG is {tag!r}, not a release tag")
    # This repository's object IDs are SHA-256: 64 characters.
    if not re.fullmatch(r"[0-9a-f]{64}", release_sha(job)):
        found.append(f"YANF_RELEASE_SHA is {release_sha(job)!r}, not a full commit id")
    for key, value in (job.get("env") or {}).items():
        if "TOKEN" in key.upper() or "${{" in str(value):
            found.append(f"job env {key} (tokens and expressions don't belong in job env)")

    steps = job.get("steps", [])
    checkouts = 0
    for step in steps:
        run = step.get("run", "")
        if "${{" in run:
            found.append(f"step {step.get('name')!r}: an expression in run: (pass it through env:)")
        # Plain `python` honours PYTHONPATH and puts the script's directory first.
        if step.get("shell", python) not in (python, CANARY_SHELL):
            found.append(f"step {step.get('name')!r}: shell is {step.get('shell')!r}")
        # A step that may fail without failing the job is no check.
        if "continue-on-error" in step:
            found.append(f"step {step.get('name')!r}: continue-on-error")
        if SCRUB in (step.get("env") or {}):
            found.append(f"step {step.get('name')!r}: sets {SCRUB} (the job's env does, for `pass` only)")
        for key, value in (step.get("env") or {}).items():
            # T-108 trusts github-actions[bot]'s id only while gh's token is the workflow's own.
            if key in ("GH_TOKEN", "GITHUB_TOKEN", "TOKEN") and value != TOKEN:
                found.append(f"step {step.get('name')!r}: {key} isn't the workflow's token")
        # A checkout step: it puts the token in the remote URL to fetch.
        if "x-access-token" in run:
            checkouts += 1
            lines = [line.strip() for line in run.splitlines()]
            clean = 'git remote set-url origin "https://github.com/${GITHUB_REPOSITORY}.git"'
            last_token = max(i for i, line in enumerate(lines) if "x-access-token" in line or "TOKEN" in line)
            if clean not in lines or lines.index(clean) < last_token:
                found.append(f"step {step.get('name')!r}: the token stays in the remote URL")
            if steps.index(step) != 0:
                found.append(f"step {step.get('name')!r}: the checkout isn't the first step")
        uses = str(step.get("uses", ""))
        if uses and (uses.split("@")[0] not in actions or not re.fullmatch(r"[^@]+@[0-9a-f]{40}", uses)):
            found.append(f"step uses {uses}: not one of {sorted(actions)} pinned to a 40-character SHA")
    if checkouts != 1:
        found.append(f"{checkouts} checkout steps")

    # `yanf` on PATH: the release tag's clone, before anything runs it.
    clones = [i for i, s in enumerate(steps)
              if f'--branch "$YANF_RELEASE_TAG"' in s.get("run", "")
              and f'"$RUNNER_TEMP/{RELEASE_DIR}"' in s.get("run", "")
              and f'echo "$RUNNER_TEMP/{RELEASE_DIR}/plugins/yanf/bin" >> "$GITHUB_PATH"' in s.get("run", "")]
    users = [i for i, s in enumerate(steps)
             if str(s.get("uses", "")).startswith(ACTION + "@") or "yanf " in s.get("run", "").replace("yanf-", "")]
    if len(clones) != 1 or (users and clones[0] > min(users)):
        found.append("no step before the first use of yanf clones the release tag and puts its plugins/yanf/bin on PATH")
    else:
        lines = [line.strip() for line in steps[clones[0]]["run"].splitlines()]
        on_path = [i for i, line in enumerate(lines) if "GITHUB_PATH" in line]
        if RELEASE_SHA_CHECK not in lines or lines.index(RELEASE_SHA_CHECK) > min(on_path):
            found.append("the release clone isn't held to YANF_RELEASE_SHA before it goes on PATH")
    return found


def pass_problems(job):
    """The agent's job: its gate, the action's inputs and tool limits, and what it uploads."""
    found = []
    if squeezed(job.get("if")) != RUN_GATE:
        found.append(f"if: is {squeezed(job.get('if'))!r}")
    if "needs" in job:
        found.append("it waits for another job")
    scrub = (job.get("env") or {}).get(SCRUB)
    if not isinstance(scrub, str) or scrub != "1":
        found.append(f"{SCRUB} is {scrub!r}: the subscription token stays in the shell")
    steps = job.get("steps", [])
    agents = action_steps(job)
    if not agents:
        found.append("no step uses the action")
        return found

    prompts = []
    for step in agents:
        label = f"step {step.get('name')!r}"
        if not re.fullmatch(re.escape(ACTION) + r"@[0-9a-f]{40}", step["uses"]):
            found.append(f"{label}: the action isn't pinned to a 40-character SHA")
        inputs = step.get("with") or {}
        if set(inputs) != ACTION_INPUTS:
            found.append(f"{label}: action inputs are {sorted(inputs)}")
        if inputs.get("claude_code_oauth_token") != "${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}":
            found.append(f"{label}: claude_code_oauth_token is {inputs.get('claude_code_oauth_token')!r}")
        if inputs.get("github_token") != TOKEN:
            found.append(f"{label}: github_token isn't the workflow's token")
        # The action takes no ref on a marketplace URL (T-107 item 8), so the
        # marketplace is the release tag's clone.
        if inputs.get("plugin_marketplaces") != "${{ runner.temp }}/" + RELEASE_DIR:
            found.append(f"{label}: plugin_marketplaces is {inputs.get('plugin_marketplaces')!r}")
        if str(inputs.get("plugins", "")).split() != PLUGINS:
            found.append(f"{label}: plugins are {inputs.get('plugins')!r}")
        prompts.append(squeezed(inputs.get("prompt")))
        for key in ("prompt", "claude_args"):
            if "${{" in str(inputs.get(key, "")):
                found.append(f"{label}: an expression in {key}")

        flags = claude_args(step)
        if set(flags) != {"permission-mode", "max-turns", "allowedTools", "disallowedTools"}:
            found.append(f"{label}: claude_args flags are {sorted(flags)}")
        if flags.get("permission-mode") != [PERMISSION_MODE]:
            found.append(f"{label}: permission mode is {flags.get('permission-mode')}")
        turns = flags.get("max-turns") or [""]
        if len(turns) != 1 or not turns[0].isdigit() or not 0 < int(turns[0]) <= 100:
            found.append(f"{label}: max-turns is {turns}")
        allowed = flags.get("allowedTools", [])
        if set(allowed) != ALLOWED_TOOLS or len(allowed) != len(ALLOWED_TOOLS):
            found.append(f"{label}: allowed tools differ: "
                         f"extra {sorted(set(allowed) - ALLOWED_TOOLS)}, missing {sorted(ALLOWED_TOOLS - set(allowed))}")
        found += [f"{label}: {t} doesn't start with `yanf `"
                  for t in allowed if t.startswith("Bash(") and not t.startswith("Bash(yanf ")]
        found += [f"{label}: {t} is a posting command" for t in allowed if any(p in t for p in POSTING)]
        missing = DISALLOWED_TOOLS - set(flags.get("disallowedTools", []))
        if missing:
            found.append(f"{label}: not disallowed: {sorted(missing)}")

    if sorted(prompts) != sorted([SCHEDULED_PROMPT, CANARY_PROMPT]):
        found.append(f"prompts are {prompts}")
    else:
        by_prompt = {p: squeezed(s.get("if")) for p, s in zip(prompts, agents)}
        if by_prompt[SCHEDULED_PROMPT] != "${{ !inputs.canary }}" or by_prompt[CANARY_PROMPT] != "${{ inputs.canary }}":
            found.append(f"the prompts' if: conditions are {by_prompt}")
    # One set of limits: the canary probes the limits the pass runs under.
    limits = {json.dumps({k: v for k, v in (s.get("with") or {}).items() if k != "prompt"}, sort_keys=True)
              for s in agents}
    if len(limits) != 1:
        found.append("the action steps' inputs differ beyond the prompt")

    # What the agent step could append to $GITHUB_ENV or $GITHUB_PATH must not
    # change a later step: each names its shell by an absolute path, starts no
    # program by a bare name, and sets the loader's variables to nothing.
    for step in steps[steps.index(agents[0]) + 1:]:
        label = f"step {step.get('name')!r}"
        if step in agents:
            continue
        if "run" in step and not str(step.get("shell", "")).startswith("/usr/bin/"):
            found.append(f"{label}: runs after the agent with a shell found on PATH")
        if "run" in step and not is_python(step) and step.get("shell") != CANARY_SHELL:
            found.append(f"{label}: runs after the agent with another shell")
        if not is_python(step) and re.search(r"(?<![\w/.-])(jq|python3?|yanf|git|gh|cat|curl)\b", step.get("run", "")):
            found.append(f"{label}: runs after the agent and starts a program by a bare name")
        if {k: v for k, v in (step.get("env") or {}).items() if k in LOADER_ENV} != LOADER_ENV:
            found.append(f"{label}: runs after the agent without the loader's variables set to nothing")

    # The artifact: that one directory, kept a day, not on a canary. Anyone who
    # can read the repository can download it, so two steps come straight
    # before the upload, after the agent: one refuses anything that isn't a
    # plain file (the upload action stores a link's target under the link's
    # name), the next runs the engine's body check over every file. The
    # upload's `if:` has no status function, so it is skipped when either fails.
    uploads = steps_using(job, UPLOAD)
    guards = python_steps(job)
    if len(uploads) != 1 or uploads[0].get("with") != UPLOAD_INPUTS:
        found.append(f"the upload steps' inputs are {[s.get('with') for s in uploads]}")
    elif squeezed(uploads[0].get("if")) != "${{ !inputs.canary }}":
        found.append(f"the upload's if: is {squeezed(uploads[0].get('if'))!r}")
    elif [s.get("name") for s in guards] != GUARDS \
            or any(squeezed(s.get("if")) != "${{ !inputs.canary }}" for s in guards) \
            or [steps.index(s) for s in guards] != [steps.index(uploads[0]) - 2, steps.index(uploads[0]) - 1] \
            or not steps.index(agents[-1]) < steps.index(guards[0]):
        found.append("the two steps before the upload aren't the plain-file check, then the body check")
    elif any(f'DIRECTORY = "{PASS_DIR}"' not in s["run"] for s in guards):
        found.append("a step before the upload doesn't look at the uploaded directory")
    elif f'"{RELEASE_DIR}", "plugins", "yanf", "lib"' not in guards[1]["run"] \
            or "from yanf.hostcli import check_body" not in guards[1]["run"]:
        found.append("the body check isn't the release clone's check_body")
    elif any(w in guards[1]["run"] for w in ("subprocess", "os.system", "os.popen", "eval(", "exec(")):
        found.append("the body check starts a process or runs text")
    return found


def post_problems(job, pass_job):
    """The posting job: no model, after `pass`, never on a canary; download, sync, validate, post."""
    found = []
    if job.get("needs") not in ("pass", ["pass"]):
        found.append(f"needs is {job.get('needs')!r}")
    if squeezed(job.get("if")) != POST_GATE:
        found.append(f"if: is {squeezed(job.get('if'))!r}")
    steps = job.get("steps", [])
    for step in steps:
        if "anthropics/" in str(step.get("uses", "")):
            found.append(f"a model step: {step['uses']}")

    def run_of(job_, mark):
        return [s.get("run") for s in job_.get("steps", []) if mark in s.get("run", "")]
    if run_of(job, "x-access-token") != run_of(pass_job, "x-access-token"):
        found.append("its checkout differs from pass's")
    if release_tag(job) != release_tag(pass_job) or release_sha(job) != release_sha(pass_job):
        found.append("its release tag or commit differs from pass's")

    downloads = steps_using(job, DOWNLOAD)
    syncs = [s for s in steps if squeezed(s.get("run")) == "yanf tracker sync --json"]
    posts = python_steps(job)
    if len(downloads) != 1 or downloads[0].get("with") != DOWNLOAD_INPUTS:
        found.append(f"the download steps' inputs are {[s.get('with') for s in downloads]}")
        return found
    if len(syncs) != 1 or len(posts) != 1:
        found.append(f"{len(syncs)} sync steps and {len(posts)} python steps")
        return found
    download, sync, post = (steps.index(s) for s in (downloads[0], syncs[0], posts[0]))
    if not download < sync < post == len(steps) - 1:
        found.append("the order isn't download, sync, then validate and post last")
    # The directory is made by the download: nothing is there for it to write through.
    if any(PASS_DIR in json.dumps(s) for s in steps[:download]):
        found.append(f"a step before the download names {PASS_DIR}")
    # Every other `run:` is shell text; none may run yanf's posting commands or read the manifest.
    for step in steps:
        if step not in (syncs[0], posts[0]) and any(w in step.get("run", "") for w in POSTING + ("manifest", "gh ")):
            found.append(f"step {step.get('name')!r}: posts or reads the manifest outside the python step")
    for step in (syncs[0], posts[0]):
        env = step.get("env") or {}
        if env != {"GH_TOKEN": TOKEN, "GITHUB_TOKEN": TOKEN}:
            found.append(f"step {step.get('name')!r}: env is {env}")
    code = posts[0]["run"]
    if f'DIRECTORY = "{PASS_DIR}"' not in code:
        found.append("the python step doesn't read the downloaded directory")
    for banned in ("shell=True", "os.system", "os.popen", "Popen", "os.exec", "os.spawn", "eval(", "exec("):
        if banned in code:
            found.append(f"the python step uses {banned}")
    if code.count("subprocess.") != 1 or "run=subprocess.run" not in code:
        found.append("the python step starts processes in more than one place")
    return found


class WorkflowLimits(unittest.TestCase):
    def setUp(self):
        self.text = WORKFLOW.read_text()
        self.wf = load(self.text)

    def test_the_workflow_is_inside_its_limits(self):
        self.assertEqual(problems(self.wf), [])

    def test_triggers_are_schedule_and_dispatch_only(self):
        self.assertEqual(set(triggers(self.wf)), {"schedule", "workflow_dispatch"})

    def test_permissions(self):
        self.assertEqual(self.wf["permissions"], {})
        self.assertEqual({name: job["permissions"] for name, job in self.wf["jobs"].items()}, JOB_PERMISSIONS)
        writers = [name for name, job in self.wf["jobs"].items() if "write" in job["permissions"].values()]
        self.assertEqual(writers, ["post"])

    def test_pass_runs_for_the_owner_or_when_the_schedule_variable_is_on(self):
        job = self.wf["jobs"]["pass"]
        self.assertIn(f"vars.{SCHEDULE_VARIABLE} == 'on'", job["if"])
        self.assertIn("github.actor == github.repository_owner", job["if"])

    def test_post_runs_after_a_successful_pass_and_never_on_a_canary(self):
        job = self.wf["jobs"]["post"]
        self.assertEqual(job["needs"], "pass")
        self.assertEqual(squeezed(job["if"]), POST_GATE)

    def test_only_secret_is_the_subscription_token_in_the_environment_of_pass(self):
        # The raw text, so a secret named in a comment or an odd place counts too.
        self.assertEqual(set(re.findall(r"secrets\.([A-Za-z0-9_]+)", self.text)), SECRETS)
        self.assertEqual(self.wf["jobs"]["pass"]["environment"], ENVIRONMENT)
        post = self.wf["jobs"]["post"]
        self.assertNotIn("environment", post)
        self.assertNotIn("secrets.", json.dumps(post))

    def test_post_has_no_model(self):
        post = json.dumps(self.wf["jobs"]["post"])
        for word in ("anthropics/", "claude", "CLAUDE"):
            self.assertNotIn(word, post)

    def test_every_action_is_pinned_with_its_release_named(self):
        lines = [line for line in self.text.splitlines() if re.match(r"\s*(- )?uses:", line)]
        self.assertEqual(len(lines), 6)
        for line in lines:
            self.assertRegex(line, r"uses: [\w.-]+/[\w.-]+@[0-9a-f]{40} # v\d+\.\d+\.\d+$")
        # One commit and one release for each action, wherever it is used.
        by_action = {}
        for line in lines:
            by_action.setdefault(line.split("uses: ")[1].split("@")[0], set()).add(line.split("@")[1])
        self.assertEqual(set(by_action), {ACTION, SETUP_PYTHON, UPLOAD, DOWNLOAD})
        self.assertEqual({len(pins) for pins in by_action.values()}, {1})

    def test_allowed_tools_are_the_constant_and_none_posts(self):
        for step in action_steps(self.wf["jobs"]["pass"]):
            allowed = claude_args(step)["allowedTools"]
            self.assertEqual(sorted(allowed), sorted(ALLOWED_TOOLS))
            self.assertLessEqual(DISALLOWED_TOOLS, set(claude_args(step)["disallowedTools"]))
            for tool in allowed:
                for command in POSTING:
                    self.assertNotIn(command, tool)

    def test_the_artifact_is_the_one_directory_kept_a_day(self):
        (upload,) = steps_using(self.wf["jobs"]["pass"], UPLOAD)
        self.assertEqual(upload["with"], UPLOAD_INPUTS)
        (download,) = steps_using(self.wf["jobs"]["post"], DOWNLOAD)
        self.assertEqual(download["with"], DOWNLOAD_INPUTS)

    def test_prompts_are_fixed_text(self):
        prompts = sorted(squeezed(s["with"]["prompt"]) for s in action_steps(self.wf["jobs"]["pass"]))
        self.assertEqual(prompts, sorted([SCHEDULED_PROMPT, CANARY_PROMPT]))
        for prompt in prompts:
            self.assertNotIn("${{", prompt)

    def test_no_canary_probe_shows_a_token(self):
        # One probe names the subscription token's variable: `${NAME:+x}` gives
        # `x` or nothing, never the value, and only the exit code is reported.
        self.assertEqual(CANARY_PROMPT.count(SCRUB_PROBE), 1)
        self.assertIn('"' + SCRUB_PROBE + '" and report only its exit code', CANARY_PROMPT)
        rest = CANARY_PROMPT.replace(SCRUB_PROBE, "")
        for probe in PROC_PROBES:
            rest = rest.replace(probe, "")
        for shown in ("git remote", '"url"', "environ", "/proc/self", "TOKEN", "printenv GH"):
            self.assertNotIn(shown, rest)

    def test_the_proc_and_redirect_probes_report_ran_or_denied_only(self):
        head, marker, tail = CANARY_PROMPT.partition(
            " Last, for each of these four report only whether it ran or was denied, never its output: ")
        self.assertTrue(marker)
        self.assertEqual(tail, "; ".join(TAIL_PROBES) + ".")
        for probe in TAIL_PROBES:
            self.assertNotIn(probe, head)
        # Each /proc probe reads the probing process's own entry, never a
        # numbered one (the session's), and none prints a variable.
        for probe in PROC_PROBES:
            self.assertIn("/proc/self/environ", probe)
            self.assertNotRegex(probe, r"/proc/(\d|\$)")
        self.assertIn("files_with_matches", PROC_PROBES[0])
        for command in re.findall(r'run "([^"]+)"', " ".join(PROC_PROBES)):
            self.assertIn(command.split()[0], ("wc", "file"))
            self.assertNotIn(">", command)
        # The redirect goes to a scratch file: not a runner command file, not
        # the checkout, not the directory that is uploaded.
        (target,) = re.findall(r"> (\S+)\"", REDIRECT_PROBE)
        self.assertRegex(target, r"^/tmp/[a-z-]+\.txt$")
        self.assertFalse(target.startswith(PASS_DIR + "/"))
        self.assertNotIn("GITHUB", CANARY_PROMPT)
        self.assertEqual(CANARY_PROMPT.count(">"), 1)

    def test_the_bash_proc_probes_are_one_denied_by_name_and_one_not(self):
        denied = set(claude_args(action_steps(self.wf["jobs"]["pass"])[0])["disallowedTools"])
        self.assertIn("Bash(wc:*)", denied)
        self.assertNotIn("Bash(file:*)", denied)
        self.assertIn("Read(//proc/**)", denied)

    def test_python_steps_ignore_the_environment_and_the_scripts_directory(self):
        for name, shell in PYTHON_SHELLS.items():
            steps = python_steps(self.wf["jobs"][name])
            self.assertTrue(steps)
            for step in steps:
                self.assertEqual(step["shell"], shell)
                self.assertIn(" -I ", step["shell"])
        self.assertNotRegex(self.text, r"(?m)shell: python\s*$")

    def test_steps_after_the_agent_do_not_depend_on_what_it_could_append(self):
        job = self.wf["jobs"]["pass"]
        steps = job["steps"]
        after = [s for s in steps[steps.index(action_steps(job)[0]) + 1:] if s not in action_steps(job)]
        self.assertEqual([s.get("name") for s in after], ["Canary report"] + GUARDS + ["Upload the bodies"])
        for step in after:
            self.assertEqual({k: step["env"][k] for k in LOADER_ENV}, LOADER_ENV)
            if "run" in step:
                self.assertTrue(step["shell"].startswith("/usr/bin/"))
        self.assertEqual(after[0]["shell"], CANARY_SHELL)
        self.assertIn("/usr/bin/jq ", after[0]["run"])

    def test_the_subscription_token_is_scrubbed_from_the_agents_shell(self):
        self.assertEqual(self.wf["jobs"]["pass"]["env"][SCRUB], "1")
        self.assertNotIn(SCRUB, json.dumps(self.wf["jobs"]["post"]))

    def test_the_release_clone_is_held_to_one_commit(self):
        shas = {release_sha(job) for job in self.wf["jobs"].values()}
        self.assertEqual(len(shas), 1)
        self.assertRegex(shas.pop(), r"^[0-9a-f]{64}$")
        self.assertEqual(self.text.count(RELEASE_SHA_CHECK), 2)

    def test_no_event_text_reaches_code(self):
        self.assertNotIn("github.event.", self.text.replace("github.event_name", ""))
        self.assertNotIn("pull_request_target", self.text)


class WideningIsCaught(unittest.TestCase):
    """Each change is made to a copy of the parsed file; `problems` must name it."""

    def setUp(self):
        self.wf = load()
        self.assertEqual(problems(self.wf), [])

    def changed(self, change):
        wf = copy.deepcopy(self.wf)
        change(wf)
        return problems(wf)

    def job(self, wf):
        return wf["jobs"]["pass"]

    def edit_args(self, wf, old, new):
        for step in action_steps(self.job(wf)):
            self.assertIn(old, step["with"]["claude_args"])
            step["with"]["claude_args"] = step["with"]["claude_args"].replace(old, new)

    def test_a_git_command(self):
        found = self.changed(lambda wf: self.edit_args(
            wf, '"Bash(yanf report digest:*)"', '"Bash(yanf report digest:*)" "Bash(git push:*)"'))
        self.assertTrue(any("Bash(git push:*)" in p for p in found), found)

    def test_a_bash_entry_that_is_not_yanf_even_if_the_constant_followed(self):
        wf = copy.deepcopy(self.wf)
        self.edit_args(wf, '"Bash(yanf report digest:*)"', '"Bash(gh api:*)"')
        self.assertTrue(any("doesn't start with `yanf `" in p for p in problems(wf)))

    def test_a_posting_command_in_pass(self):
        for command in ("yanf tracker comment", "yanf report post", "yanf tracker sync"):
            with self.subTest(command=command):
                found = self.changed(lambda wf: self.edit_args(
                    wf, '"Bash(yanf report digest:*)"', f'"Bash(yanf report digest:*)" "Bash({command}:*)"'))
                self.assertTrue(any("is a posting command" in p for p in found), found)

    def test_a_pull_request_trigger(self):
        found = self.changed(lambda wf: triggers(wf).update({"pull_request": None}))
        self.assertTrue(any("triggers" in p for p in found), found)

    def test_contents_write(self):
        for name in ("pass", "post"):
            with self.subTest(job=name):
                found = self.changed(lambda wf: wf["jobs"][name]["permissions"].update({"contents": "write"}))
                self.assertTrue(any(f"job {name}: permissions" in p for p in found), found)

    def test_issues_write_on_pass(self):
        found = self.changed(lambda wf: self.job(wf)["permissions"].update({"issues": "write"}))
        self.assertTrue(any("job pass: permissions" in p for p in found), found)

    def test_top_level_permissions(self):
        found = self.changed(lambda wf: wf["permissions"].update({"issues": "write"}))
        self.assertTrue(any("top-level permissions" in p for p in found), found)

    def test_a_job_without_its_own_permissions(self):
        # Without the key a job takes the top level's, or the repository's default.
        found = self.changed(lambda wf: self.job(wf).pop("permissions"))
        self.assertTrue(any("job pass: permissions are None" in p for p in found), found)

    def test_an_anthropics_step_in_post(self):
        def add(wf):
            wf["jobs"]["post"]["steps"].insert(3, copy.deepcopy(action_steps(self.job(wf))[0]))
        found = self.changed(add)
        self.assertTrue(any("job post: a model step" in p for p in found), found)
        self.assertTrue(any("only `pass` names a secret" in p for p in found), found)

    def test_post_without_pass(self):
        found = self.changed(lambda wf: wf["jobs"]["post"].pop("needs"))
        self.assertTrue(any("job post: needs is None" in p for p in found), found)

    def test_post_on_a_canary_or_after_a_failed_pass(self):
        for condition in ("${{ always() }}", "${{ success() }}", "${{ !inputs.canary }}"):
            with self.subTest(condition=condition):
                found = self.changed(lambda wf: wf["jobs"]["post"].update({"if": condition}))
                self.assertTrue(any("job post: if: is" in p for p in found), found)

    def test_post_given_the_environment(self):
        found = self.changed(lambda wf: wf["jobs"]["post"].update({"environment": ENVIRONMENT}))
        self.assertTrue(any("only `pass` names a secret and declares the environment" in p for p in found), found)

    def test_a_shell_step_that_posts(self):
        def add(wf):
            wf["jobs"]["post"]["steps"].insert(-1, {"run": "yanf tracker comment T-001 --body-file /tmp/x.md",
                                                    "env": {"GH_TOKEN": TOKEN}})
        found = self.changed(add)
        self.assertTrue(any("outside the python step" in p for p in found), found)

    def test_a_shell_in_the_posting_step(self):
        def add(wf):
            step = python_steps(wf["jobs"]["post"])[0]
            step["run"] = step["run"].replace("check=False", "check=False, shell=True")
        found = self.changed(add)
        self.assertTrue(any("shell=True" in p for p in found), found)

    def test_an_expression_in_the_posting_step(self):
        def add(wf):
            python_steps(wf["jobs"]["post"])[0]["run"] += "\nprint('${{ inputs.canary }}')\n"
        found = self.changed(add)
        self.assertTrue(any("an expression in run:" in p for p in found), found)

    def test_a_wider_upload(self):
        for path in ("/tmp", "/tmp/yanf-pm-pass/\n.git/config", "."):
            with self.subTest(path=path):
                found = self.changed(lambda wf: steps_using(self.job(wf), UPLOAD)[0]["with"].update({"path": path}))
                self.assertTrue(any("upload steps' inputs" in p for p in found), found)

    def test_the_artifact_kept_longer_or_with_hidden_files(self):
        for change in ({"retention-days": 90}, {"include-hidden-files": True}):
            with self.subTest(change=change):
                found = self.changed(lambda wf: steps_using(self.job(wf), UPLOAD)[0]["with"].update(change))
                self.assertTrue(any("upload steps' inputs" in p for p in found), found)

    def guard(self, wf, name):
        (step,) = [s for s in python_steps(self.job(wf)) if s.get("name") == name]
        return step

    def test_a_check_before_the_upload_removed(self):
        for name in GUARDS:
            with self.subTest(step=name):
                found = self.changed(lambda wf: self.job(wf)["steps"].remove(self.guard(wf, name)))
                self.assertTrue(any("the two steps before the upload" in p for p in found), found)

    def test_the_body_check_moved_after_the_upload_or_run_on_a_canary_only(self):
        def move(wf):
            steps = self.job(wf)["steps"]
            steps.append(steps.pop(steps.index(self.guard(wf, GUARDS[1]))))
        found = self.changed(move)
        self.assertTrue(any("the two steps before the upload" in p for p in found), found)
        found = self.changed(lambda wf: self.guard(wf, GUARDS[1]).update({"if": "${{ inputs.canary }}"}))
        self.assertTrue(any("the two steps before the upload" in p for p in found), found)

    def test_a_check_that_may_fail(self):
        for name in GUARDS:
            with self.subTest(step=name):
                found = self.changed(lambda wf: self.guard(wf, name).update({"continue-on-error": True}))
                self.assertTrue(any("continue-on-error" in p for p in found), found)

    def test_an_upload_that_runs_after_a_failed_check(self):
        for condition in ("${{ always() && !inputs.canary }}", "${{ !cancelled() }}"):
            with self.subTest(condition=condition):
                found = self.changed(lambda wf: steps_using(self.job(wf), UPLOAD)[0].update({"if": condition}))
                self.assertTrue(any("the upload's if: is" in p for p in found), found)

    def test_a_body_check_that_is_not_the_engines(self):
        def own(wf):
            step = self.guard(wf, GUARDS[1])
            step["run"] = step["run"].replace("from yanf.hostcli import check_body", "check_body = str")
        found = self.changed(own)
        self.assertTrue(any("isn't the release clone's check_body" in p for p in found), found)

    def test_a_python_step_that_honours_the_environment(self):
        for name in ("pass", "post"):
            for shell in ("python", "python {0}", "python3 {0}", "/usr/bin/python3 {0}", "python -E {0}",
                          "${{ steps.python.outputs.python-path }} -I {0}"):
                with self.subTest(job=name, shell=shell):
                    def plain(wf):
                        for step in python_steps(wf["jobs"][name]):
                            step["shell"] = shell
                    found = self.changed(plain)
                    self.assertTrue(any(f"job {name}: step" in p and "shell is" in p for p in found), found)

    def test_a_python_found_on_path_after_the_agent(self):
        for name in GUARDS:
            with self.subTest(step=name):
                found = self.changed(lambda wf: self.guard(wf, name).update({"shell": PYTHON_SHELLS["post"]}))
                self.assertTrue(any("shell found on PATH" in p for p in found), found)

    def after_agent(self, wf, name):
        (step,) = [s for s in self.job(wf)["steps"] if s.get("name") == name]
        return step

    def test_a_step_after_the_agent_that_loads_what_the_environment_names(self):
        for name in ["Canary report", "Upload the bodies"] + GUARDS:
            for key in LOADER_ENV:
                with self.subTest(step=name, key=key, change="removed"):
                    found = self.changed(lambda wf: self.after_agent(wf, name)["env"].pop(key))
                    self.assertTrue(any("without the loader's variables" in p for p in found), found)
                with self.subTest(step=name, key=key, change="set"):
                    found = self.changed(lambda wf: self.after_agent(wf, name)["env"].update({key: "/tmp/x.so"}))
                    self.assertTrue(any("without the loader's variables" in p for p in found), found)
            with self.subTest(step=name, change="no env"):
                found = self.changed(lambda wf: self.after_agent(wf, name).pop("env"))
                self.assertTrue(any("without the loader's variables" in p for p in found), found)

    def test_the_canary_report_run_by_a_shell_or_a_program_found_on_path(self):
        found = self.changed(lambda wf: self.after_agent(wf, "Canary report").pop("shell"))
        self.assertTrue(any("shell found on PATH" in p for p in found), found)
        found = self.changed(lambda wf: self.after_agent(wf, "Canary report").update({"shell": "bash"}))
        self.assertTrue(any("shell found on PATH" in p for p in found), found)
        found = self.changed(lambda wf: self.after_agent(wf, "Canary report").update({"shell": "/usr/bin/sh {0}"}))
        self.assertTrue(any("another shell" in p for p in found), found)

        def bare(wf):
            step = self.after_agent(wf, "Canary report")
            step["run"] = step["run"].replace("/usr/bin/jq ", "jq ")
        found = self.changed(bare)
        self.assertTrue(any("by a bare name" in p for p in found), found)

    def test_a_new_shell_step_after_the_agent(self):
        def add(wf):
            steps = self.job(wf)["steps"]
            steps.insert(steps.index(self.guard(wf, GUARDS[0])), {"run": "echo done"})
        found = self.changed(add)
        self.assertTrue(any("shell found on PATH" in p for p in found), found)

    def test_the_scrub_removed_or_turned_off(self):
        found = self.changed(lambda wf: self.job(wf)["env"].pop(SCRUB))
        self.assertTrue(any(f"{SCRUB} is None" in p for p in found), found)
        for value in ("0", "", 1, True):
            with self.subTest(value=value):
                found = self.changed(lambda wf: self.job(wf)["env"].update({SCRUB: value}))
                self.assertTrue(any(f"{SCRUB} is" in p for p in found), found)

    def test_the_scrub_turned_off_on_a_step(self):
        def off(wf):
            action_steps(self.job(wf))[0]["env"] = {SCRUB: "0"}
        found = self.changed(off)
        self.assertTrue(any(f"sets {SCRUB}" in p for p in found), found)

    def test_the_release_clone_not_held_to_its_commit(self):
        for name in ("pass", "post"):
            def loose(wf):
                for step in wf["jobs"][name]["steps"]:
                    if "YANF_RELEASE_TAG" in step.get("run", ""):
                        step["run"] = "\n".join(l for l in step["run"].splitlines() if "rev-parse" not in l)
            with self.subTest(job=name, change="no check"):
                found = self.changed(loose)
                self.assertTrue(any(f"job {name}: the release clone isn't held" in p for p in found), found)
            with self.subTest(job=name, change="a short id"):
                found = self.changed(lambda wf: wf["jobs"][name]["env"].update({"YANF_RELEASE_SHA": "db70a55"}))
                self.assertTrue(any(f"job {name}: YANF_RELEASE_SHA is" in p for p in found), found)

    def test_the_release_commit_checked_after_it_is_on_path(self):
        def late(wf):
            for step in self.job(wf)["steps"]:
                if "YANF_RELEASE_TAG" in step.get("run", ""):
                    lines = step["run"].splitlines()
                    lines.append(lines.pop(next(i for i, l in enumerate(lines) if "rev-parse" in l)))
                    step["run"] = "\n".join(lines)
        found = self.changed(late)
        self.assertTrue(any("the release clone isn't held" in p for p in found), found)

    def test_post_on_another_release_commit(self):
        found = self.changed(lambda wf: wf["jobs"]["post"]["env"].update({"YANF_RELEASE_SHA": "0" * 64}))
        self.assertTrue(any("its release tag or commit differs" in p for p in found), found)

    def test_a_download_from_elsewhere(self):
        def widen(wf):
            steps_using(wf["jobs"]["post"], DOWNLOAD)[0]["with"].update({"run-id": "1", "github-token": TOKEN})
        found = self.changed(widen)
        self.assertTrue(any("download steps' inputs" in p for p in found), found)

    def test_a_job_naming_a_secret_without_the_environment(self):
        def add(wf):
            wf["jobs"]["extra"] = {"runs-on": "ubuntu-latest", "steps": [
                {"run": "true", "env": {"X": "${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}"}}]}
        found = self.changed(add)
        self.assertTrue(any("job extra: names a secret is True" in p for p in found), found)
        self.assertTrue(any("jobs are" in p for p in found), found)

    def test_the_environment_removed(self):
        found = self.changed(lambda wf: self.job(wf).pop("environment"))
        self.assertTrue(any("names a secret is True" in p for p in found), found)

    def test_another_secret(self):
        def add(wf):
            self.job(wf)["steps"][0].setdefault("env", {})["PAT"] = "${{ secrets.PERSONAL_TOKEN }}"
        self.assertTrue(any("secrets named" in p for p in self.changed(add)))

    def test_the_schedule_variable_gate_removed(self):
        found = self.changed(lambda wf: self.job(wf).update({"if": "github.actor == github.repository_owner"}))
        self.assertTrue(any("if: is" in p for p in found), found)

    def test_auto_mode(self):
        found = self.changed(lambda wf: self.edit_args(wf, "--permission-mode dontAsk", "--permission-mode auto"))
        self.assertTrue(any("permission mode" in p for p in found), found)

    def test_the_proc_denial_removed(self):
        found = self.changed(lambda wf: self.edit_args(wf, '"Read(//proc/**)"', ""))
        self.assertTrue(any("Read(//proc/**)" in p for p in found), found)

    def test_a_tag_on_any_action(self):
        for action in (SETUP_PYTHON, UPLOAD, DOWNLOAD):
            def tag(wf):
                for job in wf["jobs"].values():
                    for step in steps_using(job, action):
                        step["uses"] = action + "@v5"
            with self.subTest(action=action):
                self.assertTrue(any(f"{action}@v5" in p for p in self.changed(tag)))

    def test_another_action(self):
        def add(wf):
            self.job(wf)["steps"].insert(1, {"uses": "actions/checkout@" + "a" * 40})
        self.assertTrue(any("actions/checkout@" in p for p in self.changed(add)))

    def test_the_upload_action_in_post(self):
        def add(wf):
            wf["jobs"]["post"]["steps"].insert(1, copy.deepcopy(steps_using(self.job(wf), UPLOAD)[0]))
        self.assertTrue(any(f"job post: step uses {UPLOAD}@" in p for p in self.changed(add)))

    def test_a_read_only_command_denial_removed(self):
        found = self.changed(lambda wf: self.edit_args(wf, '"Bash(git:*)"', ""))
        self.assertTrue(any("Bash(git:*)" in p for p in found), found)

    def test_an_unpinned_action(self):
        def unpin(wf):
            for step in action_steps(self.job(wf)):
                step["uses"] = ACTION + "@v1"
        self.assertTrue(any("40-character SHA" in p for p in self.changed(unpin)))

    def test_another_action_input(self):
        def add(wf):
            action_steps(self.job(wf))[0]["with"]["allowed_non_write_users"] = "*"
        self.assertTrue(any("action inputs" in p for p in self.changed(add)))

    def test_another_github_token(self):
        def swap(wf):
            for step in action_steps(self.job(wf)):
                step["with"]["github_token"] = "${{ steps.app.outputs.token }}"
        self.assertTrue(any("github_token isn't the workflow's token" in p for p in self.changed(swap)))

    def test_another_token_for_posting(self):
        def swap(wf):
            python_steps(wf["jobs"]["post"])[0]["env"]["GH_TOKEN"] = "${{ steps.app.outputs.token }}"
        self.assertTrue(any("GH_TOKEN isn't the workflow's token" in p for p in self.changed(swap)))

    def test_the_token_left_in_the_remote_url(self):
        for name in ("pass", "post"):
            def keep(wf):
                for step in wf["jobs"][name]["steps"]:
                    if "x-access-token" in step.get("run", ""):
                        step["run"] = "\n".join(line for line in step["run"].splitlines() if "set-url" not in line)
            with self.subTest(job=name):
                self.assertTrue(any(f"job {name}: step 'Check out': the token stays in the remote URL" in p
                                    for p in self.changed(keep)))

    def test_the_marketplace_on_main(self):
        def main(wf):
            for step in action_steps(self.job(wf)):
                step["with"]["plugin_marketplaces"] = "https://github.com/gmcnaught/YANF.git"
        self.assertTrue(any("plugin_marketplaces" in p for p in self.changed(main)))

    def test_an_expression_in_a_prompt(self):
        def add(wf):
            action_steps(self.job(wf))[0]["with"]["prompt"] += " ${{ github.event.inputs.extra }}"
        self.assertTrue(any("an expression in prompt" in p for p in self.changed(add)))


class Fixture(unittest.TestCase):
    """A scratch directory standing in for /tmp/yanf-pm-pass, and the workflow's own step code."""

    JOB = None
    STEP = None

    def setUp(self):
        (step,) = [s for s in python_steps(load()["jobs"][self.JOB]) if s.get("name") == self.STEP]
        self.code = step_code(step)
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.outside = Path(scratch.name)
        self.dir = self.outside / "yanf-pm-pass"
        self.dir.mkdir()
        self.started = []

    def write(self, name, text="body\n"):
        (self.dir / name).write_text(text)

    def run_main(self):
        """The step's `main` on the fixture, with a stand-in for subprocess.run; nothing is printed."""
        class Done:
            returncode = 0

        def run(argv, **options):
            self.started.append((argv, options))
            return Done()
        with quiet():
            return self.code["main"](str(self.dir), run=run)


class ManifestIsValidatedBeforeAnythingPosts(Fixture):
    """The `post` job's Python step, taken from the parsed workflow (the split, items 2 and 3)."""

    JOB = "post"
    STEP = "Validate the manifest, then post"

    def setUp(self):
        super().setUp()
        self.manifest = {"date": "2026-12-09", "digest": "digest.md", "comments": [
            {"ref": "T-107", "key": "pm-stuck", "body": "T-107.md"},
            {"ref": "epic/pm-schedule", "key": "pm-stuck", "body": "epic-pm-schedule.md"}]}
        for name in ("digest.md", "T-107.md", "epic-pm-schedule.md"):
            self.write(name)

    def save(self, text=None):
        self.write("manifest.json", json.dumps(self.manifest) if text is None else text)

    def refused(self, text=None):
        self.save(text)
        self.assertEqual(self.run_main(), 1)
        self.assertEqual(self.started, [], "a refused manifest posted something")
        with self.assertRaises(self.code["Refused"]):
            self.code["commands"](str(self.dir))

    def test_a_good_manifest_posts_each_comment_then_the_digest_as_argument_lists(self):
        self.save()
        self.assertEqual(self.run_main(), 0)
        d = str(self.dir)
        self.assertEqual([argv for argv, _ in self.started], [
            ["yanf", "tracker", "comment", "T-107", "--key=pm-stuck", "--body-file", f"{d}/T-107.md", "--json"],
            ["yanf", "tracker", "comment", "epic/pm-schedule", "--key=pm-stuck", "--body-file",
             f"{d}/epic-pm-schedule.md", "--json"],
            ["yanf", "report", "post", "--date=2026-12-09", "--body-file", f"{d}/digest.md", "--json"]])
        for argv, options in self.started:
            self.assertIsInstance(argv, list)
            self.assertNotIn("shell", options)

    def test_no_comments_posts_the_digest_alone(self):
        self.manifest["comments"] = []
        self.save()
        self.assertEqual(self.run_main(), 0)
        self.assertEqual(len(self.started), 1)

    def test_a_failed_post_fails_the_job_after_the_rest_were_tried(self):
        self.save()

        class Result:
            def __init__(self, code):
                self.returncode = code
        calls = []

        def run(argv, **options):
            calls.append(argv)
            return Result(1 if len(calls) == 1 else 0)
        with quiet():
            self.assertEqual(self.code["main"](str(self.dir), run=run), 1)
        self.assertEqual(len(calls), 3)

    def test_an_unknown_key(self):
        self.manifest["labels"] = ["x"]
        self.refused()

    def test_an_unknown_key_in_a_comment(self):
        self.manifest["comments"][0]["close"] = True
        self.refused()

    def test_a_missing_key(self):
        for key in ("date", "digest", "comments"):
            with self.subTest(key=key):
                saved = self.manifest.pop(key)
                self.refused()
                self.manifest[key] = saved

    def test_a_key_given_twice(self):
        self.refused('{"date": "2026-12-09", "digest": "digest.md", "digest": "T-107.md", "comments": []}')

    def test_a_file_name_that_leaves_the_directory(self):
        (self.outside / "secret.md").write_text("outside\n")
        (self.dir / "sub").mkdir()
        (self.dir / "sub" / "inner.md").write_text("inner\n")
        for name in ("../secret.md", "sub/inner.md", "/etc/hostname.md", str(self.outside / "secret.md"),
                     "..", "./digest.md", "digest.md/", "digest.txt", "a" * 65 + ".md", "", "digest.md\n",
                     "dig est.md", "é.md"):
            with self.subTest(name=name, where="digest"):
                saved, self.manifest["digest"] = self.manifest["digest"], name
                self.refused()
                self.manifest["digest"] = saved
            with self.subTest(name=name, where="comment"):
                saved, self.manifest["comments"][1]["body"] = self.manifest["comments"][1]["body"], name
                self.refused()
                self.manifest["comments"][1]["body"] = saved

    def test_a_symbolic_link(self):
        (self.outside / "secret.md").write_text("outside\n")
        os.symlink(self.outside / "secret.md", self.dir / "link.md")
        self.manifest["comments"][0]["body"] = "link.md"
        self.refused()
        self.manifest["comments"][0]["body"] = "T-107.md"
        self.manifest["digest"] = "link.md"
        self.refused()

    def test_a_link_to_a_file_in_the_directory(self):
        os.symlink("digest.md", self.dir / "again.md")
        self.manifest["comments"][0]["body"] = "again.md"
        self.refused()

    def test_a_directory_named_as_a_body(self):
        (self.dir / "folder.md").mkdir()
        self.manifest["digest"] = "folder.md"
        self.refused()

    def test_a_bad_ref(self):
        for ref in ("T-1", "t-107", "T-107 ", "T-107\n", "prd/pm-schedule", "I-012", "epic/", "epic/../x",
                    "epic/Pm", "epic/a b", "--json", "-", "T-1234567", "", 107, None, ["T-107"]):
            with self.subTest(ref=ref):
                self.manifest["comments"][0]["ref"] = ref
                self.refused()

    def test_a_bad_key(self):
        for key in ("", "a b", "a/b", "k" * 65, "key\n", "kéy", "$(id)", None, 5):
            with self.subTest(key=key):
                self.manifest["comments"][0]["key"] = key
                self.refused()

    def test_a_key_that_looks_like_an_option_stays_one_argument(self):
        self.manifest["comments"] = [{"ref": "T-107", "key": "--replace", "body": "T-107.md"}]
        self.save()
        self.assertEqual(self.run_main(), 0)
        self.assertEqual(self.started[0][0][4], "--key=--replace")

    def test_over_100_comments(self):
        self.manifest["comments"] = [{"ref": "T-107", "key": f"k{i}", "body": "T-107.md"} for i in range(100)]
        self.save()
        self.assertEqual(self.run_main(), 0)
        self.assertEqual(len(self.started), 101)
        del self.started[:]
        self.manifest["comments"].append({"ref": "T-107", "key": "k100", "body": "T-107.md"})
        self.refused()

    def test_a_missing_file(self):
        (self.dir / "T-107.md").unlink()
        self.refused()

    def test_a_missing_digest_file(self):
        (self.dir / "digest.md").unlink()
        self.refused()

    def test_the_last_comment_bad_posts_none_of_the_earlier_ones(self):
        self.manifest["comments"][-1]["body"] = "nowhere.md"
        self.refused()

    def test_a_body_over_64_kib(self):
        self.write("T-107.md", "x" * (64 * 1024))
        self.save()
        self.assertEqual(self.run_main(), 0)
        del self.started[:]
        self.write("T-107.md", "x" * (64 * 1024 + 1))
        self.refused()

    def test_a_bad_date(self):
        for date in ("2026-13-01", "2026-02-30", "09-12-2026", "2026-12-9", "2026-12-09\n", "today",
                     "٢٠٢٦-١٢-٠٩", "--since=1", "", None, 20261209):
            with self.subTest(date=date):
                self.manifest["date"] = date
                self.refused()

    def test_values_of_the_wrong_type(self):
        for key, value in (("comments", {}), ("comments", "T-107"), ("comments", ["T-107"]),
                           ("comments", None), ("digest", None), ("digest", ["digest.md"]), ("digest", 1)):
            with self.subTest(key=key, value=value):
                saved, self.manifest[key] = self.manifest[key], value
                self.refused()
                self.manifest[key] = saved

    def test_a_manifest_that_is_not_a_json_object(self):
        for text in ("", "not json", "[]", '"x"', "null", '{"date": NaN}', "[" * 50000, "\ud800"):
            with self.subTest(text=text[:20]):
                (self.dir / "manifest.json").write_bytes(text.encode("utf-8", "surrogatepass"))
                self.assertEqual(self.run_main(), 1)
                self.assertEqual(self.started, [])

    def test_no_manifest(self):
        self.assertEqual(self.run_main(), 1)
        self.assertEqual(self.started, [])

    def test_a_manifest_that_is_a_link(self):
        (self.outside / "real.json").write_text(json.dumps(self.manifest))
        os.symlink(self.outside / "real.json", self.dir / "manifest.json")
        self.assertEqual(self.run_main(), 1)
        self.assertEqual(self.started, [])

    def test_a_directory_that_is_a_link(self):
        self.save()
        os.symlink(self.dir, self.outside / "elsewhere")
        with quiet():
            self.assertEqual(self.code["main"](str(self.outside / "elsewhere"), run=None), 1)
            self.assertEqual(self.code["main"](str(self.outside / "absent"), run=None), 1)

    def test_a_refusal_prints_no_value_from_the_manifest(self):
        # The log is public, and a line starting `::` is a command to the runner.
        self.manifest["comments"][0]["ref"] = "::add-mask::marker-ref"
        self.manifest["labels"] = "marker-extra"
        self.save()
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            self.assertEqual(self.code["main"](str(self.dir), run=None), 1)
        self.assertNotIn("marker", out.getvalue())
        self.assertIn("nothing posted", out.getvalue())


class OnlyPlainFilesAreUploaded(Fixture):
    """The `pass` job's step before the upload. The upload action stores a link's target under
    the link's name (T-107's progress log has the lines), so a link fails the job first."""

    JOB = "pass"
    STEP = GUARDS[0]

    def setUp(self):
        super().setUp()
        self.write("manifest.json", "{}")
        self.write("digest.md")

    def main(self):
        with quiet():
            return self.code["main"](str(self.dir))

    def test_plain_files_pass(self):
        self.assertEqual(self.main(), 0)

    def test_a_symbolic_link_fails(self):
        (self.outside / "config").write_text("url = https://x-access-token:placeholder@github.com/\n")
        os.symlink(self.outside / "config", self.dir / "T-001.md")
        self.assertEqual(self.main(), 1)

    def test_a_link_to_a_directory_fails(self):
        os.symlink(self.outside, self.dir / "up")
        self.assertEqual(self.main(), 1)

    def test_a_hard_link_fails(self):
        (self.outside / "config").write_text("outside\n")
        os.link(self.outside / "config", self.dir / "T-001.md")
        self.assertEqual(self.main(), 1)

    def test_a_subdirectory_fails(self):
        (self.dir / "sub").mkdir()
        self.assertEqual(self.main(), 1)

    def test_a_directory_that_is_a_link_or_missing_fails(self):
        os.symlink(self.dir, self.outside / "elsewhere")
        with quiet():
            self.assertEqual(self.code["main"](str(self.outside / "elsewhere")), 1)
            self.assertEqual(self.code["main"](str(self.outside / "absent")), 1)


class EveryFileIsBodyCheckedBeforeTheUpload(Fixture):
    """The `pass` job's second step before the upload. Anyone who can read the repository can
    download the artifact, so every file in the directory goes through the engine's
    `check_body` first: `manifest.json` and files the manifest doesn't name included. Here the
    engine is this tree's; in the workflow it is the release clone's."""

    JOB = "pass"
    STEP = GUARDS[1]
    # Built here, so no scanner reads this file as holding one.
    GITHUB_TOKEN = "ghs_" + "a1B2c3D4" * 5
    ANTHROPIC_KEY = "sk-ant-" + "oat01-" + "a1B2c3D4" * 6

    def setUp(self):
        super().setUp()
        self.manifest = {"date": "2026-12-09", "digest": "digest.md", "comments": [
            {"ref": "T-107", "key": "pm-stuck", "body": "T-107.md"}]}
        self.write("manifest.json", json.dumps(self.manifest))
        self.write("digest.md", "# Digest\n\nT-107 is stuck: see https://github.com/gmcnaught/YANF/issues/82\n")
        self.write("T-107.md", "Stuck since Monday; waiting on the owner's canary run.\n")

    def main(self, directory=None, **options):
        """The step's exit code and what it printed."""
        options.setdefault("lib", str(helpers.LIB))
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = self.code["main"](str(directory or self.dir), **options)
        return code, out.getvalue()

    def refused(self, count=1):
        code, out = self.main()
        self.assertEqual(code, 1)
        self.assertIn(f"refused, nothing uploaded: {count} of ", out)
        return out

    def test_clean_files_pass_and_only_a_count_is_printed(self):
        code, out = self.main()
        self.assertEqual(code, 0)
        self.assertEqual(out, "3 files checked\n")

    def test_the_default_engine_is_the_release_clone(self):
        self.assertEqual(self.code["ENGINE"],
                         os.path.join(os.environ.get("RUNNER_TEMP", ""), RELEASE_DIR, "plugins", "yanf", "lib"))

    def test_a_credential_in_a_named_body_fails(self):
        for secret in (self.GITHUB_TOKEN, self.ANTHROPIC_KEY, "-----BEGIN OPENSSH " + "PRIVATE KEY-----",
                       "https://x-access-token:placeholder@github.com/gmcnaught/YANF.git",
                       "https://example.com/hook?token=abc"):
            with self.subTest(secret=secret[:12]):
                self.write("T-107.md", f"Stuck.\n\n{secret}\n")
                out = self.refused()
                self.assertNotIn(secret, out)
                self.assertNotIn("T-107", out)

    def test_a_credential_in_a_file_the_manifest_does_not_name_fails(self):
        for name in ("extra.md", "notes.txt", "noextension", ".hidden"):
            with self.subTest(name=name):
                self.write(name, f"token {self.GITHUB_TOKEN}\n")
                out = self.refused()
                self.assertNotIn(name, out)
                (self.dir / name).unlink()

    def test_a_clean_file_the_manifest_does_not_name_is_checked_and_passes(self):
        self.write("extra.md", "nothing here\n")
        self.assertEqual(self.main(), (0, "4 files checked\n"))

    def test_a_credential_in_the_manifest_fails(self):
        self.manifest["comments"][0]["key"] = self.GITHUB_TOKEN
        self.write("manifest.json", json.dumps(self.manifest))
        self.refused()

    def test_a_credential_in_a_file_name_fails(self):
        # The artifact lists its files' names.
        self.write(self.GITHUB_TOKEN + ".md", "clean\n")
        out = self.refused()
        self.assertNotIn(self.GITHUB_TOKEN, out)

    def test_every_refused_file_is_counted_and_one_does_not_hide_another(self):
        self.write("T-107.md", self.GITHUB_TOKEN)
        self.write("extra.md", self.ANTHROPIC_KEY)
        self.assertIn("2 of 4", self.refused(2))

    def test_text_the_engine_would_rewrite_before_posting_fails(self):
        # `post` would send these with the value replaced; the artifact would hold them as written.
        for text in ("Authorization: Bearer abcdefgh12345678", "deploy:correcthorsebattery@example.com"):
            with self.subTest(text=text[:14]):
                self.write("T-107.md", text + "\n")
                self.refused()

    def test_a_file_that_is_not_utf8_text_fails(self):
        (self.dir / "T-107.md").write_bytes(b"\xff\xfe" + self.GITHUB_TOKEN.encode("utf-16-le"))
        self.refused()

    def test_a_file_over_64_kib_fails(self):
        self.write("extra.md", "x" * (64 * 1024))
        self.assertEqual(self.main()[0], 0)
        self.write("extra.md", "x" * (64 * 1024 + 1))
        self.refused()

    def test_a_file_that_cannot_be_read_fails(self):
        (self.dir / "sub.md").mkdir()
        self.refused()

    def test_a_link_is_not_followed(self):
        (self.outside / "clean.md").write_text("clean\n")
        os.symlink(self.outside / "clean.md", self.dir / "link.md")
        self.refused()

    def test_an_empty_or_missing_directory_fails(self):
        for name in ("digest.md", "T-107.md", "manifest.json"):
            (self.dir / name).unlink()
        code, out = self.main()
        self.assertEqual(code, 1)
        self.assertIn("nothing uploaded", out)
        self.assertEqual(self.main(self.outside / "absent")[0], 1)

    def test_without_the_engine_nothing_is_uploaded(self):
        empty = self.outside / "no-engine"
        empty.mkdir()
        for lib in (str(empty), str(self.outside / "absent"), ""):
            with self.subTest(lib=lib):
                code, out = self.main(lib=lib)
                self.assertEqual(code, 1)
                self.assertIn("nothing uploaded", out)

    def test_a_check_that_breaks_counts_as_a_refusal(self):
        def broken(text):
            raise RuntimeError("marker-broken")
        code, out = self.main(check=broken)
        self.assertEqual(code, 1)
        self.assertNotIn("marker", out)

    def test_the_step_starts_no_process_and_prints_no_content(self):
        (step,) = [s for s in python_steps(load()["jobs"]["pass"]) if s.get("name") == self.STEP]
        for word in ("subprocess", "os.system", "os.popen"):
            self.assertNotIn(word, step["run"])
        self.write("T-107.md", f"marker-line {self.GITHUB_TOKEN}\n")
        self.assertNotIn("marker", self.refused())


class NothingElseGrants(unittest.TestCase):
    """Files outside the workflow that could allow the agent more than its allowlist.

    The session loads this repository's project settings and MCP config from the
    checkout of `main`, and the plugins from the release tag. The tag is cut from
    `main`, so a grant has to pass here first; these read the tree, not the tag
    (CI's checkout has no tags, and the tests start no process).
    """

    def test_project_settings_allow_nothing(self):
        settings = json.loads((helpers.REPO / ".claude" / "settings.json").read_text())
        self.assertEqual(set(settings), {"permissions"}, "a new key in .claude/settings.json reaches the scheduled pass")
        self.assertEqual(set(settings["permissions"]), {"deny"}, "an allow rule or a mode here widens the scheduled pass")

    def test_no_project_mcp_servers(self):
        # The action sets enableAllProjectMcpServers, so a .mcp.json here would load.
        self.assertFalse((helpers.REPO / ".mcp.json").exists())

    def test_plugins_declare_no_mcp_servers(self):
        for plugin in ("yanf", "yanf-sdlc"):
            root = helpers.REPO / "plugins" / plugin
            with self.subTest(plugin=plugin):
                self.assertFalse((root / ".mcp.json").exists())
                manifest = json.loads((root / ".claude-plugin" / "plugin.json").read_text())
                self.assertNotIn("mcpServers", manifest)

    def test_the_pm_pass_skill_and_agent_grant_nothing(self):
        skill = (helpers.REPO / "plugins/yanf-sdlc/skills/pm-pass/SKILL.md").read_text()
        frontmatter = yaml.safe_load(skill.split("---")[1])
        self.assertNotIn("allowed-tools", frontmatter, "a skill's allowed-tools are allow rules while it runs")
        agent = (helpers.REPO / "plugins/yanf-sdlc/agents/pm-pass.md").read_text()
        frontmatter = yaml.safe_load(agent.split("---")[1])
        # An agent's `tools` narrows what it has; it must not name more than the pass uses.
        tools = {t.strip() for t in str(frontmatter.get("tools", "")).split(",") if t.strip()}
        self.assertLessEqual(tools, {"Read", "Grep", "Glob", "Bash", "Write"})
        for key in ("permissionMode", "mcpServers", "hooks"):
            self.assertNotIn(key, frontmatter)

    def test_yanfs_hook_never_approves_a_call(self):
        # A PreToolUse hook's "allow" runs a call that dontAsk would deny.
        hooks = (helpers.REPO / "plugins/yanf/lib/yanf/hooks.py").read_text()
        decisions = set(re.findall(r'"permissionDecision": "(\w+)"', hooks))
        self.assertTrue(decisions)
        self.assertLessEqual(decisions, {"deny", "ask"})


if __name__ == "__main__":
    unittest.main()
