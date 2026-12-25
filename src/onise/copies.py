"""One listing per vacancy when an employer shows the same jobs on two of its own sites.

Many employers have a careers site ("careers.wellstar.org") and, behind it, the hiring system the ads come from
("wellstar.wd1.myworkdayjobs.com"); some groups show one job on several of their brands' sites (Bon Secours Mercy
Health). We read the careers site and the open job data brings the other one, so without this step each of those jobs
was listed twice (found 25 Dec 2026: about one US listing in ten). The two copies have different links and often
different numbers, so identity.posting_key can't see it.

Only postings of the same employer (same name) on different sites are ever compared, never two postings on one site:
an employer can have several vacancies with one title. Two postings are one vacancy when
  1. they share a requisition number (in the link, at the start of the title, or labelled in the ad: "Req Number:
     R-0264681"), and their titles and places agree; or
  2. they have the same title and place, and either the same ad (nearly all the same words, exactly the same figures)
     or, where the two sites show the same jobs, no different pay and ads alike.
     These are paired one to one, so three vacancies on one site and two on the other are three vacancies, not five.
"""
from __future__ import annotations

import re
import urllib.parse
from collections import defaultdict

from onise.identity import numbers as figures_in
from onise.identity import org_board, same_ad, text_words
from onise.record import Job
from onise.rules import find_pay

LABELLED = re.compile(r"\b(?:req(?:uisition)?|job|posting)\s*(?:number|id|no\.?|#)\s*[:#]?\s*[A-Z]{0,4}-?(\d{5,})\b", re.I)
TITLE_CODE = re.compile(r"^\s*[A-Z]{0,3}-?(\d{5,})\s*[-:]?\s*", re.I)
ALIKE = 0.75        # share of the shorter ad's words found in the other (rule 2; true pairs are nearly all over 0.85)
SAME_SITES = 0.3    # share of the smaller site's jobs also on the other site, before rule 2 is used at all
MIN_PAIRS = 3


RANDOM_ID = re.compile(r"[0-9a-f]{32}|[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.I)   # a page's own id, not a job number


def link_numbers(job: Job) -> set:
    path = RANDOM_ID.sub("", urllib.parse.unquote(urllib.parse.urlsplit(job.url).path))
    return {n.lstrip("0") for n in re.findall(r"\d{5,}", path)}


def stated_numbers(job: Job) -> set:
    """Every number that can name this posting: in its link, at the start of its title, or labelled in the ad."""
    code = TITLE_CODE.match(job.title or "")
    return link_numbers(job) | ({code.group(1).lstrip("0")} if code else set()) | \
        {n.lstrip("0") for n in LABELLED.findall(job.text or "")}


def plain_title(title: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", TITLE_CODE.sub("", title or "").lower()))


def _titles_agree(a: Job, b: Job) -> bool:
    wa, wb = set(plain_title(a.title).split()), set(plain_title(b.title).split())
    return bool(wa and wb) and len(wa & wb) / min(len(wa), len(wb)) >= 0.5


def _agree(x: str, y: str) -> bool:
    x, y = (x or "").strip().lower(), (y or "").strip().lower()
    return not x or not y or x == y


def _shared_words(wa: set, wb: set) -> float:
    return len(wa & wb) / (min(len(wa), len(wb)) or 1)


def _by_number(a_jobs: list[Job], b_jobs: list[Job], numbers) -> list[tuple[Job, Job]]:
    """Rule 1: pairs that share a requisition number, their titles and places agreeing. One to one.
    numbers(job) -> (the numbers in its link, every number it states)."""
    named = defaultdict(list)
    for a in a_jobs:
        in_link, stated = numbers(a)
        for n in stated:
            named[n].append((a, n in in_link))
    pairs, used = [], set()
    for b in b_jobs:
        in_link, stated = numbers(b)
        # one of the two links must carry the number, so a number merely quoted in both ads never joins them
        hits = {a.id: a for n in stated for a, linked in named.get(n, ())
                if a.id not in used and (linked or n in in_link) and _titles_agree(a, b) and _agree(a.region, b.region)}
        if hits:
            a = max(hits.values(), key=lambda a: (plain_title(a.title) == plain_title(b.title),
                                                  bool(a.city) and _agree(a.city, b.city), a.id))
            used.add(a.id)
            pairs.append((a, b))
    return pairs


def _by_ad(a_jobs: list[Job], b_jobs: list[Job], words, figures, pay, numbers=None) -> list[tuple[Job, Job]]:
    """Rule 2: pairs with the same title and place, no different pay, and ads alike. One to one, the ads with exactly the
    same figures first, then the most alike.
    numbers: given when the two sites use the same requisition numbers; two postings that each state one, and not the
    same one, are then two vacancies."""
    titles = defaultdict(list)
    for a in a_jobs:
        titles[plain_title(a.title)].append(a)
    options = []
    for b in b_jobs:
        for a in titles.get(plain_title(b.title), ()):
            if not (_agree(a.region, b.region) and _agree(a.city, b.city) and _agree(pay(a), pay(b))):
                continue
            if numbers and numbers(a)[1] and numbers(b)[1]:
                continue
            alike = _shared_words(words(a), words(b))
            if alike >= ALIKE:
                options.append((figures(a) == figures(b), bool(a.city and b.city), alike, a.id, b.id, a, b))
    pairs, used = [], set()
    for *_, a, b in sorted(options, key=lambda o: o[:5], reverse=True):
        if a.id not in used and b.id not in used:
            used |= {a.id, b.id}
            pairs.append((a, b))
    return pairs


def _best(copies: list[Job], decisions: dict, rank, pay) -> Job:
    """The copy to show: one whose ad refuses sponsorship (so the vacancy is refused, whatever the other copy leaves
    out), then one that can be listed (the other may be too old, or have no ad text yet), then one whose ad offers
    sponsorship, then one that says where the job is and what it pays, then the usual order."""
    def worth(j):
        d = decisions[j.id]
        return (d.rule not in ("ad_refuses", "employer_refuses"), not d.listed, d.basis != "ad_offer", not j.region, not pay(j),
                rank(j), not j.city, j.id)
    return min(copies, key=worth)


def one_per_vacancy(results: list[tuple], rank) -> tuple[list[tuple], list[tuple[Job, Job, str]]]:
    """(results with each vacancy once, [(dropped, shown instead, why)]). results: (job, evidence, decision) for every job
    read, listed or not; `rank` orders copies as gate.rank does."""
    jobs, decisions = [r[0] for r in results], {r[0].id: r[2] for r in results}
    by_employer = defaultdict(lambda: defaultdict(list))
    for j in jobs:
        if j.src == "employer" and j.employer and j.url:
            by_employer[j.employer.lower().strip()][org_board(j.url)].append(j)
    words_of, figures_of, pay_of, numbers_of = {}, {}, {}, {}

    def figures(j):
        if j.id not in figures_of:
            figures_of[j.id] = figures_in(j.text)
        return figures_of[j.id]

    def numbers(j):
        if j.id not in numbers_of:
            numbers_of[j.id] = (link_numbers(j), stated_numbers(j))
        return numbers_of[j.id]

    def words(j):
        if j.id not in words_of:
            words_of[j.id] = text_words(j.text)
        return words_of[j.id]

    def pay(j):
        if j.id not in pay_of:
            pay_of[j.id] = find_pay(j.text, j.title)[0]
        return pay_of[j.id]

    gone, dropped = set(), []
    for sites in by_employer.values():
        if len(sites) < 2:
            continue
        order = sorted(sites, key=lambda s: (-len(sites[s]), s))
        groups = [[j] for j in sites[order[0]]]   # each vacancy with its copies, one per site
        why = {}
        for site in order[1:]:
            heads = {g[0].id: g for g in groups}
            new = sites[site]
            pairs = [(a, b, "the same requisition on the employer's other site")
                     for a, b in _by_number([g[0] for g in groups], new, numbers)]
            taken = {j.id for a, b, _ in pairs for j in (a, b)}
            left_a, left_b = [g[0] for g in groups if g[0].id not in taken], [j for j in new if j.id not in taken]
            enough = max(MIN_PAIRS, SAME_SITES * min(len(new), len(groups)))
            alike = _by_ad(left_a, left_b, words, figures, pay, numbers if len(pairs) >= enough else None)
            if len(pairs) + len(alike) < enough:
                alike = [(a, b) for a, b in alike if same_ad(a.text, b.text)]
            if alike:
                pairs += [(a, b, "the same ad on the employer's other site") for a, b in alike]
            joined = set()
            for a, b, reason in pairs:
                heads[a.id].append(b)
                why[a.id], why[b.id] = why.get(a.id, reason), reason
                joined.add(b.id)
            groups += [[j] for j in new if j.id not in joined]
        for g in groups:
            if len(g) < 2:
                continue
            shown = _best(g, decisions, rank, pay)
            for other in sorted((j for j in g if j is not shown), key=rank):
                if not shown.region and other.region:
                    shown.region, shown.city, shown.location = other.region, other.city, other.location
                elif not shown.city and other.city and shown.region == other.region:
                    shown.city = other.city
                gone.add(other.id)
                dropped.append((other, shown, why[other.id]))
    return [r for r in results if r[0].id not in gone], dropped
