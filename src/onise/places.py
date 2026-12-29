"""Turn messy job locations into a real US city and state.

Layers, most reliable first:
  1. The location text itself ("Boston, MA", "US, CA, Santa Clara", "Houston, Texas", "Remote - Massachusetts")
  2. A ZIP code in the location or the ad, looked up in GeoNames (https://www.geonames.org, CC BY 4.0)
  3. A "City, ST 12345" street address in the ad, checked against GeoNames place names
  4. A hospital or campus name, matched against the CMS Hospital General Information list (public domain)
  5. Known campus nicknames from config/places_alias.json ("NYP/Weill Cornell", "HUP")
  6. OpenStreetMap Nominatim for location strings never seen before. Its policy allows scheduled scripts
     4 requests a minute and requires caching, so we wait 15 s between calls, make at most 12 per run,
     and keep every answer in pipeline/cache/geocode.json (https://operations.osmfoundation.org/policies/nominatim/)
  7. The employer's main city, for single-campus employers only
Before all of them: config/employer_places.json, for employers whose ads name a building ("University Hospital") that a map
search would find in another state.
Every city is checked against GeoNames for its state, so building names and street fragments are never shown as cities.
"""
import csv
import difflib
import io
import json
import re
import threading
import time
import urllib.parse
import urllib.request
import zipfile

from onise.common import STATES, find_state, norm_name, places_in  # noqa: F401
from onise.paths import CACHE, CONFIG, DATA, load_json, save_json  # noqa: F401
from onise.sources.web import UA, http  # noqa: F401

CACHE = CACHE
GEONAMES_URL = "https://download.geonames.org/export/zip/US.zip"
CMS_URL = "https://data.cms.gov/provider-data/api/1/datastore/query/xubh-q36u/0/download?format=csv"
NOMINATIM = "https://nominatim.openstreetmap.org/search"
NOMINATIM_UA = "sponsored-job-finder/1.0 (personal, non-commercial job search; cached lookups)"
MAX_NEW_GEOCODES = 12  # per run
GEOCODE_GAP = 15  # seconds between calls: 4 a minute
REFRESH_DAYS = 30

_NAME_TO_CODE = {v.upper(): k for k, v in STATES.items()}
# not a place to look up: the map finds "United States" in Mobile, Alabama
NOWHERE = re.compile(r"\d+ locations?|multiple|various|^\W*(?:(?:usa?|u\.s\.a?\.?|united states(?: of america)?|nationwide|anywhere|virtual|home office)\W*)+$", re.I)
# "Work at Home, Kansas": not the name of a town
_NOT_A_TOWN = re.compile(r"\b(hospitals?|cent(?:er|re)|medical|clinics?|health\w*|care|home|remote|hybrid|campus|offices?|county|system|university|"
                         r"college|school|building|field|region\w*|area|state|various|multiple|virtual|locations?|metro|greater|nationwide|any\w*|"
                         r"usa?|united|america|territory|statewide|based|tower|(?:north|south|east|west)$|suite|floor|north ?east|south ?east|north ?west|south ?west|midwest)\b", re.I)
# towns that are also words in the names of buildings (Center, Texas; Home, Pennsylvania)
_BUILDING_WORDS = {"center", "home", "institute", "health", "hope", "hospital", "union", "united", "park", "plaza", "tower", "college", "clinic",
                   "north", "south", "west", "east", "grand", "general", "memorial", "valley", "mount", "lake", "campus", "mission", "hospice"}
_lock = threading.Lock()


def _fetch(url, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and time.time() - path.stat().st_mtime < REFRESH_DAYS * 86400:
        return path.read_bytes()
    # Government data servers reject custom User-Agents; Python's default is accepted
    with urllib.request.urlopen(url, timeout=120) as r:
        data = r.read()
    path.write_bytes(data)
    return data


def _key(s):
    return re.sub(r"[^a-z0-9 ]", "", (s or "").lower().replace("saint ", "st ").replace("st. ", "st ")).strip()


def _full(town):
    """Short forms written out: "Mayfield Hts" -> Mayfield Heights, "GreenTwp" -> Green Township, "Mt Pleasant"."""
    town = re.sub(r"(?<=[a-z])Twp\b", " Twp", town)
    for short, full in ((r"\bHts\.?$", "Heights"), (r"\bTwp\.?$", "Township"), (r"^Mt\.?(?= )", "Mount"), (r"^Ft\.?(?= )", "Fort"),
                        (r"^O'?Fallon$", "O Fallon"), (r"^Greenboro$", "Greensboro"), (r"^Fredericksbrg$", "Fredericksburg")):
        town = re.sub(short, full, town, flags=re.I)
    return town

_AD_ADDRESS = re.compile(r"\b(?:Work )?City:\s*([A-Za-z][A-Za-z .'-]{1,30}?)\s+(?:Work )?State:\s*(" + "|".join(sorted(STATES.values(), key=len, reverse=True)) + r")\b", re.I)


class Places:
    def __init__(self):
        self.zips, self.cities = {}, {}  # zip -> (city, state); state -> {city key: proper name}
        self.county_places = {}  # (city key, county key) -> states that have that city in that county
        with zipfile.ZipFile(io.BytesIO(_fetch(GEONAMES_URL, CACHE / "geonames_US.zip"))) as z:
            for row in z.read("US.txt").decode("utf-8").splitlines():
                f = row.split("\t")
                if len(f) > 4 and f[4] in STATES:
                    self.zips[f[1]] = (f[2], f[4])
                    self.cities.setdefault(f[4], {})[_key(f[2])] = f[2]
                    self.cities[f[4]].setdefault(_key(f[2].replace("-", " ")), f[2])
                    if len(f) > 5 and f[5]:
                        self.county_places.setdefault((_key(f[2]), _key(f[5])), set()).add(f[4])
        self.hospitals = {}  # state -> [(name key, city)]
        text = _fetch(CMS_URL, CACHE / "cms_hospitals.csv").decode("utf-8", "replace")
        for r in csv.DictReader(io.StringIO(text)):
            st, city = r.get("State"), (r.get("City/Town") or "").title()
            if st in STATES and city:
                self.hospitals.setdefault(st, []).append((_key(r.get("Facility Name")), self.city(city, st) or city))
        self.geo = load_json(CACHE / "geocode.json") or {}
        self.alias = {k: v for k, v in (load_json(CONFIG / "places_alias.json") or {}).items() if not k.startswith("_")}
        self.of_employer = {k: v for k, v in (load_json(CONFIG / "employer_places.json") or {}).items() if not k.startswith("_")}
        self.new_geocodes = 0
        self._last_call = 0.0

    def save(self):
        save_json(CACHE / "geocode.json", self.geo)

    def city(self, name, state):
        """Proper spelling of a real place in that state, or ''."""
        k = _key(name)
        found = self.cities.get(state, {}).get(k) or self.cities.get(state, {}).get(_key((name or "").replace("-", " ")))
        if found:
            return found
        if k.startswith("st "):  # "St Louis" vs "Saint Louis"
            return self.cities.get(state, {}).get("saint " + k[3:], "")
        return ""

    # ---- layers ----

    def from_text(self, loc, home=""):
        state = find_state(loc) or home
        # the city and the state from the same place, when the ad lists several
        named = next((p for p in places_in(loc) if find_state(p)), loc)
        parts = [p.strip() for p in re.split(r"[,|/]| - ", named) if p.strip()]
        if re.search(r"\bremote\b", loc, re.I):
            return "Remote", state
        if not state:
            return "", ""
        for p in parts:
            c = self.city(re.sub(r"\b(USA?|United States)\b", "", p).strip(), state)
            if c:
                return c, state
        for p in parts if home else []:  # "Kalamazoo-601 John St."
            c = self.city(p.split("-")[0].strip(), state)
            if c:
                return c, state
        return "", state

    def from_named(self, loc, state):
        """The town the ad itself names, also when the postal place names don't have it: "Farmington Hills, Michigan",
        "Staten Island, Richmond, United States" (town, county), "Pittsburgh PA, 15224, West Penn"."""
        if not state:
            return ""
        first = next((p for p in places_in(loc) if find_state(p)), (places_in(loc) or [""])[0])
        first = first.split(" - ")[0].strip()
        m = re.match(r"([A-Za-z][A-Za-z.' ]+?) ([A-Z]{2}),? \d{5}\b", first)
        if m and m[2] == state:
            return self.city(m[1], state)
        parts = [p.strip() for p in first.split(",") if p.strip()]
        rest = [re.sub(r"\s+\d{5}(-\d{4})?$", "", p).upper() for p in parts[1:]]
        country = bool(rest) and re.fullmatch(r"USA?|UNITED STATES( OF AMERICA)?", rest[-1])
        rest = rest[:-1] if country else rest
        names_state = rest in ([state], [STATES[state].upper()])
        if not (names_state or (country and len(rest) == 1 and not find_state(first))):
            return ""
        town = _full(parts[0])
        if not re.fullmatch(r"[A-Za-z][A-Za-z.' -]{2,30}", town) or _NOT_A_TOWN.search(town) or town.upper() in _NAME_TO_CODE:
            return ""
        return self.city(town, state) or (town.title() if town.isupper() else town)

    def from_later(self, loc, state):
        """"CT, United States; Stamford, CT, United States": the town comes with a later place in the same state."""
        towns = (self.city(p.split(",")[0].strip(), state) for p in places_in(loc) if state and find_state(p) == state)
        return next((t for t in towns if t), "")

    def from_building(self, loc, state):
        """The town in a building's name, only for employers that name theirs after towns ("towns": true in
        config/employer_places.json): "ADVENTHEALTH APOPKA", "BUMC Tucson (1625 N Campbell Ave)"."""
        first = re.sub(r"\([^)]*\)?", " ", (places_in(loc) or [""])[0])
        first = re.sub(r"\b[\w.]+ county\b", " | ", first, flags=re.I)   # "MORROW COUNTY HOSPITAL" is in Mount Gilead
        if re.search(r"\d", first):   # "147 Hoosick St Troy"
            first = re.sub(r"\b[A-Za-z.-]+ (?:st|street|rd|road|ave|avenue|dr|drive|blvd|tpke|pkwy|ln|lane|way)\b", " | ", first, flags=re.I)
        first = re.sub(r"\b[NSEW] [A-Za-z]+", " | ", first)   # "HVP N HAMILTON" is a street
        words = re.findall(r"[A-Za-z.']+|\|", first)
        for n in (3, 2, 1):
            for i in range(len(words) - n + 1):
                name = " ".join(words[i:i + n])
                town = self.city(name, state) if len(name) > 3 and name.lower() not in _BUILDING_WORDS else ""
                if town:
                    return town
        return ""

    def from_employer(self, loc, known):
        """The building the location names first, for an employer in config/employer_places.json."""
        low, hits = loc.lower(), []
        for words, (city, state) in known.get("places", {}).items():
            at = (0 if low.startswith(words[1:]) else -1) if words.startswith("^") else low.find(words)
            if at >= 0:
                # in the same place of the list, an entry that gives the town; then the one named first; then the longer words
                hits.append((low[:at].count("|"), not city and bool(state), at, -len(words), city, state))
        return min(hits) if hits else None

    def from_county(self, loc):
        """"Clearwater, Pinellas County" (Workday and job-search sites): the state where that city sits in that county."""
        m = (re.match(r"\s*([^,]+),\s*([^,]+?)\s+(?:County|Parish|Borough)\b", loc or "", re.I)
             or re.match(r"\s*([^,|]+),\s*([^,|]+?),\s*United States\s*(?:\||$)", loc or "", re.I))   # "Danbury, Fairfield, United States"
        if not m:
            return None
        city_k, county_k = _key(m.group(1)), _key(m.group(2))
        states = self.county_places.get((city_k, county_k)) or self.county_places.get(("saint " + city_k[3:], county_k) if city_k.startswith("st ") else ("", ""))
        if states and len(states) == 1:
            st = next(iter(states))
            return self.city(m.group(1), st), st
        return None

    def from_zip(self, text, state):
        for m in re.finditer(r"\b([A-Z]{2})\s+(\d{5})(?:-\d{4})?\b", text or ""):
            hit = self.zips.get(m.group(2))
            if hit and hit[1] == m.group(1) and (not state or hit[1] == state):
                return hit
        return None

    def from_address(self, text, state):
        for m in re.finditer(r"([A-Z][a-zA-Z.]+(?: [A-Z][a-zA-Z.]+){0,3}),? ([A-Z]{2})\b", text or ""):
            st = m.group(2)
            if st in STATES and (not state or st == state):
                words = m.group(1).split()
                for i in range(len(words)):  # "Ave Cleveland" -> try "Cleveland"
                    c = self.city(" ".join(words[i:]), st)
                    if c:
                        return c, st
        return None

    def from_hospital(self, loc, state, employer):
        if not state or not loc:
            return ""
        cands = self.hospitals.get(state, [])
        key = _key(re.sub(r"(?i)\b(main campus|campus|location|site)\b", "", loc))
        if len(key) < 6:
            return ""
        names = [n for n, _ in cands]
        best = difflib.get_close_matches(key, names, n=1, cutoff=0.82)
        if not best:  # "NYP/Hudson Valley" -> "hudson valley hospital center"
            best = [n for n in names if n.startswith(key + " ") or n == key or (len(n) > 8 and key.startswith(n + " "))][:1]
        return next((c for n, c in cands if best and n == best[0]), "")

    def from_osm(self, loc, state, employer):
        query = f"{loc}, {STATES.get(state, '')}, USA" if state else f"{loc}, USA"
        if query in self.geo:
            return tuple(self.geo[query]) if self.geo[query] else None
        with _lock:
            if self.new_geocodes >= MAX_NEW_GEOCODES:
                return None
            self.new_geocodes += 1
            wait = GEOCODE_GAP - (time.time() - self._last_call)
            if wait > 0:
                time.sleep(wait)
            self._last_call = time.time()
            url = NOMINATIM + "?" + urllib.parse.urlencode(
                {"q": query, "format": "jsonv2", "addressdetails": 1, "countrycodes": "us", "limit": 1})
            try:
                req = urllib.request.Request(url, headers={"User-Agent": NOMINATIM_UA})
                with urllib.request.urlopen(req, timeout=30) as r:
                    res = json.loads(r.read())
            except Exception:
                return None  # not cached, so it's retried on a later run
            hit = None
            if res:
                a = res[0].get("address", {})
                st = _NAME_TO_CODE.get((a.get("state") or "").upper(), "")
                c = self.city(a.get("city") or a.get("town") or a.get("village") or a.get("suburb") or "", st)
                if c and (not state or st == state):
                    hit = (c, st)
            self.geo[query] = list(hit) if hit else None
            return hit

    # ---- main entry ----

    def resolve(self, loc, text="", employer=None, osm=True):
        """Return (city, state). City is '' when it can't be found reliably."""
        city, state = self._resolve(loc, text, employer, osm)
        printed = self.from_ad_address(text)   # also right when a building's code reads as a state: "PR HENDERSONVILLE BLDG"
        return printed if printed and printed[1] != state else (city, state)

    def from_ad_address(self, text):
        """The address an ad prints in labelled lines: "City: Sebring State: Florida" (AdventHealth, whose locations are
        building codes), "Work City: Grand Junction Work State: Colorado" (Intermountain)."""
        m = _AD_ADDRESS.search(text or "")
        state = _NAME_TO_CODE.get(m[2].upper(), "") if m else ""
        return (self.city(m[1], state), state) if state else None

    def _resolve(self, loc, text, employer, osm):
        employer = employer or {}
        loc = (loc or "").strip()
        known = self.of_employer.get(employer.get("name") or "", {})
        listed = self.from_employer(loc, known)
        if listed and not listed[0]:   # the first place of the ad is one we know
            city, state = listed[-2:]
            if not city and state and known.get("towns"):
                city = self.from_building(loc, state)
            return "" if city == "-" else city, state
        city, state = self.from_text(loc, known.get("state", "") if loc else "")
        if city:
            return city, state
        # an employer read from the open job data carries the state it files visa papers from, not where its jobs are
        home = "" if employer.get("source") == "snapshot" else employer.get("state", "")
        named = self.from_named(loc, state or home) or (self.from_building(loc, state or home) if known.get("towns") else "") \
            or self.from_later(loc, state)
        if named and (state or not self.from_county(loc)):
            return named, state or home
        if known.get("city") and state == known.get("state"):
            return known["city"], state
        hit = (None if state else self.from_county(loc)) or self.from_zip(loc, state) or self.from_zip(text, state)
        if hit:
            return hit
        hit = self.from_address(text, state)
        if hit:
            return hit
        if listed:   # a later place of the ad is one we know
            return listed[-2:]
        low = loc.lower()
        for k, (c, st) in self.alias.items():
            if k in low or low == k:
                return c, st
        state = state or home
        c = self.city(loc, state) if state else ""  # a bare city name, e.g. "Little Rock"
        if c:
            return c, state
        c = self.from_hospital(loc, state, employer)
        if c:
            return c, state
        if osm and loc and not NOWHERE.search(loc):
            hit = self.from_osm(loc, state, employer)
            if hit:
                return hit
        if employer.get("city") and home and state == home:
            return employer["city"], state
        return "", state
