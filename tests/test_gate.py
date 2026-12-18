"""The gate blocks broken runs the same way in every country."""
from datetime import date

from onise import evidence as ev
from onise.brain import decide, load_policy
from onise.gate import check, dedupe
from onise.record import Decision, Evidence, Job

TODAY = date(2026, 12, 3)
RN = {"label": "Registered nurse", "family": "Nursing", "soc": ["29-1141"], "routes": ["Nurse green card"]}


def job(i, country="UK", text="Band 5 ward.", src="employer", title="Staff Nurse", city="Leeds", employer="Leeds Teaching Hospitals"):
    return Job(id=f"j{i}", country=country, title=title, employer=employer, url=f"https://example.org/{i}", city=city,
               role=RN, posted="2026-11-30", text=text, src=src)


def run(jobs, country="UK"):
    reg = {"name": "Leeds Teaching Hospitals NHS Trust", "routes": ["Skilled Worker"], "ratings": ["Worker (A rating)"]}
    out = []
    for j in jobs:
        found = ev.from_ad(j.text, j.title, j.country) + (ev.uk_licence(reg) if country == "UK" else [])
        out.append((j, found, decide(j, found, load_policy(country), TODAY)))
    return out


def test_clean_run_passes():
    r = check(run([job(1), job(2, title="Theatre Nurse")]))
    assert r.passed and r.stats["listed"] == 2 and r.stats["by_basis"] == {"licensed": 2}


def test_refusal_that_slipped_through_blocks():
    j = job(1, text="We are unable to offer Skilled Worker visa sponsorship for this post.")
    forged = (j, [], Decision(True, "licensed", "Licensed to sponsor", "bug", "basis", ("x",)))
    r = check([forged])
    assert not r.passed and r.problems[0][0] == "ad refuses sponsorship"


def test_forged_quote_blocks():
    j = job(1, text="Great team.")
    e = Evidence("ad_offer", "fake", "ad", quote="We sponsor visas")
    r = check([(j, [e], Decision(True, "ad_offer", "Ad offers sponsorship", "bug", "basis", (e.id,)))])
    assert not r.passed and r.problems[0][0] == "quote not in the ad"


def test_search_copy_blocks_and_dedupe_prefers_employer_copy():
    a, b = job(1, src="search"), job(2, src="employer")
    assert not check(run([a, b])).passed
    kept, dropped = dedupe([a, b])
    assert [j.id for j in kept] == ["j2"] and dropped[0][0].id == "j1"


def test_same_title_vacancies_on_one_board_are_all_kept():
    a, b = job(1), job(2)  # two "Staff Nurse, Leeds" postings with different links on the employer's own board
    kept, dropped = dedupe([a, b])
    assert len(kept) == 2 and not dropped and check(run(kept)).passed


def test_big_drop_blocks_unless_accepted():
    prev = {"listed": 100, "by_basis": {"licensed": 100}, "sources": {"nhs": 90}}
    results = run([job(1)])
    r = check(results, prev, source_counts={"nhs": 0})
    assert not r.passed and any("fell" in w for w in r.warnings) and any("nhs" in w for w in r.warnings)
    assert check(results, prev, source_counts={"nhs": 0}, accept=True).passed


def test_a_band_read_from_the_title_passes():
    from onise.facts import band
    j = job(1, title="Band 6 Sister - Ward 3", text="Lead a stroke ward.")
    j.facts = {"band": band(j.title, j.text, "uk")}
    r = check(run([j]))
    assert r.passed, r.problems


def test_a_failed_board_whose_jobs_were_kept_from_a_recent_read_does_not_block():
    prev = {"listed": 2, "by_basis": {"licensed": 2}, "sources": {"Demo Jobs": 2}}
    kept = [job(1), job(2, title="Theatre Nurse")]
    for j in kept:
        j.board, j.confirmed = "Demo Jobs", "2026-12-02"   # carried forward from yesterday's good read
    r = check(run(kept), prev, source_counts={"Demo Jobs": 0}, today=TODAY)
    assert r.passed and r.stats["failed_sources_kept"] == {"Demo Jobs": "2026-12-02"}


def test_a_failed_board_whose_last_good_read_is_old_still_blocks():
    prev = {"listed": 2, "by_basis": {"licensed": 2}, "sources": {"Demo Jobs": 2}}
    kept = [job(1), job(2, title="Theatre Nurse")]
    for j in kept:
        j.board, j.confirmed = "Demo Jobs", "2026-11-28"
    r = check(run(kept), prev, source_counts={"Demo Jobs": 0}, today=TODAY)
    assert not r.passed and any("Demo Jobs returned no jobs" in w for w in r.warnings)


def test_a_small_source_gone_is_noted_not_blocked():
    # threshold = min(small_source_jobs, small_source_share * last listed) = min(500, 1.0 * 2) = 2
    prev = {"listed": 2, "by_basis": {"licensed": 2}, "sources": {"Demo Jobs": 2, "Tiny Clinic": 1}}
    results = run([job(1), job(2, title="Theatre Nurse")])
    r = check(results, prev, {"Demo Jobs": 2, "Tiny Clinic": 0}, limits={"small_source_share": 1.0}, today=TODAY)
    assert r.passed and r.stats["small_sources_gone"] == {"Tiny Clinic": 1}
    r = check(results, prev, {"Demo Jobs": 0, "Tiny Clinic": 2}, limits={"small_source_share": 1.0}, today=TODAY)
    assert not r.passed and any("Demo Jobs returned no jobs" in w for w in r.warnings)
