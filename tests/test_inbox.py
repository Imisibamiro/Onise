"""The inbox: other runners' files, against made-up ads on demo sites."""
import json
from datetime import date, datetime, timedelta, timezone

import pytest

from onise.brain import load_policy, not_seen
from onise.gate import dedupe
from onise.record import Job
from onise.sources import boards, inbox
from onise.sources.web import SourceError

TODAY = date.today()
AD = "Join our ward team as a Registered Nurse. " * 8


def job(n, **kw):
    return {"link": f"https://careers.demosite.example/jobs/registered-nurse-{n}", "title": "Registered Nurse",
            "employer": "Demo Health", "location": "Adelaide, SA", "text": AD, "posted": "",
            "last_seen": TODAY.isoformat()} | kw


def write(tmp_path, jobs, runner="demo-au", country="AU", made=None, name=None):
    folder = tmp_path / "data" / "inbox" / "au"
    folder.mkdir(parents=True, exist_ok=True)
    made = made or datetime.now(timezone.utc).isoformat(timespec="seconds")
    (folder / f"{name or runner}.json").write_text(json.dumps({"runner": runner, "country": country,
                                                                "generated_at": made, "jobs": jobs}))


@pytest.fixture(autouse=True)
def places(tmp_path, monkeypatch):
    monkeypatch.setattr(inbox, "DATA", tmp_path / "data")
    monkeypatch.setattr(inbox, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(inbox, "STATS", {})


def read():
    return boards.SOURCES["inbox"]({"runner": "demo-au", "country": "AU"}, [])


def test_a_runners_ads_become_postings_seen_open_on_the_runners_date(tmp_path):
    write(tmp_path, [job(1, posted="2026-11-30", last_seen=(TODAY - timedelta(days=1)).isoformat())])
    assert inbox.boards("au") == [{"name": "inbox:demo-au", "ats": "inbox", "multi": True, "runner": "demo-au", "kind": "Runner"}]
    [p] = read()
    assert (p["company"], p["via"], p["posted"], p["confirmed"]) == ("Demo Health", "inbox", "2026-11-30",
                                                                     (TODAY - timedelta(days=1)).isoformat())
    assert p["key"].startswith("inbox:") and p["text"].startswith("Join our ward team")
    assert inbox.STATS["demo-au"]["status"] == "used"


def test_bad_jobs_are_left_out_with_the_reason_and_the_rest_used(tmp_path):
    future = (TODAY + timedelta(days=2)).isoformat()
    write(tmp_path, [job(1), job(1), job(2, link="http://careers.demosite.example/jobs/2"), job(3, text="Too short."),
                     job(4, posted=future), job(5, last_seen=future), job(6, employer=" ")])
    assert len(read()) == 1
    assert inbox.STATS["demo-au"]["left_out"] == {
        "the same link twice": 1, "link isn't https": 1, "ad text under 200 characters": 1, "no employer": 1,
        "posted date not a real date, or in the future": 1, "last seen not a real date, or after the file was made": 1}


@pytest.mark.parametrize("kw, why", [
    ({"runner": "someone-else"}, "the runner named inside isn't the file's name"),
    ({"country": "UK"}, "the country inside isn't the folder's"),
    ({"made": (datetime.now(timezone.utc) - timedelta(days=4)).isoformat()}, "the file was made 4 days ago"),
    ({"made": "yesterday"}, "generated_at isn't a date and time"),
])
def test_a_file_that_cant_be_trusted_counts_as_a_failed_board(tmp_path, kw, why):
    write(tmp_path, [job(1)], name="demo-au", **kw)
    with pytest.raises(SourceError, match=why):
        read()
    assert inbox.STATS["demo-au"]["status"] == f"not used: {why}"


def test_a_missing_file_fails_once_the_runner_has_handed_one_over(tmp_path):
    write(tmp_path, [job(1)])
    read()
    (tmp_path / "data" / "inbox" / "au" / "demo-au.json").unlink()
    assert inbox.runners("au") == ["demo-au"]          # known from its last good file
    with pytest.raises(SourceError, match="no file today"):
        read()


def test_a_sudden_drop_waits_a_day_before_it_is_believed(tmp_path):
    write(tmp_path, [job(n) for n in range(40)])
    assert len(read()) == 40
    write(tmp_path, [job(n) for n in range(5)])
    with pytest.raises(SourceError, match="down from 40"):
        read()
    state = inbox.state_path("au", "demo-au")
    s = json.loads(state.read_text())
    state.write_text(json.dumps(s | {"shrunk_since": (TODAY - timedelta(days=1)).isoformat()}))   # a day later
    assert len(read()) == 5


def test_an_ad_must_be_on_the_employers_own_site_to_get_its_page():
    assert inbox.same_site("https://careers.demosite.example/jobs/1", "https://careers.demosite.example")
    assert inbox.same_site("https://jobs.demosite.example/1", "https://careers.demosite.example")
    assert not inbox.same_site("https://jobs.otherboard.example/demosite/1", "https://careers.demosite.example")


def test_an_inbox_job_unseen_for_more_than_three_days_is_not_open():
    policy = load_policy("au")
    old = Job(id="1", country="AU", title="Registered Nurse", employer="Demo Health", url="https://careers.demosite.example/1",
              via="inbox", confirmed=(TODAY - timedelta(days=4)).isoformat())
    assert not_seen(old, policy, TODAY).startswith("Not seen open for 4 days")
    old.confirmed = (TODAY - timedelta(days=3)).isoformat()
    assert not_seen(old, policy, TODAY) == ""


def test_the_copy_with_the_ad_text_wins_over_the_same_link_without_it():
    url = "https://careers.demosite.example/jobs/registered-nurse-1"
    ours = Job(id="a", country="AU", title="Registered Nurse", employer="Demo Health", url=url, src="employer", via="board")
    theirs = Job(id="b", country="AU", title="Registered Nurse", employer="Demo Health", url=url, src="employer",
                 via="inbox", text=AD)
    kept, dropped = dedupe([ours, theirs])
    assert [j.id for j in kept] == ["b"] and dropped[0][0].id == "a"
