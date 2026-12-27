"""Readers for employers' own job boards (Workday, iCIMS, Oracle, Phenom, SuccessFactors, Greenhouse, Lever, Ashby,
SmartRecruiters, Workable, Jibe, Eightfold, TalentBrew, Amazon).

Each reader takes one employer's config and the search terms and returns raw postings:
  {"key", "title", "loc", "url", "posted", and "text" or a "detail" callable}
Readers only collect. They never decide whether a job is listed. A reader whose every request failed raises
SourceError, so a broken board is reported instead of looking like a board with no jobs.
"""
import html
import json
import os
import re
import subprocess
import time
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

from onise.sources.web import NoAdData, SourceError, clean_desc, http, page_kind, set_gap, strip_html  # noqa: F401
from onise.sources.workday import workday


def greenhouse(emp, _queries):
    res = json.loads(http(f"https://boards-api.greenhouse.io/v1/boards/{emp['token']}/jobs?content=true"))
    import html as htmllib
    return [{"key": f"gh:{emp['token']}:{j['id']}", "title": j["title"], "loc": (j.get("location") or {}).get("name", ""),
             "url": j["absolute_url"], "posted": j.get("updated_at", "")[:10],
             "text": strip_html(htmllib.unescape(j.get("content", "")))} for j in res.get("jobs", [])]


def lever(emp, _queries):
    res = json.loads(http(f"https://api.lever.co/v0/postings/{emp['token']}?mode=json"))
    return [{"key": f"lv:{emp['token']}:{j['id']}", "title": j["text"], "loc": (j.get("categories") or {}).get("location", ""),
             "url": j["hostedUrl"], "posted": datetime.fromtimestamp(j.get("createdAt", 0) / 1000, timezone.utc).strftime("%Y-%m-%d"),
             "text": (j.get("descriptionPlain", "") + "\n\n" + j.get("additionalPlain", ""))} for j in res]


COUNTRY_NAMES = {
    "US": ("us", "usa", "united states", "united states of america"),
    "UK": ("uk", "gb", "gbr", "united kingdom", "great britain", "england", "scotland", "wales", "northern ireland"),
    "CA": ("ca", "can", "canada"),
    "AU": ("au", "aus", "australia"),
    "NZ": ("nz", "nzl", "new zealand", "aotearoa"),
    "IE": ("ie", "irl", "ireland", "éire"),
    "AE": ("ae", "are", "uae", "united arab emirates", "u.a.e."),
}
COUNTRY_WORDS = {cc: re.compile(r"\b(" + "|".join(re.escape(n) for n in names if len(n) > 2 or cc == "US") + r")\b", re.I)
                 for cc, names in COUNTRY_NAMES.items()}


class _Tally:
    """Counts a reader's page requests, so a board where every request failed raises SourceError instead of
    quietly returning no jobs (which would look like the employer had closed every posting)."""

    def __init__(self, what):
        self.what, self.good, self.bad, self.last = what, 0, 0, None

    def ok(self):
        self.good += 1

    def failed(self, err):
        self.bad, self.last = self.bad + 1, err

    def check(self):
        if self.bad and not self.good:
            raise SourceError(f"{self.what}: all {self.bad} requests failed (last: {self.last})")


def country_code(value):
    """'United Kingdom', 'GBR', 'usa' -> 'UK', 'US'... or the value itself when it isn't one of our countries."""
    v = str(value or "").strip().lower()
    return next((cc for cc, names in COUNTRY_NAMES.items() if v in names), str(value or "").strip())


def _in_country(value, emp):
    return country_code(value) == emp.get("country", "US")


def _location_text(value):
    if isinstance(value, str):
        return value
    if not isinstance(value, dict):
        return ""
    return ", ".join(str(value.get(k, "")).strip() for k in ("city", "region", "country") if value.get(k))


def smartrecruiters(emp, _queries):
    token = emp["token"]
    base = f"https://api.smartrecruiters.com/v1/companies/{urllib.parse.quote(token, safe='')}/postings"
    postings, offset = [], 0
    while offset < 1000:
        res = json.loads(http(f"{base}?limit=100&offset={offset}"))
        page = res.get("content", [])
        postings.extend(page)
        offset += 100
        if not page or len(page) < 100:
            break
    jobs = []
    for posting in postings[:1000]:
        location = posting.get("location") or {}
        country = location.get("country") if isinstance(location, dict) else ""
        if not _in_country(country, emp):
            continue
        job_id = str(posting.get("id", ""))
        detail = {}
        if job_id:
            try:
                detail = json.loads(http(f"{base}/{urllib.parse.quote(job_id, safe='')}"))
            except Exception:
                pass
        sections = ((detail.get("jobAd") or {}).get("sections") or [])
        if isinstance(sections, dict):
            sections = sections.values()
        description = "\n\n".join(str(s.get("text", "")) for s in sections
                                    if isinstance(s, dict) and s.get("text"))
        ref = posting.get("ref") or f"https://jobs.smartrecruiters.com/{token}/{job_id}"
        jobs.append({"key": f"sr:{token}:{job_id}", "title": posting.get("name", ""),
                     "loc": _location_text(location), "url": ref,
                     "posted": (posting.get("releasedDate") or posting.get("createdOn") or "")[:10],
                     "text": strip_html(description)})
    return jobs


def _workable_jobs(payload):
    if isinstance(payload, list):
        return payload
    if not isinstance(payload, dict):
        return []
    for key in ("jobs", "results", "data"):
        value = payload.get(key)
        if isinstance(value, list):
            return value
        if isinstance(value, dict) and isinstance(value.get("jobs"), list):
            return value["jobs"]
    return []


def _workable_location(job):
    value = job.get("location") or job.get("locationText") or ""
    if isinstance(value, str):
        return value, (job.get("country") or "")
    if isinstance(value, dict):
        return _location_text(value), value.get("country", "")
    return "", ""


def workable(emp, _queries):
    token = emp["token"]
    base = f"https://apply.workable.com/api/v3/accounts/{urllib.parse.quote(token, safe='')}/jobs"
    listings = []
    next_page = None
    seen_pages = set()
    try:
        while len(seen_pages) < 100:
            body = {"query": "", "location": [], "department": [], "worktype": [], "remote": []}
            if next_page:
                body["nextPage"] = next_page
            payload = json.loads(http(base, body))
            listings.extend(_workable_jobs(payload))
            page = payload.get("nextPage") if isinstance(payload, dict) else None
            if not page and isinstance(payload, dict):
                page = (payload.get("pagination") or {}).get("nextPage")
            if not page or page in seen_pages:
                break
            seen_pages.add(page)
            next_page = page
    except Exception:
        # Older Workable boards still expose the v1 widget feed.
        payload = json.loads(http(f"https://apply.workable.com/api/v1/widget/accounts/{urllib.parse.quote(token, safe='')}"))
        listings = _workable_jobs(payload)

    jobs, seen = [], set()
    for listing in listings:
        location, country = _workable_location(listing)
        if not _in_country(country, emp):
            # Some widget versions carry country only in their display location.
            if not COUNTRY_WORDS[emp.get("country", "US")].search(location):
                continue
        key = str(listing.get("id") or listing.get("shortcode") or listing.get("slug") or listing.get("url") or "")
        if not key or key in seen:
            continue
        seen.add(key)
        description = listing.get("description", "") or listing.get("descriptionPlain", "")
        shortcode = listing.get("shortcode") or listing.get("id")
        if shortcode:
            try:
                detail = json.loads(http(f"{base}/{urllib.parse.quote(str(shortcode), safe='')}"))
                detail = detail.get("job", detail) if isinstance(detail, dict) else {}
                description = detail.get("description", "") or detail.get("descriptionPlain", "") or description
            except Exception:
                pass
        url = listing.get("url") or listing.get("application_url") or listing.get("shortlink")
        if not url:
            url = f"https://apply.workable.com/{token}/j/{listing.get('shortcode', key)}/"
        jobs.append({"key": f"wk:{token}:{key}", "title": listing.get("title", ""), "loc": location,
                     "url": url, "posted": (listing.get("published_on") or listing.get("created_at") or "")[:10],
                     "text": strip_html(description)})
    return jobs


def _ashby_json(url):
    result = subprocess.run(["curl", "-s", "--max-time", "30", url], capture_output=True, text=True, timeout=35)
    if result.returncode:
        raise RuntimeError(f"curl exited {result.returncode}")
    return json.loads(result.stdout)


def _ashby_in_country(job, emp):
    country = (((job.get("address") or {}).get("postalAddress") or {}).get("addressCountry"))
    if _in_country(country, emp):
        return True
    location = job.get("location") or ""
    return bool(job.get("isRemote") and COUNTRY_WORDS[emp.get("country", "US")].search(str(location)))


def ashby(emp, _queries):
    token = urllib.parse.quote(emp["token"], safe="")
    res = _ashby_json(f"https://api.ashbyhq.com/posting-api/job-board/{token}?includeCompensation=true")
    jobs = []
    for posting in res.get("jobs", []):
        if not _ashby_in_country(posting, emp):
            continue
        compensation = posting.get("compensation") or posting.get("compensationSummary") or posting.get("compensationTierSummary") or ""
        if isinstance(compensation, dict):
            compensation = compensation.get("summary") or compensation.get("compensationTierSummary") or ""
        description = posting.get("descriptionPlain", "") or ""
        if compensation:
            description = f"{description}\n\nCompensation: {compensation}"
        job_id = posting.get("id") or posting.get("jobId") or posting.get("title", "")
        jobs.append({"key": f"ab:{emp['token']}:{job_id}", "title": posting.get("title", ""),
                     "loc": _location_text(posting.get("location") or posting.get("address") or ""),
                     "url": posting.get("jobUrl") or posting.get("applyUrl") or "",
                     "posted": (posting.get("publishedAt") or "")[:10], "text": strip_html(description)})
    return jobs


ORACLE_PAGE = 25
ORACLE_MAX = 500


def oracle_detail(base, rid):
    """Oracle Recruiting Cloud: the detail finder hands back the whole ad, plus its place and country."""
    url = f"{base}/recruitingCEJobRequisitionDetails?" + urllib.parse.urlencode(
        {"expand": "all", "onlyData": "true", "finder": f"ById;Id={rid}"})
    item = (json.loads(http(url)).get("items") or [{}])[0]
    text = "\n\n".join(x for x in (item.get("ExternalDescriptionStr"), item.get("ExternalQualificationsStr"),
                                    item.get("ExternalResponsibilitiesStr")) if x)
    country = str(item.get("PrimaryLocationCountry") or "")
    return (clean_desc(strip_html(text)), item.get("PrimaryLocation") or "", "", "", "",
            country_code(country))


def oracle(emp, queries):
    """Oracle Recruiting Cloud (Fusion) boards. One search call per page of 25, one detail call per kept job.
    `site` is the candidate-experience site number from the careers URL (usually CX_1)."""
    host, site = emp["host"], emp.get("site") or "CX_1"
    base = f"https://{host}/hcmRestApi/resources/latest"
    seen = {}
    for q in queries:
        offset = 0
        while offset < ORACLE_MAX:
            finder = (f"findReqs;siteNumber={site},facetsList=LOCATIONS;WORK_LOCATIONS;WORKPLACE_TYPES;TITLES;"
                      f"CATEGORIES;ORGANIZATIONS;POSTING_DATES,limit={ORACLE_PAGE},keyword={q},offset={offset},"
                      "sortBy=POSTING_DATES_DESC")
            url = f"{base}/recruitingCEJobRequisitions?" + urllib.parse.urlencode(
                {"onlyData": "true", "expand": "requisitionList.secondaryLocations", "finder": finder})
            page = (json.loads(http(url)).get("items") or [{}])[0]
            reqs = page.get("requisitionList") or []
            for req in reqs:
                seen[str(req["Id"])] = req
            offset += ORACLE_PAGE
            if not reqs or offset >= (page.get("TotalJobsCount") or 0):
                break
    return [{"key": f"or:{host}:{rid}", "title": req.get("Title", ""), "loc": req.get("PrimaryLocation", ""),
             "url": f"https://{host}/hcmUI/CandidateExperience/en/sites/{site}/job/{rid}",
             "posted": (req.get("PostedDate") or "")[:10],
             "detail": (lambda rid=rid: oracle_detail(base, rid))} for rid, req in seen.items()]


SF_CARD = re.compile(r'<a href="(/job/\d+/[^"]*/)"[^>]*>\s*<h3[^>]*>(.*?)</h3>', re.I | re.S)
PHENOM_JOB = re.compile(r"/job/([A-Za-z0-9]+)/([^/?#]+)$")


def job_posting(url):
    """The schema.org JobPosting block on a page (iCIMS, Phenom, SuccessFactors and most modern boards ship one)."""
    return posting_in(http(url))


def posting_in(html):
    """The schema.org JobPosting block in a page already fetched, or its microdata, or {}."""
    for block in re.findall(r'(?is)<script[^>]*application/ld\+json[^>]*>(.*?)</script>', html):
        try:
            data = json.loads(block.strip())
        except ValueError:
            continue
        for item in data if isinstance(data, list) else [data]:
            if isinstance(item, dict) and item.get("@type") == "JobPosting":
                return item
    return microdata_posting(html)


def _inner(page, attr):
    """The HTML inside the first element carrying attr (e.g. 'itemprop="description"'), up to its matching end tag."""
    start = re.search(rf"<(\w+)\b[^>]*{attr}[^>]*>", page)
    if not start:
        return ""
    tag, depth = start.group(1), 1
    for t in re.finditer(rf"(?i)<(/?){tag}\b[^>]*?(/?)>", page[start.end():]):
        if t.group(2):
            continue
        depth += -1 if t.group(1) else 1
        if depth == 0:
            return page[start.end():start.end() + t.start()]
    return page[start.end():]


def microdata_posting(page):
    """The same job data written into the page's tags instead of a script block (itemprop="..."; SuccessFactors
    career sites such as careers.rch.org.au), as a JobPosting dict. {} when the page has none."""
    if not re.search(r'itemtype="https?://schema\.org/JobPosting"', page):
        return {}

    def meta(prop):
        m = re.search(rf'itemprop="{prop}"\s+content="([^"]*)"', page)
        return html.unescape(m.group(1)).strip() if m else ""
    address = {k: meta(k) for k in ("addressLocality", "addressRegion", "addressCountry")}
    return {"@type": "JobPosting", "title": strip_html(_inner(page, 'itemprop="title"')), "datePosted": meta("datePosted"),
            "description": _inner(page, 'itemprop="description"'),
            "jobLocation": {"address": {k: v for k, v in address.items() if v}}}


def iso_date(value):
    """'2026-12-01T08:00Z', 'Dec 1, 2026', 'December 1, 2026', '1 December 2026', '12/01/2026' or
    'Tue Dec 01 00:00:00 UTC 2026' -> '2026-12-01' ('' when unreadable)."""
    value = str(value or "").strip()
    if re.match(r"\d{4}-\d{2}-\d{2}", value):
        return value[:10]
    for form in ("%b %d, %Y", "%B %d, %Y", "%m/%d/%Y", "%d %B %Y", "%d %b %Y", "%a %b %d %H:%M:%S UTC %Y", "%d-%b-%Y"):
        try:
            return datetime.strptime(value, form).strftime("%Y-%m-%d")
        except ValueError:
            pass
    return ""


def posting_detail(url, item=None):
    """(description, place, url, employment type, posted, country) from a page's schema.org job data."""
    item = job_posting(url) if item is None else item
    place = item.get("jobLocation") or {}
    if isinstance(place, list):
        place = place[0] if place else {}
    address = (place or {}).get("address") or {}
    loc = ", ".join(str(x) for x in (address.get("addressLocality"), address.get("addressRegion")) if x)
    country = str(address.get("addressCountry") or "").upper()
    country = country_code(country)
    kind = item.get("employmentType") or ""
    types = ", ".join(str(k) for k in (kind if isinstance(kind, list) else [kind]) if k).replace("_", " ").title()
    desc = item.get("description") or ""
    if "%3C" in desc[:200] and "<" not in desc[:200]:   # some sites put the ad in URL-encoded ("%3Cp%3E...")
        desc = urllib.parse.unquote_plus(desc)
    return (clean_desc(strip_html(desc)), loc, "", types,
            iso_date(item.get("datePosted")), country)


def successfactors(emp, queries):
    """SuccessFactors career sites: server-rendered result pages, one `h3` per job, whole ad in the page's JSON-LD."""
    host, param = emp["host"], emp.get("query_param") or "search_term"
    seen, tally = {}, _Tally(f"SuccessFactors board {host}")
    for q in queries:
        try:
            html = http(f"https://{host}/jobs/?" + urllib.parse.urlencode({param: q}))
            tally.ok()
        except Exception as err:
            tally.failed(err)
            continue
        for href, title in SF_CARD.findall(html):
            job_id = href.strip("/").split("/")[1]
            seen[job_id] = (href, strip_html(title))
    tally.check()
    return [{"key": f"sf:{host}:{jid}", "title": title, "loc": "", "url": f"https://{host}{href}", "posted": "",
             "detail": (lambda u=f"https://{host}{href}": posting_detail(u))} for jid, (href, title) in seen.items()]


PHENOM_LISTS = 40   # numbered job lists read per board at most (500 jobs each)
PHENOM_GAP = 1.0    # seconds between requests: Corewell's site refused us after about 380 pages at 0.3 (27 Dec 2026)


def phenom_title(slug):
    return urllib.parse.unquote(slug).replace("-", " ").strip()


def phenom(emp, queries):
    """Phenom CareerConnect: results are drawn client-side, but the board publishes its jobs as numbered lists of 500
    (sitemap1.xml, sitemap2.xml, ...), read until one has no jobs. Titles come from the URL slug, everything else from
    the ad page's JSON-LD. The lists sometimes leave out open jobs: stillopen.py looks at those."""
    host = emp["host"]
    set_gap(f"https://{host}/", PHENOM_GAP)
    jobs, tally, failed = {}, _Tally(f"Phenom board {host}"), 0
    for n in range(1, PHENOM_LISTS + 1):
        try:
            body = http(f"https://{host}/us/en/sitemap{n}.xml")
        except Exception as err:
            if n > 1 and getattr(err, "code", None) in (404, 410):
                break       # past the last list
            tally.failed(err)
            failed += 1
            if failed == 2:
                break       # the site isn't answering: no use asking for all forty
            continue
        tally.ok()
        here = [m for m in map(PHENOM_JOB.search, re.findall(r"<loc>([^<]+)</loc>", body)) if m]
        if not here and n > 1:
            break
        for m in here:
            jobs[m.group(1)] = (m.string, phenom_title(m.group(2)))
    tally.check()
    return [{"key": f"ph:{host}:{jid}", "title": title, "loc": "", "url": url, "posted": "",
             "detail": (lambda u=url: posting_detail(u))} for jid, (url, title) in jobs.items()]


ICIMS_CARD = re.compile(r'(?is)<li class="iCIMS_JobCardItem">(.*?)</li>')
ICIMS_LINK = re.compile(r'<a href="(https://[^"]+/jobs/(\d+)/[^"]*?/job[^"]*)"[^>]*title="\d+ - ([^"]*)"')
ICIMS_DESC = re.compile(r'(?is)<div class="col-xs-12 description">(.*?)</div>')
ICIMS_MAX_PAGES = 10


def icims_detail(url):
    """The ad page carries the whole posting as schema.org data: description, place, dates, employment type."""
    html = http(url)
    for block in re.findall(r'(?is)<script[^>]*application/ld\+json[^>]*>(.*?)</script>', html):
        try:
            data = json.loads(block.strip())
        except ValueError:
            continue
        for item in data if isinstance(data, list) else [data]:
            if not isinstance(item, dict) or item.get("@type") != "JobPosting":
                continue
            place = item.get("jobLocation") or {}
            if isinstance(place, list):
                place = place[0] if place else {}
            addr = (place or {}).get("address") or {}
            loc = ", ".join(str(x) for x in (addr.get("addressLocality"), addr.get("addressRegion")) if x)
            country = str(addr.get("addressCountry") or "")
            kind = item.get("employmentType") or ""
            types = ", ".join(str(k) for k in (kind if isinstance(kind, list) else [kind]) if k).replace("_", " ").title()
            return (clean_desc(strip_html(item.get("description") or "")), loc, "", types,
                    (item.get("datePosted") or "")[:10], country_code(country))
    return "", "", "", "", "", ""


def icims(emp, queries):
    """iCIMS boards: server-rendered search results (one card per job) and schema.org ads on the detail page.
    Pagination is the `pr` query parameter; a page with no cards means the results are exhausted."""
    host = emp["host"]
    seen, tally = {}, _Tally(f"iCIMS board {host}")
    for q in queries:
        for page in range(1, ICIMS_MAX_PAGES + 1):
            url = f"https://{host}/jobs/search?" + urllib.parse.urlencode(
                {"ss": "1", "searchKeyword": q, "pr": page, "in_iframe": "1"})
            try:
                html = http(url)
                tally.ok()
            except Exception as err:
                tally.failed(err)
                break
            cards = ICIMS_CARD.findall(html)
            if not cards:
                break
            before = len(seen)
            for block in cards:
                m = ICIMS_LINK.search(block)
                if not m:
                    continue
                href, jid, title = m.group(1), m.group(2), strip_html(m.group(3))
                excerpt = ICIMS_DESC.search(block)
                seen[jid] = {"key": f"ic:{host}:{jid}", "title": title, "loc": "",
                             "url": re.sub(r"[?&]in_iframe=1", "", href), "posted": "",
                             "text": strip_html(excerpt.group(1)) if excerpt else "",
                             "detail": (lambda u=href: icims_detail(u))}
            # iCIMS pages are 20 cards; stop at the end of the results, or when a page only repeats what we have
            if len(cards) < 20 or len(seen) == before:
                break
    tally.check()
    return list(seen.values())


JIBE_PAGE = 50
JIBE_MAX = 400


def jibe(emp, queries):
    """Jibe careers sites (e.g. careers.orlandohealth.com) expose /api/jobs as JSON. Honours the site's crawl delay."""
    delay = emp.get("crawl_delay", 1)
    seen = {}
    for q in queries:
        page = 1
        while (page - 1) * JIBE_PAGE < JIBE_MAX:
            url = f"https://{emp['host']}/api/jobs?" + urllib.parse.urlencode({"keywords": q, "page": page, "limit": JIBE_PAGE})
            res = json.loads(http(url))
            time.sleep(delay)
            batch = res.get("jobs", [])
            for item in batch:
                j = item.get("data", item)
                if country_code(j.get("country_code") or "US") != emp.get("country", "US"):
                    continue
                seen[j["req_id"]] = j
            if len(batch) < JIBE_PAGE:
                break
            page += 1
    return [{"key": f"jb:{emp['host']}:{rid}", "title": j.get("title", ""),
             "loc": j.get("full_location") or ", ".join(x for x in (j.get("city", "").title(), j.get("state", "")) if x),
             "url": f"https://{emp['host']}/jobs/{j.get('slug') or rid}",  # the ad page; apply_url is a sign-in step
             "posted": (j.get("posted_date") or j.get("create_date") or "")[:10],
             "text": strip_html(j.get("description", ""))} for rid, j in seen.items()]


def amn_permanent(emp, _queries):
    """AMN Healthcare permanent roles, collected once a day by fetch_after_gc.py (no extra requests here)."""
    path = Path(os.environ.get("ONISE_CACHE", "cache")) / "amn_permanent.json"
    rows = json.loads(path.read_text()) if path.exists() else []
    return [{"key": f"amn:{j['id']}", "title": j["title"], "loc": ", ".join(x for x in (j["city"], j["state"]) if x),
             "url": j["url"], "posted": j["posted"], "text": j["text"]}
            for j in rows]


def amazon(emp, queries):
    """amazon.jobs search JSON (owner's choice despite Amazon's terms; light: a few queries, US only)."""
    seen = {}
    for q in queries:
        url = "https://www.amazon.jobs/en/search.json?" + urllib.parse.urlencode(
            {"base_query": q, "loc_query": "United States", "country": "USA", "result_limit": 100})
        for j in json.loads(http(url)).get("jobs", []):
            if j.get("country_code") == "USA":
                seen[j["id_icims"]] = j
        time.sleep(2)
    out = []
    for jid, j in seen.items():
        try:
            posted = datetime.strptime(j.get("posted_date", ""), "%B %d, %Y").strftime("%Y-%m-%d")
        except ValueError:
            posted = ""
        out.append({"key": f"az-jobs:{jid}", "title": j.get("title", ""), "loc": j.get("normalized_location") or j.get("city", ""),
                    "url": "https://www.amazon.jobs" + j.get("job_path", ""), "posted": posted,
                    "text": strip_html((j.get("description") or "") + "\n\n" + (j.get("basic_qualifications") or ""))})
    return out


def eightfold(emp, queries):
    """Eightfold careers search (e.g. Northrop Grumman), US roles only."""
    seen = {}
    for q in queries:
        for start in (0, 10, 20, 30):
            url = f"https://{emp['host']}/api/pcsx/search?" + urllib.parse.urlencode(
                {"domain": emp["domain"], "query": q, "location": "United States", "start": start})
            batch = json.loads(http(url)).get("data", {}).get("positions", [])
            time.sleep(2)
            for p in batch:
                seen[p["id"]] = p
            if len(batch) < 10:
                break
    return [{"key": f"ef:{emp['host']}:{pid}", "title": p.get("name", ""),
             "loc": (p.get("standardizedLocations") or p.get("locations") or [""])[0],
             "url": f"https://{emp['host']}{p.get('positionUrl', '')}",
             "posted": datetime.fromtimestamp(int(p.get("postedTs") or 0), timezone.utc).strftime("%Y-%m-%d") if p.get("postedTs") else "",
             "text": p.get("department", "")} for pid, p in seen.items()]


def talentbrew(emp, queries):
    """TalentBrew careers search (e.g. Premise Health): results arrive as HTML inside JSON."""
    import re
    seen = {}
    for q in queries:
        for page in range(1, 6):
            url = f"https://{emp['host']}/search-jobs/results?" + urllib.parse.urlencode(
                {"Keywords": q, "RecordsPerPage": 50, "CurrentPage": page, "SearchResultsModuleName": "Search Results",
                 "SearchFiltersModuleName": "Search Filters"})
            html = json.loads(http(url)).get("results", "")
            time.sleep(2)
            rows = re.findall(r'<a href="([^"]+)" data-job-id="(\d+)">\s*<h2[^>]*>([^<]+)</h2>\s*<span class="job-location[^"]*">([^<]+)</span>', html)
            for href, jid, title, loc in rows:
                seen[jid] = (href, title.strip(), loc.strip())
            if len(rows) < 50:
                break
    return [{"key": f"tb:{emp['host']}:{jid}", "title": t, "loc": loc, "url": f"https://{emp['host']}{href}", "posted": "",
             "text": ""} for jid, (href, t, loc) in seen.items()]


# Employers' own careers sites (Radancy/TalentBrew, Phenom, iCIMS and custom sites) that show the same jobs as their
# Workday board. Each site lists its job pages in a sitemap; each job page carries the whole ad as schema.org data.
# The patterns pick the job's id and the words of its title out of the page address, so only the ads whose title
# names a role we list are fetched. First match wins.
JOB_URL = [re.compile(p) for p in (
    r"/job/[^/]+/(?P<slug>[^/]+)/\d+/(?P<id>\d+)/?$",            # TalentBrew: /job/<city>/<title>/<site id>/<job id>
    r"/(?P<slug>[^/]+)/job/(?P<id>[0-9A-F]{32})$",              # /<title>/job/<id>
    r"/jobs/(?P<id>\d+)/(?P<slug>[^/]+)/job$",                  # iCIMS: /jobs/<id>/<title>/job
    r"/job/(?P<id>[A-Z0-9]{4,}/[A-Z0-9]{6,})/(?P<slug>[a-z0-9-]+)/?$",  # /job/<site>/<id>/<title> (Alfred Health)
    r"/job/(?P<slug>[^/]+)/(?P<id>\d{6,})/?$",                  # SuccessFactors: /job/<place-and-title>/<id>/
    r"/careers/JobDetail/(?P<slug>[^/]+)/(?P<id>\d+)/?$",       # Avature: /careers/JobDetail/<title>/<id> (Regis)
    r"/job/(?P<id>[^/]+)/(?P<slug>[^/?#]+?)/?$",                # Phenom and others: /job/<id>/<title>
    r"/jobs/(?P<slug>[a-z0-9-]+?)-(?P<id>[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$",
    r"/jobs/(?P<id>(?P<slug>[a-z0-9-]+-[a-z0-9-]+))$",          # /jobs/<title-and-place>
    r"/(?P<slug>[^/]+)/(?P<id>[0-9A-F]{32})/job/?$",            # DirectEmployers: /<place>/<title>/<id>/job/
    r"/job-listings/(?P<slug>[a-z0-9-]+?)-(?P<id>\d{4,})$",    # /job-listings/<title>-<id>
    r"/posting/(?P<slug>[^/]+)/(?P<id>R\d+)/?$",               # /posting/<title>/<requisition>
    r"/opportunity/(?P<slug>[a-z0-9-]+?)-(?P<id>\d{4,})/?$",   # /opportunity/<title>-<id> (CHRISTUS Health)
    r"/vacancies/(?P<id>\d+)/(?P<slug>[^/]+)/?$",               # /vacancies/<id>/<title>/ (Anchor Hanover)
    r"/vacancies/(?P<id>sys-\d+)-(?P<slug>[a-z0-9-]+)/?$",      # /vacancies/sys-<id>-<title-and-home> (Care UK)
)]


def _robots(base):
    """(the site's robots rules for every crawler, as (allowed, pattern) pairs, the Crawl-delay the site asks for, the
    sitemaps it lists). robots_allows reads the rules."""
    try:
        text = http(base + "/robots.txt")
    except Exception as err:
        code = getattr(err, "code", None)
        if code and 400 <= code < 500 and code not in (401, 403):   # there is no robots.txt: nothing is off limits
            return [], 0, []
        # the site didn't answer, failed, or refuses us: read nothing this run (its jobs are carried forward)
        return [(False, "/")], 0, []
    rules, delay, maps, ours, naming = [], 0, [], False, False
    for line in text.splitlines():
        field, _, value = line.split("#", 1)[0].partition(":")
        field, value = field.strip().lower(), value.strip()
        if field == "user-agent":   # several User-agent lines in a row share the rules under them
            ours = (ours and naming) or value == "*"
            naming = True
            continue
        naming = False
        if field in ("allow", "disallow") and ours and value:
            rules.append((field == "allow", value))
        elif field == "crawl-delay" and ours:
            delay = float(value) if re.fullmatch(r"\d+(\.\d+)?", value) else 0
        elif field == "sitemap":
            maps.append(value)
    return rules, delay, maps


def robots_allows(path, rules):
    """Whether robots lets us read path (with its query): the longest rule that matches decides, and on a tie Allow
    wins (the robots standard, RFC 9309). "*" matches anything and a final "$" ends the address."""
    best = (-1, True)
    for allowed, pattern in rules:
        rx = re.escape(pattern).replace(r"\*", ".*")
        rx = rx[:-2] + "$" if rx.endswith(r"\$") else rx
        if re.match(rx, path) and (len(pattern), allowed) > best:
            best = (len(pattern), allowed)
    return best[1]


def _locs(xml):
    return [html.unescape(u) for u in re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", xml)]


def _ad_html(url, ad):
    """An ad shown only as HTML (no schema.org data): the text between ad["from"] and ad["to"] (patterns), the page's
    heading as its title (or the ad["title"] pattern, where the heading is the site's name), and the place and date
    picked out by the ad["loc"] and ad["posted"] patterns."""
    page = http(url)
    start = re.search(ad["from"], page)
    if not start:
        return "", "", "", "", "", "", ""
    end = re.search(ad["to"], page[start.end():])
    text = clean_desc(strip_html(page[start.start():start.end() + end.start() if end else None]))
    loc = re.search(ad["loc"], page) if ad.get("loc") else None
    posted = re.search(ad["posted"], page) if ad.get("posted") else None
    title = re.search(ad.get("title") or r"(?is)<h1[^>]*>(.*?)</h1>", page)
    return (text, strip_html(loc.group(1)) if loc else "", "", "", iso_date(posted.group(1)) if posted else "", "",
            strip_html(title.group(1)) if title else "")


def _ad_data(url, data):
    """An ad the page loads from a data file (DirectEmployers sites): data is that file's address with {id}."""
    job = json.loads(http(data.format(id=url.rstrip("/").split("/")[-2])))
    return (clean_desc(strip_html(job.get("html_description") or job.get("description") or "")), job.get("location", ""),
            "", job.get("job_type", ""), iso_date(job.get("date_new")), job.get("country_short", ""), job.get("title", ""))


def careers_site_detail(url, emp=None):
    """The whole ad and its own title (the address only gives a rough one): from the page's schema.org job data,
    or, where the config says so, from the page's HTML ("ad") or from the data file the page loads ("data")."""
    emp = emp or {}
    if emp.get("data"):
        return _ad_data(url, emp["data"])
    if emp.get("ad"):
        return _ad_html(url, emp["ad"])
    page = http(url)
    item = posting_in(page)
    if not item:
        raise NoAdData(page_kind(page))
    return (*posting_detail(url, item), strip_html(item.get("title") or ""))


def _listing_pages(emp, tally, rules=()):
    """Job page addresses linked from the site's own job list (config "pages"; "{n}" counts up through page numbers
    until a page adds nothing new, or by "step" from 0 for lists that count jobs: ?jobOffset=0, 6, 12...), for sites
    whose sitemaps don't list their jobs. A list page robots doesn't allow is not read."""
    found, step = [], emp.get("step")
    for page in emp["pages"]:
        for n in range(1, 101 if "{n}" in page else 2):
            address = page.format(n=(n - 1) * step if step else n)
            parts = urllib.parse.urlsplit(address)
            if not robots_allows(parts.path + (f"?{parts.query}" if parts.query else ""), rules):
                tally.failed(SourceError(f"robots.txt doesn't allow {parts.path}"))
                break
            try:
                text = http(address)
                tally.ok()
            except Exception as err:
                tally.failed(err)
                break
            links = [urllib.parse.urljoin(page, html.unescape(h)) for h in re.findall(r'href="?([^"\s>]+)', text)]
            new = [u for u in dict.fromkeys(links) if u not in found]
            found += new
            if not any(p.search(urllib.parse.urlsplit(u).path) for u in new for p in JOB_URL):
                break
    return found


def _sitemap_pages(base, maps, prefer, tally):
    """Every address in the site's sitemaps, following sitemap indexes (at most 60 sitemaps)."""
    found, todo, done = [], list(maps), set()
    while todo and len(done) < 60:
        sm = todo.pop(0)
        if sm in done:
            continue
        done.add(sm)
        try:
            xml = http(sm)
            tally.ok()
        except Exception as err:
            tally.failed(err)
            continue
        if "<sitemapindex" in xml:
            todo += [u for u in _locs(xml) if not prefer or prefer in u or not re.search(r"/[a-z]{2}/[a-z]{2}/", u)]
        else:
            found += _locs(xml)
    return found


def careers_site(emp, _queries):
    """Every job page on the employer's own careers site whose address matches JOB_URL. The config gives "careers"
    (the site's address) and may give "sitemaps" (otherwise the ones robots.txt lists), "pages" (the site's job list,
    for sites whose sitemaps don't list their jobs) and "prefer" (a part of the address to prefer when the same job
    is listed in several languages, e.g. "/us/en/") and "only" (the start of the address path every job page of this
    employer has, for a site several employers share, e.g. "/BH/"). Respects robots.txt and its Crawl-delay."""
    base = emp["careers"].rstrip("/")
    host = urllib.parse.urlsplit(base).hostname
    rules, delay, listed = _robots(base)
    if delay:
        set_gap(base, delay)
    prefer, jobs, tally = emp.get("prefer", ""), {}, _Tally(f"careers site {host}")
    if emp.get("pages"):
        urls = _listing_pages(emp, tally, rules)
    else:
        urls = _sitemap_pages(base, emp.get("sitemaps") or listed or [base + "/sitemap.xml"], prefer, tally)
    for url in urls:
        parts = urllib.parse.urlsplit(url)
        path = parts.path
        if not robots_allows(path + (f"?{parts.query}" if parts.query else ""), rules) or (
                emp.get("pages") and parts.hostname != host):
            continue
        if emp.get("only") and not path.startswith(emp["only"]):
            continue
        m = next((m for p in JOB_URL if (m := p.search(path))), None)
        if not m or "__" in m.group("id"):  # "__es-mx": the same job in another language
            continue
        jid = m.group("id")
        if jid in jobs and not (prefer and prefer in url and prefer not in jobs[jid][0]):
            continue
        title = re.sub(r"[-_+]+", " ", urllib.parse.unquote(m.group("slug"))).strip()
        jobs[jid] = (url, title)
    tally.check()
    if not jobs:
        raise SourceError(f"careers site {host}: no job pages found")
    return [{"key": f"cs:{host}:{jid}", "title": title, "loc": "", "url": url, "posted": "",
             "detail": (lambda u=url: careers_site_detail(u, emp))} for jid, (url, title) in jobs.items()]


MCLOUD = {  # Radancy's job search service behind some employers' careers sites: (address, page size)
    "internal": "https://jobsapi-internal.m-cloud.io/api/job?Organization={org}&Limit=100&offset={offset}"
                "&sortfield=open_date&sortorder=descending",
    "google": "https://jobsapi-google.m-cloud.io/api/job/search?companyName={org}&pageSize=100&offset={offset}"
              "&orderBy=posting_publish_time%20desc",
}


KIND = re.compile(r"full|part|prn|per diem|temporary|contract", re.I)   # full or part time, not working hours


def mcloud(emp, _queries):
    """Careers sites run on Radancy's job search service (config "mcloud": {"api": "internal" or "google", "org":
    the site's organisation, and "filter": the same filter the site's own search page adds}): the site's own search answers with every job and its whole ad, so no ad pages are
    fetched. Jobs in other countries are left out here."""
    cfg, jobs, tally = emp["mcloud"], {}, _Tally(f"job search {emp['name']}")
    for page in range(200):
        offset = page * 100 + (1 if cfg["api"] == "internal" else 0)   # the internal service counts from 1
        try:
            data = json.loads(http(MCLOUD[cfg["api"]].format(org=urllib.parse.quote(str(cfg["org"]), safe=""),
                                                             offset=offset) + cfg.get("filter", "")))
            tally.ok()
        except Exception as err:
            tally.failed(err)
            break
        batch = [r.get("job", r) for r in data.get("searchResults") or data.get("queryResult") or []]
        for j in batch:
            if j.get("primary_country") and not _in_country(j["primary_country"], emp):
                continue
            if not j.get("url"):
                continue   # a few Cleveland Clinic Abu Dhabi jobs have no page of their own on the site
            ad = "\n\n".join(strip_html(j.get(k) or "") for k in ("description", "level") if j.get(k))
            loc = ", ".join(x for x in (j.get("primary_city"), j.get("primary_state")) if x)
            jobs[str(j["id"])] = {
                "key": f"mc:{cfg['org']}:{j['id']}", "title": j.get("title", ""), "loc": loc, "url": j.get("url", ""),
                "posted": iso_date(j.get("open_date")), "text": clean_desc(ad), "time_type": next((j[k] for k in ("schedule", "employment_type") if KIND.search(str(j.get(k) or ""))), ""),
                "detail_country": country_code(j.get("primary_country") or "")}
        if len(batch) < 100 or offset + 100 > int(data.get("totalHits") or 0) + 1:
            break
    tally.check()
    if not jobs:
        raise SourceError(f"job search {emp['name']}: no jobs")
    return list(jobs.values())


# The reader for each "ats" value in an employer's config
SOURCES = {"workday": workday, "workday_filtered": workday, "greenhouse": greenhouse, "lever": lever,
           "smartrecruiters": smartrecruiters, "workable": workable, "ashby": ashby, "icims": icims, "oracle": oracle,
           "successfactors": successfactors, "phenom": phenom, "jibe": jibe, "amn": amn_permanent, "amazon": amazon,
           "eightfold": eightfold, "talentbrew": talentbrew, "careers_site": careers_site, "mcloud": mcloud}


def _national(name):
    """National boards that list many employers' ads (NHS Jobs, Job Bank) live in national.py, which uses the helpers
    here, so they are looked up when called."""
    def read(emp, queries):
        from onise.sources import national
        return getattr(national, name)(emp, queries)
    return read


SOURCES.update({"nhs_jobs": _national("nhs_jobs"), "nhs_scotland": _national("nhs_scotland"),
                "nhs_ni": _national("nhs_ni"), "wa_jobs": _national("wa_jobs"), "qld_smartjobs": _national("qld_smartjobs"),
                "nsw_health": _national("nsw_health"), "vic_careers": _national("vic_careers"), "nt_jobs": _national("nt_jobs"), "hnz_jobs": _national("hnz_jobs"),
                "rezoomo": _national("rezoomo"),
                "jobbank": _national("jobbank")})


def _lib(emp, queries):
    """Hiring systems read with the ats-scrapers library, plain requests only (ats_lib.py)."""
    from onise.sources import ats_lib
    return ats_lib.lib(emp, queries)


SOURCES["lib"] = _lib


def _inbox(emp, queries):
    """Ads another runner handed over (inbox.py)."""
    from onise.sources import inbox
    return inbox.inbox(emp, queries)


SOURCES["inbox"] = _inbox
