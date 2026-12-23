"""What the rules of a country say about one ad."""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass
class Verdict:
    group: str = ""            # yes, likely, maybe, no, or "" when the ad is left out
    why: str = ""
    words: str = ""            # the ad's own words behind it
    pay: tuple = (0, 0)        # the yearly pay in the ad, lowest and highest
    rate: int = 0              # the yearly pay the visa asks for
    note: str = ""             # a caution to print with the job
    waiting: bool = False      # a person should read the ad's offer
    offer: str = ""            # the words to read


_POINT = re.compile(r"visa|visum|sponsor|work permit|immigra|nominee|labour market impact|\bLMIA\b|arbetstillst|uppeh|tilladelse|aufenthalt|blue card|kennismigrant|vergunning", re.I)


def quote(sentence: str, most: int = 260) -> str:
    """The part of a long sentence that makes the point, so that the words shown are the ones about the visa."""
    s = re.sub(r"\s+", " ", sentence).strip()
    if len(s) <= most:
        return s
    m = _POINT.search(s)
    start = max(0, (m.start() if m else 0) - most // 2)
    start = 0 if start < 20 else s.find(" ", start) + 1
    part = s[start:start + most]
    if start + most < len(s):
        part = part[:part.rfind(" ")] + " …"
    return ("… " if start else "") + part
