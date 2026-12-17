"""A free question to the AI over several companies: the plan of the question, the check of the answer (no number
that was not given), the saved question, and the endpoints. Offline: the AI and SEC are stand-ins."""
import time

import pytest

import make_fixtures
import make_s1
import server
from analyst import ai, ask, compare, pipeline, sources
from analyst.i18n import using
from app_client import client, stranger


def page():
    return client(headers={"Origin": "http://127.0.0.1:8765", "Sec-Fetch-Site": "same-origin"})


@pytest.fixture
def two(monkeypatch, tmp_path):
    monkeypatch.setattr(pipeline, "DOCS", tmp_path / "docs")
    a = pipeline.run({"kind": "upload", "data": make_fixtures.sec().encode(), "lang": "en"}, server.USER, lambda *_: None)
    b = pipeline.run({"kind": "upload", "data": make_s1.s1().encode(), "lang": "en"}, server.USER, lambda *_: None)
    return a, b


def fake_ai(monkeypatch, plan: dict, answer: dict):
    calls = []

    def call(prompt, schema, max_tokens=8000, web=False):
        calls.append(prompt)
        return dict(plan if schema is ask.PLAN_SCHEMA else answer)
    monkeypatch.setattr(ai, "call", call)
    monkeypatch.setattr(ai, "available", lambda: True)
    monkeypatch.setattr(ai, "provider_name", lambda: "Test AI")
    return calls


def test_plan_keeps_known_figures_and_falls_back(monkeypatch):
    fake_ai(monkeypatch, {"companies": ["AAPL", " ", "AAPL", "MSFT"], "metrics": ["net_margin", "nonsense"], "period": "quarterly"}, {})
    p = ask.plan("Who earns more?", [])
    assert p == {"companies": ["AAPL", "MSFT"], "metrics": ["net_margin"], "period": "quarterly"}
    # no valid figure from the AI: the figures named in the question, then the profitability group
    fake_ai(monkeypatch, {"companies": [], "metrics": ["nonsense"], "period": "yearly"}, {})
    assert ask.plan("Compare the net margin", [])["metrics"] == ["net_margin"]
    p = ask.plan("Who is doing better?", [])
    assert p["metrics"] == list(compare.GROUPS["profitability"]) and p["period"] == "annual"


def test_plan_without_an_answer_still_has_figures(monkeypatch):
    monkeypatch.setattr(ai, "call", lambda *a, **k: None)
    assert ask.plan("Compare revenue", [])["metrics"] == ["revenue"]


def _table(two):
    with using("en"):
        return compare.table(list(two), ["revenue", "net_margin"])


def test_check_drops_sentences_with_numbers_not_given(two):
    tbl = _table(two)
    rev = tbl["cells"]["revenue"][0]["display"]                  # "$120 bn"
    res = {"answer": f"{two[0]['title']} has revenue of {rev}. It will double to $240 bn next year. Margins differ.",
           "points": [{"text": f"Revenue: {rev}.", "metrics": ["revenue", "ghost"]}, {"text": "Shares will rise 77%.", "metrics": []}]}
    out = ask.check(res, tbl)
    assert "240" not in out["answer"] and rev in out["answer"] and "Margins differ." in out["answer"]
    assert out["points"] == [{"text": f"Revenue: {rev}.", "metrics": ["revenue"]}]


def test_check_fails_when_nothing_is_left(two):
    with pytest.raises(sources.SourceError):
        ask.check({"answer": "Revenue is 999 bn.", "points": [{"text": "Up 77%.", "metrics": []}]}, _table(two))


def test_run_reads_the_companies_saves_and_reloads(two, monkeypatch):
    a, b = two
    by_ticker = {"EXMP": a, "NEWCO": b}
    read = []
    monkeypatch.setattr(sources, "sec_lookup", lambda q: {"cik": 1, "ticker": q.upper(), "name": q} if q.upper() in by_ticker else None)
    monkeypatch.setattr(sources, "sec_search", lambda q, limit=8: [])

    def run(req, user, progress):
        read.append(req)
        return by_ticker[req["query"]]
    monkeypatch.setattr(pipeline, "run", run)
    tbl_rev = None
    with using("en"):
        tbl_rev = compare.table([a, b], ["revenue"])["cells"]["revenue"][0]["display"]
    fake_ai(monkeypatch, {"companies": ["EXMP", "NEWCO", "Nowhere Corp"], "metrics": ["revenue"], "period": "annual"},
            {"answer": f"{a['title']} has the larger revenue, {tbl_rev}.", "points": []})
    out = ask.run({"question": "Who sells more?", "lang": "en"}, server.USER, lambda *_: None)
    assert pipeline.ID.fullmatch(out["id"])
    assert [r["form"] for r in read] == ["", ""] and all(r["kind"] == "sec" for r in read)
    saved = ask.load(out["id"], server.USER)
    assert saved["ids"] == [a["id"], b["id"]] and saved["metrics"] == ["revenue"] and saved["not_found"] == ["Nowhere Corp"]
    assert saved["by"] == "Test AI" and tbl_rev in saved["answer"] and saved["question"] == "Who sells more?"
    assert ask.load(out["id"], "someone else") is None


def test_run_uses_the_chosen_companies_and_quarterly_forms(two, monkeypatch):
    a, b = two
    read = []
    monkeypatch.setattr(sources, "sec_lookup", lambda q: {"cik": 1, "ticker": "EXMP", "name": q})
    monkeypatch.setattr(sources, "sec_search", lambda q, limit=8: [])
    monkeypatch.setattr(pipeline, "run", lambda req, user, progress: read.append(req) or a)
    fake_ai(monkeypatch, {"companies": ["EXMP"], "metrics": ["revenue"], "period": "quarterly"},
            {"answer": "The revenue differs.", "points": []})
    out = ask.run({"question": "Revenue?", "ids": [b["id"]], "lang": "en"}, server.USER, lambda *_: None)
    assert [r["form"] for r in read] == ["10-Q"]
    assert ask.load(out["id"], server.USER)["ids"] == [b["id"], a["id"]]


def test_run_with_no_company_found_fails(two, monkeypatch):
    monkeypatch.setattr(sources, "sec_lookup", lambda q: None)
    monkeypatch.setattr(sources, "sec_search", lambda q, limit=8: [])
    fake_ai(monkeypatch, {"companies": ["Nowhere"], "metrics": ["revenue"], "period": "annual"}, {"answer": "x", "points": []})
    with pytest.raises(sources.SourceError):
        ask.run({"question": "Revenue of Nowhere?", "lang": "en"}, server.USER, lambda *_: None)


def test_ask_endpoint_needs_an_ai_and_a_short_question(two, monkeypatch):
    monkeypatch.setattr(ai, "available", lambda: False)
    assert page().post("/api/ask", json={"question": "Who earns more?"}).status_code == 409
    monkeypatch.setattr(ai, "available", lambda: True)
    assert page().post("/api/ask", json={"question": "x" * 1001}).status_code == 400
    assert page().post("/api/ask", json={"question": "  "}).status_code == 400
    assert page().post("/api/ask", json={"question": "Revenue?", "ids": ["../x"]}).status_code == 400
    assert page().post("/api/ask", json={"question": "Revenue?", "ids": [f"{i:016x}" for i in range(9)]}).status_code == 400
    assert stranger().post("/api/ask", json={"question": "Revenue?"}).status_code == 401


def test_ask_job_then_the_saved_question_with_its_table(two, monkeypatch):
    a, b = two
    with using("en"):
        rev = compare.table([a, b], ["revenue"])["cells"]["revenue"][0]["display"]
    fake_ai(monkeypatch, {"companies": [], "metrics": ["revenue"], "period": "annual"},
            {"answer": f"The first has {rev} of revenue.", "points": [{"text": f"{rev}.", "metrics": ["revenue"]}]})
    c = page()
    jid = c.post("/api/ask", json={"question": "Who sells more?", "ids": [a["id"], b["id"]], "lang": "en"}).json()["job"]
    for _ in range(100):
        j = c.get(f"/api/job/{jid}").json()
        if j["status"] != "running":
            break
        time.sleep(0.05)
    assert j["status"] == "done", j
    got = c.get(f"/api/ask/{j['analysis_id']}").json()
    assert got["question"] == "Who sells more?" and got["table"]["cells"]["revenue"][0]["display"] == rev
    assert "owner" not in got
    assert c.get("/api/ask/0000000000000000").status_code == 404
    assert c.get("/api/ask/zz").status_code == 404
    r = c.get("/api/compare/export", params={"ask": j["analysis_id"], "fmt": "xlsx"})
    assert r.status_code == 200 and r.content[:2] == b"PK"
