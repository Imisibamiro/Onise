"""Politeness rules for every site we read."""
import pytest

from onise.sources import web


def test_workday_boards_share_one_queue():
    a = web._key("https://hca.wd5.myworkdayjobs.com/wday/cxs/hca/x/jobs")
    b = web._key("https://banner.wd1.myworkdayjobs.com/wday/cxs/banner/y/jobs")
    assert a == b == ("myworkdayjobs.com", web.MIN_GAP["myworkdayjobs.com"])
    assert web._key("https://boards-api.greenhouse.io/v1/boards/x/jobs")[0] == "boards-api.greenhouse.io"


def test_refusals_slow_down_then_stop(monkeypatch):
    monkeypatch.setattr(web, "_stop_at", {})
    monkeypatch.setattr(web, "_refusals", {})
    monkeypatch.setattr(web, "_gap_now", {})
    monkeypatch.setattr(web, "_next_slot", {})
    url = "https://example.wd1.myworkdayjobs.com/jobs"
    web._answered(url, True)
    assert web._gap_now["myworkdayjobs.com"] == 2 * web.MIN_GAP["myworkdayjobs.com"]
    web._answered(url, False)
    assert web._refusals["myworkdayjobs.com"] == 0          # a normal reply resets the count
    for _ in range(web.STOP_AFTER_429):
        web._answered(url, True)
    assert web._gap_now["myworkdayjobs.com"] == web.MAX_GAP
    with pytest.raises(web.SourceError):
        web._pace(url)                                       # left alone for the rest of the run
    web._pace("https://boards-api.greenhouse.io/x")          # other sites are unaffected


def test_a_site_gets_a_time_limit_per_run(monkeypatch):
    monkeypatch.setattr(web, "_stop_at", {})
    monkeypatch.setattr(web, "_next_slot", {})
    monkeypatch.setattr(web, "_refusals", {})
    url = "https://example.wd1.myworkdayjobs.com/jobs"
    web.stop_after(url, -1)                                  # already out of time
    with pytest.raises(web.SourceError):
        web._pace(url)


def test_a_site_with_set_time_takes_a_long_break_instead_of_stopping(monkeypatch):
    for name in ("_refusals", "_gap_now", "_next_slot", "_streak", "_stop_at"):
        monkeypatch.setattr(web, name, {})
    url = "https://example.wd1.myworkdayjobs.com/jobs"
    web.stop_after(url, 3 * 60 * 60)                         # Workday's time in this run
    for _ in range(web.STOP_AFTER_429):
        web._answered(url, True)
    assert web._refusals["myworkdayjobs.com"] == 0          # counting starts again after the break
    assert web._gap_now["myworkdayjobs.com"] == web.MAX_GAP  # and it goes on at the slowest pace
    wait = web._next_slot["myworkdayjobs.com"] - web.time.monotonic()
    assert web.LONG_PAUSE - 5 < wait <= web.LONG_PAUSE
    web._stop_at["myworkdayjobs.com"] = web.time.monotonic() + 60   # the break would run past its time: it stops
    with pytest.raises(web.SourceError, match="out of time"):
        web._pace(url)


def test_speeds_up_again_after_answers(monkeypatch):
    for name in ("_refusals", "_gap_now", "_next_slot", "_streak"):
        monkeypatch.setattr(web, name, {})
    url = "https://example.wd1.myworkdayjobs.com/jobs"
    normal = web.MIN_GAP["myworkdayjobs.com"]
    web._answered(url, True)
    web._answered(url, True)
    assert web._gap_now["myworkdayjobs.com"] == 4 * normal
    for _ in range(2 * web.SPEED_UP_AFTER):
        web._answered(url, False)
    assert web._gap_now["myworkdayjobs.com"] == normal
