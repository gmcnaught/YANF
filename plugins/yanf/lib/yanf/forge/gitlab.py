"""GitLab through `glab`.

GitLab has no stack submit that leaves branches alone: `glab stack sync`
force-pushes. Both native commands are therefore declared as rewriting, and
YANF hands them to a person (`needs-person`) instead of running them.

    submit   glab stack sync   rewrites: true   pushes: true
    restack  glab stack sync   rewrites: true   pushes: true

GitLab declares no view, init or add command.

Merge requests are addressed by iid, read from the `pr` URL
(`…/-/merge_requests/<iid>`).

`glab mr create` takes the description only as an argument (no file, no
stdin), and Linux caps one argument at 128 KiB, so a description over
MAX_DESCRIPTION_BYTES is refused (`body-too-large`) before glab runs.
"""

import re

from .base import BaseDriver, NativeCommand, check_branch, host_error, protection, stacking_result
from ..errors import YanfFail

# `locked` is a transient state while GitLab merges; it hasn't merged yet.
_STATES = {"opened": "open", "locked": "open", "merged": "merged", "closed": "closed"}
_PIPELINE = {"success": "success", "failed": "failure", "canceled": "failure", "skipped": "none"}
# Below Linux's 131,072-byte limit on a single argument, with room for the flag.
MAX_DESCRIPTION_BYTES = 120_000
_SYNC_NOTE = ("Never run by YANF: it rebases the stack and force-pushes every branch. A person runs it, "
              "or turns native stacking off.")
_IID = re.compile(r"^(\d+)$|^https?://\S+?/-/merge_requests/(\d+)(?:[/?#]\S*)?$")


def _head(mr):
    """`cross_repo`: the source project isn't the target (a fork); None if glab didn't say."""
    src, tgt = mr.get("source_project_id"), mr.get("target_project_id")
    return {"cross_repo": src != tgt if src is not None and tgt is not None else None, "head_repo": src}


class GitLabDriver(BaseDriver):
    name = "gitlab"
    cli = "glab"
    native_submit = NativeCommand(("glab", "stack", "sync"), rewrites=True, pushes=True, note=_SYNC_NOTE)
    native_restack = NativeCommand(("glab", "stack", "sync"), rewrites=True, pushes=True, note=_SYNC_NOTE)
    restack_native_chained = False  # restack with native stacking stays with a person

    def stacking(self):
        r = self._run("stack", "--help")
        if r.code != 0:
            return stacking_result(False, f"`glab stack` is not available: {(r.stderr or r.stdout).strip()[:200]}")
        return stacking_result(True)

    def find_pr(self, branch):
        """The merge request from this project's `branch`; a fork's with the same name is ignored."""
        mrs = self._json("mr", "list", "--source-branch", check_branch(branch), "--all", "-F", "json") or []
        mrs = [m for m in mrs if _head(m)["cross_repo"] is False]
        if not mrs:
            return None
        mr = next((m for m in mrs if m.get("state") == "opened"), mrs[0])
        return {"url": mr.get("web_url"), "number": mr.get("iid"), "state": self._state(mr.get("state")), **_head(mr)}

    def view_pr(self, pr):
        iid = self.iid(pr)
        mr = self._json("mr", "view", iid, "-F", "json")
        if not isinstance(mr, dict):
            raise host_error("`glab mr view` returned no merge request")
        pipeline = mr.get("head_pipeline") or mr.get("pipeline") or {}
        status = pipeline.get("status") if isinstance(pipeline, dict) else None
        return {
            "url": mr.get("web_url"), "state": self._state(mr.get("state")),
            "review_decision": self.approvals(iid),
            "ci": _PIPELINE.get(status, "pending") if status else "none",
            "base": mr.get("target_branch"), "head": mr.get("source_branch"), "merged_at": mr.get("merged_at"),
            **_head(mr),
        }

    def approvals(self, iid):
        a = self._json("api", f"projects/:id/merge_requests/{self.iid(iid)}/approvals")
        if not isinstance(a, dict):
            raise host_error("the GitLab approvals API returned no approvals")
        if a.get("approved"):
            return "approved"
        if (a.get("approvals_left") or 0) > 0:
            return "review_required"
        return None

    def branch_protection(self, branch):
        """Not implemented for GitLab: the flags are unknown and no host call is made."""
        return protection(branch, "not-implemented")

    def commit_ci(self, branch):
        """Not implemented for GitLab: no host call is made."""
        raise YanfFail("reading a branch's CI isn't implemented for GitLab", code="not-implemented")

    def create_pr(self, base, head, title, body):
        size = len(body.encode("utf-8"))
        if size > MAX_DESCRIPTION_BYTES:
            raise YanfFail(f"the merge request description is {size:,} bytes; glab takes it as one argument, "
                           f"which must stay under {MAX_DESCRIPTION_BYTES:,}. Shorten it (link the packet instead)",
                           code="body-too-large")
        r = self._ok("mr", "create", "--target-branch", check_branch(base), "--source-branch", check_branch(head),
                     f"--title={title}", f"--description={body}", "--yes")
        return self._url(r, "merge request")

    def retarget(self, pr, base):
        check_branch(base)
        self._ok("mr", "update", self.iid(pr), "--target-branch", base)

    @staticmethod
    def iid(pr):
        m = _IID.match(str(pr).strip())
        if not m:
            raise YanfFail(f"{str(pr)!r} is not a GitLab merge request URL or iid", code="bad-pr")
        return m.group(1) or m.group(2)

    @staticmethod
    def _state(state):
        if state not in _STATES:
            raise host_error(f"GitLab reported an unknown merge request state {state!r}")
        return _STATES[state]


DRIVER = GitLabDriver
