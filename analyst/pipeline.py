"""Any document -> one "analysis" the page plays back.

analysis = {
  id, kind ("ixbrl" | "pdf" | "html"), title, subtitle, source, lang, version, private,
  pages:  [{n, title}]                      pages shown in the reading, in reading order
  cols:   {n: ["2025", "2024"]}             column headers of the live report table
  rows:   {n: [{label, cells: [fid|None]}]} live report table per page
  facts:  {fid: {label, display, value_fmt, page, key, metric}}
  total_facts, findings, card, checks, warnings,
}
Everything is read and computed by rules. The pages themselves are served as one sanitised HTML document (view.html);
material.json keeps the text of every page and the figures read, for the AI.

Addresses: a filing from SEC EDGAR has one analysis per language, shared by everyone (public data). A file a user
uploads or an address they paste gets an id only that user's request produces (a keyed hash), so it opens only by
the link they have; such analyses are deleted KEEP_PRIVATE_DAYS (30) days after they were last opened.

The AI context is personal: it is kept per user next to the analysis (ctx/), never in the shared analysis.
"""
from __future__ import annotations

import functools
import hashlib
import hmac
import json
import os
import re
import shutil
import time
from html import escape as html_escape
from pathlib import Path
from typing import Callable, Optional

from . import config, financials as F, generic, ixbrl, reader, sources, statements, tables
from .i18n import LANGS, fmt_date, lang, t, ui, using

DOCS = sources.CACHE / "docs"
DAY = sources.DAY
Progress = Callable[[str, float], None]

BASE_CSS = """
html,body{margin:0;background:transparent}
#sa-doc{padding:40px 0 120px}
.sa-page{position:relative;background:#fff;margin:0 auto 48px;width:max-content;min-width:820px;max-width:1300px;
  box-shadow:0 2px 18px rgba(0,0,0,.12);border-radius:2px}
.sa-page>.sa-pbody{padding:44px 54px;color:#111;font-family:Georgia,'Times New Roman',serif}
.sa-page.flush>.sa-pbody{padding:0}
.sa-pnum{position:absolute;top:-26px;left:0;font:500 13px system-ui,sans-serif;color:#8a8a99}
.sa-pbody img{max-width:100%}
.sa-pbody table{border-collapse:collapse}
.sheet{width:860px;font-family:system-ui,-apple-system,sans-serif}
"""


# bumped whenever the reading changes: an analysis made by older code is read again (at the same address)
PIPELINE_VERSION = 2
ID = re.compile(r"[0-9a-f]{16}")


@functools.lru_cache(maxsize=1)
def _secret() -> bytes:
    """The key of private ids: FILINGIO_SECRET, else one made once and kept in the data directory."""
    if os.environ.get("FILINGIO_SECRET", "").strip():
        return os.environ["FILINGIO_SECRET"].strip().encode()
    f = config.DATA_DIR / "secret"
    if not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name(f"secret.{os.getpid()}.tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as fh:
            fh.write(os.urandom(32).hex())
        try:
            os.link(tmp, f)                     # atomic, and never replaces a key another process made first
        except FileExistsError:
            pass
        finally:
            tmp.unlink()
    key = f.read_text().strip()
    if len(key) < 32:
        raise RuntimeError(f"{f} is empty or too short: delete it or set FILINGIO_SECRET")
    return key.encode()


def _id(*parts) -> str:
    return hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:16]


def _private_id(*parts) -> str:
    return hmac.new(_secret(), "|".join(map(str, parts)).encode(), hashlib.sha256).hexdigest()[:16]


def owner_tag(user: str) -> str:
    """Who asked for a private analysis or a context, without keeping the account id in the files."""
    return _private_id("owner", user)


def _humanize(concept: str) -> str:
    s = concept.split(":")[-1]
    s = re.sub(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", s)
    return s[:1].upper() + s[1:].lower()


def view_html(pages: list[dict], css: str, flush: bool = False, labels: Optional[dict] = None) -> str:
    labels = labels or {}
    body = "".join(
        f'<section class="sa-page{" flush" if flush else ""}" data-page="{p["n"]}"><div class="sa-pnum">'
        f'{html_escape(t("Pagina {n}", "Page {n}", n=labels.get(p["n"]) or p["n"]))}</div>'
        f'<div class="sa-pbody">{p["html"]}</div></section>' for p in pages)
    css = css.replace("<", "\\3c ")             # a document's CSS can never close the <style> element
    return (f'<!doctype html><html><head><meta charset="utf-8"><style>{BASE_CSS}\n{css}</style></head>'
            f'<body><main id="sa-doc">{body}</main></body></html>')


def save(a: dict, view: str, texts: Optional[list[str]] = None, figures: Optional[dict] = None) -> dict:
    """texts: the text of every page of the document; figures: {id: {label, display, pages}} read from it —
    the material the AI gets if context is asked for."""
    d = DOCS / a["id"]
    d.mkdir(parents=True, exist_ok=True)
    (d / "analysis.json").write_text(json.dumps(a, ensure_ascii=False), encoding="utf-8")
    (d / "view.html").write_text(view, encoding="utf-8")
    material = {"texts": texts or [], "labels": a.get("page_labels") or {}, "figures": figures or _key_figures(a)}
    (d / "material.json").write_text(json.dumps(material, ensure_ascii=False), encoding="utf-8")
    return a


def _key_figures(a: dict, n: int = 80) -> dict:
    """The headline figures of an analysis, for the AI: {id: {label, display, pages}}."""
    out = {}
    for fid, f in a.get("facts", {}).items():
        if f.get("key") and len(out) < n:
            label = f["label"] + (f" ({f['period']})" if f.get("period") else "")
            out[str(fid)] = {"label": label, "display": f.get("value_fmt") or f.get("display", ""), "pages": [f["page"]]}
    return out


def load(aid: str) -> Optional[dict]:
    if not ID.fullmatch(aid or ""):
        return None
    p = DOCS / aid / "analysis.json"
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def public(a: dict) -> dict:
    """The analysis as the page gets it: without the request behind it or who made it."""
    return {k: v for k, v in a.items() if k not in ("req", "owner")}


def _write(a: dict) -> None:
    (DOCS / a["id"] / "analysis.json").write_text(json.dumps(a, ensure_ascii=False), encoding="utf-8")


# ---------------------------------------------------------------- iXBRL filings

def _fact_fmt(f: ixbrl.Fact, units: dict) -> str:
    u = units.get(f.unit or "", f.unit or "")
    if f.value is None:
        return f.display
    if "/" in u:
        return F._ps(f.value, u.split("/")[0])
    if u.lower() == "shares":
        return F.fmt_money(f.value, "").strip()
    if u.lower() == "pure":
        return F.fmt_pct(f.value)
    if re.fullmatch(r"[A-Z]{3}", u):
        return F.fmt_money(f.value, u)
    return F.fmt_num(f.value)


def from_ixbrl(data: bytes, url: Optional[str], meta: dict, progress: Progress, trusted: bool = True) -> dict:
    progress(ui("Lettura del documento iXBRL", "Reading the inline XBRL document"), 0.35)
    doc = ixbrl.parse(data, url, trusted=trusted)
    progress(ui("Estrazione delle cifre", "Extracting the figures"), 0.55)
    x = F.extract(doc)
    m, cur, per = x["metrics"], x["currency"], x["periods"]
    if F.is_financial(doc):
        m.pop("capex", None)                   # no free cash flow for banks and insurers
    if not m:
        # tagged with names only (an issuer of notes tags its name, not its statements): read its pages instead
        meta.setdefault("warnings", []).append(t("Il documento iXBRL non etichetta le cifre di bilancio: lette dalle sue tabelle.",
                                                 "The iXBRL document does not tag its financial figures: read from its tables."))
        name = doc.info.get("NameOfReportingEntityOrOtherMeansOfIdentification") or doc.info.get("EntityRegistrantName") or meta.get("company") or url.rsplit("/", 1)[-1]
        return from_generic(data, name, url, meta, progress, trusted)
    d = F.derive(m)
    checks = F.checks(m)
    # the periods compared: the filing's period and the same period a year earlier ("FY2025" / "Q2 2026")
    y_cur, y_prev = t("Corrente", "Current"), t("Precedente", "Prior")
    if per.end:
        from datetime import date as _date
        import calendar as _cal
        months = min((12, 9, 6, 3), key=lambda mth: abs((per.days or 365) - mth * 30.44))
        prev_end = _date(per.end.year - 1, per.end.month, min(per.end.day, _cal.monthrange(per.end.year - 1, per.end.month)[1]))
        y_cur, y_prev = tables.period_label(months, per.end, lang()), tables.period_label(months, prev_end, lang())
        fq, fy = str(doc.info.get("DocumentFiscalPeriodFocus") or "").upper(), str(doc.info.get("DocumentFiscalYearFocus") or "")
        if months == 3 and re.fullmatch(r"Q[1-4]", fq) and re.fullmatch(r"\d{4}", fy):
            # the issuer's own name for the quarter (dei tags): "Q3 FY2026" against "Q3 FY2025"
            y_cur, y_prev = (t("{q}° trim. es. {y}", "Q{q} FY{y}", q=fq[1], y=int(fy) - k) for k in (0, 1))
    finds = F.findings(m, d, cur, period=y_cur, vs=y_prev)
    card = F.card(m, d, cur, vs=y_prev)

    # pages: cover + the pages holding the headline figures (financial statements first)
    metric_ids = {mm["cur"]["id"]: k for k, mm in m.items()}
    metric_ids.update({mm["prev"]["id"]: k for k, mm in m.items() if mm.get("prev")})
    weight: dict[int, float] = {}
    for k, mm in m.items():
        p = mm["cur"]["page"]
        weight[p] = weight.get(p, 0) + (3 if k in ("revenue", "net_income", "eps_diluted", "cfo", "capex", "total_assets") else 1)
    cover = next((i + 1 for i, t in enumerate(doc.page_text) if len(t) > 150), None) or next((i + 1 for i, t in enumerate(doc.page_text) if t), 1)
    best = sorted(weight, key=lambda p: -weight[p])[:6]
    shown = sorted({cover, *best})

    facts, rows, cols = {}, {}, {}
    for p in shown:
        cols[p] = [y_cur, y_prev]
        table: dict[str, list] = {}
        order: list[str] = []
        on_page = [f for f in doc.facts if f.page == p and f.value is not None and f.context in doc.contexts]
        on_page.sort(key=lambda f: (f.id not in metric_ids, doc.contexts[f.context].dimensional, f.id))
        for f in on_page:
            role = per.role(f)
            key = metric_ids.get(f.id)
            label = F.label(key) if key else (f.row_label or _humanize(f.concept))
            facts[f.id] = {"label": label, "display": f.display, "value_fmt": _fact_fmt(f, doc.units), "page": p,
                           "key": bool(key), "metric": key, "role": role,
                           "period": y_cur if role == "cur" else y_prev if role == "prev" else ""}
            if role and not doc.contexts[f.context].dimensional:
                rk = f.row_label or label
                if rk not in table:
                    table[rk] = [None, None]
                    order.append(rk)
                slot = 0 if role == "cur" else 1
                if table[rk][slot] is None:
                    table[rk][slot] = f.id
        rows[p] = [{"label": k, "cells": table[k]} for k in order]

    company = doc.info.get("EntityRegistrantName") or doc.info.get("NameOfReportingEntityOrOtherMeansOfIdentification") or meta.get("company", "")
    form = doc.info.get("DocumentType") or meta.get("form", "")
    period = fmt_date(per.end) if per.end else doc.info.get("DocumentPeriodEndDate", "")

    used = set()
    for p in shown:
        used.update(c for cl in re.findall(r'class="([^"]+)"', doc.pages[p - 1]) for c in cl.split())
    page_labels = {i + 1: lb for i, lb in enumerate(doc.page_labels) if lb}
    view = view_html([{"n": p, "html": doc.pages[p - 1]} for p in shown], ixbrl.filter_css(doc.css, used),
                     flush=_is_paged_layout(doc.pages[shown[-1] - 1]), labels=page_labels)
    a = {
        "id": meta["id"], "kind": "ixbrl",
        "title": company or t("Documento", "Document"),
        "subtitle": " · ".join(x for x in (form, t("periodo chiuso il {d}", "period ended {d}", d=period) if period else "", meta.get("source_label", "")) if x),
        "source": meta.get("url", url),
        "currency": cur,
        "pages": [{"n": p, "title": next((h["text"] for h in doc.headings if h["page"] == p), t("Pagina {n}", "Page {n}", n=p))} for p in shown],
        "total_pages": len(doc.pages),
        "cols": cols, "rows": rows, "facts": facts, "total_facts": len(doc.facts),
        "headings": [h for h in doc.headings if h["page"] in shown],
        "findings": finds[:6], "card": card, "card_findings": finds[:3], "checks": checks,
        "warnings": doc.warnings + meta.get("warnings", []),
        "fin": {**_fin_data(m, d, cur, [y_cur, y_prev]),
                "periods": {"flow": [y_cur, y_prev], "stock": [tables.period_label(None, per.end, lang()) if per.end else y_cur,
                                                               tables.period_label(None, per.prev_inst_end, lang()) if per.prev_inst_end else y_prev]}},
        "page_labels": {str(k): v for k, v in page_labels.items()},
    }
    return save(a, view, doc.page_text, _ai_data(m, d, cur, [y_cur, y_prev]))


def _fin_data(m: dict, d: dict, cur: str, years: list) -> dict:
    """Raw numbers behind the report charts (values as read, ratios derived from them)."""
    return {
        "currency": cur, "years": years,
        "metrics": {k: {"label": F.label(k), "cur": mm["cur"]["value"], "prev": mm["prev"]["value"] if mm.get("prev") else None,
                        "page": mm["cur"]["page"], "kind": F.METRICS[k][2]} for k, mm in m.items()},
        "derived": {"cur": d["cur"], "prev": d["prev"], "growth": d["growth"]},
    }


def _is_paged_layout(page_html: str) -> bool:
    return "pageView" in page_html[:400] or "position:absolute" in page_html[:2000].replace(" ", "")


def _ai_data(m: dict, d: dict, cur: str, flow: Optional[list] = None, stock: Optional[list] = None) -> dict:
    """The figures already read, for the AI to cite by id; labels name the period ("H1 2026") when known."""
    flow = flow or ["current year", "prior year"]
    stock = stock or flow
    data = {}
    for k, mm in m.items():
        it = F.METRICS[k][1]
        names = stock if mm.get("kind") == "stock" else flow
        for which, tag in (("cur", names[0]), ("prev", names[1] if len(names) > 1 and names[1] else "prior period")):
            if mm.get(which):
                disp = F.fmt_value(k, mm[which]["value"], cur)
                exact = F.fmt_exact(mm[which]["value"], cur) if F.METRICS[k][2] in ("flow", "stock") else ""
                data[f"{k}_{which}"] = {"label": f"{it} ({tag})", "display": disp + (f" ({exact})" if exact else ""), "pages": [mm[which]["page"]]}
    ratios = {"fcf": ("Free cash flow", F.fmt_money), "gross_margin": ("Gross margin %", F.fmt_pct), "operating_margin": ("Operating margin %", F.fmt_pct),
              "net_margin": ("Net margin %", F.fmt_pct), "interest_coverage": ("Interest coverage (times)", lambda v: F.fmt_num(v, 1)),
              "current_ratio": ("Current ratio", lambda v: F.fmt_num(v, 2)), "return_pct_fcf": ("Share of FCF returned to shareholders", F.fmt_pct),
              "debt_to_assets": ("Debt / assets", F.fmt_pct), "equity_multiplier": ("Assets / equity", lambda v: F.fmt_num(v, 1))}
    pages_of = {"fcf": ("cfo", "capex"), "gross_margin": ("revenue",), "operating_margin": ("operating_income",), "net_margin": ("net_income",),
                "interest_coverage": ("interest_expense",), "current_ratio": ("current_assets",), "return_pct_fcf": ("buybacks", "dividends"),
                "debt_to_assets": ("total_assets",), "equity_multiplier": ("total_assets", "equity")}
    for k, (label, fmt) in ratios.items():
        for which, tag in (("cur", flow[0]), ("prev", flow[1] if len(flow) > 1 and flow[1] else "prior period")):
            v = d[which].get(k)
            if v is None:
                continue
            disp = fmt(v, cur) if fmt is F.fmt_money else fmt(v)
            data[f"{k}_{which}"] = {"label": f"{label} ({tag})", "display": disp, "pages": F._pages(m, *pages_of[k], which=which)}
    for k, v in d["growth"].items():
        if v is not None:
            pk = ("cfo", "capex") if k == "fcf" else (k,)
            data[f"growth_{k}"] = {"label": f"Year-on-year change, {F.METRICS.get(k, ('', 'Free cash flow'))[1]}", "display": F.fmt_pct(v, signed=True), "pages": F._pages(m, *pk)}
    return data


# ---------------------------------------------------------------- PDF / plain HTML

def from_generic(data: bytes, name: str, url: Optional[str], meta: dict, progress: Progress, trusted: bool = True) -> dict:
    is_pdf = data[:5] == b"%PDF-"
    progress(ui("Lettura delle pagine", "Reading the pages"), 0.3)
    if is_pdf:
        def on_ocr(k: int, n: int):
            progress(ui("Riconoscimento ottico del testo (OCR): pagina {k} di {n}", "Optical character recognition (OCR): page {k} of {n}",
                        k=k + 1, n=n), 0.3 + 0.5 * k / n)
        g = generic.pdf_document(data, DOCS / meta["id"] / "img", f"/api/doc/{meta['id']}/img", on_ocr)
    else:
        g = generic.html_document(data, url, trusted)
    progress(ui("Preparo il report", "Preparing the report"), 0.85)
    if not g["facts"] and g.get("garbled"):
        raise sources.SourceError(ui("Il testo di questo PDF non è leggibile: i suoi caratteri non corrispondono a lettere e cifre "
                                     "(serve una copia con testo vero, o il riconoscimento ottico). Nessuna cifra letta.",
                                     "The text of this PDF cannot be read: its characters do not map to letters and digits (it needs "
                                     "a copy with real text, or optical character recognition). No figure was read."))
    if not g["facts"]:
        raise sources.SourceError(ui("Non ho trovato cifre leggibili in questo documento (un PDF scansionato senza testo?).",
                                     "No readable figures in this document (a scanned PDF without text?)."))
    facts = {f["id"]: {"label": f["label"], "display": f["display"], "value_fmt": f["display"] + ("%" if f.get("pct") and not f["display"].endswith("%") else ""),
                       "page": f["page"], "key": f["key"], "metric": None, "role": "cur", "period": f.get("period", "")} for f in g["facts"]}
    first_heading = next((h["text"] for h in g["headings"] if h["page"] == g["pages"][0]["n"]), "") if g["pages"] else ""
    info = g.get("info") or {}
    doc_title = re.split(r"\s+[-–—|]\s+", info.get("DocumentTitle", ""))[0].strip()
    title = g.get("title") if (g.get("title") or "").lower() not in ("", "untitled") else \
        (info.get("EntityRegistrantName") or meta.get("company") or doc_title or first_heading or name)
    all_text = g.get("all_text") or g["page_text"]
    form = _form_of(all_text) or meta.get("form", "")
    kind_label = t("Modulo {f}", "Form {f}", f=form) if form else t("Documento", "Document")
    pages_note = t("{n} pagine", "{n} pages", n=g["total_pages"])
    common = {"id": meta["id"], "kind": "pdf" if is_pdf else "html", "title": title,
              "subtitle": " · ".join(x for x in (kind_label, pages_note) if x),
              "source": url or name, "total_pages": g["total_pages"], "total_facts": len(g["facts"]),
              "headings": g["headings"], "facts": facts,
              "pages": [{"n": p["n"], "title": next((h["text"] for h in g["headings"] if h["page"] == p["n"]), t("Pagina {n}", "Page {n}", n=p["n"]))} for p in g["pages"]],
              "warnings": meta.get("warnings", []),
              "page_labels": {str(k): v for k, v in (g.get("page_labels") or {}).items()}}
    view = view_html(g["pages"], g["css"], flush=is_pdf, labels=g.get("page_labels"))

    # statements: tables read with their column periods, or rows recognised by their labels
    x = None
    fin = g.get("fin") or {}
    if fin and _enough(fin["metrics"]):
        m = fin["metrics"]
        x = {"metrics": m, "currency": statements.page_currency(" ".join(all_text[o["cur"]["page"] - 1] for o in list(m.values())[:4])),
             "periods": fin["periods"], "series": fin["series"]}
    if not x:
        x = _statement_metrics(g)
    if x:
        stmt = _statement_view(g, facts, x)
        if not form:
            common["subtitle"] = common["subtitle"].replace(t("Documento", "Document"), t("Bilancio", "Financial statements"), 1)
        a = {**stmt, **common}
        per = x.get("periods") or {}
        figures = {**_key_figures(a), **_ai_data(x["metrics"], F.derive(x["metrics"]), x["currency"], per.get("flow"), per.get("stock"))}
        return save(a, view, all_text, figures)

    # without statements, only figures named by headline words make the card
    keyed = sorted((f for f in g["facts"] if f["score"] >= 3), key=lambda f: -f["score"])
    finds = [{"text": f"{facts[f['id']]['label']}: {f['display']}.", "pages": [f["page"]]} for f in keyed[:6]]
    card = [{"key": str(f["id"]), "it": _short(facts[f["id"]]["label"]), "en": "", "label": _short(facts[f["id"]]["label"]), "display": f["display"], "yoy_display": "", "pages": [f["page"]]}
            for f in keyed[:4]]
    rows, cols = {}, {}
    for p in g["pages"]:
        cols[p["n"]] = [t("Valore", "Value")]
        rows[p["n"]] = [{"label": facts[f["id"]]["label"], "cells": [f["id"]]} for f in g["facts"] if f["page"] == p["n"] and facts[f["id"]]["key"]]
    a = {**common, "currency": "", "cols": cols, "rows": rows,
         "findings": finds[:6], "card": card, "card_findings": finds[:3],
         "checks": []}               # no statements, so no arithmetic to check
    return save(a, view, all_text)


def _form_of(texts: list[str]) -> str:
    """The SEC form named on the cover ("FORM S-1"), if any."""
    m = re.search(r"\bFORM\s+(S-1(?:/A)?|F-1(?:/A)?|10-K|10-Q|20-F|40-F|8-K|S-4|424B\d)\b", " ".join(texts[:3]))
    return m.group(1) if m else ""


def _enough(m: dict) -> bool:
    # a statement of income, or a balance sheet or cash flow statement on its own (an insurer whose income statement
    # is laid out otherwise)
    return len(m) >= 3 and bool({"revenue", "net_income", "total_assets", "cfo"} & set(m))


def _statement_metrics(g: dict) -> Optional[dict]:
    texts = {p["n"]: t for p, t in zip(g["pages"], g["page_text"])}
    every = g.get("all_text") or []
    before = {p["n"]: every[p["n"] - 2][-3000:] for p in g["pages"] if 1 < p["n"] <= len(every) + 1}
    x = statements.extract(g["facts"], texts, before, set(g.get("ocr") or ()), every)
    if not _enough(x["metrics"]):
        return None
    statements.note_lines(x, every, " ".join(texts.values()))    # interest expense, share-based pay only in a note
    statements.consistent(x["metrics"])                 # figures the statements' arithmetic contradicts: not read
    if not _enough(x["metrics"]):
        return None
    return x


def _statement_view(g: dict, facts: dict, x: dict) -> dict:
    """Financial statements without XBRL tags: same card, checks, findings and charts as iXBRL."""
    m, cur = x["metrics"], x["currency"]
    d = F.derive(m)
    per = x.get("periods") or {}
    flow = per.get("flow") or ([str(y) for y in x["years"]] if x.get("years") else [t("Periodo corrente", "Current period"), t("Periodo precedente", "Prior period")])
    stock = per.get("stock") or flow
    rows: dict = {}
    page_kind: dict = {}
    for key, mm in m.items():
        is_stock = mm["kind"] == "stock"
        labels = stock if is_stock else flow
        for i, which in enumerate(("cur", "prev")):
            o = mm.get(which)
            if o and o.get("id") is not None and o["id"] in facts:
                facts[o["id"]].update(label=F.label(key), key=True, metric=key, role=which, period=labels[i] if i < len(labels) else "",
                                      value_fmt=F.fmt_value(key, o["value"], cur))
        cid = mm["cur"].get("id")
        pid = mm["prev"].get("id") if mm.get("prev") else None
        if cid is not None or pid is not None:
            p = facts[cid]["page"] if cid is not None else mm["cur"]["page"]
            rows.setdefault(p, []).append({"label": F.label(key), "cells": [cid, pid]})
            page_kind.setdefault(p, []).append(is_stock)
    finds = F.findings(m, d, cur, period=flow[0], vs=flow[1] if len(flow) > 1 else "")
    cols = {}
    for p in g["pages"]:
        ks = page_kind.get(p["n"], [])
        cols[p["n"]] = list(stock if ks and sum(ks) > len(ks) / 2 else flow)
    fin = _fin_data(m, d, cur, list(flow))
    fin["series"] = x.get("series") or {}
    fin["periods"] = {"flow": list(flow), "stock": list(stock)}
    return {"currency": cur, "cols": cols,
            "rows": {p["n"]: rows.get(p["n"], []) for p in g["pages"]},
            "findings": finds[:6], "card_findings": finds[:3],
            "card": F.card(m, d, cur, vs=flow[1] if len(flow) > 1 else ""), "checks": F.checks(m), "fin": fin}


def _short(label: str, n: int = 38) -> str:
    if len(label) <= n:
        return label
    return label[:n].rsplit(" ", 1)[0] + "…"


def is_ixbrl(data: bytes) -> bool:
    head = data[:400_000]
    return b"ix:nonFraction" in head or b"ix:nonfraction" in head or b"inlineXBRL" in head


# ---------------------------------------------------------------- entry points

def run(req: dict, user: str, progress: Progress) -> dict:
    """req: {"kind": "sec"|"url"|"upload"|"upload_ref", "lang": code, ...}; user: the account asking."""
    lang = req.get("lang") if req.get("lang") in LANGS else "en"
    if req["kind"] == "upload":
        # the file is kept (by its hash) so the report can be read again in another language
        sha = hashlib.sha256(req["data"]).hexdigest()
        up = DOCS / "uploads" / f"{sha}.bin"
        up.parent.mkdir(parents=True, exist_ok=True)
        up.write_bytes(req["data"])
        req = {k: v for k, v in req.items() if k != "data"} | {"kind": "upload_ref", "sha": sha}
    data = None
    if req["kind"] == "upload_ref":
        up = DOCS / "uploads" / f"{req.get('sha', '')}.bin"
        if not re.fullmatch(r"[0-9a-f]{64}", req.get("sha", "")) or not up.exists():
            raise sources.SourceError(ui("Il file caricato non è più disponibile: caricalo di nuovo.", "The uploaded file is no longer available: upload it again."))
        data = up.read_bytes()
        up.touch()
    with using(lang):
        a = _run(req, data, lang, user, progress)
    ref = {k: v for k, v in req.items() if k in ("kind", "query", "url", "form", "sha")}
    if a.get("req") != ref or a.get("lang") != lang:
        a.update(req=ref, lang=lang)
        _write(a)
    return a


def relang(aid: str, lang: str, user: str, progress: Progress) -> dict:
    a = load(aid)
    if not a or not a.get("req") or (a.get("private") and a.get("owner") != owner_tag(user)):
        raise sources.SourceError(ui("Analisi non trovata: rifai la ricerca.", "Analysis not found: search again."))
    return run({**a["req"], "lang": lang}, user, progress)


def _ctx_file(aid: str, user: str) -> Path:
    return DOCS / aid / "ctx" / f"{owner_tag(user)}.json"


def load_context(aid: str, user: str) -> Optional[dict]:
    if not ID.fullmatch(aid or "") or not user:
        return None
    try:
        return json.loads(_ctx_file(aid, user).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def add_context(aid: str, user: str, notes: str, web: bool, progress: Progress) -> dict:
    """The AI puts an analysis in context for one user (their notes, the latest news). Kept for that user only."""
    web = web and reader.ai.can_search()                 # news only from an AI that returns the addresses it found
    a = load(aid)
    if not a:
        raise sources.SourceError(ui("Analisi non trovata: rifai la ricerca.", "Analysis not found: search again."))
    try:
        mat = json.loads((DOCS / aid / "material.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        mat = {"texts": [], "labels": a.get("page_labels") or {}, "figures": _key_figures(a)}
    texts = mat.get("texts") or []
    must = sorted({p for f in mat.get("figures", {}).values() for p in f.get("pages", []) if isinstance(p, int)})
    sel = reader.choose_pages(texts, must=[p - 1 for p in must][:8]) if texts else []
    progress(ui("L'AI mette le cifre nel contesto e cerca le notizie recenti (può richiedere qualche minuto)",
                "The AI is putting the figures in context and looking for recent news (this can take a few minutes)")
             if web else ui("L'AI mette le cifre nel contesto (può richiedere un minuto)",
                            "The AI is putting the figures in context (this can take a minute)"), 0.3)
    labels = {int(k): v for k, v in (mat.get("labels") or {}).items() if v}
    with using(a.get("lang") if a.get("lang") in LANGS else "en"):
        try:
            res = reader.contextualize(f"{a['title']} — {a['subtitle']}", {i + 1: texts[i] for i in sel}, len(texts),
                                             mat.get("figures") or {}, [f.get("text", "") for f in a.get("findings", [])], notes, web,
                                             {n: labels[n] for n in labels if n - 1 in sel})
        except reader.ai.AIError as e:
            raise sources.SourceError(str(e))
    if not res or not (res["summary"] or res["sections"]):
        raise sources.SourceError(ui("L'AI non ha dato una risposta utilizzabile.", "The AI gave no usable answer."))
    f = _ctx_file(aid, user)
    f.parent.mkdir(parents=True, exist_ok=True)
    res["by"] = reader.ai.provider_name()
    f.write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    return res


def _fresh(aid: str) -> Optional[dict]:
    a = load(aid)
    return a if a and a.get("version") == PIPELINE_VERSION else None


def _run(req: dict, data: Optional[bytes], lang: str, user: str, progress: Progress) -> dict:
    kind = req["kind"]
    if kind == "sec":
        progress(ui("Cerco il bilancio su SEC EDGAR", "Looking for the filing on SEC EDGAR"), 0.08)
        f = sources.sec_latest(req["query"], req.get("form")) if not req.get("url") else {"url": req["url"], "form": req.get("form", "")}
        req.update(url=f["url"], form=f.get("form", ""))         # kept in the analysis: a new language reads the same filing
        if f.get("form") == "8-K":
            f["url"] = sources.sec_release(f["url"])          # the results release (exhibit 99.1), not the cover page
        aid = _id("sec", f["url"], lang)
        if hit := _fresh(aid):
            return hit
        progress(ui("Scarico il {f} da sec.gov", "Downloading the {f} from sec.gov", f=f.get("form") or ui("documento", "document")), 0.18)
        data = sources.fetch(f["url"], ttl=None)
        meta = {"id": aid, "url": f["url"], "form": f.get("form", ""), "company": f.get("company", ""), "source_label": "SEC EDGAR"}
        if is_ixbrl(data):
            a = from_ixbrl(data, f["url"], meta, progress)
        else:      # registration statements (S-1, F-1, 424B prospectuses) are often not tagged
            a = from_generic(data, f.get("company") or f["url"].rsplit("/", 1)[-1], f["url"], meta, progress)
        return _stamp(a, private=False, user=user)
    if kind == "url":
        url = str(req["url"]).strip()
        aid = _private_id("url", user, url, lang)
        if hit := _fresh(aid):
            return hit
        progress(ui("Scarico il documento", "Downloading the document"), 0.15)
        data = sources.fetch(url, ttl=DAY, public=True)
        meta = {"id": aid, "url": url, "source_label": re.sub(r"^https?://([^/:]+).*$", r"\1", url)}
        a = from_ixbrl(data, url, meta, progress, trusted=False) if is_ixbrl(data) else \
            from_generic(data, url.rsplit("/", 1)[-1] or url, url, meta, progress, trusted=False)
        return _stamp(a, private=True, user=user)
    if kind == "upload_ref":
        aid = _private_id("upload", user, req["sha"], lang)
        if hit := _fresh(aid):
            return hit
        meta = {"id": aid, "url": "", "source_label": t("file caricato", "uploaded file")}
        name = t("Documento caricato", "Uploaded document")
        a = from_ixbrl(data, None, meta, progress, trusted=False) if is_ixbrl(data) else \
            from_generic(data, name, None, meta, progress, trusted=False)
        return _stamp(a, private=True, user=user)
    raise sources.SourceError(ui("Tipo di richiesta sconosciuto.", "Unknown request type."))



def _stamp(a: dict, private: bool, user: str) -> dict:
    a.update(version=PIPELINE_VERSION, private=private)
    if private:
        a["owner"] = owner_tag(user)
    _write(a)
    return a


def sweep() -> None:
    """Deletes private analyses, uploaded files and questions to the AI not opened for KEEP_PRIVATE_DAYS, and
    contexts as old."""
    limit = time.time() - config.KEEP_PRIVATE_DAYS * DAY
    if not DOCS.exists():
        return
    for d in DOCS.iterdir():
        try:
            if d.name in NOT_ANALYSES:
                for f in d.iterdir():                                   # files and any half-written .tmp
                    if f.stat().st_mtime < limit:
                        f.unlink()
                continue
            a = load(d.name)
            last = (d / "analysis.json").stat().st_mtime if a else d.stat().st_mtime
            if last < limit and (a is None or a.get("private")):        # a reading in progress is newer than that
                shutil.rmtree(d, ignore_errors=True)
                continue
            for f in (d / "ctx").glob("*.json"):
                if f.stat().st_mtime < limit:
                    f.unlink()
        except OSError:
            pass


# ---------------------------------------------------------------- the library

NOT_ANALYSES = ("uploads", "asks")          # folders of DOCS that hold files, not analyses


def library(user: str) -> list[dict]:
    """The documents read on this computer, newest first: the public ones (SEC filings) and this user's own."""
    out = []
    if not DOCS.exists():
        return out
    me = owner_tag(user)
    for d in DOCS.iterdir():
        if d.name in NOT_ANALYSES or not ID.fullmatch(d.name):
            continue
        a = load(d.name)
        if not a or (a.get("private") and a.get("owner") != me):
            continue
        try:
            read = (d / "analysis.json").stat().st_mtime
        except OSError:
            continue
        out.append({"id": a["id"], "title": a.get("title") or "", "subtitle": a.get("subtitle") or "", "kind": a.get("kind") or "",
                    "lang": a.get("lang") or "", "private": bool(a.get("private")), "read": read,
                    "comparable": bool((a.get("fin") or {}).get("metrics"))})
    out.sort(key=lambda i: -i["read"])
    for i in out:
        i["read"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(i["read"]))
    return out


def remove(aid: str, user: str) -> bool:
    """Deletes a document from this computer (a SEC filing can be read again); a private one only for its owner."""
    a = load(aid)
    if not a or (a.get("private") and a.get("owner") != owner_tag(user)):
        return False
    shutil.rmtree(DOCS / aid, ignore_errors=True)
    return True


def touch(aid: str) -> None:
    """A private analysis opened: its KEEP_PRIVATE_DAYS start again."""
    try:
        os.utime(DOCS / aid / "analysis.json")
    except OSError:
        pass
