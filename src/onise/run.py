"""One daily run for one country: collect, read, match, decide, check, write. The same steps for US, UK, CA and AU.

  python -m onise.run us            (or uk, ca, au)
  python -m onise.run uk --accept   publish even if the run checks flag a big change (the must-hold rules still apply)
  python -m onise.run ca --no-search --max-employers 5   a quick local try

Steps
  1. Collect: the open job data (sources/snapshot.py: the day's copy of the postings on employers' own hiring
     systems, which also stands in for reading our Workday boards), every configured employer job board for the
     country, then Indeed searches (discovery only).
     A board that fails is reported, and its jobs from the last good run are carried forward with the day each was
     last seen open; a job-search ad no search shows today is kept while its link on the employer's site still opens.
     The brain drops any job not seen open within the policy's limits ("open_check") or past its ad's closing date.
  2. Read: keep postings whose title is one of our roles; save each ad's text (cached, so details are fetched once).
  3. Match: find the employer on the country's public records (US filings, UK register, Canada LMIAs).
  4. Decide: evidence items -> the brain -> listed or not, with the basis, reason and evidence.
  5. Check: one copy per job (the employer's own posting wins), then the gate.
  6. Write (only if the gate passes) to ONISE_DATA/out/<cc>/:
       jobs.json       the listed jobs, each with its basis and evidence
       decisions.csv   every job seen, listed or not, with the rule and reason (the owner's table)
       run.json        counts, source health, gate result, policy version
     If the gate fails, the last good output stays as it was and the reasons are written to blocked.json.
"""
from __future__ import annotations

import argparse
import csv
import functools
import hashlib
import html
import json
import os
import re
import sys
import threading
import time
import urllib.parse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import date, datetime, timedelta, timezone

from onise import doctors
from onise import evidence as ev
from onise.brain import decide, load_policy
from onise.copies import one_per_vacancy
from onise.countries import LOCAL_EMPLOYER, Country, licence_is_here
from onise.facts import ContactBook, band, closing, contacts, nurse_licence
from onise.gate import check, dedupe, group_repeats, rank
from onise.paths import CACHE, CONFIG, DATA, load_json, save_json
from onise.record import Job, tidy_title
from onise.rules import is_foreign
from onise.sources import inbox, linkcheck, search, snapshot, stillopen, web
from onise.sources import workday as wdsource
from onise.sources.boards import SOURCES, country_code
from onise.sources.web import NoAdData, clean_desc
from onise.sources.workday import last_read

US_QUERIES = ["nurse", "RN", "float pool", "wound", "navigator", "diabetes educator", "occupational health", "nursing",
              "patient care tech", "home health aide", "caregiver", "dialysis", "clinical research", "regulatory",
              "drug safety", "educator", "informatics", "Epic analyst", "safety specialist"]
AD_FIELDS = ("text", "loc", "url", "posted", "time_type", "detail_country", "ad_title", "closes")  # closes: the board's hint
DETAILS_PER_RUN = 2500  # ad pages fetched per run at most; the rest come next run (texts are cached)
RETRY_AFTER_DAYS = (1, 3, 7)  # an ad page that failed is tried again after 1 day, then 3, then every 7 days
AD_MINUTES = 15         # other boards' ad pages get at most this long in a run; those not reached come next run


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def job_id(cc, key):
    return cc + hashlib.sha1(f"{cc}:{key}".encode()).hexdigest()[:12]


def employers_for(cc):
    path = CONFIG / "employers.json" if cc == "us" else CONFIG / cc / "employers.json"
    return (load_json(path) or {}).get("employers", [])


class AdStore:
    """Each ad's text, kept between runs (in the workflow cache) so detail pages are fetched once."""

    def __init__(self, cc):
        self.dir = CACHE / "ads" / cc
        self.fetched = 0
        # job id -> {"last": the day its ad page last failed, "n": failures in a row} (older runs saved the day only)
        self.failed = {j: v if isinstance(v, dict) else {"last": v, "n": 1}
                       for j, v in (load_json(self.dir / "_failed.json") or {}).items()}
        self._lock = threading.Lock()

    def get(self, jid):
        return load_json(self.dir / f"{jid}.json")

    def put(self, jid, record):
        save_json(self.dir / f"{jid}.json", record)
        with self._lock:
            self.failed.pop(jid, None)

    def fail(self, jid):
        with self._lock:
            n = (self.failed.get(jid) or {}).get("n", 0) + 1
            self.failed[jid] = {"last": date.today().isoformat(), "n": n}

    def due(self, jid, today=None):
        """False while an ad page that failed is resting (RETRY_AFTER_DAYS): a page that keeps failing is tried
        less often instead of taking the run's time every day."""
        f = self.failed.get(jid)
        if not f:
            return True
        wait = RETRY_AFTER_DAYS[min(f["n"], len(RETRY_AFTER_DAYS)) - 1]
        return ((today or date.today()) - date.fromisoformat(f["last"][:10])).days >= wait

    def save_failed(self, keep_ids):
        save_json(self.dir / "_failed.json", {j: d for j, d in self.failed.items() if j in keep_ids})


def fair_order(items, store):
    """Ad pages to fetch, in the order they get a slot: ads never tried before first (those that failed last go
    after them, longest-ago first), and boards take turns, so one board with many ads (or many broken pages)
    can't take every slot."""
    by_host = {}
    for item in sorted(items, key=lambda x: (store.failed.get(x[0]) or {}).get("last", "")):
        by_host.setdefault(urllib.parse.urlsplit(item[1].get("url", "")).hostname or "", []).append(item)
    out, queues = [], [q for q in by_host.values()]
    for tier in (False, True):   # never-failed first, then failed, each round-robin across boards
        lanes = [[x for x in q if (x[0] in store.failed) == tier] for q in queues]
        for i in range(max((len(lane) for lane in lanes), default=0)):
            out += [lane[i] for lane in lanes if i < len(lane)]
    return out


def role_of(country, p, emp):
    role = country.match(p["title"], country.region_of(p.get("loc")))
    if role and emp.get("rn_role") and role["uk"] in ("Registered Nurse", "Staff Nurse", "Practice Nurse"):
        role = country.roles.all[emp["rn_role"]]  # onsite clinics: a generic nurse title is occupational health
    return role


def posting_employer(emp, p):
    """A national board (NHS Jobs, Job Bank) lists many employers: each posting is matched on its own employer."""
    if emp.get("multi") and p.get("company"):
        return {"name": p["company"], "match": [p["company"]], "board": emp["name"]}
    return emp


def read_again(saved, p):
    """Read a saved ad again (at most once a day) when it may have changed: it was saved before its board kept the
    closing date with the ad, its closing date has passed but the job is still on the board (often extended), or the
    board's own list gives a different closing date from the one it gave when the ad was saved."""
    fetched = saved.get("fetched", "")
    said = closing(saved.get("text", ""), p.get("posted", ""))
    if not said and fetched < p.get("refetch_before", ""):
        return True
    if fetched[:10] >= date.today().isoformat():
        return False
    if said and said.value < date.today().isoformat():
        return True
    if not p.get("closes"):
        return False
    if "closes" not in saved:   # saved before the board's hint was kept: compare with the ad's own date
        return (said.value if said else "") != p["closes"]
    return saved["closes"] != p["closes"]


def collect_snapshot(cc, country, store, wanted=None):
    """Postings from the open job data. Returns (postings, health, names of the Workday boards it stands in for).
    A failure is reported like a failed board: the jobs it gave last time are carried forward, and our Workday
    boards are read as before."""
    emps = employers_for(cc)
    boards = [f"https://{e['tenant'].lower()}." for e in emps if (e.get("ats") or "").startswith("workday") and e.get("tenant")]
    t0 = time.monotonic()
    try:
        found, made = snapshot.rows(cc, wanted, boards=boards)
    except Exception as err:
        return [], {snapshot.BOARD: {"ok": False, "jobs": 0, "error": f"{err.__class__.__name__}: {err}"[:200]}}, set()
    print(f"[{cc}] open job data rows: {len(found):,} in {time.monotonic() - t0:.0f}s", flush=True)
    t0 = time.monotonic()
    stand_in = snapshot.fresh(made)
    out, covered = [], set()
    if stand_in:
        # every Workday board the copy holds, even with none of our titles today: Workday's own sites turn automated
        # visitors away, so reading them live only kept old jobs (Accredo, GE Aerospace, Moderna... on 11 Dec 2026)
        try:
            present = snapshot.boards_present(boards, generated=made)
        except Exception as err:
            present = set()
            print(f"[{cc}] which Workday boards the open job data holds: not read ({err.__class__.__name__})", flush=True)
        covered |= {e["name"] for e in emps if (e.get("ats") or "").startswith("workday") and e.get("tenant")
                    and (e["tenant"].lower(), (e.get("site") or "").lower()) in present}
        print(f"[{cc}] Workday boards the open job data holds: {len(present):,} in {time.monotonic() - t0:.0f}s", flush=True)
        t0 = time.monotonic()
    for p, emp in snapshot.postings(cc, found, emps):
        if emp and (emp.get("ats") or "").startswith("workday"):
            if not stand_in:
                continue   # the copy is too old: the board is read as before
            covered.add(emp["name"])
        e = emp or snapshot.employer(p, cc)
        role = role_of(country, p, e)
        if not role:
            continue
        jid = job_id(cc, p["key"])
        saved = store.get(jid) or {}
        if p["text"] and (not saved.get("text") or saved.get("fetched", "") < made):
            store.put(jid, {k: p.get(k, "") for k in AD_FIELDS} | {"fetched": made or now(), "text_from": snapshot.BOARD})
        elif saved.get("text") and not p["text"]:
            p["text"] = saved["text"]
        out.append((jid, p, role, e))
    print(f"[{cc}] open job data matched to employers and roles in {time.monotonic() - t0:.0f}s", flush=True)
    print(f"[{cc}] open job data of {made[:16] or 'unknown date'}: {len(found):,} postings with one of our titles, "
          f"{len(out):,} kept; stands in for {len(covered):,} Workday boards", flush=True)
    return out, {snapshot.BOARD: {"ok": True, "jobs": len(out), "error": None}}, covered


def collect_boards(cc, country, store, max_employers=None, skip=()):
    """Every configured employer board, except the Workday boards the open job data stands in for today (`skip`)."""
    emps = [e for e in employers_for(cc) if e.get("ats") in SOURCES and e["name"] not in skip][:max_employers]
    emps += inbox.boards(cc)   # ads other runners handed over (sources/inbox.py), one board per runner
    queries = country.pipe.get("feed_queries") or US_QUERIES
    stillopen.begin(emps, store.dir, lambda key: job_id(cc, key))

    def read(emp):
        try:
            raw = SOURCES[emp["ats"]]({**emp, "country": cc.upper()}, emp.get("queries") or queries)
            return emp, stillopen.keep_open(emp, raw, lambda p: role_of(country, p, emp)), None
        except web.KeptJobs as err:  # not read today, but the jobs it listed when last read are kept
            return emp, err.jobs, f"{err.__class__.__name__}: {err}"[:200]
        except Exception as err:  # SourceError or anything else: report it, carry the old jobs forward
            return emp, [], f"{err.__class__.__name__}: {err}"[:200]

    # ad pages, many at once (each host is still paced); only ads we got are saved, so a failed or skipped page
    # is tried again next run instead of being remembered as an empty ad
    def fetch(item):
        jid, p = item
        try:
            text, loc, ext, time_type, start, ctry, *title = p["detail"]()
        except Exception as err:
            if not re.search(r"out of time for this run|left alone for the rest of this run", str(err)):
                store.fail(jid)   # the page itself failed (not just this run's time with the site running out)
                why.append(f"HTTP {err.code}" if getattr(err, "code", None) else
                           f"{urllib.parse.urlsplit(p['url']).hostname}: {err}" if isinstance(err, NoAdData) else
                           type(err).__name__)
            return
        p.update({"text": text, "loc": p.get("loc") or loc, "url": ext or p["url"], "time_type": time_type,
                  "posted": start or p.get("posted", ""), "detail_country": country_code(ctry) if ctry else ""})
        if title and title[0]:
            p["title"] = p["ad_title"] = title[0]
        if text:
            store.put(jid, {k: p.get(k, "") for k in AD_FIELDS} | {"fetched": now()})
        else:
            store.fail(jid)
            why.append("page had no ad text")
    why = []   # why ad pages failed this run, counted for the log (kinds of failure only, no addresses)

    # Workday boards are read one at a time (they share one gatekeeper, see web._key and sources/workday.py), side
    # by side with the other boards, which run six at a time
    workday = sorted((e for e in emps if e["ats"].startswith("workday")), key=last_read)  # longest-waiting first
    wd_first = {"waiting": 0, "read": 0}

    def workday_side():
        """Workday lets us ask only so much in a run, and a job is listed only once its ad is read. So the nursing
        ads already known from earlier reads, but not read yet, come first (for at most AD_FIRST_MINUTES); the
        lists, which find new jobs and confirm old ones are still open, get the time that is left."""
        if not workday:
            return []
        wdsource.begin()
        waiting = []
        for emp in workday:
            for p in wdsource.saved_jobs(emp):
                jid = job_id(cc, p["key"])
                if not (store.get(jid) or {}).get("text") and role_of(country, p, emp):
                    waiting.append((jid, p))
        waiting.sort(key=lambda x: (x[1].get("confirmed", ""), x[1].get("posted", "")), reverse=True)  # newest first
        wd_first["waiting"] = len(waiting)
        for item in fair_order(waiting, store):
            if wdsource.minutes_used() > wdsource.AD_FIRST_MINUTES:
                break
            fetch(item)
            wd_first["read"] += bool((store.get(item[0]) or {}).get("text"))
        return [read(e) for e in workday]

    with ThreadPoolExecutor(max_workers=1) as wpool, ThreadPoolExecutor(max_workers=6) as pool:
        later = wpool.submit(workday_side)
        results = list(pool.map(read, [e for e in emps if e not in workday])) + later.result()

    # a national board that came back empty is asked once more, now that the other boards are done, before it counts
    # as failed (Queensland SmartJobs twice answered the morning run with one stray ad and was fine soon after)
    def empty(res):
        emp, raw, err = res
        return emp.get("multi") and (err is not None or not any(role_of(country, p, emp) for p in raw))
    for i, res in enumerate(results):
        if empty(res):
            print(f"  {res[0]['name']} came back empty: asking it once more", flush=True)
            again = read(res[0])
            if not empty(again):
                results[i] = again
    print(f"[{cc}] Workday ads read before the lists: {wd_first['read']:,} of {wd_first['waiting']:,} waiting", flush=True)

    postings, health, to_fetch, reread = [], {}, [], []
    for emp, raw, err in results:
        kept = 0
        for p in raw:
            jid = job_id(cc, p["key"])
            p.setdefault("via", "workday" if emp["ats"].startswith("workday") else "board")
            saved = store.get(jid)
            if saved and saved.get("ad_title"):  # the ad's own title, when the board only gave a rough one
                p["title"] = saved["ad_title"]
            role = role_of(country, p, emp)
            if not role:
                continue
            if saved and saved.get("text"):
                p.update({k: v for k, v in saved.items() if v and not p.get(k)})
                p["text"] = p.get("text") or saved["text"]
                if "detail" in p and read_again(saved, p):
                    reread.append((jid, p))
            elif "detail" in p:
                to_fetch.append((jid, p))
            elif p.get("text"):
                store.put(jid, {k: p.get(k, "") for k in AD_FIELDS} | {"fetched": now()})
            postings.append((jid, p, role, posting_employer(emp, p)))
            kept += 1
        if emp.get("multi") and raw and not kept and err is None:
            # a national board searched for nurses always has some: none means the site sent something else today,
            # so it counts as failed and its jobs from the last good read are kept
            err = f"{len(raw):,} ads but none with one of our titles"
        health[emp["name"]] = {"ok": err is None, "jobs": kept, "error": err}
        print(f"  {'ok ' if err is None else 'ERR'} {emp['name']}: {kept} jobs{'  (' + err + ')' if err else ''}", flush=True)

    wd = "myworkdayjobs.com"
    print(f"[{cc}] Workday lists: {web.asked.get(wd, 0):,} answers, {web.refused.get(wd, 0):,} refusals", flush=True)
    # Workday ads are fetched one at a time beside the others, for as long as Workday's time in this run lasts
    # (sources/workday.py), so they never wait behind other boards' ads; the other boards get the per-run cap
    # a run started with "retry failed pages" reads every failed page again now instead of waiting out its rest
    retry = os.environ.get("RETRY_FAILED", "").lower() in ("1", "true", "yes")
    resting = set() if retry else {x[0] for x in to_fetch if not store.due(x[0])}
    to_fetch = [x for x in to_fetch if x[0] not in resting]
    wd_ads = fair_order([x for x in to_fetch + reread if x[1].get("via") == "workday"], store)
    others = fair_order([x for x in to_fetch if x[1].get("via") != "workday"], store) + \
        [x for x in reread if x[1].get("via") != "workday"]
    batch = others[:country.pipe.get("details_per_run", DETAILS_PER_RUN)]
    print(f"[{cc}] fetching {len(batch):,} ad pages from {len(others):,} waiting ({len(reread):,} to read again), "
          f"{sum(x[0] in store.failed for x in others):,} failed before, {len(resting):,} failed pages resting; "
          f"Workday: {len(wd_ads):,} waiting", flush=True)
    before = sum(1 for jid, _ in wd_ads if store.get(jid))
    ads_end = time.monotonic() + AD_MINUTES * 60
    skipped = []

    def fetch_in_time(item):
        if time.monotonic() > ads_end:
            skipped.append(1)   # not tried, not failed: it comes next run
            return
        fetch(item)
    with ThreadPoolExecutor(max_workers=1) as wpool, ThreadPoolExecutor(max_workers=12) as pool:
        wd_done = wpool.map(fetch, wd_ads)
        list(pool.map(fetch_in_time, batch))
        list(wd_done)
    if skipped:
        print(f"[{cc}] {len(skipped):,} ad pages left for next run (time for ad pages is up)", flush=True)
    if why:
        print(f"[{cc}] ad pages that failed this run, by kind: {dict(Counter(why).most_common())}", flush=True)
    if web.challenged:
        print(f"[{cc}] sites that answered with a bot check, left alone for the rest of the run (pages not asked): "
              f"{web.challenged}", flush=True)
    got = sum(1 for jid, _ in wd_ads if (store.get(jid) or {}).get("text")) - before
    print(f"[{cc}] Workday ads read this run: {got:,} of {len(wd_ads):,}", flush=True)
    store.fetched = len(batch) + len(wd_ads)
    store.save_failed({jid for jid, *_ in postings})
    # a board that only gave a rough title (from the page address) is checked again against the ad's own title
    postings = [(jid, p, role_of(country, p, emp) if p.get("ad_title") else role, emp) for jid, p, role, emp in postings]
    postings = [x for x in postings if x[2]]
    print(f"[{cc}] Workday in all: {web.asked.get(wd, 0):,} answers, {web.refused.get(wd, 0):,} refusals", flush=True)
    return postings, health


def collect_search(cc, country, store, searches):
    raw, note = search.indeed(country.pipe, searches=searches) if country.pipe.get("terms") else ([], "no search terms")
    out = []
    for p in raw:
        role = country.match(p["title"], p.get("region") or country.region_of(p.get("loc")))
        if not role:
            continue
        jid = job_id(cc, p["key"])
        if not store.get(jid):
            store.put(jid, {"text": clean_desc(p.get("text", "")), "loc": p.get("loc", ""), "url": p["url"],
                            "posted": p.get("posted", ""), "fetched": now()})
        emp = {"name": p.get("company") or "", "source": "aggregator", "match": [p.get("company") or ""]}
        p.update(via="search", found=date.today().isoformat())
        out.append((jid, p, role, emp))
    return out, {"indeed": {"ok": not note.startswith("Indeed"), "jobs": len(out), "error": note or None}}


def build(cc, country, jid, p, role, emp, src, places=None, book=None):
    loc = p.get("loc", "")
    text = clean_desc(p.get("text", ""))   # also ads saved before HTML was taken out
    if cc == "us":
        # the ad's own country, when its page gives one (careers sites list jobs worldwide); US territories count
        in_country = not is_foreign(loc, p["title"]) and p.get("detail_country", "") in ("", "US", "PR", "GU", "VI")
        city, region = places.resolve(loc, text, emp) if places else ("", "")
    else:
        detail_cc = p.get("detail_country", "")
        in_country = not detail_cc or detail_cc == cc.upper()
        region = p.get("region") if p.get("region") in country.regions else country.region_of(loc, text)
        loc = html.unescape(loc)
        city = country.city_of(p.get("city"), loc)
    url = p["url"]
    if url.startswith("http://"):
        url = "https://" + url[7:]  # job boards serve https too; the brain still refuses any link that isn't https
    return Job(id=jid, country=cc.upper(), title=p["title"], employer=emp.get("name") or p.get("company", ""), url=url,
               location=loc, city=city, region=region, role=role, posted=p.get("posted", "") or "", in_country=in_country,
               text=text, src=src,
               facts=contacts(text, cc, book.get(emp.get("name") or p.get("company", "")) if book else None)
               | {"band": None if doctors.is_doctor(role) else band(p["title"], text, cc), "closes": closing(text, p.get("posted", ""))}
               | ({"licence": nurse_licence(text, cc)} if (role or {}).get("needs_licence") else {}), board=emp.get("board", ""),
               confirmed=p.get("confirmed") or date.today().isoformat(), via=p.get("via", "board"), found=p.get("found", ""))


LICENCE_ELSEWHERE = set()   # UK jobs whose same-named register entry is in another town (this run)


DECIDE_WORKERS = min(4, os.cpu_count() or 1)
_DECIDE = {}  # the work shared with the processes decide_all starts (they are forked, so they see it as it is)


def _decide_part(lo, hi):
    w = _DECIDE
    out = []
    for job, emp in w["items"][lo:hi]:
        found = gather_evidence(w["cc"], w["country"], job, emp, w["sponsors"])
        out.append((found, decide(job, found, w["policy"])))
    return out


def decide_all(cc, country, items, sponsors, policy):
    """[(evidence, decision)] for each (job, employer), in order. The US list (tens of thousands of jobs) is split
    across the machine's cores: for the US this step reads only, changing no job and nothing shared, so the answer is
    the same as one by one (other countries rename employers as they go, and stay one by one). Saves about 5 minutes."""
    if cc != "us" or DECIDE_WORKERS < 2 or len(items) < 2000:
        out = []
        for job, emp in items:
            found = gather_evidence(cc, country, job, emp, sponsors)
            out.append((found, decide(job, found, policy)))
        return out
    import multiprocessing
    from concurrent.futures import ProcessPoolExecutor

    _DECIDE.update(cc=cc, country=country, items=items, sponsors=sponsors, policy=policy)
    step = -(-len(items) // (DECIDE_WORKERS * 4))
    starts = list(range(0, len(items), step))
    try:
        with ProcessPoolExecutor(DECIDE_WORKERS, mp_context=multiprocessing.get_context("fork")) as pool:
            parts = list(pool.map(_decide_part, starts, [lo + step for lo in starts]))
    finally:
        _DECIDE.clear()
    return [x for part in parts for x in part]


@functools.lru_cache(maxsize=None)
def _country_law(cc):
    return load_policy(cc).get("country_law")


def gather_evidence(cc, country, job, emp, sponsors):
    found = ev.from_ad(job.text, job.title, job.country, url=job.url, checked=date.today().isoformat(),
                       doctor=doctors.is_doctor(job.role))
    if not job.role:
        return found
    if cc == "us":
        found += ev.us_records(sponsors.for_employer(emp) if sponsors else None, job.role, checked=date.today().isoformat())
    elif cc in ("uk", "ca"):
        entry, shown = country.register_entry(job.employer, job.region, job.title, job.text)
        if shown != job.employer:
            job.employer = shown  # "NHS" on Indeed -> the trust named in the ad
        if cc == "uk" and entry and not licence_is_here(entry, job.employer, job.location, job.text):
            entry = None  # a practice or care home with the same name elsewhere holds that licence, not this one
            LICENCE_ELSEWHERE.add(job.id)
        found += ev.uk_licence(entry) if cc == "uk" else ev.ca_lmia(entry)
    # The UAE (owner, 2026-12-20): the law makes the employer get every foreign hire's work permit and visa, so a
    # hospital job there counts for the roles the policy names; an ad for nationals only is refused by its own words
    # (only for the hospitals in the country's own list, owner 2026-12-21: the open job data and job searches also carry
    # recruitment agencies and non-health employers, which the rule doesn't cover; their ads still count if they offer it)
    law = _country_law(cc)
    if law and (job.role or {}).get("family") in law.get("families", []) and (emp.get("ats") or emp.get("configured")):
        found += ev.country_law(law)
    # The employer's own page saying it doesn't sponsor (owner-approved, quoted word for word) goes on every one of its
    # jobs: the brain blocks them unless the ad itself offers sponsorship
    if emp.get("refuseUrl") and emp.get("refuseQuote") and emp.get("refuseChecked"):
        found += ev.employer_refusal(emp["refuseUrl"], emp["refuseQuote"], emp["refuseChecked"])
    # The employer's own page counts only with a quote copied word for word and the date it was read
    # (only for the roles the page is about, when it names them: "Visa Sponsorship for Registered Nurses")
    # ("sponsorRoles" adds single roles from another family: Health NZ's page covers enrolled nurses, not care assistants)
    families = emp.get("sponsorFamilies")
    if families and (job.role or {}).get("family") not in families and \
            (job.role or {}).get("uk") not in emp.get("sponsorRoles", []):
        return found
    # (and only for the part of the company the page is about, when the ad shows it: Bupa's page is about aged care,
    # so it counts only for ads that say "aged care" and "residents", not Bupa's clinics)
    if not all(re.search(w, job.text or "", re.I) for w in emp.get("sponsorAdSays") or []):
        return found
    # (and only for the jobs the page names, when it names them by title: Catholic Healthcare's page is about Registered
    # Nurses, St Vincent's about midwives and nurses in a few areas; the job title must say one of them)
    titles = emp.get("sponsorTitleSays")
    if titles and not any(re.search(w, job.title or "", re.I) for w in titles):
        return found
    if emp.get("sponsorUrl") and emp.get("sponsorQuote") and emp.get("sponsorChecked"):
        found += ev.employer_page(emp["sponsorUrl"], emp["sponsorQuote"], emp["sponsorChecked"])
    return found


# A sentence that talks about a visa route, for the near-miss table: a blocked ad that says one of these may word an offer
# in a way sponsorship.py doesn't read yet ("Visa sponsorship and relocation assistance available")
VISA_TALK = re.compile(r"\bsponsor\w*|\bvisas?\b|\blmia\b|labou?r market impact|work permit|\b(482|186|494)\b|"
                       r"skills in demand|certificate of sponsorship|immigration (support|assistance)", re.I)


def write_near_misses(path, results):
    """Blocked for no evidence, but the ad talks about a visa: one row per ad with the first such sentence, for a person
    to read. Nothing here lists a job; a wording that is a real offer goes into sponsorship.py with a test case."""
    rows = []
    for j, _found, d in results:
        if d.listed or d.rule != "no_basis" or not j.text:
            continue
        said = next((re.sub(r"\s+", " ", s).strip()[:300] for s in re.split(r"(?<=[.!?])\s+|\n+", j.text)
                     if VISA_TALK.search(s)), "")
        if said:
            rows.append([j.employer, j.title, j.location, j.url, said])
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["employer", "title", "location", "url", "sentence"])
        w.writerows(sorted(rows))


def _name_words(name):
    n = re.sub(r"\([^)]*\)", " ", name.lower()).replace("&", " and ")
    words = re.sub(r"[^a-z0-9 ]+", " ", n).split()
    return [w[:-1] if w.endswith("s") and len(w) > 3 else w for w in words
            if w not in ("the", "ltd", "limited", "plc", "uk", "llp")]


def _same_name(a, b):
    """Two ways of writing one name: equal apart from "Ltd", "&", plurals, punctuation or a bracketed short form, or
    one the start of the other ("Great Ormond Street Hospital" ... "for Children NHS Foundation Trust")."""
    wa, wb = _name_words(a), _name_words(b)
    short, long_ = sorted((wa, wb), key=len)
    return wa == wb or (len(short) >= 3 and long_[:len(short)] == short)


def one_name_per_sponsor(same_sponsor):
    """UK: one employer name for the jobs matched to the same register entry that write its name in different ways
    ("Spire Healthcare" and "Spire Healthcare Ltd"): the name most of those jobs use, preferring one not in capitals.
    Returns how many jobs were renamed."""
    renamed = 0
    for js in same_sponsor.values():
        names = Counter(j.employer for j in js if not LOCAL_EMPLOYER.search(j.employer))
        for name in sorted(names, key=lambda n: (n != n.upper(), names[n], len(n), n), reverse=True):
            if name not in names:
                continue
            group = [n for n in names if _same_name(n, name)]
            best = max(group, key=lambda n: (n != n.upper(), names[n], len(n), n))
            for j in js:
                if j.employer in group and j.employer != best:
                    j.employer, renamed = best, renamed + 1
            for n in group:
                del names[n]
    return renamed


def earlier_ids(dropped, prev_jobs):
    """{shown job id: the ids its other copies were listed under before}: a member who saved the copy that is no longer
    listed is taken to the one that is (the site reads "was"). Kept from run to run for as long as the job is listed."""
    known = {i: set(j.get("was", ())) for i, j in prev_jobs.items()}
    listed_before = set(known).union(*known.values())
    out = {i: set(was) for i, was in known.items() if was}
    for gone, shown, _why in dropped:
        out.setdefault(shown.id, set()).update({gone.id} & listed_before, known.get(gone.id, ()))
    for gone, _shown, _why in dropped:
        out.pop(gone.id, None)
    return {i: sorted(was - {i}) for i, was in out.items() if was - {i}}


FIRST_SEEN_DAYS = 60   # how long a job that left the list keeps the day it was first listed


def first_seen_dates(out_dir, prev_all, today=None) -> dict:
    """{job id: {"first", "last"}}: when each job was first listed, and the last day it was. The last list alone isn't
    enough: a board that reads short for one run drops its jobs, and they came back as if first seen that day (1 Jan 2027:
    about 200 of Queensland Health's). Kept in first_seen.json next to the lists, in the work folder saved between runs."""
    today = today or date.today().isoformat()
    known = load_json(out_dir / "first_seen.json") or {}
    # dates read back from the lists already published, for jobs that lost theirs before this memory existed (the
    # workflow fetches the file from the private results repository); they only ever move a date earlier
    for i, d in (load_json(out_dir / "first_seen_repair.json") or {}).items():
        was = known.get(i, d)
        known[i] = {"first": min(was["first"], d["first"]), "last": max(was["last"], d["last"])}
    for i, old in prev_all.items():
        first = old.get("first_seen", "")
        if first:
            before = known.get(i, {}).get("first") or first
            known[i] = {"first": min(before, first), "last": today}
    oldest = (date.fromisoformat(today) - timedelta(days=FIRST_SEEN_DAYS)).isoformat()
    return {i: d for i, d in known.items() if d["last"] >= oldest}


def first_seen_of(known, ids):
    return min((known[i]["first"] for i in ids if i in known), default=None)


def remember_first_seen(out_dir, known, listed, today=None):
    """Adds the jobs just listed, once their list is written."""
    for j in listed:
        known[j["id"]] = {"first": j["first_seen"], "last": today or date.today().isoformat()}
    save_json(out_dir / "first_seen.json", known)


def job_out(job, found, d, first_seen, repeats=(), was=()):
    ids = set(d.evidence_ids)
    shown = tidy_title(job.title)
    return {"id": job.id, "country": job.country, "title": shown, **({"title_in_ad": job.title} if shown != job.title else {}),
            # the same ad posted again under other links: each is an opening of its own
            **({"openings": 1 + len(repeats), "more_links": [r.url for r in repeats]} if repeats else {}),
            **({"was": list(was)} if was else {}),
            "employer": job.employer, "url": job.url,
            "location": job.location, "city": job.city, "region": job.region,
            "role": (job.role or {}).get("label", ""), "family": (job.role or {}).get("family", ""),
            **({"grade": job.role["grade"]} if doctors.is_doctor(job.role) else {}),
            "posted": job.posted, "src": job.src, "basis": d.basis, "label": d.label, "reason": d.reason,
            "evidence": [{k: v for k, v in asdict(e).items() if v not in ("", 0)} | {"id": e.id, "used": e.id in ids}
                         for e in found],
            "contact": {k: {"value": f.value, "source": f.source, "quote": f.quote} | ({"url": f.url, "checked": f.checked} if f.url else {})
                        for k, f in job.facts.items() if f and k not in ("band", "closes", "licence")},
            # for a title that doesn't say nurse: the ad's words requiring a nurse licence (why it's listed at all)
            **({"licence": {"quote": lic.quote}} if (lic := job.facts.get("licence")) else {}),
            # the band or grade as the ad states it, with its words; absent when the ad doesn't say
            **({"band": {"value": b.value, "quote": b.quote}} if (b := job.facts.get("band")) else {}),
            # the closing date as the ad states it, with its words; absent when the ad doesn't say
            **({"closes": {"value": c.value, "quote": c.quote}} if (c := job.facts.get("closes")) else {}),
            **({"board": job.board} if job.board else {}),
            **({"found": job.found} if job.found else {}),
            # last_seen: the day it was last seen open (on its board, in a search or by opening its link), not today
            "via": job.via, "confirmed": job.confirmed, "policy": d.policy_version, "first_seen": first_seen or now(),
            "last_seen": job.confirmed or now()[:10], "checked": now()}


def run(cc, accept=False, searches=8, use_search=True, max_employers=None, use_snapshot=False):
    cc = cc.lower()
    LICENCE_ELSEWHERE.clear()
    country, policy = Country(cc), load_policy(cc)
    out_dir = DATA / "out" / cc
    prev_run = load_json(out_dir / "run.json") or {}
    prev_jobs = {j["id"]: j for j in (load_json(out_dir / "jobs.json") or {}).get("jobs", [])}
    # Australian doctors are written to their own file (write_doctors); both lists give first-seen days and carried jobs
    prev_all = prev_jobs | {j["id"]: j for j in (load_json(out_dir / "doctors.json") or {}).get("jobs", [])}
    store = AdStore(cc)
    sponsors = places = None
    if cc == "us":
        from onise.places import Places
        from onise.registers.us_match import Sponsors
        sponsors, places = Sponsors(), Places()
    emp_by_name = {e["name"]: e for e in employers_for(cc)}
    # employers whose ads use many names ("Metro North Hospital and Health Service" is Queensland Health)
    by_pattern = [(re.compile(e["match_rx"], re.I), e) for e in employers_for(cc) if e.get("match_rx")]

    def configured(name):
        return emp_by_name.get(name) or next((e for rx, e in by_pattern if name and rx.search(name)), None)

    postings, health, covered = [], {}, set()
    if use_snapshot:
        print(f"[{cc}] reading the open job data", flush=True)
        checked = snapshot.names(cc)
        # US: ad texts only for employers on the public records (and ads that mention sponsorship, always fetched)
        wanted = (lambda label: bool(configured(snapshot.shown_name(label, {k: v for k, v in checked.items()
                                                                            if "boards" not in v}))) or
                  sponsors.lookup(tuple(snapshot.any_match_names(label, checked)), exact=True) is not None) if sponsors else None
        postings, health, covered = collect_snapshot(cc, country, store, wanted)
    print(f"[{cc}] collecting employer boards", flush=True)
    found, h = collect_boards(cc, country, store, max_employers, skip=covered)
    postings += found
    health.update(h)
    if use_search:
        print(f"[{cc}] searching Indeed", flush=True)
        found, h = collect_search(cc, country, store, searches)
        postings += found
        health.update(h)

    book = ContactBook(cc)

    jobs = []
    for jid, p, role, emp in postings:
        src = "search" if emp.get("source") == "aggregator" else "employer"
        conf = configured(emp.get("name", ""))
        if conf and p.get("via") == "inbox" and conf.get("careers") and not inbox.same_site(p["url"], conf["careers"]):
            inbox.STATS.setdefault(p["runner"], {}).setdefault("off_site", 0)
            inbox.STATS[p["runner"]]["off_site"] += 1
            conf = None   # a runner's ad from somewhere else isn't matched to the employer we know (or its page)
        if conf and conf is not emp and (src == "search" or emp.get("board")):
            # a job-search site's or national board's ad from an employer we know: its sponsorship page applies
            emp = {**conf, "name": emp["name"] or conf["name"], "source": "aggregator" if src == "search" else "board",
                   "configured": True,
                   **({"board": emp["board"]} if emp.get("board") else {})}
        jobs.append((build(cc, country, jid, p, role, emp, src, places, book), emp))

    known = first_seen_dates(out_dir, prev_all)
    for job, _emp in jobs:
        job.first_seen = first_seen_of(known, (job.id,)) or ""

    # keep last good: a board that failed this run keeps its previously listed jobs, and a job-search ad the searches
    # didn't show today is kept for a while (see brain.not_seen); each keeps the day it was last seen open
    seen = {j.id for j, _ in jobs}
    failed = {name for name, h in health.items() if not h["ok"]}
    carried, searched = 0, []
    # a board whose search leaves out open jobs for hours at a time ("check_missing" in employers.json): a job missing
    # from it is dropped only when its own page says it's gone; an unclear page keeps it for the policy's limit (3 days)
    unsure = {e["name"] for e in employers_for(cc) if e.get("check_missing")} - failed
    missing = [j for j in prev_all.values() if j["id"] not in seen and j.get("src") != "search" and j.get("board") in unsure]
    on_page = linkcheck.check_all([(j["id"], j["url"], j.get("title_in_ad") or j["title"]) for j in missing]) if missing else {}
    still_up = {j["id"] for j in missing if on_page.get(j["id"]) != "closed"}
    if missing:
        print(f"[{cc}] jobs missing from their board, pages opened: {dict(Counter(on_page.values()))}", flush=True)
    for old in prev_all.values():
        from_search = old.get("src") == "search"
        if old["id"] in seen or (
                not from_search and (old.get("board") or old["employer"]) not in failed and old["id"] not in still_up):
            continue
        if from_search and not use_search:
            continue
        saved = store.get(old["id"]) or {}
        text = clean_desc(saved.get("text", ""))
        city, region = old.get("city", ""), old.get("region", "")
        if cc != "us":   # a kept job's place is read again, so a better place rule reaches it too
            region = country.region_of(old.get("location")) or region
            city = country.city_of(city, old.get("location", ""))
        role = country.match(old["title"], region)
        job = Job(id=old["id"], country=cc.upper(), title=old["title"], employer=old["employer"], url=old["url"],
                  location=old.get("location", ""), city=city, region=region, role=role,
                  posted=old.get("posted", ""), text=text, src=old.get("src", "employer"),
                  facts=contacts(text, cc, book.get(old["employer"]))
                  | {"band": None if doctors.is_doctor(role) else band(old["title"], text, cc),
                     "closes": closing(text, old.get("posted", ""))}
                  | ({"licence": nurse_licence(text, cc)} if (role or {}).get("needs_licence") else {}),
                  board=old.get("board", ""), confirmed=(date.today().isoformat() if on_page.get(old["id"]) == "open"
                                                                 else old.get("confirmed") or old.get("last_seen", "")[:10]),
                  first_seen=old.get("first_seen", ""),
                  found=(old.get("found") or old.get("last_seen", "")[:10]) if from_search else "",
                  via=old.get("via") or ("search" if from_search else "board"))
        if from_search:
            conf = configured(old["employer"])
            emp = ({**conf, "name": old["employer"], "source": "aggregator", "configured": True} if conf
                   else {"name": old["employer"], "source": "aggregator", "match": [old["employer"]]})
            searched.append((job, emp))
        else:
            jobs.append((job, emp_by_name.get(old["employer"], {"name": old["employer"]})))
            carried += 1

    # a kept job-search ad counts as seen open today only when its page on the employer's site says so
    searched.sort(key=lambda x: x[0].confirmed)   # the longest unseen first, if there are more than a run checks
    answers = linkcheck.check_all([(j.id, j.url, j.title) for j, _ in searched])
    links = Counter(answers.values())
    for job, emp in searched:
        answer = answers.get(job.id, "unknown")
        if answer == "closed":
            continue   # the employer's page says it's gone
        if answer == "open":
            job.confirmed = date.today().isoformat()
        jobs.append((job, emp))
    print(f"[{cc}] job-search ads kept from earlier runs: {len(searched):,}; links opened: {dict(links)}", flush=True)

    # the register's name for the employer first ("NHS" on a job-search site -> the trust named in the ad), so a
    # job-search copy of a national board's ad is seen as the same job and removed
    if cc in ("uk", "ca"):
        same_sponsor = {}
        for job, _emp in jobs:
            if job.role:
                entry, job.employer = country.register_entry(job.employer, job.region, job.title, job.text)
                if cc == "uk" and entry:
                    same_sponsor.setdefault(entry["name"], []).append(job)
        renamed = one_name_per_sponsor(same_sponsor)
        if renamed:
            print(f"[{cc}] employer names made the same for one register entry: {renamed:,} jobs", flush=True)
    jobs_only, dropped = dedupe([j for j, _ in jobs])
    print(f"[{cc}] copies of the same job removed: {dict(Counter(why for *_, why in dropped))}", flush=True)
    keep = {id(j) for j in jobs_only}
    kept_jobs = [(job, emp) for job, emp in jobs if id(job) in keep]
    results = [(job, found, decision) for (job, _emp), (found, decision)
               in zip(kept_jobs, decide_all(cc, country, kept_jobs, sponsors, policy), strict=True)]
    # a vacancy the employer shows on two of its own sites is listed once, as the copy that passed the rules
    results, twice = one_per_vacancy(results, rank)
    dropped += twice
    print(f"[{cc}] second copies on an employer's other site removed: {dict(Counter(why for *_, why in twice))}", flush=True)
    # doctors never mix into the nurse jobs: they have their own gate and files
    doctor_results = [r for r in results if doctors.is_doctor(r[0].role)]
    results = [r for r in results if not doctors.is_doctor(r[0].role)]
    if doctor_results or (out_dir / "doctors.json").exists():
        write_doctors(cc, out_dir, doctor_results, policy, known, accept)

    counts = {name: h["jobs"] for name, h in health.items()}
    gate = check(results, prev_run.get("gate", {}).get("stats"), counts, policy.get("gate"), accept, policy)
    summary = {"country": cc.upper(), "generated_at": now(), "policy": policy["version"], "accepted_by_hand": accept,
               "carried_forward_from_failed_boards": carried, "duplicates_removed": len(dropped),
               "missing_from_board": dict(Counter(on_page.values())), "search_ads_kept": len(searched), "search_links": dict(links),
               "sources_failed": {n: h["error"] for n, h in health.items() if not h["ok"]},
               "gate": {"passed": gate.passed, "problems": gate.problems[:50], "warnings": gate.warnings, "stats": gate.stats}}
    print(json.dumps({k: summary[k] for k in ("country", "policy", "carried_forward_from_failed_boards", "duplicates_removed")})
          + f"\n  listed {gate.stats['listed']:,} of {gate.stats['jobs_seen']:,}: {gate.stats['by_basis']}"
          + f"\n  not listed: {gate.stats['not_listed']}\n  failed sources: {len(summary['sources_failed'])}"
          # counts and rule names only: run logs on a public repo are public, so no quotes, jobs or employers here
          + f"\n  gate: {'PASSED' if gate.passed else 'BLOCKED'}; rules broken: {dict(Counter(p[0] for p in gate.problems))}; "
          + f"run checks: {len(gate.warnings)}", flush=True)
    if not gate.passed:
        save_json(out_dir / "blocked.json", summary)
        _review_table(out_dir, results, prev_jobs)
        return 1

    # the gate has checked every job, repeats included; the same ad posted under several links is listed once
    all_results = results
    results, more = group_repeats(all_results)
    shown_as = {r.id: shown for shown, rs in more.items() for r in rs}
    summary["repeats_grouped"] = len(shown_as)
    summary["licence_elsewhere"] = len(LICENCE_ELSEWHERE & {j.id for j, _f, _d in all_results})
    print(f"  the same ad under several links, listed once: {len(more):,} jobs with {len(shown_as):,} more openings", flush=True)

    was = earlier_ids(dropped, prev_jobs)

    def first_seen(j):
        return first_seen_of(known, (j.id, *(r.id for r in more.get(j.id, ())), *was.get(j.id, ())))

    listed = [job_out(j, f, d, first_seen(j), more.get(j.id, ()), was.get(j.id, ())) for j, f, d in results if d.listed]
    save_json(out_dir / "jobs.json", {"country": cc.upper(), "generated_at": now(), "policy": policy["version"], "jobs": listed})
    remember_first_seen(out_dir, known, listed)
    # each listed job's ad text, for the members' job pages (handed to the private results repository only)
    ads = out_dir / "ads"
    ads.mkdir(parents=True, exist_ok=True)
    listed_ids = {j.id for j, _f, d in results if d.listed}
    for old in ads.glob("*.json"):
        if old.stem not in listed_ids:
            old.unlink()
    for j, _f, d in results:
        if d.listed and j.text:
            save_json(ads / f"{j.id}.json", {"id": j.id, "description": j.text})
    with open(out_dir / "decisions.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["listed", "label", "rule", "reason", "employer", "title", "location", "region", "source", "url",
                    "evidence", "ignored evidence", "id"])
        for j, found, d in sorted(all_results, key=lambda r: (not r[2].listed, r[2].rule, r[0].employer)):
            listed_as = f"yes, as another opening of {shown_as[j.id]}" if j.id in shown_as else "yes"
            w.writerow([listed_as if d.listed else "no", d.label, d.rule, d.reason, j.employer, j.title, j.location, j.region, j.src,
                        j.url, " | ".join(e.summary for e in found if e.id in d.evidence_ids), " | ".join(d.problems), j.id])
    write_near_misses(out_dir / "near_misses.csv", all_results)
    # the owner's new-employer table: every employer the open job data brings that we don't configure, with its jobs,
    # how many are listed and on what record, newest first-seen first. One-word labels need a checked name in
    # config/snapshot_employers.json before they can match any record.
    snap_emp = {j.id: e for j, e in jobs if e.get("source") == "snapshot" or e.get("board") == snapshot.BOARD}
    if snap_emp:
        seen_path = CACHE / "snapshot" / f"{cc}_employers.json"
        first = load_json(seen_path) or {}
        table = {}
        for j, found, d in all_results:
            e = snap_emp.get(j.id)
            if not e:
                continue
            label = e.get("label_in_data") or e["name"]
            first.setdefault(label, date.today().isoformat())
            t = table.setdefault(label, {"name": j.employer, "jobs": 0, "listed": 0, "bases": Counter(), "record": "",
                                         "check": "" if e.get("match") or e.get("configured")
                                         else e.get("note") or "needs a checked name"})
            t["jobs"] += 1
            if d.listed:
                t["listed"] += 1
                t["bases"][d.label] += 1
                t["record"] = t["record"] or next((x.summary for x in found if x.id in d.evidence_ids), "")
        save_json(seen_path, first)
        with open(out_dir / "new_employers.csv", "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["first seen", "label in the data", "shown as", "jobs seen", "jobs listed", "listed as", "record", "note"])
            for label, t in sorted(table.items(), key=lambda kv: (first[kv[0]], kv[1]["jobs"]), reverse=True):
                w.writerow([first[label], label, t["name"], t["jobs"], t["listed"],
                            "; ".join(f"{k} ({n})" for k, n in t["bases"].most_common()), t["record"], t["check"]])
    # the owner's refusals table: employers with jobs listed whose other ads refuse sponsorship, most refusing first,
    # to find employers worth checking for a "we don't sponsor" page (none is blocked from this table by itself)
    per_emp = {}
    for j, _found, d in all_results:
        t = per_emp.setdefault(j.employer, {"listed": 0, "refused": 0, "blocked": 0, "quote": ""})
        if d.listed:
            t["listed"] += 1
        elif d.rule == "ad_refuses":
            t["refused"] += 1
            t["quote"] = t["quote"] or d.reason
        elif d.rule == "employer_refuses":
            t["blocked"] += 1
            t["quote"] = t["quote"] or d.reason
    with open(out_dir / "employer_refusals.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["employer", "jobs listed", "ads that refuse", "jobs blocked by its own page", "refusing share", "what it says"])
        rows = [(name, t, t["refused"] / ((t["refused"] + t["listed"]) or 1)) for name, t in per_emp.items()
                if t["blocked"] or (t["refused"] and t["listed"])]
        for name, t, share in sorted(rows, key=lambda r: (-r[1]["blocked"], -r[2], r[0])):
            w.writerow([name, t["listed"], t["refused"], t["blocked"], f"{share:.0%}", t["quote"]])
    # the owner's inbox table: per runner, its file, what was left out and why, and what became of its jobs
    if inbox.STATS:
        by_runner = {}
        emp_of = {j.id: e for j, e in jobs}
        for j, _found, d in all_results:
            if not (j.board or "").startswith("inbox:"):
                continue
            t = by_runner.setdefault(j.board[6:], {"known": set(), "unknown": set(), "listed": 0, "not": Counter()})
            e = emp_of.get(j.id, {})
            t["known" if e.get("configured") or "kind" in e else "unknown"].add(j.employer)   # (kind: a kept job's config)
            if d.listed:
                t["listed"] += 1
            else:
                t["not"][d.rule] += 1
        with open(out_dir / "inbox_runners.csv", "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["runner", "file made", "status", "jobs in file", "left out (why)", "ads not on the employer's site",
                        "jobs with our titles", "employers we know", "employers we don't know", "listed", "not listed (why)"])
            for runner, st in sorted(inbox.STATS.items()):
                t = by_runner.get(runner) or {"known": set(), "unknown": set(), "listed": 0, "not": Counter()}
                w.writerow([runner, st.get("made", ""), st.get("status", ""), st.get("in_file", 0),
                            "; ".join(f"{k} ({n})" for k, n in sorted(st.get("left_out", {}).items())),
                            st.get("off_site", 0), (health.get(f"inbox:{runner}") or {}).get("jobs", 0),
                            "; ".join(sorted(t["known"])), "; ".join(sorted(t["unknown"])), t["listed"],
                            "; ".join(f"{k} ({n})" for k, n in t["not"].most_common())])
    # the owner's duplicates table: every copy removed, the job shown instead, and why
    with open(out_dir / "duplicates.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["why", "removed", "removed from", "removed link", "shown instead", "shown from", "shown link",
                    "employer", "title"])
        for d, k, why in sorted(dropped, key=lambda x: (x[2], x[1].employer, x[1].title)):
            w.writerow([why, d.id, d.via, d.url, k.id, k.via, k.url, k.employer, k.title])
    save_json(out_dir / "run.json", summary | {"health": health})
    (out_dir / "blocked.json").unlink(missing_ok=True)
    if places:
        places.save()
    return 0


def write_doctors(cc, out_dir, results, policy, known, accept=False):
    """Australian doctors' jobs (onise/doctors.py), judged by the same brain under the doctors' rule (policy
    "counts_as_by_family"), checked by the same gate against their own last run, and written to their own files:
      doctors.json          the listed doctor jobs (each with its grade)
      doctor_ads/<id>.json  their ad texts (private results repository only)
      doctor_decisions.csv  every doctor job seen, listed or not, with the rule and reason (the owner's table)
      doctors_run.json      counts and the gate result
    If their gate blocks, the last good doctors.json stays and the reasons go to doctors_blocked.json; the nurse
    run goes on either way."""
    prev_run = load_json(out_dir / "doctors_run.json") or {}
    gate = check(results, prev_run.get("gate", {}).get("stats"), None, policy.get("gate"), accept, policy)
    summary = {"country": cc.upper(), "family": doctors.FAMILY, "generated_at": now(), "policy": policy["version"],
               "accepted_by_hand": accept,
               "gate": {"passed": gate.passed, "problems": gate.problems[:50], "warnings": gate.warnings, "stats": gate.stats}}
    # counts and rule names only: the run log is public
    print(f"[{cc}] doctors: listed {gate.stats['listed']:,} of {gate.stats['jobs_seen']:,}; "
          f"by grade: {dict(Counter(j.role['grade'] for j, _f, d in results if d.listed))}"
          f"\n  doctors not listed: {gate.stats['not_listed']}"
          f"\n  doctors gate: {'PASSED' if gate.passed else 'BLOCKED'}; rules broken: {dict(Counter(p[0] for p in gate.problems))}; "
          f"run checks: {len(gate.warnings)}", flush=True)
    if not gate.passed:
        save_json(out_dir / "doctors_blocked.json", summary)
        return 1
    shown, more = group_repeats(results)
    listed = [job_out(j, f, d, first_seen_of(known, (j.id, *(r.id for r in more.get(j.id, ())))), more.get(j.id, ()))
              for j, f, d in shown if d.listed]
    save_json(out_dir / "doctors.json", {"country": cc.upper(), "family": doctors.FAMILY, "generated_at": now(),
                                          "policy": policy["version"], "jobs": listed})
    remember_first_seen(out_dir, known, listed)
    ads = out_dir / "doctor_ads"
    ads.mkdir(parents=True, exist_ok=True)
    listed_ids = {j["id"] for j in listed}
    for old in ads.glob("*.json"):
        if old.stem not in listed_ids:
            old.unlink()
    for j, _f, _d in shown:
        if j.id in listed_ids and j.text:
            save_json(ads / f"{j.id}.json", {"id": j.id, "description": j.text})
    with open(out_dir / "doctor_decisions.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["listed", "grade", "label", "rule", "reason", "employer", "title", "location", "region", "source", "url",
                    "evidence", "ignored evidence", "id"])
        repeat_of = {r.id: k for k, rs in more.items() for r in rs}
        for j, found, d in sorted(results, key=lambda r: (not r[2].listed, r[2].rule, r[0].employer)):
            yes = f"yes, as another opening of {repeat_of[j.id]}" if j.id in repeat_of else "yes"
            w.writerow([yes if d.listed else "no", j.role.get("grade", ""), d.label, d.rule, d.reason, j.employer, j.title,
                        j.location, j.region, j.src, j.url, " | ".join(e.summary for e in found if e.id in d.evidence_ids),
                        " | ".join(d.problems), j.id])
    save_json(out_dir / "doctors_run.json", summary | {"repeats_grouped": len(repeat_of)})
    (out_dir / "doctors_blocked.json").unlink(missing_ok=True)
    return 0


def _review_table(out_dir, results, prev_jobs):
    """For the owner when the gate blocks a run: listed jobs per employer now and in the last published list, with the
    basis, so a big change can be checked before it is accepted. Goes to the private results repository only."""
    now, bases = Counter(), {}
    for job, _found, d in results:
        if d.listed:
            now[job.employer] += 1
            bases.setdefault(job.employer, Counter())[d.basis] += 1
    before = Counter(j.get("employer", "") for j in prev_jobs.values())
    rows = sorted(set(now) | set(before), key=lambda e: -(now[e] - before[e]))
    with open(out_dir / "blocked_employers.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["employer", "listed_now", "listed_before", "change", "basis_now"])
        for e in rows:
            w.writerow([e, now[e], before[e], now[e] - before[e],
                        "; ".join(f"{b} {n}" for b, n in bases.get(e, Counter()).most_common())])


def main(argv=None):
    ap = argparse.ArgumentParser(description="One daily run for one country.")
    ap.add_argument("country", choices=["us", "uk", "ca", "au", "nz", "ae", "ie"])
    ap.add_argument("--accept", action="store_true", help="publish even if the run checks flag a big change")
    ap.add_argument("--no-search", action="store_true", help="skip Indeed")
    ap.add_argument("--searches", type=int, default=8)
    ap.add_argument("--max-employers", type=int, default=None, help="read only the first N employer boards (for trying out)")
    ap.add_argument("--no-snapshot", action="store_true", help="skip the open job data")
    a = ap.parse_args(argv)
    accept = a.accept or os.environ.get("ACCEPT_CHANGES", "").lower() in ("1", "true", "yes")
    return run(a.country, accept, a.searches, not a.no_search, a.max_employers, not a.no_snapshot)


if __name__ == "__main__":
    sys.exit(main())
