"""Daily quotas, the AI spending cap and per-IP limits.

Per user and per day (UTC): readings (any document read without AI) and AI contexts, as many as the user's plan
allows (config.PLANS: free = 5 readings, 3 AI). Administrators are not counted. A request that fails is given back.
The whole site's AI spend per day is capped (FILINGIO_AI_DAILY_USD); past it no one gets an AI context until
midnight UTC, administrators included, so a bug or an abuse cannot run up the bill.

Counts live in SQLite on the data volume, so a restart does not reset them; each check-and-count is one transaction.
"""
from __future__ import annotations

import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Optional

from analyst import config
from auth import User

DB = config.DATA_DIR / "usage.db"
KINDS = ("readings", "ai")


def today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


@contextmanager
def _read():
    """A read without a write lock (the page asks for the status often)."""
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=10) if DB.exists() else None
    try:
        yield con
    finally:
        if con is not None:
            con.close()


@contextmanager
def _db():
    DB.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB, timeout=10, isolation_level=None)
    try:
        con.execute("CREATE TABLE IF NOT EXISTS usage (user TEXT, day TEXT, readings INTEGER DEFAULT 0, ai INTEGER DEFAULT 0, "
                    "usd REAL DEFAULT 0, PRIMARY KEY (user, day))")
        con.execute("CREATE TABLE IF NOT EXISTS spend (day TEXT PRIMARY KEY, usd REAL DEFAULT 0)")
        con.execute("BEGIN IMMEDIATE")
        yield con
        con.execute("COMMIT")
    except BaseException:
        if con.in_transaction:
            con.execute("ROLLBACK")
        raise
    finally:
        con.close()


def _spent(con, day: str) -> float:
    try:
        row = con.execute("SELECT usd FROM spend WHERE day = ?", (day,)).fetchone() if con else None
    except sqlite3.OperationalError:          # read-only and the table not made yet
        row = None
    return row[0] if row else 0.0


def ai_open() -> bool:
    """Whether the site's AI budget for today is not used up."""
    with _read() as con:
        return _spent(con, today()) < config.AI_DAILY_USD


def take(user: User, kind: str) -> Optional[str]:
    """Counts one request of `kind` if the user has one left today (and, for the AI, if the site's budget is not used
    up): the day it was counted on, else None."""
    assert kind in KINDS
    day = today()
    with _db() as con:
        if kind == "ai" and _spent(con, day) >= config.AI_DAILY_USD:
            return None
        con.execute("INSERT OR IGNORE INTO usage (user, day) VALUES (?, ?)", (user.id, day))
        used = con.execute(f"SELECT {kind} FROM usage WHERE user = ? AND day = ?", (user.id, day)).fetchone()[0]
        if not user.admin and used >= config.PLANS[user.plan][kind]:
            return None
        con.execute(f"UPDATE usage SET {kind} = {kind} + 1 WHERE user = ? AND day = ?", (user.id, day))
        return day


def give_back(user: User, kind: str, day: str) -> None:
    """A request that failed does not count."""
    assert kind in KINDS
    with _db() as con:
        con.execute(f"UPDATE usage SET {kind} = MAX({kind} - 1, 0) WHERE user = ? AND day = ?", (user.id, day))


def add_cost(user: User, usd: float) -> None:
    day = today()
    with _db() as con:
        con.execute("INSERT OR IGNORE INTO usage (user, day) VALUES (?, ?)", (user.id, day))
        con.execute("UPDATE usage SET usd = usd + ? WHERE user = ? AND day = ?", (usd, user.id, day))
        con.execute("INSERT INTO spend (day, usd) VALUES (?, ?) ON CONFLICT(day) DO UPDATE SET usd = usd + excluded.usd", (day, usd))


def status(user: User) -> dict:
    day = today()
    with _read() as con:
        try:
            row = con.execute("SELECT readings, ai FROM usage WHERE user = ? AND day = ?", (user.id, day)).fetchone() if con else None
        except sqlite3.OperationalError:
            row = None
    row = row or (0, 0)
    limits = config.PLANS[user.plan]
    return {k: {"used": row[i], "limit": None if user.admin else limits[k]} for i, k in enumerate(KINDS)}


# ---------------------------------------------------------------- per-IP limits (in memory)

class Limiter:
    """At most `limit` hits per key in a fixed hour window. Kept in memory: a restart forgets it, which is fine."""

    def __init__(self):
        self._hits: dict[tuple, int] = {}
        self._lock = threading.Lock()

    def hit(self, name: str, key: str, limit: int) -> bool:
        hour = int(time.time() // 3600)
        with self._lock:
            if len(self._hits) > 100_000:
                self._hits = {k: v for k, v in self._hits.items() if k[2] == hour}
            k = (name, key, hour)
            self._hits[k] = self._hits.get(k, 0) + 1
            return self._hits[k] <= limit


limiter = Limiter()
