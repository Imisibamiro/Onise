"""The general jobs run (onise/general): proof, the ad's words, sorting, repeats and the files."""
import numpy as np
import pytest

from onise.general import adtext, bucket, match, model
from onise.general.employers import Employers
from onise.general.filings import Filings
from onise.general.titles import field, norm_title, pieces

POLICY = {"max_age_days": 120, "open_check_days": 21, "undated_systems_left_out": ["pageup"], "paused": {"Texas": "2027-05-31"},
          "period": "October 2025 to September 2026"}
TODAY = "2026-12-22"
BODY = " We build bridges and roads with a friendly team across several offices. You will design, review and manage projects." * 4


class FakeGuess:
    """Stands in for the title model: one occupation, and how sure."""
    def __init__(self, code="17-2051", sure=0.9, health=0.0, hourly=0.0):
        self.code, self.sure, self.health, self.hourly, self._top = code, sure, health, hourly, {code: sure}

    support = model.Guess.support


def h1b(title, name, soc, n, state="CA", status="Certified", trade="", visa="H-1B"):
    return ("LCA", status, visa, title, name, trade, soc, state, n)


@pytest.fixture(scope="module")
def filings():
    return Filings([
        h1b("Civil Engineer", "Bridge Builders, Inc.", "17-2051", 9), h1b("Civil Engineer", "Other Co", "17-2051", 40),
        h1b("Bridge Wizard", "Bridge Builders, Inc.", "17-2051", 4), h1b("Bridge Wizard", "Else", "17-2061", 4),
        h1b("Manager", "Bridge Builders, Inc.", "11-9041", 5), h1b("Manager", "Else", "13-1111", 50),
        h1b("Accountant", "Two Filings LLC", "13-2011", 2), h1b("Accountant", "Else", "13-2011", 60),
        h1b("Data Analyst", "Denied Corp", "15-2051", 30, status="Denied"), h1b("Data Analyst", "Chile Co", "15-2051", 30, visa="H-1B1 Chile"),
        h1b("Registered Nurse", "City Hospital", "29-1141", 30), h1b("Assistant Professor", "Lake University", "25-1099", 12, "MI"),
        ("PW", "Certified", "", "Data Analyst", "Wage Only Co", "", "15-2051", "NY", 9),
        h1b("Civil Engineer", "Apollo", "17-2051", 5, "NJ"), h1b("Civil Engineer", "Texas State University", "17-2051", 8, "TX"),
    ])


@pytest.fixture(scope="module")
def employers(filings):
    return Employers(filings, {"links": {"BB": {"names": ["BRIDGE BUILDERS"], "how": "reviewed link"}}, "staffing": ["Bodies Now"],
                               "not_linked": ["Else"], "shown_as": {"BB": "Bridge Builders"}})


def prove(filings, employers, title, employer, **g):
    return match.prove(title, employers.get(employer), filings, FakeGuess(**g))


# ---- titles and filings

def test_titles_are_cleaned_the_same_way():
    assert norm_title("Senior Civil Engineer II - Bridges (Hybrid)") == "civil engineer"
    assert field("15-1252") == "tech" and field("29-1141") == "health" and field("99-0000") == ""


def test_only_certified_h1b_and_perm_filings_count(filings):
    assert filings.total["BRIDGE BUILDERS"] == 18
    for name in ("DENIED", "CHILE", "WAGE ONLY"):
        assert name not in filings.total
    assert filings.code["data analyst"] == "15-2051"     # but every filing teaches what a title means
    assert "bridge wizard" not in filings.code           # half and half: the title means no one occupation


# ---- proof

def test_same_occupation_is_proof(filings, employers):
    p = prove(filings, employers, "Civil Engineer - Rail", "Bridge Builders", sure=0.1)
    assert (p.kind, p.count, p.occupation) == ("occupation", 13, "17-2051")


def test_same_title_is_proof_when_the_title_has_two_occupations(filings, employers):
    assert prove(filings, employers, "Bridge Wizard", "BB", sure=0.1).kind == "title"


def test_two_filings_are_not_enough(filings, employers):
    p = prove(filings, employers, "Accountant", "Two Filings LLC", code="13-2011", sure=0.99)
    assert p.kind == "" and p.why_not == "no proof"


def test_manager_alone_proves_nothing(filings, employers):
    assert prove(filings, employers, "Manager", "BB", code="35-9099", sure=0.9).why_not == "title too general"
    assert prove(filings, employers, "Manager, Bridge Design", "BB", sure=0.9).kind == "title"


def test_an_estimate_needs_80_percent(filings, employers):
    assert prove(filings, employers, "Structures Specialist, Rail", "BB", sure=0.85).kind == "estimated"
    assert prove(filings, employers, "Structures Specialist, Rail", "BB", sure=0.75).kind == ""


def test_the_number_shown_is_for_one_occupation(filings):
    both = Filings([h1b("Product Designer", "Shop Co", "15-1255", 30), h1b("Coder", "Shop Co", "15-1252", 9000)])
    guess = FakeGuess(code="15-1255", sure=0.6)
    guess._top = {"15-1255": 0.6, "15-1252": 0.3}
    p = match.prove("Rail Product Designer, Prime", Employers(both, {}).get("Shop Co"), both, guess)
    assert (p.kind, p.count, p.occupation) == ("estimated", 30, "15-1255")


def test_health_jobs_are_never_general(filings, employers):
    assert prove(filings, employers, "Registered Nurse", "City Hospital").why_not == "health"
    assert prove(filings, employers, "Care Partner", "BB", health=0.6).why_not == "health"
    assert not match.health_title("Clinical Data Engineer") and match.health_title("Clinical Pharmacist")


def test_professor_of_a_subject(filings, employers):
    p = prove(filings, employers, "Tenure-Track Assistant Professor of Chemistry", "Lake University", code="19-2031", sure=0.5)
    assert (p.kind, p.count) == ("title", 12)
    assert prove(filings, employers, "Assistant Professor of Surgery", "Lake University", sure=0.5, health=0.9).why_not == "health"


# ---- employers

def test_names_are_never_guessed(employers):
    assert employers.get("Bridge Builders").how == "exact" and employers.get("BB").how == "reviewed link"
    assert not employers.get("Bridge Builders of Ohio").total and not employers.get("Else").total


def test_one_word_name_must_match_on_state(employers):
    e = employers.get("Apollo")
    assert employers.doubt(e, "Austin, TX") and not employers.doubt(e, "Newark, NJ")


# ---- the ad's words

@pytest.mark.parametrize("line", [
    "We are unable to sponsor visas for this role.",
    "Applicants must be authorized to work in the United States without the need for sponsorship now or in the future.",
    "Visa sponsorship: No",
    "U.S. citizenship is required.",
    "Must be able to obtain a Secret clearance.",
])
def test_refusals(line):
    r = adtext.read("Civil Engineer", BODY + "\n" + line + "\n" + BODY)
    assert r.no and r.quote and not r.offer


@pytest.mark.parametrize("line", [
    "Visa sponsorship: We do sponsor visas!",
    "Visa sponsorship is available for this position.",
    "Is this role eligible for visa sponsorship? Yes",
])
def test_offers(line):
    r = adtext.read("Civil Engineer", BODY + "\n" + line + "\n" + BODY)
    assert r.offer and not r.no


@pytest.mark.parametrize("line", [
    "Visa sponsorship may be available in limited cases.",
    "Visa sponsorship available:",
    "Our executive sponsor will support you.",
])
def test_not_an_offer(line):
    assert not adtext.read("Civil Engineer", BODY + "\n" + line + "\n" + BODY).offer


# 23 December 2026: ads on the list that refuse. A "<" of the ad's own was read as web code, and took the refusal after it along
@pytest.mark.parametrize("text", [
    "Travel: <5% Location: Springfield This position does not support immigration sponsorship. Contact us at <jobs@example.com>",
    "< 2 years' experience preferred. We are unable to provide sponsorship or take over sponsorship of an employment visa at this time. <jobs@example.com>",
    "Some travel (<25%) is required. We do not anticipate providing sponsorship for employment visa status (e.g., H-1B or TN status). <https://example.com/help>",
    "<p>Travel &lt;5%</p><p>We are unable to sponsor visas for this role.</p><p>Apply now</p>",
])
def test_a_less_than_sign_hides_nothing(text):
    r = adtext.read("Civil Engineer", BODY + "\n" + text + "\n" + BODY)
    assert r.no and "sponsor" in r.quote and not r.offer


def test_web_code_still_goes():
    text = '<!-- a > b --><p class="x">Pay <b>$90,000</b></p><br/>Visa sponsorship is available for this position.<a href="https://example.com">Apply</a>'
    assert adtext.flat(text) == "Pay $90,000 Visa sponsorship is available for this position. Apply"
    assert adtext.flat("Travel <5% and > 3 years") == "Travel <5% and > 3 years"
    assert adtext.read("Civil Engineer", BODY + text + BODY).offer


@pytest.mark.parametrize("line", [
    "Current legal authorization to work in the United States on a full-time basis without the need for immediate or future employer sponsorship",
    "- Full-time role, does not open for a sponsorship.",
    "This role is not currently open to visa sponsorship.",
    "The college currently declines to sponsor foreign international candidates.",
    "Applicants requiring sponsorship are not being considered at this time.",
    "Eligibility to work in the United States is required as the company will not pursue visa sponsorship for these positions.",
    "• Professional Engineer registration. • US Citizen • 10+ years of relevant experience.",
    "US Citizenship; ability to obtain and maintain a Government Common Access Card",
    "Minimum Qualifications: " + "able to handle many duties, not limited to these, and " * 12 + "the company will not pursue visa sponsorship for these positions.",
])
def test_refusals_in_other_words(line):
    assert adtext.read("Civil Engineer", BODY + "\n" + line + "\n" + BODY).no


@pytest.mark.parametrize("line", [
    "We hold current industry registrations without the need for a new sponsor firm.",
    "You will run events without the need for outside help, and work with our executive sponsor.",
    "This role is not open for internal transfers. Our sponsors fund the lab.",
    "The office is not open for visitors on days with sponsored events.",
    "The University reserves the right to decline sponsorship where government-imposed fees render it impracticable.",
    "Limited immigration sponsorship may be available.",
    "Candidates who don't need sponsorship are just as welcome.",
    "We do not pursue every lead, and a senior sponsor will guide your work.",
    "Citizenship; community; care: these are our values.",
])
def test_not_a_refusal(line):
    assert not adtext.read("Civil Engineer", BODY + "\n" + line + "\n" + BODY).no


@pytest.mark.parametrize("title", [
    "Software Engineer (does not qualify for immigration support)",
    "Senior Software Engineer | US Citizens & Green Card Holders Only",
    "Director, Cloud Architecture (U.S. Citizen) [I.C.]",
    "Civil Engineer - No Visa Sponsorship",
])
def test_a_title_that_refuses(title):
    r = adtext.read(title, BODY + "\nVisa sponsorship is available for this position.\n" + BODY)
    assert r.no and r.quote == title and not r.offer


@pytest.mark.parametrize("title", [
    "Applied Scientist, Sponsored Products", "Business Immigration Attorney", "Visa Pay Product Manager",
    "Team Lead, Sponsorships and Activations", "Civil Engineer (Visa Sponsorship Available)", "Citizen Services Product Manager",
])
def test_a_title_that_does_not_refuse(title):
    assert not adtext.read(title, BODY).no


def test_an_ad_that_says_both_is_a_refusal():
    r = adtext.read("Civil Engineer", BODY + "\nWe sponsor visas.\nWe are not able to sponsor visas for this role.\n" + BODY)
    assert r.no and not r.offer


def test_an_ad_without_text():
    assert adtext.read("Civil Engineer", None).leave == "no real ad text" and adtext.read(None, "").leave == "no real ad text"


def test_the_quote_of_an_answered_box_stops_at_the_answer():
    assert adtext.read("Engineer", BODY + " Domestic VISA Sponsorship: Yes Travel: 10% " + BODY).offer == "VISA Sponsorship: Yes"


@pytest.mark.parametrize("text", [
    "Must have valid U.S. work authorization without requiring current or future U.S. visa sponsorship.",
    "Work Authorization: Must possess valid work authorization without the requirement for current or future\nvisa sponsorship.",
    "\n**Visa Sponsorship**\n\nRLF is not accepting applications for sponsorship at this time (e.g., H-1B or TN Visas).\n",
    "\nIs this role eligible for sponsorship? Yes ____ No__X__\n",
])
def test_a_refusal_cut_in_two_is_still_a_refusal(text):
    r = adtext.read("Civil Engineer", BODY + " " + text + " " + BODY)
    assert r.no and not r.offer


@pytest.mark.parametrize("text", [
    "\n**VISA Sponsorship:**\n**Travel Requirements:**\n",                                 # a label nobody filled in
    "\nIs this role eligible for sponsorship? Yes ____ No ____\n",
    "\n**Visa Sponsorship**\n\nAsk the recruiter about this.\n",
    "\nWe connect nurses with hospitals ready to offer Green Card sponsorship, creating opportunities.\n",
    "\nRemote roles are not eligible for U.S. visa sponsorship.\n",
])
def test_not_an_offer_and_not_a_refusal(text):
    r = adtext.read("Civil Engineer", BODY + " " + text + " " + BODY, "Austin, Texas")
    assert not r.offer and not r.no


def test_the_answer_to_the_question_before():
    r = adtext.read("Civil Engineer", BODY + " Project Only Hire: No Visa Sponsorship Available: Yes Recruiter: A " + BODY)
    assert r.offer == "Visa Sponsorship Available: Yes" and not r.no


def test_remote_roles_line_counts_for_remote_jobs():
    text = BODY + " \nRemote roles are not eligible for U.S. visa sponsorship.\n " + BODY
    assert adtext.read("Civil Engineer", text, "Remote, US").no


@pytest.mark.parametrize("text, quote", [
    ("\n- Unlimited PTO\n- Visa sponsorship\n- 4% 401k matching\n", "- Visa sponsorship"),
    ("\n🥕 Meal stipend\n\n🌎 Visa sponsorship\n\n🤝 Coaching\n", "🌎 Visa sponsorship"),
    ("\n### Visa Sponsorship\n\nAcme sponsors qualified candidates for H-1B, O-1 and TN visas.\n",
     "Acme sponsors qualified candidates for H-1B, O-1 and TN visas."),
])
def test_an_offer_under_a_heading_or_in_a_list(text, quote):
    assert adtext.read("Civil Engineer", BODY + " " + text + " " + BODY).offer == quote


def test_ads_that_are_not_for_the_site():
    assert adtext.read("Civil Engineer", "Apply now.").leave == "no real ad text"
    assert adtext.read("Civil Engineer (Contract)", BODY).leave.startswith("temporary")
    assert adtext.read("Civil Engineer", BODY + " Our client is seeking an engineer. " + BODY).leave == "agency or contract"


def test_places_outside_the_us():
    assert adtext.abroad("Toronto, Ontario, Canada") and adtext.abroad("Tel Aviv, IL") and adtext.abroad("Hyderabad, IN")
    assert not adtext.abroad("Austin, TX") and not adtext.abroad("Mexico, Missouri, United States") and not adtext.abroad("")


# ---- sorting

def sort(filings, employers, title="Civil Engineer", employer="BB", text=BODY, location="Oakland, CA", read=True, **g):
    ad = bucket.Ad("https://x.example/1", title, employer, location, "greenhouse", "2026-12-01", TODAY)
    e = employers.get(employer)
    p = match.prove(title, e, filings, FakeGuess(**g))
    return bucket.sort_ad(ad, e, p, adtext.read(title, text) if read else None, POLICY,
                          employers.doubt(e, location) if e.total and p.kind else "")


def test_the_four_groups(filings, employers):
    offer, refusal = BODY + "\nVisa sponsorship is available for this position.\n", BODY + "\nWe cannot sponsor visas.\n"
    assert sort(filings, employers).group == "likely"
    assert sort(filings, employers, text=offer).group == "yes"
    assert sort(filings, employers, text=refusal).group == "no"
    assert sort(filings, employers, title="Head Chef", code="35-1011", read=False).group == "maybe"
    assert sort(filings, employers, employer="Nobody", text=offer).group == "yes"      # an offer needs no filings
    assert sort(filings, employers, employer="Nobody").group == ""                      # no filings, no offer: left out


def test_what_is_left_out(filings, employers):
    assert sort(filings, employers, employer="Bodies Now").group == ""
    assert sort(filings, employers, location="Toronto, Ontario, Canada").group == ""
    assert sort(filings, employers, title="Registered Nurse").group == "health"
    assert sort(filings, employers, employer="Apollo", location="Austin, TX").why == "one-word name, not confirmed"


@pytest.mark.parametrize("employer, title, kind, group", [
    ("CBRE HV", "Building Engineer", "estimated", "maybe"),
    ("CBRE", "Mobile Engineer", "occupation", "maybe"),
    ("CBRE", "Senior Project Manager", "title", "likely"),
    ("Expedia", "Senior Mobile Engineer", "occupation", "likely"),                  # an app developer
    ("Amazon", "Data Center Chief Engineer - Nights", "estimated", "maybe"),
    ("Jacobs", "Building Mechanical Engineer", "estimated", "likely"),
])
def test_looking_after_a_building_is_not_engineering(employers, employer, title, kind, group):
    ad = bucket.Ad("https://a.co/1", title, employer, "Austin, TX", "workday")
    proof = match.Proof(kind=kind, count=30, occupation="17-2051")
    assert bucket.sort_ad(ad, employers.get("BB"), proof, adtext.read(title, BODY), POLICY).group == group


def test_a_state_pause_holds_filings_but_not_an_offer(filings, employers):
    assert sort(filings, employers, employer="Texas State University", location="San Marcos, TX").group == "maybe"
    offer = BODY + "\nVisa sponsorship is available for this position.\n"
    assert sort(filings, employers, employer="Texas State University", location="San Marcos, TX", text=offer).group == "yes"


def test_a_likely_job_is_never_shown_without_reading_its_ad(filings, employers):
    assert sort(filings, employers, read=False).group == "maybe"


# ---- still open?

def opened(posted="", system="workday", closes="", check=None):
    return bucket.opened(bucket.Ad("u", "t", "e", "", system, posted, TODAY, closes), check, TODAY, POLICY)


def test_open_rules():
    assert opened("2026-12-01") == ("", {"by": "job data", "on": TODAY})
    assert opened(check={"result": "open", "on": "2026-12-20"}) == ("", {"by": "us", "on": "2026-12-20"})
    assert opened(check={"result": "closed", "on": "2026-12-20"})[0] and opened(closes="2026-12-21")[0]
    assert opened(system="pageup")[0]
    assert opened(check={"result": "open", "on": "2026-11-01"})[1]["by"] == "job data"     # our look is too old to count


def test_age():
    ad = bucket.Ad("u", "t", "e", posted="2026-08-23")
    assert bucket.too_old(ad, TODAY, 120) and not bucket.too_old(bucket.Ad("u", "t", "e", posted="2026-08-24"), TODAY, 120)
    assert bucket.too_old(bucket.Ad("u", "t", "e"), TODAY, 120, "2026-08-01")              # no date: from when we first saw it
    assert not bucket.too_old(bucket.Ad("u", "t", "e"), TODAY, 120)


# ---- repeats and files

def row(url, job="Civil Engineer", employer="Acme", location="Austin, TX", posted="2026-12-01", sponsorship="likely", raw=None):
    return {"url": url, "job": job, "employer": employer, "location": location, "posted": posted, "sponsorship": sponsorship,
            "_raw": raw or employer}


def test_repeats():
    rows = [row("a"), row("b", location="Austin, Texas, United States", posted="2026-12-05"), row("c", location="Dallas, TX"),
            row("d", sponsorship="yes", posted="2026-11-01")]
    out, repeats, no = bucket.without_repeats(rows)
    assert [r["url"] for r in out] == ["d", "c"] and repeats == 2 and no == 0 and "_raw" not in out[0]


def test_a_refusal_on_another_board_wins():
    out, _, no = bucket.without_repeats([row("a"), row("b", job="Architect")], [row("z", employer="Acme, Inc.")])
    assert [r["url"] for r in out] == ["b"] and no == 1


def test_files_and_the_drop_guard(tmp_path):
    bucket.write(tmp_path, {"yes": [{"a": 1}], "no": []}, {"shown": 1})
    assert bucket.read_group(tmp_path, "yes") == [{"a": 1}] and bucket.read_group(tmp_path, "maybe") == []
    assert not list(tmp_path.glob("*.part"))
    assert bucket.fell(1000, 700) and not bucket.fell(1000, 800) and not bucket.fell(0, 5)


# ---- the title model (a tiny one made here: the real file is private)

def test_the_model_runs_on_numpy(tmp_path):
    ids = np.array(sorted(set(pieces("civil engineer"))), dtype=np.int32)
    np.savez(tmp_path / "m.npz", ids=ids, pieces=np.full((len(ids), 2), 100, dtype=np.int8), scale=np.array([0.05, 0.0], dtype=np.float32),
             out=np.array([[1, 0], [-1, 0], [0, 0]], dtype=np.float32), bias=np.zeros(3, dtype=np.float32), codes=np.array(["17-2051", "29-1141"]))
    g = dict(model.Model(tmp_path / "m.npz").read(["Civil Engineer", "zzz"]))
    assert g["Civil Engineer"].code == "17-2051" and g["Civil Engineer"].sure > 0.9 and g["Civil Engineer"].support({"17-2051": 3}) > 0.9
    assert g["zzz"].sure < 0.4


def test_the_same_job_under_a_short_and_a_long_name_is_shown_once():
    def job(employer, location, title="Staff Backend Engineer"):
        return {"employer": employer, "job": title, "location": location}
    rows = [job("Monzo", "London"), job("Monzo Bank", "London, Greater London, England"), job("Monzo Bank", "Cardiff, UK"),
            job("Beneva Inc.", "Québec, QC, CAN; Longueuil"), job("Beneva", "Quebec, Quebec | Longueuil"),
            job("Howden Group", "London"), job("Howden Re", "London, United Kingdom"),
            job("University of Michigan", "Ann Arbor, MI"), job("University of Miami", "Ann Arbor, MI"),
            job("TELUS", "Toronto, Canada"), job("TELUS Health", "Montreal, Canada")]
    kept, out = bucket.one_name_each(rows)
    assert out == 3 and [r["employer"] for r in kept] == ["Monzo", "Monzo Bank", "Beneva Inc.", "Howden Group", "University of Michigan",
                                                          "University of Miami", "TELUS", "TELUS Health"]
