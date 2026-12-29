"""What a job ad says about visa sponsorship, the same way for every country.

read_sponsorship(text, title, country) returns (stance, quote):
  "refuses"   the ad says it won't sponsor (quote = the sentence): the brain always blocks the job
  "offers"    the ad clearly offers sponsorship (quote = the sentence): basis "Ad offers sponsorship"
  "welcomes"  the ad only welcomes overseas or international nurses, without offering a visa: not a basis on its own
  "unclear"   the ad mentions sponsorship but not as an offer
  "none"      nothing about sponsorship
The US wordings are in rules.py; the UK, Canada and Australia ones are here. Shared refusals apply everywhere.
"""
import re

from onise import rules

POS = {
    "uk": re.compile(r"certificate of sponsorship|\bcos\b|health and care (worker )?visa|skilled worker (visa|sponsorship|route)|"
                     r"(visa )?sponsorship (is |may be |will be )?(available|offered|provided|considered)|(will|can|may) sponsor|"
                     r"(open to|welcome)[^.\n]{0,30}(overseas|international)[^.\n]{0,20}(nurses?|applicants|candidates)|"
                     r"(overseas|international(ly)?)[- ](educated |trained |recruited )?nurses?|\bosce\b[^.\n]{0,60}(support|training|paid|preparation)|"
                     r"applications? from (job ?seekers|candidates) who require[^.\n]{0,40}sponsorship[^.\n]{0,40}(welcome|considered)", re.I),
    "ca": re.compile(r"other candidates, with or without a valid canadian work permit|\blmia\b|labou?r market impact|(support|assist\w*|help|sponsor\w*|obtain\w*|appl\w* for|process\w*)[^.\n]{0,30}work permit|temporary foreign worker|\btfw\b|"
                     r"provincial nominee|\bpnp\b|(will|can|may) sponsor|(visa |immigration )?sponsorship (is )?(available|offered|provided)|"
                     r"immigration (support|assistance)", re.I),
    "au": re.compile(r"\b(482|186|494)\b[^.\n]{0,30}visa|visa[^.\n]{0,30}\b(482|186|494)\b|skills in demand|\btss\b visa|\bdama\b|"
                     r"labour agreement|(visa )?sponsorship (is |may be |will be )?(available|offered|provided|considered)|(will|can|may) sponsor|"
                     r"sponsorship opportunit|\biqrn\b|internationally qualified (registered )?nurses?|"
                     r"(overseas|international(ly)?)[- ](qualified |trained |educated )?nurses?|"
                     r"(open to|welcome)[^.\n]{0,30}(overseas|international)[^.\n]{0,20}(nurses?|applicants|candidates)", re.I),
    "ie": re.compile(r"critical skills employment permit|employment permits? (is |are |will be )?(available|offered|provided|supported)|"
                     r"(international|overseas|non-eea) (applicants|candidates|nurses) (are )?welcome", re.I),
    "ae": re.compile(r"(visa )?sponsorship (is |will be )?(available|offered|provided)|(overseas|international) (applicants|candidates|recruitment)|"
                     r"relocation (package|support|assistance|expenses)", re.I),
    "nz": re.compile(r"accredited employer work visa|\baewv\b|straight to residence|green list|(visa )?sponsorship (is |may be |will be )?"
                     r"(available|offered|provided|considered)|(will|can|may) sponsor|\biqns?\b|internationally qualified (registered )?nurses?|"
                     r"(overseas|international(ly)?)[- ](qualified |trained |educated )?(nurses?|doctors?|applicants|candidates)|"
                     r"(open to|welcome)[^.\n]{0,30}(overseas|international)[^.\n]{0,20}(nurses?|applicants|candidates)", re.I),
}

# A clear offer, sentence by sentence. A bare mention of a visa name ("Skilled Worker visa and Health and Care Worker
# visa"), advice ("applicants who require sponsorship are advised to check the criteria") or a condition ("can only
# issue a CoS where these are met") is not an offer.
_OFFER_ANY = (r"(visa |immigration )?sponsorship (is |may be |will be |can be )?(available|offered|provided|considered)|"
              r"\b(will|can|may) (be able to )?(sponsor|offer sponsorship|provide sponsorship)|"
              r"\b(eligible|eligibility|considered) for (an? )?((employer[- ]nominated|employer[- ]sponsored|skilled worker|visa|ukvi|immigration) )*sponsorship|sponsorship opportunit|"
              # "Visa sponsorship and relocation assistance available for the right candidates" (Calvary), "Sponsorship
              # and relocation package available" (BaptistCare): sponsorship and another benefit, then "available"
              r"\bsponsorship( and| &| plus|,)[^.\n]{0,35}?\b(is |are |will be |may be |can be )?(available|offered|provided)\b|"
              # "Southern NSW Local Health District has the potential to support visa sponsorship for eligible applicants
              # who meet the essential criteria for the role" (owner: counts as an offer, 2026-12-20)
              r"\b(has|have) the potential to (support|offer|provide) (visa |immigration )?sponsorship\b|"
              # "Sponsorship for temporary and permanent visa's offered." (a Victorian health service's ad)
              r"\bsponsorship for [^.\n]{0,40}?\bvisa(s|'s|\u2019s)? (is |are |will be |can be )?(offered|available|provided)\b|"
              # NT Health's register for international nurses: "Visa sponsorship is not guaranteed and depends on the needs
              # of NT Health" (counted as an offer, 2026-12-20: sponsorship is the route, only not promised)
              r"\b(visa )?sponsorship (is |will be )?not guaranteed\b")
# A sentence with these is a condition or a caution, never an offer: "some roles may not be eligible for sponsorship",
# "may no longer be eligible", "for certain roles, provided...", "applicants must initially have full working rights"
NOT_AN_OFFER = re.compile(r"\bnot\b(?! guaranteed)|\bno longer\b|\bunable\b|\bcannot\b|\bcertain (roles|posts)\b|"
                          r"must (initially |already )?(have|hold)[^.\n]{0,40}working rights", re.I)
OFFER_LOCAL = {
    "uk": re.compile(_OFFER_ANY + r"|requir\w*[^.\n]{0,60}sponsorship[^.\n]{0,60}(welcome|will be considered|are encouraged)|"
                     r"certificate of sponsorship[^.\n]{0,30}(is |will be |may be |can be )?(available|offered|provided)|"
                     r"\b(we|the trust|the board|the organisation) (can |will |may )?(offer|provide|issue)[^.\n]{0,30}"
                     r"(sponsorship|certificate of sponsorship|\bcos\b)", re.I),
    "ca": re.compile(_OFFER_ANY + r"|\blmia\b[^.\n]{0,25}(approved|available|support|supported|provided)|"
                     r"(support|assist\w*|help|sponsor\w*|obtain\w*|appl\w* for|process\w*)[^.\n]{0,30}(work permit|\blmia\b)|"
                     # "Shannex provides relocation support and immigration assistance for qualified candidates"
                     r"\b(provid\w*|offer\w*)\b[^.\n]{0,50}immigration (support|assistance)", re.I),
    "au": re.compile(_OFFER_ANY + r"|\b(482|186|494)\b[^.\n]{0,25}(visa|sponsor)|visa[^.\n]{0,25}\b(482|186|494)\b|"
                     r"skills in demand (visa|sponsor)|labour agreement|\bdama\b", re.I),
    # Ireland: "we will sponsor a Critical Skills Employment Permit", "employment permit support"
    "ie": re.compile(_OFFER_ANY + r"|\b(sponsor|support|provide|arrange)s?\b[^.\n]{0,40}\b(critical skills|employment) permits?|"
                     r"\b(critical skills|employment) permits?\b[^.\n]{0,30}\b(sponsored|supported|provided|available)\b", re.I),
    # "Relocation expenses (nursing license, visa, flight, etc.)" (Cleveland Clinic Abu Dhabi's nursing page)
    "ae": re.compile(_OFFER_ANY + r"|\brelocation (expenses|package|support|assistance)\s*\([^)]{0,40}\bvisa\b|\b(visa|flights?|air ?tickets?|relocation)\b[^.\n]{0,40}\b(provided|offered|covered|paid|included)\b|"
                     r"\b(employer|company|we) (will )?(provide|sponsor|arrange|cover)s?\b[^.\n]{0,30}\b(visa|work permit|residence)", re.I),
    # "Visa support available", "we can provide you support in gaining Accredited Employer Work Visa", "our Health
    # Immigration Service provides free support for you and your family, including immigration and relocation advice"
    "nz": re.compile(_OFFER_ANY + r"|\b(visa|immigration) (support|assistance|advice) (is |will be |can be )?(available|offered|provided)\b|"
                     r"\b(support|assist\w*|help)\b[^.\n]{0,40}\b(accredited employer work visa|\baewv\b|straight to residence|"
                     r"work visa|residence visa|visa application|immigration)|"
                     r"\b(provid\w*|offer\w*)\b[^.\n]{0,50}\b(immigration|visa) (support|assistance|advice)", re.I),
}

# Australian doctors (owner's rule, 2026-12-14): only the ad itself offering sponsorship counts, e.g. "482 / Skills in
# Demand visa sponsorship available", "we will sponsor a 186", "sponsorship is available". Not an offer: "IMGs welcome",
# "AMC eligible", "Area of Need" on its own, "we hold a labour agreement" or "DAMA", or a 482 visa named without an
# offer ("482 visa holders welcome to apply").
_AU_VISA = r"(\b(482|186|187|494)\b|skills in demand|\btss\b|temporary skill shortage|employer[- ]sponsored|employer nomination)"
OFFER_DOCTOR_AU = re.compile(_OFFER_ANY + r"|(sponsor\w*|offer\w*|provid\w*|support\w*|assist\w*)[^.\n]{0,40}" + _AU_VISA +
                             r"|" + _AU_VISA + r"[^.\n]{0,30}(visa )?(sponsorship|sponsor\w*)|"
                             # "Visa sponsorship and relocation assistance are available", "we may be able to offer assistance
                             # with visa sponsorship"
                             r"\bsponsorship\b[^.\n]{0,40}\b(is|are|will be|may be|can be) (available|offered|provided)\b|"
                             r"\b(offer|provide)\w*\b[^.\n]{0,40}\b(visa |immigration )?sponsorship\b", re.I)
# A list item that is only "Visa sponsorship" (or "482 visa sponsorship", "Visa sponsorship and relocation support") counts
# as an offer when it sits under a heading about what the job offers ("What's on Offer for You?", "Benefits")
OFFER_ITEM = re.compile(r"^[^a-z0-9]*((482|186|494|skills in demand|full|visa|immigration|and|or|/|\(|\)|\s)+)?sponsorship\b"
                        r"[^.\n]{0,60}$", re.I)
OFFER_HEADING = re.compile(r"what('s| is)? on offer|we offer|on offer|benefits|the package|package includes|why (join|work)|"
                           r"what you('ll| will) (get|receive)|in return|perks|we provide|what we provide", re.I)
NOT_AN_ITEM = re.compile(r"\brequir\w*|\bmust\b|\bno\b|\bnot\b|\bwithout\b|\bunable\b", re.I)


def _offer_item(text):
    """The first list item offering sponsorship under a heading about what the job offers, or ""."""
    lines = [ln.strip() for ln in (text or "").split("\n") if ln.strip()]
    for i, ln in enumerate(lines):
        if OFFER_ITEM.search(ln) and not NOT_AN_ITEM.search(ln) and any(OFFER_HEADING.search(h) for h in lines[max(0, i - 12):i]):
            return _clean(ln)
    return ""
WELCOME_DOCTOR_AU = re.compile(r"\bimgs?\b|international(ly)? (medical graduates?|trained|qualified)|overseas[- ](trained|qualified)|"
                               r"\bsimgs?\b|\bamc\b|area of need|labour agreement|\bdama\b|specialist pathway|competent authority|"
                               r"expedited (specialist )?pathway|(open to|welcome)[^.\n]{0,40}(overseas|international)", re.I)


# Refusals in any country: "the Trust is unable to offer Skilled Worker visa sponsorship for this post", "ellenor is not
# currently offering sponsorship", "NO Certificate of sponsorship available", "This role does not meet the eligibility
# criteria for a Skilled Worker visa", "not suitable for applicants who are required to undertake the OSCE"

REFUSE = (r"\b(not|unable to|cannot|can't|won't|will not|do not|does not|are not|is not|no longer)\s+(currently\s+|presently\s+|"
          r"able to\s+|in a position to\s+)?(offer|provid|issu|support|sponsor|grant)\w*[^.\n]{0,50}"
          r"(sponsor\w*|certificate of sponsorship|\bcos\b|visa|work permit|\blmia\b)|"
          r"does not meet[^.\n]{0,80}(sponsor\w*|visa|skilled worker)|"
          r"\bno\b[^.\n]{0,15}(certificate of sponsorship|\bcos\b|sponsorship)[^.\n]{0,20}(available|offered|provided)|"
          r"(sponsorship|visa)[^.\n]{0,20}\b(is |are )?not (available|offered|provided|possible)|"
          r"\b(ineligible|not eligible) (for|to (receive|be granted))[^.\n]{0,40}(sponsor\w*|visa|certificate of sponsorship)|"
          r"not suitable for[^.\n]{0,60}(osce|overseas|international|sponsor\w*)")

# "Applications from candidates requiring Skilled Worker sponsorship ... are unfortunately ineligible for this position"

REQUIRES_INELIGIBLE = (r"requir\w*[^.\n]{0,60}(sponsorship|visa|work permit)[^.\n]{0,80}"
                       r"(ineligible|not (be )?eligible|will not be considered|cannot be considered|can't be considered|unable to be considered)")

NEG_LOCAL = {
    "uk": re.compile(r"(not|unable to|cannot|can't) (be )?(offer|provide|issue|eligible for|suitable for)[^.\n]{0,20}(certificate of sponsorship|\bcos\b|sponsorship)|"
                     r"does not meet the (eligibility )?(criteria|requirements|threshold) for (visa )?sponsorship|"
                     r"(we are )?unable to (consider|accept) applic\w+ (from|who)[^.\n]{0,40}sponsor|" + REQUIRES_INELIGIBLE + "|" + REFUSE, re.I),
    # Job Bank's own "who can apply" box: "Do not apply if you are not authorized to work in Canada. The employer will
    # not respond to your application." It rules out anyone who would need a work permit, LMIA line or not.
    "ca": re.compile(r"do not apply if you are not (legally )?(authori[sz]ed|entitled|eligible) to work in canada|"
                     r"(canadian )?citizens? (and|or) permanent residents? only|only (canadian )?citizens? (and|or) permanent residents|"
                     r"(not|unable to|cannot) (support|provide|offer)[^.\n]{0,15}(lmia|work permit)|" + REQUIRES_INELIGIBLE + "|" + REFUSE, re.I),
    "au": re.compile(r"(australian )?citizens? (and|or) permanent residents? only|only (australian )?citizens? (and|or) permanent residents|"
                     r"must be an? (australian )?(citizen|permanent resident)|(not|unable to|cannot) (offer|provide)[^.\n]{0,15}(482|visa|sponsorship)|" + REQUIRES_INELIGIBLE + "|" + REFUSE, re.I),
    # Ireland: "applicants must have permission to work in Ireland", "a valid Stamp 4"
    "ie": re.compile(r"(must|need to|should) (already )?(have|hold|possess) (a )?(valid |current )?(permission|right|entitlement|eligibility) to work in (ireland|the state)|"
                     r"(no|not able to|unable to|cannot|will not) (offer |provide )?(visa |employment permit |work permit )?sponsorship|"
                     r"\bmust (have|hold) (a )?(valid )?stamp ?4\b|eu/eea (citizens|nationals) only|"
                     + REQUIRES_INELIGIBLE + "|" + REFUSE, re.I),
    # SEHA marks some posts "(UAE National)": open only to Emiratis
    "ae": re.compile(r"\(uae nationals?( only)?\)|\buae nationals? only\b|\bemirati nationals? only\b|"
                     r"(only|exclusively) for (uae|emirati) nationals|\bemiratis? only\b|open to (uae|emirati) nationals only|"
                     + REQUIRES_INELIGIBLE + "|" + REFUSE, re.I),
    # "The successful candidate must be eligible to work in New Zealand or hold a valid NZ visa" is caught by the shared
    # work-rights rule (NEEDS_RIGHTS); these are New Zealand's own ways of saying it
    "nz": re.compile(r"(new zealand |nz )?citizens?,? (and|or) (permanent )?residents? only|only (new zealand |nz )?citizens? (and|or) residents|"
                     r"must (be|hold) an? (new zealand |nz )?(citizen|resident)|"
                     # "To be eligible to apply for this position you will be a New Zealand citizen of hold a residency or
                     # permanent visa status"
                     r"\b(will|need to|should) be an? (new zealand|nz) (citizen|resident|permanent resident)|(must|need to) (already )?hold an? (valid )?(new zealand |nz )?"
                     r"(work |residence |resident )?visa|(not|unable to|cannot) (offer|provide)[^.\n]{0,15}(visa|sponsorship)|"
                     + REQUIRES_INELIGIBLE + "|" + REFUSE, re.I),
}

# Canada's Job Bank prints this on an ad when the employer has applied for, or been given, a Labour Market Impact
# Assessment to hire a foreign worker for this job: "The employer could not find a Canadian worker for this job and
# applied for a Labour Market Impact Assessment (LMIA) to hire a temporary foreign worker." (owner's decision
# 2026-12-04: it counts as the ad offering sponsorship). "could not find" would otherwise read as a caution.
LMIA_POSTING = re.compile(r"(applied for|received|obtained|been (granted|approved for)) (a |an )?(positive )?labou?r market impact "
                          r"assessment[^.\n]{0,30}\bto hire (a |an )?(temporary )?foreign worker", re.I)

HEDGE = re.compile(r"\bmay not\b|\bmight not\b|\bsome (roles|posts|positions)\b|\b(for )?all roles\b|\bif (the )?(preferred )?candidate\b|"
                   r"\bbands? [1-4]\b(?![^.\n]{0,40}\bthis (role|post))|\b(lower|below)[- ]band", re.I)


# "You must already be able to work here", however it is worded, refuses sponsorship (owner's decision 2026-12-06:
# the site is for nurses abroad, and a job that needs existing work rights is closed to them): "Applicants must be
# currently authorized to work in the United States", "must have valid Australian work rights", "Existing
# right-to-work status in the UK", "Do you currently have the unrestricted right to work in the UK?", "This position
# will not consider candidates who require immigration sponsorship". Not the identity paperwork every hire does,
# sponsored or not ("proof of citizenship or immigration status ... to verify your lawful right to work", E-Verify,
# I-9), nor a line that gives sponsorship as the other way in ("either already have the right to work ... or that the
# post would be eligible to be sponsored").
# "be eligible to work in Mental Health, with a current APC" is about the nurse's registration scope, not the right to work
RIGHTS = (r"(right|eligib\w*|entitle\w*|authori[sz]\w*|permission|permitted|legally able)\s+(to\s+)?(live\s+and\s+)?work\b"
          r"(?!\s+(in|within)\s+(mental health|addictions?|aged care|the (ward|unit|service|team)|this (role|area|service|unit|team))\b)|"
          r"\bwork(ing)?[- ]rights?\b|\bright-to-work\b")
NEEDS_RIGHTS = re.compile(
    r"\b(must|required to|requirement to|need to|needs to|should|essential (that you|to)|contingent (up)?on|subject to)\b"
    r"[^.\n]{0,25}?\b(already |currently |independently |legally )*(have|hold|having|holding|be|being|possess|obtain)\b"
    r"[^.\n]{0,40}(" + RIGHTS + r")|"
    r"\b(existing|full|unrestricted|valid)\s+(australian\s+|uk\s+|british\s+|canadian\s+|us\s+|u\.s\.\s+)?(" + RIGHTS + r")|"
    r"\bdo you (currently )?(have|hold)\b[^.\n?]{0,40}(" + RIGHTS + r")|"
    r"\b(will not|won't|cannot|can't|unable to|do not|does not) (be able to )?(consider|accept|hire|employ|progress)\b"
    r"[^.\n]{0,60}(requir\w*|need\w*)[^.\n]{0,30}(sponsor\w*|\bvisas?\b|work permit)|"
    r"(sponsor\w*|\bvisas?\b)[^.\n]{0,20}(cannot|can not|can't|will not|won't) be (offered|provided|given|supported|considered)|"
    + REQUIRES_INELIGIBLE, re.I)
PAPERWORK = re.compile(r"e-?verify|\bi-9\b|\b(proof|evidence|documentation|documents?)\b[^.\n]{0,40}(" + RIGHTS + r")|"
                       r"\bverif\w*[^.\n]{0,30}(" + RIGHTS + r")|(" + RIGHTS + r")[^.\n]{0,15}\b(checks?|documents?|documentation|verification)\b",
                       re.I)
OTHER_WAY = re.compile(r"\bor\b[^.\n]{0,40}\b(eligible|qualif\w*|able|appl\w*)\b[^.\n]{0,40}(sponsor\w*|\bvisas?\b|work permit|\blmia\b)",
                       re.I)


# A question on the application form, not an offer: "Will you now or in the future require sponsorship for a work permit?"
ASKS = re.compile(r"\b(will|would|do|are|did) you\b[^.\n]{0,60}\b(requir|need|seek)\w*\b[^.\n]{0,80}\b(sponsor|visa|work permit)[^.\n]*\?", re.I)


def _needs_rights(sentence):
    return bool(NEEDS_RIGHTS.search(sentence)) and not PAPERWORK.search(sentence) and not OTHER_WAY.search(sentence) \
        and not HEDGE.search(sentence)


def _sentences(text):
    return [s for s in re.split(r"(?<=[.!?])\s+|\n+", text or "") if s.strip()]


def _clean(sentence):
    return re.sub(r"\s+", " ", sentence).strip()[:220]


def _refuses(cc, sentence):
    return bool(rules.NEG.search(sentence) or NEG_LOCAL[cc].search(sentence)) and not HEDGE.search(sentence)


def read_sponsorship(text, title="", country="US", doctor=False):
    """doctor: an Australian doctor's ad, read under the doctors' rule (OFFER_DOCTOR_AU); refusals are the same."""
    cc = country.lower()
    doctor = doctor and cc == "au"
    offer, welcome = (OFFER_DOCTOR_AU, WELCOME_DOCTOR_AU) if doctor else (OFFER_LOCAL.get(cc), POS.get(cc))
    # (a doctor's ad that asks for work rights and offers sponsorship in the same sentence doesn't refuse: "unrestricted
    # right to work in Australia (visa sponsorship available for suitable SIMG candidates)")
    rights = next((_clean(s) for s in _sentences(f"{title or ''}\n{text or ''}") if _needs_rights(s)
                   and not (doctor and cc == "au" and OFFER_DOCTOR_AU.search(s) and not NOT_AN_OFFER.search(s))), "")
    if cc == "us":
        stance, said = rules.read_sponsorship(text, title)
        if stance != "refuses" and rights:
            return "refuses", rights
        if stance in ("unclear", "none"):
            welcome = rules.quote(rules.WELCOME, f"{title or ''}\n{text or ''}")
            if welcome:
                return "welcomes", welcome
        return stance, said
    sentences = _sentences(f"{title or ''}\n{text or ''}")
    for s in sentences:
        if _refuses(cc, s):
            return "refuses", _clean(s)
    if rights:
        return "refuses", rights
    welcomes = ""
    for s in sentences:
        if len(re.findall(r"[^\W_]+", s)) < 5:
            continue  # a heading or a list item, not a statement
        if cc == "ca" and LMIA_POSTING.search(s):
            return "offers", _clean(s)
        if rules.sponsors_other(s) or ASKS.search(s):
            continue
        if offer.search(s) and not NOT_AN_OFFER.search(s) and not HEDGE.search(s):
            return "offers", _clean(s)
        if not welcomes and welcome.search(s):
            welcomes = _clean(s)
    if doctor and (item := _offer_item(text)):
        return "offers", item
    if welcomes:
        return "welcomes", welcomes
    return ("unclear", "") if rules.MENTIONS_SPONSOR.search(f"{title}\n{text}") else ("none", "")
