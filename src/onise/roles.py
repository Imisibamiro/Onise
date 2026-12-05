"""Job titles: which titles are one of our roles, and which specialty."""
import json
import re
from pathlib import Path

from onise.rules import EXCLUDE_TITLE

CONFIG = Path(__file__).parent / "config"

SPECIALTIES = [
    (r"\b(emergency|er|ed|trauma)\b", "Emergency Nurse"),
    (r"\b(labor|labour|l&d|delivery|mother baby|postpartum|antepartum|maternity|obstetric)\b", "Labour and Delivery Nurse"),
    (r"\b(med[ /-]?surg\w*|medical[ -]surgical|surgical unit|inpatient surgical|telemetry|tele|progressive care|pcu|"
     r"step[ -]?down|orthopedic\w*|ortho|joint replacement|neuro\w*|observation unit)\b", "Medical Surgical Nurse"),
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
    (r"\b(icu|critical care|intensive care|micu|sicu|cvicu)\b", "Intensive Care Nurse"),
    (r"\b(perioperative|operating room|or|surgical services|pacu|periop)\b", "Theatre Nurse"),
    (r"\b(pediatric|paediatric|picu|nicu|children)\b", "Paediatric Nurse"),
    (r"\b(psychiatric|psych|behavioral health|mental health)\b", "Mental Health Nurse"),
    (r"\b(home health|home care|visiting)\b", "District Nurse"),
    (r"\b(school)\b", "School Nurse"),
    (r"\b(ambulatory|clinic|primary care|outpatient|physician practice)\b", "Practice Nurse"),
    (r"\b(infection)\b", "Infection Prevention and Control Nurse"),
    (r"\b(occupational|employee health)\b", "Occupational Health Nurse"),
    (r"\b(research)\b", "Clinical Research Nurse"),
    (r"\b(public health)\b", "Public Health Nurse"),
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
        t = title.lower()
        if EXCLUDE_TITLE.search(t):
            return None
        best = max(((n, own, uk) for rx, n, own, uk in self.terms if rx.search(t)), default=None)
        if not best:
            gated = max(((n, uk) for rx, n, uk in self.licence_terms if rx.search(t)), default=None)
            return {**self.all[gated[1]], "needs_licence": True} if gated else None
        role = self.all[best[2]]
        if role["family"] == "Nursing" and role["uk"] in ("Registered Nurse", "Staff Nurse"):
            for rx, uk in SPECIALTIES:
                if re.search(rx, t):
                    return self.all[uk]
        return role
