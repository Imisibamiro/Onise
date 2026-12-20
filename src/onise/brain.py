"""The brain: one set of rules that decides, for every country, whether a job is listed, and why.

It is pure: it reads a job, the evidence about it and the country's policy file, and returns a Decision.
It fetches nothing and changes nothing, so the same inputs always give the same answer, and every answer
names the rule that decided it and the evidence it rests on.

Rules, in order (the first that applies decides):
  not_our_role     the title isn't one of the roles we list
  outside_country  the job is abroad
  route_closed     the country has no visa route for this kind of role (policy "closed_families")
  too_old          a copy (open data, job-search site) is older than the policy allows (counted from when we first saw
                   it, if the ad has no date); an ad still up on the employer's own board has no age limit
  closed           the ad's own closing date has passed
  not_seen         not seen open recently enough: on its board, in a search, or by opening its link (policy "open_check")
  no_ad_text       we don't have the ad's text yet, so we can't check it doesn't refuse sponsorship: not listed yet
  no_safe_link     the link to the ad isn't https: not listed
  no_nurse_licence the title doesn't say nurse ("Case Manager") and the ad doesn't require a nurse licence
  ad_refuses       the ad says it won't sponsor (or that you must already have the right to work there): always blocks,
                   whatever the records say
  employer_refuses the employer's own page says it doesn't sponsor (owner-approved): blocks, unless the ad itself offers
                   sponsorship
  basis            the strongest usable evidence gives the basis (see BASES)
  no_basis         nothing usable: not listed
"""
from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

from onise.record import EVIDENCE_KINDS, Decision, Evidence, Job, quote_is_in

POLICY_DIR = Path(__file__).parent / "policy"

# The listing bases, strongest first. The same in every country; the policy file says which evidence counts for which.
BASES = (
    ("ad_offer", "Ad offers sponsorship"),
    ("sponsored_role", "Has sponsored nurses"),
    ("licensed", "Licensed to sponsor"),
    ("employer_says", "Employer says it sponsors"),
    ("visa_by_law", "Employer arranges the visa by law"),
    ("other_staff", "Sponsors other staff, no nurse record"),
)
NURSE_FAMILIES = ("Nursing", "Advanced nursing")
# An employer page only counts when it talks about visas or sponsorship, not just "we recruit overseas nurses"
VISA_WORDS = re.compile(r"\bvisas?\b|sponsor|\bH-?1B\b|green card|\bEB-?3\b|\b482\b|skills in demand|certificate of sponsorship|"
                        r"health and care worker|skilled worker|\bLMIA\b|work permit|immigration", re.I)


def load_policy(country: str) -> dict:
    return json.loads((POLICY_DIR / f"{country.lower()}.json").read_text())


def _no(rule, reason, policy, problems=()):
    return Decision(False, None, "", reason, rule, (), tuple(problems), policy["version"])


def _iso(s):
    return bool(s) and bool(re.match(r"\d{4}-\d{2}-\d{2}", s))


def not_seen(job: Job, policy: dict, today: date) -> str:
    """Why the job hasn't been seen open recently enough, or "" when it has. Boards are read every day, Workday
    boards in full once a week, and a job-search ad is kept for a while after the search last showed it, while its
    link still opens."""
    check = policy.get("open_check") or {}
    via = job.via or "board"
    if _iso(job.confirmed) and via in check:
        days = (today - date.fromisoformat(job.confirmed[:10])).days
        if days > check[via]:
            return f"Not seen open for {days} days (last seen {job.confirmed[:10]}; the limit is {check[via]})."
    if via == "search" and _iso(job.found) and "search_keep_days" in check:
        days = (today - date.fromisoformat(job.found[:10])).days
        if days > check["search_keep_days"]:
            return f"A job-search site last showed it {days} days ago (the limit is {check['search_keep_days']})."
    return ""


def _label(basis, job):
    if basis == "sponsored_role" and (job.role or {}).get("family") not in NURSE_FAMILIES:
        return "Has sponsored this kind of role"
    if basis == "other_staff" and (job.role or {}).get("family") != "Nursing":
        return "Sponsors other staff, not this role"   # the employer may have nurse filings; this job's role has none
    return dict(BASES)[basis]


def usable(ev: Evidence, job: Job, policy: dict, today: date):
    """(basis, None) when this evidence can support listing the job, else (None, why not) or (None, None) to ignore."""
    # a family with its own rule (Australian doctors: only the ad's own offer counts) replaces the country's list
    counts = policy.get("counts_as_by_family", {}).get((job.role or {}).get("family"), policy["counts_as"])
    basis = counts.get(ev.kind)
    if not basis:
        return None, None  # notes, and kinds this country doesn't use
    if ev.kind == "ad_offer" and not quote_is_in(ev.quote, job.title, job.text):
        return None, "the quoted words aren't in the ad"
    if ev.kind == "country_law" and not (ev.url and ev.quote and ev.checked):
        return None, "the law's words, link or date checked are missing"
    if ev.kind == "employer_page":
        if not ev.url or not VISA_WORDS.search(ev.quote or ""):
            return None, "the employer page doesn't mention visas or sponsorship"
        max_age = policy.get("employer_page_max_age_days", 45)
        if not ev.checked or (today - date.fromisoformat(ev.checked[:10])).days > max_age:
            return None, f"the employer page wasn't re-checked in the last {max_age} days"
    minimum = policy.get("min_count", {}).get(ev.kind)
    if minimum and ev.count < minimum:
        return None, f"{ev.count} filings is below the {minimum} this basis needs"
    if ev.kind == "other_staff_record" and (job.role or {}).get("family") not in policy.get("other_staff_families", []):
        return None, "filings for other staff don't count for this kind of role"
    return basis, None


def decide(job: Job, evidence: list[Evidence], policy: dict, today: date | None = None) -> Decision:
    today = today or date.today()
    if not job.role:
        return _no("not_our_role", "The job title isn't one of the roles we list.", policy)
    if not job.in_country or job.country != policy["country"]:
        return _no("outside_country", f"The job isn't in {policy['country_name']}.", policy)
    closed = policy.get("closed_families", {}).get(job.role.get("family"))
    if closed:
        return _no("route_closed", closed, policy)
    # the age limit is for copies (open data, job-search sites); an ad still up on the employer's own board, read again
    # every run, counts however old it is (not_seen below still drops it once it stops being seen open)
    aged = job.via in policy.get("max_age_via", ("board", "workday", "snapshot", "search"))
    if not aged:
        pass
    elif _iso(job.posted):
        if (today - date.fromisoformat(job.posted[:10])).days > policy["max_age_days"]:
            return _no("too_old", f"Posted more than {policy['max_age_days']} days ago.", policy)
    elif _iso(job.first_seen) and (today - date.fromisoformat(job.first_seen[:10])).days > policy["max_age_days"]:
        return _no("too_old", f"The ad gives no posted date and we first saw it more than {policy['max_age_days']} days ago.", policy)
    closes = (job.facts or {}).get("closes")
    if closes and closes.value < today.isoformat():
        return _no("closed", f'The ad says applications closed: "{closes.quote}".', policy)
    stale = not_seen(job, policy, today)
    if stale:
        return _no("not_seen", stale, policy)
    if not (job.text or "").strip():
        return _no("no_ad_text", "We don't have this ad's text yet, so we can't check what it says about sponsorship.", policy)
    if not job.url.startswith("https://"):
        return _no("no_safe_link", "The link to the ad isn't a secure (https) link.", policy)
    if job.role.get("needs_licence") and not (job.facts or {}).get("licence"):
        return _no("no_nurse_licence", "The job title doesn't say nurse and the ad doesn't require a nurse licence.", policy)
    refusal = next((e for e in evidence if e.kind == "ad_refusal"), None)
    if refusal:
        return Decision(False, None, "", f'The ad refuses sponsorship: "{refusal.quote}"', "ad_refuses", (refusal.id,), (),
                        policy["version"])

    refused = next((e for e in evidence if e.kind == "employer_refusal"), None)
    offered = any(e.kind == "ad_offer" and quote_is_in(e.quote, job.title, job.text) for e in evidence)
    if refused and not offered:
        return Decision(False, None, "", f'The employer says it doesn\'t sponsor: "{refused.quote}"', "employer_refuses",
                        (refused.id,), (), policy["version"])

    support, problems = {}, []
    for ev in evidence:
        basis, why = usable(ev, job, policy, today)
        if basis:
            support.setdefault(basis, []).append(ev)
        elif why:
            problems.append(f"{ev.id} ({ev.kind}): {why}")
    for basis, _ in BASES:
        if basis in support:
            # strongest first (nurse records before role records, bigger counts first); the input order never matters
            evs = sorted(support[basis], key=lambda e: (EVIDENCE_KINDS.index(e.kind), -e.count, e.id))
            return Decision(True, basis, _label(basis, job), evs[0].summary, "basis", tuple(e.id for e in evs), tuple(sorted(problems)),
                            policy["version"])
    return _no("no_basis", "No sponsorship evidence: the ad doesn't offer it and no usable public record, licence or "
                           "employer statement was found.", policy, sorted(problems))
