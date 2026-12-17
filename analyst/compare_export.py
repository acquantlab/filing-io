"""A comparison of companies as files: an Excel workbook, a CSV table, a PDF note and a PowerPoint deck.

Every file says where each figure is printed ("p. 34" of each company's own document) and where the documents come
from. The answer of the AI, when the comparison answers a question, is a section marked as written by the AI.
"""
from __future__ import annotations

import csv as _csv
import io
import re
from datetime import date
from typing import Optional

import xlsxwriter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import Flowable, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from . import compare, typefaces
from .i18n import fmt_date, t, using

MILLION = 1e6
_MONEY = ("money", "shares")


def _pages(pages) -> str:
    pages = [p for p in pages or [] if p]
    if not pages:
        return ""
    ps = ", ".join(str(p) for p in pages)
    return t("pp. {p}", "pp. {p}", p=ps) if len(pages) > 1 else t("p. {p}", "p. {p}", p=ps)


def title(tbl: dict) -> str:
    return t("Confronto: {c}", "Comparison: {c}", c=" · ".join(c["title"] for c in tbl["companies"]))


def filename(tbl: dict, ext: str, lang: str) -> str:
    names = "-".join(re.sub(r"[^\w]+", "-", (c["title"] or "").split(" ")[0]).strip("-").lower() for c in tbl["companies"])[:60]
    return f"{t('confronto', 'comparison')}-{names or 'companies'}-{lang}.{ext}"


def is_worst(tbl: dict, key: str, i: int) -> bool:
    """Red for the worst value only among three or more: between two, the other one is not "the worst", just second."""
    return len(tbl["companies"]) > 2 and tbl["worst"].get(key) == i


def _web(url: str) -> bool:
    return bool(re.match(r"^https://[\w.-]+/[\x21-\x7e]*$", url or ""))


# ---------------------------------------------------------------- Excel

def xlsx(tbl: dict, lang: str, ask: Optional[dict] = None) -> bytes:
    with using(lang):
        return _xlsx(tbl, ask)


def _xlsx(tbl: dict, ask: Optional[dict]) -> bytes:
    buf = io.BytesIO()
    # document text (company names, labels) stays text: no formula, number or link is made of it
    wb = xlsxwriter.Workbook(buf, {"in_memory": True, "strings_to_numbers": False, "strings_to_urls": False,
                                   "strings_to_formulas": False})
    wb.set_properties({"title": f"{title(tbl)} — filing.io", "author": "filing.io"})
    f_title = wb.add_format({"bold": True, "font_size": 16})
    f_sub = wb.add_format({"font_color": "#5B616E"})
    f_head = wb.add_format({"bold": True, "bg_color": "#F5F7FA", "bottom": 1, "border_color": "#C9D0D8", "text_wrap": True, "valign": "vcenter"})
    f_text = wb.add_format({"text_wrap": True, "valign": "top"})
    f_best = wb.add_format({"bold": True, "font_color": "#067A48"})
    f_page = wb.add_format({"font_color": "#0052FF", "bold": True, "align": "right"})
    f_note = wb.add_format({"italic": True, "font_color": "#5B616E", "text_wrap": True})
    num = {"money": "#,##0.0;[Red]-#,##0.0", "shares": "#,##0.0", "ps": "#,##0.00;[Red]-#,##0.00", "pct": "0.0%;[Red]-0.0%",
           "growth": "+0.0%;[Red]-0.0%", "x": '0.0"x"'}
    fmts = {k: wb.add_format({"num_format": v}) for k, v in num.items()}
    fmts_best = {k: wb.add_format({"num_format": v, "bold": True, "font_color": "#067A48"}) for k, v in num.items()}

    ws = wb.add_worksheet(t("Confronto", "Comparison"))
    ws.write(0, 0, title(tbl), f_title)
    ws.write(1, 0, f"filing.io · {fmt_date(date.today())}", f_sub)
    metrics, comps = tbl["metrics"], tbl["companies"]
    ws.set_column(0, 0, 30)
    ws.set_column(1, 2, 14)
    ws.set_column(3, 2 + len(metrics), 16)
    r = 3
    heads = [t("Società", "Company"), t("Periodo", "Period"), t("Valuta", "Currency")]
    for m in metrics:
        unit = f" ({t('milioni', 'millions')})" if m["fmt"] in _MONEY else ""
        heads.append(m["label"] + unit)
    ws.write_row(r, 0, heads, f_head)
    ws.set_row(r, 32)
    for i, c in enumerate(comps):
        ws.write_string(r + 1 + i, 0, c["title"], f_text)
        ws.write_string(r + 1 + i, 1, c["flow"])
        ws.write_string(r + 1 + i, 2, c["currency"])
        for j, m in enumerate(metrics):
            cell = tbl["cells"][m["key"]][i]
            if not cell:
                ws.write_string(r + 1 + i, 3 + j, "—")
                continue
            v = cell["value"] / MILLION if m["fmt"] in _MONEY else cell["value"]
            best = tbl["best"].get(m["key"]) == i
            ws.write_number(r + 1 + i, 3 + j, v, (fmts_best if best else fmts)[m["fmt"]])
    # where each figure is printed, in the company's own document
    r2 = r + len(comps) + 3
    ws.write(r2 - 1, 0, t("Dove è stampata ogni cifra", "Where each figure is printed"), wb.add_format({"bold": True}))
    ws.write_row(r2, 0, [t("Società", "Company"), "", ""] + [m["label"] for m in metrics], f_head)
    for i, c in enumerate(comps):
        ws.write_string(r2 + 1 + i, 0, c["title"], f_text)
        for j, m in enumerate(metrics):
            cell = tbl["cells"][m["key"]][i]
            ws.write_string(r2 + 1 + i, 3 + j, _pages(cell["cites"]) if cell else "", f_page)
    r3 = r2 + len(comps) + 2
    for k, n in enumerate(tbl.get("notes") or []):
        ws.write_string(r3 + k, 0, n, f_note)
    ws.write_string(r3 + len(tbl.get("notes") or []) + 1, 0, t(
        "In verde il valore migliore di ogni voce. Gli importi sono nella valuta di ogni società, in milioni; non sono convertiti.",
        "The best value of each figure is in green. Amounts are in each company's currency, in millions; they are not converted."), f_note)
    ws.freeze_panes(r + 1, 1)

    src = wb.add_worksheet(t("Fonti", "Sources"))
    src.set_column(0, 0, 30)
    src.set_column(1, 1, 40)
    src.set_column(2, 2, 18)
    src.set_column(3, 3, 70)
    src.write_row(0, 0, [t("Società", "Company"), t("Documento", "Document"), t("Periodo", "Period"), t("Fonte", "Source")], f_head)
    for i, c in enumerate(comps):
        src.write_string(i + 1, 0, c["title"], f_text)
        src.write_string(i + 1, 1, c["subtitle"], f_text)
        src.write_string(i + 1, 2, c["flow"])
        if _web(c["source"]):
            src.write_url(i + 1, 3, c["source"], string=c["source"])
        else:
            src.write_string(i + 1, 3, t("file caricato", "uploaded file"))

    if ask:
        ws_ai = wb.add_worksheet("AI")
        ws_ai.set_column(0, 0, 110)
        ws_ai.write(0, 0, t("Domanda", "Question"), wb.add_format({"bold": True}))
        ws_ai.write_string(1, 0, ask.get("question") or "", f_text)
        ws_ai.write(3, 0, t("Risposta di {ai}", "Answer by {ai}", ai=ask.get("by") or "AI"), wb.add_format({"bold": True}))
        ws_ai.write_string(4, 0, ask.get("answer") or "", f_text)
        for k, p in enumerate(ask.get("points") or []):
            ws_ai.write_string(5 + k, 0, "• " + p.get("text", ""), f_text)
        ws_ai.write_string(6 + len(ask.get("points") or []), 0, _ai_note(), f_note)
    wb.close()
    return buf.getvalue()


def _ai_note() -> str:
    return t("Scritto dall'AI: ogni numero è stato confrontato con le cifre lette; le frasi con numeri che non vi compaiono sono state tolte. Non è una consulenza finanziaria.",
             "Written by the AI: every number was matched to the figures read; sentences with numbers not among them were dropped. Not financial advice.")


# ---------------------------------------------------------------- CSV

def csv(tbl: dict, lang: str) -> bytes:
    with using(lang):
        out = io.StringIO()
        w = _csv.writer(out)
        head = [t("Società", "Company"), t("Periodo", "Period"), t("Valuta", "Currency")]
        for m in tbl["metrics"]:
            head += [m["label"], t("{x} (valore)", "{x} (value)", x=m["label"]), t("{x} (pagine)", "{x} (pages)", x=m["label"])]
        w.writerow(head)
        for i, c in enumerate(tbl["companies"]):
            row = [_plain(c["title"]), _plain(c["flow"]), _plain(c["currency"])]      # text from the documents
            for m in tbl["metrics"]:
                cell = tbl["cells"][m["key"]][i]
                row += [cell["display"], repr(float(cell["value"])), _pages(cell["cites"])] if cell else ["", "", ""]
            w.writerow(row)
        return ("\ufeff" + out.getvalue()).encode("utf-8")


def _plain(s: str) -> str:
    """Text from a document as a cell a spreadsheet opening the CSV does not read as a formula."""
    s = str(s or "")
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


# ---------------------------------------------------------------- PDF

class RankBars(Flowable):
    """One figure across companies: a horizontal bar each, from the best down."""

    def __init__(self, width: float, items: list[tuple]):
        super().__init__()
        self.items = [it[:4] for it in items]  # (company, value, display, "best" | "worst" | "")
        self.width, self.row = width, 15
        self.height = self.row * len(items) + 6

    def draw(self):
        from . import charts
        c = self.canv
        lw = self.width * 0.32
        vw = 62
        x0, x1 = lw + 6, self.width - vw
        vals = [v for _, v, _, _ in self.items]
        lo, hi = min(0.0, min(vals)), max(0.0, max(vals))
        span = (hi - lo) or 1.0
        X = lambda v: x0 + (v - lo) / span * (x1 - x0)
        for i, (name, v, disp, mark) in enumerate(self.items):
            y = self.height - (i + 1) * self.row
            typefaces.draw(c, lw, y + 4, _fit(name, lw), charts.SANS, 7.5, "right")
            col = charts.UP if mark == "best" else charts.DOWN if mark == "worst" else charts.PINK
            c.setFillColor(col)
            a, b = sorted((X(0), X(v)))
            c.rect(a, y + 2, max(b - a, 0.8), self.row - 5, stroke=0, fill=1)
            c.setFillColor(charts.INK)
            typefaces.draw(c, x1 + 4, y + 4, disp.translate(charts._SAFE), charts.SANS_B, 7.5)
        c.setStrokeColor(charts.INK)
        c.setLineWidth(0.6)
        c.line(X(0), 2, X(0), self.height)


def _fit(s: str, w: float, size: float = 7.5) -> str:
    from . import charts
    s = s.translate(charts._SAFE)
    while s and typefaces.width(s, charts.SANS, size) > w - 2:
        s = s[:-2].rstrip() + "…" if not s.endswith("…") else s[:-2] + "…"
    return s


def ranked(tbl: dict, key: str) -> list[tuple[str, float, str, str, int]]:
    """(company, value, display, "best" | "worst" | "", column) for the companies with a value for this figure, best first
    (largest first when there is no better)."""
    m = next(x for x in tbl["metrics"] if x["key"] == key)
    rows = [(c["title"], cell["value"], cell["display"], "best" if tbl["best"].get(key) == i else "worst" if is_worst(tbl, key, i) else "", i)
            for i, (c, cell) in enumerate(zip(tbl["companies"], tbl["cells"][key])) if cell]
    return sorted(rows, key=lambda r: -r[1] * (m["better"] or 1))


def pdf(tbl: dict, lang: str, theme: str = "light", ask: Optional[dict] = None) -> bytes:
    from . import pdfreport, themes
    from .i18n import CJK
    typefaces.register()
    with pdfreport._LOCK, using(lang):
        themes.apply(theme)
        for st in pdfreport.S.values():
            st.wordWrap = "CJK" if lang in CJK else None
        return _pdf(tbl, ask)


def _pdf(tbl: dict, ask: Optional[dict]) -> bytes:
    from . import pdfreport as R
    S, x = R.S, R._x
    buf = io.BytesIO()
    W = A4[0] - 28 * mm
    today = fmt_date(date.today())
    head = title(tbl)

    def on_page(c, doc):
        R._mark(c, 14 * mm + 6, A4[1] - 14 * mm - 6)
        c.setFont(R.SANS_B, 8.5)
        c.setFillColor(R.INK)
        c.drawString(14 * mm + 18, A4[1] - 14 * mm - 9, "filing.io")
        typefaces.draw(c, 14 * mm + 18 + c.stringWidth("filing.io", R.SANS_B, 8.5) + 8, A4[1] - 14 * mm - 9,
                       f"{t('Confronto', 'Comparison')}  |  {today}", R.SANS, 8.5)
        c.setStrokeColor(R.INK)
        c.setLineWidth(0.8)
        c.line(14 * mm, A4[1] - 14 * mm - 17, A4[0] - 14 * mm, A4[1] - 14 * mm - 17)
        c.setFillColor(R.MUTED)
        typefaces.draw(c, A4[0] - 14 * mm, 9 * mm, f"filing.io  ·  {doc.page}", R.SANS, 7.5, "right")

    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=14 * mm, rightMargin=14 * mm, topMargin=24 * mm, bottomMargin=16 * mm,
                            title=f"{head} — filing.io", author="filing.io")
    comps, metrics = tbl["companies"], tbl["metrics"]
    story = [Paragraph(x(head), S["title"]),
             Paragraph(x(" · ".join(f"{c['title']}: {c['flow']}" for c in comps)), S["sub"]), Spacer(1, 8)]
    if ask:
        story += [Paragraph(x(t("La domanda", "The question")), S["h2"]), Paragraph(x(ask.get("question") or ""), S["body"]),
                  Paragraph(x(t("La risposta di {ai}", "The answer by {ai}", ai=ask.get("by") or "AI")), S["h3"]),
                  Paragraph(x(ask.get("answer") or ""), S["lead"])]
        for p in ask.get("points") or []:
            story.append(Paragraph("• " + x(p.get("text") or ""), S["body"]))
        story += [Paragraph(x(_ai_note()), S["foot"]), Spacer(1, 6)]

    # the table: one row per figure, one column per company
    story.append(Paragraph(x(t("Il confronto", "The comparison")), S["h2"]))
    lw = min(52 * mm, W * 0.3)
    cw = (W - lw) / max(1, len(comps))
    data = [[Paragraph("", S["cell"])] + [Paragraph(f"<b>{x(c['title'])}</b>", S["tx"]) for c in comps]]
    style = [("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor("#e4e4e0")), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
             ("ALIGN", (1, 0), (-1, -1), "RIGHT"), ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4)]
    for r, m in enumerate(metrics, start=1):
        row = [Paragraph(x(m["label"]), S["cell"])]
        for i, cell in enumerate(tbl["cells"][m["key"]]):
            if not cell:
                row.append(Paragraph("—", S["tx"]))
                continue
            col = "#067a48" if tbl["best"].get(m["key"]) == i else "#cf202f" if is_worst(tbl, m["key"], i) else "#0a0b0d"
            ch = f'<br/><font size="6.5" color="#5b616e">{x(cell["change_display"])}</font>' if cell["change_display"] else ""
            row.append(Paragraph(f'<para alignment="right"><font color="{col}"><b>{x(cell["display"])}</b></font>{ch}'
                                 f'<br/><font size="6.5" color="{R.ACCENT_HEX}">{x(_pages(cell["cites"]))}</font></para>', S["cell"]))
        data.append(row)
    tb = Table(data, colWidths=[lw] + [cw] * len(comps), repeatRows=1)
    tb.setStyle(TableStyle(style))
    story += [tb, Spacer(1, 4)]
    for n in tbl.get("notes") or []:
        story.append(Paragraph(x(n), S["foot"]))
    story.append(Paragraph(x(t("In verde il valore migliore, in rosso il peggiore (da tre società in su). Le pagine sono quelle del documento di ogni società.",
                               "Best value in green, worst in red (from three companies up). Pages are those of each company's own document.")), S["foot"]))

    # one chart per figure
    story.append(Paragraph(x(t("Le voci una per una", "Figure by figure")), S["h2"]))
    for m in metrics:
        items = ranked(tbl, m["key"])
        if items:
            story.append(KeepTogether([Paragraph(x(m["label"]), S["h3"]), RankBars(W, items), Spacer(1, 4)]))

    story.append(Paragraph(x(t("Fonti", "Sources")), S["h2"]))
    for c in comps:
        src = c["source"] if _web(c["source"]) else t("file caricato", "uploaded file")
        story.append(Paragraph(f"<b>{x(c['title'])}</b> — {x(c['subtitle'])}. {x(src)}", S["small"]))
    story += [Spacer(1, 6), Paragraph(x(t("Generato da filing.io. Non è una consulenza finanziaria.",
                                          "Generated by filing.io. Not financial advice.")), S["foot"])]
    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)
    return buf.getvalue()


# ---------------------------------------------------------------- PowerPoint

def pptx(tbl: dict, lang: str, theme: str = "light", ask: Optional[dict] = None) -> bytes:
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches
    from . import pptx_report as P
    with using(lang):
        comps, metrics = tbl["companies"], tbl["metrics"]
        a = {"title": title(tbl), "subtitle": " · ".join(f"{c['title']} ({c['flow']})" for c in comps), "lang": lang,
             "source": "SEC EDGAR" if any(_web(c["source"]) for c in comps) else t("file caricati", "uploaded files")}
        dk = P.Deck(a, theme)
        dk.cover()
        if ask:
            s = dk.slide(t("La domanda all'AI", "The question to the AI"), ask.get("by") or "AI")
            dk.text(s, P.MARGIN, Inches(1.4), P.W - 2 * P.MARGIN, Inches(0.8), [[(ask.get("question") or "", {"size": 18, "bold": True})]])
            dk.text(s, P.MARGIN, Inches(2.1), P.W - 2 * P.MARGIN, Inches(1.5), [[(ask.get("answer") or "", {"size": 16})]])
            dk.bullets(s, [(p.get("text") or "", None) for p in (ask.get("points") or [])[:5]], P.MARGIN, Inches(3.6),
                       P.W - 2 * P.MARGIN, Inches(2.6), size=14)
            dk.text(s, P.MARGIN, P.H - Inches(0.95), P.W - 2 * P.MARGIN, Inches(0.4), [[(_ai_note(), {"size": 10, "color": P.MUTED, "italic": True})]])
        for m in metrics:
            items = ranked(tbl, m["key"])
            s = dk.slide(m["label"])
            if not items:
                dk.text(s, P.MARGIN, Inches(2), P.W - 2 * P.MARGIN, Inches(1), t("Nessun valore.", "No values."), size=16)
                continue
            div, fmt_ = _scale(m["fmt"], [it[1] for it in items])
            ch = dk.chart(s, XL_CHART_TYPE.BAR_CLUSTERED, P.MARGIN, Inches(1.4), Inches(8.4), Inches(4.9),
                          [it[0] for it in items], [(m["label"], [it[1] / div for it in items])], fmt=fmt_)
            pts = ch.plots[0].series[0].points
            for i, it in enumerate(items):
                mark = it[3]
                if mark:
                    pts[i].format.fill.solid()
                    pts[i].format.fill.fore_color.rgb = P._rgb(P.UP if mark == "best" else P.DOWN)
            lines = []
            big = 20 if len(items) <= 4 else 15
            for name, _, disp, mark, i in items:
                cell = tbl["cells"][m["key"]][i]
                col = P.UP if mark == "best" else P.DOWN if mark == "worst" else P.INK
                lines.append([(name, {"size": 11, "color": P.MUTED})])
                lines.append([(disp, {"size": big, "bold": True, "color": col}),
                              ("   " + cell["change_display"] if cell["change_display"] else "", {"size": 11, "color": P.MUTED}),
                              ("   " + _pages(cell["cites"]), {"size": 11, "color": dk.pal["accent"], "bold": True})])
                lines[-1][0][1]["space"] = 8
            dk.text(s, Inches(9.2), Inches(1.4), P.W - Inches(9.2) - P.MARGIN, Inches(5), lines)
            unit = _unit(m["fmt"], div)
            dk.text(s, P.MARGIN, P.H - Inches(0.95), P.W - 2 * P.MARGIN, Inches(0.4),
                    [[(" · ".join(x for x in (unit, t("periodi: ", "periods: ") + ", ".join(c["flow"] for c in comps)) if x), {"size": 10, "color": P.MUTED})]])
        rows = [[""] + [c["title"] for c in comps]]
        for m in metrics:
            rows.append([m["label"]] + [(tbl["cells"][m["key"]][i] or {}).get("display", "—") for i in range(len(comps))])
        s = dk.slide(t("Il confronto in una tabella", "The comparison in one table"))
        colors_ = {}
        for r, m in enumerate(metrics, start=1):
            for i in range(len(comps)):
                if tbl["best"].get(m["key"]) == i:
                    colors_[(r, i + 1)] = P.UP
                elif is_worst(tbl, m["key"], i):
                    colors_[(r, i + 1)] = P.DOWN
        size = 12 if len(metrics) <= 8 else 10
        gt = dk.table(s, rows[:14], P.MARGIN, Inches(1.4), P.W - 2 * P.MARGIN, [3] + [2] * len(comps), size=size, colors=colors_)
        for r, m in enumerate(metrics[:13], start=1):             # bold for the best value only, not for a column
            for i in range(len(comps)):
                for run in gt.table.cell(r, i + 1).text_frame.paragraphs[0].runs:
                    run.font.bold = tbl["best"].get(m["key"]) == i
        notes = list(tbl.get("notes") or []) + [t("Generato da filing.io. Non è una consulenza finanziaria.", "Generated by filing.io. Not financial advice.")]
        dk.text(s, P.MARGIN, P.H - Inches(1.1), P.W - 2 * P.MARGIN, Inches(0.6), [[(n, {"size": 10, "color": P.MUTED})] for n in notes[-3:]])
        buf = io.BytesIO()
        dk.prs.save(buf)
        return buf.getvalue()


def _scale(fmt: str, vals: list[float]) -> tuple[float, str]:
    if fmt in ("pct", "growth"):
        return 0.01, '0.0"%"'
    if fmt == "x":
        return 1.0, '0.0"x"'
    if fmt == "ps":
        return 1.0, "#,##0.00"
    top = max((abs(v) for v in vals), default=0)
    return (1e9, "#,##0.0") if top >= 1e9 else (1e6, "#,##0.0") if top >= 1e6 else (1.0, "#,##0")


def _unit(fmt: str, div: float) -> str:
    if fmt in _MONEY:
        return t("miliardi", "billions") if div == 1e9 else t("milioni", "millions") if div == 1e6 else ""
    return ""
