"""Workday job boards, read so that a normal day costs a few requests per board.

Every Workday board sits behind the same gatekeeper, which turns us away when we ask too often. So instead of
running many searches on every board every day, each board's open jobs are kept in CACHE/workday/<board>.json:

  every day   read the board's list from the newest job down, and stop at the first page of jobs we already know
  once a week read the whole list; jobs no longer on it have closed and are dropped. A seventh of the boards are
              read in full each day, so the work is spread out. A board never read in full is read in full at the
              first chance (SWEEP_PAGES_PER_RUN limits how much of that happens in one run; the rest wait a day)

Workday stops listing at 2,000 jobs (past that it repeats its last page), so bigger boards are read one job family
at a time. If a full read can't reach the end, nothing is dropped that day; a job not seen for STALE_DAYS is dropped.
"""
from __future__ import annotations

import json
import re
import threading
import time
import zlib
from datetime import date, timedelta

from onise.paths import CACHE, load_json, save_json
from onise.sources.web import KeptJobs, SourceError, http, stop_after, strip_html  # noqa: F401

PAGE = 20                  # Workday returns at most 20 jobs per request
LIST_CAP = 2000            # Workday won't page past this many jobs in one list
DAILY_MAX_PAGES = 15       # the daily check reads at most this many pages (300 jobs) per board
SWEEP_DAYS = 7             # each board is read in full once a week
SWEEP_PAGES_PER_RUN = 400  # list pages spent on full reads in one run (about 15 minutes at Workday's pace)
MINUTES_PER_RUN = 120      # Workday gets at most this long in a run (lists and ads), so the run always finishes
AD_FIRST_MINUTES = 50      # nursing ads already known but not yet read are read first, for at most this long
LIST_MINUTES = 100         # boards not read by this time keep their saved jobs, leaving time for new ads
STALE_DAYS = 21            # a job not seen on its board for this long is dropped even without a full read
SPLIT_BY = ("jobFamilyGroup", "jobFamily")  # filters used to read a board bigger than LIST_CAP, in order of choice

_budget = {"pages": SWEEP_PAGES_PER_RUN}
_start = {}
_budget_lock = threading.Lock()


def begin():
    """Start Workday's time in this run (once): its limit of MINUTES_PER_RUN counts from here."""
    _start.setdefault("t", time.monotonic())
    stop_after("https://www.myworkdayjobs.com", MINUTES_PER_RUN * 60)


def minutes_used() -> float:
    return (time.monotonic() - _start["t"]) / 60 if _start else 0.0


def _board(emp):
    tenant, site = emp["tenant"], emp["site"]
    base = f"https://{tenant}.{emp['wd']}.myworkdayjobs.com"
    return base, f"{base}/wday/cxs/{tenant}/{site}", re.sub(r"[^A-Za-z0-9_-]", "_", f"{tenant}_{site}")


def saved_jobs(emp):
    """The board's jobs as saved from earlier reads, without asking Workday anything."""
    base, api, board = _board(emp)
    state = load_json(CACHE / "workday" / f"{board}.json") or {}
    return _jobs(base, api, emp["tenant"], emp["site"], state.get("jobs") or {})


def last_read(emp) -> str:
    """When this board was last read without trouble ("" if never), so the longest-waiting boards go first."""
    board = re.sub(r"[^A-Za-z0-9_-]", "_", f"{emp['tenant']}_{emp['site']}")
    return (load_json(CACHE / "workday" / f"{board}.json") or {}).get("read", "")


def _today() -> date:
    return date.today()


def _list(api, facets, offset):
    res = json.loads(http(api + "/jobs", {"appliedFacets": facets, "limit": PAGE, "offset": offset, "searchText": ""}))
    return [p for p in res.get("jobPostings", []) if p.get("externalPath")], res


def _split(res, facets):
    """A filter that splits a big board into lists Workday will page to the end: (name, values) or None."""
    total = res.get("total") or 0
    by_name = {f.get("facetParameter"): f.get("values") or [] for f in res.get("facets", [])}
    for name in SPLIT_BY:
        values = [v for v in by_name.get(name, []) if v.get("id") and v.get("count")]
        if name not in facets and values and all(v["count"] < LIST_CAP for v in values) \
                and sum(v["count"] for v in values) >= total:
            return name, values
    return None


def _sweep(api, facets, state, found, save):
    """Read the whole list, page by page, keeping the place in state["resume"] so a read cut short (by the page
    budget, or the gatekeeper) carries on next run. True once the list has been read to its end."""
    r = state.get("resume")
    if not r:
        if not _take(1):
            return False
        posts, res = _list(api, facets, 0)
        split = _split(res, facets) if (res.get("total") or 0) >= LIST_CAP else None
        r = state["resume"] = {"started": _today().isoformat(), "by": split[0] if split else "",
                               "parts": [v["id"] for v in split[1]] if split else [None], "part": 0, "offset": 0,
                               "found": [], "cut_short": False, "total": res.get("total") or 0}
        if not split:
            found.update((p["externalPath"], p) for p in posts)
            r["found"] += [p["externalPath"] for p in posts]
            r["offset"] = PAGE
            if len(posts) < PAGE:
                r["part"] = 1
    known = set(r["found"])
    while r["part"] < len(r["parts"]):
        if not _take(1):
            save()
            return False
        part = r["parts"][r["part"]]
        posts, _ = _list(api, {**facets, r["by"]: [part]} if r["by"] else facets, r["offset"])
        new = [p for p in posts if p["externalPath"] not in known]
        if posts and not new:            # past 2,000 jobs Workday repeats its last page: this list can't be finished
            r["cut_short"] = True
        found.update((p["externalPath"], p) for p in new)
        known.update(p["externalPath"] for p in new)
        r["found"] += [p["externalPath"] for p in new]
        if len(posts) < PAGE or not new:
            r["part"], r["offset"] = r["part"] + 1, 0
        else:
            r["offset"] += PAGE
        save()
    return True


def _days_ago(posted_on: str):
    """Workday says "Posted Today", "Posted Yesterday", "Posted 3 Days Ago" or "Posted 30+ Days Ago"."""
    s = (posted_on or "").lower()
    if "today" in s:
        return 0
    if "yesterday" in s:
        return 1
    m = re.search(r"(\d+)\s*days? ago", s)
    return int(m.group(1)) if m and "+" not in s else None


def _newest(api, facets, first, known):
    """Jobs from the top of the list down, until a whole page is jobs we already know (and none posted today or
    yesterday, which Workday lists in no set order)."""
    seen = {}
    posts, _ = first
    for page in range(DAILY_MAX_PAGES):
        if page:
            posts, _ = _list(api, facets, page * PAGE)
        fresh = [p for p in posts if p["externalPath"] not in known and p["externalPath"] not in seen]
        seen.update((p["externalPath"], p) for p in posts)
        recent = any(_days_ago(p.get("postedOn")) in (0, 1) for p in posts)
        if len(posts) < PAGE or not (fresh or recent):
            break
    return seen


def _sweep_due(state, slot, today):
    if not state.get("swept"):
        return True
    age = (today - date.fromisoformat(state["swept"])).days
    return age >= SWEEP_DAYS and (today.toordinal() % SWEEP_DAYS == slot or age >= 2 * SWEEP_DAYS)


def _take(pages):
    with _budget_lock:
        if pages > _budget["pages"]:
            return False
        _budget["pages"] -= pages
        return True


def _detail(api, path):
    info = json.loads(http(api + path)).get("jobPostingInfo", {})
    country = ((info.get("jobRequisitionLocation") or {}).get("country") or {}).get("alpha2Code", "")
    return (strip_html(info.get("jobDescription", "")), info.get("location") or "", info.get("externalUrl"),
            info.get("timeType") or "", (info.get("startDate") or "")[:10], country)


def workday(emp, _queries=None):
    """All open jobs on one Workday board (the employer's "facets" from config narrow it, e.g. to one country)."""
    tenant, site = emp["tenant"], emp["site"]
    base, api, board = _board(emp)
    facets = emp.get("facets") or {}
    path = CACHE / "workday" / f"{board}.json"
    state = load_json(path) or {"swept": "", "jobs": {}}
    today = _today()
    if state.get("resume") and (today - date.fromisoformat(state["resume"]["started"])).days > SWEEP_DAYS:
        del state["resume"]                                  # a full read left too long ago: start it again
    found = {}
    begin()
    if minutes_used() > LIST_MINUTES:
        out = _jobs(base, api, tenant, site, state["jobs"])
        print(f"    workday {board}: not read (time for lists is up); {len(out)} saved jobs kept", flush=True)
        if out:
            raise KeptJobs(f"not read this run (kept {len(out)} jobs from earlier reads)", out)
        raise SourceError("not read this run: time for Workday lists is up")

    def save():  # add what was found so far, and keep it, so nothing read is lost if the run stops
        for key, p in found.items():
            if key not in state["jobs"]:
                ago = _days_ago(p.get("postedOn"))
                state["jobs"][key] = {"title": p.get("title", ""), "loc": p.get("locationsText", ""),
                                      "posted": (today - timedelta(days=ago)).isoformat() if ago is not None else ""}
            state["jobs"][key]["seen"] = today.isoformat()
        save_json(path, state)

    mode = "full read" if state.get("resume") or _sweep_due(state, zlib.crc32(board.encode()) % SWEEP_DAYS, today) \
        else "new jobs"
    try:
        if state.get("resume") or _sweep_due(state, zlib.crc32(board.encode()) % SWEEP_DAYS, today):
            if _sweep(api, facets, state, found, save):
                r = state.pop("resume")
                if len(r["found"]) < 0.9 * r.get("total", 0):   # the list came back much shorter than it said
                    r["cut_short"] = True
                if not r["cut_short"]:  # read to the end: jobs not seen since it began are no longer listed
                    save()
                    state["jobs"] = {k: v for k, v in state["jobs"].items() if v.get("seen", "") >= r["started"]}
                state["swept"] = today.isoformat()
            else:                       # the full read waits for the next run (no page budget left): new jobs now
                found.update(_newest(api, facets, _list(api, facets, 0), state["jobs"]))
        else:
            found.update(_newest(api, facets, _list(api, facets, 0), state["jobs"]))
    except Exception as err:
        save()
        out = _jobs(base, api, tenant, site, state["jobs"])
        print(f"    workday {board}: {mode} stopped ({err}); {len(found)} read, {len(out)} saved jobs kept", flush=True)
        if out:
            raise KeptJobs(f"{err} (kept {len(out)} jobs from earlier reads)", out) from err
        raise
    state["read"] = today.isoformat()
    save()
    cutoff = (today - timedelta(days=STALE_DAYS)).isoformat()
    state["jobs"] = {k: v for k, v in state["jobs"].items() if v.get("seen", "") >= cutoff}
    save_json(path, state)

    print(f"    workday {board}: {mode}{' (finished)' if state.get('swept') == today.isoformat() else ''}, "
          f"{len(found)} read, {len(state['jobs'])} open", flush=True)
    return _jobs(base, api, tenant, site, state["jobs"])


def _jobs(base, api, tenant, site, jobs):
    return [{"key": f"wd:{tenant}:{k}", "title": v["title"], "loc": v["loc"], "url": f"{base}/{site}{k}",
             "posted": v["posted"], "confirmed": v.get("seen", ""),   # the day it was last seen on the board
             "detail": (lambda k=k: _detail(api, k))} for k, v in jobs.items()]
