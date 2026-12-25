"""Turn what we collected into evidence items, one country-neutral shape for all four countries.

Each builder reads one kind of source and returns Evidence. None of them decides anything: that's the brain's job.
  from_ad          the ad text, for every country (offer, refusal or welcome)
  us_records       US Department of Labor filings for the employer (sponsors.json counts)
  uk_licence       the Home Office register of licensed sponsors
  ca_lmia          the ESDC list of employers with positive LMIAs
  employer_page    the employer's own web page about sponsorship (needs a verbatim quote and the date it was read)
"""
from __future__ import annotations

from onise.record import Evidence
from onise.sponsorship import read_sponsorship

NURSE_SOC = "29-1141"  # registered nurses


def _s(n, word):
    return f"{n:,} {word}{'' if n == 1 else 's'}"


def from_ad(text: str, title: str, country: str, url: str = "", checked: str = "", doctor: bool = False) -> list[Evidence]:
    """doctor: an Australian doctor's ad, read under the doctors' rule (sponsorship.OFFER_DOCTOR_AU)."""
    stance, said = read_sponsorship(text, title, country, doctor=doctor)
    if stance == "refuses":
        return [Evidence("ad_refusal", f'The ad says: "{said}"', "ad", quote=said, url=url, checked=checked)]
    if stance == "offers":
        return [Evidence("ad_offer", f'The ad says: "{said}"', "ad", quote=said, url=url, checked=checked)]
    if stance == "offers_tn":
        return [Evidence("ad_offer_tn", f'The ad offers TN sponsorship, which only citizens of Canada and Mexico can use: "{said}"',
                         "ad", quote=said, url=url, checked=checked)]
    if stance == "welcomes" and doctor:
        return [Evidence("note", f'The ad welcomes doctors from abroad but doesn\'t offer sponsorship: "{said}"', "ad", quote=said,
                         url=url, checked=checked)]
    if stance == "welcomes":
        return [Evidence("note", f'The ad welcomes overseas nurses but doesn\'t mention a visa: "{said}"', "ad", quote=said, url=url,
                         checked=checked)]
    return []


def us_records(sp: dict | None, role: dict, period: str = "past year", checked: str = "") -> list[Evidence]:
    """sp: one employer's counts from sponsors.json (after reviewed name matching); role: the job's role from roles.json."""
    sp = sp or {}
    socs = role.get("soc", [])
    family = role.get("family")
    # roles that use the nurse green card; nurse practitioners and other advanced roles mostly come through H-1B
    nursing = family == "Nursing" or "Nurse green card" in role.get("routes", [])
    support = family == "Nursing support"
    src = "US Department of Labor"

    def by_soc(key):
        return sum(sp.get(key, {}).get(s, 0) for s in socs)

    out = []
    gc_rn = sp.get("gc_rn", 0) if nursing else 0
    if gc_rn:
        out.append(Evidence("nurse_record", f"Started {_s(gc_rn, 'nurse green card')} in the {period}: requests to the US Department of "
                            "Labor to set the registered nurse wage, the first step of a nurse's green card",
                            f"{src}, prevailing wage requests (SOC {NURSE_SOC})", count=gc_rn, period=period, checked=checked))
    perm_rn = sp.get("perm_soc", {}).get(NURSE_SOC, 0) if nursing else 0
    if perm_rn and NURSE_SOC not in socs:
        out.append(Evidence("nurse_record", f"{_s(perm_rn, 'registered nurse green card (PERM) application')} certified in the {period}",
                            f"{src}, PERM (SOC {NURSE_SOC})", count=perm_rn, period=period, checked=checked))
    for key, what, form in (("h1b_soc", "H-1B application", "LCA"), ("perm_soc", "green card (PERM) application", "PERM"),
                            ("gc_soc", "green card wage request", "prevailing wage, green card"),
                            ("pwh_soc", "H-1B wage request", "prevailing wage, H-1B")):
        if support and key in ("h1b_soc", "pwh_soc"):
            continue  # aide jobs can't use H-1B
        if key == "gc_soc" and nursing:
            continue  # registered nurse wage requests are counted above as gc_rn
        n = by_soc(key)
        if n:
            out.append(Evidence("role_record", f"Has sponsored this kind of role: {_s(n, what)} for this occupation in the {period}",
                                f"{src}, {form} (SOC {', '.join(socs)})", count=n, period=period, checked=checked))
    if not out:
        # nurses come through green cards, so for nursing jobs only green-card filings for other staff count
        other = sp.get("perm", 0) if nursing else max(sp.get("h1b", 0), sp.get("perm", 0))
        if other:
            # for a nursing job there's no nurse filing (or nurse_record above would have been found); for any other job
            # the employer may well have nurse filings, just none for this kind of role
            none_for = "no nurses on record" if nursing else "none for this kind of role on record"
            out.append(Evidence("other_staff_record",
                                f"Has sponsored other staff, but {none_for}: {_s(sp.get('h1b', 0), 'H-1B')} and "
                                f"{_s(sp.get('perm', 0), 'green card application')} in the {period}",
                                f"{src}, LCA and PERM (all occupations)", count=other, period=period, checked=checked))
    if sp.get("capExempt"):
        out.append(Evidence("note", "University or university-affiliated employer: may be exempt from the H-1B lottery (confirm with the "
                            "employer)", "employer type"))
    return out


def uk_licence(entry: dict | None, checked: str = "") -> list[Evidence]:
    """entry: one employer from data/uk/sponsors.json (name, town, routes, ratings)."""
    if not entry:
        return []
    ratings = entry.get("ratings", [])
    rating = "A-rated" if any("A rating" in r for r in ratings) else "B-rated" if any("B rating" in r for r in ratings) else ""
    routes = ", ".join(entry.get("routes", [])) or "Worker routes"
    return [Evidence("licence", f"On the Home Office register of licensed sponsors as {entry['name']}"
                     f"{f' ({rating})' if rating else ''}, for {routes}",
                     "Home Office register of licensed sponsors: workers", quote=entry["name"], checked=checked)]


def ca_lmia(entry: dict | None, checked: str = "") -> list[Evidence]:
    """entry: one employer from data/ca/sponsors.json (name, positions, nursing {NOC: positions}, quarters)."""
    if not entry:
        return []
    q = sorted(set(entry.get("quarters", [])))   # "2025Q3" ... "2026Q2": oldest to newest, whatever the file's order
    span = f"{q[0]} to {q[-1]}" if len(q) > 1 else (q[0] if q else "")
    nursing = sum(entry.get("nursing", {}).values())
    src = "ESDC positive LMIA employers list"
    if nursing:
        return [Evidence("nurse_record", f"Approved to hire foreign workers for {_s(nursing, 'nursing position')} (positive LMIA), {span}",
                         f"{src} (nursing occupations)", quote=entry["name"], count=nursing, period=span, checked=checked)]
    positions = entry.get("positions", 0)
    return [Evidence("other_staff_record", f"Approved to hire foreign workers for {_s(positions, 'position')}, none in nursing "
                     f"(positive LMIA), {span}", src, quote=entry["name"], count=positions, period=span, checked=checked)]


def employer_page(url: str, quote: str, checked: str) -> list[Evidence]:
    """The employer's own page about sponsoring overseas nurses. The quote must be copied word for word from the page."""
    if not url:
        return []
    return [Evidence("employer_page", f'The employer\'s website says: "{quote}"', "employer website", quote=quote, url=url,
                     checked=checked)]


def country_law(law: dict | None) -> list[Evidence]:
    """The country's law making the employer get every foreign hire's work permit (policy "country_law": name, url,
    quote copied word for word, checked). Only countries whose policy has it (the UAE)."""
    if not law or not law.get("url") or not law.get("quote"):
        return []
    return [Evidence("country_law", f'{law["name"]}: "{law["quote"]}"', law["name"], quote=law["quote"], url=law["url"],
                     checked=law.get("checked", ""))]


def employer_refusal(url: str, quote: str, checked: str) -> list[Evidence]:
    """The employer's own page saying it doesn't sponsor (approved by the owner). The quote is copied word for word."""
    if not url:
        return []
    return [Evidence("employer_refusal", f'The employer\'s website says: "{quote}"', "employer website", quote=quote, url=url,
                     checked=checked)]
