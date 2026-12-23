"""Dentists and therapists: the only two health jobs the list takes."""
import pytest
from tests_general.test_general import BODY, POLICY, FakeGuess, h1b

from onise.general import adtext, bucket, care, match
from onise.general.employers import Employers
from onise.general.filings import Filings
from onise.general.world import ca_au_nz, de_dk_se, names
from onise.general.world import run as world_run

FACTS = " You will treat patients in our clinic with a friendly team, plan their care and keep good notes for each visit." * 4


@pytest.mark.parametrize("title,kind", [
    ("General Dentist - Roswell, NM", "dental"), ("Orthodontist – Odessa, TX", "dental"), ("Oral & Maxillofacial Surgeon", "dental"),
    ("Physical Therapist or Physical Therapist Assistant", "therapy"), ("Speech-Language Pathologist (SLP)", "therapy"),
    ("Physical / Occupational Therapist", "therapy"), ("Registered Respiratory Therapist (RRT) - Nights", "therapy"), ("Physiotherapist", "therapy"),
    ("Physical Therapist Assistant (PTA)", ""), ("Speech Language Pathologist Assistant", ""), ("Occupational Therapist Assistant - PRN", ""),
    ("Dental Assistant - Endodontist", ""), ("Dental Hygienist", ""), ("Dental Director", ""), ("Radiation Therapist", ""),
    ("Mental Health Therapist", ""), ("Massage Therapist", ""), ("Registered Nurse", ""), ("Physician", ""), ("Orthopedic Surgeon", ""),
    ("Assistant Professor, Physical Therapist Program", ""), ("Senior Recruiter - Physical Therapists", ""), ("Civil Engineer", ""),
])
def test_only_dentists_and_therapists_are_taken(title, kind):
    assert care.kind(title) == kind


@pytest.mark.parametrize("title,cover", [
    ("Physical Therapist - PRN", True), ("Part-Time Mobile Dentist", True), ("Travel Physical Therapist", True), ("1 shift per week Dentist (86898)", True),
    ("Weekend Occupational Therapist", True), ("Speech Therapist II, Pediatrics, 24 Hours", True), ("Dentist (Saturdays – Diagnostic Only)", True),
    ("Speech Language Pathologist Full or Part Time - $80 to $90 per hour", False), ("General Dentist (Full Time or Part Time)", False),
    ("Traveling Dentist – Nursing Home Care", False), ("Respiratory Therapist - Full Time 72Hrs/Pp, 12-Hr Night Shift", False),
    ("Physical Therapist/PRN Full-Time available", True), ("Physical Therapist - Outpatient", False), ("Physical Therapist 2, FT, 9:30A-6P", False),
])
def test_cover_work_is_left_out(title, cover):
    assert care.kind(title) and care.cover(title) is cover


@pytest.fixture(scope="module")
def care_filings():
    return Filings([h1b("Physical Therapist", "Rehab People, Inc.", "29-1123", 6), h1b("Dentist", "Smile Group LLC", "29-1021", 4),
                    h1b("Orthodontist", "Smile Group LLC", "29-1023", 1), h1b("Registered Nurse", "City Hospital", "29-1141", 40),
                    h1b("Physical Therapist", "City Hospital", "29-1123", 2)])


def sort(filings, title, employer, text=FACTS):
    e, guess = Employers(filings, {}).get(employer), FakeGuess("29-1123", health=0.95, hourly=0.9)
    p = match.prove(title, e, filings, guess)
    s = bucket.sort_ad(bucket.Ad("u", title, employer, "Austin, TX"), e, p, adtext.read(title, text), POLICY)
    return s, p


def test_the_filings_for_that_very_occupation_are_the_proof(care_filings):
    s, p = sort(care_filings, "Physical Therapist - Outpatient", "Rehab People, Inc.")
    assert s.group == "likely" and p.count == 6 and match.shown_field(p) == "therapy"
    s, p = sort(care_filings, "General Dentist", "Smile Group LLC")
    assert s.group == "likely" and match.shown_field(p) == "dental"
    assert sort(care_filings, "Occupational Therapist", "Rehab People, Inc.")[0].group == "maybe"      # other filings, not for this job
    assert sort(care_filings, "Orthodontist", "Smile Group LLC")[0].group == "maybe"
    assert sort(care_filings, "Physical Therapist", "City Hospital")[0].group == "maybe"               # two filings are not enough
    assert sort(care_filings, "Registered Nurse", "City Hospital")[0].group == "health"                # still stays out
    assert sort(care_filings, "Physical Therapist - PRN", "Rehab People, Inc.")[0].group == ""


def test_an_offer_or_a_refusal_in_the_ad_decides(care_filings):
    offer = FACTS + "\nH-1B visa sponsorship is available for qualified candidates."
    assert sort(care_filings, "General Dentist", "No Filings Dental", offer)[0].group == "yes"
    assert sort(care_filings, "Physical Therapist PRN", "No Filings Dental", offer)[0].group == ""
    assert sort(care_filings, "Physician", "No Filings Dental", offer)[0].group == "health"
    assert sort(care_filings, "Physical Therapist", "Rehab People, Inc.", FACTS + "\nWe do not offer visa sponsorship for this role.")[0].group == "no"
    part = "Part-Time | 1–2 Days per Week | $10,000 Sign-On Bonus | Visa Sponsorship Available\n"
    assert sort(care_filings, "Endodontist", "No Filings Dental", part + FACTS)[0].group == ""


# ---- wording found by the website session

@pytest.mark.parametrize("title,line", [
    ("Dentist Job in Gorham Maine", "Invisalign: Yes"), ("Dentist", "Visalign: Yes"), ("General Dentist", "- Visa Assistance"),
    ("Respiratory Therapist", "Visa Sponsorship Available (Nursing and Lab roles)"),
    ("Civil Engineer", "Visa sponsorship is available for nursing positions."),
])
def test_not_an_offer_for_this_job(title, line):
    assert not adtext.read(title, BODY + "\n- Paid holidays\n" + line + "\n- Free parking").offer


@pytest.mark.parametrize("title,line", [
    ("Physical Therapist", "H-1B sponsorship is available for physical therapist positions."), ("Software Engineer", "We offer visa sponsorship for technical roles."),
    ("Civil Engineer", "Visa sponsorship is available for this position."), ("Lead Deployment Partner", "Acme offers visa sponsorship for qualified candidates for this position."), ("Lab Director", "Visa Sponsorship Available (Nursing and Lab roles)"),
])
def test_an_offer_that_names_this_job_counts(title, line):
    assert adtext.read(title, BODY + "\n" + line).offer


def test_long_lines_are_cut_between_words():
    line = ("Outpatient Physical Therapist, occupational and speech roles across the whole region with flexible days for every single clinician "
           "– Home & Community Visits (pay per unit compensation) H1B Sponsorship available for qualified clinicians New Graduates eligible for "
           "our nationally known mentor program for people at the start of their career, and a long list of other good things that we offer everyone")
    said = adtext.read("Physical Therapist", BODY + "\n" + line).offer
    assert said.startswith("H1B Sponsorship available for qualified clinicians") and said.endswith(" …") and said[:-2] in line
    bullets = "$15K relocation bonus • Profit share • Mentorship available • Visa sponsorship available • Open to 2027 graduates and residents " * 3
    assert adtext.read("Dentist", BODY + "\n" + bullets.strip()).offer == "Visa sponsorship available"


# ---- the nine other countries

@pytest.mark.parametrize("title,kind", [
    ("Zahnarzt (m/w/d)", "dental"), ("Zahnarzt/-ärztin / Fachrichtung KFO (m/w/d)", "dental"), ("Kieferorthopäde (m/w/d)", "dental"), ("Tandarts Utrecht", "dental"),
    ("Tandläkare till klinik i Malmö", "dental"), ("Tandlæge til Ribe", "dental"), ("Dentiste-Santé Dentaire", "dental"), ("Physiotherapeut*in (m/w/d)", "therapy"),
    ("Klinisch fysiotherapeut(e)", "therapy"), ("Logopäde / Logopädin", "therapy"), ("Leg. Fysioterapeut", "therapy"), ("Arbetsterapeut", "therapy"),
    ("Physiothérapeute - Clinique du Parc", "therapy"), ("Inhalothérapeute", "therapy"), ("Orthophoniste", "therapy"),
    ("Zahnarzthelferin (m/w/d)", ""), ("Zahnmedizinische Fachangestellte", ""), ("Tandartsassistente", ""), ("Balie assistent tandarts", ""), ("Technologue en physiothérapie", ""),
    ("Pflegefachkraft", ""), ("Verpleegkundige", ""), ("Tandplejer", ""),
])
def test_titles_in_other_languages(title, kind):
    assert care.kind(title) == kind


def test_the_other_countries_take_them_too():
    assert names.excluded("Physiotherapeut (m/w/d)", "Reha GmbH", "x") == "" and names.also_out("Tandarts Zeeland") == ""
    assert de_dk_se.excl("Zahnarzt (m/w/d)", "Praxis Meyer", "x", "") == "" and de_dk_se.excl("Arzt (m/w/d)", "Klinik", "x", "") == "health or care"
    assert names.excluded("Ausbildung Ergotherapeut (m/w/d)", "Reha GmbH", "x") == "intern, part-time or temporary"
    assert names.excluded("Senior Physiotherapist - MSK (Bank)", "Circle", "x") == "intern, part-time or temporary"
    assert names.excluded("Registered Nurse", "Clinic", "x") == "health or care" and names.excluded("Therapy Assistant", "Clinic", "x") == "health or care"
    assert names.shown_field("Occupational Therapist - Adult", "other", "health", 0.9) == "therapy"
    assert names.shown_field("Associate Dentist", "business") == "dental"


def test_canada_asks_for_an_approval_for_that_very_occupation():
    assert ca_au_nz.drop("Physiotherapist - Clinical Lead", "Clinic", "x", "") == ""
    assert ca_au_nz.family("Associate Dentist")[1].match("31110") and not ca_au_nz.family("Associate Dentist")[1].match("31202")
    assert ca_au_nz.family("Physiotherapist")[1].match("31202") and ca_au_nz.family("Speech-Language Pathologist")[1].match("31112")


def test_an_answer_box_is_quoted_from_the_ad():
    offers = ca_au_nz.judge("<p>Travel: 10%</p><p>Available for Work Visa Sponsorship? Yes</p>")[3]
    assert offers == ["Available for Work Visa Sponsorship? Yes"]


def test_recruiters_and_polite_words_in_the_other_countries():
    assert names.excluded("Physiotherapeut/in", "PhysioMatch", "join") == names.excluded("Ergotherapist", "Personalbüro Muster", "x") == "staffing agency"
    assert not ca_au_nz.judge("<p>Employer LMIA support maybe available for eligible applicants subject to internal approval.</p>")[3]
    assert ca_au_nz.judge("<p>Relocation assistance and visa sponsorship available for eligible candidates</p>")[3]


def test_filings_of_a_sister_company_can_be_kept_from_counting():
    f = Filings([h1b("Physical Therapist", "Clinics Of Ohio", "29-1123", 4),
                 h1b("Civil Engineer", "Big Services", "17-2051", 9),
                 h1b("Civil Engineer", "Alpha Unit", "17-2051", 3)])
    link = {"names": ["ALPHA UNIT", "BIG SERVICES", "CLINICS OF OHIO"], "how": "reviewed link"}
    group = Employers(f, {"links": {"Big Group": link}}).get("Big Group")
    assert match.care_proof("Physical Therapist", group, f).kind == "occupation"
    # the names shown are those that filed for that very job
    assert group.filers("occupation", "29-1123", "") == ["CLINICS OF OHIO"]
    assert group.filers("title", "", "civil engineer") == ["BIG SERVICES", "ALPHA UNIT"]
    apart = Employers(f, {"links": {"Big Group": link | {"not_for": ["therapy"]}}}).get("Big Group")
    assert match.care_proof("Physical Therapist", apart, f).why_not == "no proof" and apart.occupations["17-2051"] == 12


def test_a_hospitals_own_temp_firm_and_travel_jobs():
    assert care.cover("Physical Therapist Outpatient - $80hr - FlexStaff") and care.cover("Internal Travel Physical Therapist")


def test_part_time_and_contractor_ads_in_the_other_countries(monkeypatch):
    monkeypatch.setattr(ca_au_nz, "sort", lambda x, text, read: world_run.Verdict("likely", "official list and occupation"))
    def group(opening, title="Physiotherapist"):
        return world_run._sort([({"cc": "CA", "title": title, "row": 1}, opening + FACTS * 3)])[0][1].group
    assert group("<p>Any Clinic</p><p>Part-time | Flexible schedule</p>") == ""
    assert group("Any Clinic Independent Contractor 1 Main Street") == ""
    assert group("Any Clinic Permanent Full-Time and/or Part-time") == "likely"
    assert group("Both Employee and Independent Contractor arrangements are available") == "likely"
    assert group("Part-time | Flexible schedule", "Civil Engineer") == "likely"       # other jobs keep their own rules
