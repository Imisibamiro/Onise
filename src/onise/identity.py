"""One key per real job posting, however its link is written, so the same posting found by two sources (an
employer's board, the open job data, a job-search site) is listed once.

The key is the hiring system, the board and the system's own number for the posting: Workday's requisition
number, iCIMS's or Oracle's job number, Job Bank's posting number and so on. The same requisition on two career
sites of one employer is one posting. When a link has no number we know how to read, the key is the link itself
without its query string, so nothing is ever merged on a guess.
"""
from __future__ import annotations

import re
import urllib.parse

_NUMBERED = [
    # (host test, pattern on the path, key prefix, keep the host in the key)
    (lambda h: h.endswith(".icims.com"), r"/jobs/(\d+)", "icims", True),
    (lambda h: "oraclecloud.com" in h, r"/job/(\d+)", "oracle", True),
    (lambda h: h.endswith("jobbank.gc.ca"), r"/jobposting/(\d+)", "jobbank", False),
    (lambda h: h.endswith("jobs.nhs.uk"), r"/jobadvert/([A-Za-z0-9-]+)", "nhsjobs", False),
    (lambda h: "greenhouse.io" in h, r"/jobs/(\d+)", "greenhouse", False),
    (lambda h: h == "jobs.lever.co", r"^/[^/]+/([0-9a-f-]{36})", "lever", False),
    (lambda h: h == "jobs.ashbyhq.com", r"^/[^/]+/([0-9a-f-]{36})", "ashby", False),
    (lambda h: "smartrecruiters.com" in h, r"/(\d{9,})", "smartrecruiters", False),
    (lambda h: h.endswith(".avature.net"), r"/JobDetail/(?:[^/]+/)?(\d+)", "avature", True),
    (lambda h: h.endswith(".successfactors.com") or h.endswith(".sapsf.com"), r"/job/[^/]+/(\d+)", "successfactors", True),
]


def posting_key(url: str) -> str:
    u = urllib.parse.urlsplit((url or "").strip())
    host = (u.hostname or "").lower().removeprefix("www.")
    path = u.path.rstrip("/")
    if host.endswith(".myworkdayjobs.com") or host.endswith(".myworkdaysite.com"):
        last = path.rsplit("/", 1)[-1]
        req = last.rsplit("_", 1)[-1] if "_" in last else last
        return f"workday:{host.split('.')[0]}:{req.lower()}"
    query = urllib.parse.parse_qs(u.query)
    if "gh_jid" in query:
        return f"greenhouse:{query['gh_jid'][0]}"
    if "JobId" in query and path.lower().endswith("/job/jobdetail"):   # Jobtrain sites (NHS Scotland)
        return f"jobtrain:{host}:{query['JobId'][0]}"
    lower = {k.lower(): v for k, v in query.items()}   # job sites' copies (Indeed) may spell the names in lower case
    if "in_jncounter" in lower and path.lower().endswith(".viewfullsingle"):   # Queensland SmartJobs
        return f"smartjobs:{host}:{lower['in_jncounter'][0]}"
    if "rtfid" in lower and host == "jobs.nt.gov.au":   # NT Government jobs: /Home/JobDetails?rtfId=<number>
        return f"ntjobs:{lower['rtfid'][0]}"
    if "career_job_req_id" in query:
        return f"successfactors:{host}:{query['career_job_req_id'][0]}"
    for test, pattern, prefix, keep_host in _NUMBERED:
        if test(host) and (m := re.search(pattern, path)):
            return f"{prefix}:{host}:{m.group(1)}" if keep_host else f"{prefix}:{m.group(1)}"
    # Phenom careers sites: /us/en/job/R229776 (open job data) and /us/en/job/SPHEUSR229776EXTERNALENUS/<title> (the
    # site's own list: its 6-letter site code, the number, then EXTERNAL and the language) are the same page
    if m := re.fullmatch(r"/[a-z]{2}/[a-z]{2}/job/([A-Za-z0-9]*\d[A-Za-z0-9]*)(?:/[^/]+)?", path):
        own = re.fullmatch(r"[A-Z]{6}([A-Z]*\d+)EXTERNAL[A-Z]{4}", m.group(1))
        return f"phenom:{host}:{(own or m).group(1).lower()}"
    return f"link:{host}{path.lower()}"


def id_key(url: str) -> str:
    """The key a job's own id is made from. It must never change for a job already listed: saved jobs, first-seen days
    and links hang on the id. So when posting_key learns a new site's numbers, that site stays on its old key here."""
    key = posting_key(url)
    if key.startswith("phenom:"):   # numbers read since 27 Dec 2026; ids are still made from the link
        u = urllib.parse.urlsplit(url.strip())
        return f"link:{u.hostname.lower().removeprefix('www.')}{u.path.rstrip('/').lower()}"
    return key


def workday_key(url: str) -> str | None:
    """The key Onise's Workday source gives an ad (sources/workday.py: wd:<tenant>:<path after the site>)."""
    u = urllib.parse.urlsplit(url)
    if not u.hostname or not u.hostname.endswith(".myworkdayjobs.com"):
        return None
    parts = u.path.split("/")
    i = 2 if re.fullmatch(r"[a-z]{2}-[A-Z]{2}", parts[1] if len(parts) > 1 else "") else 1
    if len(parts) < i + 3 or parts[i + 1] != "job":
        return None
    return f"wd:{u.hostname.split('.')[0]}:/" + "/".join(parts[i + 1:])


def board_of(url: str) -> tuple:
    """The hiring-system board a link belongs to: ("workday", tenant, site) or ("host", host)."""
    u = urllib.parse.urlsplit(url or "")
    host = (u.hostname or "").lower().removeprefix("www.")
    if host.endswith(".myworkdayjobs.com"):
        parts = [p for p in u.path.split("/") if p]
        if parts and re.fullmatch(r"[a-z]{2}-[A-Z]{2}", parts[0]):
            parts = parts[1:]
        return ("workday", host.split(".")[0], (parts[0] if parts else "").lower())
    return ("host", host)


def org_board(url: str) -> str:
    """The employer's own hiring board, as one organisation: a Workday tenant (all its sites), an iCIMS tenant (all
    its "careers-", "rncareers-"... sites), or the site's host."""
    b = board_of(url)
    if b[0] == "workday":
        return "workday:" + b[1]
    host = b[1]
    if host.endswith(".icims.com"):
        return "icims:" + host.split(".")[0].split("-", 1)[-1]
    return host


def text_words(text: str) -> set:
    return set(re.findall(r"[a-z]+", (text or "").lower()))


def numbers(text: str) -> set:
    """The figures an ad states (pay, hours, dates): two ads that differ in any of them are different jobs."""
    return set(re.findall(r"\d+(?:[.,]\d+)?", text or ""))


def same_ad(a: str, b: str, at_least: float = 0.9) -> bool:
    """The same ad written out by two sources: nearly all the same words, and exactly the same figures."""
    wa, wb = text_words(a), text_words(b)
    if not wa or not wb or numbers(a) != numbers(b):
        return False
    return len(wa & wb) / len(wa | wb) >= at_least
