"""Matching a job's employer to its US Department of Labor filings, strictly.

Names from job-search sites must equal a filing name. Configured employers may also take filing names that only add
place words, and names a person accepted in config/filing_review.json; names a person rejected never count, and any
other longer name is reported as "skipped" for review instead of being counted.
"""
from onise.common import STATES, norm_name
from onise.paths import CONFIG, DATA, load_json

# A filing name may extend a configured employer's own name only with place words: "PROVIDENCE HEALTH AND SERVICES WASHINGTON",
# "TRINITY HEALTH OF NEW ENGLAND". Any other extension is a different organisation until a person has checked it and listed
# the exact filing name in that employer's "match" ("MERCY HEALTH PHYSICIANS NORTH" is not Mercy in St Louis).
PLACE_WORDS = {w for name in STATES.values() for w in norm_name(name).split()} | {
    "OF", "AND", "NORTH", "SOUTH", "EAST", "WEST", "CENTRAL", "NORTHERN", "SOUTHERN", "EASTERN", "WESTERN", "NORTHEAST",
    "NORTHWEST", "SOUTHEAST", "SOUTHWEST", "MIDWEST", "NEW", "ENGLAND", "GREATER", "REGION", "REGIONAL"}


def _place_tail(tail):
    """True when every word is a place word, or the cut-off start of one ("OREGO": filing names are truncated)."""
    words = tail.split()
    return bool(words) and all(w in PLACE_WORDS or (len(w) >= 4 and any(p.startswith(w) for p in PLACE_WORDS)) for w in words)


class Sponsors:
    def __init__(self):
        self.db = (load_json(DATA / "us" / "sponsors.json") or load_json(DATA / "sponsors.json") or {}).get("employers", {})
        review = load_json(CONFIG / "filing_review.json") or {}
        self.review = review.get("employers", {})
        self.search_review = {norm_name(k): v for k, v in review.get("search_employers", {}).items()}
        self._memo = {}

    def for_employer(self, emp):
        """Visa filings for a job's employer. Names from job-search sites must match a filing name exactly."""
        if emp.get("source") == "snapshot" and not emp.get("configured"):
            # the open job data's labels: only the names given (a one-word label gets none, see sources/snapshot.py)
            names = tuple(n for n in (emp.get("match") or ()) if self.files_from(n, emp.get("state"), emp.get("needs_state")))
            return self.lookup(names, exact=True) if names else None
        if emp.get("source") == "aggregator" and not emp.get("configured"):
            extra = self.search_review.get(norm_name(emp["name"]), [])
            return self.lookup(tuple(emp.get("match") or [emp["name"]]) + tuple(extra), exact=True)
        return self.lookup(emp.get("match") or [emp["name"]], reviewed=emp["name"])

    def files_from(self, name, state, needs_state=False):
        """False when a person tied this name to one state (config/snapshot_employers.json "state") and the record
        shows filings from other states only: "Mercy Medical Center" in Baltimore is not the one in Iowa. With
        "needs_state" (the state was not seen in the records when the name was checked) the record must show it."""
        states = (self.db.get(norm_name(name)) or {}).get("states") or {}
        if not state:
            return True
        return state in states if states else not needs_state

    def lookup(self, names, exact=False, reviewed=None):
        """Merge the filing records that belong to `names`: exact (normalised) name matches, plus, unless `exact`,
        longer filing names that only add place words or that a person accepted for employer `reviewed`
        (config/filing_review.json). Other longer names are returned under "skipped", not counted. None when nothing matches."""
        key = (tuple(names), exact, reviewed)
        if key not in self._memo:
            self._memo[key] = self._lookup(*key)
        return self._memo[key]

    def _lookup(self, names, exact, reviewed=None):
        accepted = set((self.review.get(reviewed) or {}).get("accept", []))
        keys = {norm_name(n) for n in names} - {""}
        hits, skipped = [], []
        for k, v in self.db.items():
            if k in keys:
                hits.append((k, v))
            else:
                m = next((m for m in keys if k.startswith(m + " ")), None)
                if m:
                    # place-word extensions only for configured employers: a job-search name like "Baptist Health"
                    # can't tell "Baptist Health South Florida" from the Kentucky system
                    ok = not exact and (k in accepted or (len(m.split()) >= 2 and _place_tail(k[len(m) + 1:])))
                    rejected = k in set((self.review.get(reviewed) or {}).get("reject", []))
                    (hits if ok else [] if rejected or exact else skipped).append((k, v))
        if not hits:
            return None
        merged = {"h1b": 0, "perm": 0, "h1b_soc": {}, "perm_soc": {}, "gc_soc": {}, "pwh_soc": {}, "approval": None,
                  "last": "", "gc_rn": 0, "filings": sorted(k for k, _ in hits), "skipped": sorted(k for k, _ in skipped)}
        for _, h in hits:
            merged["h1b"] += h["h1b"]
            merged["perm"] += h["perm"]
            merged["gc_rn"] += h.get("gc_rn", 0)
            for k in ("h1b_soc", "perm_soc", "gc_soc", "pwh_soc"):
                for soc, n in h.get(k, {}).items():
                    merged[k][soc] = merged[k].get(soc, 0) + n
            merged["last"] = max(merged["last"], h["last"])
            if h.get("approval") is not None:
                merged["approval"] = max(merged["approval"] or 0, h["approval"])
        return merged
