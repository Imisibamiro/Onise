"""Facts read from the ad, each with the words it was read from. Nothing is guessed: if the ad doesn't say, there's no fact.

  contacts(text, country, row)   the email address and phone number printed in the ad, for members to get in touch;
                                 when the ad gives none, the employer's recruitment team from its own website
                                 (config/contacts.json, found with ContactBook): email, phone, or the recruiter contact form
"""
from __future__ import annotations

import re
from datetime import date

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
