"""Verificação determinística (não depende do modelo): a citação precisa existir na fonte,
e 'confirmado' exige fontes de domínios independentes. Não há nota de confiança numérica."""
import re
import unicodedata
from dataclasses import dataclass, field


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())


def quote_supported(quote: str, source_text: str) -> bool:
    q = norm(quote)
    return len(q) >= 8 and q in norm(source_text)


def tokens(s: str) -> set[str]:
    return {w for w in norm(s).split() if len(w) >= 4}


def similar(a: str, b: str, threshold: float = 0.5) -> bool:
    ta, tb = tokens(a), tokens(b)
    if not ta or not tb:
        return False
    return len(ta & tb) / len(ta | tb) >= threshold


def site_key(domain: str) -> str:
    parts = domain.lower().removeprefix("www.").split(".")
    return ".".join(parts[-2:]) if len(parts) >= 2 else domain   # aproximação: não trata .com.br etc.


def dates_compatible(a: str | None, b: str | None) -> bool:
    if not a or not b:
        return True
    return a.startswith(b) or b.startswith(a)


def precision(date: str | None) -> str:
    return {4: "year", 7: "month", 10: "day"}.get(len(date or ""), "unknown")


@dataclass
class VClaim:
    source_id: int
    domain: str
    kind: str
    field: str | None
    text: str
    quote: str
    event_date: str | None
    status: str = "nao_corroborado"


@dataclass
class Group:
    claims: list[VClaim] = field(default_factory=list)
    status: str = "nao_corroborado"

    @property
    def first(self) -> VClaim:
        return self.claims[0]


def group_claims(claims: list[VClaim]) -> list[Group]:
    """Agrupa afirmações equivalentes (mesmo tipo/campo, texto similar, datas compatíveis)."""
    groups: list[Group] = []
    for c in claims:
        for g in groups:
            f = g.first
            if f.kind == c.kind and f.field == c.field and similar(f.text, c.text, 0.6) \
                    and dates_compatible(f.event_date, c.event_date):
                g.claims.append(c)
                break
        else:
            groups.append(Group([c]))
    for g in groups:
        sites = {site_key(c.domain) for c in g.claims}
        g.status = "confirmado" if len(sites) >= 2 else "nao_corroborado"
    mark_contradictions(groups)
    return groups


def mark_contradictions(groups: list[Group]) -> None:
    """Eventos com texto parecido mas datas incompatíveis são marcados como contraditórios."""
    ev = [g for g in groups if g.first.kind == "event" and g.first.event_date]
    for i, a in enumerate(ev):
        for b in ev[i + 1:]:
            if similar(a.first.text, b.first.text, 0.5) and not dates_compatible(a.first.event_date, b.first.event_date):
                a.status = b.status = "contraditorio"
