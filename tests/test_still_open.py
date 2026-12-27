"""Jobs missing from a Phenom board's own lists: every numbered list is read, and a job that vanishes from them is
dropped only once its page says it is gone. A pretend site; no network."""
import json
import urllib.error
from datetime import date, timedelta

import pytest

from onise import run
from onise.countries import Country
from onise.sources import boards, stillopen, web

HOST = "careers.demosite.org"
EMP = {"name": "Demo Health", "ats": "phenom", "host": HOST}


def day(n):
    return (date.today() + timedelta(days=n)).isoformat()


def url(n, title="Registered-Nurse"):
    return f"https://{HOST}/us/en/job/D{n}/{title}"


class Site:
    """lists: what each numbered list holds; pages: what each job's own page answers (an ad unless said otherwise)."""

    def __init__(self):
        self.lists, self.pages, self.asked = [[]], {}, []

    def http(self, u, *_a, **_kw):
        self.asked.append(u)
        if "/sitemap" in u:
            n = int(u.split("/sitemap")[1].split(".")[0])
            here = self.lists[n - 1] if n <= len(self.lists) else []
            if isinstance(here, int):
                raise urllib.error.HTTPError(u, here, "", {}, None)
            return "<urlset>" + "".join(f"<loc>{x}</loc>" for x in here) + "</urlset>"
        answer = self.pages.get(u, "ad")
        if isinstance(answer, int):
            raise urllib.error.HTTPError(u, answer, "", {}, None)
        ad = {"@type": "JobPosting", "title": "Registered Nurse", "description": "Nurse on our ward. We sponsor visas."}
        return f'<script type="application/ld+json">{json.dumps(ad)}</script>' if answer == "ad" else answer


@pytest.fixture
def site(monkeypatch, tmp_path):
    s = Site()
    monkeypatch.setattr(boards, "http", s.http)
    monkeypatch.setattr(web, "http", s.http)
    monkeypatch.setattr(stillopen, "CACHE", tmp_path)
    monkeypatch.setattr(run, "CACHE", tmp_path)
    monkeypatch.setattr(run, "employers_for", lambda cc: [EMP])
    return s


def collect():
    postings, health = run.collect_boards("us", Country("us"), run.AdStore("us"))
    assert health["Demo Health"]["ok"] or health["Demo Health"]["error"]
    return {p["url"]: p.get("confirmed") or day(0) for _jid, p, _role, _emp in postings}


def age(site_dir, n):
    """Pretend every remembered job was last seen n days ago."""
    path = site_dir / "open_jobs" / f"{HOST}.json"
    known = json.loads(path.read_text())
    path.write_text(json.dumps({k: {**v, "seen": day(-n)} for k, v in known.items()}))


def test_every_numbered_list_is_read_until_one_has_no_jobs(site):
    site.lists = [[f"https://{HOST}/us/en/about"], [url(1)], [url(2)], [url(3)], [url(4), url(1)]]
    got = {p["url"] for p in boards.phenom(EMP, [])}
    assert got == {url(1), url(2), url(3), url(4)}
    assert sum("/sitemap" in u for u in site.asked) == 6


def test_a_missing_list_ends_the_reading_and_a_broken_one_does_not(site):
    site.lists = [[url(1)], 404]
    assert len(boards.phenom(EMP, [])) == 1
    site.lists = [[url(1)], 403, [url(3)]]
    assert {p["url"] for p in boards.phenom(EMP, [])} == {url(1), url(3)}
    site.lists = [403] * 9
    with pytest.raises(web.SourceError):
        boards.phenom(EMP, [])


def test_a_job_left_off_the_list_stays_while_its_page_shows_the_ad(site):
    site.lists = [[url(1), url(2), url(3)]]
    assert len(collect()) == 3
    site.lists = [[url(1)]]
    site.pages = {url(3): 410}
    assert collect() == {url(1): day(0), url(2): day(0)}
    # a closed job is forgotten: its page isn't opened again
    site.asked.clear()
    collect()
    assert url(3) not in site.asked


def test_a_page_that_gives_no_clear_answer_keeps_its_old_date_and_is_forgotten_in_time(site, tmp_path):
    site.lists = [[url(1), url(2), url(3)]]
    collect()
    site.lists, site.pages = [[url(1)]], {url(2): 403, url(3): "<p>Search our jobs</p>"}
    age(tmp_path, 2)
    assert collect() == {url(1): day(0), url(2): day(-2), url(3): day(-2)}    # the policy drops it after 3 days
    age(tmp_path, stillopen.FORGET_DAYS + 1)
    assert collect() == {url(1): day(0)}


def test_other_kinds_of_job_are_not_looked_at(site):
    site.lists = [[url(1), url(2, "Parking-Attendant")]]
    collect()
    site.lists = [[url(1)]]
    site.asked.clear()
    collect()
    assert not any("Parking" in u for u in site.asked)


def test_pages_past_the_limit_count_as_unknown(site, tmp_path, monkeypatch):
    site.lists = [[url(n) for n in range(1, 5)]]
    collect()
    age(tmp_path, 1)
    monkeypatch.setattr(stillopen, "CHECKS_PER_RUN", 1)
    site.lists = [[url(1)]]
    assert sorted(collect().values()) == [day(-1), day(-1), day(0), day(0)]


def test_a_board_that_fails_keeps_its_memory(site):
    site.lists = [[url(1), url(2)]]
    collect()
    site.lists = [403] * 3
    assert collect() == {}                        # reported as failed: the run carries its listed jobs forward
    site.lists = [[url(1)]]
    assert set(collect()) == {url(1), url(2)}


def test_the_first_time_it_starts_from_the_ads_already_saved(site):
    store = run.AdStore("us")
    for n in (7, 8):
        store.put(run.job_id("us", f"ph:{HOST}:D{n}"), {"text": "Nurse.", "url": url(n), "fetched": day(-4) + "T01:00:00+00:00"})
    store.put(run.job_id("us", "gh:x:1"), {"text": f"See https://{HOST}/ for more.", "url": "https://other.org/1"})
    site.lists, site.pages = [[url(1)]], {url(8): 410}
    assert collect() == {url(1): day(0), url(7): day(0)}


def test_a_page_that_showed_the_ad_is_not_opened_again_the_same_day(site, tmp_path):
    site.lists = [[url(1), url(2)]]
    collect()
    site.lists = [[url(1)]]
    assert len(collect()) == 2
    site.asked.clear()
    assert len(collect()) == 2 and url(2) not in site.asked
    path = tmp_path / "open_jobs" / f"{HOST}.json"                      # the next day it is looked at again
    path.write_text(path.read_text().replace(day(0), day(-1)))
    site.pages = {url(2): 410}
    assert set(collect()) == {url(1)}


def test_a_site_that_refuses_is_left_alone(site, tmp_path):
    site.lists = [[url(n) for n in range(1, 21)]]
    collect()
    site.lists, site.pages = [[url(1)]], {url(n): 403 for n in range(2, 21)}
    site.asked.clear()
    assert len(collect()) == 20
    assert sum("/job/" in u for u in site.asked) == stillopen.REFUSALS
