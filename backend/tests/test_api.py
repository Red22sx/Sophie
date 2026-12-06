import os, tempfile
os.environ["SOPHIA_DB_URL"] = f"sqlite:///{tempfile.mkdtemp()}/t.db"
from fastapi.testclient import TestClient
from app.main import app
from app.research.brave import BraveSearch, SearchNotConfigured
import pytest

c = TestClient(app)

def test_health():
    assert c.get("/api/health").json()["status"] == "ok"

def test_create_get_delete():
    r = c.post("/api/investigations", json={"title": "T", "description": "pistas"})
    assert r.status_code == 201
    i = r.json()["id"]
    assert c.get(f"/api/investigations/{i}").json()["messages"][0]["content"] == "pistas"
    assert c.delete(f"/api/investigations/{i}").status_code == 204
    assert c.get(f"/api/investigations/{i}").status_code == 404

def test_validation():
    assert c.post("/api/investigations", json={"title": "", "description": "x"}).status_code == 422

def test_timeline_unknown_dates_last():
    i = c.post("/api/investigations", json={"title": "T", "description": "x"}).json()["id"]
    assert c.get(f"/api/investigations/{i}/timeline").json() == []

def test_search_without_key_fails_cleanly(monkeypatch):
    monkeypatch.delenv("BRAVE_SEARCH_API_KEY", raising=False)
    with pytest.raises(SearchNotConfigured):
        BraveSearch().search("x")


def test_start_without_key_returns_503(monkeypatch):
    monkeypatch.delenv("BRAVE_SEARCH_API_KEY", raising=False)
    i = c.post("/api/investigations", json={"title": "T", "description": "x pistas"}).json()["id"]
    r = c.post(f"/api/investigations/{i}/start")
    assert r.status_code == 503 and "BRAVE_SEARCH_API_KEY" in r.json()["detail"]
    assert c.get(f"/api/investigations/{i}/status").json()["status"] == "created"


def test_start_conflict_and_status(monkeypatch):
    monkeypatch.setenv("BRAVE_SEARCH_API_KEY", "fake-key")
    monkeypatch.setattr("app.main.run_investigation", lambda *a, **k: None)
    i = c.post("/api/investigations", json={"title": "T", "description": "x pistas"}).json()["id"]
    assert c.post(f"/api/investigations/{i}/start").status_code == 202
    assert c.post(f"/api/investigations/{i}/start").status_code == 409
    assert c.get(f"/api/investigations/{i}/status").json()["status"] == "running"
    assert c.post(f"/api/investigations/{i}/cancel").json()["status"] == "cancelled"


def test_status_404():
    assert c.get("/api/investigations/99999/status").status_code == 404
