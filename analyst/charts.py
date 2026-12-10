"""Charts for the PDF report, drawn with reportlab primitives in the app's palette.

Every chart is built only from numbers the analysis already holds: figures read
from the document (or daily prices) and ratios computed from them.
"""
from __future__ import annotations

import math
from reportlab.lib import colors
from reportlab.platypus import Flowable, KeepTogether, Spacer, Table, TableStyle

from . import financials as F, typefaces
from .i18n import t

INK = colors.HexColor("#0A0B0D")
MUTED = colors.HexColor("#5B616E")
GRID = colors.HexColor("#e4e4e0")
LINE_SOFT = colors.HexColor("#b3b6bd")
PINK = colors.HexColor("#0052FF")
PRIOR = colors.HexColor("#C9D0D8")
BLUE = colors.HexColor("#0A0B0D")
CYAN = colors.HexColor("#7AA2FF")
UP = colors.HexColor("#067A48")
DOWN = colors.HexColor("#CF202F")
AMBER = colors.HexColor("#E0B12E")
VIOLET = colors.HexColor("#5B616E")
SANS, SANS_B = typefaces.SANS, typefaces.SANS_B
_SAFE = str.maketrans({"−": "-", "→": "->", "≈": "~", " ": " ", " ": " "})


def _s(v) -> str:
    return str(v if v is not None else "").translate(_SAFE)


def _nice_ticks(lo: float, hi: float, n: int = 4) -> list[float]:
    if hi == lo:
        hi = lo + 1
    raw = (hi - lo) / n
    mag = 10 ** math.floor(math.log10(abs(raw)))
    step = min((1, 2, 2.5, 5, 10), key=lambda m: abs(m * mag - raw)) * mag
    start = math.floor(lo / step) * step
    ticks, v = [], start
    while v <= hi + step * 0.5:
        ticks.append(v)
        v += step
    return ticks


class Chart(Flowable):
    def __init__(self, width: float, height: float):
        super().__init__()
        self.width, self.height = width, height

    def text(self, x, y, s, size=7, color=MUTED, font=SANS, anchor="left"):
        self.canv.setFillColor(color)
        typefaces.draw(self.canv, x, y, _s(s), font, size, anchor)

    def legend(self, items, y):
        x = self.width
        for label, col in reversed(items):
            w = typefaces.width(_s(label), SANS, 7)
            x -= w
            self.text(x, y, label, 7, MUTED)
            x -= 10
            self.canv.setFillColor(col)
            self.canv.rect(x, y - 0.5, 7, 7, stroke=0, fill=1)
            x -= 10


class GroupedBars(Chart):
    """Current vs prior year for a few headline amounts."""

    def __init__(self, width, height, items, years, fmt):
        super().__init__(width, height)
        self.items, self.years, self.fmt = items, years, fmt

    def draw(self):
        c = self.canv
        left, bottom, top = 46, 26, self.height - 16
        vals = [v for _, cur, prev in self.items for v in (cur, prev) if v is not None]
        lo, hi = min(0, min(vals)), max(0, max(vals))
        ticks = _nice_ticks(lo, hi)
        lo, hi = min(lo, ticks[0]), max(hi, ticks[-1])
        y = lambda v: bottom + (v - lo) / (hi - lo) * (top - bottom)
        for tk in ticks:
            c.setStrokeColor(GRID); c.setLineWidth(0.5)
            c.line(left, y(tk), self.width, y(tk))
            self.text(left - 4, y(tk) - 2.5, self.fmt(tk), 6.5, MUTED, anchor="right")
        n = len(self.items)
        slot = (self.width - left) / n
        bw = min(26, slot * 0.3)
        for i, (label, cur, prev) in enumerate(self.items):
            cx = left + slot * (i + 0.5)
            for j, (v, col) in enumerate(((prev, PRIOR), (cur, PINK))):
                if v is None:
                    continue
                x = cx - bw - 1 + j * (bw + 2)
                y0, y1 = y(0), y(v)
                c.setFillColor(col)
                c.rect(x, min(y0, y1), bw, abs(y1 - y0), stroke=0, fill=1)
                if j == 1:
                    self.text(x + bw / 2, max(y0, y1) + 3, self.fmt(v), 6.5, INK, SANS_B, "center")
            self.text(cx, 12, label, 7, INK, anchor="center")
            if cur is not None and prev and cur > 0 and prev > 0:       # no growth rate across or between negatives
                g = (cur - prev) / abs(prev)
                self.text(cx, 3, F.fmt_pct(g, 1, signed=True), 6.5, UP if g >= 0 else DOWN, SANS_B, "center")
        c.setStrokeColor(INK); c.setLineWidth(0.7)
        c.line(left, y(0), self.width, y(0))
        self.legend([(self.years[1], PRIOR), (self.years[0], PINK)], self.height - 8)


class MarginBars(Chart):
    """Margins as horizontal bars, current vs prior."""

    def __init__(self, width, height, items, years):
        super().__init__(width, height)
        self.items, self.years = items, years

    def draw(self):
        c = self.canv
        left, right = 92, self.width - 34
        vals = [abs(v) for _, cur, prev in self.items for v in (cur, prev) if v is not None]
        hi = max(vals + [0.01])
        row = (self.height - 18) / max(len(self.items), 1)
        for i, (label, cur, prev) in enumerate(self.items):
            y0 = self.height - 18 - row * (i + 1) + row * 0.2
            self.text(0, y0 + row * 0.3, label, 7.5, INK)
            for j, (v, col) in enumerate(((cur, PINK), (prev, PRIOR))):
                if v is None:
                    continue
                h = row * 0.3
                yy = y0 + row * 0.33 - j * (h + 1.5)
                w = max(0.5, abs(v) / hi * (right - left))
                c.setFillColor(col if v >= 0 else DOWN)
                c.rect(left, yy, w, h, stroke=0, fill=1)
                self.text(left + w + 3, yy + 1, F.fmt_pct(v), 6.5, INK if j == 0 else MUTED, SANS_B if j == 0 else SANS)
        self.legend([(self.years[1], PRIOR), (self.years[0], PINK)], self.height - 8)


class Waterfall(Chart):
    """Where the operating cash went: CFO, capex, FCF, buybacks, dividends, what is left."""

    def __init__(self, width, height, steps, fmt):
        super().__init__(width, height)
        self.steps, self.fmt = steps, fmt

    def draw(self):
        c = self.canv
        left, bottom, top = 46, 22, self.height - 10
        running, spans = 0.0, []
        for label, v, kind in self.steps:
            if kind == "total":
                spans.append((label, 0, v, kind))
                running = v
            else:
                spans.append((label, running, running + v, kind))
                running += v
        vals = [x for _, a, b, _ in spans for x in (a, b)]
        lo, hi = min(0, min(vals)), max(vals)
        ticks = _nice_ticks(lo, hi)
        lo, hi = min(lo, ticks[0]), max(hi, ticks[-1])
        y = lambda v: bottom + (v - lo) / (hi - lo) * (top - bottom)
        for tk in ticks:
            c.setStrokeColor(GRID); c.setLineWidth(0.5)
            c.line(left, y(tk), self.width, y(tk))
            self.text(left - 4, y(tk) - 2.5, self.fmt(tk), 6.5, MUTED, anchor="right")
        slot = (self.width - left) / len(spans)
        bw = slot * 0.56
        prev_top = None
        for i, (label, a, b, kind) in enumerate(spans):
            x = left + slot * i + (slot - bw) / 2
            col = BLUE if kind == "total" else (DOWN if b < a else UP)
            c.setFillColor(col)
            c.rect(x, y(min(a, b)), bw, max(0.6, abs(y(b) - y(a))), stroke=0, fill=1)
            if prev_top is not None:
                c.setStrokeColor(MUTED); c.setLineWidth(0.4); c.setDash(1.5, 1.5)
                c.line(x - (slot - bw), y(prev_top), x, y(prev_top))
                c.setDash()
            prev_top = b
            val = b - a if kind != "total" else b
            self.text(x + bw / 2, y(max(a, b)) + 3, self.fmt(val), 6.5, INK, SANS_B, "center")
            self.text(x + bw / 2, 8, label, 6.8, INK, anchor="center")
        c.setStrokeColor(INK); c.setLineWidth(0.7)
        c.line(left, y(0), self.width, y(0))


class BalanceStack(Chart):
    """Assets against liabilities and equity, current and prior year."""

    def __init__(self, width, height, cols, fmt):
        super().__init__(width, height)
        self.cols, self.fmt = cols, fmt          # [(label, [(part, value, colour), ...]), ...]

    def draw(self):
        c = self.canv
        bottom, top = 26, self.height - 32
        hi = max(sum(max(v, 0) for _, v, _ in parts) for _, parts in self.cols) or 1
        slot = self.width / len(self.cols)
        bw = min(38, slot * 0.5)
        legend = {}
        for i, (label, parts) in enumerate(self.cols):
            x = slot * i + (slot - bw) / 2
            yy = bottom
            for part, v, col in parts:
                if v <= 0:
                    continue
                h = v / hi * (top - bottom)
                c.setFillColor(col)
                c.rect(x, yy, bw, h, stroke=0, fill=1)
                if h > 11:
                    self.text(x + bw / 2, yy + h / 2 - 2.5, self.fmt(v), 6, colors.white, SANS_B, "center")
                yy += h
                legend[part] = col
            head, _, when = label.partition("\n")          # "Assets" over "Jun 30, 2025"
            self.text(x + bw / 2, 13, head, 7, INK, anchor="center")
            if when:
                self.text(x + bw / 2, 4, when, 6.3, MUTED, anchor="center")
        lx, ly = 0, self.height - 10
        for part, col in legend.items():
            w = 14 + typefaces.width(_s(part), SANS, 6.8) + 8
            if lx and lx + w > self.width:
                lx, ly = 0, ly - 10
            c.setFillColor(col)
            c.rect(lx, ly, 7, 7, stroke=0, fill=1)
            self.text(lx + 10, ly + 0.5, part, 6.8)
            lx += w


class SeriesBars(Chart):
    """One amount over several periods: fiscal years, then the latest interim period and its comparative."""

    def __init__(self, width, height, items, fmt):
        super().__init__(width, height)
        self.items, self.fmt = items, fmt            # [(label, value, is_interim)]

    def draw(self):
        c = self.canv
        left, bottom, top = 46, 24, self.height - 12
        vals = [v for _, v, _ in self.items]
        lo, hi = min(0, min(vals)), max(0, max(vals))
        ticks = _nice_ticks(lo, hi)
        lo, hi = min(lo, ticks[0]), max(hi, ticks[-1])
        y = lambda v: bottom + (v - lo) / (hi - lo) * (top - bottom)
        for tk in ticks:
            c.setStrokeColor(GRID); c.setLineWidth(0.5)
            c.line(left, y(tk), self.width, y(tk))
            self.text(left - 4, y(tk) - 2.5, self.fmt(tk), 6.5, MUTED, anchor="right")
        n = len(self.items)
        gap = 14 if any(i for *_, i in self.items) and not all(i for *_, i in self.items) else 0
        slot = (self.width - left - gap) / n
        bw = min(34, slot * 0.6)
        prev_interim = None
        x0 = left
        last_annual = max((i for i, (*_, it) in enumerate(self.items) if not it), default=-1)
        for i, (label, v, interim) in enumerate(self.items):
            if prev_interim is False and interim:
                x0 += gap
                c.setStrokeColor(LINE_SOFT); c.setDash(2, 2)
                c.line(x0 - gap / 2, bottom - 4, x0 - gap / 2, top)
                c.setDash()
            prev_interim = interim
            cx = x0 + slot * 0.5
            y0, y1 = y(0), y(v)
            c.setFillColor(PINK if interim and i == n - 1 else CYAN if interim else BLUE if i == last_annual else PRIOR)
            c.rect(cx - bw / 2, min(y0, y1), bw, abs(y1 - y0), stroke=0, fill=1)
            self.text(cx, max(y0, y1) + 3, self.fmt(v), 6.5, INK, SANS_B, "center")
            # long period names on two lines: "Esercizio" / "2025", "1° sem." / "2026"
            words = label.rsplit(" ", 1)
            if len(words) == 2 and typefaces.width(label, SANS, 6.8) > slot - 4:
                self.text(cx, 11, words[0], 6.3, MUTED, anchor="center")
                self.text(cx, 3, words[1], 6.8, INK, anchor="center")
            else:
                self.text(cx, 7, label, 6.8, INK, anchor="center")
            x0 += slot
        c.setStrokeColor(INK); c.setLineWidth(0.7)
        c.line(left, y(0), self.width, y(0))


def trend_section(a: dict, width: float, h3) -> list:
    """Revenue and net income over the periods the document prints: years, then the latest interim pair."""
    fin = a.get("fin") or {}
    series = fin.get("series") or {}
    periods = (fin.get("periods") or {}).get("flow") or []
    money = _money_fmt(fin.get("currency", ""))
    out = []
    for key, title in (("revenue", t("Ricavi nel tempo", "Revenue over time")), ("net_income", t("Risultato netto nel tempo", "Net income over time"))):
        pts = series.get(key) or []
        annual = [p for p in pts if p.get("months") == 12][-5:]
        interim = [p for p in pts if p.get("months") not in (12, None) and p["label"] in periods[:2]]
        interim.sort(key=lambda p: p["end"])
        items = [(p["label"], p["value"], False) for p in annual] + [(p["label"], p["value"], True) for p in interim]
        if len(items) >= 3:
            out.append([h3(title), SeriesBars((width - 12) / 2, 150, items, money)])
    if len(out) == 2:
        return [_pair(out[0], out[1], width), Spacer(1, 6)]
    return [x for part in out for x in (KeepTogether(part), Spacer(1, 6))]


def _money_fmt(cur: str):
    return lambda v: F.fmt_money(v, cur)


def _pair(left_flow, right_flow, width, gap=12):
    tbl = Table([[left_flow, right_flow]], colWidths=[(width - gap) / 2 + gap, (width - gap) / 2])
    tbl.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (0, 0), gap),
                             ("RIGHTPADDING", (1, 0), (1, 0), 0), ("TOPPADDING", (0, 0), (-1, -1), 0),
                             ("BOTTOMPADDING", (0, 0), (-1, -1), 0), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    return tbl


def financial_section(a: dict, width: float, h3) -> list:
    fin = a.get("fin")
    if not fin:
        return []
    m, d, cur = fin["metrics"], fin["derived"], fin["currency"]
    years = [str(y) for y in fin.get("years") or [t("Corrente", "Current"), t("Precedente", "Prior")]]
    money = _money_fmt(cur)
    val = lambda k, w="cur": (m.get(k) or {}).get(w)
    out = []

    items = [(lbl, val(k), val(k, "prev")) for k, lbl in (("revenue", t("Ricavi", "Revenue")), ("gross_profit", t("Margine lordo", "Gross profit")),
                                                         ("operating_income", t("Utile operativo", "Operating inc.")),
                                                         ("net_income", t("Utile netto", "Net income")), ("cfo", t("Cassa operativa", "Operating CF")))
             if val(k) is not None]
    if d["cur"].get("fcf") is not None:
        items.append((t("Free cash flow", "Free cash flow"), d["cur"]["fcf"], d["prev"].get("fcf")))
    if len(items) >= 2:
        out += [KeepTogether([h3(t("Risultati: {a} e {b}", "Results: {a} vs {b}", a=years[0], b=years[1])),
                              GroupedBars(width, 150, items, years, money)]), Spacer(1, 6)]

    margins = [(lbl, d["cur"].get(k), d["prev"].get(k)) for k, lbl in (
        ("gross_margin", t("Margine lordo", "Gross margin")), ("operating_margin", t("Margine operativo", "Operating margin")),
        ("net_margin", t("Margine netto", "Net margin")), ("fcf_margin", t("Margine FCF", "FCF margin")),
        ("rnd_ratio", t("R&S / ricavi", "R&D / revenue"))) if d["cur"].get(k) is not None]
    half = (width - 12) / 2
    left = right = None
    if margins:
        left = [h3(t("Margini", "Margins")), MarginBars(half, 22 + 26 * len(margins), margins, years)]
    ta, eq = val("total_assets"), val("equity")
    stock_years = [str(y) for y in ((fin.get("periods") or {}).get("stock") or years)]
    if ta and eq is not None and (eq < 0 or val("temp_equity") is not None):
        # a deficit or redeemable preferred stock does not stack: compare the blocks side by side
        items = [(lbl, val(k), val(k, "prev")) for k, lbl in (
            ("total_assets", t("Attivo", "Assets")), ("total_liabilities", t("Passivo", "Liabilities")),
            ("temp_equity", t("Privilegiate", "Redeemable pref.")), ("equity", t("Patrimonio netto", "Equity"))) if val(k) is not None]
        right = [h3(t("Stato patrimoniale", "Balance sheet")), GroupedBars((width - 12) / 2, max(160, 22 + 26 * len(margins)), items, stock_years, money)]
    elif ta and eq is not None:
        cols = []
        for w, yr in (("cur", stock_years[0]), ("prev", stock_years[1] if len(stock_years) > 1 else "")):
            a_, c_, l_, cl_, e_ = val("total_assets", w), val("current_assets", w), d[w].get("total_liabilities"), val("current_liabilities", w), val("equity", w)
            if not a_ or e_ is None:
                continue
            cols.append((t("Attivo", "Assets") + "\n" + yr, [(t("Attivo corrente", "Current assets"), c_ or 0, CYAN),
                                                       (t("Attivo non corrente", "Non-current assets"), a_ - (c_ or 0), BLUE)]))
            if l_ is not None:
                cols.append((t("Passivo e PN", "Liab. & equity") + "\n" + yr,
                             [(t("Passivo corrente", "Current liabilities"), cl_ or 0, AMBER),
                              (t("Passivo non corrente", "Non-current liabilities"), l_ - (cl_ or 0), colors.HexColor("#e07a2f")),
                              (t("Patrimonio netto", "Equity"), e_, VIOLET)]))
        if cols:
            right = [h3(t("Stato patrimoniale", "Balance sheet")), BalanceStack(half, max(160, 22 + 26 * len(margins)), cols, money)]
    if left and right:
        out += [_pair(left, right, width), Spacer(1, 6)]
    else:
        for part in (left, right):
            if part:
                out += [KeepTogether(part), Spacer(1, 6)]

    cfo, capex = val("cfo"), val("capex")
    if cfo is not None and capex is not None:
        steps = [(t("Cassa operativa", "Operating CF"), cfo, "total"), (t("Capex", "Capex"), -abs(capex), "delta"),
                 (t("Free cash flow", "Free cash flow"), cfo - abs(capex), "total")]
        if val("buybacks"):
            steps.append((t("Riacquisti", "Buybacks"), -abs(val("buybacks")), "delta"))
        if val("dividends"):
            steps.append((t("Dividendi", "Dividends"), -abs(val("dividends")), "delta"))
        if len(steps) > 3:
            steps.append((t("Restante", "Remaining"), cfo - abs(capex) - abs(val("buybacks") or 0) - abs(val("dividends") or 0), "total"))
        out += [KeepTogether([h3(t("Dove va la cassa", "Where the cash goes")), Waterfall(width, 140, steps, money)]), Spacer(1, 6)]
    return out


def ratios_rows(a: dict) -> list:
    """(label, current, prior, change) for the ratio table."""
    fin = a.get("fin")
    if not fin:
        return []
    d = fin["derived"]
    pct = lambda v: F.fmt_pct(v) if v is not None else "—"
    times = lambda v: (F._it(f"{v:.1f}") + "x") if v is not None else "—"
    rows = []
    for k, lbl, fmt, is_pct in (
            ("gross_margin", t("Margine lordo", "Gross margin"), pct, True),
            ("operating_margin", t("Margine operativo", "Operating margin"), pct, True),
            ("net_margin", t("Margine netto", "Net margin"), pct, True),
            ("fcf_margin", t("Margine free cash flow", "Free cash flow margin"), pct, True),
            ("rnd_ratio", t("R&S su ricavi", "R&D to revenue"), pct, True),
            ("tax_rate", t("Aliquota fiscale effettiva", "Effective tax rate"), pct, True),
            ("interest_coverage", t("Copertura interessi", "Interest coverage"), times, False),
            ("current_ratio", t("Current ratio", "Current ratio"), times, False),
            ("debt_to_assets", t("Debito / attivo", "Debt to assets"), pct, True),
            ("equity_multiplier", t("Attivo / patrimonio netto", "Assets to equity"), times, False),
            ("return_pct_fcf", t("FCF restituito agli azionisti", "FCF returned to shareholders"), pct, True),
            ("sbc_pct_fcf", t("Compensi in azioni / FCF", "Stock comp. to FCF"), pct, True)):
        cur, prev = d["cur"].get(k), d["prev"].get(k)
        if cur is None:
            continue
        if prev is None:
            chg = ""
        elif is_pct:
            delta = (cur - prev) * 100
            chg = ("+" if delta >= 0 else "-") + F._it(f"{abs(delta):.1f}") + t(" pt", " pt")
        else:
            delta = cur - prev
            chg = ("+" if delta >= 0 else "-") + F._it(f"{abs(delta):.1f}") + "x"
        rows.append((lbl, fmt(cur), fmt(prev) if prev is not None else "—", chg))
    return rows
