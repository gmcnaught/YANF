"""GitHub through `gh`.

Native stacking is GitHub's own `gh stack`. A third-party `gh` extension
that adds a `stack` command makes `gh stack --help` succeed too, so it is
checked for in `gh extension list`, and native stacking counts only when no
such extension is installed, or the one installed is `<owner>/gh-stack`
from github.com (or with no host shown) with owner `github` or `cli`,
GitHub's own organisations.

The native commands declared here, and the method that runs each:

    name     command                        rewrites  pushes  run by
    submit   gh stack submit --auto --open  false     true    stack_submit(), run_native
    restack  gh stack sync                  true      true    nothing (never run by YANF)
    view     gh stack view --json           false     false   stack_view()
    init     gh stack init                  false     false   stack_init(base, branches)
    add      gh stack add                   false     false   stack_add(branch)

`submit` pushes every branch of the stack with `--force-with-lease` from
inside gh: the caller sends the same commits through `hostcli.push` first, so
that push changes nothing, and checks every remote ref afterwards (see
base.py). `--auto` skips the editor and uses generated titles, said
explicitly rather than relying on gh detecting a non-interactive terminal.
With `--auto`, new pull requests are drafts unless `--open` is passed.
`--open` marks new and existing pull requests in the stack ready for review,
including an ancestor's that a person set to draft; that is a host write, so
no ref check can see it.

`init` and `add` record an existing branch without moving it. Each also
creates the branch when the name doesn't exist, and switches the current
checkout to the top branch unless that branch is checked out in another
worktree (observed with gh-stack v0.3.0). Neither pushes.

The `stack_*` methods go through the declaration guard (`BaseDriver._native`),
check every branch name, and return the `hostcli.Completed` whatever the exit
code: gh-stack's codes (2 not in a stack, 5 invalid, 8 stack file locked,
9 stacked pull requests not enabled) are the caller's to read. `auth`,
`unreachable` and `rate-limited` still raise from `hostcli.run`.

`restack_native_chained`: with native stacking, `yanf forge restack` runs
the chained restack (merges, unforced pushes through hostcli.push) instead
of refusing; it still never runs `gh stack sync`.
"""

import os
import re
import tempfile
from urllib.parse import quote, urlsplit

from .base import BaseDriver, NativeCommand, check_branch, combine_ci, host_error, protection, stacking_result
from ..errors import YanfFail

_STATES = {"OPEN": "open", "MERGED": "merged", "CLOSED": "closed"}
_REVIEW = {"APPROVED": "approved", "CHANGES_REQUESTED": "changes_requested", "REVIEW_REQUIRED": "review_required"}
# Check runs: a finished run counts by its conclusion.
_PASSING = {"SUCCESS", "NEUTRAL", "SKIPPED"}
# Commit statuses (StatusContext.state).
_STATUS = {"SUCCESS": "success", "PENDING": "pending", "EXPECTED": "pending", "FAILURE": "failure", "ERROR": "failure"}
# Where the head branch lives: a fork's pull request can have the same branch name as ours.
HEAD_FIELDS = "headRepositoryOwner,headRepository,isCrossRepository"
LIST_FIELDS = "url,number,state," + HEAD_FIELDS
VIEW_FIELDS = "state,reviewDecision,statusCheckRollup,baseRefName,headRefName,mergedAt,url," + HEAD_FIELDS
FIRST_PARTY_OWNERS = {"github", "cli"}
# The rules that apply to a branch, from every ruleset; gh fills in {owner} and {repo}.
RULES_PATH = "repos/{owner}/{repo}/rules/branches/"
# Rule type -> the flag it sets. Any other type is ignored.
_RULE_FLAGS = {"pull_request": "pull_request_required", "non_fast_forward": "force_push_blocked",
               "deletion": "deletion_blocked"}
_PR_URL = re.compile(r"^https?://[^\s/]+/[^\s/]+/[^\s/]+/pull/\d+(?:[/?#]\S*)?$|^\d+$")
# CI at a commit (`commit_ci`): the combined status of a ref, then the check runs of its commit.
# `--jq` keeps only the fields read, so a check run's `output` (log text) never leaves gh.
COMMITS_PATH = "repos/{owner}/{repo}/commits/"
PAGE = 100  # the most either call returns; more than that is reported as `truncated`
STATUS_JQ = "{sha, total_count, statuses: [.statuses[] | {context, state, target_url}]}"
RUNS_JQ = "{total_count, check_runs: [.check_runs[] | {name, status, conclusion, html_url}]}"
MAX_CHECKS = 20  # failing checks `commit_ci` returns
MAX_CHECK_NAME = 200
_SHA = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")


def _check_ci(item):
    if item.get("__typename") == "StatusContext" or ("state" in item and "status" not in item):
        return _STATUS.get(str(item.get("state") or "").upper(), "pending")
    if str(item.get("status") or "").upper() != "COMPLETED":
        return "pending"
    return "success" if str(item.get("conclusion") or "").upper() in _PASSING else "failure"


def _entries(reply, key, text, optional):
    """The list under `key` in a `commit_ci` reply, and whether the host has more than it returned.

    `host-error` unless the reply is an object with an integer `total_count` and a list of objects
    whose `text` fields are strings and whose `optional` fields are strings or null."""
    items = reply.get(key) if isinstance(reply, dict) else None
    total = reply.get("total_count") if isinstance(reply, dict) else None
    if (not isinstance(items, list) or type(total) is not int or not all(
            isinstance(i, dict) and all(isinstance(i.get(f), str) for f in text)
            and all(isinstance(i.get(f), (str, type(None))) for f in optional) for i in items)):
        raise host_error(f"`gh api` returned no list of {key.replace('_', ' ')} for the commit")
    return items, total > len(items)


def _shown(name):
    """A check's name for a person to read: one line, no control or format characters, cut short."""
    return "".join(c if c.isprintable() else " " for c in name)[:MAX_CHECK_NAME]


def _http_url(url):
    """`url` if it is a plain http(s) URL with a host, else None."""
    if not isinstance(url, str) or not url.isprintable() or " " in url:
        return None
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    return url if parts.scheme in ("http", "https") and parts.netloc else None


def _head(pr):
    """`cross_repo` (None if gh didn't say) and `head_repo` (`owner/name`, None if unknown)."""
    cross = pr.get("isCrossRepository")
    owner = pr.get("headRepositoryOwner") if isinstance(pr.get("headRepositoryOwner"), dict) else {}
    repo = pr.get("headRepository") if isinstance(pr.get("headRepository"), dict) else {}
    name = f"{owner.get('login')}/{repo.get('name')}" if owner.get("login") and repo.get("name") else None
    return {"cross_repo": cross if isinstance(cross, bool) else None, "head_repo": name}


def _columns(line):
    """`gh extension list` columns: name, repo, version. Tab-separated when piped."""
    line = line.rstrip("\r\n")
    cols = line.split("\t") if "\t" in line else re.split(r"\s{2,}", line.strip())
    return [c.strip() for c in cols]


def _first_party(repo):
    """`github/gh-stack` or `github.com/github/gh-stack`, or the same under `cli`."""
    parts = repo.split("/")
    if len(parts) == 3 and parts[0].lower() == "github.com":
        parts = parts[1:]
    return len(parts) == 2 and parts[0].lower() in FIRST_PARTY_OWNERS and parts[1].lower() == "gh-stack"


def _stack_extension(listing):
    """The installed extension that provides `gh stack`, unless it's GitHub's own; else None."""
    for line in listing.splitlines():
        cols = _columns(line)
        if not cols or not cols[0]:
            continue
        name = cols[0].removeprefix("gh ").strip()
        if name != "stack":
            continue
        repo = cols[1] if len(cols) > 1 else ""
        if repo and _first_party(repo):
            continue
        return repo or "gh stack (a local extension)"
    return None


def _pr_ref(pr):
    pr = str(pr).strip()
    if not _PR_URL.match(pr):
        raise YanfFail(f"{pr!r} is not a GitHub pull request URL", code="bad-pr")
    return pr


class GitHubDriver(BaseDriver):
    name = "github"
    cli = "gh"
    native_names = ("submit", "restack", "view", "init", "add")
    native_submit = NativeCommand(
        ("gh", "stack", "submit", "--auto", "--open"), rewrites=False, pushes=True,
        note="Pushes every branch of the stack with --force-with-lease, from inside gh. YANF runs it only after "
             "sending the same commits through its own guarded push, so that push changes nothing, and it checks "
             "every remote ref afterwards. --auto skips the editor and uses generated titles, said explicitly "
             "rather than relying on gh detecting a non-interactive terminal. With --auto, new pull requests are "
             "drafts unless --open is passed. --open marks new and existing pull requests in the stack ready for "
             "review, including an ancestor's that a person set to draft; no ref check can see that.")
    native_restack = NativeCommand(
        ("gh", "stack", "sync"), rewrites=True, pushes=True,
        note="Never run by YANF: it rebases the stack and force-pushes. `yanf forge restack` merges and pushes "
             "unforced instead.")
    native_view = NativeCommand(
        ("gh", "stack", "view", "--json"), rewrites=False, pushes=False,
        note="Reads the local stack record: the trunk and the stack's branches, bottom first. Exit 2: the branch "
             "checked out is in no stack.")
    native_init = NativeCommand(
        ("gh", "stack", "init"), rewrites=False, pushes=False,
        note="Run as `gh stack init --base <base> <branches…>`, bottom first: records a stack of existing branches "
             "in the local stack record and moves no branch. It creates a branch whose name doesn't exist, and "
             "switches the current checkout to the top branch unless that branch is checked out in another "
             "worktree (observed with gh-stack v0.3.0). It pushes nothing.")
    native_add = NativeCommand(
        ("gh", "stack", "add"), rewrites=False, pushes=False,
        note="Run as `gh stack add <branch>`: records an existing branch on top of the stack the checked-out "
             "branch is in and moves no branch. It creates the branch if the name doesn't exist, and switches "
             "the current checkout to it unless it is checked out in another worktree (observed with gh-stack "
             "v0.3.0). It pushes nothing.")
    restack_native_chained = True  # restack merges and pushes unforced; `gh stack sync` stays unrun

    # -- gh stack, one method per declared command. None of them raises on a non-zero exit.

    def stack_view(self):
        """`gh stack view --json` in the driver's directory."""
        return self._native(self.native_view)

    def stack_init(self, base, branches):
        """`gh stack init --base <base> <b1> … <bn>`: `branches` bottom first, at least one."""
        if isinstance(branches, str) or not isinstance(branches, (list, tuple)) or not branches:
            raise YanfFail("`gh stack init` needs a list of at least one branch", code="bad-branch")
        check_branch(base)
        for b in branches:
            check_branch(b)
        return self._native(self.native_init, "--base", base, *branches)

    def stack_add(self, branch):
        """`gh stack add <branch>` in the driver's directory."""
        return self._native(self.native_add, check_branch(branch))

    def stack_submit(self):
        """`gh stack submit --auto --open`. The caller pushes first and checks the remote refs after."""
        return self._native(self.native_submit)

    def stacking(self):
        r = self._run("stack", "--help")
        if r.code != 0:
            return stacking_result(False, f"`gh stack` is not available: {(r.stderr or r.stdout).strip()[:200]}")
        ext = self._run("extension", "list")
        if ext.code != 0:
            return stacking_result(False, "couldn't list gh extensions to rule out a third-party `gh stack`")
        found = _stack_extension(ext.stdout)
        if found:
            return stacking_result(False, f"`gh stack` comes from the third-party extension {found}", found)
        return stacking_result(True)

    def find_pr(self, branch):
        """The pull request from this repository's `branch`; a fork's with the same name is ignored."""
        prs = self._json("pr", "list", "--head", check_branch(branch), "--state", "all", "--json", LIST_FIELDS) or []
        prs = [p for p in prs if _head(p)["cross_repo"] is False]
        if not prs:
            return None
        pr = next((p for p in prs if p.get("state") == "OPEN"), prs[0])
        return {"url": pr.get("url"), "number": pr.get("number"), "state": self._state(pr.get("state")), **_head(pr)}

    def view_pr(self, pr):
        v = self._json("pr", "view", _pr_ref(pr), "--json", VIEW_FIELDS)
        if not isinstance(v, dict):
            raise host_error("`gh pr view` returned no pull request")
        return {
            "url": v.get("url"), "state": self._state(v.get("state")),
            "review_decision": _REVIEW.get(v.get("reviewDecision") or ""),
            "ci": combine_ci(_check_ci(c) for c in (v.get("statusCheckRollup") or [])),
            "base": v.get("baseRefName"), "head": v.get("headRefName"), "merged_at": v.get("mergedAt"),
            **_head(v),
        }

    def create_pr(self, base, head, title, body):
        check_branch(base), check_branch(head)
        fd, path = tempfile.mkstemp(prefix="yanf-pr-body-", suffix=".md")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(body)
            r = self._ok("pr", "create", "--base", base, "--head", head, f"--title={title}", "--body-file", path)
        finally:
            os.unlink(path)
        return self._url(r, "pull request")

    def retarget(self, pr, base):
        self._ok("pr", "edit", _pr_ref(pr), "--base", check_branch(base))

    def branch_protection(self, branch):
        """The rules GitHub's rulesets apply to `branch`, as `base.protection`. One read
        (`gh api` with no method or field flags). Classic branch protection isn't read: it
        needs admin rights. Raises `host-error` when the call fails or returns no list."""
        rules = self._json("api", RULES_PATH + check_branch(branch))
        if not isinstance(rules, list):
            raise host_error("`gh api` returned no list of rules for the branch")
        types = [r.get("type") for r in rules if isinstance(r, dict)]
        return protection(branch, "rulesets", {flag: kind in types for kind, flag in _RULE_FLAGS.items()})

    def commit_ci(self, branch):
        """CI at the tip of `branch`: `{"sha", "ci", "checks", "truncated"}`. Two reads (`gh api`
        with `--jq`, no method or field flag): the combined status, which names the commit, then
        that commit's check runs, so a branch that moves between the calls doesn't mix two commits.

        `ci` is one of `base.CI_STATES`; `checks` is the failing ones, at most MAX_CHECKS, each
        `{"name", "url"}`. `truncated`: the host has more statuses or runs than one page returned;
        `ci` is then `failure` if one was seen and `pending` otherwise, never `success`.
        Raises `host-error` when a call fails or a reply isn't the object asked for."""
        path = COMMITS_PATH + quote(check_branch(branch), safe="/")
        reply = self._json("api", f"{path}/status?per_page={PAGE}", "--jq", STATUS_JQ)
        statuses, more_statuses = _entries(reply, "statuses", ("context", "state"), ())
        sha = reply.get("sha")
        if not isinstance(sha, str) or not _SHA.fullmatch(sha):
            raise host_error("`gh api` returned no commit sha for the branch")
        reply = self._json("api", f"{COMMITS_PATH}{sha}/check-runs?per_page={PAGE}", "--jq", RUNS_JQ)
        runs, more_runs = _entries(reply, "check_runs", ("name", "status"), ("conclusion",))
        found = [(_check_ci(s), s["context"], s.get("target_url")) for s in statuses]
        found += [(_check_ci(r), r["name"], r.get("html_url")) for r in runs]
        truncated = more_statuses or more_runs
        ci = combine_ci(state for state, _, _ in found)
        if truncated and ci != "failure":
            ci = "pending"
        checks = [{"name": _shown(name), "url": _http_url(url)} for state, name, url in found if state == "failure"]
        return {"sha": sha, "ci": ci, "checks": checks[:MAX_CHECKS], "truncated": truncated}

    def edit_pr(self, pr, title, body):
        """Set a pull request's title and body. The body goes through a file, as in `create_pr`."""
        pr = _pr_ref(pr)
        fd, path = tempfile.mkstemp(prefix="yanf-pr-body-", suffix=".md")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(body)
            self._ok("pr", "edit", pr, f"--title={title}", "--body-file", path)
        finally:
            os.unlink(path)

    @staticmethod
    def _state(state):
        if state not in _STATES:
            raise host_error(f"GitHub reported an unknown pull request state {state!r}")
        return _STATES[state]


DRIVER = GitHubDriver
