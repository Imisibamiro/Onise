"""Fetches the official lists of employers who can hire from abroad, once a week or so.

    python -m onise.general.world.lists [gb ie nl ca]

gb  the register of licensed sponsors, Skilled Worker route only (updated most working days)
ie  the work permits issued to each company, this year and last (monthly)
nl  the public register of recognised sponsors, work (monthly)
ca  employers with a positive LMIA and the occupation, last four quarters, without the farm streams (quarterly)

Each becomes ONISE_DATA/general/<cc>/official.csv (name, town, detail) and official.json (when, how many, which months).
A new list much shorter than the one in place is refused: a page that changed must not empty a country.
"""
from __future__ import annotations

import csv
import html
import io
import json
import re
import sys
import time
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from datetime import date

from onise.paths import DATA, load_json, save_json

AGENT = {"User-Agent": "Mozilla/5.0 (compatible; job-link-check)"}
GB_PAGE = "https://www.gov.uk/api/content/government/publications/register-of-licensed-sponsors-workers"
NL_PAGE = "https://ind.nl/en/public-register-recognised-sponsors/public-register-work"
IE_PAGE = "https://enterprise.gov.ie/en/publications/employment-permit-statistics-{}.html"
CA_PAGE = "https://open.canada.ca/data/api/action/package_show?id=90fed587-1364-4f33-a9ee-208181dc0b97"
CA_WAIT = 20        # seconds between requests: open.canada.ca asks for this
MONTHS = "January February March April May June July August September October November December".split()
LEAST = 0.8         # a new list must have at least this share of the names in place

Rows = list[tuple[str, str, str]]


def get(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=120) as r:
        return r.read()


def _sheet(data: bytes):
    import openpyxl
    return openpyxl.load_workbook(io.BytesIO(data), read_only=True).worksheets[0].iter_rows(values_only=True)


def read_gb(data: bytes) -> Rows:
    out = {}
    for r in csv.DictReader(io.StringIO(data.decode("utf-8-sig"))):
        if r["Route"].strip() == "Skilled Worker":
            out.setdefault(r["Organisation Name"].strip(), (r["Town/City"].strip(), r["Type & Rating"].strip()))
    return [(n, t, d) for n, (t, d) in out.items()]


def read_nl(data: bytes) -> Rows:
    rows = re.findall(r'<tr><th scope="row">(.*?)</th><td>(.*?)</td></tr>', data.decode("utf-8"), re.S)
    return [(html.unescape(re.sub("<[^>]+>", "", name)).strip(), "", number.strip()) for name, number in rows]


def read_ie(years: dict[int, bytes]) -> tuple[Rows, str]:
    """{year: workbook} -> (names with their permits, the months covered)"""
    permits: dict[str, Counter] = defaultdict(Counter)
    last = {}
    for year, data in sorted(years.items()):
        total = None
        for r in _sheet(data):
            if total is None:
                heads = [str(v or "").strip() for v in r]
                if any("Total" in h for h in heads):
                    total = next(i for i, h in enumerate(heads) if "Total" in h)
                    named = [m for m in MONTHS if any(h.split()[-1:] and h.split()[-1].startswith(m[:3]) for h in heads)]
                    last[year] = named[-1] if named else "December"
                continue
            name = str(r[0] or "").strip()
            if name and name not in ("Total", "Grand Total"):
                permits[name][year] += int(r[total] or 0)
    first, now = min(years), max(years)
    return ([(n, "", "; ".join(f"{y}: {p[y]}" for y in sorted(years))) for n, p in permits.items()],
            f"January {first} to {last[now]} {now}")


def read_ca(quarters: dict[str, bytes]) -> tuple[Rows, str]:
    """{"2026q2": workbook} -> (names with their approved occupations, the months covered)"""
    towns, jobs, streams = defaultdict(set), defaultdict(set), defaultdict(Counter)
    for _, data in sorted(quarters.items()):
        for i, r in enumerate(_sheet(data)):
            if i < 2 or not r[2] or not r[4] or "agri" in str(r[1]).lower():
                continue
            name = str(r[2]).strip()
            if m := re.match(r"\s*(.*?),\s*([A-Z]{2})\b", str(r[3] or "")):
                towns[name].add(m[1].split(",")[-1].strip() + " " + m[2])
            jobs[name].add(str(r[4]).strip())
            streams[name][str(r[1]).strip()] += 1
    a, b = min(quarters), max(quarters)
    period = f"{MONTHS[int(a[5]) * 3 - 3]} {a[:4]} to {MONTHS[int(b[5]) * 3 - 1]} {b[:4]}"
    return [(n, "; ".join(sorted(towns[n])), json.dumps({"noc": sorted(jobs[n]), "streams": dict(streams[n])})) for n in jobs], period


def fetch(cc: str, today: date) -> tuple[Rows, str]:
    if cc == "gb":
        files = [a["url"] for a in json.loads(get(GB_PAGE))["details"]["attachments"] if a["content_type"] == "text/csv"]
        return read_gb(get(files[0])), ""
    if cc == "nl":
        return read_nl(get(NL_PAGE)), ""
    if cc == "ie":
        years = {}
        for year in range(today.year, today.year - 3, -1):      # January's page is not up until February
            try:
                page = get(IE_PAGE.format(year)).decode("utf-8", "replace")
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    continue
                raise
            if m := re.search(r'href="([^"]*issued-to-companies[^"]*\.xlsx)"', page):
                years[year] = get(urllib.request.urljoin("https://enterprise.gov.ie/", m[1]))
            if len(years) == 2:
                break
        return read_ie(years)
    links = {}
    for r in json.loads(get(CA_PAGE))["result"]["resources"]:
        if m := re.search(r"tfwp_(\d{4}q[1-4])_pos_en\.xlsx$", r["url"], re.I):
            links[m[1].lower()] = r["url"]
    quarters = {}
    for q in sorted(links)[-4:]:
        time.sleep(CA_WAIT)
        quarters[q] = get(links[q])
    return read_ca(quarters)


def keep(cc: str, rows: Rows, period: str, today: date) -> int:
    home = DATA / "general" / cc
    before = (load_json(home / "official.json", {}) or {}).get("names", 0)
    if len(rows) < 1000 or len(rows) < before * LEAST:
        raise ValueError(f"{cc}: only {len(rows)} names (there were {before}); the list in place was kept")
    home.mkdir(parents=True, exist_ok=True)
    tmp = home / "official.csv.part"
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["name", "town", "detail"])
        w.writerows(rows)
    tmp.rename(home / "official.csv")
    save_json(home / "official.json", {"names": len(rows), "period": period, "fetched": today.isoformat()})
    return len(rows)


if __name__ == "__main__":
    wrong = []
    for cc in sys.argv[1:] or ("gb", "ie", "nl", "ca"):
        try:
            print(cc, keep(cc, *fetch(cc, date.today()), date.today()), "names")
        except Exception as e:      # one country's page must not stop the others
            wrong.append(cc)
            print(f"{cc} FAILED, the list in place was kept: {type(e).__name__} {e}")
    sys.exit(1 if wrong else 0)
