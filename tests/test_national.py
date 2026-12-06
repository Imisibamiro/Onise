"""National job boards (NHS Jobs, Job Bank), the band or grade an ad states, and employer pages that only cover some
roles. Pretend sites with made-up addresses; no network."""
import json
import re
from pathlib import Path

import pytest

from onise import run
from onise.countries import Country
from onise.facts import band
from onise.record import Job
from onise.sources import national, web
from onise.sponsorship import read_sponsorship

SITE = "https://jobs.demosite.org"

FEED = """<?xml version='1.0' encoding='UTF-8'?><nhsJobs>
<vacancyDetails><reference>C1-26-001</reference><title>Staff Nurse</title><employer>Demo Hospitals NHS Foundation Trust</employer>
<postDate>2026-11-25T10:33:39.31</postDate><locations><location>Sherborne, DT9 3JU</location></locations></vacancyDetails>
<vacancyDetails><reference>C1-26-001</reference><title>Staff Nurse</title><employer>Demo Hospitals NHS Foundation Trust</employer>
</vacancyDetails>
<totalPages>1</totalPages><totalResults>2</totalResults></nhsJobs>"""
NHS_PAGE = """<html><h2 class="nhsuk-heading-s">Job summary</h2><p id="job_overview"><p>Join our stroke ward.</p>
<p><strong>Applications from job seekers who require current Skilled worker sponsorship to work in the UK are welcome and
will be considered alongside all other applications.</strong></p></p>
<h3>Date posted</h3><p id="date_posted">25 November 2026</p><h3>Pay scheme</h3><p id="payscheme-type">Agenda for change</p>
<h3>Band</h3><p id="payscheme-band">Band 5</p><h3>Working pattern</h3><p id="working_pattern">Full-time</p>
<h2>Job description</h2><p id="job_description_large">Care for patients.</p>
<h2>Job description</h2><p id="job_description_large">Care for patients.</p>
<h2 class="nhsuk-heading-l">Employer details</h2><p>Demo Hospitals</p></html>"""


def test_nhs_jobs_feed_and_ad(monkeypatch):
    monkeypatch.setattr(national, "NHS_FEED", SITE + "/feed?q={q}&page={page}")
    monkeypatch.setattr(national, "NHS_AD", SITE + "/advert/{ref}")
    monkeypatch.setattr(national, "set_gap", lambda *a: None)
    monkeypatch.setattr(national, "http", lambda url, **_kw: FEED if "/feed" in url else NHS_PAGE)
    jobs = national.nhs_jobs({"queries": ["nurse"]}, [])
    assert len(jobs) == 1                                           # the same advert twice is one job
    j = jobs[0]
    assert (j["key"], j["company"], j["loc"], j["posted"]) == \
        ("nhs:C1-26-001", "Demo Hospitals NHS Foundation Trust", "Sherborne, DT9 3JU", "2026-11-25")
    text, _loc, url, kind, posted, ctry, _t = j["detail"]()
    assert url == SITE + "/advert/C1-26-001" and (kind, posted, ctry) == ("Full-time", "2026-11-25", "UK")
    assert text.count("Care for patients.") == 1 and "Employer details" not in text   # the small-screen copy is dropped
    assert band("Staff Nurse", text, "uk").value == "Band 5"
    assert read_sponsorship(text, "Staff Nurse", "UK")[0] == "offers"


LIST = """<article id="article-501" class="x"><a href="/jobsearch/jobposting/501"><h3 class="title"><span class="flag">
<span class="postedonJB">Posted on Job Bank</span><span class="jobLMIAflag submitted nopopup">LMIA requested</span></span>
<span class="noctitle"> registered nurse (R.N.) </span></h3><ul><li class="date">November 23, 2026 </li>
<li class="business">Demo Gardens Care Home</li><li class="location"><span class="wb-inv">Location</span> Qualicum Beach (BC) </li></ul></a></article>
<article id="article-502" class="x"><a href="/jobsearch/jobposting/502"><h3 class="title"><span class="job-source">indeed.com</span>
<span class="noctitle"> RN (registered nurse) </span></h3><ul><li class="business">Elsewhere Ltd</li></ul></a></article>"""
JB_AD = """<h2 class="subtitle">Job details</h2><p>Labour Market Impact Assessment (LMIA) requested</p>
<p>The employer could not find a Canadian worker for this job and applied for a Labour Market Impact Assessment (LMIA) \
to hire a temporary foreign worker.</p><p>Canadian workers, including Canadian citizens and permanent residents, are still encouraged to apply.</p>
<h3>Responsibilities</h3><p>Assess residents.</p><h3>Advertised until</h3>"""


def test_job_bank_keeps_its_own_ads_and_reads_the_lmia_statement(monkeypatch):
    monkeypatch.setattr(national, "JOBBANK", SITE)
    monkeypatch.setattr(national, "JB_SEARCH", SITE + "/search?q={q}&page={page}")
    monkeypatch.setattr(national, "set_gap", lambda *a: None)
    monkeypatch.setattr(national, "stop_after", lambda *a: None)
    monkeypatch.setattr(national, "http", lambda url, **_kw: LIST if "/search" in url else JB_AD)
    jobs = national.jobbank({"queries": ["nurse"]}, [])
    assert [j["key"] for j in jobs] == ["jb:501"]                  # the copy of an Indeed ad has no text: left out
    j = jobs[0]
    assert (j["title"], j["company"], j["loc"], j["posted"]) == \
        ("registered nurse (R.N.)", "Demo Gardens Care Home", "Qualicum Beach, BC", "2026-11-23")
    text = j["detail"]()[0]
    stance, said = read_sponsorship(text, j["title"], "CA")
    assert stance == "offers" and said.startswith("The employer could not find a Canadian worker")


@pytest.mark.parametrize("title,text,cc,want", [
    ("Band 6 Sister - Ward 3", "", "uk", "Band 6"),
    ("Staff Nurse", "Band 3 posts are not eligible for sponsorship. Join us as a Band 5 nurse.", "uk", "Band 5"),
    ("Staff Nurse", "A Band 5 post with development to Band 6.", "uk", "Band 5"),
    ("Staff Nurse", "A rotational post.", "uk", None),
    ("Registered Nurse Grade 5", "", "au", "Registered Nurse Grade 5"),
    ("Registered Nurse", "This is a NG5 position.", "au", "Nurse Grade 5"),
    ("Registered Nurse", "$102,103 p.a. plus Superannuation – RN1\n", "au", "Registered Nurse Level 1 (RN1)"),
    ("Clinical Nurse", "Classification: Level 2\n", "au", "Level 2"),
    ("Registered Nurse", "Our ward is on level 3 of the building.", "au", None),
    ("Registered Nurse", "Band 5", "us", None),
])
def test_band_only_as_the_ad_states_it(title, text, cc, want):
    got = band(title, text, cc)
    assert (got.value if got else None) == want
    if got:
        assert got.quote and (got.quote in title or got.quote in text)   # the words it was read from, copied exactly


def test_a_national_board_matches_each_ad_on_its_own_employer():
    board = {"name": "Job Bank", "multi": True}
    assert run.posting_employer(board, {"company": "Demo Gardens"}) == \
        {"name": "Demo Gardens", "match": ["Demo Gardens"], "board": "Job Bank"}
    assert run.posting_employer({"name": "Spire"}, {"company": "x"}) == {"name": "Spire"}


def test_an_employer_page_counts_only_for_the_roles_it_names(monkeypatch):
    au = Country("au")
    emp = {"name": "Demo Health", "sponsorUrl": SITE + "/visas", "sponsorQuote": "Demo Health will sponsor your visa.",
           "sponsorChecked": "2026-12-04", "sponsorFamilies": ["Nursing", "Advanced nursing"]}

    def kinds(title):
        job = Job(id="1", country="AU", title=title, employer="Demo Health", url=SITE + "/1", role=au.match(title), text="Join us.")
        return [e.kind for e in run.gather_evidence("au", au, job, emp, None)]
    assert kinds("Registered Nurse") == ["employer_page"]
    assert kinds("Enrolled Nurse") == []                           # "Visa sponsorship for Registered Nurses" only
    assert kinds("Registered Nurse") and not run.gather_evidence(
        "au", au, Job(id="2", country="AU", title="Registered Nurse", employer="x", url=SITE, role=au.match("Registered Nurse")),
        {k: v for k, v in emp.items() if k != "sponsorChecked"}, None)   # not approved yet: doesn't count


def test_every_national_board_is_configured():
    from onise.paths import CONFIG
    names = {cc: {e["name"]: e for e in json.loads((CONFIG / cc / "employers.json").read_text())["employers"]} for cc in ("uk", "ca")}
    assert names["uk"]["NHS Jobs"]["ats"] == "nhs_jobs" and names["uk"]["NHS Jobs"]["multi"]
    assert names["ca"]["Job Bank"]["ats"] == "jobbank" and names["ca"]["Job Bank"]["multi"]
    assert web.SourceError


@pytest.mark.parametrize("loc,ad,want", [
    ("EDINBURGH, MIDLOTHIAN, United Kingdom", "Join us in England.", "SCT"),   # the location's county wins over the ad
    ("WREXHAM, CLWYD, United Kingdom", "Join us in England.", "WLS"),
    ("Liverpool, L14 3PE", "We also run a North Wales service.", "ENG"),
    ("Belfast, BT9 7AB", "", "NIR"),
    ("Hove, BN31RD", "", "ENG"),
    ("Saltney, CH4 8RQ", "Our North Wales service.", "WLS"),   # CH4 crosses the border: the ad's words decide
])
def test_a_uk_location_names_its_nation_by_county_or_postcode(loc, ad, want):
    assert Country("uk").region_of(loc, ad) == want


def test_an_employer_page_counts_only_for_ads_from_the_part_of_the_company_it_is_about():
    au = Country("au")
    emp = {"name": "Demo Care", "sponsorUrl": SITE + "/aged-care-visas", "sponsorQuote": "Demo Care is an accredited sponsor.",
           "sponsorChecked": "2026-12-05", "sponsorAdSays": [r"\baged care\b", r"\bresidents?\b"]}

    def kinds(text):
        job = Job(id="1", country="AU", title="Registered Nurse", employer="Demo Care", url=SITE + "/1",
                  role=au.match("Registered Nurse"), text=text)
        return [e.kind for e in run.gather_evidence("au", au, job, emp, None)]
    assert kinds("Join our aged care home and support our residents.") == ["employer_page"]
    assert kinds("Join our urgent care clinic.") == []
    assert kinds("Aged care experience welcome. Join our GP clinic.") == []      # both words needed


def test_an_employer_page_that_names_jobs_counts_only_for_those_job_titles():
    au = Country("au")
    emp = {"name": "Demo Health", "sponsorUrl": SITE + "/visas", "sponsorQuote": "We regularly sponsor Registered Nurses.",
           "sponsorChecked": "2026-12-06",
           "sponsorTitleSays": [r"\bmidwi(fe|ves|fery)\b",
                                r"^(?!.*\benrolled\b).*(intensive care|\bICU\b|emergency|theatres?\b|perioperative)"]}

    def kinds(title):
        job = Job(id="1", country="AU", title=title, employer="Demo Health", url=SITE + "/1", role=au.match(title),
                  text="Join our team.")
        return [e.kind for e in run.gather_evidence("au", au, job, emp, None)]
    assert kinds("Clinical Nurse - Intensive Care Unit") == ["employer_page"]
    assert kinds("Registered Nurse - Emergency Department") == ["employer_page"]
    assert kinds("Registered Nurse - Oncology") == []                         # an area the page doesn't name
    assert kinds("Enrolled Nurse (EN) - Perioperative Theatre") == []         # enrolled nurses aren't named


def test_the_australian_pages_match_their_own_employers_only():
    emps = {e["name"]: e for e in json.loads((Path(run.__file__).parent / "config/au/employers.json").read_text())["employers"]}
    svha = re.compile(emps["St Vincent's Health Australia"]["match_rx"], re.I)
    assert all(svha.search(n) for n in ("Svha", "St Vincent’s Health Australia", "St Vincent's Private Hospital Melbourne"))
    assert not svha.search("ST VINCENT DE PAUL SOCIETY NSW")                  # a different charity
    chl = re.compile(emps["Catholic Healthcare"]["match_rx"], re.I)
    assert chl.search("Catholic Healthcare") and not chl.search("Villa Maria Catholic Homes")
