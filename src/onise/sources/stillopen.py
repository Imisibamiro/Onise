"""Jobs that vanish from a board's list are dropped only once their own page says they are gone.

Phenom careers sites publish their jobs as numbered lists (sitemap1.xml, sitemap2.xml, ...) which at times leave out
jobs that are still open: on 27 December 2026, 26 open LCMC Health jobs left the site that way and came back a few runs
later. So the jobs we list from each of these boards are kept in CACHE/open_jobs/<host>.json, and one missing from
today's list has its page opened:
  the page shows the ad       still open: kept, counted as seen open today, and looked at again tomorrow
  the page is gone (404/410)  closed: dropped
  anything else               we don't know: kept with the day it was last seen open, so the policy's limit
                              (open_check) takes it off the list if that goes on
"""
import re
import time
from collections import Counter
from datetime import date, timedelta

from onise.paths import CACHE, load_json, save_json
from onise.sources import boards, web

READERS = ("phenom",)    # the "ats" values this is done for
CHECKS_PER_RUN = 800     # pages opened per board in one run at most, the longest unseen first
MINUTES_PER_BOARD = 10   # and for at most this long; jobs not reached count as "we don't know"
REFUSALS = 5             # after this many refused pages in a row the site is left alone until the next run
FORGET_DAYS = 14         # a job whose page hasn't answered clearly for this long is forgotten


def _path(emp):
    return CACHE / "open_jobs" / f"{re.sub(r'[^A-Za-z0-9.-]', '_', emp['host'])}.json"


def page_answer(url) -> str:
    """"open", "closed", "refused" (we may not look just now) or "unknown"."""
    try:
        return "open" if boards.posting_in(web.http(url)).get("description") else "unknown"
    except Exception as err:  # noqa: BLE001  blocked, timed out, bot check: we don't know
        code = getattr(err, "code", None)
        return "closed" if code in (404, 410) else "refused" if code in (401, 403, 429) else "unknown"


def begin(emps, ads_dir, job_id):
    """The first time a board is read this way there is no memory of it, so it starts from the ads already saved from
    it (the ads folder), so jobs dropped wrongly before are looked at too. job_id: key -> the ad file's name."""
    new = {e["host"]: e for e in emps if e.get("ats") in READERS and not _path(e).exists()}
    if not new:
        return
    found = {host: {} for host in new}
    for file in ads_dir.glob("*.json"):
        text = file.read_text()
        host = next((h for h in new if f"https://{h}/" in text), None)
        ad = load_json(file) if host else None
        job = boards.PHENOM_JOB.search((ad or {}).get("url") or "") if isinstance(ad, dict) else None
        if not job:
            continue
        key = f"ph:{host}:{job.group(1)}"
        if job_id(key) == file.stem:
            found[host][key] = {"url": ad["url"], "title": boards.phenom_title(job.group(2)), "seen": ad.get("fetched", "")[:10]}
    for host, jobs in found.items():
        save_json(_path(new[host]), jobs)


def keep_open(emp, listed, wanted):
    """The board's list for today plus the jobs missing from it that aren't known to be closed. wanted(posting): is it
    one of our roles? Other jobs are neither remembered nor looked at."""
    if emp.get("ats") not in READERS:
        return listed
    today = date.today()
    known = load_json(_path(emp)) or {}
    here = {p["key"] for p in listed}
    now = {p["key"]: {"url": p["url"], "title": p["title"], "seen": today.isoformat()} for p in listed if wanted(p)}
    missing = sorted(((k, j) for k, j in known.items() if k not in here), key=lambda x: x[1]["seen"])
    end, tally, kept, asked, refused = time.monotonic() + MINUTES_PER_BOARD * 60, Counter(), [], 0, 0
    for key, job in missing:
        if job.get("checked") == today.isoformat():
            answer = "open"        # its page showed the ad earlier today
        elif asked >= CHECKS_PER_RUN or refused >= REFUSALS or time.monotonic() > end:
            answer = "not looked at"
        else:
            answer = page_answer(job["url"])
            asked += 1
            refused = refused + 1 if answer == "refused" else 0
        tally[answer] += 1
        if answer == "open":
            job = {**job, "seen": today.isoformat(), "checked": today.isoformat()}
        elif answer == "closed" or job["seen"] < (today - timedelta(days=FORGET_DAYS)).isoformat():
            continue
        now[key] = job
        kept.append({"key": key, "title": job["title"], "loc": "", "url": job["url"], "posted": "", "confirmed": job["seen"],
                     "detail": (lambda u=job["url"]: boards.posting_detail(u))})
    save_json(_path(emp), now)
    if missing:
        print(f"    {emp['name']}: {len(missing)} jobs missing from its list; their own pages say {dict(tally)}", flush=True)
    return listed + kept
