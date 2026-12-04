"""Tidy listings: the same ad under several links is listed once, one name per sponsor, ALL-CAPS titles in normal capitals."""
import csv
import json
from datetime import date

import pytest

from onise import run
from onise.countries import Country
from onise.gate import group_repeats
from onise.record import Decision, Job, tidy_title

SITE = "https://jobs.demosite.org"
RN = {"label": "Registered nurse", "family": "Nursing", "soc": ["29-1141"], "routes": ["Skilled Worker"], "uk": "Staff Nurse"}


@pytest.mark.parametrize("title, want", [
    ("REGISTERED NURSE - ICU (NIGHTS)", "Registered Nurse - ICU (Nights)"),
    ("RN/LPN - OR, PRN", "RN/LPN - OR, PRN"),
    ("NURSE PRACTITIONER II - 2ND SHIFT", "Nurse Practitioner II - 2nd Shift"),
    ("STAFF NURSE ON WARD 4", "Staff Nurse on Ward 4"),
    ("DIRECTOR OF NURSING (DON)", "Director of Nursing (DON)"),
    ("Registered Nurse - ICU", "Registered Nurse - ICU"),     # not in capitals: left as it is
    ("RN", "RN"),
])
def test_all_caps_titles_in_normal_capitals(title, want):
    assert tidy_title(title) == want


def job(i, text="Ward nurse. Pay $40 an hour.", title="Registered Nurse", city="Leeds", employer="Demo Health",
        posted="2026-11-30"):
    return Job(id=f"j{i}", country="UK", title=title, employer=employer, url=f"{SITE}/{i}", city=city, role=RN,
               posted=posted, text=text, src="employer")


def listed(j, yes=True):
    return (j, [], Decision(yes, "licensed" if yes else "", "Licensed" if yes else "", "", "basis" if yes else "no_basis"))


def test_the_same_ad_under_several_links_is_listed_once_with_its_openings():
    a, b, c = job(1, posted="2026-11-20"), job(2, posted="2026-11-28"), job(3, posted="2026-11-25")
    other_pay = job(4, text="Ward nurse. Pay $45 an hour.")           # a number differs: a different job
    other_city = job(5, city="York")
    not_listed = job(6)
    kept, more = group_repeats([listed(a), listed(b), listed(c), listed(other_pay), listed(other_city),
                                listed(not_listed, False)])
    assert [r[0].id for r in kept] == ["j2", "j4", "j5", "j6"]       # the newest posting is the one shown
    assert [j.id for j in more["j2"]] == ["j3", "j1"]


def test_an_ad_without_text_is_never_grouped():
    kept, more = group_repeats([listed(job(1, text="")), listed(job(2, text=""))])
    assert len(kept) == 2 and more == {}


def test_one_name_per_sponsor():
    js = [job(1, employer="Spire Healthcare"), job(2, employer="Spire Healthcare"), job(3, employer="Spire Healthcare Ltd"),
          job(4, employer="GREAT ORMOND STREET HOSPITAL"), job(5, employer="GREAT ORMOND STREET HOSPITAL"),
          job(6, employer="Great Ormond Street Hospital for Children NHS Foundation Trust")]
    renamed = run.one_name_per_sponsor({"SPIRE HEALTHCARE LIMITED": js[:3], "GOSH": js[3:]})
    assert renamed == 3
    assert {j.employer for j in js[:3]} == {"Spire Healthcare"}       # the name most of its jobs use
    assert {j.employer for j in js[3:]} == {"Great Ormond Street Hospital for Children NHS Foundation Trust"}  # not capitals


def test_names_merge_only_when_they_are_one_name_written_differently():
    js = [job(1, employer="Tees Esk and Wear Valleys NHS Foundation Trust"), job(2, employer="Tees, Esk & Wear Valleys NHS Foundation Trust"),
          job(3, employer="The Hillingdon Hospitals NHS Foundation Trust"), job(4, employer="The Hillingdon Hospital NHS Foundation Trust"),
          job(5, employer="North Cumbria Integrated Care NHS Foundation Trust (NCIC)"), job(6, employer="North Cumbria Integrated Care NHS Foundation Trust"),
          job(7, employer="Ramsay Health Care UK"), job(8, employer="Ramsay Health Care"),
          job(9, employer="Acme Nursing"), job(10, employer="Bolt Staffing")]                 # one licence, two names: kept
    run.one_name_per_sponsor({"a": js[:2], "b": js[2:4], "c": js[4:6], "d": js[6:8], "e": js[8:]})
    assert [len({j.employer for j in js[i:i + 2]}) for i in range(0, 10, 2)] == [1, 1, 1, 1, 2]


def test_gp_practices_are_never_merged():
    # "Central Surgery" in Rugby and "The Central Surgery" in Barton-upon-Humber are two practices
    js = [job(1, employer="Central Surgery"), job(2, employer="The Central Surgery")]
    assert run.one_name_per_sponsor({"Central Surgery": js}) == 0 and js[1].employer == "The Central Surgery"


@pytest.fixture
def one_run(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "DATA", tmp_path / "data")
    monkeypatch.setattr(run, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(run, "employers_for", lambda cc: [{"name": "Demo Trust", "ats": "demo"}])
    monkeypatch.setattr(Country, "register_entry", lambda self, name, *a: (None, name))
    monkeypatch.setattr(run.search, "indeed", lambda pipe, searches=8: ([], ""))
    offer = "We offer Skilled Worker visa sponsorship for this role."
    today = date.today().isoformat()
    same = f"Join our ward. {offer} Pay £32,000 a year."
    board = [{"key": k, "title": "STAFF NURSE", "loc": "Leeds, LS1 3EX", "url": f"{SITE}/{k}", "posted": today, "text": same}
             for k in ("a", "b", "c")] + \
            [{"key": "d", "title": "Theatre Nurse", "loc": "Leeds, LS1 3EX", "url": f"{SITE}/d", "posted": today,
              "text": f"Join our theatres. {offer}"}]
    monkeypatch.setitem(run.SOURCES, "demo", lambda emp, queries: [dict(p) for p in board])
    run.run("uk", accept=True, searches=1)
    return tmp_path / "data" / "out" / "uk"


def test_a_run_lists_a_repeated_ad_once_and_says_so_in_the_owner_table(one_run):
    jobs = json.loads((one_run / "jobs.json").read_text())["jobs"]
    assert len(jobs) == 2
    staff = next(j for j in jobs if j["title"] == "Staff Nurse")
    assert staff["title_in_ad"] == "STAFF NURSE" and staff["openings"] == 3 and len(staff["more_links"]) == 2
    assert staff["url"] not in staff["more_links"]
    assert "openings" not in next(j for j in jobs if j["title"] == "Theatre Nurse")
    rows = list(csv.DictReader(open(one_run / "decisions.csv")))
    assert sum(r["listed"] == f"yes, as another opening of {staff['id']}" for r in rows) == 2
    assert len(list((one_run / "ads").glob("*.json"))) == 2
    run_json = json.loads((one_run / "run.json").read_text())
    assert run_json["repeats_grouped"] == 2 and run_json["gate"]["stats"]["listed"] == 4   # the gate checked all four

