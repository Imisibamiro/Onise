"""Careers.vic, against made-up pages: rows from the occupation list and the search terms until a page brings nothing
new, each row's organisation as its employer, employers read from their own sites skipped, and the ad with its
closing line."""
from onise.facts import closing
from onise.sources import national


def row(jid, title, org, close="Sunday 10 January 2027", where="Hume", kind="Part-time"):
    return f"""<div class="rpl-search-result">
<a class="rpl-text-link rpl-u-focusable-inline" href="/job/{title.lower().replace(' ', '-')}-{jid}"><h3>{title}</h3></a>
<p>{org}</p><a href="/vpsc-dialog/login_favourite_jobs/1">Favourite</a>
<dl><dt>Work Type:</dt><dd>{kind}</dd><dt>Salary:</dt><dd>Salary not specified</dd><dt>Location:</dt><dd>{where}</dd>
<dt>Applications close:</dt><dd>{close}</dd></dl></div>"""


LISTS = {
    "occupation%5B0%5D=6307&page=0": row(101, "Registered Nurse", "Austin Health", where="Melbourne - Northern suburbs")
    + row(102, "Clinical Nurse Specialist", "Western Health"),
    "occupation%5B0%5D=6307&page=1": row(101, "Registered Nurse", "Austin Health"),   # the last page again
    "keywords=nurse&page=0": row(101, "Registered Nurse", "Austin Health")
    + row(103, "Enrolled Nurse", "South West Healthcare", close="not a date", where="Barwon South West"),
    "keywords=nurse&page=1": "",
}
asked = []


def fake_http(url, **_kw):
    asked.append(url)
    return LISTS[url.split("/jobs?", 1)[1]]


def test_rows_from_each_list_with_the_organisation_and_closing_date(monkeypatch):
    asked.clear()
    monkeypatch.setattr(national, "http", fake_http)
    monkeypatch.setattr(national, "set_gap", lambda *a: None)
    jobs = national.vic_careers({"queries": ["nurse"], "skip": ["Western Health"]}, [])
    assert [j["key"] for j in jobs] == ["vic:101", "vic:103"]   # Western Health skipped, 101 once
    j = jobs[0]
    assert (j["title"], j["company"], j["loc"], j["closes"], j["time_type"]) == (
        "Registered Nurse", "Austin Health", "Melbourne - Northern suburbs, VIC", "2027-01-10", "Part-time")
    assert jobs[1]["closes"] == "" and jobs[1]["loc"] == "Barwon South West, VIC"
    assert len(asked) == 4


AD = """<html><nav>Main navigation</nav><rpl-content><h2>Overview</h2><p><strong>Work Type: </strong> Ongoing - Full-time</p>
<p><strong>Location: </strong> Melbourne - Northern suburbs</p><rpl-page-component>
<div class="clearfix text-formatted field field--name-description"><p>Join our ward team.</p>
<p>Sponsorship for temporary and permanent visa's offered.</p></div></rpl-page-component>
<rpl-page-component><div class="rpl-header-actions"><rpl-button label="Apply now"></rpl-button>
<h4 style="font-weight: 400; margin: 0;">Applications close Thursday 7 January 2027 at 11.59pm</h4></div></rpl-page-component>
<footer>Copyright State of Victoria</footer></html>"""


def test_the_ad_starts_with_the_closing_line_and_stops_before_the_apply_button(monkeypatch):
    monkeypatch.setattr(national, "http", lambda url, **kw: AD)
    text = national.vic_detail("https://www.careers.vic.gov.au/job/registered-nurse-101")[0]
    assert text.startswith("Applications close Thursday 7 January 2027 at 11.59pm")
    assert "Work Type: Ongoing - Full-time" in text and "visa's offered" in text
    assert "Apply now" not in text and "Copyright" not in text and "Main navigation" not in text
    assert closing(text).value == "2027-01-07"
