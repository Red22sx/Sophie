import httpx
from fastapi.testclient import TestClient

from app import main, models, settings
from app.db import SessionLocal
from app.research.orchestrator import run_investigation
from app.research.public_sources import OpenAlexSearch, QueridoDiarioSearch, WikipediaSearch, _abstract, enabled_free_providers

c = TestClient(main.app)


def mock(payload, status=200, seen=None):
    def h(req: httpx.Request):
        if seen is not None:
            seen.append(req)
        return httpx.Response(status, json=payload)
    return httpx.MockTransport(h)


def test_wikipedia_format_and_url():
    seen = []
    p = {"query": {"search": [{"title": "Ana Maria (cantora)", "snippet": 'a <span class="searchmatch">Ana</span> &quot;nasceu&quot;', "timestamp": "2024-01-01T00:00:00Z"}]}}
    r = WikipediaSearch(transport=mock(p, seen=seen)).search("Ana Maria")
    assert r == [{"url": "https://pt.wikipedia.org/wiki/Ana_Maria_%28cantora%29", "title": "Ana Maria (cantora)",
                  "snippet": 'a Ana "nasceu"', "published_at": None}]
    assert seen[0].url.host == "pt.wikipedia.org" and "Sophia" in seen[0].headers["user-agent"]


def test_openalex_abstract_authors_and_key(monkeypatch):
    assert _abstract({"b": [1], "a": [0], "c": [2]}) == "a b c" and _abstract(None) == ""
    monkeypatch.setenv("OPENALEX_API_KEY", "k123")
    seen = []
    p = {"results": [{"id": "https://openalex.org/W1", "doi": "https://doi.org/10.1/x", "display_name": "Um <i>estudo</i>",
                      "publication_date": "2021-05-03", "abstract_inverted_index": {"Texto": [0], "curto": [1]},
                      "authorships": [{"author": {"display_name": "Ana Exemplo"}, "institutions": [{"display_name": "USP"}]}]},
                     {"id": "https://openalex.org/W2", "display_name": "Sem doi"}, {"display_name": "sem url"}]}
    r = OpenAlexSearch(transport=mock(p, seen=seen)).search("ana")
    assert len(r) == 2 and r[0]["url"] == "https://doi.org/10.1/x" and r[1]["url"] == "https://openalex.org/W2"
    assert r[0]["title"] == "Um estudo" and "Ana Exemplo (USP)" in r[0]["snippet"] and r[0]["snippet"].endswith("Texto curto")
    assert r[0]["published_at"] == "2021-05-03"
    assert seen[0].headers["authorization"] == "Bearer k123" and "api_key" not in str(seen[0].url)


def test_querido_diario_params_and_format():
    seen = []
    p = {"gazettes": [{"url": "https://x.org/a.pdf", "territory_name": "Campinas", "state_code": "SP", "date": "2023-02-01",
                       "excerpts": ["nomear <em>Ana</em> Exemplo"]}, {"territory_name": "sem url"}]}
    ad = QueridoDiarioSearch(transport=mock(p, seen=seen))
    settings.update({"qd_territory_id": "3509502"})
    r = ad.search("Ana Exemplo")
    assert r == [{"url": "https://x.org/a.pdf", "title": "Diário Oficial de Campinas/SP — 2023-02-01",
                  "snippet": "nomear Ana Exemplo", "published_at": "2023-02-01"}]
    q = dict(seen[0].url.params)
    assert q["querystring"] == "Ana Exemplo" and q["territory_ids"] == "3509502"


def test_territory_validation_and_defaults():
    assert settings.describe  # existe
    try:
        settings.update({"qd_territory_id": "123"})
        assert False
    except settings.SettingError:
        pass
    assert [p.name for p in enabled_free_providers()] == []        # conftest desliga tudo
    settings.update({"use_wikipedia": True, "use_openalex": True})
    assert [p.name for p in enabled_free_providers()] == ["wikipedia", "openalex"]


def test_http_error_propagates():
    import pytest
    with pytest.raises(httpx.HTTPStatusError):
        WikipediaSearch(transport=mock({}, status=500)).search("x")


class Fake:
    def __init__(self, name, results=None, exc=None):
        self.name, self.results, self.exc, self.calls = name, results or [], exc, []

    def search(self, q):
        self.calls.append(q)
        if self.exc:
            raise self.exc
        return self.results


def make(text="Ana Exemplo; engenheira"):
    with SessionLocal() as db:
        i = models.Investigation(title="t", status="running", mode="real")
        i.messages.append(models.Message(role="user", content=text))
        db.add(i); db.commit()
        return i.id


def test_multi_provider_merges_dedups_and_records_provider():
    a = Fake("brave", [{"url": "https://a.org/1", "title": "A", "snippet": "s"}])
    b = Fake("wikipedia", [{"url": "https://a.org/1", "title": "dup", "snippet": "s"}, {"url": "https://w.org/2", "title": "W", "snippet": "s"}])
    iid = make()
    run_investigation(iid, [a, b])
    with SessionLocal() as db:
        inv = db.get(models.Investigation, iid)
        assert inv.status == "done" and sorted(s.url for s in inv.sources) == ["https://a.org/1", "https://w.org/2"]
        runs = db.query(models.SearchRun).filter_by(investigation_id=iid).all()
        assert {r.provider for r in runs} == {"brave", "wikipedia"} and len(runs) == 4


def test_one_provider_failing_does_not_fail_investigation():
    ok = Fake("openalex", [{"url": "https://o.org/1", "title": "O", "snippet": "s"}])
    bad = Fake("wikipedia", exc=httpx.ConnectError("x"))
    iid = make()
    run_investigation(iid, [bad, ok])
    with SessionLocal() as db:
        inv = db.get(models.Investigation, iid)
        assert inv.status == "done" and len(inv.sources) == 1 and "falharam" in inv.error


def test_429_stops_only_that_provider():
    req = httpx.Request("GET", "https://x")
    lim = Fake("brave", exc=httpx.HTTPStatusError("429", request=req, response=httpx.Response(429, request=req)))
    ok = Fake("wikipedia", [{"url": "https://w.org/2", "title": "W", "snippet": "s"}])
    iid = make("primeira; segunda; terceira")
    run_investigation(iid, [lim, ok])
    assert len(lim.calls) == 1 and len(ok.calls) == 3
    with SessionLocal() as db:
        inv = db.get(models.Investigation, iid)
        assert inv.status == "done" and "brave" in inv.error


def test_start_works_without_brave_key_using_free_source(monkeypatch):
    monkeypatch.delenv("BRAVE_SEARCH_API_KEY", raising=False)
    iid = c.post("/api/investigations", json={"title": "x", "description": "pistas"}).json()["id"]
    r = c.post(f"/api/investigations/{iid}/start")
    assert r.status_code == 503 and "fonte" in r.json()["detail"].lower()
    settings.update({"use_wikipedia": True})
    started = []
    monkeypatch.setattr(main.threading, "Thread", lambda target, args, kwargs, daemon: type("T", (), {"start": lambda s: started.append(args)})())
    assert c.post(f"/api/investigations/{iid}/start").status_code == 202
    assert [p.name for p in started[0][1]] == ["wikipedia"]
