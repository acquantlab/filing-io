"""Companies side by side: the catalog of figures and ratios, what a user types to ask for them (nine languages), and
the comparison table with its best and worst values, changes and notes. Offline, on synthetic documents."""
import pytest

import make_fixtures
from analyst import compare, financials as F, i18n, pipeline


@pytest.fixture(scope="module")
def tenk(tmp_path_factory):
    saved = pipeline.DOCS
    pipeline.DOCS = tmp_path_factory.mktemp("docs")
    try:
        yield pipeline.run({"kind": "upload", "data": make_fixtures.sec().encode(), "lang": "en"}, "tester", lambda *_: None)
    finally:
        pipeline.DOCS = saved


def fake(aid, title, values, cur="USD", flow=("FY2026", "FY2025"), page=7):
    """An analysis as the pipeline saves it, from {metric: (current, prior)}."""
    m = {k: {"kind": F.METRICS[k][2], "cur": {"value": c, "page": page}, "prev": {"value": p, "page": page} if p is not None else None}
         for k, (c, p) in values.items()}
    fin = pipeline._fin_data(m, F.derive(m), cur, list(flow))
    fin["periods"] = {"flow": list(flow), "stock": list(flow)}
    return {"id": aid, "title": title, "subtitle": "10-K", "source": f"https://www.sec.gov/{aid}", "lang": "en", "fin": fin}


def test_catalog_values_from_a_10k(tenk):
    v = compare.values(tenk)
    assert v["revenue"]["cur"] == 120e9 and v["revenue"]["prev"] == 100e9 and v["revenue"]["pages"] == [3]
    assert v["roe"]["cur"] == pytest.approx(40e9 / 160e9)
    assert v["roa"]["cur"] == pytest.approx(40e9 / 300e9)
    assert v["net_debt"]["cur"] == pytest.approx(45e9 - 30e9)
    assert v["debt_to_equity"]["cur"] == pytest.approx(45e9 / 160e9)
    assert v["net_margin"]["cur"] == pytest.approx(40e9 / 120e9)
    assert v["growth_revenue"]["cur"] == pytest.approx(0.2) and v["growth_revenue"]["prev"] is None
    # a ratio cites the pages of the figures it is computed from
    assert set(v["roe"]["pages"]) == {tenk["fin"]["metrics"]["net_income"]["page"], tenk["fin"]["metrics"]["equity"]["page"]}
    assert set(v["fcf"]["pages"]) == {5}
    assert compare.values({"id": "x", "title": "No statements"}) == {}


def test_every_catalog_entry_has_a_group_or_stands_alone_and_a_label_in_each_language():
    for gid, (it, en, keys) in compare.GROUPS.items():
        assert keys and all(k in compare.CATALOG for k in keys), gid
    for lang in i18n.LANGS:
        with i18n.using(lang):
            assert all(compare.label(k).strip() for k in compare.CATALOG), lang


@pytest.mark.parametrize("text, keys", [
    ("margine netto, debito", ["net_margin", "debt"]),
    ("net margin and net debt", ["net_margin", "net_debt"]),
    ("Umsatz", ["revenue"]),
    ("营收", ["revenue"]),
    ("chiffre d'affaires et marge nette", ["revenue", "net_margin"]),
    ("FCF", ["fcf"]),
    ("eps, roe", ["eps_diluted", "roe"]),
    ("Free cash flow", ["fcf"]),
    ("fatturato", ["revenue"]),
    ("margine lordo", ["gross_margin"]),
])
def test_match_in_nine_languages(text, keys):
    assert compare.match(text) == keys


def test_a_group_name_brings_its_figures():
    assert compare.match("redditività") == list(compare.GROUPS["profitability"][2])
    assert compare.match("Solidity")[:2] == list(compare.GROUPS["solidity"][2])[:2]


def test_suggest_completes_the_last_term():
    assert compare.suggest("revenue, net mar")[0] == "net_margin"
    assert "revenue" in compare.suggest("ricav")
    assert compare.suggest("x") == []


@pytest.mark.parametrize("text, q", [
    ("Chi ha il margine più alto?", True),
    ("who is the most indebted company here", True),
    ("margine netto, debito", False),
    ("revenue", False),
    ("哪家公司的营收最高？", True),
])
def test_is_question(text, q):
    assert compare.is_question(text) is q


def test_table_best_worst_and_notes():
    a = fake("a" * 16, "Alpha", {"revenue": (100e9, 90e9), "net_income": (20e9, 15e9), "equity": (50e9, 40e9)})
    b = fake("b" * 16, "Beta", {"revenue": (50e9, 60e9), "net_income": (15e9, 16e9), "equity": (30e9, 30e9)})
    t = compare.table([a, b], ["net_margin", "revenue", "roe", "nonsense", "revenue"])
    assert [m["key"] for m in t["metrics"]] == ["net_margin", "revenue", "roe"]
    assert [c["title"] for c in t["companies"]] == ["Alpha", "Beta"]
    assert t["best"]["net_margin"] == 1 and t["worst"]["net_margin"] == 0          # 30% beats 20%
    assert t["best"]["revenue"] == 0 and t["worst"]["revenue"] == 1
    assert t["cells"]["revenue"][0]["display"] == "$100B" and t["cells"]["revenue"][0]["pages"] == [7]
    assert t["notes"] == []


def test_mixed_currencies_rank_only_ratios():
    a = fake("a" * 16, "Alpha", {"revenue": (100e9, 90e9), "net_income": (20e9, 15e9)})
    e = fake("e" * 16, "Euro SE", {"revenue": (80e9, 70e9), "net_income": (8e9, 9e9)}, cur="EUR")
    t = compare.table([a, e], ["revenue", "net_margin"])
    assert t["best"]["revenue"] is None and t["worst"]["revenue"] is None
    assert t["best"]["net_margin"] == 0
    assert any("EUR" in n and "USD" in n for n in t["notes"])


def test_a_company_without_statements_gets_empty_cells_and_a_note():
    a = fake("a" * 16, "Alpha", {"revenue": (100e9, 90e9), "net_income": (20e9, 15e9)})
    p = {"id": "c" * 16, "title": "Prospectus Co", "subtitle": "S-1"}
    t = compare.table([a, p], ["revenue"])
    assert t["cells"]["revenue"][1] is None and t["companies"][1]["comparable"] is False
    assert t["best"]["revenue"] is None                       # one value is no ranking
    assert any("Prospectus Co" in n for n in t["notes"])


def test_different_periods_are_noted():
    a = fake("a" * 16, "Alpha", {"revenue": (100e9, 90e9), "net_income": (20e9, 15e9)}, flow=("FY to Sep 2026", "FY to Sep 2025"))
    b = fake("b" * 16, "Beta", {"revenue": (50e9, 60e9), "net_income": (15e9, 16e9)}, flow=("FY to Jun 2026", "FY to Jun 2025"))
    t = compare.table([a, b], ["revenue"])
    assert [c["flow"] for c in t["companies"]] == ["FY to Sep 2026", "FY to Jun 2026"]
    assert len(t["notes"]) == 1


def test_change_kinds():
    a = fake("a" * 16, "Alpha", {"revenue": (120e9, 100e9), "net_income": (30e9, 20e9), "current_assets": (30e9, 20e9),
                                 "current_liabilities": (20e9, 20e9)})
    t = compare.table([a], ["revenue", "net_margin", "current_ratio", "growth_revenue"])
    c = {k: t["cells"][k][0] for k in t["cells"]}
    assert c["revenue"]["change_display"] == "+20.0%"
    assert c["net_margin"]["change_display"] == "+5.0 pt"                   # 25% against 20%
    assert c["current_ratio"]["display"] == "1.5x" and c["current_ratio"]["change_display"] == "+0.5x"
    assert c["growth_revenue"]["display"] == "+20.0%" and c["growth_revenue"]["change_display"] == ""
    loss = fake("l" * 16, "Loss", {"revenue": (10e9, 12e9), "net_income": (-1e9, 1e9)})
    assert compare.table([loss], ["net_income"])["cells"]["net_income"][0]["change_display"] == ""   # across zero
    with i18n.using("it"):
        assert compare.table([a], ["net_margin"])["cells"]["net_margin"][0]["change_display"] == "+5,0 pt"


@pytest.mark.parametrize("lang", [c for c in i18n.LANGS if c not in ("it", "en")])
def test_every_figure_and_group_is_translated(lang):
    i18n.MISSING.clear()
    with i18n.using(lang):
        for k in compare.CATALOG:
            compare.label(k)
        for g in compare.GROUPS:
            compare.group_label(g)
    assert not sorted(en for code, en in i18n.MISSING if code == lang)


def test_cells_cite_the_page_as_printed_and_keep_its_position():
    # the reader and the reports cite the number printed on the page ("F-2"); links go to the page's position (3)
    a = {"id": "a" * 16, "title": "A", "page_labels": {"3": "F-2"},
         "fin": {"currency": "USD", "metrics": {"revenue": {"cur": 100e6, "prev": 90e6, "page": 3}}, "derived": {}}}
    b = {"id": "b" * 16, "title": "B", "fin": {"currency": "USD", "metrics": {"revenue": {"cur": 50e6, "prev": 40e6, "page": 7}}, "derived": {}}}
    t = compare.table([a, b], ["revenue"])
    assert t["cells"]["revenue"][0]["pages"] == [3] and t["cells"]["revenue"][0]["cites"] == ["F-2"]
    assert t["cells"]["revenue"][1]["cites"] == ["7"]
    from analyst import compare_export
    assert "p. F-2" in compare_export.csv(t, "en").decode("utf-8-sig")
