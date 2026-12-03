#!/usr/bin/env python3
"""A `gh` test double for the end-to-end fixture (make_fixture.sh copies it to bin/gh).

It answers the calls YANF's GitHub tracker and `yanf forge` make, keeps what
they create in `.gh-state.json`, and appends every call to `.gh-calls.log`
(one line each, shell-quoted, newlines inside arguments shown as `\\n`). Both
files are next to bin/, in the fixture's root. Nothing reaches the network.

Supported: `auth status`, `repo view`, `issue list|create|edit|close|reopen`,
`label list|create`, `api` (an issue's id, and adding a sub-issue),
`pr list|create|view|edit`, and `extension list`. `gh stack` is not
installed, so `yanf forge preflight` reports `stacking: chained`. Anything
else exits 1 with `gh test double: unsupported`. There is no `pr merge`.

`auth status` prints the sentinel token `ghp_TESTSENTINEL`, so a run can
check it never reaches `.yanf/`.

Python 3.11+, standard library only.
"""

import json
import re
import shlex
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG = ROOT / ".gh-calls.log"
STATE = ROOT / ".gh-state.json"
HOST = "github.invalid"
OWNER, NAME = "example", "textkit"
WEB = f"https://{HOST}/{OWNER}/{NAME}"
SENTINEL = "ghp_TESTSENTINEL"

# Options that take a value; anything else starting with `-` is a flag.
VALUED = {"--repo", "-R", "--label", "-l", "--state", "-s", "--limit", "-L", "--json", "--title", "-t", "--body",
          "-b", "--body-file", "-F", "--base", "-B", "--head", "-H", "--add-label", "--remove-label", "--reason",
          "-r", "--hostname", "--jq", "-q", "--method", "-X", "--color", "-c", "--description", "-d", "-f"}
MULTI = {"--label", "--add-label", "--remove-label", "-F", "-f", "-l"}


class Unsupported(Exception):
    pass


def parse(args):
    """(positionals, {option: value or [values]}); `--opt=value` and `--opt value` both work."""
    pos, opts = [], {}
    i = 0
    while i < len(args):
        a = args[i]
        if a.startswith("-") and a != "-":
            name, eq, value = a.partition("=")
            if not eq and name in VALUED:
                i += 1
                value = args[i] if i < len(args) else ""
            elif not eq:
                value = True
            if name in MULTI and name.endswith(("label", "-l")):
                opts.setdefault(name, []).extend(v.strip() for v in str(value).split(",") if v.strip())
            elif name in MULTI:
                opts.setdefault(name, []).append(value)
            else:
                opts[name] = value
        else:
            pos.append(a)
        i += 1
    return pos, opts


def opt(opts, *names, default=None):
    for n in names:
        if n in opts:
            return opts[n]
    return default


def load():
    if STATE.is_file():
        return json.loads(STATE.read_text(encoding="utf-8"))
    return {"next": 1, "issues": {}, "labels": [], "prs": {}}


def save(state):
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    tmp.replace(STATE)


def out(obj):
    sys.stdout.write((obj if isinstance(obj, str) else json.dumps(obj)) + "\n")


def fields(item, wanted):
    if not wanted or wanted is True:
        return item
    return {k: item.get(k) for k in str(wanted).split(",")}


def number_of(ref):
    """An issue or pull request number from `12`, `#12` or a URL ending in /12."""
    m = re.search(r"(\d+)/?$", str(ref).strip())
    if not m:
        raise Unsupported(f"not an issue or pull request: {ref}")
    return str(int(m.group(1)))


# -- issues and labels ------------------------------------------------------------

def issue_view(issue):
    return {"number": issue["number"], "title": issue["title"], "state": issue["state"], "body": issue["body"],
            "labels": [{"name": n} for n in issue["labels"]], "url": f"{WEB}/issues/{issue['number']}"}


def cmd_issue(state, pos, opts):
    action = pos[0] if pos else ""
    issues = state["issues"]
    if action == "list":
        want = set(opt(opts, "--label", "-l", default=[]))
        st = str(opt(opts, "--state", "-s", default="open")).lower()
        limit = int(opt(opts, "--limit", "-L", default=30))
        items = [i for _, i in sorted(issues.items(), key=lambda kv: int(kv[0]))
                 if want <= set(i["labels"]) and (st == "all" or i["state"].lower() == st)]
        out([fields(issue_view(i), opt(opts, "--json")) for i in items[:limit]])
        return 0
    if action == "create":
        labels = list(dict.fromkeys(opt(opts, "--label", "-l", default=[])))
        missing = [lb for lb in labels if lb not in state["labels"]]
        if missing:
            sys.stderr.write(f"could not add label: '{missing[0]}' not found\n")
            return 1
        n = state["next"]
        state["next"] += 1
        issues[str(n)] = {"number": n, "title": opt(opts, "--title", "-t", default=""),
                          "body": opt(opts, "--body", "-b", default=""), "labels": labels, "state": "OPEN",
                          "sub_issues": []}
        out(f"{WEB}/issues/{n}")
        return 0
    if action in ("edit", "close", "reopen"):
        issue = issues.get(number_of(pos[1] if len(pos) > 1 else ""))
        if issue is None:
            sys.stderr.write("GraphQL: Could not resolve to an issue\n")
            return 1
        if action == "close":
            issue["state"] = "CLOSED"
            issue["state_reason"] = opt(opts, "--reason", "-r", default="completed")
        elif action == "reopen":
            issue["state"] = "OPEN"
        else:
            add = opt(opts, "--add-label", default=[])
            missing = [lb for lb in add if lb not in state["labels"]]
            if missing:
                sys.stderr.write(f"could not add label: '{missing[0]}' not found\n")
                return 1
            if "--title" in opts or "-t" in opts:
                issue["title"] = opt(opts, "--title", "-t")
            if "--body" in opts or "-b" in opts:
                issue["body"] = opt(opts, "--body", "-b")
            drop = set(opt(opts, "--remove-label", default=[]))
            issue["labels"] = [lb for lb in dict.fromkeys(issue["labels"] + add) if lb not in drop]
        out(f"{WEB}/issues/{issue['number']}")
        return 0
    raise Unsupported(f"issue {action}")


def cmd_label(state, pos, opts):
    action = pos[0] if pos else ""
    if action == "list":
        out([fields({"name": n}, opt(opts, "--json")) for n in state["labels"]])
        return 0
    if action == "create" and len(pos) > 1:
        if pos[1] in state["labels"]:
            sys.stderr.write(f"label with name \"{pos[1]}\" already exists; use `--force` to update its color "
                             "and description\n")
            return 1
        state["labels"].append(pos[1])
        return 0
    raise Unsupported(f"label {action}")


def cmd_api(state, pos, opts):
    path = pos[0] if pos else ""
    m = re.fullmatch(rf"repos/{OWNER}/{NAME}/issues/(\d+)(/sub_issues)?", path)
    if not m or str(int(m.group(1))) not in state["issues"]:
        sys.stderr.write(f"gh: Not Found (HTTP 404) for {path}\n")
        return 1
    issue = state["issues"][str(int(m.group(1)))]
    if m.group(2) is None:
        if opt(opts, "--jq", "-q") not in (None, ".id"):
            raise Unsupported("api --jq other than .id")
        ident = 900000 + issue["number"]
        out(str(ident) if opt(opts, "--jq", "-q") else {"id": ident, "number": issue["number"]})
        return 0
    if str(opt(opts, "--method", "-X", default="GET")).upper() != "POST":
        out([state["issues"][str(n)]["number"] for n in issue["sub_issues"]])
        return 0
    raw = [f for f in opt(opts, "-F", "-f", default=[]) if str(f).startswith("sub_issue_id=")]
    child = int(raw[0].split("=", 1)[1]) - 900000 if raw else 0
    if str(child) not in state["issues"]:
        sys.stderr.write("gh: Validation Failed (HTTP 422)\n")
        return 1
    if child not in issue["sub_issues"]:
        issue["sub_issues"].append(child)
    out({"number": child, "parent": issue["number"]})
    return 0


# -- pull requests -----------------------------------------------------------------

def pr_view(pr):
    return {"number": pr["number"], "url": pr["url"], "state": pr["state"], "title": pr["title"],
            "baseRefName": pr["base"], "headRefName": pr["head"], "reviewDecision": "", "statusCheckRollup": [],
            "mergedAt": None, "isCrossRepository": False, "headRepositoryOwner": {"login": OWNER},
            "headRepository": {"name": NAME}}


def cmd_pr(state, pos, opts):
    action = pos[0] if pos else ""
    prs = state["prs"]
    if action == "list":
        head = opt(opts, "--head", "-H")
        st = str(opt(opts, "--state", "-s", default="open")).lower()
        items = [p for _, p in sorted(prs.items(), key=lambda kv: int(kv[0]))
                 if (head is None or p["head"] == head) and (st == "all" or p["state"].lower() == st)]
        out([fields(pr_view(p), opt(opts, "--json")) for p in items])
        return 0
    if action == "create":
        head, base = opt(opts, "--head", "-H"), opt(opts, "--base", "-B", default="main")
        if not head:
            raise Unsupported("pr create without --head")
        if any(p["head"] == head and p["state"] == "OPEN" for p in prs.values()):
            sys.stderr.write(f"a pull request for branch \"{head}\" into branch \"{base}\" already exists\n")
            return 1
        body_file = opt(opts, "--body-file")
        body = Path(body_file).read_text(encoding="utf-8") if isinstance(body_file, str) else \
            opt(opts, "--body", "-b", default="")
        n = state["next"]
        state["next"] += 1
        url = f"{WEB}/pull/{n}"
        prs[str(n)] = {"number": n, "url": url, "state": "OPEN", "title": opt(opts, "--title", "-t", default=""),
                       "base": base, "head": head, "body": body}
        out(url)
        return 0
    if action in ("view", "edit"):
        pr = prs.get(number_of(pos[1] if len(pos) > 1 else ""))
        if pr is None:
            sys.stderr.write("GraphQL: Could not resolve to a PullRequest\n")
            return 1
        if action == "view":
            out(fields(pr_view(pr), opt(opts, "--json")))
            return 0
        if "--base" in opts or "-B" in opts:
            pr["base"] = opt(opts, "--base", "-B")
        out(pr["url"])
        return 0
    raise Unsupported(f"pr {action}")


# -- dispatch -----------------------------------------------------------------------

def log(argv):
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(shlex.join(a.replace("\n", "\\n") for a in argv) + "\n")


def main(argv):
    log(argv)
    pos, opts = parse(argv)
    group = pos.pop(0) if pos else ""
    if group == "auth" and pos[:1] == ["status"]:
        sys.stderr.write(f"{HOST}\n  ✓ Logged in to {HOST} account fixture (keyring)\n  - Token: {SENTINEL}\n")
        return 0
    if group == "repo" and pos[:1] == ["view"]:
        out(fields({"visibility": "PRIVATE", "nameWithOwner": f"{OWNER}/{NAME}", "url": WEB}, opt(opts, "--json")))
        return 0
    if group == "stack":
        sys.stderr.write("unknown command \"stack\" for \"gh\"\n")
        return 1
    if group == "extension" and pos[:1] in (["list"], ["ls"]):
        return 0
    handlers = {"issue": cmd_issue, "label": cmd_label, "api": cmd_api, "pr": cmd_pr}
    if group not in handlers:
        raise Unsupported(group or "(no command)")
    state = load()
    code = handlers[group](state, pos, opts)
    save(state)
    return code


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Unsupported as e:
        sys.stderr.write(f"gh test double: unsupported: {e}\n")
        sys.exit(1)
