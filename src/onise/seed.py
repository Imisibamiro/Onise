"""Add ad texts found elsewhere to a country's ad store, for ads Onise knows about but has not read yet.

Used for the US Workday backlog: Workday turns automated readers away after a few requests, so the texts of ads
waiting to be read can come from an open dataset of Workday postings (a snapshot of the same public pages). The
file maps each ad's Workday link to its text; it lives in the private results repository, never in this one.

    python -m onise.seed us seed.json.gz [--source "name and date of the snapshot"]

Only ads with no saved text get one, and each keeps the snapshot's date as the day it was read, so the usual
checks (is the job still open, read the ad again when it may have changed) still apply. Prints counts only.
"""
from __future__ import annotations

import argparse
import gzip
import json
import re
import urllib.parse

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


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("cc")
    ap.add_argument("file")
    ap.add_argument("--fetched", default="2026-12-04T14:30:00+00:00", help="the snapshot's date")
    ap.add_argument("--source", default="Stapply open dataset of Workday postings, snapshot of 2026-12-04")
    a = ap.parse_args(argv)
    opener = gzip.open if a.file.endswith(".gz") else open
    with opener(a.file, "rt", encoding="utf-8") as f:
        texts = json.load(f)
    print(f"[{a.cc}] ad texts handed over: {seed(a.cc, texts, a.fetched, a.source)}")


if __name__ == "__main__":
    main()
