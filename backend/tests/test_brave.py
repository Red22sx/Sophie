import os, tempfile
os.environ.setdefault("SOPHIA_DB_URL", f"sqlite:///{tempfile.mkdtemp()}/b.db")
from datetime import datetime, timezone
import httpx, pytest
from app import models, settings
from app.ai.client import LLMClient, LLMError
from app.db import Base, SessionLocal, engine
from app.research.brave import BraveSearch, SearchNotConfigured, clean_text, limit_query
from app.research.orchestrator import _safe_error, run_investigation
from app.research.planner import plan_queries

Base.metadata.create_all(engine)

BODY = {"web": {"results": [
    {"title": "Maria <strong>Silva</strong> &amp; Cia", "url": "https://a.org/x", "description": "A <strong>professora</strong> de física &quot;Maria&quot;.",
     "page_age": "2021-03-04T10:00:00", "extra_snippets": ["Outro trecho <b>útil</b>", "Mais um"]},
    {"title": "Sem descrição", "url": "https://b.org/y"},
    {"title": "Sem URL", "description": "x"},
    "lixo", {"url": ""}]}}


def brave(handler, monkeypatch=None):
    if monkeypatch: monkeypatch.setenv("BRAVE_SEARCH_API_KEY", "chave-teste")
    return BraveSearch(transport=httpx.MockTransport(handler))


def test_request_shape_matches_documented_api(monkeypatch):
    seen = {}
    def h(req):
        seen.update(url=str(req.url), key=req.headers.get("x-subscription-token"), accept=req.headers.get("accept"), params=dict(req.url.params))
        return httpx.Response(200, json=BODY)
    brave(h, monkeypatch).search("Maria Silva")
    assert seen["url"].startswith("https://api.search.brave.com/res/v1/web/search?")
    assert seen["key"] == "chave-teste" and seen["accept"] == "application/json"
    assert seen["params"] == {"q": "Maria Silva", "count": "10"}                  # sem idioma/país por padrão


def test_parsing_cleans_html_and_keeps_publication_date(monkeypatch):
    res = brave(lambda r: httpx.Response(200, json=BODY), monkeypatch).search("x")
    assert [r["url"] for r in res] == ["https://a.org/x", "https://b.org/y"]       # itens inválidos descartados
    a = res[0]
    assert a["title"] == "Maria Silva & Cia" and "<" not in a["snippet"]
    assert a["snippet"] == 'A professora de física "Maria". … Outro trecho útil … Mais um'
    assert a["published_at"] == "2021-03-04T10:00:00" and res[1]["published_at"] is None and res[1]["snippet"] == ""


@pytest.mark.parametrize("body", [{}, {"web": None}, {"web": {}}, {"web": {"results": None}}])
def test_empty_or_odd_responses(body, monkeypatch):
    assert brave(lambda r: httpx.Response(200, json=body), monkeypatch).search("x") == []


def test_lang_and_country_sent_only_when_configured(monkeypatch):
    seen = {}
    def h(req): seen.update(dict(req.url.params)); return httpx.Response(200, json={})
    monkeypatch.setenv("SOPHIA_SEARCH_LANG", "pt-br"); monkeypatch.setenv("SOPHIA_SEARCH_COUNTRY", "BR")
    brave(h, monkeypatch).search("x")
    assert seen["search_lang"] == "pt-br" and seen["country"] == "BR"


def test_query_limits_respect_documented_maximums():
    q = limit_query(" ".join(["palavra"] * 200))
    assert len(q.split()) <= 50 and len(q) <= 400
    long_clue = " ".join(["a1"] * 120)
    qs, _ = plan_queries([long_clue], 3)
    assert qs and len(qs[0].split()) <= 40 and len(qs[0]) <= 200


def test_count_is_clamped(monkeypatch):
    monkeypatch.setenv("BRAVE_SEARCH_API_KEY", "k")
    assert BraveSearch(count=500).count == 20 and BraveSearch(count=0).count == 1


def test_missing_key_raises(monkeypatch):
    monkeypatch.delenv("BRAVE_SEARCH_API_KEY", raising=False)
    with pytest.raises(SearchNotConfigured): BraveSearch().search("x")


def test_clean_text():
    assert clean_text("a&nbsp;b <strong>c</strong>\n  d &#39;e&#39;") == "a b c d 'e'" and clean_text(None) == ""


# ---------------- mensagens de erro e limite de uso ----------------
def status_error(code):
    req = httpx.Request("GET", "https://x")
    return httpx.HTTPStatusError("corpo-com-segredo", request=req, response=httpx.Response(code, request=req))


@pytest.mark.parametrize("code,needle", [(401, "BRAVE_SEARCH_API_KEY"), (403, "recusada"), (429, "Limite de uso"), (422, "recusada pelo provedor"), (500, "HTTP 500")])
def test_search_errors_are_actionable_and_safe(code, needle):
    m = _safe_error(status_error(code))
    assert needle in m and str(code) in m and "segredo" not in m


@pytest.mark.parametrize("code,needle", [(400, "modo JSON"), (401, "LLM_API_KEY"), (404, "LLM_MODEL"), (429, "limite de uso")])
def test_llm_errors_are_actionable_and_safe(code, needle, monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "segredo-llm")
    def boom(*a, **k): raise status_error(code)
    monkeypatch.setattr(httpx, "post", boom)
    with pytest.raises(LLMError) as e: LLMClient().complete_json("s", "u")
    assert needle in str(e.value) and "segredo" not in str(e.value)


def make(text="Maria Silva, professora\nUniversidade X\nArtigo Y\nProjeto Z"):
    with SessionLocal() as db:
        inv = models.Investigation(title="t", status="running")
        inv.messages.append(models.Message(role="user", content=text)); db.add(inv); db.commit(); return inv.id


def load(i):
    db = SessionLocal(); return db, db.get(models.Investigation, i)


def test_rate_limit_stops_remaining_queries_and_keeps_earlier_results():
    class S:
        name = "fake"; calls = 0
        def search(self, q):
            S.calls += 1
            if S.calls == 1: return [{"url": "https://a.org/x", "title": "A", "snippet": "s"}]
            raise status_error(429)
    i = make(); run_investigation(i, S(), fetcher=False)
    db, inv = load(i)
    assert S.calls == 2                                           # a 3ª e a 4ª consulta NÃO foram feitas
    assert inv.status == "done" and len(inv.sources) == 1
    assert "Limite de uso da busca atingido: 2 consulta(s) não foram executadas" in inv.error
    db.close()


def test_rate_limit_on_first_query_fails_with_clear_message():
    class S:
        name = "fake"
        def search(self, q): raise status_error(429)
    i = make(); run_investigation(i, S(), fetcher=False)
    db, inv = load(i)
    assert inv.status == "failed" and len(inv.runs) == 1 and "429" in inv.runs[0].error
    db.close()


def test_search_publication_date_is_stored_on_source():
    class S:
        name = "fake"
        def search(self, q): return [{"url": "https://a.org/x", "title": "A", "snippet": "s", "published_at": "2021-03-04T10:00:00"},
                                     {"url": "https://b.org/y", "title": "B", "snippet": "s", "published_at": "ontem"}]
    i = make("Maria Silva professora"); run_investigation(i, S(), fetcher=False)
    db, inv = load(i)
    by_url = {s.url: s.published_at for s in inv.sources}
    assert by_url["https://a.org/x"].replace(tzinfo=timezone.utc) == datetime(2021, 3, 4, 10, tzinfo=timezone.utc)
    assert by_url["https://b.org/y"] is None                      # data inválida é ignorada, nunca inventada
    db.close()
