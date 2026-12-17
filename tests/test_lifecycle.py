"""When the app quits (its pages say they are open, and when they are closed) and the update buttons of Settings."""
import threading
import time
import types

import pytest

import server
import updater
from analyst import config
from app_client import client, stranger

A, B = "a" * 32, "b" * 32


def page():
    return client(headers={"Origin": "http://127.0.0.1:8765", "Sec-Fetch-Site": "same-origin"})


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


@pytest.fixture
def clock(monkeypatch):
    """The server's time.monotonic, moved by the test (the time module of everything else is left alone); no page
    open, nothing heard yet."""
    c = Clock()
    fake = {k: getattr(time, k) for k in dir(time) if not k.startswith("_")}
    monkeypatch.setattr(server, "time", types.SimpleNamespace(**{**fake, "monotonic": c}))
    monkeypatch.setattr(server, "_pages", {})
    monkeypatch.setattr(server, "_closed_at", None)
    monkeypatch.setattr(server, "last_seen", c.t)
    return c


def test_the_app_quits_a_few_seconds_after_its_last_page_is_closed(clock):
    p = page()
    p.get(f"/api/ping?page={A}")
    p.get(f"/api/ping?page={B}")                          # two tabs
    p.post(f"/api/bye?page={A}", json={})
    clock.t += 60
    assert not server.should_quit()                       # the other tab is still open
    p.post(f"/api/bye?page={B}", json={})
    clock.t += server.CLOSE_GRACE - 1
    assert not server.should_quit()
    clock.t += 2
    assert server.should_quit()


def test_a_reload_does_not_quit_the_app(clock):
    p = page()
    p.get(f"/api/ping?page={A}")
    p.post(f"/api/bye?page={A}", json={})                 # the page goes...
    clock.t += 1
    p.get(f"/api/ping?page={B}")                          # ...and comes back, with a new id
    clock.t += 600
    assert not server.should_quit()


def test_a_browser_that_closed_without_a_word(clock):
    page().get(f"/api/ping?page={A}")
    clock.t += config.IDLE_MINUTES * 60 - 1               # no ping since: the app waits as long as it always did
    assert not server.should_quit()
    clock.t += 2
    assert server.should_quit()


def test_a_background_tab_put_to_sleep_still_counts(clock):
    """The browser freezes a background tab for minutes; the user closes the other tab: the app stays."""
    p = page()
    p.get(f"/api/ping?page={A}")
    p.get(f"/api/ping?page={B}")                          # B, then asleep
    for _ in range(8 * 30):                               # 8 minutes, the launcher asking every 2 seconds
        clock.t += 2
        if clock.t % 60 < 2:
            p.get(f"/api/ping?page={A}")
        assert not server.should_quit()
    p.post(f"/api/bye?page={A}", json={})
    clock.t += server.CLOSE_GRACE + 5
    assert not server.should_quit()


def test_a_tab_left_open_from_before_an_update_counts(clock):
    """A page of the previous version pings without an id: closing the new tab does not quit the app under it."""
    p = page()
    p.get("/api/ping")
    p.get(f"/api/ping?page={A}")
    p.post(f"/api/bye?page={A}", json={})
    clock.t += server.CLOSE_GRACE + 5
    assert not server.should_quit()


def test_no_page_yet(clock):
    clock.t += 60                                         # the browser is still opening the first page
    assert not server.should_quit()
    clock.t += config.IDLE_MINUTES * 60
    assert server.should_quit()


def test_page_ids_are_checked_and_counted(clock):
    p = page()
    p.get("/api/ping?page=../../x")
    p.get("/api/ping")
    assert list(server._pages) == ["legacy"]                # ids that are not ids count as one page of old
    for i in range(150):
        p.get(f"/api/ping?page={i:032x}")
    assert len(server._pages) == 100
    assert stranger().get(f"/api/ping?page={A}").status_code == 401
    assert stranger().post(f"/api/bye?page={A}", json={}).status_code == 401


# ---------------------------------------------------------------- Settings: updates

@pytest.fixture
def installed(monkeypatch, tmp_path):
    """The app as the installer leaves it: ~/.filing-io/app, a release."""
    app = tmp_path / "app"
    app.mkdir()
    (app / "VERSION").write_text("v0.1.0\n")
    monkeypatch.setattr(config, "HOME", tmp_path)
    monkeypatch.setattr(server, "ROOT", app)
    monkeypatch.delenv("FILINGIO_NO_UPDATE", raising=False)
    return tmp_path


def stage(home, tag="v0.2.0"):
    new = home / "update" / "new"
    new.mkdir(parents=True)
    (new / "updater.py").write_text("")
    (home / "update" / "ready").write_text(tag)


def test_settings_shows_the_version_and_a_new_one_ready(installed):
    p = page()
    assert p.get("/api/update").json() == {"version": "v0.1.0", "auto": True, "checking": False, "latest": None,
                                           "ready": None, "error": False}
    assert p.get(f"/api/ping?page={A}").json()["update"] is None
    stage(installed)
    assert p.get("/api/update").json()["ready"] == "v0.2.0"
    assert p.get(f"/api/ping?page={A}").json()["update"] == "v0.2.0"            # the note in the bar


def test_check_for_updates_asks_github_in_the_background(installed, monkeypatch):
    asked = []
    monkeypatch.setattr(updater, "check", lambda home, app, force=False: asked.append((home, app, force)))
    r = page().post("/api/update/check", json={}).json()
    assert r["checking"] is True
    for t in threading.enumerate():
        if t.name == "update":
            t.join(5)
    assert asked == [(installed, installed / "app", True)]


def test_a_copy_that_does_not_update_itself_does_not_check(installed, monkeypatch):
    stage(installed)                                      # even with a version downloaded by another copy
    (installed / "app" / "VERSION").write_text("dev\n")
    monkeypatch.setattr(updater, "check", lambda *a, **k: pytest.fail("checked"))
    p = page()
    r = p.post("/api/update/check", json={}).json()
    assert r["auto"] is False and r["checking"] is False and r["ready"] is None
    assert p.get(f"/api/ping?page={A}").json()["update"] is None
    assert p.post("/api/update/install", json={}).status_code == 409


def test_update_now_waits_for_a_reading_and_a_check(installed, monkeypatch):
    stage(installed)
    server.QUIT.clear()
    p = page()
    monkeypatch.setattr(server, "running", lambda: 1)
    assert p.post("/api/update/install", json={}).status_code == 409             # a document is being read
    monkeypatch.setattr(server, "running", lambda: 0)
    with updater._checking:                                                      # a check may replace the download
        assert p.post("/api/update/install", json={}).status_code == 409
    assert not server.QUIT.is_set() and not server.RESTART.is_set()


def test_update_now_quits_to_install_and_reopen(installed):
    server.QUIT.clear()
    server.RESTART.clear()
    p = page()
    assert p.post("/api/update/install", json={}).status_code == 409             # nothing downloaded yet
    assert not server.QUIT.is_set()
    stage(installed)
    assert p.post("/api/update/install", json={}).status_code == 200
    assert server.QUIT.is_set() and server.RESTART.is_set()
    server.QUIT.clear()
    server.RESTART.clear()


def test_the_update_buttons_only_from_the_page(installed):
    stage(installed)
    server.QUIT.clear()
    for c in (stranger(), client(headers={"Origin": "https://evil.example", "Sec-Fetch-Site": "cross-site"})):
        assert c.post("/api/update/install", json={}).status_code in (401, 403)
        assert c.post("/api/update/check", json={}).status_code in (401, 403)
        assert c.get("/api/update").status_code in (401, 403)
    assert not server.QUIT.is_set() and not server.RESTART.is_set()


def test_settings_have_no_quit_button():
    """filing.io closes with its page: Settings has no Quit button, in any language; the installer and Update now
    still ask the app to quit through /api/quit."""
    root = server.ROOT / "web"
    assert 'id="set-quit"' not in (root / "index.html").read_text(encoding="utf-8")
    js = (root / "i18n.js").read_text(encoding="utf-8")
    assert "set_quit" not in js and "quit_done" not in js
    assert "set-quit" not in (root / "app.js").read_text(encoding="utf-8")
    server.QUIT.clear()
    try:
        assert page().post("/api/quit", json={}).status_code == 200 and server.QUIT.is_set()
    finally:
        server.QUIT.clear()
