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
import hashlib
import json
import re
import urllib.parse
import urllib.request
from datetime import date, datetime

from onise import doctors
from onise.common import norm_name
from onise.identity import posting_key, workday_key
from onise.paths import CACHE, CONFIG, load_json
from onise.sources.web import clean_desc

ALL = "https://storage.stapply.ai/jobs/v1/all.parquet"
MANIFEST = "https://storage.stapply.ai/jobs/v1/manifest.json"
BOARD = "Open job data"
ISO = {"us": "US", "uk": "GB", "ca": "CA", "au": "AU", "nz": "NZ", "ae": "AE", "ie": "IE"}
COLS = ["url", "title", "company", "ats_type", "location", "region", "posted_at", "fetched_at", "application_deadline",
        "employment_type"]
SPONSOR_WORDS = r"sponsor|visa|h-?1b|green card|eb-?3|immigra|work permit|lmia|skilled worker|subclass 482"
NOT_AN_EMPLOYER = re.compile(r"sandbox|\btest\b|\bdemo\b", re.I)   # hiring-system test feeds ("joveo dev sandbox")
BOARD_MIN_ROWS = 20  # fewer open postings than this for a Workday board: the copy of it is partial (boards_present)
FRESH_DAYS = 3   # a copy older than this is not used to stand in for reading a Workday board
# Words many unrelated employers' names are made of. A name made only of these ("Baptist Health", "Mercy Medical
# Center", "Valley Health System") belongs to several organisations, so it is matched only once a person checks it.
GENERIC = set("""health healthcare care system systems services service hospital hospitals medical center centre centers
clinic clinics regional region community memorial general baptist methodist presbyterian lutheran adventist catholic
mercy trinity providence saint st holy cross sisters charity good samaritan shepherd valley river lake mountain coast
north south east west central northern southern eastern western county city children childrens women womens family
home homes senior living group network partners rehabilitation rehab nursing physicians associates the of and
inc llc corp corporation company co foundation""".split())
# Boards that carry many employers' ads (job-search sites, national boards): they don't tell one employer from another
MANY_EMPLOYERS = {"builtin", "jobbankca", "usajobs", "seek", "eures", "remoteok", "weworkremotely", "wellfound",
                  "ycombinator", "arbetsformedlingen", "bundesagentur", "mycareersfuture", "jobberman", "brightermonday",
                  "getonbrd", "jobs_cz", "jobsch", "thehub", "welcometothejungle", "mercor"}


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


def title_pattern(cc: str = "") -> str:
    """Titles worth a look: any word or phrase one of our roles is known by (the role check decides afterwards).
    Australia also looks at doctors' titles (onise/doctors.py)."""
    roles = json.loads((CONFIG / "roles.json").read_text())["roles"]
    words = {t for r in roles if r.get("include", True) for t in r["us"] + r.get("licence_titles", [])} | \
        {"nurse", "nursing", "midwife", "carer"} | (set(doctors.TITLE_WORDS) if cc.lower() in ("au", "nz", "ae", "ie") else set())
    # longest first, then a-z: the same text in every run, so the day's rows are found in the cache (sorted by length
    # alone, equal lengths came out in a different order each run and every run read the copy again: ~10 minutes)
    return "(^|[^a-z])(" + "|".join(re.escape(w) for w in sorted(words, key=lambda w: (-len(w), w))) + ")([^a-z]|$)"


def _sql(s: str) -> str:
    return s.replace("'", "''")


def _iso(v) -> str:
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    return str(v or "")


def _checked_hash(cc: str) -> str:
    """Changes when a person checks more names or the titles we look for change, so the day's rows are read again."""
    return hashlib.sha1(json.dumps([names(cc), title_pattern(cc)], sort_keys=True).encode()).hexdigest()[:12]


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
        if saved.get("generated_at") == generated and saved.get("checked") == _checked_hash(cc):
            return saved["rows"], generated
    con = con or connect()
    where = (f"country_iso = '{ISO[cc]}' AND NOT coalesce(is_stale, false) "
             f"AND regexp_matches(lower(title), '{_sql(title_pattern(cc))}')")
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
        json.dump({"generated_at": generated, "checked": _checked_hash(cc), "rows": out}, f)
    return out, generated


def boards_present(boards=(), con=None, source: str = ALL, generated: str | None = None) -> set[tuple[str, str]]:
    """The Workday boards, as (tenant, site), that the copy holds a real copy of: at least BOARD_MIN_ROWS open
    postings, whatever their titles. Such a board is read from the copy alone, even on a day it has none of our titles
    (its old jobs then close). A board with a handful of rows is a partial copy (Cigna's: 2 postings, 11 Dec 2026) and
    is read as before. `boards` are link beginnings ("https://tenant."). Kept in the cache for the day's copy."""
    generated = made() if generated is None else generated
    key = hashlib.sha1(json.dumps(sorted(boards)).encode()).hexdigest()[:12]
    cache = CACHE / "snapshot" / "workday_boards.json"
    saved = load_json(cache) or {}
    if generated and saved.get("generated_at") == generated and saved.get("boards") == key and saved.get("min") == BOARD_MIN_ROWS:
        return {tuple(b) for b in saved["present"]}
    if not boards:
        return set()
    con = con or connect()
    ours = " OR ".join(f"url LIKE '{_sql(b)}%'" for b in boards)
    links = con.execute(f"SELECT split_part(url, '/', 3), split_part(url, '/', 4), split_part(url, '/', 5), count(*) "
                        f"FROM '{source}' WHERE NOT coalesce(is_stale, false) AND ({ours}) GROUP BY 1, 2, 3").fetchall()
    counts: dict[tuple, int] = {}
    for host, s4, s5, n in links:
        b = board_of(f"https://{host}/{s4}/{s5}")
        if b[0] == "workday" and b[2]:
            counts[b[1:]] = counts.get(b[1:], 0) + n
    present = {b for b, n in counts.items() if n >= BOARD_MIN_ROWS}
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps({"generated_at": generated, "boards": key, "min": BOARD_MIN_ROWS, "present": sorted(present)}))
    return present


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


def org_board(url: str) -> str:
    """The employer's own hiring board, as one organisation: a Workday tenant (all its sites), an iCIMS tenant (all
    its "careers-", "rncareers-"... sites), or the site's host."""
    b = board_of(url)
    if b[0] == "workday":
        return "workday:" + b[1]
    host = b[1]
    if host.endswith(".icims.com"):
        return "icims:" + host.split(".")[0].split("-", 1)[-1]
    return host


def shared_labels(found: list[dict]) -> dict:
    """{label: number of boards} for labels in the copy that cover more than one employer's own board: one name
    used by different organisations ("Baptist Health" in South Florida and in Alabama), so the name alone can't
    say which of them is on a public record."""
    boards: dict[str, set] = {}
    for r in found:
        if r.get("url") and (r.get("ats_type") or "") not in MANY_EMPLOYERS:
            boards.setdefault(r.get("company") or "", set()).add(org_board(r["url"]))
    return {label: len(b) for label, b in boards.items() if len(b) > 1}


def board_index(emps: list[dict]) -> dict:
    """Our configured employers by their hiring-system board, so the copy's postings from a board we know belong to
    that employer, whatever label the copy gives them."""
    idx = {}
    for e in emps:
        ats = e.get("ats") or ""
        if ats.startswith("workday") and e.get("tenant") and e.get("site"):
            idx[("workday", e["tenant"].lower(), e["site"].lower())] = e
        for k in ("host", "careers"):
            if e.get(k) and ats not in ("nhs_jobs", "nhs_scotland", "nhs_ni", "wa_jobs", "qld_smartjobs", "nsw_health", "vic_careers", "nt_jobs", "jobbank"):
                host = (urllib.parse.urlsplit(e[k] if "//" in e[k] else "//" + e[k]).hostname or "").lower()
                if host:
                    idx.setdefault(("host", host.removeprefix("www.")), e)
    return idx


def names(cc: str) -> dict:
    """Checked names for the copy's employer labels: {"label": {"name": shown name, "match": [record names]}}, or,
    for a label several organisations share, one entry per hiring board: {"label": {"boards": {org_board: {...}}}}.
    "match": [] means checked, and on no record."""
    return (load_json(CONFIG / "snapshot_employers.json") or {}).get(cc, {})


def checked_for(label: str, url: str, checked: dict) -> dict:
    """{label: the checked entry for this posting's board} or {} when there is none."""
    entry = checked.get(label)
    if entry and "boards" in entry:
        entry = entry["boards"].get(org_board(url))
    return {label: entry} if entry else {}


def shown_name(label: str, checked: dict) -> str:
    if label in checked:
        return checked[label]["name"]
    return label.title() if label == label.lower() else label


def match_names(label: str, checked: dict, boards: int = 1) -> list:
    """Names to look up on the public records: the checked ones, or the label itself when it is at least two words
    (a one-word label such as "Mercy" or "Sanford" names many employers) and covers one employer's board only."""
    if label in checked:
        entry = checked[label]
        return list(entry["match"]) if "match" in entry else [entry["name"]]
    words = re.findall(r"[a-z]+", norm_name(label).lower().replace("'s", "s").replace("\u2019s", "s"))
    if len(words) < 2 or boards > 1 or all(w in GENERIC for w in words):
        return []
    return [label]


def any_match_names(label: str, checked: dict) -> list:
    """Every record name a label may be matched on, over all its checked boards (to decide whose ads to fetch)."""
    entry = checked.get(label)
    if entry and "boards" in entry:
        return sorted({n for b in entry["boards"].values() for n in match_names(label, {label: b})})
    return match_names(label, checked)


def postings(cc: str, found: list[dict], emps: list[dict]) -> list[tuple[dict, dict | None]]:
    """(posting, configured employer or None) for each row; postings from boards we configure keep the key our own
    reader gives them, so a job read either way is the same job."""
    idx, checked, shared, out = board_index(emps), names(cc), shared_labels(found), []
    for r in found:
        if not r.get("url") or NOT_AN_EMPLOYER.search(r.get("company") or ""):
            continue
        b = board_of(r["url"])
        emp = idx.get(b)
        key = workday_key(r["url"]) if b[0] == "workday" else None
        p = {"key": key or "snap:" + posting_key(r["url"]), "title": r["title"], "loc": r.get("location") or "",
             "url": r["url"], "posted": (r.get("posted_at") or "")[:10], "text": clean_desc(r.get("description") or ""),
             "company": shown_name(r.get("company") or "", checked_for(r.get("company") or "", r["url"], checked)),
             "company_label": r.get("company") or "",
             "via": "snapshot", "confirmed": (r.get("fetched_at") or "")[:10], "detail_country": cc.upper(),
             "time_type": r.get("employment_type") or "", "closes": (r.get("application_deadline") or "")[:10],
             "label_boards": shared.get(r.get("company") or "", 1)}
        out.append((p, emp))
    return out


def employer(p: dict, cc: str) -> dict:
    """The employer of a posting from a board we don't configure, as a national board's posting is matched."""
    label = p.get("company_label") or p.get("company") or ""
    checked = checked_for(label, p.get("url") or "", names(cc))
    boards = p.get("label_boards", 1)
    e = {"name": p["company"], "match": match_names(label, checked, boards), "board": BOARD, "source": "snapshot",
         "label_in_data": label}
    if checked.get(label, {}).get("state"):
        e["state"] = checked[label]["state"]   # the state the record must file from
        e["needs_state"] = bool(checked[label].get("needs_state"))
    if boards > 1 and label not in checked:
        e["note"] = f"the same name on {boards} employers' hiring boards: check which one is on the record"
    elif not e["match"] and label not in checked:
        e["note"] = "a name several employers share: check which one this is"
    return e
