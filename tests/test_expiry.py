"""Expired jobs come off the list: the ad's own closing date, the day a job was last seen open, and job-search ads
kept only while their link still opens. Pretend sites with made-up addresses; no network."""
import json
import urllib.error
from datetime import date, timedelta

import pytest

from onise import run
from onise.brain import decide, load_policy
from onise.countries import Country
from onise.facts import closing
from onise.gate import check
from onise.record import Decision, Fact, Job
from onise.sources import linkcheck, national, web

SITE = "https://jobs.demosite.org"
TODAY = date.today()


def day(n):
    """An ISO date n days from today (negative: in the past)."""
    return (TODAY + timedelta(days=n)).isoformat()


def said(n):
    """A date n days from today as an ad writes it: "15 December 2026"."""
    d = TODAY + timedelta(days=n)
    return f"{d.day} {d:%B %Y}"


# ---- the closing date, only as the ad states it --------------------------------------------------------------------
@pytest.mark.parametrize("text,posted,want", [
    ("The closing date is 13 December 2026\n\nJob summary", "", "2026-12-13"),        # NHS Jobs, top of the ad
    ("Advertised until\n2026-12-25\n\nJob details", "", "2026-12-25"),                 # Job Bank
    ("Closing date: 5th January 2027.", "", "2027-01-05"),
    ("Closing Date: Friday 18 December 2026", "", "2026-12-18"),
    ("Closing date - Tuesday 15th December 2026", "", "2026-12-15"),
    ("Applications close: Sunday, 3 January 2027", "", "2027-01-03"),
    ("This posting closes December 15, 2026.", "", "2026-12-15"),
    ("Closing Date:\n\n11 December 2026", "", "2026-12-11"),
    ("Closing Date: 15/12/2026", "", None),                                           # day or month first? not used
    ("Closing date: 12 December", "", None),                                          # no year
    ("We may close this advert early if we receive a high volume of applications.", "", None),
    ("Our ward is closing on 24 December 2026 for refurbishment.", "", None),         # not about applications
    ("Closing date: 1 December 2025", "2026-11-20", None),                            # before the ad was posted: a typo
])
def test_the_closing_date_only_as_the_ad_states_it(text, posted, want):
    got = closing(text, posted)
    assert (got.value if got else None) == want
    if got:
        assert got.quote in text and got.source == "ad"


def test_nhs_and_job_bank_keep_the_closing_date_with_the_ad(monkeypatch):
    nhs = ('<h1>Staff Nurse</h1><p id="closing_date" class="closing-date"><strong>The closing date is 13 December 2026'
           '</strong></p><h2 class="nhsuk-heading-s">Job summary</h2><p>Join our ward.</p>'
           '<h2 class="nhsuk-heading-l">Employer details</h2>')
    jb = ('<h2 class="subtitle">Job details</h2><p>Assess residents.</p><h3>Advertised until</h3>\n'
          '<p property="validThrough">2026-12-25\n<span id="tp_expiryDate"></span></p>')
    monkeypatch.setattr(national, "http", lambda url, **_kw: nhs if "nhs" in url else jb)
    text = national.nhs_detail(SITE + "/nhs/1")[0]
    assert text.startswith("The closing date is 13 December 2026") and closing(text).value == "2026-12-13"
    text = national.jobbank_detail(SITE + "/jb/1")[0]
    assert closing(text).value == "2026-12-25" and "Assess residents." in text


# ---- the brain -------------------------------------------------------------------------------------------------------
UK = load_policy("uk")


def judged(**kw):
    role = Country("uk").match("Staff Nurse")
    base = dict(id="j1", country="UK", title="Staff Nurse", employer="Demo Trust", url=SITE + "/1", role=role,
                posted=day(-10), text="We offer Skilled Worker visa sponsorship.", src="employer", confirmed=day(0), via="board")
    job = Job(**(base | kw))
    from onise import evidence as ev
    return decide(job, ev.from_ad(job.text, job.title, "UK"), UK)


def test_a_job_past_its_closing_date_is_not_listed():
    assert judged(facts={"closes": Fact(day(0), "ad", "x")}).listed                # closes today: still open
    d = judged(facts={"closes": Fact(day(-1), "ad", f"Closing date: {said(-1)}")})
    assert not d.listed and d.rule == "closed" and said(-1) in d.reason


@pytest.mark.parametrize("via,seen,listed", [
    ("board", -3, True), ("board", -4, False),            # boards are read every day
    ("workday", -16, True), ("workday", -17, False),      # Workday boards are read in full every 7 to 14 days
    ("search", -5, True), ("search", -6, False),
])
def test_a_job_not_seen_open_recently_is_not_listed(via, seen, listed):
    d = judged(via=via, confirmed=day(seen), found=day(seen))
    assert d.listed == listed and (listed or d.rule == "not_seen")


def test_a_job_search_ad_is_kept_two_weeks_at_most():
    assert judged(via="search", confirmed=day(0), found=day(-14)).listed
    d = judged(via="search", confirmed=day(0), found=day(-15))      # its link still opens, but no search shows it
    assert not d.listed and d.rule == "not_seen"


def test_a_copy_without_a_posted_date_ages_from_when_we_first_saw_it():
    assert judged(via="snapshot", posted="", first_seen=day(-120)).listed
    d = judged(via="snapshot", posted="", first_seen=day(-121))
    assert not d.listed and d.rule == "too_old"
    assert judged(via="snapshot", posted="", first_seen="").listed   # never seen before: today is day one


@pytest.mark.parametrize("via,listed", [("board", True), ("workday", True), ("snapshot", False), ("search", False)])
def test_an_old_ad_still_up_on_the_employers_own_board_is_listed_but_an_old_copy_is_not(via, listed):
    d = judged(via=via, posted=day(-400), found=day(0))
    assert d.listed == listed and (listed or d.rule == "too_old")


def test_an_old_board_ad_still_goes_once_it_stops_being_seen_open():
    d = judged(via="board", posted=day(-400), confirmed=day(-4))
    assert not d.listed and d.rule == "not_seen"


def test_the_us_age_limit_is_120_days():
    assert load_policy("us")["max_age_days"] == 120
    assert all(load_policy(cc)["open_check"] == {"board": 3, "inbox": 3, "snapshot": 3, "workday": 16, "search": 5, "search_keep_days": 14}
               for cc in ("us", "uk", "ca", "au"))


# ---- the gate re-checks it on its own --------------------------------------------------------------------------------
def listed(job):
    return (job, [], Decision(True, "ad_offer", "Ad offers sponsorship", "x", "basis", ("e1",), (), "v"))


def gate_job(**kw):
    base = dict(id="g1", country="UK", title="Staff Nurse", employer="Demo Trust", url=SITE + "/g1",
                text="Closing date: 1 January 2027.", src="employer", confirmed=day(0), via="board")
    return Job(**(base | kw))


def test_the_gate_blocks_a_job_listed_past_its_closing_date():
    j = gate_job(text=f"Closing date: {said(-1)}.", facts={"closes": Fact(day(-1), "ad", f"Closing date: {said(-1)}")})
    assert "listed after its closing date" in [p[0] for p in check([listed(j)]).problems]


def test_the_gate_blocks_a_closing_date_its_quote_doesnt_say():
    j = gate_job(text=f"Closing date: {said(30)}.", facts={"closes": Fact(day(31), "ad", f"Closing date: {said(30)}")})
    assert "closing date quote doesn't say that date" in [p[0] for p in check([listed(j)]).problems]


def test_the_gate_blocks_a_job_not_seen_open_recently():
    j = gate_job(confirmed=day(-4))
    assert "listed though not seen open recently" in [p[0] for p in check([listed(j)], policy=UK).problems]
    assert check([listed(gate_job())], policy=UK).passed


def test_the_gate_warns_when_many_jobs_were_last_seen_days_ago():
    jobs = [listed(gate_job(id=f"g{i}", url=f"{SITE}/{i}", confirmed=day(-3 if i < 2 else 0))) for i in range(10)]
    r = check(jobs)
    assert not r.passed and "last seen open" in r.warnings[0] and r.stats["last_seen_over_2_days_ago"] == 2
    assert check(jobs, accept=True).passed
    weekly = [listed(gate_job(id=f"w{i}", url=f"{SITE}/w{i}", confirmed=day(-6), via="workday")) for i in range(10)]
    assert check(weekly).passed                                       # Workday's weekly read isn't counted
    kept = [listed(gate_job(id=f"s{i}", url=f"{SITE}/s{i}", confirmed=day(-4), via="search")) for i in range(10)]
    assert check(kept).passed                                         # nor job-search ads (they have their own limit)


# ---- reading a saved ad again ----------------------------------------------------------------------------------------
def test_a_saved_ad_is_read_again_only_when_it_may_have_changed():
    old = {"fetched": day(-2) + "T09:00:00+00:00", "text": f"Closing date: {said(5)}"}
    assert not run.read_again(old, {})
    assert not run.read_again(old, {"refetch_before": day(-1)})                     # already has its closing date
    assert run.read_again(old | {"text": "Join us."}, {"refetch_before": day(-1)})  # saved before closing dates were kept
    assert run.read_again(old | {"text": f"Closing date: {said(-1)}"}, {})          # passed, but still on the board
    assert run.read_again(old, {"closes": day(9)})                                  # the board's list says another date
    assert not run.read_again(old, {"closes": day(5)})
    assert not run.read_again(old | {"fetched": day(0) + "T01:00:00+00:00", "text": "Closing date: 1 June 2026"}, {})
    # once the board's hint is saved with the ad, only a change in the hint brings it back (an ad page without the
    # closing date line isn't read again every day)
    assert not run.read_again(old | {"text": "Join us.", "closes": day(9)}, {"closes": day(9)})
    assert run.read_again(old | {"text": "Join us.", "closes": day(9)}, {"closes": day(12)})


# ---- opening a job-search ad's link -----------------------------------------------------------------------------------
class Page:
    def __init__(self, url, body):
        self.url, self.body = url, body.encode()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def geturl(self):
        return self.url

    def read(self, _n):
        return self.body


@pytest.fixture
def web_pages(monkeypatch):
    pages = {}

    def urlopen(req, timeout=0):
        what = pages[req.full_url]
        if isinstance(what, int):
            raise urllib.error.HTTPError(req.full_url, what, "x", {}, None)
        return Page(*what) if isinstance(what, tuple) else Page(req.full_url, what)
    monkeypatch.setattr(linkcheck.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(web, "_pace", lambda url: None)
    return pages


def test_a_link_counts_as_open_only_when_the_page_shows_the_job(web_pages):
    web_pages.update({
        SITE + "/open": "<h1>Staff Nurse - Ward 3</h1><p>Apply now</p>",
        SITE + "/gone": 404,
        SITE + "/blocked": 403,
        SITE + "/filled": "<h1>Staff Nurse - Ward 3</h1><p>This position has been filled.</p>",
        SITE + "/moved": (SITE + "/careers", "<h1>Careers</h1><p>Staff Nurse - Ward 3</p>"),
        SITE + "/qld": "<h1>Job search</h1><p>Sorry, the requested job can not be displayed as it has most likely closed.</p>",
        SITE + "/shell": "<div id='app'></div><script>load()</script>",
        SITE + "/boiler": "<h1>Staff Nurse - Ward 3</h1><p>Apply now.</p><p>We are not accepting applications from "
                          "agencies. If this job is no longer available, search again.</p>",
        SITE + "/footer": "<h1>Staff Nurse - Ward 3</h1><p>Apply now.</p>" + "<p>Our values.</p>" * 900
                          + "<footer>This vacancy has closed? See similar jobs.</footer>",
    })
    assert linkcheck.check(SITE + "/boiler", "Staff Nurse - Ward 3") == "open"
    assert linkcheck.check(SITE + "/footer", "Staff Nurse - Ward 3") == "open"
    t = "Staff Nurse - Ward 3"
    assert [linkcheck.check(SITE + p, t) for p in ("/open", "/gone", "/blocked", "/filled", "/moved", "/shell")] == \
        ["open", "closed", "unknown", "closed", "unknown", "unknown"]
    assert linkcheck.check(SITE + "/qld", t) == "closed"
    assert linkcheck.check("https://uk.indeed.com/viewjob?jk=1", t) == "unknown"     # a job-search site is never opened
    assert linkcheck.check("http://jobs.demosite.org/open", t) == "unknown"


# ---- a whole run, twice ----------------------------------------------------------------------------------------------
@pytest.fixture
def two_runs(tmp_path, monkeypatch):
    """A pretend UK run: one employer board and a job-search site; returns run(board_ok, search_results, links)."""
    monkeypatch.setattr(run, "DATA", tmp_path / "data")
    monkeypatch.setattr(run, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(run, "employers_for", lambda cc: [{"name": "Demo Trust", "ats": "demo"}])
    monkeypatch.setattr(Country, "register_entry", lambda self, name, *a: (None, name))
    offer = "We offer Skilled Worker visa sponsorship for this role."
    board = [{"key": "a", "title": "Staff Nurse", "loc": "Leeds, LS1 3EX", "url": SITE + "/a", "posted": day(-5),
              "text": f"Join our ward. {offer} Closing date: {said(10)}."},
             {"key": "b", "title": "Theatre Nurse", "loc": "Leeds, LS1 3EX", "url": SITE + "/b", "posted": day(-20),
              "text": f"Join our theatres. {offer} Closing date: {said(-1)}."}]
    state = {}

    def demo(emp, queries):
        if not state["board_ok"]:
            raise web.SourceError("the board didn't answer")
        return [dict(p) for p in board]
    monkeypatch.setitem(run.SOURCES, "demo", demo)
    monkeypatch.setattr(run.search, "indeed", lambda pipe, searches=8: (state["found"], ""))
    monkeypatch.setattr(run.linkcheck, "check_all", lambda jobs, limit=1500: {i: state["links"].get(u, "unknown") for i, u, _t in jobs})

    def go(board_ok=True, found=(), links=None):
        state.update(board_ok=board_ok, found=[dict(p) for p in found], links=links or {})
        run.run("uk", accept=True, searches=1)
        out = json.loads((tmp_path / "data" / "out" / "uk" / "jobs.json").read_text())
        return {j["title"]: j for j in out["jobs"]}, out, tmp_path / "data" / "out" / "uk"
    return go, offer


def search_ad(key, title, url, offer):
    return {"key": key, "title": title, "loc": "York, YO1 7HE", "url": url, "company": "Elsewhere Care",
            "posted": day(-1), "text": f"Care home. {offer}"}


def test_expired_jobs_come_off_and_kept_ones_say_when_they_were_last_seen(two_runs):
    go, offer = two_runs
    first, _out, folder = go(found=[search_ad("s1", "Nurse", "https://care.demosite.org/s1", offer),
                                    search_ad("s2", "Senior Nurse", "https://care.demosite.org/s2", offer),
                                    search_ad("s3", "Night Nurse", "https://uk.indeed.com/viewjob?jk=3", offer)])
    assert set(first) == {"Staff Nurse", "Nurse", "Senior Nurse", "Night Nurse"}     # Theatre Nurse closed yesterday
    a = first["Staff Nurse"]
    assert a["closes"] == {"value": day(10), "quote": f"Closing date: {said(10)}"} and a["confirmed"] == day(0)
    assert first["Nurse"]["via"] == "search" and first["Nurse"]["found"] == day(0)
    decisions = (folder / "decisions.csv").read_text()
    assert "closed" in decisions and "The ad says applications closed" in decisions

    # pretend that was days ago: the board was last read 4 days ago, the searches last showed their ads 6 days ago
    jobs_file = folder / "jobs.json"
    out = json.loads(jobs_file.read_text())
    for j in out["jobs"]:
        j["confirmed"] = j["last_seen"] = day(-4) if j["via"] == "board" else day(-6)
        if j.get("found"):
            j["found"] = day(-6)
    jobs_file.write_text(json.dumps(out))

    second, out2, _ = go(board_ok=False, found=[], links={"https://care.demosite.org/s1": "open",
                                                         "https://care.demosite.org/s2": "closed"})
    # the board failed: its job is kept only while it was seen within 3 days, so it comes off; the search ad whose
    # page still shows the job stays (seen open today); the closed one and the Indeed-only one (never opened) go
    assert set(second) == {"Nurse"}
    assert second["Nurse"]["confirmed"] == day(0) and second["Nurse"]["found"] == day(-6)
    run_json = json.loads((_ / "run.json").read_text())
    assert run_json["search_ads_kept"] == 3 and run_json["search_links"] == {"open": 1, "closed": 1, "unknown": 1}


def test_a_board_job_kept_after_its_board_failed_has_no_search_date(two_runs):
    go, _offer = two_runs
    go()
    second, _out, _ = go(board_ok=False)
    assert second["Staff Nurse"]["via"] == "board" and "found" not in second["Staff Nurse"]
    assert second["Staff Nurse"]["confirmed"] == day(0)            # last seen on its board today (the first run)


def test_a_job_missing_from_an_unreliable_board_is_kept_while_its_page_is_up(two_runs, monkeypatch):
    go, offer = two_runs
    ads = [{"key": k, "title": t, "loc": "Leeds, LS1 3EX", "url": f"{SITE}/{k}", "posted": day(-5), "company": "Demo Trust",
            "text": f"Join our ward. {offer} Closing date: {said(10)}."}
           for k, t in (("a", "Staff Nurse"), ("b", "Theatre Nurse"), ("c", "Night Nurse"), ("d", "Senior Nurse"))]
    short = []
    monkeypatch.setitem(run.SOURCES, "demo", lambda emp, queries: [dict(p) for p in (short or ads)])
    board = {"name": "State Jobs", "ats": "demo", "multi": True, "check_missing": True}
    monkeypatch.setattr(run, "employers_for", lambda cc: [board])
    first, _out, folder = go()
    assert len(first) == 4

    def age(days):   # pretend the last run was days ago
        out = json.loads((folder / "jobs.json").read_text())
        for j in out["jobs"]:
            j["confirmed"] = j["last_seen"] = day(-days)
        (folder / "jobs.json").write_text(json.dumps(out))

    short.append(ads[0])                                       # the board now shows one job of the four
    pages = {SITE + "/b": "open", SITE + "/c": "closed"}       # d's page can't be read
    age(1)
    second, _out, _ = go(links=pages)
    assert set(second) == {"Staff Nurse", "Theatre Nurse", "Senior Nurse"}
    assert second["Theatre Nurse"]["confirmed"] == day(0) and second["Senior Nurse"]["confirmed"] == day(-1)
    assert all(second[t]["first_seen"] == first[t]["first_seen"] for t in second)
    age(4)
    assert set(go(links=pages)[0]) == {"Staff Nurse", "Theatre Nurse"}      # unclear for more than 3 days: it goes
    board.pop("check_missing")                                              # any other board: gone means gone
    assert set(go(links=pages)[0]) == {"Staff Nurse"}
