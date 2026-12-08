"""PageUp (Australia) jobs, free and keyless, with no browser.

SA Health, BaptistCare, Mater and the Tasmanian Government all run PageUp behind an AWS WAF.
A plain request gets `202` and `x-amzn-waf-action: challenge` with a 2.4 KB page carrying
`window.gokuProps`. The old reader solved that with headless Chrome; this one solves it in Python:

  * `curl_cffi` presents Chrome's TLS fingerprint and headers (enough for 3 of the 4 sites),
  * `waf/` beside this file (vendored from FlexGet, MIT) reads gokuProps, asks the WAF's `/inputs`
    endpoint, computes the proof of work and posts it to `/verify` for an `aws-waf-token`.

    GET  https://<site>/sitemap.xml                     every job URL, with lastmod
    GET  https://<site>/jobs/<slug>                     page + schema.org JobPosting JSON-LD
    POST https://<waf-host>/verify                      only when challenged

Run:  python3 runners/pageup/pageup.py all --inbox <inbox>/pageup-au.json --state <work>/state.json --report <work>/report.json

In Onise this runs in the daily workflow's Australia job, before the inbox is read (moved from nurse-jobs on
2026-12-08). Onise's run logs are public, so the workflow keeps this script's output in a file and prints counts only.
"""
import argparse
import html as htmllib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import load_json, strip_html  # noqa: E402

try:
    from curl_cffi import requests as browser
except ImportError:  # the runner needs curl_cffi; the rest of the pipeline does not
    raise SystemExit("pageup: needs curl_cffi (pip install 'curl_cffi==0.16.3')")

from waf import is_waf_challenge, waf_get  # noqa: E402

CRAWL_DELAY = 5.0
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
NAV = {
    "User-Agent": UA,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "en-AU,en-GB;q=0.9,en;q=0.8",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Site": "none",
    "Sec-Fetch-User": "?1",
    "Upgrade-Insecure-Requests": "1",
}

# The name Onise knows this employer by. PageUp's JSON-LD says "SA Health External" and
# "DPAC External"; matching on those would miss the configured employer.
HOST_EMPLOYER = {
    "sahealth": "SA Health",
    "baptistcare": "BaptistCare",
    "mater": "Mater",
    "tas": "Tasmanian Government",
}
HOSTS = {
    "sahealth": "https://careers.sahealth.sa.gov.au",
    "baptistcare": "https://careers.baptistcare.org.au",
    "mater": "https://careers.mater.org.au",
    "tas": "https://careers.jobs.tas.gov.au",
}
SITEMAP_URLS = {host: f"{base}/sitemap.xml" for host, base in HOSTS.items()}

JSONLD = re.compile(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', re.S)
REQUISITION = re.compile(r"(?:reference(?:\s*(?:number|no\.?|id))?|requisition(?:\s*(?:number|no\.?|id))?|job\s*(?:number|no\.?|id))\s*[:#-]?\s*([A-Z0-9][A-Z0-9._/-]{2,19})", re.I)
PAREN_CODE = re.compile(r"\(([A-Z0-9]{4,}[A-Z0-9._/-]*)\)")

_sessions = {}


def session(host):
    """One Chrome-fingerprinted session per host, so a solved WAF token is reused."""
    if host not in _sessions:
        s = browser.Session(impersonate="chrome")
        s.headers.update(NAV)
        _sessions[host] = s
    return _sessions[host]


_chrome_only = set()          # hosts that challenged once: go straight to Chrome for the rest of the run
TOKEN_SCRIPT = Path(__file__).with_name("pageup_chrome.mjs")
ALLOW_CHROME = os.environ.get("PAGEUP_CHROME", "") not in ("", "0", "false")


def chrome_binary():
    """A Chromium to drive headless: env override, Playwright's cache, then system installs."""
    candidates = [os.environ.get("CHROME_BIN"), "/usr/bin/google-chrome", "/usr/bin/chromium",
                  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                  "/Applications/Chromium.app/Contents/MacOS/Chromium"]
    for root in (Path.home() / "Library/Caches/ms-playwright", Path.home() / ".cache/ms-playwright"):
        for app in sorted(root.glob("chromium-*/chrome-*/Google Chrome for Testing.app"), reverse=True):
            candidates.append(str(app / "Contents/MacOS/Google Chrome for Testing"))
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return candidate
    return ""


def chrome_text(url):
    """Fetch a page through headless Chrome, so the WAF challenge runs in a real JS engine."""
    node, chrome = shutil.which("node"), chrome_binary()
    if not (node and chrome):
        return ""
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "page.html"
        try:
            subprocess.run([node, str(TOKEN_SCRIPT), url, str(out)],
                           check=True, env=dict(os.environ, CHROME_BIN=chrome),
                           timeout=180, stdout=subprocess.DEVNULL)
            return out.read_text(encoding="utf-8", errors="replace") if out.exists() else ""
        except Exception as err:
            print(f"  chrome fallback failed ({err.__class__.__name__})", flush=True)
            return ""


def fetch_text(host, url, timeout=45):
    """Page HTML. Plain HTTP first; Chrome only for a host the WAF has challenged."""
    s = session(host)
    if host not in _chrome_only:
        try:
            res = waf_get(s, url, domain=urllib.parse.urlparse(url).netloc, timeout=timeout)
            if not is_waf_challenge(res):
                return res.text
        except Exception:
            pass
        _chrome_only.add(host)
        print(f"  {host}: challenged, switching to Chrome for this host", flush=True)
    if ALLOW_CHROME:
        html = chrome_text(url)
        if html:
            return html
    raise PermissionError("WAF challenge not solved")


def sitemap(host):
    """Every job URL listed in the host's sitemap, newest first (lastmod when present)."""
    xml = fetch_text(host, SITEMAP_URLS[host])
    rows = []
    for block in re.findall(r"<url>(.*?)</url>", xml, re.S):
        loc = re.search(r"<loc>\s*([^<\s]+)\s*</loc>", block)
        mod = re.search(r"<lastmod>\s*([^<\s]+)\s*</lastmod>", block)
        if not loc:
            continue
        url = loc.group(1)
        if "/jobs/" not in url or "/jobs/search" in url:
            continue
        rows.append((url, (mod.group(1) if mod else "")[:10]))
    rows.sort(key=lambda r: r[1], reverse=True)
    return rows


def requisition(title, text):
    """The ad's own reference number, when it prints one ("Reference number: W0033-26-1405", "(509809L1)")."""
    for blob in (title or "", (text or "")[:1500]):
        m = REQUISITION.search(blob) or PAREN_CODE.search(blob)
        if m:
            return m.group(1).strip(" .,-")
    return ""


def _ld(html):
    """The JobPosting object from a page's JSON-LD, or {}."""
    for block in JSONLD.findall(html):
        try:
            data = json.loads(block)
        except json.JSONDecodeError:
            continue
        items = (data.get("@graph") or [data]) if isinstance(data, dict) else data
        for item in (items if isinstance(items, list) else [items]):
            if isinstance(item, dict) and "JobPosting" in str(item.get("@type", "")):
                return item
    return {}


def _loc(job):
    place = (job.get("jobLocation") or [{}])
    if isinstance(place, dict):
        place = [place]
    addr = ((place[0] or {}).get("address") or {}) if place else {}
    return ", ".join(p for p in (addr.get("addressLocality"), addr.get("addressRegion")) if p)


def job(url, host):
    html = fetch_text(host, url)
    ld = _ld(html)
    if not ld or not ld.get("title"):
        if "awsWafCookie" in html or "gokuProps" in html:
            raise PermissionError("WAF challenge")
        raise ValueError("no JobPosting JSON-LD")
    text = strip_html(ld.get("description") or "")
    salary = re.search(r"(?:salary|remuneration)\s*:?\s*([^<\n]{1,120})", text, re.I)
    return {
        "key": f"pu:{urllib.parse.urlparse(url).path.strip('/').split('/')[-1][:120]}",
        "title": ld.get("title") or "",
        "company": ((ld.get("hiringOrganization") or {}).get("name")) or "",
        "loc": _loc(ld),
        "url": url,
        "posted": (ld.get("datePosted") or "")[:10],
        "closes": (ld.get("validThrough") or "")[:10],
        "type": (ld.get("employmentType") or "").replace("_", " ").title(),
        "salary": (salary.group(1).strip() if salary else ""),
        "requisition": requisition(ld.get("title") or "", text),
        "text": text,
        "host": host,
    }


def _atomic_write(path, text):
    """Write beside the target, then replace it: a killed run never leaves a partial file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _load_state(path):
    """{url: {title, loc, posted, text, employer, requisition}}; also reads the old {url: text} shape."""
    raw = load_json(path, {}) or {}
    out = {}
    for url, value in raw.items():
        if isinstance(value, str):
            out[url] = {"text": value}
        elif isinstance(value, dict):
            out[url] = value
    # a record with no text is one that failed mid-write (a challenge page); retry it next run
    return {u: v for u, v in out.items() if v.get("text")}


def _fetch_new(host, rows, limit, since, skip, delay, stats=None):
    """Read ads in `rows` that are not in `skip`, newest first, up to `limit`."""
    due = [u for u, mod in rows if u not in skip and (not since or not mod or mod >= since)]
    if limit:
        due = due[:limit]
    if stats is not None:
        stats.update({"live": len(rows), "due": len(due), "fetched": 0, "failed": 0, "skipped": 0})
    if not due:
        return []
    fetched, misses = [], 0
    for n, url in enumerate(due, 1):
        try:
            j = job(url, host)
        except ValueError:
            # A dead sitemap entry (closed ad, no JobPosting). Skip it and keep going: these are
            # common and must not stop the host.
            if stats is not None:
                stats["skipped"] += 1
            continue
        except PermissionError as err:
            print(f"  {host} [{n}/{len(due)}] {err}", flush=True)
            j = None
        except Exception as err:
            print(f"  {host} [{n}/{len(due)}] {err.__class__.__name__}", flush=True)
            j = None
        if j is None:
            if stats is not None:
                stats["failed"] += 1
            misses += 1
            if misses >= 6:
                print(f"  {host}: stopping after {misses} failures in a row", flush=True)
                break
            continue
        misses = 0
        fetched.append(j)
        if stats is not None:
            stats["fetched"] += 1
        if n % 10 == 0 or n == len(due):
            print(f"  {host} [{n}/{len(due)}] read", flush=True)
        time.sleep(delay)
    return fetched


def read(host, limit=None, since=None, delay=CRAWL_DELAY, match=None, skip=None):
    """One-off read of a host (no state, no inbox file). Kept for manual use and `source`."""
    rows = sitemap(host)
    if match:
        rows = [r for r in rows if re.search(match, r[0], re.I)]
    return _fetch_new(host, rows, limit, since, skip or set(), delay)


def source(emp, _queries=None):
    """Reader in fetch_jobs' shape, so a config entry can use it.

    emp = {"name": "SA Health", "ats": "pageup", "host": "sahealth", "limit": 200}
    """
    host = emp.get("host")
    if host not in HOSTS:
        host = next((k for k, base in HOSTS.items() if base in (emp.get("url") or "")), None)
    if not host:
        raise ValueError(f"pageup: unknown host for {emp.get('name')!r}; set host to one of {list(HOSTS)}")
    rows = read(host, emp.get("limit"), emp.get("since"))
    for j in rows:
        j["company"] = emp["name"]
        j["emp"] = emp
    return rows


def build_inbox(state, open_by_host, now, runner):
    """The runner file: every ad still listed that we hold text for. Sitemap presence is the proof it is open."""
    today = now.date().isoformat()
    jobs = []
    for host, urls in open_by_host.items():
        for url in urls:
            rec = state.get(url) or {}
            text = rec.get("text") or ""
            if len(text) < 200:
                continue
            entry = {
                "link": url,
                "title": rec.get("title", ""),
                "employer": HOST_EMPLOYER.get(host) or rec.get("employer", ""),
                "location": rec.get("loc", ""),
                "text": text,
                "posted": rec.get("posted", ""),
                "last_seen": today,
            }
            if rec.get("requisition"):
                entry["requisition"] = rec["requisition"]
            jobs.append(entry)
    return {"runner": runner, "country": "AU", "generated_at": now.isoformat(timespec="seconds"), "jobs": jobs}


def main():
    ap = argparse.ArgumentParser(description="Read PageUp career sites behind AWS WAF, without a browser.")
    ap.add_argument("host", choices=list(HOSTS) + ["all"])
    ap.add_argument("--limit", type=int, help="max new ads to fetch this run (never limits what is emitted)")
    ap.add_argument("--since", help="only fetch ads whose sitemap lastmod is on/after this date")
    ap.add_argument("--delay", type=float, default=CRAWL_DELAY)
    ap.add_argument("--match", help="regex on the URL slug, to skip pages before fetching them")
    ap.add_argument("--state", help="the runner's own store of ads already read (kept between runs)")
    ap.add_argument("--inbox", help="write Onise's runner file here")
    ap.add_argument("--runner", default="pageup-au", help="the runner name Onise will file this under")
    ap.add_argument("--index", help="{url: ad text} for the from_onise fallback; drop it when that fallback goes")
    ap.add_argument("--report", help="write this run's counts here (for monitoring)")
    ap.add_argument("--force", action="store_true", help="write even if the file would shrink by half")
    ap.add_argument("--out", help="write the emitted jobs as plain JSON here (debugging)")
    args = ap.parse_args()

    now = datetime.now(timezone.utc)          # one clock for generated_at and every last_seen
    hosts = list(HOSTS) if args.host == "all" else [args.host]
    state = _load_state(args.state) if args.state else {}

    open_by_host, fetched, stats = {}, [], {}
    for host in hosts:
        try:
            rows = sitemap(host)
        except Exception as err:          # a host that cannot even list its jobs is reported, not fatal
            stats[host] = {"live": 0, "due": 0, "fetched": 0, "failed": 0,
                           "error": f"{type(err).__name__}: {err}"[:120]}
            print(f"{host}: skipped ({type(err).__name__}: {err})", flush=True)
            continue
        if args.match:
            rows = [r for r in rows if re.search(args.match, r[0], re.I)]
        open_by_host[host] = [u for u, _mod in rows]
        stats[host] = {}
        new = _fetch_new(host, rows, args.limit, args.since, set(state), args.delay, stats[host])
        for j in new:
            state[j["url"]] = {"title": j["title"], "loc": j["loc"], "posted": j["posted"],
                               "text": j["text"], "employer": j.get("company", ""),
                               "requisition": j.get("requisition", "")}
        fetched += new
        print(f"{host}: {len(rows)} live urls, {len(new)} fetched, {len(open_by_host[host])} in the file", flush=True)

    live = {u for urls in open_by_host.values() for u in urls}
    state = {u: rec for u, rec in state.items() if u in live}
    if args.state:
        _atomic_write(args.state, json.dumps(state, indent=1))

    payload = build_inbox(state, open_by_host, now, args.runner)
    live_total = sum(s.get("live", 0) for s in stats.values())
    if live_total == 0:
        raise SystemExit("no live urls on any host — the sites or the sitemaps changed; nothing written")

    previous = 0
    if args.inbox and Path(args.inbox).exists():
        try:
            previous = len((load_json(args.inbox, {}) or {}).get("jobs") or [])
        except Exception:
            previous = 0
    report = {"generated_at": now.isoformat(timespec="seconds"), "runner": args.runner,
              "file_jobs": len(payload["jobs"]), "previous_file_jobs": previous,
              "live_total": live_total, "hosts": stats}
    if args.report:
        _atomic_write(args.report, json.dumps(report, indent=1))
        print(f"report: {args.report}")
    # Same guard Onise applies, but before the file can reach it: a halved file is a failed run.
    if previous >= 20 and len(payload["jobs"]) < previous * 0.5 and not args.force:
        print(f"refusing to write: {len(payload['jobs'])} jobs against {previous} last time "
              f"(use --force if the drop is real)")
        raise SystemExit(1)

    print(f"\n{len(fetched)} new ads, file holds {len(payload['jobs'])} open ads")
    if args.index:
        _atomic_write(args.index, json.dumps({j["link"]: j["text"] for j in payload["jobs"]}, indent=1))
        print(f"index: {len(payload['jobs'])} ad texts -> {args.index}")
    if args.out:
        _atomic_write(args.out, json.dumps(payload["jobs"], indent=1))
        print(f"wrote {args.out}")

    if args.inbox:
        from check_runner_file import check
        errors, warnings = [], []
        with tempfile.TemporaryDirectory() as td:
            probe = Path(td) / Path(args.inbox).name
            probe.write_text(json.dumps(payload, indent=1, ensure_ascii=False), encoding="utf-8")
            errors, warnings = check(probe)
        for w in warnings:
            print(f"  warn: {w}")
        if errors:
            for e in errors:
                print(f"  error: {e}")
            raise SystemExit("inbox file rejected; the previous file was left in place")
        _atomic_write(args.inbox, json.dumps(payload, indent=1, ensure_ascii=False))
        print(f"inbox: {len(payload['jobs'])} jobs -> {args.inbox}")


if __name__ == "__main__":
    main()
