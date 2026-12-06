"""The inbox: ads that other runners hand over, one file per runner per country, sorted like every other job.

A runner writes data/onise/inbox/<cc>/<runner>.json in the results repository, replaced every run with what it sees
open now; the daily run copies the folder to ONISE_DATA/inbox/<cc>/ before it starts. Each file becomes one board
in the run ("inbox:<runner>"): its jobs get the same rules, evidence, de-duplication and gate as every other job.

    {"runner": "pageup-au", "country": "AU", "generated_at": "2026-12-06T10:00:40+00:00",
     "jobs": [{"link": "https://...", "title": "...", "employer": "SA Health", "location": "Adelaide Hills, SA",
               "text": "the whole ad, plain text", "posted": "2026-12-04", "last_seen": "2026-12-06"}]}

A file that is missing, broken, more than STALE_DAYS old, or suddenly much smaller than the last good one counts as
a failed board: the jobs listed from it before are kept (run.py's keep-last-good) until they go unseen too long.
A single bad job is left out, with the reason counted. Nothing here is printed but counts: the public log never shows
a job.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from datetime import date, datetime, timedelta, timezone

from onise.identity import posting_key
from onise.paths import CACHE, DATA, load_json, save_json
from onise.sources.web import SourceError, clean_desc

NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MIN_TEXT = 200
MAX_JOBS = 20000
STALE_DAYS = 2        # a file made longer ago than this is a runner that stopped
SHRINK = 0.5          # a file with under half the jobs of the last good one (of at least SHRINK_FROM) waits a day
SHRINK_FROM = 20
STATS = {}            # runner -> what happened to its file this run (for the owner's inbox table)


def inbox_dir(cc):
    return DATA / "inbox" / cc


def state_path(cc, runner):
    return CACHE / "inbox" / cc / f"{runner}.json"


def runners(cc):
    """The runners with a file today or a good file before (so a runner whose file went missing shows as failed)."""
    names = {p.stem for p in inbox_dir(cc).glob("*.json")} | {p.stem for p in (CACHE / "inbox" / cc).glob("*.json")}
    return sorted(n for n in names if NAME.match(n))


def boards(cc):
    """One board per runner, read like a national board: each job is matched on its own employer."""
    return [{"name": f"inbox:{r}", "ats": "inbox", "multi": True, "runner": r, "kind": "Runner"} for r in runners(cc)]


def _date(s):
    if not (isinstance(s, str) and ISO_DATE.match(s)):
        return None
    try:
        return date.fromisoformat(s)
    except ValueError:
        return None


def _when(s):
    try:
        t = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def check_job(job, made, today):
    """Why this job can't be used, or ""."""
    if not isinstance(job, dict):
        return "not an object"
    link = job.get("link")
    if not isinstance(link, str) or not link.startswith("https://"):
        return "link isn't https"
    for field in ("title", "employer", "location"):
        if not isinstance(job.get(field), str) or not job[field].strip():
            return f"no {field}"
    if not isinstance(job.get("text"), str) or len(job["text"].strip()) < MIN_TEXT:
        return f"ad text under {MIN_TEXT} characters"
    posted = job.get("posted")
    if posted not in (None, ""):
        d = _date(posted)
        if not d or d > today:
            return "posted date not a real date, or in the future"
    seen = _date(job.get("last_seen"))
    if not seen or seen > today or seen > made.date():
        return "last seen not a real date, or after the file was made"
    return ""


def read_file(cc, runner, today=None):
    """(the usable jobs, the jobs left out by reason, when the file was made). SourceError when the file can't be used."""
    today = today or date.today()
    path = inbox_dir(cc) / f"{runner}.json"
    if not path.exists():
        raise SourceError("no file today")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise SourceError("the file isn't readable JSON") from None
    if not isinstance(data, dict):
        raise SourceError("the file isn't a JSON object")
    if data.get("runner") != runner:
        raise SourceError("the runner named inside isn't the file's name")
    if data.get("country") != cc.upper():
        raise SourceError("the country inside isn't the folder's")
    made = _when(data.get("generated_at"))
    if not made:
        raise SourceError("generated_at isn't a date and time")
    now = datetime.now(timezone.utc)
    if made > now + timedelta(hours=1):
        raise SourceError("generated_at is in the future")
    if (today - made.date()).days > STALE_DAYS:
        raise SourceError(f"the file was made {(today - made.date()).days} days ago")
    jobs = data.get("jobs")
    if not isinstance(jobs, list):
        raise SourceError("jobs isn't a list")
    if len(jobs) > MAX_JOBS:
        raise SourceError(f"{len(jobs):,} jobs is over the {MAX_JOBS:,} cap")
    good, left_out, links = [], Counter(), set()
    for job in jobs:
        why = check_job(job, made, today)
        if not why and job["link"] in links:
            why = "the same link twice"
        if why:
            left_out[why] += 1
            continue
        links.add(job["link"])
        good.append(job)
    return good, left_out, made


def inbox(emp, _queries):
    """SOURCES["inbox"]: one runner's file, as postings for the run."""
    cc, runner = emp["country"].lower(), emp["runner"]
    stats = STATS.setdefault(runner, {"made": "", "status": "", "in_file": 0, "left_out": {}})
    state = load_json(state_path(cc, runner)) or {}
    today = date.today()
    try:
        good, left_out, made = read_file(cc, runner, today)
    except SourceError as err:
        stats["status"] = f"not used: {err}"
        raise
    stats.update(made=made.isoformat(timespec="minutes"), in_file=len(good) + sum(left_out.values()),
                 left_out=dict(left_out))
    last = state.get("jobs", 0)
    if last >= SHRINK_FROM and len(good) < last * SHRINK:
        # a sudden drop is more often a runner that broke than jobs that closed: wait a day before believing it
        since = state.get("shrunk_since") or today.isoformat()
        if since == today.isoformat():
            save_json(state_path(cc, runner), state | {"shrunk_since": since})
            stats["status"] = f"not used: {len(good):,} jobs, down from {last:,} (used if the next file says the same)"
            raise SourceError(f"{len(good):,} usable jobs, down from {last:,}: waiting a day before believing it")
    save_json(state_path(cc, runner), {"jobs": len(good), "made": made.isoformat(), "read": today.isoformat()})
    stats["status"] = "used"
    return [{"key": f"inbox:{posting_key(j['link'])}", "title": j["title"].strip(), "company": j["employer"].strip(),
             "loc": j["location"].strip(), "url": j["link"], "posted": j.get("posted") or "",
             "text": clean_desc(j["text"]), "confirmed": j["last_seen"], "via": "inbox", "runner": runner}
            for j in good]


def same_site(link, careers):
    """Is the ad on the employer's own job site (or another part of the same site)?"""
    from urllib.parse import urlsplit
    host, home = urlsplit(link).hostname or "", urlsplit(careers).hostname or ""
    base = re.sub(r"^(careers|jobs|www)\.", "", home)
    return bool(home) and (host == home or host.endswith("." + base) or host == base)
