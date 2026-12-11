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
    url = "https://jobs.demosite.org/search"
    web.stop_after(url, 3 * 60 * 60)                         # a site given set time in this run
    for _ in range(web.STOP_AFTER_429):
        web._answered(url, True)
    assert web._refusals["jobs.demosite.org"] == 0          # counting starts again after the break
    assert web._gap_now["jobs.demosite.org"] == web.MAX_GAP  # and it goes on at the slowest pace
    wait = web._next_slot["jobs.demosite.org"] - web.time.monotonic()
    assert web.LONG_PAUSE - 5 < wait <= web.LONG_PAUSE
    web._stop_at["jobs.demosite.org"] = web.time.monotonic() + 60   # the break would run past its time: it stops
    with pytest.raises(web.SourceError, match="out of time"):
        web._pace(url)


def test_workday_is_left_alone_after_three_refusals_even_with_time_left(monkeypatch):
    for name in ("_refusals", "_gap_now", "_next_slot", "_streak", "_stop_at"):
        monkeypatch.setattr(web, name, {})
    url = "https://demosite.wd1.myworkdayjobs.com/jobs"
    web.stop_after(url, 3 * 60 * 60)
    for _ in range(web.GIVE_UP_AFTER["myworkdayjobs.com"]):
        web._answered(url, True)
    assert web._refusals["myworkdayjobs.com"] == 3            # no long break: the count stands
    with pytest.raises(web.SourceError, match="left alone"):
        web._pace(url)


def test_a_gone_page_is_not_asked_again(monkeypatch):
    calls = []

    def gone(req, timeout=30):
        calls.append(1)
        raise web.urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, None)
    monkeypatch.setattr(web.urllib.request, "urlopen", gone)
    monkeypatch.setattr(web, "_pace", lambda url: None)
    with pytest.raises(web.urllib.error.HTTPError):
        web.http("https://jobs.demosite.org/job/1")
    assert len(calls) == 1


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


def test_a_cloudflare_bot_challenge_stops_that_site_at_once(monkeypatch):
    for name in ("_refusals", "_gap_now", "_next_slot", "_streak", "challenged"):
        monkeypatch.setattr(web, name, {})
    calls = []

    def challenge(req, timeout=0):
        calls.append(req.full_url)
        raise web.urllib.error.HTTPError(req.full_url, 429, "Too Many Requests", {"cf-mitigated": "challenge"}, None)

    monkeypatch.setattr(web.urllib.request, "urlopen", challenge)
    url = "https://demo.wd1.myworkdayjobs.com/wday/cxs/demo/External/jobs"
    with pytest.raises(web.SourceError, match="bot check"):
        web.http(url)
    assert len(calls) == 1                                     # no waiting, no second try
    with pytest.raises(web.SourceError, match="bot check"):
        web.http(url.replace("demo", "other"))                 # every Workday board shares the gatekeeper
    assert len(calls) == 1
