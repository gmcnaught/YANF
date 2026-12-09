"""GitHub Issues tracker (design §7): mirrors epics and tasks through `gh`.

`.yanf/` stays the source of truth; nothing flows back. Every `gh` call goes
through `hostcli`, which retries rate limits and maps auth and network
failures to `auth` and `unreachable`: `hostcli.run`, which redacts what it
returns, for all but two. The comment-list read and the `gh api user` read are
parsed from unredacted output (`hostcli.run_for_parse`, through `_gh_raw`), so
no one's comment can break the JSON; what they return is compared and never
shown.

`sync` makes one read (`gh issue list --label yanf-ref …`), then only the
writes needed:

- create missing issues, each epic before its tasks, saving `tracker_ref`
  right after each create, so an interrupted run keeps what it made;
- link a task's new issue to its epic's issue as a sub-issue, in the run that
  creates it; when that fails, list the task in the epic's body instead (the
  task list is kept from then on, so the body comparison covers it);
- keep the title, the `yanf:<status>`, `risk:<tier>` and `yanf-ref:<ref>`
  labels, the body and open/closed state in line, writing only differences.

Issues are found by their `yanf-ref:<ref>` label, so an issue created by a run
that stopped before saving its `tracker_ref` is recorded, not created again.
Bodies hold the title, ref, status, risk and a link to the artifact; artifact
text only with `[tracker] sync_bodies = true`. The link is built from the
`origin` remote's host, owner and repository, with credentials stripped; the
remote URL itself never reaches an issue, a label, the log or an error.

`comment` writes text a person or agent wrote: one comment on the artifact's
issue, or with a key one comment per key, found again by a hidden marker on its
first line. A marker counts only on a comment written by the account `gh` is
authenticated as, compared by id (`_account_id`, the first call); anyone else's
comment carrying it is left alone and counted in `warnings`. The text has passed `common.outgoing_body` (size, credentials)
before it gets here; it travels as argv, which `hostcli.run` does not redact.

`post_digest` writes a day's digest the same way: one comment per date on the
open issue labelled `yanf-digest`, which it creates and pins when there is
none. That issue is not a YANF artifact: it carries no `yanf-ref` label, so
`sync` never reads or changes it.

`last_digest` reads that issue with the same calls and writes nothing: the time
the account's digest comment with the newest date in its marker was last
updated.
"""

import hmac
import json
import os
import re
from datetime import date as date_cls, datetime, timezone
from typing import NamedTuple
from urllib.parse import quote

from .. import hostcli
from .. import risk as risk_mod
from ..errors import YanfError, YanfFail
from ..schemas import RISK_LEVELS
from . import common

LIMIT = 1000  # the one read's --limit; reaching it is `too-many-issues`
LABEL_LIMIT = 1000
LIST_FIELDS = "number,title,state,labels,body"
CLOSED = {"done", "discarded", "archived"}  # statuses whose issue is closed
NOT_CREATED = {"done", "discarded", "archived"}  # no issue is made for these if none exists
TASKS_MARKER = "<!-- yanf:tasks -->"
BODY_MAX_CHARS, BODY_MAX_BYTES = common.BODY_MAX_CHARS, common.BODY_MAX_BYTES  # sync cuts below both
CUT_NOTE = "\n\n_(Cut to fit GitHub's limit: see the artifact for the rest.)_\n"
NOTE_MARKER = "<!-- yanf-note:{key} -->"  # the first line of a keyed comment
COMMENTS_PAGE = 100  # comments per list read
MAX_COMMENTS = 500  # the most read to find a marker; past it is `too-many-comments`
DIGEST_LABEL = "yanf-digest"  # the issue the daily digests are comments on; not a `yanf-ref` label
DIGEST_LABEL_COLOR = "5319E7"
DIGEST_TITLE = "YANF digest"
DIGEST_MARKER = "<!-- yanf-digest:{date} -->"  # the first line of a date's digest comment
DIGEST_LIMIT = 100  # open digest issues one read returns
DIGEST_ISSUE_BODY = ("YANF posts this project's digest here: one comment per day, written by "
                     "`yanf report post`, which replaces the day's comment when it runs again.\n\n"
                     f"The `{DIGEST_LABEL}` label is how YANF finds this issue. If it is closed, the next "
                     "post creates a new one.\n")
LABEL_MAX = 50  # GitHub's limit on a label name
LABEL_COLORS = {common.STATUS_LABEL_PREFIX: "1D76DB", common.RISK_LABEL_PREFIX: "D93F0B", common.REF_LABEL: "EDEDED"}

_SEG = r"[A-Za-z0-9_.-]+"
_REMOTES = (
    re.compile(rf"^https?://(?P<host>[A-Za-z0-9.-]+)(?::(?P<port>\d+))?/(?P<owner>{_SEG})/(?P<name>{_SEG}?)"
               rf"(?:\.git)?/?$"),
    re.compile(rf"^(?:ssh|git\+ssh)://(?P<host>[A-Za-z0-9.-]+)(?::\d+)?/(?P<owner>{_SEG})/(?P<name>{_SEG}?)"
               rf"(?:\.git)?/?$"),
    re.compile(rf"^(?P<host>[A-Za-z0-9.-]+):/?(?P<owner>{_SEG})/(?P<name>{_SEG}?)(?:\.git)?/?$"),
)
_ISSUE_URL = re.compile(r"/issues/(\d+)\s*$")
_TASK_LINE = re.compile(r"^- \[[ xX]\] #(\d+)\b")
# DIGEST_MARKER with its date captured; `[0-9]`, not `\d`, which takes any script's digits.
_DIGEST_LINE = re.compile(re.escape(DIGEST_MARKER).replace(re.escape("{date}"), "([0-9]{4}-[0-9]{2}-[0-9]{2})"))


class Remote(NamedTuple):
    host: str  # without a port: what `gh --hostname` and `--repo` take
    owner: str
    name: str
    port: str | None = None  # an https remote's non-default port, for links only

    @property
    def repo(self):
        """For `gh --repo`: HOST/OWNER/REPO."""
        return f"{self.host}/{self.owner}/{self.name}"

    @property
    def path(self):
        return f"{self.owner}/{self.name}"

    @property
    def web(self):
        host = f"{self.host}:{self.port}" if self.port else self.host
        return f"https://{host}/{self.owner}/{self.name}"


def parse_remote(url):
    """`Remote(host, owner, name)` from an https or ssh remote URL, or None.

    Credentials are stripped first and never kept.
    """
    url = hostcli.strip_url_credentials(url or "")
    for pattern in _REMOTES:
        m = pattern.match(url)
        if m and m["name"] and m["owner"] not in (".", "..") and m["name"] not in (".", ".."):
            host = m["host"].lower()
            if host == "ssh.github.com":  # ssh over port 443
                host = "github.com"
            port = m.groupdict().get("port")  # https only; an ssh port says nothing about the web host
            if host == "github.com" or port in ("80", "443"):
                port = None
            return Remote(host, m["owner"], m["name"], port)
    return None


def _cap(text):
    if len(text) <= BODY_MAX_CHARS and len(text.encode("utf-8")) <= BODY_MAX_BYTES:
        return text
    cut = text[: BODY_MAX_CHARS - len(CUT_NOTE)]
    while len((cut + CUT_NOTE).encode("utf-8")) > BODY_MAX_BYTES:
        cut = cut[: len(cut) * 9 // 10]
    return cut.rstrip() + CUT_NOTE


def _norm(text):
    return (text or "").replace("\r\n", "\n").strip()


def _managed(label):
    """Labels YANF owns on an issue; any others are left alone."""
    return (label.startswith(common.STATUS_LABEL_PREFIX) or label == common.REF_LABEL
            or label.startswith(common.REF_LABEL + ":")
            or label in {common.risk_label(t) for t in RISK_LEVELS})


def _reason(r):
    """Why a call failed, for an error message. A `hostcli.Completed` is redacted, so its
    stdout may stand in for an empty stderr; anything else (a `hostcli.Unredacted` from
    `_gh_raw`) gives its stderr or exit code only, whichever name the caller used."""
    if not isinstance(r, hostcli.Completed):
        return _raw_reason(r)
    return (r.stderr.strip() or r.stdout.strip() or f"exit {r.code}")[:500]


def _raw_reason(r):
    """`_reason` for a `_gh_raw` call: the (redacted) stderr or the exit code, never stdout."""
    return (r.stderr.strip() or f"exit {r.code}")[:500]


def _toml_type(value):
    """What kind of TOML value this is, for an error that must not show the value itself."""
    if isinstance(value, bool):
        return "true or false"
    if isinstance(value, int):
        return "zero or a negative number"
    names = {str: "a string", float: "a float", list: "an array", dict: "a table"}
    return names.get(type(value), "a value of another type")


# The user id of `github-actions[bot]` on github.com, the account Actions' GITHUB_TOKEN posts
# as. Source: `gh api users/github-actions%5Bbot%5D` (GET https://api.github.com/users/github-actions%5Bbot%5D),
# read 2026-12-09: `{"id": 41898282, "login": "github-actions[bot]", "type": "Bot"}`. An id
# doesn't change. It is github.com's: a GitHub Enterprise Server host numbers its own accounts.
GITHUB_ACTIONS_BOT_ID = 41898282
# What the API answers a GitHub App installation token that asks for `/user` (with HTTP 403).
INSTALLATION_REFUSAL = "Resource not accessible by integration"


def _installation_token_refusal(r):
    """True when a failed `gh api user` (a `_gh_raw` reply) failed the way it does for a
    GitHub App installation token: HTTP 403 with GitHub's message for one. Compared only."""
    text = f"{r.stderr}\n{r.stdout}"
    return "HTTP 403" in text and INSTALLATION_REFUSAL in text


def _gh_uses_the_workflow_token():
    """True when this is a GitHub Actions run and the token `gh` will use on github.com is
    the workflow's own `GITHUB_TOKEN`, the one that posts as `github-actions[bot]`.

    Every GitHub App's installation token gets the same 403 from `/user`, so the refusal
    alone doesn't say whose token it is. `gh` takes its token for github.com from `GH_TOKEN`,
    then `GITHUB_TOKEN` (an empty one counts as unset), then its stored credentials. So:
    `GITHUB_ACTIONS` must be `true`, `GITHUB_TOKEN` must be set, and the first of the two
    that is set must equal it. A token from gh's stored credentials is not the workflow's.

    The values are compared here (`hmac.compare_digest`) and go nowhere else: never into a
    result, an error, the log or stderr.
    """
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return False
    workflow = os.environ.get("GITHUB_TOKEN") or ""
    used = os.environ.get("GH_TOKEN") or workflow
    return bool(workflow) and hmac.compare_digest(used.encode(), workflow.encode())


def _reply_author(r):
    """The `user.id` in the reply to adding a comment (an int), or None when it carries none."""
    try:
        user = json.loads(r.stdout or "null").get("user")
    except (ValueError, AttributeError):
        return None
    author = user.get("id") if isinstance(user, dict) else None
    return author if type(author) is int else None  # a bool is an int in Python


def posted_as_warnings(account_id, author):
    """The `warnings` line when a comment yanf just added came back with an author other
    than `account_id` (`author` is `_reply_author`'s; None, no author in the reply or an
    edit, warns of nothing)."""
    if author is None or author == account_id:
        return []
    return [f"the comment was written as account {author}, not {account_id}, the account yanf takes as its own: "
            "a later run won't find this comment and will add another (check [tracker] account_id in yanf.toml "
            "and the token gh uses)"]


def _marker_day(first_line):
    """The day a digest marker names (`first_line` is a comment's first line, stripped), or
    None when the line isn't a digest marker or its date isn't a real day."""
    m = _DIGEST_LINE.fullmatch(first_line)
    try:
        return date_cls.fromisoformat(m.group(1)) if m else None
    except ValueError:
        return None


def _utc_time(value):
    """A listed comment's time (`updated_at`) as an aware UTC datetime (no zone means UTC),
    or None when it is missing or not a time. The value is parsed here and never returned."""
    if not isinstance(value, str):
        return None
    try:
        t = datetime.fromisoformat(value.strip())
    except ValueError:
        return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    try:
        return t.astimezone(timezone.utc)
    except OverflowError:
        return None


def ignored_warnings(count):
    """The `warnings` lines for `count` marker comments written by other accounts: the count
    only, never their text or authors."""
    return [f"ignored {count} comment(s) by other accounts carrying this marker"] if count else []


class GitHubTracker:
    name = "github"

    def __init__(self, repo):
        self.repo = repo

    @property
    def settings(self):
        return self.repo.config.tracker_settings

    # -- host calls ------------------------------------------------------------

    def _gh(self, *args):
        return hostcli.run(["gh", *args], cwd=self.repo.root)

    def _gh_raw(self, *args):
        """`_gh` for a reply that is parsed: stdout comes back as `gh` printed it, unredacted
        (`hostcli.run_for_parse`), so text in it can't break the JSON.

        Only `_comments` and `_account_id` call this. What they read from stdout is compared,
        never shown: nothing from it goes into a result, an error, the log or stderr, except
        a comment's id (an int), its URL (through `hostcli.redact`), the account's id (an
        int, in the error for an `account_id` that doesn't match it) and, from `last_digest`,
        one comment's `updated_at` as a datetime (parsed by `_utc_time`; the caller formats
        it again, so no listed text is passed on). Error text is built with `_raw_reason`,
        from the redacted stderr.
        """
        return hostcli.run_for_parse(["gh", *args], cwd=self.repo.root)

    def _gh_ok(self, what, *args):
        r = self._gh(*args)
        if not r.ok:
            raise YanfFail(f"gh couldn't {what}: {_reason(r)}", code="gh-failed")
        return r

    def remote(self):
        r = hostcli.run(["git", "remote", "get-url", "origin"], cwd=self.repo.root)
        lines = r.stdout.strip().splitlines() if r.ok else []
        if not lines:
            raise YanfFail("the github tracker needs an `origin` remote on GitHub, and there is none",
                           code="no-remote")
        remote = parse_remote(lines[0])
        if remote is None:  # say nothing about the URL: it may hold a credential
            raise YanfFail("can't read a GitHub owner and repository from the `origin` remote "
                           "(expected https://host/owner/repo or git@host:owner/repo)", code="no-remote")
        return remote

    # -- preflight ---------------------------------------------------------------

    def preflight(self):
        remote = self.remote()
        self._gh("auth", "status", "--hostname", remote.host)  # YanfFail `auth` when not logged in
        r = self._gh("repo", "view", remote.repo, "--json", "visibility")
        visibility = None
        if r.ok:
            try:
                visibility = str(json.loads(r.stdout).get("visibility") or "").lower() or None
            except (ValueError, AttributeError):
                visibility = None
        warnings = []
        if visibility is None:
            warnings.append(f"couldn't tell whether {remote.path} is public: treat its issues as visible to anyone")
        elif visibility == "public":
            shown = "titles, status, risk and links" + (
                " and artifact text (sync_bodies = true)" if common.sync_bodies(self.settings) else "")
            warnings.append(f"{remote.path} is public: its issues' {shown} are visible to anyone")
        detail = f"gh is authenticated for {remote.host}; issues go to {remote.path}"
        detail += "".join(f"\n  ! {w}" for w in warnings)
        return {"tracker": self.name, "ok": True, "detail": detail, "repository": remote.path,
                "visibility": visibility, "warnings": warnings}

    # -- sync ----------------------------------------------------------------------

    def sync(self, repo):
        self.repo = repo
        res = common.empty_sync(self.name)
        remote = self.remote()
        base = repo.config.base_branch
        arts = self._artifacts()
        self._check_labels(arts)
        listed = self._read(remote)

        issues, skipped = self._resolve(arts, listed, res)  # ref -> current issue; refs left alone
        epic_of = {a.ref: f"epic/{a.meta.get('epic')}" for a in arts if a.type == "task"}
        by_ref = {a.ref: a for a in arts}

        def link(art):
            path = str(art.path.relative_to(repo.root))
            return f"{remote.web}/blob/{quote(base, safe='/')}/{quote(path, safe='/')}"

        creates = [a for a in arts if a.ref not in issues and a.ref not in skipped and a.status not in NOT_CREATED]
        listed_tasks = {a.ref: self._listed_tasks(issues[a.ref]["body"]) for a in arts
                        if a.type == "epic" and a.ref in issues}
        fallback = {}  # epic ref -> task refs whose sub-issue link failed this run

        def desired(art):
            body = _cap(common.issue_body(art, self.settings, link=link(art)))
            if art.type == "epic":
                body += self._task_list(art, arts, issues, listed_tasks.get(art.ref, []),
                                        fallback.get(art.ref, []))
            return {"title": self._title(art), "labels": self._labels(art),
                    "closed": art.status in CLOSED, "body": body}

        pending = {a.ref: self._diff(issues[a.ref], desired(a)) for a in arts if a.ref in issues}
        if not creates and not any(pending.values()):
            return res  # nothing different: the one read was the only call

        needed = set().union(*(self._labels(a) for a in creates), *(d.get("add", set()) for d in pending.values()))
        self._ensure_labels(remote, needed)

        for art in creates:
            want = desired(art)
            number = self._create(remote, want)
            common.record_ref(repo, art, str(number))
            issues[art.ref] = {"number": number, "title": want["title"], "labels": set(want["labels"]),
                               "closed": False, "body": want["body"]}
            entry = {"ref": art.ref, "tracker_ref": str(number)}
            parent = issues.get(epic_of.get(art.ref))
            if parent is not None:
                if self._link(remote, parent["number"], number):
                    entry["linked"] = "sub-issue"
                else:
                    fallback.setdefault(epic_of[art.ref], []).append(art.ref)
                    entry["linked"] = "task-list"
                    res["created"].append(entry)
                    self._list_in_epic(remote, by_ref[epic_of[art.ref]], parent, desired, art.ref, number, res)
                    continue
            res["created"].append(entry)

        for art in arts:
            if art.ref not in issues:
                continue
            change = self._diff(issues[art.ref], desired(art))
            if change:
                self._apply(remote, art, issues[art.ref], change, res)
        return res

    def _list_in_epic(self, remote, epic, current, desired, task_ref, number, res):
        """Write the epic's task list now, so a run that stops later doesn't lose it."""
        want = desired(epic)
        try:
            self._apply(remote, epic, current, {"body": want["body"]}, res)
        except YanfFail as e:
            raise YanfFail(f"{task_ref} (#{number}) isn't linked to {epic.ref}'s issue #{current['number']} or listed "
                           f"in it; add it to that issue by hand: {e.message}", code=e.code, ref=task_ref) from None
        current["body"] = want["body"]

    # -- reading -----------------------------------------------------------------

    def _read(self, remote):
        r = self._gh_ok("list the YANF issues", "issue", "list", "--repo", remote.repo, "--label", common.REF_LABEL,
                        "--state", "all", "--limit", str(LIMIT), "--json", LIST_FIELDS)
        try:
            items = json.loads(r.stdout or "[]")
        except ValueError:
            raise YanfFail("gh issue list didn't return JSON", code="gh-failed") from None
        if not isinstance(items, list):
            raise YanfFail("gh issue list didn't return a list", code="gh-failed")
        if len(items) >= LIMIT:
            raise YanfFail(f"{remote.path} has {LIMIT} or more issues labelled {common.REF_LABEL}, the most one "
                           "read returns; syncing could miss some and create duplicates, so nothing was written",
                           code="too-many-issues")
        out = []
        for it in items:
            if not isinstance(it, dict) or not isinstance(it.get("number"), int):
                continue
            labels = {lb.get("name") for lb in it.get("labels") or [] if isinstance(lb, dict)} - {None}
            out.append({"number": it["number"], "title": it.get("title") or "", "labels": labels,
                        "closed": str(it.get("state", "")).upper() == "CLOSED", "body": it.get("body") or ""})
        return sorted(out, key=lambda i: i["number"])

    def _artifacts(self):
        """Epics, each followed by its tasks; then tasks whose epic is missing."""
        epics = self.repo.all("epic")
        tasks = self.repo.all("task")
        out = []
        for e in epics:
            out.append(e)
            out += [t for t in tasks if t.meta.get("epic") == e.meta.get("name")]
        names = {e.meta.get("name") for e in epics}
        return out + [t for t in tasks if t.meta.get("epic") not in names]

    def _resolve(self, arts, listed, res):
        """Match each artifact to its issue: by `tracker_ref`, else by its `yanf-ref:<ref>` label.

        An artifact whose recorded issue isn't in the read is skipped, never created again.
        """
        by_number = {i["number"]: i for i in listed}
        by_ref = {}
        for i in listed:
            for lb in sorted(i["labels"]):
                if lb.startswith(common.REF_LABEL + ":"):
                    by_ref.setdefault(lb[len(common.REF_LABEL) + 1:], []).append(i)
        out, skipped = {}, set()
        for art in arts:
            key = art.meta.get("tracker_ref")
            key = None if key in (None, "") else str(key)
            if key is not None:
                issue = by_number.get(int(key)) if key.isdigit() else None
                refs = {lb.split(":", 1)[1] for lb in issue["labels"] if lb.startswith(common.REF_LABEL + ":")} \
                    if issue else set()
                if issue is None or refs - {art.ref}:
                    skipped.add(art.ref)
                if issue is None:
                    res["warnings"].append(
                        f"{art.ref}: issue #{key} isn't among the issues labelled `{common.REF_LABEL}`; skipped "
                        f"(give #{key} both the `{common.REF_LABEL}` and `{common.ref_label(art.ref)}` labels, "
                        f"or `yanf tracker record {art.ref} <number> --replace`)")
                elif refs - {art.ref}:
                    res["warnings"].append(f"{art.ref}: issue #{key} is labelled for {', '.join(sorted(refs))}; "
                                           "skipped")
                else:
                    out[art.ref] = issue
                continue
            found = by_ref.get(art.ref) or []
            if found:
                issue = found[0]
                common.record_ref(self.repo, art, str(issue["number"]), found_by=common.REF_LABEL)
                out[art.ref] = issue
                res["updated"].append({"ref": art.ref, "tracker_ref": str(issue["number"]), "changes": ["recorded"]})
                if len(found) > 1:
                    others = ", ".join(f"#{i['number']}" for i in found[1:])
                    res["warnings"].append(f"{art.ref}: {others} also carry {common.ref_label(art.ref)}; "
                                           f"using #{issue['number']}")
        return out, skipped

    # -- desired state -------------------------------------------------------------

    def _title(self, art):
        title = " ".join(str(art.meta.get("title") or "").split())
        return f"{art.ref}: {title}" if title else art.ref

    def _labels(self, art):
        labels = {common.REF_LABEL, common.ref_label(art.ref), common.status_label(self.settings, art.status)}
        if art.type == "task":
            tier = risk_mod.task_tier(self.repo.config, art)
            if tier in RISK_LEVELS:
                labels.add(common.risk_label(tier))
        return labels

    def _listed_tasks(self, body):
        """Issue numbers (and raw lines) in an epic body's task list."""
        _, marker, after = _norm(body).rpartition(TASKS_MARKER)
        if not marker:
            return []
        out = []
        for line in after.splitlines():
            m = _TASK_LINE.match(line.strip())
            if m:
                out.append((int(m.group(1)), line.strip()))
        return out

    def _task_list(self, epic, arts, issues, listed, failed):
        """The epic body's task list: tasks listed before, plus those whose link failed this run."""
        by_number = {issues[a.ref]["number"]: a for a in arts if a.type == "task" and a.ref in issues}
        lines = {}
        for number, raw in listed:
            lines[number] = raw
        for ref in failed:
            lines[issues[ref]["number"]] = None
        if not lines:
            return ""
        out = []
        for number in sorted(lines):
            task = by_number.get(number)
            if task is None:
                out.append(lines[number])  # not ours any more: keep the line as it is
            else:
                box = "x" if task.status in CLOSED else " "
                out.append(f"- [{box}] #{number} {self._title(task)}")
        return f"\n{TASKS_MARKER}\n**Tasks**\n\n" + "\n".join(out) + "\n"

    def _diff(self, current, want):
        change = {}
        if current["title"] != want["title"]:
            change["title"] = want["title"]
        if _norm(current["body"]) != _norm(want["body"]):
            change["body"] = want["body"]
        have = {lb for lb in current["labels"] if _managed(lb)}
        if want["labels"] - have:
            change["add"] = want["labels"] - have
        if have - want["labels"]:
            change["remove"] = have - want["labels"]
        if current["closed"] != want["closed"]:
            change["closed"] = want["closed"]
        return change

    def _family(self):
        """The labels every YANF repository gets: `yanf-ref`, each status and each risk tier."""
        return {common.REF_LABEL, *(common.status_label(self.settings, s) for s in common.STATUSES),
                *(common.risk_label(t) for t in RISK_LEVELS)}

    def _check_labels(self, arts):
        """Refuse, before any call or write, labels GitHub would reject as too long."""
        names = self._family().union(*(self._labels(a) for a in arts))
        long = sorted(n for n in names if len(n) > LABEL_MAX)
        if long:
            raise YanfFail(f"GitHub label names are at most {LABEL_MAX} characters; too long: {', '.join(long)} "
                           "(shorten the epic name or the [tracker.status_map] value)", code="label-too-long")

    # -- writing -------------------------------------------------------------------

    def _ensure_labels(self, remote, needed):
        """Create the missing YANF labels: the whole status and risk family, and `needed`."""
        family = self._family()
        r = self._gh_ok("list labels", "label", "list", "--repo", remote.repo, "--json", "name",
                        "--limit", str(LABEL_LIMIT))
        try:
            have = {lb.get("name") for lb in json.loads(r.stdout or "[]") if isinstance(lb, dict)}
        except (ValueError, TypeError, AttributeError):
            raise YanfFail("gh label list didn't return JSON", code="gh-failed") from None
        for name in sorted((family | set(needed)) - have):
            prefix = next((p for p in LABEL_COLORS if name.startswith(p)), common.REF_LABEL)
            r = self._gh("label", "create", name, "--repo", remote.repo, "--color", LABEL_COLORS[prefix],
                         "--description", "Managed by YANF")
            if not r.ok and "already exists" not in f"{r.stderr}{r.stdout}":
                raise YanfFail(f"gh couldn't create label {name}: {_reason(r)}", code="gh-failed")

    def _create(self, remote, want):
        args = ["issue", "create", "--repo", remote.repo, "--title", want["title"], "--body", want["body"]]
        for lb in sorted(want["labels"]):
            args += ["--label", lb]
        r = self._gh_ok(f"create the issue for {want['title']}", *args)
        m = _ISSUE_URL.search(r.stdout.strip())
        if not m:
            raise YanfFail("gh issue create didn't print the new issue's URL; the next sync finds the issue by "
                           "its label", code="gh-failed")
        return int(m.group(1))

    def _link(self, remote, parent, child):
        """Make `child` a sub-issue of `parent`. False when GitHub won't (the epic body lists it instead)."""
        host = [] if remote.host == "github.com" else ["--hostname", remote.host]
        api = f"repos/{remote.owner}/{remote.name}/issues"
        r = self._gh("api", f"{api}/{child}", *host, "--jq", ".id")
        child_id = r.stdout.strip()
        if not r.ok or not child_id.isdigit():
            return False
        r = self._gh("api", f"{api}/{parent}/sub_issues", *host, "--method", "POST", "-F", f"sub_issue_id={child_id}")
        return r.ok

    def _apply(self, remote, art, current, change, res):
        number = str(current["number"])
        changes = []
        edit = []
        if "title" in change:
            edit += ["--title", change["title"]]
            changes.append("title")
        if "body" in change:
            edit += ["--body", change["body"]]
            changes.append("body")
        for lb in sorted(change.get("add", ())):
            edit += ["--add-label", lb]
        for lb in sorted(change.get("remove", ())):
            edit += ["--remove-label", lb]
        if "add" in change or "remove" in change:
            changes.append("labels")
        if edit:
            self._gh_ok(f"update issue #{number}", "issue", "edit", number, "--repo", remote.repo, *edit)
        if change.get("closed") is True:
            reason = "not planned" if art.status == "discarded" else "completed"
            self._gh_ok(f"close issue #{number}", "issue", "close", number, "--repo", remote.repo, "--reason", reason)
            res["closed"].append({"ref": art.ref, "tracker_ref": number})
        elif change.get("closed") is False:
            self._gh_ok(f"reopen issue #{number}", "issue", "reopen", number, "--repo", remote.repo)
            changes.append("reopened")
        if changes:
            prior = next((u for u in res["updated"] if u["ref"] == art.ref), None)
            if prior is None:
                res["updated"].append({"ref": art.ref, "tracker_ref": number, "changes": changes})
            else:
                prior["changes"] += changes

    # -- the rest of the adapter interface ------------------------------------------

    def record(self, art, key, replace=False):
        key = str(key).strip().lstrip("#")
        if key and not key.isdigit():
            raise YanfFail(f"a GitHub tracker key is an issue number, not {key!r}", code="bad-key", ref=art.ref)
        return common.record(self.repo, art, key, replace=replace)

    def create_epic(self, epic):
        return None  # `sync` creates issues

    def create_task(self, task, parent_ref):
        return None

    # -- comments ----------------------------------------------------------------------

    def comment(self, art, body_md, key=None):
        """Comment on the artifact's issue; with `key`, keep one comment per key.

        `body_md` has already passed `common.outgoing_body`. Without `key` every call adds
        a comment. With it, the comment's first line is the hidden marker
        `<!-- yanf-note:<key> -->`, and a comment already carrying that marker, written by
        the account `gh` is authenticated as, is edited instead. That account is read first
        (`_account_id`), before any comment call; without `key` it isn't read. `warnings`
        counts the marker comments by other accounts, which are left alone.
        """
        number = self._issue_number(art)  # before any call: `not-synced` runs nothing
        remote = self.remote()
        if key is None:
            action, (url, _), warnings = "created", self._add_comment(remote, number, body_md), []
        else:
            account = self._account_id(remote)
            action, url, ignored, author = self._upsert_marked(remote, number, NOTE_MARKER.format(key=key), body_md,
                                                               account)
            warnings = ignored_warnings(ignored) + posted_as_warnings(account, author)
        return {"ref": art.ref, "tracker": self.name, "tracker_ref": str(number), "action": action, "url": url,
                "warnings": warnings}

    def _issue_number(self, art):
        key = art.meta.get("tracker_ref")
        key = "" if key is None else str(key).strip()
        if not key:
            raise YanfFail(f"{art.ref} has no issue yet: run `yanf tracker sync`, then comment again",
                           code="not-synced", ref=art.ref)
        if not key.isdigit():
            raise YanfFail(f"{art.ref}'s tracker_ref isn't a GitHub issue number; fix it with "
                           f"`yanf tracker record {art.ref} <number> --replace`", code="bad-key", ref=art.ref)
        return int(key)

    def _api(self, remote):
        """`(repos/<owner>/<name>, the --hostname arguments)` for `gh api`, as `_link` builds them."""
        host = [] if remote.host == "github.com" else ["--hostname", remote.host]
        return f"repos/{remote.owner}/{remote.name}", host

    def _account_id(self, remote):
        """The id of the account that posts. A marker comment is ours only when its author
        has this id (a login changes on a rename; the id doesn't).

        It is the account `gh` is authenticated as on the remote's host: one `gh api user`
        call, made whether or not `[tracker] account_id` is set. `auth`, `unreachable` and
        `rate-limited` come from `hostcli`. Any other failure, or a reply without an integer
        `id`, is `gh-failed`.

        `[tracker] account_id` never widens whose comments are edited past what the token's
        own account allows (a repository admin's token may edit anyone's comment, so the
        setting alone can't be trusted):
        - A value that isn't a positive integer is YanfError `config` (exit 2), raised before
          any `gh` call; the message names the setting and its type, never the value.
        - When the call succeeds (a person's token), a set `account_id` must equal the id it
          returned. A mismatch is YanfError `config` naming both ids; the configured value is
          never used in its place.
        - When the call fails the way it does for a GitHub App installation token (Actions'
          `GITHUB_TOKEN`: `_installation_token_refusal`), `account_id` is taken on trust only
          if it is `GITHUB_ACTIONS_BOT_ID`, the host is github.com, and the token is the
          workflow's own (`_gh_uses_the_workflow_token`: any App's token fails the same way).
          Anything else is YanfError `config`.
        - When the call fails any other way, `gh-failed`, set or not.
        After adding a comment the callers compare the reply's author with this id
        (`posted_as_warnings`).

        Callers run this before any write, so a failure posts and creates nothing.
        """
        configured = None
        if "account_id" in self.settings:
            configured = self.settings["account_id"]
            if type(configured) is not int or configured < 1:  # a bool is an int in Python
                raise YanfError("[tracker] account_id in yanf.toml must be a positive integer (the GitHub user id "
                                f"of the account that posts), not {_toml_type(configured)}; nothing was posted",
                                code="config")
        _, host = self._api(remote)
        r = self._gh_raw("api", "user", *host)
        if not r.ok:
            if configured is None:
                raise YanfFail("gh couldn't read the account it is authenticated as, so nothing was posted (yanf "
                               "edits only that account's own comments; a GitHub App installation token, such as "
                               "Actions' GITHUB_TOKEN, can't read it: for that token set [tracker] account_id in "
                               f"yanf.toml to {GITHUB_ACTIONS_BOT_ID}, the id of github-actions[bot]): "
                               f"{_raw_reason(r)}", code="gh-failed")
            if not _installation_token_refusal(r):
                raise YanfFail("gh couldn't read the account it is authenticated as, so [tracker] account_id "
                               f"couldn't be checked against it and nothing was posted: {_raw_reason(r)}",
                               code="gh-failed")
            if remote.host != "github.com" or configured != GITHUB_ACTIONS_BOT_ID:
                raise YanfError(f"[tracker] account_id in yanf.toml is {configured}, and gh's token is an "
                                "installation token, which can't read its own account. yanf takes account_id on "
                                f"trust only when it is {GITHUB_ACTIONS_BOT_ID}, the id of github-actions[bot] on "
                                "github.com (the account Actions' GITHUB_TOKEN posts as); nothing was posted",
                                code="config")
            if not _gh_uses_the_workflow_token():
                raise YanfError(f"[tracker] account_id in yanf.toml is {GITHUB_ACTIONS_BOT_ID}, the id of "
                                "github-actions[bot], and gh's token is an installation token, but not the "
                                "workflow's own: yanf takes that id on trust only in a GitHub Actions run "
                                "(GITHUB_ACTIONS is true) where the token gh uses (GH_TOKEN, then GITHUB_TOKEN) "
                                "is the workflow's GITHUB_TOKEN. Another GitHub App's token posts as another "
                                "account; nothing was posted", code="config")
            return configured
        try:
            data = json.loads(r.stdout or "null")
        except ValueError:
            data = None
        account = data.get("id") if isinstance(data, dict) else None
        if type(account) is not int:  # a bool is an int in Python
            raise YanfFail("gh didn't return the id of the account it is authenticated as, so nothing was posted",
                           code="gh-failed")
        if configured is not None and configured != account:
            raise YanfError(f"[tracker] account_id in yanf.toml is {configured}, but gh is authenticated as account "
                            f"{account}; yanf edits only the comments of the account whose token it holds, so "
                            "nothing was posted (remove account_id, or run with that account's token)",
                            code="config")
        return account

    def _missing_issue(self, r, remote, number):
        if "HTTP 404" in f"{r.stderr}\n{r.stdout}":
            raise YanfFail(f"issue #{number} isn't in {remote.path} (deleted or transferred?); nothing was "
                           f"posted and no issue was created in its place", code="not-found")

    def _comments(self, remote, number):
        """The issue's comments, oldest first. Refuses past MAX_COMMENTS; any failure raises.

        Parsed from unredacted output (`_gh_raw`): the bodies are other people's text and may
        hold anything. They are for comparing a first line with a marker, and nothing else:
        never put one in a result, an error, the log or stderr. `last_digest` also reads a
        comment's `updated_at`, and passes on only the datetime parsed from it.
        """
        api, host = self._api(remote)
        out, total = [], 0
        for page in range(1, MAX_COMMENTS // COMMENTS_PAGE + 2):
            r = self._gh_raw("api", f"{api}/issues/{number}/comments?per_page={COMMENTS_PAGE}&page={page}", *host)
            if not r.ok:
                self._missing_issue(r, remote, number)
                raise YanfFail(f"gh couldn't read the comments on issue #{number}, so nothing was posted: "
                               f"{_raw_reason(r)}", code="gh-failed")
            try:
                items = json.loads(r.stdout or "null")
            except ValueError:
                items = None
            if not isinstance(items, list):
                raise YanfFail(f"gh didn't return the list of comments on issue #{number}, so nothing was posted",
                               code="gh-failed")
            total += len(items)
            if total > MAX_COMMENTS:
                break
            out += [c for c in items if isinstance(c, dict)]
            if len(items) < COMMENTS_PAGE:
                return out
        raise YanfFail(f"issue #{number} has more than {MAX_COMMENTS} comments, the most yanf reads to find its "
                       "own; nothing was posted", code="too-many-comments")

    def _comment_url(self, r):
        try:
            url = json.loads(r.stdout or "null").get("html_url")
        except (ValueError, AttributeError):
            return None
        return url if isinstance(url, str) and url else None

    def _add_comment(self, remote, number, text):
        """Add a comment; return `(its URL, its author's id)`, each None if gh's reply
        didn't carry it.

        The text goes as `-f` (raw): `-F` would read a file when it starts with `@`.
        """
        api, host = self._api(remote)
        r = self._gh("api", f"{api}/issues/{number}/comments", *host, "--method", "POST", "-f", f"body={text}")
        if not r.ok:
            self._missing_issue(r, remote, number)
            raise YanfFail(f"gh couldn't comment on issue #{number}: {_reason(r)}", code="gh-failed")
        return self._comment_url(r), _reply_author(r)

    def _upsert_marked(self, remote, number, marker, body, account_id):
        """Keep one comment per marker on issue `number`: `(action, url, ignored, author)`,
        `author` being the `user.id` in a create's reply (None if it carried none, and None
        for an edit: GitHub's reply to an edit names the comment's first author, whoever
        edited it, so it says nothing about the account that wrote).

        The comment is `marker`, a newline, then `body`. A comment is ours when its first
        line (stripped) is the marker and its author's `user.id` is the int `account_id`
        (`_account_id`). The first of ours is edited (`updated`); with none, one is added
        (`created`). A marker comment by anyone else (another id, no `user`, no id) is never
        edited and never a reason to fail: `ignored` counts every one of them, those listed
        after ours too. If the read fails, nothing is written, so a retry can't add a second
        comment.

        The listed comments come from unredacted output (`_comments`). Only two values leave
        this function: the comment's id (an int, into the edit's path) and, when the edit's
        reply carries no URL, the listed `html_url`, through `hostcli.redact`.
        """
        api, host = self._api(remote)
        text = f"{marker}\n{body}"
        ours, ignored = None, 0
        for c in self._comments(remote, number):
            first = str(c.get("body") or "").split("\n", 1)[0].strip()
            if first != marker:
                continue
            user = c.get("user")
            author = user.get("id") if isinstance(user, dict) else None
            if type(author) is not int or author != account_id:  # a bool is an int in Python
                ignored += 1
            elif ours is None and type(c.get("id")) is int:
                ours = c
        if ours is None:
            url, author = self._add_comment(remote, number, text)
            return "created", url, ignored, author
        r = self._gh("api", f"{api}/issues/comments/{ours['id']}", *host, "--method", "PATCH", "-f", f"body={text}")
        if not r.ok:
            raise YanfFail(f"gh couldn't edit the comment on issue #{number}: {_reason(r)}", code="gh-failed")
        listed = ours.get("html_url")
        listed = hostcli.redact(listed) if isinstance(listed, str) and listed else None
        return "updated", self._comment_url(r) or listed, ignored, None

    # -- the digest issue ----------------------------------------------------------------

    def post_digest(self, date, body_md):
        """Keep one comment per date on the open issue labelled `yanf-digest`.

        `body_md` has already passed `common.outgoing_body`. With no open digest issue one
        is created, labelled and pinned (`issue_created`); closed ones are never reused. With
        several open, the lowest number is used. The comment's first line is the hidden
        marker `<!-- yanf-digest:<date> -->`; a comment already carrying it, written by the
        account `gh` is authenticated as, is edited. That account is read first
        (`_account_id`), so when it can't be read no issue, label or pin is created.
        `warnings` counts the marker comments by other accounts, which are left alone.
        """
        remote = self.remote()
        account = self._account_id(remote)  # before any other call
        warnings = []
        numbers = self._digest_issues(remote)
        created = not numbers
        if created:
            number = self._create_digest_issue(remote, warnings)
        else:
            number = numbers[0]
            if len(numbers) > 1:
                others = ", ".join(f"#{n}" for n in numbers[1:])
                warnings.append(f"{len(numbers)} open issues are labelled `{DIGEST_LABEL}`; using #{number}, the "
                                f"lowest (close or unlabel {others})")
        action, url, ignored, author = self._upsert_marked(remote, number, DIGEST_MARKER.format(date=date), body_md,
                                                           account)
        warnings += ignored_warnings(ignored) + posted_as_warnings(account, author)
        return {"tracker": self.name, "date": date, "action": action, "issue": number, "url": url,
                "issue_created": created, "warnings": warnings}

    def last_digest(self):
        """When the newest digest was posted: an aware UTC datetime, or None.

        Read from the issue `post_digest` would use, the lowest-numbered open `yanf-digest`
        issue, with the reads it makes (`_account_id` first, `_digest_issues`, `_comments`)
        and no write: with no open digest issue the result is None and none is created. A
        comment is a digest of ours by `_upsert_marked`'s test: its first line, stripped, is a
        digest marker, here for any real date, and its author's `user.id` is the int
        `_account_id` returned. Among those whose `updated_at` is a time, the one with the
        newest date in its marker gives the result, its `updated_at` (the first listed, when
        two name the same date: the one `post_digest` edits). The newest is chosen by the
        marker's date, not by `updated_at`, so an edit to an older digest doesn't move it. A
        comment whose `updated_at` is missing or not a time is skipped.

        Any failure of a read raises, with the code it has in `post_digest`. The comments
        come from unredacted output (`_comments`): only the datetime leaves this method.
        """
        remote = self.remote()
        account = self._account_id(remote)  # before any other call, as in `post_digest`
        numbers = self._digest_issues(remote)
        if not numbers:
            return None
        newest_day, posted = None, None
        for c in self._comments(remote, numbers[0]):
            day = _marker_day(str(c.get("body") or "").split("\n", 1)[0].strip())
            if day is None or (newest_day is not None and day <= newest_day):
                continue
            user = c.get("user")
            author = user.get("id") if isinstance(user, dict) else None
            if type(author) is not int or author != account:  # a bool is an int in Python
                continue
            at = _utc_time(c.get("updated_at"))
            if at is not None:
                newest_day, posted = day, at
        return posted

    def _digest_issues(self, remote):
        """The numbers of the open issues labelled `yanf-digest`, lowest first."""
        r = self._gh_ok("list the digest issues", "issue", "list", "--repo", remote.repo, "--label", DIGEST_LABEL,
                        "--state", "open", "--json", "number", "--limit", str(DIGEST_LIMIT))
        try:
            items = json.loads(r.stdout or "[]")
        except ValueError:
            items = None
        if not isinstance(items, list) or not all(
                isinstance(i, dict) and type(i.get("number")) is int for i in items):
            raise YanfFail("gh issue list didn't return the digest issues' numbers; nothing was posted",
                           code="gh-failed")
        return sorted(i["number"] for i in items)

    def _create_digest_issue(self, remote, warnings):
        """Create, label and pin the digest issue; return its number. A failed pin is a warning."""
        r = self._gh("label", "create", DIGEST_LABEL, "--repo", remote.repo, "--color", DIGEST_LABEL_COLOR,
                     "--description", "Managed by YANF")
        if not r.ok and "already exists" not in f"{r.stderr}{r.stdout}":
            raise YanfFail(f"gh couldn't create label {DIGEST_LABEL}: {_reason(r)}", code="gh-failed")
        number = self._create(remote, {"title": DIGEST_TITLE, "body": DIGEST_ISSUE_BODY, "labels": {DIGEST_LABEL}})
        try:
            r = self._gh("issue", "pin", str(number), "--repo", remote.repo)
            why = None if r.ok else _reason(r)
        except YanfFail as e:  # hostcli's own refusals (auth, rate limit): the issue exists, so go on
            why = e.message
        if why is not None:
            warnings.append(f"couldn't pin digest issue #{number} (pin it by hand): {why}")
        return number

    def transition(self, art, status):
        return None  # status is mirrored as a label by `sync`

    def get(self, art):
        return {"ref": art.ref, "status": art.status, "tracker_ref": art.meta.get("tracker_ref")}

    def is_approved(self, art):
        return {"approved": art.status in ("approved", "done") and bool(art.meta.get("approved_by")),
                "by": art.meta.get("approved_by"), "at": art.meta.get("approved_at")}


ADAPTER = GitHubTracker
