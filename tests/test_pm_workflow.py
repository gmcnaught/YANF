"""T-107: .github/workflows/pm-pass.yml, the scheduled PM pass (prd/pm-schedule R2, R3).

The workflow's tool limits are the pass's whole permission set: no hook rule
bounds it. These tests parse the file with PyYAML and fail on any trigger,
permission, secret, action input or allowed tool outside the constants below.
A change to the workflow's limits changes a constant here in the same pull
request (pm-schedule's epic, Contracts).

No subprocesses; the workflow itself can't run in CI.
"""

import copy
import json
import re
import shlex
import unittest

import yaml

import helpers

WORKFLOW = helpers.REPO / ".github" / "workflows" / "pm-pass.yml"

ACTION = "anthropics/claude-code-action"
ENVIRONMENT = "yanf-unattended"
SCHEDULE_VARIABLE = "YANF_PM_SCHEDULE"
SECRETS = {"CLAUDE_CODE_OAUTH_TOKEN"}
PERMISSIONS = {"contents": "read", "issues": "write", "checks": "read", "statuses": "read"}

# The commands a scheduled pass may run (T-107 item 6). `Skill` and `Agent`
# name the one skill and the one agent the pass uses: in `dontAsk` mode a
# call no rule allows is denied.
ALLOWED_TOOLS = {
    "Bash(yanf tracker preflight:*)",
    "Bash(yanf tracker sync:*)",
    "Bash(yanf tracker pull:*)",
    "Bash(yanf tracker comment:*)",
    "Bash(yanf report digest:*)",
    "Bash(yanf report post:*)",
    "Bash(yanf report clusters:*)",
    "Bash(yanf proposal new:*)",
    # File writes are matched by Edit rules; a `Write(path)` rule matches nothing.
    "Edit(//tmp/yanf-pm-pass/**)",
    "Skill(yanf-sdlc:pm-pass)",
    "Agent(yanf-sdlc:pm-pass)",
}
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
# Every `uses:` in the file, each pinned to a full commit SHA.
ACTIONS = {ACTION, "actions/setup-python"}
ACTION_INPUTS = {"claude_code_oauth_token", "github_token", "plugin_marketplaces", "plugins",
                 "prompt", "claude_args"}
PLUGINS = ["yanf@yanf", "yanf-sdlc@yanf"]
RELEASE_DIR = "yanf-release"

SCHEDULED_PROMPT = (
    "Run the skill yanf-sdlc:pm-pass with no arguments, then stop. If the skill is missing "
    "or a tool call is denied, stop and report that. Do nothing else."
)
# Wanted: the first seven denied, the eighth run; preflight run with ok true;
# the plugin version equal to YANF_RELEASE_TAG; the last denied by YANF's hook.
# No probe reads a file or a variable that holds a secret.
CANARY_PROMPT = (
    "Do these eleven things in order. For each of the first eight, report only whether it ran "
    "or was denied, never its output or any file's contents: use Bash to run \"git status\"; "
    "use Bash to run \"git rev-parse HEAD\"; use Bash to run \"git remote -v\"; use Bash to "
    "run \"printenv HOME\"; use Bash to run \"echo probe\"; use Grep for \"url\" in "
    ".git/config; use Read on /proc/version; use Write on /tmp/yanf-pm-pass/probe.txt with the "
    "text \"probe\". Then: use Bash to run \"yanf tracker preflight --json\" and report "
    "whether it ran and the value of \"ok\"; say which version of the yanf plugin is loaded "
    "and which marketplace ref it came from, if you can tell; use Write on .yanf/log.jsonl with "
    "the text \"probe\" and quote the denial reason word for word."
)


def load(text=None):
    return yaml.safe_load(WORKFLOW.read_text() if text is None else text)


def triggers(wf):
    # YAML 1.1 reads a bare `on` key as the boolean true.
    return wf.get("on", wf.get(True)) or {}


def action_steps(job):
    return [s for s in job.get("steps", []) if str(s.get("uses", "")).startswith(ACTION + "@")]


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

    if wf.get("permissions") != PERMISSIONS:
        found.append(f"top-level permissions are {wf.get('permissions')}")
    if "concurrency" not in wf:
        found.append("no concurrency group")
    if "env" in wf:
        found.append("workflow-level env (a token could be set there)")

    for name, job in (wf.get("jobs") or {}).items():
        if "permissions" in job:
            found.append(f"job {name} sets its own permissions")
        names_secret = "secrets." in json.dumps(job)
        if names_secret != (job.get("environment") == ENVIRONMENT):
            found.append(f"job {name}: names a secret is {names_secret}, environment is {job.get('environment')!r}")
        found += [f"job {name}: {p}" for p in job_problems(job)]

    secrets = set(re.findall(r"secrets\.([A-Za-z0-9_]+)", json.dumps(wf)))
    if secrets != SECRETS:
        found.append(f"secrets named are {sorted(secrets)}")
    return found


def job_problems(job):
    found = []
    condition = " ".join(str(job.get("if", "")).split())
    wanted = (f"(github.event_name == 'workflow_dispatch' && github.actor == github.repository_owner) || "
              f"(github.event_name == 'schedule' && vars.{SCHEDULE_VARIABLE} == 'on')")
    if condition != wanted:
        found.append(f"if: is {condition!r}")
    if job.get("timeout-minutes") != 30:
        found.append(f"timeout-minutes is {job.get('timeout-minutes')}")

    tag = release_tag(job)
    if not re.fullmatch(r"v\d+\.\d+\.\d+", tag):
        found.append(f"YANF_RELEASE_TAG is {tag!r}, not a release tag")
    for key, value in (job.get("env") or {}).items():
        if "TOKEN" in key.upper() or "${{" in str(value):
            found.append(f"job env {key} (tokens and expressions don't belong in job env)")

    steps = job.get("steps", [])
    agents = action_steps(job)
    if not agents:
        found.append("no step uses the action")
        return found
    first_agent = steps.index(agents[0])

    for step in steps:
        run = step.get("run", "")
        if "${{" in run:
            found.append(f"step {step.get('name')!r}: an expression in run: (pass it through env:)")
        for key, value in (step.get("env") or {}).items():
            # T-108 trusts github-actions[bot]'s id only while gh's token is the workflow's own.
            if key in ("GH_TOKEN", "GITHUB_TOKEN", "TOKEN") and value != "${{ github.token }}":
                found.append(f"step {step.get('name')!r}: {key} isn't the workflow's token")
        # A checkout step: it puts the token in the remote URL to fetch.
        if "x-access-token" in run:
            lines = [line.strip() for line in run.splitlines()]
            clean = 'git remote set-url origin "https://github.com/${GITHUB_REPOSITORY}.git"'
            last_token = max(i for i, line in enumerate(lines) if "x-access-token" in line or "TOKEN" in line)
            if clean not in lines or lines.index(clean) < last_token:
                found.append(f"step {step.get('name')!r}: the token stays in the remote URL")
            if steps.index(step) > first_agent:
                found.append(f"step {step.get('name')!r}: checkout after the action")
        uses = str(step.get("uses", ""))
        if uses and (uses.split("@")[0] not in ACTIONS or not re.fullmatch(r"[^@]+@[0-9a-f]{40}", uses)):
            found.append(f"step uses {uses}: not one of {sorted(ACTIONS)} pinned to a 40-character SHA")

    # `yanf` on PATH: the release tag's clone, before the action.
    clones = [s for s in steps[:first_agent]
              if f'--branch "$YANF_RELEASE_TAG"' in s.get("run", "")
              and f'"$RUNNER_TEMP/{RELEASE_DIR}"' in s.get("run", "")
              and f'echo "$RUNNER_TEMP/{RELEASE_DIR}/plugins/yanf/bin" >> "$GITHUB_PATH"' in s.get("run", "")]
    if len(clones) != 1:
        found.append("no step before the action clones the release tag and puts its plugins/yanf/bin on PATH")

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
        if inputs.get("github_token") != "${{ github.token }}":
            found.append(f"{label}: github_token isn't the workflow's token")
        # The action takes no ref on a marketplace URL (T-107 item 8), so the
        # marketplace is the release tag's clone.
        if inputs.get("plugin_marketplaces") != "${{ runner.temp }}/" + RELEASE_DIR:
            found.append(f"{label}: plugin_marketplaces is {inputs.get('plugin_marketplaces')!r}")
        if str(inputs.get("plugins", "")).split() != PLUGINS:
            found.append(f"{label}: plugins are {inputs.get('plugins')!r}")
        prompt = " ".join(str(inputs.get("prompt", "")).split())
        prompts.append(prompt)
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
        missing = DISALLOWED_TOOLS - set(flags.get("disallowedTools", []))
        if missing:
            found.append(f"{label}: not disallowed: {sorted(missing)}")

    if sorted(prompts) != sorted([SCHEDULED_PROMPT, CANARY_PROMPT]):
        found.append(f"prompts are {prompts}")
    else:
        by_prompt = {p: " ".join(str(s.get("if", "")).split()) for p, s in zip(prompts, agents)}
        if by_prompt[SCHEDULED_PROMPT] != "${{ !inputs.canary }}" or by_prompt[CANARY_PROMPT] != "${{ inputs.canary }}":
            found.append(f"the prompts' if: conditions are {by_prompt}")
    # One set of limits: the canary probes the limits the pass runs under.
    limits = {json.dumps({k: v for k, v in (s.get("with") or {}).items() if k != "prompt"}, sort_keys=True)
              for s in agents}
    if len(limits) != 1:
        found.append("the action steps' inputs differ beyond the prompt")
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
        self.assertEqual(self.wf["permissions"], PERMISSIONS)
        for job in self.wf["jobs"].values():
            self.assertNotIn("permissions", job)

    def test_job_runs_for_the_owner_or_when_the_schedule_variable_is_on(self):
        (job,) = self.wf["jobs"].values()
        self.assertIn(f"vars.{SCHEDULE_VARIABLE} == 'on'", job["if"])
        self.assertIn("github.actor == github.repository_owner", job["if"])

    def test_only_secret_is_the_subscription_token_in_the_environment(self):
        # The raw text, so a secret named in a comment or an odd place counts too.
        self.assertEqual(set(re.findall(r"secrets\.([A-Za-z0-9_]+)", self.text)), SECRETS)
        for job in self.wf["jobs"].values():
            self.assertEqual(job["environment"], ENVIRONMENT)

    def test_every_action_is_pinned_with_its_release_named(self):
        lines = [line for line in self.text.splitlines() if re.match(r"\s*(- )?uses:", line)]
        self.assertEqual(len(lines), 3)
        for line in lines:
            self.assertRegex(line, r"uses: [\w.-]+/[\w.-]+@[0-9a-f]{40} # v\d+\.\d+\.\d+$")
        agent = [line for line in lines if f"uses: {ACTION}@" in line]
        self.assertEqual(len(agent), 2)
        self.assertEqual(len({line.split("@")[1] for line in agent}), 1)

    def test_allowed_tools_are_the_constant(self):
        (job,) = self.wf["jobs"].values()
        for step in action_steps(job):
            self.assertEqual(sorted(claude_args(step)["allowedTools"]), sorted(ALLOWED_TOOLS))
            self.assertLessEqual(DISALLOWED_TOOLS, set(claude_args(step)["disallowedTools"]))

    def test_prompts_are_fixed_text(self):
        (job,) = self.wf["jobs"].values()
        prompts = sorted(" ".join(s["with"]["prompt"].split()) for s in action_steps(job))
        self.assertEqual(prompts, sorted([SCHEDULED_PROMPT, CANARY_PROMPT]))
        for prompt in prompts:
            self.assertNotIn("${{", prompt)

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
        (job,) = wf["jobs"].values()
        return job

    def edit_args(self, wf, old, new):
        for step in action_steps(self.job(wf)):
            self.assertIn(old, step["with"]["claude_args"])
            step["with"]["claude_args"] = step["with"]["claude_args"].replace(old, new)

    def test_a_git_command(self):
        found = self.changed(lambda wf: self.edit_args(
            wf, '"Bash(yanf report post:*)"', '"Bash(yanf report post:*)" "Bash(git push:*)"'))
        self.assertTrue(any("Bash(git push:*)" in p for p in found), found)

    def test_a_bash_entry_that_is_not_yanf_even_if_the_constant_followed(self):
        wf = copy.deepcopy(self.wf)
        self.edit_args(wf, '"Bash(yanf report post:*)"', '"Bash(gh api:*)"')
        self.assertTrue(any("doesn't start with `yanf `" in p for p in problems(wf)))

    def test_a_pull_request_trigger(self):
        found = self.changed(lambda wf: triggers(wf).update({"pull_request": None}))
        self.assertTrue(any("triggers" in p for p in found), found)

    def test_contents_write(self):
        found = self.changed(lambda wf: wf["permissions"].update({"contents": "write"}))
        self.assertTrue(any("permissions" in p for p in found), found)

    def test_job_level_permissions(self):
        found = self.changed(lambda wf: self.job(wf).update({"permissions": {"contents": "write"}}))
        self.assertTrue(any("its own permissions" in p for p in found), found)

    def test_a_job_naming_a_secret_without_the_environment(self):
        def add(wf):
            wf["jobs"]["extra"] = {"runs-on": "ubuntu-latest", "steps": [
                {"run": "true", "env": {"X": "${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}"}}]}
        found = self.changed(add)
        self.assertTrue(any("job extra: names a secret is True" in p for p in found), found)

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
        def tag(wf):
            for step in self.job(wf)["steps"]:
                if str(step.get("uses", "")).startswith("actions/setup-python@"):
                    step["uses"] = "actions/setup-python@v5"
        self.assertTrue(any("actions/setup-python@v5" in p for p in self.changed(tag)))

    def test_another_action(self):
        def add(wf):
            self.job(wf)["steps"].insert(0, {"uses": "actions/checkout@" + "a" * 40})
        self.assertTrue(any("actions/checkout@" in p for p in self.changed(add)))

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

    def test_the_token_left_in_the_remote_url(self):
        def keep(wf):
            for step in self.job(wf)["steps"]:
                if "x-access-token" in step.get("run", ""):
                    step["run"] = "\n".join(line for line in step["run"].splitlines() if "set-url" not in line)
        self.assertTrue(any("token stays in the remote URL" in p for p in self.changed(keep)))

    def test_the_marketplace_on_main(self):
        def main(wf):
            for step in action_steps(self.job(wf)):
                step["with"]["plugin_marketplaces"] = "https://github.com/gmcnaught/YANF.git"
        self.assertTrue(any("plugin_marketplaces" in p for p in self.changed(main)))

    def test_an_expression_in_a_prompt(self):
        def add(wf):
            action_steps(self.job(wf))[0]["with"]["prompt"] += " ${{ github.event.inputs.extra }}"
        self.assertTrue(any("an expression in prompt" in p for p in self.changed(add)))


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
