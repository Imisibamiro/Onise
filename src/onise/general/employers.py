"""Which US filing names belong to the name on a job ad.

"Citi" files as "Citibank N A"; "Apollo" in an ad may be any of six companies. The links in the private folder
(us/employers.json) were checked by hand; they are kept out of this public code. A name that isn't there is matched only
when it is exactly the filing name (after norm_name), never by a guess; a close-looking name goes on the review list instead (run.py writes it), for a person to add.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

from onise.common import find_state, norm_name
from onise.general import words
from onise.general.filings import ENOUGH, Filings
from onise.paths import DATA, load_json

FILE = DATA / "general" / "us" / "employers.json"
SMALL = 20   # a one-word name with fewer filings than this must also match on state, or be on the checked list


@dataclass
class Employer:
    name: str                                   # as in the ad
    how: str = ""                               # exact, short name, trade name, reviewed link ("" = no filings)
    filed_as: list = field(default_factory=list)
    total: int = 0
    occupations: Counter = field(default_factory=Counter)
    titles: Counter = field(default_factory=Counter)
    states: list = field(default_factory=list)  # the five states it files from most
    staffing: bool = False
    not_for: list = field(default_factory=list)  # fields its filings say nothing about: another of its companies hires for them
    parts: list = field(default_factory=list)    # (filing name, all its filings, by occupation, by title)

    @property
    def proven(self) -> dict:
        """Occupations with enough filings to count as proof."""
        return {s: n for s, n in self.occupations.items() if n >= ENOUGH}

    def filers(self, kind: str, occupation: str, title: str, most: int = 3) -> list:
        """The names behind a proof, most filings first: those that filed for that occupation or title, not just any of its names."""
        def n(p):
            return p[2].get(occupation, 0) if kind == "occupation" else p[3].get(title, 0) if kind == "title" else p[1]
        return [p[0] for p in sorted(self.parts, key=lambda p: -n(p)) if n(p)][:most]


class Employers:
    def __init__(self, filings: Filings, checked: dict | None = None):
        if checked is None and not FILE.exists():
            raise SystemExit(f"{FILE} is missing: without the checked employer names the list would be wrong; nothing changed")
        checked = load_json(FILE, {}) if checked is None else checked
        self.filings = filings
        self.links = checked.get("links", {})
        self.not_linked = set(checked.get("not_linked", []))
        self.confirmed = set(checked.get("confirmed", []))
        self.different = set(checked.get("different_company", []))
        self.firms = set(checked.get("staffing", []))
        self.shown_as = checked.get("shown_as", {})
        self._seen: dict[str, Employer] = {}

    def get(self, name: str) -> Employer:
        name = name or ""
        if name not in self._seen:
            self._seen[name] = self._look(name)
        return self._seen[name]

    def _look(self, name: str) -> Employer:
        f, e = self.filings, Employer(name, staffing=self.is_staffing(name))
        if name in self.links:
            e.filed_as, e.how = list(self.links[name]["names"]), self.links[name]["how"]
            e.not_for = self.links[name].get("not_for", [])
        elif name not in self.not_linked and norm_name(name) in f.total:
            e.filed_as, e.how = [norm_name(name)], "exact"
        states: Counter = Counter()
        for k in e.filed_as:
            e.total += f.total.get(k, 0)
            e.occupations += f.occupations.get(k, Counter())
            e.titles += f.titles.get(k, Counter())
            states += f.states.get(k, Counter())
            e.parts.append((k, f.total.get(k, 0), f.occupations.get(k, Counter()), f.titles.get(k, Counter())))
        e.states = [s for s, _ in states.most_common(5)]
        if not e.total:
            e.how = ""
        return e

    def is_staffing(self, name: str) -> bool:
        return bool(name in self.firms or words.STAFFING.search(name) or words.STAFFING_MORE.search(name)
                    or words.STAFFING_START.search(name))

    def doubt(self, e: Employer, location: str, estimated: bool = False) -> str:
        """Why the filings may be another company's ("" when there is no such reason)."""
        if words.SHARED_NAME.search(e.name) and e.how != "exact":
            return "different company, same name"
        if estimated and e.name in self.different:
            return "different company, same name"
        if len(e.name.split()) == 1 and e.how == "exact" and e.total < SMALL and e.name not in self.confirmed \
                and find_state(location) not in e.states:
            return "one-word name, not confirmed"
        return ""

    def shown(self, name: str) -> str:
        """The name to print."""
        if name.startswith("TAMUS"):
            return "Texas A&M University System"
        return self.shown_as.get(name) or re.sub(r"\s+", " ", name).strip()
