import io, os, tempfile
os.environ.setdefault("SOPHIA_DB_URL", f"sqlite:///{tempfile.mkdtemp()}/f.db")
import pytest
from PIL import Image, ImageDraw, ImageFont
from fastapi.testclient import TestClient
from app.main import app
from app.vision import extract as ex
from app.vision.validate import InvalidUpload, validate_upload

c = TestClient(app)
needs_ocr = pytest.mark.skipif(not ex.ocr_available(), reason="Tesseract não instalado")


def text_image(text="HELLO WORLD INVOICE 2024", fmt="PNG"):
    img = Image.new("RGB", (900, 160), "white")
    ImageDraw.Draw(img).text((20, 40), text, fill="black", font=ImageFont.load_default(size=56))
    b = io.BytesIO(); img.save(b, fmt); return b.getvalue()


def text_pdf(text="Curriculo Lattes de Maria Silva. Formacao academica e experiencia profissional na Universidade X."):
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            None, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    stream = f"BT /F1 12 Tf 50 700 Td ({text}) Tj ET"
    objs[3] = f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream"
    out, offs = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offs.append(len(out)); out += f"{i} 0 obj\n{o}\nendobj\n".encode()
    x = len(out)
    out += f"xref\n0 {len(objs)+1}\n0000000000 65535 f \n".encode() + b"".join(f"{o:010d} 00000 n \n".encode() for o in offs)
    return out + f"trailer\n<< /Size {len(objs)+1} /Root 1 0 R >>\nstartxref\n{x}\n%%EOF".encode()


def scanned_pdf():
    img = Image.open(io.BytesIO(text_image())); b = io.BytesIO(); img.save(b, "PDF"); return b.getvalue()


def new_inv():
    return c.post("/api/investigations", json={"title": "T", "description": "pistas"}).json()["id"]


def up(i, name, data, mime):
    return c.post(f"/api/investigations/{i}/files", files={"file": (name, data, mime)})


# ---------- validação ----------
@pytest.mark.parametrize("name,mime,data", [
    ("a.exe", "application/octet-stream", b"MZ"),
    ("a.png", "image/jpeg", text_image()),                       # MIME x extensão
    ("a.jpg", "image/jpeg", text_image(fmt="PNG")),              # conteúdo real é PNG
    ("a.pdf", "application/pdf", b"isto nao e pdf"),
    ("a.png", "image/png", b"\x89PNG corrompido"),
    ("a.png", "image/png", b""),
    ("a.svg", "image/svg+xml", b"<svg onload=alert(1)/>"),
])
def test_invalid_uploads_rejected(name, mime, data):
    with pytest.raises(InvalidUpload):
        validate_upload(name, mime, data)


def test_size_limit_returns_413(monkeypatch):
    monkeypatch.setenv("SOPHIA_MAX_UPLOAD_MB", "1")
    big = io.BytesIO(); Image.frombytes("RGB", (1000, 1000), os.urandom(3_000_000)).save(big, "PNG")   # ruído: ~3 MB
    assert len(big.getvalue()) > 1024 * 1024
    r = up(new_inv(), "a.png", big.getvalue(), "image/png")
    assert r.status_code == 413 and "limite" in r.json()["detail"]


def test_decompression_bomb_rejected(monkeypatch):
    monkeypatch.setattr("app.vision.validate.Image.MAX_IMAGE_PIXELS", 1000)
    b = io.BytesIO(); Image.new("L", (200, 200)).save(b, "PNG")
    with pytest.raises(InvalidUpload):
        validate_upload("a.png", "image/png", b.getvalue())


def test_valid_formats_accepted():
    for fmt, name, mime in [("PNG", "a.png", "image/png"), ("JPEG", "a.jpg", "image/jpeg"), ("WEBP", "a.webp", "image/webp")]:
        assert validate_upload(name, mime, text_image(fmt=fmt)).kind == name.split(".")[1].replace("jpg", "jpeg")
    assert validate_upload("a.pdf", "application/pdf", text_pdf()).kind == "pdf"


# ---------- extração ----------
def test_pdf_with_selectable_text_needs_no_ocr(monkeypatch):
    monkeypatch.setattr(ex, "ocr_available", lambda: False)
    r = up(new_inv(), "cv.pdf", text_pdf(), "application/pdf")
    assert r.status_code == 201
    j = r.json()
    assert j["method"] == "pdf_text" and "Maria Silva" in j["text"] and j["doc_type"].startswith("currículo")


def test_image_without_ocr_is_accepted_with_clear_note(monkeypatch):
    monkeypatch.setattr(ex, "ocr_available", lambda: False)
    j = up(new_inv(), "a.png", text_image(), "image/png").json()
    assert j["method"] == "none" and j["text"] == "" and "OCR não disponível" in j["note"]


def test_scanned_pdf_without_ocr_explains(monkeypatch):
    monkeypatch.setattr(ex, "ocr_available", lambda: False)
    j = up(new_inv(), "s.pdf", scanned_pdf(), "application/pdf").json()
    assert j["method"] == "none" and "precisam de OCR" in j["note"]


@needs_ocr
def test_real_ocr_on_image():
    j = up(new_inv(), "a.png", text_image(), "image/png").json()
    assert j["method"] == "ocr" and "HELLO" in j["text"].upper()


@needs_ocr
def test_real_ocr_on_scanned_pdf():
    j = up(new_inv(), "s.pdf", scanned_pdf(), "application/pdf").json()
    assert j["method"] == "ocr" and "HELLO" in j["text"].upper()


# ---------- retenção, exclusão e segurança ----------
def test_originals_not_retained_by_default(monkeypatch, tmp_path):
    monkeypatch.setenv("SOPHIA_UPLOAD_DIR", str(tmp_path))
    j = up(new_inv(), "a.png", text_image(), "image/png").json()
    assert j["retained"] is False and list(tmp_path.iterdir()) == []


def test_retention_is_explicit_and_cleaned_on_delete(monkeypatch, tmp_path):
    monkeypatch.setenv("SOPHIA_RETAIN_FILES", "true"); monkeypatch.setenv("SOPHIA_UPLOAD_DIR", str(tmp_path))
    i = new_inv()
    j = up(i, "segredo-pessoal.png", text_image(), "image/png").json()
    saved = list(tmp_path.iterdir())
    assert j["retained"] and len(saved) == 1 and "segredo" not in saved[0].name      # nome aleatório
    assert c.delete(f"/api/investigations/{i}/files/{j['id']}").status_code == 204 and list(tmp_path.iterdir()) == []
    up(i, "b.png", text_image(), "image/png")
    assert len(list(tmp_path.iterdir())) == 1
    assert c.delete(f"/api/investigations/{i}").status_code == 204
    assert list(tmp_path.iterdir()) == []                                              # apagou os originais


def test_path_traversal_filename_is_harmless(monkeypatch, tmp_path):
    monkeypatch.setenv("SOPHIA_RETAIN_FILES", "true"); monkeypatch.setenv("SOPHIA_UPLOAD_DIR", str(tmp_path / "up"))
    j = up(new_inv(), "../../etc/passwd.png", text_image(), "image/png").json()
    assert j["name"] == "passwd.png"
    assert [p.name for p in tmp_path.rglob("*") if p.is_file()] and all((tmp_path / "up") in p.parents for p in tmp_path.rglob("*") if p.is_file())


def test_files_removed_with_investigation_and_404s():
    i = new_inv()
    up(i, "a.png", text_image(), "image/png")
    assert len(c.get(f"/api/investigations/{i}/files").json()) == 1
    assert c.delete(f"/api/investigations/{i}/files/9999").status_code == 404
    c.delete(f"/api/investigations/{i}")
    assert c.get(f"/api/investigations/{i}/files").status_code == 404


def test_file_cap_per_investigation(monkeypatch):
    monkeypatch.setattr("app.main.MAX_FILES_PER_INVESTIGATION", 1)
    i = new_inv()
    assert up(i, "a.png", text_image(), "image/png").status_code == 201
    assert up(i, "b.png", text_image(), "image/png").status_code == 409


def test_health_reports_ocr_and_retention():
    h = c.get("/api/health").json()
    assert isinstance(h["ocr_available"], bool) and h["retain_files"] is False and h["max_upload_mb"] >= 1
