"""Validação de uploads: extensão, MIME declarado e conteúdo real precisam concordar."""
import io
import os
from dataclasses import dataclass

from PIL import Image, UnidentifiedImageError
from pypdf import PdfReader
from pypdf.errors import PyPdfError

Image.MAX_IMAGE_PIXELS = 40_000_000      # protege contra "decompression bomb"

ALLOWED = {  # ext -> (tipo, MIMEs aceitos)
    ".jpg": ("jpeg", {"image/jpeg"}), ".jpeg": ("jpeg", {"image/jpeg"}),
    ".png": ("png", {"image/png"}), ".webp": ("webp", {"image/webp"}),
    ".pdf": ("pdf", {"application/pdf"}),
}
FORMAT_TO_KIND = {"JPEG": "jpeg", "PNG": "png", "WEBP": "webp"}
MAX_PDF_PAGES = int(os.getenv("SOPHIA_MAX_PDF_PAGES", "30"))


class InvalidUpload(Exception):
    """Mensagem segura para o usuário."""
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


@dataclass
class Validated:
    kind: str
    size: int


def max_bytes() -> int:
    from .. import settings
    return int(float(settings.get("max_upload_mb")) * 1024 * 1024)


def safe_display_name(name: str) -> str:
    """Só para exibição. Nunca é usado como caminho em disco."""
    base = os.path.basename((name or "arquivo").replace("\\", "/"))
    clean = "".join(c for c in base if c.isprintable() and c not in '<>:"|?*')[:80]
    return clean or "arquivo"


def validate_upload(filename: str, content_type: str | None, data: bytes) -> Validated:
    ext = os.path.splitext(filename or "")[1].lower()
    if ext not in ALLOWED:
        raise InvalidUpload("Formato não permitido. Use JPEG, PNG, WebP ou PDF.")
    kind, mimes = ALLOWED[ext]
    if (content_type or "").split(";")[0].strip().lower() not in mimes:
        raise InvalidUpload("O tipo declarado do arquivo não corresponde à extensão.")
    if not data:
        raise InvalidUpload("Arquivo vazio.")
    if len(data) > max_bytes():
        raise InvalidUpload(f"Arquivo maior que o limite de {max_bytes() / (1024 * 1024):g} MB.", 413)

    if kind == "pdf":
        if not data.lstrip()[:5] == b"%PDF-":
            raise InvalidUpload("O conteúdo não é um PDF válido.")
        try:
            reader = PdfReader(io.BytesIO(data))
            if reader.is_encrypted:
                raise InvalidUpload("PDF protegido por senha não é suportado.")
            pages = len(reader.pages)
        except InvalidUpload:
            raise
        except (PyPdfError, ValueError, KeyError, OSError, RecursionError):
            raise InvalidUpload("PDF corrompido ou ilegível.") from None
        if pages == 0 or pages > MAX_PDF_PAGES:
            raise InvalidUpload(f"PDF precisa ter entre 1 e {MAX_PDF_PAGES} páginas.")
        return Validated("pdf", len(data))

    try:
        with Image.open(io.BytesIO(data)) as im:
            real = FORMAT_TO_KIND.get(im.format or "")
            im.verify()
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError, SyntaxError):
        raise InvalidUpload("Imagem corrompida, ilegível ou grande demais.") from None
    if real != kind:
        raise InvalidUpload("O conteúdo real do arquivo não corresponde à extensão informada.")
    return Validated(kind, len(data))
