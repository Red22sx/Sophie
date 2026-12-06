import logging
import os
from urllib.parse import urlparse

import httpx
from sqlalchemy.orm import Session

from .. import models, settings
from ..db import SessionLocal
from .brave import SearchNotConfigured
from .fetcher import fetch_page, parse_published_date
from .planner import plan_queries
from ..security.urls import public_http_url
from ..ai.client import LLMError
from ..ai.extractor import ExtractionError
from ..verification.pipeline import analyze

log = logging.getLogger("sophia.research")


def _safe_error(exc: Exception) -> str:
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        if code in (401, 403):
            return f"A chave do provedor de pesquisa foi recusada (HTTP {code}). Confira BRAVE_SEARCH_API_KEY."
        if code == 429:
            return "Limite de uso do provedor de pesquisa atingido (HTTP 429)."
        if code == 422:
            return "Consulta recusada pelo provedor de pesquisa (HTTP 422)."
        return f"Provedor respondeu HTTP {code}"
    if isinstance(exc, httpx.TimeoutException):
        return "Tempo esgotado ao consultar o provedor"
    return f"Falha ao consultar o provedor ({type(exc).__name__})"


def _finish(db: Session, inv: models.Investigation, status: str, error: str = "") -> None:
    db.refresh(inv)
    if inv.status == "cancelled":   # cancelamento do usuário prevalece
        return
    inv.status, inv.error = status, error
    db.commit()


def _read_pages(db: Session, inv: models.Investigation, fetch, queries: list[str]) -> bool:
    """Lê até 'max_pages' páginas (uma por domínio). Falha em página nunca derruba a investigação.
    Retorna False se o usuário cancelou no meio."""
    inv.stage = "reading"
    db.commit()
    clue = " ".join(queries)
    picked, seen = [], set()
    for s in sorted(inv.sources, key=lambda x: x.id):
        if s.domain not in seen and s.fetch_status in ("", "not_fetched"):
            seen.add(s.domain); picked.append(s)
        if len(picked) >= int(settings.get("max_pages")):
            break
    robots: dict = {}
    for s in picked:
        db.refresh(inv)
        if inv.status == "cancelled":
            return False
        try:
            res = fetch(s.url, clue, robots)
            s.fetch_status, s.excerpt = res.status, res.excerpt
            if res.published_at:
                s.published_at = res.published_at
        except Exception as exc:       # defesa final: nunca quebrar a pesquisa por causa de uma página
            log.warning("leitura de página falhou: %s", type(exc).__name__)
            s.fetch_status = "error"
        db.commit()
    return True


def run_investigation(inv_id: int, searcher, session_factory=SessionLocal, max_queries: int | None = None, llm=None, fetcher=None) -> None:
    """Etapas A-D do motor: recepção, planejamento, pesquisa e persistência das fontes."""
    db = session_factory()
    try:
        inv = db.get(models.Investigation, inv_id)
        if inv is None or inv.status != "running":
            return
        limit = max_queries or int(settings.get("max_queries"))
        queries, skipped = plan_queries([m.content for m in inv.messages if m.role == "user"], limit)
        inv.queries_total, inv.queries_done, inv.error, inv.stage = len(queries), 0, "", "searching"
        inv.note = (f"{skipped} trecho(s) com possível identificador sensível não foram usados como consulta."
                    if skipped else "")
        db.commit()
        if not queries:
            return _finish(db, inv, "failed", "Nenhuma consulta utilizável a partir das pistas informadas.")

        providers = list(searcher) if isinstance(searcher, (list, tuple)) else [searcher]
        known = {s.url for s in inv.sources}
        failures = attempted = 0
        stopped: set[str] = set()      # provedores que atingiram o limite (429): não insistimos neles
        tries: dict[str, int] = {}
        for q in queries:
            for prov in providers:
                db.refresh(inv)
                if inv.status == "cancelled":
                    return
                if prov.name in stopped:
                    continue
                attempted += 1
                tries[prov.name] = tries.get(prov.name, 0) + 1
                try:
                    results = prov.search(q)
                    db.add(models.SearchRun(investigation_id=inv.id, query=q, provider=prov.name, ok=True))
                    for r in results:
                        url = public_http_url(r.get("url", ""))
                        if not url or url in known:
                            continue
                        known.add(url)
                        db.add(models.Source(investigation_id=inv.id, url=url[:2000],
                                             domain=(urlparse(url).hostname or "")[:255],
                                             title=r.get("title", "")[:500], snippet=r.get("snippet", ""),
                                             published_at=parse_published_date(r["published_at"]) if r.get("published_at") else None))
                except SearchNotConfigured:
                    attempted -= 1
                    stopped.add(prov.name)
                    if len(stopped) == len(providers):
                        return _finish(db, inv, "failed", "Pesquisa externa não configurada: BRAVE_SEARCH_API_KEY ausente e fontes públicas desligadas.")
                except Exception as exc:  # falha de uma consulta não derruba as demais
                    failures += 1
                    msg = _safe_error(exc)
                    log.warning("consulta falhou na investigação %s (%s): %s", inv.id, prov.name, msg)
                    db.add(models.SearchRun(investigation_id=inv.id, query=q, provider=prov.name, ok=False, error=msg))
                    if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 429:
                        stopped.add(prov.name)     # insistir só gastaria mais cota
                db.commit()
            inv.queries_done += 1
            db.commit()
            if len(stopped) == len(providers):
                break

        if attempted and failures == attempted:
            return _finish(db, inv, "failed", "Todas as consultas falharam. Verifique a chave/limite do provedor e tente de novo.")
        msg = f"{failures} consulta(s) falharam." if failures else ""
        limited = [n for n in stopped if tries.get(n)]      # só 429 (não os "não configurados")
        if limited:
            left = sum(len(queries) - tries[n] for n in limited)
            msg = f"Limite de uso da busca atingido: {left} consulta(s) não foram executadas ({', '.join(sorted(limited))}). {msg}".strip()
        db.refresh(inv)
        if inv.status == "cancelled":
            return
        if settings.get("fetch_pages") and int(settings.get("max_pages")) > 0 and fetcher is not False:
            if not _read_pages(db, inv, fetcher or fetch_page, queries):
                return          # cancelada durante a leitura
        if llm is None or not llm.configured():
            inv.note = (inv.note + " " if inv.note else "") + "Fontes coletadas. Análise por IA não configurada (LLM_API_KEY): perfil e linha do tempo não foram gerados."
        else:
            inv.stage = "analyzing"
            db.commit()
            try:
                inv.note = (inv.note + " " if inv.note else "") + analyze(db, inv, llm)
            except (LLMError, ExtractionError) as exc:
                msg = f"{msg} Fontes coletadas, mas a análise por IA falhou: {exc}".strip()
        inv.stage = ""
        db.commit()
        _finish(db, inv, "done", msg)
    except Exception:
        log.exception("erro inesperado na investigação %s", inv_id)
        db.rollback()
        inv = db.get(models.Investigation, inv_id)
        if inv and inv.status == "running":
            inv.status, inv.error = "failed", "Erro interno durante a pesquisa."
            db.commit()
    finally:
        db.close()
