import json
import logging
import sys
from datetime import datetime, timezone


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        data = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "level": record.levelname,
                "logger": record.name, "msg": record.getMessage()}
        for k in ("method", "path", "status", "ms"):
            if hasattr(record, k):
                data[k] = getattr(record, k)
        if record.exc_info:
            data["exc"] = record.exc_info[0].__name__      # só o tipo: sem traceback com dados
        return json.dumps(data, ensure_ascii=False)


def setup_logging() -> None:
    h = logging.StreamHandler(sys.stdout)
    h.setFormatter(JsonFormatter())
    root = logging.getLogger("sophia")
    root.handlers[:] = [h]
    root.setLevel(logging.INFO)
    root.propagate = False
