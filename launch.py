"""Starts filing.io on this computer and opens it in the browser. The app icon the installer makes runs this.

Opened again while it runs, it only opens the browser. It quits when its last page is closed (a few seconds later,
once nothing is being read), when it is asked to (the installer, Update now), or when no page has been heard from for a while
(config.IDLE_MINUTES: a browser that closed without a word). It writes its log to
~/.filing-io/filing-io.log: with no terminal (the icon, pythonw on Windows) there is nowhere else to write.

It keeps itself up to date with the versions published on GitHub (updater.py): a new one is downloaded while the
app runs and installed when it quits; after Update now, filing.io then opens again by itself.

Every start makes a new token (server.TOKEN), kept in ~/.filing-io/token, which only the user can read. The browser
gets it through a small file in that folder that forwards to the app (as Jupyter does), so it never shows on a
command line other users of the computer could list. Before reusing a running app, the launcher has it sign a
nonce with the token: a program of another user that took the port cannot.

    python launch.py [--no-browser] [--reopen]      (--reopen: started by the updater after Update now)
"""
from __future__ import annotations

import hashlib
import hmac
import html
import json
import logging
import logging.handlers
import os
import secrets
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import updater  # noqa: E402
from analyst import config  # noqa: E402

PORT_FILE = config.HOME / "port"
TOKEN_FILE = config.HOME / "token"
OPEN_FILE = config.HOME / "open.html"
log = logging.getLogger("filingio")


def write_private(path: Path, text: str) -> None:
    """Written whole, readable by the user only."""
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def read_token() -> str:
    try:
        return TOKEN_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def is_filing_io(port: int, token: str) -> bool:
    """True only for the filing.io that holds this token (it signs a fresh nonce with it)."""
    if not token:
        return False
    nonce = secrets.token_hex(16)
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz?nonce={nonce}", timeout=1.5) as r:
            proof = json.loads(r.read(500)).get("proof")
    except (OSError, ValueError, AttributeError):
        return False
    good = hmac.new(token.encode(), nonce.encode(), hashlib.sha256).hexdigest()
    return isinstance(proof, str) and hmac.compare_digest(proof, good)


def is_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def running_port() -> int | None:
    """The port of the filing.io this user already runs here, if any."""
    token = read_token()
    ports = [config.PORT]
    try:
        ports.insert(0, int(PORT_FILE.read_text().strip()))
    except (OSError, ValueError):
        pass
    return next((p for p in ports if is_filing_io(p, token)), None)


def open_browser(port: int, token: str) -> None:
    """Through a file only the user can read: the token is not put on a command line (xdg-open, open, start)."""
    url = f"http://127.0.0.1:{port}/?t={token}"
    write_private(OPEN_FILE, f'<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="0;url={html.escape(url)}">'
                             f'<title>filing.io</title><a href="{html.escape(url)}">filing.io</a>')
    webbrowser.open(OPEN_FILE.as_uri())


def free_port() -> int:
    for p in range(config.PORT, config.PORT + 20):
        if is_free(p):
            return p
    with socket.socket() as s:                    # any free port the system gives
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def setup_log() -> None:
    config.HOME.mkdir(parents=True, exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(config.HOME / "filing-io.log", maxBytes=1_000_000, backupCount=1,
                                                   encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    if sys.stderr is not None:                    # a terminal, when there is one
        root.addHandler(logging.StreamHandler())


def main() -> None:
    browser = "--no-browser" not in sys.argv
    setup_log()
    if "--reopen" not in sys.argv:               # the updater keeps its lock until the app it reopened runs
        updater.wait_while_updating(config.HOME)
    port = running_port()
    if port:
        log.info("already running on port %d", port)
        if browser:
            open_browser(port, read_token())
        return

    import uvicorn
    import server

    token = server.TOKEN = secrets.token_urlsafe(32)
    write_private(TOKEN_FILE, token)
    port = free_port()
    srv = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=port, log_config=None, log_level="warning",
                                        access_log=False))

    def watch() -> None:
        while not srv.started:
            if srv.should_exit:
                return
            time.sleep(0.1)
        PORT_FILE.write_text(str(port))
        log.info("filing.io is running at http://127.0.0.1:%d/", port)
        if browser:
            open_browser(port, token)
        threading.Thread(target=updater.check, args=(config.HOME, ROOT), daemon=True, name="update").start()
        while not srv.should_exit:
            time.sleep(2)
            if server.QUIT.is_set():
                log.info("asked to quit")
                break
            if server.should_quit() and server.running() == 0:
                log.info("no page open: quitting")
                break
        srv.should_exit = True

    threading.Thread(target=watch, daemon=True, name="watch").start()
    try:
        srv.run()
    finally:
        try:
            if PORT_FILE.read_text().strip() == str(port):
                PORT_FILE.unlink()
        except OSError:
            pass
        if read_token() == token:                 # this start's token dies with it
            TOKEN_FILE.unlink(missing_ok=True)
            OPEN_FILE.unlink(missing_ok=True)
    # a new version downloaded while it ran: installed now, by a process that outlives this one
    if ROOT == (config.HOME / "app").resolve() and updater.ready(config.HOME):
        log.info("installing the new version")
        updater.spawn_apply(config.HOME, restart=server.RESTART.is_set())
    # a reading still running when the user quits is not waited for
    logging.shutdown()
    os._exit(0)


if __name__ == "__main__":
    main()
