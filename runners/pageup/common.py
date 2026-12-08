"""The two helpers pageup.py needs, copied from nurse-jobs pipeline/common.py."""
import html as htmllib
import json
import re
from pathlib import Path


def load_json(path, default=None):
    try:
        return json.loads(Path(path).read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return default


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
