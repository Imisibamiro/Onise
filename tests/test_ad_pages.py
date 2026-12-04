"""Ad pages: every board gets a fair turn, pages that keep failing wait behind new ones, and Workday ads are fetched
beside the others instead of waiting behind them."""
import pytest

from onise import run
from onise.countries import Country

SITE = "https://jobs.demosite.org"
WD = "https://demo.wd1.myworkdayjobs.com"


def item(jid, host=SITE):
    return (jid, {"url": f"{host}/{jid}"})


def test_boards_take_turns_and_failed_pages_go_last(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "CACHE", tmp_path)
    store = run.AdStore("us")
    store.failed = {"a1": "2026-12-01", "a2": "2026-11-30"}
    items = [item("a1"), item("a2"), item("a3"), item("a4"), item("b1", "https://other.demosite.org")]
    assert [x[0] for x in run.fair_order(items, store)] == ["a3", "b1", "a4", "a2", "a1"]


@pytest.fixture
def boards(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(run, "DETAILS_PER_RUN", 1)
    text = "Registered nurse on our ward. Pay $40 an hour."

    def ok():
        return (text, "Boston, MA", "", "Full time", "", "US")

    def broken():
        raise RuntimeError("HTTP Error 500")

    other = [{"key": f"o{i}", "title": "Registered Nurse", "loc": "Boston, MA", "url": f"{SITE}/o{i}",
              "detail": broken if i < 3 else ok} for i in range(4)]
    workday = [{"key": f"w{i}", "title": "Registered Nurse", "loc": "Boston, MA", "url": f"{WD}/w{i}", "via": "workday",
                "detail": ok} for i in range(3)]
    monkeypatch.setattr(run, "employers_for", lambda cc: [{"name": "Demo Health", "ats": "demo"}])
    monkeypatch.setitem(run.SOURCES, "demo", lambda emp, queries: [dict(p) for p in other + workday])
    return run.AdStore("us")


def test_workday_ads_are_fetched_beside_the_others_and_failures_are_remembered(boards):
    run.collect_boards("us", Country("us"), boards)
    saved = {jid for jid in (run.job_id("us", f"w{i}") for i in range(3)) if (boards.get(jid) or {}).get("text")}
    assert len(saved) == 3                                   # all Workday ads, though other boards had a cap of 1
    assert len(boards.failed) == 1                           # the one other ad tried this run failed and is remembered
    again = run.AdStore("us")
    assert again.failed == boards.failed                     # kept for the next run


def test_a_page_failed_before_waits_behind_new_ones(boards):
    run.collect_boards("us", Country("us"), boards)
    first = set(boards.failed)
    run.collect_boards("us", Country("us"), boards)          # the next run tries a different, never-tried ad
    assert first <= set(boards.failed) and len(boards.failed) == 2
