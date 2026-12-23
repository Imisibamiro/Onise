"""Care staff named by their short names stay off the list, in every country."""
import pytest

from onise.general import match
from onise.general.world.names import excluded

CARE = ["Outpatient NP - North Region", "NP or PA - Pain Management", "Advanced Practice Provider (NP/PA)", "APRN - Outpatient", "Instructor - Pain Services APP (APRN / AC)",
        "CRNA (Weekdays)", "CRNP", "FNP/PA", "FNP-C - Clinic", "PA-C, Orthopedics", "RN", "RN- shift", "RPN/RN", "LPN - Seniors Care", "Ambulatory LVN", "NNP Manager",
        "advanced practice clinician"]
OTHER = ["Senior Scientist, LNP Formulations", "SAP Data Migration Lead / SNP Lead", "CNP Cafeteria Worker", "Engineering Manager - PAC", "Launcher Engineer, PAC-3",
         "Account Representative - PNP", "Bioprocess Scientist - RNA", "Program Manager, NP&I", "Researcher, NP-hard Problems", "Electrical Engineer (Hanover, PA)",
         "Engineering Manager, MD", "Metro App. Engineer", "Snp Analyst", "Housekeeper - Green Valley NP", "Night Audit - Green Valley NP", "Engineer III (Utility) - NP", "Nuclear Security Officer - NP 7", "Senior Sous Chef - np", "Best Practice Manager"]


@pytest.mark.parametrize("title", CARE)
def test_short_names_of_care_staff(title):
    assert match.health_title(title) and excluded(title, "Acme Ltd", "greenhouse") == "health or care"


@pytest.mark.parametrize("title", OTHER)
def test_letters_that_mean_something_else(title):
    assert not match.health_title(title) and excluded(title, "Acme Ltd", "greenhouse") != "health or care"


@pytest.mark.parametrize("title", ["Physical Therapist - Easton, PA", "Dentist (NP coverage on site)"])
def test_dentists_and_therapists_still_have_their_own_rule(title):
    assert excluded(title, "Acme Ltd", "greenhouse") != "health or care"
