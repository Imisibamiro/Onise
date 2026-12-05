"""Ad texts handed over from a snapshot go into the ad store under the same id Onise's Workday source gives the ad."""
from onise import run, seed
from onise.sources import workday


def test_a_handed_over_text_lands_where_the_workday_source_looks(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "CACHE", tmp_path)
    emp = {"tenant": "demosite", "wd": "wd1", "site": "Careers"}
    base, api, board = workday._board(emp)
    listed = workday._jobs(base, api, "demosite", "Careers",
                           {"/job/Leeds/Staff-Nurse_R123": {"title": "Staff Nurse", "loc": "Leeds", "posted": ""}})[0]
    url = listed["url"]
    other = "https://jobs.demosite.org/1"
    n = seed.seed("us", {url: "Ward nurse wanted.", other: "x"}, "2026-12-04T14:30:00+00:00", "a snapshot")
    assert n["added"] == 1 and n["not_workday"] == 1
    saved = run.AdStore("us").get(run.job_id("us", listed["key"]))
    assert saved["text"] == "Ward nurse wanted." and saved["fetched"].startswith("2026-12-04")
    # a second hand-over never replaces a text already saved
    assert seed.seed("us", {url: "Something else."}, "2026-12-05", "b")["had_text"] == 1
    assert run.AdStore("us").get(run.job_id("us", listed["key"]))["text"] == "Ward nurse wanted."


def test_the_daily_snapshot_lookup_matches_on_the_requisition_number(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "CACHE", tmp_path)
    monkeypatch.setattr(seed.urllib.request, "urlopen", lambda *a, **k: (_ for _ in ()).throw(OSError()))
    ours = "https://demosite.wd1.myworkdayjobs.com/Careers/job/Leeds/Staff-Nurse_R123"
    rows = [("https://demosite.wd1.myworkdayjobs.com/en-US/Careers/job/Leeds-UK/Staff-Nurse_R123", "Ward nurse. " * 30),
            ("https://demosite.wd1.myworkdayjobs.com/Careers/job/Leeds/Porter_R999", "Porter. " * 40),
            ("https://demosite.wd1.myworkdayjobs.com/Careers/job/Leeds/Short_R5", "Too short.")]
    asked = []
    texts, made = seed.from_snapshot("us", [ours], query=lambda sql: asked.append(sql) or rows)
    assert list(texts) == [ours] and texts[ours].startswith("Ward nurse.") and made == ""
    assert "demosite." in asked[0]
