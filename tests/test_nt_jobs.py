"""NT Government jobs, against a made-up search answer and ad page; and nurse-or-midwife titles read as nurses' jobs."""
import json

from onise.countries import Country
from onise.sources import national
from onise.sponsorship import read_sponsorship

ANSWER = {"success": True, "data": [
    {"rtfId": 328659, "jobTitle": "International Applicants only - Registered Nurse/Midwife  - All specialities",
     "agency": "Department of Health ", "locations": " Alice Springs, Darwin, Katherine", "closingDate": None,
     "vacancyType": "Ongoing (Permanent) - Full Time", "isCanceled": False},
    {"rtfId": 362308, "jobTitle": "Nurse Clinical Specialist, Sexual Health ", "agency": "Department of Health",
     "locations": " Darwin", "closingDate": "21/12/2026", "vacancyType": "Fixed (Temporary) - Full Time", "isCanceled": False},
    {"rtfId": 1, "jobTitle": "Withdrawn", "agency": "Department of Health", "locations": "", "closingDate": None,
     "isCanceled": True},
]}

PAGE = """<html><header>Log in</header><p><a href="/">Back to Job Search</a></p><h2>International Applicants only</h2>
<div class="form-group"><span>Primary Objective:</span> This position is a register of interest for Registered Nurse/Midwife
(N2), INTERNATIONAL APPLICANTS ONLY. Visa sponsorship is not guaranteed and depends on the needs of NT Health.</div>
<div class="form-group"><div class="col-sm-2"><span>Attachments</span></div><table>Job Description docx</table></div>
<footer>Copyright Northern Territory of Australia</footer></html>"""


def test_one_search_gives_every_vacancy_with_its_agency_place_and_closing_date(monkeypatch):
    sent = []
    monkeypatch.setattr(national, "set_gap", lambda *a: None)
    monkeypatch.setattr(national, "http", lambda url, **kw: sent.append(kw.get("data")) or json.dumps(ANSWER))
    jobs = national.nt_jobs({}, [])
    assert sent[0] == national.NT_FORM
    assert [j["key"] for j in jobs] == ["nt:328659", "nt:362308"]   # the cancelled one left out
    j = jobs[0]
    assert (j["title"], j["company"], j["loc"], j["closes"]) == (
        "International Applicants only - Registered Nurse/Midwife - All specialities", "Department of Health",
        "Alice Springs, NT", "")
    assert jobs[1]["closes"] == "2026-12-21" and j["url"].endswith("JobDetails?rtfId=328659")


def test_the_ad_without_the_attachments_and_its_sponsorship_line(monkeypatch):
    monkeypatch.setattr(national, "http", lambda url, **kw: PAGE)
    text = national.nt_detail(national.NT + "/Home/JobDetails?rtfId=328659")[0]
    assert text.startswith("International Applicants only") and "Attachments" not in text and "Copyright" not in text
    assert read_sponsorship(text, "Registered Nurse/Midwife", "AU")[0] == "offers"


def test_a_nurse_or_midwife_title_is_a_nurses_job_and_a_midwife_only_title_is_not():
    au = Country("au")
    assert au.match("International Applicants only - Registered Nurse/Midwife - All specialities", "NT")["label"] == "Registered nurse"
    assert au.match("Clinical Nurse/Midwife - Remote Practice Program", "NT")
    assert au.match("Nurse or Midwife Educator", "NT")
    assert au.match("Registered Midwife", "NT") is None


def test_each_nt_vacancy_is_its_own_posting():
    from onise.identity import posting_key
    a = posting_key("https://jobs.nt.gov.au/Home/JobDetails?rtfId=305334")
    assert a == "ntjobs:305334" and a != posting_key("https://jobs.nt.gov.au/Home/JobDetails?rtfId=307665")
