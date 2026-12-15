"""The user's settings, in one JSON file (config.SETTINGS_FILE): the AI they bring (provider, API keys, models) and
their contact for SEC. The file holds API keys, so it is readable by its owner only, and written whole (a crash never
leaves half of it). The page can change it, never read a key back (server.py).
"""
from __future__ import annotations

import json
import os
import re
import threading
import uuid

from . import config

_lock = threading.Lock()
EMAIL = re.compile(r"^[^@\s<>\"']{1,64}@[A-Za-z0-9.-]{1,190}\.[A-Za-z]{2,}$")


def load() -> dict:
    try:
        data = json.loads(config.SETTINGS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    for k in ("keys", "models"):
        if not isinstance(data.get(k), dict):
            data[k] = {}
    return data


def save(data: dict) -> None:
    f = config.SETTINGS_FILE
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f".settings-{uuid.uuid4().hex}.tmp")
    # created readable by the owner only, never world-readable even for a moment; then renamed over the old file
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(data, indent=2))
    os.replace(tmp, f)


def update(fn) -> dict:
    """Changes the settings with fn(data) under a lock; returns the new settings."""
    with _lock:
        data = load()
        fn(data)
        save(data)
        return data
