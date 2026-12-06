import json, logging, os, sqlite3, subprocess, sys, tempfile
os.environ.setdefault("SOPHIA_DB_URL", f"sqlite:///{tempfile.mkdtemp()}/h.db")
import pytest
from fastapi.testclient import TestClient
from app import main, models
from app.db import SessionLocal
from app.research.orchestrator import run_investigation
from app.security.ratelimit import RateLimiter
from app.security.urls import UnsafeURL, assert_safe_fetch_url, public_http_url

c = TestClient(main.app)
BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TABLES = {"investigations", "messages", "sources", "claims", "timeline_events", "profile_fields",
          "search_runs", "uploaded_files", "audit_logs", "alembic_version"}


def sub(code: str, db_path: str) -> str:
    env = {**os.environ, "SOPHIA_DB_URL": f"sqlite:///{db_path}"}
    r = subprocess.run([sys.executable, "-c", code], cwd=BACKEND, env=env, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-800:]
    return r.stdout.strip().splitlines()[-1]


# ---------- Alembic ----------
def test_fresh_database_is_created_by_migrations(tmp_path):
    db = str(tmp_path / "new.db")
    sub("from app.migrate import run_migrations; run_migrations(); print('ok')", db)
    got = {r[0] for r in sqlite3.connect(db).execute("select name from sqlite_master where type='table'")}
    assert TABLES <= got
    assert sqlite3.connect(db).execute("select version_num from alembic_version").fetchone()[0] == "0002"


def test_legacy_database_is_completed_and_stamped(tmp_path):
    db = str(tmp_path / "old.db")
    con = sqlite3.connect(db)      # esquema da Etapa 1, sem colunas/tabelas novas
    con.execute("create table investigations (id integer primary key, title varchar(200), status varchar(20), mode varchar(10), created_at datetime)")
    con.execute("insert into investigations values (1,'Antiga','done','real','2026-10-20 10:00:00')"); con.commit(); con.close()
    sub("from app.migrate import run_migrations; run_migrations(); run_migrations(); print('ok')", db)   # 2x: idempotente
    con = sqlite3.connect(db)
    assert TABLES <= {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
    assert con.execute("select title, queries_total from investigations").fetchone() == ("Antiga", 0)


# ---------- limite de requisições ----------
def test_rate_limiter_window(monkeypatch):
    monkeypatch.setenv("SOPHIA_RATE_LIMIT_PER_MIN", "24")        # general 24, upload 2, start 1
    rl = RateLimiter()
    assert [rl.check("ip", "start", now=0) for _ in range(2)][0] == 0
    assert rl.check("ip", "start", now=1) > 0                     # 2ª chamada no mesmo minuto é barrada
    assert rl.check("outro", "start", now=1) == 0                 # outro IP não é afetado
    assert rl.check("ip", "start", now=61) == 0                   # janela expira


def test_api_returns_429_with_retry_after(monkeypatch):
    monkeypatch.setenv("SOPHIA_RATE_LIMIT_PER_MIN", "12")
    monkeypatch.setattr(main, "limiter", RateLimiter())
    codes = [c.get("/api/health").status_code for _ in range(14)]
    assert codes[:12] == [200] * 12 and codes[12] == 429
    assert c.get("/api/health").headers["Retry-After"].isdigit()


# ---------- URLs / SSRF ----------
@pytest.mark.parametrize("bad", ["javascript:alert(1)", "file:///etc/passwd", "data:text/html,x", "ftp://a.com/x",
                                 "http://user:pass@a.com/", "https://", "", "http://a.com/" + "x" * 2100])
def test_public_http_url_rejects(bad):
    assert public_http_url(bad) is None


def test_public_http_url_accepts():
    assert public_http_url("https://exemplo.org/a?b=1") == "https://exemplo.org/a?b=1"


@pytest.mark.parametrize("url", ["http://127.0.0.1/", "http://localhost/admin", "http://169.254.169.254/latest/meta-data",
                                 "http://[::1]/", "http://10.0.0.5/", "http://192.168.1.1/", "http://0.0.0.0/",
                                 "http://[::ffff:127.0.0.1]/", "file:///etc/passwd"])
def test_ssrf_guard_blocks_internal(url):
    with pytest.raises(UnsafeURL):
        assert_safe_fetch_url(url)


def test_ssrf_guard_blocks_host_resolving_to_internal_and_allows_public(monkeypatch):
    fake = lambda ip: (lambda *a, **k: [(2, 1, 6, "", (ip, 0))])
    monkeypatch.setattr("socket.getaddrinfo", fake("10.1.2.3"))
    with pytest.raises(UnsafeURL):
        assert_safe_fetch_url("https://parece-publico.example/")      # DNS apontando para rede interna
    monkeypatch.setattr("socket.getaddrinfo", fake("93.184.216.34"))
    assert_safe_fetch_url("https://publico.example/")                  # não levanta


def test_orchestrator_drops_non_http_result_urls():
    class S:
        name = "fake"
        def search(self, q): return [{"url": "javascript:alert(1)", "title": "x", "snippet": "s"},
                                     {"url": "https://ok.org/p", "title": "ok", "snippet": "s"}]
    with SessionLocal() as db:
        inv = models.Investigation(title="t", status="running")
        inv.messages.append(models.Message(role="user", content="uma pista qualquer")); db.add(inv); db.commit(); i = inv.id
    run_investigation(i, S())
    with SessionLocal() as db:
        assert [s.url for s in db.get(models.Investigation, i).sources] == ["https://ok.org/p"]


# ---------- auditoria, cabeçalhos e logs ----------
def test_audit_records_actions_without_content():
    i = c.post("/api/investigations", json={"title": "T-SEGREDO", "description": "PISTA-SEGREDO-XYZ"}).json()["id"]
    c.delete(f"/api/investigations/{i}")
    rows = c.get("/api/admin/audit").json()
    mine = [r for r in rows if r["investigation_id"] == i]
    assert {r["action"] for r in mine} == {"created", "deleted"}      # o registro sobrevive à exclusão
    assert "SEGREDO" not in json.dumps(rows)


def test_security_headers():
    h = c.get("/api/health").headers
    assert h["x-content-type-options"] == "nosniff" and h["x-frame-options"] == "DENY" and h["cache-control"] == "no-store"


def test_logs_are_json_without_query_or_body():
    records = []
    class H(logging.Handler):
        def emit(self, r): records.append(r)
    lg = logging.getLogger("sophia.http"); h = H(); lg.addHandler(h)
    try:
        c.post("/api/investigations", json={"title": "T", "description": "CORPO-SEGREDO"})
        c.get("/api/investigations?q=BUSCA-SEGREDO")
    finally:
        lg.removeHandler(h)
    blob = json.dumps([r.__dict__.get("path", "") + r.getMessage() for r in records])
    assert records and "SEGREDO" not in blob
    fmt = logging.getLogger("sophia").handlers[0].formatter.format(records[0])
    assert json.loads(fmt)["status"] in (200, 201)


def test_cors_allows_only_local_frontend():
    ok = c.options("/api/health", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"})
    bad = c.options("/api/health", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert "access-control-allow-origin" not in bad.headers


# ---------- demonstração ----------
def test_demo_disabled_by_default(monkeypatch):
    monkeypatch.delenv("SOPHIA_DEMO_MODE", raising=False)
    assert c.post("/api/demo").status_code == 403 and c.get("/api/health").json()["mode"] == "real"


def test_demo_is_isolated_and_clearly_fictional(monkeypatch):
    monkeypatch.setenv("SOPHIA_DEMO_MODE", "true")
    assert c.get("/api/health").json()["mode"] == "demo"
    d = c.post("/api/demo").json()
    i = d["id"]
    assert d["mode"] == "demo" and d["title"].startswith("[DEMO]")
    srcs = c.get(f"/api/investigations/{i}/sources").json()
    assert srcs and all(s["domain"] in ("example.org", "example.net", "example.com") for s in srcs)   # domínios reservados
    assert all("[DEMONSTRAÇÃO]" in s["title"] for s in srcs)
    prof, tl = c.get(f"/api/investigations/{i}/profile").json(), c.get(f"/api/investigations/{i}/timeline").json()
    assert all("[DEMONSTRAÇÃO]" in x["value"] for x in prof) and all("[DEMONSTRAÇÃO]" in e["title"] for e in tl)
    assert {x["status"] for x in prof + tl} >= {"confirmado", "nao_corroborado", "contraditorio", "incerto"}
    assert tl[-1]["date"] is None                                      # data desconhecida fica por último
    assert c.post(f"/api/investigations/{i}/start").status_code == 409          # nunca vira "pesquisa real"
    assert c.post(f"/api/investigations/{i}/files", files={"file": ("a.png", b"x", "image/png")}).status_code == 409
    assert {x["id"]: x["mode"] for x in c.get("/api/investigations").json()}[i] == "demo"
    assert c.delete(f"/api/investigations/{i}").status_code == 204
