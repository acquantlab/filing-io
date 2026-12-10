"""Layouts met in real filings (10-K, bank 10-Q, inline XBRL), rebuilt with made-up companies and numbers."""
import sys
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).parent))
from analyst import ai, financials, ixbrl, pipeline, sources  # noqa: E402


@pytest.fixture
def no_ai(monkeypatch, tmp_path):
    monkeypatch.setattr(pipeline, "DOCS", tmp_path / "docs")
    monkeypatch.setattr(ai.config, "OPENROUTER_API_KEY", "")


def _pdf(path: Path, pages: list[list[tuple]]) -> bytes:
    """pages of (x, y, text, bold, right-aligned) lines."""
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(path), pagesize=letter)
    for lines in pages:
        for x, y, s, bold, right in lines:
            c.setFont("Helvetica-Bold" if bold else "Helvetica", 9)
            (c.drawRightString if right else c.drawString)(x, y, s)
        c.showPage()
    c.save()
    return path.read_bytes()


def _statement(title: str, unit: str, head: list[str], rows: list[tuple], above: str = "") -> list[tuple]:
    xs = [400, 470, 540][-len(head):]
    out = [(50, 740, title, True, False), (50, 725, unit, False, False)]
    if above:
        out.append((540, 712, above, True, True))
    out += [(x, 700, h, True, True) for x, h in zip(xs, head)]
    y = 680
    for label, *vals in rows:
        if "\n" in label:                                 # a label wrapped onto two lines
            first, label = label.split("\n")
            out.append((50, y, first, False, False))
            y -= 12
        out.append((50, y, label, False, False))
        out += [(x, y, v, False, True) for x, v in zip(xs, vals)]
        y -= 16
    return out


def test_10k_ascending_years_wrapped_label_and_cover(no_ai, tmp_path):
    pytest.importorskip("reportlab")
    cover = [(50, 740, "UNITED STATES", True, False), (50, 725, "SECURITIES AND EXCHANGE COMMISSION", True, False),
             (50, 700, "FORM 10-K", True, False), (50, 680, "Commission file number 1-12345", False, False),
             (50, 650, "Example Outdoor Corp.", True, False), (50, 638, "(Exact name of registrant as specified in its charter)", False, False),
             (50, 610, "Common Stock, par value $.01 per share EXO New York Stock Exchange", False, False),
             (50, 598, "(17 CFR 240.13e-4(c)) Pre-commencement communications pursuant to Rule 13e-4(c)", False, False)]
    years = ["2022", "2023", "2024"]                     # oldest first, as some filers print them
    ops = _statement("CONSOLIDATED STATEMENTS OF OPERATIONS", "(Millions, except per share data)", years, [
        ("Net sales", "$1,000", "$1,100", "$1,260"), ("Total operating expenses", "900", "980", "1,110"),
        ("Operating income", "100", "120", "150"), ("Income before income taxes", "95", "115", "140"),
        ("Provision for income taxes", "20", "25", "30"), ("Net income", "75", "90", "110"),
        ("Diluted earnings per share attributable to Example", "0.75", "0.90", "1.10"),
        ("Weighted-average diluted shares", "100", "100", "100")], above="Year Ended December 31,")
    bs = _statement("CONSOLIDATED BALANCE SHEETS", "(Millions)", ["2023", "2024"], [
        ("Total assets", "2,000", "2,300"), ("Total liabilities", "1,200", "1,350"), ("Total stockholders’ equity", "800", "950")],
        above="December 31,")
    cf = _statement("CONSOLIDATED STATEMENTS OF CASH FLOWS", "(Millions)", years, [
        ("Net cash provided by operating activities", "150", "170", "200"),
        ("Purchases of property and equipment", "(50)", "(60)", "(70)"),
        ("Net cash used in investing activities", "(60)", "(70)", "(80)"),
        ("Net cash used in financing activities", "(40)", "(50)", "(60)"),
        ("Effect of exchange\nrate changes on cash", "(2)", "(3)", "(6)"),
        ("Net increase in cash and cash equivalents", "48", "47", "54")], above="Year Ended December 31,")
    data = _pdf(tmp_path / "exo.pdf", [cover, ops, bs, cf])
    a = pipeline.run({"kind": "upload", "data": data, "name": "exo-10k.pdf", "lang": "en"}, "tester", lambda *_: None)
    assert a["title"] == "Example Outdoor Corp."
    card = {t["key"]: t for t in a["card"]}
    assert card["revenue"]["display"] == "$1.3B" and card["revenue"]["yoy_display"] == "+14.5%" and card["revenue"]["vs"] == "FY2023"
    assert card["net_income"]["display"] == "$110M" and card["eps_diluted"]["display"] == "$1.10"
    assert card["fcf"]["display"] == "$130M"
    names = {c["name"]: c["ok"] for c in a["checks"]}
    assert all(names.values()) and any(n.startswith("Operating + investing") for n in names)
    assert not [f for f in a["facts"].values() if f["display"].startswith("(17")]


def test_bank_quarter_codes_compare_with_the_same_quarter(no_ai, tmp_path):
    pytest.importorskip("reportlab")
    page = _statement("CONSOLIDATED STATEMENTS OF INCOME", "(in millions, except per share data)", ["1Q24", "4Q23", "1Q23"], [
        ("Total net revenue", "40,000", "38,000", "36,000"), ("Net income", "12,000", "10,000", "11,000"),
        ("Diluted earnings per share", "4.00", "3.30", "3.60")])
    data = _pdf(tmp_path / "bank.pdf", [[(50, 740, "Example Bancorp", True, False)], page])
    a = pipeline.run({"kind": "upload", "data": data, "name": "bank-10q.pdf", "lang": "en"}, "tester", lambda *_: None)
    card = {t["key"]: t for t in a["card"]}
    assert card["revenue"]["yoy_display"] == "+11.1%" and card["revenue"]["vs"] == "1Q23"
    assert a["fin"]["periods"]["flow"] == ["1Q24", "1Q23"]


def _m(**vals):
    return {k: {"cur": {"value": v, "page": 1}} for k, v in vals.items()}


def test_cash_check_with_held_for_sale_line_and_unread_fx():
    ok = financials.checks(_m(cfo=-4650, cfi=-5897, cff=7574, fx_effect=-1278, cash_hfs=297, cash_change=-3954))
    assert [c["ok"] for c in ok] == [True]
    gap = financials.checks(_m(cfo=6322.2, cfi=-3583.4, cff=-2807.6, cash_change=-101.2))
    assert not gap[0]["ok"] and "exchange-rate or scope effects" in gap[0]["detail"]


def test_page_containers_and_reflowed_text():
    pf = "".join(f'<div class="pf" id="p{i}"><p>Page {i} text</p></div>' for i in range(1, 6))
    d = ixbrl.parse(f'<html><body><div class="wrapper">{pf}</div></body></html>'.encode())
    assert len(d.pages) == 5
    flow = "".join(f"<h2>Section {i}</h2>" + "<p>" + "Narrative text. " * 120 + "</p>" for i in range(30))
    d = ixbrl.parse(f"<html><body><div>{flow}</div></body></html>".encode())
    assert len(d.pages) > 5 and all(len(p) < 20000 for p in d.pages)


def test_busy_server_is_retried_and_huge_documents_refused(tmp_path, monkeypatch):
    hits = []

    def handler(req):
        hits.append(1)
        if len(hits) < 3:
            return httpx.Response(429, headers={"retry-after": "1"})
        return httpx.Response(200, content=b"x" * 2000)

    monkeypatch.setattr(sources, "CACHE", tmp_path)
    monkeypatch.setattr(sources, "_client", httpx.Client(transport=httpx.MockTransport(handler)))
    monkeypatch.setattr(sources.time, "sleep", lambda s: None)
    assert sources.fetch("https://www.sec.gov/x.htm", ttl=None) == b"x" * 2000 and len(hits) == 3
    with pytest.raises(sources.SourceError):
        sources.fetch("https://www.sec.gov/y.htm", ttl=None, max_bytes=1000)
    assert sources.MAX_SEC_DOC >= 100_000_000


def test_column_headers_and_dates_seen_in_real_10ks():
    from analyst import statements as S
    # a dateline naming the years in prose runs into the column header (Oracle, AES, PepsiCo)
    assert S.header_years("STATEMENTS OF OPERATIONS For the Years Ended May 31, 2023, 2022 and 2021 Year Ended May 31, "
                          "(in millions, except per share data) 2023 2022 2021 Revenues") == [2023, 2022, 2021]
    assert S.header_years("Years ended December 31, 2022, 2021, and 2020 2022 2021 2020 (in millions") == [2022, 2021, 2020]
    assert S.header_years("Fiscal years ended December 31, 2022, December 25, 2021 and December 26, 2020\n"
                          "(in millions except per share amounts)\n2022 2021 2020\nNet Revenue") == [2022, 2021, 2020]
    # three balance sheet columns, one year repeated (Foot Locker): kept as printed
    assert S.header_years("October 29, October 30, January 29, 2022 2021 2022 ASSETS") == [2022, 2021, 2022]
    # a balance sheet headed by its date alone (Microsoft, Nike)
    p = S.page_period("BALANCE SHEETS (In millions) June 30, 2023 2022 Assets Current assets: Cash")
    assert p["instant"] and (p["month"], p["day"]) == (6, 30)
    # footnote letters on a label (JPMorgan); a long label (Pfizer)
    assert S.match("Total assets(a)") == "total_assets" and S.match("Cost of sales (a)") == "cost_of_revenue"
    assert S.match("Income from continuing operations before provision/(benefit) for taxes on income") == "pretax_income"
    assert S.match("Consolidated net income attributable to Walmart") == "net_income"
    assert S.match("Net income/(loss) attributable to common shareholders") == "net_income"
    assert S.match("Net income/(loss) attributable to noncontrolling interest") is None
    assert S.match("Net operating revenues") == "revenue"


def test_statement_printed_below_a_release_and_statement_pages():
    from analyst import statements as S
    release = ("forward-looking statements, see the Annual Report on Form 10-K for the year ended Dec. 31, 2022. " * 10 +
               "Consolidated Statements of Earnings (in millions) Quarters Ended Six Months Ended June 25, 2023 June 26, 2022 "
               "June 25, 2023 June 26, 2022 Net sales $ 16,693 $ 15,446 $ 31,819 $ 30,490")
    start = S.statement_start(release)
    assert release[start:].startswith("Consolidated Statements of Earnings")
    assert S.page_period(release[start:])["months"] == 3
    audit = "Report of Independent Registered Public Accounting Firm. We have audited the consolidated balance sheets and the " \
            "consolidated statements of income for the years ended May 31, 2023 and 2022 " + "1,234 " * 20
    stmt = "CONSOLIDATED STATEMENTS OF INCOME YEAR ENDED MAY 31, (In millions) 2023 2022 2021 Revenues $ 51,217 " + "1,234 " * 20
    assert S.statement_pages([audit, stmt]) == [1]


def test_amounts_and_per_share_under_one_label_and_a_two_digit_amount(no_ai, tmp_path):
    """PepsiCo prints "Diluted" over EPS and over the share count; Pfizer "Net income attributable to …" over the amount
    and over EPS; 3M's prior-quarter net income is $78 million, between larger amounts."""
    pytest.importorskip("reportlab")
    ops = _statement("CONSOLIDATED STATEMENT OF INCOME", "(Millions, except per share amounts)", ["2023", "2022"], [
        ("Net sales", "$8,325", "$8,702"), ("Total operating expenses", "16,020", "8,105"), ("Operating income (loss)", "(7,695)", "597"),
        ("Income (loss) before income taxes", "(8,734)", "(13)"), ("Provision (benefit) for income taxes", "(1,898)", "(95)"),
        ("Net income (loss) attributable to Example", "(6,836)", "78"),
        ("Net income (loss) attributable to Example", "(12.35)", "0.14"),
        ("Diluted", "(12.35)", "0.14"), ("Diluted", "553.9", "572.7")], above="Three months ended June 30,")
    data = _pdf(tmp_path / "q.pdf", [[(50, 740, "Example Company", True, False)], ops])
    a = pipeline.run({"kind": "upload", "data": data, "name": "q.pdf", "lang": "en"}, "tester", lambda *_: None)
    card = {t["key"]: t for t in a["card"]}
    assert card["net_income"]["display"] == "−$6.8B" and card["net_income"]["prev_display"] == "$78.0M"
    assert card["eps_diluted"]["display"] == "−$12.35"


def test_a_dash_keeps_the_amounts_in_their_own_columns(no_ai, tmp_path):
    """Netflix 2022: "Repurchases of common stock — (600,022) —" is a 2021 buyback, not a 2022 one."""
    pytest.importorskip("reportlab")
    cf = _statement("CONSOLIDATED STATEMENTS OF CASH FLOWS", "(in thousands)", ["2022", "2021", "2020"], [
        ("Net income", "$ 4,491,924", "$ 5,116,228", "$ 2,761,395"),
        ("Net cash provided by operating activities", "2,026,257", "392,610", "2,427,077"),
        ("Purchases of property and equipment", "(407,729)", "(524,585)", "(497,923)"),
        ("Net cash used in investing activities", "(2,076,392)", "(1,339,853)", "(505,354)"),
        ("Repurchases of common stock", "—", "(600,022)", "—"),
        ("Dividends paid", "(10,000)", "—", "(9,000)"),
        ("Net cash used in financing activities", "(664,254)", "(1,149,776)", "1,237,311")])
    data = _pdf(tmp_path / "k.pdf", [[(50, 740, "Example Streaming, Inc.", True, False)], cf])
    a = pipeline.run({"kind": "upload", "data": data, "name": "k.pdf", "lang": "en"}, "tester", lambda *_: None)
    m = a["fin"]["metrics"]
    assert m["buybacks"]["cur"] == 0 and m["buybacks"]["prev"] == 600_022_000     # none in 2022: the dash
    assert m["dividends"]["cur"] == 10_000_000 and not m["dividends"]["prev"]
    assert m["capex"]["cur"] == 407_729_000 and m["capex"]["prev"] == 524_585_000


def test_a_row_read_by_ocr_a_hair_uneven_is_one_row(no_ai, tmp_path):
    """OCR sets the figures of one line up to a point apart (Ulta's earnings release read as a scan: "Net income
    $ 300,102" at 277.0, "$ 295,677" at 277.5), with the 26 weeks' table under the quarter's on the same page."""
    pytest.importorskip("reportlab")
    from analyst import generic, i18n
    rows = [("Net sales", "2,529,809", "2,297,113", "5,164,072", "4,643,014"),
            ("Cost of sales", "1,536,197", "1,368,949", "3,115,603", "2,773,824"),
            ("Gross profit", "993,612", "928,164", "2,048,469", "1,869,190"),
            ("Operating income", "391,642", "391,428", "833,712", "829,136"),
            ("Income before income taxes", "396,091", "391,536", "845,509", "828,843"),
            ("Income tax expense", "95,989", "95,859", "198,356", "201,771"),
            ("Net income", "300,102", "295,677", "647,153", "627,072")]
    lines = [(50, 755, "Example Beauty, Inc.", True, False), (50, 742, "Consolidated Statements of Income", True, False),
             (50, 730, "(In thousands, except per share data)", False, False)]
    for top, head, k in ((705, "13 Weeks Ended", 1), (440, "26 Weeks Ended", 3)):
        lines += [(470, top, head, True, True), (400, top - 12, "July 29, 2023", True, True), (540, top - 12, "July 30, 2022", True, True)]
        y = top - 30
        for label, *v in rows:
            lines += [(50, y, label, False, False), (400, y, v[k - 1], False, True), (540, y, v[k], False, True)]
            y -= 16
    data = _pdf(tmp_path / "r.pdf", [lines])
    with i18n.using("en"):
        g = generic.pdf_document(data, tmp_path / "img", "/x")
        rows_at: dict = {}
        for f in g["facts"]:
            if f["y"] < 300:                              # the quarter's table, as OCR sets it: the first figure of each
                rows_at.setdefault((f["label"], round(f["y"])), []).append(f)     # row a hair above the other
        for fs in rows_at.values():
            for i, f in enumerate(sorted(fs, key=lambda f: f["x1"])):
                f["y"] = int(f["y"]) + (0.4 if i == 0 else 0.6)
        m = pipeline._statement_metrics(g)["metrics"]
    assert (m["net_income"]["cur"]["display"], m["net_income"]["prev"]["display"]) == ("300,102", "295,677")
    assert (m["gross_profit"]["cur"]["display"], m["gross_profit"]["prev"]["display"]) == ("993,612", "928,164")
