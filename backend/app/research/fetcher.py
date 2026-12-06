"""Leitor de páginas: baixa UMA página pública por vez, com várias travas.

- SSRF: o destino (e cada redirecionamento) é validado; a conexão usa o IP validado (sem rebinding de DNS).
- robots.txt respeitado; se não der para consultá-lo, a página NÃO é lida.
- Nunca tenta contornar CAPTCHA, login, 403/429 ou outros bloqueios: apenas desiste.
- Só HTML/texto, no máximo 1 MB, sem cookies persistentes, sem executar JavaScript.
- Guarda apenas trechos relevantes (até ~1500 caracteres), nunca a página inteira.
"""
import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx

from ..security.urls import UnsafeURL, public_http_url, resolve_safe
from ..verification.verify import tokens

USER_AGENT = "SophiaBot/0.1 (pesquisa de informacoes publicas; uso pessoal)"
MAX_BYTES = 1_000_000
ROBOTS_MAX_BYTES = 200_000
TIMEOUT = 8.0
MAX_REDIRECTS = 3
EXCERPT_MAX = 1500
OK_TYPES = ("text/html", "application/xhtml+xml", "text/plain")


@dataclass
class PageResult:
    status: str            # ok | no_relevant_text | blocked_robots | blocked_http | unsafe | bad_type | error
    excerpt: str = ""
    published_at: datetime | None = None
    note: str = ""


# ---------------------------------------------------------------- HTTP seguro
def _pinned(url: str) -> tuple[str, dict, dict, str]:
    """(url com IP, cabeçalhos, extensões, host). Conecta no IP validado; Host/SNI continuam o nome original."""
    host, ip = resolve_safe(url)
    u = urlparse(url)
    netloc_ip = f"[{ip}]" if ":" in ip else ip
    if u.port:
        netloc_ip += f":{u.port}"
    pinned = u._replace(netloc=netloc_ip).geturl()
    host_header = host + (f":{u.port}" if u.port else "")
    return pinned, {"Host": host_header}, {"sni_hostname": host}, host


class _Blocked(Exception):
    def __init__(self, status: str, note: str):
        super().__init__(note)
        self.status, self.note = status, note


def _safe_get(client: httpx.Client, url: str, max_bytes: int, before_hop=None):
    """GET com redirecionamentos manuais. CADA salto é validado (SSRF) e, se informado, autorizado por
    'before_hop' (robots.txt) ANTES de ser requisitado. Retorna (status, headers, corpo, url_final)."""
    for _ in range(MAX_REDIRECTS + 1):
        pinned, headers, ext, _host = _pinned(url)
        if before_hop:
            before_hop(url)
        with client.stream("GET", pinned, headers=headers, extensions=ext) as r:
            if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
                nxt = public_http_url(urljoin(url, r.headers["location"]))
                if not nxt:
                    raise UnsafeURL("Redirecionamento para URL inválida.")
                url = nxt
                continue
            body = bytearray()
            for chunk in r.iter_bytes():
                body.extend(chunk)
                if len(body) >= max_bytes:
                    break
            return r.status_code, r.headers, bytes(body[:max_bytes]), url
    raise UnsafeURL("Redirecionamentos demais.")


def _robots_allows(client: httpx.Client, url: str, cache: dict) -> bool | None:
    """True/False conforme o robots.txt; None se não foi possível consultá-lo (tratado como 'não ler')."""
    u = urlparse(url)
    origin = f"{u.scheme}://{u.netloc}"
    if origin not in cache:
        try:
            status, _h, body, _final = _safe_get(client, origin + "/robots.txt", ROBOTS_MAX_BYTES)
        except UnsafeURL:
            cache[origin] = None
        # falhas de rede/TLS ao buscar o robots.txt propagam como erro de rede (nada é lido)
        else:
            rp = RobotFileParser()
            if status in (404, 410):
                rp.parse([])                                   # sem robots.txt: permitido
            elif 200 <= status < 300:
                rp.parse(body.decode("utf-8", "replace").splitlines())
            else:
                rp = None                                      # 401/403/5xx: não arriscar
            cache[origin] = rp
    rp = cache[origin]
    return None if rp is None else rp.can_fetch(USER_AGENT, url)


# ---------------------------------------------------------------- HTML -> texto
_SKIP = {"script", "style", "noscript", "nav", "header", "footer", "aside", "form", "svg", "iframe", "template"}
_BLOCK = {"p", "div", "li", "br", "tr", "td", "th", "article", "section", "blockquote", "pre", "h1", "h2", "h3",
          "h4", "h5", "h6", "main", "ul", "ol", "table"}
_DATE_META = {"article:published_time", "og:article:published_time", "datepublished", "date", "pubdate",
              "publishdate", "dc.date", "dc.date.issued", "dc.date.created", "sailthru.date"}


class _Extract(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip = 0
        self.in_ld = False
        self.ld = []
        self.paras: list[str] = []
        self.cur: list[str] = []
        self.dates: list[str] = []
        self.title = ""
        self._in_title = False

    def _flush(self):
        t = " ".join("".join(self.cur).split())
        if t:
            self.paras.append(t)
        self.cur = []

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "meta":
            key = (a.get("property") or a.get("name") or a.get("itemprop") or "").lower()
            if key in _DATE_META and a.get("content"):
                self.dates.append(a["content"])
        elif tag == "time" and a.get("datetime") and a.get("itemprop", "").lower() == "datepublished":
            self.dates.append(a["datetime"])
        elif tag == "title":
            self._in_title = True
        if tag == "script" and "ld+json" in a.get("type", "").lower():
            self.in_ld = True
        if tag in _SKIP:
            self.skip += 1
        elif tag in _BLOCK:
            self._flush()

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        if tag == "script":
            self.in_ld = False
        if tag in _SKIP and self.skip:
            self.skip -= 1
        elif tag in _BLOCK:
            self._flush()

    def handle_data(self, data):
        if self.in_ld:
            self.ld.append(data)
        elif self._in_title:
            self.title += data
        elif not self.skip:
            self.cur.append(data)


def _parse_date(s: str) -> datetime | None:
    s = s.strip()
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    d = d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    now = datetime.now(timezone.utc)
    return d.astimezone(timezone.utc) if datetime(1990, 1, 1, tzinfo=timezone.utc) <= d <= now + timedelta(days=1) else None


def extract_page(html: str, clue_text: str) -> tuple[str, datetime | None]:
    """Devolve (trecho relevante, data de publicação). Relevante = parágrafos que citam termos das pistas."""
    ex = _Extract()
    try:
        ex.feed(html)
        ex._flush()
    except Exception:       # HTML muito quebrado: usa o que deu para ler
        pass
    dates = list(ex.dates)
    for blob in ex.ld:
        for m in re.finditer(r'"datePublished"\s*:\s*"([^"]+)"', blob):
            dates.append(m.group(1))
    published = next((d for d in map(_parse_date, dates) if d), None)

    clue = tokens(clue_text)
    scored = []
    for i, p in enumerate(ex.paras):
        if len(p) < 40:
            continue
        score = len(clue & tokens(p))
        if score:
            scored.append((score, i, p))
    chosen, total = [], 0
    for score, i, p in sorted(scored, key=lambda x: (-x[0], x[1])):
        p = p[:600]
        if total + len(p) > EXCERPT_MAX:
            continue
        chosen.append((i, p)); total += len(p)
    return "\n".join(p for _i, p in sorted(chosen)), published


# ---------------------------------------------------------------- API
def fetch_page(url: str, clue_text: str, robots_cache: dict | None = None,
               transport: httpx.BaseTransport | None = None) -> PageResult:
    robots_cache = {} if robots_cache is None else robots_cache
    try:
        resolve_safe(url)       # alvo inválido/interno: recusa antes de qualquer requisição (inclusive robots.txt)
        with httpx.Client(transport=transport, timeout=TIMEOUT, follow_redirects=False,
                          headers={"User-Agent": USER_AGENT, "Accept": "text/html,text/plain;q=0.9"}) as client:
            def check_robots(u: str) -> None:
                allowed = _robots_allows(client, u, robots_cache)
                if allowed is None:
                    raise _Blocked("blocked_robots", "Não foi possível consultar o robots.txt do site.")
                if not allowed:
                    raise _Blocked("blocked_robots", "O robots.txt do site não permite a leitura.")
            status, headers, body, final = _safe_get(client, url, MAX_BYTES, before_hop=check_robots)
    except _Blocked as e:
        return PageResult(e.status, note=e.note)
    except UnsafeURL as e:
        return PageResult("unsafe", note=str(e))
    except httpx.HTTPError:
        return PageResult("error", note="Falha de rede ao ler a página.")
    if status != 200:
        return PageResult("blocked_http", note=f"O site respondeu HTTP {status}; não há tentativa de contornar.")
    ctype = headers.get("content-type", "").split(";")[0].strip().lower()
    if ctype not in OK_TYPES:
        return PageResult("bad_type", note=f"Tipo de conteúdo não suportado: {ctype or 'desconhecido'}.")
    charset = re.search(r"charset=([\w-]+)", headers.get("content-type", ""), re.I)
    try:
        text = body.decode(charset.group(1) if charset else "utf-8", "replace")
    except LookupError:
        text = body.decode("utf-8", "replace")
    if ctype == "text/plain":
        excerpt, published = extract_page(f"<p>{text.replace(chr(10), '</p><p>')}</p>", clue_text)[0], None
    else:
        excerpt, published = extract_page(text, clue_text)
    if not excerpt:
        return PageResult("no_relevant_text", published_at=published, note="Nenhum trecho da página cita as pistas.")
    return PageResult("ok", excerpt=excerpt, published_at=published)


parse_published_date = _parse_date     # usado também para o page_age da busca
