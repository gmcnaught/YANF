"""GitHub through `gh`.

Native stacking is GitHub's own `gh stack`. A third-party `gh` extension
that adds a `stack` command makes `gh stack --help` succeed too, so it is
checked for in `gh extension list`, and native stacking counts only when no
such extension is installed, or the one installed is `<owner>/gh-stack`
from github.com (or with no host shown) with owner `github` or `cli`,
GitHub's own organisations.

    submit   gh stack submit   rewrites: false  (it may push from inside gh: the
                                                 caller pushes through hostcli.push
                                                 first and checks remote SHAs after;
                                                 see base.py)
    restack  gh stack sync     rewrites: true   (never run by YANF)

`restack_native_chained`: with native stacking, `yanf forge restack` runs
the chained restack (merges, unforced pushes through hostcli.push) instead
of refusing; it still never runs `gh stack sync`.
"""

import os
import re
import tempfile

from .base import BaseDriver, NativeCommand, check_branch, combine_ci, host_error, stacking_result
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
_PR_URL = re.compile(r"^https?://[^\s/]+/[^\s/]+/[^\s/]+/pull/\d+(?:[/?#]\S*)?$|^\d+$")


def _check_ci(item):
    if item.get("__typename") == "StatusContext" or ("state" in item and "status" not in item):
        return _STATUS.get(str(item.get("state") or "").upper(), "pending")
    if str(item.get("status") or "").upper() != "COMPLETED":
        return "pending"
    return "success" if str(item.get("conclusion") or "").upper() in _PASSING else "failure"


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
    native_submit = NativeCommand(("gh", "stack", "submit"), rewrites=False)
    native_restack = NativeCommand(("gh", "stack", "sync"), rewrites=True)
    restack_native_chained = True  # restack merges and pushes unforced; `gh stack sync` stays unrun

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

    @staticmethod
    def _state(state):
        if state not in _STATES:
            raise host_error(f"GitHub reported an unknown pull request state {state!r}")
        return _STATES[state]


DRIVER = GitHubDriver
