"""Download of the original filing behind a search result (no network: sources are simulated)."""
from fastapi.testclient import TestClient

import server
from analyst import sources


def test_original_sec(monkeypatch, signed_in):
    monkeypatch.setattr(sources, "sec_latest", lambda q: {"url": "https://www.sec.gov/Archives/edgar/data/1/2/acme-20251231.htm",
                                                           "ticker": "ACME", "form": "10-K", "period": "2025-12-31"})
    monkeypatch.setattr(sources, "fetch", lambda url, **k: b"<html>10-K</html>")
    client = TestClient(server.app, headers=signed_in())
    r = client.get("/api/original", params={"query": "ACME"})
    assert r.status_code == 200 and r.content == b"<html>10-K</html>"
    assert 'filename="ACME-10-K-2025-12-31.htm"' in r.headers["content-disposition"]
    assert r.headers["content-security-policy"].startswith("sandbox")       # opened in a tab, it runs nothing
    assert TestClient(server.app).get("/api/original", params={"query": "ACME"}).status_code == 401


def test_original_error(monkeypatch, signed_in):
    def boom(q):
        raise sources.SourceError("No SEC company found")
    monkeypatch.setattr(sources, "sec_latest", boom)
    r = TestClient(server.app, headers=signed_in()).get("/api/original", params={"query": "ZZZ"})
    assert r.status_code == 502 and "No SEC company" in r.json()["detail"]
