"""AWS WAF challenge handling, without a browser.

Vendored from FlexGet's `flexget/utils/waf` (MIT):
https://github.com/FlexGet/FlexGet/tree/develop/flexget/utils/waf

What it does: reads `window.gokuProps` from the challenge page, asks the WAF's `/inputs`
endpoint what the challenge is, computes the proof of work (sha256 or scrypt), and posts the
solution to `/verify` for an `aws-waf-token` cookie. Only the loguru import was dropped; the
algorithm is upstream's.

Used by pipeline/pageup.py: the PageUp sites serve this challenge to clients they don't trust,
and Tasmania serves it even to a Chrome-TLS client.
"""
from curl_cffi.requests import Response, Session

from waf.aws import AwsWaf

__all__ = ["AwsWaf", "is_waf_challenge", "solve_waf", "waf_get"]


def is_waf_challenge(response: Response) -> bool:
    if response.status_code == 202:
        return True
    if response.headers.get("x-amzn-waf-action") == "challenge":
        return True
    return bool(response.text and "window.gokuProps" in response.text)


def solve_waf(response: Response, domain: str, user_agent: str | None = None) -> str:
    goku, host = AwsWaf.extract(response.text)
    kwargs = {"user_agent": user_agent} if user_agent else {}
    return AwsWaf(goku, host, domain, **kwargs)()


def waf_get(session: Session, url: str, *, domain: str, user_agent: str | None = None, **kwargs) -> Response:
    """GET a URL, solving an AWS WAF challenge and retrying once if one is served."""
    response = session.get(url, **kwargs)
    if is_waf_challenge(response):
        token = solve_waf(response, domain, user_agent)
        session.cookies.set("aws-waf-token", token, domain=f".{domain}")
        response = session.get(url, **kwargs)
    return response
