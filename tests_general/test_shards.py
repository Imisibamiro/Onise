"""The run split into shards: the slices together hold what the whole copy holds, and a day is only put together whole."""
import gzip
import json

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
