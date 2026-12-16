"""Automatic updates: filing.io follows the versions published on GitHub as releases.

While the app runs, at most every 12 hours, the launcher asks GitHub for the latest release: one request to
github.com that sends nothing about the user. Settings, Check for updates, asks at once. A version different from the
one installed is downloaded and unpacked beside the app. When the app quits, a separate process installs it: first the
packages, then the app folder is swapped. Nothing is replaced while the app runs, because Windows locks the files of a
running program. The next start runs the new version; after Settings, Update now, the installer starts it itself. If
anything fails, the version in place stays, and the next check tries again.

Only the app the installer put in HOME/app updates itself: not a local copy (VERSION "dev"), and not with
FILINGIO_NO_UPDATE=1.

    python updater.py --apply HOME [--restart]     (launch.py starts it when it quits; standard library only)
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
import threading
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
_checking = threading.Lock()                        # one check at a time: the launcher's and the page's


def installed(app: Path) -> str:
    """The version of the app in this folder: a release tag, "main", or "dev" (a local copy); "" if unknown."""
    try:
        return (app / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def enabled(home: Path, app: Path) -> bool:
    """Whether this app updates itself: installed by the installer (a release or main), and updates not turned off."""
    current = installed(app)
    return not os.environ.get("FILINGIO_NO_UPDATE") and (current == "main" or bool(TAG.fullmatch(current))) \
        and app.resolve() == (home / "app").resolve()


def _context() -> ssl.SSLContext:
    try:
        import certifi                              # the same authorities as the rest of the app (httpx)
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def latest(strict: bool = False) -> str | None:
    """The tag of the latest release, read from where github.com/…/releases/latest redirects (not the API, whose
    hourly limit a university network shares). None when there is none; when GitHub cannot be reached, None too, or
    the error if strict."""
    opener = urllib.request.build_opener(_Stay, urllib.request.HTTPSHandler(context=_context()))
    req = urllib.request.Request(f"{GITHUB}/{REPO}/releases/latest", method="HEAD",
                                 headers={"User-Agent": "filing.io updater"})
    try:
        opener.open(req, timeout=15).close()
        return None                                 # no redirect: no release
    except urllib.error.HTTPError as e:
        where = e.headers.get("Location", "") if e.code in (301, 302, 303, 307, 308) else ""
    except OSError:
        if strict:
            raise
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


def check(home: Path, app: Path, force: bool = False) -> None:
    """Called by the launcher while the app runs (at most every 12 hours), and by Settings, Check for updates (force).
    Never raises; a check already running is not doubled."""
    if not _checking.acquire(blocking=False):
        return
    try:
        if not enabled(home, app):
            return
        if not force and time.time() - float(_state(home).get("checked") or 0) < EVERY:
            return
        try:
            tag = latest(strict=True)
        except OSError:
            _save(home, {"checked": time.time(), "latest": None, "error": True})
            return
        _save(home, {"checked": time.time(), "latest": tag})
        if tag and tag != installed(app):
            stage(home, tag)
    except Exception:
        log.warning("update check failed", exc_info=True)
        _save(home, {**_state(home), "error": True})
    finally:
        _checking.release()


def _state(home: Path) -> dict:
    try:
        d = json.loads((home / "update.json").read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(home: Path, d: dict) -> None:
    try:
        (home / "update.json").write_text(json.dumps(d), encoding="utf-8")
    except OSError:
        pass


def status(home: Path, app: Path) -> dict:
    """What Settings shows: the version installed, whether it updates itself, and how the last check went."""
    d = _state(home)
    auto = enabled(home, app)
    return {"version": installed(app) or "dev", "auto": auto, "checking": _checking.locked(),
            "latest": d.get("latest") if isinstance(d.get("latest"), str) else None,
            "ready": ready_tag(home) if auto else None, "error": d.get("error") is True}


def _read(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def ready(home: Path) -> bool:
    return bool(TAG.fullmatch(_read(home / "update" / "ready"))) and (home / "update" / "new" / "updater.py").exists()


def ready_tag(home: Path) -> str | None:
    """The version downloaded and waiting to be installed, if any."""
    return _read(home / "update" / "ready") if ready(home) else None


def _detached(home: Path) -> dict:
    """A process that outlives the one starting it, with no window and no terminal."""
    kw: dict = {"cwd": str(home), "stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if os.name == "nt":
        kw["creationflags"] = 0x00000008 | 0x00000200        # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    else:
        kw["start_new_session"] = True
    return kw


def spawn_apply(home: Path, restart: bool = False) -> None:
    """Starts the new version's own updater, detached, to install it once this process has exited; with restart
    (Update now), it then opens filing.io again."""
    script = home / "update" / "new" / "updater.py"
    restart = restart and "--restart" in _read(script)      # an updater older than Update now takes two arguments only
    subprocess.Popen([sys.executable, str(script), "--apply", str(home)] + (["--restart"] if restart else []),
                     **_detached(home))


REOPEN_WAIT = 120                  # the first start of a new version can be slow (Windows scans the new files)


def _relaunch(home: Path) -> None:
    """Starts the app in place (the new version, or the old one if the update failed), as its icon does, and waits
    until it is running (it writes HOME/port), at most REOPEN_WAIT seconds. Meanwhile the update's lock is still there:
    an icon clicked now waits for it and then finds this app, instead of starting a second one."""
    py = _venv_python(home)
    if os.name == "nt" and (py.parent / "pythonw.exe").exists():
        py = py.parent / "pythonw.exe"                          # no console window
    start = time.time()
    try:
        subprocess.Popen([str(py), str(home / "app" / "launch.py"), "--reopen"], **_detached(home))
    except OSError:
        log.exception("filing.io could not be started again")
        return
    while time.time() - start < REOPEN_WAIT:
        try:
            if (home / "port").stat().st_mtime >= start - 2:
                return
        except OSError:
            pass
        time.sleep(0.5)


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


def apply(home: Path, restart: bool = False) -> bool:
    """Installs the staged version: packages first, then the app folder. Returns True when it did. With restart, the
    app is started again afterwards, whether the update worked or not."""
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
        try:
            if restart:
                _relaunch(home)
        finally:
            lock.unlink(missing_ok=True)


if __name__ == "__main__" and len(sys.argv) in (3, 4) and sys.argv[1] == "--apply":
    target = Path(sys.argv[2])
    logging.basicConfig(filename=target / "filing-io.log", level=logging.INFO, encoding="utf-8",
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    # the lock first: an icon clicked while the launcher exits waits for the update instead of starting the old app
    (target / "updating").write_text(str(os.getpid()), encoding="utf-8")
    time.sleep(3)                   # the launcher exits first: Windows locks the files of a running program
    apply(target, restart=sys.argv[3:] == ["--restart"])        # it removes the lock when done
