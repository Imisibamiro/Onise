"""Golden decisions (tests/decisions.json): the brain must give each job exactly this answer, in every country."""
import json
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from onise import doctors
from onise import evidence as ev
from onise.brain import decide, load_policy
from onise.record import Evidence, Job
from onise.roles import Roles

GOLDEN = json.loads((Path(__file__).parent / "decisions.json").read_text())
TODAY = date.fromisoformat(GOLDEN["today"])
ROLES = Roles()


def build(c):
    # Australia: a doctor's title gets the doctor role first, as Country("au").match does
    role = (doctors.match(c["title"]) if c["country"] == "AU" else None) or ROLES.match(c["title"])
    job = Job(id=c["name"], country=c["country"], title=c["title"], employer="", url=c.get("url", "https://example.org/job"),
              role=role, posted=c.get("posted", "2026-11-25"), in_country=c.get("in_country", True), text=c["text"],
              via=c.get("via", "board"))
    found = ev.from_ad(job.text, job.title, job.country, doctor=doctors.is_doctor(role))
    if role and "us_counts" in c:
        found += ev.us_records(c["us_counts"], role)
    found += ev.uk_licence(c.get("uk_register")) + ev.ca_lmia(c.get("ca_lmia"))
    if "employer_page" in c:
        found += ev.employer_page(**c["employer_page"])
    found += [Evidence(**e) for e in c.get("extra_evidence", [])]
    return job, found


@pytest.mark.parametrize("c", GOLDEN["cases"], ids=[c["name"] for c in GOLDEN["cases"]])
def test_decision(c):
    job, found = build(c)
    d = decide(job, found, load_policy(c["country"]), TODAY)
    want = c["expect"]
    assert d.listed == want["listed"], d.reason
    for key in ("basis", "label", "rule"):
        if key in want:
            assert getattr(d, key) == want[key], d
    if "family" in want:
        assert (job.role or {}).get("family") == want["family"], job.role
    if "problems" in want:
        assert len(d.problems) == want["problems"], d.problems
    if d.listed:
        assert d.evidence_ids and d.policy_version


def test_same_inputs_same_answer():
    job, found = build(GOLDEN["cases"][0])
    policy = load_policy("US")
    assert decide(job, found, policy, TODAY) == decide(replace(job), list(reversed(found)), policy, TODAY)


def test_every_country_has_a_policy():
    for cc in ("US", "UK", "CA", "AU"):
        p = load_policy(cc)
        assert p["country"] == cc and p["version"].startswith(cc.lower())


def test_other_staff_wording_fits_the_job():
    """A nursing job with only other-staff filings has no nurse record; any other job may be at an employer with
    nurse filings, so it says none are for this kind of role, never 'no nurses'."""
    counts = {"h1b": 40, "perm": 25, "gc_rn": 12}
    rn = ev.us_records({"h1b": 40, "perm": 25}, ROLES.match("Registered Nurse"))
    np = ev.us_records(counts, ROLES.match("Nurse Practitioner"))
    assert "no nurses on record" in rn[0].summary
    other = next(e for e in np if e.kind == "other_staff_record")
    assert "none for this kind of role" in other.summary and "no nurses" not in other.summary


def test_lmia_dates_read_oldest_to_newest():
    from onise.evidence import ca_lmia
    ev = ca_lmia({"name": "Demo Care", "positions": 12, "nursing": {"31301": 12}, "quarters": ["2026Q2", "2025Q3", "2026Q1"]})
    assert ev[0].period == "2025Q3 to 2026Q2"


def test_an_employers_own_no_sponsorship_page_blocks_its_jobs_unless_the_ad_offers():
    policy = load_policy("au")
    no = ev.employer_refusal("https://careers.demosite.example/faq", "We can only consider applicants who already hold "
                             "the legal right to work in Australia.", date.today().isoformat())
    job = Job(id="1", country="AU", title="Registered Nurse", employer="Demo Care", url="https://careers.demosite.example/1",
              role={"family": "Nursing", "label": "Registered Nurse"}, in_country=True, text="Join our ward team.")
    page = ev.employer_page("https://careers.demosite.example/visas", "Demo Care sponsors 482 visas.", date.today().isoformat())
    d = decide(job, no + page, policy)
    assert (d.listed, d.rule) == (False, "employer_refuses") and "already hold the legal right" in d.reason
    job.text = "Join our ward team. Visa sponsorship is available for this role."
    offer = ev.from_ad(job.text, job.title, "AU")
    assert decide(job, no + offer, policy).listed     # the ad's own offer is about this job: it wins
