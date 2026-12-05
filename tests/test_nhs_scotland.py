"""NHS Scotland's job site (Jobtrain), against made-up pages: cards 12 at a time, then each ad page."""
from onise.identity import posting_key
from onise.sources import national

CARD = """<div class="card"><a href="/Job/JobDetail?JobId={id}"><h3>{ref}  {title}</h3></a>
<p>Salary:</p><p>Band 5</p><p>Closing date:</p><p>18/12/2026</p><p>Location:</p><p>Demo Infirmary</p>
<p>Live date:</p><p>04/12/2026</p><p>Employer (NHS Board):</p><p>NHS Demo &amp; Shire</p>
<a href="/Job/JobDetail?JobId={id}">More..</a></div>"""
AD = """<html><p>Job closing date:</p><p>18/12/2026</p><p>Location:</p><p>Demo Infirmary</p><p>Employment type:</p>
<p>Permanent</p><p>Hours Per Week:</p><p>37.5</p><p>Job posted date:</p><p>04/12/2026</p>
<div id="Media_Rich_Advert"><div class="JT-inner"><p>Join our <b>ward</b> team.</p></div></div><div>Apply for job</div></html>"""


def fake(pages):
    def http(url, **_kw):
        if "_JobCard" in url:
            skip = int(url.split("Skip=")[1].split("&")[0])
            return pages.get(skip, "")
        return AD
    return http


def test_cards_are_read_12_at_a_time_and_each_ad_gives_its_details(monkeypatch):
    first = "".join(CARD.format(id=100 + i, ref=f"{2600 + i} (KA)", title="Staff Nurse") for i in range(12))
    second = CARD.format(id=200, ref="AJ264378", title="District Nurse")
    monkeypatch.setattr(national, "http", fake({0: first, 12: second}))
    monkeypatch.setattr(national, "set_gap", lambda *a: None)
    jobs = national.nhs_scotland({"queries": ["nurse"]}, [])
    assert len(jobs) == 13 and jobs[-1]["title"] == "District Nurse" and jobs[0]["title"] == "Staff Nurse"
    j = jobs[0]
    assert (j["company"], j["loc"], j["posted"], j["closes"]) == ("NHS Demo & Shire", "Demo Infirmary", "2026-12-04", "2026-12-18")
    text, loc, url, kind, posted, country, _ = j["detail"]()
    assert text.startswith("Job closing date: 18/12/2026") and "Join our ward team." in text and "Apply for job" not in text
    assert (loc, kind, posted, country) == ("Demo Infirmary", "Permanent, 37.5 hours per week", "2026-12-04", "UK")


def test_each_scotland_ad_is_its_own_posting():
    a = posting_key("https://apply.jobs.scot.nhs.uk/Job/JobDetail?JobId=1")
    assert a != posting_key("https://apply.jobs.scot.nhs.uk/Job/JobDetail?JobId=2")
    assert a == "jobtrain:apply.jobs.scot.nhs.uk:1"
