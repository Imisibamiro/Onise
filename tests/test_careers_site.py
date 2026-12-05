"""Employers' own careers sites read from their sitemaps, against a pretend site (made-up addresses)."""
import json

import pytest

from onise.sources import boards, web

SITE = "https://careers.demosite.org"
ROBOTS = "User-agent: *\nDisallow: /search-jobs/\nCrawl-delay: 3\nSitemap: https://careers.demosite.org/sitemap_index.xml\n"
INDEX = """<sitemapindex><sitemap><loc>https://careers.demosite.org/us/en/sitemap1.xml</loc></sitemap>
<sitemap><loc>https://careers.demosite.org/de/de/sitemap1.xml</loc></sitemap></sitemapindex>"""
US = """<urlset>
<url><loc>https://careers.demosite.org/us/en/job/R100/Registered-Nurse-RN-ICU-Nights</loc></url>
<url><loc>https://careers.demosite.org/us/en/job/R101/Payroll-Clerk</loc></url>
<url><loc>https://careers.demosite.org/job/springfield/staff-nurse-med-surg/4751/9001</loc></url>
<url><loc>https://careers.demosite.org/charge-nurse/job/AE2EB41C84050EE1BF1AC8D978356E56</loc></url>
<url><loc>https://careers.demosite.org/es-mx/charge-nurse/job/AE2EB41C84050EE1BF1AC8D978356E56__es-mx</loc></url>
<url><loc>https://careers.demosite.org/search-jobs/job/R102/Hidden-Nurse</loc></url>
<url><loc>https://careers.demosite.org/benefits</loc></url>
</urlset>"""
DE = "<urlset><url><loc>https://careers.demosite.org/de/de/job/R100/Krankenpfleger</loc></url></urlset>"
AD = ('<html><script type="application/ld+json">' + json.dumps({
    "@type": "JobPosting", "title": "Registered Nurse (RN) - ICU - Nights", "description": "<p>Care for patients.</p>",
    "employmentType": ["FULL_TIME"], "datePosted": "2026-12-01",
    "jobLocation": {"address": {"addressLocality": "Springfield", "addressRegion": "IL", "addressCountry": "US"}}})
    + "</script></html>")


@pytest.fixture
def site(monkeypatch):
    pages = {SITE + "/robots.txt": ROBOTS, SITE + "/sitemap_index.xml": INDEX, SITE + "/us/en/sitemap1.xml": US,
             SITE + "/de/de/sitemap1.xml": DE}
    asked = []

    def fake(url, data=None, **_kw):
        asked.append(url)
        if url in pages:
            return pages[url]
        if "/job/" in url:
            return AD
        raise web.SourceError("404")
    monkeypatch.setattr(boards, "http", fake)
    monkeypatch.setattr(boards, "set_gap", lambda url, s: asked.append(f"gap {s}"))
    return asked


def test_job_pages_from_the_sitemaps(site):
    jobs = boards.careers_site({"careers": SITE, "prefer": "/us/en/"}, [])
    by_id = {j["key"].split(":", 2)[2]: j for j in jobs}
    assert set(by_id) == {"R100", "R101", "9001", "AE2EB41C84050EE1BF1AC8D978356E56"}
    assert by_id["R100"]["url"].endswith("/us/en/job/R100/Registered-Nurse-RN-ICU-Nights")   # English copy kept
    assert by_id["R100"]["title"] == "Registered Nurse RN ICU Nights"                         # rough title from the address
    assert by_id["9001"]["title"] == "staff nurse med surg"
    assert "gap 3.0" in site                                                                  # the site's Crawl-delay
    assert not any("Hidden" in j["url"] for j in jobs)                                        # robots.txt says no


def test_the_ad_gives_its_own_title_and_details(site):
    text, loc, url, kind, posted, country, title = boards.careers_site_detail(SITE + "/us/en/job/R100/x")
    assert title == "Registered Nurse (RN) - ICU - Nights" and "Care for patients" in text
    assert (loc, kind, posted, country) == ("Springfield, IL", "Full Time", "2026-12-01", "US")


def test_a_site_with_no_job_pages_is_reported(monkeypatch):
    monkeypatch.setattr(boards, "http", lambda url, data=None, **_kw: "" if "robots" in url else "<urlset></urlset>")
    with pytest.raises(web.SourceError):
        boards.careers_site({"careers": SITE}, [])


def test_crawl_delay_spaces_requests_to_that_site_only():
    web.set_gap("https://slow.demosite.org/x", 5)
    assert web._key("https://slow.demosite.org/y") == ("slow.demosite.org", 5.0)
    assert web._key("https://fast.demosite.org/y")[1] == web.DEFAULT_GAP


def test_dates_in_any_common_form():
    assert boards.iso_date("2026-12-01T08:00:00Z") == "2026-12-01"
    assert boards.iso_date("Dec 1, 2026") == boards.iso_date("December 1, 2026") == "2026-12-01"
    assert boards.iso_date("soon") == ""


LIST = """<ul><li><a href=/careers/job-listings/registered-nurse-icu-nights-8001>RN</a></li>
<li><a href="/careers/job-listings/payroll-clerk-8002">Clerk</a></li>
<li><a href="https://elsewhere.demosite.org/careers/job-listings/staff-nurse-9999">Other site</a></li></ul>"""
PAGE = """<html><h1> Registered Nurse - ICU Nights </h1><p><span>Date Posted:</span> Nov 16, 2026</p>
<section>Care for patients in the ICU.</section><address><p>Main Campus<br />
1 Health Way<br />
Springfield, Illinois, 62701</p></address><footer>About Demo Health</footer></html>"""


def test_job_list_page_and_an_ad_shown_only_as_html(monkeypatch):
    pages = {SITE + "/robots.txt": "", SITE + "/careers/job-listings": LIST}
    monkeypatch.setattr(boards, "http", lambda url, data=None, **_kw: pages.get(url) or PAGE)
    emp = {"careers": SITE, "pages": [SITE + "/careers/job-listings"],
           "ad": {"from": "<span>Date Posted:</span>", "to": "About Demo Health",
                  "loc": r"(?s)<address[^>]*>(?:(?!</address>).)*?<br />\s*([^<]+?),\s*\d{5}",
                  "posted": r"Date Posted:</span>\s*([A-Z][a-z]{2} \d{1,2}, \d{4})"}}
    jobs = boards.careers_site(emp, [])
    assert sorted(j["key"] for j in jobs) == ["cs:careers.demosite.org:8001", "cs:careers.demosite.org:8002"]  # own site only
    text, loc, _url, _kind, posted, _ctry, title = jobs[0]["detail"]()
    assert "Care for patients in the ICU" in text and "About Demo Health" not in text
    assert (loc, posted, title) == ("Springfield, Illinois", "2026-11-16", "Registered Nurse - ICU Nights")


def test_an_ad_from_the_data_file_the_page_loads(monkeypatch):
    data = json.dumps({"title": "Charge Nurse - RN", "html_description": "<p>Lead the shift.</p>", "location": "Elk Horn, IA",
                       "country_short": "USA", "date_new": "2026-11-30T17:53:18Z"})
    monkeypatch.setattr(boards, "http", lambda url, data_=None, **_kw: data if url.endswith("/ABC123.json") else "")
    got = boards.careers_site_detail(SITE + "/elk-horn-ia/charge-nurse-rn/ABC123/job/",
                                     {"data": "https://data.demosite.org/site/{id}.json"})
    assert got == ("Lead the shift.", "Elk Horn, IA", "", "", "2026-11-30", "USA", "Charge Nurse - RN")


def test_url_encoded_ads_are_decoded():
    item = {"description": "%3Cp%3ECare+for+patients.%3C%2Fp%3E"}
    assert boards.posting_detail("x", item)[0] == "Care for patients."


def test_job_search_service_gives_whole_ads_and_drops_other_countries(monkeypatch):
    rows = [{"id": 1, "title": "Registered Nurse", "primary_city": "Matthews", "primary_state": "NC", "primary_country": "US",
             "description": "<p>Nights on LDRP.</p>", "open_date": "2026-12-03T00:00:00Z", "url": SITE + "/job/1/rn/",
             "employment_type": "7:00pm-7:30am", "schedule": "Full Time"},
            {"id": 2, "title": "Staff Nurse", "primary_city": "Abu Dhabi", "primary_country": "AE", "description": "x"}]
    asked = []

    def fake(url, data=None, **_kw):
        asked.append(url)
        return json.dumps({"totalHits": 2, "searchResults": [{"job": r} for r in rows]})
    monkeypatch.setattr(boards, "http", fake)
    jobs = boards.mcloud({"name": "Demo", "country": "US", "mcloud": {"api": "google", "org": "companies/demo",
                                                                        "filter": "&f=1"}}, [])
    assert len(jobs) == 1 and len(asked) == 1 and asked[0].endswith("&f=1") and "companies%2Fdemo" in asked[0]
    j = jobs[0]
    assert (j["loc"], j["posted"], j["text"], j["time_type"], j["detail_country"]) == \
        ("Matthews, NC", "2026-12-03", "Nights on LDRP.", "Full Time", "US")


MICRODATA = """<html><div class="jobDisplayShell" itemscope="itemscope" itemtype="http://schema.org/JobPosting">
<span itemprop="jobLocation" itemscope itemtype="http://schema.org/Place"><span itemprop="address" itemscope>
<meta itemprop="addressLocality" content="Geelong"><meta itemprop="addressRegion" content="VIC">
<meta itemprop="addressCountry" content="AU"></span></span>
<meta itemprop="datePosted" content="Wed Nov 25 00:00:00 UTC 2026">
<h1 id="job-title" itemprop="title">Clinical Support Nurse - NICU</h1>
<span itemprop="description" class="jobdescription"><p>Care for <span>newborns</span>.</p><p>AHPRA registration.</p></span>
<span class="footer">Share this job</span></div></html>"""


def test_job_data_written_into_the_page_tags(monkeypatch):
    """SuccessFactors career sites put the job data in itemprop attributes instead of a script block."""
    monkeypatch.setattr(boards, "http", lambda url, data=None, **_kw: MICRODATA)
    text, loc, url, kind, posted, country, title = boards.careers_site_detail(SITE + "/job/Geelong-Nurse/1370850666/")
    assert title == "Clinical Support Nurse - NICU" and "newborns" in text and "AHPRA registration" in text
    assert "Share this job" not in text                                       # stops at the description's own end
    assert (loc, posted, country) == ("Geelong, VIC", "2026-11-25", "AU")
    assert boards.microdata_posting("<html><p>no job here</p></html>") == {}


def test_a_shared_site_keeps_only_this_employers_pages(monkeypatch):
    urls = """<urlset><url><loc>https://careers.demosite.org/BH/job/Geelong-Registered-Nurse/1365494466/</loc></url>
<url><loc>https://careers.demosite.org/CAH/job/Colac-Registered-Nurse/1365494467/</loc></url>
<url><loc>https://careers.demosite.org/job/B7BP7/T111KOF5G/registered-nurse</loc></url>
<url><loc>https://careers.demosite.org/job/Ballarat-Registered-Nurse-VIC-3350/1358422766/</loc></url></urlset>"""
    monkeypatch.setattr(boards, "http", lambda url, data=None, **_kw: "" if "robots" in url else urls)
    only = boards.careers_site({"careers": SITE, "only": "/BH/"}, [])
    assert [j["url"].split("/")[3] for j in only] == ["BH"]
    every = {j["key"].split(":", 2)[2] for j in boards.careers_site({"careers": SITE}, [])}
    assert "B7BP7/T111KOF5G" in every                                         # /job/<site>/<id>/<title>
    sf = next(j for j in boards.careers_site({"careers": SITE}, []) if j["key"].endswith(":1358422766"))
    assert sf["title"] == "Ballarat Registered Nurse VIC 3350"                # the title is in the address, not the number


def test_robots_the_longest_matching_rule_decides():
    rules = [(False, "/"), (True, "/careers"), (True, "/*/careers"), (False, "/careers/*qtvc="), (True, "/$")]
    assert boards.robots_allows("/en_US/careers/JobDetail/Registered-Nurse/1", rules)
    assert not boards.robots_allows("/onboarding/x", rules)                         # only "Disallow: /" matches
    assert not boards.robots_allows("/careers/JobDetail/x?qtvc=1", rules)           # the longer Disallow wins
    assert boards.robots_allows("/", rules) and not boards.robots_allows("/x", [(False, "/x"), (False, "/")])


def test_robots_rules_for_every_crawler_only(monkeypatch):
    text = "User-agent: GPTBot\nDisallow: /\n\nUser-agent: Googlebot\nUser-agent: *\nDisallow: /private/\nAllow: /private/jobs\n"
    monkeypatch.setattr(boards, "http", lambda url, **_kw: text)
    rules, _, _ = boards._robots(SITE)
    assert rules == [(False, "/private/"), (True, "/private/jobs")]


class _HTTPFail(Exception):
    def __init__(self, code):
        super().__init__(f"HTTP Error {code}")
        self.code = code


@pytest.mark.parametrize("failure,allowed", [(_HTTPFail(404), True), (_HTTPFail(410), True), (_HTTPFail(403), False),
                                             (_HTTPFail(503), False), (web.SourceError("timed out"), False)])
def test_no_robots_file_means_no_limits_but_a_failure_means_read_nothing(monkeypatch, failure, allowed):
    def fail(url, **_kw):
        raise failure
    monkeypatch.setattr(boards, "http", fail)
    rules, _, _ = boards._robots(SITE)
    assert boards.robots_allows("/job/R1/Nurse", rules) is allowed


def test_a_job_list_page_robots_disallows_is_not_read(monkeypatch):
    asked = []
    monkeypatch.setattr(boards, "http", lambda url, **_kw: asked.append(url) or "")
    found = boards._listing_pages({"pages": [SITE + "/search?page={n}"]}, boards._Tally("x"), [(False, "/search")])
    assert found == [] and asked == []
