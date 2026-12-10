"""filing.io web server.

Serves the page and the API the page (and later the iOS app) calls. Documents are read by rules; the AI only adds
context on request. Everything that costs something (a reading, an AI context, a download) needs an account; readings
and AI contexts count against its daily quota (usage.py). An analysis opens by its link without one.

Run: uvicorn server:app --host 0.0.0.0 --port 8000 --proxy-headers   (behind Caddy, see DEPLOY.md)
"""
from __future__ import annotations

import contextvars
import hashlib
import html
import json
import logging
import re
import threading
import time
import unicodedata
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional
from urllib.parse import quote

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

import auth
import usage
from analyst import ai, config, pdfreport, pipeline, pptx_report, sources, themes, xlsx_export
from analyst.i18n import LANGS, NATIVE, accept_lang, set_ui, ui, ui_lang, using_ui

log = logging.getLogger("filingio")
ROOT = Path(__file__).resolve().parent
WEB = ROOT / "web"
UI_COOKIE = "ui_lang"
LOCAL_HOSTS = ("localhost", "127.0.0.1", "[::1]", "testserver")    # FILINGIO_HOSTS unset: local development
MAX_JSON = 64_000

@asynccontextmanager
async def lifespan(_app):
    pipeline._secret()                      # made (or checked) before the first request, not by two at once
    threading.Thread(target=_sweep_daily, daemon=True, name="sweep").start()
    yield


app = FastAPI(title="filing.io", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
app.mount("/static", StaticFiles(directory=WEB), name="static")
pool = ThreadPoolExecutor(max_workers=config.WORKERS)
jobs: dict[str, dict] = {}
jobs_lock = threading.Lock()
JOB_TTL = 3600
FREE_FAILURE_S = 30         # a job that fails sooner gives its quota back; a longer one used real work (OCR, downloads)


# ---------------------------------------------------------------- every request

def _csp() -> str:
    supabase = config.SUPABASE_URL
    return ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
            f"font-src 'self'; connect-src 'self'{' ' + supabase if supabase else ''}; frame-src 'self'; "
            "frame-ancestors 'self'; base-uri 'none'; form-action 'self'; object-src 'none'")


@app.middleware("http")
async def guard(request: Request, call_next):
    # only the site's own host names (a DNS name pointed at the server by someone else is refused)
    host = (request.headers.get("host") or "").rsplit(":", 1)[0].lower()
    if host not in (config.HOSTS or LOCAL_HOSTS) and request.url.path != "/healthz":
        return Response("unknown host", status_code=421)
    # bodies are small JSON, or one upload: the size is checked before anything reads them
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        limit = config.MAX_UPLOAD + 100_000 if request.url.path == "/api/upload" else MAX_JSON
        size = request.headers.get("content-length")
        if size is None or not size.isdigit() or int(size) > limit:
            return JSONResponse({"detail": ui("Richiesta troppo grande.", "Request too large.")}, status_code=413)
    chosen = request.cookies.get(UI_COOKIE, "")
    set_ui(chosen if chosen in LANGS else accept_lang(request.headers.get("accept-language", "")))
    resp = await call_next(request)
    h = resp.headers
    h.setdefault("X-Content-Type-Options", "nosniff")
    h.setdefault("Referrer-Policy", "same-origin")
    h.setdefault("X-Frame-Options", "SAMEORIGIN")
    h.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    h.setdefault("Content-Security-Policy", _csp())
    if request.url.path.startswith("/api/"):
        h.setdefault("Cache-Control", "no-store")
    return resp


def client_ip(request: Request) -> str:
    # behind Caddy, uvicorn --proxy-headers puts the visitor's address here
    return request.client.host if request.client else "?"


def limit(request: Request, name: str, per_hour: int) -> None:
    if not usage.limiter.hit(name, client_ip(request), per_hour):
        raise HTTPException(429, ui("Troppe richieste: riprova più tardi.", "Too many requests: try again later."))


def current_user(request: Request) -> Optional[auth.User]:
    return auth.from_header(request.headers.get("authorization", ""))


def need_user(request: Request) -> auth.User:
    user = current_user(request)
    if not user:
        raise HTTPException(401, ui("Accedi per continuare.", "Sign in to continue."))
    return user


async def json_body(request: Request) -> dict:
    if not request.headers.get("content-type", "").startswith("application/json"):
        raise HTTPException(415, ui("JSON richiesto", "JSON required"))
    try:
        body = await request.json()
    except ValueError:
        raise HTTPException(400, ui("JSON non valido", "invalid JSON"))
    if not isinstance(body, dict):
        raise HTTPException(400, ui("richiesta non valida", "invalid request"))
    return body


def _bad() -> HTTPException:
    return HTTPException(400, ui("richiesta non valida", "invalid request"))


# ---------------------------------------------------------------- the page

def _version() -> str:
    return str(int(max(p.stat().st_mtime for p in WEB.glob("*.*"))))


def _page(title: str = "", description: str = "", noindex: bool = False) -> HTMLResponse:
    page = (WEB / "index.html").read_text(encoding="utf-8")
    page = (page.replace("__V__", _version()).replace("__UI__", ui_lang())
            .replace("__SUPABASE_URL__", html.escape(config.SUPABASE_URL))
            .replace("__SUPABASE_KEY__", html.escape(config.SUPABASE_ANON_KEY))
            .replace("__TITLE__", html.escape(title or "filing.io — SEC filings, read and cited"))
            .replace("__DESCRIPTION__", html.escape(description or "Reads a US company's filings figure by figure, and cites the page of every one."))
            .replace("__ROBOTS__", "noindex" if noindex else "index,follow"))
    return HTMLResponse(page, headers={"Cache-Control": "no-store"})


@app.get("/", response_class=HTMLResponse)
def index():
    return _page()


@app.get("/a/{aid}", response_class=HTMLResponse)
def analysis_page(aid: str):
    """An analysis by its address: the same page, with the title of the analysis (shared links, search engines)."""
    a = pipeline.load(aid)
    if not a:
        return _page(noindex=True)
    return _page(f"{a.get('title', '')} — filing.io", a.get("subtitle", ""), noindex=bool(a.get("private")))


@app.get("/healthz")
def healthz():
    return {"ok": True}


@app.get("/api/status")
def status(request: Request):
    user = current_user(request)
    out = {"ai": ai.available() and usage.ai_open(), "langs": [{"code": c, "name": NATIVE[c]} for c in LANGS],
           "accounts": auth.enabled(), "user": None}
    if user:
        out["user"] = {"email": user.email, "plan": user.plan, "admin": user.admin, **usage.status(user)}
    return out


# ---------------------------------------------------------------- search

@app.get("/api/search")
def search(request: Request, q: str, user: auth.User = Depends(need_user)):
    limit(request, "search", config.SEARCHES_PER_HOUR)
    q = q.strip()[:80]
    if not q:
        return {"sec": []}
    try:
        return {"sec": sources.sec_search(q)}
    except sources.SourceError as e:
        raise HTTPException(502, str(e))


@app.get("/api/documents")
def documents(request: Request, query: str, user: auth.User = Depends(need_user)):
    """The filings of a company to choose from (annual, quarterly, results, prospectuses)."""
    limit(request, "search", config.SEARCHES_PER_HOUR)
    if not query.strip():
        raise _bad()
    try:
        return sources.sec_documents(query.strip()[:80])
    except sources.SourceError as e:
        raise HTTPException(502, str(e))


def _sec_url(url: str) -> str:
    if not sources.SEC_DOC_URL.match(url):
        raise HTTPException(400, ui("indirizzo del documento non valido", "invalid document address"))
    return url


@app.get("/api/original")
def original(request: Request, query: str = "", url: str = "", form: str = "", user: auth.User = Depends(need_user)):
    """The original filing behind a search result, as published on SEC EDGAR."""
    limit(request, "download", config.DOWNLOADS_PER_HOUR)
    query = query.strip()[:80]
    try:
        f = {"url": _sec_url(url), "form": form[:12]} if url else sources.sec_latest(query)
        if f.get("form") == "8-K":
            f["url"] = sources.sec_release(f["url"])
        data = sources.fetch(f["url"], ttl=None)
    except sources.SourceError as e:
        raise HTTPException(502, str(e))
    last = f["url"].rsplit("/", 1)[-1]
    ext = last.rsplit(".", 1)[-1].lower() if "." in last else "htm"
    name = f"{query}-{last}" if url else f"{f.get('ticker') or query}-{f.get('form', 'filing')}-{f.get('period') or f.get('filed', '')}.{ext}"
    media = "text/html" if ext in ("htm", "html") else "application/octet-stream"
    return Response(data, media_type=media, headers={"Content-Disposition": attachment(name, "document"),
                                                     "Content-Security-Policy": "sandbox; default-src 'none'"})


# ---------------------------------------------------------------- jobs

def _start(user: auth.User, req: dict, quota: str, day: str) -> str:
    """Starts (or joins) a job for the user. The quota was already counted on `day`; it is given back if the job fails
    without having cost anything (an AI call already billed stays counted, and its cost is added to the day's spend)."""
    key = hashlib.sha256(json.dumps(req | {"u": user.id}, sort_keys=True).encode()).hexdigest()
    now = time.time()
    with jobs_lock:
        for old in [k for k, j in jobs.items() if j["status"] != "running" and now - j["t"] > JOB_TTL]:
            del jobs[old]
        same = next((j for j in jobs.values() if j["key"] == key and j["status"] == "running"), None)
        running = [j for j in jobs.values() if j["status"] == "running"]
        if same is None and (sum(j["user"] == user.id for j in running) >= config.MAX_JOBS_PER_USER and not user.admin):
            usage.give_back(user, quota, day)
            raise HTTPException(429, ui("Hai già due letture in corso: aspetta che finiscano.", "You already have two readings running: wait for them to finish."))
        if same is None and len(running) >= config.MAX_QUEUED_JOBS:
            usage.give_back(user, quota, day)
            raise HTTPException(503, ui("Il servizio è occupato: riprova tra un minuto.", "The service is busy: try again in a minute."))
        if same is not None:
            usage.give_back(user, quota, day)                    # the same request already running: not counted twice
            return same["id"]
        jid = uuid.uuid4().hex
        job = {"id": jid, "key": key, "user": user.id, "status": "running", "step": ui("In coda", "Queued"), "progress": 0.02,
               "error": None, "analysis_id": None, "t": now}
        jobs[jid] = job
    lang_ui = ui_lang()

    def progress(step: str, p: float):
        job["step"], job["progress"] = step, p

    def work():
        started = time.monotonic()
        try:
            if req["kind"] == "relang":
                a = pipeline.relang(req["id"], req["lang"], user.id, progress)
            elif req["kind"] == "context":
                _, cost = pipeline.add_context(req["id"], user.id, req["notes"], req["web"], progress)
                usage.add_cost(user, cost)
                a = {"id": req["id"]}
            else:
                a = pipeline.run(req, user.id, progress)
            job.update(status="done", progress=1.0, step=ui("Pronto", "Ready"), analysis_id=a["id"])
        except sources.SourceError as e:
            job.update(status="error", error=str(e))
            if e.cost:
                usage.add_cost(user, e.cost)
            elif time.monotonic() - started < FREE_FAILURE_S:
                usage.give_back(user, quota, day)
        except Exception:
            log.exception("job %s failed", req.get("kind"))         # the details stay in the server log
            job.update(status="error", error=ui("Errore imprevisto: riprova più tardi.", "Unexpected error: try again later."))
            if time.monotonic() - started < FREE_FAILURE_S:
                usage.give_back(user, quota, day)

    def run():
        with using_ui(lang_ui):
            work()
    pool.submit(contextvars.copy_context().run, run)
    return jid


def _take(request: Request, user: auth.User, kind: str) -> str:
    """Counts one request against the user's daily quota (and the per-IP limit): the day it was counted on."""
    if not user.admin:
        limit(request, kind, config.AI_PER_HOUR if kind == "ai" else config.READINGS_PER_HOUR)
    day = usage.take(user, kind)
    if day is None:
        if kind == "ai" and not usage.ai_open():
            raise HTTPException(429, ui("Il contesto AI non è disponibile oggi: riprova domani.", "The AI context is not available today: try again tomorrow."))
        raise HTTPException(429, ui("Hai usato le richieste di oggi: tornano a mezzanotte (UTC).",
                                    "You have used today's requests: they come back at midnight (UTC)."))
    return day


def _lang(v) -> str:
    return v if v in LANGS else "en"


@app.post("/api/analyze")
async def analyze(request: Request, user: auth.User = Depends(need_user)):
    body = await json_body(request)
    kind = body.get("kind")
    if kind == "sec":
        query, url = str(body.get("query") or "").strip()[:80], str(body.get("url") or "")
        if not query and not url:
            raise _bad()
        req = {"kind": "sec", "query": query, "form": str(body.get("form") or "")[:12], "lang": _lang(body.get("lang"))}
        if url:
            req["url"] = _sec_url(url)
    elif kind == "url":
        url = str(body.get("url") or "").strip()
        if not re.match(r"^https?://", url) or len(url) > 2000:
            raise HTTPException(400, ui("Indirizzo non valido: deve iniziare con http:// o https://", "Invalid address: it must start with http:// or https://"))
        req = {"kind": "url", "url": url, "lang": _lang(body.get("lang"))}
    else:
        raise _bad()
    day = _take(request, user, "readings")
    return {"job": _start(user, req, "readings", day)}


@app.post("/api/upload")
async def upload(request: Request, user: auth.User = Depends(need_user)):
    """One PDF or HTML file. The account and the quota are checked before the body is read."""
    day = _take(request, user, "readings")
    try:
        form = await request.form(max_files=1, max_fields=2)
        f = form.get("file")
        data = await f.read(config.MAX_UPLOAD + 1) if hasattr(f, "read") else b""
        lang = _lang(form.get("lang"))
        await form.close()
    except Exception:
        usage.give_back(user, "readings", day)
        raise _bad()
    if not data or len(data) > config.MAX_UPLOAD:
        usage.give_back(user, "readings", day)
        raise HTTPException(413, ui("File troppo grande (max 50 MB)", "File too large (max 50 MB)") if data else ui("File vuoto", "Empty file"))
    if not (data[:5] == b"%PDF-" or b"<" in data[:2048]):
        usage.give_back(user, "readings", day)
        raise HTTPException(415, ui("Carica un PDF o un file HTML.", "Upload a PDF or an HTML file."))
    sha = hashlib.sha256(data).hexdigest()
    await run_in_threadpool(_keep_upload, sha, data)
    return {"job": _start(user, {"kind": "upload_ref", "sha": sha, "lang": lang}, "readings", day)}


def _keep_upload(sha: str, data: bytes) -> None:
    """Writes the file once, whole: to a temporary name, then renamed (a reader never sees half a file)."""
    up = pipeline.DOCS / "uploads" / f"{sha}.bin"
    if up.exists():
        up.touch()
        return
    up.parent.mkdir(parents=True, exist_ok=True)
    tmp = up.with_suffix(f".{uuid.uuid4().hex}.tmp")
    tmp.write_bytes(data)
    tmp.replace(up)


@app.post("/api/relang")
async def relang(request: Request, user: auth.User = Depends(need_user)):
    body = await json_body(request)
    aid, lang = str(body.get("id", "")), body.get("lang")
    if lang not in LANGS or not pipeline.load(aid):
        raise _bad()
    day = _take(request, user, "readings")
    return {"job": _start(user, {"kind": "relang", "id": aid, "lang": lang}, "readings", day)}


@app.post("/api/context")
async def context(request: Request, user: auth.User = Depends(need_user)):
    """The AI puts an analysis in context for this user: their notes, and the latest news from the web."""
    body = await json_body(request)
    aid = str(body.get("id", ""))
    if not pipeline.load(aid):
        raise _bad()
    if not ai.available():
        raise HTTPException(503, ui("Il contesto AI non è disponibile.", "The AI context is not available."))
    notes = str(body.get("notes") or "").strip()[:4000]
    day = _take(request, user, "ai")
    return {"job": _start(user, {"kind": "context", "id": aid, "notes": notes, "web": body.get("web") is not False}, "ai", day)}


@app.get("/api/job/{jid}")
def job(jid: str, user: auth.User = Depends(need_user)):
    j = jobs.get(jid)
    if not j or j["user"] != user.id:
        raise HTTPException(404, ui("job sconosciuto", "unknown job"))
    return {k: j[k] for k in ("id", "status", "step", "progress", "error", "analysis_id")}


# ---------------------------------------------------------------- analyses (open by their link)

def _analysis(aid: str) -> dict:
    a = pipeline.load(aid)
    if not a:
        raise HTTPException(404, ui("analisi non trovata", "analysis not found"))
    if a.get("private"):
        pipeline.touch(aid)
    return a


@app.get("/api/doc/{aid}")
def doc(aid: str):
    return pipeline.public(_analysis(aid))


@app.get("/api/doc/{aid}/context")
def doc_context(aid: str, user: auth.User = Depends(need_user)):
    ctx = pipeline.load_context(aid, user.id)
    if ctx is None:
        raise HTTPException(404, ui("nessun contesto AI", "no AI context"))
    return ctx


# the document's own pages: no script, no form, no link out, no plugin; same origin only so the page can draw on it
VIEW_CSP = ("sandbox allow-same-origin; default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'; "
            "font-src data: 'self'; frame-ancestors 'self'; base-uri 'none'; form-action 'none'")


@app.get("/api/doc/{aid}/view", response_class=HTMLResponse)
def view(aid: str):
    _analysis(aid)
    p = pipeline.DOCS / aid / "view.html"
    if not p.exists():
        raise HTTPException(404)
    return FileResponse(p, media_type="text/html",
                        headers={"Content-Security-Policy": VIEW_CSP, "Cache-Control": "no-store"})


@app.get("/api/doc/{aid}/img/{name}")
def doc_img(aid: str, name: str):
    if not pipeline.ID.fullmatch(aid) or not re.fullmatch(r"p\d{1,4}\.(png|jpg)", name):
        raise HTTPException(404)
    p = pipeline.DOCS / aid / "img" / name
    if not p.exists():
        raise HTTPException(404)
    return FileResponse(p, media_type="image/jpeg" if name.endswith(".jpg") else "image/png",
                        headers={"Cache-Control": "private, max-age=3600"})


def attachment(name: str, fallback: str) -> str:
    """Content-Disposition of a download: an ASCII filename="…" and the real name in filename* (RFC 6266 / 5987)."""
    name = re.sub(r"[^\w.^=-]+", "-", name).strip("-.") or fallback

    def ascii_only(s: str) -> str:
        s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
        return re.sub(r"-{2,}", "-", re.sub(r"[^\w.^=-]+", "-", s)).strip("-.")
    stem, _, ext = name.rpartition(".") if "." in name else (name, "", "")
    plain = (ascii_only(stem) or fallback) + ("." + ascii_only(ext) if ascii_only(ext) else "")
    return f"attachment; filename=\"{plain}\"; filename*=UTF-8''{quote(name, safe='')}"


EXPORTS = {
    "report.pdf": ("application/pdf", "report"),
    "report.pptx": ("application/vnd.openxmlformats-officedocument.presentationml.presentation", "slides"),
    "data.xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "data"),
}


@app.get("/api/doc/{aid}/{what}")
def export(request: Request, aid: str, what: str, theme: str = themes.DEFAULT, user: auth.User = Depends(need_user)):
    """The report as PDF or PowerPoint, or the figures as Excel; with this user's AI context when they have one."""
    if what not in EXPORTS:
        raise HTTPException(404, ui("formato non disponibile", "format not available"))
    limit(request, "download", config.DOWNLOADS_PER_HOUR)
    a = _analysis(aid)
    ctx = pipeline.load_context(aid, user.id)
    a = {**a, "reading": ctx, "ai": bool(ctx), "ai_provider": "AI"}
    name = re.sub(r"[^\w-]+", "-", a.get("title") or "report").strip("-").lower()[:80] or "report"
    theme = theme if theme in themes.THEMES else themes.DEFAULT
    media, suffix = EXPORTS[what]
    data = pdfreport.build(a, theme) if what == "report.pdf" else pptx_report.build(a, theme) if what == "report.pptx" else xlsx_export.build(a)
    ext = what.rsplit(".", 1)[1]
    return Response(data, media_type=media,
                    headers={"Content-Disposition": attachment(f'{name}-{suffix}-{a.get("lang", "en")}.{ext}', suffix)})


IMG_TYPES = {b"\x89PNG": "image/png", b"\xff\xd8\xff": "image/jpeg", b"GIF8": "image/gif"}
ASSET_URL = re.compile(r"^https://www\.sec\.gov/Archives/edgar/data/\d+/\d{18}/[\w.-]+\.(?:jpe?g|png|gif)$", re.I)


@app.get("/api/asset")
def asset(request: Request, u: str):
    """Images printed in SEC filings (logos, charts), only from the SEC archive, only as PNG, JPEG or GIF."""
    if not ASSET_URL.match(u):
        raise HTTPException(403)
    limit(request, "asset", config.ASSETS_PER_HOUR)
    try:
        data = sources.fetch(u, ttl=None)
    except sources.SourceError:
        raise HTTPException(404)
    mt = next((t for sig, t in IMG_TYPES.items() if data.startswith(sig)), None)
    if mt is None:
        raise HTTPException(415)
    return Response(data, media_type=mt, headers={"Cache-Control": "public, max-age=86400"})


# ---------------------------------------------------------------- housekeeping

def _sweep_daily():
    while True:
        try:
            pipeline.sweep()
            sources.sweep()
        except Exception:
            log.exception("sweep failed")
        time.sleep(86400)




if __name__ == "__main__":          # local development: python server.py
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)
