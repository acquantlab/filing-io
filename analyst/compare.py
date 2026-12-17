"""Companies side by side.

Every figure here is one an analysis read (its `fin`), or a ratio computed by rules from those figures; each one
carries the pages it is printed on, a ratio the pages of the figures it is computed from. Nothing is converted:
amounts stay in each company's currency, and amounts in different currencies are not ranked.

The catalog names each figure in the nine languages (the labels of the reports, plus common synonyms and
abbreviations), so that what a user types ("margine netto, debito", "Umsatz", "营收", "FCF") finds it, with no AI.
"""
from __future__ import annotations

import re
import unicodedata
from functools import lru_cache
from typing import Optional

from . import financials as F
from .i18n import LANGS, num, t, tl

# ---------------------------------------------------------------- the catalog

# money, per share, number of shares, a ratio (%), times (x), a growth rate (%)
FMTS = ("money", "ps", "shares", "pct", "x", "growth")

# metrics read from the statements that make no sense side by side, or repeat another entry
_SKIP = {"cash_hfs", "fx_effect", "liab_and_equity", "temp_equity", "debt_total"}
# higher is better (1), lower is better (-1), neither (0)
_BETTER = {"revenue": 1, "gross_profit": 1, "operating_income": 1, "pretax_income": 1, "net_income": 1, "profit_total": 1,
           "eps_diluted": 1, "interest_expense": -1, "cash": 1, "debt_noncurrent": -1, "debt_current": -1, "cfo": 1}

# ratios and derived figures: key -> (it, en, fmt, better, figures it is computed from)
_DERIVED = {
    "fcf": ("Free cash flow", "Free cash flow", "money", 1, ("cfo", "capex")),
    "debt": ("Debito finanziario", "Debt", "money", -1, ("debt_total", "debt_noncurrent", "debt_current")),
    "net_debt": ("Debito netto", "Net debt", "money", -1, ("debt_total", "debt_noncurrent", "debt_current", "cash")),
    "gross_margin": ("Margine lordo %", "Gross margin", "pct", 1, ("gross_profit", "cost_of_revenue", "revenue")),
    "operating_margin": ("Margine operativo", "Operating margin", "pct", 1, ("operating_income", "revenue")),
    "net_margin": ("Margine netto", "Net margin", "pct", 1, ("net_income", "revenue")),
    "fcf_margin": ("Margine free cash flow", "Free cash flow margin", "pct", 1, ("cfo", "capex", "revenue")),
    "roe": ("ROE", "ROE", "pct", 1, ("net_income", "equity")),
    "roa": ("ROA", "ROA", "pct", 1, ("net_income", "total_assets")),
    "rnd_ratio": ("R&S su ricavi", "R&D to revenue", "pct", 0, ("rnd", "revenue")),
    "tax_rate": ("Aliquota fiscale effettiva", "Effective tax rate", "pct", 0, ("income_tax", "pretax_income")),
    "interest_coverage": ("Copertura interessi", "Interest coverage", "x", 1, ("pretax_income", "interest_expense")),
    "current_ratio": ("Current ratio", "Current ratio", "x", 1, ("current_assets", "current_liabilities")),
    "debt_to_equity": ("Debito / patrimonio netto", "Debt to equity", "x", -1, ("debt_total", "debt_noncurrent", "debt_current", "equity")),
    "debt_to_assets": ("Debito / attivo", "Debt to assets", "pct", -1, ("debt_total", "debt_noncurrent", "debt_current", "total_assets")),
    "equity_multiplier": ("Attivo / patrimonio netto", "Assets to equity", "x", -1, ("total_assets", "equity")),
    "shareholder_return": ("Restituito agli azionisti", "Returned to shareholders", "money", 0, ("buybacks", "dividends")),
    "return_pct_fcf": ("FCF restituito agli azionisti", "FCF returned to shareholders", "pct", 0, ("buybacks", "dividends", "cfo", "capex")),
    "sbc_pct_fcf": ("Compensi in azioni / FCF", "Stock comp. to FCF", "pct", -1, ("sbc", "cfo", "capex")),
}
_GROWTH = {
    "growth_revenue": ("Crescita dei ricavi", "Revenue growth", ("revenue",)),
    "growth_operating_income": ("Crescita dell'utile operativo", "Operating income growth", ("operating_income",)),
    "growth_net_income": ("Crescita dell'utile netto", "Net income growth", ("net_income",)),
    "growth_eps_diluted": ("Crescita dell'EPS", "EPS growth", ("eps_diluted",)),
    "growth_fcf": ("Crescita del free cash flow", "Free cash flow growth", ("cfo", "capex")),
    "growth_cfo": ("Crescita del flusso di cassa operativo", "Operating cash flow growth", ("cfo",)),
}


def _build() -> dict[str, dict]:
    cat: dict[str, dict] = {}
    for key, (it, en, kind, _) in F.METRICS.items():
        if key in _SKIP:
            continue
        fmt = {"ps": "ps", "shares": "shares"}.get(kind, "money")
        cat[key] = {"it": it, "en": en, "fmt": fmt, "better": _BETTER.get(key, 0), "src": (key,)}
    for key, (it, en, fmt, better, src) in _DERIVED.items():
        cat[key] = {"it": it, "en": en, "fmt": fmt, "better": better, "src": src}
    for key, (it, en, src) in _GROWTH.items():
        cat[key] = {"it": it, "en": en, "fmt": "growth", "better": 1, "src": src}
    return cat


CATALOG: dict[str, dict] = _build()

GROUPS: dict[str, tuple[str, str, tuple[str, ...]]] = {
    "size": ("Dimensione", "Size", ("revenue", "net_income", "total_assets", "equity", "cfo")),
    "growth": ("Crescita", "Growth", ("growth_revenue", "growth_operating_income", "growth_net_income", "growth_eps_diluted", "growth_fcf")),
    "profitability": ("Redditività", "Profitability", ("gross_margin", "operating_margin", "net_margin", "fcf_margin", "roe", "roa")),
    "solidity": ("Solidità", "Financial strength", ("debt", "net_debt", "debt_to_equity", "debt_to_assets", "current_ratio", "interest_coverage")),
    "cash": ("Cassa", "Cash", ("cfo", "capex", "fcf", "fcf_margin", "shareholder_return", "return_pct_fcf")),
}


def label(key: str) -> str:
    """The figure's name in the report language."""
    e = CATALOG[key]
    return t(e["it"], e["en"])


def group_label(gid: str) -> str:
    it, en, _ = GROUPS[gid]
    return t(it, en)


# ---------------------------------------------------------------- the values of one analysis

def _debt(m: dict, d: dict, which: str) -> Optional[float]:
    return (d.get(which) or {}).get("debt")


def _get(m: dict, key: str, which: str) -> Optional[float]:
    x = m.get(key)
    return x.get(which) if x else None


def _extra(key: str, m: dict, d: dict, which: str) -> Optional[float]:
    ni, eq, ta = _get(m, "net_income", which), _get(m, "equity", which), _get(m, "total_assets", which)
    debt, cash = _debt(m, d, which), _get(m, "cash", which)
    if key == "roe":
        return ni / eq if ni is not None and eq and eq > 0 else None
    if key == "roa":
        return ni / ta if ni is not None and ta else None
    if key == "net_debt":
        return debt - cash if debt is not None and cash is not None else None
    if key == "debt_to_equity":
        return debt / eq if debt is not None and eq and eq > 0 else None
    return None


_EXTRA = ("roe", "roa", "net_debt", "debt_to_equity")


def values(a: dict) -> dict[str, dict]:
    """key -> {cur, prev, pages} for every catalog figure the analysis has; {} without statements."""
    fin = a.get("fin") or {}
    m = fin.get("metrics") or {}
    if not m:
        return {}
    d = fin.get("derived") or {}
    out = {}
    for key, e in CATALOG.items():
        if key.startswith("growth_"):
            cur, prev = (d.get("growth") or {}).get(key[len("growth_"):]), None
        elif key in _EXTRA:
            cur, prev = _extra(key, m, d, "cur"), _extra(key, m, d, "prev")
        elif key in m:
            cur, prev = m[key].get("cur"), m[key].get("prev")
        else:
            cur, prev = (d.get("cur") or {}).get(key), (d.get("prev") or {}).get(key)
        if cur is None:
            continue
        pages = sorted({m[s]["page"] for s in e["src"] if s in m and m[s].get("page")})
        out[key] = {"cur": cur, "prev": prev, "pages": pages}
    return out


# ---------------------------------------------------------------- what the user types

def _norm(s: str) -> str:
    """Lower case, no accents, punctuation as spaces: "Chiffre d'affaires" -> "chiffre d affaires"."""
    s = unicodedata.normalize("NFKD", s.lower())
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = re.sub(r"[^\w&%]+", " ", s)
    return " ".join(s.split())


def _cjk(s: str) -> bool:
    return any("\u3040" <= ch <= "\u30ff" or "\u4e00" <= ch <= "\u9fff" for ch in s)


# synonyms and abbreviations beyond the labels of the reports (written plain: _norm takes the accents off)
SYNONYMS: dict[str, tuple[str, ...]] = {
    "revenue": ("revenues", "sales", "net sales", "turnover", "top line", "fatturato", "vendite", "ricavi", "ventas", "ingresos",
                "facturacion", "chiffre d affaires", "ventes", "umsatz", "umsatzerlose", "erlose", "receita", "receitas",
                "faturamento", "vendas", "выручка", "营收", "收入", "营业收入", "销售额", "売上高", "売上", "収益"),
    "net_income": ("profit", "net profit", "earnings", "net earnings", "utile", "utili", "profitto", "utile netto", "beneficio neto",
                   "resultado neto", "benefice net", "resultat net", "gewinn", "nettogewinn", "jahresuberschuss", "lucro liquido",
                   "lucro", "чистая прибыль", "прибыль", "净利润", "利润", "純利益", "当期純利益"),
    "operating_income": ("ebit", "operating profit", "reddito operativo", "risultato operativo", "beneficio operativo",
                         "resultado operativo", "resultat operationnel", "betriebsergebnis", "operatives ergebnis",
                         "lucro operacional", "операционная прибыль", "营业利润", "営業利益"),
    "gross_profit": ("utile lordo", "beneficio bruto", "bruttoergebnis", "lucro bruto", "валовая прибыль", "毛利", "売上総利益"),
    "eps_diluted": ("eps", "earnings per share", "utile per azione", "upa", "bpa", "beneficio por accion", "benefice par action",
                    "gewinn je aktie", "lucro por acao", "прибыль на акцию", "每股收益", "一株当たり利益"),
    "cash": ("liquidity", "liquidita", "cassa", "efectivo", "caja", "tresorerie", "liquidites", "barmittel", "liquide mittel",
             "caixa", "денежные средства", "现金", "現金"),
    "total_assets": ("assets", "attivo", "activos", "actif", "aktiva", "bilanzsumme", "ativos", "активы", "总资产", "総資産", "資産"),
    "equity": ("patrimonio", "patrimonio netto", "shareholders equity", "book value", "patrimonio neto", "capitaux propres",
               "eigenkapital", "patrimonio liquido", "собственный капитал", "капитал", "股东权益", "净资产", "純資産", "自己資本"),
    "debt": ("indebitamento", "debito", "debiti finanziari", "borrowings", "deuda", "dette", "dettes financieres", "schulden",
             "verschuldung", "finanzschulden", "divida", "долг", "债务", "借款", "有利子負債"),
    "net_debt": ("debito netto", "posizione finanziaria netta", "pfn", "deuda neta", "dette nette", "endettement net",
                 "nettoverschuldung", "divida liquida", "чистый долг", "净债务", "純有利子負債"),
    "cfo": ("operating cash flow", "cash from operations", "ocf", "flusso di cassa operativo", "cash flow operativo",
            "flujo de caja operativo", "flux de tresorerie operationnel", "operativer cashflow", "fluxo de caixa operacional",
            "операционный денежный поток", "经营现金流", "営業キャッシュフロー"),
    "capex": ("capital expenditure", "capital expenditures", "investimenti", "inversiones", "investissements", "investitionen",
              "investimentos", "капзатраты", "капитальные затраты", "资本支出", "設備投資"),
    "fcf": ("fcf", "free cash flow", "flusso di cassa libero", "flujo de caja libre", "flux de tresorerie disponible",
            "freier cashflow", "fluxo de caixa livre", "свободный денежный поток", "自由现金流", "フリーキャッシュフロー"),
    "gross_margin": ("margine lordo", "gross margin", "margen bruto", "marge brute", "bruttomarge", "margem bruta",
                     "валовая маржа", "毛利率", "売上総利益率"),
    "operating_margin": ("ebit margin", "margine ebit", "margen operativo", "marge operationnelle", "operative marge",
                         "margem operacional", "операционная маржа", "营业利润率", "営業利益率"),
    "net_margin": ("margine netto", "profit margin", "margen neto", "marge nette", "nettomarge", "margem liquida",
                   "чистая маржа", "净利率", "純利益率"),
    "roe": ("return on equity", "redditivita del capitale proprio", "rentabilidad sobre recursos propios",
            "rentabilite des capitaux propres", "eigenkapitalrendite", "retorno sobre o patrimonio", "рентабельность капитала",
            "净资产收益率", "自己資本利益率"),
    "roa": ("return on assets", "redditivita dell attivo", "rentabilidad sobre activos", "rentabilite des actifs",
            "gesamtkapitalrendite", "retorno sobre ativos", "рентабельность активов", "总资产收益率", "総資産利益率"),
    "debt_to_equity": ("debt to equity", "d e", "leva finanziaria", "leverage", "apalancamiento", "levier", "verschuldungsgrad",
                       "alavancagem", "долговая нагрузка", "资产负债率", "負債資本倍率"),
    "interest_coverage": ("copertura degli interessi", "cobertura de intereses", "couverture des interets", "zinsdeckungsgrad",
                          "cobertura de juros", "покрытие процентов", "利息保障倍数", "インタレストカバレッジ"),
    "current_ratio": ("liquidita corrente", "indice di liquidita", "razon corriente", "ratio de liquidite", "liquiditat 3 grades",
                      "liquidez corrente", "коэффициент текущей ликвидности", "流动比率", "流動比率"),
    "growth_revenue": ("revenue growth", "sales growth", "crescita del fatturato", "crescita ricavi", "crecimiento de ventas",
                       "croissance du chiffre d affaires", "umsatzwachstum", "crescimento da receita", "рост выручки", "营收增长",
                       "増収率", "売上成長率"),
    "growth_net_income": ("earnings growth", "profit growth", "crescita degli utili", "crecimiento del beneficio",
                          "croissance du benefice", "gewinnwachstum", "crescimento do lucro", "рост прибыли", "利润增长", "増益率"),
    "growth_eps_diluted": ("eps growth", "crescita eps", "crecimiento del bpa", "croissance du bpa", "eps wachstum",
                           "crescimento do lpa", "рост eps", "每股收益增长"),
    "shareholder_return": ("shareholder returns", "buybacks and dividends", "dividendi e riacquisti", "remunerazione degli azionisti",
                           "retorno al accionista", "retour aux actionnaires", "ausschuttungen", "retorno aos acionistas",
                           "возврат акционерам", "股东回报", "株主還元"),
}
GROUP_SYNONYMS: dict[str, tuple[str, ...]] = {
    "size": ("dimensioni", "grandezza", "tamano", "taille", "grosse", "tamanho", "размер", "规模", "規模"),
    "growth": ("crescita", "crecimiento", "croissance", "wachstum", "crescimento", "рост", "增长", "成長"),
    "profitability": ("redditivita", "margini", "margins", "profitability", "rentabilidad", "margenes", "rentabilite", "marges",
                      "profitabilitat", "rentabilitat", "margen", "rentabilidade", "margens", "рентабельность", "маржа", "盈利能力",
                      "利润率", "収益性"),
    "solidity": ("solidita", "solidity", "solidez", "solidite", "solvabilite", "finanzkraft", "solvenz", "solidez financeira",
                 "финансовая устойчивость", "偿债能力", "財務健全性", "安全性"),
    "cash": ("liquidita e cassa", "flussi di cassa", "cash flow", "cash flows", "flujos de caja", "flux de tresorerie",
             "cashflow", "fluxo de caixa", "денежные потоки", "现金流", "キャッシュフロー"),
}


@lru_cache(maxsize=1)
def _names() -> list[tuple[str, tuple[str, ...]]]:
    """(normalized name, keys it stands for), longest first. A name two entries share goes to the first ratio that
    claims it: "margine lordo" is the gross margin (%), not the gross profit."""
    claimed: dict[str, tuple[str, ...]] = {}
    order = list(_DERIVED) + list(_GROWTH) + [k for k in CATALOG if k not in _DERIVED and k not in _GROWTH]
    for key in order:
        for k in [*(SYNONYMS.get(key) or ())]:
            claimed.setdefault(_norm(k), (key,))
    for key in order:
        e = CATALOG[key]
        for code in LANGS:
            claimed.setdefault(_norm(tl(code, e["it"], e["en"])), (key,))
    for gid, (it, en, keys) in GROUPS.items():
        for name in [*GROUP_SYNONYMS.get(gid, ()), *(tl(code, it, en) for code in LANGS)]:
            claimed.setdefault(_norm(name), keys)
    claimed.pop("", None)
    return sorted(claimed.items(), key=lambda kv: -len(kv[0]))


def match(text: str) -> list[str]:
    """The catalog keys the text names, in the order it names them."""
    s = _norm(text)
    padded = f" {s} "
    taken = [False] * len(padded)
    found: list[tuple[int, tuple[str, ...]]] = []
    for name, keys in _names():
        needle = name if _cjk(name) else f" {name} "
        start = 0
        while (i := padded.find(needle, start)) >= 0:
            j = i + len(needle)
            lo, hi = (i, j) if _cjk(name) else (i + 1, j - 1)
            if not any(taken[lo:hi]):
                for x in range(lo, hi):
                    taken[x] = True
                found.append((lo, keys))
            start = i + 1
    out: list[str] = []
    for _, keys in sorted(found, key=lambda f: f[0]):
        for k in keys:
            if k not in out:
                out.append(k)
    return out


def suggest(text: str, limit: int = 8) -> list[str]:
    """Keys whose names contain the term being typed (what follows the last comma)."""
    term = _norm(re.split(r"[,;，、]", text)[-1])
    if len(term) < 2 and not _cjk(term):
        return []
    starts, inside = [], []
    for name, keys in sorted(_names(), key=lambda kv: len(kv[0])):
        if len(keys) != 1:
            continue
        k = keys[0]
        if name.startswith(term):
            starts.append(k)
        elif f" {term}" in f" {name}" or (_cjk(term) and term in name):
            inside.append(k)
    return list(dict.fromkeys(starts + inside))[:limit]


def is_question(text: str) -> bool:
    """A question for the AI rather than a list of figures."""
    s = text.strip()
    if s.endswith(("?", "？")):
        return True
    return len(s.split()) >= 4 and not match(s)


# ---------------------------------------------------------------- the table

def _signed(v: float, dec: int = 1) -> str:
    return num(f"{v:+,.{dec}f}").replace("-", "−")


def fmt(key: str, v: Optional[float], cur: str) -> str:
    if v is None:
        return "—"
    f = CATALOG[key]["fmt"]
    if f == "money":
        return F.fmt_money(v, cur)
    if f == "ps":
        return F.fmt_value("eps_diluted", v, cur)
    if f == "shares":
        return F.fmt_money(v, "").strip()
    if f == "pct":
        return F.fmt_pct(v)
    if f == "growth":
        return F.fmt_pct(v, signed=True)
    return F.fmt_num(v, 1) + "x"


def _change(key: str, cur: Optional[float], prev: Optional[float]) -> tuple[Optional[float], str]:
    f = CATALOG[key]["fmt"]
    if cur is None or prev is None or f == "growth":
        return None, ""
    if f in ("money", "ps", "shares"):
        if cur <= 0 or prev <= 0:                  # no growth rate across or between negatives
            return None, ""
        g = (cur - prev) / prev
        return g, F.fmt_pct(g, signed=True)
    if f == "pct":
        d = (cur - prev) * 100
        return d, t("{v} pt", "{v} pt", v=_signed(d))
    d = cur - prev
    return d, _signed(d) + "x"


def _cell(key: str, x: dict, cur: str, labels: dict) -> dict:
    """pages: the positions of the pages in the document (for links); cites: the numbers printed on them ("F-7")."""
    ch, chd = _change(key, x["cur"], x["prev"])
    return {"value": x["cur"], "display": fmt(key, x["cur"], cur), "prev": x["prev"],
            "prev_display": fmt(key, x["prev"], cur) if x["prev"] is not None else "", "change": ch, "change_display": chd,
            "pages": x["pages"], "cites": [str(labels.get(str(p)) or p) for p in x["pages"]]}


def table(analyses: list[dict], keys: list[str]) -> dict:
    """The companies (in the order given) against the figures asked for (unknown keys and repeats dropped)."""
    keys = [k for k in dict.fromkeys(keys) if k in CATALOG]
    comps, vals, labels = [], [], []
    for a in analyses:
        labels.append({str(k): v for k, v in (a.get("page_labels") or {}).items()})
        fin = a.get("fin") or {}
        per = fin.get("periods") or {}
        flow = (per.get("flow") or fin.get("years") or [""])[0] or ""
        stock = (per.get("stock") or [flow])[0] or flow
        v = values(a)
        comps.append({"id": a.get("id"), "title": a.get("title") or "", "subtitle": a.get("subtitle") or "",
                      "flow": str(flow), "stock": str(stock), "currency": fin.get("currency") or a.get("currency") or "",
                      "source": a.get("source") or "", "comparable": bool(v)})
        vals.append(v)
    currencies = sorted({c["currency"] for c in comps if c["comparable"] and c["currency"]})
    cells, best, worst = {}, {}, {}
    for k in keys:
        e = CATALOG[k]
        row = [(_cell(k, v[k], c["currency"], lab) if k in v else None) for c, v, lab in zip(comps, vals, labels)]
        cells[k] = row
        have = [(i, r["value"]) for i, r in enumerate(row) if r]
        money = e["fmt"] in ("money", "ps", "shares")
        best[k] = worst[k] = None
        if e["better"] and len(have) >= 2 and not (money and len(currencies) > 1):
            ranked = sorted(have, key=lambda p: p[1] * e["better"])
            if ranked[0][1] != ranked[-1][1]:
                best[k], worst[k] = ranked[-1][0], ranked[0][0]
    notes = []
    if len(currencies) > 1:
        notes.append(t("Valute diverse ({c}): gli importi non sono convertiti e non sono messi in classifica.",
                       "Different currencies ({c}): amounts are not converted and not ranked.", c=", ".join(currencies)))
    flows = {c["flow"] for c in comps if c["comparable"] and c["flow"]}
    if len(flows) > 1:
        notes.append(t("I periodi non coincidono: ogni società è confrontata sull'ultimo periodo del suo documento.",
                       "The periods differ: each company is compared on the latest period of its own document."))
    for c in comps:
        if not c["comparable"]:
            notes.append(t("{n}: in questo documento non sono stati letti prospetti di bilancio.",
                           "{n}: no financial statements were read in this document.", n=c["title"]))
    return {"metrics": [{"key": k, "label": label(k), "fmt": CATALOG[k]["fmt"], "better": CATALOG[k]["better"]} for k in keys],
            "companies": comps, "cells": cells, "best": best, "worst": worst, "notes": notes}
