"""The gate: the last check before anything is published, the same for every country.

It re-checks the finished run independently of the brain, so a bug there can't publish bad data:
  Rules that must always hold (any break blocks the run):
    - no listed job whose ad refuses sponsorship (the ad is re-read here, not taken from the brain)
    - every quote from an ad (sponsorship and facts such as contacts) is in that ad, word for word
    - every listed job has a basis and evidence, and a link that starts with https://
    - no two listed jobs share an id or a link, and no job-search copy of a job already listed
    - no listed job past the closing date its ad states, and every closing-date quote says that date
    - no listed job that hasn't been seen open within the policy's limits (policy "open_check")
  Run checks against the last published run (a big change blocks unless accepted by hand):
    - the number of listed jobs can't fall by more than max_drop
    - the share of each basis can't move by more than max_shift
    - a source that returned jobs last time can't return none (reported, never silently treated as "no jobs");
      a small source (under min(small_source_jobs, small_source_share of last run's listed jobs)) is noted in
      stats["small_sources_gone"] instead of blocking, so one small employer can't hold back a whole country
    - at most max_unseen_share of listed jobs from boards read in full every day last seen open over 2 days ago
      (Workday boards are read in full about weekly, and job-search ads have their own limit)
If the gate fails, nothing is published and the site keeps the last good data.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date

from onise import doctors
from onise.brain import not_seen
from onise.facts import closing
from onise.identity import org_board, posting_key, same_ad
from onise.record import Decision, Evidence, Job, quote_is_in
from onise.sponsorship import read_sponsorship

DEFAULTS = {"max_drop": 0.25, "max_shift": 0.10, "max_unseen_share": 0.15,
            "small_source_jobs": 500, "small_source_share": 0.05}
UNSEEN_DAYS = 2


@dataclass
class GateResult:
    passed: bool
    problems: list = field(default_factory=list)   # rules that must always hold: (rule, job id, detail)
    warnings: list = field(default_factory=list)   # run checks that failed (block unless accepted)
    stats: dict = field(default_factory=dict)


def place_key(job: Job) -> tuple:
    return (job.employer.lower().strip(), " ".join(job.title.lower().split()), (job.city or job.location).lower().strip())


def rank(job: Job) -> int:
    """Which copy of a job is shown: the employer's own board read by us, then the open job data (the employer's own
    posting, read by Stapply), then a job-search site."""
    return 0 if job.src == "employer" and job.via != "snapshot" else 1 if job.src == "employer" else 2


def dedupe(jobs: list[Job]) -> tuple[list[Job], list[tuple[Job, Job, str]]]:
    """Remove copies, not vacancies. An employer's board can post several jobs with the same title in the same city
    (different units or shifts): those are all kept. Dropped, with the reason (the owner's duplicates table):
      - the same posting under another link or from another source: the same hiring system and posting number
        (identity.posting_key), so a Workday job found on the board and in the open job data is one job
      - a job-search copy when the employer's own posting has the same employer, title and place
      - an open-job-data copy of a job we read on the same board under a different number: same employer,
        title and place, and the same ad (nearly all the same words and exactly the same figures); one copy for each job
        read, so five vacancies in the copy and three on the board are still five
    (The second copy of a vacancy an employer shows on two of its own sites goes once both are judged: one_per_vacancy.)
    Returns (kept, [(dropped, kept instead, why)])."""
    by_key, by_place, copied, kept, dropped = {}, {}, set(), [], []
    # the best copy first, one we have the ad for; an employer's copy without its ad yet never takes the place of
    # another employer's-site copy of the same posting that has it (it couldn't be listed, so the job would be lost)
    keys = {id(j): posting_key(j.url) for j in jobs}
    readable = {keys[id(j)] for j in jobs if j.src == "employer" and (j.text or "").strip()}

    def order(j):
        empty = not (j.text or "").strip()
        return (empty and keys[id(j)] in readable, rank(j), empty)
    for j in sorted(jobs, key=order):
        k = keys[id(j)]
        if k in by_key:
            dropped.append((j, by_key[k], "same posting number" if not k.startswith("link:") else "same link"))
            continue
        place = place_key(j)
        twins = by_place.get(place, [])
        if twins and j.src != "employer":
            dropped.append((j, twins[0], "job-search copy of the employer's posting"))
            continue
        twin = next((t for t in twins if t.via != "snapshot" and t.id not in copied and org_board(t.url) == org_board(j.url)
                     and same_ad(j.text, t.text)), None) if j.via == "snapshot" else None
        if twin is not None:
            copied.add(twin.id)
            dropped.append((j, twin, "the same ad in the open job data"))
            continue
        by_key[k] = j
        by_place.setdefault(place, []).append(j)
        kept.append(j)
    return kept, dropped


def _words(text: str) -> str:
    return " ".join(re.sub(r"\W+", " ", (text or "").lower()).split())


def group_repeats(results: list[tuple[Job, list[Evidence], Decision]]) -> tuple[list, dict]:
    """The same ad posted more than once: same employer, title and place, and the ad's text word for word (numbers
    included, so a different pay, shift or closing date is never merged); only the link differs. Each is a real
    opening, so none is dropped: they are listed once, the newest posting shown, with the others as more openings.
    Only listed jobs are grouped. Returns (results without the repeats, {shown job id: [repeat jobs]})."""
    groups = {}
    for r in results:
        if r[2].listed and r[0].text.strip():
            groups.setdefault(place_key(r[0]) + (_words(r[0].text),), []).append(r)
    more, repeat_ids = {}, set()
    for rs in groups.values():
        if len(rs) < 2:
            continue
        rs.sort(key=lambda r: (r[0].posted or "", r[0].id), reverse=True)
        more[rs[0][0].id] = [r[0] for r in rs[1:]]
        repeat_ids.update(r[0].id for r in rs[1:])
    return [r for r in results if r[0].id not in repeat_ids], more


def invariant_problems(results: list[tuple[Job, list[Evidence], Decision]], policy: dict | None = None,
                       today: date | None = None) -> list[tuple[str, str, str]]:
    today = today or date.today()
    problems, ids, urls = [], set(), set()
    # places of the employers' own listed postings first, so the check doesn't depend on order
    places = {place_key(j) for j, _, d in results if d.listed and j.src == "employer"}
    search_places = set()
    for job, evidence, d in results:
        if not d.listed:
            continue
        stance, said = read_sponsorship(job.text, job.title, job.country, doctor=doctors.is_doctor(job.role))
        if stance == "refuses":
            problems.append(("ad refuses sponsorship", job.id, said))
        for e in evidence:
            if (e.kind == "ad_offer_tn" or e.kind in ("ad_offer", "ad_refusal") and e.id in d.evidence_ids) \
                    and not quote_is_in(e.quote, job.title, job.text):
                problems.append(("quote not in the ad", job.id, e.quote))
        for name, f in (job.facts or {}).items():
            if f and f.source == "ad" and not quote_is_in(f.quote, job.title, job.text):   # the title is part of the ad
                problems.append(("fact quote not in the ad", job.id, name))
        closes = (job.facts or {}).get("closes")
        if closes:
            if closes.value < today.isoformat():
                problems.append(("listed after its closing date", job.id, closes.value))
            said = closing(closes.quote)
            if not said or said.value != closes.value:
                problems.append(("closing date quote doesn't say that date", job.id, closes.value))
        if policy and (why := not_seen(job, policy, today)):
            problems.append(("listed though not seen open recently", job.id, why))
        if (job.role or {}).get("needs_licence") and not (job.facts or {}).get("licence"):
            problems.append(("title doesn't say nurse and no nurse licence quote", job.id, job.title))
        if not d.basis or not d.evidence_ids:
            problems.append(("listed without a basis or evidence", job.id, d.rule))
        if not job.url.startswith("https://"):
            problems.append(("link is not https", job.id, job.url))
        for seen, key, rule in ((ids, job.id, "duplicate id"), (urls, job.url, "duplicate link")):
            if key in seen:
                problems.append((rule, job.id, str(key)))
            seen.add(key)
        if job.src != "employer":
            k = place_key(job)
            if k in places or k in search_places:
                problems.append(("job-search copy of a job already listed", job.id, str(k)))
            search_places.add(k)
    return problems


def check(results: list[tuple[Job, list[Evidence], Decision]], previous: dict | None = None,
          source_counts: dict | None = None, limits: dict | None = None, accept: bool = False,
          policy: dict | None = None, today: date | None = None) -> GateResult:
    """previous: the last published run's stats ({"listed": n, "by_basis": {...}, "sources": {...}}), or None the first time.
    source_counts: postings each source returned this run."""
    lim = {**DEFAULTS, **(limits or {})}
    listed = [d for _, _, d in results if d.listed]
    by_basis = Counter(d.basis for d in listed)
    stats = {"jobs_seen": len(results), "listed": len(listed), "by_basis": dict(by_basis),
             "not_listed": dict(Counter(d.rule for _, _, d in results if not d.listed)), "sources": dict(source_counts or {})}
    today = today or date.today()
    problems = invariant_problems(results, policy, today)
    warnings = []
    daily = [j for j, _, d in results if d.listed and (j.via or "board") == "board"]
    unseen = sum(1 for j in daily if re.match(r"\d{4}-\d{2}-\d{2}", j.confirmed or "")
                 and (today - date.fromisoformat(j.confirmed[:10])).days > UNSEEN_DAYS)
    stats["last_seen_over_2_days_ago"] = unseen
    if daily and unseen / len(daily) > lim["max_unseen_share"]:
        warnings.append(f"{unseen / len(daily):.0%} of listed jobs were last seen open over {UNSEEN_DAYS} days ago "
                        f"(limit {lim['max_unseen_share']:.0%})")
    if previous and previous.get("listed"):
        before, now = previous["listed"], len(listed)
        if now < (1 - lim["max_drop"]) * before:
            warnings.append(f"listed jobs fell from {before:,} to {now:,} (limit {lim['max_drop']:.0%})")
        for basis in set(by_basis) | set(previous.get("by_basis", {})):
            shift = by_basis.get(basis, 0) / max(now, 1) - previous.get("by_basis", {}).get(basis, 0) / before
            if abs(shift) > lim["max_shift"]:
                warnings.append(f"the share of '{basis}' moved {shift:+.0%} (limit {lim['max_shift']:.0%})")
        kept_from = {}   # source -> the latest day one of its jobs was seen open (jobs carried forward included)
        for j, _, _ in results:
            src = j.board or j.employer
            if re.match(r"\d{4}-\d{2}-\d{2}", j.confirmed or ""):
                kept_from[src] = max(kept_from.get(src, ""), j.confirmed[:10])
        for src, n in (previous.get("sources") or {}).items():
            if n and source_counts is not None and source_counts.get(src, 0) == 0:
                seen = kept_from.get(src, "")
                if seen and (today - date.fromisoformat(seen)).days <= UNSEEN_DAYS:
                    # it failed today, but its jobs from a read in the last few days were carried forward: noted, not
                    # blocked; once its last good read is older than that, it blocks again
                    stats.setdefault("failed_sources_kept", {})[src] = seen
                elif n < min(lim["small_source_jobs"], lim["small_source_share"] * before):
                    # a small employer went to zero (owner, 2026-12-18: Accredo's 49 jobs held back the whole US
                    # list): noted, not blocked; the max_drop check still catches many small sources failing at once
                    stats.setdefault("small_sources_gone", {})[src] = n
                else:
                    warnings.append(f"source {src} returned no jobs (it returned {n:,} last time)")
    passed = not problems and (accept or not warnings)
    return GateResult(passed, problems, warnings, stats)
