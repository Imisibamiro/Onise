"""The general jobs run for one country.

    python -m onise.general.run us [--day 2026-12-22] [--allow-drop]

Reads today's ads, finds the proof for each, reads the texts worth reading, sorts, and writes
ONISE_DATA/general/<cc>/bucket/{yes,likely,maybe,no,health}.json.gz and summary.json. That folder is private: the log
prints counts only, never a job, an employer or a link.
"""
from __future__ import annotations

import argparse
import gzip
import json
import time
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import date, timedelta
from pathlib import Path

from onise.general import adtext, bucket, filings, match, model, source
from onise.general.employers import Employers
from onise.paths import DATA, load_json, save_json
from onise.sources.snapshot import connect

COUNTRIES = ("us",)     # a country is added with its own records and wording rules, never on the US ones
CONFIG = Path(__file__).parent / "config"


def _judge(job):
    """Reads one file of ad texts: {row: (Reading, caution)}. Ads found only by their wording are kept only when they
    say something: an offer or a refusal."""
    path, wanted_file = job
    con = connect()
    wanted = {r for (r,) in con.execute(f"SELECT row FROM '{wanted_file}'").fetchall()} if wanted_file else None
    out = {}
    if wanted_file:
        ads = Path(path).parent / "ads.parquet"
        cursor = con.execute(f"SELECT t.row, a.title, a.location, t.text FROM '{path}' t LEFT JOIN '{ads}' a USING (row)")
    else:
        cursor = con.execute(f"SELECT row, title, location, text FROM '{path}' WHERE length(text) > 0")
    while rows := cursor.fetchmany(2000):
        for row, title, location, text in rows:
            text = text or ""
            r = adtext.read(title, text, location or "")
            if wanted is None or row in wanted or r.offer or r.no:
                out[row] = (r, bucket.note(r, adtext.flat(text) if "100,000" in text or "consular" in text else ""))
    return out


def ads_of(path, own) -> list[bucket.Ad]:
    con = connect()
    q = "SELECT url, title, company, coalesce(location, ''), system, coalesce(posted, ''), coalesce(seen, ''), coalesce(closes, ''), row FROM '{}'"
    out = [bucket.Ad(*r) for r in con.execute(q.format(path)).fetchall()]
    return out + ([bucket.Ad(*r) for r in con.execute(q.format(own)).fetchall()] if own else [])


def collect(cc: str, day: str = "", workers: int = 8, say=print) -> dict:
    """The first half: every ad sorted on its own, from the whole job data or from one slice of it (source.take). What
    comes back is plain data, so a shard can write it down."""
    t0 = time.time()
    clock = lambda: f"{time.time() - t0:.0f}s"   # noqa: E731
    policy = load_json(CONFIG / f"{cc}_policy.json")
    home = DATA / "general" / cc
    made = day or source.made()
    if not made:
        raise SystemExit("the job data's date could not be read; nothing changed")
    today = made[:10]
    oldest = (date.fromisoformat(today) - timedelta(days=policy["max_age_days"])).isoformat()
    for state, until in policy["paused"].items():
        if today > until:
            say(f"CHECK: the {state} pause was due to end on {until}; look it up and update the policy")

    ads, ours = ads_of(source.list_ads(cc, today), source.own_sites(cc)), source.own_links(cc)
    say(f"{clock()} open ads: {len(ads)}")
    first_seen = load_json(home / "first_seen.json", {})
    checks = load_json(home / "open_checks.json", {})
    left: Counter = Counter()
    kept, links = [], set()
    for a in ads:
        a.posted = a.posted or checks.get(a.url, {}).get("posted", "")   # the date we read on the employer's own page
        if a.url in links or (a.row >= 0 and a.url in ours):
            left["same link twice"] += 1
        elif bucket.too_old(a, today, policy["max_age_days"], first_seen.get(a.url, "")):
            left["posted too long ago"] += 1
        else:
            links.add(a.url)
            kept.append(a)

    f = filings.load()
    employers, reader = Employers(f), model.Model()

    def prove(some) -> dict:
        """{link: Proof} for these ads, a batch of titles at a time."""
        by_title = defaultdict(list)
        for a in some:
            by_title[a.title].append(a)
        out = {}
        for title, guess in reader.read(sorted(by_title)):
            same: dict = {}
            for a in by_title[title]:
                if a.employer not in same:
                    same[a.employer] = match.prove(title, employers.get(a.employer), f, guess)
                out[a.url] = same[a.employer]
        return out

    # an employer without filings can only be listed when its ad offers sponsorship: those are looked at after reading
    proofs = prove(a for a in kept if employers.get(a.employer).total and not employers.get(a.employer).staffing)
    wanted = [a.row for a in kept if a.row >= 0 and a.url in proofs and proofs[a.url].kind]
    say(f"{clock()} ads at employers with filings: {len(proofs)}, with proof: {len(wanted)}")

    files = source.read_texts(cc, today, wanted, oldest, workers=workers)
    say(f"{clock()} texts read")
    want = str(source.folder(cc, today) / "wanted.parquet")
    jobs = [(p, want) for p in files]
    own = source.own_sites(cc)
    if own:
        jobs.append((str(own), ""))
    readings = {}
    with ProcessPoolExecutor(workers) as pool:
        for part in pool.map(_judge, jobs):
            readings.update(part)
    say(f"{clock()} texts judged: {len(readings)}")

    proofs |= prove(a for a in kept if a.url not in proofs and a.row in readings and readings[a.row][0].offer)

    groups: dict[str, list] = {g: [] for g in (*bucket.GROUPS, "health")}
    counts: Counter = Counter()
    review: Counter = Counter()
    dropped = {}     # why an ad with proof or an offer is not shown, for looking into a missing job
    for a in kept:
        e, p = employers.get(a.employer), proofs.get(a.url)
        reading, caution = readings.get(a.row, (None, ""))
        if p is None:
            left["staffing or outsourcing firm" if e.staffing else "employer has no filings, and no offer in the ad"] += 1
            continue
        doubt = employers.doubt(e, a.location, p.kind == "estimated") if e.total and p.kind else ""
        s = bucket.sort_ad(a, e, p, reading, policy, doubt)
        name = employers.shown(a.employer)
        if s.group in bucket.SHOWN:
            why, open_ = bucket.opened(a, checks.get(a.url), today, policy)
            if why:
                left[why] += 1
                dropped[a.url] = why
                continue
            row = bucket.shown_row(cc, a, e, name, p, s, open_, first_seen.get(a.url, today), caution, policy)
            groups[s.group].append(row | {"_raw": a.employer})
        elif s.group == "health":
            counts["health"] += 1
            if reading and reading.offer:     # Sponsored Nurse may want these; the rest are only counted
                groups["health"].append(bucket.quiet_row(a, name, s) | {"words": reading.offer})
        elif s.group:
            groups[s.group].append(bucket.quiet_row(a, name, s, e))
        else:
            left[s.why] += 1
            if p.kind or (reading and reading.offer):
                dropped[a.url] = s.why
            if s.why in ("one-word name, not confirmed", "different company, same name"):
                review[a.employer] += 1
    say(f"{clock()} sorted: " + ", ".join(f"{g} {len(groups[g])}" for g in groups))
    return {"made": made, "groups": groups, "left": dict(left), "health": counts["health"], "review": dict(review),
            "dropped": dropped, "still_open": [u for u in first_seen if u in links]}


def finish(cc: str, parts: list[dict], allow_drop: bool = False, say=print) -> dict:
    """The second half: the parts put together, repeats taken out, and the files written."""
    home, made = DATA / "general" / cc, parts[0]["made"]
    today = made[:10]
    first_seen = load_json(home / "first_seen.json", {})
    left, review = sum((Counter(p["left"]) for p in parts), Counter()), sum((Counter(p["review"]) for p in parts), Counter())
    dropped = {u: why for p in parts for u, why in p["dropped"].items()}
    groups = {g: [r for p in parts for r in p["groups"][g]] for g in (*bucket.GROUPS, "health")}
    shown, repeats, refused = bucket.without_repeats(groups["yes"] + groups["likely"], groups["no"])
    shown, twice = bucket.one_name_each(shown)
    left["repeat of the same job"] = repeats + twice
    left["the same job refuses sponsorship on another board"] = refused
    for g in bucket.SHOWN:
        groups[g] = [r for r in shown if r["sponsorship"] == g]
    out = home / "bucket"
    before = (load_json(out / "summary.json", {}) or {}).get("shown", 0)
    if bucket.fell(before, len(shown)) and not allow_drop:
        raise SystemExit(f"the list would fall from {before} to {len(shown)}; nothing changed (--allow-drop to accept)")
    summary = {
        "country": cc, "job_data": made, "shown": len(shown), "groups": {g: len(groups[g]) for g in bucket.GROUPS},
        "employers": len({r["employer"] for r in shown}), "fields": dict(Counter(r["field"] for r in shown).most_common()),
        "proof": dict(Counter(r["evidence"]["kind"] for r in shown).most_common()),
        "seen_open_by": dict(Counter(r["open"]["by"] for r in shown)),
        "no_posting_date_not_opened_by_us": sum(not r["posted"] and r["open"]["by"] != "us" for r in shown),
        "health_left_to_sponsored_nurse": sum(p["health"] for p in parts), "health_ads_that_offer": len(groups["health"]),
        "left_out": dict(left.most_common()),
    }
    bucket.write(out, groups, summary)
    now = {r["url"] for r in shown}
    still = {u for p in parts for u in p["still_open"]}
    save_first = {u: d for u, d in first_seen.items() if u in still} | {u: today for u in now if u not in first_seen}
    save_json(home / "first_seen.json", save_first)
    for name, what in (("names_to_check", review.most_common()), ("left_out", dropped)):
        with gzip.open(home / f"{name}.json.gz", "wt", encoding="utf-8") as h:
            json.dump(what, h, ensure_ascii=False)
    say(json.dumps({k: v for k, v in summary.items() if k != "left_out"}))
    return summary


def run(cc: str, day: str = "", allow_drop: bool = False, workers: int = 8, say=print) -> dict:
    return finish(cc, [collect(cc, day, workers, say)], allow_drop, say)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("country", choices=COUNTRIES)
    ap.add_argument("--day", default="", help="the day of a copy already in the cache")
    ap.add_argument("--allow-drop", action="store_true")
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args()
    run(a.country, a.day, a.allow_drop, a.workers)
