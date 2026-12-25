"""The open job data (sources/snapshot.py) and one listing per real job across sources (identity.py, gate.dedupe)."""
import csv
import json
from datetime import date

import pytest

from onise import run
from onise.copies import one_per_vacancy
from onise.countries import Country
from onise.gate import dedupe, rank
from onise.identity import posting_key, same_ad
from onise.record import Decision, Job
from onise.sources import snapshot

SITE = "https://jobs.demosite.org"
WD = "https://demohealth.wd1.myworkdayjobs.com"


@pytest.mark.parametrize("a, b", [
    (f"{WD}/Careers/job/Leeds/Staff-Nurse_R1234", f"{WD}/en-US/Careers/job/Leeds/Staff-Nurse_R1234/"),
    (f"{WD}/Careers/job/Leeds/Staff-Nurse_R1234", f"{WD}/Nursing/job/York/Staff-Nurse-Wards_R1234"),   # two sites, one requisition
    ("https://careers-demohealth.icims.com/jobs/12882/nurse/job?in_iframe=1", "https://careers-demohealth.icims.com/jobs/12882/nurse/job"),
    ("https://www.jobbank.gc.ca/jobsearch/jobposting/3721913?source=searchresults", "https://www.jobbank.gc.ca/jobsearch/jobposting/3721913"),
    ("https://abcd.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/job/486", "https://abcd.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/job/486/?utm=x"),
])
def test_one_posting_however_its_link_is_written(a, b):
    assert posting_key(a) == posting_key(b)


@pytest.mark.parametrize("a, b", [
    (f"{WD}/Careers/job/Leeds/Staff-Nurse_R1234", f"{WD}/Careers/job/Leeds/Staff-Nurse_R1235"),
    ("https://careers-demohealth.icims.com/jobs/12882/nurse/job", "https://careers-otherhealth.icims.com/jobs/12882/nurse/job"),
    (f"{SITE}/jobs/nurse?id=1", f"{SITE}/jobs/nurse-2"),
])
def test_different_postings_never_share_a_key(a, b):
    assert posting_key(a) != posting_key(b)


def test_the_same_ad_needs_the_same_figures():
    ad = "Staff nurse on our cardiac ward. Pay $40 an hour, 36 hours a week. Days and nights."
    assert same_ad(ad, ad.replace("Days and nights.", "Days and nights"))
    assert not same_ad(ad, ad.replace("$40", "$45"))           # different pay: a different job
    assert not same_ad(ad, "Theatre nurse for day surgery. Pay $40 an hour, 36 hours a week.")


def job(i, url, via="board", src="employer", text="Ward nurse. Pay $40 an hour.", title="Registered Nurse"):
    return Job(id=f"j{i}", country="US", title=title, employer="Demo Health", url=url, city="Leeds", text=text,
               src=src, via=via)


def test_dedupe_keeps_the_employers_own_read_and_says_why():
    board = job(1, f"{WD}/Careers/job/Leeds/Staff-Nurse_R1", via="workday")
    copy = job(2, f"{WD}/en-US/Careers/job/Leeds/Staff-Nurse_R1", via="snapshot")
    other_number = job(3, f"{SITE}/nurse/77", via="snapshot")                       # same ad, other link: a copy
    other_pay = job(4, f"{SITE}/nurse/78", via="snapshot", text="Ward nurse. Pay $45 an hour.")  # a different job
    search = job(5, "https://www.indeed.com/viewjob?jk=1", via="search", src="search")
    kept, dropped = dedupe([copy, other_number, other_pay, search, board])
    assert [j.id for j in kept] == ["j1", "j3", "j4"]
    assert {(d.id, k.id, why) for d, k, why in dropped} == {
        ("j2", "j1", "same posting number"), ("j5", "j1", "job-search copy of the employer's posting")}
    results = [(j, [], Decision(True, "sponsored_role", "", "", "basis")) for j in kept]
    kept, dropped = one_per_vacancy(results, rank)   # once judged: one copy per site is one job
    assert [r[0].id for r in kept] == ["j1", "j4"]
    assert [(d.id, k.id, why) for d, k, why in dropped] == [("j3", "j1", "the same ad on the employer's other site")]


def test_one_word_labels_are_not_matched_on_a_guess(monkeypatch):
    monkeypatch.setattr(snapshot, "names", lambda cc: {"Sanford": {"name": "Sanford Health", "match": ["SANFORD HEALTH"]}})
    assert snapshot.match_names("Mercy", {}) == []
    assert snapshot.match_names("Banner Health", {}) == ["Banner Health"]
    assert snapshot.match_names("Baptist Health", {}) == []          # several unrelated employers share it
    assert snapshot.match_names("Mercy Medical Center", {}) == []
    assert snapshot.match_names("West Tennessee Healthcare", {}) == ["West Tennessee Healthcare"]
    assert snapshot.employer({"company": "Sanford Health", "company_label": "Sanford"}, "us")["match"] == ["SANFORD HEALTH"]
    assert snapshot.shown_name("amadaseniorcare", {}) == "Amadaseniorcare"


def test_postings_from_our_own_boards_keep_our_key():
    emps = [{"name": "Demo Health", "ats": "workday", "tenant": "demohealth", "wd": "wd1", "site": "Careers"}]
    rows = [{"url": f"{WD}/en-US/Careers/job/Leeds/Staff-Nurse_R1", "title": "Staff Nurse", "company": "Demohealth",
             "description": "Ward nurse.", "fetched_at": "2026-12-04T10:00:00", "posted_at": "2026-12-01"},
            {"url": f"{SITE}/nurse/9", "title": "Staff Nurse", "company": "Other Healthcare", "description": "Ward nurse.",
             "fetched_at": "2026-12-04T10:00:00"},
            {"url": f"{SITE}/nurse/10", "title": "Staff Nurse", "company": "joveo dev sandbox", "description": "x"}]
    out = snapshot.postings("uk", rows, emps)
    assert [(p["key"], e and e["name"]) for p, e in out] == [("wd:demohealth:/job/Leeds/Staff-Nurse_R1", "Demo Health"),
                                                            ("snap:link:jobs.demosite.org/nurse/9", None)]
    assert out[0][0]["confirmed"] == "2026-12-04" and out[0][0]["via"] == "snapshot"


def test_rows_reads_only_our_titles_and_keeps_the_days_copy(tmp_path, monkeypatch):
    duckdb = pytest.importorskip("duckdb")
    monkeypatch.setattr(snapshot, "CACHE", tmp_path / "cache")
    data = tmp_path / "all.parquet"
    con = duckdb.connect()
    con.execute("""CREATE TABLE t AS SELECT * FROM (VALUES
        ('https://a.org/1', 'Registered Nurse', 'Acme Hospital', 'US', false, 'Ward nurse.'),
        ('https://a.org/2', 'Software Engineer', 'Acme Hospital', 'US', false, 'Code.'),
        ('https://a.org/3', 'Registered Nurse', 'Acme Hospital', 'US', true, 'Old.'),
        ('https://b.org/4', 'Registered Nurse', 'Tiny Clinic', 'US', false, 'Ward nurse.'),
        ('https://b.org/5', 'Registered Nurse', 'Tiny Clinic', 'US', false, 'We sponsor H-1B visas.'),
        ('https://c.org/6', 'Registered Nurse', 'Acme Hospital', 'GB', false, 'Ward nurse.')
    ) v(url, title, company, country_iso, is_stale, description)""")
    for col in ("ats_type", "location", "region", "posted_at", "fetched_at", "application_deadline", "employment_type"):
        con.execute(f"ALTER TABLE t ADD COLUMN {col} VARCHAR")
    con.execute(f"COPY t TO '{data}' (FORMAT parquet)")
    found, made = snapshot.rows("us", wanted=lambda c: c == "Acme Hospital", con=duckdb.connect(), source=str(data),
                                generated="2026-12-05T00:00:00")
    assert sorted(r["url"] for r in found) == ["https://a.org/1", "https://b.org/5"]   # records, or the ad mentions visas
    again, _ = snapshot.rows("us", con=object(), source=str(data), generated="2026-12-05T00:00:00")  # from the cache
    assert again == found


def test_fresh_copy():
    assert snapshot.fresh("2026-12-04T14:30:00", date(2026, 12, 5))
    assert not snapshot.fresh("2026-11-20T14:30:00", date(2026, 12, 5))
    assert not snapshot.fresh("", date(2026, 12, 5))


@pytest.fixture
def snap_run(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "DATA", tmp_path / "data")
    monkeypatch.setattr(run, "CACHE", tmp_path / "cache")
    wd = {"name": "Demo Health", "ats": "workday", "tenant": "demohealth", "wd": "wd1", "site": "Careers"}
    monkeypatch.setattr(run, "employers_for", lambda cc: [wd])
    licensed = {"name": "Demo Health", "routes": ["Skilled Worker"], "ratings": ["Worker (A rating)"]}
    monkeypatch.setattr(Country, "register_entry", lambda self, name, *a: (licensed if name in ("Demo Health", "Other Healthcare") else None, name))
    read = []
    monkeypatch.setitem(run.SOURCES, "workday", lambda emp, q: read.append(emp["name"]) or [])
    today = date.today().isoformat()
    rows = [{"url": f"{WD}/Careers/job/Leeds/Staff-Nurse_R1", "title": "Staff Nurse", "company": "Demohealth",
             "location": "Leeds, LS1 3EX", "description": "Join our ward team. Pay £32,000 a year.", "fetched_at": today,
             "posted_at": today},
            {"url": f"{SITE}/nurse/9", "title": "Staff Nurse", "company": "Other Healthcare", "location": "York, YO1 7HH",
             "description": "Nurse for our care home.", "fetched_at": today, "posted_at": today},
            {"url": f"{SITE}/nurse/10", "title": "Staff Nurse", "company": "Nobody Ltd", "location": "York, YO1 7HH",
             "description": "Nurse for our care home.", "fetched_at": today, "posted_at": today}]
    monkeypatch.setattr(snapshot, "rows", lambda cc, wanted=None, boards=(): (rows, today + "T00:00:00"))
    run.run("uk", accept=True, use_search=False, use_snapshot=True)
    return tmp_path / "data" / "out" / "uk", read


def test_a_run_takes_postings_from_the_open_job_data(snap_run):
    out, read = snap_run
    assert read == []   # the Workday board was not read: the copy stood in for it
    jobs = {j["employer"]: j for j in json.loads((out / "jobs.json").read_text())["jobs"]}
    assert set(jobs) == {"Demo Health", "Other Healthcare"}   # "Nobody Ltd" is on no record: not listed
    assert jobs["Demo Health"]["via"] == "snapshot" and jobs["Other Healthcare"]["board"] == snapshot.BOARD
    rows = list(csv.DictReader(open(out / "decisions.csv")))
    assert {r["employer"]: r["listed"] for r in rows}["Nobody Ltd"] == "no"
    assert (out / "duplicates.csv").exists()
    new = {r["label in the data"]: r for r in csv.DictReader(open(out / "new_employers.csv"))}
    assert new["Other Healthcare"]["jobs listed"] == "1" and new["Nobody Ltd"]["jobs listed"] == "0"
    assert json.loads((out / "run.json").read_text())["health"][snapshot.BOARD]["ok"]


def test_one_name_on_two_employers_boards_is_not_matched_on_the_name():
    rows = [{"url": "https://careers.demohealthfl.org/job/1", "title": "RN", "company": "Acme Health", "ats_type": "phenom"},
            {"url": "https://careers-demohealthal.icims.com/jobs/2/rn/job", "title": "RN", "company": "Acme Health",
             "ats_type": "icims"},
            {"url": "https://rncareers-otherhealth.icims.com/jobs/3/rn/job", "title": "RN", "company": "Other Health",
             "ats_type": "icims"},
            {"url": "https://careers-otherhealth.icims.com/jobs/4/rn/job", "title": "RN", "company": "Other Health",
             "ats_type": "icims"},
            {"url": "https://builtin.com/job/5", "title": "RN", "company": "Other Health", "ats_type": "builtin"}]
    assert snapshot.shared_labels(rows) == {"Acme Health": 2}   # one iCIMS tenant, and a job-search site, are one board
    got = {p["company"]: snapshot.employer(p, "us") for p, _ in snapshot.postings("us", rows, [])}
    assert got["Acme Health"]["match"] == [] and "2 employers' hiring boards" in got["Acme Health"]["note"]
    assert got["Other Health"]["match"] == ["Other Health"]


def test_a_shared_name_is_matched_board_by_board_once_checked(monkeypatch):
    monkeypatch.setattr(snapshot, "names", lambda cc: {"Acme Health": {"boards": {
        "careers.acmehealthfl.org": {"name": "Acme Health South Florida", "match": ["ACME HEALTH SOUTH FLORIDA"]},
        "icims:acmehealthal": {"name": "Acme Health Alabama", "match": []}}}})
    rows = [{"url": "https://careers.acmehealthfl.org/job/1", "title": "RN", "company": "Acme Health"},
            {"url": "https://careers-acmehealthal.icims.com/jobs/2/rn/job", "title": "RN", "company": "Acme Health"},
            {"url": "https://jobs.acmeother.org/3", "title": "RN", "company": "Acme Health"}]
    got = [(p["company"], snapshot.employer(p, "us")["match"]) for p, _ in snapshot.postings("us", rows, [])]
    assert got == [("Acme Health South Florida", ["ACME HEALTH SOUTH FLORIDA"]), ("Acme Health Alabama", []),
                   ("Acme Health", [])]   # a board nobody checked stays unmatched


def test_a_checked_name_tied_to_a_state_needs_a_record_filing_from_it():
    from onise.registers.us_match import Sponsors
    sp = Sponsors.__new__(Sponsors)
    sp.db, sp.review, sp.search_review, sp._memo = {
        "ACME MEDICAL CENTER": {"name": "Acme Medical Center", "h1b": 0, "perm": 0, "gc_rn": 8, "last": "2026-08", "states": {"MD": 8}}}, {}, {}, {}
    emp = {"source": "snapshot", "match": ["ACME MEDICAL CENTER"]}
    assert sp.for_employer({**emp, "state": "MD"})["gc_rn"] == 8
    assert sp.for_employer({**emp, "state": "IA"}) is None
    assert sp.for_employer(emp)["gc_rn"] == 8


def test_a_state_not_yet_seen_in_the_records_waits_for_it():
    from onise.registers.us_match import Sponsors
    sp = Sponsors.__new__(Sponsors)
    sp.db, sp.review, sp.search_review, sp._memo = {
        "ACME HEALTH": {"name": "Acme Health", "h1b": 22, "perm": 2, "last": "2026-06"}}, {}, {}, {}
    emp = {"source": "snapshot", "match": ["ACME HEALTH"], "state": "MI"}
    assert sp.for_employer({**emp, "needs_state": True}) is None
    assert sp.for_employer(emp)["h1b"] == 22


def test_ad_text_never_keeps_html():
    from onise.sources.web import clean_desc
    ad = "<p><b>Bon Secours</b></p><p> </p><p><b>*Full Time*</b></p><br /><p>About Us</p><ul><li>Assess patients</li></ul>"
    assert clean_desc(ad) == "Bon Secours\n\n*Full Time*\n\nAbout Us\n\n• Assess patients"
    assert clean_desc("&lt;p&gt;Ward nurse &amp; carer&lt;/p&gt;") == "Ward nurse & carer"
    assert clean_desc("Ratio 1 < 4 and 5 > 2.") == "Ratio 1 < 4 and 5 > 2."   # not markup: left as it is
    assert clean_desc("Ward nurse.\nDays & nights.") == "Ward nurse.\nDays & nights."


def test_job_bank_do_not_apply_blocks_even_with_lmia_line():
    from onise.sources.web import clean_desc
    from onise.sponsorship import read_sponsorship
    ad = ("The employer could not find a Canadian worker for this job and applied for a Labour Market Impact Assessment "
          "(LMIA) to hire a temporary foreign worker.\n\nWho can apply for this job?\nYou can apply if you are:\n"
          "• a Canadian citizen\n• a permanent resident of Canada\n• a temporary resident of Canada with a valid work permit\n"
          "Do not apply if you are not authorized to work in Canada . The employer will not respond to your application.\n"
          "Show how to apply\nLearn more about this job")
    stance, said = read_sponsorship(ad, "Registered nurse", "CA")
    assert stance == "refuses" and said.startswith("Do not apply if you are not authorized")
    text = clean_desc(ad)
    assert "Show how to apply" not in text and "Learn more about this job" not in text and text.endswith("application.")
    open_ad = ("Who can apply for this job?\nThe employer accepts applications from:\n"
               "• Canadian citizens and permanent or temporary residents of Canada\n"
               "• other candidates, with or without a valid Canadian work permit")
    assert read_sponsorship(open_ad, "Registered nurse", "CA")[0] in ("welcomes", "offers")


def test_refusals_with_softeners_and_future_wording():
    from onise.sponsorship import read_sponsorship
    for cc, line in (("UK", "Please note visa sponsorship for this role is unfortunately not available."),
                     ("UK", "PLEASE NOTE: Sponsorship is not normally available for this vacancy - applicants must have the right-to-work."),
                     ("UK", "We have assessed this role and do not consider that we would be able to sponsor a successful candidate."),
                     ("US", "To qualify, applicants must be legally authorized to work in the United States and should not require, "
                            "now or in the future, sponsorship for employment visa status.")):
        assert read_sponsorship(line, "Staff Nurse", cc)[0] == "refuses", line
    for cc, line in (("UK", "Please note that sponsorship is not available for all roles."),
                     ("CA", "Candidates with or without sponsorship needs are welcome to apply to this role.")):
        assert read_sponsorship(line, "Staff Nurse", cc)[0] != "refuses", line


def test_the_cache_key_is_the_same_in_every_run():
    """Python orders sets differently in each process: the title pattern (and so the cache key) must not depend on it."""
    import os
    import subprocess
    import sys
    code = "from onise.sources import snapshot as s; print(s._checked_hash('us'))"
    keys = {subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True,
                           env={**os.environ, "PYTHONHASHSEED": seed}).stdout for seed in ("1", "2", "3")}
    assert len(keys) == 1
