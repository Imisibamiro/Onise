"""What one US ad says: does it refuse, take only citizens, or offer sponsorship? And is it a real job to list at all?

read() gives a Reading with at most one of:
  no      the ad refuses, or only takes people who already have the right to work (kept in the "no" group)
  leave   the ad isn't one for this site: an agency's, a temporary job, a paperwork ad ... (dropped, only counted)
and `offer`, the ad's own words, when it clearly offers sponsorship.
"""
from __future__ import annotations

import html
import re
from dataclasses import dataclass, field

from onise.general import care, whose
from onise.general import words as w
from onise.sponsorship import _sentences, read_sponsorship

SHORT = 300        # an ad with fewer characters than this has no real text to judge
NO_ANSWERS = ("no", "not", "none", "unavailable", "ineligible")
YES_ANSWERS = ("yes", "available", "eligible")


# "U.S. visa sponsorship" is not the end of one sentence and the start of another
ABBREVIATION = re.compile(r"\b(U\.S\.A|U\.S|U\.K|e\.g|i\.e|etc|incl|approx|vs)\.(?=\s+([a-z(]|Citizen|Person|National|Permanent|Government|Department))")
# eBay's line about its remote jobs; it says nothing about the others
REMOTE_ONLY = re.compile(r"\bremote (roles|positions|jobs) are not eligible for (U\.S\.|[^.\n]){0,40}sponsorship\.?", re.I)
# only the name of the subject: a heading, a label, or a benefit in a list
BARE = re.compile(r"\W*((u\.?s\.?|work|employment|h-?1b|full) )?(visas?|immigration|sponsorship|relocation)( ?(and|&|or|/|\+) ?\w+)?"
                  r"( (sponsorship|support|assistance))?\W*", re.I)
LISTED = re.compile(r"\s*([-*•–·▪◦‣✓✔✅]\s|\d+[.)]\s|[\U0001F000-\U0001FAFF\u2600-\u27BF])")
SAYS_YES = re.compile(r"\b(sponsors?|sponsoring|eligible|provides?|offers?|available|supports?)\b", re.I)
# somebody else's offer (an employer the reader would be working for or with), or one that depends on the business
NOT_THEIRS = re.compile(r"\b(hospitals|clients|employers|companies|customers) (who |that |ready |willing |to )[^.\n]{0,40}(offer|provid|sponsor)"
                        r"|based on (the )?(business )?needs?\b", re.I)
# "Yes ____ No__X__": both answers are printed, and one may be ticked
BOTH_ANSWERS = re.compile(r"\s*([_☐□☑☒✓✗\[\]()/|]+\s*|or\s+)+no(?![a-z])([\s_\[(]*[x☑☒✓])?", re.I)

# an offer that names the jobs it is for: "Visa Sponsorship Available (Nursing and Lab roles)"
FOR_JOBS = re.compile(r"(?:\((?:only |for )*|\b(?:available|offered|provided|sponsorship|visas?)(?: only)? for (?:[^.()\n]{0,40} for )?)([^.()\n]{2,60}?) (?:roles?|positions?|jobs|staff|only)\b", re.I)
ANY_JOB = set("""this these the that all any our your most many some and or of a an both such following listed open current qualified eligible certain
select technical professional clinical licensed full part time salaried exempt permanent hard to fill skilled specialty exceptional right candidate candidates applicant applicants people individuals employees hires new other several various""".split())

# "Project only hire: No Visa Sponsorship Available: Yes": that "No" answers the question before
LAST_ANSWER = re.compile(r"\bno(?=\s+((visa|work|domestic|international|h-?1b)\s+)?sponsorship( available)?\s*[:?]\s*yes\b)", re.I)


@dataclass
class Reading:
    no: str = ""
    leave: str = ""
    offer: str = ""
    quote: str = ""                              # the words behind `no`
    wording: list = field(default_factory=list)  # every sentence about sponsorship or work rights


def lines(text: str) -> str:
    """The ad as plain text, one paragraph or list item to a line, with sentences that wrap onto a second line joined up."""
    plain = html.unescape(w.TAG.sub(" ", re.sub(r"</p>|<br ?/?>|</li>|</h\d>", "\n", text or "")))
    out = []
    for line in ABBREVIATION.sub(r"\1", plain).split("\n"):
        if out and len(out[-1]) >= 50 and line.lstrip()[:1].islower() and re.search(r"[a-z,]\s*$", out[-1]):
            out[-1] = out[-1].rstrip() + " " + line.lstrip()
        else:
            out.append(line)
    return "\n".join(out)


def flat(text: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(html.unescape(w.TAG.sub(" ", text or "")))).strip()


def _cut(s: str, n: int = 200) -> str:
    return re.sub(r"\s+", " ", s).strip()[:n]


def box(one_line: str) -> tuple[str, str]:
    """A question or label answered in the ad ("Visa sponsorship: Yes"): ("yes" or "no", the words)."""
    found = []
    for m in w.BOX.finditer(one_line):
        before = re.search(r"[^.?:]*$", one_line[max(0, m.start() - 60):m.start()])[0]   # the rest of the question
        both = BOTH_ANSWERS.match(one_line, m.end(2)) if m[2].lower() == "yes" else None
        if both and not both[2]:
            continue
        found.append(("no" if both else m[2].lower(), _cut(before + one_line[m.start():both.end() if both else m.end(2)])))
    no = next((s for a, s in found if a in NO_ANSWERS), "")
    yes = next((s for a, s in found if a in YES_ANSWERS), "")
    if no:
        return "no", no
    if yes:
        start = max(0, re.search(r"(us |u\.s\. |h-?1b |work |employment )?(visa|sponsorship|h-?1b)", yes, re.I).start())
        return "yes", yes[start:]
    return "", ""


def for_other_jobs(sentence: str, title: str) -> bool:
    """True when the offer names the jobs it is for, and this title is none of them."""
    mine = {x[:5] for x in re.findall(r"[a-z]{2,}", title.lower())}
    for m in FOR_JOBS.finditer(sentence):
        named = {x[:5] for x in re.findall(r"[a-z]{2,}", m[1].lower()) if x not in ANY_JOB}
        if named and not named & mine:
            return True
    return False


def shown_words(s: str, start: int, end: int, most: int = 260) -> str:
    """The sentence as it is shown: whole when it is short, else the part around the offer, cut between words."""
    if len(s) <= most:
        return _cut(s, most)
    first = 0 if start <= 60 else s.rfind(" ", 0, start - 40) + 1
    # a list run together ("Profit share • Visa sponsorship available • Open to ..."): start at the item itself
    items = [m.end() for m in re.finditer(r"[•|·)]\s+", s[:start + 1]) if m.end() >= first]
    first = max([first, *items])
    last = len(s) if len(s) <= end + 90 else s.rfind(" ", 0, end + 90)
    after = re.search(r"\s+[•|·]", s[end:last])
    last = end + after.start() if after else last
    return ("… " if first and not items else "") + _cut(s[first:last], 400) + (" …" if last < len(s) and not after else "")


def _offer(sentences: list[str], plain: str, title: str = "") -> tuple[str, str]:
    """(a clear offer, the first sentence that offers anything). Hedged offers, and a label with nothing after it, don't count."""
    first = ""
    for s in sentences:
        m = w.OFFERS.search(s)
        if not m or w.OFFERS_NOT.search(s) or NOT_THEIRS.search(s) or for_other_jobs(s, title) or whose.others(s, title):
            continue
        if BARE.fullmatch(s):
            q = _bare(s, plain)
            if q and "sponsor" in q.lower():       # "Visa assistance" in a list of benefits is too vague
                return q, s
            continue
        first = first or s
        q = _cut(s[max(0, m.start() - 60):m.end() + 90], 400)
        blank = re.search(r"(sponsorship|visa|h-?1b|support|assistance)[^.?:]{0,30}[:?]\W*$", q, re.I)
        if not w.OFFERS_SOFT.search(q) and not blank:
            return shown_words(s, m.start(), m.end()), first
    return "", first


def _bare(s: str, plain: str) -> str:
    """What "Visa sponsorship" on its own line says: a benefit when it is one of a list, else whatever the next line says."""
    if re.search(r"[:?]\W*$", s):
        return ""                                   # a label nobody filled in
    rows = [r for r in plain.split("\n") if r.strip()]
    i = next((i for i, r in enumerate(rows) if s in r), None)
    if i is None or LISTED.match(rows[i]):
        return _cut(s) if i is not None else ""
    after = rows[i + 1] if i + 1 < len(rows) else ""
    if LISTED.match(after) or (i and LISTED.match(rows[i - 1]) and not s.startswith(("#", "**"))):
        return "" if s.startswith(("#", "**")) else _cut(s)
    says = _sentences(after)[0] if after else ""
    good = SAYS_YES.search(says) and w.KEY.search(says) and not (
        w.NEGATIVE.search(says) or w.OFFERS_NOT.search(says) or w.OFFERS_SOFT.search(says) or NOT_THEIRS.search(says))
    return _cut(says, 400) if good else ""


def _citizens(text: str) -> str:
    """The words asking for citizenship or a clearance, when they really are about the applicant."""
    for m in w.CITIZENS.finditer(text):
        around = text[max(0, m.start() - 70):m.end() + 70]
        if w.CITIZENS_ABOUT.search(around) and not w.CITIZENS_NOT.search(around):
            return _cut(around)
    return ""


def wording(plain: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?])\s+|\n", plain) if w.WORDING.search(s) and not w.WORDING_NOT.search(s)]


def _refuses(s: str) -> str:
    """The words that refuse, in a sentence of any length: some ads run a whole page together, with the refusal near its end."""
    m = (not w.REFUSES_NOT.search(s) and w.REFUSES.search(s)) or w.REFUSES_MORE.search(s)
    return (_cut(s) if m.end() <= 200 else _cut(s[max(0, m.start() - 90):])) if m else ""


def read(title: str, text: str, location: str = "") -> Reading:
    title, text = title or "", text or ""
    if "remote" not in f"{title} {location}".lower():
        text = REMOTE_ONLY.sub("", text)
    plain = LAST_ANSWER.sub("No.\n", lines(text))
    one_line, r = flat(text), Reading()
    said_of_it = wording(plain)
    r.wording = [_cut(s, 260) for s in said_of_it]
    sentences = [s.strip() for s in _sentences(plain) if w.KEY.search(s) or "work permit" in s.lower()][:60]
    stance, quote = read_sponsorship(plain, title, "us")
    if w.TITLE_REFUSES.search(title):
        r.no, r.quote = "the title says no", _cut(title)
        return r
    said, answer = box(one_line)
    r.offer, offered = _offer(sentences, plain, title)
    if said == "no":
        r.offer, r.no, r.quote = "", "the ad's sponsorship box says no", answer
        return r
    if said == "yes":
        r.offer = answer
    refusal = next((s for s in sentences if (w.TOPIC.search(s) and w.NEGATIVE.search(s) and not w.NEGATIVE_SOFT.search(s))
                    or w.EXISTING_RIGHTS.search(s)), "")
    more = next((x for x in map(_refuses, said_of_it) if x), "")
    citizens = _citizens(title + " \n" + one_line) if w.CITIZENS.search(title + "\n" + plain) else ""
    if stance == "refuses" or (refusal and not offered and said != "yes") or more:
        r.no, r.quote = "says no, or needs existing work rights", _cut(quote if stance == "refuses" else refusal or more)
    elif citizens:
        r.no, r.quote = "citizens only, or a security clearance", citizens
    elif w.CITIZENS_OR_GREEN_CARD.search(one_line) and not r.offer:
        r.no, r.quote = "citizens and green card holders only", _cut(w.CITIZENS_OR_GREEN_CARD.search(one_line)[0])
    if r.no:
        r.offer = ""
        return r
    both = title + " \n" + one_line
    if (w.AGENCY_MAYBE.search(title + "\n" + plain) or w.TEMPORARY_AD.search(title + "\n" + plain)) \
            and (w.AGENCY.search(both) or w.AGENCY_TITLE.search(title)):
        r.leave = "agency or contract"
    elif len(plain) < SHORT:
        r.leave = "no real ad text"
    elif w.PAPERWORK.search(one_line) or w.CARD.search(title):
        r.leave = "paperwork ad for an existing worker"
    elif w.NO_OPENING.search(title):
        r.leave = "no job in particular"
    elif w.BRANCH.search(title):
        r.leave = "bank branch or shop-floor job"
    elif care.kind(title):
        r.leave = "temporary, part-time or intern" if care.cover(title) or care.part_time(one_line, r.offer) else ""
    elif w.TEMPORARY.search(title) or w.TEMPORARY_MORE.search(title) \
            or re.search(r"(lecturer|instructor|faculty|teaching).*\bpool\b|\bpool\b.*(lecturer|instructor|faculty|teaching)", title, re.I):
        r.leave = "temporary, part-time or intern"
    return r


def abroad(location: str) -> bool:
    """True when every place in the location is outside the US (the copy sometimes files these under the US)."""
    loc = (location or "").strip()
    if w.ABROAD.search(loc) and not w.US_PLACE.search(loc) and not w.US_PLACE_MORE.search(loc):
        return True
    if re.search(r"kraj$|^(Hyderabad|Bangalore|Bengaluru|Pune|Chennai|Mumbai|Gurgaon|Noida)[^,|;]*, IN$|"
                 r"^(Tel Aviv|Haifa|Herzliya)[^,|;]*, IL$", loc):
        return True
    places = [p for p in re.split(r"[|;]", loc) if p.strip()]
    if not any(w.FOREIGN.search(p) or w.CANADA.search(p.strip()) for p in places):
        return False
    return all((w.FOREIGN.search(p) and not w.US_PLACE_WIDE.search(w.FOREIGN.sub("", p))) or w.CANADA.search(p.strip())
               for p in places)
