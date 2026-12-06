"""Extração de texto: PDF com texto selecionável (sem OCR) ou OCR opcional via Tesseract.
Sem Tesseract o sistema continua funcionando e informa que o OCR não está disponível."""
import io
import os
import re
import shutil
import subprocess
import tempfile
import unicodedata
from dataclasses import dataclass
from functools import lru_cache

from PIL import Image, ImageOps
from pypdf import PdfReader

MAX_TEXT = 20_000
OCR_TIMEOUT = 60
MAX_OCR_PAGES = 10
MIN_PDF_TEXT = 30    # abaixo disso, a página é tratada como escaneada


@dataclass
class Extracted:
    text: str
    method: str      # "pdf_text" | "ocr" | "none"
    note: str = ""


@lru_cache(maxsize=1)
def tesseract_cmd() -> str | None:
    cands = [os.getenv("TESSERACT_CMD", ""), shutil.which("tesseract") or "",
             r"C:\Program Files\Tesseract-OCR\tesseract.exe", r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"]
    return next((c for c in cands if c and os.path.isfile(c)), None)


@lru_cache(maxsize=1)
def ocr_languages() -> str | None:
    cmd = tesseract_cmd()
    if not cmd:
        return None
    try:
        out = subprocess.run([cmd, "--list-langs"], capture_output=True, text=True, timeout=15).stdout.split()
    except (OSError, subprocess.SubprocessError):
        return None
    wanted = [l for l in ("por", "eng") if l in out]
    return "+".join(wanted) or None


def ocr_available() -> bool:
    return ocr_languages() is not None


def ocr_image(img: Image.Image) -> str:
    cmd, langs = tesseract_cmd(), ocr_languages()
    if not cmd or not langs:
        raise RuntimeError("OCR indisponível")
    img = ImageOps.exif_transpose(img).convert("L")
    with tempfile.TemporaryDirectory() as d:
        src = os.path.join(d, "in.png")
        img.save(src)
        r = subprocess.run([cmd, src, "stdout", "-l", langs], capture_output=True, text=True, timeout=OCR_TIMEOUT)
    return r.stdout.strip() if r.returncode == 0 else ""


def extract_text(kind: str, data: bytes) -> Extracted:
    if kind == "pdf":
        return _pdf(data)
    if not ocr_available():
        return Extracted("", "none", "OCR não disponível: instale o Tesseract para ler texto de imagens (veja o README).")
    try:
        with Image.open(io.BytesIO(data)) as im:
            text = ocr_image(im)
    except (OSError, subprocess.SubprocessError, RuntimeError):
        return Extracted("", "none", "Falha ao executar o OCR nesta imagem.")
    if not text:
        return Extracted("", "ocr", "O OCR não encontrou texto legível na imagem.")
    return Extracted(text[:MAX_TEXT], "ocr", "")


def _pdf(data: bytes) -> Extracted:
    reader = PdfReader(io.BytesIO(data))
    pages = [(p.extract_text() or "").strip() for p in reader.pages]
    scanned = [i for i, t in enumerate(pages) if len(t) < MIN_PDF_TEXT]
    note = ""
    method = "pdf_text" if len(scanned) < len(pages) else "none"
    if scanned:
        if not ocr_available():
            note = f"{len(scanned)} página(s) sem texto selecionável precisam de OCR, que não está disponível."
        else:
            try:
                import pypdfium2 as pdfium
                pdf = pdfium.PdfDocument(data)
                for i in scanned[:MAX_OCR_PAGES]:
                    pages[i] = ocr_image(pdf[i].render(scale=2).to_pil())
                method = "ocr" if len(scanned) == len(pages) else "pdf_text+ocr"
                if len(scanned) > MAX_OCR_PAGES:
                    note = f"OCR aplicado só às primeiras {MAX_OCR_PAGES} páginas escaneadas."
            except Exception:  # pdfium/OCR podem falhar em PDFs estranhos; não derruba o upload
                note = "Não foi possível aplicar OCR às páginas escaneadas."
    text = "\n\n".join(t for t in pages if t).strip()
    return Extracted(text[:MAX_TEXT], method if text else "none", note)


_TYPES = [
    ("currículo / perfil acadêmico", ("curriculo", "lattes", "formacao academica", "experiencia profissional")),
    ("artigo ou trabalho científico", ("abstract", "resumo", "palavras-chave", "referencias")),
    ("diploma ou certificado", ("diploma", "certificado", "conclusao de curso", "certificamos")),
    ("documento de identificação", ("carteira de identidade", "registro geral", "cpf", "habilitacao")),
    ("reportagem ou texto jornalístico", ("reportagem", "segundo o", "afirmou", "em entrevista")),
]


def guess_doc_type(text: str) -> str:
    """Identificação APROXIMADA por palavras-chave. Não atesta autenticidade."""
    t = unicodedata.normalize("NFKD", text.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"\s+", " ", t)
    best, score = "não identificado", 0
    for label, words in _TYPES:
        s = sum(w in t for w in words)
        if s > score:
            best, score = label, s
    return best
