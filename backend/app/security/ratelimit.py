"""Limite de requisições em memória (janela deslizante de 60 s) por IP e por tipo de rota.
Suficiente para uso local/uma instância; para produção use um limitador compartilhado (ex.: Redis/proxy)."""
import os
import threading
import time
from collections import defaultdict, deque


def limit_for(bucket: str) -> int:
    general = int(os.getenv("SOPHIA_RATE_LIMIT_PER_MIN", "240"))
    return {"general": general, "upload": max(general // 12, 1), "start": max(general // 40, 1), "login": 8}[bucket]


def bucket_for(method: str, path: str) -> str:
    if path == "/api/auth/login":
        return "login"
    if method == "POST" and path.endswith("/files"):
        return "upload"
    if method == "POST" and path.endswith("/start"):
        return "start"
    return "general"


class RateLimiter:
    def __init__(self):
        self.hits: dict[tuple[str, str], deque] = defaultdict(deque)
        self.lock = threading.Lock()

    def check(self, ip: str, bucket: str, now: float | None = None) -> int:
        """Retorna 0 se permitido, ou os segundos até poder tentar de novo."""
        now = time.monotonic() if now is None else now
        with self.lock:
            q = self.hits[(ip, bucket)]
            while q and now - q[0] >= 60:
                q.popleft()
            if len(q) >= limit_for(bucket):
                return max(int(60 - (now - q[0])) + 1, 1)
            q.append(now)
            return 0
