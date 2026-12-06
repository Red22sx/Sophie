"""Fluxo completo (busca -> IA -> verificação -> persistência -> reinício -> exclusão) com provedores FALSOS.
Os adaptadores reais de Brave/IA só são exercitados com chaves reais; aqui o objetivo é provar o encadeamento."""
import json, os, sys, tempfile, time
os.environ.setdefault("SOPHIA_DB_URL", f"sqlite:///{tempfile.mkdtemp()}/e2e.db")
import subprocess
from fastapi.testclient import TestClient
from app import main
from app.db import engine

DB = engine.url.database      # o banco que o app REALMENTE está usando neste processo

c = TestClient(main.app)
BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class FakeBrave:
    name = "brave"
    def configured(self): return True
    def search(self, q):
        return [{"url": "https://uni.edu.br/maria", "title": "Maria Silva", "snippet": "Maria Silva é professora de física na Universidade X desde 2015."},
                {"url": "https://jornal.com/maria", "title": "Perfil", "snippet": "Maria Silva é professora de física na Universidade X."}]


class FakeLLM:
    model = "fake"
    def configured(self): return True
    def complete_json(self, system, user):
        q = "professora de física na Universidade X"
        return json.dumps({"claims": [
            {"source_index": 0, "kind": "profile", "field": "atuacao", "text": "Professora de física na Universidade X", "quote": q, "event_date": None},
            {"source_index": 1, "kind": "profile", "field": "atuacao", "text": "Professora de física na Universidade X", "quote": q, "event_date": None},
            {"source_index": 0, "kind": "event", "field": None, "text": "Começou na Universidade X", "quote": q + " desde 2015", "event_date": "2015"}]})


def wait_done(i):
    for _ in range(100):
        s = c.get(f"/api/investigations/{i}/status").json()
        if s["status"] != "running":
            return s
        time.sleep(0.1)
    raise AssertionError("pesquisa não terminou")


def test_full_flow_with_restart_and_delete(monkeypatch):
    monkeypatch.setattr(main, "BraveSearch", FakeBrave)
    monkeypatch.setattr(main, "LLMClient", FakeLLM)
    i = c.post("/api/investigations", json={"title": "Maria", "description": "Maria Silva professora de física"}).json()["id"]
    c.post(f"/api/investigations/{i}/messages", json={"content": "Trabalha na Universidade X"})
    assert c.post(f"/api/investigations/{i}/start").status_code == 202
    s = wait_done(i)
    assert s["status"] == "done" and s["sources"] == 2 and s["queries_done"] == s["queries_total"] >= 1

    prof = c.get(f"/api/investigations/{i}/profile").json()
    tl = c.get(f"/api/investigations/{i}/timeline").json()
    assert [(p["key"], p["status"]) for p in prof] == [("atuacao", "confirmado")]    # 2 sites independentes
    assert tl[0]["date"] == "2015" and tl[0]["precision"] == "year" and tl[0]["source_url"].startswith("https://")
    assert {x["domain"] for x in c.get(f"/api/investigations/{i}/sources").json()} == {"uni.edu.br", "jornal.com"}

    # ---- reinício do servidor: processo novo, mesmo banco ----
    code = ("import json; from fastapi.testclient import TestClient; from app.main import app; c = TestClient(app); "
            f"i={i}; print(json.dumps([c.get(f'/api/investigations/{{i}}/status').json()['status'], "
            "len(c.get(f'/api/investigations/{i}/profile').json()), len(c.get(f'/api/investigations/{i}/timeline').json()), "
            "len(c.get(f'/api/investigations/{i}/sources').json())]))")
    env = {**os.environ, "SOPHIA_DB_URL": f"sqlite:///{DB}"}
    r = subprocess.run([sys.executable, "-c", code], cwd=BACKEND, env=env, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-600:]
    assert json.loads(r.stdout.strip().splitlines()[-1]) == ["done", 1, 1, 2]       # tudo recuperado

    assert c.delete(f"/api/investigations/{i}").status_code == 204
    for sub in ("", "/profile", "/timeline", "/sources", "/status", "/files"):
        assert c.get(f"/api/investigations/{i}{sub}").status_code == 404
    import sqlite3
    con = sqlite3.connect(DB)
    for t in ("sources", "claims", "timeline_events", "profile_fields", "search_runs", "messages"):
        assert con.execute(f"select count(*) from {t} where investigation_id=?", (i,)).fetchone()[0] == 0   # nada órfão


def test_interrupted_run_is_recovered_on_restart():
    from app import models
    from app.db import SessionLocal
    with SessionLocal() as db:
        inv = models.Investigation(title="t", status="running"); db.add(inv); db.commit(); i = inv.id
    code = f"from fastapi.testclient import TestClient; from app.main import app; print(TestClient(app).get('/api/investigations/{i}/status').json()['status'])"
    env = {**os.environ, "SOPHIA_DB_URL": f"sqlite:///{DB}"}
    r = subprocess.run([sys.executable, "-c", code], cwd=BACKEND, env=env, capture_output=True, text=True, timeout=120)
    assert r.stdout.strip().splitlines()[-1] == "failed"
