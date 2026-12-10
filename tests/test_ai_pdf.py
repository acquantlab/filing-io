"""The AI through OpenRouter (simulated HTTP), the personal AI context, and the PDF export."""
import json
import sys
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).parent))
from analyst import ai, pipeline  # noqa: E402

FIX = Path(__file__).parent / "fixtures"


@pytest.fixture
def key(monkeypatch):
    monkeypatch.setattr(ai.config, "OPENROUTER_API_KEY", "sk-or-test-1234567890")
    monkeypatch.setattr(ai.config, "AI_MODEL", "deepseek/test-model")


FIGURES = {"revenue_cur": {"label": "Revenue", "display": "$120B", "pages": [3]},
           "growth_revenue": {"label": "Revenue growth", "display": "+20.0%", "pages": [3]}}


def test_openrouter_call_is_validated(key, monkeypatch):
    from analyst import reader
    sent = {}

    def fake_post(url, headers, json, timeout):
        sent.update(url=url, headers=headers, body=json)
        content = ('```json\n{"doc_type": "10-K", "summary": "Revenue reached $120B, up 20.0%. Margins will double to 99%.",'
                   ' "sections": [], "news": [{"title": "Invented", "source": "x", "url": "https://example.com/n", "date": "", "summary": ""}]}\n```')
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}], "usage": {"cost": 0.0042}})
    monkeypatch.setattr(ai.httpx, "post", fake_post)
    r, cost = reader.contextualize("Example", {}, 0, FIGURES, web=False)
    assert sent["url"] == "https://openrouter.ai/api/v1/chat/completions" and sent["body"]["model"] == "deepseek/test-model"
    assert sent["headers"]["Authorization"] == "Bearer sk-or-test-1234567890" and "tools" not in sent["body"]
    assert sent["body"]["provider"] == {"data_collection": "deny"} and cost == 0.0042
    assert "cannot search the web" in sent["body"]["messages"][1]["content"] and r["web"] is False
    assert r["summary"] == "Revenue reached $120B, up 20.0%."           # the invented 99% is dropped
    assert r["news"] == []                                          # not searched: no "news" from the model's memory


def test_news_only_from_addresses_the_web_search_returned(key, monkeypatch):
    from analyst import reader
    content = json.dumps({"doc_type": "10-K", "summary": "Fine.", "sections": [], "news": [
        {"title": "Real", "source": "Wire", "url": "https://news.example.com/real", "date": "2026-11-02", "summary": "Shares rose."},
        {"title": "Planted", "source": "x", "url": "https://phish.example.net/login", "date": "", "summary": ""}]})
    sent = {}

    def fake_post(url, headers, json, timeout):
        sent.update(body=json)
        return httpx.Response(200, json={"choices": [{"message": {"content": content, "annotations": [
            {"type": "url_citation", "url_citation": {"url": "https://news.example.com/real", "title": "Real"}}]}}]})
    monkeypatch.setattr(ai.httpx, "post", fake_post)
    r, _ = reader.contextualize("Example", {}, 0, FIGURES, web=True)
    assert sent["body"]["tools"][0]["type"] == "openrouter:web_search"
    assert [n["url"] for n in r["news"]] == ["https://news.example.com/real"]


def test_provider_errors_stay_in_the_server_log(key, monkeypatch):
    monkeypatch.setattr(ai.httpx, "post", lambda *a, **k: httpx.Response(401, json={"error": {"message": "Incorrect API key sk-or-…"}}))
    with pytest.raises(ai.AIError) as e:
        ai.call("x", {}, web=False)
    assert "sk-or" not in str(e.value) and "Incorrect" not in str(e.value)


def test_documents_are_read_without_ai_and_the_context_is_personal(key, monkeypatch, tmp_path):
    monkeypatch.setattr(pipeline, "DOCS", tmp_path / "docs")
    import make_fixtures
    FIX.mkdir(exist_ok=True)
    (FIX / "sec_10k.htm").write_text(make_fixtures.sec(), encoding="utf-8")
    a = pipeline.run({"kind": "upload", "data": (FIX / "sec_10k.htm").read_bytes(), "lang": "en"}, "alice", lambda *_: None)
    assert "reading" not in a and a["findings"] and a["card"]
    content = json.dumps({"doc_type": "10-K", "summary": "Revenue reached $120B.", "sections": [], "news": []})
    monkeypatch.setattr(ai.httpx, "post", lambda *a, **k: httpx.Response(200, json={"choices": [{"message": {"content": content}}], "usage": {"cost": 0.01}}))
    ctx, cost = pipeline.add_context(a["id"], "alice", "My private note about the debt", False, lambda *_: None)
    assert cost == 0.01 and ctx["notes"] == "My private note about the debt"
    assert pipeline.load_context(a["id"], "alice")["summary"] == "Revenue reached $120B."
    assert pipeline.load_context(a["id"], "bob") is None                 # another user never sees it
    assert "My private note" not in (pipeline.DOCS / a["id"] / "analysis.json").read_text()


def test_pdf_report(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "DOCS", tmp_path / "docs")
    import make_fixtures
    FIX.mkdir(exist_ok=True)
    (FIX / "sec_10k.htm").write_text(make_fixtures.sec(), encoding="utf-8")
    from analyst import pdfreport
    for lang in ("en", "it"):
        a = pipeline.run({"kind": "upload", "data": (FIX / "sec_10k.htm").read_bytes(), "name": "x.htm", "lang": lang}, "tester", lambda *_: None)
        pdf = pdfreport.build(json.loads(json.dumps(a)))           # as stored on disk (string keys)
        assert pdf.startswith(b"%PDF") and len(pdf) > 3000
        import pypdfium2 as pdfium
        doc = pdfium.PdfDocument(pdf)
        text = "".join(doc[i].get_textpage().get_text_range() for i in range(len(doc)))
        assert ("Key findings" if lang == "en" else "Osservazioni chiave") in text
        assert ("$120B" if lang == "en" else "$120 mld") in text and "EXAMPLE CORP" in text
