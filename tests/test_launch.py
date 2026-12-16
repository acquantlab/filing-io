"""The app icon the installer makes, and the launcher's checks (no browser, no real install)."""
import hashlib
import hmac
import json
import os
import plistlib
import shlex
import stat
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "packaging"))

import launch  # noqa: E402
import shortcuts  # noqa: E402


def test_mac_app_starts_the_launcher_in_the_background(tmp_path, monkeypatch):
    monkeypatch.setattr(shortcuts, "APP", Path("/Users/Ann Lee/.filing-io/app"))
    monkeypatch.setattr(shortcuts, "python", lambda windowless=False: Path("/Users/Ann Lee/.filing-io/venv/bin/python"))
    monkeypatch.setattr(shortcuts, "ICON", ROOT / "packaging" / "icon.png")
    app = shortcuts.mac_bundle(tmp_path)
    info = plistlib.loads((app / "Contents" / "Info.plist").read_bytes())
    assert info["CFBundleExecutable"] == "filing.io" and info["LSUIElement"] is True
    exe = app / "Contents" / "MacOS" / "filing.io"
    script = exe.read_text()
    assert exe.stat().st_mode & 0o111 and script.startswith("#!/bin/sh")
    line = script.strip().splitlines()[-1]
    assert shlex.split(line)[:2] == ["/Users/Ann Lee/.filing-io/venv/bin/python", "/Users/Ann Lee/.filing-io/app/launch.py"]
    assert line.endswith("&")                                    # returns at once: opening it again opens the browser
    # the icon's name has no dot: macOS takes "filing.io" for a file of type "io" and shows the blank icon
    assert "." not in info["CFBundleIconFile"]
    assert (app / "Contents" / "Resources" / f"{info['CFBundleIconFile']}.icns").read_bytes()[:4] == b"icns"


def test_linux_entry_quotes_its_paths(tmp_path, monkeypatch):
    monkeypatch.setattr(shortcuts, "APP", Path('/home/a "b" $c/.filing-io/app'))
    monkeypatch.setattr(shortcuts, "python", lambda windowless=False: Path("/home/x/.filing-io/venv/bin/python"))
    entry = shortcuts.linux_entry(tmp_path).read_text()
    assert 'Exec="/home/x/.filing-io/venv/bin/python" "/home/a \\"b\\" \\$c/.filing-io/app/launch.py"' in entry
    assert "Terminal=false" in entry


def fake_app(secret: str) -> ThreadingHTTPServer:
    """A program on 127.0.0.1 that calls itself filing.io and signs nonces with the secret it knows."""
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            nonce = parse_qs(urlparse(self.path).query).get("nonce", [""])[0]
            body = json.dumps({"ok": True, "app": "filing.io",
                               "proof": hmac.new(secret.encode(), nonce.encode(), hashlib.sha256).hexdigest()}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def test_the_launcher_finds_free_ports_and_only_its_own_app():
    port = launch.free_port()
    assert launch.is_free(port) and not launch.is_filing_io(port, "tok")
    # a program of another user that took the port says it is filing.io, but cannot sign with this user's token
    squatter = fake_app("what-it-guesses")
    try:
        assert not launch.is_filing_io(squatter.server_port, "this-users-token")
        assert not launch.is_filing_io(squatter.server_port, "")
    finally:
        squatter.shutdown()
    mine = fake_app("this-users-token")
    try:
        assert launch.is_filing_io(mine.server_port, "this-users-token")
    finally:
        mine.shutdown()


def test_the_token_reaches_the_browser_through_a_private_file(tmp_path, monkeypatch):
    monkeypatch.setattr(launch, "OPEN_FILE", tmp_path / "open.html")
    opened = []
    monkeypatch.setattr(launch.webbrowser, "open", opened.append)
    launch.open_browser(8765, "tok-123_ABC")
    assert opened == [(tmp_path / "open.html").as_uri()] and "tok-123" not in opened[0]   # not on a command line
    assert 'url=http://127.0.0.1:8765/?t=tok-123_ABC"' in (tmp_path / "open.html").read_text()
    if os.name == "posix":
        assert stat.S_IMODE((tmp_path / "open.html").stat().st_mode) == 0o600
