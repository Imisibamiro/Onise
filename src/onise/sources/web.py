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
MIN_GAP = {"myworkdayjobs.com": 1.0}
DEFAULT_GAP = 0.3
MAX_WAIT = 120  # longest we'll honour a Retry-After, in seconds
_next_slot = {}
_pace_lock = threading.Lock()


def _pace(url):
    """Space requests to the same host by its gap, even when several threads share it. Different hosts don't wait
    for each other."""
    host = urllib.parse.urlsplit(url).hostname or ""
    gap = next((g for suffix, g in MIN_GAP.items() if host.endswith(suffix)), DEFAULT_GAP)
    with _pace_lock:  # book this request's slot, then wait for it outside the lock
        now = time.monotonic()
        slot = max(now, _next_slot.get(host, 0))
        _next_slot[host] = slot + gap
    if slot > now:
        time.sleep(slot - now)


def http(url, data=None, headers=None, timeout=30, retries=2):
    """GET (or POST when data is given) and return the response body as text. Paces requests per host, and on
    429 "too many requests" waits as long as the site asks (Retry-After, up to MAX_WAIT) before trying again."""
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
                return r.read().decode("utf-8", "replace")
        except Exception as err:
            if attempt == retries:
                raise
            if getattr(err, "code", None) == 429:
                # slow down: wait as long as the site asks, then try again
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
