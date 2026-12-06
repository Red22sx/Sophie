import os, tempfile
os.environ.setdefault("SOPHIA_DB_URL", f"sqlite:///{tempfile.mkdtemp()}/r.db")
import httpx
from app import models
from app.db import Base, SessionLocal, engine
from app.research.brave import SearchNotConfigured
from app.research.orchestrator import run_investigation
from app.research.planner import plan_queries

Base.metadata.create_all(engine)


class FakeSearch:  # só para testes automatizados
    name = "fake"
    def __init__(self, results=None, exc=None):
        self.results, self.exc, self.calls = results or [], exc, []
    def search(self, q):
        self.calls.append(q)
        if self.exc:
            raise self.exc
        return self.results


def make(text="Maria Silva, professora de física. Autora do artigo X"):
    with SessionLocal() as db:
        inv = models.Investigation(title="t", status="running")
        inv.messages.append(models.Message(role="user", content=text))
        db.add(inv); db.commit()
        return inv.id


def load(inv_id):
    db = SessionLocal()
    return db, db.get(models.Investigation, inv_id)


def test_planner_dedup_limit_and_sensitive():
    qs, skipped = plan_queries(["Maria Silva. maria silva; CPF 123.456.789-09; contato a@b.com; Artigo X; Outro tema; Mais um"], 3)
    assert qs == ["Maria Silva", "Artigo X", "Outro tema"]
    assert skipped == 2
    assert not any("123.456" in q or "@" in q for q in qs)


def test_success_stores_sources_without_duplicates():
    inv_id = make()
    fake = FakeSearch([{"url": "https://a.org/x", "title": "A", "snippet": "s"}])
    run_investigation(inv_id, fake)
    db, inv = load(inv_id)
    assert inv.status == "done"
    assert len(inv.sources) == 1 and inv.sources[0].domain == "a.org"  # mesma URL em várias consultas
    assert len(inv.runs) == len(fake.calls) >= 2 and inv.queries_done == inv.queries_total
    db.close()


def test_provider_failure_marks_failed_with_clear_message():
    inv_id = make()
    req = httpx.Request("GET", "https://x")
    exc = httpx.HTTPStatusError("boom", request=req, response=httpx.Response(429, request=req))
    run_investigation(inv_id, FakeSearch(exc=exc))
    db, inv = load(inv_id)
    assert inv.status == "failed" and "Todas as consultas falharam" in inv.error
    assert all(not r.ok and "429" in r.error for r in inv.runs)
    assert "boom" not in "".join(r.error for r in inv.runs)
    db.close()


def test_timeout_is_handled():
    inv_id = make()
    run_investigation(inv_id, FakeSearch(exc=httpx.ReadTimeout("t")))
    db, inv = load(inv_id)
    assert inv.status == "failed" and "Tempo esgotado" in inv.runs[0].error
    db.close()


def test_missing_key_fails_cleanly():
    inv_id = make()
    run_investigation(inv_id, FakeSearch(exc=SearchNotConfigured("x")))
    db, inv = load(inv_id)
    assert inv.status == "failed" and "não configurada" in inv.error
    db.close()


def test_only_sensitive_clues_gives_no_queries():
    inv_id = make("123.456.789-09")
    fake = FakeSearch()
    run_investigation(inv_id, fake)
    db, inv = load(inv_id)
    assert fake.calls == [] and inv.status == "failed" and inv.note
    db.close()


def test_cancel_stops_run():
    inv_id = make("a um\nb dois\nc tres")
    class Cancelling(FakeSearch):
        def search(self, q):
            with SessionLocal() as db:
                db.get(models.Investigation, inv_id).status = "cancelled"; db.commit()
            return super().search(q)
    fake = Cancelling()
    run_investigation(inv_id, fake)
    db, inv = load(inv_id)
    assert inv.status == "cancelled" and len(fake.calls) == 1
    db.close()


def test_ignores_run_when_not_running():
    inv_id = make()
    with SessionLocal() as db:
        db.get(models.Investigation, inv_id).status = "created"; db.commit()
    fake = FakeSearch()
    run_investigation(inv_id, fake)
    assert fake.calls == []
