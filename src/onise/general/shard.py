"""The daily run split into shards, for GitHub's machines.

    python -m onise.general.shard 3 8        # slice 3 of 8 of the job data: its ads sorted, for all ten countries
    python -m onise.general.shard finish 8   # the 8 put together, repeats taken out, each country's bucket written

Each shard reads its slice of the big file once, for the US and the nine other countries, so the file is read once a day
in all. A shard writes ONISE_DATA/general/shards/3of8.json.gz. That file holds the paid list: hand it from one job to the
next through private storage only, never as a GitHub artifact or cache, which anyone can open in a public repository.
"""
from __future__ import annotations

import gzip
import json
import os
import sys
from datetime import date, timedelta

from onise.general import run as us
from onise.general import source
from onise.general.world import run as world
from onise.paths import DATA

HOME = DATA / "general" / "shards"


def say(s: str) -> None:
    print(s, flush=True)


def shard(k: int, n: int, day: str = "") -> None:
    made = day or source.made()
    if not made:
        raise SystemExit("the job data's date could not be read")
    ages = [us.load_json(f, {})["max_age_days"] for f in (us.CONFIG / "us_policy.json", us.CONFIG / "world.json")]
    source.take(k, n, made, (date.fromisoformat(made[:10]) - timedelta(days=max(ages))).isoformat())
    if not day and source.made() != made:
        raise SystemExit("a new copy of the job data came out during the read; start again")
    say(f"slice {k} of {n} read")
    workers = os.cpu_count() or 2
    out = {"made": made, "us": us.collect("us", made, workers, say), "world": world.collect((), made, workers, say)}
    HOME.mkdir(parents=True, exist_ok=True)
    tmp = HOME / f"{k}of{n}.part"
    with gzip.open(tmp, "wt", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    tmp.rename(HOME / f"{k}of{n}.json.gz")


def finish(n: int, allow_drop=()) -> None:
    parts = []
    for k in range(1, n + 1):
        try:
            with gzip.open(HOME / f"{k}of{n}.json.gz", "rt", encoding="utf-8") as f:
                parts.append(json.load(f))
        except FileNotFoundError:
            raise SystemExit(f"shard {k} of {n} is missing; nothing changed") from None
    if len({p["made"] for p in parts}) != 1:
        raise SystemExit("the shards read different copies of the job data; nothing changed")
    wrong = []
    for name, job in (("us", lambda: us.finish("us", [p["us"] for p in parts], "us" in allow_drop, say)),
                      ("world", lambda: world.finish([p["world"] for p in parts], allow_drop, say))):
        try:            # a list that fell too far keeps yesterday's files; the others are still written
            job()
        except SystemExit as e:
            wrong.append(f"{name}: {e}")
    if wrong:
        raise SystemExit("; ".join(wrong))


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["finish"]:
        finish(int(a[1]), a[2:])
    else:
        shard(int(a[0]), int(a[1]), a[2] if len(a) > 2 else "")
