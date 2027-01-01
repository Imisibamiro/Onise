"""Readers for national job boards that list many employers' ads: NHS Jobs (England and Wales) and Canada's Job Bank.

Each posting carries its own employer in "company"; the board's config has "multi": true so the run matches every
posting's employer on the register on its own (see run.collect_boards). Readers only collect, never decide.
"""
import html
import json
import re
import time
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime

from onise.sources.boards import _Tally, iso_date
from onise.sources.web import SourceError, clean_desc, http, set_gap, stop_after, strip_html

# ---- NHS Jobs: the service's own public search feed (XML), then each ad page for the whole ad -----------------------
NHS_FEED = "https://www.jobs.nhs.uk/api/v1/search_xml?keyword={q}&page={page}&limit=100"
NHS_AD = "https://www.jobs.nhs.uk/candidate/jobadvert/{ref}"
NHS_MAX_PAGES = 100
# ads saved without their closing date before this time are read again once (see run.read_again)
TEXT_SINCE = "2026-12-05T00:00:00+00:00"


def _nhs_text(page):
    """The ad from "Job summary" to the employer's details, with the details block (pay scheme, band, salary,
    contract, working pattern) and the person specification kept, as plain text."""
    start = page.find(">Job summary<")
    if start < 0:
        raise SourceError("no job summary on the page")
    end = page.find(">Employer details<", start)
    body = page[page.rfind("<", 0, start):page.rfind("<", 0, end) if end > 0 else None]
    # the page repeats the job description and person specification for small screens: keep each paragraph once
    seen, keep = set(), []
    for para in strip_html(body).split("\n\n"):
        if para.strip() and para.strip() not in seen:
            seen.add(para.strip())
            keep.append(para)
    return clean_desc("\n\n".join(keep))


def _field(page, fid):
    m = re.search(r'id="' + fid + r'"[^>]*>(.*?)</p>', page, re.S)
    return html.unescape(re.sub(r"<[^>]+>|\s+", " ", m.group(1))).strip() if m else ""


def nhs_detail(url):
    page = http(url)
    text = _nhs_text(page)
    closes = _field(page, "closing_date")   # "The closing date is 13 December 2026", at the top of the ad
    if closes:
        text = f"{closes}\n\n{text}"
    kind = _field(page, "working_pattern") or _field(page, "contract_type")
    return text, "", url, kind, iso_date(_field(page, "date_posted")), "UK", ""


def nhs_jobs(emp, queries):
    set_gap(NHS_AD.format(ref="x"), float(emp.get("gap", 0.5)))
    tally, seen, out = _Tally("NHS Jobs feed"), set(), []
    for q in emp.get("queries") or queries:
        for page in range(1, NHS_MAX_PAGES + 1):
            try:
                root = ET.fromstring(http(NHS_FEED.format(q=urllib.parse.quote(q), page=page)))
                tally.ok()
            except Exception as err:  # noqa: BLE001
                tally.failed(err)
                break
            items = root.findall("vacancyDetails")
            for v in items:
                ref = (v.findtext("reference") or "").strip()
                if not ref or ref in seen:
                    continue
                seen.add(ref)
                url = NHS_AD.format(ref=urllib.parse.quote(ref))
                locs = [loc.text or "" for loc in v.iter("location")]
                out.append({"key": f"nhs:{ref}", "title": (v.findtext("title") or "").strip(),
                            "company": (v.findtext("employer") or "").strip(), "loc": locs[0] if locs else "",
                            "url": url, "posted": (v.findtext("postDate") or "")[:10],
                            # the feed's closing date only tells us when to read the ad again; the ad's words decide
                            "closes": (v.findtext("closeDate") or "")[:10], "refetch_before": TEXT_SINCE,
                            "detail": lambda u=url: nhs_detail(u)})
            if page >= int(root.findtext("totalPages") or 0) or not items:
                break
    tally.check()
    if not out:
        raise SourceError(f"NHS Jobs: no ads ({tally.bad} failed requests)")
    return out


# ---- NHS Scotland (Jobtrain): the site's own job cards, 12 at a time, then each ad page ----------------------------
SCOT = "https://apply.jobs.scot.nhs.uk"
SCOT_CARDS = SCOT + "/Home/_JobCard?Skip={skip}&what={q}"
SCOT_AD = SCOT + "/Job/JobDetail?JobId={id}"
SCOT_MAX = 3000   # cards per search term, a stop in case the site keeps answering


def _labels(page):
    """{"Employer (NHS Board)": "NHS Lothian", "Closing date": "18/12/2026", ...} from a card or an ad page, where
    each label ending in ':' is followed by its value."""
    lines = [html.unescape(s).strip() for s in re.sub(r"<[^>]+>", "\n", page).splitlines()]
    lines = [s for s in lines if s]
    return {a[:-1].strip(): b for a, b in zip(lines, lines[1:], strict=False) if a.endswith(":") and not b.endswith(":")}


def _uk_date(value):
    """'04/12/2026' (day first, as in the UK) -> '2026-12-04'."""
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", (value or "").strip())
    return f"{m[3]}-{int(m[2]):02d}-{int(m[1]):02d}" if m else ""


def scotland_detail(url):
    from onise.sources.boards import _inner
    page = http(url)
    body = _inner(page, 'id="Media_Rich_Advert"')
    if not body:
        raise SourceError("no advert on the page")
    f = _labels(page[:page.find('id="Media_Rich_Advert"')])
    text = clean_desc(strip_html(body))
    if f.get("Job closing date"):   # the page's own words, above the advert
        text = f"Job closing date: {f['Job closing date']}\n\n{text}"
    kind = ", ".join(x for x in (f.get("Employment type"), f.get("Hours Per Week") and f"{f['Hours Per Week']} hours per week") if x)
    return text, f.get("Location", ""), url, kind, _uk_date(f.get("Job posted date")), "UK", ""


def nhs_scotland(emp, queries):
    set_gap(SCOT, float(emp.get("gap", 0.5)))
    tally, seen, out = _Tally("NHS Scotland job cards"), set(), []
    for q in emp.get("queries") or queries:
        skip = 0
        while skip < SCOT_MAX:
            try:
                page = http(SCOT_CARDS.format(skip=skip, q=urllib.parse.quote(q)))
                tally.ok()
            except Exception as err:  # noqa: BLE001
                tally.failed(err)
                break
            ids = list(dict.fromkeys(re.findall(r"JobDetail\?JobId=(\d+)", page)))
            if not ids:
                break
            cuts = [page.find(f"JobId={i}") for i in ids] + [len(page)]
            for jid, a, b in zip(ids, cuts, cuts[1:], strict=False):
                if jid in seen:
                    continue
                seen.add(jid)
                card = page[a:b]
                f = _labels(card)
                words = [html.unescape(s).strip() for s in re.sub(r"<[^>]+>", "\n", card[card.find(">") + 1:]).splitlines()]
                heading = next((s for s in words if s), "")   # the card's first text: "266709 (KA)  Deputy Charge Nurse"
                title = re.sub(r"^[A-Za-z]{0,4}\d{3,}\s*(\([^)]*\))?\s*", "", heading).strip()   # without "266709 (KA)" or "AJ264378"
                url = SCOT_AD.format(id=jid)
                out.append({"key": f"scot:{jid}", "title": title, "company": f.get("Employer (NHS Board)", ""),
                            "loc": f.get("Location", ""), "url": url, "posted": _uk_date(f.get("Live date")),
                            "closes": _uk_date(f.get("Closing date")), "detail": lambda u=url: scotland_detail(u)})
            skip += len(ids)
    tally.check()
    if not out:
        raise SourceError(f"NHS Scotland: no ads ({tally.bad} failed requests)")
    return out


# ---- HSC Jobs (Northern Ireland): every HSC trust's ads, each list on one page ----------------------------------------
# Each row links to its employer's number, named in the site's own employer list; the ad page has the ad's details and
# notes (the full job description is on the application site).
NI = "https://jobs.hscni.net"
NI_LISTS = ("/Search?SearchCatID=66", "/Search?keyword={q}")   # Nursing & Midwifery, then searches for other categories


def _ni_date(s, fmt):
    try:
        return datetime.strptime(re.sub(r"\s+", " ", s or "").strip(), fmt).date().isoformat()
    except ValueError:
        return ""


def ni_detail(url):
    page = http(url)
    start, end = page.find('<h1 class="job-title-details"'), page.find("<h2>Apply and Job Description</h2>")
    if start < 0:
        raise SourceError("no advert on the page")
    ad = re.sub(r'(?s)<span class="small small_thin_grey">.*?</span>', "", page[start:end if end > start else None])
    text = clean_desc(strip_html(re.sub(r"(?i)<br\s*/?>", " ", ad)))
    opened = re.search(r"Opening date:</strong>\s*(\d{2}/\d{2}/\d{2})", page)
    kind = re.search(r"Contract Type:\s*</strong>\s*([^<]+)", page)
    return text, "", url, kind.group(1).strip() if kind else "", _ni_date(opened.group(1), "%d/%m/%y") if opened else "", "UK", ""


def nhs_ni(emp, queries):
    set_gap(NI, float(emp.get("gap", 1)))
    tally, seen, out = _Tally("HSC Jobs lists"), set(), []
    for path in NI_LISTS:
        for q in ([""] if "{q}" not in path else emp.get("queries") or queries):
            try:
                page = http(NI + path.format(q=urllib.parse.quote(q)))
                tally.ok()
            except Exception as err:  # noqa: BLE001
                tally.failed(err)
                continue
            select = re.search(r'(?s)name="SearchOrgID"[^>]*>(.*?)</select>', page)
            orgs = {v: html.unescape(n).strip() for v, n in re.findall(r'<option value="(\d+)">([^<]+)</option>',
                                                                       select.group(1) if select else "")}
            for row in re.findall(r'(?s)<article class="job-result.*?</article>', page):
                link = re.search(r'href="(/Job/(\d+)/[^"]*)">(.*?)</a>', row)
                if not link or link.group(2) in seen:
                    continue
                seen.add(link.group(2))
                org = re.search(r'href="/Organisation/Detail/(\d+)', row)
                loc = re.search(r"(?s)<strong>Location: </strong>(.*?)</li>", row)
                closes = re.search(r"(?s)<strong>Closing:</strong>\s*([A-Za-z]{3}, \d{1,2} [A-Za-z]+ \d{4})", row)
                title = re.sub(r"^[A-Za-z]{2,8}\s*_\s*", "", html.unescape(strip_html(link.group(3))).strip())   # without "WHSCT_"
                url = NI + link.group(1)
                out.append({"key": f"hscni:{link.group(2)}", "title": title,
                            "company": orgs.get(org.group(1), "") if org else "",
                            "loc": html.unescape(strip_html(loc.group(1))).strip() if loc else "", "url": url, "posted": "",
                            "closes": _ni_date(closes.group(1), "%a, %d %B %Y") if closes else "",
                            "detail": lambda u=url: ni_detail(u)})
    tally.check()
    if not out:
        raise SourceError(f"HSC Jobs: no ads ({tally.bad} failed requests)")
    return out


# ---- WA Government Jobs (Western Australia): every state agency's ads, the WA health services' among them -----------
# WA Health's own job site turns all readers away (robots.txt); this board lists the same ads and allows reading them.
# The board names itself as the hiring organisation, so each ad's employer is its "Department" line
# ("North Metropolitan Health Service"), matched like any other employer: never assumed from the board.
WA = "https://search.jobs.wa.gov.au"
WA_MAX = 400   # ad pages read per run at most


def _wa_field(page, name):
    """The text of one of the ad's detail lines (class "job-component-<name>": department, location, closing-at)."""
    m = re.search(r'class="[^"]*job-component-' + name + r'">.*?<span[^>]*>(.*?)</span>', page, re.S)
    return re.sub(r"\s+", " ", html.unescape(strip_html(m.group(1)))).strip() if m else ""


def wa_jobs(emp, _queries):
    from onise.sources.boards import _robots, posting_detail, posting_in, robots_allows
    from onise.sources.snapshot import title_pattern
    rules, delay, _maps = _robots(WA)
    set_gap(WA, max(float(delay or 0), float(emp.get("gap", 5))))
    from onise import doctors
    wanted = re.compile(title_pattern())   # nurses' titles; doctors' titles are checked one by one (doctors.match)
    try:
        sitemap = http(WA + "/sitemap.xml")
    except Exception as err:  # noqa: BLE001
        raise SourceError(f"WA Government Jobs: sitemap: {err.__class__.__name__}") from err
    urls = [html.unescape(u) for u in re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", sitemap)]
    tally, out = _Tally("WA Government Jobs ads"), []
    for url in urls:
        path = urllib.parse.urlsplit(url).path
        if not path.startswith("/jobs/") or not robots_allows(path, rules):
            continue
        slug = path.rsplit("/", 1)[-1].replace("-", " ").lower()
        if not wanted.search(slug) and not doctors.match(slug):
            continue   # the address starts with the title: only our roles' ads (nurses and doctors) are opened
        if len(out) >= WA_MAX:
            break
        try:
            page = http(url)
        except Exception as err:  # noqa: BLE001
            tally.failed(err)
            continue
        item = posting_in(page)
        if not item:
            tally.failed(SourceError("no job data on the page"))
            continue
        tally.ok()
        text, loc, _ext, kind, posted, _ctry = posting_detail(url, item)
        closes = _wa_field(page, "closing-at")
        if closes:   # the page's own words, above the ad: "Closing at: Dec 18 2026 - 16:00 AWST"
            text = f"{closes}\n\n{text}"
        title = re.sub(r"^[A-Z0-9]{5,}\s+", "", strip_html(item.get("title") or "")).strip()   # without "SCGOPHCG"
        jid = (item.get("identifier") or {}).get("value") or path.rsplit("/", 1)[-1]
        out.append({"key": f"wajobs:{jid}", "title": title, "company": _wa_field(page, "department"),
                    "loc": _wa_field(page, "location") or loc, "url": url, "posted": posted, "text": text,
                    "time_type": kind})
    tally.check()
    if not out:
        raise SourceError(f"WA Government Jobs: no ads of our roles ({tally.bad} failed requests)")
    return out


# ---- Queensland Government SmartJobs: every state agency's ads, Queensland Health's among them ---------------------
# Search result pages by plain link, 20 a page; each row gives the title and the organisation ("..., Queensland
# Health"), matched like any other employer, and the ad page holds the ad and its details table.
QLD = "https://smartjobs.qld.gov.au/jobtools/"
QLD_SEARCH = QLD + "jncustomsearch.searchResults?in_organid=14904&in_skills={q}&in_orderby=1&in_pg={pg}&in_nav=next_set"
QLD_AD = QLD + "jncustomsearch.viewFullSingle?in_organid=14904&in_jnCounter={id}"
QLD_MAX = 1500   # result rows read per query at most


def qld_detail(url):
    page = http(url)
    start, end = page.find('<div id="person"'), page.find('<div id="documents"')
    if start < 0:
        raise SourceError("no advert on the page")
    ad = re.sub(r"(?s)<!--.*?-->|-->", "", page[start:end if end > start else None])
    text = clean_desc(strip_html(re.sub(r"</t[hd]>", "\n", ad)))
    return text, "", url, "", "", "AU", ""


QLD_RETRY_WAITS = (5, 20)   # seconds before a short results page is asked for again


def _qld_page(q, pg):
    """(the page's rows, the total it states or None, whether it holds every row it should). The site has answered with a
    page without rows in the middle of a list (1 Jan 2027: 110 jobs read of about 460), so each page is checked
    against the total it states itself, and a short one is asked for again."""
    for wait in (*QLD_RETRY_WAITS, None):
        page = http(QLD_SEARCH.format(q=urllib.parse.quote(q), pg=pg))
        results = page.partition('class="search-results jobs">')[2].partition("</ol>")[0]
        rows = re.split(r"<li>\s*<h3>", results)[1:]   # one result each
        m = re.search(r"of <strong>([\d,]+)</strong> matching", page)
        total = int(m.group(1).replace(",", "")) if m else None
        if total is not None:
            whole = len(rows) >= min(20, total - pg)
        else:   # a search that finds nothing says so; "nurse" always finds some
            whole = pg == 0 and not rows and q != "nurse" and "did not match any jobs" in page
        if whole or wait is None:
            return rows, total, whole
        time.sleep(wait)


def qld_smartjobs(emp, queries):
    set_gap("https://smartjobs.qld.gov.au/", float(emp.get("gap", 1)))
    tally, seen, out, cut_short = _Tally("Queensland SmartJobs result pages"), set(), [], []
    for q in emp.get("queries") or queries:
        pg = 0
        while pg < QLD_MAX:
            try:
                rows, total, whole = _qld_page(q, pg)
                if not whole:
                    raise SourceError(f"{len(rows)} rows at {pg} of {total if total is not None else 'an unknown total'}")
                tally.ok()
            except Exception as err:  # noqa: BLE001
                tally.failed(err)
                cut_short.append(q)
                break
            for row in rows:
                jid = re.search(r"in_jnCounter=(\d+)", row)
                head = re.search(r'(?s)class="result-title"><strong>(.*?)</strong>(.*?)</span>', row)
                if not jid or not head or jid.group(1) in seen:
                    continue
                seen.add(jid.group(1))
                if re.search(r"position withdrawn", head.group(1), re.I):
                    continue   # "**POSITION WITHDRAWN** Clinical Nurse ...": no longer open
                loc = re.search(r'(?s)class="locality">(.*?)</strong>', row)
                closes = re.search(r'class="date-closes" datetime="(\d{4}-\d{2}-\d{2})', row)
                url = QLD_AD.format(id=jid.group(1))
                out.append({"key": f"qld:{jid.group(1)}", "title": html.unescape(strip_html(head.group(1))).strip(),
                            "company": html.unescape(strip_html(head.group(2))).strip(" ,"),
                            "loc": html.unescape(strip_html(loc.group(1))).strip() if loc else "", "url": url,
                            "posted": "", "closes": closes.group(1) if closes else "",
                            "detail": lambda u=url: qld_detail(u)})
            pg += 20
            if not total or pg >= total:
                break   # the last page (the page links show only ten pages at a time)
    tally.check()
    if not out:
        raise SourceError(f"Queensland SmartJobs: no ads ({tally.bad} failed requests)")
    if cut_short:
        # a search that stopped part way would drop every job after the failed page (222 listings on 20 Dec 2026):
        # the board counts as failed instead, so it is asked once more and, failing that, its last good list is kept
        raise SourceError(f"Queensland SmartJobs: {len(cut_short)} of the searches stopped part way "
                          f"(last: {tally.last}); the list would be incomplete")
    return out


# ---- NSW Health careers: every NSW public health service's ads (local health districts, NSW Ambulance, ...) ----------
# The search page gives a search id and a token; the result pages (10 rows each) come from a POST that needs both and
# the session cookie, so this reader keeps its own cookies. Each row gives the title, the health service, the place and
# the category; the ad page (plain HTML, no cookie needed) holds the whole ad, its pay, type and closing date.
NSW = "https://jobs.health.nsw.gov.au"
NSW_RESULTS = NSW + "/ajax/content/job_results?JobSearch.id={sid}&page_index={pg}&site-name=default1309&include_site=true"
NSW_MAX_PAGES = 400   # 10 rows a page; the site had 135 pages on 20 Dec 2026


def _nsw_opener():
    import http.cookiejar
    import urllib.request
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def _nsw_open(opener, url, headers=None, post=False):
    """(final address, body) through the reader's own cookie session, paced like every other request to the site."""
    import urllib.request

    from onise.sources.web import UA, _pace
    _pace(url)
    req = urllib.request.Request(url, data=b"" if post else None, headers={"User-Agent": UA, **(headers or {})})
    with opener.open(req, timeout=30) as r:
        return r.geturl(), r.read().decode("utf-8", "replace")


def _nsw_rows(result):
    """[(id, url, title, company, loc, category)] from one result page's HTML."""
    out = []
    for row in re.split(r'class="job_list_row', result)[1:]:
        link = re.search(r'<a href="(https://jobs\.health\.nsw\.gov\.au/jobs/[^"]*?-(\d+))"[^>]*class="job_link[^"]*">(.*?)</a>', row, re.S)
        if not link:
            continue
        def part(rx, row=row):
            m = re.search(rx, row, re.S)
            return re.sub(r"\s+", " ", html.unescape(strip_html(m.group(1)))).strip() if m else ""
        place = part(r'<span class="location">(.*?)</span>')
        # "Metford, The Maitland Hospital | Hunter and 1 additional location": the town, in NSW
        town = re.split(r"\s*[|,]\s*", place)[0].strip()
        out.append((link.group(2), link.group(1), html.unescape(strip_html(link.group(3))).strip(),
                    part(r'<p class="jlr_company">(.*?)</p>'), f"{town}, NSW" if town else "NSW",
                    part(r'<span class="category">(.*?)</span>')))
    return out


def nsw_detail(url):
    page = http(url)
    start = page.find('<div class="job_description"')
    end = page.find('<div id="footer"', start)
    if start < 0:
        raise SourceError("no advert on the page")
    return clean_desc(strip_html(page[start:end if end > start else None])), "", url, "", "", "AU", ""


def nsw_health(emp, _queries):
    set_gap(NSW, float(emp.get("gap", 1)))
    opener = _nsw_opener()
    tally, seen, out = _Tally("NSW Health result pages"), set(), []
    try:
        where, page = _nsw_open(opener, NSW + "/jobs/search")
    except Exception as err:  # noqa: BLE001
        raise SourceError(f"NSW Health: search page: {err.__class__.__name__}") from err
    sid = re.search(r"/jobs/search/(\d+)", where)
    token = re.search(r'id\s*=\s*"tsstoken"\s+value\s*=\s*"([^"]+)"', page)
    if not sid or not token:
        raise SourceError("NSW Health: no search id or token on the search page")
    head = {"X-Requested-With": "XMLHttpRequest", "tss-token": token.group(1), "Referer": where,
            "Accept": "application/json, text/javascript, */*; q=0.01"}
    for pg in range(1, NSW_MAX_PAGES + 1):
        try:
            _u, body = _nsw_open(opener, NSW_RESULTS.format(sid=sid.group(1), pg=pg), head, post=True)
            rows = _nsw_rows(json.loads(body).get("Result") or "")
            tally.ok()
        except Exception as err:  # noqa: BLE001
            tally.failed(err)
            break
        new = [r for r in rows if r[0] not in seen]
        if not new:
            break   # past the last page
        for jid, url, title, company, loc, category in new:
            seen.add(jid)
            out.append({"key": f"nsw:{jid}", "title": title, "company": company, "loc": loc, "url": url, "posted": "",
                        "category": category, "detail": lambda u=url: nsw_detail(u)})
    tally.check()
    if not out:
        raise SourceError(f"NSW Health: no ads ({tally.bad} failed requests)")
    return out


# ---- Careers.vic (Victorian Government): every Victorian public health service's ads beside the other agencies' ----
# Result pages by plain link, 15 rows each, for the "Medicine, nursing and midwifery" occupation and each search term;
# each row gives the title, the organisation, the work type, the region and the closing date. The ad page holds an
# overview (work type, salary, grade, location) and the ad.
VIC = "https://www.careers.vic.gov.au"
VIC_LISTS = ["occupation%5B0%5D=6307"]   # Medicine, nursing and midwifery; the search terms are added after it
VIC_MAX_PAGES = 60   # per list; 15 rows a page


def _vic_rows(page):
    """[(slug, title, organisation, {label: value})] from one result page."""
    out = []
    for part in page.split('class="rpl-text-link rpl-u-focusable-inline" href="/job/')[1:]:
        slug = part.split('"', 1)[0]
        lines = [x.strip() for x in html.unescape(re.sub(r"<[^>]+>", "\n", part[:6000])).split("\n") if x.strip()][1:]
        if len(lines) < 2:
            continue
        fields = {lines[i].rstrip(":"): lines[i + 1] for i in range(2, len(lines) - 1) if lines[i].endswith(":")}
        out.append((slug, lines[0], lines[1], fields))
    return out


def vic_detail(url):
    page = http(url)
    start = page.find("<h2>Overview</h2>")
    desc = page.find("field--name-description", start)
    if start < 0 or desc < 0:
        raise SourceError("no advert on the page")
    end = page.find("</rpl-page-component>", desc)
    text = clean_desc(strip_html(page[start:end if end > 0 else None]))
    closes = re.search(r"<h4[^>]*>\s*(Applications close [^<]+?)\s*</h4>", page)
    if closes:   # the site's own line beside the Apply button: "Applications close Thursday 7 January 2027 at 11.59pm"
        text = f"{html.unescape(closes.group(1)).strip()}\n\n{text}"
    return text, "", url, "", "", "AU", ""


def vic_careers(emp, queries):
    set_gap(VIC, float(emp.get("gap", 1)))
    tally, seen, out = _Tally("Careers.vic result pages"), set(), []
    skip = {n.lower() for n in emp.get("skip") or []}
    lists = VIC_LISTS + [f"keywords={urllib.parse.quote_plus(q)}" for q in emp.get("queries") or queries]
    for what in lists:
        for pg in range(VIC_MAX_PAGES):
            try:
                rows = _vic_rows(http(f"{VIC}/jobs?{what}&page={pg}"))
                tally.ok()
            except Exception as err:  # noqa: BLE001
                tally.failed(err)
                break
            new = [r for r in rows if r[0] not in seen]
            if not new:
                break   # past the last page
            for slug, title, org, fields in new:
                seen.add(slug)
                if org.lower() in skip:
                    continue   # an employer whose own careers site we read: its ads come from there
                url = f"{VIC}/job/{slug}"
                closes = ""
                try:   # "Sunday 10 January 2027"
                    closes = datetime.strptime(fields.get("Applications close", ""), "%A %d %B %Y").date().isoformat()
                except ValueError:
                    pass
                region = fields.get("Location", "")
                out.append({"key": f"vic:{slug.rsplit('-', 1)[-1]}", "title": title, "company": org,
                            "loc": f"{region}, VIC" if region else "VIC", "url": url, "posted": "", "closes": closes,
                            "time_type": fields.get("Work Type", ""), "detail": lambda u=url: vic_detail(u)})
    tally.check()
    if not out:
        raise SourceError(f"Careers.vic: no ads ({tally.bad} failed requests)")
    return out


# ---- NT Government jobs (jobs.nt.gov.au): NT Health's ads ("Department of Health") beside the other agencies -------
# One search (a JSON POST with an empty form) returns every open vacancy with its title, agency, places and closing
# date; the ad page (plain HTML) holds the vacancy's details, objective and instructions.
NT = "https://jobs.nt.gov.au"
NT_FORM = {k: None for k in ("VacancyNumber", "Keyword", "SelectedAgencyList", "SelectedCategoryList",
                             "SelectedLocationsList", "RemunerationRangeFrom", "RemunerationRangeTo",
                             "SelectedVacanycyType", "DateAdvertisedAfter", "SalaryRangeFrom", "SalaryRangeTo",
                             "JobAlertID", "JobAlertName", "EmailAlert")}


def nt_detail(url):
    page = http(url)
    start = page.find(">Back to Job Search<")
    end = page.find("<span>Attachments</span>", start)
    if start < 0:
        raise SourceError("no advert on the page")
    if end > 0:
        end = page.rfind('<div class="form-group"', start, end)
    start = page.find("</a>", start) + len("</a>")
    return clean_desc(strip_html(page[start:end if end > start else None])), "", url, "", "", "AU", ""


def nt_jobs(emp, _queries):
    set_gap(NT, float(emp.get("gap", 1)))
    try:
        res = json.loads(http(NT + "/Home/Search", data=NT_FORM, headers={"X-Requested-With": "XMLHttpRequest"}))
    except Exception as err:  # noqa: BLE001
        raise SourceError(f"NT Government jobs: search: {err.__class__.__name__}") from err
    out = []
    for v in res.get("data") or []:
        if v.get("isCanceled") or not v.get("rtfId"):
            continue
        closes = ""
        try:   # "21/12/2026"
            closes = datetime.strptime(v.get("closingDate") or "", "%d/%m/%Y").date().isoformat()
        except ValueError:
            pass
        places = [p.strip() for p in (v.get("locations") or "").split(",") if p.strip()]
        url = f"{NT}/Home/JobDetails?rtfId={v['rtfId']}"
        out.append({"key": f"nt:{v['rtfId']}", "title": re.sub(r"\s+", " ", v.get("jobTitle") or "").strip(),
                    "company": (v.get("agency") or "").strip(), "loc": f"{places[0]}, NT" if places else "NT", "url": url,
                    "posted": "", "closes": closes, "time_type": v.get("vacancyType") or "",
                    "detail": lambda u=url: nt_detail(u)})
    if not out:
        raise SourceError("NT Government jobs: no vacancies in the answer")
    return out


# ---- Health New Zealand (jobs.tewhatuora.govt.nz): PeopleScout "jobtools", organisation 19739 -----------------------
# One public JSON request (the board's own search page uses it) lists every open job with its title, district (agency),
# region, town, posted and closing dates and link; each ad is a plain HTML page whose ad sits in "jobDesc".
HNZ = "https://jobs.tewhatuora.govt.nz"
HNZ_LIST = (HNZ + "/jobtools/jn_search_xml.pr_get_jobad_search_filters?in_filter_search=Y&in_organid=19739"
            "&in_orderby=originaldate%20desc&in_jobDate=All&in_exact_phrase_match=Y&in_maxrows=5000")
# the board's region names -> ISO 3166-2:NZ codes (countries.json); "Nelson - Marlborough" is one Health NZ district
HNZ_REGIONS = {"northland": "NTL", "auckland": "AUK", "waikato": "WKO", "bay of plenty": "BOP", "lakes": "BOP",
               "gisborne": "GIS", "tairawhiti": "GIS", "hawkes bay": "HKB", "hawke's bay": "HKB", "taranaki": "TKI",
               "manawatu - whanganui": "MWT", "manawatu-whanganui": "MWT", "whanganui": "MWT", "midcentral": "MWT",
               "wellington": "WGN", "wairarapa": "WGN", "tasman": "TAS", "nelson": "NSN", "marlborough": "MBH",
               "west coast": "WTC", "canterbury": "CAN", "south canterbury": "CAN", "otago": "OTA", "southland": "STL"}
HNZ_MARLBOROUGH = re.compile(r"\b(blenheim|marlborough|picton|wairau)\b", re.I)
HNZ_NOT_A_TOWN = re.compile(r"all locations|work from where you are|various|multiple|aotearoa|new zealand", re.I)


def _hnz_region(region, town):
    r = (region or "").strip().lower().replace("\u0101", "a")
    if r == "nelson - marlborough":
        return "MBH" if HNZ_MARLBOROUGH.search(town or "") else "NSN"
    return HNZ_REGIONS.get(r, "")


def hnz_detail(url):
    page = http(url)
    start = page.find('class="col-lg-9 jobDesc"')
    if start < 0:
        raise SourceError("no advert on the page")
    end = page.find('class="col-lg-3 jobDetails"', start)
    body = page[page.find(">", start) + 1:page.rfind("<", start, end) if end > 0 else None]
    return clean_desc(strip_html(body)), "", url, "", "", "NZ", ""


def hnz_jobs(emp, _queries):
    set_gap(HNZ, float(emp.get("gap", 1)))
    try:
        res = json.loads(http(HNZ_LIST))
        rows = res["RASP"]["JOBS"][0]["jobs"]
    except Exception as err:  # noqa: BLE001
        raise SourceError(f"Health NZ jobs: list: {err.__class__.__name__}") from err
    out = []
    for v in rows:
        href = html.unescape(v.get("href") or "").split("&in_orderby")[0]
        if not href:
            continue
        url = HNZ + (href if href.startswith("/") else "/jobtools/" + href)
        m = re.search(r"in_jnCounter=(\d+)", href)
        key = "hnz:" + (m.group(1) if m else href.rstrip("/").split("/")[-1])
        town = (v.get("location") or "").strip()
        region = _hnz_region(v.get("region"), town)
        town = "" if HNZ_NOT_A_TOWN.search(town) else town
        place = ", ".join(dict.fromkeys(x for x in (town, (v.get("region") or "").strip()) if x and not HNZ_NOT_A_TOWN.search(x)))
        out.append({"key": key, "title": re.sub(r"\s+", " ", html.unescape(v.get("positionTitle") or "")).strip(),
                    "company": re.sub(r"\s+", " ", html.unescape(v.get("agency") or "Health New Zealand")).strip(),
                    "loc": f"{place}, New Zealand" if place else "New Zealand", "region": region, "city": town,
                    "url": url, "posted": iso_date(v.get("dateposted")), "closes": iso_date(v.get("closedate")),
                    "time_type": v.get("jobtype") or "", "detail": lambda u=url: hnz_detail(u)})
    if not out:
        raise SourceError("Health NZ jobs: no vacancies in the answer")
    return out


# ---- Rezoomo (Ireland): each health employer's public job list, whole ads included ----------------------------------
# The HSE regions and most Irish voluntary hospitals post on Rezoomo. The company page's own request answers with every
# public job and its whole ad, so no ad pages are fetched. "internal" jobs (open to staff only) are left out.
RZ = "https://www.rezoomo.com"
RZ_API = RZ + "/index.cfm?action=api.front.company.getCompanyJobsExternal"
RZ_PAGE = 100
IE_COUNTIES = {"carlow": "CW", "cavan": "CN", "clare": "CE", "cork": "C", "donegal": "DL", "dublin": "D", "galway": "G",
               "kerry": "KY", "kildare": "KE", "kilkenny": "KK", "laois": "LS", "leitrim": "LM", "limerick": "L",
               "longford": "LD", "louth": "LH", "mayo": "MO", "meath": "MH", "monaghan": "MN", "offaly": "OY",
               "roscommon": "RN", "sligo": "SO", "tipperary": "T", "waterford": "W", "westmeath": "WH", "wexford": "WX",
               "wicklow": "WW"}
IE_TOWNS = {"tullamore": "OY", "portlaoise": "LS", "mullingar": "WH", "navan": "MH", "naas": "KE", "letterkenny": "DL",
            "castlebar": "MO", "drogheda": "LH", "dundalk": "LH", "ennis": "CE", "nenagh": "T", "clonmel": "T",
            "tralee": "KY", "killarney": "KY", "ballinasloe": "G", "tallaght": "D", "blanchardstown": "D",
            "beaumont": "D", "kells": "MH", "cashel": "T", "bantry": "C", "mallow": "C", "athlone": "WH",
            "newcastle west": "L", "birr": "OY", "ardee": "LH", "crumlin": "D", "temple street": "D", "swords": "D"}


def _ie_county(place):
    low = (place or "").lower()
    for name, code in list(IE_COUNTIES.items()) + list(IE_TOWNS.items()):
        if re.search(r"\b" + re.escape(name) + r"\b", low):
            return code
    return ""


def _rz_date(value):
    try:
        return datetime.strptime((value or "").strip(), "%B, %d %Y %H:%M:%S").date().isoformat()
    except ValueError:
        return ""


def rezoomo(emp, _queries):
    """Every public job of each Rezoomo company in the config's "companies" ({company address: employer name})."""
    set_gap(RZ, float(emp.get("gap", 1)))
    out, tally = [], _Tally(f"Rezoomo {emp['name']}")
    for slug, name in emp["companies"].items():
        for page in range(1, 21):
            form = urllib.parse.urlencode({"action": "api.front.company.getCompanyJobsExternal", "companyUrl": slug,
                                           "callType": "init", "queryFilters": "{}", "queryParams": "{}",
                                           "page": page, "perPage": RZ_PAGE}).encode()
            try:
                res = json.loads(http(RZ_API, data=form, headers={"Content-Type": "application/x-www-form-urlencoded"}))
                rows = (res.get("data") or {}).get("jobs") or [] if res.get("success") else None
                if rows is None:
                    raise SourceError(f"answer for {slug} was not a success")
                tally.ok()
            except Exception as err:  # noqa: BLE001
                tally.failed(err)
                break
            for v in rows:
                if "public" not in (v.get("scope") or []) or not v.get("isPublished", True) or not v.get("id"):
                    continue
                url = f"{RZ}/job/{v['id']}/"
                place = re.sub(r"(^|,\s*)Ireland\s*$", "", (v.get("location") or "").strip()).strip(", ")
                text = clean_desc(v.get("description") or "")
                closes = _rz_date(v.get("expireDate")) if v.get("showClosingDate") else ""
                out.append({"key": f"rz:{v['id']}", "title": re.sub(r"\s+", " ", html.unescape(v.get("name") or "")).strip(),
                            "company": name, "loc": f"{place}, Ireland" if place else "Ireland",
                            "region": _ie_county(place), "city": (v.get("loc") or place.split(",")[0]).strip(),
                            "url": url, "posted": _rz_date(v.get("postDate")), "closes": closes,
                            "time_type": ", ".join(v.get("type") or []),
                            "detail": (lambda t=text, u=url: (t, "", u, "", "", "IE", ""))})
            if len(rows) < RZ_PAGE:
                break
    tally.check()
    if not out:
        raise SourceError(f"Rezoomo {emp['name']}: no public jobs")
    return out


# ---- Job Bank (Canada): search result pages, then each ad posted on Job Bank itself --------------------------------
JOBBANK = "https://www.jobbank.gc.ca"
JB_SEARCH = JOBBANK + "/jobsearch/jobsearch?searchstring={q}&sort=D&page={page}"
JB_MAX_PAGES = 60
JB_ARTICLE = re.compile(r'<article id="article-(\d+)".*?</article>', re.S)
JB_LOC = re.compile(r"^(.*?)\s*\(([A-Z]{2})\)$")


def _li(article, cls):
    m = re.search(r'<li class="' + cls + r'"[^>]*>(.*?)</li>', article, re.S)
    if not m:
        return ""
    raw = re.sub(r'<span class="wb-inv">[^<]*</span>', " ", m.group(1))
    return html.unescape(re.sub(r"<[^>]+>|\s+", " ", raw)).strip()


def jobbank_detail(url):
    page = http(url)
    start = page.find('class="subtitle">Job details<')
    end = page.find("<h3>Advertised until</h3>", start)
    if start < 0:
        raise SourceError("no job details on the page")
    body = page[page.rfind("<", 0, start):end if end > 0 else None]
    text = clean_desc(strip_html(body))
    until = re.search(r'<h3>Advertised until</h3>\s*<p property="validThrough">\s*(\d{4}-\d{2}-\d{2})', page)
    if until:   # the last day the ad runs, in the page's own words, kept first so it is never cut off
        text = f"Advertised until\n{until.group(1)}\n\n{text}"
    return text, "", url, "", "", "CA", ""


def jobbank(emp, queries):
    """Only ads posted on Job Bank itself: the rest are copies of other sites' ads (Indeed and others), with no ad text."""
    set_gap(JOBBANK, 5)   # the site's robots.txt Crawl-delay
    stop_after(JOBBANK, 60 * emp.get("minutes", 150))   # at 5 seconds a page, ads not read in time come next run
    tally, seen, out = _Tally("Job Bank search"), set(), []
    for q in emp.get("queries") or queries:
        for page in range(1, JB_MAX_PAGES + 1):
            try:
                text = http(JB_SEARCH.format(q=urllib.parse.quote_plus(q), page=page))
                tally.ok()
            except Exception as err:  # noqa: BLE001
                tally.failed(err)
                break
            arts = list(JB_ARTICLE.finditer(text))
            new = 0
            for m in arts:
                jid, a = m.group(1), m.group(0)
                if jid in seen:
                    continue
                seen.add(jid)
                new += 1
                if "postedonJB" not in a:
                    continue
                t = re.search(r'class="noctitle">(.*?)</span>', a, re.S)
                title = html.unescape(re.sub(r"<[^>]+>|\s+", " ", t.group(1))).strip() if t else ""
                where = _li(a, "location")
                lm = JB_LOC.match(where)
                url = f"{JOBBANK}/jobsearch/jobposting/{jid}"
                out.append({"key": f"jb:{jid}", "title": title, "company": _li(a, "business"),
                            "loc": f"{lm.group(1)}, {lm.group(2)}" if lm else where, "url": url,
                            "posted": iso_date(_li(a, "date")), "refetch_before": TEXT_SINCE,
                            "detail": lambda u=url: jobbank_detail(u)})
            if len(arts) < 25 or not new:
                break
    tally.check()
    if not out:
        raise SourceError(f"Job Bank: no ads posted on Job Bank ({tally.bad} failed requests)")
    return out
