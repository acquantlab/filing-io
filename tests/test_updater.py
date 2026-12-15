"""Automatic updates (updater.py): GitHub is simulated on 127.0.0.1, uv and Python by small scripts."""
import io
import os
import sys
import tarfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import updater  # noqa: E402

posix_only = pytest.mark.skipif(os.name != "posix", reason="the fake uv and Python are shell scripts")


def archive(files: dict[str, str], top: str = "filing-io-0.2.0") -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, text in files.items():
            data = text.encode()
            info = tarfile.TarInfo(f"{top}/{name}" if top else name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


APP = {"launch.py": "# new\n", "updater.py": "# new\n", "requirements.txt": "httpx\n", "packaging/shortcuts.py": "\n"}


@pytest.fixture
def github(monkeypatch):
    """A GitHub with one release, v0.2.0, and its source archive."""
    served = {"latest": "v0.2.0", "archive": archive(APP), "hits": []}

    class Handler(BaseHTTPRequestHandler):
        def do_HEAD(self):
            served["hits"].append(self.path)
            if self.path.endswith("/releases/latest") and served["latest"]:
                self.send_response(302)
                self.send_header("Location", f"https://github.com/{updater.REPO}/releases/tag/{served['latest']}")
            else:
                self.send_response(404)
            self.end_headers()

        def do_GET(self):
            served["hits"].append(self.path)
            if self.path == f"/{updater.REPO}/archive/refs/tags/v0.2.0.tar.gz":
                self.send_response(200)
                self.end_headers()
                self.wfile.write(served["archive"])
            else:
                self.send_response(404)
                self.end_headers()

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(updater, "GITHUB", f"http://127.0.0.1:{srv.server_port}")
    monkeypatch.delenv("FILINGIO_NO_UPDATE", raising=False)
    yield served
    srv.shutdown()


def installed_app(home: Path, version: str) -> Path:
    app = home / "app"
    app.mkdir(parents=True)
    (app / "launch.py").write_text("# old\n")
    (app / "VERSION").write_text(version + "\n")
    return app


def test_the_latest_release_is_read_from_githubs_redirect(github):
    assert updater.latest() == "v0.2.0"
    github["latest"] = "v1.0;rm -rf"                     # not a version: ignored
    assert updater.latest() is None
    github["latest"] = None                              # no release yet
    assert updater.latest() is None


def test_a_new_release_is_downloaded_beside_the_app(github, tmp_path):
    app = installed_app(tmp_path, "v0.1.0")
    updater.check(tmp_path, app)
    new = tmp_path / "update" / "new"
    assert updater.ready(tmp_path) and (new / "launch.py").read_text() == "# new\n"
    assert updater.installed(new) == "v0.2.0" and (app / "launch.py").read_text() == "# old\n"   # nothing replaced yet
    # checked again within 12 hours: no request at all
    hits = len(github["hits"])
    updater.check(tmp_path, app)
    assert len(github["hits"]) == hits


@pytest.mark.parametrize("version", ["dev", "", "v0.2.0"])
def test_no_update_for_a_local_copy_or_the_same_version(github, tmp_path, version):
    app = installed_app(tmp_path, version)
    updater.check(tmp_path, app)
    assert not updater.ready(tmp_path)


def test_updates_can_be_turned_off(github, tmp_path, monkeypatch):
    monkeypatch.setenv("FILINGIO_NO_UPDATE", "1")
    updater.check(tmp_path, installed_app(tmp_path, "main"))
    assert not updater.ready(tmp_path) and not github["hits"]


def test_an_archive_that_writes_outside_its_folder_is_refused(github, tmp_path):
    github["archive"] = archive({"../../escaped.py": "x", **APP}, top="")
    updater.check(tmp_path, installed_app(tmp_path, "v0.1.0"))
    assert not updater.ready(tmp_path) and not (tmp_path / "escaped.py").exists()
    assert not list(tmp_path.parent.glob("escaped.py"))


def test_an_archive_that_is_not_filing_io_is_refused(github, tmp_path):
    github["archive"] = archive({"README.md": "something else"})
    updater.check(tmp_path, installed_app(tmp_path, "v0.1.0"))
    assert not updater.ready(tmp_path)


def fake_tools(home: Path, uv_exit: int) -> Path:
    """uv and the venv's Python, as scripts that record how they were called."""
    calls = home / "calls.txt"
    for exe, code in ((home / "uv" / "uv", uv_exit), (home / "venv" / "bin" / "python", 0)):
        exe.parent.mkdir(parents=True, exist_ok=True)
        exe.write_text(f'#!/bin/sh\necho "{exe.name} $*" >> "{calls}"\nexit {code}\n')
        exe.chmod(0o755)
    return calls


@posix_only
def test_the_update_is_installed_after_the_app_quits(github, tmp_path):
    app = installed_app(tmp_path, "v0.1.0")
    updater.check(tmp_path, app)
    calls = fake_tools(tmp_path, uv_exit=0)
    assert updater.apply(tmp_path)
    assert (app / "launch.py").read_text() == "# new\n" and updater.installed(app) == "v0.2.0"
    lines = calls.read_text().splitlines()
    assert lines[0].startswith("uv pip install") and "requirements.txt" in lines[0]      # packages before the swap
    assert lines[1].startswith("python ") and lines[1].endswith("shortcuts.py")          # the icons, refreshed
    assert not (tmp_path / "update").exists() and not (tmp_path / "app.old").exists() and not (tmp_path / "updating").exists()


@posix_only
def test_a_failed_update_leaves_the_version_in_place(github, tmp_path):
    app = installed_app(tmp_path, "v0.1.0")
    updater.check(tmp_path, app)
    fake_tools(tmp_path, uv_exit=1)                      # the packages could not be installed (offline, say)
    assert not updater.apply(tmp_path)
    assert (app / "launch.py").read_text() == "# old\n" and updater.installed(app) == "v0.1.0"
    assert not (tmp_path / "update").exists() and not (tmp_path / "updating").exists()


def test_a_start_waits_for_an_update_being_installed(tmp_path):
    lock = tmp_path / "updating"
    lock.write_text("1")
    threading.Timer(0.5, lock.unlink).start()
    t = time.time()
    updater.wait_while_updating(tmp_path)
    assert 0.4 < time.time() - t < 5
    lock.write_text("1")
    os.utime(lock, (time.time() - 3600, time.time() - 3600))      # left by a crash: not waited for
    t = time.time()
    updater.wait_while_updating(tmp_path)
    assert time.time() - t < 1


def test_check_never_raises(tmp_path, monkeypatch):
    app = installed_app(tmp_path, "v0.1.0")
    monkeypatch.setattr(updater, "latest", lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    updater.check(tmp_path, app)                         # logged, not raised: the app goes on
    assert not updater.ready(tmp_path)
