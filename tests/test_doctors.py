"""Australian doctors (onise/doctors.py): which titles are a doctor's job, at which grade, and what counts as the ad
offering sponsorship under the doctors' rule (sponsorship.OFFER_DOCTOR_AU)."""
import pytest

from onise import doctors
from onise.countries import Country
from onise.sponsorship import read_sponsorship

TITLES = [
    ("Resident Medical Officer (PGY2+)", "junior"), ("RMO - General Rotations", "junior"), ("HMO 2027", "junior"),
    ("2027 PGY3+ Hospital Medical Officer", "junior"), ("Career Medical Officer - Emergency", "cmo"), ("CMO", "cmo"),
    ("SMO - Anaesthetics", "cmo"), ("Senior Medical Officer", "cmo"), ("Medical Officer", "cmo"),
    ("Registrar - Psychiatry", "registrar"), ("Senior Registrar - Anaesthetics", "registrar"), ("GP Registrar", "registrar"),
    ("Paediatric Advanced Trainee", "registrar"), ("Clinical Fellow - Cardiology", "fellow"), ("Anaesthetics Fellow 2027", "fellow"),
    ("Staff Specialist - Emergency Medicine", "specialist"), ("Consultant Psychiatrist", "specialist"),
    ("VMO - Obstetrics", "specialist"), ("Visiting Medical Officer - Intensive Care", "specialist"), ("Anaesthetist", "specialist"),
    ("General Practitioner", "gp"), ("VR GP | Melbourne", "gp"), ("Rural Generalist", "gp"),
    # not a doctor job we list
    ("2027 Intern", None), ("Intern (PGY1)", None), ("PGY1 Medical Officer", None), ("Clinical Nurse Consultant - Diabetes", None),
    ("Nurse Practitioner", None), ("Physician Assistant", None), ("Dentist", None), ("Dental Officer", None),
    ("Medical Workforce Manager", None), ("Director of Medical Services", None), ("Academic Registrar", None),
    ("IT Consultant", None), ("Rehabilitation Consultant", None), ("Clinical Specialist - Joint Replacement", None),
    ("Research Fellow", None), ("Registered Nurse", None), ("Clinical Neuropsychology Registrar", None),
]


@pytest.mark.parametrize("title,grade", TITLES)
def test_title(title, grade):
    role = doctors.match(title)
    assert (role or {}).get("grade") == grade, role


def test_country_au_gives_doctors_their_own_family():
    au = Country("au")
    assert au.match("Senior Registrar - Anaesthetics")["family"] == doctors.FAMILY
    assert au.match("Clinical Nurse Consultant")["family"] != doctors.FAMILY
    assert Country("uk").match("Senior Registrar - Anaesthetics") is None   # Australia only


OFFERS = [
    ("Skills in Demand (482) visa sponsorship is available for the successful candidate.", "offers"),
    ("We will sponsor a 482 or 186 visa for the right applicant.", "offers"),
    ("Sponsorship is available for overseas-trained doctors.", "offers"),
    ("482 visa holders are welcome to apply for this position.", "none"),
    ("International medical graduates with an AMC certificate are welcome to apply.", "welcomes"),
    ("This position has Area of Need status for overseas trained doctors.", "welcomes"),
    ("We hold a labour agreement with the Department of Home Affairs for doctors.", "welcomes"),
    ("Visa sponsorship is available. We are unable to offer sponsorship for this role.", "refuses"),
    ("Visa sponsorship and relocation assistance are available for the right candidate.", "offers"),
    ("For suitably qualified candidates, we may be able to offer assistance with visa sponsorship and nomination fees.", "offers"),
    ("**What's on Offer for You?**\n\n- A generous package\n- Relocation support\n- Visa sponsorship\n- Fast route to registration", "offers"),
    ("**Requirements**\n- FRACP or equivalent\n- Visa sponsorship\n", "unclear"),
    ("Benefits\n- No visa sponsorship", "refuses"),
    ("Unrestricted right to work in Australia (visa sponsorship available for suitable SIMG candidates).", "offers"),
    ("Applicants must have valid Australian work rights.", "refuses"),
]


@pytest.mark.parametrize("text,stance", OFFERS)
def test_doctor_offer(text, stance):
    assert read_sponsorship(text, "Registrar - Emergency Medicine", "AU", doctor=True)[0] == stance


def test_nurse_reading_unchanged():
    # a labour agreement still counts as an offer in a nurse's ad (the nurse rule is not changed)
    text = "We hold a labour agreement with the Department of Home Affairs for nurses."
    assert read_sponsorship(text, "Registered Nurse", "AU")[0] == "offers"
    assert read_sponsorship(text, "Registered Nurse", "AU", doctor=True)[0] == "welcomes"
    # a nurse's ad asking for work rights still refuses, even with sponsorship in the same sentence (nurse rule unchanged)
    assert read_sponsorship("Unrestricted right to work in Australia (visa sponsorship available).", "Registered Nurse", "AU")[0] == "refuses"
