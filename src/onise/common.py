"""Shared text helpers: employer-name normalising and US state lookup. Standard library only."""
import re

_SUFFIXES = r"\b(INC|INCORPORATED|LLC|L L C|LLP|LTD|CORP|CORPORATION|CO|COMPANY|THE|PC|PLLC|NA|DBA)\b"


def norm_name(name):
    """Normalise an employer name so filings and job feeds can be matched."""
    s = (name or "").upper().replace("&", " AND ")
    s = re.sub(r"\bD/?B/?A\b.*$", "", s)  # drop "doing business as" tails
    s = re.sub(r"[^A-Z0-9 ]+", " ", s)
    s = re.sub(_SUFFIXES, " ", s)
    return re.sub(r"\s+", " ", s).strip()


STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado",
    "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia", "FL": "Florida", "GA": "Georgia",
    "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts",
    "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri", "MT": "Montana",
    "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico",
    "NY": "New York", "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma",
    "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota",
    "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington",
    "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming", "PR": "Puerto Rico",
}
_STATE_NAMES = {v.upper(): k for k, v in STATES.items()}


# A code where an address puts it: after a comma ("La Crosse, WI", "League City, TX 77573"), or first ("IN - Michigan City")
_CODE_AFTER_COMMA = re.compile(r",\s*([A-Z]{2})(?=\s*(?:$|[,|;/()\-]|\d{5}))")
_CODE_FIRST = re.compile(r"^\s*(?:USA?\s*-\s*)?([A-Z]{2})\s*-\s*(?=[A-Z])")
_REMOTE_CODE = re.compile(r"\s*Remote\s*-\s*([A-Z]{2})\s*$")
# Codes that are also ordinary words or parts of place names ("Mirador in Corpus Christi", "La Crosse", "Mt Vernon", an OR nurse):
# without a comma they count only when the rest of the text is in small letters, and IN, OR and ME never do
_NEVER_LOOSE = {"IN", "OR", "ME"}
_WORDS = _NEVER_LOOSE | {"LA", "MT", "DE", "CO", "HI", "OK", "PA", "MA", "AL", "ID"}
# "Mary Washington Hospital" is in Virginia, "Port Washington" in New York, "Michigan City" in Indiana
_NOT_THE_STATE = re.compile(r"\b(?:" + "|".join(sorted((v.upper() for v in STATES.values()), key=len, reverse=True)) + r") (?:COUNTY|AVE|AVENUE|ST|STREET|BLVD|RD|ROAD|DR|DRIVE)\b|"
                            r"\b(?:MARY|GEORGE|MARTHA|FORT|PORT|MOUNT|MT) WASHINGTON\b|\b(?:MICHIGAN|IOWA|KANSAS|OKLAHOMA|VIRGINIA|NEVADA|TEXAS|JERSEY) (?:CITY|BEACH)\b")


def find_state(location):
    """Two-letter US state from free-text locations like 'Boston, MA', 'US, CA, Santa Clara' or 'Texas'. When an ad
    lists several places ("Durham, NC | Carlsbad, CA"), the first one that names a state."""
    return next((st for st in map(_state_in, places_in(location)) if st), "")


def places_in(location):
    """The separate places of a location: "Durham, NC | Carlsbad, CA" -> both."""
    return [p.strip() for p in re.split(r"[|;]", location or "") if p.strip()]


def _state_in(raw):
    if (m := _REMOTE_CODE.match(raw)) and m[1] in STATES:   # "Remote-OR" is Oregon
        return m[1]
    for rx in (_CODE_AFTER_COMMA, _CODE_FIRST):
        for code in rx.findall(raw):
            if code in STATES and not (rx is _CODE_FIRST and code == "OR"):
                return code
    loc = raw.upper()
    # "Delaware, Ohio" and "Virginia, Minnesota": a state named on its own after a comma beats one that comes first
    for piece in [x.strip() for x in loc.split(",")][1:]:
        if piece in _STATE_NAMES:
            return _STATE_NAMES[piece]
    # "Oklahoma City" still says Oklahoma when nothing better is given; Kansas City and the rest don't say which state
    named = _NOT_THE_STATE.sub(lambda m: "OKLAHOMA" if m[0] == "OKLAHOMA CITY" else "VIRGINIA" if m[0] == "VIRGINIA BEACH" else "IOWA" if m[0] == "IOWA CITY" else " ", loc)
    for name, code in sorted(_STATE_NAMES.items(), key=lambda kv: -len(kv[0])):
        if re.search(r"\b" + name + r"\b", named):
            return code
    m = re.search(r"^\s*([A-Z]{2})\s*,", raw)  # "IN, United States"
    if m and m[1] in STATES:
        return m[1]
    shouting = raw == loc
    for code in re.findall(r"(?:^|[,\-\s(])([A-Z]{2})(?=$|[,\s)\-])", raw):
        if code in STATES and code not in (_WORDS if shouting else _NEVER_LOOSE):
            return code
    m = re.search(r",\s*([A-Z]{2})\s*$", loc)  # "boston, ma"
    return m[1] if m and m[1] in STATES else ""


def city_of(location):
    """City from 'Boston, MA' or 'US, CA, Santa Clara' when obvious, else ''."""
    parts = [p.strip() for p in (location or "").split(",") if p.strip()]
    if len(parts) < 2 or not find_state(location):
        return ""
    first = parts[0].upper()
    if first in ("US", "USA", "UNITED STATES") or first in STATES:
        city = parts[-1] if len(parts) > 2 else ""
    elif first in _STATE_NAMES:
        city = ""
    else:
        city = parts[0]
    return "" if re.search(r"\d|locations?\b|remote|\bvarious\b", city, re.I) or city.upper() in STATES else city
