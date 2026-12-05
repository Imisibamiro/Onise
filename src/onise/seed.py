"""Add ad texts found elsewhere to a country's ad store, for ads Onise knows about but has not read yet.

Used for the US Workday backlog: Workday turns automated readers away after a few requests, so the texts of ads
waiting to be read can come from an open dataset of Workday postings (a snapshot of the same public pages). The
file maps each ad's Workday link to its text; it lives in the private results repository, never in this one.

    python -m onise.seed us seed.json.gz [--source "name and date of the snapshot"]
    python -m onise.seed us --snapshot      # every day: the latest snapshot, for the ads still waiting

Only ads with no saved text get one, and each keeps the snapshot's date as the day it was read, so the usual
checks (is the job still open, read the ad again when it may have changed) still apply. Prints counts only.
"""
from __future__ import annotations

import argparse
import gzip
import json
import re
import urllib.parse
import urllib.request

from onise.run import AdStore, clean_desc, job_id


def workday_key(url: str) -> str | None:
    """The key Onise's Workday source gives an ad (sources/workday.py: wd:<tenant>:<path after the site>)."""
    u = urllib.parse.urlsplit(url)
    if not u.hostname or not u.hostname.endswith(".myworkdayjobs.com"):
        return None
    parts = u.path.split("/")
    i = 2 if re.fullmatch(r"[a-z]{2}-[A-Z]{2}", parts[1] if len(parts) > 1 else "") else 1
    if len(parts) < i + 3 or parts[i + 1] != "job":
        return None
    return f"wd:{u.hostname.split('.')[0]}:/" + "/".join(parts[i + 1:])


def seed(cc: str, texts: dict, fetched: str, source: str) -> dict:
    store, n = AdStore(cc), {"added": 0, "had_text": 0, "not_workday": 0, "empty": 0}
    for url, text in texts.items():
        key = workday_key(url)
        if not key:
            n["not_workday"] += 1
            continue
        text = clean_desc(text or "")
        if not text:
            n["empty"] += 1
            continue
        jid = job_id(cc, key)
        if (store.get(jid) or {}).get("text"):
            n["had_text"] += 1
            continue
        store.put(jid, {"text": text, "loc": "", "url": url, "posted": "", "time_type": "", "detail_country": "",
                        "ad_title": "", "closes": "", "fetched": fetched, "text_from": source})
        n["added"] += 1
    store.save_failed(set(store.failed))
    return n


SNAPSHOT = "https://storage.stapply.ai/jobs/v1/workday/jobs.parquet"
MANIFEST = "https://storage.stapply.ai/jobs/v1/manifest.json"


def req(url: str) -> tuple:
    """A Workday ad's tenant and requisition number, which stay the same however the link is written."""
    u = urllib.parse.urlsplit(url)
    return (u.hostname or "").split(".")[0].lower(), url.rstrip("/").rsplit("_", 1)[-1].lower()


def waiting(cc: str) -> list:
    """The Workday ads Onise knows about (from the boards' saved lists) whose text it has not read yet, nursing roles only."""
    from onise.countries import Country
    from onise.run import employers_for, role_of
    from onise.sources import workday as wdsource
    country, store, out = Country(cc), AdStore(cc), []
    for emp in (e for e in employers_for(cc) if e.get("ats", "").startswith("workday")):
        for p in wdsource.saved_jobs(emp):
            if not (store.get(job_id(cc, p["key"])) or {}).get("text") and role_of(country, p, emp):
                out.append(p["url"])
    return out


def from_snapshot(cc: str, urls: list, query=None) -> tuple[dict, str]:
    """The snapshot's text for each waiting ad, matched on tenant and requisition number, and the snapshot's date.
    Reads only the rows of the boards concerned, over the network (no download)."""
    want = {req(u): u for u in urls}
    if not want:
        return {}, ""
    if query is None:
        import duckdb
        con = duckdb.connect()
        con.execute("INSTALL httpfs; LOAD httpfs;")
        query = lambda sql: con.execute(sql).fetchall()   # noqa: E731
    made = ""
    try:
        made = json.loads(urllib.request.urlopen(MANIFEST, timeout=60).read()).get("generated_at", "") or ""
    except Exception:
        pass
    tenants = sorted({t for t, _ in want if re.fullmatch(r"[a-z0-9-]+", t)})
    where = " OR ".join(f"url LIKE 'https://{t}.%'" for t in tenants)
    texts = {}
    for url, desc in query(f"SELECT url, description FROM '{SNAPSHOT}' WHERE {where}"):
        u = want.get(req(url or ""))
        if u and desc and len(desc) > 200:
            texts[u] = desc
    return texts, made


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("cc")
    ap.add_argument("file", nargs="?")
    ap.add_argument("--snapshot", action="store_true", help="look up the ads still waiting in the latest snapshot")
    ap.add_argument("--fetched", default="2026-12-04T14:30:00+00:00", help="the snapshot's date")
    ap.add_argument("--source", default="Stapply open dataset of Workday postings, snapshot of 2026-12-04")
    a = ap.parse_args(argv)
    if a.snapshot:
        try:
            urls = waiting(a.cc)
            texts, made = from_snapshot(a.cc, urls)
        except Exception as err:   # never stops the run: the ads are read from Workday as before
            print(f"[{a.cc}] snapshot not used: {type(err).__name__}")
            return
        made = made or a.fetched
        n = seed(a.cc, texts, made, f"Stapply open dataset of Workday postings, snapshot of {made[:10]}")
        print(f"[{a.cc}] Workday ads waiting: {len(urls):,}; found in the snapshot of {made[:16]}: {len(texts):,}; {n}")
        return
    opener = gzip.open if a.file.endswith(".gz") else open
    with opener(a.file, "rt", encoding="utf-8") as f:
        texts = json.load(f)
    print(f"[{a.cc}] ad texts handed over: {seed(a.cc, texts, a.fetched, a.source)}")


if __name__ == "__main__":
    main()
