"""The nine countries outside the US: one small ad for each rule."""
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pytest

from onise.general import source
from onise.general.world import ca_au_nz, de_dk_se, gb_ie_nl, lists, run
from onise.general.world.base import Verdict, quote
from onise.general.world.names import also_out, shown_field, shown_name

POLICY = {cc: {"source": "the list"} for cc in run.RULES}
LONG = "You will design services with a small team and look after them in production. " * 12


def ad(cc, title="Software Engineer", company="Acme Ltd", location="", **more):
    place = {"GB": "London, UK", "IE": "Dublin, Ireland", "NL": "Amsterdam, Netherlands", "CA": "Toronto, ON, Canada",
             "AU": "Sydney, Australia", "NZ": "Auckland, New Zealand", "DE": "Berlin, Germany", "DK": "Copenhagen, Denmark",
             "SE": "Stockholm, Sweden"}[cc]
    x = {"row": 1, "cc": cc, "url": "https://x.test/1", "title": title, "company": company, "system": "greenhouse",
         "location": location or place, "region": "", "posted": "2026-12-01", "seen": "2026-12-22", "closes": "", "employment": "",
         "salary_min": None, "salary_max": None, "salary_currency": None, "salary_period": None}
    return x | more


GB = gb_ie_nl.Official("GB", [("ACME LIMITED", "Worker (A rating)"), ("BETA HOLDINGS LTD T/A GAMMA", "Worker (A rating)")])
CA = ca_au_nz.Official([("Acme Inc.", json.dumps({"noc": ["21231-Software engineers and designers"]})),
                        ("Pipes Ltd.", json.dumps({"noc": ["72300-Plumbers"]}))], "July 2025 to June 2026", ["Pipes"])


def sort_a(text, cc="GB", listed=GB, **more):
    x = ad(cc, **more)
    why, _ = gb_ie_nl.prepare(x, listed)
    assert not why
    return gb_ie_nl.sort(x, text), x


# ---- United Kingdom, Ireland, Netherlands

def test_a_listed_employer_whose_lowest_pay_meets_the_rate_is_likely():
    v, x = sort_a(LONG + "\nSalary: £70,000 - £85,000 per year")
    assert (v.group, v.pay) == ("likely", (70000, 85000)) and x["official"] == ["ACME LIMITED"]
    words, caution = gb_ie_nl.evidence(x, v, GB)
    assert "licensed to sponsor" in words and "£70,000" in words and "offer" not in words and not caution


@pytest.mark.parametrize("pay, group, why", [
    ("", "maybe", "pay not stated"),
    ("\nSalary: £30,000 - £80,000 per year", "maybe", "pay range only partly reaches the visa rate"),
    ("\nSalary: £25,000 - £28,000 per year", "", "stated pay below the visa rate")])
def test_pay_that_does_not_settle_it_is_not_shown(pay, group, why):
    v, _ = sort_a(LONG + pay)
    assert (v.group, v.why) == (group, why)


def test_an_offer_counts_whoever_the_employer_is_and_a_refusal_beats_the_list():
    assert sort_a(LONG + "\nVisa sponsorship is available for this role.", company="Nobody Ltd")[0].group == "yes"
    v, _ = sort_a(LONG + "\nWe are unable to offer visa sponsorship.\nSalary: £70,000 - £85,000 per year")
    assert v.group == "no" and "unable" in v.words


def test_a_job_in_another_country_is_left_out():
    v, _ = sort_a(LONG + "\nSalary: £70,000 per year", location="Dubai")
    assert v.group == "" and "location" in v.why


def test_a_title_that_is_not_a_professional_job_waits():
    x = ad("GB", title="Purple Hat Person")
    assert gb_ie_nl.prepare(x, GB) == ("", False)
    assert gb_ie_nl.sort(x, None).group == "maybe"


def test_health_agencies_and_temporary_jobs_are_left_out():
    assert gb_ie_nl.prepare(ad("GB", title="Staff Nurse"), GB)[0] == "health or care"
    assert gb_ie_nl.prepare(ad("GB", company="Best Recruitment Ltd"), GB)[0] == "staffing agency"
    assert "temporary" in gb_ie_nl.prepare(ad("GB", title="Software Engineer Intern"), GB)[0]


def test_dutch_pay_that_only_fits_people_under_30_says_so():
    nl = gb_ie_nl.Official("NL", [("Acme B.V.", "123")])
    v, x = sort_a(LONG + "\nSalary: €60,000 - €70,000 per year", "NL", nl, company="Acme")
    assert v.group == "likely" and "under 30" in gb_ie_nl.evidence(x, v, nl)[1]
    v, x = sort_a(LONG + "\nSalary: €90,000 - €99,000 per year", "NL", nl, company="Acme")
    assert "any age" in gb_ie_nl.evidence(x, v, nl)[0]


def test_irish_proof_gives_the_permits_and_the_months():
    ie = gb_ie_nl.Official("IE", [("Acme Limited", "2025: 7; 2026: 5")], "January 2025 to November 2026")
    v, x = sort_a(LONG + "\nSalary: €80,000 - €90,000 per year", "IE", ie)
    assert "issued 12 work permits from January 2025 to November 2026" in gb_ie_nl.evidence(x, v, ie)[0]


def test_an_ad_without_a_country_code_is_placed_only_when_one_country_fits():
    assert gb_ie_nl.country_of("Manchester, United Kingdom") == "GB"
    assert gb_ie_nl.country_of("London, UK or Dublin, Ireland") == ""
    assert gb_ie_nl.country_of("Austin, Texas") == ""


@pytest.mark.parametrize("title, words", [
    ("Flight Test Engineer", "Valid passport and able to obtain U.S. visas for extended stays (we will support the visa process)"),
    ("Manufacturing Technician", "Candidates must meet security clearance requirements, with sponsorship provided by the company."),
    ("HR Advisor", "Support the administration of visa applications across the region."),
    ("Senior Immigration Specialist", "Support business visa applications for our UK and Ireland offices, including invitation letters"),
    ("Talent Acquisition Specialist", "Knowledge of candidate expectations, and experience supporting relocation and visa processes."),
    ("Trainee Solicitor", "We are open to sponsoring Skilled Worker visas, but only after the successful completion of a probation period."),
    ("Medical Affairs Specialist", "Learning fund, plus additional sponsorship available for bigger development goals")])
def test_sentences_about_other_visas_or_other_people_are_not_offers(title, words):
    assert not gb_ie_nl.real_offer(title, words)


def test_real_offers_are_kept_even_for_people_who_work_in_hr():
    assert gb_ie_nl.real_offer("Sales Recruiting Manager", "We do sponsor and take over sponsorship of employment visas for this role.")
    assert gb_ie_nl.real_offer("People Consulting Manager", "Visa sponsorship: Yes")
    assert gb_ie_nl.real_offer("Account Executive", "Visa sponsorship: We sponsor visas in the UK and US.")


def test_a_range_with_one_currency_sign_keeps_its_low_end():
    assert gb_ie_nl.pay("Salary from 6000 to €8000 gross per month", "EUR") == (72000, 96000)
    assert gb_ie_nl.pay("Salary: £55,000 - £65,000 per year", "GBP") == (55000, 65000)


# ---- Canada, Australia, New Zealand

def test_canada_needs_an_approval_for_this_type_of_job():
    x = ad("CA", company="Acme")
    assert ca_au_nz.prepare(x, CA) == ("", True)
    v = ca_au_nz.sort(x, LONG)
    words, caution = ca_au_nz.evidence(x, v, CA)
    assert v.group == "likely" and "July 2025 to June 2026" in words and "does not promise" in caution
    y = ad("CA", company="Acme", title="Accountant")
    assert ca_au_nz.prepare(y, CA) == ("", False) and ca_au_nz.sort(y, None).group == "maybe"


def test_a_company_ruled_out_by_hand_is_not_matched():
    x = ad("CA", company="Pipes", title="Plumber")
    ca_au_nz.prepare(x, CA)
    assert not x["official"]


def test_canadian_ads_that_ask_for_work_rights_are_not_shown():
    x = ad("CA", company="Acme")
    ca_au_nz.prepare(x, CA)
    v = ca_au_nz.sort(x, LONG + "\nApplicants must be legally entitled to work in Canada.")
    assert v.group == "no"


def test_an_offer_waits_until_a_person_has_read_it():
    x = ad("AU")
    ca_au_nz.prepare(x, None)
    text = LONG + "\nVisa sponsorship is available for the right candidate."
    new = ca_au_nz.sort(x, text)
    assert (new.group, new.waiting) == ("maybe", True) and "sponsorship" in new.offer
    assert ca_au_nz.sort(x, text, True).group == "yes"
    assert ca_au_nz.sort(x, text, False).group == ""


# ---- Germany, Denmark, Sweden

def de(text, title="Software Engineer", cc="DE"):
    x = ad(cc, title=title, company="Acme GmbH")
    assert de_dk_se.prepare(x)[0] == ""
    return de_dk_se.sort(x, text)


def test_an_offer_of_visa_help_in_english_or_german_counts():
    assert de("<p>We support you with your visa and relocation to Berlin.</p>").group == "yes"
    assert de("<p>Wir unterstützen dich beim Visum und bei der Wohnungssuche.</p>").group == "yes"


def test_a_demand_a_duty_or_a_refusal_is_not_an_offer():
    assert de("<p>You need a valid work permit for Germany.</p>").group == ""
    assert de("<p>You will support employees with visa applications.</p>", "HR Manager").group == ""
    assert de("<p>We cannot offer visa sponsorship for this role.</p>").group == "no"


def test_german_ads_say_whether_german_is_needed():
    v = de("<p>We offer visa sponsorship.</p><p>Fluent German required.</p>")
    assert v.group == "yes" and v.note == "The ad asks for German"
    assert de("<p>We offer visa sponsorship.</p>").note == ""


@pytest.mark.parametrize("words", [
    "Our organization does not possess a Labour Market Impact Assessment (LMIA) that would support the hiring of foreign workers.",
    "No LMIA is available.", "We are not able to assist with relocation or work permit applications for this role."])
def test_refusals_in_canadian_wording(words):
    assert ca_au_nz.judge(words)[1]


@pytest.mark.parametrize("words", [
    "Visa Sponsorship may be offered for the right candidate.", "Visa sponsorship may be available for select positions based on business needs.",
    "Visa sponsorship: We consider visa sponsorship available on a case-by-case basis.", "Immigration support is not automatic or guaranteed."])
def test_a_polite_maybe_is_not_an_offer(words):
    assert not ca_au_nz.judge(words)[3]
    assert ca_au_nz.judge("Visa sponsorship will be provided.")[3]


# ---- every country

def test_short_contracts_and_health_jobs_in_other_languages_are_left_out():
    assert also_out("2027 Capital Markets, Data Analyst (8 months)") and also_out("Senior Developer - 6 Month Term")
    assert also_out("Beherend Apotheker - Amsterdam") == also_out("Overseas Doctors Welcome") == "health or care"
    assert also_out("Veterinary Ophthalmologist") and not also_out("Lecturer in Veterinary Science")
    assert not also_out("Senior Software Engineer") and not also_out("Data Center Placement Engineer")


def test_a_hiring_system_label_is_not_part_of_the_name():
    assert shown_name("PwC (Crm Experienced Careers Site)") == shown_name("PwC (Nonpublic Postings)") == "PwC"
    assert shown_name("Northeastern (GBR NULondonCareers)") == "Northeastern University London"
    assert shown_name("Leonardo (UK)") == "Leonardo (UK)"


def test_the_words_shown_are_the_ones_about_the_visa():
    long = "Benefits " + "competitive salary and a friendly team " * 12 + "Visa sponsorship for employees considered " + "New office " * 20
    assert "Visa sponsorship for employees" in quote(long) and len(quote(long)) < 280
    assert quote("We sponsor visas.") == "We sponsor visas."


def test_fields():
    assert shown_field("Quantum Error Correction Theorist", "finance") == "science"
    assert shown_field("Telecommunications Rigger", "design and media") == "trades and manual"
    assert shown_field("Ingénieure en ouvrages d’art", "design and media") == "engineering"
    assert shown_field("Economist", "finance", "science", 0.9) == "science" and shown_field("Economist", "finance", "science", 0.3) == "finance"
    assert shown_field("Purple Hat Person", "other") == "other"


@pytest.mark.parametrize("cc, words", [
    ("DK", "We may be able to support you with a working visa in Copenhagen; please be prepared to discuss this topic."),
    ("DK", "Visa: We try to support non-EU residents by sponsoring visas whenever we can, but our ability is limited."),
    ("DE", "For the right candidate, we're open to discussing visa sponsorship and relocation support on an individual basis.")])
def test_a_polite_maybe_is_not_an_offer_in_germany_or_denmark_either(cc, words):
    assert not de_dk_se.judge(words, cc, "Engineer", "Acme")[0]
    assert de_dk_se.judge("We offer visa sponsorship and relocation support.", cc, "Engineer", "Acme")[0]


# ---- the run

def test_an_offer_for_people_already_there_says_so():
    v = Verdict("yes", words="Visa sponsorship: available for candidates currently living in Australia.")
    assert "already in the country" in run.shown_row("au", ad("AU") | {"official": [], "field": "tech"}, v, None, "2026-12-22", POLICY)["note"]


def test_not_already_there_is_the_opposite_and_who_pays_is_said():
    def note(words):
        return run.shown_row("se", ad("SE") | {"official": [], "field": "tech"}, Verdict("yes", words=words), None, "2026-12-22", POLICY)["note"]
    assert not note("We will support your application for work permit if you are not currently residing in Sweden.")
    assert "pay for the visa yourself" in note("Visa: Supported (candidate covers cost)")


def test_the_occupation_shown_is_the_one_most_like_the_title():
    assert run.closest("Senior Civil Engineer", ["21222-Information systems specialists", "21300-Civil engineers"]) == "Civil engineers"



def job_data(path, rows):
    """A small copy of the job data's list."""
    con = run.connect()
    con.execute("CREATE TABLE a (row BIGINT, iso VARCHAR, url VARCHAR, title VARCHAR, company VARCHAR, location VARCHAR, posted VARCHAR, closes VARCHAR)")
    con.executemany("INSERT INTO a VALUES (?,?,?,?,?,?,?,?)", rows)
    con.execute(f"""COPY (SELECT *, 'greenhouse' AS system, '' AS region, '2026-12-22' AS seen, NULL AS employment, NULL AS salary_min,
        NULL AS salary_max, NULL AS salary_currency, NULL AS salary_period FROM a) TO '{path}' (FORMAT parquet)""")
    return str(path)


def test_ads_without_a_date_too_old_or_closed_are_left_out(tmp_path):
    def row(n, posted, closes=None, iso="GB", company="Acme Ltd"):
        return (n, iso, f"https://x.test/{n}", "Software Engineer", company, "London, UK", posted, closes)
    path = job_data(tmp_path / "ads.parquet", [
        row(1, "2026-12-01"), row(2, None), row(3, "2026-01-01"), row(4, "2026-12-01", "2026-12-01"),
        row(5, "2026-12-01", "2026-12-31", iso=None), row(6, "2026-12-01", iso="DE"), row(7, "2026-12-01", company=" ")])
    early = run._early("2026-08-24", "2026-12-22")
    assert [x["row"] for x in run.ads_of(path, "gb", early, "company", ["Acme Ltd", " "])] == [1, 5]
    assert [x["row"] for x in run.ads_of(path, "de", early, "row", [1, 5, 6])] == [6]
    assert run.listed_names(path, GB) == ["Acme Ltd"] and run.listed_names(path, None) == []


def test_the_same_link_is_looked_at_once():
    kept, read, left = run.sift("gb", [ad("GB"), ad("GB")], GB)
    assert len(kept) == 1 and read == {1} and left["same link twice"] == 1


def listed_ad(n, **more):
    x = ad("GB", url=f"https://x.test/{n}", row=n, **more)
    gb_ie_nl.prepare(x, GB)
    return x


def test_the_newest_copy_of_a_job_stays_and_a_refused_job_is_not_shown_from_another_board():
    likely = Verdict("likely", pay=(70000, 80000), rate=50000)
    old, new = listed_ad(1, posted="2026-11-01"), listed_ad(2)
    groups, left = run.arrange("gb", [(old, likely), (new, likely)], GB, {}, "2026-12-22", POLICY)
    assert [r["url"] for r in groups["likely"]] == ["https://x.test/2"] and left["repeat of the same job"] == 1
    groups, left = run.arrange("gb", [(old, Verdict("no", "says no", "no visas")), (new, likely)], GB, {}, "2026-12-22", POLICY)
    assert not groups["likely"] and len(groups["no"]) == 1


def test_a_shown_job_has_the_same_shape_as_a_us_one():
    x = listed_ad(1)
    r = run.shown_row("gb", x, Verdict("likely", pay=(70000, 80000), rate=50000), GB, "2026-12-20", POLICY)
    assert set(r) == {"id", "country", "for", "sponsorship", "job", "employer", "location", "field", "posted", "first_seen",
                      "open", "evidence", "note", "url"}
    assert r["evidence"]["kind"] == "official list" and r["evidence"]["rate"] == 50000 and r["first_seen"] == "2026-12-20"


def test_the_whole_run_writes_each_country(tmp_path, monkeypatch):
    con, texts = run.connect(), str(tmp_path / "texts.parquet")
    rows = [(1, "GB", "https://x.test/1", "Software Engineer", "Acme Ltd", "London, UK", "2026-12-01", None),
            (2, "AU", "https://x.test/2", "Software Engineer", "Aussie Pty", "Sydney, Australia", "2026-12-01", None),
            (3, "AU", "https://x.test/3", "Data Engineer", "Aussie Pty", "Sydney, Australia", "2026-12-01", None)]
    ads = job_data(tmp_path / "ads.parquet", rows)
    offer = LONG + "\nVisa sponsorship is available for the right candidate."
    con.execute("CREATE TABLE t (row BIGINT, url VARCHAR, text VARCHAR)")
    con.executemany("INSERT INTO t VALUES (?,?,?)", [(1, rows[0][2], LONG + "\nSalary: £70,000 - £85,000 per year"),
                                                     (2, rows[1][2], offer), (3, rows[2][2], offer)])
    con.execute(f"COPY t TO '{texts}' (FORMAT parquet)")
    home = tmp_path / "general"
    monkeypatch.setattr(run, "ProcessPoolExecutor", ThreadPoolExecutor)     # so that the test folder is used
    monkeypatch.setattr(run, "DATA", tmp_path)
    monkeypatch.setattr(lists, "DATA", tmp_path)
    monkeypatch.setattr(source, "list_ads", lambda cc, day: ads)
    monkeypatch.setattr(source, "read_texts", lambda *a, **k: [texts])
    (home / "gb").mkdir(parents=True)
    (home / "gb" / "official.csv").write_text("name,town,detail\nACME LIMITED,London,Worker (A rating)\n")
    out = run.run(["gb", "au"], "2026-12-22", workers=1, say=lambda *_: None)
    assert (out["gb"]["shown"], out["au"]["shown"], out["au"]["offers_to_read"]) == (1, 0, 2)
    # a person reads one: it is shown, and so is the same employer's other ad with the same words
    words = json.loads((home / "au" / "to_read.json").read_text())[0]["words"]
    (home / "offers_read.json").write_text(json.dumps({"https://x.test/2": {"ok": True, "employer": "Aussie Pty", "words": words}}))
    assert run.run(["au"], "2026-12-22", workers=1, say=lambda *_: None)["au"]["shown"] == 2


# ---- the official lists

def test_the_uk_list_keeps_the_skilled_worker_route_only():
    data = ('"Organisation Name","Town/City","County","Type & Rating","Route"\n"Acme","Leeds","","Worker (A rating)","Skilled Worker"\n'
            '"Circus","Leeds","","Temporary Worker (A rating)","Creative Worker"\n').encode("utf-8-sig")
    assert lists.read_gb(data) == [("Acme", "Leeds", "Worker (A rating)")]


def _book(rows):
    import io

    import openpyxl
    b = openpyxl.Workbook()
    for r in rows:
        b.active.append(r)
    f = io.BytesIO()
    b.save(f)
    return f.getvalue()


def test_the_irish_list_adds_two_years_and_skips_the_total_row():
    rows, period = lists.read_ie({2025: _book([(None, "January", "December", "Grand Total"), ("Grand Total", 3, 0, 3), ("Acme", 3, 0, 3)]),
                                  2026: _book([("Employer Name", "Permits Issued Jan", "Permits Issued Nov", "Total"), ("Acme", 1, 1, 2), ("Total", 1, 1, 2)])})
    assert rows == [("Acme", "", "2025: 3; 2026: 2")] and period == "January 2025 to November 2026"


def test_the_canadian_list_leaves_out_farm_work():
    head = [("title",), ("Province", "Stream", "Employer", "Address", "Occupation")]
    data = _book(head + [("Ontario", "High Wage", "Acme", "Toronto, ON M5V 1A1", "21231-Software engineers"),
                         ("Ontario", "Primary Agriculture", "Farm", "Guelph, ON N1G", "85100-Livestock labourers")])
    rows, period = lists.read_ca({"2026q2": data})
    assert [r[0] for r in rows] == ["Acme"] and period == "April 2026 to June 2026"


def test_a_list_that_shrank_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(lists, "DATA", tmp_path)
    many = [(f"Firm {i}", "", "") for i in range(2000)]
    assert lists.keep("nl", many, "", date(2026, 12, 23)) == 2000
    with pytest.raises(ValueError):
        lists.keep("nl", many[:1200], "", date(2026, 12, 24))
    assert len((tmp_path / "general/nl/official.csv").read_text().splitlines()) == 2001


@pytest.mark.parametrize("read", [gb_ie_nl.plain, ca_au_nz.text, de_dk_se.text])
def test_a_less_than_sign_hides_nothing(read):
    ad = "<p>What you will do << Key Responsibilities: travel <5%</p> We are not able to provide visa sponsorship. Write to <jobs@example.com> <b>now</b>"
    assert "travel <5%" in read(ad) and "not able to provide visa sponsorship." in read(ad)
    assert "<p>" not in read(ad) and "<b>" not in read(ad) and "example.com" not in read(ad)


def test_a_refusal_after_a_less_than_sign_uk():
    x = ad("GB", title="Civil Engineer")
    gb_ie_nl.prepare(x, GB)
    said = "Your work << Key Responsibilities: design bridges. For this specific role we are not able to provide Skilled Worker visa sponsorship. Contact <jobs@example.com>"
    assert gb_ie_nl.sort(x, said + " " + "Plain words about the job. " * 20).group == "no"


def test_a_refusal_at_the_end_of_a_page_run_together_uk():
    x = ad("GB", title="Civil Engineer")
    gb_ie_nl.prepare(x, GB)
    said = "Knowledge of bridges and " * 40 + "visa sponsorship for employees considered, and all applicants must have an independent right to work in the UK (without sponsorship) at the time of application"
    assert gb_ie_nl.sort(x, said).group == "no"
