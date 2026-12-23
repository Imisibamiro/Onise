"""Sorting the ads into yes / likely / maybe / no, taking out repeats and closed jobs, and writing the files.

Everything here is a plain function of its inputs (no network, no files except write()), so each rule has a test.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from onise.common import STATES, norm_name
from onise.general import adtext, words
from onise.general.employers import Employer
from onise.general.match import HEALTH, Proof, health_title, shown_field
from onise.general.titles import norm_title

GROUPS = ("yes", "likely", "maybe", "no")
SHOWN = ("yes", "likely")
HOURLY_OFFER = 0.7      # an ad that offers sponsorship is dropped as hourly work only when the title model is this sure
PROOF_WORDS = {
    "title": "The employer had {n} certified sponsorship filings under this same job title",
    "occupation": "The employer had {n} certified sponsorship filings for this occupation",
    "estimated": "The employer had {n} certified sponsorship filings for this type of job (type estimated from the title)",
}


@dataclass
class Ad:
    url: str
    title: str
    employer: str
    location: str = ""
    system: str = ""        # the hiring system the ad is on
    posted: str = ""        # "" when the ad gives no date
    seen: str = ""          # the day the job data last saw it open
    closes: str = ""
    row: int = 0


@dataclass
class Sorted:
    group: str = ""         # one of GROUPS, "health", or "" when the ad is left out
    why: str = ""
    words: str = ""         # the ad's own words behind it


def job_id(url: str) -> str:
    return hashlib.sha256(url.encode()).hexdigest()[:16]


def too_old(ad: Ad, today: str, max_age_days: int, first_seen: str = "") -> bool:
    """By its posting date, or for an ad without one, by the day this run first saw it."""
    oldest = (date.fromisoformat(today) - timedelta(days=max_age_days)).isoformat()
    return bool((ad.posted or first_seen) and (ad.posted or first_seen) < oldest)


def opened(ad: Ad, check: dict | None, today: str, policy: dict) -> tuple[str, dict]:
    """Is it still open? ("" or why it is left out, {"by", "on"}: who saw it open last, and when)

    A dated ad in today's job data counts as open. One without a date may be old, so it needs our own look at the
    employer's site, or it is shown as "not opened by us"."""
    if ad.closes and ad.closes < today:
        return "closing date passed", {}
    fresh = check and check["on"] >= (date.fromisoformat(today) - timedelta(days=policy["open_check_days"])).isoformat()
    if fresh and check["result"] == "closed":
        return "closed on the employer's site", {}
    if fresh and check["result"] == "open":
        return "", {"by": "us", "on": check["on"]}
    if not ad.posted and ad.system in policy["undated_systems_left_out"]:
        return "no date and no proof it is open", {}
    return "", {"by": "job data", "on": ad.seen}


def paused(employer: str, policy: dict) -> str:
    """The state whose pause on new H-1B filings covers this employer ("" for none)."""
    if not words.PAUSED.search(employer) or words.NOT_PAUSED.search(employer):
        return ""
    state = "Florida" if re.search("florida", employer, re.I) else "Texas"
    return state if state in policy["paused"] else ""


def sort_ad(ad: Ad, e: Employer, proof: Proof, reading: adtext.Reading | None, policy: dict, doubt: str = "") -> Sorted:
    """The group for one ad. `reading` is None when its text was not read (no proof and no sponsorship wording);
    `doubt` is why the filings may be another company's (Employers.doubt)."""
    offer = reading.offer if reading else ""
    if not proof.care and (proof.why_not == "health" or shown_field(proof) == "health"
                           or (offer and (health_title(ad.title) or proof.health > HEALTH))):
        return Sorted("health", "health job")
    if adtext.abroad(ad.location):
        return Sorted(why="outside the US")
    if e.staffing:
        return Sorted(why="staffing or outsourcing firm")
    if reading and reading.no:
        return Sorted("no", reading.no, reading.quote)
    if reading and reading.leave:
        return Sorted(why=reading.leave)
    if offer:
        if proof.hourly > HOURLY_OFFER and not proof.kind and not proof.care:
            return Sorted(why="hourly work")
        return Sorted("yes", "the ad offers sponsorship", offer)
    if proof.why_not in ("blocked", "hourly"):
        return Sorted(why="temporary, part-time or intern" if proof.why_not == "blocked" else "hourly work")
    if not e.total:
        return Sorted(why="employer has no filings")
    if doubt:
        return Sorted(why=doubt)
    if not proof.kind:
        return Sorted("maybe", "no filings for this type of job" if proof.why_not == "no proof" else proof.why_not)
    if (words.UPKEEP_FIRM.search(ad.employer) and words.UPKEEP_THERE.search(ad.title)) or (
            proof.kind == "estimated" and words.UPKEEP.search(ad.title)):
        return Sorted("maybe", "looking after a building, not the engineering in the filings")
    if paused(ad.employer, policy):
        return Sorted("maybe", f"{paused(ad.employer, policy)} has paused new H-1B hiring at public universities and agencies")
    if not reading:
        return Sorted("maybe", "ad text could not be read")
    return Sorted("likely", "the employer's filings")


def note(reading: adtext.Reading | None, one_line: str = "") -> str:
    """A caution to print with the job, in plain words ("" for none)."""
    if reading and any(re.search("citizens of designated countries", s, re.I) for s in reading.wording):
        return "Not open to citizens of, or people born in, some countries (NASA rule); check the ad"
    if re.search(r"does not include sponsorship of a new consular H-1B|will not cover the \$100,000", one_line):
        return "The employer will not pay the $100,000 H-1B fee (mainly affects people outside the US)"
    return ""


def shown_row(cc: str, ad: Ad, e: Employer, name: str, proof: Proof, s: Sorted, open_: dict, first_seen: str,
              caution: str, policy: dict) -> dict:
    """One job as the site gets it: the facts, the proof behind it, and who last saw it open."""
    evidence = {"kind": "ad", "words": s.words, "source": "the job ad"} if s.group == "yes" else {
        "kind": proof.kind, "words": PROOF_WORDS[proof.kind].format(n=proof.count), "filings": proof.count,
        "occupation": proof.occupation, "source": "US Department of Labor", "period": policy["period"]}
    if s.group == "likely" and e.how != "exact":
        evidence["filed_as"] = [k.title() for k in e.filers(proof.kind, proof.occupation, norm_title(ad.title)) or e.filed_as[:3]]
    return {"id": job_id(ad.url), "country": cc, "for": "general", "sponsorship": s.group,
            "job": re.sub(r"\s+", " ", ad.title).strip(), "employer": name, "location": ad.location,
            "field": shown_field(proof), "posted": ad.posted, "first_seen": first_seen, "open": open_,
            "evidence": evidence, "note": caution, "url": ad.url}


def quiet_row(ad: Ad, name: str, s: Sorted, e: Employer | None = None) -> dict:
    """One job in a group that is not shown: enough to see why, nothing more."""
    r = {"id": job_id(ad.url), "job": ad.title, "employer": name, "location": ad.location, "posted": ad.posted,
         "why": s.why, "url": ad.url}
    if s.words:
        r["words"] = s.words
    if e is not None and s.group == "maybe":
        r["filings"] = e.total
    return r


_ENDINGS = re.compile(r"\b(corporation|technology|technologies|scientific|incorporated|company|group|usa|us|global services|"
                      r"holdings?|international|the|inc p)\b", re.I)


def _place(location: str) -> str:
    """The first place in a location, so that "Austin, Texas, United States" and "Austin, TX" are the same."""
    s = re.split(r"[|;\r\n]", location or "")[0].lower()
    s = re.sub(r"united states of america|united states|usa", " ", s)
    for code, name in STATES.items():
        s = re.sub(r",\s*" + name.lower() + r"\b", ", " + code.lower(), s)
    return " ".join(sorted(set(re.findall(r"[a-z0-9]+", s)) - {"us", "remote", "site", "main"}))


def _firm(name: str) -> str:
    return re.sub(r"\W+", " ", _ENDINGS.sub(" ", norm_name(name) or name)).strip().upper() or name.upper()


def same_job(name: str, title: str, location: str) -> tuple[str, str, str]:
    """Two ads with the same key are one job on two boards."""
    return _firm(name), re.sub(r"\W+", " ", title.lower()).strip(), _place(location)


def without_repeats(rows: list[dict], refused: list[dict] = ()) -> tuple[list[dict], int, int]:
    """(jobs, repeats taken out, taken out because the same job refuses sponsorship on another board).

    An offer stays before a filing, then the newest. The same title at the same employer under two of its names is one
    job; under the same name, a different place is a different job."""
    says_no = {same_job(r["employer"], r["job"], r["location"]) for r in refused}
    rows = sorted(rows, key=lambda r: (r["sponsorship"] != "yes", -int((r["posted"] or "0").replace("-", "")), r["url"]))
    seen, urls, names, out, repeats, no = set(), set(), {}, [], 0, 0
    for r in rows:
        k = same_job(r["employer"], r["job"], r["location"])
        raw = r.pop("_raw", r["employer"])
        if k in says_no and r["sponsorship"] != "yes":
            no += 1
            continue
        other_name = names.get(k[:2])
        if r["url"] in urls or k in seen or (other_name and raw not in other_name):
            repeats += 1
            continue
        names.setdefault(k[:2], set()).add(raw)
        urls.add(r["url"])
        seen.add(k)
        out.append(r)
    return out, repeats, no


_TAIL = {"GROUP", "UK", "USA", "US", "CANADA", "IRELAND", "GLOBAL", "INTERNATIONAL", "HOLDINGS", "S", "P", "A", "B", "V", "GMBH", "PLC", "PBC"}
_NOT_A_CITY = {w.lower() for s in STATES.values() for w in s.split()} - {"york"} | set(
    "united states kingdom canada ireland england scotland wales netherlands remote hybrid office greater area county region city".split())


def _plain(s: str) -> str:
    return unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()


def _name_words(name: str) -> tuple[str, ...]:
    w = norm_name(_plain(name)).split()
    while len(w) > 1 and w[-1] in _TAIL:
        w.pop()
    return tuple(w)


def one_name_each(rows: list[dict]) -> tuple[list[dict], int]:
    """The same job from two boards under a short and a long form of the employer's name (Monzo, Monzo Bank) is shown
    once: same title, a city in common, and one name begins with the other. The first of the two stays."""
    kept, out = defaultdict(list), []
    for r in rows:
        firm, title = _name_words(r["employer"]), re.sub(r"\W+", " ", _plain(r["job"]).lower()).strip()
        cities = {w for w in re.findall(r"[a-z]{4,}", _plain(r["location"]).lower())} - _NOT_A_CITY
        others = kept[(firm[:1], title)]
        if any(r["employer"] != e and cities & c and (firm[:len(f)] == f or f[:len(firm)] == firm) for f, c, e in others):
            continue
        others.append((firm, cities, r["employer"]))
        out.append(r)
    return out, len(rows) - len(out)


def fell(before: int, now: int, most: float = 0.25) -> bool:
    """True when the list shrank so much since the last run that something is probably broken."""
    return before > 0 and now < before * (1 - most)


def write(folder: Path, groups: dict[str, list[dict]], summary: dict) -> None:
    """folder/<group>.json.gz and summary.json. Every file is written beside the old one first, then swapped in, so a
    run that stops half way leaves yesterday's files."""
    folder.mkdir(parents=True, exist_ok=True)
    done = []
    for name, rows in groups.items():
        tmp = folder / f"{name}.json.gz.part"
        with gzip.open(tmp, "wt", encoding="utf-8") as f:
            json.dump(rows, f, ensure_ascii=False, separators=(",", ":"))
        done.append((tmp, folder / f"{name}.json.gz"))
    tmp = folder / "summary.json.part"
    tmp.write_text(json.dumps(summary, indent=1, ensure_ascii=False) + "\n")
    for a, b in done + [(tmp, folder / "summary.json")]:
        a.rename(b)


def read_group(folder: Path, name: str) -> list[dict]:
    try:
        with gzip.open(folder / f"{name}.json.gz", "rt", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return []
