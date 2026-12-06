import logging

from sqlalchemy.orm import Session

from .. import models
from ..ai.client import LLMClient, LLMError
from ..ai.extractor import ExtractionError, extract
from ..ai.schemas import PROFILE_KEYS
from .verify import VClaim, group_claims, precision, quote_supported

log = logging.getLogger("sophia.pipeline")
MAX_SOURCES = 25


def analyze(db: Session, inv: models.Investigation, llm: LLMClient) -> str:
    """Etapas E-G: extração (IA), verificação, perfil e linha do tempo. Retorna uma nota para o usuário."""
    sources = [s for s in inv.sources if (s.snippet or s.title or s.excerpt)][:MAX_SOURCES]
    if not sources:
        return "Nenhuma fonte com texto para analisar."
    subject = " | ".join(m.content for m in inv.messages if m.role == "user")
    payload = [{"title": s.title, "snippet": s.snippet, "domain": s.domain, "excerpt": s.excerpt or ""} for s in sources]
    result = extract(llm, subject, payload)   # pode levantar LLMError / ExtractionError

    kept: list[VClaim] = []
    discarded = 0
    for c in result.claims:
        if c.source_index >= len(sources):
            discarded += 1
            continue
        src = sources[c.source_index]
        if c.kind == "profile" and c.field not in PROFILE_KEYS:
            discarded += 1
            continue
        if not quote_supported(c.quote, f"{src.title}. {src.snippet}. {src.excerpt or ''}"):
            discarded += 1          # o modelo citou algo que a fonte não contém
            continue
        kept.append(VClaim(src.id, src.domain, c.kind, c.field, c.text, c.quote, c.event_date))

    groups = group_claims(kept)

    for old in (inv.claims, inv.events, inv.profile_fields):
        for row in list(old):
            db.delete(row)
    db.flush()
    for g in groups:
        for c in g.claims:
            db.add(models.Claim(investigation_id=inv.id, source_id=c.source_id, text=c.text, quote=c.quote,
                                kind=c.kind, field=c.field or "", event_date=c.event_date, status=g.status))
        f = g.first
        if f.kind == "event":
            db.add(models.TimelineEvent(investigation_id=inv.id, source_id=f.source_id, title=f.text[:300],
                                        description=f.quote, event_date=f.event_date,
                                        date_precision=precision(f.event_date), status=g.status))
        else:
            db.add(models.ProfileField(investigation_id=inv.id, key=f.field or "", value=f.text,
                                       status=g.status, source_id=f.source_id))
    db.commit()
    note = (f"{len(groups)} item(ns) extraído(s) de {len(sources)} fonte(s)."
            if groups else "Resultado inconclusivo: as fontes não sustentaram nenhuma afirmação utilizável.")
    if discarded:
        note += f" {discarded} afirmação(ões) descartada(s) por não constarem na fonte."
    return note + " A identidade da pessoa não é verificada automaticamente: confira se as fontes se referem ao mesmo indivíduo."
