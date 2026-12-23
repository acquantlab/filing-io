"""filing.io: the local server the page talks to. It runs on the user's own computer and answers only there.

Documents are read by rules; the AI the user brings (ai.py) only adds context on request. The server answers only
the names of this computer (127.0.0.1, localhost), so another site cannot reach it through its own name (DNS
rebinding), and the API refuses requests sent by a page of another site (cross-site request forgery). The API also
asks for a token made at every start (TOKEN): the browser gets it from the launcher, so another user of the same
computer, who can reach 127.0.0.1 too, cannot use the app or the user's AI. The settings can be changed from the
page, but no key is ever sent back to it.

Start it with launch.py (or the app icon the installer makes). For development: python server.py
"""
from __future__ import annotations

import contextvars
import hashlib
import hmac
import html
import json
import logging
import re
import secrets
import threading
import time
import unicodedata
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

import updater
from analyst import ai, ask, compare, compare_export, config, pdfreport, pipeline, pptx_report, settings, sources, themes, xlsx_export
from analyst.i18n import LANGS, NATIVE, accept_lang, set_ui, ui, ui_lang, using, using_ui

log = logging.getLogger("filingio")
ROOT = Path(__file__).resolve().parent
WEB = ROOT / "web"
UI_COOKIE = "ui_lang"
TOKEN_COOKIE = "filingio"
TOKEN = secrets.token_urlsafe(32)  # launch.py puts its own here, and in ~/.filing-io/token for the installer
MAX_JSON = 64_000
USER = "local"                     # one user: the owner of the computer
QUIT = threading.Event()           # set through /api/quit (the installer, Update now); launch.py then stops the server
RESTART = threading.Event()        # set by Update now: launch.py installs the new version as it quits, then reopens
last_seen = time.monotonic()       # the last request of a page (each asks every minute while it is open)
# the pages open now, each with an id of its own: launch.py quits a few seconds after the last one is closed
PAGE_ID = re.compile(r"[0-9a-f]{16,64}")
# a page not heard from for this long is gone (a browser that crashed says nothing); as long as the old idle rule,
# because a browser may put a background tab to sleep for minutes while it is still open
PAGE_TTL = config.IDLE_MINUTES * 60
CLOSE_GRACE = 10                   # seconds the last page closed is waited for: a reload comes back within them
_pages: dict[str, float] = {}
_closed_at: float | None = None    # when the last page said it was closed
_presence = threading.Lock()


@asynccontextmanager
async def lifespan(_app):
    pipeline._secret()                      # made (or checked) before the first request, not by two at once
    threading.Thread(target=_sweep_daily, daemon=True, name="sweep").start()
    yield


app = FastAPI(title="filing.io", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
# the page's files, with the version in the path (_version): what app.js imports is then fetched anew after an update too,
# where the browser would otherwise go on with the copy it kept
app.mount("/static/v{version:int}", StaticFiles(directory=WEB), name="static-version")
app.mount("/static", StaticFiles(directory=WEB), name="static")
pool = ThreadPoolExecutor(max_workers=config.WORKERS)
jobs: dict[str, dict] = {}
jobs_lock = threading.Lock()
JOB_TTL = 3600


# ---------------------------------------------------------------- every request

CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
       "font-src 'self'; connect-src 'self'; frame-src 'self'; frame-ancestors 'self'; base-uri 'none'; "
       "form-action 'self'; object-src 'none'")


def _from_this_page(request: Request) -> bool:
    """False for a request a page of another site made the browser send (another site, or another port of this
    computer). Browsers say where a request comes from (Sec-Fetch-Site; Origin on every POST); programs that are not
    browsers send neither, and run on this computer anyway."""
    site = request.headers.get("sec-fetch-site")
    if site is not None and site not in ("same-origin", "none"):
        return False
    origin = request.headers.get("origin")
    if origin is not None and origin.lower() != f"http://{request.headers.get('host', '')}".lower():
        return False
    return True


def _has_token(request: Request) -> bool:
    """The page carries the token in a cookie the launcher's link set; a program on this computer (the installer)
    reads it from ~/.filing-io/token, which only the user can read, and sends it in a header."""
    given = request.cookies.get(TOKEN_COOKIE) or request.headers.get("x-filing-token") or ""
    return hmac.compare_digest(given.encode(), TOKEN.encode())


@app.middleware("http")
async def guard(request: Request, call_next):
    global last_seen
    # only this computer's own names (a DNS name pointed at 127.0.0.1 by another site is refused)
    host = (request.headers.get("host") or "").rsplit(":", 1)[0].lower()
    if host not in config.HOSTS:
        return Response("unknown host", status_code=421)
    path = request.url.path
    if path.startswith("/api/") and not _from_this_page(request):
        return JSONResponse({"detail": "cross-site request refused"}, status_code=403)
    if path.startswith("/api/") and not _has_token(request):
        return JSONResponse({"detail": ui("Riapri filing.io dalla sua icona.", "Open filing.io again from its icon.")},
                            status_code=401)
    # bodies are small JSON, or one upload: the size is checked before anything reads them
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        limit = config.MAX_UPLOAD + 100_000 if path == "/api/upload" else MAX_JSON
        size = request.headers.get("content-length")
        if size is None or not size.isdigit() or int(size) > limit:
            return JSONResponse({"detail": ui("Richiesta troppo grande.", "Request too large.")}, status_code=413)
    if path.startswith("/api/"):
        last_seen = time.monotonic()
    chosen = request.cookies.get(UI_COOKIE, "")
    set_ui(chosen if chosen in LANGS else accept_lang(request.headers.get("accept-language", "")))
    resp = await call_next(request)
    h = resp.headers
    h.setdefault("X-Content-Type-Options", "nosniff")
    h.setdefault("Referrer-Policy", "same-origin")
    h.setdefault("X-Frame-Options", "SAMEORIGIN")
    h.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    h.setdefault("Cross-Origin-Resource-Policy", "same-origin")
    h.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    h.setdefault("Content-Security-Policy", CSP)
    if path.startswith("/api/"):
        h.setdefault("Cache-Control", "no-store")
    return resp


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


def _page(title: str = "") -> HTMLResponse:
    page = (WEB / "index.html").read_text(encoding="utf-8")
    page = (page.replace("__V__", _version()).replace("__UI__", ui_lang())
            .replace("__TITLE__", html.escape(title or "filing.io — SEC filings, read and cited")))
    return HTMLResponse(page, headers={"Cache-Control": "no-store"})


@app.get("/", response_class=HTMLResponse)
def index(request: Request, t: str = ""):
    if t and hmac.compare_digest(t.encode(), TOKEN.encode()):
        # the launcher's link: the token goes into a cookie only this page sends, and out of the address bar
        resp = Response(status_code=303, headers={"Location": "/", "Cache-Control": "no-store"})
        resp.set_cookie(TOKEN_COOKIE, TOKEN, httponly=True, samesite="strict", path="/")
        return resp
    return _page()


@app.get("/a/{aid}", response_class=HTMLResponse)
def analysis_page(request: Request, aid: str):
    a = pipeline.load(aid) if _has_token(request) else None
    return _page(f"{a.get('title', '')} — filing.io" if a else "")


@app.get("/compare", response_class=HTMLResponse)
def compare_page():
    return _page(f'{ui("Confronta", "Compare")} — filing.io')


@app.get("/ask", response_class=HTMLResponse)
def ask_page():
    return _page(f'{ui("Chiedi", "Ask")} — filing.io')


@app.get("/library", response_class=HTMLResponse)
def library_page():
    return _page(f'{ui("Archivio", "Library")} — filing.io')


@app.get("/healthz")
def healthz(nonce: str = ""):
    """The launcher checks it is talking to the filing.io it started, not to a program that took the port: only that
    one knows the token, so only it can sign the launcher's nonce."""
    out = {"ok": True, "app": "filing.io"}
    if 0 < len(nonce) <= 64:
        out["proof"] = hmac.new(TOKEN.encode(), nonce.encode(), "sha256").hexdigest()
    return out


@app.get("/api/status")
def status():
    return {"ai": ai.available(), "ai_name": ai.provider_name(), "ai_web": ai.can_search(), "version": config.VERSION,
            "langs": [{"code": c, "name": NATIVE[c]} for c in LANGS]}


@app.get("/api/ping")
def ping(page: str = ""):
    """An open page says it is there, every minute; the answer tells it when a new version is ready."""
    global _closed_at
    page = page if PAGE_ID.fullmatch(page) else "legacy"     # a tab still open from before an update sends no id
    with _presence:
        if page in _pages or len(_pages) < 100:
            _pages[page] = time.monotonic()
            _closed_at = None
    return {"ok": True, "update": updater.status(config.HOME, ROOT)["ready"]}


@app.post("/api/bye")
def bye(page: str = ""):
    """A page is being closed (or reloaded: a reload pings again at once)."""
    global _closed_at
    with _presence:
        _pages.pop(page, None)
        if not _pages:
            _closed_at = time.monotonic()
    return {"ok": True}


def should_quit() -> bool:
    """For launch.py: the last page was closed CLOSE_GRACE seconds ago and none came back, or no page has said
    anything for config.IDLE_MINUTES (none was ever opened, or the browser closed without a word)."""
    now = time.monotonic()
    with _presence:
        for p, t in list(_pages.items()):
            if now - t > PAGE_TTL:
                del _pages[p]
        if _pages:
            return False
        closed = _closed_at
    if closed is not None and now - max(closed, last_seen) > CLOSE_GRACE:
        return True
    return now - last_seen > config.IDLE_MINUTES * 60


# ---------------------------------------------------------------- settings

@app.get("/api/settings")
def get_settings():
    """The AI and the SEC contact as the settings sheet shows them: never a key, only whether one is saved."""
    return {"ai": ai.status(), "sec_email": settings.load().get("sec_email", "")}


@app.post("/api/settings")
async def set_settings(request: Request):
    body = await json_body(request)
    if "provider" in body:
        pid = body.get("provider")
        key, model = body.get("key"), body.get("model")
        if (pid is not None and not isinstance(pid, str)) or (key is not None and not isinstance(key, str)) \
                or (model is not None and not isinstance(model, str)):
            raise _bad()
        try:
            ai.choose(pid, key=key or None, model=model, remove_key=body.get("remove_key") is True)
        except ValueError as e:
            raise HTTPException(400, {"key": ui("Chiave non valida.", "Invalid key."),
                                      "model": ui("Nome del modello non valido.", "Invalid model name.")}.get(str(e), ui("richiesta non valida", "invalid request")))
    if "sec_email" in body:
        email = body.get("sec_email")
        if not isinstance(email, str) or (email.strip() and not settings.EMAIL.fullmatch(email.strip())):
            raise HTTPException(400, ui("Email non valida.", "Invalid email."))
        settings.update(lambda d: d.__setitem__("sec_email", email.strip()))
    return get_settings()


@app.post("/api/settings/test")
async def test_ai():
    """One tiny request to the AI chosen, to check the key or the sign-in."""
    try:
        return {"ok": True, "name": await run_in_threadpool(ai.test)}
    except ai.AIError as e:
        return {"ok": False, "error": str(e)}


@app.post("/api/quit")
def quit_app():
    QUIT.set()
    return {"ok": True}


# ---------------------------------------------------------------- updates

@app.get("/api/update")
def update_status():
    return updater.status(config.HOME, ROOT)


@app.post("/api/update/check")
def update_check():
    """Check for updates: asks GitHub now, in the background, and downloads a new version; the page asks
    /api/update until it is done."""
    if not updater.enabled(config.HOME, ROOT):
        return updater.status(config.HOME, ROOT)
    threading.Thread(target=updater.check, args=(config.HOME, ROOT, True), daemon=True, name="update").start()
    return {**updater.status(config.HOME, ROOT), "checking": True}


@app.post("/api/update/install")
def update_install():
    """Update now: the app quits, the new version is installed, and filing.io opens again."""
    if running():
        raise HTTPException(409, ui("Aspetta che finisca la lettura in corso.", "Wait for the reading in progress to finish."))
    s = updater.status(config.HOME, ROOT)
    if not s["ready"] or s["checking"]:              # a check under way may be replacing the download
        raise HTTPException(409, ui("Nessuna nuova versione da installare.", "No new version to install."))
    RESTART.set()
    QUIT.set()
    return {"ok": True}


# ---------------------------------------------------------------- search

@app.get("/api/search")
def search(q: str):
    q = q.strip()[:80]
    if not q:
        return {"sec": []}
    try:
        return {"sec": sources.sec_search(q)}
    except sources.SourceError as e:
        raise HTTPException(502, str(e))


@app.get("/api/documents")
def documents(query: str):
    """The filings of a company to choose from (annual, quarterly, results, prospectuses)."""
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
def original(query: str = "", url: str = "", form: str = ""):
    """The original filing behind a search result, as published on SEC EDGAR."""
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

def running() -> int:
    return sum(j["status"] == "running" for j in list(jobs.values()))


def _start(req: dict) -> str:
    """Starts a job (or joins the same one already running)."""
    key = hashlib.sha256(json.dumps(req, sort_keys=True).encode()).hexdigest()
    now = time.time()
    with jobs_lock:
        for old in [k for k, j in jobs.items() if j["status"] != "running" and now - j["t"] > JOB_TTL]:
            del jobs[old]
        same = next((j for j in jobs.values() if j["key"] == key and j["status"] == "running"), None)
        if same is not None:
            return same["id"]
        if sum(j["status"] == "running" for j in jobs.values()) >= config.MAX_QUEUED_JOBS:
            raise HTTPException(503, ui("Troppe letture in corso: aspetta che finiscano.", "Too many readings running: wait for them to finish."))
        jid = uuid.uuid4().hex
        job = {"id": jid, "key": key, "status": "running", "step": ui("In coda", "Queued"), "progress": 0.02,
               "error": None, "analysis_id": None, "t": now}
        jobs[jid] = job
    lang_ui = ui_lang()

    def progress(step: str, p: float):
        job["step"], job["progress"] = step, p

    def work():
        try:
            if req["kind"] == "relang":
                a = pipeline.relang(req["id"], req["lang"], USER, progress)
            elif req["kind"] == "ask":
                a = ask.run(req, USER, progress)
            elif req["kind"] == "context":
                pipeline.add_context(req["id"], USER, req["notes"], req["web"], progress)
                a = {"id": req["id"]}
            else:
                a = pipeline.run(req, USER, progress)
            job.update(status="done", progress=1.0, step=ui("Pronto", "Ready"), analysis_id=a["id"])
        except sources.SourceError as e:
            job.update(status="error", error=str(e))
        except Exception:
            log.exception("job %s failed", req.get("kind"))
            job.update(status="error", error=ui("Errore imprevisto: riprova.", "Unexpected error: try again."))

    def run():
        with using_ui(lang_ui):
            work()
    pool.submit(contextvars.copy_context().run, run)
    return jid


def _lang(v) -> str:
    return v if v in LANGS else "en"


@app.post("/api/analyze")
async def analyze(request: Request):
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
    return {"job": _start(req)}


@app.post("/api/upload")
async def upload(request: Request):
    """One PDF or HTML file."""
    try:
        form = await request.form(max_files=1, max_fields=2)
        f = form.get("file")
        data = await f.read(config.MAX_UPLOAD + 1) if hasattr(f, "read") else b""
        lang = _lang(form.get("lang"))
        await form.close()
    except Exception:
        raise _bad()
    if not data or len(data) > config.MAX_UPLOAD:
        raise HTTPException(413, ui("File troppo grande (max 50 MB)", "File too large (max 50 MB)") if data else ui("File vuoto", "Empty file"))
    if not (data[:5] == b"%PDF-" or b"<" in data[:2048]):
        raise HTTPException(415, ui("Carica un PDF o un file HTML.", "Upload a PDF or an HTML file."))
    sha = hashlib.sha256(data).hexdigest()
    await run_in_threadpool(_keep_upload, sha, data)
    return {"job": _start({"kind": "upload_ref", "sha": sha, "lang": lang})}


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
async def relang(request: Request):
    body = await json_body(request)
    aid, lang = str(body.get("id", "")), body.get("lang")
    if lang not in LANGS or not pipeline.load(aid):
        raise _bad()
    return {"job": _start({"kind": "relang", "id": aid, "lang": lang})}


@app.post("/api/context")
async def context(request: Request):
    """The AI the user brings puts an analysis in context: their notes, and the latest news from the web."""
    body = await json_body(request)
    aid = str(body.get("id", ""))
    if not pipeline.load(aid):
        raise _bad()
    if not ai.available():
        raise HTTPException(409, ui("Nessuna AI collegata: scegline una nelle impostazioni.", "No AI connected: choose one in the settings."))
    notes = str(body.get("notes") or "").strip()[:4000]
    return {"job": _start({"kind": "context", "id": aid, "notes": notes, "web": body.get("web") is not False})}


@app.get("/api/job/{jid}")
def job(jid: str):
    j = jobs.get(jid)
    if not j:
        raise HTTPException(404, ui("job sconosciuto", "unknown job"))
    return {k: j[k] for k in ("id", "status", "step", "progress", "error", "analysis_id")}


# ---------------------------------------------------------------- the library

@app.get("/api/library")
def library():
    """The documents read on this computer: the public ones and the user's own."""
    return {"items": pipeline.library(USER)}


@app.post("/api/library/remove")
async def library_remove(request: Request):
    body = await json_body(request)
    if not pipeline.remove(str(body.get("id", "")), USER):
        raise HTTPException(404, ui("analisi non trovata", "analysis not found"))
    return {"ok": True}


# ---------------------------------------------------------------- analyses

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
def doc_context(aid: str):
    ctx = pipeline.load_context(aid, USER)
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
def export(aid: str, what: str, theme: str = themes.DEFAULT):
    """The report as PDF or PowerPoint, or the figures as Excel; with the AI context when there is one."""
    if what not in EXPORTS:
        raise HTTPException(404, ui("formato non disponibile", "format not available"))
    a = _analysis(aid)
    ctx = pipeline.load_context(aid, USER)
    a = {**a, "reading": ctx, "ai": bool(ctx), "ai_provider": (ctx or {}).get("by") or "AI"}
    name = re.sub(r"[^\w-]+", "-", a.get("title") or "report").strip("-").lower()[:80] or "report"
    theme = theme if theme in themes.THEMES else themes.DEFAULT
    media, suffix = EXPORTS[what]
    data = pdfreport.build(a, theme) if what == "report.pdf" else pptx_report.build(a, theme) if what == "report.pptx" else xlsx_export.build(a)
    ext = what.rsplit(".", 1)[1]
    return Response(data, media_type=media,
                    headers={"Content-Disposition": attachment(f'{name}-{suffix}-{a.get("lang", "en")}.{ext}', suffix)})


# ---------------------------------------------------------------- compare

MAX_COMPANIES, MAX_FIGURES = 8, 20


@app.get("/api/compare/catalog")
def compare_catalog():
    """Every figure that can be compared, and the groups of figures, named in the interface language."""
    with using(ui_lang()):
        return {"metrics": [{"key": k, "label": compare.label(k)} for k in compare.CATALOG],
                "groups": [{"id": g, "label": compare.group_label(g), "keys": list(keys)} for g, (_, _, keys) in compare.GROUPS.items()]}


@app.get("/api/compare/match")
def compare_match(q: str = ""):
    """The figures named in what the user typed, a few more that start the same way, and whether it reads as a question."""
    q = q[:300]
    with using(ui_lang()):
        return {"keys": compare.match(q), "suggest": [{"key": k, "label": compare.label(k)} for k in compare.suggest(q)],
                "question": compare.is_question(q)}


def _compare_args(ids, keys) -> tuple[list[str], list[str]]:
    if not isinstance(ids, list) or not isinstance(keys, list) or len(ids) > 2 * MAX_COMPANIES or len(keys) > MAX_FIGURES:
        raise _bad()
    ids = list(dict.fromkeys(str(i) for i in ids))
    keys = list(dict.fromkeys(str(k) for k in keys))
    if not 1 <= len(ids) <= MAX_COMPANIES or not all(pipeline.ID.fullmatch(i) for i in ids):
        raise _bad()
    if not 1 <= len(keys) <= MAX_FIGURES or not all(k in compare.CATALOG for k in keys):
        raise _bad()
    return ids, keys


def _compare_table(ids: list[str], keys: list[str], lang: str) -> dict:
    analyses = [_analysis(i) for i in ids]
    with using(lang):
        return compare.table(analyses, keys)


@app.post("/api/compare/table")
async def compare_table(request: Request):
    body = await json_body(request)
    ids, keys = _compare_args(body.get("ids"), body.get("metrics"))
    return _compare_table(ids, keys, _lang(body.get("lang")))


COMPARE_EXPORTS = {
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "csv": "text/csv; charset=utf-8",
    "pdf": "application/pdf",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}


@app.get("/api/compare/export")
def compare_download(ids: str = "", m: str = "", fmt: str = "xlsx", lang: str = "", theme: str = themes.DEFAULT, ask: str = ""):
    """The comparison as a file: Excel, CSV, PDF or PowerPoint; with the AI's answer when it answers a question."""
    if fmt not in COMPARE_EXPORTS:
        raise HTTPException(400, ui("formato non disponibile", "format not available"))
    q = None
    if ask:
        q = _ask(ask)
        ids, m, lang = ids or ",".join(q["ids"]), m or ",".join(q["metrics"]), lang or q.get("lang", "")
    ids_, keys = _compare_args([i for i in ids.split(",") if i], [k for k in m.split(",") if k])
    lang, theme = _lang(lang), theme if theme in themes.THEMES else themes.DEFAULT
    tbl = _compare_table(ids_, keys, lang)
    data = (compare_export.xlsx(tbl, lang, q) if fmt == "xlsx" else compare_export.csv(tbl, lang) if fmt == "csv"
            else compare_export.pdf(tbl, lang, theme, q) if fmt == "pdf" else compare_export.pptx(tbl, lang, theme, q))
    with using(lang):
        name = compare_export.filename(tbl, fmt, lang)
    return Response(data, media_type=COMPARE_EXPORTS[fmt], headers={"Content-Disposition": attachment(name, "comparison")})


# ---------------------------------------------------------------- ask

def _ask(aid: str) -> dict:
    rec = ask.load(aid, USER)
    if not rec:
        raise HTTPException(404, ui("domanda non trovata", "question not found"))
    return rec


@app.post("/api/ask")
async def ask_start(request: Request):
    """A free question over several companies: a job that plans it, reads the companies and has the AI answer."""
    if not ai.available():
        raise HTTPException(409, ui("Nessuna AI collegata: scegline una nelle impostazioni.", "No AI connected: choose one in the settings."))
    body = await json_body(request)
    question = body.get("question")
    if not isinstance(question, str) or not question.strip() or len(question) > ask.MAX_QUESTION:
        raise HTTPException(400, ui("Scrivi una domanda di al massimo 1000 caratteri.", "Write a question of at most 1000 characters."))
    ids = body.get("ids") or []
    if not isinstance(ids, list) or len(ids) > 2 * MAX_COMPANIES:
        raise _bad()
    ids = list(dict.fromkeys(str(i) for i in ids))
    if len(ids) > MAX_COMPANIES or not all(pipeline.ID.fullmatch(i) for i in ids):
        raise _bad()
    period = body.get("period") if body.get("period") in ("annual", "quarterly") else ""
    return {"job": _start({"kind": "ask", "question": question.strip(), "ids": ids, "period": period, "lang": _lang(body.get("lang"))})}


@app.get("/api/ask/{aid}")
def ask_get(aid: str):
    """A question asked before, with its answer and the comparison recomputed from the documents still kept."""
    rec = _ask(aid)
    analyses = [a for a in (pipeline.load(i) for i in rec["ids"]) if a]
    if not analyses:
        raise HTTPException(404, ui("analisi non trovata", "analysis not found"))
    with using(_lang(rec.get("lang"))):
        tbl = compare.table(analyses, rec["metrics"])
    return {**{k: v for k, v in rec.items() if k != "owner"}, "table": tbl}


IMG_TYPES = {b"\x89PNG": "image/png", b"\xff\xd8\xff": "image/jpeg", b"GIF8": "image/gif"}
ASSET_URL = re.compile(r"^https://www\.sec\.gov/Archives/edgar/data/\d+/\d{18}/[\w.-]+\.(?:jpe?g|png|gif)$", re.I)


@app.get("/api/asset")
def asset(u: str):
    """Images printed in SEC filings (logos, charts), only from the SEC archive, only as PNG, JPEG or GIF."""
    if not ASSET_URL.match(u):
        raise HTTPException(403)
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


if __name__ == "__main__":          # development: python server.py (launch.py is the app)
    import uvicorn
    print(f"open http://127.0.0.1:{config.PORT}/?t={TOKEN}")
    uvicorn.run(app, host="127.0.0.1", port=config.PORT)
