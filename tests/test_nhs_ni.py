"""HSC Jobs (Northern Ireland), against made-up pages: each list on one page, each row's employer from the site's list."""
from onise.facts import closing
from onise.sources import national

LIST = """<select id="SearchOrgID" name="SearchOrgID"><option value="">All Organisations</option>
<option value="1">Belfast Health &amp; Social Care Trust</option><option value="16">Demo Hospice</option></select>
<div class="jobs"><article class="job-result Standard" data-id="{id}">
<h2><a class="font-black" href="/Job/{id}/bhsct-staff-nurse">BHSCT_ Staff Nurse (Band 5)</a></h2>
<a href="/Organisation/Detail/{org}?slug=x"><img alt="Organisation Logo" /></a>
<ul class="job-overview"><li><strong>Location: </strong>Royal Victoria Hospital</li></ul>
<div class="job-closing"><strong>Closing:</strong> Tue, 15 December 2026 4:30 PM</div></article></div>"""
AD = """<html><h1 class="job-title-details">BHSCT_ Staff Nurse <span class="small small_thin_grey">ref:5600 </span></h1>
<p><strong>Contract Type: </strong> Permanent</p><p><strong>Opening date:</strong> 01/12/26</p>
<p><strong>Closes:</strong><br /> Tue, 15 December 2026 @ 4:30 PM</p><p>Join our ward team.</p>
<h2>Apply and Job Description</h2><p>Help with your application</p></html>"""


def test_lists_rows_with_their_employer_and_the_ad_gives_its_dates(monkeypatch):
    asked = []

    def http(url, **_kw):
        asked.append(url)
        if "/Search" in url:
            return LIST.format(id=7 if "SearchCatID" in url else 8, org=1 if "SearchCatID" in url else 16)
        return AD
    monkeypatch.setattr(national, "http", http)
    monkeypatch.setattr(national, "set_gap", lambda *a: None)
    jobs = national.nhs_ni({"queries": ["nurse"]}, [])
    assert [j["company"] for j in jobs] == ["Belfast Health & Social Care Trust", "Demo Hospice"]
    j = jobs[0]
    assert (j["title"], j["loc"], j["closes"], j["url"]) == ("Staff Nurse (Band 5)", "Royal Victoria Hospital", "2026-12-15",
                                                             "https://jobs.hscni.net/Job/7/bhsct-staff-nurse")
    text, _, _, kind, posted, country, _ = j["detail"]()
    assert "Join our ward team." in text and "ref:" not in text and "Help with" not in text
    assert (kind, posted, country) == ("Permanent", "2026-12-01", "UK")
    assert closing(text, posted).value == "2026-12-15"
