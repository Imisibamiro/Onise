"""The one standard record used for every country: a job, the evidence about its employer and ad, and the decision.

Every fact is either a value with where it came from (a verbatim quote from the ad, or a named public dataset),
or None, which means "not stated". Nothing is guessed.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field

# What a piece of evidence is. The brain turns these into a listing basis using the country's policy file.
EVIDENCE_KINDS = (
    "ad_offer",            # the ad offers sponsorship (quote)
    "ad_refusal",          # the ad refuses sponsorship (quote): always blocks the job
    "nurse_record",        # public records: the employer has sponsored nurses (e.g. US nurse green-card wage requests)
    "role_record",         # public records: the employer has sponsored this occupation
    "licence",             # on a government register of employers licensed to sponsor
    "employer_page",       # the employer's own web page says it sponsors (quote, link, date checked)
    "other_staff_record",  # public records: the employer has sponsored other, non-nurse staff
    "note",                # context shown to members, never a reason to list (e.g. "may be exempt from the H-1B lottery")
)


@dataclass(frozen=True)
class Evidence:
    kind: str
    summary: str             # one plain-English sentence for members and the owner
    source: str              # "ad", a dataset name ("US DOL prevailing wage FY2026"), or "employer website"
    quote: str = ""          # verbatim words, for ad and employer-page evidence
    url: str = ""
    count: int = 0           # how many filings or positions, for record evidence
    period: str = ""         # e.g. "past year", "2025Q3 to 2026Q2"
    checked: str = ""        # ISO date the source was read

    def __post_init__(self):
        if self.kind not in EVIDENCE_KINDS:
            raise ValueError(f"unknown evidence kind {self.kind!r}")

    @property
    def id(self) -> str:
        raw = "|".join((self.kind, self.source, self.quote, self.url, str(self.count), self.period))
        return hashlib.sha256(raw.encode()).hexdigest()[:12]


@dataclass(frozen=True)
class Fact:
    value: object
    source: str              # "ad", "employer website" or a dataset name
    quote: str = ""          # the words the value was read from, copied exactly
    url: str = ""            # the page the quote is on, when it isn't the ad
    checked: str = ""        # the day that page was read (YYYY-MM-DD)


@dataclass
class Job:
    id: str
    country: str             # "US", "UK", "CA", "AU"
    title: str
    employer: str
    url: str
    location: str = ""
    city: str = ""
    region: str = ""         # US state, UK nation/region, Canadian province, Australian state
    role: dict | None = None  # the matched role from roles.json, or None when the title isn't one of ours
    posted: str = ""         # ISO date, when the source gives one
    in_country: bool = True  # False when the location or title is abroad
    text: str = ""           # the saved ad text
    src: str = ""            # "employer" (their own job board) or "search" (a job-search site)
    facts: dict[str, Fact | None] = field(default_factory=dict)
    board: str = ""          # the national board the ad came from (NHS Jobs, Job Bank), when not the employer's own
    confirmed: str = ""      # ISO date the job was last seen open: on its board, in a search, or by opening its link
    first_seen: str = ""     # ISO date we first listed it (for ads that give no posted date)
    found: str = ""          # job-search ads: ISO date a search last returned it
    via: str = ""            # how it is confirmed: "board", "workday" (a full read each week) or "search"


@dataclass(frozen=True)
class Decision:
    listed: bool
    basis: str | None        # the basis id when listed
    label: str               # what members see, e.g. "Ad offers sponsorship"
    reason: str              # one plain-English sentence: why listed, or why not
    rule: str                # the id of the rule that decided
    evidence_ids: tuple = ()  # the evidence the decision rests on
    problems: tuple = ()     # evidence that was ignored, and why (e.g. a quote that isn't in the ad)
    policy_version: str = ""


def normalise(text: str) -> str:
    """Text as compared for quotes: Unicode-normalised, straight quotes and dashes, single spaces."""
    t = unicodedata.normalize("NFKC", text or "")
    t = t.translate({0x2018: "'", 0x2019: "'", 0x201C: '"', 0x201D: '"', 0x2013: "-", 0x2014: "-", 0xA0: " "})
    return re.sub(r"\s+", " ", t).strip()


def quote_is_in(quote: str, *texts: str) -> bool:
    """True when the quote appears word for word in one of the texts (after normalising spaces and punctuation)."""
    q = normalise(quote)
    return bool(q) and any(q in normalise(t) for t in texts)
