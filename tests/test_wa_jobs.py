"""WA Government Jobs, against made-up pages: nurse ads from the sitemap, each ad's employer from its Department line."""
import json

from onise.facts import closing
from onise.identity import posting_key
from onise.sources import boards, national, web
from onise.sources.web import NoAdData, page_kind

SITEMAP = """<urlset><url><loc>{b}/</loc></url><url><loc>{b}/jobs/abc12345-registered-nurse-pool-perth</loc></url>
<url><loc>{b}/jobs/clinical-nurse-kimberley-region</loc></url><url><loc>{b}/jobs/teacher-mid-west</loc></url>
<url><loc>{b}/me/clinical-nurse-saved</loc></url></urlset>""".format(b=national.WA)


def ad(title, dept, ident):
    ld = {"@type": "JobPosting", "title": title, "description": "<p>Join our <b>ward</b> team.</p>",
          "datePosted": "2026-06-24T13:28:18Z", "employmentType": "FULL_TIME", "identifier": {"value": ident},
          "jobLocation": [{"address": {"addressLocality": "Perth Metropolitan", "addressRegion": "Western Australia",
                                       "addressCountry": "AU"}}]}
    return f"""<html><script type="application/ld+json">{json.dumps(ld)}</script>
<li class="job-component-icon-and-text job-component-location"><i title="Location"></i><span id="l1">
  Perth Metropolitan, Western Australia
</span></li>
<li class="job-component-icon-and-text job-component-department"><i title="Department"></i><span id="d1">
  {dept}
</span></li>
<li class="job-component-icon-and-text job-component-closing-at"><i></i><span id="c1">
  Closing at: Dec 18 2026 - 16:00 AWST
</span></li></html>"""


PAGES = {"/sitemap.xml": SITEMAP,
         "/jobs/abc12345-registered-nurse-pool-perth": ad("SCGOPHCG Registered Nurse Pool ", "North Metropolitan Health Service", "e1"),
         "/jobs/clinical-nurse-kimberley-region": ad("Clinical Nurse", "Department of Justice", "e2")}
opened = []


def fake_http(url, **_kw):
    path = url.replace(national.WA, "")
    opened.append(path)
    return PAGES[path]


def test_nurse_ads_are_read_with_their_department_as_employer_and_the_closing_line(monkeypatch):
    opened.clear()
    monkeypatch.setattr(national, "http", fake_http)
    monkeypatch.setattr(national, "set_gap", lambda *a: None)
    monkeypatch.setattr(boards, "_robots", lambda base: ([(False, "/me/")], 5, []))
    jobs = national.wa_jobs({}, [])
    assert "/jobs/teacher-mid-west" not in opened and "/me/clinical-nurse-saved" not in opened   # not ours; robots
    assert [j["company"] for j in jobs] == ["North Metropolitan Health Service", "Department of Justice"]
    j = jobs[0]
    assert (j["key"], j["title"], j["loc"], j["posted"]) == ("wajobs:e1", "Registered Nurse Pool", "Perth Metropolitan, Western Australia", "2026-06-24")
    assert j["text"].startswith("Closing at: Dec 18 2026 - 16:00 AWST") and "Join our ward team." in j["text"]
    assert closing(j["text"], j["posted"]).value == "2026-12-18"


def test_closing_at_needs_the_whole_date():
    assert closing("Closing at: Dec 18 2026 - 16:00 AWST").quote == "Closing at: Dec 18 2026"
    assert closing("Closing at: Dec 18 - 16:00") is None


def test_an_ad_page_without_the_ad_says_what_came_back(monkeypatch):
    web._reply.info = {}
    assert page_kind("") == "empty page"
    web._reply.info = {"status": 202, "waf": "challenge"}
    assert page_kind("") == "bot check (AWS WAF challenge, HTTP 202)"
    web._reply.info = {"status": 200, "waf": ""}
    assert page_kind("") == "empty page (HTTP 200)"
    web._reply.info = {}
    assert page_kind("<html>" + "x" * 600 + "<script src='https://x.awswaf.com/challenge.js'></script>") == "bot check page"
    assert page_kind("<html>" + "x" * 600 + "</html>") == "page without job data"
    monkeypatch.setattr(boards, "http", lambda url, **kw: "<html>" + "x" * 600 + "</html>")
    try:
        boards.careers_site_detail("https://careers.demosite.example/jobs/1")
        raise AssertionError("expected NoAdData")
    except NoAdData as err:
        assert str(err) == "page without job data"


# ---- Queensland SmartJobs ----------------------------------------------------------------------------------------
ROW = """<!--Summary Body org 1-->
<li>
	<h3>
		<A HREF="jncustomsearch.viewFullSingle?in_organid=14904&amp;in_jnCounter={id}&amp;in_skills=nurse"><span class="result-title"><strong>{title} </strong>, {org}</span></a>
	</h3>
	<ul class="location"><li><strong class="locality">Cairns region,Far North Qld</strong></li></ul>
	<div class="meta"><time class="date-closes" datetime="2026-12-10T23:59:59+10:00"> closes 10-Dec-2026</time></div>
</li>
"""
QAD = """<html><div id="person"><p>Join our <b>ward</b> team.</p><!-- old --></div>
<div id="details"><table><tr><th>Closing date</th>
<td>10-Dec-2026</td></tr></table></div><div id="documents">Role Description (PDF)</div></html>"""


def results(rows, total):
    return (f"<ol class='crumbs'></ol>Displaying search results <strong>1&ndash;20</strong> of <strong>{total}</strong> "
            f"matching jobs</h2><ol class=\"search-results jobs\">{''.join(rows)}</ol><div id=\"pagination\"></div>")


def test_smartjobs_pages_by_the_total_and_reads_each_rows_organisation(monkeypatch):
    pages = {0: results([ROW.format(id=i, title="Registered Nurse", org="Queensland Health") for i in range(20)], 21),
             20: results([ROW.format(id=99, title="Nurse Educator", org="TAFE Queensland")], 21)}
    asked = []

    def http(url, **_kw):
        if "searchResults" in url:
            pg = int(url.split("in_pg=")[1].split("&")[0])
            asked.append(pg)
            return pages[pg]
        return QAD
    monkeypatch.setattr(national, "http", http)
    monkeypatch.setattr(national, "set_gap", lambda *a: None)
    jobs = national.qld_smartjobs({"queries": ["nurse"]}, [])
    assert asked == [0, 20] and len(jobs) == 21
    j, last = jobs[0], jobs[-1]
    assert (j["title"], j["company"], j["loc"], j["closes"]) == ("Registered Nurse", "Queensland Health", "Cairns region,Far North Qld", "2026-12-10")
    assert last["company"] == "TAFE Queensland" and posting_key(j["url"]) == "smartjobs:smartjobs.qld.gov.au:0"
    text, *_ = j["detail"]()
    assert "Join our ward team." in text and "Role Description" not in text and "old" not in text
    assert closing(text).value == "2026-12-10"


def test_a_site_that_answers_with_a_bot_check_is_left_alone_for_the_rest_of_the_run(monkeypatch):
    class Reply:
        status, headers = 202, {"x-amzn-waf-action": "challenge"}

        def read(self):
            return b""

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    calls = []
    monkeypatch.setattr(web.urllib.request, "urlopen", lambda req, timeout: calls.append(req.full_url) or Reply())
    monkeypatch.setattr(web, "challenged", {})
    url = "https://careers.demosite.example/jobs/"
    assert web.http(url + "1") == "" and page_kind("") == "bot check (AWS WAF challenge, HTTP 202)"
    try:
        web.http(url + "2")
        raise AssertionError("expected SourceError")
    except web.SourceError as err:
        assert "left alone for the rest of this run" in str(err)
    assert calls == [url + "1"] and web.challenged == {"careers.demosite.example": 1}   # the second page wasn't asked
    web._reply.info = {}


def test_smartjobs_leaves_out_withdrawn_positions(monkeypatch):
    rows = [ROW.format(id=1, title="**POSITION WITHDRAWN** Clinical Nurse", org="Queensland Health"),
            ROW.format(id=2, title="Clinical Nurse", org="Queensland Health")]
    monkeypatch.setattr(national, "http", lambda url, **kw: results(rows, 2))
    monkeypatch.setattr(national, "set_gap", lambda *a: None)
    assert [j["title"] for j in national.qld_smartjobs({"queries": ["nurse"]}, [])] == ["Clinical Nurse"]


def test_smartjobs_copies_spelt_in_lower_case_keep_their_posting_number():
    low = "https://smartjobs.qld.gov.au/jobtools/jncustomsearch.viewFullSingle?in_organid=14904&in_jncounter=223225501&in_site=Indeed"
    assert posting_key(low) == "smartjobs:smartjobs.qld.gov.au:223225501"
    assert posting_key(low) != posting_key(low.replace("223225501", "223225531"))


def test_a_smartjobs_search_that_stops_part_way_fails_the_board(monkeypatch):
    first = results([ROW.format(id=i, title="Registered Nurse", org="Queensland Health") for i in range(20)], 40)

    def http(url, **_kw):
        if "in_pg=0" in url:
            return first
        raise TimeoutError("timed out")
    monkeypatch.setattr(national, "http", http)
    monkeypatch.setattr(national, "set_gap", lambda *a: None)
    try:
        national.qld_smartjobs({"queries": ["nurse"]}, [])
        raise AssertionError("expected SourceError")
    except web.SourceError as err:
        assert "stopped part way" in str(err)


def _smartjobs(monkeypatch, answers, queries=("nurse",)):
    """The reader with the given answers per (query, page), served in turn when a page is asked for again."""
    monkeypatch.setattr(national, "http", lambda url, **_kw: (lambda a: a.pop(0) if len(a) > 1 else a[0])(
        answers[url.split("in_skills=")[1].split("&")[0], int(url.split("in_pg=")[1].split("&")[0])]))
    monkeypatch.setattr(national, "set_gap", lambda *a: None)
    monkeypatch.setattr(national.time, "sleep", lambda s: None)
    return national.qld_smartjobs({"queries": list(queries)}, [])


NO_MATCH = "<p>No jobs match your search terms</p><p>Your search terms did not match any jobs.</p>"


def test_smartjobs_blank_or_short_page_never_ends_the_list(monkeypatch):
    rows = [ROW.format(id=i, title="Registered Nurse", org="Queensland Health") for i in range(40)]
    first, second = results(rows[:20], 40), results(rows[20:], 40)
    # a page that is whole when asked again: the full list
    for bad in ("<html>Try again later</html>", results([], 40), results(rows[20:25], 40), NO_MATCH):
        assert len(_smartjobs(monkeypatch, {("nurse", 0): [first], ("nurse", 20): [bad, second]})) == 40
        # one that stays short: the board counts as failed, so its last good list is kept
        try:
            _smartjobs(monkeypatch, {("nurse", 0): [first], ("nurse", 20): [bad]})
            raise AssertionError("expected SourceError")
        except web.SourceError as err:
            assert "stopped part way" in str(err)


def test_smartjobs_search_that_finds_nothing_is_fine_but_never_for_nurse(monkeypatch):
    first = results([ROW.format(id=1, title="Registered Nurse", org="Queensland Health")], 1)
    assert len(_smartjobs(monkeypatch, {("nurse", 0): [first], ("fellow", 0): [NO_MATCH]}, ("nurse", "fellow"))) == 1
    try:
        _smartjobs(monkeypatch, {("nurse", 0): [NO_MATCH], ("fellow", 0): [first]}, ("nurse", "fellow"))
        raise AssertionError("expected SourceError")
    except web.SourceError as err:
        assert "stopped part way" in str(err)
