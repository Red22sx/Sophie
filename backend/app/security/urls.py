import ipaddress
import socket
from urllib.parse import urlparse


class UnsafeURL(Exception):
    pass


def public_http_url(url: str) -> str | None:
    """Aceita só http/https com host e sem credenciais embutidas. Evita links 'javascript:' vindos de resultados."""
    try:
        u = urlparse((url or "").strip())
    except ValueError:
        return None
    if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password or len(url) > 2000:
        return None
    return url.strip()


def _blocked(ip: ipaddress._BaseAddress) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast
            or ip.is_reserved or ip.is_unspecified)


def resolve_safe(url: str) -> tuple[str, str]:
    """Valida a URL e devolve (host, ip). TODOS os IPs resolvidos precisam ser públicos; o chamador deve
    conectar-se ao IP devolvido (e não ao nome) para que o DNS não possa mudar entre a checagem e o uso."""
    safe = public_http_url(url)
    if not safe:
        raise UnsafeURL("URL inválida: use http ou https.")
    host = urlparse(safe).hostname or ""
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        raise UnsafeURL("Host não encontrado.") from None
    ips = [info[4][0] for info in infos]
    if not ips:
        raise UnsafeURL("Host não encontrado.")
    for ip in ips:
        if _blocked(ipaddress.ip_address(ip.split("%")[0])):
            raise UnsafeURL("Endereço interno ou reservado não é permitido.")
    return host, ips[0]


def assert_safe_fetch_url(url: str) -> None:
    """Guarda contra SSRF: o host (e todos os IPs para os quais resolve) precisa ser público."""
    resolve_safe(url)
