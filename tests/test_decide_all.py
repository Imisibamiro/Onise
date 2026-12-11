"""The US visa check split across processes gives the same answers, in the same order, as one job at a time."""
import json
import os
from pathlib import Path

import pytest

from onise import run
from onise.brain import load_policy
from onise.record import Job
from onise.roles import Roles

GOLDEN = json.loads((Path(__file__).parent / "decisions.json").read_text())


class Sponsors:
    def __init__(self, counts):
        self.counts = counts

    def for_employer(self, emp):
        return self.counts.get(emp["name"])


@pytest.mark.skipif((os.cpu_count() or 1) < 2, reason="needs two cores")
def test_split_matches_one_by_one(monkeypatch):
    roles = Roles()
    cases = [c for c in GOLDEN["cases"] if c["country"] == "US"]
    assert cases
    items, counts = [], {}
    for i in range(2500):
        c = cases[i % len(cases)]
        name = f"{c['name']}-{i % len(cases)}"
        counts[name] = c.get("us_counts")
        items.append((Job(id=str(i), country="US", title=c["title"], employer=name, url=c.get("url", "https://example.org/job"),
                          role=roles.match(c["title"]), posted=c.get("posted", "2026-11-25"), in_country=True,
                          text=c["text"], via="board"), {"name": name}))
    policy = load_policy("US")
    sponsors = Sponsors(counts)
    split = run.decide_all("us", None, items, sponsors, policy)
    monkeypatch.setattr(run, "DECIDE_WORKERS", 1)
    one_by_one = run.decide_all("us", None, items, sponsors, policy)
    assert split == one_by_one
    assert len(split) == len(items)
    assert any(d.listed for _f, d in split) and any(not d.listed for _f, d in split)
