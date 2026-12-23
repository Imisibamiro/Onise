"""The two kinds of health job this list takes: dentists and therapists. Every other health job stays out.

  dental    dentists, orthodontists, endodontists, periodontists, prosthodontists and oral surgeons
  therapy   physical, occupational, speech and respiratory therapists
(in English, German, Dutch, Swedish, Danish and French).
Not their assistants, aides, students or teachers. Cover work (per visit, travel, part-time only) is left out like any
other temporary job.
"""
from __future__ import annotations

import re

from onise.general import words

ANY = re.I
_ONE = r"(physical|occupational|speech|respiratory|hand)"
# (field, the titles, the US occupation codes the filings use for them, likeliest first)
KINDS = [(f, re.compile(p, ANY), c) for f, p, c in [
    ("dental", r"\b(oral|maxillofacial) surgeons?\b", ("29-1022",)),
    ("dental", r"\borthodontist(e|es|s)?\b|\bkieferorthopäd(e|in|en)?\b", ("29-1023",)),
    ("dental", r"\bprosthodontists?\b", ("29-1024", "29-1029")),
    ("dental", r"\b(endodontists?|periodontists?|pa?edodontists?|pa?ediatric dentists?|(endo|paro)dontolo(og|gen))\b", ("29-1029", "29-1021")),
    ("dental", r"\bdentist(e|es|s)?\b|\bdental (surgeon|practitioner)s?\b|\b(fach|assistenz)?zahn(arzt|ärzt(e|in|innen))\b|\btandarts(en)?\b|\btandläkare\b|\btandlæger?\b", ("29-1021",)),
    ("therapy", r"\bphysical( ?(,|/|&|and|or) ?" + _ONE + r")* therapists?\b|\bphysio ?therapists?\b|\b\w{0,12}(physiotherapeut|fysiotherapeut|fysioterapeut)(e|en|in|er|innen)?\b|\bsjukgymnast(er)?\b|\b(physio|kinési|kinesi)th[ée]rapeutes?\b", ("29-1123",)),
    ("therapy", r"\boccupational( ?(,|/|&|and|or) ?" + _ONE + r")* therapists?\b|\bergothera?peut(e|en|in|innen)?\b|\bergoterapeut(er)?\b|\barbetsterapeut(er)?\b|\bergoth[ée]rapeutes?\b", ("29-1122",)),
    ("therapy", r"\brespiratory (care )?(therapists?|practitioners?)\b|\binhaloth[ée]rapeutes?\b", ("29-1126",)),
    ("therapy", r"\bspeech\W{0,3}((and|&) )?(language)?\W{0,3}(therapists?|pathologists?)\b|\blogop[äa]d(e|in|en|innen)?\b|\blogopedist(e|en)?\b|\blogoped(er)?\b|\b(audio)?logopæd(er)?\b|\borthophonistes?\b", ("29-1127",)),
    ("therapy", r"\bslp\b(?!.*\b(director|manager|supervisor|coordinator)\b)(?<!director.)", ("29-1127",)),
]]
# taken off before a title is read: "Physical Therapist Assistant" is not a therapist, "Physical Therapist or Assistant" may be
HELPER = re.compile(r"\b(therap(ist|y)|patholog(ist|y)|dentist|slp)\W{1,4}(assistants?|assist|asst|aides?|tech(nician)?s?|extenders?|helpers?)\b"
                    r"|\b(assistant|asst|aide)\W{1,3}(to (the )?)?" + _ONE + r" therapist", ANY)
NOT = re.compile(r"\b(hygienists?|dental (assistant|receptionist|office|lab\w*|nurse|sales)s?|recruit\w*|sales|scheduler|biller|receptionists?|secretary|nurses?|rn|nursing assistant|representative|territory|"
                 r"office manager|marketing|account|professor|faculty|lecturer|instructor|teacher|tutor|programs? director|residen(t|cy)|extern\w*|"
                 r"veterinary|animal|equine|canine|engineer|software|data|writer|consultant|billing|front desk|assistent(e|in)?|balie|lab(oratory)? technician|"
                 r"for (an? )?(busy )?(dentists?|orthodontists?)|dentists? (office|assistant|support|relations|liaison))\b", ANY)
# not a steady full-time job
COVER = re.compile(r"\b(prn|p\.r\.n|per[- ]?diem|per[- ]visit|as[- ]needed|on[- ]call|casual|relief|float pool|flex ?staff|registry|locums?( tenens)?|temp|temporary|"
                   r"seasonal|contract(or|ed)?|1099|(resource |talent )?pool|substitute|short[- ]term|fee[- ]for[- ]service|interns?|internships?|"
                   r"volunteers?|students?|maternity|leave cover|\d+[- ]?(weeks?|wks?|months?)|weekends? only|0?\.\d+ ?(fte)?|"
                   r"moonlight\w*|ausbildung|umschulung|\w*vertretung|vikariat\w*|\w*vikar|waarnem\w*|minijob|remplacement|temps partiel|bank (staff|shifts?)|supplemental|job fair|(talent|future) (community|network|opportunit\w*)|general application|expression of interest)\b"
                   r"|\b(one|two|three|[1-3])( ?(-|to|or) ?([2-4]|two|three))? ?(days?|shifts?|jours?|tage?|dagen)\b(?! (in|of|off))"
                   r"|\(bank\)|\bbank$|\b(1[5-9]|2\d|3[01])[- ]?(hours?|hrs?)\b(?!\W*(shift|care|emergency))|\b(saturday|sunday)s?\b", ANY)
TRAVEL = re.compile(r"(^|[-–(|/,] ?)travel(l?er|ing)?\b(?! (between|within|required|reimburse\w*|paid|time|stipend|bonus))|\btravel (physical|occupational|speech|respiratory|contract|assignment|position|therapist|slp|pt|ot|rrt)\b", ANY)
WEEKEND = re.compile(r"(^|[-–(|/,] ?)weekends?( (physical|occupational|speech|respiratory|therapist|dentist|shift|warrior|package|pt|ot|slp))?\s*($|[-–)|/,])|^weekends? ", ANY)
PART = re.compile(r"\bpart[- ]?time\b", ANY)
# "Full Time or Part Time", "FT and PRN": there is a full-time job too
EITHER = re.compile(r"\b(full([- ]?time)?|ft)( hours)?\W*(and|or|/|&|,|\|)[^,|]{0,14}\b(prn|per[- ]?diem|part[- ]?time|pt)\b( hours)?"
                    r"|\b(prn|per[- ]?diem|part[- ]?time)( hours)?\W*(and|or|/|&|,|\|)\W*(full[- ]?time|ft)\b", ANY)


def look(title: str) -> tuple[str, tuple[str, ...]]:
    """(dental or therapy, the US occupation codes) of a dentist's or therapist's title; ("", ()) for any other."""
    t = HELPER.sub(" ", re.sub(r"\s+", " ", title or ""))
    if NOT.search(t):
        return "", ()
    hits = [(f, c) for f, rx, c in KINDS if rx.search(t)]
    if not hits:
        return "", ()
    # "Orthodontist or General Dentist": every kind the title names counts; a specialist's title doesn't name a second one
    kind = hits[0][0]
    return kind, tuple(dict.fromkeys(code for f, codes in hits if f == kind for code in codes))


def kind(title: str) -> str:
    return look(title)[0]


def cover(title: str) -> bool:
    """Per visit, travelling, temporary or only part-time. "Full or part-time" is a full-time job too."""
    t = EITHER.sub(" ", title or "")
    return bool(COVER.search(t) or PART.search(t) or WEEKEND.search(t) or (TRAVEL.search(t) and kind(t) == "therapy"))


def part_time(one_line: str, offer: str = "") -> bool:
    """The ad's first words, or the line with its offer, say it is part-time work and nothing says full-time; or that it
    is only for the self-employed, whom nobody can sponsor."""
    if re.search(r"\b(independent contractors?|self[- ]employed)\b", one_line[:250], ANY) and not re.search(r"\bemployees?\b|\bW-?2\b", one_line[:400], ANY):
        return True
    for t in (one_line[:250], offer):
        if (PART.search(t) or re.search(r"\b[1-3]([-–]| to )?[1-3]? days? (per|a) week", t, ANY)) and not re.search(r"\bfull\b|\bFT\b", t, ANY):
            return True
    return False


def nursing(title: str) -> bool:
    """Nurses and other care staff by their short names. "NP" by itself doesn't count in another worker's title."""
    m = {x[0] for x in words.HEALTH_SHORT.finditer(title)}
    return bool(m) and not (all(words.NP_ALONE.fullmatch(x) for x in m) and words.NOT_NURSING.search(title))
