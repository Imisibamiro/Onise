"""Job titles: which titles are one of our roles, and which specialty."""
import json
import re
from pathlib import Path

from onise.rules import EXCLUDE_TITLE

CONFIG = Path(__file__).parent / "config"

# "OR" is the operating room; "or" is a word ("LPN or RN", "8 or 12 hour shifts") or a state ("Corvallis, OR").
_NURSE = r"(rns?|registered nurses?|nurses?|circulat\w*|scrub|charge|staff|manager|clinical|team|specialty|surg\w*)\b"
_CREDENTIAL = r"(rn|lpn|lvn|cna|np|pa|md|do|rt|rd|gn|bsn|asn|adn|msn|crna|aprn|lcsw|lmsw|nurse|nurses)"
_AFTER_OR = re.compile(r"\s*($|[-\u2013\u2014/(),|:]|i{1,3}\b|\d|" + _NURSE + r"|float|full|part|days?|nights?|evenings?|per diem|prn|weekend)", re.I)


def _operating_room(title, m):
    """Whether this "or" in a title is the operating room."""
    word, before, after = m.group(), title[:m.start()], title[m.end():]
    if word == "or":
        return False
    if re.search(r"\b" + _CREDENTIAL + r"\)?\s+$", before, re.I) and re.match(r"\s+\(?" + _CREDENTIAL + r"\b", after, re.I) \
            and not re.match(r"\s+(nurse|rn)s?\b", after, re.I):
        return False   # "RN OR LPN"
    if word == "Or" or title.upper() == title:   # capitals say nothing here: only beside the nurse ("OR RN II", "RN OR", "RN - OR")
        return bool((re.match(r"\s*[-(]?\s*$", before) and re.match(r"\s+" + _NURSE, after, re.I))
                    or (re.search(r"\b(rn|nurse)\)?\s*[-\u2013,(/|]?\s*$", before, re.I) and _AFTER_OR.match(after)
                        and not re.match(r"\s+" + _CREDENTIAL + r"\b", after, re.I)))
    city = re.search(r"([A-Z][a-z]+)\.?,\s*$", before)   # "Corvallis, OR", not "Registered Nurse, OR" or "Surgery, OR"
    if city and not re.fullmatch(r"(?i)nurse|room|surgery|surgical|procedural|services|center|perioperative", city[1]) \
            and re.match(r"\s*($|[-\u2013|)(]|\d{5})", after):
        return False
    return True


def title_words(title):
    """The title in lower case, with "or" left only where it is the operating room, and "maternity leave" or "maternity
    cover" (why the job is open, not what it is) taken out."""
    t = re.sub(r"\bor\b", lambda m: m.group() if _operating_room(title, m) else "/", title, flags=re.I).lower()
    return re.sub(r"\b(\w+ )?maternity[ -](leave|cover\w*|contract|absence|relief|locum)\b( cover)?", " ", t)


_ICU = (r"(\w?[mstc]?icu\d?|cvicu|ccu|critical care|intensive care)\b"
        r"(?!(\s*unit)?\s*(\(icu\))?[ -]*(step[ -]?down|intermediate))")
# roles that keep their own name when the title also says ICU or OR ("Critical Care Float Pool", "Oncology ICU")
_FLOATS = r"travel\w*|float|resource (pool|team)"
SPECIALTIES = [
    (r"\b(emergency|er|ed)\b", "Emergency Nurse"),
    (r"\b(labor|labour|l ?& ?d|special delivery|mother baby|postpartum|antepartum|maternity|obstetric)\b", "Labour and Delivery Nurse"),
    # before the body systems: "Orthopedics OR Circulator", "Cardiovascular OR", "Level 2 Trauma Operating Room"
    (r"^(?!.*\b(" + _FLOATS + r")\b).*\b(operating room|or|circulator)\b", "Theatre Nurse"),
    # "Trauma Neuro ICU", "Neuro/Surgical ICU" and "ICU Med/Surg" are ICU jobs; "ICU Stepdown" isn't, and a cardiac or
    # oncology ICU keeps that name (the site's Specialty filter shows it under both)
    (r"^(?!.*\b(cardiac|cardio\w*|cvicu|cath lab|pediatric|paediatric|neonatal|picu|pcicu|nicu|oncology|hematology|bmt|step[ -]?down|pcu|imcu|progressive care|" + _FLOATS +
     r")\b).*\b" + _ICU, "Intensive Care Nurse"),
    (r"\b(med[ /-]?surg\w*|medical[ -]surgical|surgical unit|inpatient surgical|telemetry|tele|progressive care|pcu|"
     r"step[ -]?down|orthopa?edic\w*|ortho|joint replacement|neuro\w*|observation unit)\b", "Medical Surgical Nurse"),
    (r"\b(oncology|chemo\w*|hematology|bmt)\b", "Oncology Nurse"),
    (r"\b(cardiac|cardiovascular|cath lab|cvicu|electrophysiology)\b", "Cardiac Nurse"),
    (r"\b(wound|ostomy)\b", "Wound Care Nurse"),
    (r"\b(immuniz\w*|immunis\w*|vaccin\w*|flu clinic)\b", "Immunisation Nurse"),
    (r"\b(screening)\b", "Health Screening Nurse"),
    (r"\b(skilled nursing|long[- ]term care|nursing home|snf|ltc)\b", "Long Term Care Nurse"),
    (r"\b(dialysis|hemodialysis|nephrology)\b", "Dialysis Nurse"),
    (r"\b(infusion)\b", "Infusion Nurse"),
    (r"\b(hospice|palliative)\b", "Hospice Nurse"),
    (r"\btravel (clinic|medicine|health)\b", "Travel Health Nurse"),
    (r"\b(travel\w*|float|resource (pool|team))\b", "Travel Nurse"),
    (r"\b(nicu|neonatal)\b", "Paediatric Nurse"),   # "Neonatal Intensive Care Unit", the same job as "NICU RN"
    (r"\b(icu|critical care|intensive care|micu|sicu|cvicu)\b", "Intensive Care Nurse"),
    (r"\b(perioperative|surgical services|pacu|periop)\b", "Theatre Nurse"),
    (r"\b(pediatric|paediatric|picu|pcicu|nicu|children)\b", "Paediatric Nurse"),
    (r"\b(psychiatric|psych|behavioral health|mental health)\b", "Mental Health Nurse"),
    (r"\b(home health|home care|visiting)\b", "District Nurse"),
    (r"\b(school)\b", "School Nurse"),
    (r"\b(ambulatory|clinic|primary care|outpatient|physician practice)\b", "Practice Nurse"),
    (r"\b(infection)\b", "Infection Prevention and Control Nurse"),
    (r"\b(occupational|employee health)\b", "Occupational Health Nurse"),
    (r"\b(research)\b", "Clinical Research Nurse"),
    (r"\b(public health)\b", "Public Health Nurse"),
    # last: a trauma job that names nothing else ("Trauma RN"). Trauma wards ("Inpatient Trauma", "Acute Care Trauma
    # Unit", "General Surgery/Trauma") are not the emergency department: they stay Registered nurse
    (r"^(?!.*\b(inpatient|acute|surg\w*|intermediate|imc|unit|floor|ward)\b).*\btrauma\b", "Emergency Nurse"),
]


class Roles:
    def __init__(self):
        self.all = {r["uk"]: r for r in json.loads((CONFIG / "roles.json").read_text())["roles"]}
        self.terms = []
        for r in self.all.values():
            if r.get("include", True):
                for t in r["us"]:
                    # Ties go to the role whose own UK title is the US term (e.g. "Community Health Worker")
                    own = int(t == r["uk"].lower())
                    self.terms.append((re.compile(r"(?<![a-z])" + re.escape(t) + r"(?![a-z])"), len(t), own, r["uk"]))
        # titles that don't say nurse ("Case Manager"): that role only when the ad requires a nurse licence (brain.py)
        self.licence_terms = [(re.compile(r"(?<![a-z])" + re.escape(t) + r"(?![a-z])"), len(t), r["uk"])
                              for r in self.all.values() if r.get("include", True) for t in r.get("licence_titles", ())]

    def match(self, title):
        t = title_words(title)
        if EXCLUDE_TITLE.search(t):
            return None
        best = max(((n, own, uk) for rx, n, own, uk in self.terms if rx.search(t)), default=None)
        if not best:
            gated = max(((n, uk) for rx, n, uk in self.licence_terms if rx.search(t)), default=None)
            return {**self.all[gated[1]], "needs_licence": True} if gated else None
        role = self.all[best[2]]
        # "LPN or RN": a registered nurse can take it, so it is a registered nurse's job
        if role["uk"] == "Nursing Associate" and re.search(r"\b(rn|registered nurse)\b", t) and re.search(r"\bor\b", title, re.I):
            role = self.all["Registered Nurse"]
        if role["family"] == "Nursing" and role["uk"] in ("Registered Nurse", "Staff Nurse"):
            for rx, uk in SPECIALTIES:
                if re.search(rx, t):
                    return self.all[uk]
        return role
