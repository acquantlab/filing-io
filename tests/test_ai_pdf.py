"""The AI the user brings (simulated: HTTP for OpenRouter, the SDK for Claude, the command-line tools), the personal
AI context, and the PDF export."""
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).parent))
from analyst import ai, pipeline  # noqa: E402

FIX = Path(__file__).parent / "fixtures"
SCHEMA = {"type": "object", "properties": {"summary": {"type": "string"}}, "required": ["summary"]}


@pytest.fixture
def key(monkeypatch):
    ai.choose("openrouter", key="sk-or-test-1234567890", model="deepseek/test-model")


FIGURES = {"revenue_cur": {"label": "Revenue", "display": "$120B", "pages": [3]},
           "growth_revenue": {"label": "Revenue growth", "display": "+20.0%", "pages": [3]}}


def test_openrouter_call_is_validated(key, monkeypatch):
    from analyst import reader
    sent = {}

    def fake_post(url, headers, json, timeout):
        sent.update(url=url, headers=headers, body=json)
        content = ('```json\n{"doc_type": "10-K", "summary": "Revenue reached $120B, up 20.0%. Margins will double to 99%.",'
                   ' "sections": [], "news": [{"title": "Invented", "source": "x", "url": "https://example.com/n", "date": "", "summary": ""}]}\n```')
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})
    monkeypatch.setattr(ai.httpx, "post", fake_post)
    r = reader.contextualize("Example", {}, 0, FIGURES, web=False)
    assert sent["url"] == "https://openrouter.ai/api/v1/chat/completions" and sent["body"]["model"] == "deepseek/test-model"
    assert sent["headers"]["Authorization"] == "Bearer sk-or-test-1234567890" and "tools" not in sent["body"]
    assert sent["body"]["provider"] == {"data_collection": "deny"}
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
    r = reader.contextualize("Example", {}, 0, FIGURES, web=True)
    assert sent["body"]["tools"][0]["type"] == "openrouter:web_search"
    assert [n["url"] for n in r["news"]] == ["https://news.example.com/real"]


def test_a_key_in_a_providers_error_is_masked(key, monkeypatch):
    monkeypatch.setattr(ai.httpx, "post", lambda *a, **k: httpx.Response(
        401, json={"error": {"message": "Incorrect API key sk-or-v1-abcdef0123456789abcdef"}}))
    with pytest.raises(ai.AIError) as e:
        ai.call("x", SCHEMA)
    assert "401" in str(e.value) and "abcdef0123456789" not in str(e.value)


class FakeStream:
    def __init__(self, final):
        self.final = final

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def get_final_message(self):
        return self.final


def fake_anthropic(monkeypatch, finals):
    import anthropic
    made, calls = [], []

    class Client:
        def __init__(self, **kw):
            made.append(kw)
            self.beta = SimpleNamespace(messages=SimpleNamespace(stream=self.stream))

        def stream(self, **params):
            calls.append(params)
            return FakeStream(finals.pop(0))
    monkeypatch.setattr(anthropic, "Anthropic", Client)
    return made, calls


def text(t):
    return SimpleNamespace(type="text", text=t, citations=None)


def test_claude_api_with_a_key(monkeypatch):
    ai.choose("anthropic", key="sk-ant-api03-test-0123456789")
    made, calls = fake_anthropic(monkeypatch, [SimpleNamespace(stop_reason="end_turn", content=[text('{"summary": "ok"}')])])
    assert ai.call("prompt", SCHEMA) == {"summary": "ok"}
    p = calls[0]
    assert made[0]["api_key"] == "sk-ant-api03-test-0123456789" and p["model"] == "claude-opus-5-5"
    assert p["output_config"] == {"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}}
    assert p["fallbacks"] == "default" and p["betas"] == ["server-side-fallback-2026-07-01"] and "tools" not in p
    assert p["messages"] == [{"role": "user", "content": "prompt"}]


def test_claude_api_signed_in_searches_and_resumes_a_paused_turn(monkeypatch):
    monkeypatch.setattr(ai, "_ant_signed_in", lambda: True)         # `ant auth login`: no key in the app at all
    ai.choose("anthropic")
    hit = SimpleNamespace(type="web_search_tool_result", content=[SimpleNamespace(url="https://news.example.com/a")], citations=None)
    made, calls = fake_anthropic(monkeypatch, [
        SimpleNamespace(stop_reason="pause_turn", content=[hit]),
        SimpleNamespace(stop_reason="end_turn", content=[text('{"summary": "with news"}')])])
    out = ai.call("prompt", SCHEMA, web=True)
    assert out == {"summary": "with news", "_search_urls": ["https://news.example.com/a"]}
    assert "api_key" not in made[0]                                  # the SDK finds the sign-in by itself
    assert calls[0]["tools"][0]["type"] == "web_search_20260318" and "format" not in calls[0]["output_config"]
    assert calls[1]["messages"][1] == {"role": "assistant", "content": [hit]}     # the paused turn goes on


def test_claude_api_refusal_and_bad_key(monkeypatch):
    import anthropic
    ai.choose("anthropic", key="sk-ant-api03-test-0123456789")
    fake_anthropic(monkeypatch, [SimpleNamespace(stop_reason="refusal", content=[])])
    with pytest.raises(ai.AIError, match="declined"):
        ai.call("prompt", SCHEMA)

    class Bad:
        def __init__(self, **kw):
            req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
            raise anthropic.AuthenticationError("bad key sk-ant-api03-test-0123456789", response=httpx.Response(401, request=req), body=None)
    monkeypatch.setattr(anthropic, "Anthropic", Bad)
    with pytest.raises(ai.AIError) as e:
        ai.call("prompt", SCHEMA)
    assert "invalid API key" in str(e.value) and "0123456789" not in str(e.value)


def test_a_subscription_runs_the_tool_with_nothing_but_the_question(monkeypatch):
    monkeypatch.setattr(ai, "cli_path", lambda pid: "/usr/local/bin/claude")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-api03-would-bill-the-api")
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-v1-other")
    ai.choose("claude_code", model="sonnet")
    seen = {}

    def run(args, **kw):
        seen.update(args=args, **kw)
        return subprocess.CompletedProcess(args, 0, json.dumps({"is_error": False, "structured_output": {"summary": "sub"}}), "")
    monkeypatch.setattr(ai.subprocess, "run", run)
    assert ai.call("THE DOCUMENT TEXT", SCHEMA) == {"summary": "sub"}
    a = seen["args"]
    assert a[a.index("--tools") + 1] == "" and "--strict-mcp-config" in a and "--no-session-persistence" in a
    assert a[a.index("--model") + 1] == "sonnet" and not any("THE DOCUMENT" in x for x in a)
    assert seen["input"] == "THE DOCUMENT TEXT" and "filingio-ai-" in seen["cwd"]
    assert "ANTHROPIC_API_KEY" not in seen["env"] and "OPENROUTER_API_KEY" not in seen["env"]
    assert not ai.can_search()                                      # no news from a subscription: no addresses to check


def test_codex_runs_read_only(monkeypatch):
    monkeypatch.setattr(ai, "cli_path", lambda pid: "/usr/local/bin/codex")
    ai.choose("codex")
    seen = {}

    def run(args, **kw):
        seen.update(args=args, **kw)
        Path(args[args.index("-o") + 1]).write_text('{"summary": "codex"}')
        return subprocess.CompletedProcess(args, 0, "", "")
    monkeypatch.setattr(ai.subprocess, "run", run)
    assert ai.call("doc", SCHEMA) == {"summary": "codex"}
    a = seen["args"]
    assert a[a.index("--sandbox") + 1] == "read-only" and a[-1] == "-" and "doc" in seen["input"]


def test_no_ai_chosen_or_not_ready():
    assert not ai.available()
    with pytest.raises(ai.AIError):
        ai.call("x", SCHEMA)
    ai.choose("openrouter")                                         # chosen, but no key
    assert not ai.available() and ai.status()["chosen"] == "openrouter" and ai.status()["active"] is None
    ai.choose("claude_code")                                        # chosen, but not installed
    assert not ai.available()


def test_documents_are_read_without_ai_and_the_context_is_personal(key, monkeypatch, tmp_path):
    monkeypatch.setattr(pipeline, "DOCS", tmp_path / "docs")
    import make_fixtures
    FIX.mkdir(exist_ok=True)
    (FIX / "sec_10k.htm").write_text(make_fixtures.sec(), encoding="utf-8")
    a = pipeline.run({"kind": "upload", "data": (FIX / "sec_10k.htm").read_bytes(), "lang": "en"}, "alice", lambda *_: None)
    assert "reading" not in a and a["findings"] and a["card"]
    content = json.dumps({"doc_type": "10-K", "summary": "Revenue reached $120B.", "sections": [], "news": []})
    monkeypatch.setattr(ai.httpx, "post", lambda *a, **k: httpx.Response(200, json={"choices": [{"message": {"content": content}}]}))
    ctx = pipeline.add_context(a["id"], "alice", "My private note about the debt", False, lambda *_: None)
    assert ctx["notes"] == "My private note about the debt" and ctx["by"].startswith("OpenRouter")
    assert pipeline.load_context(a["id"], "alice")["summary"] == "Revenue reached $120B."
    assert pipeline.load_context(a["id"], "bob") is None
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
