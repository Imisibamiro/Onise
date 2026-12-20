"""NSW Health careers, against made-up pages: the search page's id and token, result pages read until one brings
nothing new, each row's health service as its employer, and the ad from its page without the site's header and footer."""
import json

import pytest

from onise.sources import national
from onise.sources.web import SourceError
from onise.sponsorship import read_sponsorship

SEARCH = '<html><input type = "hidden" name="tsstoken" id = "tsstoken" value ="tok123="/></html>'


def row(jid, title, company, place, category):
    return f"""<div class="job_list_row jlr_Odd ">
  <p><a href="https://jobs.health.nsw.gov.au/jobs/{title.lower().replace(' ', '-')}-{jid}" class="job_link font_bold">{title}</a></p>
  <p class="jlr_company">{company}</p>
  <p class="jlr_cat_loc"><span class="font_bold">Location:</span><span class="location">
     {place}
  </span></p>
  <p class="jlr_cat_loc"><span class="font_bold">Category:</span><span class="category">{category}</span></p>
</div>"""


PAGES = {
    1: row(363776, "Registered Nurse", "Hunter New England Local Health District",
           "Metford, The Maitland Hospital | Hunter and 1 additional location", "Registered Nurse")
       + row(362645, "Social Work Level 1", "Hunter New England Local Health District", "New Lambton | Newcastle", "Social Worker"),
    2: row(335340, "Staff Specialist in Obstetrics &amp; Gynaecology", "Hunter New England Local Health District",
           "Armidale, Armidale Rural Referral Hospital | New England", "Specialist"),
    3: row(335340, "Staff Specialist in Obstetrics &amp; Gynaecology", "Hunter New England Local Health District",
           "Armidale | New England", "Specialist"),   # the site repeats the last page past the end
}
asked = []


def fake_open(_opener, url, headers=None, post=False):
    asked.append((url, headers, post))
    if url.endswith("/jobs/search"):
        return national.NSW + "/jobs/search/77735518", SEARCH
    pg = int(url.split("page_index=")[1].split("&")[0])
    return url, json.dumps({"Status": "OK", "Result": PAGES.get(pg, "")})


def test_rows_from_every_page_with_the_search_id_token_and_health_service(monkeypatch):
    asked.clear()
    monkeypatch.setattr(national, "_nsw_open", fake_open)
    monkeypatch.setattr(national, "set_gap", lambda *a: None)
    jobs = national.nsw_health({}, [])
    assert [j["key"] for j in jobs] == ["nsw:363776", "nsw:362645", "nsw:335340"]
    j = jobs[0]
    assert (j["title"], j["company"], j["loc"], j["category"]) == (
        "Registered Nurse", "Hunter New England Local Health District", "Metford, NSW", "Registered Nurse")
    assert jobs[2]["title"] == "Staff Specialist in Obstetrics & Gynaecology" and jobs[2]["loc"] == "Armidale, NSW"
    url, headers, post = asked[1]
    assert "JobSearch.id=77735518&page_index=1" in url and post and headers["tss-token"] == "tok123="
    assert len(asked) == 4   # the search page, then pages 1-3; page 3 brought nothing new


def test_no_token_on_the_search_page_is_a_failed_board(monkeypatch):
    monkeypatch.setattr(national, "_nsw_open", lambda *a, **k: (national.NSW + "/jobs/search/1", "<html></html>"))
    monkeypatch.setattr(national, "set_gap", lambda *a: None)
    with pytest.raises(SourceError):
        national.nsw_health({}, [])


AD = """<html><div id="description_box"><span>📁</span> Registered Nurse <a>Apply for Job</a>
<div class="job_description"><p><b>Employment Type:</b> Permanent Full Time</p><p><b>Closing date:</b> 5 January 2027</p>
<ul><li>Visa sponsorship may be available for overseas candidates if no suitable permanent resident(s) or citizen(s) are
identified after labour market testing.</li></ul></div>
<div id="footer"><a>Site Map</a> © NSW Health Careers. All rights reserved.</div></html>"""


def test_the_ad_is_read_without_the_page_header_and_footer(monkeypatch):
    monkeypatch.setattr(national, "http", lambda url, **kw: AD)
    text = national.nsw_detail("https://jobs.health.nsw.gov.au/jobs/registered-nurse-1")[0]
    assert text.startswith("Employment Type:") and "Apply for Job" not in text and "Site Map" not in text
    assert read_sponsorship(text, "Registered Nurse", "AU")[0] == "offers"
