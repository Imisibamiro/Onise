"""The general jobs run for the nine countries outside the US.

    python -m onise.general.world.run [gb ie nl ca au nz de dk se] [--day 2026-12-22] [--allow-drop gb]

The job data is read once for all of them (it is one big file), then each country is sorted under its own rules
(gb_ie_nl.py, ca_au_nz.py, de_dk_se.py). Each gets its own ONISE_DATA/general/<cc>/bucket/, in the same shape as the US one.
That folder is private: the log prints counts only, never a job, an employer or a link.

Only ads with a posting date are used. An offer in a Canadian, Australian or New Zealand ad is shown once a person has
read it: the new ones wait in to_read.json, and the answers live in ONISE_DATA/general/offers_read.json
({link: {"ok": true/false, "employer", "words", "on"}}). An offer in the same words by the same employer needs no second look.
"""
from __future__ import annotations

import argparse
import csv
import os
import re
import time
from collections import Counter
from collections.abc import Iterable, Iterator
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from datetime import date, timedelta
from pathlib import Path

from onise.general import bucket, care, model, source, titles
from onise.general.world import ca_au_nz, de_dk_se, gb_ie_nl
from onise.general.world.base import Verdict
from onise.general.world.names import also_out, fieldof, shown_field, shown_name
from onise.paths import DATA, load_json, save_json
from onise.sources.snapshot import connect

RULES = {"gb": gb_ie_nl, "ie": gb_ie_nl, "nl": gb_ie_nl, "ca": ca_au_nz, "au": ca_au_nz, "nz": ca_au_nz,
         "de": de_dk_se, "dk": de_dk_se, "se": de_dk_se}
LISTED = ("gb", "ie", "nl", "ca")       # countries with an official list of employers
READ_BY_HAND = ("ca", "au", "nz")       # an offer is shown once a person has read it
THEY_PAY = re.compile(r"(candidate|employee|you)( will)? (covers?|pays?)( the| for the)? (cost|visa)|at (your|their) own (cost|expense)", re.I)
HERE_ONLY = re.compile(r"(?<!not )(currently|already) (living|residing|based|located|in\b)|temporary (work )?visa holders", re.I)
CONFIG = Path(__file__).parent.parent / "config"
EARLY = ("no employer name", "no posting date", "posted too long ago", "closing date passed")
SMALL = 20      # a fall of this many jobs or fewer never stops a country


def official(cc: str):
    """The country's official list, ready to look employers up in (None for a country without one)."""
    if cc not in LISTED:
        return None
    with open(DATA / "general" / cc / "official.csv", encoding="utf-8", newline="") as f:
        rows = [(r["name"], r["detail"]) for r in csv.DictReader(f)]
    period = load_json(DATA / "general" / cc / "official.json", {}).get("period", "")
    if cc == "ca":
        return ca_au_nz.Official(rows, period, load_json(DATA / "general" / "ca" / "not_the_same_company.json", []))
    return gb_ie_nl.Official(cc.upper(), rows, period)


def _early(oldest: str, today: str) -> str:
    """Why an ad is left out before its title is looked at, in SQL ('' for the ads that go on)."""
    tests = ("trim(coalesce(company, '')) = ''", "coalesce(posted, '') = ''", f"posted < '{oldest}'", f"closes < '{today}'")
    return "CASE " + " ".join(f"WHEN {t} THEN '{name}'" for name, t in zip(EARLY, tests, strict=True)) + " ELSE '' END"


def ads_of(path, cc: str, early: str, column: str, values: Iterable) -> Iterator[dict]:
    """The country's dated, recent and open ads whose `column` (company or row) is one of `values`.

    An ad without a country code counts only when its location names one of the UK, Ireland or the Netherlands and no other."""
    con = connect()
    con.execute(f"CREATE TABLE picked AS SELECT unnest(?::{'BIGINT' if column == 'row' else 'VARCHAR'}[]) AS v", [list(values)])
    place = "iso = ?" + (" OR iso IS NULL" if cc.upper() in gb_ie_nl.LOC else "")
    cur = con.execute(f"SELECT * FROM '{path}' WHERE ({place}) AND {early} = '' AND {column} IN (SELECT v FROM picked) ORDER BY row",
                      [cc.upper()])
    names = [d[0] for d in cur.description]
    while rows := cur.fetchmany(5000):
        for r in rows:
            x = dict(zip(names, r, strict=True))
            x["cc"] = x.pop("iso") or gb_ie_nl.country_of(x["location"])
            if x["cc"] == cc.upper():
                yield x


def listed_names(path, listed) -> list[str]:
    """The employers in the ads that are on the official list. Looking a name up is quick, reading titles is not, so
    this comes first and spares nearly all the titles."""
    if listed is None:
        return []
    names = connect().execute(f"SELECT DISTINCT company FROM '{path}' WHERE company IS NOT NULL").fetchall()
    return [n for (n,) in names if listed(n)]


def sift(cc: str, ads: Iterable[dict], listed, links: set | None = None) -> tuple[list[dict], set[int], Counter]:
    """(ads worth a look, rows whose text should be read, what was left out and why)"""
    rules, left, kept, read, links = RULES[cc], Counter(), [], set(), set() if links is None else links
    for x in ads:
        if x["url"] in links:
            left["same link twice"] += 1
            continue
        why, worth = rules.prepare(x, listed)
        why = why or also_out(x["title"])
        if why:
            left[why] += 1
            continue
        links.add(x["url"])
        kept.append(x)
        if worth:
            read.add(x["row"])
    return kept, read, left


def _sort(job) -> list[tuple[int, Verdict]]:
    """Sorts a batch of (ad, its text)."""
    out = []
    for x, text in job:
        rules = RULES[x["cc"].lower()]
        v = rules.sort(x, text, x.get("read")) if rules is ca_au_nz else rules.sort(x, text)
        if v.group in ("yes", "likely") and care.kind(x["title"]) and care.part_time(" ".join(gb_ie_nl.plain(text[:4000]).split()), v.offer):
            v = Verdict("", "intern, part-time or temporary")
        out.append((x["row"], v))
    return out


def _batches(files: list[str], ads: dict[int, dict], n: int = 400):
    """The ads with a text, in batches."""
    batch, done = [], set()
    for f in files:
        cur = connect().execute(f"SELECT row, url, text FROM '{f}'")
        while rows := cur.fetchmany(1000):
            for row, url, text in rows:
                x = ads.get(row)
                if x is not None and x["url"] == url and text and row not in done:
                    done.add(row)
                    batch.append((x, text))
                    if len(batch) == n:
                        yield batch
                        batch = []
    if batch:
        yield batch


def _words(s: str) -> str:
    return re.sub(r"\W+", " ", s.lower()).strip()


def closest(title: str, approved: list[str]) -> str:
    """Of the occupations the employer was approved for that fit this type of job, the one most like the title."""
    stems = {w[:5] for w in re.findall(r"[a-z]{4,}", title.lower())}
    names = [n.split("-", 1)[-1].strip() for n in approved]
    return max(names, key=lambda n: len(stems & {w[:5] for w in re.findall(r"[a-z]{4,}", n.lower())}))


def shown_row(cc: str, x: dict, v: Verdict, listed, first_seen: str, policy: dict) -> dict:
    """One job as the site gets it, in the same shape as a US one (bucket.shown_row)."""
    caution = v.note
    if v.group == "yes":
        evidence = {"kind": "ad", "words": v.words, "source": "the job ad"}
        if HERE_ONLY.search(v.words):
            caution = "Only for people who are already in the country; check the ad"
        elif THEY_PAY.search(v.words):
            caution = "You would pay for the visa yourself; check the ad"
    else:
        proof, caution = RULES[cc].evidence(x, v, listed)
        evidence = {"kind": "official list", "words": proof, "source": policy[cc]["source"], "period": listed.period,
                    "listed_as": x["official"][:3]}
        if x.get("noc"):
            evidence["occupation"] = closest(x["title"], x["noc"])
        if v.rate:
            evidence["pay_from"], evidence["rate"] = v.pay[0], v.rate
    return {"id": bucket.job_id(x["url"]), "country": cc, "for": "general", "sponsorship": v.group,
            "job": re.sub(r"\s+", " ", x["title"]).strip(), "employer": shown_name(x["company"]), "location": x["location"] or "",
            "field": x.get("field") or fieldof(x["title"])[0], "posted": x["posted"], "first_seen": first_seen,
            "open": {"by": "job data", "on": x["seen"]}, "evidence": evidence, "note": caution, "url": x["url"]}


def arrange(cc: str, sorted_ads: list[tuple[dict, Verdict]], listed, first_seen: dict, today: str, policy: dict
            ) -> tuple[dict[str, list], Counter]:
    """The four groups without repeats. The same job refused in one ad is not shown from another, unless that one offers."""
    rules, left = RULES[cc], Counter()
    groups: dict[str, list] = {g: [] for g in bucket.GROUPS}
    refused = {rules.same(x | {"company": shown_name(x["company"])}) for x, v in sorted_ads if v.group == "no"}
    order = {"yes": 0, "likely": 1, "maybe": 2, "no": 3, "": 4}
    newest = sorted(sorted_ads, key=lambda p: (p[0]["posted"], -p[0]["row"]), reverse=True)
    seen = set()
    for x, v in sorted(newest, key=lambda p: order[v_group(p)]):
        if not v.group:
            left[v.why] += 1
            continue
        k = rules.same(x | {"company": shown_name(x["company"])})
        if v.group != "no":
            if k in seen:
                left["repeat of the same job"] += 1
                continue
            if k in refused and v.group != "yes":
                left["the same job refuses sponsorship in another ad"] += 1
                continue
            seen.add(k)
        if v.group in bucket.SHOWN:
            groups[v.group].append(shown_row(cc, x, v, listed, first_seen.get(x["url"], today), policy))
        else:
            r = {"id": bucket.job_id(x["url"]), "job": x["title"], "employer": x["company"], "location": x["location"] or "",
                 "posted": x["posted"], "why": v.why, "url": x["url"]}
            groups[v.group].append(r | ({"words": v.words} if v.words else {}))
    return groups, left


def name_fields(rows: list[dict], reader) -> None:
    """The field printed with each job. The US title model knows English titles best, so it goes first when it is sure."""
    guesses = dict(reader.read(sorted({r["job"] for r in rows}))) if reader and rows else {}
    for r in rows:
        g = guesses.get(r["job"])
        r["field"] = shown_field(r["job"], r["field"], titles.field(g.code) if g else "", g.sure if g else 0.0)


def v_group(pair) -> str:
    return pair[1].group


def collect(countries=(), day: str = "", workers: int = 8, say=print) -> dict:
    """The first half: every ad sorted on its own, from the whole job data or from one slice of it (source.take). What
    comes back is plain data, so a shard can write it down."""
    t0 = time.time()
    clock = lambda: f"{time.time() - t0:.0f}s"   # noqa: E731
    countries = list(countries or RULES)
    policy = load_json(CONFIG / "world.json")
    made = day or source.made()
    if not made:
        raise SystemExit("the job data's date could not be read; nothing changed")
    today = made[:10]
    oldest = (date.fromisoformat(today) - timedelta(days=policy["max_age_days"])).isoformat()
    for cc in countries:
        if policy[cc]["look_up_by"] and today >= policy[cc]["look_up_by"]:
            say(f"CHECK {cc}: look up {policy[cc]['look_up']}, then change the rule and the date in config/world.json")

    path, early = source.list_ads("world", today), _early(oldest, today)
    answers = load_json(DATA / "general" / "offers_read.json", {})
    con = connect()
    lists = {cc: official(cc) for cc in countries}
    ads: dict[int, dict] = {}
    looked: dict[str, set] = {}     # rows already dealt with
    links: set[str] = set()
    wanted, left, health, total = set(), {}, {}, {}

    def look(cc: str, some: Iterable[dict]) -> set[int]:
        """Keeps the ads worth a look; returns the rows whose text should be read."""
        some = [x for x in some if x["row"] not in looked[cc]]
        looked[cc] |= {x["row"] for x in some}
        kept, read, out = sift(cc, some, lists[cc], links)
        left[cc] += out
        for x in kept:
            if cc in READ_BY_HAND:
                x["read"] = answers.get(x["url"], {}).get("ok")
            ads[x["row"]] = x
        return read

    # 1. every ad at an employer on the official list
    for cc in countries:
        counts = dict(con.execute(f"SELECT {early}, count(*) FROM '{path}' WHERE iso = '{cc.upper()}' GROUP BY 1").fetchall())
        total[cc], looked[cc] = sum(counts.values()), set()
        left[cc] = Counter({k: n for k, n in counts.items() if k})
        if lists[cc] is not None:
            wanted |= look(cc, ads_of(path, cc, early, "company", listed_names(path, lists[cc])))
        say(f"{clock()} {cc}: {total[cc]} open ads, {counts.get('', 0)} dated and recent, {len(looked[cc])} at listed employers")

    files = source.read_texts("world", today, wanted, oldest, workers=workers)
    say(f"{clock()} texts read: {len(wanted)} wanted for their employer, the rest for their wording")
    # 2. every other ad that mentions visas or sponsorship, whoever the employer is
    worded = [r for (r,) in con.execute(f"SELECT DISTINCT row FROM read_parquet({files!r})").fetchall()]
    for cc in countries:
        look(cc, ads_of(path, cc, early, "row", worded))
        left[cc]["not at a listed employer, and nothing about visas in the ad"] = max(
            0, total[cc] - len(looked[cc]) - sum(left[cc][k] for k in EARLY))
        health[cc] = left[cc].pop("health or care", 0)
    say(f"{clock()} worth a look: {len(ads)}")
    verdicts: dict[int, Verdict] = {}
    with ProcessPoolExecutor(workers) as pool:
        for part in pool.map(_sort, _batches(files, ads)):
            verdicts.update(part)
    say(f"{clock()} texts judged: {len(verdicts)}")

    done: dict[str, list] = {cc: [] for cc in countries}
    for x in ads.values():
        done[x["cc"].lower()].append([x, asdict(verdicts.get(x["row"]) or _sort([(x, None)])[0][1])])
    return {"made": made, "countries": {cc: {"ads": done[cc], "left": dict(left[cc]), "health": health[cc]} for cc in countries}}


def finish(parts: list[dict], allow_drop=(), say=print) -> dict[str, dict]:
    """The second half: the parts put together, repeats taken out, and each country's files written."""
    policy, made = load_json(CONFIG / "world.json"), parts[0]["made"]
    today = made[:10]
    answers = load_json(DATA / "general" / "offers_read.json", {})
    same_words = {(a["employer"], _words(a["words"])): a["ok"] for a in answers.values() if a.get("words")}
    out, failed, links = {}, [], set()
    reader = model.Model() if (DATA / "general" / "us" / "title_model.npz").exists() else None
    for cc in parts[0]["countries"]:
        home, to_read, done, listed = DATA / "general" / cc, [], [], official(cc)
        mine = [p["countries"][cc] for p in parts]
        left = sum((Counter(p["left"]) for p in mine), Counter())
        for x, verdict in (pair for p in mine for pair in p["ads"]):
            if x["url"] in links:
                left["same link twice"] += 1
                continue
            links.add(x["url"])
            v = Verdict(**verdict)
            read_before = same_words.get((x["company"], _words(v.offer))) if v.waiting else None
            if read_before:
                v = Verdict("yes", "the ad offers sponsorship", v.offer)
            elif v.waiting and read_before is None:
                to_read.append({"employer": x["company"], "job": x["title"], "location": x["location"], "words": v.offer, "url": x["url"]})
            done.append((x, v))
        first_seen = load_json(home / "first_seen.json", {})
        groups, more = arrange(cc, done, listed, first_seen, today, policy)
        shown, twice = bucket.one_name_each(groups["yes"] + groups["likely"])
        more["repeat of the same job"] += twice
        for g in bucket.SHOWN:
            groups[g] = [r for r in shown if r["sponsorship"] == g]
        name_fields(shown, reader)
        before = (load_json(home / "bucket" / "summary.json", {}) or {}).get("shown", 0)
        if bucket.fell(before, len(shown)) and before - len(shown) > SMALL and cc not in allow_drop:
            failed.append(f"{cc}: the list would fall from {before} to {len(shown)}; nothing changed")
            continue
        summary = {
            "country": cc, "job_data": made, "shown": len(shown), "groups": {g: len(groups[g]) for g in bucket.GROUPS},
            "employers": len({r["employer"] for r in shown}), "fields": dict(Counter(r["field"] for r in shown).most_common()),
            "proof": dict(Counter(r["evidence"]["kind"] for r in shown).most_common()),
            "seen_open_by": dict(Counter(r["open"]["by"] for r in shown)), "offers_to_read": len(to_read),
            "health_ads_seen": sum(p["health"] for p in mine), "left_out": dict((left + more).most_common()),
        }
        bucket.write(home / "bucket", groups, summary)
        open_now = {x["url"] for x, _ in done}
        save_json(home / "first_seen.json", {u: d for u, d in first_seen.items() if u in open_now} |
                  {r["url"]: today for r in shown if r["url"] not in first_seen})
        save_json(home / "to_read.json", to_read)
        out[cc] = summary
        say(f"{cc}: shown {len(shown)} {summary['groups']}, {summary['employers']} employers, {len(to_read)} offers to read")
    if failed:
        raise SystemExit("; ".join(failed) + " (--allow-drop <country> to accept)")
    return out


def run(countries=(), day: str = "", allow_drop=(), workers: int = 8, say=print) -> dict[str, dict]:
    return finish([collect(countries, day, workers, say)], allow_drop, say)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("countries", nargs="*", metavar="country", help=" ".join(RULES) + " (all when none is given)")
    ap.add_argument("--day", default="", help="the day of a copy already in the cache")
    ap.add_argument("--allow-drop", nargs="*", default=[])
    ap.add_argument("--workers", type=int, default=os.cpu_count() or 2)
    a = ap.parse_args()
    if set(a.countries) - set(RULES):
        ap.error("unknown country")
    run(a.countries, a.day, a.allow_drop, a.workers, say=lambda s: print(s, flush=True))
