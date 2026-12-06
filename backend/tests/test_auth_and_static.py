import time

from fastapi.testclient import TestClient

from app import main
from app.security import auth


def client(monkeypatch, require=True, pw="senha-forte-123"):
    monkeypatch.setenv("SOPHIA_REQUIRE_AUTH", "true" if require else "false")
    if pw is None:
        monkeypatch.delenv("SOPHIA_ACCESS_PASSWORD", raising=False)
    else:
        monkeypatch.setenv("SOPHIA_ACCESS_PASSWORD", pw)
    monkeypatch.setenv("SOPHIA_SECRET_KEY", "k" * 32)
    return TestClient(main.app)


def test_token_roundtrip_expiry_and_tamper(monkeypatch):
    monkeypatch.setenv("SOPHIA_SECRET_KEY", "k" * 32)
    t = auth.make_token()
    assert auth.valid_token(t)
    assert not auth.valid_token(t[:-1] + ("0" if t[-1] != "0" else "1"))
    assert not auth.valid_token(auth.make_token(now=time.time() - 10 * 24 * 3600))
    assert not auth.valid_token("") and not auth.valid_token(None) and not auth.valid_token("abc")
    monkeypatch.setenv("SOPHIA_SECRET_KEY", "outra-chave" * 4)
    assert not auth.valid_token(t)          # trocar a chave invalida as sessões


def test_default_off_locally_and_on_when_render(monkeypatch):
    monkeypatch.delenv("SOPHIA_REQUIRE_AUTH", raising=False)
    monkeypatch.delenv("RENDER", raising=False)
    assert auth.required() is False
    monkeypatch.setenv("RENDER", "true")
    assert auth.required() is True
    monkeypatch.setenv("SOPHIA_REQUIRE_AUTH", "false")
    assert auth.required() is False


def test_no_auth_locally_everything_open(monkeypatch):
    c = client(monkeypatch, require=False)
    assert c.get("/api/investigations").status_code == 200
    assert c.get("/api/health").json()["authenticated"] is True


def test_api_blocked_without_session(monkeypatch):
    c = client(monkeypatch)
    for path in ("/api/investigations", "/api/settings", "/api/admin/audit"):
        assert c.get(path).status_code == 401
    assert c.post("/api/investigations", json={"title": "x", "description": "y"}).status_code == 401
    h = c.get("/api/health").json()
    assert h == {"status": "ok", "auth_required": True, "authenticated": False, "auth_configured": True}


def test_login_wrong_and_right_password(monkeypatch):
    c = client(monkeypatch)
    assert c.post("/api/auth/login", json={"password": "errada"}).status_code == 401
    assert c.get("/api/investigations").status_code == 401
    r = c.post("/api/auth/login", json={"password": "senha-forte-123"})
    assert r.status_code == 200
    sc = r.headers["set-cookie"].lower()
    assert "httponly" in sc and "samesite=lax" in sc
    assert c.get("/api/investigations").status_code == 200
    assert c.get("/api/health").json()["authenticated"] is True
    c.post("/api/auth/logout")
    assert c.get("/api/investigations").status_code == 401


def test_forged_cookie_rejected(monkeypatch):
    c = client(monkeypatch)
    c.cookies.set(auth.COOKIE, "9999999999.deadbeef")
    assert c.get("/api/investigations").status_code == 401


def test_required_but_no_password_fails_closed(monkeypatch):
    c = client(monkeypatch, pw=None)
    assert c.get("/api/investigations").status_code == 503
    assert c.post("/api/auth/login", json={"password": "qualquer"}).status_code == 503
    c2 = client(monkeypatch, pw="curta")          # < 8 caracteres também não vale
    assert c2.get("/api/investigations").status_code == 503


def test_login_is_rate_limited(monkeypatch):
    c = client(monkeypatch)
    main.limiter.hits.clear()
    codes = [c.post("/api/auth/login", json={"password": "x"}).status_code for _ in range(12)]
    assert codes[:8] == [401] * 8 and 429 in codes[8:]
    main.limiter.hits.clear()


def test_static_spa_served_and_safe(monkeypatch, tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<html>SOPHIA</html>")
    (tmp_path / "assets" / "a-1.js").write_text("x=1")
    (tmp_path / "..secret").write_text("no") if False else None
    monkeypatch.setenv("SOPHIA_STATIC_DIR", str(tmp_path))
    import importlib
    import app.main as m
    m = importlib.reload(m)
    try:
        c = TestClient(m.app)
        assert "SOPHIA" in c.get("/").text and "SOPHIA" in c.get("/investigacoes/3/fontes").text
        r = c.get("/assets/a-1.js")
        assert r.text == "x=1" and "immutable" in r.headers["cache-control"]
        assert c.get("/index.html").headers["cache-control"] == "no-cache"
        assert "SOPHIA" in c.get("/..%2F..%2Fetc/passwd").text      # nunca sai da pasta: cai no index
        assert c.get("/api/rota-inexistente").status_code == 404
        assert c.get("/api/health").json()["status"] == "ok"
    finally:
        monkeypatch.delenv("SOPHIA_STATIC_DIR")
        importlib.reload(m)
