"""Fetching web pages politely, and turning HTML into plain text."""
import gzip
import html as htmllib
import json
import re
import threading
import time
import urllib.parse
import urllib.request

MAX_DESC = 15000  # characters kept from an ad
UA = "Mozilla/5.0 (compatible; onise-collector; +https://github.com/Imisibamiro/Onise)"


class SourceError(RuntimeError):
    """A source could not be read at all (every request failed): report it, don't treat it as 'no jobs'."""


class KeptJobs(SourceError):
    """A source couldn't be read today, but jobs it listed when it was last read are kept (with when they were seen)."""

    def __init__(self, message, jobs):
        super().__init__(message)
        self.jobs = jobs


# Politeness: at least this many seconds between requests to the same host (Workday rate-limits hard)
MIN_GAP = {"myworkdayjobs.com": 2.0}
DEFAULT_GAP = 0.3
MAX_WAIT = 300  # longest pause after a refusal, in seconds
_next_slot, _gap_now, _refusals, _streak = {}, {}, {}, {}
SPEED_UP_AFTER = 10   # this many answers in a row and the gap halves again (back down to the site's normal gap)
asked, refused = {}, {}   # requests and refusals per site this run, for the log
_stop_at = {}             # site -> time after which it isn't asked again this run (see stop_after)


def stop_after(url, seconds):
    """Give a site at most this long in this run (counted from the first call); later requests raise SourceError."""
    with _pace_lock:
        _stop_at.setdefault(_key(url)[0], time.monotonic() + seconds)
_pace_lock = threading.Lock()
MAX_GAP = 16.0        # the slowest we'll go after "too many requests" replies, in seconds between requests
COOL_DOWN = 60        # after a refusal the whole site waits this long, longer with each refusal in a row
STOP_AFTER_429 = 6    # this many refusals in a row (about 15 minutes of waiting) and we leave that site alone,
LONG_PAUSE = 20 * 60  # or, for a site given a set time in the run (stop_after, e.g. Job Bank), wait this long and
                      # try again slowly, while its time lasts
GIVE_UP_AFTER = {"myworkdayjobs.com": 3}  # these sites are left for the rest of the run after this many refusals in a
                      # row, even with time left: waiting them out cost Workday up to two hours a run, and the jobs
                      # read from them before are kept anyway (sources/workday.py)


_host_gap = {}  # host -> seconds between requests the site asked for itself (its robots.txt Crawl-delay)


def set_gap(url, seconds):
    """Space requests to this host at least `seconds` apart (a site's own Crawl-delay)."""
    host = urllib.parse.urlsplit(url).hostname or ""
    _host_gap[host] = max(float(seconds), _host_gap.get(host, 0.0))


def _key(url):
    """Sites in MIN_GAP share one queue across all their subdomains: every employer's Workday board sits behind the
    same gatekeeper, which counts all our requests to Workday together. Other sites are paced per host."""
    host = urllib.parse.urlsplit(url).hostname or ""
    suffix = next((s for s in MIN_GAP if host.endswith(s)), None)
    return (suffix, MIN_GAP[suffix]) if suffix else (host, max(DEFAULT_GAP, _host_gap.get(host, 0.0)))


challenged = {}   # site -> requests not made this run because the site answered with a bot check


def _pace(url):
    """Space requests to the same site by its gap, even when several threads share it."""
    key, gap = _key(url)
    with _pace_lock:  # book this request's slot, then wait for it outside the lock
        if key in challenged:   # it asked for a bot check: we don't try to pass it, and stop asking until the next run
            challenged[key] += 1
            raise SourceError(f"{key} answered with a bot check: left alone for the rest of this run")
        if _refusals.get(key, 0) >= GIVE_UP_AFTER.get(key, STOP_AFTER_429) and (key not in _stop_at or key in GIVE_UP_AFTER):
            raise SourceError(f"{key} kept saying too many requests: left alone for the rest of this run")
        now = time.monotonic()
        slot = max(now, _next_slot.get(key, 0))
        if slot > _stop_at.get(key, float("inf")):
            raise SourceError(f"{key}: out of time for this run")
        _next_slot[key] = slot + _gap_now.get(key, gap)
    if slot > now:
        time.sleep(slot - now)


def _answered(url, too_many, retry_after=0):
    """After a "too many requests" reply, every request to that site waits (COOL_DOWN for each refusal in a row, or
    as long as the site asks, up to MAX_WAIT) and then goes slower (double the gap, up to MAX_GAP). After a normal
    reply, the count of refusals in a row starts again, and after SPEED_UP_AFTER answers in a row it speeds up again."""
    key, gap = _key(url)
    with _pace_lock:
        asked[key] = asked.get(key, 0) + 1
        refused[key] = refused.get(key, 0) + too_many
        if too_many:
            _refusals[key] = _refusals.get(key, 0) + 1
            _gap_now[key] = min(_gap_now.get(key, gap) * 2, MAX_GAP)
            pause = min(max(retry_after, COOL_DOWN * _refusals[key]), MAX_WAIT)
            if _refusals[key] >= STOP_AFTER_429 and key in _stop_at and key not in GIVE_UP_AFTER:
                pause, _refusals[key] = LONG_PAUSE, 0   # a long break, then try again at the slowest pace
            _next_slot[key] = max(_next_slot.get(key, 0), time.monotonic() + pause)
        else:
            _refusals[key] = 0
            _streak[key] = _streak.get(key, 0) + 1
            if _streak[key] >= SPEED_UP_AFTER and _gap_now.get(key, gap) > gap:
                _gap_now[key], _streak[key] = max(_gap_now[key] / 2, gap), 0
            return
        _streak[key] = 0


class NoAdData(SourceError):
    """An ad page that came back without the ad: what came back instead (page_kind), for the run log."""


BOT_CHECK = re.compile(r"awswaf|captcha|challenge-platform|cf-chl|just a moment\.\.\.|access denied|incapsula|perimeterx|"
                       r"datadome|are you a robot|unusual traffic", re.I)


_reply = threading.local()   # this thread's last answer: its status and the bot-check header, for page_kind


def page_kind(page):
    """What a page that should have held an ad held instead (a word or two, never the page itself)."""
    if len((page or "").strip()) < 500:
        last = getattr(_reply, "info", None) or {}
        if last.get("waf"):   # Amazon's bot check answers with an empty page and this header: we don't get past it
            return f"bot check (AWS WAF {last['waf']}, HTTP {last.get('status')})"
        return f"empty page (HTTP {last['status']})" if last.get("status") else "empty page"
    if BOT_CHECK.search(page):
        return "bot check page"
    return "page without job data"


def http(url, data=None, headers=None, timeout=30, retries=2):
    """GET (or POST when data is given) and return the response body as text. Paces requests per site; on 429 "too
    many requests" it slows down for that site and waits as long as the site asks (Retry-After, up to MAX_WAIT)."""
    body = json.dumps(data).encode() if isinstance(data, (dict, list)) else data
    h = {"User-Agent": UA, "Accept": "application/json, text/plain, */*"}
    if body is not None:
        h["Content-Type"] = "application/json"
    h.update(headers or {})
    for attempt in range(retries + 1):
        _pace(url)
        try:
            req = urllib.request.Request(url, data=body, headers=h)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read()
                _reply.info = {"status": r.status, "waf": r.headers.get("x-amzn-waf-action", "")}
            if _reply.info["waf"]:
                with _pace_lock:
                    challenged.setdefault(_key(url)[0], 0)
            if raw[:2] == b"\x1f\x8b":   # some servers send gzip even when it wasn't asked for
                raw = gzip.decompress(raw)
            text = raw.decode("utf-8", "replace")
            _answered(url, False)
            return text
        except Exception as err:
            if getattr(err, "code", None) == 429 and \
                    ((getattr(err, "headers", None) or {}).get("cf-mitigated") or "").lower() == "challenge":
                # Cloudflare's bot challenge (every Workday board since 4 Dec 2026): a bot check, not "slow down".
                # Waiting it out cost the US run about 8 minutes; leave the site alone for the rest of the run
                site = _key(url)[0]
                with _pace_lock:
                    challenged.setdefault(site, 0)
                raise SourceError(f"{site} answered with a bot check: left alone for the rest of this run") from err
            if getattr(err, "code", None) == 429:   # the next _pace waits out the pause
                after = (getattr(err, "headers", None) or {}).get("Retry-After") or ""
                _answered(url, True, int(after) if after.isdigit() else 0)
                site = _key(url)[0]
                if site in GIVE_UP_AFTER and _refusals.get(site, 0) >= GIVE_UP_AFTER[site]:
                    raise SourceError(f"{site} kept saying too many requests: left alone for the rest of this run") from err
            elif getattr(err, "code", None) in (401, 403, 404, 410):
                raise       # gone or not allowed: asking again won't change it
            elif attempt < retries:
                time.sleep(2 * (attempt + 1))
            if attempt == retries:
                raise


def strip_html(html):
    """Plain text with paragraph breaks kept as newlines and list items starting with a bullet."""
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html or "", flags=re.S | re.I)
    text = re.sub(r"<li(\s[^>]*)?>", "\n• ", text, flags=re.I)
    text = re.sub(r"<br\s*/?>|</p>|</li>|</div>|</h[1-6]>|</tr>|<p(\s[^>]*)?>", "\n", text, flags=re.I)
    text = re.sub(r"</(strong|b)>(?=\S)", " ", text, flags=re.I)  # "Opportunity:</strong>RN" keeps a space
    text = re.sub(r"<[^>]+>", " ", text)
    text = htmllib.unescape(htmllib.unescape(text))  # some feeds encode twice: "&amp;#xa;" -> "&#xa;" -> newline
    text = text.replace("\xa0", " ").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" ?\n ?", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


# An ad still written in HTML ("<p><b>Bon Secours</b></p>"), or in HTML written out as text ("&lt;p&gt;"): the open
# job data and some feeds hand over the page's markup, which must never reach a quote or the site
_HTML = re.compile(r"</?(p|br|b|i|u|li|ul|ol|div|span|strong|em|h[1-6]|table|tr|td|a|font)(\s[^>]*)?/?>", re.I)


# Buttons and links of the page the ad was read from, which come through as lines of their own (Job Bank's "Show how
# to apply", "Learn more about this job" and its pop-up "Close"). They are not part of the ad.
_PAGE_BUTTONS = re.compile(r"^(show how to apply|hide how to apply|learn more about this job|close)$\n?", re.I | re.M)


def clean_desc(text):
    text = text or ""
    if "&lt;" in text and _HTML.search(htmllib.unescape(text)):
        text = htmllib.unescape(text)
    if _HTML.search(text):
        text = strip_html(text)
    text = re.sub(r"[ \t]*\n[ \t]*", "\n", text.replace("\r", ""))
    text = _PAGE_BUTTONS.sub("", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()[:MAX_DESC]
