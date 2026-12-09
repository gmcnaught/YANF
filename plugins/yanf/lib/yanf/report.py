"""Material for the PM loop (design §9.1): `yanf report digest` and `yanf report post`.

`digest` computes facts from the local files and the audit log: no model, no
file written, and no network call except with `--since last-digest` or
`--main`. It covers the log as checked out, so events not yet committed are
seen only in the checkout that made them. `--since last-digest` asks the
tracker adapter when the newest digest was posted (`last_digest`: on `github`,
the reads `post` makes). With `--main` it also reads CI at the tip of the base
branch from the code host (`main_health`): reads only, and a read that fails
is reported in the digest, not as an error.

`post` stores a digest a person or agent wrote, one per date, through the
tracker adapter's `post_digest`. The text is checked (`outgoing_body`) before
the tracker is asked to do anything.
"""

import re
from datetime import date as date_cls, datetime, timedelta, timezone

from . import inbox, log
from .errors import YanfError
from .forge import get_driver
from .output import Result
from .trackers import common as tracker_common, get_tracker
from .util import age_days, now_iso

DEFAULT_SINCE = "1d"
LAST_DIGEST = "last-digest"  # `--since last-digest`: from when the newest digest was posted
MAX_WINDOW_DAYS = 14  # the furthest back `last-digest` starts the window
_RELATIVE = re.compile(r"^([0-9]+)([dh])$")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_ISO = "%Y-%m-%dT%H:%M:%SZ"
# Tasks an epic's total leaves out.
NOT_COUNTED = {"discarded", "archived"}


def _time(value):
    """An ISO time as an aware UTC datetime (no zone means UTC), or None."""
    if not isinstance(value, str):
        return None
    try:
        t = datetime.fromisoformat(value.strip())
    except ValueError:
        return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return t.astimezone(timezone.utc)


def parse_since(when, now):
    """`<N>d`, `<N>h` (before `now`) or an ISO time, as an aware UTC datetime. Anything else exits 2."""
    text = (when or "").strip()
    m = _RELATIVE.match(text)
    try:
        if m:
            n = int(m.group(1))
            return now - (timedelta(days=n) if m.group(2) == "d" else timedelta(hours=n))
        t = _time(text)
    except (OverflowError, ValueError):
        t = None
    if t is None:
        raise YanfError("--since takes an ISO time (2026-01-31T09:00:00Z; no zone means UTC), <N>d / <N>h or "
                        f"{LAST_DIGEST}, got {when!r}", code="usage")
    return t


def window_start(repo, since, now):
    """Where the digest's window starts: `(start, since_source, warnings)`.

    `since` is the `--since` text. None is the default, `DEFAULT_SINCE` before `now`
    (`default`); a duration or a time is `parse_since`'s (`argument`). Neither loads the
    tracker, so neither makes a host call.

    `last-digest` asks the tracker adapter when the newest digest was posted (`last_digest`,
    which may call the host; a failure there is raised, so no digest is computed from a window
    that wasn't read). None found is the default (`default`). Otherwise the start is that time
    (`last-digest`), moved to `now` when it is later than `now`, and to `MAX_WINDOW_DAYS`
    before `now`, with a warning, when it is further back than that.
    """
    if since is None:
        return parse_since(DEFAULT_SINCE, now), "default", []
    if since.strip() != LAST_DIGEST:
        return parse_since(since, now), "argument", []
    posted = get_tracker(repo).last_digest()
    if posted is None:
        return parse_since(DEFAULT_SINCE, now), "default", []
    earliest = now - timedelta(days=MAX_WINDOW_DAYS)
    if posted < earliest:
        return earliest, LAST_DIGEST, [f"the last digest was posted {posted.strftime(_ISO)}, more than "
                                       f"{MAX_WINDOW_DAYS} days ago; the window starts {MAX_WINDOW_DAYS} days back"]
    return min(posted, now), LAST_DIGEST, []


def _main_health(config):
    """CI at the tip of the base branch, read from the code host (`driver.commit_ci`: reads only,
    no `auth status`). A read that fails is `unavailable` with the error's code, never an error
    of the digest; the host's own text stays out."""
    try:
        branch = config.base_branch
        return {"source": config.forge, "branch": branch, **get_driver(config).commit_ci(branch)}
    except YanfError as e:  # YanfFail too
        if e.code == "not-implemented":
            return {"source": "not-implemented"}
        return {"source": "unavailable", "error": e.code}


def digest(repo, since=None, main=False):
    """Project facts since `since` (the `--since` text; default 1d), as a Result.

    `main`: also read CI at the tip of the base branch from the code host, into `main_health`.
    Without it no host call is made for `main_health`, which is `{"source": "not-requested"}`
    (`--since last-digest` may still call the tracker's host: see `window_start`)."""
    as_of = now_iso()
    now = _time(as_of) or datetime.now(timezone.utc)
    start, since_source, window_warnings = window_start(repo, since, now)
    entries, skipped = log.read_tolerant(repo.config)

    moved, done_in_window = [], set()
    for e in entries:
        ref, at = e.get("ref"), _time(e.get("ts"))
        if not isinstance(ref, str) or at is None or at < start:
            continue
        if e.get("event") == "advance":
            frm, to = e.get("frm"), e.get("to")
        elif e.get("event") == "gate-approve" and ref.startswith("prd/"):
            # Only a PRD in review can be approved. A task's plan approval changes no status.
            frm, to = "in-review", "approved"
        else:
            continue
        art = repo.find(ref)
        moved.append((at, {"ref": ref, "title": art.meta.get("title") if art else None, "from": frm, "to": to,
                           "at": e.get("ts")}))
        if to == "done":
            done_in_window.add(ref)
    moved.sort(key=lambda pair: pair[0])  # stable: the log's order within one second
    moved = [row for _, row in moved]
    moved_summary = _summarize(moved)

    tasks = repo.all("task")
    status = {t.ref: t.status for t in tasks}
    # Moved to `done` in the window, and still done.
    done_since = {ref for ref in done_in_window if status.get(ref) == "done"}

    unblocked = []
    for t in tasks:
        deps = [str(d) for d in t.meta.get("depends_on") or []]
        if (t.status == "open" and deps and all(status.get(d) == "done" for d in deps)
                and any(d in done_since for d in deps)):
            unblocked.append({"ref": t.ref, "title": t.meta.get("title"), "depends_on": deps})

    stale = []
    for t in tasks:
        age = age_days(t.meta.get("updated"), as_of) if t.status == "in-progress" else None
        if age is not None and age >= repo.config.stale_days:
            stale.append({"ref": t.ref, "title": t.meta.get("title"), "age_days": age})

    epics = []
    for e in repo.all("epic"):
        if e.status == "done" and e.ref not in done_in_window:
            continue  # done before the window
        counted = [t for t in repo.tasks_for(e.meta.get("name")) if t.status not in NOT_COUNTED]
        n_done = sum(1 for t in counted if t.status == "done")
        epics.append({"ref": e.ref, "status": e.status, "done": n_done, "total": len(counted),
                      "percent": n_done * 100 // len(counted) if counted else 0,
                      "done_since": [t.ref for t in counted if t.ref in done_since]})

    intake_new = [{"ref": i.ref, "title": i.meta.get("title"), "kind": i.meta.get("kind"),
                   "age_days": age_days(i.meta.get("created"), as_of)}
                  for i in repo.all("intake") if i.status == "new"]

    warnings = window_warnings + ([f"skipped {skipped} unreadable line(s) in .yanf/log.jsonl"] if skipped else [])
    main_health = _main_health(repo.config) if main else {"source": "not-requested"}
    if main_health["source"] == "unavailable":
        warnings.append(f"main_health unavailable: {main_health['error']}")

    data = {
        "as_of": as_of,
        "since": start.strftime(_ISO),
        "since_source": since_source,
        "log_last_event_at": entries[-1].get("ts") if entries else None,
        "needs_you": inbox.items(repo),
        "moved": moved,
        "moved_summary": moved_summary,
        "unblocked": unblocked,
        "stale": stale,
        "epics": epics,
        "intake_new": intake_new,
        "main_health": main_health,
        "warnings": warnings,
    }
    return Result(data=data, render=_render)


def _summarize(moved):
    """One entry per ref in `moved` (rows sorted by time): first `from`, last `to`, how many moves.

    Ordered by each ref's last row. `moved` is already in time order (parsed times, the log's
    order within a tie), so the position of the last row is the order by `last_at`.
    """
    by_ref, last_row = {}, {}
    for n, row in enumerate(moved):
        entry = by_ref.setdefault(row["ref"], {"ref": row["ref"], "title": row["title"], "from": row["from"],
                                               "to": None, "moves": 0, "last_at": None})
        entry["to"], entry["last_at"] = row["to"], row["at"]
        entry["moves"] += 1
        last_row[row["ref"]] = n
    return sorted(by_ref.values(), key=lambda entry: last_row[entry["ref"]])


def _moved_line(s):
    count = "1 move" if s["moves"] == 1 else f"{s['moves']} moves"
    if s["from"] is not None and s["from"] == s["to"]:
        return f"{_name(s)}: back to {s['to']} ({count})"
    line = f"{_name(s)}: " + (f"{s['from']} → " if s["from"] is not None else "") + f"{s['to']}"
    return line + (f" ({count})" if s["moves"] > 1 else "")


def _days(n):
    return f"{n}d" if n is not None else "?"


def _name(row):
    return f"{row['ref']} {row['title']}" if row.get("title") else row["ref"]


def _render(result):
    d = result.data
    sections = [
        ("NEEDS YOU", [f"[{i['kind']}] {_name(i)} — {i['why']} ({_days(i['age_days'])})" for i in d["needs_you"]]),
        ("MOVED", [_moved_line(s) for s in d["moved_summary"]]
         + [f"{_name(u)}: unblocked ({', '.join(u['depends_on'])} done)" for u in d["unblocked"]]),
        ("AT RISK (stale)", [f"{_name(s)}: no update for {s['age_days']} days" for s in d["stale"]]),
        ("NEW INTAKE", [f"{_name(i)} ({i['kind']}, {_days(i['age_days'])})" for i in d["intake_new"]]),
        ("EPICS", [f"{e['ref']} {e['status']} {e['done']}/{e['total']} ({e['percent']}%)"
                   + (f" · done since: {', '.join(e['done_since'])}" if e["done_since"] else "")
                   for e in d["epics"]]),
    ]
    health = d["main_health"]
    if health["source"] == "unavailable":
        sections.append(("MAIN", [f"unavailable ({health['error']})"]))
    elif health["source"] == "not-implemented":
        sections.append(("MAIN", ["not implemented for GitLab"]))
    elif health["source"] != "not-requested":
        sections.append(("MAIN", [f"{health['branch']} {health['ci']} at {health['sha'][:12]}"]
                         + [c["name"] + (f" {c['url']}" if c["url"] else "") for c in health["checks"]]))
    out = []
    for heading, lines in sections:
        out += [heading] + [f"  {ln}" for ln in lines or ["none"]] + [""]
    out += [f"! {w}" for w in d["warnings"]]
    return "\n".join(out)


def _today():
    return date_cls.today().isoformat()  # the local date


def digest_date(value):
    """`--date` as a real `YYYY-MM-DD` day; None means today's local date. Anything else exits 2."""
    if value is None:
        return _today()
    try:
        if not _DATE.fullmatch(value):
            raise ValueError
        return date_cls.fromisoformat(value).isoformat()
    except ValueError:
        raise YanfError("--date takes a real day as YYYY-MM-DD (2026-01-31)", code="usage") from None


def post(repo, body, date=None):
    """Store a written digest on the tracker (prd/pm-digest R4), as a Result.

    `body` is the digest's text, not a path. It passes `outgoing_body` (size, credentials)
    here, before the tracker is loaded or asked to do anything, so no caller can skip it.
    """
    text, warnings = tracker_common.outgoing_body(body)
    date = digest_date(date)
    tr = get_tracker(repo)
    res = tr.post_digest(date, text)
    res = {**res, "warnings": warnings + list(res.get("warnings") or [])}
    where = {k: res[k] for k in ("issue", "path") if res.get(k) is not None}
    log.record(repo.config, "report-post", tracker=tr.name, date=date, action=res["action"], **where)
    return Result(data=res, render=_render_post)


def _render_post(result):
    d = result.data
    if "path" in d:
        out = [f"digest {d['date']}: {d['action']} {d['path']} (not committed)"]
    else:
        out = [f"digest {d['date']}: comment {d['action']} on issue #{d['issue']}"
               + (f" ({d['url']})" if d.get("url") else "")]
        if d.get("issue_created"):
            out.append(f"  new digest issue #{d['issue']}: there was no open issue labelled yanf-digest")
    return "\n".join(out + [f"  ! {w}" for w in d["warnings"]])
