"""One listing per vacancy when an employer shows its jobs on two of its own sites (copies.py)."""
from datetime import date

from onise import evidence as ev
from onise.brain import decide, load_policy
from onise.copies import one_per_vacancy
from onise.gate import dedupe, rank
from onise.identity import id_key, posting_key
from onise.record import Evidence, Job
from onise.run import earlier_ids
from onise.sources import snapshot

RN = {"label": "Registered nurse", "family": "Nursing"}
AD = ("Provides care to adult patients on a cardiac unit. Works with the team to plan and deliver treatment, teaches patients "
      "and families, keeps records, and follows the standards of the hospital. Requires a current state nursing license.")
CAREERS, WORKDAY = "https://careers.wellstar.org/us/en/job/{}", "https://wellstar.wd1.myworkdayjobs.com/wellstarcareers/job/Main/{}"


def job(i, url, title="RN - Cardiac", text=AD, employer="Wellstar Health System", city="Marietta", region="GA", via="board", **kw):
    return Job(id=i, country="US", title=title, employer=employer, url=url, city=city, region=region, role=RN, text=text, src="employer",
               via=via, **kw)


def once(jobs):
    record = Evidence("nurse_record", "Started 9 nurse green cards", "US Department of Labor", count=9)
    results = [(j, e, decide(j, e, load_policy("us"), date(2026, 12, 25))) for j in jobs for e in [ev.from_ad(j.text, j.title, "US") + [record]]]
    kept, dropped = one_per_vacancy(results, rank)
    return [r[0] for r in kept], dropped


def shown(jobs):
    kept, dropped = once(jobs)
    return {j.id for j in kept}, {(d.id, k.id) for d, k, _ in dropped}


def test_the_same_requisition_on_two_sites_is_one_job():
    kept, dropped = shown([job("c", CAREERS.format("JR-75449")),
                           job("w", WORKDAY.format("RN---Cardiac_JR-75449-1"), city="", region="", via="snapshot")])
    assert kept == {"c"} and dropped == {("w", "c")}


def test_a_number_labelled_in_the_ad_counts_and_a_page_id_does_not():
    page = "https://sanfordcareers.com/fargo-nd/rn-cardiac/DD0F5E6926334A75ABB83353C44F31FB/job/"
    a = job("c", page, text=AD + "\n\nReq Number: R-0264681", employer="Sanford Health")
    b = job("w", "https://sanford.wd5.myworkdayjobs.com/sanfordhealth/job/ND-Fargo/RN---Cardiac_R-0264681", employer="Sanford Health")
    other = job("x", "https://sanford.wd5.myworkdayjobs.com/sanfordhealth/job/ND-Fargo/RN---Cardiac_R-6926334", employer="Sanford Health")
    assert shown([a, b])[0] == {"c"}
    assert shown([a, other])[0] == {"c", "x"}


def two_sites(n, m, **kw):
    """n vacancies on the careers site and m on the hiring system, under numbers that don't match (Cleveland Clinic)."""
    return [job(f"c{i}", f"https://jobs.clevelandclinic.org/job/{24000000 + i}/rn/", **kw) for i in range(n)] + \
        [job(f"w{i}", f"https://ccf.wd1.myworkdayjobs.com/careers/job/Main/RN_{350000 + i}", via="snapshot", **kw) for i in range(m)]


def test_vacancies_with_one_title_are_paired_one_to_one():
    kept, dropped = shown(two_sites(5, 3))
    assert len(kept) == 5 and len(dropped) == 3
    kept, dropped = shown(two_sites(3, 5))
    assert len(kept) == 5 and len(dropped) == 3


def test_two_sites_that_do_not_show_the_same_jobs_are_left_alone():
    jobs = [job("c0", "https://jobs.clevelandclinic.org/job/24000000/rn/"),
            job("w0", "https://ccf.wd1.myworkdayjobs.com/careers/job/Main/RN_350000", text=AD + " Shift: 12 hours.", via="snapshot")] + \
        [job(f"o{i}", f"https://jobs.clevelandclinic.org/job/{25000000 + i}/x/", title=f"RN - Unit {i}") for i in range(9)] + \
        [job(f"p{i}", f"https://ccf.wd1.myworkdayjobs.com/careers/job/Main/X_{360000 + i}", title=f"RN - Ward {i}") for i in range(9)]
    assert not shown(jobs)[1]


def test_different_pay_place_ad_or_employer_are_different_jobs():
    base = two_sites(4, 4)
    for change in ({"text": AD + " Pay $40.00 - $50.00 an hour."}, {"city": "Akron"}, {"text": "Runs the outpatient dialysis service for children."},
                   {"employer": "Another Clinic"}):
        jobs = [j if j.id.startswith("w") else job(j.id, j.url, **({"text": AD + " Pay $30.00 - $38.00 an hour."} | change)) for j in base]
        jobs = [job(j.id, j.url, text=AD + " Pay $30.00 - $38.00 an hour.") if j.id.startswith("w") else j for j in jobs]
        assert not shown(jobs)[1], change


def test_numbers_that_differ_are_different_jobs_where_the_sites_share_numbers():
    bsmh, mercy = "https://careers.bsmhealth.org/us/en/job/R{}", "https://careers.mercy.com/us/en/job/R{}"
    kw = {"employer": "Bon Secours Mercy Health"}
    jobs = [job(f"b{n}", bsmh.format(n), **kw) for n in (281001, 281002, 281003, 281009)] + \
        [job(f"m{n}", mercy.format(n), **kw) for n in (281001, 281002, 281003, 281777)]
    kept, dropped = shown(jobs)
    assert len(dropped) == 3 and {"b281009", "m281777"} <= kept


def test_the_copy_shown_is_the_one_that_says_more():
    a = job("c", CAREERS.format("JR-75449"))
    pays = job("w", WORKDAY.format("RN_JR-75449-1"), text=AD + " Pay range: $38.20 - $57.30", city="", region="", via="snapshot")
    kept, _ = once([a, pays])
    assert [j.id for j in kept] == ["c"] or (kept[0].id == "w" and kept[0].region == "GA")
    pays = job("w", WORKDAY.format("RN_JR-75449-1"), text=AD + " Pay range: $38.20 - $57.30", city="", via="snapshot")
    kept, _ = once([a, pays])
    assert kept[0].id == "w" and kept[0].city == "Marietta"
    refuses = job("w", WORKDAY.format("RN_JR-75449-1"), text=AD + " We do not sponsor visas for this role.", via="snapshot")
    assert shown([a, refuses])[0] == {"w"}   # the vacancy is refused, whichever copy leaves it out


def test_a_copy_too_old_to_list_never_hides_the_one_that_can_be():
    board = job("c", CAREERS.format("JR-75449"), posted="2026-06-01")   # still up on the employer's own board: no age limit
    old = job("w", WORKDAY.format("RN_JR-75449-1"), text=AD + " Pay range: $38.20 - $57.30", via="snapshot", posted="2026-06-01")
    assert shown([board, old])[0] == {"c"}
    unread = job("c", CAREERS.format("JR-75449"), text="")
    assert shown([unread, job("w", WORKDAY.format("RN_JR-75449-1"), via="snapshot", posted="2026-12-01")])[0] == {"w"}


def test_ids_listed_before_lead_to_the_job_still_listed():
    a, b = job("c", CAREERS.format("JR-75449")), job("w", WORKDAY.format("RN_JR-75449-1"))
    was = earlier_ids([(b, a, "")], {"c": {"id": "c"}, "w": {"id": "w", "was": ["older"]}})
    assert was == {"c": ["older", "w"]}
    assert earlier_ids([(b, a, "")], {"c": {"id": "c", "was": ["older", "w"]}}) == {"c": ["older", "w"]}   # the next day
    assert earlier_ids([(b, a, "")], {"c": {"id": "c"}}) == {}   # a copy never listed has no one looking for it


def test_mercy_is_named_by_its_site():
    checked = snapshot.names("us")

    def name(url):
        return snapshot.shown_name("Mercy", snapshot.checked_for("Mercy", url, checked))

    assert name("https://careers.mercy.com/us/en/job/R283865") == "Bon Secours Mercy Health"
    assert name("https://mercy.wd1.myworkdayjobs.com/mercycareers/job/Joplin/RN_R1") == "Mercy (St. Louis)"


# ---- Phenom careers sites: the open job data and the site's own list write one ad's link differently -----------------
def test_a_phenom_ad_is_one_posting_however_its_link_is_written():
    site = "https://careers.demosite.org/us/en/job/"
    assert posting_key(site + "R229776") == posting_key(site + "SPHEUSR229776EXTERNALENUS/9N-Nursing-Assistant")
    assert posting_key(site + "26021731") == posting_key(site + "BSWHUS26021731EXTERNALENUS/RN-Renal")
    assert posting_key(site + "JR0041197") == posting_key(site + "JR0041197/PRN-ED-Care-Manager")
    assert posting_key(site + "R229776") != posting_key(site + "R229777")
    assert posting_key(site + "R229776") != posting_key("https://jobs.other.org/us/en/job/R229776")
    assert posting_key(site + "nursing") == "link:careers.demosite.org/us/en/job/nursing"     # no number: just a link


def test_the_copy_with_its_ad_is_kept_when_the_boards_own_copy_has_none_yet():
    url = "https://careers.demosite.org/us/en/job/R1"
    board, data = job("b", url + "/RN-Cardiac", text=""), job("o", url, via="snapshot")
    kept, dropped = dedupe([board, data])
    assert [j.id for j in kept] == ["o"] and [(d.id, k.id) for d, k, _ in dropped] == [("b", "o")]
    board.text = AD
    assert [j.id for j in dedupe([board, data])[0]] == ["b"]          # with its ad, the board's own copy is shown


def test_a_jobs_id_stays_what_it_was_before_phenom_numbers_were_read():
    assert id_key("https://jobs.demosite.org/us/en/job/R1121128") == "link:jobs.demosite.org/us/en/job/r1121128"
    icims = "https://careers-demo.icims.com/jobs/123/rn/job"
    assert id_key(icims) == posting_key(icims)
