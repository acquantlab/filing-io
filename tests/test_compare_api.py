"""Compare through the app: the catalog and what the user types, the table, and the downloads (Excel, CSV, PDF,
PowerPoint) opened back and checked. Offline, on synthetic documents."""
import csv
import io

import pytest
from pptx import Presentation

import make_fixtures
import make_s1
import server
from analyst import compare, compare_export, pipeline
from app_client import client, stranger
from test_exports import deck_text, sheets


def page():
    return client(headers={"Origin": "http://127.0.0.1:8765", "Sec-Fetch-Site": "same-origin"})


@pytest.fixture
def two(monkeypatch, tmp_path):
    monkeypatch.setattr(pipeline, "DOCS", tmp_path / "docs")
    a = pipeline.run({"kind": "upload", "data": make_fixtures.sec().encode(), "lang": "en"}, server.USER, lambda *_: None)
    b = pipeline.run({"kind": "upload", "data": make_s1.s1().encode(), "lang": "en"}, server.USER, lambda *_: None)
    return a, b


def test_catalog_and_match_answer_in_the_interface_language():
    c = page()
    cat = c.get("/api/compare/catalog").json()
    assert {g["id"] for g in cat["groups"]} == set(compare.GROUPS)
    assert len(cat["metrics"]) == len(compare.CATALOG)
    m = c.get("/api/compare/match", params={"q": "margine netto, deb"}).json()
    assert m["keys"] == ["net_margin"] and m["question"] is False
    assert m["suggest"][0]["key"] in ("debt", "debt_noncurrent", "debt_current", "debt_to_equity", "debt_to_assets")
    c.cookies.set("ui_lang", "it")
    assert next(x for x in c.get("/api/compare/catalog").json()["metrics"] if x["key"] == "revenue")["label"] == "Ricavi"
    assert c.get("/api/compare/match", params={"q": "Chi ha più debito?"}).json()["question"] is True


def test_catalog_groups_hold_figure_keys():
    # a group's keys go straight into /api/compare/table: they must be keys of the catalog, in the group's order
    cat = page().get("/api/compare/catalog").json()
    for g in cat["groups"]:
        assert g["keys"] == list(compare.GROUPS[g["id"]][2])
        assert all(k in compare.CATALOG for k in g["keys"])


def test_table_of_two_documents(two):
    a, b = two
    r = page().post("/api/compare/table", json={"ids": [a["id"], b["id"], a["id"]], "metrics": ["revenue", "net_margin"], "lang": "it"})
    t = r.json()
    assert [c["id"] for c in t["companies"]] == [a["id"], b["id"]]
    assert t["metrics"][0]["label"] == "Ricavi"
    assert t["cells"]["revenue"][0]["display"] == "$120 mld"


@pytest.mark.parametrize("body, code", [
    ({"ids": [], "metrics": ["revenue"]}, 400),
    ({"ids": ["a" * 16] * 1 + [f"{i:016x}" for i in range(9)], "metrics": ["revenue"]}, 400),
    ({"ids": ["../etc/passwd"], "metrics": ["revenue"]}, 400),
    ({"ids": ["0" * 16], "metrics": ["revenue", "rm -rf"]}, 400),
    ({"ids": ["0" * 16], "metrics": ["revenue"] * 21}, 400),
    ({"ids": ["0" * 16], "metrics": []}, 400),
    ({"ids": ["0" * 16], "metrics": ["revenue"]}, 404),
    ({"ids": "0" * 16, "metrics": ["revenue"]}, 400),
])
def test_table_refuses_bad_requests(body, code, two):
    assert page().post("/api/compare/table", json=body).status_code == code


def test_compare_endpoints_answer_only_the_apps_own_page(two):
    a, b = two
    assert stranger().get("/api/compare/catalog").status_code == 401
    evil = client(headers={"Origin": "https://evil.example", "Sec-Fetch-Site": "cross-site"})
    assert evil.post("/api/compare/table", json={"ids": [a["id"]], "metrics": ["revenue"]}).status_code == 403
    assert stranger().get("/api/compare/export", params={"ids": a["id"], "m": "revenue", "fmt": "csv"}).status_code == 401


def _export(a, b, fmt, lang="en", keys="revenue,net_margin,roe"):
    r = page().get("/api/compare/export", params={"ids": f"{a['id']},{b['id']}", "m": keys, "fmt": fmt, "lang": lang})
    assert r.status_code == 200, r.text
    return r


def test_workbook_of_a_comparison(two):
    a, b = two
    r = _export(*two, "xlsx")
    assert "attachment" in r.headers["content-disposition"] and ".xlsx" in r.headers["content-disposition"]
    ws = sheets(r.content)
    assert list(ws) == ["Comparison", "Sources"]
    cmp_ = ws["Comparison"]
    assert "«Revenue (millions)»" in cmp_ and "<v>120000</v>" in cmp_ and "«p. 3»" in cmp_
    assert a["title"] in cmp_ and b["title"] in cmp_
    assert "https://" not in ws["Sources"] or "«https://www.sec.gov" not in ws["Sources"]       # uploads have no address


def test_csv_of_a_comparison(two):
    a, b = two
    r = _export(*two, "csv")
    assert r.headers["content-type"].startswith("text/csv") and r.content.startswith("\ufeff".encode())
    rows = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
    assert rows[0][:3] == ["Company", "Period", "Currency"] and "Revenue" in rows[0] and "Revenue (value)" in rows[0]
    assert rows[1][0] == a["title"] and rows[1][rows[0].index("Revenue (value)")] == "120000000000.0"
    assert len(rows) == 3


def test_pdf_and_slides_of_a_comparison(two):
    pdf = _export(*two, "pdf").content
    assert pdf.startswith(b"%PDF") and len(pdf) > 3000
    texts, charts = deck_text(_export(*two, "pptx", "it").content)
    assert len(texts) == 3 + 2                                   # cover, one slide per figure, the table
    assert "Confronto" in texts[0] and "Ricavi" in texts[1] and len(charts) == 3
    assert [str(c) for c in charts[0].plots[0].categories] == [two[0]["title"], two[1]["title"]]
    assert "p. 3" in texts[1]


@pytest.mark.parametrize("params", [{"fmt": "exe"}, {"m": "nonsense"}, {"ids": "zz"}])
def test_export_refuses_bad_requests(two, params):
    a, b = two
    q = {"ids": f"{a['id']},{b['id']}", "m": "revenue", "fmt": "csv", **params}
    assert page().get("/api/compare/export", params=q).status_code in (400, 404)


def test_workbook_keeps_titles_as_text(two, monkeypatch):
    a, b = two
    t = compare.table([{**a, "title": "=HYPERLINK(\"http://evil\")"}, b], ["revenue"])
    ws = sheets(compare_export.xlsx(t, "en"))
    assert "<f>" not in ws["Comparison"]
