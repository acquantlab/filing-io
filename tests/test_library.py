"""The Library: every document read on this computer, a private one only for its owner; removing one; the sweep
leaves the saved questions to the AI alone. No network."""
import json
import os
import time

import pytest

import make_fixtures
import make_s1
import server
from analyst import config, pipeline
from app_client import client, stranger


def page():
    return client(headers={"Origin": "http://127.0.0.1:8765", "Sec-Fetch-Site": "same-origin"})


@pytest.fixture
def docs(monkeypatch, tmp_path):
    monkeypatch.setattr(pipeline, "DOCS", tmp_path / "docs")
    mine = pipeline.run({"kind": "upload", "data": make_fixtures.sec().encode(), "lang": "en"}, server.USER, lambda *_: None)
    theirs = pipeline.run({"kind": "upload", "data": make_s1.s1().encode(), "lang": "en"}, "someone-else", lambda *_: None)
    return mine, theirs


def test_the_library_lists_this_users_documents_newest_first(docs):
    mine, theirs = docs
    items = pipeline.library(server.USER)
    assert [i["id"] for i in items] == [mine["id"]]
    it = items[0]
    assert set(it) == {"id", "title", "subtitle", "kind", "lang", "private", "read", "comparable"}
    assert it["comparable"] is True and it["private"] is True and it["read"].startswith(str(time.gmtime().tm_year))
    assert [i["id"] for i in pipeline.library("someone-else")] == [theirs["id"]]


def test_public_documents_are_everyones_and_newest_come_first(docs):
    mine, _ = docs
    a = {**pipeline.load(mine["id"]), "id": "f" * 16, "private": False, "title": "Public Co"}
    a.pop("owner", None)
    (pipeline.DOCS / a["id"]).mkdir()
    (pipeline.DOCS / a["id"] / "analysis.json").write_text(json.dumps(a))
    old = time.time() - 3600
    os.utime(pipeline.DOCS / mine["id"] / "analysis.json", (old, old))
    assert [i["id"] for i in pipeline.library(server.USER)] == ["f" * 16, mine["id"]]
    assert [i["id"] for i in pipeline.library("someone-else")][0] == "f" * 16


def test_only_the_owner_removes_a_private_document(docs):
    mine, theirs = docs
    assert pipeline.remove(theirs["id"], server.USER) is False and (pipeline.DOCS / theirs["id"]).exists()
    assert pipeline.remove(mine["id"], server.USER) is True and not (pipeline.DOCS / mine["id"]).exists()
    assert pipeline.remove("../../etc", server.USER) is False


def test_uploads_and_saved_questions_are_not_documents_and_survive_the_sweep(docs):
    asks = pipeline.DOCS / "asks"
    asks.mkdir()
    (asks / ("a" * 16 + ".json")).write_text("{}")
    old = time.time() - (config.KEEP_PRIVATE_DAYS + 1) * 86400
    stale = asks / ("b" * 16 + ".json")
    stale.write_text("{}")
    os.utime(stale, (old, old))
    os.utime(asks, (old, old))
    assert all(i["id"] not in ("asks", "uploads") for i in pipeline.library(server.USER))
    pipeline.sweep()
    assert (asks / ("a" * 16 + ".json")).exists() and not stale.exists()


def test_library_endpoints(docs):
    mine, theirs = docs
    c = page()
    assert [i["id"] for i in c.get("/api/library").json()["items"]] == [mine["id"]]
    assert c.post("/api/library/remove", json={"id": theirs["id"]}).status_code == 404
    assert c.post("/api/library/remove", json={"id": mine["id"]}).json() == {"ok": True}
    assert c.get("/api/library").json()["items"] == []


def test_library_endpoints_answer_only_the_apps_own_page(docs):
    mine, _ = docs
    assert stranger().get("/api/library").status_code == 401
    evil = client(headers={"Origin": "https://evil.example", "Sec-Fetch-Site": "cross-site"})
    assert evil.post("/api/library/remove", json={"id": mine["id"]}).status_code == 403
    assert (pipeline.DOCS / mine["id"]).exists()
