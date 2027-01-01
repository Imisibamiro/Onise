"""The rules every job is judged by: sponsorship wording, titles, location, pay and posting age.

Pure functions and patterns only (no network, no files), so they can be tested on their own (tests/run_tests.py)
and applied the same way to new jobs (fetch_jobs.py) and to every kept job on every run (gate.py).
fetch_jobs.py re-exports these names; fetch_country.py imports some of them from there.
"""
import re
from datetime import datetime, timezone

from onise.common import find_state

# Student, trainee and other-profession titles
EXCLUDE_TITLE = re.compile(
    # student or trainee roles
    r"\b(student\w*|interns?|internships?|externs?|externships?|new grad\w*|graduate nurse|nurse resident|residency|pre-?licens\w*|extender|"
    r"physician|md|"
    # other professions that share words with her roles
    r"spiritual|chaplain|cpht|pharmacy tech\w*|pharmacist|therapist|dietitian|nutritionist|phlebotomist|veterinar\w*|medical assistants?|"
    r"marketing|sales|recruiter|software|engineer\w*|"
    # senior leadership, not realistic on arrival
    r"director|vice president|vp|head of|global head|chief|national manager)\b", re.I)

# words allowed between a refusal and "sponsor": "unable to provide employment visa sponsorship". Kept to a fixed list so
# "candidates who do not require sponsorship" (not a refusal) never matches.
# ("GM does not provide immigration-related sponsorship", "not eligible for employment-based sponsorship")
_SP_MID = (r"(?:(?:visa|work|employment|immigration|h-?1b|green card|any|future|or|current|now|in|the|u\.?s\.?|"
           r"(?:immigration|employment|work|visa)[- ](?:related|based))\s+){0,5}")
# More ways an ad says it won't sponsor, all from listed jobs (29 Dec 2026): "We are not able to accept candidates requiring
# Visa sponsorship at this time" (Intermountain), "will not provide consideration for candidates who require sponsorship"
# (UVA), "does not currently sponsor H-1B visas" (Clark College), "does not
# currently support J-1 or H-1B sponsorship" (HealthYes), "cannot consider visa sponsorship at this time" (Devon),
# "Applicants who require sponsorship now or in the future will not be considered" (Johns Hopkins), "Visa sponsorships are
# not available currently" (Hoag), "will not be supported for visa sponsorship" (Dartford), "is not subject to
# sponsorship" (St George's), "not currently direct hiring Internationally Qualified Nurses" (Sussex). A line about J-1
# visas only is not caught here: such an ad may still offer an H-1B (doctor_rules.py on the site reads those).
_NOW = r"(?:(?:currently|presently|now|yet|always|normally|usually|be|able to|in a position to)\s+)*"
_CANT = r"(?:\bunable to|\bcannot|\bcan not|\bnot|n['\u2019]t)\s+" + _NOW
_PEOPLE = r"(?:candidates?|applicants?|applications?|individuals?|providers?|physicians?|doctors?|nurses?|anyone|those|people)"
_REQUIRES = r"(?:who |that |which |currently |will |may |would |are |is |from |anyone )*(?:requir|need|seek)\w*\s+"
_VISA_HELP = (r"(?:(?:an?|any|employer|employment|immigration|work|h-?1b|u\.?s\.?|current|future|or|and)[- ]+)*"
              r"(?:visas?|sponsorships?|sponsor)\b")
WONT_SPONSOR = (
    _CANT + r"(?:accept|consider|support|offer|provid|sponsor|hir|employ|tak|process|progress|entertain)\w*\s+"
    r"(?:consideration (?:for|to|of) )?(?:any |all |new )?"
    r"(?:" + _PEOPLE + r"\s+" + _REQUIRES + _VISA_HELP +
    r"|(?:work |h-?1b )?visa " + _PEOPLE + r"\b|(?:j-?1(?: visas?)?(?: or | and |/|, ))?"
    r"(?:(?:visa|work|h-?1b|immigration|employment|current|future|or) )*sponsorships?\b"
    r"|(?:(?:work|employment|h-?1b) )+visas?\b)|"
    + _PEOPLE + r"\s+" + _REQUIRES + _VISA_HELP + r"[^.\n]{0,60}\b(?:will not|cannot|can not|won't|can't) be (?:considered|accepted|progressed|shortlisted)|"
    r"\bsponsorships? (?:is |are )?(?:currently |presently |unfortunately )?not (?:currently |presently |normally )?"
    r"(?:available|offered|provided|possible|supported|considered|accepted)\b|"
    r"\bsponsor\w*[^.\n:]{0,25}:[*_\s]*not applicable\b|"
    r"\bnot (?:be )?(?:supported for|subject to) (?:visa |employer )?sponsorship\b|"
    r"\bnot (?:currently |presently )?(?:directly |direct |actively )?(?:hiring|recruiting|employing|accepting|considering) (?:applications from )?"
    r"(?:internationally[- ](?:qualified|educated|trained)|overseas|international) (?:\w+ )?" + _PEOPLE + r"\b")
NEG = re.compile(r"((unable|not able) to (provide |offer |support |be able to )?" + _SP_MID + r"sponsor|"
                 r"(will|does|do|can|are|is) not (provide |offer |support |be able to provide |be able to )?" + _SP_MID + r"sponsor|"
                 r"not (be )?eligible for " + _SP_MID + r"sponsorship|"
                 # a form field answered "No", on the same or the next line: "Sponsorship Available:**\n\nNo"
                 r"sponsor\w*[^.\n:]{0,25}:[*_\s]*(no|none|not available|n/?a)\b|"
                 r"cannot (provide |offer )?sponsor|(do|does|will) not (offer|provide|support) (visa |work visa |immigration |h-?1b )?sponsorship|"
                 r"no (visa |h-?1b |immigration )?sponsorship|not (be )?eligible for (visa )?sponsorship|"
                 r"sponsorship (is )?not (available|offered|provided|possible)|(?<!or )without (the need for )?(current or future )?"
                 r"(visa |employment |immigration )?sponsorship|"
                 # "visa sponsorship for this role is unfortunately not available", "sponsorship is not normally available"
                 r"sponsorship\b[^.\n]{0,30}\b(is|are) (unfortunately |currently |sadly |regrettably )?not (normally |currently )?"
                 r"(available|offered|provided|possible)|"
                 # "should not require, now or in the future, sponsorship", "will not require sponsorship if successful"
                 r"(should|will|must|shall) not (now or in the future,? )?require,?[^.\n]{0,40}sponsorship|"
                 # "do not consider that we would be able to sponsor", "their own right to work ... without Horder Healthcare sponsorship"
                 r"(do not|don't) consider (that )?we (would|will|could) be able to sponsor|(?<!or )without [^.\n]{0,30}\bsponsorship\b|not (currently )?sponsoring|h-?1b (visas? )?(is |are )?not (available|accepted|sponsored)|"
                 # "Do not apply for this role if you will need GM immigration sponsorship now or in the future"
                 r"do not apply\b[^.\n]{0,40}\bif you\b[^.\n]{0,30}\b(need|require)\b[^.\n]{0,40}\bsponsorship\b|"
                 # a form field about visas answered "No" or "N/A": "Visa:\nNo" (Mercy), "Visas Accepted: N/A" (Sanford)
                 r"(?:^|\n)[*_\s]*visas?(?: accepted| sponsorship)?[ \t]*:[*_\s]*(no|none|n/?a)\b|"
                 r"u\.?s\.? citizens? only|must be a u\.?s\.? citizen|(u\.?s\.?|united states) citizenship (is )?required|"
                 r"(security|secret) clearance (is )?required|"
                 # self-employed work can't be visa-sponsored: there's no employer to file
                 r"\b1099\b|independent(ly)? contract(or|ed)|" + WONT_SPONSOR + r")", re.I)
# Positive statements about sponsorship (checked only after NEG, so "no visa sponsorship" never counts)
POS = re.compile(r"(visa sponsorship (is )?(available|offered|provided|considered)|(will|can|may) sponsor|sponsorship (is )?available|"
                 r"(offer|offers|provide|provides) (visa |immigration |h-?1b |green card )?sponsorship|"
                 r"(green card|immigration|visa|h-?1b) sponsorship|international (nurse|nursing) (program|recruitment|candidates)|"
                 r"(open to|welcome) international (candidates|applicants|nurses))", re.I)
H1B_TEXT = re.compile(r"\bh-?1b\b", re.I)
GREEN_CARD_TEXT = re.compile(r"\b(eb-?[23]|green card|permanent residen(cy|ce)|immigrant visa)\b", re.I)
INTL_NURSE = re.compile(r"international (registered )?(nurse|nurses|nursing|rn)|foreign[- ]educated nurse|internationally educated nurse|"
                        r"\beb-?3\b", re.I)
J1_TEXT = re.compile(r"\bj-?1\b", re.I)
TYPES = [(re.compile(r"per diem|\bprn\b", re.I), "Per diem"), (re.compile(r"part[- ]time", re.I), "Part time"),
         (re.compile(r"full[- ]time", re.I), "Full time")]
ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
PAY = re.compile(r"\$\s?(\d{1,3}(?:,\d{3})+|\d+(?:\.\d{1,2})?)\s*(?:-|–|—|to)\s*\$?\s?(\d{1,3}(?:,\d{3})+|\d+(?:\.\d{1,2})?)")

HOURLY_RATE = re.compile(r"\$\s?(\d{2,3}(?:\.\d{1,2})?)\s*(?:/|per|an|a)\s*(?:hr|hour)\b", re.I)


def find_pay(text, title=""):
    """Return (pay label, annual minimum or None). A rate in the title ("RN ICU Traveler $65/hr") wins over the ad text."""
    if (m := HOURLY_RATE.search(title or "")) and 20 <= float(m.group(1)) <= 200:
        rate = float(m.group(1))
        return f"${rate:,.2f} an hour".replace(".00 ", " "), int(rate * 2080)
    for m in PAY.finditer(text or ""):
        lo, hi = (float(x.replace(",", "")) for x in m.groups())
        if lo <= 0 or hi < lo or hi > 4 * lo:
            continue  # a placeholder band like "$15 – $130 an hour" says nothing about this job
        if hi < 300 and lo > 120:
            continue  # not a believable hourly wage (usually a per-visit or per-shift rate)
        if hi < 300:  # hourly
            if lo < 15:
                continue
            return f"${lo:,.0f} – ${hi:,.0f} an hour", int(lo * 2080)
        if lo < MIN_ANNUAL_PAY:
            continue
        return f"${lo / 1000:,.0f}k – ${hi / 1000:,.0f}k", int(lo)
    return "", None


MIN_ANNUAL_PAY = 30000  # below this it's a monthly, weekly or misparsed figure, not a nurse's yearly pay


def pay_is_bad(label):
    """A stored pay label the rules above would reject: a band wider than 4 to 1, or under the yearly floor."""
    nums = [float(x.replace(",", "")) for x in re.findall(r"\$([\d,.]+)", label or "")]
    if len(nums) == 2 and (nums[0] <= 0 or nums[1] > 4 * nums[0]):
        return True
    low = pay_min_of(label)
    return low is not None and low < MIN_ANNUAL_PAY


def pay_min_of(label):
    """Annual minimum from a stored pay label."""
    m = re.match(r"\$([\d,]+)(k?)", label or "")
    if not m:
        return None
    n = float(m.group(1).replace(",", ""))
    return int(n * 1000) if m.group(2) else int(n * 2080) if "hour" in label else int(n)



def quote(rx, text):
    """The sentence in the ad that triggered a match, for showing as evidence."""
    m = rx.search(text or "")
    if not m:
        return ""
    start = max(text.rfind(".", 0, m.start()), text.rfind("\n", 0, m.start())) + 1
    end_ = min([i for i in (text.find(".", m.end()), text.find("\n", m.end())) if i != -1] or [len(text)])
    return re.sub(r"\s+", " ", text[start:end_ + 1]).strip()[:220]



# Other countries. Names that are also US places stay out of the title check (London KY, Peru IN, Poland OH, Georgia).
_COUNTRIES = (r"singapore|india|canada|united kingdom|ireland|germany|deutschland|france|spain|italy|netherlands|belgium|china|"
              r"japan|korea|australia|new zealand|brazil|(?<!new )mexico|argentina|philippines|south africa|romania|bulgaria|"
              r"hungary|czech\w*|serbia|ukraine|taiwan|malaysia|thailand|colombia|chile|austria|switzerland|sweden|denmark|"
              r"norway|finland|portugal|greece|turkey|t[uü]rkiye|saudi arabia|saudi|united arab emirates|uae|qatar|egypt|kenya|nigeria|"
              r"ghana|south korea|vietnam|indonesia|slovakia|croatia|lithuania|latvia|estonia|slovenia|"
              r"emea|apac|latam|europe|beijing|shanghai|guangzhou|shenzhen|tokyo|osaka|seoul|munich|frankfurt|madrid|"
              r"barcelona|milan|warsaw|budapest|bucharest|belgrade|toronto|montreal|mumbai|bangalore|"
              r"bengaluru|hyderabad|chennai|manila|sydney|tel aviv|são paulo|sao paulo|buenos aires|mexico city|m/w/d")
# Also US places, so only in a location that names no US state: London KY, Poland OH, Melbourne FL, Vancouver WA, Israel (Beth Israel)
NON_US = re.compile(r"\b(" + _COUNTRIES + r"|israel|uk|london|poland|peru|melbourne|vancouver)\b", re.I)
NON_US_TITLE = re.compile(r"\b(" + _COUNTRIES + r")\b", re.I)
# Workday country prefixes: "CHN-Client", "DEU-Remote", "AUS-Client", "JPN-Tokyo-Hybrid"
ISO3_PREFIX = re.compile(r"^(ARE|ARG|AUS|AUT|BEL|BGR|BRA|CAN|CHE|CHL|CHN|COL|CZE|DEU|DNK|EGY|ESP|EST|FIN|FRA|GBR|GRC|HRV|HUN|IDN|"
                         r"IND|IRL|ISR|ITA|JPN|KOR|LTU|LVA|MDA|MEX|MYS|NLD|NOR|NZL|PHL|POL|PRT|ROU|SAU|SGP|SRB|SVK|SVN|SWE|THA|"
                         r"TUR|TWN|UKR|VNM|ZAF)-")


def is_foreign(loc, title=""):
    """True when the location or title places the job outside the US. Locations naming a US state are trusted."""
    loc = loc or ""
    if ISO3_PREFIX.match(loc.strip()):
        return True
    if NON_US.search(loc) and not find_state(loc):
        return True
    return bool(NON_US_TITLE.search(title or ""))

MAX_FEED_AGE_DAYS = 365  # employer boards keep "evergreen" ads up for years; past a year they're stale


def stale_feed_post(j):
    posted = j.get("posted") or ""
    return bool(ISO_DATE.match(posted)) and (datetime.now(timezone.utc).date() - datetime.fromisoformat(posted).date()).days > MAX_FEED_AGE_DAYS


# ---------- what the ad says about sponsorship ----------

# A clear offer. Bare phrases ("visa sponsorship", "Sponsorship Available:") are not offers: they're often a heading or a form
# label whose answer is "No". Checked only after NEG, and only in a sentence with no negative word near it.
OFFER = re.compile(
    r"(visa |immigration |green card |eb-?3 |h-?1b )?sponsorship (is )?(available|offered|provided|considered)\b(?![*_\s]*:)"
    r"|\b(will|can|may) (consider |provide |offer )?(visa |immigration |green card |h-?1b |eb-?3 )?sponsor"
    r"|\b(offer|offers|provide|provides|offering|providing) (the opportunity for |full )?((visa|immigration|h-?1b|green card|eb-?3|tn|and|or)[ ,/]+)*sponsorship"
    r"|\binternational (registered )?(nurse|nursing|rn)s? (program|recruitment)"
    r"|\bwe (proudly |gladly )?sponsor\w* [^.\n]{0,40}(visas?|green cards?|h-?1b|eb-?3)\b"
    r"|sponsor\w*[^.\n:]{0,25}:[*_\s]*(yes|available)\b"
    # "This position is eligible for sponsorship", "This position may be eligible for visa sponsorship and candidates
    # requiring sponsorship are welcome to apply", "This role is eligible for TN sponsorship" (the job, not a course)
    r"|\b(position|role|job|opportunity) (is|may be) eligible for ((visa|immigration|employment|work|h-?1b|green card|eb-?3|tn|and|or)[ ,/]+)*"
    r"sponsorship\b(?! (of|for|to)\b)"
    r"|\bvisa sponsorship opportunit(y|ies) (is |are )?available\b"
    r"|\baccepts? (h-?1b|eb-?3)( visas?| transfers?)\b", re.I)
# "Sponsor" with no visa in it: a licence, course or exam the employer pays for ("Overlake Hospital will sponsor this
# licensure upon hire", "provides sponsorship for the cost of the CNA course", "a Perioperative Nursing Sponsorship
# Opportunity", "CNA school sponsorship available (ask us!)") or the company running a drug trial ("will provide sponsor-side clinical operations support"). Never an offer.
_TRAINING = r"(licen[sc]\w*|certificat\w*|registration|courses?|class(es)?|tuition|training|exams?|education|degrees?|trials?|stud(y|ies))\b"
SPONSORS_OTHER = re.compile(r"\bsponsor-side\b|\bsponsor(s|ed|ing|ship)?( for| of)?( the| this| that| your| an?)?( costs?( of| for)?( the| an?)?)?"
                            r"( [\w-]+){0,2} " + _TRAINING + r"|\b(perioperative|education|training|course|class|tuition|school|schooling)( nurs\w+)? sponsorship\b", re.I)
VISA_WORD = re.compile(r"\bvisas?\b|immigra|green card|\bh-?1b\b|\beb-?[23]\b|\bj-?1\b|\btn\b|permanent residen|work permit|\blmia\b|"
                       r"\b(482|186|494)\b|certificates? of sponsorship|\bcos\b|skilled worker|\btier 2\b|overseas|international", re.I)


def sponsors_other(sentence):
    """True when the sentence is about sponsoring something other than a person's visa."""
    return bool(SPONSORS_OTHER.search(sentence)) and not VISA_WORD.search(sentence)


# TN status is only for citizens of Canada and Mexico (8 CFR 214.6), so an ad that offers nothing else is not an offer to
# every nurse: it is kept apart ("offers_tn"), shown to members with that limit, and never the reason a job is listed.
# The state is never read as the visa: "Memphis, TN. Visa sponsorship available", "Nashville, TN visa sponsorship"
TN_OFFER = re.compile(r"(?<!, )(?<!,)\bTN[- ]?1? (visas?|sponsorship|status)\b")
TN_TITLE = re.compile(r"(^|[^\w\s]\s*|\bnurses? |\brn )TN[- ]?1? (visas?|sponsorship|status)\b|\bTN-1\b", re.I)  # not "Memphis TN Visa ..."
OTHER_ROUTE = re.compile(r"\bh-?1b\b|\beb-?[23]\b|green card|immigrant visa|permanent residen|\bj-?1\b", re.I)
# Only welcomes overseas nurses, without offering a visa: shown as a note, never a reason to list (same as other countries)
WELCOME = re.compile(r"\b(open to|welcome|welcomes|welcoming) international (candidates|applicants|nurses)", re.I)
# In a job title these are an offer on their own: "International Registered Nurse - EB3 Green Card Sponsorship"
TITLE_OFFER = re.compile(r"visa sponsorship|green card sponsorship|\beb-?3\b|\binternational (registered )?(nurse|rn)s?\b", re.I)
NEAR_NEGATIVE = re.compile(r"\b(not|no|unable|cannot|can't|won't|without|ineligible|n/a)\b|n't\b", re.I)
MENTIONS_SPONSOR = re.compile(r"sponsor", re.I)


def read_sponsorship(text, title=""):
    """What the ad says about visa sponsorship: ('refuses' | 'offers' | 'offers_tn' | 'unclear' | 'none', the sentence to
    quote).

    'offers_tn': the only sponsorship offered is TN, for citizens of Canada and Mexico.

    'unclear' means the ad mentions sponsorship but not as a clear offer: the job may still be shown on the strength
    of the employer's visa filings, but the ad is never quoted as proof and never makes the job Confirmed by itself."""
    full = f"{title or ''}\n{text or ''}"
    if NEG.search(full):
        return "refuses", quote(NEG, full)
    body, tn = text or "", ""
    if title and TITLE_OFFER.search(title) and not NEAR_NEGATIVE.search(title):
        said = re.sub(r"\s+", " ", title).strip()[:220]
        if not TN_TITLE.search(title) or OTHER_ROUTE.search(title):
            return "offers", said
        tn = said
    for m in OFFER.finditer(body):
        start = max(body.rfind(".", 0, m.start()), body.rfind("\n", 0, m.start())) + 1
        stop = body.find("\n", m.end())
        nxt = body[stop + 1:stop + 60] if stop != -1 else ""
        sentence = quote(OFFER, body[start:])
        if sponsors_other(sentence):
            continue
        if not NEAR_NEGATIVE.search(sentence) and not re.match(r"[*_\s]*(no|none|n/a)\b", nxt, re.I):
            if TN_OFFER.search(sentence) and not OTHER_ROUTE.search(sentence):
                tn = tn or sentence
                continue
            return "offers", sentence
    if tn:
        return "offers_tn", tn
    return ("unclear", "") if MENTIONS_SPONSOR.search(full) else ("none", "")
