"""Acesso por senha única (pensado para hospedagem pública, ex.: Render).

- Localmente fica DESLIGADO (só você acessa o seu computador).
- Na hospedagem (variável RENDER presente) fica LIGADO por padrão, e sem SOPHIA_ACCESS_PASSWORD a API recusa tudo (503):
  sem isso qualquer visitante gastaria suas chaves de API e leria as investigações.
- Sessão: cookie HttpOnly assinado com HMAC (SOPHIA_SECRET_KEY), SameSite=Lax, com validade."""
import hashlib
import hmac
import os
import secrets
import time

COOKIE = "sophia_session"
PUBLIC_PATHS = {"/api/health", "/api/auth/login", "/api/auth/logout"}
_FALLBACK_SECRET = secrets.token_hex(32)       # sem SOPHIA_SECRET_KEY: as sessões caem a cada reinício


def required() -> bool:
    v = os.getenv("SOPHIA_REQUIRE_AUTH", "").strip().lower()
    if v in ("true", "1", "yes"):
        return True
    if v in ("false", "0", "no"):
        return False
    return bool(os.getenv("RENDER"))


def password() -> str:
    return os.getenv("SOPHIA_ACCESS_PASSWORD", "")


def configured() -> bool:
    return len(password()) >= 8


def session_seconds() -> int:
    try:
        return max(int(float(os.getenv("SOPHIA_SESSION_HOURS", "168")) * 3600), 60)
    except ValueError:
        return 168 * 3600


def _secret() -> bytes:
    return (os.getenv("SOPHIA_SECRET_KEY") or _FALLBACK_SECRET).encode()


def _sig(exp: str) -> str:
    return hmac.new(_secret(), exp.encode(), hashlib.sha256).hexdigest()


def check_password(given: str) -> bool:
    return configured() and hmac.compare_digest(given.encode(), password().encode())


def make_token(now: float | None = None) -> str:
    exp = str(int((time.time() if now is None else now) + session_seconds()))
    return f"{exp}.{_sig(exp)}"


def valid_token(token: str | None, now: float | None = None) -> bool:
    if not token or "." not in token:
        return False
    exp, sig = token.split(".", 1)
    if not exp.isdigit() or not hmac.compare_digest(sig, _sig(exp)):
        return False
    return int(exp) > (time.time() if now is None else now)
