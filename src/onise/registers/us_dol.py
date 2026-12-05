"""Build data/sponsors.json: which US employers sponsor visas, and for which job codes.

Sources
  1. Department of Labor disclosure files (H-1B "LCA" and green card "PERM"), downloaded from
     https://www.dol.gov/agencies/eta/foreign-labor/performance
     The two newest files of each type cover roughly the last 12 months. Downloads use the client's
     default identification (the DOL firewall rejects browser-like and custom User-Agents), one
     request per second, and are skipped when a complete copy is already in pipeline/dol/.
  2. USCIS H-1B Employer Data Hub CSVs (approvals and denials per employer), downloaded automatically.
  3. The DOL prevailing wage ("PW") disclosure file. Nurse green cards skip PERM (nurses are on Schedule A),
     so they never show in the PERM file, but every one still starts with a prevailing wage request.
     PERM-class requests for registered nurses (SOC 29-1141) are counted per employer as "gc_rn".
     For the site's other job codes it also counts PERM-class requests ("gc_soc") and H-1B-class requests
     ("pwh_soc") per code, so roles missing from the H-1B and PERM files still get evidence.

Run:  pip install -r pipeline/requirements.txt && python3 pipeline/build_sponsors.py [--no-download]
      python3 pipeline/build_sponsors.py --merge-pw [--no-download]
          only (re)counts wage requests (nurse green cards and the other job codes) and merges them into the existing data/sponsors.json
"""
import csv
import io
import re
import statistics
import sys
import time
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone

from onise.common import STATES, find_state, norm_name  # noqa: F401
from onise.paths import CACHE, CONFIG, DATA, load_json, save_json  # noqa: F401
from onise.sources.web import UA, http  # noqa: F401

STATE_CODES = {v.upper(): k for k, v in STATES.items()}

USCIS_YEARS = [2021, 2022, 2023, 2024, 2025]
USCIS_URL = "https://www.uscis.gov/sites/default/files/document/data/h1b_datahubexport-{}.csv"
# USCIS only gives 2-digit industry codes: healthcare, education, professional/scientific services
KEEP_NAICS = {"62", "61", "54"}


def role_socs():
    roles = load_json(CONFIG / "roles.json")["roles"]
    return {soc for r in roles if r.get("include", True) for soc in r["soc"]}


def new_employer(name):
    return {"name": name, "h1b": 0, "h1b_soc": defaultdict(int), "perm": 0, "perm_soc": defaultdict(int),
            "wages": [], "last": "", "uscis_ok": 0, "uscis_denied": 0, "gc_rn": 0,
            "gc_soc": defaultdict(int), "pwh_soc": defaultdict(int), "states": defaultdict(int)}


def add_state(e, raw):
    """Count the state on the employer's own address in a filing (where it files from, not where the job is)."""
    st = str(raw or "").strip().upper()
    st = st if st in STATES else STATE_CODES.get(st, "")
    if st:
        e["states"][st] += 1


def top_states(e):
    """The states an employer files from, most filings first (at most five), e.g. {"MI": 20, "ND": 1}."""
    return dict(sorted(e.get("states", {}).items(), key=lambda kv: -kv[1])[:5])


def pick(cols, *needles):
    """Find a column whose name contains all needles (DOL renames columns between years)."""
    for c in cols:
        u = str(c).upper()
        if all(n in u for n in needles):
            return c
    return None


def annual(wage, unit):
    try:
        w = float(str(wage).replace("$", "").replace(",", "").split("-")[0])
    except ValueError:
        return None
    mult = {"HOUR": 2080, "WEEK": 52, "BI-WEEKLY": 26, "MONTH": 12}.get(str(unit).upper(), 1)
    return w * mult


DOL_INDEX = "https://www.dol.gov/agencies/eta/foreign-labor/performance"
FILES_PER_TYPE = {"LCA": 2, "PERM": 2, "PW": 1}
RN_SOC = "29-1141"
# Aides, practical nurses and dialysis techs: their sponsors are small nursing homes and home care agencies
# with no job boards we can read, so the site lists the employers themselves (data/support_sponsors.json)
SUPPORT_SOCS = {"31-1131": "Nursing assistant", "31-1121": "Home health aide", "31-1122": "Personal care aide",
                "29-2061": "Practical nurse (LPN)", "29-2099": "Dialysis or patient care tech"}
SUPPORT = {}


def plain_get(url, **kw):
    """Request with Python's default User-Agent; see the note at the top of this file."""
    return urllib.request.urlopen(urllib.request.Request(url, **kw), timeout=120)


def download_dol(kinds=("LCA", "PERM", "PW")):
    dest = CACHE / "dol"
    dest.mkdir(parents=True, exist_ok=True)
    html = plain_get(DOL_INDEX).read().decode("utf-8", "replace")
    links = set(re.findall(r'href="([^"]*(?:LCA|PERM|PW)_Disclosure_Data_FY(\d{4})_Q(\d)\.xlsx)"', html))
    newest = lambda kind: sorted((l for l in links if f"/{kind}_" in l[0] or l[0].startswith(kind)),
                                 key=lambda l: (l[1], l[2]), reverse=True)[:FILES_PER_TYPE[kind]]
    for kind in kinds:
        for href, _fy, _q in newest(kind):
            url = href if href.startswith("http") else "https://www.dol.gov" + href
            url = url.replace("gov//", "gov/")
            target = dest / url.rsplit("/", 1)[1]
            time.sleep(1)
            size = int(plain_get(url, method="HEAD").headers.get("Content-Length", 0))
            if target.exists() and target.stat().st_size == size:
                print(f"{target.name}: already downloaded")
                continue
            print(f"Downloading {target.name} ({size / 1e6:.0f} MB) ...", flush=True)
            tmp = target.with_suffix(".part")
            with plain_get(url) as r, open(tmp, "wb") as f:
                while chunk := r.read(1 << 20):
                    f.write(chunk)
            if tmp.stat().st_size != size:
                tmp.unlink()
                raise RuntimeError(f"{target.name}: incomplete download")
            tmp.rename(target)
    # Older files no longer among the newest would double-count if left behind
    keep = {u.rsplit("/", 1)[1] for kind in kinds for u, *_ in newest(kind)}
    for old in dest.glob("*.xlsx"):
        kind = old.name.split("_", 1)[0].upper()
        if kind in kinds and old.name not in keep:
            old.unlink()


def read_pw(employers, socs=()):
    """Count PERM-class prevailing wage requests for registered nurses: the first step of a nurse green card.
    For the other job codes in `socs`, count PERM-class (gc_soc) and H-1B-class (pwh_soc) requests per code."""
    socs = set(socs) - {RN_SOC}
    files = sorted((CACHE / "dol").glob("PW_*.xlsx"))
    if not files:
        print("No PW file in pipeline/dol/ - skipping nurse green card requests.")
        return
    from openpyxl import load_workbook

    for f in files:
        print(f"Reading {f.name} ...", flush=True)
        rows = load_workbook(f, read_only=True).worksheets[0].iter_rows(values_only=True)
        cols = [str(c or "") for c in next(rows)]
        idx = {c: i for i, c in enumerate(cols)}
        c_status = pick(cols, "CASE_STATUS")
        c_name = pick(cols, "EMPLOYER_LEGAL_BUSINESS_NAME") or pick(cols, "EMPLOYER", "NAME")
        c_soc = pick(cols, "PWD_SOC_CODE") or pick(cols, "SOC_CODE")
        c_visa = pick(cols, "VISA_CLASS")
        c_date = pick(cols, "DETERMINATION_DATE") or pick(cols, "DETERMINATION", "DATE")
        c_dba = pick(cols, "TRADE_NAME_DBA")
        c_phone = pick(cols, "EMPLOYER_PHONE")
        c_city, c_st = pick(cols, "PRIMARY_WORKSITE_CITY"), pick(cols, "PRIMARY_WORKSITE_STATE")
        c_emp_st = pick(cols, "EMPLOYER_STATE")
        if not (c_name and c_soc and c_visa):
            print(f"  Unrecognised columns in {f.name}, skipped")
            continue
        get = lambda row, c: row[idx[c]] if c else None
        n, other, statuses = 0, 0, defaultdict(int)
        for row in rows:
            soc, visa = str(get(row, c_soc) or "")[:7], str(get(row, c_visa) or "").upper()
            field = ("gc_rn" if soc == RN_SOC else "gc_soc") if "PERM" in visa else "pwh_soc" if "H-1B" in visa else None
            if not field or (soc != RN_SOC and soc not in socs) or (soc == RN_SOC and field != "gc_rn"):
                continue
            status = str(get(row, c_status) or "").upper()
            statuses[status] += 1
            if "WITHDRAW" in status or "DENIED" in status:
                continue
            name = str(get(row, c_name) or "").strip()
            key = norm_name(name)
            if not key:
                continue
            e = employers.setdefault(key, new_employer(name))
            add_state(e, get(row, c_emp_st))
            if field == "gc_rn":
                e["gc_rn"] += 1
                n += 1
            else:
                e[field][soc] += 1
                other += 1
                if field == "gc_soc" and soc in SUPPORT_SOCS:
                    sup = SUPPORT.setdefault(key, {"name": name, "dba": "", "places": defaultdict(int), "jobs": defaultdict(int), "last": ""})
                    sup["dba"] = sup["dba"] or str(get(row, c_dba) or "").strip()
                    sup["phone"] = sup.get("phone") or us_phone(get(row, c_phone))
                    st = str(get(row, c_st) or "").strip().upper()
                    place = (str(get(row, c_city) or "").strip().title(), st if st in STATES else STATE_CODES.get(st, ""))
                    if place[1]:
                        sup["places"][place] += 1
                    sup["jobs"][SUPPORT_SOCS[soc]] += 1
                    sup["last"] = max(sup["last"], str(get(row, c_date) or "")[:7])
            d = get(row, c_date)
            if d is not None:
                e["last"] = max(e["last"], str(d)[:7])
        print(f"  {n:,} nurse green card wage requests, {other:,} for other job codes; statuses: {dict(statuses)}")


PW_FIELDS = ("gc_rn", "gc_soc", "pwh_soc")


def us_phone(raw):
    """The employer's main business line as (555) 123-4567, or "" when it isn't a 10-digit US number."""
    digits = re.sub(r"\D", "", str(raw or ""))
    digits = digits[1:] if len(digits) == 11 and digits.startswith("1") else digits
    return f"({digits[:3]}) {digits[3:6]}-{digits[6:]}" if len(digits) == 10 else ""


def save_support():
    """Employers that started green cards for aides and practical nurses, most requests first."""
    out = []
    for e in SUPPORT.values():
        places = sorted(e["places"], key=lambda p: -e["places"][p])
        dba = e["dba"] if e["dba"] and e["dba"].upper() not in ("N/A", "NA", "NONE", e["name"].upper()) else ""
        out.append({"name": e["name"], "dba": dba, "city": places[0][0] if places else "", "state": places[0][1] if places else "",
                    "jobs": dict(sorted(e["jobs"].items(), key=lambda kv: -kv[1])), "total": sum(e["jobs"].values()), "last": e["last"]})
    out.sort(key=lambda e: (-e["total"], e["name"]))
    save_json(DATA / "support_sponsors.json", {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                               "source": DOL_INDEX, "employers": out})
    print(f"Wrote {len(out)} aide and practical nurse sponsors to data/support_sponsors.json")
    # Members only: build.sh doesn't publish this file. Company lines only, never the contact person's details.
    phones = {e["name"]: e["phone"] for e in SUPPORT.values() if e.get("phone")}
    save_json(DATA / "support_phones.json", {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                             "phones": phones})
    print(f"Wrote {len(phones)} company phone numbers to data/support_phones.json (members only, not published)")


def pw_fields(e):
    """The wage request counts worth keeping (empty ones are left out to keep the file small)."""
    return {k: (dict(e[k]) if k != "gc_rn" else e[k]) for k in PW_FIELDS if e.get(k)}


def merge_pw():
    """Recount nurse green card requests and merge them into the existing data/sponsors.json."""
    data = load_json(DATA / "sponsors.json") or {"employers": {}}
    out = data["employers"]
    for e in out.values():
        for k in PW_FIELDS:
            e.pop(k, None)
    found = {}
    read_pw(found, role_socs())
    added = 0
    for key, e in found.items():
        if key not in out:
            out[key] = {"name": e["name"], "h1b": 0, "h1b_soc": {}, "perm": 0, "perm_soc": {}, "approval": None,
                        "median_pay": None, "last": ""}
            added += 1
        out[key].update(pw_fields(e))
        if e["states"]:
            merged = defaultdict(int, out[key].get("states") or {})
            for st, n in e["states"].items():
                merged[st] = max(merged[st], n)   # a recount replaces, never adds to, what is there
            out[key]["states"] = top_states({"states": merged})
        out[key]["last"] = max(out[key].get("last", ""), e["last"])
    save_support()
    data["gc_rn_from"] = sorted(p.name for p in (CACHE / "dol").glob("PW_*.xlsx"))
    save_json(DATA / "sponsors.json", data)
    print(f"Wage requests for {len(found)} employers ({added} new to the file)")


def read_dol(employers, socs):
    files = sorted(f for f in (CACHE / "dol").glob("*.xlsx") if not f.name.upper().startswith("PW_"))
    if not files:
        print("No DOL files in pipeline/dol/ - skipping job-code evidence.")
        return
    from openpyxl import load_workbook

    for f in files:
        kind = "perm" if "PERM" in f.name.upper() else "h1b"
        print(f"Reading {f.name} ...", flush=True)
        ws = load_workbook(f, read_only=True).worksheets[0]
        rows = ws.iter_rows(values_only=True)
        cols = [str(c or "") for c in next(rows)]
        idx = {c: i for i, c in enumerate(cols)}
        c_status = pick(cols, "CASE_STATUS")
        c_name = pick(cols, "EMPLOYER_NAME") or pick(cols, "EMP_BUSINESS_NAME") or pick(cols, "EMPLOYER", "NAME")
        c_soc = pick(cols, "SOC_CODE") or pick(cols, "SOC", "CODE")
        c_date = pick(cols, "DECISION_DATE")
        c_wage = pick(cols, "WAGE_RATE_OF_PAY_FROM") or pick(cols, "WAGE", "FROM")
        c_unit = pick(cols, "WAGE_UNIT")
        c_visa = pick(cols, "VISA_CLASS")
        c_emp_st = pick(cols, "EMPLOYER_STATE") or pick(cols, "EMP_STATE")
        if not (c_status and c_name and c_soc):
            print(f"  Unrecognised columns in {f.name}, skipped")
            continue
        get = lambda row, c: row[idx[c]] if c else None
        n = 0
        for row in rows:
            if not str(get(row, c_status) or "").upper().startswith("CERTIFIED"):
                continue
            if kind == "h1b" and c_visa and "H-1B" not in str(get(row, c_visa)).upper():
                continue
            name = str(get(row, c_name) or "").strip()
            key = norm_name(name)
            if not key:
                continue
            soc = str(get(row, c_soc) or "")[:7]
            e = employers.setdefault(key, new_employer(name))
            add_state(e, get(row, c_emp_st))
            e[kind] += 1
            n += 1
            if soc in socs:
                e[kind + "_soc"][soc] += 1
            d = get(row, c_date)
            if d is not None:
                e["last"] = max(e["last"], str(d)[:7])
            if kind == "h1b" and soc in socs and c_wage:
                w = annual(get(row, c_wage), get(row, c_unit) if c_unit else "YEAR")
                if w and 20000 < w < 1000000:
                    e["wages"].append(w)
        print(f"  {n:,} certified filings")


def read_uscis(employers):
    for year in USCIS_YEARS:
        try:
            text = http(USCIS_URL.format(year), timeout=120)
        except Exception as err:
            print(f"USCIS {year}: not available ({err.__class__.__name__})")
            continue
        n = 0
        for row in csv.DictReader(io.StringIO(text)):
            if str(row.get("NAICS", "")).strip()[:2] not in KEEP_NAICS:
                continue
            key = norm_name(row.get("Employer"))
            if not key:
                continue
            e = employers.setdefault(key, new_employer(row["Employer"].strip()))
            num = lambda k: int(re.sub(r"\D", "", row.get(k) or "0") or 0)
            e["uscis_ok"] += num("Initial Approval") + num("Continuing Approval")
            e["uscis_denied"] += num("Initial Denial") + num("Continuing Denial")
            e["last"] = max(e["last"], str(year))
            n += 1
        print(f"USCIS {year}: {n} healthcare, education and research employers")


def main():
    if "--merge-pw" in sys.argv:
        if "--no-download" not in sys.argv:
            download_dol(("PW",))
        return merge_pw()
    socs = role_socs()
    employers = {}
    if "--no-download" not in sys.argv:
        download_dol()
    read_dol(employers, socs)
    read_pw(employers, socs)
    save_support()
    read_uscis(employers)

    out = {}
    for key, e in employers.items():
        relevant = sum(e["h1b_soc"].values()) + sum(e["perm_soc"].values()) + e["gc_rn"] + \
            sum(e["gc_soc"].values()) + sum(e["pwh_soc"].values())
        if not relevant and e["uscis_ok"] < 5:
            continue  # keep the file small: only employers with real evidence
        decided = e["uscis_ok"] + e["uscis_denied"]
        out[key] = {
            "name": e["name"],
            "h1b": e["h1b"],
            "h1b_soc": dict(e["h1b_soc"]),
            "perm": e["perm"],
            "perm_soc": dict(e["perm_soc"]),
            "approval": round(100 * e["uscis_ok"] / decided) if decided else None,
            "median_pay": round(statistics.median(e["wages"])) if e["wages"] else None,
            "last": e["last"],
            **pw_fields(e),
            **({"states": top_states(e)} if e["states"] else {}),
        }
    save_json(DATA / "sponsors.json", {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                       "employers": out})
    print(f"Wrote {len(out)} employers to data/sponsors.json")


if __name__ == "__main__":
    sys.exit(main())
