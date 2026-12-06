"""Armazenamento opcional dos originais. Por padrão NADA é retido: só metadados e o texto extraído.
Com SOPHIA_RETAIN_FILES=true os originais ficam em data/uploads com nome aleatório, fora de qualquer
pasta pública e sem rota de download. São apagados junto com o arquivo/investigação."""
import os
import uuid
from pathlib import Path


def retain_enabled() -> bool:
    from .. import settings
    return bool(settings.get("retain_files"))


def upload_dir() -> Path:
    from ..db import ROOT
    d = Path(os.getenv("SOPHIA_UPLOAD_DIR") or ROOT / "data" / "uploads").resolve()
    d.mkdir(parents=True, exist_ok=True)
    return d


def save(data: bytes) -> str:
    name = uuid.uuid4().hex
    (upload_dir() / name).write_bytes(data)
    return name


def remove(name: str | None) -> None:
    if not name or name != os.path.basename(name):     # nunca sair da pasta de uploads
        return
    try:
        (upload_dir() / name).unlink(missing_ok=True)
    except OSError:
        pass
