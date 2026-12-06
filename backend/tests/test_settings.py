import json, os, tempfile
os.environ.setdefault("SOPHIA_DB_URL", f"sqlite:///{tempfile.mkdtemp()}/s.db")
import pytest
from fastapi.testclient import TestClient
from app import main, settings
from app.research.planner import plan_queries

c = TestClient(main.app)
by_key = lambda: {s["key"]: s for s in c.get("/api/settings").json()}


def test_defaults_and_metadata(monkeypatch):
    for k in ("SOPHIA_MAX_QUERIES", "SOPHIA_FETCH_PAGES", "SOPHIA_MAX_PAGES", "SOPHIA_RETAIN_FILES", "SOPHIA_MAX_UPLOAD_MB", "LLM_MODEL", "SOPHIA_SEARCH_LANG", "SOPHIA_SEARCH_COUNTRY"):
        monkeypatch.delenv(k, raising=False)
    s = by_key()
    assert set(s) == {"max_queries", "fetch_pages", "max_pages", "retain_files", "max_upload_mb", "llm_model", "search_lang", "search_country", "use_wikipedia", "wikipedia_lang", "use_openalex", "use_querido_diario", "qd_territory_id"}
    assert s["max_queries"]["value"] == 8 and s["max_queries"]["source"] == "default" and s["max_queries"]["max"] == 20
    assert s["retain_files"]["value"] is False and s["fetch_pages"]["value"] is True


def test_precedence_override_over_env_over_default(monkeypatch):
    monkeypatch.setenv("SOPHIA_MAX_QUERIES", "5")
    assert by_key()["max_queries"] | {} == by_key()["max_queries"] and by_key()["max_queries"]["source"] == "env" and by_key()["max_queries"]["value"] == 5
    assert c.put("/api/settings", json={"max_queries": 3}).status_code == 200
    assert (by_key()["max_queries"]["source"], by_key()["max_queries"]["value"]) == ("override", 3)
    assert c.delete("/api/settings/max_queries").status_code == 200
    assert (by_key()["max_queries"]["source"], by_key()["max_queries"]["value"]) == ("env", 5)


def test_invalid_env_value_falls_back_to_default(monkeypatch):
    monkeypatch.setenv("SOPHIA_MAX_QUERIES", "abc"); monkeypatch.setenv("SOPHIA_MAX_PAGES", "9999")
    s = by_key()
    assert s["max_queries"]["value"] == 8 and s["max_pages"]["value"] == 5


@pytest.mark.parametrize("body", [
    {"max_queries": 0}, {"max_queries": 21}, {"max_queries": 5.5}, {"max_queries": "muitas"}, {"max_queries": True},
    {"max_pages": -1}, {"max_pages": 99}, {"max_upload_mb": 0.5}, {"max_upload_mb": 500}, {"fetch_pages": "talvez"},
    {"llm_model": "modelo com espaço"}, {"llm_model": "x; rm -rf /"}, {"llm_model": ""}, {"llm_model": "a" * 101},
    {"search_lang": "portugues"}, {"search_lang": "p"}, {"search_country": "BRA"}, {"search_country": "B1"}, {"search_country": "x&q=1"},
])
def test_invalid_values_rejected_and_nothing_saved(body):
    before = by_key()
    assert c.put("/api/settings", json=body).status_code == 422
    assert by_key() == before


def test_update_is_atomic():
    assert c.put("/api/settings", json={"max_queries": 4, "max_pages": 99}).status_code == 422
    assert by_key()["max_queries"]["source"] != "override"          # o valor válido do mesmo pedido NÃO foi gravado


@pytest.mark.parametrize("key", ["llm_api_key", "brave_search_api_key", "LLM_API_KEY", "llm_base_url", "db_url", "rate_limit", "demo_mode"])
def test_secrets_and_unlisted_settings_cannot_be_set(key):
    r = c.put("/api/settings", json={key: "http://atacante.example"})
    assert r.status_code == 422 and "não editável" in r.json()["detail"]
    assert c.delete(f"/api/settings/{key}").status_code == 404


def test_settings_endpoint_never_exposes_keys(monkeypatch):
    monkeypatch.setenv("BRAVE_SEARCH_API_KEY", "BRAVE-SEGREDO-123"); monkeypatch.setenv("LLM_API_KEY", "LLM-SEGREDO-456")
    blob = json.dumps(c.get("/api/settings").json()) + json.dumps(c.get("/api/health").json())
    assert "SEGREDO" not in blob


def test_bool_accepts_true_false_and_strings():
    assert c.put("/api/settings", json={"retain_files": True, "fetch_pages": "false"}).status_code == 200
    s = by_key()
    assert s["retain_files"]["value"] is True and s["fetch_pages"]["value"] is False


def test_audit_records_keys_not_values():
    c.put("/api/settings", json={"llm_model": "meu-modelo-secreto-xyz"})
    rows = c.get("/api/admin/audit").json()
    mine = [r for r in rows if r["action"] == "settings_changed"]
    assert mine and "llm_model" in mine[0]["detail"] and "secreto" not in json.dumps(rows)


# ---------------- efeito real nos recursos ----------------
def test_max_queries_changes_planning():
    c.put("/api/settings", json={"max_queries": 2})
    assert settings.get("max_queries") == 2
    qs, _ = plan_queries(["a1 aaaa. b2 bbbb. c3 cccc. d4 dddd"], settings.get("max_queries"))
    assert len(qs) == 2


def test_model_name_reaches_health():
    c.put("/api/settings", json={"llm_model": "meu/modelo:v1"})
    assert c.get("/api/health").json()["llm_model"] == "meu/modelo:v1"


def test_upload_limit_and_retention_overrides_are_used(tmp_path, monkeypatch):
    import io
    from PIL import Image
    monkeypatch.setenv("SOPHIA_UPLOAD_DIR", str(tmp_path))
    i = c.post("/api/investigations", json={"title": "T", "description": "pistas"}).json()["id"]
    buf = io.BytesIO(); Image.new("RGB", (40, 40), "white").save(buf, "PNG")
    send = lambda: c.post(f"/api/investigations/{i}/files", files={"file": ("a.png", buf.getvalue(), "image/png")})
    assert send().json()["retained"] is False                       # padrão: não retém
    c.put("/api/settings", json={"retain_files": True})
    assert send().json()["retained"] is True and len(list(tmp_path.iterdir())) == 1
    assert c.get("/api/health").json()["retain_files"] is True
    c.delete(f"/api/investigations/{i}")
    assert list(tmp_path.iterdir()) == []


def test_search_lang_and_country_are_optional_and_validated():
    assert by_key()["search_lang"]["value"] == "" and by_key()["search_country"]["value"] == ""
    assert c.put("/api/settings", json={"search_lang": "pt-br", "search_country": "BR"}).status_code == 200
    assert (by_key()["search_lang"]["value"], by_key()["search_country"]["value"]) == ("pt-br", "BR")
    assert c.put("/api/settings", json={"search_lang": "", "search_country": "ALL"}).status_code == 200      # vazio volta ao padrão do provedor
    assert by_key()["search_lang"]["value"] == ""
