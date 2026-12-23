"""The proof for one ad: does its employer have enough filings for this type of job?

Strongest first:
  title        3+ certified filings under this same job title
  occupation   3+ certified filings for the occupation this title means
  estimated    3+ certified filings for the occupations this title probably is (the title model, at least 80% sure)
"""
from __future__ import annotations

from dataclasses import dataclass

from onise.general import care, words
from onise.general.employers import Employer
from onise.general.filings import ENOUGH, Filings
from onise.general.model import Guess
from onise.general.titles import field, norm_title

SURE = 0.8
HEALTH, HOURLY = 0.3, 0.3     # the title model's chance above which a title is a health job, or hourly work
POSTDOC, PROFESSOR = "19-1099", "25-1099"


@dataclass
class Proof:
    kind: str = ""        # title, occupation, estimated, or "" for none
    count: int = 0        # certified filings behind it
    occupation: str = ""  # US occupation code
    support: float = 0.0
    why_not: str = ""     # why there is no proof, or the title can't be one: health, blocked, hourly, no proof
    guess: str = ""       # the title model's best guess at the occupation, and its chance of a health job or hourly work
    health: float = 0.0
    hourly: float = 0.0
    care: str = ""        # dental or therapy: the two health jobs this list takes


def health_title(title: str) -> bool:
    return bool(care.nursing(title) or (words.HEALTH.search(title) and (words.CARE.search(title) or not words.LAB_OR_DATA.search(title)))
                or words.VET.search(title) or words.BEHAVIOUR.search(title) or words.MEDICAL_TEACHING.search(title))


def too_general(title: str) -> bool:
    return norm_title(title) in words.GENERAL_TITLES or norm_title(title) in words.GENERAL_TITLES_MORE


def academic(title: str, e: Employer) -> tuple[int, str]:
    """Universities add the subject to the title ("Assistant Professor of Chemistry"): the longest-proven filed title
    the ad's title holds whole, or the employer's postdoc filings for a postdoc. (count, filed title)"""
    postdoc = bool(words.POSTDOC.search(title))
    if not words.ACADEMIC.search(e.name) or not words.ACADEMIC_TITLE.search(title):
        return 0, ""
    if words.ACADEMIC_NOT.search(title) and not (postdoc and "fellowship" not in title.lower() and "student" not in title.lower()):
        return 0, ""
    t = f" {norm_title(title)} "
    best = max(((n, own) for own, n in e.titles.items()
                if f" {own} " in t and " " in own and words.ACADEMIC_TITLE.search(own)
                and not any(w in own for w in ("clinical", "physician", "visiting"))), default=(0, ""))
    if postdoc:
        filed = sum(n for own, n in e.titles.items() if words.POSTDOC.search(own))
        if filed >= ENOUGH:
            best = max(best, (filed, "postdoc"))
    return best if best[0] >= ENOUGH else (0, "")


def prove(title: str, e: Employer, filings: Filings, guess: Guess) -> Proof:
    p = _prove(title, e, filings, guess)
    p.guess, p.health, p.hourly = guess.code, guess.health, guess.hourly
    return p


def care_proof(title: str, e: Employer, filings: Filings) -> Proof:
    """A dentist's or therapist's title names its occupation, so the filings for that one are the proof. The title model
    isn't asked: it was taught that every health job stays out."""
    kind, codes = care.look(title)
    if care.cover(title):
        return Proof(why_not="blocked", occupation=codes[0], care=kind)
    if kind in e.not_for:
        return Proof(why_not="no proof", occupation=codes[0], care=kind)
    code = max(codes, key=lambda c: e.occupations.get(c, 0))
    if e.occupations.get(code, 0) >= ENOUGH:
        return Proof("occupation", e.occupations[code], code, care=kind)
    t = norm_title(title)
    if e.titles.get(t, 0) >= ENOUGH and filings.usual.get(t, ("", ""))[1] in codes:
        return Proof("title", e.titles[t], codes[0], care=kind)
    return Proof(why_not="no proof", occupation=codes[0], care=kind)


def _prove(title: str, e: Employer, filings: Filings, guess: Guess) -> Proof:
    if care.kind(title):
        return care_proof(title, e, filings)
    if health_title(title):
        return Proof(why_not="health")
    if words.BLOCKED.search(title):
        return Proof(why_not="blocked")
    t = norm_title(title)
    code = filings.code.get(t, "")
    usual_field, usual_code = filings.usual.get(t, ("", ""))
    if usual_field == "health":
        return Proof(why_not="health")
    support = guess.support(e.proven)
    same_job, same_title = e.occupations.get(code, 0) if code else 0, e.titles.get(t, 0)
    if usual_field and same_job >= ENOUGH:
        return Proof("occupation", same_job, code, support)
    if same_title >= ENOUGH and usual_field:
        # "Manager" is too many jobs for its own filings to prove anything: the full title must point to one the
        # employer sponsors
        if not too_general(title) or (support >= SURE and guess.hourly < HOURLY):
            return Proof("title", same_title, code or usual_code, support)
        return Proof(occupation=guess.code, support=support, why_not="title too general")
    n, own = academic(title, e)
    if guess.health > HEALTH and not n:
        return Proof(why_not="health")
    if guess.hourly > HOURLY and not n:
        return Proof(why_not="hourly", occupation=guess.code)
    if support >= SURE:
        if words.MODEL_WRONG.search(title) or ("scheduler" in title.lower() and guess.code[:2] == "17"):
            return Proof(occupation=guess.code, support=support, why_not="title the model gets wrong")
        # the number shown is for one occupation, the likeliest the employer has filed for; never several added up
        likeliest = max((c for c in e.proven if c in guess._top and field(c) != "health"), key=lambda c: guess._top[c], default=guess.code)
        return Proof("estimated", e.proven.get(likeliest, 0) or e.occupations.get(likeliest, 0), likeliest, support)
    if n:
        teaching = any(w in own for w in ("professor", "lecturer", "instructor"))
        return Proof("title", n, PROFESSOR if teaching else POSTDOC, support)
    return Proof(occupation=guess.code, support=support, why_not="no proof")


def shown_field(p: Proof) -> str:
    return p.care or field(p.occupation or p.guess) or "other"
