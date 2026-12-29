"""What differs by country: local job titles, regions, and how an employer's name is found on its register.

Everything else (the ad reader, evidence, the brain, the gate) is shared. Country(cc) gives:
  match(title, region)        the role from roles.json for a local title ("RMN", "Enrolled Nurse", "PSW"...)
  region_of(*texts)           state, province or nation code from a location
  register_entry(name, region, title, text)   the employer's entry on the UK register or Canada LMIA list
"""
import html
import re

from onise import doctors
from onise.paths import CONFIG, load_json
from onise.registers import ca_lmia, uk_register
from onise.roles import Roles
from onise.rules import EXCLUDE_TITLE

# Local nursing titles, mapped to the role keys in config/roles.json. Checked before the US title terms.
ALIASES = {
    "all": [
        (r"\b(rmn|registered mental health nurse|mental health nurse|registered psychiatric nurse)\b", "Mental Health Nurse"),
        (r"\b(ward sister|sister|ward manager|nurse unit manager|\bnum\b|clinical nurse manager|nurse in charge|charge nurse|team leader nurse)\b", "Charge Nurse"),
        (r"\b(scrub|anaesthetic|anesthetic|recovery|theatre|perioperative|operating (theatre|room)) (nurse|practitioner|rn)\b", "Theatre Nurse"),
        (r"\b(rgn|registered general nurse|clinical nurse|staff nurse|registered nurse|\brn\b|nurse)\b", "Registered Nurse"),
    ],
    "uk": [(r"\bnursing associate\b|\bnurse associate\b", "Nursing Associate"),
           (r"\b(healthcare assistant|health care assistant|\bhca\b|care assistant|care worker|support worker)\b", "Healthcare Assistant")],
    "ca": [(r"\b(registered practical nurse|licensed practical nurse|\blpn\b|infirmi[eè]re? auxiliaire)\b", "Nursing Associate"),
           (r"\b(personal support worker|\bpsw\b|health care aide|healthcare aide|\bhca\b|continuing care assistant|\bcca\b|"
            r"pr[ée]pos[ée] aux b[ée]n[ée]ficiaires|\bpab\b|resident care aide|care aide)\b", "Healthcare Assistant"),
           (r"\binfirmi[eè]re?s?( clinicienne)?\b", "Registered Nurse")],
    "au": [(r"\benrolled nurse\b|^en\b|\ben\s*[-–]", "Nursing Associate"),
           (r"\b(assistant in nursing|\bain\b|personal care (worker|assistant)|aged care worker|care worker|support worker)\b", "Personal Care Aide")],
    "ie": [(r"\b(health care assistant|healthcare assistant|\bhca\b|care assistant|multi.?task attendant|support worker)\b",
            "Healthcare Assistant")],
    "nz": [(r"\bregistered\s*(nurses?\s*)?(/|\bor\b|\band\b|&)\s*enrolled nurses?\b", "Registered Nurse"),
           (r"\benrolled nurse\b|^en\b|\ben\s*[-–]", "Nursing Associate"),
           (r"\b(health care assistant|healthcare assistant|\bhca\b|caregiver|care giver|support worker|kaiāwhina|kaiawhina)\b",
            "Personal Care Aide")],
}
NOT_NURSING = re.compile(r"\b(dental|veterinary|vet|nursery|student|apprentice\w*|trainee|graduate programme|cadet|"
                         r"midwi\w*|doctor|physician|pharmacist|physio\w*|occupational therapist|paramedic)\b", re.I)
# New Zealand (owner, 2026-12-20): midwives are listed too, as the nurse-midwife role shown as "Midwife"; a midwifery
# assistant or support worker is not a midwife
NZ_MIDWIFE = re.compile(r"\bmidwi(fe|ves|fery)\b", re.I)
NZ_NOT_MIDWIFE = re.compile(r"\b(assistant|support|graduate programme|graduate program|new grad\w*|apprentice\w*|kaiāwhina|kaiawhina|student|trainee|cadet|administrator|"
                            r"coordinator of bookings|receptionist)\b", re.I)
NURSE_OR_MIDWIFE = re.compile(r"\bnurse\s*(/|\bor\b|\band\b|&)\s*midwi(fe|ves)\b", re.I)
# Ontario and Manitoba call practical nurses RPNs; the western provinces use RPN for registered psychiatric nurses
RPN_PSYCH = {"BC", "AB", "SK", "MB"}

LABELS = {
    "uk": {"Perioperative (OR) nurse": "Theatre nurse", "Emergency (ER) nurse": "Emergency (A&E) nurse",
           "Pediatric nurse": "Paediatric nurse", "Labor and delivery or maternity nurse": "Maternity nurse",
           "Psychiatric nurse": "Mental health nurse", "Med-surg nurse": "Ward nurse (medical or surgical)",
           "Charge nurse or nurse manager": "Ward sister or charge nurse", "Immunization nurse": "Immunisation nurse",
           "Long-term care nurse": "Care home nurse", "ICU nurse": "Critical care (ICU) nurse"},
    "ca": {"Licensed practical nurse": "Practical nurse (LPN or RPN)", "Nursing assistant": "Health care aide or PSW",
           "Personal care aide or caregiver": "Health care aide or PSW", "Psychiatric nurse": "Mental health or psychiatric nurse"},
    "au": {"Licensed practical nurse": "Enrolled nurse", "Nursing assistant": "Assistant in nursing or aged care worker",
           "Personal care aide or caregiver": "Assistant in nursing or aged care worker", "Pediatric nurse": "Paediatric nurse",
           "Labor and delivery or maternity nurse": "Maternity nurse", "Long-term care nurse": "Aged care nurse",
           "Perioperative (OR) nurse": "Perioperative (theatre) nurse", "Psychiatric nurse": "Mental health nurse",
           "Emergency (ER) nurse": "Emergency nurse", "Charge nurse or nurse manager": "Nurse unit manager or team leader"},
    "ie": {"Perioperative (OR) nurse": "Theatre nurse", "Emergency (ER) nurse": "Emergency department nurse",
           "Pediatric nurse": "Children's nurse", "Labor and delivery or maternity nurse": "Midwife or maternity nurse",
           "Psychiatric nurse": "Psychiatric nurse (RPN)", "Charge nurse or nurse manager": "Clinical nurse manager",
           "Long-term care nurse": "Nursing home nurse", "ICU nurse": "Critical care (ICU) nurse"},
    "ae": {"Pediatric nurse": "Paediatric nurse", "Labor and delivery or maternity nurse": "Maternity nurse",
           "Perioperative (OR) nurse": "Operating theatre nurse", "Emergency (ER) nurse": "Emergency nurse",
           "Charge nurse or nurse manager": "Charge nurse or head nurse", "Licensed practical nurse": "Practical nurse"},
    "nz": {"Nurse midwife": "Midwife", "Licensed practical nurse": "Enrolled nurse", "Nursing assistant": "Health care assistant",
           "Personal care aide or caregiver": "Health care assistant or caregiver", "Pediatric nurse": "Paediatric nurse",
           "Labor and delivery or maternity nurse": "Maternity nurse", "Long-term care nurse": "Aged care nurse",
           "Perioperative (OR) nurse": "Perioperative (theatre) nurse", "Psychiatric nurse": "Mental health nurse",
           "Emergency (ER) nurse": "Emergency nurse", "Charge nurse or nurse manager": "Charge nurse manager"},
}

# Indeed often names the employer only as "NHS" or "NHS Scotland"; the ad text names the trust or health board
GENERIC_NHS = re.compile(r"^(nhs|nhs scotland|nhs wales|nhs england|nhs jobs|hsc|health and social care trust|nhs professionals)$", re.I)
NHS_BODY = re.compile(r"(?:(?:[A-Z][\w'’&.,-]*|and|of|the|upon|on|in|&)\s){1,10}?(?:NHS (?:Teaching |Foundation )*Trust|"
                      r"University Health Board|Teaching Health Board|Health Board|Health and Social Care Trust|Health & Social Care Trust)|"
                      r"NHS [A-Z][\w&]*(?: [A-Z][\w&]*| and){0,4}")
# Northern Ireland's trusts usually appear only as initials in the title ("SEHSCT - Diabetes Specialist Nurse")
NI_TRUSTS = {"BHSCT": "Belfast Health and Social Care Trust", "NHSCT": "Northern Health and Social Care Trust",
             "SEHSCT": "South Eastern Health and Social Care Trust", "SHSCT": "Southern Health and Social Care Trust",
             "WHSCT": "Western Health and Social Care Trust"}

NHS_NAME = re.compile(r"\bNHS\b|Health Board|Health (and|&) Social Care Trust", re.I)
NHS_GENERIC = {"nhs", "foundation", "trust", "university", "teaching", "the", "and", "of", "&", "partnership"}
_NHS_INDEX = {}


def nhs_words(name):
    """The kind of body (trust, board or other) and its distinctive words; "hospital" and "hospitals" count as one word."""
    low = name.lower().replace("’", "'").replace("'s", "")
    kind = "trust" if "trust" in low else "board" if "board" in low else "other"
    words = re.sub(r"[^a-z0-9& ]", " ", low).replace("hospitals", "hospital").split()
    return kind, frozenset(w for w in words if w not in NHS_GENERIC)


def nhs_lookup(name):
    """NHS bodies whose names in ads differ from the register in the generic words only ("Chelsea and Westminster
    Hospital NHS Foundation Trust" is registered as "Chelsea & Westminster NHS Foundation Trust"). The distinctive
    words must match exactly and point to one register entry, or there is no match."""
    if not _NHS_INDEX:
        groups = {}
        for e in uk_register._load()["emp"].values():
            if NHS_NAME.search(e["name"]):
                groups.setdefault(nhs_words(e["name"]), []).append(e)
        _NHS_INDEX.update({k: v[0] for k, v in groups.items() if len(v) == 1 and k[1]})
    return _NHS_INDEX.get(nhs_words(name)) if NHS_NAME.search(name) else None


POSTCODE = re.compile(r"(([A-Z]{1,2})\d[A-Z\d]?)\s*\d[A-Z]{2}")   # group 1: the district (CH65), group 2: the area (CH)
# A location's first part that is not one town: a building, several places, or a note ("317 01 Freeman Hospital",
# "Winchester and Andover", "Various Sites please see Vacancy Site details", "And surrounding areas")
NOT_A_TOWN = re.compile(r"\d|\b(hospital|health cent|medical cent|surgery|practice|clinic|house|sites?|various|surrounding|"
                        r"locations?|across|please|see|county|co\.?|united kingdom)\b|&| and |/|\bor\b", re.I)
COUNTRY_NAME = re.compile(r"AU|NZ|CA|AE|UK|GB|United Kingdom|Australia|New Zealand|Canada|United Arab Emirates", re.I)
TWO_WORD_PLACES = {"brighton and hove", "barking and dagenham", "hammersmith and fulham", "kensington and chelsea", "weymouth and portland"}
LOWER_IN_TOWNS = {"on", "under", "upon", "le", "in", "by", "the", "de", "la", "en", "sub", "next", "of", "super"}


def town_case(name):
    """A town written in capitals, in its usual capitals ("SOUTHEND-ON-SEA" -> "Southend-on-Sea", "ST. AUSTELL" ->
    "St. Austell"). Names not in capitals are left as they are."""
    if not name.isupper():
        return name
    parts = re.split(r"([\s-]+)", name.lower())
    return "".join(w if i and w in LOWER_IN_TOWNS else w[:1].upper() + w[1:] for i, w in enumerate(parts))


# GP practices, care homes and the like share names across towns ("Central Surgery" in Rugby and "The Central Surgery"
# in Barton-upon-Humber are two practices)
LOCAL_EMPLOYER = re.compile(r"surgery|medical (centre|center|practice|group)|health cent(re|er)|practice(?! plus)|clinic\b|dental|"
                            r"pharmacy|care home|nursing home|\bhouse\b|\blodge\b|\bmanor\b", re.I)


def _plain(s):
    return " " + " ".join(re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).split()) + " "


def licence_is_here(entry, employer, location="", text=""):
    """UK: a register entry found by name counts for a local employer (a GP practice, a care home) only when the
    register's town or county is in the job's location or its ad, not counting the employer's own name ("St Helens
    Medical Centre" on the Isle of Wight is not the one in St Helens). Larger employers work across many places."""
    if not (LOCAL_EMPLOYER.search(employer) or LOCAL_EMPLOYER.search(entry.get("name", ""))):
        return True
    where = _plain(location) + _plain(text).replace(_plain(employer), " ").replace(_plain(entry.get("name", "")), " ")
    return any(p.strip() and p in where for p in (_plain(entry.get("town")), _plain(entry.get("county"))))


class Country:
    def __init__(self, cc):
        cc = cc.lower()
        conf = load_json(CONFIG / "countries.json").get(cc, {}) if cc != "us" else {}
        self.cc, self.site, self.pipe = cc, conf.get("site", {}), conf.get("pipeline", {})
        self.regions = self.site.get("regions", {})
        self.by_name = {v.lower(): k for k, v in self.regions.items()}
        # counties, council areas and postcode areas -> region, for locations that don't name it ("EDINBURGH, MIDLOTHIAN")
        places = (load_json(CONFIG / cc / "places.json") or {}) if (CONFIG / cc / "places.json").exists() else {}
        self.places = {n.lower(): code for code, names in places.get("places", {}).items() for n in names}
        self.postcodes = {a: code for code, areas in places.get("postcodes", {}).items() for a in areas}
        self.districts = {d: code for code, ds in places.get("districts", {}).items() for d in ds}
        self.towns = {t.lower() for t in places.get("towns", [])}
        self.roles = Roles()
        self.aliases = [(re.compile(rx, re.I), key) for rx, key in ALIASES.get(cc, []) + (ALIASES["all"] if cc != "us" else [])]

    def label(self, role):
        return LABELS.get(self.cc, {}).get(role["label"], role["label"])

    def region_of(self, *texts):
        """Region code from 'City, ON, CA' style text or a region name anywhere in it."""
        for i, text in enumerate(texts):
            parts = [p.strip() for p in str(text or "").split(",")]
            for p in parts[1:]:
                if p.upper() in self.regions:
                    return p.upper()
            if i == 0 and (found := self._code(parts)):   # the location only
                return found
            if i == 0 and (found := self._place(parts)):   # the location only, never a sentence of the ad
                return found
            low = str(text or "").lower()
            for name, code in self.by_name.items():
                if re.search(r"\b" + re.escape(name) + r"\b", low):
                    return code
        return ""

    def _code(self, parts):
        """A region's code where some careers sites put it: "Forbes, AU-NSW, AU", "VIC - Melbourne, Fitzroy", "SA, Australia",
        "Moncton (NB)"."""
        found = [m[1] for p in parts if (m := re.fullmatch(self.cc.upper().replace("UK", "GB") + r"-([A-Z]{2,3})", p))]
        if m := re.match(r"([A-Z]{2,3}) - \S", parts[0]):
            found.append(m[1])
        if len(parts) == 2 and COUNTRY_NAME.fullmatch(parts[1]):
            found.append(parts[0])
        if m := re.search(r"\(([A-Z]{2})\)$", parts[0]):
            found.append(m[1])
        return next((f for f in found if f in self.regions), "")

    def _place(self, parts):
        """The region of a county, council area or postcode named as a whole part of a location ("SUTTON, SURREY" is
        in Surrey, England). Empty when none is known or two parts disagree."""
        found = set()
        for p in parts:
            if code := self.places.get(p.lower()):
                found.add(code)
            elif m := POSTCODE.fullmatch(p.upper()):
                if code := self.districts.get(m.group(1)) or self.postcodes.get(m.group(2)):
                    found.add(code)
        return found.pop() if len(found) == 1 else ""

    def town(self, location):
        """The town from a location's first part ("READING, BERKSHIRE, United Kingdom" -> "Reading"), or "" when that
        part is a county or region, a building, several places or a note: the job then shows its location as written."""
        first = html.unescape((location or "").split(",")[0]).strip()
        code = re.match(r"([A-Z]{2,3}) - (?=\S)", first)   # "VIC - Melbourne"
        first = first[code.end():] if code and code[1] in self.regions else first
        code = re.search(r"\s*\(([A-Z]{2})\)$", first)   # "Moncton (NB)"
        first = first[:code.start()] if code and code[1] in self.regions else first
        low = first.lower()
        if first in self.regions or COUNTRY_NAME.fullmatch(first):   # "SA, Australia", "United Arab Emirates"
            return ""
        if not first or (low in self.places and low not in self.towns) or low in self.by_name:
            return ""
        if NOT_A_TOWN.search(first) and low not in TWO_WORD_PLACES:
            return ""
        return town_case(first)

    def city_of(self, city, location):
        """The town a job search gave with a job ("LEEDS" -> "Leeds"), unless it is only the region or the country
        ("SA" for "SA, Australia"): then the location's own town, if it has one."""
        if not city or city.upper() in self.regions or COUNTRY_NAME.fullmatch(city):
            return self.town(location)
        return town_case(city)

    def match(self, title, region=""):
        if self.cc == "us":
            return self.roles.match(title)
        if self.cc in ("au", "nz", "ae", "ie"):   # doctors (onise/doctors.py): their own family, judged and written apart
            doctor = doctors.match(title, self.cc)
            if doctor:
                return doctor
        if self.cc == "nz" and NZ_MIDWIFE.search(title) and not NZ_NOT_MIDWIFE.search(title) \
                and not NURSE_OR_MIDWIFE.search(title) and not EXCLUDE_TITLE.search(title.lower()):
            return self.roles.all["Nurse Midwife"]
        # a job for a nurse or a midwife is a nurse's job too: "Registered Nurse/Midwife", "Clinical Nurse/Midwife -
        # Remote" (NT Health), "Nurse or Midwife Unit Manager"; a midwife-only title stays out
        title = NURSE_OR_MIDWIFE.sub("Nurse", title)
        t = title.lower()
        if NOT_NURSING.search(t) or EXCLUDE_TITLE.search(t):
            return None
        role = self.roles.match(title)
        # a US title term wins when it names a specialty or role beyond a plain nurse (nurse practitioner, ICU nurse...)
        if role and role["uk"] not in ("Registered Nurse", "Staff Nurse"):
            return role
        if self.cc == "ca" and re.search(r"\brpn\b", t):
            key = "Mental Health Nurse" if region in RPN_PSYCH and "practical" not in t else "Nursing Associate"
            return self.roles.all[key]
        for rx, key in self.aliases:
            if rx.search(t):
                if key == "Registered Nurse":
                    return self.roles.match("registered nurse " + t) or self.roles.all[key]
                return self.roles.all[key]
        return role

    def register_entry(self, name, region="", title="", text=""):
        """(entry, employer name to show) from the country's register, or (None, name)."""
        if self.cc == "ca":
            return ca_lmia.lookup(name, region or None), name
        if self.cc != "uk":
            return None, name

        def look(n):
            bare = re.sub(r"\s+NHS( Teaching| Foundation)* Trust$", "", n.strip(), flags=re.I)
            return uk_register.lookup(n) or nhs_lookup(n) or (uk_register.lookup(bare) if bare != n.strip() else None)

        if not GENERIC_NHS.match(name):
            return look(name), name
        # "NHS" or "NHS England" on Indeed usually means a trust: look for the trust named in the ad
        found = (m.group(0).strip().rstrip(",.").split() for m in NHS_BODY.finditer(text or ""))
        names = dict.fromkeys(" ".join(w[i:]) for w in found for i in range(max(1, len(w) - 2)))
        names = {**{NI_TRUSTS[k]: 1 for k in NI_TRUSTS if re.search(r"\b" + k + r"\b", f"{title} {(text or '')[:500]}")}, **names}
        for n in names:
            sp = look(n)
            if sp:
                return sp, (sp["name"] if sp["name"] != sp["name"].upper() else n)
        return look(name), name
