"""The Workday reader against a pretend board: few requests on a normal day, closed jobs dropped by the weekly read."""
import json
from datetime import date, timedelta

import pytest

from onise.sources import workday as wd

EMP = {"name": "Demo Health", "tenant": "demo", "wd": "wd1", "site": "Careers"}


class Board:
    """A pretend Workday board: jobs newest first, 20 a page, and like Workday it repeats its last page past `cap`."""

    def __init__(self, n, cap=2000, families=None):
        self.jobs = [{"externalPath": f"/job/{i}", "title": f"Registered Nurse {i}", "locationsText": "Town",
                      "postedOn": "Posted Today" if i >= n - 5 else "Posted 30+ Days Ago"} for i in range(n)][::-1]
        self.cap, self.families, self.requests = cap, families or {}, 0

    def add(self, k):
        n = len(self.jobs)
        self.jobs[:0] = [{"externalPath": f"/job/{n + i}", "title": "Staff Nurse", "locationsText": "Town",
                          "postedOn": "Posted Today"} for i in range(k)]

    def http(self, url, data=None):
        self.requests += 1
        jobs = self.jobs
        for ids in (data.get("appliedFacets") or {}).values():
            jobs = [j for j in jobs if self.families.get(j["externalPath"]) in ids]
        shown = jobs[:self.cap]
        offset = min(data["offset"], max(len(shown) - 20, 0)) if len(jobs) > self.cap else data["offset"]
        counts = {}
        for j in self.jobs:
            counts[self.families.get(j["externalPath"])] = counts.get(self.families.get(j["externalPath"]), 0) + 1
        facets = [{"facetParameter": "jobFamilyGroup", "values": [{"id": k, "count": c} for k, c in counts.items() if k]}]
        return json.dumps({"total": min(len(jobs), self.cap), "jobPostings": shown[offset:offset + 20], "facets": facets})


@pytest.fixture
def board(monkeypatch, tmp_path):
    def make(n, **kw):
        b = Board(n, **kw)
        monkeypatch.setattr(wd, "http", b.http)
        monkeypatch.setattr(wd, "CACHE", tmp_path)
        monkeypatch.setitem(wd._budget, "pages", wd.SWEEP_PAGES_PER_RUN)
        return b
    yield make
    wd._today = date.today


def run(day):
    wd._today = lambda: day
    return {j["key"].split(":", 2)[2] for j in wd.workday(EMP)}


def test_first_read_is_full_then_daily_reads_only_new_jobs(board):
    b = board(450)
    day = date(2026, 12, 1)
    assert len(run(day)) == 450 and b.requests == 1 + 22          # first page, then every page once
    b.add(7)
    b.requests = 0
    got = run(day + timedelta(days=1))
    assert len(got) == 457 and "/job/456" in got and b.requests <= 3   # a normal day: a couple of pages


def test_closed_jobs_go_at_the_weekly_full_read(board):
    b = board(100)
    day = date(2026, 12, 1)
    run(day)
    del b.jobs[50]                                    # a job closes
    assert "/job/49" in run(day + timedelta(days=1))  # the daily check doesn't notice
    later = next(day + timedelta(days=d) for d in range(7, 14)
                 if wd._sweep_due({"swept": day.isoformat()}, wd.zlib.crc32(b"demo_Careers") % 7, day + timedelta(days=d)))
    assert "/job/49" not in run(later) and len(run(later)) == 99


def test_a_board_bigger_than_workday_lists_is_read_one_family_at_a_time(board):
    fam = {f"/job/{i}": ("nursing" if i % 2 else "support") for i in range(3000)}
    board(3000, families=fam)
    assert len(run(date(2026, 12, 1))) == 3000


def test_a_list_that_cant_be_read_to_the_end_drops_nothing(board):
    b = board(2100, cap=2000)                          # too big, and no families to split it by
    day = date(2026, 12, 1)
    assert len(run(day)) == 2000
    b.jobs = b.jobs[50:]                               # 50 jobs close; still too big to read to the end
    state = json.loads((wd.CACHE / "workday" / "demo_Careers.json").read_text())
    state["swept"] = ""                                # read in full again
    (wd.CACHE / "workday" / "demo_Careers.json").write_text(json.dumps(state))
    got = run(day + timedelta(days=1))
    assert len(got) == 2050 and "/job/2099" in got    # couldn't reach the end: nothing dropped


def test_posted_dates_are_real_dates():
    assert wd._days_ago("Posted Today") == 0 and wd._days_ago("Posted 3 Days Ago") == 3
    assert wd._days_ago("Posted 30+ Days Ago") is None


def test_a_full_read_cut_short_carries_on_next_run(board, monkeypatch):
    b = board(450)
    day = date(2026, 12, 1)
    monkeypatch.setitem(wd._budget, "pages", 10)        # only 10 pages this run
    assert len(run(day)) == 200                          # what was read is kept
    monkeypatch.setitem(wd._budget, "pages", 100)
    b.requests = 0
    assert len(run(day + timedelta(days=1))) == 450 and b.requests == 13   # carries on from page 11
    state = json.loads((wd.CACHE / "workday" / "demo_Careers.json").read_text())
    assert "resume" not in state and state["swept"] == "2026-12-02"


def test_a_refusal_mid_read_keeps_what_was_read(board):
    b = board(450)
    real = b.http

    def refuse_after_5(url, data=None):
        if b.requests >= 5:
            raise wd.SourceError("too many requests")
        return real(url, data)
    wd.http = refuse_after_5
    with pytest.raises(wd.KeptJobs) as stopped:
        run(date(2026, 12, 1))
    assert len(stopped.value.jobs) == 100                # the board still shows the jobs read so far
    state = json.loads((wd.CACHE / "workday" / "demo_Careers.json").read_text())
    assert len(state["jobs"]) == 100 and state["resume"]["offset"] == 100


def test_a_list_that_comes_back_short_drops_nothing(board):
    b = board(300)
    day = date(2026, 12, 1)
    run(day)
    real = b.http
    b.http = lambda url, data=None: json.dumps({**json.loads(real(url, data)), "jobPostings": []} if data["offset"] else json.loads(real(url, data)))
    wd.http = b.http
    state = json.loads((wd.CACHE / "workday" / "demo_Careers.json").read_text())
    state["swept"] = ""
    (wd.CACHE / "workday" / "demo_Careers.json").write_text(json.dumps(state))
    assert len(run(day + timedelta(days=1))) == 300      # only 20 of 300 came back: nothing dropped
