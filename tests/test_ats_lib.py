"""The ats-scrapers reader (sources/ats_lib.py): plain requests only, our titles only."""
from datetime import datetime
from types import SimpleNamespace

import pytest

from onise.sources import ats_lib
from onise.sources.boards import SOURCES
from onise.sources.web import SourceError

SITE = "https://jobs.demosite.org"


def test_readers_that_get_past_blocking_are_never_used():
    for lib in ("workday", "avature", "eightfold", "jazzhr", "darwinbox", "uber", "tesla", "meta", "builtin"):
        with pytest.raises(SourceError, match="not allowed"):
            ats_lib._scraper(lib, "demo")


def test_refuses_to_run_when_a_blocking_workaround_is_installed(monkeypatch):
    monkeypatch.setattr(ats_lib.importlib.util, "find_spec", lambda m: object() if m == "httpcloak" else None)
    with pytest.raises(SourceError, match="httpcloak installed"):
        ats_lib._scraper("ukg", "demo")


def test_the_installed_readers_use_plain_requests():
    pytest.importorskip("ats_scrapers")
    assert not ats_lib._blocked_addons()
    from ats_scrapers.scrapers.base import ScraperRegistry
    for lib in ats_lib.ALLOWED & {str(getattr(k, "value", k)) for k in ScraperRegistry.all()}:
        cls = ScraperRegistry.get(lib)
        assert cls.fetch_engine == "httpx" and not cls.fetch_escalate, lib


def ad(i, title, country="US", text="Ward nurse. Pay $40 an hour."):
    return SimpleNamespace(title=title, country_iso=country, description=text, ats_id=str(i), requisition_id=None,
                           url=f"{SITE}/jobs/{i}", location="Austin, TX", posted_at=datetime(2026, 12, 1),
                           application_deadline=None, employment_type=None)


def test_keeps_our_titles_in_the_country(monkeypatch):
    board = SimpleNamespace(fetch=lambda: [ad(1, "Registered Nurse - ICU"), ad(2, "Software Engineer"),
                                           ad(3, "Registered Nurse", country="CA"), ad(4, "Charge Nurse", text=None)],
                            enrich_descriptions=lambda jobs: [setattr(j, "description", "Fetched ad.") for j in jobs
                                                              if not j.description])
    monkeypatch.setattr(ats_lib, "_scraper", lambda lib, b: board)
    got = SOURCES["lib"]({"lib": "ukg", "board": SITE, "country": "US"}, [])
    assert [(p["key"], p["text"], p["posted"]) for p in got] == [
        ("lib:ukg:1", "Ward nurse. Pay $40 an hour.", "2026-12-01"), ("lib:ukg:4", "Fetched ad.", "2026-12-01")]


def test_a_board_that_turns_us_away_is_reported(monkeypatch):
    def refuse():
        raise RuntimeError("403")
    monkeypatch.setattr(ats_lib, "_scraper", lambda lib, b: SimpleNamespace(fetch=refuse))
    with pytest.raises(SourceError, match="403"):
        ats_lib.lib({"lib": "ukg", "board": SITE}, [])

