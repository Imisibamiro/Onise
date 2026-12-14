"""Employers' own job boards on hiring systems Onise has no reader of its own for (UKG, Paylocity, Paycom, Dayforce,
Taleo, PageUp, PeopleAdmin, Cornerstone, ADP and others), read with the ats-scrapers library (MIT licence).

Config: {"ats": "lib", "lib": "<hiring system>", "board": "<the board as the library names it>"}. The board is
usually the careers page address; `resolve(url)` works out both from a careers page address without fetching it.

Only plain web requests. The library can also get past sites that turn automated readers away (an add-on that
pretends to be a browser's connection, and stealth or cloud browsers). We never use those: the hiring systems that
need them are not allowed here, the reader refuses to run when one of those add-ons is installed, and a reader
that would switch to one is stopped. A board that turns us away is reported as failed, like any other board.

Like every reader, this one only collects. Titles that are none of our roles are dropped before any ad is fetched,
and everything else (role, employer record, the brain, the gate) is decided as for any other board.
"""
from __future__ import annotations

import importlib.util
import re

from onise.sources.web import SourceError, clean_desc

# Hiring systems whose readers use plain web requests only. Not here, on purpose: workday (read by Onise and the
# open job data), avature, builtin, darwinbox, eightfold, jazzhr, infojobs_es, meta, tesla, uber (they rely on the
# add-ons above), and job-search sites.
ALLOWED = {"ukg", "paylocity", "paycom", "dayforce", "taleo", "taleo_enterprise", "applicantpro", "peopleadmin",
           "bamboohr", "jobvite", "pageup", "cornerstone", "adp", "hireology", "clearcompany", "applitrack",
           "successfactors", "recruitee", "teamtailor", "pinpoint", "rippling", "zoho_recruit", "breezy", "catsone",
           "manatal", "personio"}
EVASION = ("httpcloak", "cloakbrowser", "playwright")
MAX_ADS = 400   # ad pages fetched per board per run at most


def _blocked_addons() -> list[str]:
    return [m for m in EVASION if importlib.util.find_spec(m) is not None]


def _scraper(lib: str, board: str):
    if lib not in ALLOWED:
        raise SourceError(f"ats-scrapers reader '{lib}' is not allowed (not a plain-request reader)")
    if found := _blocked_addons():
        raise SourceError(f"refusing to read: {', '.join(found)} installed (we don't get past sites that block readers)")
    try:
        from ats_scrapers.scrapers.base import get_scraper
    except ImportError as err:
        raise SourceError("ats-scrapers is not installed (uv sync --extra run)") from err
    s = get_scraper(lib, board, include_descriptions=False, timeout=30.0)
    if type(s).fetch_engine != "httpx" or type(s).fetch_escalate:
        raise SourceError(f"ats-scrapers reader '{lib}' would not use plain requests")
    return s


def resolve(url: str) -> dict | None:
    """{"lib", "board"} for a careers page address the library recognises (no request is made), else None."""
    try:
        from ats_scrapers.resolve import resolve_careers_url
    except ImportError:
        return None
    r = resolve_careers_url(url)
    if not r:
        return None
    lib = str(getattr(r.ats, "value", r.ats))
    return {"lib": lib, "board": r.slug} if lib in ALLOWED else None


def _iso(v) -> str:
    return v.isoformat()[:10] if v else ""


def lib(emp, _queries):
    """Raw postings from one board, in the shape every reader returns."""
    from onise.sources.snapshot import title_pattern
    wanted = re.compile(title_pattern(emp.get("country") or ""))
    s = _scraper(emp["lib"], emp["board"])
    try:
        listed = s.fetch()
    except Exception as err:
        raise SourceError(f"{emp['lib']} board {emp['board']}: {err.__class__.__name__}: {err}"[:300]) from err
    country = (emp.get("country") or "").upper()
    iso = {"UK": "GB"}.get(country, country)
    ours = [j for j in listed if wanted.search((j.title or "").lower())
            and (not j.country_iso or not iso or j.country_iso.upper() == iso)][:MAX_ADS]
    if any(not j.description for j in ours):
        try:
            s.enrich_descriptions(ours)
        except Exception:
            pass   # ads that couldn't be fetched are left without text; the run fetches them again next time
    out = []
    for j in ours:
        p = {"key": f"lib:{emp['lib']}:{j.ats_id or j.requisition_id or j.url}", "title": j.title,
             "loc": j.location or "", "url": str(j.url), "posted": _iso(j.posted_at),
             "closes": _iso(j.application_deadline),
             "time_type": str(getattr(j.employment_type, "value", j.employment_type) or "")}
        if j.description:
            p["text"] = clean_desc(j.description)
        out.append(p)
    return out
