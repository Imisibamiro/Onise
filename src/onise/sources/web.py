"""Fetching web pages politely, and turning HTML into plain text."""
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


# Politeness: at least this many seconds between requests to the same host (Workday rate-limits hard)
MIN_GAP = {"myworkdayjobs.com": 2.0}
DEFAULT_GAP = 0.3
MAX_WAIT = 120  # longest we'll honour a Retry-After, in seconds
_next_slot, _gap_now, _refusals = {}, {}, {}
_pace_lock = threading.Lock()
MAX_GAP = 8.0         # the slowest we'll go after "too many requests" replies, in seconds between requests
STOP_AFTER_429 = 6    # this many refusals in a row and we leave that site alone for the rest of the run


def _key(url):
    """Sites in MIN_GAP share one queue across all their subdomains: every employer's Workday board sits behind the
    same gatekeeper, which counts all our requests to Workday together. Other sites are paced per host."""
    host = urllib.parse.urlsplit(url).hostname or ""
    suffix = next((s for s in MIN_GAP if host.endswith(s)), None)
    return (suffix, MIN_GAP[suffix]) if suffix else (host, DEFAULT_GAP)


def _pace(url):
    """Space requests to the same site by its gap, even when several threads share it."""
    key, gap = _key(url)
    with _pace_lock:  # book this request's slot, then wait for it outside the lock
        if _refusals.get(key, 0) >= STOP_AFTER_429:
            raise SourceError(f"{key} kept saying too many requests: left alone for the rest of this run")
        now = time.monotonic()
        slot = max(now, _next_slot.get(key, 0))
        _next_slot[key] = slot + _gap_now.get(key, gap)
    if slot > now:
        time.sleep(slot - now)


def _answered(url, too_many):
    """After a "too many requests" reply, slow down for that site (double the gap, up to MAX_GAP); after a normal
    reply, reset the count of refusals in a row."""
    key, gap = _key(url)
    with _pace_lock:
        if too_many:
            _refusals[key] = _refusals.get(key, 0) + 1
            _gap_now[key] = min(_gap_now.get(key, gap) * 2, MAX_GAP)
        else:
            _refusals[key] = 0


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
                text = r.read().decode("utf-8", "replace")
            _answered(url, False)
            return text
        except Exception as err:
            too_many = getattr(err, "code", None) == 429
            if too_many:
                _answered(url, True)
            if attempt == retries:
                raise
            if too_many:
                after = (getattr(err, "headers", None) or {}).get("Retry-After") or ""
                time.sleep(min(int(after) if after.isdigit() else 30 * (attempt + 1), MAX_WAIT))
            else:
                time.sleep(2 * (attempt + 1))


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


def clean_desc(text):
    text = re.sub(r"[ \t]*\n[ \t]*", "\n", (text or "").replace("\r", ""))
    return re.sub(r"\n{3,}", "\n\n", text).strip()[:MAX_DESC]
