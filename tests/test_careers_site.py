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
