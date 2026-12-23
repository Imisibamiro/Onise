"""The run split into shards: the slices together hold what the whole copy holds, and a day is only put together whole."""
import gzip
import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from onise.general import shard, source
from onise.sources.snapshot import connect

DAY, OLDEST = "2026-12-22", "2026-08-24"


@pytest.fixture
def copy(tmp_path, monkeypatch):
    """A small copy of the job data: 60 ads in seven countries, one row in ten too old, one in twelve closed."""
    file = tmp_path / "all.parquet"
    connect().execute(f"""COPY (SELECT ['US','GB','CA','DE','FR','AU',NULL][1 + (i % 7)::INT] AS country_iso, 'https://x.test/' || i AS url,
        'Engineer ' || i AS title, 'Acme' AS company, 'greenhouse' AS ats_type, 'Somewhere' AS location, NULL::VARCHAR AS region,
        CASE WHEN i % 10 = 0 THEN '2026-01-01' ELSE '2026-12-01' END AS posted_at, '2026-12-21' AS fetched_at,
        NULL::VARCHAR AS application_deadline, NULL::VARCHAR AS employment_type, NULL::DOUBLE AS salary_min, NULL::DOUBLE AS salary_max,
        NULL::VARCHAR AS salary_currency, NULL::VARCHAR AS salary_period, i % 12 = 5 AS is_stale,
        'We offer visa sponsorship, job ' || i AS description, 'x' AS another_column FROM range(60) t(i)) TO '{file}' (FORMAT parquet)""")
    monkeypatch.setattr(source, "SOURCE", str(file))
    monkeypatch.setattr(source, "CACHE", tmp_path / "cache")
    source.use(file)
    yield file
    source.use()


def read(cc):
    ads = connect().execute(f"SELECT row, url FROM '{source.list_ads(cc, DAY)}'").fetchall()
    files = source.read_texts(cc, DAY, {r for r, _ in ads}, OLDEST, workers=2)
    return set(ads), set(connect().execute(f"SELECT row, text FROM read_parquet({files!r})").fetchall())


@pytest.mark.parametrize("cc", ["us", "world"])
def test_the_slices_together_are_the_whole(copy, cc):
    ads, texts = read(cc)
    assert ads and texts
    got_ads, got_texts = [], []
    for k in (1, 2, 3):
        source.take(k, 3, DAY, OLDEST)
        a, t = read(cc)
        got_ads += a
        got_texts += t
    assert len(got_ads) == len(set(got_ads)) and set(got_ads) == ads
    recent = {r for r, _ in ads if r % 10}        # the texts of ads that are too old stay behind
    assert {x for x in got_texts if x[1]} == {x for x in texts if x[0] in recent}


def test_our_own_pages_are_read_by_the_first_shard_only(copy, tmp_path, monkeypatch):
    monkeypatch.setattr(source, "DATA", tmp_path)
    (tmp_path / "general" / "us").mkdir(parents=True)
    (tmp_path / "general" / "us" / "own_sites.parquet").write_bytes(b"x")
    for part, there in (("", True), ("1of8", True), ("2of8", False), ("11of12", False)):
        source.use(copy, part)
        assert bool(source.own_sites("us")) is there


def test_a_day_is_not_put_together_from_part_of_it(tmp_path, monkeypatch):
    monkeypatch.setattr(shard, "HOME", tmp_path)

    def write(k, made):
        with gzip.open(tmp_path / f"{k}of2.json.gz", "wt") as f:
            json.dump({"made": made, "us": {}, "world": {}}, f)
    write(1, "2026-12-22T14:30")
    with pytest.raises(SystemExit, match="shard 2 of 2 is missing"):
        shard.finish(2)
    write(2, "2026-12-23T14:30")
    with pytest.raises(SystemExit, match="different copies"):
        shard.finish(2)


def test_texts_newly_wanted_are_fetched_on_their_own(copy, monkeypatch):
    monkeypatch.setattr(source, "_wording", lambda cc, oldest: "false")
    monkeypatch.setattr(source, "ProcessPoolExecutor", ThreadPoolExecutor)      # so that the line above reaches the workers
    ads = {u: r for r, u in connect().execute(f"SELECT row, url FROM '{source.list_ads('us', DAY)}'").fetchall()}
    rows = sorted(ads.values())
    texts = lambda files: {r: t for f in files for r, t in connect().execute(f"SELECT row, text FROM '{f}'").fetchall()}   # noqa: E731
    first = texts(source.read_texts("us", DAY, rows[:1], OLDEST, parts=2, workers=1))
    later = texts(source.read_texts("us", DAY, [rows[0], rows[2], rows[-1]], OLDEST, parts=2, workers=2))
    assert set(first) == {rows[0]} and set(later) == {rows[0], rows[2], rows[-1]} and all(later.values())


def test_a_download_that_was_cut_off_hides_nothing(copy, monkeypatch):
    monkeypatch.setattr(source, "_wording", lambda cc, oldest: "false")
    monkeypatch.setattr(source, "ProcessPoolExecutor", ThreadPoolExecutor)
    rows = sorted(r for (r,) in connect().execute(f"SELECT row FROM '{source.list_ads('us', DAY)}'").fetchall())
    source.read_texts("us", DAY, rows[:1], OLDEST, parts=1, workers=1)
    source.read_texts("us", DAY, rows[:4], OLDEST, parts=1, workers=3)
    (source.folder("us", DAY) / "more_0.parquet").unlink()
    files = source.read_texts("us", DAY, rows, OLDEST, parts=1, workers=2)
    assert {r for r, in connect().execute(f"SELECT row FROM read_parquet({files!r})").fetchall()} == set(rows)


def test_rows_far_apart_are_asked_for_in_stretches():
    assert source._close_together([5, 9, 20_000, 20_004, 90_000], gap=100) == [(5, 9), (20_000, 20_004), (90_000, 90_000)]
    assert source._close_together([]) == []
