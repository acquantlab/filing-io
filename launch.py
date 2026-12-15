"""Starts filing.io on this computer and opens it in the browser. The app icon the installer makes runs this.

Opened again while it runs, it only opens the browser. It quits when the page asks (Settings, Quit) or by itself
when no page has been open for a while and nothing is being read (config.IDLE_MINUTES). It writes its log to
~/.filing-io/filing-io.log: with no terminal (the icon, pythonw on Windows) there is nowhere else to write.

    python launch.py [--no-browser]
"""
from __future__ import annotations

import json
import logging
import logging.handlers
import os
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from analyst import config  # noqa: E402

PORT_FILE = config.HOME / "port"
log = logging.getLogger("filingio")


def is_filing_io(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=1.5) as r:
            return json.loads(r.read(200)).get("app") == "filing.io"
    except (OSError, ValueError):
        return False


def is_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def running_port() -> int | None:
    """The port of a filing.io already running here, if any."""
    ports = [config.PORT]
    try:
        ports.insert(0, int(PORT_FILE.read_text().strip()))
    except (OSError, ValueError):
        pass
    return next((p for p in ports if is_filing_io(p)), None)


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
    port = running_port()
    if port:
        log.info("already running on port %d", port)
        if browser:
            webbrowser.open(f"http://127.0.0.1:{port}/")
        return

    import uvicorn
    import server

    port = free_port()
    srv = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=port, log_config=None, log_level="warning",
                                        access_log=False))

    def watch() -> None:
        while not srv.started:
            if srv.should_exit:
                return
            time.sleep(0.1)
        PORT_FILE.write_text(str(port))
        url = f"http://127.0.0.1:{port}/"
        log.info("filing.io is running at %s", url)
        if browser:
            webbrowser.open(url)
        while not srv.should_exit:
            time.sleep(2)
            if server.QUIT.is_set():
                log.info("quit from the page")
                break
            if server.idle_minutes() > config.IDLE_MINUTES and server.running() == 0:
                log.info("no page open for %g minutes: quitting", config.IDLE_MINUTES)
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
    # a reading still running when the user quits is not waited for
    logging.shutdown()
    os._exit(0)


if __name__ == "__main__":
    main()
