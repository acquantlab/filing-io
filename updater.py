"""Automatic updates: filing.io follows the versions published on GitHub as releases.

While the app runs, at most every 12 hours, the launcher asks GitHub for the latest release: one request to
github.com that sends nothing about the user. A version different from the one installed is downloaded and unpacked
beside the app. When the app quits, a separate process installs it: first the packages, then the app folder is
swapped. Nothing is replaced while the app runs, because Windows locks the files of a running program. The next start
runs the new version. If anything fails, the version in place stays, and the next check tries again.

An app installed from a local copy (VERSION "dev") never updates itself; FILINGIO_NO_UPDATE=1 turns updates off.

    python updater.py --apply HOME      (launch.py starts it when it quits; it uses the standard library only)
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import ssl
import subprocess
import sys
import tarfile
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO = "acquantlab/filing-io"
GITHUB = "https://github.com"
TAG = re.compile(r"v\d+(\.\d+){1,3}")
EVERY = 12 * 3600
MAX_DOWNLOAD = 100_000_000
log = logging.getLogger("filingio.update")


def installed(app: Path) -> str:
    """The version of the app in this folder: a release tag, "main", or "dev" (a local copy); "" if unknown."""
    try:
        return (app / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _context() -> ssl.SSLContext:
    try:
        import certifi                              # the same authorities as the rest of the app (httpx)
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def latest() -> str | None:
    """The tag of the latest release, read from where github.com/…/releases/latest redirects (not the API, whose
    hourly limit a university network shares)."""
    opener = urllib.request.build_opener(_Stay, urllib.request.HTTPSHandler(context=_context()))
    req = urllib.request.Request(f"{GITHUB}/{REPO}/releases/latest", method="HEAD",
                                 headers={"User-Agent": "filing.io updater"})
    try:
        opener.open(req, timeout=15).close()
        return None                                 # no redirect: no release
    except urllib.error.HTTPError as e:
        where = e.headers.get("Location", "") if e.code in (301, 302, 303, 307, 308) else ""
    except OSError:
        return None
    m = re.search(r"/releases/tag/([^/?#]+)$", where)
    return m.group(1) if m and TAG.fullmatch(m.group(1)) else None


def _download(url: str, dest: Path) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "filing.io updater"})
    with urllib.request.urlopen(req, timeout=60, context=_context()) as r, open(dest, "wb") as f:
        size = 0
        while chunk := r.read(1 << 16):
            size += len(chunk)
            if size > MAX_DOWNLOAD:
                raise OSError("download too large")
            f.write(chunk)


def stage(home: Path, tag: str) -> None:
    """Downloads and unpacks a release into HOME/update/new, ready for apply()."""
    up = home / "update"
    if _read(up / "ready") == tag and (up / "new" / "launch.py").exists():
        return
    shutil.rmtree(up, ignore_errors=True)
    up.mkdir(parents=True)
    archive = up / "download.tar.gz"
    _download(f"{GITHUB}/{REPO}/archive/refs/tags/{tag}.tar.gz", archive)
    with tarfile.open(archive, "r:gz") as tar:
        tar.extractall(up / "unpacked", filter="data")        # no absolute paths, no "..", no links outside
    tops = [p for p in (up / "unpacked").iterdir() if p.is_dir()]
    if len(tops) != 1 or not all((tops[0] / f).is_file() for f in ("launch.py", "updater.py", "requirements.txt")):
        raise OSError("the download is not filing.io")
    (tops[0] / "VERSION").write_text(tag + "\n", encoding="utf-8")
    tops[0].rename(up / "new")
    shutil.rmtree(up / "unpacked", ignore_errors=True)
    archive.unlink()
    (up / "ready").write_text(tag, encoding="utf-8")
    log.info("version %s downloaded: it is installed when filing.io closes", tag)


def check(home: Path, app: Path) -> None:
    """Called by the launcher while the app runs; never raises."""
    try:
        current = installed(app)
        if os.environ.get("FILINGIO_NO_UPDATE") or not (current == "main" or TAG.fullmatch(current)):
            return
        state = home / "update.json"
        try:
            checked = float(json.loads(state.read_text(encoding="utf-8")).get("checked", 0))
        except (OSError, ValueError, AttributeError):
            checked = 0
        if time.time() - checked < EVERY:
            return
        tag = latest()
        state.write_text(json.dumps({"checked": time.time(), "latest": tag}), encoding="utf-8")
        if tag and tag != current:
            stage(home, tag)
    except Exception:
        log.warning("update check failed", exc_info=True)


def _read(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def ready(home: Path) -> bool:
    return bool(TAG.fullmatch(_read(home / "update" / "ready"))) and (home / "update" / "new" / "updater.py").exists()


def spawn_apply(home: Path) -> None:
    """Starts the new version's own updater, detached, to install it once this process has exited."""
    script = home / "update" / "new" / "updater.py"
    kw: dict = {"cwd": str(home), "stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if os.name == "nt":
        kw["creationflags"] = 0x00000008 | 0x00000200        # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    else:
        kw["start_new_session"] = True
    subprocess.Popen([sys.executable, str(script), "--apply", str(home)], **kw)


def wait_while_updating(home: Path, limit: float = 900) -> None:
    """A start while an update is being installed waits for it (an old lock, from a crash, is ignored)."""
    lock = home / "updating"
    end = time.time() + limit
    while time.time() < end:
        try:
            if time.time() - lock.stat().st_mtime > limit:
                return
        except OSError:
            return
        time.sleep(1)


def _venv_python(home: Path) -> Path:
    return home / "venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _rename(src: Path, dst: Path) -> None:
    for i in range(10):                                        # Windows: a scanner may hold a file for a moment
        try:
            src.rename(dst)
            return
        except PermissionError:
            if i == 9:
                raise
            time.sleep(1)


def apply(home: Path) -> bool:
    """Installs the staged version: packages first, then the app folder. Returns True when it did."""
    up, app = home / "update", home / "app"
    tag, new = _read(up / "ready"), up / "new"
    lock = home / "updating"
    lock.write_text(str(os.getpid()), encoding="utf-8")
    try:
        if not ready(home) or installed(app) == tag:
            return False
        uv = home / "uv" / ("uv.exe" if os.name == "nt" else "uv")
        env = {**os.environ, "UV_PYTHON_INSTALL_DIR": str(home / "python"), "UV_CACHE_DIR": str(home / "cache"),
               "UV_PYTHON_PREFERENCE": "only-managed", "UV_NO_CONFIG": "1"}
        env.pop("VIRTUAL_ENV", None)
        subprocess.run([str(uv), "pip", "install", "--quiet", "--python", str(_venv_python(home)),
                        "-r", str(new / "requirements.txt")], env=env, check=True, timeout=1800,
                       stdin=subprocess.DEVNULL, capture_output=True)
        old = home / "app.old"
        shutil.rmtree(old, ignore_errors=True)
        _rename(app, old)
        try:
            _rename(new, app)
        except OSError:
            _rename(old, app)
            raise
        shutil.rmtree(old, ignore_errors=True)
        subprocess.run([str(_venv_python(home)), str(app / "packaging" / "shortcuts.py")], timeout=300,
                       stdin=subprocess.DEVNULL, capture_output=True)            # new icons, if they changed
        log.info("updated to %s", tag)
        return True
    except Exception:
        log.exception("the update to %s failed: the version in place stays", tag)
        return False
    finally:
        shutil.rmtree(up, ignore_errors=True)
        lock.unlink(missing_ok=True)


if __name__ == "__main__" and len(sys.argv) == 3 and sys.argv[1] == "--apply":
    target = Path(sys.argv[2])
    logging.basicConfig(filename=target / "filing-io.log", level=logging.INFO, encoding="utf-8",
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    time.sleep(3)                   # the launcher exits first: Windows locks the files of a running program
    apply(target)
