"""Fontes públicas especializadas. Todas devolvem o mesmo formato do adaptador da Brave:
[{"url", "title", "snippet", "published_at"}], e nenhuma exige chave de API.
Cada uma pode ser ligada/desligada em Ajustes (use_wikipedia, use_openalex, use_querido_diario)."""
import os
from urllib.parse import quote

import httpx

from .. import settings
from .brave import clean_text, limit_query

UA = "Sophia/0.1 (pesquisa em fontes publicas; MVP local)"


class _Base:
    name = ""
    setting = ""

    def __init__(self, timeout: float = 10.0, transport: httpx.BaseTransport | None = None):
        self.timeout, self.transport = timeout, transport

    def enabled(self) -> bool:
        return bool(settings.get(self.setting))

    def configured(self) -> bool:
        return True

    def _get(self, url: str, params: dict, headers: dict | None = None):
        h = {"User-Agent": UA, "Accept": "application/json", **(headers or {})}
        with httpx.Client(transport=self.transport, timeout=self.timeout, follow_redirects=False) as c:
            r = c.get(url, params=params, headers=h)
        r.raise_for_status()
        return r.json()


class WikipediaSearch(_Base):
    """API MediaWiki (action=query&list=search). Texto enciclopédico: serve de pista, não de prova isolada."""
    name, setting = "wikipedia", "use_wikipedia"

    def search(self, query: str) -> list[dict]:
        lang = settings.get("wikipedia_lang")
        data = self._get(f"https://{lang}.wikipedia.org/w/api.php", {
            "action": "query", "list": "search", "srsearch": limit_query(query),
            "srlimit": 5, "format": "json", "utf8": 1})
        out = []
        for x in (data.get("query") or {}).get("search") or []:
            title = x.get("title") if isinstance(x, dict) else None
            if not title:
                continue
            out.append({"url": f"https://{lang}.wikipedia.org/wiki/{quote(title.replace(' ', '_'))}",
                        "title": clean_text(title), "snippet": clean_text(x.get("snippet")),
                        "published_at": None})     # 'timestamp' é a última edição, não a publicação
        return out


def _abstract(inv: dict | None) -> str:
    """OpenAlex entrega o resumo como índice invertido {palavra: [posições]}."""
    if not isinstance(inv, dict):
        return ""
    pos = {}
    for word, idxs in inv.items():
        for i in idxs if isinstance(idxs, list) else []:
            if isinstance(i, int):
                pos[i] = word
    return " ".join(pos[i] for i in sorted(pos))


class OpenAlexSearch(_Base):
    """Trabalhos acadêmicos (OpenAlex). Chave opcional: OPENALEX_API_KEY; e-mail opcional: OPENALEX_MAILTO."""
    name, setting = "openalex", "use_openalex"
    URL = "https://api.openalex.org/works"

    def search(self, query: str) -> list[dict]:
        params = {"search": limit_query(query), "per-page": 5}
        headers = {}
        if key := os.getenv("OPENALEX_API_KEY"):
            headers["Authorization"] = f"Bearer {key}"
        elif mail := os.getenv("OPENALEX_MAILTO"):
            params["mailto"] = mail
        out = []
        for w in self._get(self.URL, params, headers).get("results") or []:
            if not isinstance(w, dict):
                continue
            loc = w.get("primary_location") if isinstance(w.get("primary_location"), dict) else {}
            url = w.get("doi") or loc.get("landing_page_url") or w.get("id")
            if not url:
                continue
            auth = []
            for a in (w.get("authorships") or [])[:6]:
                nm = ((a or {}).get("author") or {}).get("display_name")
                insts = [i.get("display_name") for i in (a or {}).get("institutions") or [] if isinstance(i, dict) and i.get("display_name")]
                if nm:
                    auth.append(nm + (f" ({insts[0]})" if insts else ""))
            parts = [("Autores: " + "; ".join(auth)) if auth else "", clean_text(_abstract(w.get("abstract_inverted_index")))[:600]]
            out.append({"url": url, "title": clean_text(w.get("display_name") or w.get("title")),
                        "snippet": " — ".join(p for p in parts if p),
                        "published_at": w.get("publication_date")})
        return out


class QueridoDiarioSearch(_Base):
    """Diários oficiais municipais (Querido Diário, Open Knowledge Brasil). Município opcional (código IBGE)."""
    name, setting = "querido_diario", "use_querido_diario"
    URL = "https://api.queridodiario.ok.org.br/gazettes"

    def search(self, query: str) -> list[dict]:
        params = {"querystring": limit_query(query), "excerpt_size": 400, "number_of_excerpts": 2,
                  "size": 5, "sort_by": "relevance"}
        if tid := settings.get("qd_territory_id"):
            params["territory_ids"] = tid
        out = []
        for g in self._get(self.URL, params).get("gazettes") or []:
            if not isinstance(g, dict) or not g.get("url"):
                continue
            ex = " … ".join(clean_text(e) for e in (g.get("excerpts") or []) if isinstance(e, str))
            where = f"{g.get('territory_name', '')}/{g.get('state_code', '')}".strip("/")
            out.append({"url": g["url"], "title": f"Diário Oficial de {where} — {g.get('date', '')}".strip(" —"),
                        "snippet": ex, "published_at": g.get("date")})
        return out


FREE_PROVIDERS = (WikipediaSearch, OpenAlexSearch, QueridoDiarioSearch)


def enabled_free_providers() -> list:
    return [p for p in (cls() for cls in FREE_PROVIDERS) if p.enabled()]
