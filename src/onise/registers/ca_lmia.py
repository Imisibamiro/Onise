"""Canadian employers approved to hire foreign workers (positive LMIA), from ESDC open data.

Source: "Temporary Foreign Worker Program (TFWP): Positive LMIA Employers List", quarterly XLSX,
https://open.canada.ca/data/en/dataset/90fed587-1364-4f33-a9ee-208181dc0b97 (Open Government Licence - Canada).
The CKAN API lists the files; the 4 newest English quarters are downloaded (cached in pipeline/cache/ca/)
and merged into data/ca/sponsors.json, with nursing positions counted by NOC 2021 code.

Usage:
    python3 pipeline/sponsors_ca.py          build data/ca/sponsors.json and print a summary
    python3 pipeline/sponsors_ca.py --test   run the name-matching checks
In code: lookup("Fraser Health Authority", "BC") -> entry or None
"""
import datetime
import json
import re
import sys
import time
import unicodedata
import urllib.request

from onise.common import STATES, find_state, norm_name  # noqa: F401
from onise.paths import CACHE, CONFIG, DATA, load_json, save_json  # noqa: F401
from onise.sources.web import UA, http  # noqa: F401

DATASET = "https://open.canada.ca/data/en/dataset/90fed587-1364-4f33-a9ee-208181dc0b97"
API = "https://open.canada.ca/data/api/3/action/package_show?id=90fed587-1364-4f33-a9ee-208181dc0b97"
CACHE = CACHE / "ca"
OUT = DATA / "ca" / "sponsors.json"
QUARTERS = 4
NURSING = {"31300", "31301", "31302", "32101", "33102"}  # NOC 2021: nurse managers, RN, NP, LPN, nurse aides

PROVINCES = {
    "ALBERTA": "AB", "BRITISH COLUMBIA": "BC", "MANITOBA": "MB", "NEW BRUNSWICK": "NB",
    "NEWFOUNDLAND AND LABRADOR": "NL", "NORTHWEST TERRITORIES": "NT", "NOVA SCOTIA": "NS", "NUNAVUT": "NU",
    "ONTARIO": "ON", "PRINCE EDWARD ISLAND": "PE", "QUEBEC": "QC", "SASKATCHEWAN": "SK", "YUKON": "YT",
}


# ---------- download ----------

def find_files():
    """[(quarter, url)] for the newest English XLSX quarters, from the CKAN resource list."""
    found = {}
    for r in load_resources():
        q = re.match(r"(\d{4}Q\d)", r.get("name") or "")
        if q and (r.get("format") or "").upper() == "XLSX" and "en" in (r.get("language") or ["en"]):
            found[q.group(1)] = r["url"]
    return sorted(found.items(), reverse=True)[:QUARTERS]


def load_resources():
    return json.loads(http(API, timeout=60))["result"]["resources"]


def download(quarter, url):
    """Cached path of one quarterly workbook (published quarters never change)."""
    path = CACHE / (url.rsplit("/", 1)[-1])
    if path.exists() and path.stat().st_size > 10000:
        return path
    CACHE.mkdir(parents=True, exist_ok=True)
    print(f"downloading {quarter}: {url}")
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=120) as r:
        path.write_bytes(r.read())
    time.sleep(2)
    return path


# ---------- read ----------

def read_rows(path):
    """(header names, data rows) of the first sheet, finding the header row below any title rows."""
    from openpyxl import load_workbook
    ws = load_workbook(path, read_only=True, data_only=True).worksheets[0]
    rows = [[("" if c is None else str(c).strip()) for c in row] for row in ws.iter_rows(values_only=True)]
    for i, row in enumerate(rows[:30]):
        text = " ".join(row).lower()
        if "employer" in text and "province" in text and "occupation" in text:
            return row, [r for r in rows[i + 1:] if any(r)]
    raise ValueError(f"no header row found in {path.name}")


def col(header, *words):
    """Index of the first column whose name contains all the words (case-insensitive)."""
    for i, h in enumerate(header):
        if all(w in h.lower() for w in words):
            return i
    raise KeyError(f"{words} not in {header}")


def to_int(v):
    try:
        return int(float(str(v).replace(",", "")))
    except ValueError:
        return 0


# ---------- matching ----------

_OA = r"\b(?:O/A|OPERATING AS|D\.?B\.?A\.?|DOING BUSINESS AS|FAISANT AFFAIRE SOUS|CARRYING ON BUSINESS AS)\b"
_DIVISION = r"\(\s*(?:a\s+)?(?:division|divison|div\.?)\b[^)]*\)"  # "Villa Care Centre (Division of Jarlette Ltd.)"
_DROP = (r"\b(INC|INCORPORATED|INCORPOREE|LTD|LTEE|LIMITED|LIMITEE|CORP|CORPORATION|CO|COMPANY|LP|LLP|ULC|THE|"
         r"SOCIETE|SOCIETY|AUTHORITY|ENR|LA|LE|LES|L|D|DE|DU|DES|AND|ET|OF)\b")
# Quebec health bodies appear both spelled out and as acronyms, and the data has typos ("service sociaux")
_QC = [(r"CENTRE INTEGRE UNIVERSITAIRE DE SANTE ET (?:DE )?SERVICES? SOCIAUX", "CIUSSS"),
       (r"CENTRE INTEGRE DE SANTE ET (?:DE )?SERVICES? SOCIAUX", "CISSS")]


def match_key(name):
    """Strict comparison key for the legal name: no accents, punctuation, legal suffixes, articles or o/a tail."""
    s = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode()
    s = re.split(_OA, re.sub(_DIVISION, " ", s, flags=re.I), flags=re.I)[0]
    s = norm_name(re.sub(r"(?<=\w)['’](?=\w)", " ", s))
    for pat, rep in _QC:
        s = re.sub(pat, rep, s)
    return re.sub(r"\s+", " ", re.sub(_DROP, " ", s)).strip()


def alt_names(name):
    """Operating names after o/a or dba: 'A Ltd. o/a B' gives ['B']."""
    return [p.strip(" ()") for p in re.split(_OA, name or "", flags=re.I)[1:]]


def usable(key):
    """Keys too short, or only digits (numbered companies), are never matched."""
    return len(key) >= 6 and not key.replace(" ", "").isdigit()


# ---------- build ----------

def province_code(prov, address):
    """Two-letter code from the Province column, or from the address ('Paradise, NL A1L 3B3') for head offices abroad."""
    code = PROVINCES.get(prov.strip().upper())
    if code:
        return code
    m = re.search(r",\s*([A-Z]{2})\s+[A-Z]\d[A-Z]", address or "")
    return m.group(1) if m and m.group(1) in PROVINCES.values() else ""


def build():
    files, quarters, employers = [], [], {}
    for quarter, url in find_files():
        path = download(quarter, url)
        header, rows = read_rows(path)
        c = dict(prov=col(header, "province"), stream=col(header, "stream"), name=col(header, "employer"),
                 addr=col(header, "address"), occ=col(header, "occupation"), pos=col(header, "approved", "positions"))
        used = 0
        for r in rows:
            name = r[c["name"]].strip()
            prov = province_code(r[c["prov"]], r[c["addr"]])
            if not name or (not prov and "outside of canada" not in r[c["prov"]].lower()):
                continue  # footnotes under the table
            used += 1
            pos = to_int(r[c["pos"]])
            e = employers.setdefault(match_key(name), {"names": {}, "provs": {}, "nursing": {}, "positions": 0,
                                                       "quarters": set(), "streams": set(), "aka": set()})
            e["names"][name] = e["names"].get(name, 0) + pos
            if prov:
                e["provs"][prov] = e["provs"].get(prov, 0) + pos
            e["positions"] += pos
            e["quarters"].add(quarter)
            e["streams"].add(r[c["stream"]].strip())
            e["aka"].update(alt_names(name))
            code = r[c["occ"]].split("-")[0].strip()
            if code in NURSING:
                e["nursing"][code] = e["nursing"].get(code, 0) + pos
        print(f"{quarter}: {path.name}: columns {header}; {len(rows)} data rows, {used} employer rows")
        files.append(url)
        quarters.append(quarter)
    out = {}
    for key, e in employers.items():
        provs = sorted(e["provs"], key=lambda p: -e["provs"][p])
        out[key] = {"name": max(e["names"], key=e["names"].get), "province": provs[0] if provs else "", "provinces": provs,
                    "nursing": dict(sorted(e["nursing"].items())), "positions": e["positions"],
                    "quarters": sorted(e["quarters"]), "streams": sorted(e["streams"])}
        if e["aka"]:
            out[key]["aka"] = sorted(e["aka"])
    return {"source": DATASET, "files": files, "quarters": sorted(quarters, reverse=True),
            "checked": datetime.date.today().isoformat(), "employers": out}


# ---------- lookup ----------

# Well-known short or English names -> the LMIA spelling; each pair was confirmed in the 2025Q3-2026Q2 files
ALIASES = {
    "CHUM": "Centre hospitalier de l'Université de Montréal",
    "McGill University Health Centre": "Centre universitaire de santé McGill",
    "MUHC": "Centre universitaire de santé McGill",
    # checked by hand on 2026-12-05: the name job ads use -> the same organisation's name on the LMIA list
    "ParaMed (Extendicare2023)": "ParaMed Inc.",
    "Vitalité Health Network": "Réseau de santé Vitalité",
    "NL Health Services": "Newfoundland and Labrador Health Services",
}

_index = {}


def load_index(path=OUT):
    """{match key: employer key}. A key claimed by two different employers is dropped: no match beats a wrong match."""
    employers = (load_json(path, {}) or {}).get("employers", {})
    idx, bad = {}, set()
    for ekey, e in employers.items():
        for k in {match_key(n) for n in [e["name"]] + e.get("aka", [])}:
            if not usable(k):
                continue
            if idx.get(k, ekey) != ekey:
                bad.add(k)
            idx[k] = ekey
    for k in bad:
        del idx[k]
    for alias, target in ALIASES.items():
        if match_key(target) in employers:
            idx[match_key(alias)] = match_key(target)
    _index.update(data=employers, idx=idx)


def lookup(company_name, province=None):
    """The sponsor entry for a job-ad employer name (and the province, if given, must be one it was approved in), or None."""
    if not _index:
        load_index()
    ekey = _index["idx"].get(match_key(company_name))
    e = _index["data"].get(ekey) if ekey else None
    if e and province and e["provinces"] and province.upper() not in e["provinces"]:
        return None
    return e


# ---------- command line ----------

def summary(data):
    emps = data["employers"]
    nurse = [e for e in emps.values() if e["nursing"]]
    print(f"\n{len(emps)} employers, {len(nurse)} with nursing codes ({', '.join(sorted(NURSING))}); wrote {OUT}")
    print("top 30 by nursing positions:")
    for e in sorted(nurse, key=lambda e: -sum(e["nursing"].values()))[:30]:
        print(f"  {sum(e['nursing'].values()):4d}  {e['name'][:60]:60s} {','.join(e['provinces'])} {e['nursing']} {len(e['quarters'])}q")


# (job-ad name, province, text the matched LMIA name must contain, or None for "must not match")
TESTS = [
    ("Nova Scotia Health", "NS", "Nova Scotia Health Authority"),
    ("Horizon Health Network", "NB", "Horizon Health Network"),
    ("Alberta Health Services", "AB", "Alberta Health Services"),
    ("Saskatchewan Health Authority", "SK", "Saskatchewan Health Authority"),
    ("CIUSSS du Nord-de-l'Île-de-Montréal", "QC", "CIUSSS du Nord de l'Île de Montréal"),
    ("Centre intégré de santé et de services sociaux de Laval", "QC", "CISSS de Laval"),
    ("CISSS de la Montérégie-Ouest", "QC", "Montérégie-Ouest"),
    ("CIUSSS de la Capitale-Nationale", "QC", "Capitale-Nationale"),
    ("CHUM", "QC", "Centre hospitalier de l'Université de Montréal"),
    ("McGill University Health Centre", "QC", "Centre universitaire de santé McGill"),
    ("CHU Sainte-Justine", "QC", "CHU Sainte-Justine"),
    ("PeopleCare Communities Inc.", "ON", "PeopleCare Communities"),
    ("Schlegel Villages", "ON", "Schlegel Villages"),
    ("Extendicare (Canada) Inc", "ON", "EXTENDICARE"),
    ("Caressant Care Nursing & Retirement Homes Ltd", "ON", "Caressant Care"),
    ("Maplewood Nursing Homes", "ON", "Maplewood Nursing Homes"),
    ("Temiskaming Lodge", "ON", "Temiskaming Lodge"),
    ("Windsor Regional Hospital", "ON", "Windsor Regional Hospital"),
    ("Hospital for Sick Children", "ON", "Hospital for Sick Children"),
    ("Scarborough Health Network", "ON", "Scarborough Health Network"),
    ("University Health Network", "ON", "University Health Network"),
    ("Qualicum Manor Ltd.", "BC", "Qualicum Manor"),
    ("Yarrow Limited Partnership", "BC", "YARROW"),
    ("Aster Joint Venture Limited Partnership", "AB", "Aster Joint Venture"),
    ("Manitoulin Centennial Manor Home for the Aged", None, "Manitoulin Centennial Manor"),
    # must not match: not in the data, a similar but different body, wrong province, or generic
    ("Fraser Health Authority", "BC", None),
    ("Interior Health", "BC", None),
    ("Island Health", "BC", None),
    ("CIUSSS de la Mauricie", "QC", None),            # the data has CIUSSS de la Mauricie-et-du-Centre-du-Québec
    ("CIUSSS de l'Estrie", "QC", None),               # the data has an Estrie body with a longer, different name
    ("Qualicum Beach Care Home", "BC", None),         # two different Qualicum employers exist
    ("Maplewood Care Centre", "ON", None),
    ("Villa Care Centre", "BC", None),                # exists, but only in Ontario
    ("Schlegel Villages", "AB", None),
    ("Chartwell Retirement Residences", "ON", None),  # only Chartwell Master Care LP / Chartwell Manoir exist
    ("Sunnybrook Health Sciences Centre", "ON", None),
    ("Health Services", None, None),
    ("Hospital", "ON", None),
]


def run_tests():
    load_index()
    bad = 0
    for name, prov, want in TESTS:
        e = lookup(name, prov)
        got = e["name"] if e else None
        ok = got is None if want is None else got is not None and want.lower() in got.lower()
        bad += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {name!r:58} {prov or '--'} -> {got}")
    print(f"{len(TESTS) - bad}/{len(TESTS)} passed")
    return bad


if __name__ == "__main__":
    if "--test" in sys.argv:
        sys.exit(1 if run_tests() else 0)
    result = build()
    save_json(OUT, result)
    summary(result)

