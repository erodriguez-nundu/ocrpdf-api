# app/main.py
import io
import re
import time
import logging
import os
import socket
from typing import List
from fastapi import FastAPI, File, HTTPException, UploadFile, Request
from fastapi.middleware.cors import CORSMiddleware
import fitz  # PyMuPDF

# ---- NUEVO: deps para fallbacks
from PIL import Image
import numpy as np
import cv2
import pytesseract
from pdfminer.high_level import extract_text as pdfminer_extract_text

# -----------------------------------------------------------------------------
# Logging
# -----------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("pdf_to_text")

# -----------------------------------------------------------------------------
# App + CORS
# -----------------------------------------------------------------------------
app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["POST", "OPTIONS", "GET"],
    allow_headers=["*"],
)

# -----------------------------------------------------------------------------
# Config
# -----------------------------------------------------------------------------
MAX_PDF_SIZE_BYTES = 25 * 1024 * 1024  # 25 MB
MAX_PAGES = 200
READ_CHUNK_SIZE = 1024 * 1024  # 1 MB

# Fallbacks configurables por env
ENABLE_OCR_FALLBACK = os.getenv("OCR_FALLBACK", "true").lower() == "true"
OCR_LANG = os.getenv("OCR_LANG", "spa+eng")
OCR_DPI = int(os.getenv("OCR_DPI", "300"))

# -----------------------------------------------------------------------------
# Utilidades
# -----------------------------------------------------------------------------
def get_preferred_ip() -> str:
    """Obtiene una IP local preferida para mostrar en logs."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("1.1.1.1", 80))
            return s.getsockname()[0]
    except Exception:
        try:
            return socket.gethostbyname(socket.gethostname())
        except Exception:
            return "127.0.0.1"


@app.middleware("http")
async def access_logger(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    duration_ms = (time.perf_counter() - start) * 1000
    client = getattr(request.client, "host", "-") if request.client else "-"
    logger.info(
        "%s %s %s %.2fms client=%s",
        request.method,
        request.url.path,
        response.status_code,
        duration_ms,
        client,
    )
    return response

# -----------------------------------------------------------------------------
# Normalización (igual que la tuya, con mínimos retoques)
# -----------------------------------------------------------------------------
def normalize_text(text: str) -> str:
    """Normaliza espacios y saltos de línea."""
    if not text:
        return "[Sin contenido]"

    # Si solo hay mensajes de "sin texto" por página
    if all(
        line.startswith("[Página") and "Sin texto extraíble" in line
        for line in text.split("\n")
        if line.strip()
    ):
        return "[PDF procesado pero sin texto extraíble en ninguna página]"

    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
    lines = [line for line in lines if line or line == ""]
    collapsed = "\n".join(lines)
    collapsed = re.sub(r"\n{2,}", "\n", collapsed)
    result = collapsed.strip()

    if not result:
        return "[Contenido normalizado vacío]"
    return result

# -----------------------------------------------------------------------------
# Extracción página: multi-modo + OCR fallback
# -----------------------------------------------------------------------------
def _extract_text_all_modes(page) -> str:
    """Intenta múltiples modos de PyMuPDF antes de pasar a OCR."""
    for mode in ("text", "raw"):
        try:
            t = page.get_text(mode)
            if t and t.strip():
                return t
        except Exception:
            pass

    # Por bloques
    try:
        blocks = page.get_text("blocks")  # [x0,y0,x1,y1,text,block_no,block_type]
        if isinstance(blocks, list):
            txt = "\n".join(
                [b[4] for b in blocks if len(b) >= 5 and isinstance(b[4], str) and b[4].strip()]
            )
            if txt.strip():
                return txt
    except Exception:
        pass

    # Por palabras
    try:
        words = page.get_text("words")
        if words:
            txt = " ".join([w[4] for w in words if len(w) >= 5 and w[4].strip()])
            if txt.strip():
                return txt
    except Exception:
        pass

    # xhtml/html
    for mode in ("xhtml", "html"):
        try:
            t = page.get_text(mode)
            if t and t.strip():
                return re.sub(r"<[^>]+>", " ", t)
        except Exception:
            pass

    return ""


def _page_needs_ocr(page) -> bool:
    """Heurística: no hay palabras y sí hay imágenes incrustadas."""
    try:
        has_words = bool(page.get_text("words"))
    except Exception:
        has_words = False
    try:
        has_imgs = bool(page.get_images(full=True))
    except Exception:
        has_imgs = False
    return (not has_words) and has_imgs


def _render_page_to_image(page, dpi: int = OCR_DPI) -> Image.Image:
    """Renderiza la página respetando rotación."""
    zoom = dpi / 72.0
    m = fitz.Matrix(zoom, zoom).prerotate(page.rotation)
    pix = page.get_pixmap(matrix=m, alpha=False)
    return Image.frombytes("RGB", [pix.width, pix.height], pix.samples)


def _preprocess_for_ocr(pil_img: Image.Image) -> Image.Image:
    """Grayscale + Otsu + morph ligera: mejora OCR en escaneos."""
    img = np.array(pil_img)
    if img.ndim == 3:
        gray = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
    else:
        gray = img
    _, th = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    kernel = np.ones((1, 1), np.uint8)
    th = cv2.morphologyEx(th, cv2.MORPH_CLOSE, kernel, iterations=1)
    return Image.fromarray(th)


def extract_text_from_page(page, page_index: int) -> str:
    """
    1) PyMuPDF multi-modo
    2) Si vacío y OCR habilitado y la página lo necesita → OCR por página
    """
    t = _extract_text_all_modes(page)
    if t.strip():
        return t

    if ENABLE_OCR_FALLBACK and _page_needs_ocr(page):
        try:
            pil = _render_page_to_image(page, dpi=OCR_DPI)
            pil = _preprocess_for_ocr(pil)
            t_ocr = pytesseract.image_to_string(pil, lang=OCR_LANG)
            if t_ocr and t_ocr.strip():
                return t_ocr
        except Exception as e:
            logger.warning("OCR fallo en pág %d: %s", page_index + 1, e)

    return f"[Página {page_index + 1}: Sin texto extraíble]"

# -----------------------------------------------------------------------------
# Endpoint principal (conserva lo tuyo + mejoras)
# -----------------------------------------------------------------------------
@app.post("/pdf-to-text")
async def pdf_to_text(file: UploadFile = File(...)):
    start_time = time.perf_counter()

    # Acepta application/pdf y octet-stream (algunos proxies/navegadores)
    if file.content_type not in ("application/pdf", "application/octet-stream"):
        raise HTTPException(status_code=400, detail="Mimetype inválido: se requiere 'application/pdf'.")

    # Leer en memoria con límite de tamaño (conserva tu lógica)
    buffer = io.BytesIO()
    total_read = 0
    while True:
        chunk = await file.read(READ_CHUNK_SIZE)
        if not chunk:
            break
        total_read += len(chunk)
        if total_read > MAX_PDF_SIZE_BYTES:
            raise HTTPException(status_code=400, detail="Tamaño excedido: el PDF no puede superar 25 MB.")
        buffer.write(chunk)
    await file.close()
    pdf_bytes = buffer.getvalue()
    buffer.close()

    logger.info(
        "upload received name=%s content_type=%s size_bytes=%d",
        getattr(file, "filename", "-"),
        file.content_type,
        total_read,
    )

    if not pdf_bytes:
        raise HTTPException(status_code=400, detail="PDF inválido o vacío.")

    # Abrir PDF y extraer texto
    try:
        with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
            # PDFs protegidos
            if getattr(doc, "needs_pass", False):
                raise HTTPException(status_code=400, detail="PDF protegido con contraseña.")

            if doc.page_count > MAX_PAGES:
                raise HTTPException(status_code=400, detail="Límite excedido: máximo 200 páginas.")

            texts: List[str] = []
            empty_pages = 0

            for page_index in range(doc.page_count):
                page = doc.load_page(page_index)
                page_text = extract_text_from_page(page, page_index)
                texts.append(page_text)

                if page_text.startswith("[Página") and "Sin texto extraíble" in page_text:
                    empty_pages += 1
                    logger.warning("Página %d: Sin texto extraíble", page_index + 1)
                else:
                    logger.info("Página %d: Texto extraído (%d caracteres)", page_index + 1, len(page_text))

            logger.info("pdf processed pages=%d empty_pages=%d", doc.page_count, empty_pages)

    except HTTPException:
        raise
    except Exception as e:
        logger.warning("pdf open/parse error: %s", e)
        raise HTTPException(status_code=400, detail="PDF inválido o dañado.")

    full_text = "\n".join(texts)
    normalized = normalize_text(full_text)

    # Fallback final: pdfminer a nivel documento si todo quedó vacío o casi vacío
    if ENABLE_OCR_FALLBACK and ("Sin texto extraíble" in normalized or len(normalized) < 10):
        try:
            pm_text = pdfminer_extract_text(io.BytesIO(pdf_bytes)) or ""
            if pm_text.strip():
                normalized = normalize_text(pm_text + ("\n" + normalized if normalized else ""))
                logger.info("pdfminer fallback: texto recuperado (%d chars)", len(normalized))
        except Exception as e:
            logger.warning("pdfminer fallback error: %s", e)

    if not normalized or normalized.strip() == "":
        normalized = "[PDF procesado pero sin texto extraíble]"
        logger.warning("PDF sin texto extraíble, devolviendo mensaje por defecto")

    elapsed_ms = (time.perf_counter() - start_time) * 1000
    logger.info("pdf-to-text success bytes=%d pages=%d time_ms=%.2f", total_read, len(texts), elapsed_ms)
    return {"text": normalized}

# -----------------------------------------------------------------------------
# Raíz + startup (conservado)
# -----------------------------------------------------------------------------
@app.on_event("startup")
async def on_startup():
    port_str = os.getenv("PORT", "8000")
    host = os.getenv("HOST", "0.0.0.0")
    try:
        port = int(port_str)
    except Exception:
        port = 8000
    ip = get_preferred_ip()
    logger.info("API en funcionamiento")
    logger.info("Escuchando en host=%s port=%d", host, port)
    logger.info("Acceso local: http://127.0.0.1:%d  http://localhost:%d", port, port)
    logger.info("Acceso LAN (estimado): http://%s:%d", ip, port)


@app.get("/")
async def root():
    port_str = os.getenv("PORT", "8000")
    try:
        port = int(port_str)
    except Exception:
        port = 8000
    lan_ip = get_preferred_ip()
    return {
        "message": "API en funcionamiento",
        "local": [f"http://127.0.0.1:{port}", f"http://localhost:{port}"],
        "lan": f"http://{lan_ip}:{port}",
    }


if __name__ == "__main__":
    import uvicorn
    # Ajusta el import path si mueves el archivo
    uvicorn.run("app.main:app", host="0.0.0.0", port=int(os.getenv("PORT", "8000")))
