"""Settings, all from the environment (see .env.example). Nothing is read from files and nothing is set from the page."""
from __future__ import annotations

import os
from pathlib import Path


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _list(name: str) -> list[str]:
    return [x.strip() for x in _env(name).split(",") if x.strip()]


ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(_env("FILINGIO_DATA_DIR") or ROOT / ".data")

# the site's host names; requests for any other Host are refused (empty: only this computer's own names)
HOSTS = _list("FILINGIO_HOSTS")

# SEC EDGAR asks every client for a name and a contact email (https://www.sec.gov/os/accessing-edgar-data)
SEC_USER_AGENT = _env("FILINGIO_SEC_UA") or "filing.io contact@filing.io"

# accounts: Supabase Auth issues the tokens, this server only checks them (auth.py)
SUPABASE_URL = _env("SUPABASE_URL").rstrip("/")
SUPABASE_ANON_KEY = _env("SUPABASE_ANON_KEY")          # public by design: the page needs it to sign in
ADMIN_IDS = set(_list("FILINGIO_ADMIN_IDS"))           # Supabase user ids with no limits

# AI context through OpenRouter: the key stays on the server, never in the page or the iOS app
OPENROUTER_API_KEY = _env("OPENROUTER_API_KEY")
AI_MODEL = _env("FILINGIO_AI_MODEL") or "deepseek/deepseek-chat"
AI_DAILY_USD = float(_env("FILINGIO_AI_DAILY_USD") or "5")     # whole site, all users: AI stops for the day past this

# requests per user per day, by plan (the plan comes from the account's app_metadata.plan, set only by the server side)
PLANS = {
    "free": {"readings": 5, "ai": 3},
    "pro": {"readings": int(_env("FILINGIO_PRO_READINGS") or "100"), "ai": int(_env("FILINGIO_PRO_AI") or "30")},
}

# limits per IP address (requests per hour), on top of the daily quotas per account (one person, many accounts)
SEARCHES_PER_HOUR = 300
READINGS_PER_HOUR = 30
AI_PER_HOUR = 10
DOWNLOADS_PER_HOUR = 60
ASSETS_PER_HOUR = 3000
MAX_JOBS_PER_USER = 2
MAX_QUEUED_JOBS = 20
WORKERS = int(_env("FILINGIO_WORKERS") or "3")

MAX_UPLOAD = 50_000_000
KEEP_PRIVATE_DAYS = 7          # uploads and pasted addresses: deleted 7 days after they were last opened
KEEP_CACHE_DAYS = 30           # downloaded files
