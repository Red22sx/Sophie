import os

import pytest

os.environ.setdefault("SOPHIA_RATE_LIMIT_PER_MIN", "100000")   # a suíte faz muitas chamadas do mesmo "IP"
os.environ.setdefault("SOPHIA_USE_WIKIPEDIA", "false")         # idem para as fontes públicas gratuitas
os.environ.setdefault("SOPHIA_USE_OPENALEX", "false")
os.environ.setdefault("SOPHIA_USE_QUERIDO_DIARIO", "false")
os.environ.setdefault("SOPHIA_FETCH_PAGES", "false")           # testes nunca leem páginas reais da internet


@pytest.fixture(autouse=True)
def _clean_settings():
    """Ajustes salvos na interface não podem vazar entre testes (todos compartilham o mesmo banco)."""
    yield
    try:
        from app.db import SessionLocal
        from app.models import AppSetting
        with SessionLocal() as db:
            db.query(AppSetting).delete()
            db.commit()
    except Exception:
        pass
