"""Settings of the app, which runs on the user's own computer (http://127.0.0.1:8765).

Everything lives in one folder, ~/.filing-io (FILINGIO_HOME to move it): data/ (downloaded filings, analyses) and
settings.json (the AI the user brings and their contact for SEC, settings.py). Deleting the folder removes it all.
"""
from __future__ import annotations

import os
from pathlib import Path


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


ROOT = Path(__file__).resolve().parent.parent
try:                                         # written by the installer and the updater: a release tag, main or dev
    VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
except OSError:
    VERSION = "dev"
HOME = Path(_env("FILINGIO_HOME") or Path.home() / ".filing-io")
DATA_DIR = Path(_env("FILINGIO_DATA_DIR") or HOME / "data")
SETTINGS_FILE = HOME / "settings.json"
PORT = int(_env("FILINGIO_PORT") or "8765")
HOSTS = ("127.0.0.1", "localhost")          # the only names the server answers (a page of another site is refused)

WORKERS = 2
MAX_QUEUED_JOBS = 10
MAX_UPLOAD = 50_000_000
KEEP_PRIVATE_DAYS = 30         # uploads and pasted addresses: deleted 30 days after they were last opened
KEEP_CACHE_DAYS = 30           # downloaded files
IDLE_MINUTES = float(_env("FILINGIO_IDLE_MINUTES") or "15")    # no page open and nothing running for this long: the app quits


def sec_user_agent() -> str:
    """SEC EDGAR asks every program for a name and a contact (https://www.sec.gov/os/accessing-edgar-data): the email
    the user gave in the settings, when they gave one. Without one, the app's name: SEC accepts it, while it refuses
    generic clients and, as checked in December 2026, any User-Agent that holds a github.com address (HTTP 403)."""
    from . import settings
    env = _env("FILINGIO_SEC_UA")
    if env:
        return env
    email = settings.load().get("sec_email", "")
    return f"filing.io {email}" if email else "filing.io (open-source app)"
