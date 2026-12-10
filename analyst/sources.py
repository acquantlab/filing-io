"""Network access: SEC EDGAR, and documents whose address a user pastes.

SEC EDGAR   company list, submissions, filing documents. At most 8 requests a second from the whole site and a
            declared User-Agent, as the SEC asks (https://www.sec.gov/os/accessing-edgar-data).
Any address a user pastes is fetched only from a public IP address: the host is resolved, every address it resolves
to must be public, and the connection goes to the address checked (so a second DNS answer cannot point it elsewhere);
the same on every redirect. Ports 80 and 443 only, with caps on size and time.
Downloads are cached on disk (DATA_DIR/http).
"""
from __future__ import annotations

import hashlib
import ipaddress
import json
import re
import socket
import threading
import time
from pathlib import Path
from typing import Optional
from urllib.parse import urlencode, urljoin

import httpx
from lxml import html as lxml_html

from . import config
from .i18n import ui

CACHE = config.DATA_DIR
SEC_FORMS = ("10-K", "10-K/A", "20-F", "40-F", "10-Q", "S-1", "S-1/A", "F-1", "F-1/A", "424B4", "424B1")
REG_FORMS = ("424B4", "424B1", "S-1/A", "S-1", "F-1/A", "F-1")        # IPO prospectuses and registration statements
# the documents a user can pick: annual and quarterly reports, results releases (8-K item 2.02), prospectuses
DOC_FORMS = ("10-K", "10-K/A", "10-Q", "10-Q/A", "20-F", "20-F/A", "40-F", "8-K") + REG_FORMS
DAY = 86400
MAX_SEC_DOC = 150_000_000      # the largest filings with their exhibits and images
MAX_URL_DOC = 60_000_000
SEC_TIME = 180                 # seconds for one download, however slowly the bytes arrive
URL_TIME = 60
MAX_REDIRECTS = 3
BROWSER_UA = "Mozilla/5.0 (compatible; filing.io; +https://filing.io)"


class SourceError(Exception):
    """A failure to show the user; `cost` is what an AI call already spent before it failed (USD)."""

    def __init__(self, message: str = "", cost: float = 0.0):
        super().__init__(message)
        self.cost = cost


_client: Optional[httpx.Client] = None
_sec_lock = threading.Lock()
_sec_next = 0.0


def client() -> httpx.Client:
    """Redirects are followed by hand (_get), so each hop is checked."""
    global _client
    if _client is None:
        _client = httpx.Client(timeout=httpx.Timeout(30, connect=10), follow_redirects=False, trust_env=False)
    return _client


def _sec_wait() -> None:
    global _sec_next
    with _sec_lock:
        now = time.monotonic()
        slot = max(now, _sec_next)
        _sec_next = slot + 0.125
    if slot > now:
        time.sleep(slot - now)


def is_sec(url: str) -> bool:
    try:
        u = httpx.URL(url)
    except httpx.InvalidURL:
        return False
    return u.scheme == "https" and (u.host == "sec.gov" or u.host.endswith(".sec.gov")) and u.port in (None, 443)


# ---------------------------------------------------------------- public addresses only

_NOT_PUBLIC = [ipaddress.ip_network(n) for n in ("2002::/16", "2001::/32", "64:ff9b::/96", "64:ff9b:1::/48")]


def public_ip(text: str) -> bool:
    """A global unicast address: not private, loopback, link-local (cloud metadata), shared, multicast, reserved,
    nor an IPv6 form that carries an IPv4 address inside (mapped, 6to4, Teredo, NAT64)."""
    try:
        ip = ipaddress.ip_address(text.split("%")[0])
    except ValueError:
        return False
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast and not any(ip in n for n in _NOT_PUBLIC)


def _resolve_public(host: str, port: int) -> str:
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError):
        infos = []
    ips = list(dict.fromkeys(i[4][0] for i in infos))    # one message for both cases: no probing of internal names
    if not ips or not all(public_ip(ip) for ip in ips):
        raise SourceError(ui("Indirizzo non raggiungibile o non consentito.", "Address not reachable or not allowed."))
    return ips[0]


# ---------------------------------------------------------------- downloads

def _get(url: str, *, max_bytes: int, seconds: float, public: bool) -> bytes:
    """GET with redirects checked hop by hop. public=False: SEC only. public=True: any public address, pinned."""
    deadline = time.monotonic() + seconds
    hops = retries = 0
    while hops <= MAX_REDIRECTS:
        try:
            u = httpx.URL(url)
        except httpx.InvalidURL:
            raise SourceError(ui("Indirizzo non valido.", "Invalid address."))
        headers = {"Accept-Encoding": "gzip, deflate"}
        ext: dict = {}
        if public:
            if u.scheme not in ("http", "https") or not u.host or u.userinfo:
                raise SourceError(ui("Indirizzo non valido: deve iniziare con http:// o https://",
                                     "Invalid address: it must start with http:// or https://"))
            port = u.port or (443 if u.scheme == "https" else 80)
            if port not in (80, 443):
                raise SourceError(ui("Indirizzo non raggiungibile o non consentito.", "Address not reachable or not allowed."))
            host = u.raw_host.decode("ascii")
            ip = _resolve_public(host, port)
            headers.update({"Host": host if u.port is None else f"{host}:{port}", "User-Agent": BROWSER_UA})
            ext["sni_hostname"] = host
            target = u.copy_with(host=ip)
        else:
            if not is_sec(url):
                raise SourceError(ui("Indirizzo non consentito.", "Address not allowed."))
            _sec_wait()
            headers["User-Agent"] = config.SEC_USER_AGENT
            target = u
        try:
            with client().stream("GET", target, headers=headers, extensions=ext) as r:
                if r.is_redirect and r.headers.get("location"):
                    url = urljoin(url, r.headers["location"])
                    hops += 1
                    continue
                if r.status_code in (429, 502, 503) and not public and retries < 3:
                    # SEC busy or rate-limited: wait as asked (at most 20 s), then try again
                    try:
                        wait = min(20.0, float(r.headers.get("retry-after") or 0)) or 1.5 * 2 ** retries
                    except ValueError:
                        wait = 1.5 * 2 ** retries
                    retries += 1
                    time.sleep(wait)
                    continue
                if r.status_code >= 400:
                    raise SourceError(ui("{host} ha risposto {code}", "{host} answered {code}", host=u.host, code=r.status_code))
                chunks, size = [], 0
                for c in r.iter_bytes():
                    size += len(c)
                    if size > max_bytes:
                        raise SourceError(ui("Documento troppo grande (> {mb} MB)", "Document too large (> {mb} MB)", mb=max_bytes // 1_000_000))
                    if time.monotonic() > deadline:
                        raise SourceError(ui("Il download è troppo lento.", "The download is too slow."))
                    chunks.append(c)
                return b"".join(chunks)
        except httpx.HTTPError:
            raise SourceError(ui("Impossibile raggiungere {host}", "Cannot reach {host}", host=u.host))
    raise SourceError(ui("Troppi reindirizzamenti.", "Too many redirects."))


def _cache_path(url: str) -> Path:
    h = hashlib.sha256(url.encode()).hexdigest()[:24]
    return CACHE / "http" / h[:2] / h


def fetch(url: str, *, ttl: Optional[float] = DAY, public: bool = False, max_bytes: Optional[int] = None) -> bytes:
    """GET with disk cache; ttl=None keeps the copy (filed documents never change). public=True for an address a user
    gave (any public host), else SEC EDGAR only."""
    p = _cache_path(url)
    if p.exists() and (ttl is None or time.time() - p.stat().st_mtime < ttl):
        return p.read_bytes()
    try:
        data = _get(url, max_bytes=max_bytes or (MAX_URL_DOC if public else MAX_SEC_DOC), seconds=URL_TIME if public else SEC_TIME, public=public)
    except SourceError:
        if p.exists() and not public:                    # SEC unreachable: a stale copy is better than nothing
            return p.read_bytes()
        raise
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_bytes(data)
    tmp.replace(p)
    return data


def sweep(days: int = config.KEEP_CACHE_DAYS) -> None:
    """Deletes downloads older than `days`."""
    limit = time.time() - days * DAY
    for f in (CACHE / "http").glob("*/*"):
        try:
            if f.stat().st_mtime < limit:
                f.unlink()
        except OSError:
            pass


def fetch_json(url: str, ttl: Optional[float] = DAY):
    try:
        return json.loads(fetch(url, ttl=ttl))
    except ValueError as e:
        raise SourceError(ui("Risposta non valida da {url}", "Invalid response from {url}", url=url)) from e


# ---------------------------------------------------------------- SEC EDGAR

def sec_companies() -> list[dict]:
    data = fetch_json("https://www.sec.gov/files/company_tickers.json", ttl=7 * DAY)
    rows = data.values() if isinstance(data, dict) else data
    return [{"cik": int(r["cik_str"]), "ticker": r["ticker"], "name": r["title"]} for r in rows]


def sec_lookup(query: str) -> Optional[dict]:
    q = query.strip().upper()
    if q.isdigit():
        return {"cik": int(q), "ticker": "", "name": ""}
    comps = sec_companies()
    for c in comps:
        if c["ticker"] == q or c["ticker"] == q.replace(".", "-"):
            return c
    for c in comps:
        if c["name"].upper() == q:
            return c
    return None


def sec_search(query: str, limit: int = 8) -> list[dict]:
    q = query.strip().upper()
    if not q:
        return []
    scored = []
    for c in sec_companies():
        t, n = c["ticker"], c["name"].upper()
        if t == q:
            s = 0
        elif n.startswith(q):
            s = 1
        elif t.startswith(q):
            s = 2
        elif q in n:
            s = 3
        else:
            continue
        scored.append((s, len(n), c))
    scored.sort(key=lambda x: (x[0], x[1]))
    out = [c for _, _, c in scored[:limit]]
    if len(q) >= 3 and len(out) < limit:
        # companies without a ticker (e.g. before an IPO) only show up in EDGAR full-text search
        try:
            known = {c["cik"] for c in out}
            out += [c for c in sec_registrants(query) if c["cik"] not in known][:limit - len(out)]
        except (SourceError, ValueError, KeyError, TypeError):
            pass
    return out


def sec_registrants(name: str, limit: int = 5) -> list[dict]:
    """Filers whose name contains `name` and who filed a prospectus or annual report (EDGAR full-text search)."""
    url = "https://efts.sec.gov/LATEST/search-index?" + urlencode({"q": f'"{name.strip()}"', "forms": ",".join(REG_FORMS + ("10-K", "20-F"))})
    data = fetch_json(url, ttl=DAY)
    out, seen = [], set()
    for h in (data.get("hits") or {}).get("hits") or []:
        src = h.get("_source") or {}
        for cik, dn in zip(src.get("ciks") or [], src.get("display_names") or []):
            nm = re.sub(r"\s*\(CIK \d+\)\s*$", "", dn)
            nm = re.sub(r"\s*\([A-Z0-9.,\- ]{1,20}\)\s*$", "", nm).strip()          # tickers in brackets
            if not cik.isdigit() or int(cik) in seen or name.strip().lower() not in nm.lower():
                continue
            seen.add(int(cik))
            out.append({"cik": int(cik), "ticker": "", "name": nm, "form": src.get("form", ""), "filed": src.get("file_date", "")})
    return out[:limit]


def sec_filings(cik: int, forms=SEC_FORMS) -> list[dict]:
    sub = fetch_json(f"https://data.sec.gov/submissions/CIK{cik:010d}.json", ttl=DAY)
    rec = sub.get("filings", {}).get("recent", {})
    out = []
    for i, form in enumerate(rec.get("form", [])):
        if form not in forms:
            continue
        acc = rec["accessionNumber"][i]
        doc = rec["primaryDocument"][i]
        if not doc:
            continue
        out.append({
            "source": "sec",
            "form": form,
            "items": (rec.get("items") or [""] * (i + 1))[i] or "",
            "filed": rec["filingDate"][i],
            "period": rec.get("reportDate", [""] * (i + 1))[i],
            "ixbrl": bool(rec.get("isInlineXBRL", [0] * (i + 1))[i]),
            "url": f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/{doc}",
            "company": sub.get("name", ""),
            "ticker": (sub.get("tickers") or [""])[0],
        })
    return out


def sec_latest(query: str, form: Optional[str] = None) -> dict:
    c = sec_lookup(query)
    if not c:
        raise SourceError(ui("Nessuna società SEC trovata per «{q}».", "No SEC company found for \"{q}\".", q=query))
    every = sec_filings(c["cik"])
    if form:
        filings = [f for f in every if f["form"] == form]
    else:
        # the annual report; before an IPO, the latest prospectus or registration statement
        filings = ([f for f in every if f["ixbrl"] and f["form"] in ("10-K", "20-F", "40-F")]
                   or [f for f in every if f["form"] in REG_FORMS] or [f for f in every if f["ixbrl"]])
    if not filings:
        raise SourceError(ui("Nessun bilancio annuale o prospetto disponibile su EDGAR per {name}.",
                              "No annual report or prospectus available on EDGAR for {name}.", name=c.get("name") or query))
    return filings[0]


def _sec_what(form: str) -> str:
    base = form.split("/")[0]
    amended = ui(" (modifica)", " (amendment)") if form.endswith("/A") else ""
    what = {"10-K": ui("Bilancio annuale", "Annual report"), "20-F": ui("Bilancio annuale", "Annual report"),
            "40-F": ui("Bilancio annuale", "Annual report"), "10-Q": ui("Relazione trimestrale", "Quarterly report"),
            "8-K": ui("Comunicato sui risultati", "Results release")}.get(base) or ui("Prospetto", "Prospectus")
    return what + amended


def sec_documents(query: str, limit: int = 40) -> dict:
    """The company's filings to choose from, newest first; 8-Ks only when they announce results (item 2.02)."""
    c = sec_lookup(query)
    if not c:
        raise SourceError(ui("Nessuna società SEC trovata per «{q}».", "No SEC company found for \"{q}\".", q=query))
    docs = [f for f in sec_filings(c["cik"], DOC_FORMS) if f["form"] != "8-K" or "2.02" in f["items"].split(",")]
    for f in docs:
        f["what"] = _sec_what(f["form"])
    return {"company": (docs[0]["company"] if docs else "") or c.get("name", ""), "documents": docs[:limit]}


SEC_DOC_URL = re.compile(r"^https://www\.sec\.gov/Archives/edgar/data/(\d+)/(\d{18})/[\w.-]+$")


def sec_release(url: str) -> str:
    """An 8-K's results release is its exhibit 99.1, listed in the filing index next to the cover document."""
    m = SEC_DOC_URL.match(url)
    if not m:
        return url
    cik, acc = m.group(1), m.group(2)
    index = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/{acc[:10]}-{acc[10:12]}-{acc[12:]}-index.htm"
    root = lxml_html.fromstring(fetch(index, ttl=None))
    rows = []
    for tr in root.iter("tr"):
        cells = [c for c in tr if isinstance(c.tag, str) and c.tag in ("td", "th")]
        link = tr.find(".//a[@href]")
        if len(cells) >= 4 and link is not None:
            rows.append(("".join(cells[3].itertext()).strip().upper(), link.get("href").replace("/ix?doc=", "")))
    best = next((h for typ, h in rows if typ == "EX-99.1"), None) or next((h for typ, h in rows if typ.startswith("EX-99")), None)
    if not best or not best.lower().endswith((".htm", ".html", ".pdf", ".txt")):
        raise SourceError(ui("Questo 8-K non contiene un comunicato sui risultati (allegato 99).", "This 8-K has no results release (exhibit 99)."))
    return best if best.startswith("http") else "https://www.sec.gov" + best
