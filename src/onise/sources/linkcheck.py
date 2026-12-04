"""Is a job-search ad still open? Open its link on the employer's site and look.

Only ads found through a job-search site are checked this way (an employer's own board is read in full every day,
so a job gone from it is gone from the list). The answer is one of:
  open     the page opened and shows the job's title, and nothing on it says the job has closed
  closed   the page is gone (404 or 410) or says the job is closed or no longer accepting applications
  unknown  anything else: blocked, timed out, redirected elsewhere, a page that only loads with scripts, a job-search
           site's own page (never opened). Unknown never counts as open: the job drops once it hasn't been seen
           open for the policy's limit.
"""
import re
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from onise.record import normalise
from onise.sources import web

CLOSED_TEXT = re.compile(r"no longer (available|accepting|active|open|being accepted)|position has been filled|"
                         r"job (has )?expired|(posting|vacancy|advert|job) (has )?(closed|expired)|this job is closed|"
                         r"job is no longer|not accepting applications|applications (are )?(now )?closed", re.I)
# sites never opened: job-search sites (their own copies) and boards whose pages only show the job with scripts
NOT_OPENED = ("indeed.", "linkedin.", "glassdoor.", "ziprecruiter.", "myworkdayjobs.com")
PER_RUN = 1500


def _norm(s):
    return re.sub(r"[^a-z0-9]+", " ", normalise(s).lower()).strip()


def check(url: str, title: str, timeout: int = 20) -> str:
    host = urllib.parse.urlsplit(url).hostname or ""
    if not url.startswith("https://") or any(n in host for n in NOT_OPENED):
        return "unknown"
    try:
        web._pace(url)
        req = urllib.request.Request(url, headers={"User-Agent": web.UA, "Accept": "text/html,*/*"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            final, raw = r.geturl(), r.read(400_000)
        web._answered(url, False)
    except urllib.error.HTTPError as err:
        web._answered(url, err.code == 429)
        return "closed" if err.code in (404, 410) else "unknown"
    except Exception:  # noqa: BLE001  blocked, timed out, refused: we don't know
        return "unknown"
    page = web.strip_html(raw.decode("utf-8", "replace"))[:30_000]
    if CLOSED_TEXT.search(page):
        return "closed"
    if urllib.parse.urlsplit(final)._replace(query="", fragment="") != urllib.parse.urlsplit(url)._replace(query="", fragment=""):
        return "unknown"   # sent somewhere else (often the careers home page): not this job
    return "open" if _norm(title) and _norm(title) in _norm(page) else "unknown"


def check_all(jobs, limit: int = PER_RUN) -> dict:
    """jobs: [(id, url, title)], least recently seen open first. Returns {id: "open" | "closed" | "unknown"}."""
    todo = list(jobs)[:limit]
    with ThreadPoolExecutor(max_workers=8) as pool:
        answers = list(pool.map(lambda j: check(j[1], j[2]), todo))
    return {j[0]: a for j, a in zip(todo, answers, strict=True)}
