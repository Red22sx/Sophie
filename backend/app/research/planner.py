"""Planejador de consultas determinístico (a camada de IA entra na Etapa 4).

Cada trecho das pistas do usuário vira, no máximo, uma consulta. Trechos que parecem
identificadores sensíveis (CPF, RG, e-mail, telefone) NUNCA viram consulta.
"""
import re

SENSITIVE = [re.compile(p) for p in (
    r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b",          # CPF
    r"\b\d{1,2}\.?\d{3}\.?\d{3}-?[\dxX]\b",       # RG
    r"[\w.+-]+@[\w-]+\.[\w.]+",                   # e-mail
    r"\(?\d{2}\)?\s?9?\d{4}-?\d{4}\b",            # telefone
)]

def plan_queries(texts: list[str], max_queries: int) -> tuple[list[str], int]:
    """Retorna (consultas, quantidade de trechos descartados por serem sensíveis)."""
    seen: set[str] = set()
    queries: list[str] = []
    skipped = 0
    for text in texts:
        for part in re.split(r"[\n;]+|\.\s+", text):
            q = " ".join(" ".join(part.split()[:40]).split())[:200]
            if len(q) < 4:
                continue
            if any(rx.search(q) for rx in SENSITIVE):
                skipped += 1
                continue
            key = q.lower()
            if key in seen:
                continue
            seen.add(key)
            if len(queries) < max_queries:
                queries.append(q)
    return queries, skipped
