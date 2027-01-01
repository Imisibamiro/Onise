"""A job that drops out of the list and comes back keeps the day it was first listed (run.first_seen_dates)."""
import json

from onise.run import first_seen_dates, first_seen_of, remember_first_seen

NOV, DEC = "2026-11-20T04:00:00+00:00", "2026-12-20T04:00:00+00:00"


def a_run(tmp_path, before, now_listed, today):
    """One run: `before` is the last list, `now_listed` the ids found now. Returns the new list {id: first_seen}."""
    known = first_seen_dates(tmp_path, {i: {"id": i, "first_seen": s} for i, s in before.items()}, today)
    listed = [{"id": i, "first_seen": first_seen_of(known, (i,)) or f"{today}T04:00:00+00:00"} for i in now_listed]
    remember_first_seen(tmp_path, known, listed, today)
    return {j["id"]: j["first_seen"] for j in listed}


def test_a_returning_job_keeps_its_first_day(tmp_path):
    one = a_run(tmp_path, {"a": DEC, "b": DEC}, ["a", "b"], "2026-12-29")
    short = a_run(tmp_path, one, ["a"], "2026-12-30")          # the board read short: b is missing
    again = a_run(tmp_path, short, ["a"], "2026-12-31")
    back = a_run(tmp_path, again, ["a", "b", "c"], "2027-01-01")
    assert back == {"a": DEC, "b": DEC, "c": "2027-01-01T04:00:00+00:00"}


def test_works_from_the_last_list_when_there_is_no_memory_yet(tmp_path):
    assert a_run(tmp_path, {"a": DEC}, ["a"], "2026-12-29") == {"a": DEC}


def test_an_earlier_date_in_the_list_wins(tmp_path):
    remember_first_seen(tmp_path, {}, [{"id": "a", "first_seen": DEC}], "2026-12-20")
    assert first_seen_of(first_seen_dates(tmp_path, {"a": {"first_seen": NOV}}, "2026-12-21"), ("a",)) == NOV


def test_a_job_gone_for_more_than_60_days_starts_again(tmp_path):
    a_run(tmp_path, {}, ["a"], "2026-12-20")
    assert "a" in first_seen_dates(tmp_path, {}, "2027-02-18")
    assert "a" not in first_seen_dates(tmp_path, {}, "2027-02-19")


def test_a_job_seen_every_day_never_ages_out(tmp_path):
    now = {"a": NOV}
    for day in ("2026-12-20", "2027-01-20", "2027-02-20", "2027-03-20"):
        now = a_run(tmp_path, now, ["a"], day)
    assert now == {"a": NOV}


def test_the_earliest_of_a_jobs_ids_counts(tmp_path):
    known = first_seen_dates(tmp_path, {"old": {"first_seen": NOV}, "new": {"first_seen": DEC}}, "2026-12-21")
    assert first_seen_of(known, ("new", "old", "unknown")) == NOV and first_seen_of(known, ("unknown",)) is None


def test_a_repair_file_only_moves_dates_earlier(tmp_path):
    day = "2026-12-28"
    (tmp_path / "first_seen_repair.json").write_text(json.dumps({
        "a": {"first": NOV, "last": day}, "b": {"first": DEC, "last": day}, "gone": {"first": NOV, "last": day}}))
    now = a_run(tmp_path, {"a": DEC, "b": NOV, "c": DEC}, ["a", "b", "c"], "2027-01-01")
    assert now == {"a": NOV, "b": NOV, "c": DEC}
    assert a_run(tmp_path, now, ["a", "gone"], "2027-01-02") == {"a": NOV, "gone": NOV}
    assert "gone" in first_seen_dates(tmp_path, {}, "2027-01-03")
