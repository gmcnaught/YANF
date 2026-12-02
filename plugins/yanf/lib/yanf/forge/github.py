"""GitHub through `gh`.

Native stacking is GitHub's own `gh stack`. A third-party `gh` extension
that adds a `stack` command makes `gh stack --help` succeed too, so it is
checked for in `gh extension list`, and native stacking counts only when no
such extension is installed (or the extension comes from GitHub's own
`github` or `cli` organisations).

    submit   gh stack submit   rewrites: false  (YANF pushes first, through
                                                 hostcli.push; T-007 checks the
                                                 remote SHA afterwards)
    restack  gh stack sync     rewrites: true   (never run by YANF)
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
VIEW_FIELDS = "state,reviewDecision,statusCheckRollup,baseRefName,headRefName,mergedAt,url"
FIRST_PARTY_OWNERS = {"github", "cli"}
_PR_URL = re.compile(r"^https?://[^\s/]+/[^\s/]+/[^\s/]+/pull/\d+(?:[/?#]\S*)?$|^\d+$")


def _check_ci(item):
    if item.get("__typename") == "StatusContext" or ("state" in item and "status" not in item):
        return _STATUS.get(str(item.get("state") or "").upper(), "pending")
    if str(item.get("status") or "").upper() != "COMPLETED":
        return "pending"
    return "success" if str(item.get("conclusion") or "").upper() in _PASSING else "failure"


def _stack_extension(listing):
    """The repo (or name) of an installed extension providing `gh stack`, if not first-party."""
    for line in listing.splitlines():
        cols = [c.strip() for c in re.split(r"\t|\s{2,}", line.strip())]
        if not cols or not cols[0]:
            continue
        name = cols[0].removeprefix("gh ").strip()
        repo = next((c for c in cols[1:] if "/" in c), "")
        if name != "stack" and not repo.endswith("/gh-stack"):
            continue
        if repo.split("/", 1)[0] in FIRST_PARTY_OWNERS:
            continue
        return repo or f"gh {name} (local)"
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
        prs = self._json("pr", "list", "--head", check_branch(branch), "--state", "all",
                         "--json", "url,number,state") or []
        if not prs:
            return None
        pr = next((p for p in prs if p.get("state") == "OPEN"), prs[0])
        return {"url": pr.get("url"), "number": pr.get("number"), "state": self._state(pr.get("state"))}

    def view_pr(self, pr):
        v = self._json("pr", "view", _pr_ref(pr), "--json", VIEW_FIELDS)
        if not isinstance(v, dict):
            raise host_error("`gh pr view` returned no pull request")
        return {
            "url": v.get("url"), "state": self._state(v.get("state")),
            "review_decision": _REVIEW.get(v.get("reviewDecision") or ""),
            "ci": combine_ci(_check_ci(c) for c in (v.get("statusCheckRollup") or [])),
            "base": v.get("baseRefName"), "head": v.get("headRefName"), "merged_at": v.get("mergedAt"),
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
