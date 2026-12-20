"""Facts read from the ad, each with the words it was read from. Nothing is guessed: if the ad doesn't say, there's no fact.

  contacts(text, country, row)   the email address and phone number printed in the ad, for members to get in touch;
                                 when the ad gives none, the employer's recruitment team from its own website
                                 (config/contacts.json, found with ContactBook): email, phone, or the recruiter contact form
"""
from __future__ import annotations

import re
from datetime import date, datetime

from onise.common import norm_name
from onise.paths import CONFIG, load_json
from onise.record import Fact

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
EMAIL_NOISE = re.compile(r"no-?reply|do-?not-?reply|example\.|sentry\.|wixpress|@2x|privacy|unsubscribe|"
                         r"postmaster@|webmaster@|abuse@|accommodat|disabilit|ada@|eeo|discriminat|fraud|security@|"
                         r"\.(png|jpe?g|gif|svg|webp|css|js)$", re.I)
EMAIL_RECRUITING = re.compile(r"^(talent|recruit\w*|nurs\w*|careers?|jobs?|hr|humanresources|hiring|employment|"
                              r"apply|staffing|international\w*|overseas)[@._-]", re.I)

# a phone number only counts when the words just before it say it's for getting in touch
PHONE_CUE = re.compile(r"\b(phone|ph|tel|telephone|call|contact|ring|mobile|mob|enquir\w*|inquir\w*|questions?|"
                       r"speak|discuss|reach|directed)\b(?:[^.\n]|\.(?=\S)){0,110}$", re.I)  # dots inside addresses don't end it
FAX = re.compile(r"\bfax\b[\s:.#]*$", re.I)
PHONE_RUN = re.compile(r"(?<![\w/])(\+?\(?\d[\d ().-]{7,18}\d)(?![\w/])")
# sentences about the hiring process, not the job: accommodation, scams, technical problems, privacy, emergencies
NOT_A_CONTACT = re.compile(r"(reasonable|disability|religious|workplace) accommodat|"
                           r"accommodat\w* (request|during|throughout|at any (stage|point)|in the (application|recruitment|hiring))|"
                           r"(requir|need|request)\w* (an |any )?accommodat|accommodat\w* (to|for) (qualified|individuals|applicants|candidates)|"
                           r"disabilit|fraud|scam|phish|report (it|this|any)|does not appear to come from|"
                           r"suspicious|technical (issue|difficult|problem)|trouble (applying|with)|privacy|complain|"
                           r"ethics|hotline|crisis|emergency|equal opportunit|\beeo\b|interpret|unsubscribe|artificial intelligence|"
                           r"\bAI\b|background check|payroll", re.I)
PHONE_NOT = re.compile(NOT_A_CONTACT.pattern + r"|\b(911|000|999|111)\b", re.I)


def _digits(s):
    return re.sub(r"\D", "", s)


def phone_ok(number: str, country: str) -> bool:
    """Is this the shape of a real phone number in that country (not a salary, date, job number or postcode)?"""
    d = _digits(number)
    if re.search(r"\d{1,2}[./-]\d{1,2}[./-]\d{2,4}$", number.strip()) or "$" in number or "." in number.replace(" ", "")[-3:]:
        return False
    c = country.upper()
    if c in ("US", "CA"):
        d = d[1:] if len(d) == 11 and d.startswith("1") else d
        return len(d) == 10 and d[0] in "23456789" and d[3] in "23456789"
    if c == "UK":
        d = "0" + d[2:] if d.startswith("44") else d
        return d.startswith("0") and len(d) in (10, 11)
    if c == "AU":
        d = "0" + d[2:] if d.startswith("61") else d
        return (d.startswith("0") and len(d) == 10) or (d[:4] in ("1300", "1800") and len(d) == 10) or (d.startswith("13") and len(d) == 6)
    if c == "IE":   # 01 234 5678, 061 123 456, 087 123 4567
        d = "0" + d[3:] if d.startswith("353") else d
        return d.startswith("0") and 9 <= len(d) <= 10
    if c == "AE":   # 04 123 4567, 050 123 4567, 800 123
        d = "0" + d[3:] if d.startswith("971") else d
        return (d.startswith("0") and len(d) in (9, 10)) or (d.startswith(("800", "600")) and 6 <= len(d) <= 10)
    if c == "NZ":   # 09 123 4567, 021 123 4567, 0800 123 456
        d = "0" + d[2:] if d.startswith("64") else d
        return d.startswith("0") and 9 <= len(d) <= 11
    return False


def _sentence(text, start, end, limit=220):
    """(the paragraph up to the end of the match's sentence, the sentence cut to a readable length), both copied
    exactly from the text. Judge by the first: a short cut can drop the words that say what the contact is for."""
    edges = [(text.rfind(". ", 0, start - 1), 2), (text.rfind("\n", 0, start), 1), (text.rfind("•", 0, start), 1)]
    left = max([i + n for i, n in edges if i != -1], default=0)
    right_candidates = [i for i in (text.find(". ", end), text.find("\n", end)) if i != -1]
    right = min(right_candidates) if right_candidates else len(text)
    # the paragraph so far counts too: "We provide accommodations on request. Please contact HR at ..." is about
    # accommodation even though the sentence with the address doesn't say so
    para = max(text.rfind("\n", 0, start) + 1, start - 400, 0)
    whole = text[min(para, left):right].strip(" •-\t")
    return whole, text[max(left, start - limit // 2):min(right, end + limit // 2)].strip(" •-\t")


def _in_link(text, start):
    """Is the match part of a web address (like a booking link that has an email address inside it)?"""
    token = re.split(r"\s", text[max(0, start - 200):start])[-1]
    return "/" in token or token.lower().startswith(("http", "www"))


def find_email(text: str) -> Fact | None:
    """The contact address printed in the ad, preferring a recruiting inbox. An address given only for accommodation
    requests, reporting scams or technical problems with the application site isn't a contact for the job."""
    found = {}
    for m in EMAIL.finditer(text or ""):
        e = m.group(0).rstrip(".")
        whole, quote = _sentence(text, m.start(), m.end())
        if (not EMAIL_NOISE.search(e) and not NOT_A_CONTACT.search(whole) and not _in_link(text, m.start())
                and e.lower() not in found):
            found[e.lower()] = Fact(e, "ad", quote)
    if not found:
        return None
    return sorted(found.values(), key=lambda f: 0 if EMAIL_RECRUITING.match(f.value) else 1)[0]


def find_phone(text: str, country: str) -> Fact | None:
    """A phone number the ad gives for getting in touch. It must have the right shape for the country and come right
    after words like "call", "contact" or "phone"; numbers for accommodation, fraud or emergency lines are skipped."""
    for m in PHONE_RUN.finditer(text or ""):
        before = text[max(0, m.start() - 130):m.start()]
        number = m.group(1).strip()
        whole, quote = _sentence(text, m.start(), m.end())
        if PHONE_CUE.search(before) and not FAX.search(before) and phone_ok(number, country) and not PHONE_NOT.search(whole):
            return Fact(number, "ad", quote)
    return None


CONTACT_MAX_AGE_DAYS = 180  # recruitment inboxes change: a contact read longer ago than this isn't used


class ContactBook:
    """Recruitment contacts from employers' own websites (config/contacts.json), looked up by employer name."""

    def __init__(self, cc: str, rows: list | None = None):
        rows = rows if rows is not None else (load_json(CONFIG / "contacts.json") or {}).get("contacts", [])
        self.by_name = {}
        for r in rows:
            if r.get("country", "").lower() == cc.lower():
                for name in [r.get("employer", ""), *r.get("match", [])]:
                    self.by_name.setdefault(norm_name(name), r)

    def get(self, employer: str) -> dict | None:
        return self.by_name.get(norm_name(employer))


def employer_contact(row: dict | None, today: date | None = None) -> dict[str, Fact]:
    """The recruitment team's contact from the employer's own website: email, phone and/or the recruiter contact form.
    It needs the page link, the exact words from the page, and a check date within CONTACT_MAX_AGE_DAYS. An email or
    phone must be inside the quoted words, unless the row says the quoted words are a link to that address."""
    row = row or {}
    url, quote, checked = row.get("url", ""), row.get("quote", ""), row.get("checked", "")
    if not (url.startswith("https://") and quote and re.match(r"\d{4}-\d{2}-\d{2}$", checked)):
        return {}
    if ((today or date.today()) - date.fromisoformat(checked)).days > CONTACT_MAX_AGE_DAYS:
        return {}
    out = {}
    for kind in ("email", "phone"):
        value = row.get(kind, "")
        if value and (value in quote or (kind == "email" and row.get("via") == "link")):
            out[kind] = Fact(value, "employer website", quote, url, checked)
    form = row.get("form", "")
    if form.startswith("https://"):
        out["form"] = Fact(form, "employer website", quote, url, checked)
    return out


def contacts(text: str, country: str, row: dict | None = None, today: date | None = None) -> dict[str, Fact]:
    """The ad's own contacts first; the employer's recruitment team fills in whatever the ad doesn't give. A contact
    form is only offered when there's no email or phone at all."""
    out = {}
    if (e := find_email(text)):
        out["email"] = e
    if (p := find_phone(text, country)):
        out["phone"] = p
    for kind, f in employer_contact(row, today).items():
        if kind != "form":
            out.setdefault(kind, f)
    if not out and (f := employer_contact(row, today).get("form")):
        out["form"] = f
    return out


# ---- Band or grade: the pay band (UK Agenda for Change), grade or level (Australia, Canada) the ad states -----------
NHS_BAND_FIELD = re.compile(r"(?m)^Band\n(Band \d{1,2}[a-dA-D]?(?:[^\n]{0,30})?)$")   # NHS Jobs' details block
BAND = re.compile(r"\b(?:AfC |Agenda for Change )?Band\s*:?\s*(\d{1,2}[a-dA-D]?)\b"
                  r"(?:\s*(?:/|-|–|to|or)\s*(?:Band\s*)?(\d{1,2}[a-dA-D]?)\b)?", re.I)
NURSE_WORDS = (r"Registered Nurse|Enrolled Nurse|Clinical Nurse(?: Consultant| Specialist| Educator| Manager)?|"
               r"Nurse Unit Manager|Nurse Practitioner|Nurse Educator|Nurse Manager|Nurse|Nursing|RN|EN|CNC|CNS|CNE|NUM|RPN|LPN")
GRADE = re.compile(r"\b(?:(" + NURSE_WORDS + r")\s*[-–(,:]?\s*)?(Grade|Level)\s*(\d{1,2}[A-Da-d]?)\b"
                   r"|\bN(?:G|M)(\d{1,2})\b"    # Queensland Health writes Nurse Grade 5 as "NG5", Nurse Manager 6 as "NM6"
                   r"|\b(RN|RM|EN)([1-6])\b")    # SA Health: "RN1", "EN2", "RM3"
CODE_NAMES = {"RN": "Registered Nurse", "RM": "Registered Midwife", "EN": "Enrolled Nurse"}
GRADE_CUE = re.compile(r"(classification|award|grade|level|stream|position)\s*:?\s*$", re.I)
# a band mentioned in a sentence about sponsorship, or as a later step ("development to Band 6"), isn't this job's band
ABOUT_SPONSORSHIP = re.compile(r"sponsor|visa|eligib|certificate of sponsorship", re.I)
LATER_STEP = re.compile(r"(progress\w*|develop\w*|move|moving|step(ping)? up|promot\w*|rotat\w*|up)\s+(to|into|onto)\s+(an?\s+)?$"
                        r"|\b(trainee|apprentice\w*|student|preceptee)\s*$", re.I)


def _own_sentence(text, start, end):
    """The sentence the match is in, copied exactly (sentences end at '. ', a line break or a bullet)."""
    left = max(text.rfind(". ", 0, start) + 2, text.rfind("\n", 0, start) + 1, text.rfind("•", 0, start) + 1, 0)
    rights = [i for i in (text.find(". ", end), text.find("\n", end)) if i != -1]
    right = min(rights) + 1 if rights else len(text)
    return text[left:right].strip(" •-\t\n")


def _band_ok(text, m):
    """(the sentence, whether this mention is the job's own band)."""
    said = _own_sentence(text, m.start(), m.end())
    return said, not ABOUT_SPONSORSHIP.search(said) and not LATER_STEP.search(text[max(0, m.start() - 30):m.start()])


def band(title: str, text: str, country: str) -> Fact | None:
    """The job's band or grade, only as the ad states it; None when it doesn't. The title is trusted first, then
    NHS Jobs' "Band" field, then the first mention in the ad that isn't about sponsorship or a future step."""
    cc = country.lower()
    if cc == "us":
        return None
    if cc == "uk":
        m = BAND.search(title or "")
        if m:
            return Fact(_band_value(m), "ad", title.strip())
        f = NHS_BAND_FIELD.search(text or "")
        if f:
            return Fact(re.sub(r"\s+", " ", f.group(1)).strip(), "ad", f.group(1).strip())
        for m in BAND.finditer(text or ""):
            said, ok = _band_ok(text, m)   # this sentence only: the one before may be about sponsorship
            if ok:
                return Fact(_band_value(m), "ad", said[:220])
        return None
    m = GRADE.search(title or "")
    if m:
        return Fact(_grade_value(m), "ad", title.strip())
    for m in GRADE.finditer(text or ""):
        cued = m.group(1) or m.group(4) or m.group(5) or GRADE_CUE.search(text[max(0, m.start() - 30):m.start()])
        said, ok = _band_ok(text, m)
        if cued and ok:
            return Fact(_grade_value(m), "ad", said[:220])
    return None


def _band_value(m):
    a, b = m.group(1).lower(), (m.group(2) or "").lower()
    return f"Band {a} to {b}" if b and b != a else f"Band {a}"


def _grade_value(m):
    if m.group(5):
        return f"{CODE_NAMES[m.group(5)]} Level {m.group(6)} ({m.group(0)})"
    if m.group(4):
        return f"Nurse Grade {m.group(4)}" if m.group(0).upper().startswith("NG") else f"Nurse Manager Grade {m.group(4)}"
    who = (m.group(1) or "").strip()
    return f"{who} {m.group(2).title()} {m.group(3).upper()}".strip()


# ---- the closing date, only as the ad states it, with a whole date (day, month and year) ----------------------------
_DAY_MONTH_YEAR = r"\d{1,2}(?:st|nd|rd|th)?\s+[A-Z][a-z]{2,8}\.?,?\s+\d{4}"
_MONTH_DAY_YEAR = r"[A-Z][a-z]{2,8}\.?\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{4}"
_ISO = r"\d{4}-\d{2}-\d{2}"
_A_DATE = rf"(?:(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day,?\s+)?({_DAY_MONTH_YEAR}|{_MONTH_DAY_YEAR}|{_ISO})"
CLOSING = (
    re.compile(r"The closing date is\s+(" + _DAY_MONTH_YEAR + r")"),                   # NHS Jobs, at the top of each ad
    re.compile(r"Advertised until\s*\n?\s*(" + _ISO + r")"),                            # Job Bank, at the end of each ad
    re.compile(r"\bCloses:\s*(?:[A-Z][a-z]{2},\s*)?(" + _DAY_MONTH_YEAR + r")"),               # HSC Jobs (Northern Ireland)
    re.compile(r"Closing at:\s*(" + _MONTH_DAY_YEAR + r")"),                            # WA Government Jobs, above each ad
    re.compile(r"Closing date\s*\n\s*(\d{1,2}-[A-Z][a-z]{2}-\d{4})\b"),                     # Queensland SmartJobs, in each ad's details
    re.compile(r"\b(?:closing date(?: for applications)?|applications? (?:will )?close|(?:this )?(?:job|vacancy|advert|"
               r"posting|position) (?:will )?closes?)\s*(?:is|on|:|-|–|date:)?\s*(?:on\s+)?" + _A_DATE + r"\b",
               re.I),
)
_DATE_FORMATS = ("%d %B %Y", "%d %b %Y", "%B %d %Y", "%b %d %Y", "%Y-%m-%d", "%d-%b-%Y")


def _parse_date(s: str) -> str:
    s = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", s.replace(",", " ").replace(".", " "))
    s = re.sub(r"\s+", " ", s).strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            continue
    return ""


def closing(text: str, posted: str = "") -> Fact | None:
    """The date applications close, as an ISO date, with the ad's words; None when the ad doesn't state one.
    A date without a year, a month we can't read, or a date before the ad was posted (a typo or an old date left
    in the text) gives None: a job is never dropped on a date we aren't sure of."""
    for rx in CLOSING:
        m = rx.search(text or "")
        if not m:
            continue
        when = _parse_date(m.group(1))
        if not when or (posted[:10] and re.match(r"\d{4}-\d{2}-\d{2}$", posted[:10]) and when < posted[:10]):
            return None
        return Fact(when, "ad", m.group(0).strip())
    return None


# A nurse licence the ad requires: one sentence (or bullet) naming a nurse licence or registration as needed, not just
# welcome. Read only for titles that don't say nurse ("Case Manager"): their job is listed only when the ad asks for this.
_NURSE = {
    "us": r"\b(RN|R\.N\.|registered nurse|LPN|LVN|licensed practical nurse|licensed vocational nurse|"
          r"nursing licen[cs]e|nurse licen[cs]e|licensed nurse)\b",
    "ca": r"\b(RN|registered nurse|RPN|registered practical nurse|LPN|licensed practical nurse|registered psychiatric nurse|"
          r"nursing licen[cs]e|nursing registration|college of nurses|CNO|BCCNM|OIIQ|CRNA|CLPNA|CRPNA|NSCN|NANB|CRNM|CLPNM|SRNA|CRNNL)\b",
    "uk": r"\b(NMC|Nursing and Midwifery Council|registered nurse|RGN|RMN|RNLD|RN)\b",
    "au": r"\b(AHPRA|Ahpra|NMBA|Nursing and Midwifery Board|registered nurse|enrolled nurse|RN|EN)\b",
    "ie": r"\b(NMBI|Nursing and Midwifery Board|Register of Nurses|registered nurse|RGN|RPN|RCN|RNID|RM)\b",
    "ae": r"\b(DHA|DOH|MOHAP|HAAD|Prometric|Dataflow|registered nurse|RN)\b",
    "nz": r"\b(Midwifery Council|registered midwife|Nursing Council|NCNZ|Annual Practising Certificate|APC|registered nurse|enrolled nurse|nurse practitioner|RN|EN)\b",
}
_LICENCE = re.compile(r"\b(licen[cs](e|ure|ed)|registration|registered with|registered as|PIN|in good standing)\b", re.I)
_NEEDED = re.compile(r"\b(required?|requires|must|essential|mandatory|current|active|valid|unrestricted|unencumbered|"
                     r"in good standing|hold|holds|possess|licen[cs]es and certifications)\b", re.I)
_WELCOME_ONLY = re.compile(r"\b(prefer\w*|a plus|an asset|desirable|desired|nice to have|advantageous|bonus)\b", re.I)


def nurse_licence(text: str, country: str) -> Fact | None:
    """The ad's own words requiring a nurse licence or registration (US/CA: an RN, LPN or college registration;
    UK: NMC registration; AU: AHPRA registration), or None. "RN preferred" doesn't count."""
    nurse = re.compile(_NURSE.get(country.lower(), _NURSE["us"]), re.I if country.lower() == "us" else 0)
    for part in re.split(r"(?<=[.;!?])\s+|\n+|\s*•\s*", text or ""):
        s = part.strip(" \t-–*:")
        if 8 <= len(s) <= 300 and nurse.search(s) and _LICENCE.search(s) and _NEEDED.search(s) and not _WELCOME_ONLY.search(s):
            return Fact("required", "ad", s)
    return None
