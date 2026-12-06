import hashlib
import logging
import os
import threading
import time

from fastapi import Depends, FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pathlib import Path
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models, settings
from .ai.client import LLMClient
from .db import SessionLocal, get_db
from .demo import create_demo
from .logging_config import setup_logging
from .migrate import run_migrations
from .research.brave import BraveSearch
from .research.public_sources import enabled_free_providers
from .research.orchestrator import run_investigation
from .security import auth
from .security.ratelimit import RateLimiter, bucket_for
from .vision import storage
from .vision.extract import extract_text, guess_doc_type, ocr_available
from .vision.validate import InvalidUpload, max_bytes, safe_display_name, validate_upload

setup_logging()
log = logging.getLogger("sophia.http")
run_migrations()


def _recover_interrupted() -> None:
    with SessionLocal() as db:
        for i in db.scalars(select(models.Investigation).where(models.Investigation.status == "running")):
            i.status, i.error = "failed", "Interrompida por reinício do servidor. Inicie a pesquisa de novo."
        db.commit()


_recover_interrupted()
_docs = not auth.required()      # na hospedagem a documentação interativa fica desligada
app = FastAPI(title="Sophia", docs_url="/docs" if _docs else None, redoc_url=None, openapi_url="/openapi.json" if _docs else None)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["GET", "POST", "DELETE"], allow_headers=["Content-Type"])
limiter = RateLimiter()


@app.middleware("http")
async def security_and_logging(request: Request, call_next):
    t0 = time.perf_counter()
    path = request.url.path
    if path.startswith("/api/") and request.method != "OPTIONS":
        wait = limiter.check(request.client.host if request.client else "?", bucket_for(request.method, path))
        if wait:
            return JSONResponse({"detail": f"Muitas requisições. Tente de novo em {wait}s."}, status_code=429,
                                headers={"Retry-After": str(wait)})
    if path.startswith("/api/") and request.method != "OPTIONS" and auth.required() and path not in auth.PUBLIC_PATHS:
        if not auth.configured():
            return JSONResponse({"detail": "Acesso não configurado: defina SOPHIA_ACCESS_PASSWORD (mínimo 8 caracteres) no servidor."}, status_code=503)
        if not auth.valid_token(request.cookies.get(auth.COOKIE)):
            return JSONResponse({"detail": "Autenticação necessária."}, status_code=401)
    response = await call_next(request)
    response.headers.update({"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer"})
    if path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    log.info("request", extra={"method": request.method, "path": path, "status": response.status_code,
                               "ms": round((time.perf_counter() - t0) * 1000)})   # sem query string nem corpo
    return response


class LoginIn(BaseModel):
    password: str = Field(min_length=1, max_length=200)


@app.post("/api/auth/login")
def login(body: LoginIn, request: Request, response: Response):
    if not auth.required():
        return {"authenticated": True}
    if not auth.configured():
        raise HTTPException(503, "Acesso não configurado: defina SOPHIA_ACCESS_PASSWORD no servidor.")
    if not auth.check_password(body.password):
        log.warning("login recusado")
        raise HTTPException(401, "Senha incorreta.")
    response.set_cookie(auth.COOKIE, auth.make_token(), max_age=auth.session_seconds(), httponly=True,
                        samesite="lax", secure=request.url.scheme == "https", path="/")
    return {"authenticated": True}


@app.post("/api/auth/logout")
def logout(response: Response):
    response.delete_cookie(auth.COOKIE, path="/")
    return {"authenticated": False}


class InvestigationIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=5000)


class MessageIn(BaseModel):
    content: str = Field(min_length=1, max_length=5000)


def get_inv(db: Session, inv_id: int) -> models.Investigation:
    inv = db.get(models.Investigation, inv_id)
    if not inv:
        raise HTTPException(404, "Investigação não encontrada")
    return inv


def audit(db: Session, action: str, inv_id: int | None = None, detail: str = "") -> None:
    db.add(models.AuditLog(action=action, investigation_id=inv_id, detail=detail[:200]))


def demo_enabled() -> bool:
    return os.getenv("SOPHIA_DEMO_MODE", "false").lower() == "true"


@app.get("/api/health")
def health(request: Request):
    need = auth.required()
    ok = (not need) or auth.valid_token(request.cookies.get(auth.COOKIE))
    if not ok:      # visitante sem sessão: nada além do necessário para mostrar a tela de login
        return {"status": "ok", "auth_required": True, "authenticated": False, "auth_configured": auth.configured()}
    llm = LLMClient()
    return {"status": "ok", "auth_required": need, "authenticated": True, "version": "0.1.0", "search_configured": BraveSearch().configured(),
            "public_sources": [p.name for p in enabled_free_providers()],
            "ocr_available": ocr_available(), "retain_files": storage.retain_enabled(),
            "max_upload_mb": max_bytes() / (1024 * 1024), "llm_configured": llm.configured(), "llm_model": llm.model,
            "mode": "demo" if demo_enabled() else "real"}


@app.get("/api/admin/audit")
def audit_log(limit: int = 100, db: Session = Depends(get_db)):
    """Trilha de auditoria (ações e IDs, sem conteúdo). Sem autenticação: uso local de um só usuário."""
    rows = db.scalars(select(models.AuditLog).order_by(models.AuditLog.id.desc()).limit(min(max(limit, 1), 500)))
    return [{"id": r.id, "action": r.action, "investigation_id": r.investigation_id, "detail": r.detail,
             "created_at": r.created_at} for r in rows]


@app.get("/api/settings")
def get_settings():
    """Ajustes não secretos. Chaves de API só existem no .env do backend e nunca passam por aqui."""
    return settings.describe()


@app.put("/api/settings")
def put_settings(body: dict[str, int | float | bool | str], db: Session = Depends(get_db)):
    try:
        keys = settings.update(body)
    except settings.SettingError as e:
        raise HTTPException(422, str(e))
    audit(db, "settings_changed", None, ", ".join(keys)); db.commit()
    return settings.describe()


@app.delete("/api/settings/{key}")
def reset_setting(key: str, db: Session = Depends(get_db)):
    try:
        settings.reset(key)
    except settings.SettingError as e:
        raise HTTPException(404, str(e))
    audit(db, "settings_reset", None, key); db.commit()
    return settings.describe()


@app.post("/api/demo", status_code=201)
def create_demo_investigation(db: Session = Depends(get_db)):
    if not demo_enabled():
        raise HTTPException(403, "Modo de demonstração desativado. Defina SOPHIA_DEMO_MODE=true no .env.")
    inv = create_demo(db)
    audit(db, "demo_created", inv.id); db.commit()
    return {"id": inv.id, "title": inv.title, "status": inv.status, "mode": inv.mode}


@app.post("/api/investigations", status_code=201)
def create(body: InvestigationIn, db: Session = Depends(get_db)):
    inv = models.Investigation(title=body.title)
    inv.messages.append(models.Message(role="user", content=body.description))
    db.add(inv); db.flush()
    audit(db, "created", inv.id); db.commit()
    return {"id": inv.id, "title": inv.title, "status": inv.status}


@app.get("/api/investigations")
def list_all(q: str | None = None, db: Session = Depends(get_db)):
    stmt = select(models.Investigation).order_by(models.Investigation.id.desc())
    if q:
        stmt = stmt.where(models.Investigation.title.ilike(f"%{q}%"))
    return [{"id": i.id, "title": i.title, "status": i.status, "mode": i.mode, "created_at": i.created_at}
            for i in db.scalars(stmt)]


@app.get("/api/investigations/{inv_id}")
def detail(inv_id: int, db: Session = Depends(get_db)):
    i = get_inv(db, inv_id)
    return {"id": i.id, "title": i.title, "status": i.status, "mode": i.mode,
            "messages": [{"role": m.role, "content": m.content} for m in i.messages]}


@app.post("/api/investigations/{inv_id}/messages", status_code=201)
def add_message(inv_id: int, body: MessageIn, db: Session = Depends(get_db)):
    i = get_inv(db, inv_id)
    i.messages.append(models.Message(role="user", content=body.content)); db.commit()
    return {"ok": True}


@app.get("/api/investigations/{inv_id}/sources")
def sources(inv_id: int, domain: str | None = None, db: Session = Depends(get_db)):
    i = get_inv(db, inv_id)
    return [{"url": s.url, "domain": s.domain, "title": s.title, "snippet": s.snippet,
             "retrieved_at": s.retrieved_at, "published_at": s.published_at,
             "fetch_status": s.fetch_status or "not_fetched", "excerpt": s.excerpt or ""}
            for s in i.sources if not domain or s.domain == domain]


@app.get("/api/investigations/{inv_id}/timeline")
def timeline(inv_id: int, db: Session = Depends(get_db)):
    i = get_inv(db, inv_id)
    evs = sorted(i.events, key=lambda e: (e.event_date is None, e.event_date or ""))
    urls = {s.id: s for s in i.sources}
    return [{"title": e.title, "description": e.description, "date": e.event_date,
             "precision": e.date_precision, "status": e.status, "source_id": e.source_id,
             "source_url": urls[e.source_id].url if e.source_id in urls else None} for e in evs]


@app.get("/api/investigations/{inv_id}/profile")
def profile(inv_id: int, db: Session = Depends(get_db)):
    i = get_inv(db, inv_id)
    urls = {s.id: s for s in i.sources}
    return [{"key": f.key, "value": f.value, "status": f.status, "source_id": f.source_id,
             "source_url": urls[f.source_id].url if f.source_id in urls else None} for f in i.profile_fields]


@app.post("/api/investigations/{inv_id}/cancel")
def cancel(inv_id: int, db: Session = Depends(get_db)):
    i = get_inv(db, inv_id)
    if i.status in ("created", "running"):
        i.status = "cancelled"; audit(db, "cancelled", i.id); db.commit()
    return {"status": i.status}


@app.delete("/api/investigations/{inv_id}", status_code=204)
def delete(inv_id: int, db: Session = Depends(get_db)):
    inv = get_inv(db, inv_id)
    for f in inv.files:
        storage.remove(f.stored_path)
    audit(db, "deleted", inv.id)
    db.delete(inv); db.commit()


@app.post("/api/investigations/{inv_id}/start", status_code=202)
def start(inv_id: int, db: Session = Depends(get_db)):
    i = get_inv(db, inv_id)
    if i.mode == "demo":
        raise HTTPException(409, "Investigação de demonstração: dados fictícios, a pesquisa real fica desativada nela.")
    if i.status == "running":
        raise HTTPException(409, "A pesquisa já está em andamento.")
    brave = BraveSearch()
    searcher = ([brave] if brave.configured() else []) + enabled_free_providers()
    if not searcher:
        raise HTTPException(503, "Nenhuma fonte de pesquisa ativa. Defina BRAVE_SEARCH_API_KEY no .env ou ligue uma fonte pública em Ajustes.")
    i.status, i.error = "running", ""
    audit(db, "started", i.id); db.commit()
    threading.Thread(target=run_investigation, args=(i.id, searcher), kwargs={"llm": LLMClient()}, daemon=True).start()
    return {"status": "running"}


@app.get("/api/investigations/{inv_id}/status")
def status(inv_id: int, db: Session = Depends(get_db)):
    i = get_inv(db, inv_id)
    runs = sorted(i.runs, key=lambda r: r.id)
    return {"status": i.status, "mode": i.mode, "queries_total": i.queries_total or 0, "queries_done": i.queries_done or 0,
            "stage": i.stage or "", "sources": len(i.sources), "error": i.error or "", "note": i.note or "",
            "runs": [{"query": r.query, "ok": r.ok, "error": r.error} for r in runs]}


MAX_FILES_PER_INVESTIGATION = 10


def _file_out(f: models.UploadedFile) -> dict:
    return {"id": f.id, "name": f.display_name, "kind": f.kind, "size": f.size, "doc_type": f.doc_type,
            "method": f.method, "note": f.note, "text": f.text, "retained": bool(f.stored_path),
            "created_at": f.created_at}


@app.post("/api/investigations/{inv_id}/files", status_code=201)
def upload_file(inv_id: int, file: UploadFile = File(...), db: Session = Depends(get_db)):
    inv = get_inv(db, inv_id)
    if inv.mode == "demo":
        raise HTTPException(409, "Investigação de demonstração não aceita arquivos.")
    if len(inv.files) >= MAX_FILES_PER_INVESTIGATION:
        raise HTTPException(409, f"Limite de {MAX_FILES_PER_INVESTIGATION} arquivos por investigação.")
    data = file.file.read(max_bytes() + 1)          # nunca lê além do limite
    try:
        v = validate_upload(file.filename or "", file.content_type, data)
    except InvalidUpload as e:
        raise HTTPException(e.status, str(e))
    ex = extract_text(v.kind, data)
    rec = models.UploadedFile(
        investigation_id=inv.id, display_name=safe_display_name(file.filename or ""), kind=v.kind, size=v.size,
        sha256=hashlib.sha256(data).hexdigest(), doc_type=guess_doc_type(ex.text) if ex.text else "",
        method=ex.method, note=ex.note, text=ex.text,
        stored_path=storage.save(data) if storage.retain_enabled() else None)
    db.add(rec); db.flush()
    audit(db, "file_uploaded", inv.id, f"{v.kind}, {v.size} bytes, {ex.method}"); db.commit()
    return _file_out(rec)


@app.get("/api/investigations/{inv_id}/files")
def list_files(inv_id: int, db: Session = Depends(get_db)):
    return [_file_out(f) for f in get_inv(db, inv_id).files]


@app.delete("/api/investigations/{inv_id}/files/{file_id}", status_code=204)
def delete_file(inv_id: int, file_id: int, db: Session = Depends(get_db)):
    inv = get_inv(db, inv_id)
    f = next((x for x in inv.files if x.id == file_id), None)
    if not f:
        raise HTTPException(404, "Arquivo não encontrado")
    storage.remove(f.stored_path)
    audit(db, "file_deleted", inv.id)
    db.delete(f); db.commit()


# --- Interface (build do frontend) servida pelo próprio backend: mesma origem, sem CORS, um único serviço ---
def _static_dir() -> Path | None:
    for d in (Path(os.getenv("SOPHIA_STATIC_DIR", "")) if os.getenv("SOPHIA_STATIC_DIR") else None,
              Path(__file__).resolve().parents[2] / "frontend" / "dist"):
        if d and (d / "index.html").is_file():
            return d.resolve()
    return None


STATIC = _static_dir()
if STATIC:
    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(404, "Rota não encontrada")
        target = (STATIC / full_path).resolve()
        if full_path and target.is_file() and STATIC in target.parents:
            hashed = full_path.startswith("assets/")
            return FileResponse(target, headers={"Cache-Control": "public, max-age=31536000, immutable" if hashed else "no-cache"})
        return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})
