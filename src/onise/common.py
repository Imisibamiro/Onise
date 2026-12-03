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


def find_state(location):
    """Two-letter US state from free-text locations like 'Boston, MA', 'US, CA, Santa Clara' or 'Texas'."""
    loc = (location or "").upper()
    for name, code in sorted(_STATE_NAMES.items(), key=lambda kv: -len(kv[0])):
        if re.search(r"\b" + name + r"\b", loc):
            return code
    for code in re.findall(r"(?:^|[,\-\s(])([A-Z]{2})(?=$|[,\s)\-])", loc):
        if code in STATES and code not in ("US", "IN", "OR", "ME") or (code in ("IN", "OR", "ME") and "," in loc):
            return code
    return ""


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
