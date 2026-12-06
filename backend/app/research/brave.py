import html
import os
import re

import httpx

from .. import settings


class SearchNotConfigured(Exception):
    pass


_TAG = re.compile(r"<[^>]+>")


def clean_text(s) -> str:
    """A Brave destaca termos com <strong>...</strong> e usa entidades HTML; guardamos texto puro."""
    return " ".join(html.unescape(_TAG.sub("", s or "")).split())


def limit_query(q: str) -> str:
    """Limites documentados da Brave: 400 caracteres e 50 palavras (usamos folga)."""
    return " ".join(q.split()[:45])[:380]


class BraveSearch:
    """Adaptador da Brave Search API (GET /res/v1/web/search, cabeçalho X-Subscription-Token).
    A chave vem só de variável de ambiente."""
    name = "brave"
    URL = "https://api.search.brave.com/res/v1/web/search"

    def __init__(self, timeout: float = 10.0, count: int = 10, transport: httpx.BaseTransport | None = None):
        self.key = os.getenv("BRAVE_SEARCH_API_KEY", "")
        self.timeout, self.count, self.transport = timeout, min(max(count, 1), 20), transport

    def configured(self) -> bool:
        return bool(self.key)

    def params(self, query: str) -> dict:
        p = {"q": limit_query(query), "count": self.count}
        if lang := settings.get("search_lang"):
            p["search_lang"] = lang
        if country := settings.get("search_country"):
            p["country"] = country
        return p

    def search(self, query: str) -> list[dict]:
        if not self.configured():
            raise SearchNotConfigured("BRAVE_SEARCH_API_KEY ausente")
        with httpx.Client(transport=self.transport, timeout=self.timeout) as c:
            r = c.get(self.URL, params=self.params(query),
                      headers={"X-Subscription-Token": self.key, "Accept": "application/json"})
        r.raise_for_status()
        out = []
        for x in (r.json().get("web") or {}).get("results") or []:
            if not isinstance(x, dict) or not x.get("url"):
                continue
            parts = [clean_text(x.get("description"))] + [clean_text(e) for e in (x.get("extra_snippets") or [])[:5] if isinstance(e, str)]
            out.append({"url": x["url"], "title": clean_text(x.get("title")),
                        "snippet": " … ".join(p for p in parts if p),
                        "published_at": x.get("page_age")})        # ISO, quando a Brave informa
        return out
