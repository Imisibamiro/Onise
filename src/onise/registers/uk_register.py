"""UK licensed sponsors: which employers may sponsor a nurse on a work visa.

Source: Home Office "Register of licensed sponsors: workers" (Open Government Licence v3.0)
  https://www.gov.uk/government/publications/register-of-licensed-sponsors-workers
The CSV link changes with every update, so it is found on that page each run. The file has the columns
Organisation Name, Town/City, County, Type & Rating, Route. We keep rows on the Skilled Worker route
(the one nurses use, which includes health and care jobs) and merge the rows of each organisation.

Usage:
  python3 pipeline/sponsors_uk.py          download (cached 2 days) and write data/uk/sponsors.json
  python3 pipeline/sponsors_uk.py --test   run the name-matching checks

lookup(company_name) returns the register entry or None. Matching is exact on a normalised key, never
fuzzy, so one NHS trust can't match another. A missing match is better than a wrong one.
"""
import csv
import datetime
import io
import re
import sys
import time

from onise import common  # noqa: F401
from onise.paths import CACHE, CONFIG, DATA, load_json, save_json  # noqa: F401
from onise.sources.web import http  # noqa: F401

PAGE = "https://www.gov.uk/government/publications/register-of-licensed-sponsors-workers"
CACHE = CACHE / "uk" / "register.csv"
OUT = DATA / "uk" / "sponsors.json"
MAX_AGE = 2 * 86400
GENERIC_TAIL = {"UK", "GROUP", "HOLDINGS", "HOLDING", "LIMITED", "PLC"}

# Job-ad name (as a match key) -> register match key. Each target was checked in the real register;
# --test fails if a target goes missing.
ALIASES = {
    "HCA HEALTHCARE": "HCA INTERNATIONAL",
    "HCA HEALTHCARE UK": "HCA INTERNATIONAL",
    "CARE UK": "CARE UK CARE SERVICES",
    "BUPA CARE HOMES": "BUPA CARE SERVICES",
    "NUFFIELD HEALTH": "NUFFIELD HEALTH HOSPITALS DIVISION",
    "HYWEL DDA UNIVERSITY HEALTH BOARD": "HYWEL DDA HEALTH BOARD",
    "SWANSEA BAY UNIVERSITY HEALTH BOARD": "SWANSEA BAY UNIVERSITY HEALTH BOARD",
    "ABERTAWE BRO MORGANNWG UNIVERSITY HEALTH BOARD": "SWANSEA BAY UNIVERSITY HEALTH BOARD",
    # checked by hand on 5 Dec 2026 against the register: the names these employers use in ads and the open job data
"CYGNETHEALTH": "CYGNET HEALTH CARE",
    "CYGNET HEALTHCARE": "CYGNET HEALTH CARE",
    "CYGNET HEALTH": "CYGNET HEALTH CARE",   # the open job data's label, checked 20 Dec 2026 (Cygnet Health Care Ltd, Kent, A rating)
    "FRESENIUSMEDICALCARE": "FRESENIUS MEDICAL CARE RENAL SERVICES",
    "FRESENIUS MEDICAL CARE": "FRESENIUS MEDICAL CARE RENAL SERVICES",
    "PRIORY": "PRIORY GROUP",
    "PRIORY HEALTHCARE": "PRIORY GROUP",
    "INHEALTH GROUP": "INHEALTH",
    "MEDPACE": "MEDPACE UK",
    "ICON": "ICON CLINICAL UK",
    "FORTREA": "FORTREA DEVELOPMENT",
    "MAXIMUS": "MAXIMUS UK SERVICES",
    "SUE RYDER": "SUE RYDER CARE",
    "PRACTICE PLUS GROUP HEALTH IN JUSTICE": "PRACTICE PLUS GROUP HEALTH AND REHABILITATION SERVICES",
    "RAMSAY HEALTH CARE UK OPERATIONS": "RAMSAY HEALTH CARE UK",
    "B BRAUN MELSUNGEN AG": "B BRAUN MEDICAL UK",
    "SCIENSUS": "SCIENSUS PHARMA SERVICES",
    "CITY AND COUNTY HEALTHCARE GROUP": "CITY AND COUNTY HEALTHCARE GROUP CCH GROUP",
    "NELFT NORTH EAST LONDON TRUST": "NORTH EAST LONDON NHS TRUST",
    "CENTRAL LONDON COMMUNITY HEALTH TRUST": "CENTRAL LONDON COMMUNITY HEALTHCARE NHS TRUST",
    "CHELSEA AND WESTMINSTER HOSPITAL NHS TRUST": "CHELSEA AND WESTMINSTER NHS TRUST",
    "BERKSHIRE HEALTHCARE TRUST": "BERKSHIRE HEALTHCARE NHS TRUST",
    "NHS GOLDEN JUBILEE": "NATIONAL WAITING TIMES CENTRE BOARD",   # its legal name
}


def match_key(name):
    """Normalised key: case, punctuation, 'The', Ltd/Limited and 'Foundation' (NHS Trust = NHS Foundation Trust) ignored."""
    s = re.split(r"\s*(?:,|-)?\s*(?:\bt/?as?\b|\btrading as\b|\bdoing business as\b)\s", " " + (name or "") + " ", 1,
                 flags=re.I)[0]
    # not common.norm_name: it also drops CO/COMPANY/INC, which would make "The Care Company UK" equal "Care UK"
    s = re.sub(r"[^A-Z0-9 ]+", " ", re.sub(r"['’`]", "", s.upper().replace("&", " AND ")))
    return " ".join(w for w in s.split() if w not in ("THE", "LTD", "LIMITED", "PLC", "LLP", "FOUNDATION", "LOCAL"))


def short_key(key):
    """Key without trailing UK/Group/Holdings words ('RAMSAY HEALTH CARE UK' -> 'RAMSAY HEALTH CARE')."""
    words = key.split()
    while words and words[-1] in GENERIC_TAIL:
        words.pop()
    return " ".join(words)


def find_csv_url():
    html = http(PAGE, headers={"Accept": "text/html"})
    links = re.findall(r'https://assets\.publishing\.service\.gov\.uk/[^"\s]+?\.csv', html)
    if not links:
        raise SystemExit("No CSV link found on " + PAGE)
    return links[0]


def get_csv():
    """Return (csv text, csv url), reusing the cached copy when under 2 days old."""
    meta = CACHE.with_suffix(".url")
    if CACHE.exists() and meta.exists() and time.time() - CACHE.stat().st_mtime < MAX_AGE:
        return CACHE.read_text(encoding="utf-8"), meta.read_text().strip()
    url = find_csv_url()
    text = http(url, headers={"Accept": "text/csv, */*"}, timeout=120).lstrip("﻿")
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(text, encoding="utf-8")
    meta.write_text(url + "\n")
    return text, url


def is_sponsor_route(route):
    r = route.lower()
    return r == "skilled worker" or "health and care" in r


def build():
    text, url = get_csv()
    rows = list(csv.DictReader(io.StringIO(text)))
    employers, routes, ratings = {}, {}, {}
    for row in rows:
        row = {k.strip(): (v or "").strip() for k, v in row.items() if k}
        route, rating = row["Route"], row["Type & Rating"]
        routes[route] = routes.get(route, 0) + 1
        if not is_sponsor_route(route) or not match_key(row["Organisation Name"]):
            continue
        ratings[rating] = ratings.get(rating, 0) + 1
        e = employers.setdefault(match_key(row["Organisation Name"]), {
            "name": re.sub(r"\s+", " ", row["Organisation Name"]), "town": "", "county": "", "routes": [], "ratings": []})
        e["town"] = e["town"] or row["Town/City"]
        e["county"] = e["county"] or row["County"]
        for field, value in (("routes", route), ("ratings", rating)):
            if value not in e[field]:
                e[field].append(value)
    data = {"source": PAGE, "file": url, "checked": datetime.date.today().isoformat(),
            "count": len(employers), "employers": employers}
    save_json(OUT, data)
    return data, len(rows), routes, ratings


_INDEX = {}


def _load():
    if not _INDEX:
        data = load_json(OUT, {}) or {}
        emp = data.get("employers", {})
        shorts = {}
        for key in emp:
            shorts.setdefault(short_key(key), []).append(key)
        _INDEX["emp"] = emp
        # short keys only count when exactly one organisation has them and they are at least two words
        _INDEX["short"] = {s: ks[0] for s, ks in shorts.items() if len(ks) == 1 and len(s.split()) >= 2}
    return _INDEX


def lookup(company_name):
    """Register entry for a job-ad company name, or None."""
    idx = _load()
    names = [company_name or ""]
    no_paren = re.sub(r"\([^)]*\)", " ", names[0])
    if no_paren != names[0]:
        names.append(no_paren)
    for name in names:
        key = match_key(name)
        if not key:
            continue
        for k in (key, ALIASES.get(key), ALIASES.get(short_key(key))):
            if k and k in idx["emp"]:
                return idx["emp"][k]
        k = idx["short"].get(short_key(key)) if len(short_key(key).split()) >= 2 else None
        if k:
            return idx["emp"][k]
    return None


# (job-ad name, expected register name or None)
TESTS = [
    ("Cygnet Health", "Cygnet Health Care Ltd"),
    ("Leeds Teaching Hospitals NHS Trust", "Leeds Teaching Hospitals NHS Trust"),
    ("The Leeds Teaching Hospitals NHS Trust", "Leeds Teaching Hospitals NHS Trust"),
    ("University Hospitals Birmingham NHS Foundation Trust", "University Hospitals Birmingham NHS Foundation Trust"),
    ("University Hospitals of Leicester NHS Trust", "University Hospitals of Leicester NHS Trust"),
    ("Guy's and St Thomas' NHS Foundation Trust", "Guy's and St. Thomas' NHS Foundation Trust"),
    ("The Royal Marsden NHS Foundation Trust", "The Royal Marsden NHS Foundation Trust"),
    ("Imperial College Healthcare NHS Trust", "Imperial College Healthcare NHS Trust"),
    ("Manchester University NHS Foundation Trust", "Manchester University NHS Foundation Trust"),
    ("Royal Free London NHS Trust", "Royal Free London NHS Foundation Trust"),
    ("NHS Greater Glasgow and Clyde", "NHS Greater Glasgow and Clyde"),
    ("NHS Lothian", "NHS Lothian"),
    ("NHS Ayrshire & Arran", "NHS Ayrshire and Arran"),
    ("NHS Dumfries and Galloway", "NHS Dumfries & Galloway"),
    ("Cardiff and Vale University Health Board", "Cardiff and Vale University Health Board"),
    ("Betsi Cadwaladr University Health Board", "The Betsi Cadwaladr University Health Board"),
    ("Hywel Dda University Health Board", "Hywel Dda Health Board"),
    ("Swansea Bay University Health Board", "Swansea Bay University Local Health Board"),
    ("Belfast Health and Social Care Trust", "Belfast Health & Social Care Trust"),
    ("Northern Health and Social Care Trust", "NORTHERN HEALTH AND SOCIAL CARE TRUST"),
    ("South Eastern Health & Social Care Trust", "South Eastern Health and Social Care Trust"),
    ("HCA Healthcare UK", "HCA International Ltd"),
    ("Spire Healthcare", "Spire Healthcare Ltd"),
    ("Ramsay Health Care", "Ramsay Health Care UK"),
    ("Bupa Care Homes (CFC Homes) Ltd", "Bupa Care Services"),
    ("Nuffield Health", "Nuffield Health - Hospitals Division"),
    ("Barchester Healthcare", "BARCHESTER HEALTHCARE LIMITED"),
    ("HC-One Limited", "HC-One Limited"),
    ("Care UK", "Care UK Care Services Ltd"),
    # must not match
    ("University Hospitals Bristol and Weston NHS Foundation Trust", None),
    ("University Hospitals Birmingham", None),
    ("Leeds Hospitals NHS Trust", None),
    ("Leeds Community Healthcare NHS Trust", "Leeds Community Healthcare NHS Trust"),
    ("NHS Lothian Health Centre Ltd", None),
    ("Northern Care", None),
    ("Aspire", None),
    ("HCA", None),
    ("Care", None),
    ("Circle Health Group", None),
    ("Four Seasons Health Care", None),
    ("", None),
]


def run_tests():
    idx = _load()
    if not idx["emp"]:
        raise SystemExit("No data yet: run python3 pipeline/sponsors_uk.py first")
    bad = 0
    for alias, target in ALIASES.items():
        if target not in idx["emp"]:
            print("ALIAS TARGET MISSING:", alias, "->", target)
            bad += 1
    for ad, want in TESTS:
        got = lookup(ad)
        got = got["name"] if got else None
        ok = (got == want) if want is None else bool(got) and match_key(got) == match_key(want)
        bad += not ok
        print("%-5s %-62s -> %s" % ("ok" if ok else "FAIL", ad[:62], got or "(no match)"))
    print("%d checks, %d failed" % (len(TESTS) + len(ALIASES), bad))
    return bad


def main():
    if "--test" in sys.argv:
        sys.exit(1 if run_tests() else 0)
    data, nrows, routes, ratings = build()
    print("CSV:", data["file"])
    print("rows: %d, organisations kept: %d -> %s" % (nrows, data["count"], OUT))
    print("routes (kept: Skilled Worker / Health and Care):")
    for r, n in sorted(routes.items(), key=lambda kv: -kv[1]):
        print("  %-60s %7d %s" % (r, n, "KEPT" if is_sponsor_route(r) else "dropped"))
    print("ratings among kept rows:")
    for r, n in sorted(ratings.items(), key=lambda kv: -kv[1]):
        print("  %-45s %7d" % (r, n))


if __name__ == "__main__":
    main()
