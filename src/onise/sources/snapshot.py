"""Open job data: a free daily copy of the job postings on employers' own hiring systems (Workday, iCIMS, Oracle,
SuccessFactors, SmartRecruiters and dozens more), published by Stapply as public-domain data (CC0 1.0).

Each posting in the copy is the employer's own ad, read from its hiring system on the day given (fetched_at), so it
counts as the employer's posting seen open that day ("via": "snapshot", with its own open-check limit in the policy).
Nothing else changes: the title must be one of our roles, the employer is matched on the country's public records,
the brain decides on the evidence, and the gate checks everything before anything is published.

  - Workday: Workday turns automated readers away after a few hundred requests a day, so a Workday board we read
    ourselves takes its list and ads from the copy when the copy has it; the board is then not read that day.
  - Employers we don't read ourselves come in as one more source, like a national board (NHS Jobs, Job Bank): each
    posting is matched on its own employer. Names in the copy are the hiring system's labels ("Emqk", "Svha"), so
    a name is matched on the records only exactly, and a one-word name only through config/snapshot_employers.json
    (names a person checked), never on a guess.
  - The US copy holds about a quarter of a million postings with one of our titles. The ad texts are fetched only
    for employers on the public records and for ads that mention sponsorship or visas, so a run reads tens of
    megabytes, not gigabytes. The day's rows are kept in the cache and read again only when a new copy is out.

Data: https://storage.stapply.ai/jobs/v1/all.parquet (manifest.json gives the day it was made). Read with DuckDB
over the network: only the columns and rows asked for are downloaded.
"""
from __future__ import annotations

import gzip
import json
import re
import urllib.parse
import urllib.request
from datetime import date, datetime

from onise.common import norm_name
from onise.identity import posting_key, workday_key
from onise.paths import CACHE, CONFIG, load_json
from onise.sources.web import clean_desc

ALL = "https://storage.stapply.ai/jobs/v1/all.parquet"
MANIFEST = "https://storage.stapply.ai/jobs/v1/manifest.json"
BOARD = "Open job data"
ISO = {"us": "US", "uk": "GB", "ca": "CA", "au": "AU"}
COLS = ["url", "title", "company", "ats_type", "location", "region", "posted_at", "fetched_at", "application_deadline",
        "employment_type"]
SPONSOR_WORDS = r"sponsor|visa|h-?1b|green card|eb-?3|immigra|work permit|lmia|skilled worker|subclass 482"
NOT_AN_EMPLOYER = re.compile(r"sandbox|\btest\b|\bdemo\b", re.I)   # hiring-system test feeds ("joveo dev sandbox")
FRESH_DAYS = 3   # a copy older than this is not used to stand in for reading a Workday board


def made(url=MANIFEST) -> str:
    """The day and time the latest copy was made ("" when the manifest can't be read)."""
    try:
        return json.loads(urllib.request.urlopen(url, timeout=60).read()).get("generated_at", "") or ""
    except Exception:
        return ""


def connect():
    import duckdb
    con = duckdb.connect()
    con.execute("SET enable_progress_bar = false")
    con.execute("INSTALL httpfs; LOAD httpfs;")
    return con


def title_pattern() -> str:
    """Titles worth a look: any word or phrase one of our roles is known by (the role check decides afterwards)."""
    roles = json.loads((CONFIG / "roles.json").read_text())["roles"]
    words = {t for r in roles if r.get("include", True) for t in r["us"]} | {"nurse", "nursing", "midwife", "carer"}
    return "(^|[^a-z])(" + "|".join(re.escape(w) for w in sorted(words, key=len, reverse=True)) + ")([^a-z]|$)"


def _sql(s: str) -> str:
    return s.replace("'", "''")


def _iso(v) -> str:
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    return str(v or "")


def rows(cc: str, wanted=None, boards=(), con=None, source: str = ALL, generated: str | None = None) -> tuple[list[dict], str]:
    """The copy's postings for the country whose title names one of our roles, with their ad text, and the day the
    copy was made. `wanted(company)` says which US employers' texts to fetch (those on the public records); ads that
    mention sponsorship, and postings on our own boards (`boards`: link beginnings), are always fetched. Kept in the
    cache for the day's copy."""
    generated = made() if generated is None else generated
    cache = CACHE / "snapshot" / f"{cc}.json.gz"
    if generated and cache.exists():
        with gzip.open(cache, "rt", encoding="utf-8") as f:
            saved = json.load(f)
        if saved.get("generated_at") == generated:
            return saved["rows"], generated
    con = con or connect()
    where = (f"country_iso = '{ISO[cc]}' AND NOT coalesce(is_stale, false) "
             f"AND regexp_matches(lower(title), '{_sql(title_pattern())}')")
    if cc == "us" and wanted is not None:
        names = sorted({c for (c,) in con.execute(f"SELECT DISTINCT company FROM '{source}' WHERE {where}").fetchall()
                        if c and wanted(c)})
        con.execute("CREATE OR REPLACE TEMP TABLE wanted AS SELECT unnest(?::VARCHAR[]) AS company", [names])
        ours = "".join(f" OR url LIKE '{_sql(b)}%'" for b in boards)
        where += (f" AND (company IN (SELECT company FROM wanted){ours} "
                  f"OR regexp_matches(lower(description), '{SPONSOR_WORDS}'))")
    found = con.execute(f"SELECT {', '.join(COLS)}, description FROM '{source}' WHERE {where}").fetchall()
    out = [{k: _iso(v) if k in ("posted_at", "fetched_at", "application_deadline") else (v or "")
            for k, v in zip(COLS + ["description"], r, strict=True)} for r in found]
    cache.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(cache, "wt", encoding="utf-8") as f:
        json.dump({"generated_at": generated, "rows": out}, f)
    return out, generated


def fresh(generated: str, today: date | None = None) -> bool:
    try:
        return ((today or date.today()) - date.fromisoformat(generated[:10])).days <= FRESH_DAYS
    except ValueError:
        return False


def board_of(url: str) -> tuple:
    """The hiring-system board a link belongs to: ("workday", tenant, site) or ("host", host)."""
    u = urllib.parse.urlsplit(url or "")
    host = (u.hostname or "").lower().removeprefix("www.")
    if host.endswith(".myworkdayjobs.com"):
        parts = [p for p in u.path.split("/") if p]
        if parts and re.fullmatch(r"[a-z]{2}-[A-Z]{2}", parts[0]):
            parts = parts[1:]
        return ("workday", host.split(".")[0], (parts[0] if parts else "").lower())
    return ("host", host)


def board_index(emps: list[dict]) -> dict:
    """Our configured employers by their hiring-system board, so the copy's postings from a board we know belong to
    that employer, whatever label the copy gives them."""
    idx = {}
    for e in emps:
        ats = e.get("ats") or ""
        if ats.startswith("workday") and e.get("tenant") and e.get("site"):
            idx[("workday", e["tenant"].lower(), e["site"].lower())] = e
        for k in ("host", "careers"):
            if e.get(k) and ats not in ("nhs_jobs", "jobbank"):
                host = (urllib.parse.urlsplit(e[k] if "//" in e[k] else "//" + e[k]).hostname or "").lower()
                if host:
                    idx.setdefault(("host", host.removeprefix("www.")), e)
    return idx


def names(cc: str) -> dict:
    """Checked names for the copy's employer labels: {"label": {"name": shown name, "match": [record names]}}."""
    return (load_json(CONFIG / "snapshot_employers.json") or {}).get(cc, {})


def shown_name(label: str, checked: dict) -> str:
    if label in checked:
        return checked[label]["name"]
    return label.title() if label == label.lower() else label


def match_names(label: str, checked: dict) -> list:
    """Names to look up on the public records: the checked ones, or the label itself when it is at least two words
    (a one-word label such as "Mercy" or "Sanford" names many employers)."""
    if label in checked:
        return checked[label].get("match") or [checked[label]["name"]]
    return [label] if len(norm_name(label).split()) >= 2 else []


def postings(cc: str, found: list[dict], emps: list[dict]) -> list[tuple[dict, dict | None]]:
    """(posting, configured employer or None) for each row; postings from boards we configure keep the key our own
    reader gives them, so a job read either way is the same job."""
    idx, checked, out = board_index(emps), names(cc), []
    for r in found:
        if not r.get("url") or NOT_AN_EMPLOYER.search(r.get("company") or ""):
            continue
        b = board_of(r["url"])
        emp = idx.get(b)
        key = workday_key(r["url"]) if b[0] == "workday" else None
        p = {"key": key or "snap:" + posting_key(r["url"]), "title": r["title"], "loc": r.get("location") or "",
             "url": r["url"], "posted": (r.get("posted_at") or "")[:10], "text": clean_desc(r.get("description") or ""),
             "company": shown_name(r.get("company") or "", checked), "company_label": r.get("company") or "",
             "via": "snapshot", "confirmed": (r.get("fetched_at") or "")[:10], "detail_country": cc.upper(),
             "time_type": r.get("employment_type") or "", "closes": (r.get("application_deadline") or "")[:10]}
        out.append((p, emp))
    return out


def employer(p: dict, cc: str) -> dict:
    """The employer of a posting from a board we don't configure, as a national board's posting is matched."""
    checked = names(cc)
    label = p.get("company_label") or p.get("company") or ""
    return {"name": p["company"], "match": match_names(label, checked), "board": BOARD, "source": "snapshot",
            "label_in_data": label}
