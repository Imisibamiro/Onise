"""Job-search sites, used to discover jobs and employers we don't yet read directly. Same code for every country.

Indeed via the open-source JobSpy library: light use only (a few rotating searches per run, small result counts,
no logins, no proxies, nothing that gets around a block). If Indeed refuses, the search stops for that run.
LinkedIn is not searched (its terms and robots.txt forbid crawling), and Glassdoor is not searched (it refuses
data-centre addresses). A job found here is listed only if the brain finds a basis, like any other job; when the
employer's own board has the same job, the employer's copy wins (gate.dedupe).
"""
import logging
import time
from datetime import datetime, timezone

RESULTS_PER_SEARCH = 50
GAP = 4  # seconds between searches


def pick_terms(terms, searches, now=None):
    """Terms starting with '!' run every time; the rest rotate, so each one comes round within a few days."""
    now = now or datetime.now(timezone.utc)
    slot = (now.timetuple().tm_yday * 6 + now.hour // 4) * searches
    always = [t[1:] for t in terms if t.startswith("!")]
    rest = [t for t in terms if not t.startswith("!")]
    return always + [rest[(slot + i) % len(rest)] for i in range(min(len(rest), max(0, searches - len(always))))]


def indeed(pipe, searches=8, days=3):
    """pipe: a country's "pipeline" settings from config/countries.json (terms, location, indeed_country)."""
    logging.getLogger("jobspy").setLevel(logging.CRITICAL)
    try:
        from jobspy import scrape_jobs
    except ImportError:
        return [], "JobSpy not installed"
    jobs, note = {}, ""
    for term in pick_terms(pipe["terms"], searches):
        try:
            df = scrape_jobs(site_name=["indeed"], search_term=term, location=pipe["location"], country_indeed=pipe["indeed_country"],
                             results_wanted=RESULTS_PER_SEARCH, hours_old=days * 24, description_format="markdown",
                             enforce_annual_salary=True, verbose=0)
        except Exception as err:
            note = f"Indeed stopped: {err.__class__.__name__}"
            break
        if (getattr(df, "attrs", {}) or {}).get("errors", {}).get("indeed"):
            note = "Indeed refused; stopped for this run"
            break
        for r in df.to_dict("records"):
            r = {k: (None if v is None or (isinstance(v, float) and v != v) else v) for k, v in r.items()}
            url = r.get("job_url_direct") or r.get("job_url")
            if not url or not r.get("title"):
                continue
            loc = str(r.get("location") or "")
            jobs.setdefault(url, {"key": f"js:indeed:{r.get('id') or url}", "title": str(r["title"]), "loc": loc, "url": url,
                                  "city": str(r.get("city") or "") or loc.split(",")[0].strip(),
                                  "region": str(r.get("state") or "").upper(), "posted": str(r.get("date_posted") or "")[:10],
                                  "text": str(r.get("description") or "")[:15000], "company": str(r.get("company") or ""),
                                  "time_type": str(r.get("job_type") or ""),
                                  "pay_min": r.get("min_amount") if isinstance(r.get("min_amount"), (int, float)) else None,
                                  "pay_max": r.get("max_amount") if isinstance(r.get("max_amount"), (int, float)) else None,
                                  "currency": r.get("currency")})
        time.sleep(GAP)
    return list(jobs.values()), note
