"""Job titles: cleaning, the occupation a title means, and the field shown on the site."""
from __future__ import annotations

import re
import zlib

# Cleaning a title before it is looked up; ads and filings are cleaned the same way
_DROP = re.compile(r"\b(prn|per diem|full ?time|part ?time|ft|pt|sr|senior|staff|i{1,3}|iv|[0-9]+|level|days?|nights?|"
                   r"evenings?|weekends?|temp|temporary|contract|casual|float|pool|relief|on call)\b")


def norm_title(title: str) -> str:
    """The part before " - ", "|" or ",", without brackets, levels, shifts or hours."""
    t = (title or "").lower()
    t = re.split(r"\s[-–|/]\s|\s?\|\s?|,\s", t)[0]
    t = re.sub(r"\(.*?\)|\[.*?\]", " ", t)
    t = re.sub(r"[^a-z ]+", " ", t.replace("-", " "))
    t = _DROP.sub(" ", t)
    return re.sub(r"\s+", " ", t).strip()


_BY_CODE = {"11-3021": "tech", "11-9041": "engineering", "11-3031": "finance", "15-2011": "finance", "11-9111": "health",
            "11-9032": "teaching", "11-9033": "teaching", "11-9031": "teaching", "13-1161": "sales and marketing",
            "11-9021": "construction", "13-1051": "construction", "11-9051": "hospitality", "11-9081": "hospitality"}
_BY_GROUP = {"29": "health", "31": "health", "25": "teaching", "41": "sales and marketing", "47": "construction",
             "35": "hospitality", "11": "business", "13": "business", "15": "tech", "17": "engineering", "19": "science",
             "21": "social and community", "23": "law", "27": "design and media", "33": "security",
             "37": "trades and manual", "39": "personal care", "43": "business", "45": "trades and manual",
             "49": "trades and manual", "51": "trades and manual", "53": "trades and manual"}


def field(soc: str) -> str:
    """The field a US occupation code belongs to ("" when the code is unknown)."""
    if soc in _BY_CODE:
        return _BY_CODE[soc]
    if soc.startswith("13-2"):
        return "finance"
    if soc.startswith("19-303"):   # clinical and counselling psychologists
        return "health"
    if soc.startswith("11-2"):
        return "sales and marketing"
    return _BY_GROUP.get(soc[:2], "")


BUCKETS = 1 << 20


def pieces(title: str) -> list[int]:
    """The title as numbers for the title model: its words, word pairs and four-letter pieces. Changing this means
    training the model again."""
    t = re.sub(r"\b(amz|req|jr|r)?[-#]?\d{4,}[\d.]*\b", " ", title.lower())
    w = re.sub(r"[^a-z0-9+#&/]+", " ", t).split()[:18]
    f = ["w:" + x for x in w] + ["b:" + a + " " + b for a, b in zip(w, w[1:], strict=False)]
    if w:
        f += ["first:" + w[0], "last:" + w[-1]]
    for x in w:
        y = "<" + x + ">"
        if len(x) > 3:
            f += ["c:" + y[i:i + 4] for i in range(len(y) - 3)]
    return [zlib.crc32(x.encode()) % BUCKETS for x in f][:150] or [0]
