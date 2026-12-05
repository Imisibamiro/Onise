"""Titles that don't say nurse ("Case Manager") are listed only when the ad itself requires a nurse licence."""
from datetime import date

import pytest

from onise import evidence as ev
from onise.brain import decide, load_policy
from onise.countries import Country
from onise.facts import nurse_licence
from onise.gate import check
from onise.record import Decision, Job
from onise.roles import Roles

TODAY = date(2026, 12, 5)
ROLES = Roles()
OFFER = "Visa sponsorship is available for this role."


def test_a_title_without_nurse_needs_the_licence_and_a_nurse_title_does_not():
    gated = ROLES.match("Case Manager - Inpatient")
    assert gated["label"] == "Nurse case manager" and gated["needs_licence"]
    assert not ROLES.match("RN Case Manager").get("needs_licence")
    assert ROLES.match("Utilization Management Specialist")["label"] == "Utilization review nurse"
    assert ROLES.match("MDS Coordinator")["label"] == "Long-term care nurse"
    assert ROLES.match("Software Engineer") is None
    assert Country("uk").match("Case Manager")["needs_licence"]


@pytest.mark.parametrize("cc,text", [
    ("us", "Requirements:\n• Current RN license in the state of Texas\n• BLS"),
    ("us", "Active Registered Nurse license required. Two years of acute care experience."),
    ("us", "Must hold an unrestricted LPN or RN license."),
    ("us", "RN or LCSW license required."),
    ("us", "Licenses and Certifications RN - Registered Nurse - State Licensure And/Or Compact State Licensure"),
    ("uk", "You will be a Registered Nurse with current NMC registration."),
    ("uk", "Essential: NMC registration as an RGN."),
    ("ca", "Current registration with the College of Nurses of Ontario (CNO) as an RN is required."),
    ("au", "Current AHPRA registration as a Registered Nurse is essential."),
])
def test_the_ad_requires_a_nurse_licence(cc, text):
    f = nurse_licence(text, cc)
    assert f and f.quote in text


@pytest.mark.parametrize("cc,text", [
    ("us", "RN license preferred. LCSW required."),
    ("us", "Must have a valid driver's license and two years of nursing experience."),
    ("us", "Bachelor's degree in nursing or social work required."),
    ("us", "Registered Nurse experience is a plus."),
    ("uk", "Previous experience in the NHS is desirable."),
    ("au", "Registration with AHPRA as a Registered Nurse would be an advantage, desirable."),
])
def test_wording_that_does_not_require_a_nurse_licence(cc, text):
    assert nurse_licence(text, cc) is None


def job(title, text):
    role = ROLES.match(title)
    lic = nurse_licence(text, "us") if role.get("needs_licence") else None
    return Job(id=title, country="US", title=title, employer="Demo Health", url="https://jobs.demosite.org/1", role=role,
               posted="2026-12-01", text=text, facts={"licence": lic} if lic else {})


def decision(j):
    found = ev.from_ad(j.text, j.title, j.country)
    return found, decide(j, found, load_policy("US"), TODAY)


def test_brain_lists_a_case_manager_only_when_the_ad_requires_a_nurse_licence():
    _, no = decision(job("Case Manager", f"Coordinate discharge plans. LCSW required. {OFFER}"))
    assert not no.listed and no.rule == "no_nurse_licence"
    _, yes = decision(job("Case Manager", f"Coordinate discharge plans. Active RN license required. {OFFER}"))
    assert yes.listed and yes.basis == "ad_offer"


def test_gate_blocks_a_case_manager_listed_without_the_licence_quote():
    j = job("Case Manager", f"Coordinate discharge plans. {OFFER}")
    found, _ = decision(j)
    offer = next(e for e in found if e.kind == "ad_offer")
    forged = Decision(True, "ad_offer", "Ad offers sponsorship", "bug", "basis", (offer.id,))
    r = check([(j, found, forged)])
    assert not r.passed
