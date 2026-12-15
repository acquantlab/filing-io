"""The app icon the installer makes, and the launcher's checks (no browser, no real install)."""
import plistlib
import shlex
import sys
from pathlib import Path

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
    assert (app / "Contents" / "Resources" / "filing.io.icns").read_bytes()[:4] == b"icns"


def test_linux_entry_quotes_its_paths(tmp_path, monkeypatch):
    monkeypatch.setattr(shortcuts, "APP", Path('/home/a "b" $c/.filing-io/app'))
    monkeypatch.setattr(shortcuts, "python", lambda windowless=False: Path("/home/x/.filing-io/venv/bin/python"))
    entry = shortcuts.linux_entry(tmp_path).read_text()
    assert 'Exec="/home/x/.filing-io/venv/bin/python" "/home/a \\"b\\" \\$c/.filing-io/app/launch.py"' in entry
    assert "Terminal=false" in entry


def test_the_launcher_finds_free_ports_and_only_its_own_app():
    port = launch.free_port()
    assert launch.is_free(port) and not launch.is_filing_io(port)
