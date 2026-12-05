"""Readers for national job boards that list many employers' ads: NHS Jobs (England and Wales) and Canada's Job Bank.

Each posting carries its own employer in "company"; the board's config has "multi": true so the run matches every
posting's employer on the register on its own (see run.collect_boards). Readers only collect, never decide.
"""
import html
import re
import urllib.parse
import xml.etree.ElementTree as ET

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
