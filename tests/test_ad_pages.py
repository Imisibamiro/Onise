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
    store.failed = {"a1": {"last": "2026-12-01", "n": 1}, "a2": {"last": "2026-11-30", "n": 1}}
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


def test_workday_ads_already_known_are_read_before_the_lists(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "CACHE", tmp_path / "cache")
    order = []

    def ad(k):
        def detail():
            order.append(f"ad {k}")
            return ("Registered nurse on our ward.", "Boston, MA", "", "Full time", "", "US")
        return detail

    saved = [{"key": f"wd:demo:{k}", "title": "Registered Nurse", "loc": "Boston, MA", "url": f"{WD}/{k}",
              "detail": ad(k)} for k in ("a", "b")] + \
            [{"key": "wd:demo:c", "title": "Accountant", "loc": "Boston, MA", "url": f"{WD}/c", "detail": ad("c")}]

    def lists(emp, queries):
        order.append("lists")
        return [dict(p) for p in saved]

    monkeypatch.setattr(run, "employers_for", lambda cc: [{"name": "Demo Health", "ats": "workday", "tenant": "demo",
                                                           "site": "x", "wd": "wd1"}])
    monkeypatch.setitem(run.SOURCES, "workday", lists)
    monkeypatch.setattr(run.wdsource, "saved_jobs", lambda emp: [dict(p) for p in saved])
    monkeypatch.setattr(run.wdsource, "_start", {})
    store = run.AdStore("us")
    postings, _ = run.collect_boards("us", Country("us"), store)
    assert order == ["ad a", "ad b", "lists"]              # nursing ads first (not the accountant), then the lists
    assert all(p.get("text") for _, p, *_ in postings) and len(postings) == 2


def test_a_failed_page_rests_longer_each_time(tmp_path, monkeypatch):
    from datetime import date
    monkeypatch.setattr(run, "CACHE", tmp_path)
    store = run.AdStore("us")
    store.failed = {"a": {"last": "2026-12-01", "n": 1}, "b": {"last": "2026-12-01", "n": 2},
                    "c": {"last": "2026-12-01", "n": 5}}
    on = {d: {j for j in "abc" if store.due(j, date(2026, 12, d))} for d in (1, 2, 4, 8)}
    assert on == {1: set(), 2: {"a"}, 4: {"a", "b"}, 8: {"a", "b", "c"}}
    assert store.due("never-failed")


def test_a_day_saved_by_older_runs_still_reads(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "CACHE", tmp_path)
    run.save_json(tmp_path / "ads" / "us" / "_failed.json", {"a": "2026-12-01"})
    assert run.AdStore("us").failed == {"a": {"last": "2026-12-01", "n": 1}}


def test_ad_pages_stop_when_their_time_is_up(boards, monkeypatch):
    monkeypatch.setattr(run, "AD_MINUTES", -1)               # no time at all for other boards' ad pages
    run.collect_boards("us", Country("us"), boards)
    assert not boards.failed                                 # nothing tried, so nothing counted as failed
    saved = {jid for jid in (run.job_id("us", f"w{i}") for i in range(3)) if (boards.get(jid) or {}).get("text")}
    assert len(saved) == 3                                   # Workday ads keep their own time


def test_a_national_board_that_comes_back_empty_is_asked_once_more(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(run.inbox, "boards", lambda cc: [])
    calls = []

    def board(emp, queries):   # the first answer is one stray ad without a nursing title, the second the real list
        calls.append(1)
        title = "Gardener" if len(calls) == 1 else "Registered Nurse"
        return [{"key": "n1", "title": title, "loc": "Boston, MA", "url": f"{SITE}/n1", "company": "Demo Health",
                 "text": "Registered nurse on our ward."}]
    monkeypatch.setattr(run, "employers_for", lambda cc: [{"name": "Demo Jobs", "ats": "demo", "multi": True}])
    monkeypatch.setitem(run.SOURCES, "demo", board)
    postings, health = run.collect_boards("us", Country("us"), run.AdStore("us"))
    assert len(calls) == 2 and health["Demo Jobs"] == {"ok": True, "jobs": 1, "error": None} and len(postings) == 1


def test_a_national_board_still_empty_on_the_second_try_counts_as_failed(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(run.inbox, "boards", lambda cc: [])
    calls = []

    def board(emp, queries):
        calls.append(1)
        return [{"key": "n1", "title": "Gardener", "loc": "Boston, MA", "url": f"{SITE}/n1", "company": "Demo Health"}]
    monkeypatch.setattr(run, "employers_for", lambda cc: [{"name": "Demo Jobs", "ats": "demo", "multi": True}])
    monkeypatch.setitem(run.SOURCES, "demo", board)
    _, health = run.collect_boards("us", Country("us"), run.AdStore("us"))
    assert len(calls) == 2 and not health["Demo Jobs"]["ok"]
