"""Australian doctor titles: which job titles are a doctor's job, and at which grade.

match(title) gives the doctor role (family "Doctor") for a title such as "Resident Medical Officer (PGY2+)",
"Senior Registrar - Anaesthetics", "Staff Specialist Psychiatrist" or "General Practitioner", and None for anything
else: interns (PGY1), nurses (a "Clinical Nurse Consultant" is a nurse), physician assistants, dentists, managers and
directors, students, and university or office jobs that share a word ("Academic Registrar", "IT Consultant").

Doctor ads are judged by the same brain, under the policy's doctor rules (policy "counts_as_by_family"): only the ad
itself offering sponsorship counts. They are written to their own output, never into the nurse jobs.

A word doctors share with other jobs ("registrar", "fellow", "consultant", "specialist", "trainee") counts only with
a medical word in the title ("Psychiatry Registrar", "Clinical Fellow", "Consultant Physician").
"""
from __future__ import annotations

import re

FAMILY = "Doctor"

# Never a doctor's job we list (checked first)
NOT_DOCTOR = re.compile(
    r"\b(nurs\w*|midwi\w*|\brn\b|\ben\b|\bain\b|physician'?s? (assistant|associate)|\bpa\b|dent\w*|orthodont\w*|"
    r"oral (health|surgeon)|veterinar\w*|\bvet\b|manager|management|director|\bchief\b|head of|executive|"
    r"interns?|internship|pgy ?-?1\b|pgy1\b|student\w*|medical school|assistant in medicine|cadet|"
    r"\w*psycholog\w*|pharmac\w*|physio\w*|therap\w*|dietit\w*|nutrition\w*|radiograph\w*|sonograph\w*|audiolog\w*|"
    r"podiatr\w*|optometr\w*|orthoptist|scientist|technician|technologist|perfusion\w*|social work\w*|speech|"
    r"paramedic|counsell\w*|exercise physiolog\w*|chiropract\w*|osteopath\w*|physics|physicist|"
    r"assistant|liaison|receptionist|reception|administrat\w*|admin|clerk|secretar\w*|coordinator|co-ordinator|"
    r"recruit\w*|sales|marketing|account|business|software|engineer\w*|data|analyst|developer|it|ict|crm|"
    r"lecturer|professor|academic|research|postdoc\w*|post-doctoral|teaching|tutor|educator|scholarship|phd|"
    r"medical (records?|imaging|typist|scribe|devices?|affairs|science|writer|education|workforce|information)|"
    r"workforce|rostering|booking|legal|lawyer|court|financ\w*|insurance|claims|"
    r"environmental health|public health officer|occupational health and safety|whs|hse|safety|aged care worker|"
    r"support|product|field|technical|technology|applications?|quality|onboarding|client|information|infrastructure|"
    r"robotics|improvement|trainer|freelance|ai|mine|closure|founder|co-founder|rep|representative|pharma\w*|emergency services|"
    r"disability|care worker|carer|cleaner|driver|porter|chef|cook|security)\b", re.I)

# Grades, each with the words that name it. The first that matches wins, so a "GP Registrar" is a registrar and a
# "Visiting Medical Officer" a specialist; a plain "Doctor" or "Medical Officer" comes last.
GRADES = [
    ("registrar", "Registrar", r"\b(senior |principal |advanced |junior )?registrars?\b|\badvanced trainees?\b|"
                               r"\bbasic physician trainees?\b|\b(set|ptp|bpt|at)\s?-?\d\b"),
    ("fellow", "Fellow", r"\b(clinical |senior |provisional |medical |surgical )?fellows?\b"),
    ("junior", "Resident or hospital medical officer (RMO, HMO, PGY2+)",
     r"\b(senior )?(resident|junior|hospital) medical officers?\b|\b(rmo|hmo|jmo|pho)s?\b|\b(principal )?house officers?\b|"
     r"\bpgy ?-?\s?([2-9]|\d{2})\+?|\bpost ?graduate year ([2-9]|two|three)\b|\b(resident|junior) doctors?\b"),
    ("gp", "General practitioner (GP)", r"\bgeneral practi(tioner|ce doctor)s?\b|\bgps?\b|\brural generalists?\b"),
    ("specialist", "Specialist or consultant", r"\b(senior )?staff specialists?\b|\bvisiting medical officers?\b|\bvmos?\b"),
    ("cmo", "Career or senior medical officer (CMO, SMO)",
     r"\b(career|senior|principal|district|rural) medical officers?\b|\b(cmo|smo)s?\b"),
    ("specialist", "Specialist or consultant",
     r"\bconsultants?\b|\bconsulting\b|\bspecialists?\b|"
     r"\bphysicians?\b|\bpsychiatrists?\b|\ban(a)?esthetists?\b|\bpa?ediatricians?\b|\bsurgeons?\b|\bneurosurgeons?\b|"
     r"\bradiologists?\b|\bpathologists?\b|\bobstetricians?\b|\bgyn(a)?ecologists?\b|\boncologists?\b|\bcardiologists?\b|"
     r"\bneurologists?\b|\bdermatologists?\b|\bgeriatricians?\b|\brheumatologists?\b|\bendocrinologists?\b|"
     r"\bgastroenterologists?\b|\bnephrologists?\b|\bha?ematologists?\b|\bintensivists?\b|\bneonatologists?\b|"
     r"\bophthalmologists?\b|\burologists?\b|\bimmunologists?\b|\bmicrobiologists?\b|\bgeneticists?\b"),
    ("cmo", "Medical officer or doctor", r"\bmedical officers?\b|\bmedical practitioners?\b|\bdoctors?\b|\bmo\b"),
]
GRADES = [(key, label, re.compile(rx, re.I)) for key, label, rx in GRADES]

# Words other jobs share: alone, they count only next to a medical word in the title ("Psychiatry Registrar" is a
# doctor, "Academic Registrar" is not). A consultant or specialist needs a doctor's specialty or title ("Consultant
# Psychiatrist", "Emergency Medicine Consultant"), not just a health word ("Rehabilitation Consultant", "Clinical
# Specialist" are other jobs).
TRAINEE = re.compile(r"((senior|principal|advanced|junior) )?(registrars?|fellows?|(set|ptp|bpt|at)\s?-?\d)", re.I)
SENIOR = re.compile(r"((senior|principal) )?(consultants?|consulting|specialists?)", re.I)
SPECIALTY = (r"an(a)?esthe\w*|psychiatr\w*|pa?ediatric\w*|obstetric\w*|gyn(a)?ecolog\w*|o ?& ?g|radiolog\w*|patholog\w*|"
             r"intensive care|\bicu\b|cardiolog\w*|oncolog\w*|ha?ematolog\w*|neurolog\w*|geriatric\w*|palliative|"
             r"orthop(a)?edic\w*|\bent\b|otolaryngolog\w*|ophthalm\w*|urolog\w*|gastroenterolog\w*|respiratory|renal|"
             r"nephrolog\w*|endocrin\w*|rheumatolog\w*|dermatolog\w*|infectious diseases?|neonat\w*|microbiolog\w*|"
             r"genetic\w*|immunolog\w*|plastics?|colorectal|cardiothoracic|neurosurg\w*|surgery|surgical|"
             r"(general|internal|emergency|rehabilitation|addiction|sexual health|thoracic|nuclear|sleep|pain|"
             r"occupational|public health|intensive care|acute|aged care|obstetric) medicine|general practice|\bgp\b|"
             r"\bed\b|emergency|physician|psychiatrist|an(a)?esthetist|pa?ediatrician|surgeon|"
             r"\bf?(racp|racs|ranzcp|anzca|racgp|acrrm|acem|ranzcog|ranzcr|rcpa|cicm)\b")
TRAINEE_CONTEXT = re.compile(r"\b(" + SPECIALTY + r"|medical|medicine|clinical|critical care|retrieval|hospital|"
                             r"mental health|trauma|stroke|perioperative|forensic|maternity|newborn|rural generalist|"
                             r"\b(mo|vmo|smo|cmo|rmo|hmo|jmo|pho)\b|pgy\s?-?\d)\b", re.I)
SENIOR_CONTEXT = re.compile(r"\b(" + SPECIALTY + r")\b", re.I)


def grade_of(title: str) -> tuple[str, str] | None:
    """(grade key, grade label) for a doctor's title, or None."""
    t = re.sub(r"\s+", " ", title or "")
    for key, label, rx in GRADES:
        for m in rx.finditer(t):
            word, rest = m.group(0).strip(), t[:m.start()] + " " + t[m.end():]
            if TRAINEE.fullmatch(word) and not TRAINEE_CONTEXT.search(rest):
                continue
            if SENIOR.fullmatch(word) and not SENIOR_CONTEXT.search(rest):
                continue
            return key, label
    return None


ROUTES = {"au": ["Skills in Demand (482) visa"], "nz": ["Accredited Employer Work Visa", "Straight to Residence Visa"],
          "ae": ["Employer work permit and residence visa"],
          "ie": ["Critical Skills Employment Permit"]}


def match(title: str, cc: str = "au") -> dict | None:
    """The doctor role for an Australian or New Zealand job title, or None when it isn't a doctor's job we list.
    New Zealand uses the same grades: house officers (PGY2+) are junior doctors, and "SMO" a senior medical officer."""
    t = (title or "").strip()
    if not t or NOT_DOCTOR.search(t):
        return None
    g = grade_of(t)
    if not g:
        return None
    key, label = g
    return {"uk": "Doctor", "family": FAMILY, "label": label, "grade": key, "routes": ROUTES.get(cc, ROUTES["au"])}


def is_doctor(role: dict | None) -> bool:
    return (role or {}).get("family") == FAMILY


# Words worth a look in a title, for sources that filter titles before reading ads (sources/snapshot.py, the WA board):
# broad on purpose, match() decides afterwards.
TITLE_WORDS = ["medical officer", "medical practitioner", "registrar", "fellow", "consultant", "specialist", "doctor",
               "physician", "psychiatrist", "anaesthetist", "anesthetist", "paediatrician", "surgeon", "radiologist",
               "pathologist", "obstetrician", "intensivist", "geriatrician", "oncologist", "cardiologist", "neurologist",
               "general practitioner", "gp", "rmo", "hmo", "jmo", "cmo", "smo", "vmo", "pho", "pgy", "rural generalist",
               "advanced trainee", "physician trainee"]
